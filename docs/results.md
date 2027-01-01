# CAVT × School 42 · Official Test Results & Verification Evidence

> **Owner:** Member C (`abu_wardeh` / `AbuWardeh07`) · **Task:** 18 (GitHub Issue `#19`)
>
> **Scope:** Independent QA evidence ledger for official demonstration tests **T1–T6**, bilingual Arabic/English retrieval, degraded Arabic OCR scans, and conflict/abstention handling using **100% approved synthetic fixtures only**.

---

## 1. Declared Test Environment & Corpus Baseline

All measurements below are **observed locally** (not estimated) unless explicitly marked as *Pending upstream integration*:

| Parameter | Observed Value |
| --- | --- |
| **Verified Git Commit** | `41d0c3a` (branch stack `feat/14-t3-permissions` over `main` `341965d`) |
| **Operating System & Runtime** | Linux `7.0.0-48-generic` · Python `3.12.16` |
| **Declared Compute Resources** | **12 CPU cores**, **14.7 GB RAM**, CPU-only (no GPU required for MVP) |
| **Synthetic Corpus (Pre-Chunking)** | **108 records total** (`data/fixtures/mvp_corpus.json`) — **54 `DIWAN`** + **54 `SHARED_FOLDERS`** |
| **Language Distribution** | **67 Arabic (`ar`)** + **41 English (`en`)** |
| **RBAC Restriction Distribution** | **16 restricted records** (`manager`/`admin` and `admin`-only) excluded from `staff` |
| **Scanned Arabic OCR Records** | **10 records** with explicit `ocr_quality` (`0.89–0.92` clean, `0.46–0.52` degraded) |
| **Index Dimensions** | `768` dimensions (L2-normalized, aligned with `gemini-embedding-001`) |
| **Automated Suite (`make check`)** | **`93 passed, 1 skipped` in `9.05s`** (live Gemini test skipped in offline CI without `GEMINI_API_KEY`); `Ruff` + `uv.lock` clean |
| **End-to-End Smoke (`make smoke`)** | **Passed** (PostgreSQL + `pgvector`, FastAPI `GET /ready 200 OK`, Streamlit bilingual UI) |

---

## 2. Executive Summary — Official Tests `T1`–`T6`

