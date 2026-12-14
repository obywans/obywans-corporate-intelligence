# Verification log

Everything below was produced by running the commands shown, on 2026-12-13, on macOS (arm64) with Python 3.12.13, Docker engine 29.5.2 (colima) and PostgreSQL 16 containers. Admin password and tokens are masked. No output was edited except the masking and the truncation applied by the helper script (JSON bodies cut at the length noted by their end).

## What was verified

| Item | Result |
|---|---|
| Alembic migration (downgrade base, upgrade head, check) | passed |
| pytest offline suite | 37 passed |
| pytest live GLEIF tests | 2 passed |
| ruff | passed |
| docker compose from clean volumes (`down -v`, `up -d --build --wait`) | db and api healthy |
| Real GLEIF ingestion through the compose stack (LEI and name) | worked |
| HTTP errors 401, 403, 404, 409, 415, 422 via curl | observed (below) |
| UI screenshots with Playwright (Chromium) | taken, in docs/screenshots |
| AI summary against the live provider | NOT verified (no API key); mocked tests only |
| GitHub Actions workflow | Not run when this document was written (no remote). It ran later on GitHub: see "Update 2026-12-14" at the end |

## Migrations

```
$ alembic downgrade base
$ alembic upgrade head
$ alembic current
0001 (head)
$ alembic check
No new upgrade operations detected.
```

Tables present after `docker compose up` on an empty volume (migration run by the api container at start):

```
             List of relations
 Schema |      Name       | Type  |  Owner  
--------+-----------------+-------+---------
 public | alembic_version | table | obywans
 public | audit_log       | table | obywans
 public | claim_evidence  | table | obywans
 public | claims          | table | obywans
 public | documents       | table | obywans
 public | entities        | table | obywans
 public | evidence        | table | obywans
 public | investigations  | table | obywans
 public | ownerships      | table | obywans
 public | reports         | table | obywans
 public | risk_evidence   | table | obywans
 public | risk_signals    | table | obywans
 public | users           | table | obywans
```

## Tests

```
$ pytest -v
tests/test_auth.py::test_health PASSED
tests/test_auth.py::test_login_and_me PASSED
tests/test_auth.py::test_wrong_password_and_unknown_user_are_401 PASSED
tests/test_auth.py::test_no_or_bad_token_is_401 PASSED
tests/test_auth.py::test_password_is_hashed PASSED
tests/test_auth.py::test_only_admin_manages_users PASSED
tests/test_auth.py::test_viewer_cannot_write PASSED
tests/test_auth.py::test_ui_is_served PASSED
tests/test_claims_risks.py::test_verified_claim_requires_evidence PASSED
tests/test_claims_risks.py::test_all_four_statuses_and_invalid PASSED
tests/test_claims_risks.py::test_patch_to_verified_needs_evidence_and_is_audited PASSED
tests/test_claims_risks.py::test_risk_signal_requires_evidence PASSED
tests/test_claims_risks.py::test_evidence_from_other_investigation_rejected PASSED
tests/test_claims_risks.py::test_viewer_cannot_write_and_missing_investigation_404 PASSED
tests/test_documents.py::test_text_upload PASSED
tests/test_documents.py::test_pdf_extraction PASSED
tests/test_documents.py::test_rejects_bad_files PASSED
tests/test_entities.py::test_create_and_get PASSED
tests/test_entities.py::test_entity_resolution_blocks_duplicates_and_force_overrides PASSED
tests/test_entities.py::test_search_ranks_similar_names PASSED
tests/test_entities.py::test_normalize_handles_accents_and_suffixes PASSED
tests/test_entities.py::test_ownership_validation PASSED
tests/test_gleif.py::test_ingest_child_with_parent_chain PASSED
tests/test_gleif.py::test_ingest_is_idempotent PASSED
tests/test_gleif.py::test_missing_parent_becomes_missing_claim_with_evidence PASSED
tests/test_gleif.py::test_ingest_by_name PASSED
tests/test_gleif.py::test_ingest_errors PASSED
tests/test_gleif.py::test_gleif_down_is_502 PASSED
tests/test_gleif.py::test_inactive_lapsed_entity_yields_evidence_backed_risks PASSED
tests/test_gleif.py::test_reingest_attaches_fresh_evidence_to_existing_claims PASSED
tests/test_reports.py::test_report_sections_are_separated PASSED
tests/test_reports.py::test_html_report_escapes_user_text PASSED
tests/test_reports.py::test_approval_flow_and_roles PASSED
tests/test_reports.py::test_report_versions_increment PASSED
tests/test_reports.py::test_ai_enabled_output_is_labelled_inference PASSED
tests/test_reports.py::test_ai_failure_degrades_explicitly PASSED
tests/test_reports.py::test_ai_client_request_shape PASSED
================= 37 passed, 2 deselected, 1 warning in 8.54s ==================

$ pytest -v -m live      (real GLEIF API)
tests/test_live_gleif.py::test_live_ingest_end_to_end PASSED
tests/test_live_gleif.py::test_live_name_search PASSED
================= 2 passed, 37 deselected, 1 warning in 1.93s ==================

$ ruff check .
All checks passed!
```

## Defects found and fixed while verifying

- Entity name normalisation turned "S.A." into two tokens, so "Telefonica, S.A." and "TELEFONICA SA" did not match. Fixed (periods removed); covered by a test.
- GLEIF full-text search ranks exact legal names poorly (a search for "Telefonica SA" did not return Telefonica SA in the first 5 hits). The client now queries the exact legal-name filter first, then full-text.
- Re-ingesting the same LEI created duplicate evidence rows not linked to any claim. Re-ingest now attaches the fresh evidence to the existing claims (visible below as E1 and E4 both on each claim).
- Tests picked up the developer's `.env` (bootstrap admin) and collided with fixtures. conftest now blanks those variables.
- My first hand-written test PDF was malformed; the API correctly returned 422. Replaced by a generator that writes a valid xref table.

## End-to-end run against the docker compose stack (live GLEIF)

Base URL http://localhost:8000. The script performed the requests below in order.

