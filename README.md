# Verbatix Corporate Intelligence

A corporate due-diligence backend and light web UI. It models companies, people and ownership links, and forces every claim and risk signal to point at evidence (source reference, retrieval date, date of the data). Reports are generated from the stored data, keep verified facts, unverified claims, inferences and missing information in separate sections, and need explicit human approval.

Public registry data is ingested live from the [GLEIF API](https://www.gleif.org/en/lei-data/gleif-api) (LEI records, direct and ultimate parent relationships, reporting exceptions) and from official company registers (see "Sources"). Nothing is seeded with invented data.

## In plain words

<p align="center"><img src="docs/screenshots/02-investigation-detail.png" alt="Verbatix Corporate Intelligence: an investigation with claims, evidence and risks" width="70%"></p>

**What it does:** Checks a company before you do business with it. It shows who owns the company, which companies it is linked to and which risks exist. Each statement must point to its proof: the source and the date. A person must approve the final report. The data comes from official public registers.

**For whom:** Banks, investors, lawyers and consultants.

**Can I use it?** No. It is a server program for professionals. Look at the pictures to see how it works.

**En palabras sencillas (español):** Revisa una empresa antes de hacer negocios con ella. Muestra quién es el dueño, con qué otras empresas tiene vínculos y qué riesgos hay. Cada afirmación tiene que señalar su prueba: la fuente y la fecha. Una persona tiene que aprobar el informe final. Los datos vienen de registros públicos oficiales.

**Para quién:** Bancos, inversores, abogados y consultores.

**¿Puedo usarlo?** No. Es un programa de servidor para profesionales. Mira las imágenes para ver cómo funciona.

New to these words? A short glossary (repository, open source, plugin, Docker and more) is on https://obywans.github.io/

¿No conoces estas palabras? Hay un glosario corto (repositorio, código abierto, plugin, Docker y más) en https://obywans.github.io/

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

## Sources

| Source | What it gives | Access | Terms |
|---|---|---|---|
| GLEIF API | LEI records, parent relationships | No key | See the GLEIF terms of use |
| CZ ARES (Ministerstvo financi), `ares.gov.cz` | Company by ICO, search by name | No key, no registration | Licence not verified. Rate limit: a third-party developer page that says it is not the official ARES (`ares.cz`) reports that the operator's terms allow limiting a user above 500 queries per minute, with no daily cap, and name repeated identical queries, many parallel automated queries and multi-IP circumvention as grounds. The official terms page could not be read (JavaScript page), so this is not verified |
| PL KRS Open API (Ministerstwo Sprawiedliwosci), `api-krs.ms.gov.pl` | Current extract by KRS number only (no search by name) | No key | The dataset record on dane.gov.pl (published by the Ministerstwo Sprawiedliwosci, read through `api.dane.gov.pl` on 2026-12-14) says: "API nie wymaga tokenu i nie posiada limitów pobrań. Dane udostępniane są w domenie publicznej." (the API needs no token and has no download limits; the data is in the public domain). Its licence field reads CC0 1.0. The page `prs.ms.gov.pl/krs/openApi` could not be read (JavaScript page), so terms there are not verified |

Registry facts are shown as of the registry's own data date, which can be older than the day of the call. The connector sends one request at a time, with a generic User-Agent and a 25 second timeout. It does not retry. Check the terms of each register before you run bulk or scheduled ingestion. The connectors were not run against a Python 3.12 interpreter; CI uses 3.12.

Registry ingestion needs a registration number. GLEIF records carry it in `registeredAs`; for Polish companies that is the KRS number. Details in `docs/METHODOLOGY.md`.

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

## Run on Windows, macOS and Linux

The API runs in Docker on all three systems, or from source with Python 3.12 and PostgreSQL 16.

Docker Desktop (Windows, macOS) or Docker Engine (Linux), from a checkout:

```bash
# macOS, Linux (bash)
cp .env.example .env
```

```powershell
# Windows (PowerShell)
Copy-Item .env.example .env
```

Edit `.env`: set `POSTGRES_PASSWORD`, `SECRET_KEY` and `BOOTSTRAP_ADMIN_*`. Then run the same command on every system:

```bash
docker compose up -d --build --wait
```

Use the published image instead of a local build. The image supports linux/amd64 and linux/arm64 (Apple silicon, ARM servers). It is built by `.github/workflows/publish-image.yml` when a `v*` tag is pushed:

```bash
docker compose -f docker-compose.image.yml up -d --wait
```

Set `VERBATIX_IMAGE_TAG` to pin a version. Set `VERBATIX_API_PORT` to change the host port (default 8000).

From source, with a PostgreSQL 16 database that you started yourself:

```bash
python3.12 -m venv .venv && source .venv/bin/activate     # macOS, Linux
pip install -e ".[dev]"
cp .env.example .env
alembic upgrade head
uvicorn app.main:app
```

```powershell
py -3.12 -m venv .venv; .venv\Scripts\Activate.ps1       # Windows (PowerShell)
pip install -e ".[dev]"
Copy-Item .env.example .env
alembic upgrade head
uvicorn app.main:app
```

### Verified platforms

Checked on 2026-12-14 for version 0.3.2. The CI results come from GitHub Actions on every push.

| Platform | What was checked | Result |
|---|---|---|
| Ubuntu 24.04 on x86_64 and on arm64 (GitHub Actions) | Install, ruff, OpenAPI smoke test, full test suite on PostgreSQL | Pass |
| Ubuntu 22.04 and 26.04 (GitHub Actions) | Install, ruff, OpenAPI smoke test, no database | Pass |
| Windows Server 2022 and 2025 (GitHub Actions) | Install, ruff, OpenAPI smoke test, no database | Pass |
| macOS 15 and 26 on arm64, macOS 15 on Intel (GitHub Actions; macOS 15 on arm64 runs weekly, macOS 26 was checked on 2026-12-14 only) | Install, ruff, OpenAPI smoke test, no database | Pass |
| macOS arm64 (local) | Full test suite, Docker Compose stack, MCP server over stdio | Pass |
| Docker image, linux/amd64 and linux/arm64 | Built and published to ghcr.io by CI. The manifest was read without a login. | Pass |
| Docker image, linux/amd64, run on an x86_64 Ubuntu 26.04 host | Pulled from ghcr.io and started with docker-compose.image.yml: health, OpenAPI version, login, wrong password, protected route with and without token, MCP SDK import | Pass |
| Windows 11 Pro (native, Intel N100 mini PC, no Docker) | Python 3.12.10 and PostgreSQL 16.11: install, ruff, full test suite (46 passed), migration, `uvicorn`, health, OpenAPI, login, wrong password, protected route with and without token | Pass |

Not verified:

- Windows 11 on arm64. `psycopg[binary]` has no wheel for Windows on arm64, so the install fails. It is not in CI.
- Docker Desktop on Windows. The mini PC used for the native run has virtualization disabled in its firmware.
- The full test suite on the Windows and macOS runners of GitHub Actions. It ran natively on Windows (see the table), not in CI.
- The MCP server with any client other than the official MCP SDK client.

## AI platforms

Two routes exist. Details, the authentication flow and the safety limits are in `docs/AI_PLATFORMS.md`.

1. OpenAPI: import `http://localhost:8000/openapi.json` as an HTTP tool or action in any platform that accepts OpenAPI. Use Bearer authentication.
2. MCP server (stdio): `pip install ".[mcp]"` adds the command `verbatix-ci-mcp`. Add it to an MCP client:

```json
{
  "mcpServers": {
    "verbatix": {
      "command": "verbatix-ci-mcp",
      "env": {
        "VERBATIX_API_URL": "http://localhost:8000",
        "VERBATIX_API_EMAIL": "ai-reader@example.com",
        "VERBATIX_API_PASSWORD": "replace-with-the-real-password"
      }
    }
  }
}
```

Use `VERBATIX_API_TOKEN` instead of the email and password pair if you prefer a token. The server has 12 tools: search, read, GLEIF search, GLEIF ingestion, create investigation and generate draft report.

## Configuration

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | SQLAlchemy URL, `postgresql+psycopg://...` (set by compose) |
| `SECRET_KEY` | JWT signing key, at least 32 characters; the placeholder value is rejected |
| `ACCESS_TOKEN_MINUTES` | Token lifetime, default 60 |
| `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD` | Optional first admin |
| `GLEIF_BASE_URL` | Default `https://api.gleif.org/api/v1` |
| `ARES_BASE_URL`, `KRS_BASE_URL` | Czech ARES and Polish KRS endpoints; defaults in `.env.example` |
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
| `GET /api/registry/{country}/search?name=` | Live registry search (CZ only), nothing stored. Other supported countries answer 422 |
| `POST /api/investigations/{id}/ingest/registry` | Body `{"country": "CZ", "registration_id": "00177041"}`; stores entity, evidence, claims, risk. Unsupported country: 422 |
| `POST /api/investigations/{id}/ingest/gleif` | Body `{"lei": "..."}` or `{"name": "..."}`; stores entities, evidence, claims, ownership, risks |
| `POST/GET /api/investigations/{id}/reports`, `GET /api/reports/{id}`, `GET /api/reports/{id}/html` | Generate and read reports |
| `POST /api/reports/{id}/approve` | Human approval (analyst or admin) |

Ingestion by name accepts a result only when the fuzzy match against GLEIF legal names scores 90 or more; otherwise it returns 404 with candidate LEIs.

## Tests

Tests run against a real PostgreSQL database and build the schema through the Alembic migrations.

```bash
docker run -d --name oci-testdb -e POSTGRES_USER=test -e POSTGRES_PASSWORD=test -e POSTGRES_DB=oci_test -p 5433:5432 postgres:16
pytest -q                 # offline: GLEIF, ARES and KRS responses are recorded real payloads (tests/fixtures)
pytest -m live            # calls the real GLEIF, ARES and KRS APIs
ruff check .
```

`DATABASE_URL` defaults to the container above when unset. The CI workflow (`.github/workflows/ci.yml`) runs ruff and pytest against a PostgreSQL service container on Ubuntu 24.04 (x86_64 and arm64). It runs ruff plus a database-free smoke test (`scripts/smoke.py`) on Ubuntu (22.04, 24.04, 26.04, and 24.04 on arm64), Windows Server (2022, 2025) and macOS 15 on Intel. A separate workflow (`.github/workflows/macos-arm-weekly.yml`) runs the same check on macOS 15 on arm64 once a week.

The AI client is tested against a mocked HTTP transport only; see limitations.

## Security

- Passwords are hashed with bcrypt. Login runs a hash comparison for unknown users too, and returns the same 401 for both cases.
- JWT (HS256) with expiry. The server refuses to start with a short or placeholder `SECRET_KEY`.
- Role checks are enforced per route (viewer read-only; analyst write and approve; admin also manages users).
- Input is validated with pydantic. Report HTML is rendered with raw HTML disabled, and the UI escapes all values it inserts.
- The MCP server has no approval tool, no user-management tool and no delete tool. A report made through MCP is always a draft. A human approves it.
- The MCP server never prints the password or the token. Use a separate API user per AI platform, with the lowest role that works.
- No secrets in the repository. `.env` is git-ignored; `.env.example` holds placeholders only.

## Limitations

- GLEIF covers entities that have an LEI. Most companies and nearly all natural persons are not in it. Ownership percentages are not available from GLEIF.
- Company and person data beyond GLEIF and the CZ and PL registers must be entered manually or from documents. The registry connectors read company data only: no owners, no officers, no financials, and no sole traders (ARES natural-person legal forms are refused). The KRS extract carries no status field, so a Polish entity shows status unknown unless a winding-up section is present (see `docs/METHODOLOGY.md`).
- Document extraction supports text-based PDF and UTF-8 text. Scanned PDFs are rejected (no OCR). Extracted text is stored but not yet analysed automatically.
- Entity resolution loads all entity names into memory per search; fine for thousands of entities, not for millions.
- The AI summary path was not exercised against the live provider in this repository's verification (no key was available). It is covered by mocked-transport tests only.
- Tokens are stored in `sessionStorage` by the UI and cannot be revoked before expiry.
- No rate limiting, no password reset, no MFA.
- The stored report text says "DRAFT until approved" even after approval; approval state is in the report record and UI.
- Startup lines from uvicorn itself are plain text; application and request logs are JSON.
- The CI workflow (ruff and pytest) has run on GitHub Actions after the first push. `docs/VERIFICATION.md` records the state before that push.

- The MCP server supports stdio only. There is no hosted endpoint.
- The MCP server was tested only with the official MCP Python SDK client, not with a commercial AI product.
- The OpenAPI route needs a network path from the AI platform to your API. This project does not host one.
- The multi-arch image workflow and the Windows and macOS CI jobs exist in the repository. Their results are not recorded here until they have run on GitHub.

## Roadmap

- More registry connectors (national company registers, sanctions and PEP lists) behind the same evidence model.
- Ownership graph traversal with effective-percentage calculation where percentages exist.
- OCR for scanned documents and claim extraction proposals from documents, always created as unverified.
- Token revocation, rate limiting, password reset.
- Trigram index for entity resolution at scale.

## Contact

Author: Hudisteanu Marius

obywans@gmail.com