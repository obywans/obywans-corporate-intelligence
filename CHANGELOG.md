# Changelog

Versioning follows Semantic Versioning. Each release lists what changed and what was verified.

## 0.3.3 - 2026-12-15

### Changed

- The version numbers now agree with `pyproject.toml`. The OpenAPI document said 0.3.0 and the MCP server said 0.2.0. Both now say 0.3.3. The test in `tests/test_openapi.py` checks the new value.
- No other change. The code, the dependencies and the CI workflows do not change.

## 0.3.2 - 2026-12-14

### Changed

- CI: macOS 15 on arm64 moved from the push workflow to a weekly workflow (`.github/workflows/macos-arm-weekly.yml`, Mondays 06:00 UTC, also started by hand). GitHub cancelled the arm64 job on push for lack of runners, so runs showed as failed without a code error. macOS 15 on Intel stays in the push workflow.
- CI: macOS 26 on arm64 is no longer in the matrix. GitHub often had no free macOS arm64 runner and cancelled the job, so runs showed as failed without a code error. macOS 26 on arm64 passed on 2026-12-14 (see `docs/VERIFICATION.md`). macOS 15 on arm64 and macOS 15 on Intel stay in CI.

## 0.3.1 - 2026-12-14

### Changed

- CI: the smoke test now runs on Ubuntu 22.04, 24.04 and 26.04, Ubuntu 24.04 on arm64, Windows Server 2022 and 2025, macOS 15 and 26 on arm64, and macOS 15 on Intel. Before, it ran on one Ubuntu, one Windows and one macOS version.
- CI: the full test suite on PostgreSQL now runs on Ubuntu 24.04 on x86_64 and on arm64.
- CI: each job has a time limit (20 minutes for the smoke test, 30 minutes for the full test suite).
- Windows 11 on arm64 is not in CI. `psycopg[binary]` has no wheel for Windows on arm64, so the install fails.

### Verified

See `docs/VERIFICATION.md`, section "CI on more operating systems (2026-12-14)".

## 0.3.0 - 2026-12-14

### Added

- Official company-registry connectors, mirroring the GLEIF connector: Czech Republic (ARES, search by name and lookup by ICO) and Poland (KRS Open API, lookup by KRS number only). No API key needed.
- `GET /api/registry/{country}/search?name=` (stores nothing) and `POST /api/investigations/{id}/ingest/registry` with `{country, registration_id}`. Analyst or admin role, audit log entry, 502 when the registry fails, 422 for an unsupported country.
- Settings `ARES_BASE_URL` and `KRS_BASE_URL`.
- Migration 0002: `entities.registration_key` (nullable, unique), for example `CZ:00177041`. GLEIF ingestion sets it for CZ and PL entities, so GLEIF and registry data for the same company attach to one entity.
- A registry ingest uses all four claim statuses: registry facts are `verified`, an unknown number is `missing`, a name-only or ambiguous match is `inference` (never merged), a user-typed number is `unverified`. A dissolved or ceased entity creates a `registry_status` risk signal.
- UI: one extra row in the GLEIF card for registry ingestion.
- `docs/METHODOLOGY.md`.

### Privacy

- The KRS extract also lists natural persons. The connector reads only the company block and stores no natural-person data.
- ARES also holds sole traders. The CZ connector refuses records with a natural-person legal-form code (422, nothing stored) and removes them from name search.

### Verified

See `docs/VERIFICATION.md`, section "Registry connectors: CZ ARES and PL KRS (2026-12-14)".

## 0.2.2 - 2026-12-14

### Fixed

- Docker image: the command `verbatix-ci-mcp` was installed but could not start, because the image did not contain the MCP SDK. The image now installs the `mcp` extra and copies the `verbatix_ci_mcp` package. Found when the published linux/amd64 image was run on a separate x86_64 host.

### Verified

See `docs/VERIFICATION.md`, section "Image check on an x86_64 host (2026-12-14)".

## 0.2.1 - 2026-12-14

### Documentation

- README lists which platforms were verified and which were not.

## 0.2.0 - 2026-12-14

### Added

- MCP server (stdio, official `mcp` SDK): package `verbatix_ci_mcp`, command `verbatix-ci-mcp`, optional extra `[mcp]`. 12 tools. No approval, user-management or delete tool.
- `.github/workflows/publish-image.yml`: multi-arch image (linux/amd64, linux/arm64) to `ghcr.io/obywans/verbatix-corporate-intelligence` on `v*` tags.
- `docker-compose.image.yml`: same stack using the published image. `VERBATIX_API_PORT` sets the host port in both compose files.
- CI job `portability`: ruff and a database-free smoke test on Ubuntu, Windows and macOS.
- OpenAPI description and Bearer (JWT) scheme details. `docs/AI_PLATFORMS.md`. README sections "Run on Windows, macOS and Linux" and "AI platforms".
- `.gitattributes` (LF line endings).

### Changed

- Test file read now sets UTF-8 explicitly (Windows default encoding).

### Verified

See `docs/VERIFICATION.md`, section "MCP server and platform packaging (2026-12-14)".

## 0.1.3 - 2026-12-14

### Documentation

- `docs/VERIFICATION.md` now records the GitHub Actions results (every run on `main` finished with `success`). The earlier local verification sections are unchanged.

## 0.1.2 - 2026-12-14

### Fixed

- The README limitations no longer say the CI workflow was never run on GitHub; it has run (ruff and pytest).

## 0.1.1 - 2026-12-13
- Renamed to Verbatix Corporate Intelligence; refreshed screenshots.
- Verified: 37 offline tests and 2 live GLEIF tests pass, ruff clean, clean Docker Compose healthy. See docs/VERIFICATION.md.

## 0.1.0 - 2026-12-13
- First release: entities, ownership links, documents, claims with four states, evidence, risk signals, investigations with audit log, reports with human approval, GLEIF ingestion, JWT roles, web UI, Docker Compose, Alembic migrations.
- Verified: 37 offline tests and 2 live GLEIF tests pass; clean Docker Compose start. See docs/VERIFICATION.md.
- Not verified: AI summary against the live provider; UI viewer role and some forms.