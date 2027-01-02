# CAVT × School 42 · Technical Capacity Sheet & Monthly Operating Costs

- **Owner:** Member B · Hadi (`0xFuzzyCactus`, branch `hadi`)
- **Reviewer:** Member C · abu_wardeh (`AbuWardeh07`)
- **Plan Task / GitHub Issue:** Plan Task `16` · [Issue `#17`](https://github.com/0xFuzzyCactus/CAVT-AI-Agent/issues/17) (depends on [Issue `#16`](https://github.com/0xFuzzyCactus/CAVT-AI-Agent/issues/16) / Draft [PR `#38`](https://github.com/0xFuzzyCactus/CAVT-AI-Agent/pull/38))
- **Companion Documents:** [System Architecture & Data Flow](architecture.md) · [Test Results](results.md) · [Six-Month Roadmap](roadmap.md) · [Data Policy & OCR Benchmark](../data/README.md)

> **Evidence Transparency Policy (per [AGENTS.md](../AGENTS.md)):** Every figure in this sheet is explicitly labeled:
> - **`OBSERVED`** — measured directly on local hardware at clean commit [`4cda4c0`](https://github.com/0xFuzzyCactus/CAVT-AI-Agent/commit/4cda4c0ce234032b1ca1155b3d2e17484f5de6c1) (`git_dirty: false`, recorded in [`tests/load/README.md` (PR `#38`)](https://github.com/0xFuzzyCactus/CAVT-AI-Agent/blob/f13a27557ff365027a8401f5549259089d22dc27/tests/load/README.md) over `origin/main` `3472188`) or verified directly against repository artifacts.
> - **`ESTIMATED`** — analytical projection (live WAN LLM latency, multi-year storage/index growth, cloud VM/API monthly costs).
> - **`ASSUMPTION`** — declared operational workload, document growth rate, or unit-price planning input.

---

## 1. Hardware & Compute Specifications (CPU, RAM, GPU, Disk)

### 1.1 Observed MVP Test Host (`OBSERVED` · Commit `4cda4c0`)

| Resource | Classification | Value | Operational Notes |
| :--- | :---: | :--- | :--- |
| **CPU** | `OBSERVED` | `12th Gen Intel(R) Core(TM) i3-1215U` (6 physical cores / **8 logical CPUs**) | Handled Uvicorn API, Locust load driver, PostgreSQL 16.2/`pgvector`, and CPU Tesseract OCR concurrently. |
| **RAM** | `OBSERVED` | **7.47 GiB** total host RAM | FastAPI + Uvicorn server Peak RSS observed at **`93.91 MiB`** (uncached) / **`93.79 MiB`** (bounded LRU `max=512`). |
| **GPU** | `OBSERVED` | **None (CPU-only — not used for MVP)** | Zero GPU/VRAM required because LLM generation (`gemini-helium`) and embeddings (`gemini-embedding-001`) execute via API and local OCR uses CPU `Tesseract tessdata_fast`. |
| **Storage / Disk** | `OBSERVED` | **463.2 GiB** NVMe SSD (**376.6 GiB** free) | Total MVP PostgreSQL DB is `8.09 MiB` + `5.29 MiB` local Tesseract models. |
| **OS & Runtime** | `OBSERVED` | `Linux 7.2.15-300.fc45.x86_64` (`x86_64`), Python `3.12.16` | FastAPI `0.168.5`, Uvicorn `0.58.0`, PostgreSQL `16.2` + `pgvector` server extension `0.6.2` (`pgserver==0.1.4`), `pgvector==0.5.1` Python client, Locust `2.48.0`. |

### 1.2 Target Deployment Compute Tiers (`ESTIMATED`)

| Tier & Target Workload | Classification | vCPU | RAM | Disk (SSD) | GPU | Deployment Shape |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Tier 1 · CAVT Pilot** (`3–10` concurrent users, `<= 5,000` docs / `20,000` chunks) | `ESTIMATED` | 2–4 vCPU | 4–8 GiB | 50 GB NVMe | None (API) | Single hardened Linux VM running Docker Compose (`api`, `ui`, `db`) + off-host encrypted backups. |
| **Tier 2 · Departmental Production** (`10–25` concurrent users, `<= 25,000` docs / `100,000` chunks) | `ESTIMATED` | 4 vCPU app + 4 vCPU DB | 8 GiB app + 8–16 GiB DB | 150 GB SSD | None (Vertex AI / API) | Multi-worker FastAPI + Streamlit + Redis cache + managed PostgreSQL 16+/`pgvector >= 0.8` with PITR WAL + background OCR worker. |
| **Tier 3 · On-Premise Self-Hosted Alternative** *(only if CAVT InfoSec forbids external LLM APIs)* | `ESTIMATED` | 8–16 vCPU | 32–64 GiB | 300+ GB NVMe | 1–2× 24–48 GB VRAM (e.g., L4/L40S) | Same application/DB stack with `LLMProvider`/`EmbeddingProvider` pointed at local vLLM/TGI open-weight models. |

---

## 2. Observed 3-Simultaneous-User Response Times & Workload (`T6`)

All observed capacity measurements below were captured on clean commit [`4cda4c0`](https://github.com/0xFuzzyCactus/CAVT-AI-Agent/commit/4cda4c0ce234032b1ca1155b3d2e17484f5de6c1) (recorded in [`tests/load/README.md` (PR `#38`)](https://github.com/0xFuzzyCactus/CAVT-AI-Agent/blob/f13a27557ff365027a8401f5549259089d22dc27/tests/load/README.md), pending merge of Issue `#16`).

### 2.1 Measured Corpus & Workload Profile (`OBSERVED`)

- **Pre-Chunking Corpus (`data/fixtures/mvp_corpus.json`):** **`108` approved synthetic records** (`>= 100` requirement met) — **`54` `DIWAN`** + **`54` `SHARED_FOLDERS`**; **`67` Arabic (`ar`)** + **`41` English (`en`)**; status split `58` approved, `18` draft, `15` superseded, `17` unknown; **`17` restricted records** (`10` `manager`/`admin` + `7` `admin`-only; `91` visible to `staff`); **`11` OCR-scored Arabic records** (`ocr_quality` `0.46–0.92`), supplemented by ephemeral native digital and scanned Arabic PDFs at test time.
- **Locust Concurrency Workload:** **3 simultaneous authenticated sessions** (`1 staff`, `1 manager`, `1 admin`, `-u 3 -r 3 --run-time 20s`, think time `50–150 ms`) hitting a live loopback Uvicorn FastAPI server. Every run mixes bilingual AR/EN `POST /query` calls (T1 procurement, T2 Partner X, T4 filing, UC4 follow-ups, degraded-OCR records, unanswerable abstention, restricted probes), authorized and denied `GET /documents/{id}` opens, authorized and denied `POST /reviews` submissions, and `GET /reviews/audit` reads, continuously asserting zero RBAC leakage across all 17 restricted IDs, titles, references, snippets, confidential markers, and `access_roles`.

### 2.2 Live 3-User HTTP Load Results (`OBSERVED` · Commit `4cda4c0`)

| Run Profile | Cache Mode | Total Requests (`staff / mgr / admin`) | Failures | RBAC Leaks | Throughput | Avg | p50 | p95 | p99 | Max | Server Peak RSS | Fixture SHA-256 Unchanged |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Run A · Uncached Stress** | Disabled (`max=0`) | **430** (`142 / 148 / 140`) | **0** | **0** | **23.00 RPS** | `29.09 ms` | `27.0 ms` | `60.0 ms` | `91.0 ms` | `107.84 ms` | `93.91 MiB` | **`True`** |
| **Run B · Realistic Mixed** | Bounded LRU (`max=512`) | **504** (`164 / 175 / 165`) | **0** | **0** | **27.18 RPS** | `13.44 ms` | `10.0 ms` | `27.0 ms` | `72.0 ms` | `88.63 ms` | `93.79 MiB` | **`True`** |

#### Per-Endpoint Latency Summary (`OBSERVED`)

| Endpoint Group | Run A Uncached (p50 / p95 / Max) | Run B Bounded LRU (p50 / p95 / Max) |
| :--- | :---: | :---: |
| `POST /query` (`staff`, `manager`, `admin`) | `29.0–34.0 ms` / `64.0–67.0 ms` / `107.84 ms` | `8.0–9.0 ms` / `18.0–30.0 ms` / `88.63 ms` |
| `GET /documents/{id}` (authorized) | `17.0–32.0 ms` / `50.0–60.0 ms` / `106.70 ms` | `15.0–16.0 ms` / `21.0–29.0 ms` / `75.71 ms` |
| `GET /documents/{id}` (denied existence-masked `404`) | `13.0–14.0 ms` / `44.0–90.0 ms` / `90.58 ms` | `13.0 ms` / `21.0–25.0 ms` / `25.36 ms` |
| `POST /reviews` (authorized `manager`/`admin`) | `15.0–20.0 ms` / `45.0–61.0 ms` / `61.89 ms` | `13.0–17.0 ms` / `35.0–43.0 ms` / `43.16 ms` |
| `POST /reviews` (denied `403` staff / `404` mgr cross-tier) | `9.0–14.0 ms` / `12.0–73.0 ms` / `73.22 ms` | `9.0–12.0 ms` / `13.0–14.0 ms` / `14.89 ms` |
| `GET /reviews/audit` (authorized `manager`/`admin`) | `17.0–20.0 ms` / `26.0–36.0 ms` / `36.06 ms` | `20.0–23.0 ms` / `39.0–46.0 ms` / `46.52 ms` |
| `GET /reviews/audit` (denied `403` `staff`) | `9.0 ms` / `27.0 ms` / `27.70 ms` | `9.0 ms` / `10.0 ms` / `10.51 ms` |

### 2.3 Concurrent PostgreSQL/`pgvector` RBAC Vector Search (`OBSERVED` · Commit `4cda4c0`)

Three synchronized least-privilege `cavt_app` (`NOSUPERUSER`, `SELECT`-only) connections executing `WHERE access_roles && %s::text[] ORDER BY embedding <=> %s::vector LIMIT 5` across the `108`-chunk `vector(768)` index (`150` queries total = `50` per role):

| Metric | Classification | Value |
| :--- | :---: | :--- |
| **Concurrent DB Sessions** | `OBSERVED` | **3** (`staff`, `manager`, `admin` via `cavt_app`) |
| **Total Queries / Rows / Wall Time** | `OBSERVED` | **150 queries** (`750` rows, min `5` rows/query) in **`0.172 s`** |
| **Throughput** | `OBSERVED` | **`870.67 QPS`** |
| **Latency (avg / p50 / p95 / p99 / max)** | `OBSERVED` | **`2.81 ms`** / **`2.95 ms`** / **`4.14 ms`** / **`6.58 ms`** / **`8.25 ms`** |
| **RBAC Row Violations / Role Divergence** | `OBSERVED` | **`0` violations** · **`rbac_divergence_verified = True`** |

### 2.4 PDF Parsing, CPU Arabic OCR & Index Build Latency (`OBSERVED` · Commit `4cda4c0`)

| Pipeline Step | Classification | Observed Latency / Throughput | Quality / Safeguard Output |
| :--- | :---: | :--- | :--- |
| Native digital bilingual PDF (`2` pages, `278.2 KiB`) | `OBSERVED` | **`13.47 ms`** (~`6.7 ms/page`) | `used_ocr=False`, `ocr_quality=null` (`0.00% CER` in [data/README.md](../data/README.md)) |
| Clean Arabic scanned PDF (`160 DPI`, `1` page, `2.53 MiB`) | `OBSERVED` | **`868.24 ms`** (~`4,146 pages/hr` per core) | `used_ocr=True`, `ocr_quality=0.860`, `low_quality_scan=False` (`1.54% CER` in [results.md](results.md)) |
| Degraded Arabic scanned PDF (`85 DPI`, skew/noise, `1` page, `734.6 KiB`) | `OBSERVED` | **`1,225.92 ms`** (~`2,937 pages/hr` per core) | `used_ocr=True`, `ocr_quality=0.347`, **`low_quality_scan=True`** (`20.0% CER` in [results.md](results.md)) |
| `rebuild_pgvector_index` (`108` chunks, offline 768d hash) | `OBSERVED` | **`213.84 ms`** | Idempotent upsert + `GIN(access_roles)` + B-tree indexes |
| Batch OCR pool (`4` CPU workers @ ~`1.0 s/page` avg) | `ESTIMATED` | ~**`14,400 scanned pages/hr`** | Must execute asynchronously offline — never inside `POST /query`. |

### 2.5 Projected End-to-End Live-LLM Query Latency (`ESTIMATED`, NOT Observed Locally)

Because CI runs without `GEMINI_API_KEY`, the live WAN inference component is separated explicitly from local observed measurements:

| Stage in Live `POST /query` | Classification | Typical Latency | Notes |
| :--- | :---: | :---: | :--- |
| Local FastAPI auth + RBAC + `pgvector` search + reranking | `OBSERVED` | `< 30 ms` (`< 2%` of total) | `2.95 ms` p50 `pgvector` + `< 1 ms` reranker + API validation. |
| Query embedding (`gemini-embedding-001`, 768d over WAN) | `ESTIMATED` | `120–350 ms` | Skipped on identical `(user_id, roles, epoch)` cache hits. |
| Grounded generation (`gemini-helium`, `thinking_level="low"`) | `ESTIMATED` | `1,200–3,500 ms` | ~`2,200` input tokens + ~`400–600` output/thinking tokens, structured JSON. |
| **Combined Live End-to-End Latency (p50, uncached)** | `ESTIMATED` | **`1.5–4.0 s`** | Repeat authorized queries served from scoped cache in **`< 15 ms`**. |

---

## 3. Storage Footprint, Index Sizing & Growth Projections

### 3.1 Observed MVP Storage Baseline (`OBSERVED` · Commit `4cda4c0`)

| Storage Component | Classification | Observed Size | Notes |
| :--- | :---: | :---: | :--- |
| Raw synthetic corpus JSON (`108` records) | `OBSERVED` | `80,451 B` (`78.6 KiB`) | Authoritative files stay in DIWAN / Shared Folders — never duplicated in DB. |
| Raw 768-dim float32 vector payload (`108 × 768 × 4 B`) | `OBSERVED` | `331,776 B` (`324.0 KiB`) | **`3,072 B` (`3.00 KiB`)** raw vector bytes per chunk. |
| PostgreSQL table heap (`pg_relation_size`) | `OBSERVED` | `114,688 B` (`112 KiB`) | Metadata, `display_text`, `normalized_text`, `access_roles`, `content_hash`. |
| PostgreSQL indexes (`pg_indexes_size`) | `OBSERVED` | `73,728 B` (`72 KiB`) | PK + `GIN(access_roles)` + `(family_id, status, version DESC)` + `(source, language)`. |
| PostgreSQL total relation (`pg_total_relation_size`) | `OBSERVED` | **`696,320 B` (`680 KiB`)** | Heap + TOAST vectors + indexes = **`6,447 B` (`6.30 KiB`) / chunk** (exact scan, no HNSW yet). |
| PostgreSQL total database (`pg_database_size('cavt')`) | `OBSERVED` | **`8,483,299 B` (`8.09 MiB`)** | Includes system catalogs and `pgvector` extension overhead. |
| Local Tesseract OCR models (`.local/tessdata`) | `OBSERVED` | **`5,545,144 B` (`5.29 MiB`)** | Pinned `ara.traineddata` + `eng.traineddata` (`tessdata_fast`). |

### 3.2 Multi-Year Storage & Index Growth Projections (`ESTIMATED`)

**Sizing Formula (`ASSUMPTION`):** Real multi-page CAVT correspondence and policy PDFs average **`4` chunks/document** (`max_chars=600, overlap_chars=100`, vs. `1` chunk/record in short MVP fixtures). Enabling an **`HNSW`** cosine index (`m=16, ef_construction=64` once chunks exceed `~2,000`) adds ~`5.5 KiB/chunk` (`~1.8×` raw vector size) on top of the observed `6.30 KiB/chunk` heap/TOAST/GIN/B-tree footprint. Adding a `25%` PostgreSQL autovacuum/MVCC bloat buffer yields **`~15 KiB/chunk`** (modeled conservatively as **`12–18 KiB/chunk`**):

| Milestone | Classification | Documents (Pre-Chunk) | Chunks (`4/doc`) | Raw Vectors (`768d`) | PostgreSQL + HNSW + Indexes (`12–18 KiB/chunk`) | Append-Only Audit Log (Post-M4) | Recommended Provisioned Disk |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **MVP Baseline** | `OBSERVED` | `108` | `108` (`1/doc`) | `0.32 MiB` | **`680 KiB (0.66 MiB)`** (`8.09 MiB` DB, exact scan) | In-memory (MVP) | Local host SSD (`< 1 GB` used) |
| **Pilot (Months 2–3)** | `ESTIMATED` | `1,500` | `6,000` | `17.6 MiB` | **`70–105 MiB`** | `~5–15 MiB` | **50 GB SSD** (OS + containers + WAL + 30-day dumps + OCR scratch) |
| **Year 1 Production** | `ESTIMATED` | `5,000` | `20,000` | `58.6 MiB` | **`234–352 MiB`** | `~50–100 MiB` | **50–100 GB SSD** (full HNSW fits in `< 1 GiB` RAM cache) |
| **Year 3 Institution-Wide** | `ESTIMATED` | `25,000` | `100,000` | `293.0 MiB` | **`1.14–1.72 GiB`** (`1,172–1,758 MiB`) | `~300–500 MiB` | **150 GB SSD** (full HNSW fits in `4–8 GiB` DB RAM) |

> **Key Architectural Advantage:** Because DIWAN and Shared Folders remain read-only systems of record, the AI layer stores only chunked text, provenance metadata, `vector(768)` embeddings, and compact audit records — avoiding multi-terabyte file duplication.

---

## 4. Backup, Restore & Disaster Recovery Plan

### 4.1 Asset Classification (`Statefulness`)

| Asset | Authoritative? | Backup Required? | Recovery Mechanism |
| :--- | :---: | :---: | :--- |
| **DIWAN & Shared Folders Source Files** | **Yes (CAVT IT)** | Managed by existing CAVT IT backups | Untouched by AI layer (`read_only=True`, `source_modified=False`). |
| **PostgreSQL `review_audit_log` (Month 4+)** | **Yes (Compliance)** | **Critical — Daily + Continuous WAL (PITR)** | Restore latest encrypted `pg_dump` + replay archived WAL segments. |
| **PostgreSQL `document_chunks` & Embeddings** | Derived (Rebuildable) | **Yes (Fast Recovery)** | Restore encrypted `pg_dump` (avoids re-running OCR & embedding API calls), OR rebuild deterministically via `rebuild_pgvector_index`. |
| **`.local/tessdata`, Code & Container Images** | Immutable / Pinned | Git + Registry | Re-fetched deterministically with SHA-256 verification (`scripts/setup_env.py`) & `uv.lock`. |
| **Secrets & `.env` Credentials** | Sensitive Config | Encrypted Institutional Vault Only | Never stored in Git, CI logs, or unencrypted backups. |

### 4.2 Backup Schedule, Encryption & Target SLAs (`ESTIMATED` Operational Targets)

- **Daily Encrypted Snapshots:** Automated nightly `pg_dump --format=custom --compress=6` of database `cavt`, encrypted at rest (AES-256 / cloud KMS) and replicated to off-host object storage or CAVT's secondary backup server.
- **Retention Policy:** **30 daily** snapshots + **12 monthly** archive snapshots (aligning audit log retention with institutional governance).
- **Point-in-Time Recovery (PITR, Month 4+):** Continuous PostgreSQL WAL archiving every `5–15 min` once human review audit logs migrate from in-memory `ReviewService` to append-only PostgreSQL tables.
- **Target Recovery Objectives:**
  - **Audit Trail (`review_audit_log`, post-M4):** **RPO `<= 15 min`** (with WAL PITR; `<= 24 h` during initial daily-snapshot pilot) · **RTO `<= 1 hour`**.
  - **Search Index (`document_chunks`):** **RTO `<= 30 min`** via snapshot restore; full zero-backup rebuild from read-only sources via `rebuild_pgvector_index` takes `0.21 s` offline for `108` chunks (`OBSERVED`) and ~`5–20 min` for `5,000` digital docs (`20,000` chunks) via synchronous 32-chunk `embed_content` batches (`$0.15/1M` Standard rate; optional asynchronous Gemini Batch API halves embedding cost to `$0.075/1M` with up to 24-hour turnaround, `ESTIMATED`, excluding re-OCR of historical scans).
- **Verification Drills:** Quarterly automated restore into an isolated staging PostgreSQL instance verifying: (1) `pg_restore` zero errors, (2) row counts & `CHECK (cardinality(access_roles) > 0)` intact, (3) `GET /ready` returns `200`, and (4) `tests/permissions/test_t3_permissions.py` passes `13/13` with zero leakage.

---

## 5. Scaling Plan & Capacity Limits

### 5.1 Scaling Strategy by Component

1. **API & UI Stateless Scale-Out:** Moving `SessionStore` to CAVT SSO/OIDC (Month 1) and `ReviewService` to PostgreSQL (Month 4) makes FastAPI completely stateless. Scale horizontally from `1` Uvicorn worker (Pilot) to `2–4` workers per container across `2+` replicas behind a TLS reverse proxy (`Nginx` / `ALB`) health-checked on `GET /health` and `GET /ready`.
2. **PostgreSQL & `pgvector` Indexing Stages:**
   - **`< 2,000` chunks (MVP):** Exact sequential cosine scan (`<=>`) with `GIN(access_roles)` yields `2.95 ms` p50 (`OBSERVED`) and `100%` recall.
   - **`2,000 – 100,000` chunks (Pilot → Year 3):** Create `HNSW` index (`USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)`), deploy PostgreSQL 16+ with **`pgvector >= 0.8.0`** *(upgrading past native `pgserver==0.1.4`'s bundled `pgvector 0.6.2`)* so iterative scan (`SET hnsw.iterative_scan = relaxed_order`) prevents strict pre-retrieval `WHERE access_roles && $roles` filters from under-returning results for restrictive roles, add `GIN(to_tsvector(...))` for hybrid RRF search (Month 2), and add `PgBouncer` / `psycopg_pool` connection pooling.
   - **`> 100,000` chunks:** Add read replicas for query fan-out and consider partitioning by `source` or `department`.
3. **Decoupled Asynchronous OCR & Ingestion Workers:** Because CPU Arabic Tesseract OCR takes **`0.87–1.23 s/page` (`OBSERVED`)**, ingestion runs in a separate scheduled/queued worker process (never on FastAPI worker threads). Every chunk carries a SHA-256 `content_hash`, ensuring unchanged documents are skipped with zero wasted OCR CPU or embedding tokens.
4. **Shared Identity-Scoped Cache:** Replace per-process bounded LRU (`max=512` in [PR `#38`](https://github.com/0xFuzzyCactus/CAVT-AI-Agent/pull/38)) with shared **Redis** keyed strictly by `(user_id, sorted_roles, permission_epoch, query_hash, language, limit)` with short TTL (`5–15 min`) and immediate epoch invalidation on SSO role change or revocation.
5. **LLM Throughput & Cost Resilience:** Enforce `thinking_level="low"`, `top_k <= 5–6`, exponential backoff on upstream `429`/`503`, per-user rate limits, and graceful fallback to deterministic authorized search if external inference is temporarily unreachable.

### 5.2 Declared Capacity Limits & Upgrade Triggers (`ASSUMPTION` / `ESTIMATED`)

| Dimension | Pilot Tier Ceiling (`Tier 1`) | Departmental Production Ceiling (`Tier 2`) | Trigger Action Upon Crossing Limit |
| :--- | :--- | :--- | :--- |
| **Simultaneous Active Users** | Up to **`10`** concurrent (`3` T6-verified baseline) | Up to **`25–50`** concurrent (`75–150` staff) | Add FastAPI replicas, PgBouncer, and shared Redis cache. |
| **Indexed Corpus Size** | Up to **`5,000` docs** (`~20,000` chunks) | Up to **`25,000` docs** (`~100,000` chunks) | Upgrade to `pgvector >= 0.8` + `HNSW` `iterative_scan` at `2,000` chunks; add DB RAM/read replica at `> 100,000` chunks. |
| **Monthly Live Queries** | Up to **`5,000` queries/month** | Up to **`25,000` queries/month** | Enforce token budget alert at `80%` and rate-limit / increase API quota tier. |
| **Arabic OCR Ingestion Rate** | ~`3,000–4,000` scanned pages/hr (`1` background core) | ~`12,000–16,000` scanned pages/hr (`4` worker cores) | Scale background OCR worker replicas or route low-quality (`< 0.65`) scans to approved Vision OCR. |
| **Per-File PDF Security Caps** | **`25 MiB`** / **`100` pages** (`OBSERVED` hard limit in `pdf_parser.py`) | Configurable per policy (`25–50 MiB`) | Split oversized binders upstream or route to dead-letter queue for manual review. |

---

## 6. Models, APIs, OCR & Software Licenses Inventory

All Python package licenses below were verified directly against locked `.venv` package metadata (`uv.lock` / `requirements.txt`):

| Component | Version / ID | Role | License / Terms | Monthly License Fee | Privacy & Governance Notes |
| :--- | :--- | :--- | :--- | :---: | :--- |
| **Gemini LLM Service** | `gemini-helium` (Interactions API) | Grounded AR/EN synthesis, conflicts, filing, follow-ups | Metered Google AI / Vertex AI **Paid Tier** | Usage-based (Section 7) | `store=False`, `thinking_level="low"`. **Paid Tier** does not use inputs to improve products (Free Tier does and is **prohibited** for real CAVT data; MVP sends synthetic fixtures only). |
| **Gemini Embeddings Service** | `gemini-embedding-001` (`768d`, L2-norm) | Cross-language AR ↔ EN retrieval vectors | Metered **Paid Tier** (`$0.15/1M` Std · `$0.075/1M` Batch) | Usage-based (Section 7) | Paid Tier zero training use; swappable behind `EmbeddingProvider` protocol. |
| **Google GenAI Python SDK** | `google-genai==3.12.0` | Official API client SDK | **Apache-2.0** | **`$0`** | Open-source client library; zero network calls on import. |
| **Tesseract OCR** | `tessdata_fast` (`ara` + `eng`, pinned SHA-256) | Local CPU Arabic/English scan OCR | **Apache-2.0** | **`$0`** | Runs 100% locally offline; zero external document transmission. |
| **PyMuPDF (`fitz`)** | `1.28.2` | Native PDF text extraction & page rasterization | **AGPL-3.0** *(or Artifex commercial license)* | **`$0`** *(under AGPL compliance)* | **Legal transparency note:** Free under AGPL-3.0; if CAVT legal policy requires non-AGPL licensing for proprietary distribution, swap `pdf_parser.py` to MIT/BSD `pypdf` + `poppler`/`pdf2image` in Month 1. |
| **PostgreSQL + `pgvector` Extension** | `PostgreSQL 16` (`16.2` in `pgserver`) + `pgvector` server extension (`0.6.2` in `pgserver`; `>= 0.8` in prod) | ACID metadata, fail-closed ACLs, `vector(768)` search | **PostgreSQL License** | **`$0`** | Open-source database & extension; self-hostable or managed cloud DB. |
| **`pgvector` Python Client & `pgserver`** | `pgvector==0.5.1` · `pgserver==0.1.4` *(native dev/CI only)* | Python vector adapter · local embedded PostgreSQL wrapper | **MIT** (`pgvector`) · **Apache-2.0** (`pgserver`) | **`$0`** | `pgserver` is used only in local `make dev`/`make smoke` (excluded from Docker production image). |
| **FastAPI / Uvicorn / Pydantic** | `0.168.5` / `0.58.0` / `2.14.4` | API gateway, OpenAPI, strict schema validation | **MIT** / **BSD-3-Clause** / **MIT** | **`$0`** | Permissive OSS licenses. |
| **Streamlit / httpx / NumPy / Pillow / psycopg** | `1.69.0` / `0.29.0` / `2.5.5` / `13.0.0` / `3.3.11` | Bilingual RTL/LTR UI, HTTP client, L2 norms, preprocessing, DB driver | **Apache-2.0** / **BSD-3-Clause** / **BSD-3-Clause** / **MIT-CMU** / **LGPL-3.0-only** | **`$0`** | Permissive + dynamically linked LGPL-3.0 database driver (`psycopg` + `psycopg-binary`). |
| **pytest / Ruff / Locust / python-dotenv** | `9.2.0` / `0.17.8` / `2.48.0` / `1.2.5` (dev group) | CI verification, linting, T6 load testing, local `.env` loading | **MIT** / **MIT** / **MIT** / **BSD-3-Clause** | **`$0`** | Dev/CI only; excluded from production container image. |

---

## 7. Itemized Monthly Operating Cost Breakdown (`ESTIMATED`)

### 7.1 Declared Usage & Unit-Rate Assumptions (`ASSUMPTION`)

| Parameter | Pilot Scenario (`Tier 1`, Months 2–4) | Departmental Production (`Tier 2`, Months 5–12) | Basis |
| :--- | :---: | :---: | :--- |
| **Active CAVT Staff (Concurrent Peak)** | `15–25` staff (`3` concurrent peak, matching T6) | `75–150` staff (`10–25` concurrent peak) | `ASSUMPTION` |
| **Live Monthly Queries** | **`3,000` queries/month** (`~150/workday`) | **`15,000` queries/month** (`~750/workday`) | `ASSUMPTION` |
| **Tokens per Live Query** | `2,200` input + `600` billed output/thinking tokens | `2,200` input + `600` billed output/thinking tokens | `ASSUMPTION` (`top_k=5`, `thinking_level="low"`, structured JSON) |
| **Monthly LLM Token Volume** | **`6.60M` input** + **`1.80M` output** | **`33.00M` input** + **`9.00M` output** | Calculated (`0%` cache discount — conservative upper bound; `~20%` cache hit saves ~`20%`) |
| **Average Indexed Document Length** | **`800` tokens/doc** (`4` chunks × `~200` tokens/chunk) | **`800` tokens/doc** (`4` chunks × `~200` tokens/chunk) | `ASSUMPTION` (matches Section 3.2 `4` chunks/doc sizing model) |
| **Monthly Embedding Token Volume** | `0.55M` tokens (`0.15M` query tokens + `0.40M` new-doc tokens ≈ `500` new docs/mo) | `1.75M` tokens (`0.75M` query tokens + `1.00M` new-doc tokens ≈ `1,250` new docs/mo) | `ASSUMPTION` (`~50` tok/query; incremental `content_hash` skips unchanged docs) |
| **Embedding Unit Rate (`gemini-embedding-001`)** | **`$0.15 / 1M`** input tokens (Standard Paid Tier; `$0.075` Batch API) | Same | Published Google Gemini Developer API Paid Tier rate |
| **LLM Unit Rate Planning Band (`gemini-helium`)** | **Low (`gemini-3.5-flash-lite` Std):** `$0.30` in / `$2.50` out · **Base (`gemini-3.8-flash` / `gemini-4-hydrogen` Std):** **`$1.50` in / `$7.50` out** · **High (`gemini-4-neon` Std ceiling):** `$3.00` in / `$15.00` out (per 1M tokens) | Same | **`ESTIMATED` planning band anchored to published Gemini Developer API Paid Tier rates** *(effective Jan 2027; `gemini-helium` itself has no public price card — confirm exact Vertex AI / Google AI contract rate before procurement; Flex tier is 50% lower for non-interactive jobs)* |
| **Monthly Scanned Arabic Pages (OCR)** | `~1,000` pages/mo local CPU (`~200` degraded at 20%; `500` degraded High stress case) | `~10,000` pages/mo local CPU (`~2,000` degraded at 20%; `5,000` degraded High stress case) | `ASSUMPTION` (optional cloud Vision OCR modeled at `~$1.50 / 1,000` pages for degraded `< 0.65` subset only) |

### 7.2 Monthly Operating Costs — Separated by Category (`ESTIMATED`, USD / Month)

| Cost Category | Line Item | Pilot Tier (`3,000` q/mo) Low / **Base** / High | Dept. Production (`15,000` q/mo) Low / **Base** / High | Cost Drivers & Assumptions |
| :--- | :--- | :---: | :---: | :--- |
| **1. Hosting & Infrastructure** | Compute VM / Containers (`api` + `ui` + `db` or managed PostgreSQL) | `$25.00` / **`$40.00`** / `$55.00` | `$110.00` / **`$160.00`** / `$220.00` | Pilot: 1× CPU VM (2–4 vCPU, 4–8 GiB RAM, 50 GB SSD). Prod: 4 vCPU app + managed PG `pgvector >= 0.8` (4 vCPU, 8–16 GiB, 150 GB SSD). |
| | Off-host Encrypted Backups, TLS & Observability | `$2.00` / **`$3.00`** / `$5.00` | `$15.00` / **`$25.00`** / `$35.00` | Daily encrypted `pg_dump` + WAL PITR object storage + metrics/alerting. |
| | *Subtotal — Hosting* | *`$27.00` / **`$43.00`** / `$60.00`* | *`$125.00` / **`$185.00`** / `$255.00`* | *Fixed monthly infrastructure baseline.* |
| **2. AI Models & APIs** | LLM Generation (`gemini-helium`, `thinking_level="low"`, `store=False`) | `$6.48` / **`$23.40`** / `$46.80` | `$32.40` / **`$117.00`** / `$234.00` | Pilot: `6.60M` in + `1.80M` out. Prod: `33.00M` in + `9.00M` out across Low (`$0.30/$2.50`) / Base (`$1.50/$7.50`) / High (`$3.00/$15.00`). |
| | Embeddings (`gemini-embedding-001`, 768d, `$0.15/1M` Std) | `$0.08` / **`$0.08`** / `$0.08` | `$0.26` / **`$0.26`** / `$0.26` | Pilot: `0.55M` tok/mo. Prod: `1.75M` tok/mo. *(One-time backfill @ `800 tok/doc`: `5,000` docs = `4.0M` tok → `$0.60` Std / `$0.30` Batch; `25,000` docs = `20.0M` tok → `$3.00` Std / `$1.50` Batch.)* |
| | *Subtotal — Models & APIs* | *`$6.56` / **`$23.48`** / `$46.88`* | *`$32.66` / **`$117.26`** / `$234.26`* | *Scales linearly with query volume; `20%` cache hit reduces spend ~`20%`.* |
| **3. OCR Processing** | Local CPU `Tesseract tessdata_fast (ara+eng)` | **`$0.00`** | **`$0.00`** | Included on host CPU (`0.87–1.23 s/page` observed). |
| | Optional Cloud Vision OCR (degraded `< 0.65` Arabic scans only) | `$0.00` / **`$0.00`** / `$0.75` | `$0.00` / **`$3.00`** / `$7.50` | Optional Month 2 upgrade @ `~$1.50 / 1,000` pages: Pilot Base stays `$0` local CPU (High `$0.75` = `500` degraded pages stress case; `200` pages = `$0.30`); Prod Base `$3.00` (`2,000` degraded pages), High `$7.50` (`5,000` degraded pages). |
| | *Subtotal — OCR* | *`$0.00` / **`$0.00`** / `$0.75`* | *`$0.00` / **`$3.00`** / `$7.50`* | *Default MVP & Pilot OCR spend is `$0`.* |
| **4. Software Licenses** | Python, FastAPI, Streamlit, PostgreSQL 16, `pgvector`, Tesseract, Locust | **`$0.00`** | **`$0.00`** | 100% open-source core stack *(review `PyMuPDF` AGPL-3.0 note in Section 6)*. |
| **TOTAL MONTHLY OPERATING COST** | **All Categories Combined (`ESTIMATED`)** | **`$33.56` / `$66.48` / `$107.63`** | **`$157.66` / `$305.26` / `$496.76`** | **Effective unit cost (Base): `~$0.022 / query` (Pilot) · `~$0.020 / query` (Production)** |

### 7.3 Alternative Cost Comparison: On-Premise Self-Hosted GPU (`ESTIMATED`)

If CAVT InfoSec policy mandates **zero external inference** (disallowing even private Vertex AI endpoints), the modular `EmbeddingProvider` and `LLMProvider` interfaces allow switching to self-hosted open-weight Arabic/English models (e.g., Gemma / Qwen + BGE-M3):

- **Cloud Dedicated GPU VM (`1×` NVIDIA L4 / L40S, 24–48 GB VRAM, 24/7):** **`$450–$900 / month`** (`~7–14×` higher than the `$66.48/mo` Pilot API Base) because fixed GPU reservation costs dominate at `3,000–15,000` queries/month.
- **Institutional On-Premise GPU Server (CapEx):** **`$4,000–$10,000` one-time hardware** (~`$111–$278 / month` amortized over 36 months) plus power, cooling, and IT maintenance — financially compelling only at high query volumes (`> 50,000` queries/month) or strict air-gapped residency mandates.

### 7.4 Built-In Cost Governance Guardrails

1. **Token Ceiling Controls:** Fixed `thinking_level="low"` (`src/agent/llm.py`), bounded retrieval context (`top_k <= 5–6`), and compact Pydantic JSON outputs prevent runaway token bills.
2. **Idempotent Embeddings:** SHA-256 `content_hash` deduplication (`src/ingestion/chunking.py`) guarantees unchanged documents are never re-embedded during incremental syncs.
3. **Scoped Response Caching:** Identity- and epoch-scoped caching avoids redundant LLM calls for repeat staff queries while preserving strict zero-leakage RBAC.
4. **Budget Alerts & Quotas:** Configure cloud/API billing alerts at `50%`, `80%`, and `100%` of monthly budget plus per-user request rate limits (`HTTP 429`) prior to departmental rollout.