```
$ docker compose ps
SERVICE   STATUS
api       Up 5 seconds (healthy)
db        Up 11 seconds (healthy)

$ curl http://localhost:8000/health
HTTP 200
{
 "status": "ok"
}

$ curl http://localhost:8000/api/investigations  (no token)
HTTP 401
{
 "detail": "Not authenticated"
}

$ POST /api/auth/login (wrong password)
HTTP 401
{
 "detail": "Invalid credentials"
}

$ POST /api/auth/login (admin)
HTTP 200 (token masked)

$ POST /api/users (analyst, viewer)
HTTP 201
{
 "id": 2,
 "email": "analyst@example.com",
 "role": "analyst"
}
HTTP 201
{
 "id": 3,
 "email": "viewer@example.com",
 "role": "viewer"
}

$ POST /api/users as analyst (expect 403)
HTTP 403
{
 "detail": "Requires role: admin"
}

$ POST /api/users short password (expect 422)
HTTP 422
{
 "detail": [
  {
   "type": "string_too_short",
   "loc": [
    "body",
    "password"
   ],
   "msg": "String should have at least 12 characters",
   "input": "short",
   "ctx": {
    "min_length": 12
   }
  }
 ]
}

$ POST /api/investigations as viewer (expect 403)
HTTP 403
{
 "detail": "Requires role: analyst or admin"
}

$ POST /api/investigations empty title (expect 422)
HTTP 422
{
 "detail": [
  {
   "type": "string_too_short",
   "loc": [
    "body",
    "title"
   ],
   "msg": "String should have at least 1 character",
   "input": "",
   "ctx": {
    "min_length": 1
   }
  }
 ]
}

$ POST /api/investigations as analyst
HTTP 201
{
 "id": 1,
 "title": "BE-terna Automation AG ownership check",
 "description": "",
 "subject_entity_id": null,
 "status": "open",
 "created_by": 2,
 "created_at": "2026-12-13T20:31:36.535416Z"
}

$ GET /api/investigations/9999 (expect 404)
HTTP 404
{
 "detail": "Investigation 9999 not found"
}

$ POST ingest/gleif lei=5067006V17V2546PTO87 (LIVE GLEIF)
HTTP 200
{
 "entity_id": 1,
 "lei": "5067006V17V2546PTO87",
 "name": "BE-terna Automation AG",
 "new_claims": 6,
 "parents": {
  "direct": "549300EEJH4FEPDBBR25",
  "ultimate": "549300EEJH4FEPDBBR25"
 },
 "retrieved_at": "2026-12-13T20:31:36.600799+00:00",
 "source": "https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87"
}

$ POST ingest/gleif same LEI again (idempotent: new_claims 0)
HTTP 200
{
 "entity_id": 1,
 "lei": "5067006V17V2546PTO87",
 "name": "BE-terna Automation AG",
 "new_claims": 0,
 "parents": {
  "direct": "549300EEJH4FEPDBBR25",
  "ultimate": "549300EEJH4FEPDBBR25"
 },
 "retrieved_at": "2026-12-13T20:31:37.624022+00:00",
 "source": "https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87"
}

$ POST ingest/gleif name=TELEFONICA SA (LIVE GLEIF, name resolution)
HTTP 200
{
 "entity_id": 2,
 "lei": "549300EEJH4FEPDBBR25",
 "name": "TELEFONICA SA",
 "new_claims": 6,
 "parents": {},
 "retrieved_at": "2026-12-13T20:31:39.663933+00:00",
 "source": "https://api.gleif.org/api/v1/lei-records/549300EEJH4FEPDBBR25"
}

$ POST ingest/gleif unknown LEI (expect 404)
HTTP 404
{
 "detail": "LEI 00000000000000000000 not found in GLEIF"
}

$ POST ingest/gleif malformed LEI (expect 422)
HTTP 422
{
 "detail": [
  {
   "type": "string_pattern_mismatch",
   "loc": [
    "body",
    "lei"
   ],
   "msg": "String should match pattern '^[A-Za-z0-9]{20}$'",
   "input": "BAD",
   "ctx": {
    "pattern": "^[A-Za-z0-9]{20}$"
   }
  }
 ]
}

$ GET claims
HTTP 200
[
 {
  "id": 1,
  "investigation_id": 1,
  "entity_id": 1,
  "text": "Legal name is BE-terna Automation AG (LEI 5067006V17V2546PTO87).",
  "status": "verified",
  "evidence": [
   {
    "id": 1,
    "investigation_id": 1,
    "source": "GLEIF lei-records",
    "reference": "https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87",
    "retrieved_at": "2026-12-13T20:31:36.600799Z",
    "data_date": "2025-12-23T09:51:40Z",
    "excerpt": "{\"lei\": \"5067006V17V2546PTO87\", \"legalName\": \"BE-terna Automation AG\", \"status\": \"ACTIVE\", \"registrationStatus\": \"ISSUED\", \"corroborationLevel\": \"FULLY_CORROBORATED\", \"registeredAs\": \"CHE316803667\", \"jurisdiction\": \"CH\"}",
    "document_id": null,
    "entity_id": 1
   },
   {
    "id": 4,
    "investigation_id": 1,
    "source": "GLEIF lei-records",
    "reference": "https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87",
    "retrieved_at": "2026-12-13T20:31:37.624022Z",
    "data_date": "2025-12-23T09:51:40Z",
    "excerpt": "{\"lei\": \"5067006V17V2546PTO87\", \"legalName\": \"BE-terna Automation AG\", \"status\": \"ACTIVE\", \"registrationStatus\": \"ISSUED\", \"corroborationLevel\": \"FULLY_CORROBORATED\", \"registeredAs\": \"CHE316803667\", \"jurisdiction\": \"CH\"}",
    "document_id": null,
    "entity_id": 1
   }
  ]
 },
 {
  "id": 2,
  "investigation_id": 1,
  "entity_id": 1,
  "text": "Legal address: The Circle 23, 8058, Zürich, CH.",
  "status": "verified",
  "evidence": [
   {
    "id": 1,
    "investigation_id": 1,
    "source": "GLEIF lei-records",
    "reference": "https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87",
    "retrieved_at": "2026-12-13T20:31:36.600799Z",
    "data_date": "2025-12-23T09:51:40Z",
    "excerpt": "{\"lei\": \"5067006V17V2546PTO87\", \"legalName\": \"BE-terna Automation AG\", \"status\": \"ACTIVE\", \"registrationStatus\": \"ISSUED\", \"corroborationLevel\": \"FULLY_CORROBORATED\", \"registeredAs\": \"CHE316803667\", \"jurisdiction\": \"CH\"}",
    "document_id": null,
    "entity_id": 1
   },
   {
    "id": 4,
    "investigation_id": 1,
    "source": "GLEIF lei-records",
    "reference": "https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87",
    "retrieved_at": "2026-12-13T20:31:37.624022Z",
    "data_date": "2025-12-23T09:51:40Z",
    "excerpt": "{\"lei\": \"5067006V17V2546PTO87\", \"legalName\": \"BE-terna Automation AG\", \"status\": \"ACTIVE\", \"registrationStatus\": \"ISSUED\", \"corroborationLevel\": \"FULLY_CORROBORATED\", \"registeredAs\": \"CHE316803667\", \"jurisdiction\": \"CH\"}",
    "document_id": null,
    "entity_id": 1
   }
  ]
 },
 {
  "id": 3,
  "investigation_id": 1,
  "entity_id": 1,
  "text": "Entity status in GLEIF is ACTIVE; LEI registration status is ISSUED (corroboration: FULLY_CORROBORATED).",
  "status": "verified",
  "evidence": [
   {
    "id": 1,
    "investigation_id": 1,
    "source": "GLEIF lei-records",
    "reference": "https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87",
    "retrieved_at": "2026-12-13T20:31:36.600799Z",
    "data_date": "2025-12-23T09:51:40Z",
    "excerpt": "{\"lei\": \"5067006V17V2546PTO87\", \"legalName\": \"BE-terna Automation AG\", \"status\": \"ACTIVE\", \"registrationStatus\": \"ISSUED\", \"corroborationLevel\": \"FULLY_CORROBORATED\", \"registeredAs\": \"CHE316803667\", \"jurisdiction\": \"CH\"}",
    "document_id": null,
    "entity_id": 1
   },
   {
    "id": 4,
    "investigation_id": 1,
    "source": "GLEIF lei-records",
    "reference": "https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87",
    "retrieved_at": "2026-12-13T20:31:37.624022Z",
    "data_date": "2025-12-23T09:51:40Z",
    "excerpt": "{\"lei\": \"5067006V17V2546PTO87\", \"legalName\": \"BE-terna Automation AG\", \"status\": \"ACTIVE\", \"registrationStatus\": \"ISSUED\", \"corroborationLevel\": \"FULLY_CORROBORATED\", \"registeredAs\": \"CHE316803667\", \"jurisdiction\": \"CH\"}",
    "document_id": null,
    "entity_id": 1
   }
  ]
 },
 {
  "id": 4,
  "investigation_id": 1,
  "entity_id": 1,
  "text": "Business register number CHE316803667 (registration authority RA000548).",
  "status": "verified",
  "evidence": [
   {
    "id": 1,
    "investigation_id": 1,
    "source": "GLEIF lei-records",
    "reference": "https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87",
    "retrieved_at": "2026-12-13T20:31:36.600799Z",
    "data_date": "2025-12-23T09:51:40Z",
    "excerpt": "{\"lei\": \"5067006V17V2546PTO87\", \"legalName\":

$ GET evidence (first 2500 chars)
HTTP 200
[
 {
  "id": 1,
  "investigation_id": 1,
  "source": "GLEIF lei-records",
  "reference": "https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87",
  "retrieved_at": "2026-12-13T20:31:36.600799Z",
  "data_date": "2025-12-23T09:51:40Z",
  "excerpt": "{\"lei\": \"5067006V17V2546PTO87\", \"legalName\": \"BE-terna Automation AG\", \"status\": \"ACTIVE\", \"registrationStatus\": \"ISSUED\", \"corroborationLevel\": \"FULLY_CORROBORATED\", \"registeredAs\": \"CHE316803667\", \"jurisdiction\": \"CH\"}",
  "document_id": null,
  "entity_id": 1
 },
 {
  "id": 2,
  "investigation_id": 1,
  "source": "GLEIF relationship-records",
  "reference": "https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87/direct-parent-relationship",
  "retrieved_at": "2026-12-13T20:31:37.011688Z",
  "data_date": "2025-12-23T09:51:40Z",
  "excerpt": "{\"type\": \"IS_DIRECTLY_CONSOLIDATED_BY\", \"status\": \"ACTIVE\", \"child\": \"5067006V17V2546PTO87\", \"parent\": \"549300EEJH4FEPDBBR25\", \"periods\": [{\"startDate\": \"2025-01-01T00:00:00Z\", \"endDate\": \"2025-12-31T00:00:00Z\", \"type\": \"ACCOUNTING_PERIOD\"}, {\"startDate\": \"2022-06-09T00:00:00Z\", \"type\": \"RELATIONSHIP_PERIOD\"}, {\"startDate\": \"2024-01-01T00:00:00Z\", \"endDate\": \"2024-12-31T00:00:00Z\", \"type\": \"DOCUMENT_FILING_PERIOD\"}], \"corroborationReference\": \"https://www.telefonica.com/en/shareholders-investors/financial-reports/annual-report/ (p. 161)\"}",
  "document_id": null,
  "entity_id": 2
 },
 {
  "id": 3,
  "investigation_id": 1,
  "source": "GLEIF relationship-records",
  "reference": "https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87/ultimate-parent-relationship",
  "retrieved_at": "2026-12-13T20:31:37.268511Z",
  "data_date": "2025-12-23T09:51:40Z",
  "excerpt": "{\"type\": \"IS_ULTIMATELY_CONSOLIDATED_BY\", \"status\": \"ACTIVE\", \"child\": \"5067006V17V2546PTO87\", \"parent\": \"549300EEJH4FEPDBBR25\", \"periods\": [{\"startDate\": \"2025-01-01T00:00:00Z\", \"endDate\": \"2025-12-31T00:00:00Z\", \"type\": \"ACCOUNTING_PERIOD\"}, {\"startDate\": \"2022-06-09T00:00:00Z\", \"type\": \"RELATIONSHIP_PERIOD\"}, {\"startDate\": \"2024-01-01T00:00:00Z\", \"endDate\": \"2024-12-31T00:00:00Z\", \"type\": \"DOCUMENT_FILING_PERIOD\"}], \"corroborationReference\": \"https://www.telefonica.com/en/shareholders-investors/financial-reports/annual-report/ (p. 161)\"}",
  "document_id": null,
  "entity_id": 2
 },
 {
  "id": 4,
  "investigation_id": 1,
  "source": "GLEIF lei-records",
  "

$ GET risks
HTTP 200
[]

$ GET /api/entities/search?q=Telefonica SA (fuzzy resolution)
HTTP 200
[
 {
  "entity": {
   "id": 2,
   "kind": "company",
   "name": "TELEFONICA SA",
   "lei": "549300EEJH4FEPDBBR25",
   "country": "ES",
   "jurisdiction": "ES",
   "status": "ACTIVE",
   "registration_id": "A28015865",
   "created_at": "2026-12-13T20:31:37.260479Z"
  },
  "score": 100.0,
  "decision": "match"
 }
]

$ GET /api/entities/2/ownerships
HTTP 200
[
 {
  "id": 1,
  "owner_id": 2,
  "owned_id": 1,
  "percentage": null,
  "as_of": "2022-06-09",
  "relation_type": "IS_DIRECTLY_CONSOLIDATED_BY",
  "evidence_id": 2,
  "investigation_id": 1
 },
 {
  "id": 2,
  "owner_id": 2,
  "owned_id": 1,
  "percentage": null,
  "as_of": "2022-06-09",
  "relation_type": "IS_ULTIMATELY_CONSOLIDATED_BY",
  "evidence_id": 3,
  "investigation_id": 1
 }
]

$ POST claims verified without evidence (expect 422)
HTTP 422
{
 "detail": "A verified claim needs at least one evidence item"
}

$ POST risks without evidence (expect 422)
HTTP 422
{
 "detail": [
  {
   "type": "too_short",
   "loc": [
    "body",
    "evidence_ids"
   ],
   "msg": "List should have at least 1 item after validation, not 0",
   "input": [],
   "ctx": {
    "field_type": "List",
    "min_length": 1,
    "actual_length": 0
   }
  }
 ]
}

$ POST claim unverified + inference
HTTP 201
{
 "id": 13,
 "investigation_id": 1,
 "entity_id": null,
 "text": "Management may overlap with a related party (unconfirmed lead)",
 "status": "unverified",
 "evidence": []
}
HTTP 201
{
 "id": 14,
 "investigation_id": 1,
 "entity_id": 1,
 "text": "Likely group member by shared parent LEI",
 "status": "inference",
 "evidence": []
}

$ POST documents (txt upload)
HTTP 201
{
 "id": 1,
 "investigation_id": 1,
 "filename": "oci_note.txt",
 "content_type": "text/plain",
 "sha256": "90e67eac69f9883125afa80422b32890a4e26c105fa7ee7c63c6a7a5c25cbaaa",
 "chars": 86,
 "created_at": "2026-12-13T20:31:41.046371Z"
}

$ POST documents (exe, expect 415)
HTTP 415
{
 "detail": "Only PDF and plain text documents are supported"
}

$ POST reports (generate)
HTTP 201
{
 "id": 1,
 "investigation_id": 1,
 "version": 1,
 "status": "draft",
 "ai_status": "unavailable",
 "created_by": 2,
 "created_at": "2026-12-13T20:31:41.107012Z",
 "approved_by": null,
 "approved_at": null,
 "markdown": "# Executive report: BE-terna Automation AG ownership check\n\n- Investigation: #1\n- Subject: BE-terna Automation AG\n- Generated: 2026-12-13 20:31 UTC\n- Status: DRAFT until approved by a human reviewer\n\n## 1. Verified facts (10)\n\n- Legal name is BE-terna Automation AG (LEI 5067006V17V2546PTO87). [E1] [E4]\n- Legal address: The Circle 23, 8058, Zürich, CH. [E1] [E4]\n- E

$ GET /api/reports/1 markdown
# Executive report: BE-terna Automation AG ownership check

- Investigation: #1
- Subject: BE-terna Automation AG
- Generated: 2026-12-13 20:31 UTC
- Status: DRAFT until approved by a human reviewer

## 1. Verified facts (10)

- Legal name is BE-terna Automation AG (LEI 5067006V17V2546PTO87). [E1] [E4]
- Legal address: The Circle 23, 8058, Zürich, CH. [E1] [E4]
- Entity status in GLEIF is ACTIVE; LEI registration status is ISSUED (corroboration: FULLY_CORROBORATED). [E1] [E4]
- Business register number CHE316803667 (registration authority RA000548). [E1] [E4]
- BE-terna Automation AG is directly consolidated by TELEFONICA SA (LEI 549300EEJH4FEPDBBR25); GLEIF reports accounting consolidation and gives no ownership percentage. [E2] [E5]
- BE-terna Automation AG is ultimately consolidated by TELEFONICA SA (LEI 549300EEJH4FEPDBBR25); GLEIF reports accounting consolidation and gives no ownership percentage. [E3] [E6]
- Legal name is TELEFONICA SA (LEI 549300EEJH4FEPDBBR25). [E7]
- Legal address: GRAN VIA 28, 28013, MADRID, ES. [E7]
- Entity status in GLEIF is ACTIVE; LEI registration status is ISSUED (corroboration: FULLY_CORROBORATED). [E7]
- Business register number A28015865 (registration authority RA000535). [E7]

## 2. Unverified claims (1)

- Management may overlap with a related party (unconfirmed lead) (no evidence)

## 3. Inferences (1)

- Likely group member by shared parent LEI (no evidence)

## 4. Missing information (2)

- No direct parent is published; GLEIF reporting exception reason: NON_CONSOLIDATING. [E8]
- No ultimate parent is published; GLEIF reporting exception reason: NON_CONSOLIDATING. [E9]

## 5. Ownership and control (2)

| Owner | Owned | % | As of | Type | Evidence |
|---|---|---|---|---|---|
| TELEFONICA SA | BE-terna Automation AG | not reported | 2022-06-09 | IS_DIRECTLY_CONSOLIDATED_BY | [E2] |
| TELEFONICA SA | BE-terna Automation AG | not reported | 2022-06-09 | IS_ULTIMATELY_CONSOLIDATED_BY | [E3] |

## 6. Risk signals (0)

- None.

## 7. AI summary (INFERENCE, not verified fact)

AI summary not available (no AI provider configured).

## 8. Evidence index (9)

- [E1] GLEIF lei-records | https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87 | retrieved 2026-12-13 20:31 UTC | data date 2025-12-23
- [E2] GLEIF relationship-records | https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87/direct-parent-relationship | retrieved 2026-12-13 20:31 UTC | data date 2025-12-23
- [E3] GLEIF relationship-records | https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87/ultimate-parent-relationship | retrieved 2026-12-13 20:31 UTC | data date 2025-12-23
- [E4] GLEIF lei-records | https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87 | retrieved 2026-12-13 20:31 UTC | data date 2025-12-23
- [E5] GLEIF relationship-records | https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87/direct-parent-relationship | retrieved 2026-12-13 20:31 UTC | data date 2025-12-23
- [E6] GLEIF relationship-records | https://api.gleif.org/api/v1/lei-records/5067006V17V2546PTO87/ultimate-parent-relationship | retrieved 2026-12-13 20:31 UTC | data date 2025-12-23
- [E7] GLEIF lei-records | https://api.gleif.org/api/v1/lei-records/549300EEJH4FEPDBBR25 | retrieved 2026-12-13 20:31 UTC | data date 2026-09-28
- [E8] GLEIF reporting-exceptions | https://api.gleif.org/api/v1/lei-records/549300EEJH4FEPDBBR25/direct-parent-reporting-exception | retrieved 2026-12-13 20:31 UTC | data date unknown
- [E9] GLEIF reporting-exceptions | https://api.gleif.org/api/v1/lei-records/549300EEJH4FEPDBBR25/ultimate-parent-reporting-exception | retrieved 2026-12-13 20:31 UTC | data date unknown

## 9. Documents (1)

- oci_note.txt (sha256 90e67eac69f98831...)


$ POST reports/1/approve as viewer (expect 403)
HTTP 403
{
 "detail": "Requires role: analyst or admin"
}

$ POST reports/1/approve as analyst
HTTP 200
{
 "id": 1,
 "investigation_id": 1,
 "version": 1,
 "status": "approved",
 "ai_status": "unavailable",
 "created_by": 2,
 "created_at": "2026-12-13T20:31:41.107012Z",
 "approved_by": 2,
 "approved_at": "2026-12-13T20:31:41.187589Z",
 "markdown": "# Executive report: BE-terna Automation AG ownership check\n\n- Investigation: #1\n- Subject: BE-terna Automation AG\n- Generated: 2026-12-13 20:31 UTC\n- Status: DRAFT until approved by a human reviewer\n\n## 1. Verified facts (10)\n\n- Legal name is BE-terna Automation AG (LEI 5067006V17V2546PTO87). [E1] [E4]\n- Legal address: The Circle 23, 8058, Zürich, CH. [E1] [E4]\n- Entity status in GLEIF is ACTIVE; LEI registration status is ISSUED (corroboration: FULLY_CORROBORATED). [E1] [E4]\n- Business register number CHE316803667 (registration authority RA000548). [E1] [E4]\n- BE-terna Automation AG is directly consolidated by TELEFONICA SA (LEI 549300EEJH4FEPDBBR25); GLEIF reports accounting consolidation and gives no ownership percentage. [E2] [E5]\n- BE-terna Automation AG is ultimately consolidated by TELEFONICA SA (LEI 549300EEJH4FEPDBBR25); GLEIF reports accounting consolidation and gives no ownership percentage. [E3] [E6]\n- Legal name is TELEFONICA SA (LEI 549300EEJH4FEPDBBR25). [E7]\n- Legal address: GRAN VIA 28, 28013, MADRID, ES. [E7]\n- Entity status in GLEIF is ACTIVE; LEI registration status is ISSUED (corroboration: FULLY_CORROBORATED). [E7]\n- Business register number A28015865 (registration authority RA000535). [E7]\n\n

$ POST reports/1/approve again (expect 409)
HTTP 409
{
 "detail": "Report already approved"
}

$ GET reports/9999/approve (expect 404)
HTTP 404
{
 "detail": "Report 9999 not found"
}

$ GET /api/reports/1/html (first 400 chars)
<!doctype html><html><head><meta charset='utf-8'><title>Report</title><style>body{font-family:system-ui;max-width:900px;margin:2rem auto;line-height:1.5}table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:4px 8px}</style></head><body><h1>Executive report: BE-terna Automation AG ownership check</h1>
<ul>
<li>Investigation: #1</li>
<li>Subject: BE-terna Automation AG</li>
<li>Generate

$ GET /api/investigations/1/audit
1 2026-12-13T20:31:36 create_investigation investigation 1 user 2
2 2026-12-13T20:31:37 ingest_gleif entity 1 user 2
3 2026-12-13T20:31:38 ingest_gleif entity 1 user 2
4 2026-12-13T20:31:40 ingest_gleif entity 2 user 2
5 2026-12-13T20:31:40 add_claim claim 13 user 2
6 2026-12-13T20:31:41 add_claim claim 14 user 2
7 2026-12-13T20:31:41 upload_document document 1 user 2
8 2026-12-13T20:31:41 generate_report report 1 user 2
9 2026-12-13T20:31:41 approve_report report 1 user 2

$ docker compose logs api (structured JSON logs, last 4)
{"ts": "2026-12-13T20:31:41.214881+00:00", "level": "INFO", "logger": "app", "msg": "request", "request_id": "fbbc0e1bdf45", "method": "POST", "path": "/api/reports/1/approve", "status": 409, "ms": 1.6}
{"ts": "2026-12-13T20:31:41.241296+00:00", "level": "INFO", "logger": "app", "msg": "request", "request_id": "7dc89f174c78", "method": "POST", "path": "/api/reports/9999/approve", "status": 404, "ms": 1.7}
{"ts": "2026-12-13T20:31:41.267652+00:00", "level": "INFO", "logger": "app", "msg": "request", "request_id": "532685619518", "method": "GET", "path": "/api/reports/1/html", "status": 200, "ms": 1.5}
{"ts": "2026-12-13T20:31:41.276889+00:00", "level": "INFO", "logger": "app", "msg": "request", "request_id": "b07e85d65d2a", "method": "GET", "path": "/api/investigations/1/audit", "status": 200, "ms": 2.0}
```

