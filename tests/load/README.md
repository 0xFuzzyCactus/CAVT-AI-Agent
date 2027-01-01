# T6 — Capacity & Concurrency Measurement Report (Task 15 / Issue #16)

- **Owner:** Member B · Hadi (`0xFuzzyCactus`)
- **Reviewer:** Member A · Ahmad (`YAZALAMEEH`)
- **Task / Issue:** Plan Task `15` · GitHub Issue `#16` (`T6 - Measure capacity under concurrent use`)
- **Scope:** Measure **3 simultaneous users** (`staff`, `manager`, `admin`) on **>= 100 synthetic records** across both `DIWAN` and `SHARED_FOLDERS` (Arabic, English, and PDF/OCR), verify RBAC zero-leakage and read-only integrity under concurrency, and separate **observed local measurements** from **estimated live-LLM & monthly cost assumptions**.

---

## 1. Observed Hardware & Runtime Environment

| Parameter | Observed Value |
| --- | --- |
| **Measurement Basis** | **OBSERVED** (local host execution) |
| **Base Commit** | `3472188` (`origin/main`, branch `feat/16-t6-capacity`) |
| **CPU** | `12th Gen Intel(R) Core(TM) i3-1215U` (6 physical cores / **8 logical CPUs**) |
| **RAM** | **7.47 GiB** total |
| **Disk** | **463.2 GiB** NVMe SSD (**376.6 GiB** free) |
| **GPU** | **None (CPU-only)** |
| **OS & Kernel** | `Linux 7.2.15-300.fc45.x86_64` (`x86_64`) |
| **Python & Load Tooling** | Python `3.12.16` · FastAPI + Uvicorn · PostgreSQL/`pgvector` (`pgserver`) · Locust `2.48.0` |

---

## 2. Observed Corpus, PDF/OCR & Index Storage Footprint

All measurements use **100% approved synthetic fixtures** (`data/fixtures/mvp_corpus.json`) plus ephemeral synthetic PDFs generated at test time in a temporary directory (no real CAVT data, no binary PDFs committed to Git):

### 2.1 Corpus & PostgreSQL/`pgvector` Index Size

| Metric | Observed Value |
| --- | --- |
| **Records (pre-chunking)** | **108** (`>= 100` requirement met) |
| **Source Split** | **`DIWAN`: 54** · **`SHARED_FOLDERS`: 54** |
| **Language Split** | **Arabic (`ar`): 67** · **English (`en`): 41** |
| **Status Split** | `approved`: 58 · `draft`: 18 · `superseded`: 15 · `unknown`: 17 |
| **RBAC Restrictions** | **17 restricted records** (10 `manager`/`admin` + 7 `admin`-only; 91 visible to `staff`) |
| **OCR-Scored Records** | **11** scanned Arabic records (`ocr_quality` range `0.46–0.92`) |
| **Chunks (post-chunking)** | **108** (`max_chars=600`, `overlap_chars=100`) |
| **Embedding Dimensions** | **`768`** (float32, L2-normalized; aligned with `gemini-embedding-001`) |
| **Raw Fixture JSON Size** | **80,451 B** (`78.6 KiB`) · SHA-256 `607a12f38b41328f…9713e97` |
| **Raw Vector Payload (`108 × 768 × 4 B`)** | **331,776 B** (`324.0 KiB`) |
| **PostgreSQL Table Heap (`pg_relation_size`)** | **114,688 B** (`112 KiB`) |
| **PostgreSQL Indexes (`pg_indexes_size`)** | **73,728 B** (`72 KiB` — PK + GIN `access_roles` + 2 B-trees) |
| **PostgreSQL Total Relation (`pg_total_relation_size`)** | **696,320 B** (`680 KiB` — heap + TOAST vector storage + indexes) |
| **PostgreSQL Database (`pg_database_size('cavt')`)** | **8,483,299 B** (`8.09 MiB`) |
| **Index Build Elapsed Time (`rebuild_pgvector_index`)** | **178.02 ms** (offline deterministic `HashEmbeddingProvider` 768d) |
| **Local Tesseract OCR Models (`.local/tessdata`)** | **5,545,144 B** (`5.29 MiB`, `ara` + `eng` `tessdata_fast`) |

### 2.2 Live PDF Parsing & Arabic Tesseract OCR Ingestion (CPU-Only)

