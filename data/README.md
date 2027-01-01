# Local data

Start with the synthetic contract examples. Keep any authorized local samples
in `data/diwan/` and `data/shared_folders/` (both ignored). Keep raw records,
OCR output, extracted text, vector indexes and secrets out of commits.

After review, place only approved, shareable synthetic fixtures in
`data/fixtures/` and document their provenance. Do not force-add ignored files.
Never use live institutional data. CI needs no access to DIWAN or an external model.

## Approved Synthetic Fixtures (`data/fixtures/`)

All files under `data/fixtures/` are **100% synthetic** records authored specifically
for CAVT × 42 MVP development and automated testing. No real CAVT correspondence,
PII, credentials, or confidential data are included.

### Initial Samples (`data/fixtures/initial_samples.json` — Task 02 / Issue #3)

- **Total records (pre-chunking):** 8 synthetic records (`DIWAN`: 4, `SHARED_FOLDERS`: 4)
- **Languages:** Arabic (`ar`: 5) and English (`en`: 3)
- **Scenarios covered:**
  - **Version Lineage & Competing Draft (`PROC-001`):** `DOC-003` (`v2 superseded`),
    `DOC-001` (`v3 approved`, Arabic), `DOC-004` (`v3 approved`, English), and
    `DOC-002` (`v4 draft`, newer date/version than approved).
  - **RBAC Restriction Tiers (`T3`):** `DOC-005` (`manager`, `admin` only) and
    `DOC-006` (`admin` only) for verifying zero leakage to unauthorized roles.
  - **Unknown Status Preservation:** `DOC-007` (`status: "unknown"`).
  - **Classification Guide Excerpt (`T4`):** `DOC-008` (`GUIDE-SEC-2.1`, `GUIDE-SEC-3.2`).

### Ground-Truth QA Cases (`data/fixtures/expected_qa.json`)

Structured evaluation queries paired with user roles, expected authorized document
IDs, and strictly forbidden document IDs for automated `T1`, `T3`, and `T4` checks.

### Validation

Run the automated fixture and fail-closed security tests with:

```sh
.venv/bin/python -m pytest -q tests/ingestion/test_fixtures.py
```

## MVP Target (Task 07 / Issue #8)

For the full MVP, expand the dataset to at least **100 records total** across both
sources before chunking, including Arabic, English, native PDFs, and degraded
scanned Arabic PDFs with documented OCR quality limitations.