## UI

Playwright (Chromium headless) logged in through the form, opened the investigation, opened the report viewer and ran an entity search. Result printed by the script: 14 claim rows, 9 audit rows, report iframe visible, entity search first result "TELEFONICA SA", no browser console errors.

- docs/screenshots/01-investigations.png
- docs/screenshots/02-investigation-detail.png

Not tested in the UI: the viewer role view, document upload button, evidence/risk forms, report approve button (the API behind them is covered by pytest and curl above).

## Re-verification after rename (v0.1.1)

Run on 2026-12-13 after renaming the product to Verbatix Corporate Intelligence. The database user and name in the local .env were changed to `verbatix`; the compose stack was rebuilt from clean volumes and the screenshots were retaken through the real flow (GLEIF ingestion of LEI 5067006V17V2546PTO87, one text document, report generated by the analyst and approved by the admin). No demo claims were added: all 6 claims in the screenshot come from GLEIF and are verified, so the screenshots do not show the unverified or inference states.

```
$ docker compose down -v && docker compose up -d --build --wait
 Container obywans-corporate-intelligence-db-1 Healthy
 Container obywans-corporate-intelligence-api-1 Healthy

$ docker compose ps (after the version bump rebuild, same volumes)
SERVICE   STATUS
api       Up 5 seconds (healthy)
db        Up 2 minutes (healthy)

$ curl -s localhost:8000/openapi.json  (info)
{'title': 'Verbatix Corporate Intelligence', 'version': '0.1.1'}

$ docker compose exec db psql -U verbatix -d verbatix -c '\dt'
List of relations
 Schema |      Name       | Type  |  Owner   
--------+-----------------+-------+----------
 public | alembic_version | table | verbatix
 public | audit_log       | table | verbatix
 public | claim_evidence  | table | verbatix
 public | claims          | table | verbatix
 public | documents       | table | verbatix
 public | entities        | table | verbatix
 public | evidence        | table | verbatix
 public | investigations  | table | verbatix
 public | ownerships      | table | verbatix
 public | reports         | table | verbatix
 public | risk_evidence   | table | verbatix
 public | risk_signals    | table | verbatix
 public | users           | table | verbatix
(13 rows)

$ pytest -q    (oci-testdb on localhost:5433)
37 passed, 2 deselected, 1 warning in 8.88s

$ pytest -q -m live    (real GLEIF API)
2 passed, 37 deselected, 1 warning in 1.92s

$ ruff check .
All checks passed!
```