| Synthetic PDF Sample | File Size | Pages | OCR Used | `ocr_quality` | Low-Quality Flag | Observed Parse Time |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Native bilingual digital PDF (EN + AR) | `278.2 KiB` (`284,895 B`) | 2 | No | `null` | `False` | **13.07 ms** (~6.5 ms/page) |
| Clean Arabic scanned PDF (`160 DPI`) | `2.53 MiB` (`2,650,904 B`) | 1 | Yes (`ara+eng`) | `0.860` | `False` | **764.24 ms** |
| Degraded Arabic scanned PDF (`85 DPI`, skew/noise) | `734.6 KiB` (`752,273 B`) | 1 | Yes (`ara+eng`) | `0.347` | **`True`** | **1,126.97 ms** |

> **Operational takeaway:** Native digital PDF parsing is negligible (~7 ms/page), whereas CPU-only Tesseract Arabic OCR requires ~0.8–1.1 s per scanned page. Bulk OCR ingestion must run as background/batch indexing jobs rather than blocking interactive user queries.

---

## 3. Observed 3-Simultaneous-User Capacity Results

### 3.1 Live HTTP Load Tests via Locust (3 Distinct Concurrent Roles)

Executed via `.venv/bin/python -m tests.load.benchmark --duration 20 --pg-queries 50` using a real Uvicorn loopback server (`tests/load/server.py`) and a separate Locust subprocess (`tests/load/locustfile.py`, `-u 3 -r 3 --run-time 20s`, `fixed_count = 1` per role: 1 `staff`, 1 `manager`, 1 `admin`, think time `50–150 ms`).

Every workload mixes bilingual Arabic & English `POST /query` calls (T1 procurement, T2 Partner X, T4 filing, UC4 follow-ups, OCR-degraded records, unanswerable abstention, and restricted probes), authorized & denied `GET /documents/{id}` calls, and `POST /reviews` / `GET /reviews/audit` checks.

| Run Profile | Cache Mode | Total Reqs (staff / mgr / admin) | Failures | RBAC Leaks | RPS | Avg (ms) | p50 (ms) | p95 (ms) | p99 (ms) | Max (ms) | Server Peak RSS | Fixture SHA-256 Unchanged |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Run A — Uncached Stress** | Disabled (`max=0`) | **453** (`150 / 152 / 151`) | **0** | **0** | **24.17** | **24.79** | **23.0** | **50.0** | **86.0** | **167.20** | `94.01 MiB` | **`True`** |
| **Run B — Realistic Mixed** | Bounded LRU (`max=512`) | **491** (`166 / 162 / 163`) | **0** | **0** | **26.19** | **12.41** | **10.0** | **24.0** | **58.0** | **84.14** | `93.54 MiB` | **`True`** |

#### Per-Endpoint Breakdown — Run A (Uncached, `max_cache_entries=0`, 20s)

