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

### 1. Initial Samples (`data/fixtures/initial_samples.json` — Task 02 / Issue #3)

- **Records (pre-chunking):** 8 synthetic records (`DIWAN`: 4, `SHARED_FOLDERS`: 4)
- **Languages:** Arabic (`ar`: 5), English (`en`: 3)
- **Coverage:** `PROC-001` version lineage (`v2 superseded` < `v3 approved` < competing `v4 draft`),
  multi-tier RBAC (`manager`/`admin` and `admin`-only), `unknown` status preservation, and
  Classification Guide excerpt (`GUIDE-SEC-2.1`, `GUIDE-SEC-3.2`).

### 2. Expanded MVP Corpus (`data/fixtures/mvp_corpus.json` — Task 07 / Issue #8)

Generated deterministically via `src/ingestion/corpus_builder.py` (meets and exceeds the
`>= 100` records pre-chunking MVP baseline):

| Metric | Count |
| --- | --- |
| **Total records (pre-chunking)** | **108** |
| `DIWAN` records | 54 |
| `SHARED_FOLDERS` records | 54 |
| Arabic (`ar`) records | 65 |
| English (`en`) records | 43 |
| Restricted records (excluded from `staff`) | 16 (`manager`/`admin` + `admin`-only) |
| Scanned Arabic OCR records (`ocr_quality` set) | 10 (includes high-confidence `~0.89–0.92` & low-confidence `~0.46–0.52`) |

**Use-case & safeguard coverage inside `mvp_corpus.json`:**
- **UC1 / T1 (`PROC-001`):** `DOC-001` (`v3 approved`, ar), `DOC-004` (`v3 approved`, en),
  `DOC-002` (`v4 draft` competing), `DOC-003` (`v2 superseded`).
- **UC2 / T2 (`PARTNER-X-2026`):** `DOC-009` (approved MoU, 45 seats), `DOC-010` (minutes),
  and intentional contradiction `DOC-011` (early draft stating 30 seats).
- **UC3 / T4 (Filing):** `DOC-008` & `DOC-019` (Classification Guide rules) + `DOC-012`
  (sample training report).
- **UC4 (Pending Follow-ups):** `DOC-013` (confirmed pending calibration follow-up) and
  `DOC-014` (uncertain equipment delivery closure, `status: "unknown"`).
- **T3 (RBAC Zero-Leakage):** `DOC-005`, `DOC-006`, `DOC-017`, `DOC-018` + additional
  department-restricted records across both sources.

### 3. Ground-Truth QA Cases (`data/fixtures/expected_qa.json`)

Structured evaluation queries paired with user roles, expected authorized document
IDs, and strictly forbidden document IDs for automated `T1`, `T2`, `T3`, and `T4` checks.

## Measured Arabic PDF & OCR Benchmark (Observed Evidence)

Evaluated locally with `PyMuPDF 1.28.2` + `Tesseract tessdata_fast (ara+eng)` and
Pillow image preprocessing (`grayscale` + `autocontrast` + `MedianFilter`) via
`src/ingestion/pdf_parser.py` and `src/ingestion/ocr.py` on synthetic Arabic PDFs
(generated reproducibly at test time to avoid committing binary PDFs):

| PDF Sample | Extraction Mode | Observed `ocr_quality` | Low-Quality Flag (`< 0.65`) | Observed CER | Key Observed Behavior / Limitation |
| --- | --- | :---: | :---: | :---: | --- |
| Native Arabic Digital PDF | Native text layer (`used_ocr=False`) | `null` | `False` | `0.0000` | Fast extraction; requires Unicode `NFKC` normalization for Arabic Presentation Forms. |
| Clean Arabic Scan (`160 DPI`) | Tesseract `ara+eng` (`used_ocr=True`) | `0.860` | `False` | `0.0154` (`1.54%`) | Accurate Arabic words; occasional missing space before inline Latin digits (`المتقدم2026`). |
| Degraded Arabic Scan (`85 DPI`, `2.4°` skew, blur, speckle noise) | Tesseract `ara+eng` (`used_ocr=True`) | `0.347` | **`True`** | `0.2000` (`20.0%`) | Real degradation observed: year **`2026` misread as `2926`**, merged words (`ديوانمركزالتدريبالمهني`), and noise artifacts (`'0ا0ا`). Automatically flagged with a manual verification warning. |

### Documented Arabic OCR Limitations & Mitigations
1. **Digit & Date Corruption on Low-DPI Scans:** Low-resolution or noisy scans can alter
   critical numbers/years (`2026` → `2926`). **Mitigation:** `ocr_quality < 0.65` sets
   `low_quality_scan=True` and surfaces a warning so staff verify original DIWAN records.
2. **Word Merging & Skew Sensitivity:** Skewed lines cause Tesseract to drop spaces between
   adjacent Arabic words. **Mitigation:** Dual display/search normalization (`NFKC` + Alef/Yeh/digit
   normalization) improves recall, while `estimate_ocr_quality` penalizes run-on tokens and
   fused Arabic-digit artifacts rather than hiding OCR errors.
3. **PDF Security Limits:** `parse_pdf_pages` enforces strict file size (`25 MiB`), page count
   (`100` pages), and path-traversal guards against malicious PDF inputs.

## Validation Commands

```sh
.venv/bin/python -m pytest -q tests/ingestion/
make check
```