UI: Playwright (Chromium headless shell 160, playwright 1.66.0) logged in as the analyst, opened the investigation and the report viewer. Printed by the script: page title and header "Verbatix Corporate Intelligence", 7 rows in the claims table (header plus 6 claims), 6 rows in the audit table (header plus 5 entries), report iframe visible, no browser console errors. Both screenshots in docs/screenshots were replaced and checked by eye.

Not re-run: the curl error-code checks and the Alembic downgrade/upgrade steps from the sections above; the compose start ran the migration (`alembic upgrade head`) without error.

## Update 2026-12-14: GitHub Actions

The sections above were written before the repository existed on GitHub, so the workflow in `.github/workflows/ci.yml` had not run. The repository has been public since 2026-12-13. The workflow runs on every push. Result read from the GitHub Actions run list on 2026-12-14: 6 of 6 runs finished with `success`.

| Workflow | Event | Result | Started | Commit | Run id |
|---|---|---|---|---|---|
| CI | push | success | 2026-12-13 20:34:24 UTC | a5916a3 | 49160445173 |
| CI | push | success | 2026-12-13 20:34:25 UTC | a5916a3 | 49160445939 |
| CI | push | success | 2026-12-13 20:48:18 UTC | 41b0859 | 49161918442 |
| CI | push | success | 2026-12-13 20:48:19 UTC | 41b0859 | 49161920965 |
| CI | push | success | 2026-12-13 23:05:11 UTC | 6fbd1b4 | 49176477828 |
| CI | push | success | 2026-12-13 23:05:13 UTC | 6fbd1b4 | 49176481432 |