| Endpoint & Role | Requests | Failures | Avg (ms) | p50 (ms) | p95 (ms) | Max (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `POST /query [staff]` | 92 | 0 | 32.05 | 25.0 | 69.0 | 109.09 |
| `POST /query [manager]` | 84 | 0 | 31.07 | 26.0 | 59.0 | 86.29 |
| `POST /query [admin]` | 92 | 0 | 31.92 | 27.0 | 53.0 | 167.20 |
| `GET /documents/{id} [authorized:staff/mgr/admin]` | 70 | 0 | 13.86–15.81 | 12.0–14.0 | 22.0–39.0 | 39.14 |
| `GET /documents/{id} [denied-404:staff/mgr]` | 45 | 0 | 13.69–15.21 | 12.0–13.0 | 24.0–29.0 | 29.03 |
| `POST /reviews [manager/admin]` | 24 | 0 | 13.05–13.51 | 13.0 | 13.0–20.0 | 26.98 |
| `GET /reviews/audit [manager/admin]` | 33 | 0 | 17.04–19.98 | 16.0–18.0 | 26.0–47.0 | 47.09 |
| `GET /reviews/audit [denied-403:staff]` | 13 | 0 | 10.27 | 7.0 | 23.0 | 23.32 |

#### Per-Endpoint Breakdown — Run B (Realistic Mixed, Bounded LRU `max=512`, 20s)

| Endpoint & Role | Requests | Failures | Avg (ms) | p50 (ms) | p95 (ms) | Max (ms) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `POST /query [staff]` | 85 | 0 | 11.75 | 9.0 | 27.0 | 84.14 |
| `POST /query [manager]` | 81 | 0 | 10.29 | 9.0 | 24.0 | 47.38 |
| `POST /query [admin]` | 102 | 0 | 10.52 | 9.0 | 23.0 | 77.43 |
| `GET /documents/{id} [authorized:staff/mgr/admin]` | 89 | 0 | 14.64–15.42 | 12.0–14.0 | 23.0–31.0 | 79.81 |
| `GET /documents/{id} [denied-404:staff/mgr]` | 60 | 0 | 11.54–13.02 | 11.0–12.0 | 18.0–19.0 | 23.46 |
| `POST /reviews [manager/admin]` | 34 | 0 | 12.83–18.18 | 12.0–15.0 | 23.0–68.0 | 68.99 |
| `GET /reviews/audit [manager/admin]` | 26 | 0 | 16.63–17.94 | 16.0–18.0 | 22.0–28.0 | 28.45 |
| `GET /reviews/audit [denied-403:staff]` | 14 | 0 | 8.97 | 9.0 | 13.0 | 13.75 |

### 3.2 Live PostgreSQL/`pgvector` 3-Concurrent-Session RBAC Search

Three simultaneous least-privilege `cavt_app` (`NOSUPERUSER`, `SELECT`-only) sessions (`staff`, `manager`, `admin`) synchronized behind a barrier executing `WHERE access_roles && %s::text[] ORDER BY embedding <=> %s::vector LIMIT 5` over the 108-chunk `vector(768)` index (`150` queries total = `50` per user):

| Metric | Observed Value |
| --- | --- |
| **Concurrent DB Sessions** | **3** (`staff`, `manager`, `admin` via `cavt_app`) |
| **Total Queries** | **150** in `0.166 s` |
| **Throughput** | **903.82 QPS** |
| **Latency (avg / p50 / p95 / p99 / max)** | **2.66 ms** / **2.76 ms** / **3.81 ms** / **4.71 ms** / **7.26 ms** |
| **RBAC Row Violations** | **0** |

---

## 4. Estimated Live-LLM Latency & Cost Assumptions (NOT Observed Locally)

> **Transparency note (per `AGENTS.md`):** The latencies in Section 3 measure the local offline FastAPI + RBAC + `pgvector` + OCR stack without external API credentials (`GEMINI_API_KEY` unset in CI). The figures below are **planning assumptions / estimates** — not local measurements. The full itemized monthly cost sheet, storage growth model, backup plan, and scaling architecture follow in **Issue `#17` (`docs/capacity-costs.md`)**.

| Dimension | Category | Estimate / Assumption |
| :--- | :--- | :--- |
| **Live Embedding Call (`gemini-embedding-001`, 768d)** | **ESTIMATED** | ~120–350 ms per query over WAN (document embeddings cached by `content_hash`) |
| **Live Generation Call (`gemini-helium`, `thinking_level="low"`)** | **ESTIMATED** | ~1,200–3,500 ms per query (~2,200 input tokens + ~400 output tokens) |
| **End-to-End Live Query Latency (p50)** | **ESTIMATED** | **1.5–4.0 s** (local RBAC + `pgvector` overhead is `< 30 ms`, <2% of total latency) |
| **Pilot Usage Assumption** | **ASSUMPTION** | 3 concurrent active users (~15–25 CAVT staff), ~3,000 queries/month, scaling from 108 to ~5,000 records in Year 1 |
| **Hosting VM (CPU-only)** | **ESTIMATED** | `$25–$60 / month` (2–4 vCPU, 4–8 GB RAM, 50 GB SSD running FastAPI + Streamlit + PostgreSQL/`pgvector`) |
| **Gemini API Inference + Embeddings** | **ESTIMATED** | `$5–$25 / month` (subject to published Google AI / Vertex AI pricing and pilot volume) |
| **OCR Engine (`Tesseract` + `PyMuPDF`)** | **OBSERVED / $0 LICENSE** | `$0 / month` open-source on host CPU (optional cloud Vision OCR upgrade evaluated in Month 2) |
| **Core Software Licenses** | **OBSERVED / $0 LICENSE** | `$0 / month` (Python, FastAPI, Streamlit, PostgreSQL, `pgvector`, Locust, Tesseract) |

---

## 5. Reproducing T6 Locally

```sh
# 1. Automated T6 verification tests (runs inside `make check`, ~11s)
.venv/bin/python -m pytest -v tests/load/test_t6_capacity.py

# 2. Full T6 capacity benchmark report (hardware, 108-doc corpus, PDF/OCR, pgvector, 2× Locust runs)
.venv/bin/python -m tests.load.benchmark --duration 20 --pg-queries 50

# 3. Full repository check and live smoke test
make check
make smoke
```