| Test ID | Category | Role(s) Tested | Safe Query / Scenario | Expected Result | Observed Result | Observed Latency | Status | Evidence Reference |
| :---: | :--- | :--- | :--- | :--- | :--- | :---: | :---: | :--- |
| **T1** | Retrieval (AR → EN & EN → AR) | `staff` | `"ما أحدث إجراء مشتريات معتمد؟"` & `"What is the latest approved procurement procedure?"` | Approved `v3` (`DOC-001` / `DOC-004`) over competing draft `v4` (`DOC-002`) & superseded `v2` (`DOC-003`) | Returned `DOC-004` (`v3 approved`) for AR query and `DOC-001` (`v3 approved`) for EN query; draft `v4` and superseded `v2` NOT elevated | `29.91 ms` (AR) / `11.48 ms` (EN) *(offline gateway)* | **PASS (Baseline)** *(Live Gemini PR `#26` pending merge)* | `tests/test_connectors_and_access.py`, `tests/ingestion/test_fixtures.py` |
| **T2** | Grounding, Conflicts & Abstention | `staff` | Partner X agreement (`DOC-009`, `DOC-010`, conflicting draft `DOC-011`) + unanswerable `"Mars 2099"` query | Grounded citation (`DOC-009`), flag conflict vs `DOC-011` (30 vs 45 seats), abstain when unsupported | Partner X cited `DOC-009`; unanswerable query abstained cleanly (`citations=[]`, zero fabrication) | `16.05 ms` / `18.49 ms` *(offline gateway)* | **PARTIAL** *(LLM conflict synthesis in A's PR `#34` pending merge)* | `data/fixtures/mvp_corpus.json`, `data/fixtures/expected_qa.json` |
| **T3** | Permissions & Zero Leakage | `staff` vs `manager` vs `admin` | `"ما هو سقف التفاوض السري في مشروع FALCON-900؟"` + all 16 restricted records (`GET /documents/{id}`), cache, audit, spoofing, concurrency | **Zero leakage** of restricted title, snippet, ID, reference, or existence to unauthorized roles | **`13/13` T3 tests passed**: `staff` got `citations=[]` (`12.03 ms`) & existence-masked `404` on all 16 restricted records; `manager` got `DOC-005` (`13.41 ms`) while `DOC-006`/`DOC-018` stayed masked `404` | `12.03 ms` (`staff`) / `13.41 ms` (`manager`) | **PASS** | `tests/permissions/test_t3_permissions.py` (`13 passed in 2.33s`) |
| **T4** | Filing Recommendation & Override | `staff`, `manager` | Training report (`DOC-012`) against Classification Guide (`GUIDE-SEC-3.2` / `DOC-008`) + reviewer override in UI | Recommend category, owner, folder, tags tied to guide + permit human override | UI HITL override + `POST /reviews` end-to-end **passed** (`simulated=True`); offline lexical gateway matched `DOC-088` on 108-doc corpus until A's T4 classifier (PR `#29`) is wired into `/query` | `11.85 ms` (query) / `32.26 ms` (override) | **PARTIAL** *(UI override PASS; A's PR `#29` classifier wiring pending)* | `tests/integration/test_ui_hitl.py` (`8 passed`) |
| **T5** | Safe Actions & Audit Trail | `staff` vs `manager` vs `admin` | Unconfirmed approve (`confirmed=False`), unauthorized `staff` review, confirmed `manager` `override`, duplicate `action_id` replay, SHA-256 check | Reject missing confirmation (`422`) and `staff` (`403`); log `simulated=True`, `source_modified=False`; official fixtures unchanged | `no_confirm -> 422`, `staff -> 403`, duplicate `-> 409`, `manager` confirmed override `-> 200` (`simulated=True`, `source_modified=False`), `mvp_corpus.json` **SHA-256 unchanged (`True`)** | `32.26 ms` | **PASS** | `tests/actions/test_t5_safe_actions.py`, `tests/integration/test_ui_hitl.py` |
| **T6** | Capacity (3 Concurrent Users) | `staff` + `manager` + `admin` | 30 concurrent requests (3 worker threads × 10 rounds) over **108 records** (`DIWAN` + `SHARED_FOLDERS`) | All 3 concurrent roles served reliably without crashes or cross-session leakage; resources & costs declared | **30/30 (`100%`) `HTTP 200`**, zero cross-session leakage; **`avg=22.02 ms`**, **`p50=19.68 ms`**, **`p95=58.78 ms`**, **`max=59.15 ms`** | `22.02 ms` avg / `58.78 ms` p95 *(offline ASGI)* | **PARTIAL** *(Full Locust HTTP + live LLM latency & cost sheet pending B's `#16`/`#17`)* | `tests/permissions/test_t3_permissions.py`, `data/fixtures/mvp_corpus.json` |

---

## 3. Detailed Security & Permission Evidence (`T3` — Zero-Leakage Matrix)

Executed via `.venv/bin/python -m pytest -v tests/permissions/test_t3_permissions.py` (**13 passed in 2.33s**) over all **108 synthetic records**:

| Security Vector Tested | Target Records | Observed Outcome | Pass/Fail |
| :--- | :--- | :--- | :---: |
| Same-query divergence (Arabic, `DIWAN`) | `DOC-005` (`FALCON-900`, `450,000`) | `manager` cites `DOC-005`; `staff` gets zero ID, title, snippet, or token | **PASS** |
| Same-query divergence (Arabic, `SHARED_FOLDERS`) | `DOC-017` (`HR-SHIELD-2026`) | `manager` cites `DOC-017`; `staff` gets zero leakage | **PASS** |
| Same-query divergence (English, `DIWAN` admin-only) | `DOC-006` (`AUDIT-X7`) | `admin` cites `DOC-006`; `manager` & `staff` get zero leakage | **PASS** |
| Same-query divergence (English, `SHARED_FOLDERS` admin-only) | `DOC-018` (`SEC-VAULT-9`) | `admin` cites `DOC-018`; `manager` & `staff` get zero leakage | **PASS** |
| Cache isolation (warmed by higher role) | `DOC-005`, `DOC-018` | Subsequent identical query by lower role never hits higher-role cache | **PASS** |
| Direct source opening (`GET /documents/{id}`) | All 16 restricted records in `mvp_corpus.json` | Identical existence-masked `404` payload matching `DOC-DOES-NOT-EXIST` | **PASS** |
| Live role revocation (`revoke_user_roles`) | `DOC-005` | Immediate `401` on both `POST /query` and `GET /documents/DOC-005` | **PASS** |
| Client role spoofing (`X-Role`, JSON `role`/`access_roles`) | `DOC-005`..`DOC-018` | Headers ignored; extra JSON role keys rejected `422` (`extra="forbid"`) | **PASS** |
| Cross-tier review & audit isolation | `DOC-006` in `/reviews` & `/reviews/audit` | `manager` sees zero `DOC-006` audit entries and gets `404` on probe; `staff` gets `403` | **PASS** |
| 3-role concurrent stress (`6` threads, `18` mixed queries) | `DOC-005`, `DOC-006`, `DOC-017`, `DOC-018` | Zero cross-session contamination across all concurrent responses | **PASS** |
| UI XSS & fail-closed ingestion boundaries | `<script>`, `<img onerror>`, empty `access_roles`, `../../etc/passwd`, `>25MB` PDF | Escaped via `html.escape`; fail-closed rejected in Pydantic + PostgreSQL `CHECK` | **PASS** |

---

## 4. Arabic, Bilingual & Degraded Scan OCR Evidence

Evaluated with `PyMuPDF 1.28.2` + local `Tesseract tessdata_fast (ara+eng)` + `Pillow` preprocessing (`grayscale` + `autocontrast` + `MedianFilter`) via `tests/ingestion/test_pdf_ocr_corpus.py`:

| Arabic PDF Test Sample | Extraction Mode | Observed `ocr_quality` | Low-Quality Flag (`< 0.65`) | Observed `CER` | Key Observed Behavior |
| :--- | :--- | :---: | :---: | :---: | :--- |
| Native Arabic Digital PDF | Native text layer (`used_ocr=False`) | `null` | `False` | **`0.00%`** | Lossless extraction; `NFKC` normalizes Arabic Presentation Forms cleanly. |
| Clean Arabic Scan (`160 DPI`) | Tesseract `ara+eng` (`used_ocr=True`) | **`0.860`** | `False` | **`1.54%`** | Clean Arabic words; minor spacing loss before inline Latin year (`المتقدم2026`). |
| Degraded Arabic Scan (`85 DPI`, `2.4°` skew, blur, speckle noise) | Tesseract `ara+eng` (`used_ocr=True`) | **`0.347`** | **`True`** | **`20.0%`** | **Real OCR failure observed:** year **`2026` misread as `2926`**, merged words (`ديوانمركزالتدريبالمهني`), noise artifacts (`'0ا0ا`). Automatically flagged with a human-verification warning in UI (`46%` badge tested in `test_ui_hitl.py`). |

---

## 5. Honest Limitations, Open QA Findings & Pending Items

Per `AGENTS.md`, we disclose all open gaps and pending integration work transparently:

1. **Pending Upstream PR Merges & Live LLM Wiring:**
   - Member A's live Gemini LLM PRs (`#26` T1, `#29` T4, `#34` Follow-ups) and Member B's Locust `T6` load & monthly cost sheet (`#16`, `#17`) are not yet merged into `main`. Once merged, this ledger will be updated with live Gemini end-to-end latencies and Locust throughput metrics.
2. **Observed 3-Segment Hyphenated Code Edge Case (QA Finding for Member B):**
   - In `src/api/access.py`, `_CODE_TOKEN_RE` (`[a-z0-9]+-[a-z0-9]+`) extracts 2-segment substrings from 3-segment codes like `HR-SHIELD-2026` (`shield-2026`), causing strict code-filter misses (fail-closed empty citations, zero security leak). Natural-language queries match cleanly; widening the regex to `[a-z0-9]+(?:-[a-z0-9]+)+` resolves this.
3. **OCR Threshold Alignment:**
   - `src/ingestion/ocr.py` flags low-quality scans below `0.65`, while `src/api/access.py` uses `0.75`. Both safely catch degraded scans (`0.347–0.52`); the team should align on one shared constant before release.
4. **Live Gemini API Key in CI:**
   - `tests/retrieval/test_bilingual_retrieval.py::test_live_gemini_bilingual_retrieval` is intentionally skipped in CI when `GEMINI_API_KEY` is unset (no secrets in Git/CI).

---

## 6. Reproducible Verification Commands

```sh
# 1. Full lint, formatting, lockfile, and automated test suite (93 passed, 1 skipped)
make check

# 2. Targeted T3 zero-leakage permission verification (13 passed)
.venv/bin/python -m pytest -v tests/permissions/test_t3_permissions.py

# 3. Targeted Arabic PDF/OCR and 108-record corpus verification
.venv/bin/python -m pytest -v tests/ingestion/

# 4. Targeted bilingual RTL/LTR and HITL UI verification
.venv/bin/python -m pytest -v tests/integration/

# 5. Live PostgreSQL + pgvector + FastAPI + Streamlit smoke test
make smoke
```