This update records only the workflow outcome. It does not repeat the local checks above, and it does not change them.

## MCP server and platform packaging (2026-12-14)

Environment: macOS arm64 host, Docker 29.10.2 (Colima), Python 3.12.13, `mcp` 2.3.0 (official Python SDK).

### Test suite

```
$ ruff check .
All checks passed!
$ pytest -q
46 passed, 2 deselected in 11.50s   (37 earlier offline tests + 8 MCP tests + 1 OpenAPI test; 2 live GLEIF tests deselected, not re-run)
```

The new tests (`tests/test_mcp.py`, `tests/test_openapi.py`) open an in-memory MCP client session against the real FastAPI app (httpx ASGI transport) and the real PostgreSQL test database. They cover every tool, the password login and the refresh after a `401`, a bad token, a wrong password (the password is not in the error text), an unreachable API, `403` for the viewer role on all three write tools, `404` and input-validation errors, and the rule that a generated report stays a draft. They also check that the tool list has exactly 12 tools and none for approval or users.

### Real stdio check against the live stack

```
$ COMPOSE_PROJECT_NAME=vci-mcp VERBATIX_API_PORT=18001 docker compose up -d --build --wait
 Container vci-mcp-db-1 Healthy
 Container vci-mcp-api-1 Healthy
$ curl -s localhost:18001/health
{"status":"ok"}
$ python e2e.py .env .venv/bin/verbatix-ci-mcp      # SDK stdio client; spawns the console script with VERBATIX_API_URL=http://localhost:18001 and the bootstrap admin email and password
initialize: server = verbatix-corporate-intelligence 0.2.0 | protocol 2025-11-25
list_tools: 12 ['create_investigation', 'generate_report', 'get_entity', 'get_report', 'ingest_gleif', 'list_claims', 'list_evidence', 'list_investigations', 'list_risks'
create_investigation: is_error=False { "id": 4, "title": "MCP stdio check", "description": "", "subject_entity_id": null, "status": "open", "created_by": 1, "created_at":
search_gleif: is_error=False { "results": [ { "lei": "5067006V17V2546PTO87", "name": "BE-terna Automation AG", "country": "CH", "status": "ACTIVE" } ] }
ingest_gleif: is_error=False { "entity_id": 1, "lei": "5067006V17V2546PTO87", "name": "BE-terna Automation AG", "new_claims": 6, "parents": { "direct": "549300EEJH4FEPDBB
list_claims: is_error=False { "results": [ { "id": 19, "investigation_id": 4, "entity_id": 1, "text": "Legal name is BE-terna Automation AG (LEI 5067006V17V2546PTO87).", 
list_risks: is_error=False { "results": [] }
generate_report: is_error=False { "id": 4, "investigation_id": 4, "version": 1, "status": "draft", "ai_status": "unavailable", "created_by": 1, "created_at": "2026-12-13T
get_report: is_error=False status=draft markdown_chars=1744
get_report(404): is_error=True Error executing tool get_report: Not found: Report 99999 not found
```

