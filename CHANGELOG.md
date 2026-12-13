# Changelog

Versioning follows Semantic Versioning. Each release lists what changed and what was verified.

## 0.1.0 - 2026-12-13
- First release: entities, ownership links, documents, claims with four states, evidence, risk signals, investigations with audit log, reports with human approval, GLEIF ingestion, JWT roles, web UI, Docker Compose, Alembic migrations.
- Verified: 37 offline tests and 2 live GLEIF tests pass; clean Docker Compose start. See docs/VERIFICATION.md.
- Not verified: AI summary against the live provider; UI viewer role and some forms.
