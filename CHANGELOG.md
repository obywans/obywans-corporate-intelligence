# Changelog

Versioning follows Semantic Versioning. Each release lists what changed and what was verified.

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