The script uses `mcp.Client` with `StdioServerParameters` (initialize handshake, `list_tools`, then `call_tool`). Output lines are shortened to 170 characters. The ingest call reached the real GLEIF API. The server's stderr during the run had 10 lines and none contained the password (checked with `grep -cF`, count 0). Then `docker compose down` stopped this stack (project `vci-mcp` only).

### Image architectures

- `docker compose build` produced a linux/arm64 image (native on this host) and the stack above ran on it.
- `docker buildx build --platform linux/amd64 .` also built successfully here (emulated), and `docker image inspect` reported `amd64`.
- `uv pip compile pyproject.toml --python-version 3.12 --python-platform {x86_64,aarch64}-unknown-linux-gnu --only-binary :all:` resolved for both platforms. Compiled dependencies (psycopg-binary, bcrypt, pydantic-core, rapidfuzz, uvloop, httptools, watchfiles) have wheels for both.

### Not verified

- `.github/workflows/publish-image.yml` has not run. The ghcr.io image does not exist until the owner pushes a `v*` tag.
- The `portability` CI job (Windows, macOS) has not run on GitHub. The smoke script ran locally on macOS only.
- The MCP server was tested only with the SDK client, not with a commercial AI product.

## Image check on an x86_64 host (2026-12-14)

Host: Ubuntu 26.04 LTS, x86_64, 4 cores, Docker 29.10 with Compose 5.8, separate from the development Mac (arm64). The check pulled the published image `ghcr.io/obywans/verbatix-corporate-intelligence:0.2.1` without building anything, started it with `docker-compose.image.yml` and a fresh database, then removed only its own containers and volume. Secrets were random values created for the run. The script printed one line per check:

