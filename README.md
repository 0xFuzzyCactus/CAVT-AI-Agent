# CAVT × School 42 · AI Documentation Officer

A bilingual (**Arabic & English**), evidence-backed **Read-Only AI Layer** built for the **College of Advanced Vocational Training (CAVT)** over **DIWAN** correspondence and **Shared Departmental Folders**.

The assistant retrieves authorized records across both languages, resolves version authority (`approved` over competing `draft` and `superseded` records), detects evidence conflicts, flags degraded Arabic OCR scans, recommends guide-backed filing locations requiring explicit human confirmation, and guarantees **zero leakage** of restricted titles, snippets, or citations.

> **Core Safeguard:** Existing repositories (`DIWAN` and `SHARED_FOLDERS`) remain the sole authoritative systems of record. All filing review actions in the MVP are **read-only simulations** (`simulated=True, source_modified=False`) gated behind explicit human confirmation and server-verified roles.

[Team Board](https://github.com/users/0xFuzzyCactus/projects/1/views/2) · [Architecture](docs/architecture.md) · [Capacity & Costs](docs/capacity-costs.md) · [7-Min Live Demo Script](docs/demo.md) · [T1–T6 Test Results](docs/results.md) · [6-Month Roadmap](docs/roadmap.md) · [Issue Index](docs/issue-index.md)

---

## 1. MVP Baseline at a Glance

| Metric | Observed Value |
| --- | --- |
| **Synthetic Corpus (Pre-Chunking)** | **108 records** (`54 DIWAN` + `54 SHARED_FOLDERS`; `67 ar` + `41 en`; `17` restricted; `11` OCR-scored) |
| **Automated Test Suite (`make check`)** | **`145 passed, 5 skipped`** (offline CI passes with zero API keys; 5 live Gemini tests run when `GEMINI_API_KEY` is set) |
| **Security & Permissions (`T3`)** | **Zero leakage** across `staff`, `manager`, and `admin` roles, caches, direct document opens (`404` existence-masked), and spoofing checks |
| **3-User Concurrent Load (`T6`, Locust)** | **430 reqs uncached** (`p50 27 ms`, `p95 60 ms`) · **504 reqs cached** (`p50 10 ms`, `p95 27 ms`) · **0 failures · 0 RBAC leaks** on CPU-only `7.47 GiB` RAM host |
| **AI & Vector Stack** | `gemini-helium` (`thinking_level="low"`, `store=False`, structured JSON) + `gemini-embedding-001` (`768` dims, L2-normalized) + PostgreSQL/`pgvector` |

---

## 2. Functional Scope — Four Core Use Cases

1. **UC1 · Latest Approved Procedure (`T1`):** Answers *"Find the latest approved procurement procedure"* (Arabic or English) by selecting the latest explicitly `approved` version (`v3`, `DOC-001` / `DOC-004`) over a newer unapproved `draft` (`v4`, `DOC-002`) and prior `superseded` versions (`v2`, `DOC-003`), returning verified citations, prior versions, warnings, and observed latency.
2. **UC2 · Institutional Agreement Summary & Conflict Detection (`T2`):** Summarizes dated correspondence, meeting minutes, and signed decisions for **Partner X** chronologically (`DOC-009`, `DOC-010`), flags contradictions against early drafts (`DOC-011`: 30 vs. 45 seats) or conflicting approved policies, and explicitly abstains without fabrication when evidence is missing.
3. **UC3 · Guide-Backed Filing Recommendation & Human Review (`T4` & `T5`):** Matches training reports (`DOC-012`) against the Documentation Classification Guide (`DOC-008`, `GUIDE-SEC-3.2`) to propose category, owner department, canonical folder, and tags. Authorized reviewers can approve, override, or reject with explicit confirmation (`confirmed=true`) and minimal audit logging (`simulated=True, source_modified=False`).
4. **UC4 · Pending Follow-Up Extraction:** Identifies correspondence needing follow-up, clearly separating confirmed pending items (`DOC-013`, with extracted due date `2026-06-20`) from uncertain/unconfirmed statuses (`DOC-014`, `status=unknown`) alongside low-OCR scan warnings.

---

## 3. Team & Contributions

| Member | GitHub & Branch | Owned Modules & Delivered Contributions |
| --- | --- | --- |
| **A · Ahmad** (AI Engineer) | `YAZALAMEEH` (`Ahmad`) | Selected `gemini-helium` and `gemini-embedding-001` (`768` dims, L2-normalized) in [src/agent/](src/agent/); built bilingual `AR ↔ EN` retrieval & reranking (`embeddings.py`, `retrieval.py`, `reranker.py`), T1 version authority & verified citation checking (`versioning.py`, `citations.py`, `llm.py`, `agent.py`), T2 chronological partner summary & conflict detection (`summarization.py`), T4 guide-backed filing & reviewer override (`classification.py`), Task 12 pending/uncertain follow-ups (`followups.py`), offline + live Gemini tests ([tests/retrieval/](tests/retrieval/), [tests/filing/](tests/filing/)), this `README.md`, and [docs/roadmap.md](docs/roadmap.md). |
| **B · Hadi** (Systems, Security & DevOps) | `0xFuzzyCactus` (`hadi`) | Built the locked dev/CI environment (`Makefile`, `pgserver`, Docker Compose, GitHub Actions, secret hygiene scanner `scripts/check_repo_hygiene.py`), canonical fail-closed schemas (`extra="forbid"`, non-empty `access_roles` in [src/api/schemas.py](src/api/schemas.py) & [contracts/](contracts/)), read-only DIWAN & Shared Folders connectors ([src/connectors/](src/connectors/)), server-side session auth & pre-retrieval RBAC ([src/api/auth.py](src/api/auth.py), [src/api/access.py](src/api/access.py), [src/api/main.py](src/api/main.py)), T5 simulated human review & audit log ([src/api/reviews.py](src/api/reviews.py), [tests/actions/](tests/actions/)), and T6 3-user Locust capacity suite ([tests/load/](tests/load/)). |
| **C · abu_wardeh** (Data, UX & QA) | `AbuWardeh07` (`abu_wardeh`) | Built the 108-record approved synthetic corpus (`54 DIWAN` + `54 SHARED_FOLDERS`) in [data/fixtures/mvp_corpus.json](data/fixtures/mvp_corpus.json), secure PDF parsing & Arabic `Tesseract` OCR quality pipeline with degraded-scan flagging ([src/ingestion/](src/ingestion/)), rebuildable `pgvector` index (`indexing.py`), bilingual Arabic RTL / English LTR Streamlit demo UI with HITL filing review, source inspector, and audit trail ([src/ui/](src/ui/)), T3 zero-leakage RBAC suite ([tests/permissions/](tests/permissions/)), and QA/demo documentation ([docs/results.md](docs/results.md), [docs/demo.md](docs/demo.md)). |

---

## 4. Tech Stack & Locked Dependencies

- **Runtime & Packaging:** Python `3.12` managed via `uv` (`uv.lock` synchronized with [pyproject.toml](pyproject.toml) and [requirements.txt](requirements.txt)).
- **AI & Embeddings:** Official `google-genai>=3.8,<4` SDK (`gemini-helium` Interactions API with `store=False`, `thinking_level="low"`, structured JSON output; `gemini-embedding-001` at `768` dimensions).
- **Backend & UI:** `FastAPI`, `Uvicorn`, `Pydantic v2`, and `Streamlit` (full Arabic `RTL` and English `LTR` layout support).
- **Database & Vector Search:** `PostgreSQL` + `pgvector` (`vector(768)` via embedded `pgserver` for zero-Docker local runs, or via Docker Compose).
- **PDF & Arabic OCR:** `PyMuPDF`, `Pillow`, and pinned `Tesseract tessdata_fast` (`ara` + `eng` verified by SHA-256 into `.local/tessdata`).
- **Quality & Load Testing:** `pytest`, `ruff` (lint + formatting), `scripts/check_repo_hygiene.py`, and `Locust`.

---

## 5. Quick Start from a Clean Clone

```sh
git clone git@github.com:0xFuzzyCactus/CAVT-AI-Agent.git
cd CAVT-AI-Agent
```

### Option A: Native Local Stack (No Docker Required)

Requires Git, Make, and Python 3 (`venv` + `pip`). First-time setup downloads pinned `uv`, Python 3.12, locked wheels, and `ara`/`eng` Tesseract data with SHA-256 verification.

```sh
make setup
make check
make smoke
make dev
```

- **Bilingual Demo UI (Streamlit):** `http://127.0.0.1:8501`
- **Interactive API Docs (OpenAPI):** `http://127.0.0.1:8000/docs`
- Press `Ctrl+C` to stop services. Subsequent runs only require `make dev` (re-run `make setup` after dependency updates).
- *(Optional for live Gemini API tests)*: add `GEMINI_API_KEY=...` to your local `.env` file (**never commit `.env` or real secrets**).

| Command | Purpose |
| --- | --- |
| `make setup` | Creates `.venv`, generates private random DB passwords in `.env` once, and fetches pinned `ara`/`eng` OCR data |
| `make hygiene` | Scans tracked Git files for leaked secrets, API keys, private keys, or forbidden binary artifacts |
| `make check` | Verifies `uv.lock` & `requirements.txt` sync, repo hygiene, `ruff check`, `ruff format --check`, and full `pytest` |
| `make test` | Runs `pytest -q` directly |
| `make smoke` | Boots temporary PostgreSQL/`pgvector`, FastAPI, and Streamlit on free ports, verifies `/health`, `/ready`, `/_stcore/health`, and `401` RBAC gates, then tears down |
| `make dev` | Starts persistent local PostgreSQL/`pgvector`, FastAPI (`8000`), and Streamlit (`8501`) |
| `make lock` | Updates `uv.lock` and exports `requirements.txt` after coordinated `pyproject.toml` changes |

### Option B: Docker Compose

```sh
make up      # Runs scripts/setup_env.py --env-only and starts containers with health waits
make down    # Stops and removes containers
```

Without `make`:

```sh
python3 scripts/setup_env.py --env-only
docker compose up -d --build --wait --wait-timeout 120
```

---

## 6. Safe Dataset & Vector Index

All repository fixtures are **100% approved synthetic records** (zero real CAVT documents or personal data — see [data/README.md](data/README.md)):

- `data/fixtures/initial_samples.json` — 8 core baseline fixtures.
- `data/fixtures/mvp_corpus.json` — **108 synthetic records** (`54 DIWAN` + `54 SHARED_FOLDERS`, `67 ar` + `41 en`, `17` restricted records across `manager`/`admin`, `11` scanned Arabic records with `ocr_quality` scores).
- `data/fixtures/expected_qa.json` — Ground-truth test cases for `T1`–`T4`.
- **Index rebuild (`src/ingestion/indexing.py`):** Chunks records while preserving full provenance (`id, family_id, version, source, source_ref, page, status, access_roles, ocr_quality`) and writes `768`-dim L2-normalized vectors to PostgreSQL/`pgvector` (using `GeminiEmbeddingClient` for live embeddings or deterministic `HashEmbeddingProvider` for offline CI).

---

## 7. Running Tests (`T1` – `T6`)

```sh
# Full verification gate (offline CI mode — 145 passed, 5 live Gemini tests skipped without key)
make check

# Targeted suites by official test ID
.venv/bin/python -m pytest -q tests/retrieval/ tests/filing/               # Bilingual retrieval, T1, T2, T4 & follow-ups
.venv/bin/python -m pytest -q tests/permissions/test_t3_permissions.py    # T3 zero-leakage RBAC (13 cases / 108 records)
.venv/bin/python -m pytest -q tests/actions/test_t5_safe_actions.py       # T5 human confirmation & audit trail
.venv/bin/python -m pytest -q tests/load/test_t6_capacity.py              # T6 concurrent capacity & pgvector sizing
.venv/bin/python -m pytest -q tests/ingestion/ tests/integration/         # Arabic OCR, indexing & bilingual UI

# Run live 3-user Locust benchmark (20s uncached + cached)
.venv/bin/python -m tests.load.benchmark --duration 20 --pg-queries 50

# Run live Gemini API tests (requires GEMINI_API_KEY in local .env)
.venv/bin/python -m pytest -q -s tests/retrieval/ tests/filing/
```

---

## 8. Demo Roles & Implemented API Endpoints

User identity and roles are resolved **exclusively on the server** from verified Bearer tokens (`src/api/auth.py`). Client-supplied roles or extra keys are rejected (`422`, `extra="forbid"`).

| Demo Account | Role Scope in Live Demo |
| --- | --- |
| **`staff.demo`** | Sees standard authorized documents only; restricted documents (`DOC-005`, `DOC-006`, `DOC-017`, `DOC-018`) are completely invisible and `POST /reviews` returns `403`. |
| **`manager.demo`** | Authorized for `manager`-restricted records (`DOC-005`, `DOC-017`) and permitted to submit confirmed `approve` / `override` / `reject` filing reviews; still blocked (`404` existence-masked) from `admin`-only records (`DOC-006`, `DOC-018`). |
| **`admin.demo`** | Authorized across all governance tiers including `admin`-only records (`DOC-006`, `DOC-018`) and full audit log inspection. |

**Implemented FastAPI endpoints ([src/api/main.py](src/api/main.py)):**
- `GET /health` — Process liveness probe (no external calls).
- `GET /ready` — Readiness probe verifying `pgvector` as least-privilege role `cavt_app` and local `ara`/`eng` Tesseract models.
- `POST /query` — Role-filtered bilingual query returning exact 4-key contract (`answer`, `citations`, `warnings`, `filing_suggestion`).
- `GET /documents/{document_id}` — Opens an authorized document; returns identical existence-masked `404` for unauthorized or nonexistent IDs.
- `POST /reviews` & `GET /reviews/audit` — Simulated human filing review (requires `confirmed=true` and `manager`/`admin` role) and minimal audit log retrieval.

---

## 9. Documentation & Submission Package

| Document | Purpose |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Repository architecture, module ownership, security boundaries, and workflow rules |
| [TEAM-PLAN.md](TEAM-PLAN.md) & [TASKS.csv](TASKS.csv) | Team role split, 20-task execution plan, and submission checklist |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Branching, PR review workflow, and board status rules |
| [contracts/README.md](contracts/README.md) | Canonical JSON schemas (`document`, `query`, `response`, `response_filing`, `review_decision`, `error`) |
| [data/README.md](data/README.md) | Safe synthetic fixture policy and 108-record corpus breakdown |
| [src/agent/README.md](src/agent/README.md) | Gemini model selection (`gemini-helium` / `gemini-embedding-001`) and bilingual retrieval design |
| [docs/demo.md](docs/demo.md) | 7-minute live presentation playbook (Acts 1–6) and fallback plan |
| [docs/results.md](docs/results.md) | Official `T1`–`T6` verification ledger, `T3` security matrix, and degraded Arabic OCR evaluation |
| [tests/load/README.md](tests/load/README.md) | Observed `T6` 3-user Locust benchmarks, PostgreSQL/`pgvector` sizing, and OCR timing |
| [docs/roadmap.md](docs/roadmap.md) | Honest MVP limitations and 6-month (`M1`–`M6`) CAVT productionization roadmap |
| [docs/architecture.md](docs/architecture.md) | One-page system architecture diagram, data flow, and RBAC trust boundaries |
| [docs/capacity-costs.md](docs/capacity-costs.md) | Technical capacity sheet, storage/backup sizing, and monthly operating cost estimates |

---

## 10. Current Limitations & Safeguards

1. **Approved Synthetic Data Only:** All hackathon tests run on synthetic records (`mvp_corpus.json`). Real CAVT records must never be sent to external LLM APIs without formal data authorization and enterprise data-residency controls (see [docs/roadmap.md](docs/roadmap.md)).
2. **Simulated Write Actions Only:** Filing approvals and overrides are recorded solely as simulated audit entries (`simulated=True, source_modified=False`); official `DIWAN` and `SHARED_FOLDERS` connectors remain strictly read-only.
3. **Degraded Arabic OCR Scans:** Clean Arabic scans (`160 DPI`) reach `1.54% CER` (`quality=0.86`), whereas heavily degraded scans (`85 DPI`, skew/noise) reach `20.0% CER` (e.g., misreading `2026` as `2926`). Low-confidence scans trigger mandatory human-verification warnings; unifying the threshold (`0.65` in `ocr.py` vs. `0.75` in `access.py`/`versioning.py`) is scheduled in Month 1.
4. **Offline-Safe Default Gateway:** `src/agent/` implements full live Gemini retrieval, T1 versioning, T2 conflict-aware summarization, T4 classification, and follow-up extraction, while `POST /query` defaults to the deterministic offline authorized gateway so CI and local demos run cleanly even without internet/API credentials.
