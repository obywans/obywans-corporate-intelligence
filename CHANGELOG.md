# Changelog

Versioning follows Semantic Versioning. Each release lists what changed and what was verified.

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