```
== pull + up (corp 0.2.1)
== arch: amd64/linux size=330651091
== host arch: x86_64
== health: {"status":"ok"}
== openapi: 0.2.1 25 paths
== login /api/auth/login: 200
== login wrong password: 401
== no token on protected route: 401
== with token: 200
== mcp command in image: /usr/local/bin/verbatix-ci-mcp Traceback (most recent call last):   File "<string>", line 1, in <module> ModuleNotFoundError: No module named 'mcp'
== api log errors: 2
```

Reading of the output: the API started on x86_64, ran its migration and answered; the version is the published one; a wrong password gives 401; a protected route gives 401 without a token and 200 with one. The lines with "error" in the log are INFO messages of the `uvicorn.error` logger.

Finding: the image contains the command `verbatix-ci-mcp`, but `import mcp` fails inside the image. The MCP SDK was not installed in the image. This is fixed in 0.2.2 (see CHANGELOG).

### After the fix (published image 0.2.2)

The same script, run on the same host against the published image `0.2.2`:

```
== pull + up (corp 0.2.2)
== arch: amd64/linux size=367405195
== host arch: x86_64
== health: {"status":"ok"}
== openapi: 0.2.2 25 paths
== login /api/auth/login: 200
== login wrong password: 401
== no token on protected route: 401
== with token: 200
== mcp command in image: /usr/local/bin/verbatix-ci-mcp mcp sdk ok
== api log lines with error/traceback:
```

The MCP SDK now imports inside the image.

## Native run on Windows (2026-12-14)

Machine: a mini PC with an Intel N100 processor (4 cores, 16 GB of memory), Windows 11 Pro build 22631. No Docker: its firmware has virtualization disabled. The check used Python 3.12.10 (the last 3.12 release with a Windows installer) installed for one user, and PostgreSQL 16.11 from the EnterpriseDB binaries zip, started on 127.0.0.1 only with a throwaway test database. The source was `git archive` of the tag `v0.2.2`. The same script ran the steps below and printed this output:

```
== host: Microsoft Windows 11 Pro build 22631, Intel(R) N100
== python: Python 3.12.10
== venv + pip install -e .[dev,mcp]
venv reused from the previous run (pip install exit code was 0)
== database (PostgreSQL 16 portable, 127.0.0.1:5433)
postgres ready: True
== ruff
All checks passed!
== pytest
..............................................                           [100%]
46 passed, 2 deselected in 33.22s
== native run: alembic + uvicorn
health: {"status":"ok"}
openapi: 0.2.2, 25 paths
login: 200 token=True
wrong password: 401
no token on protected route: 401
with token: 200
servidor detenido
== DONE corp
```

Reading of the output: ruff passes; the full test suite passes against a real PostgreSQL on Windows (the live-network tests are deselected, as in CI); the application starts with `uvicorn`, applies its migrations, and answers health, OpenAPI, login, wrong password (401), and a protected route with (200) and without (401) a token. The login password and the secret key were random values created for the run.

Two earlier attempts failed because of the check script, not because of the project: PostgreSQL refuses to start under an administrator account, and the script first made a secret key shorter than 32 characters. The script was fixed and rerun. The output above comes from the rerun.

## Registry connectors: CZ ARES and PL KRS (2026-12-14, branch feature/registry-connectors)

