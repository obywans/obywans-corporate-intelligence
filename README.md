# Verbatix Corporate Intelligence

A corporate due-diligence backend and light web UI. It models companies, people and ownership links, and forces every claim and risk signal to point at evidence (source reference, retrieval date, date of the data). Reports are generated from the stored data, keep verified facts, unverified claims, inferences and missing information in separate sections, and need explicit human approval.

Public registry data is ingested live from the [GLEIF API](https://www.gleif.org/en/lei-data/gleif-api) (LEI records, direct and ultimate parent relationships, reporting exceptions). Nothing is seeded with invented data.

## Architecture

```mermaid
flowchart LR
    UI[Browser UI<br/>HTML + vanilla JS] -->|JWT bearer| API
    subgraph API[FastAPI app]
      AUTH[Auth + roles<br/>admin / analyst / viewer]
      ROUTES[REST routers]
      SVC[Services:<br/>entity resolution, GLEIF ingest,<br/>document extraction, report builder, optional AI]
    end
    ROUTES --> SVC
    SVC -->|SQLAlchemy 2| PG[(PostgreSQL 16)]
    SVC -->|HTTPS| GLEIF[(GLEIF API)]
    SVC -.->|only if configured| LLM[(Anthropic API)]
    MIG[Alembic migrations] --> PG
```

Data model: `Entity` (company or person) - `Ownership` (owner, owned, percentage, as-of date, type, evidence) - `Investigation` - `Claim` (status: verified, unverified, inference, missing) - `Evidence` (source, reference, retrieved_at, data_date, excerpt) - `RiskSignal` (needs at least one evidence) - `Document` (extracted text) - `Report` (draft or approved) - `AuditLog`.

Rules enforced in code and by tests:

- A `verified` claim needs at least one evidence item. A risk signal cannot be created without evidence (422).
- Evidence used by a claim or risk must belong to the same investigation.
- GLEIF relationships are accounting consolidation links. GLEIF gives no ownership percentage, so the percentage is stored as null and shown as "not reported", never guessed.
- When GLEIF publishes no parent, the ingest stores a `missing` claim backed by the reporting-exception record.
- AI output, when enabled, is labelled as inference in the report. When disabled, the report says "AI summary not available".
- Approving a report (`approve_report`) is limited to the analyst and admin roles and is written to the audit log.

## Install and run locally

Requirements: Python 3.12+, a PostgreSQL 16 database.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env          # then edit every value; set SECRET_KEY with: openssl rand -hex 32
alembic upgrade head
uvicorn app.main:app --reload
```

Open http://localhost:8000/ for the UI and http://localhost:8000/docs for the OpenAPI docs.

The first admin is created on startup when `BOOTSTRAP_ADMIN_EMAIL` and `BOOTSTRAP_ADMIN_PASSWORD` (12+ characters) are set and the users table is empty. More users are created by an admin via `POST /api/users`.

## Docker

```bash
cp .env.example .env    # set POSTGRES_PASSWORD, SECRET_KEY, BOOTSTRAP_ADMIN_* to real values
docker compose up -d --build --wait
curl http://localhost:8000/health
```

`docker-compose.yml` runs `db` (postgres:16, `pg_isready` healthcheck) and `api`. The API container runs `alembic upgrade head` before starting, has its own HTTP healthcheck, runs as a non-root user, and the database port is not published to the host.

## Configuration

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | SQLAlchemy URL, `postgresql+psycopg://...` (set by compose) |
| `SECRET_KEY` | JWT signing key, at least 32 characters; the placeholder value is rejected |
| `ACCESS_TOKEN_MINUTES` | Token lifetime, default 60 |
| `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD` | Optional first admin |
| `GLEIF_BASE_URL` | Default `https://api.gleif.org/api/v1` |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | Optional AI summary. Enabled only when both are set |
| `LOG_LEVEL` | Default INFO. Logs are JSON, one object per line |

## API

All routes except `/health` and `POST /api/auth/login` need `Authorization: Bearer <token>`. Writes need the analyst or admin role. User management needs admin. Interactive docs are at `/docs`.

| Method and path | Purpose |
|---|---|
| `POST /api/auth/login`, `GET /api/auth/me` | Sign in, current user |
| `POST/GET /api/users` | Admin: create and list users |
| `POST/GET /api/entities`, `GET /api/entities/{id}` | Entities. Create returns 409 on a probable duplicate unless `force=true` |
| `GET /api/entities/search?q=`, `POST /api/entities/resolve` | Fuzzy search and entity resolution with score and match/candidate decision |
| `POST /api/ownerships`, `GET /api/entities/{id}/ownerships` | Ownership links |
| `POST/GET /api/investigations`, `GET /api/investigations/{id}/audit` | Investigations and their audit trail |
| `POST/GET /api/investigations/{id}/documents` | Upload PDF or text (10 MB max), text is extracted and stored |
| `POST/GET /api/investigations/{id}/evidence` | Evidence items |
| `POST/GET /api/investigations/{id}/claims`, `PATCH /api/claims/{id}` | Claims and status changes |
| `POST/GET /api/investigations/{id}/risks` | Risk signals (evidence required) |
| `GET /api/gleif/search?name=` | Live GLEIF search, nothing stored |
| `POST /api/investigations/{id}/ingest/gleif` | Body `{"lei": "..."}` or `{"name": "..."}`; stores entities, evidence, claims, ownership, risks |
| `POST/GET /api/investigations/{id}/reports`, `GET /api/reports/{id}`, `GET /api/reports/{id}/html` | Generate and read reports |
| `POST /api/reports/{id}/approve` | Human approval (analyst or admin) |

Ingestion by name accepts a result only when the fuzzy match against GLEIF legal names scores 90 or more; otherwise it returns 404 with candidate LEIs.

## Tests

Tests run against a real PostgreSQL database and build the schema through the Alembic migrations.

```bash
docker run -d --name oci-testdb -e POSTGRES_USER=test -e POSTGRES_PASSWORD=test -e POSTGRES_DB=oci_test -p 5433:5432 postgres:16
pytest -q                 # offline: GLEIF responses are recorded real API payloads (tests/fixtures/gleif)
pytest -m live            # calls the real GLEIF API
ruff check .
```

`DATABASE_URL` defaults to the container above when unset. The CI workflow (`.github/workflows/ci.yml`) runs ruff and pytest against a PostgreSQL service container.

The AI client is tested against a mocked HTTP transport only; see limitations.

## Security

- Passwords are hashed with bcrypt. Login runs a hash comparison for unknown users too, and returns the same 401 for both cases.
- JWT (HS256) with expiry. The server refuses to start with a short or placeholder `SECRET_KEY`.
- Role checks are enforced per route (viewer read-only; analyst write and approve; admin also manages users).
- Input is validated with pydantic. Report HTML is rendered with raw HTML disabled, and the UI escapes all values it inserts.
- No secrets in the repository. `.env` is git-ignored; `.env.example` holds placeholders only.

## Limitations

- GLEIF covers entities that have an LEI. Most companies and nearly all natural persons are not in it. Ownership percentages are not available from GLEIF.
- Company and person data beyond GLEIF must be entered manually or from documents; there is no other registry connector yet.
- Document extraction supports text-based PDF and UTF-8 text. Scanned PDFs are rejected (no OCR). Extracted text is stored but not yet analysed automatically.
- Entity resolution loads all entity names into memory per search; fine for thousands of entities, not for millions.
- The AI summary path was not exercised against the live provider in this repository's verification (no key was available). It is covered by mocked-transport tests only.
- Tokens are stored in `sessionStorage` by the UI and cannot be revoked before expiry.
- No rate limiting, no password reset, no MFA.
- The stored report text says "DRAFT until approved" even after approval; approval state is in the report record and UI.
- Startup lines from uvicorn itself are plain text; application and request logs are JSON.
- The CI workflow (ruff and pytest) has run on GitHub Actions after the first push. `docs/VERIFICATION.md` records the state before that push.

## Roadmap

- More registry connectors (national company registers, sanctions and PEP lists) behind the same evidence model.
- Ownership graph traversal with effective-percentage calculation where percentages exist.
- OCR for scanned documents and claim extraction proposals from documents, always created as unverified.
- Token revocation, rate limiting, password reset.
- Trigram index for entity resolution at scale.

## Contact

obywans@gmail.com
