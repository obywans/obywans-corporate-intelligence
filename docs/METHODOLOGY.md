# Methodology

How the application turns source data into the four claim statuses. The rules are the same for every source. This page covers the registry connectors (CZ ARES, PL KRS); GLEIF follows the same rules (see README, "Architecture").

## The four statuses

| Status | Meaning | Registry connector use |
|---|---|---|
| `verified` | A source states the fact and the claim points at the stored evidence. | Every field the registry returns about the company: name, address, legal form, registration date, status when the registry states it. |
| `missing` | The source was asked and holds nothing. The claim still points at the evidence of the request. | The registry answers 404 for the number. This is a normal result (HTTP 200 with `found: false`), not an error. |
| `inference` | The application or the analyst derived the statement; no source states it. | A match by name only, or by a registration number that several existing entities share. The claim names the candidates. Nothing is merged. |
| `unverified` | Supplied by a user, not checked against a source. | The registration number as the user typed it, when the stored form differs (for example `KRS 28860` read as `0000028860`). |

## Evidence on every stored fact

Each registry call stores one evidence row: the registry name, the exact URL called, `retrieved_at` (our clock) and `data_date` (the registry's own date: ARES `datumAktualizace`, KRS `stanZDnia`). A re-ingest keeps the old claims and adds the new retrieval as extra evidence.

## Identity and merging

- Each supported country has a normal form for the registration number: CZ ICO, 8 digits with leading zeros; PL KRS, 10 digits with leading zeros. Spaces, dots, hyphens and the prefixes `CZ` and `KRS` are removed.
- The upsert key is `registration_key`, for example `CZ:00177041`. It is unique. GLEIF ingestion sets it too, but only for countries that have a registry adapter, because a register number in other countries (for example a German `HRB` number without the court) is not unique on its own.
- A registry ingest reuses an entity that has the same key. It also reuses one entity that carries the same normalised number in `registration_id` and has no key yet (data stored before migration 0002). The registry facts then attach to that entity as extra evidence and claims. The entity keeps its GLEIF name and status.
- If several entities carry the number, or only the name is similar, the connector creates a separate registry entity and records an `inference` claim. A human decides about a merge.
- When a registry entity exists and GLEIF later returns a record with the same key, GLEIF ingestion adds the LEI to that entity.

## Risk signals

A registry status of dissolved or ceased creates a `registry_status` risk signal with severity `high`, backed by the registry evidence.

- CZ: the source state of the Register of Persons (`seznamRegistraci.stavZdrojeRos`) is `ZANIKLY` (ceased). `AKTIVNI` is read as active. Any other value is `unknown`. ARES has no top-level `datumZaniku` field in the records read on 2026-12-14.
- PL: the KRS record has no status field. The adapter reports `unknown` and never claims active. It reports dissolved only if section `dzial6` holds a key that contains `likwid`, `upadl` or `wykresl`. These key names were not verified against a real wound-up entity; the test uses an invented entry.

## Personal data

The KRS extract lists natural persons (board members with PESEL numbers). The adapter reads only the company block (name, legal form, address, dates) and stores no natural-person data. ARES also holds sole traders and other natural persons. The CZ adapter refuses a record whose legal-form code marks a natural person (codes 101 to 108, 424, 425, read from the ARES code list) with HTTP 422, stores nothing, and drops such candidates from name search. A company record carries no natural-person data in the fields used.

## What the registry facts do not cover

No ownership percentages, no beneficial owners, no financial data. A registry record shows that a company exists in the register on the data date. It does not show that the company is trading.