Run on macOS (arm64), Python 3.14.11, PostgreSQL 16 in a throwaway container, against the real ARES and KRS services. Every output below was produced by the commands shown. The ARES code list was read from `ciselniky-nazevniky/vyhledat` to find the natural-person legal forms. Recorded fixtures: Škoda Auto a.s. (ICO 00177041) and PKN ORLEN (KRS 0000028860) only. The KRS fixture holds the company block only; the full extract, which lists natural persons, was cut down to that block by a script right after the download, and the full file was deleted from disk. It was never staged or committed.

```
$ ruff check .
All checks passed!
$ pytest -q
74 passed, 5 deselected in 17.26s
$ alembic (each command run on its own, against a fresh database)
$ alembic upgrade head
$ alembic current
0002 (head)
$ alembic check
No new upgrade operations detected.
$ alembic downgrade 0001
$ alembic current
0001
$ alembic upgrade head
$ alembic current
0002 (head)
$ alembic check
No new upgrade operations detected.
$ pytest -m live -v tests/test_live_registry.py tests/test_live_gleif.py
tests/test_live_registry.py::test_live_cz_ares_ingest PASSED
tests/test_live_registry.py::test_live_cz_ares_search PASSED
tests/test_live_registry.py::test_live_pl_krs_ingest PASSED
tests/test_live_gleif.py::test_live_ingest_end_to_end PASSED
tests/test_live_gleif.py::test_live_name_search PASSED
5 passed in 4.05s
```

The 74 tests are the earlier 46 plus 28 new ones (test_registry.py: 22 test functions, some parametrised).

Running the application (uvicorn on the migrated database) and calling it with curl. Token and passwords omitted; response bodies are shortened where marked.

```
POST /api/investigations/1/ingest/registry {"country":"CZ","registration_id":"00177041"}
{"found":true,"entity_id":1,"country":"CZ","registration_id":"00177041","name":"Škoda Auto a.s.","status":"active","new_claims":5,"merged_with_lei":null,"retrieved_at":"2026-12-14T02:44:15.850866+00:00","source":"https://ares.gov.cz/ekonomicke-subjekty-v-be/rest/ekonomicke-subjekty/00177041"}
HTTP 200
POST ... {"country":"PL","registration_id":"0000028860"}
{"found":true,"entity_id":2,"country":"PL","registration_id":"0000028860","name":"ORLEN SPÓŁKA AKCYJNA","status":"unknown","new_claims":4,"merged_with_lei":null,"retrieved_at":"2026-12-14T02:44:16.540556+00:00","source":"https://api-krs.ms.gov.pl/api/krs/OdpisAktualny/0000028860?rejestr=P&format=json"}
HTTP 200
POST ... CZ 00177041 again
{"found":true,"entity_id":1,...,"new_claims":0,...}
HTTP 200
POST ... CZ 99999999
{"found":false,"country":"CZ","registration_id":"99999999","new_claims":1,"retrieved_at":"2026-12-14T02:44:18.802617+00:00","source":"https://ares.gov.cz/ekonomicke-subjekty-v-be/rest/ekonomicke-subjekty/99999999"}
HTTP 200
POST ... without token
{"detail":"Not authenticated"}
HTTP 401
POST ... with a viewer token
{"detail":"Requires role: analyst or admin"}
HTTP 403
POST ... {"country":"DE","registration_id":"HRB 1"}
{"detail":"No registry connector for 'DE'. Supported countries: CZ, PL"}
HTTP 422
GET /api/registry/PL/search?name=orlen
{"detail":"PL KRS Open API (Ministerstwo Sprawiedliwosci) has no search by name; look up by registration number"}
HTTP 422
GET /api/registry/CZ/search?name=ŠKODA AUTO a.s.   (first hit, rest cut)
[{"registration_id":"00177041","name":"Škoda Auto a.s.","address":"tř. Václava Klementa 869, Mladá Boleslav II, 29301 Mladá Boleslav","status":"active"},...
```

What the live records contain, observed on 2026-12-14: the ARES record has no `datumZaniku` field; a ceased subject shows `seznamRegistraci.stavZdrojeRos: "ZANIKLY"` (read on one ceased record). The KRS record has `naglowekA` with `dataRejestracjiWKRS`, `stanZDnia`, `dataOstatniegoWpisu`; the number is in exactly one register, and asking the wrong register (`rejestr=S` for a `P` entity) returns 404. No ceased KRS entity was found, so the KRS dissolved rule is verified only against an invented fixture.

Also run: `python scripts/smoke.py` (the CI portability step) printed `ok: 27 API paths, 12 MCP tools`.

Not verified: Python 3.12 (all runs used 3.14.11); UI screenshot of the registry row (no browser installed, by rule); the Docker image build with this change; GitHub Actions on this branch (not pushed).

## CI on more operating systems (2026-12-14)

GitHub Actions run 49376106128 (https://github.com/obywans/verbatix-corporate-intelligence/actions/runs/49376106128), branch `ci-more-os`.

- Full test suite on PostgreSQL: Ubuntu 24.04 x86_64 success, Ubuntu 24.04 arm64 success.
- Install, ruff and OpenAPI smoke test: Ubuntu 22.04, 24.04, 26.04 and 24.04 arm64 success. Windows Server 2022 and 2025 success.
- macOS 15 Intel: success. macOS 15 and macOS 26 arm64: cancelled by GitHub, no runner took the job.
- Windows 11 arm64 (earlier run on the same branch): install failed. pip reported `ResolutionImpossible` for `psycopg-binary`, which has no wheel for Windows on arm64. The job was removed from the matrix.

Update (2026-12-14, 20:56): GitHub Actions run 49383773082 on tag `v0.3.1` (https://github.com/obywans/verbatix-corporate-intelligence/actions/runs/49383773082): macOS 15 arm64, macOS 26 arm64 and macOS 15 Intel all success. The earlier cancelled macOS arm64 jobs are now verified.

Update (2026-12-14, 22:05): macOS 26 on arm64 removed from the CI matrix because of repeated runner cancellations. Its last result in this section is the one that counts.

Update (2026-12-14, 22:30): macOS 15 on arm64 moved to a weekly workflow, `.github/workflows/macos-arm-weekly.yml`. On push, GitHub cancelled that job again for lack of runners (run for commit 1713a3c; no code error).
