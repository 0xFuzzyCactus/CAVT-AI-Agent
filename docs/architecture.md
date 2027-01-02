# CAVT × School 42 · System Architecture & Data Flow

- **Owner:** Member B · Hadi (`0xFuzzyCactus`, branch `hadi`)
- **Reviewer:** Member C · abu_wardeh (`AbuWardeh07`)
- **Plan Task / GitHub Issue:** Plan Task `16` · [Issue `#17`](https://github.com/0xFuzzyCactus/CAVT-AI-Agent/issues/17) (`Document the architecture and operating costs`)
- **Verified Codebase Baseline:** Commit `3472188` (`origin/main`)
- **Companion Documents:** [Technical Capacity & Monthly Operating Costs](capacity-costs.md) · [Shared Contracts](../contracts/README.md) · [Test Results](results.md) · [Live Demo Script](demo.md) · [Six-Month Roadmap](roadmap.md)

> **Architectural Invariant:** The AI Documentation Officer is a strictly **read-only intelligence layer** over existing CAVT repositories (**DIWAN** and **Shared Departmental Folders**). Official systems remain authoritative. Every permission check executes **server-side before retrieval, caching, context construction, or source opening**, and all filing actions are **human-confirmed simulations** (`simulated=True, source_modified=False`).

---

## 1. One-Page System Architecture Diagram

```mermaid
flowchart TB
    subgraph Sources["1. Authoritative Read-Only Sources (src/connectors/)"]
        DIWAN["DIWAN Correspondence<br/>DiwanReadOnlyConnector (read_only=True)<br/>Default: initial_samples (4) · MVP corpus: 54"]
        SHARED["Shared Departmental Folders<br/>SharedFoldersReadOnlyConnector (read_only=True)<br/>Default: initial_samples (4) · MVP corpus: 54"]
    end

    subgraph Ingestion["2. Ingestion, Arabic OCR & Indexing (src/ingestion/)"]
        PDF["PDF & Arabic OCR<br/>PyMuPDF (≤25 MiB, ≤100 pages)<br/>Pillow + Tesseract (ara+eng)<br/>ocr_quality & low-quality flag"]
        NORM["Gate 0 · Validation & Chunking<br/>DocumentRecord (non-empty ACL)<br/>Dual display/search (NFKC)<br/>600-char chunks · SHA-256 hash"]
        EMB["Document Embeddings<br/>gemini-embedding-001 (768d, L2)<br/>RETRIEVAL_DOCUMENT · CI: Hash 768d"]
        PG[("Gate 0 · PostgreSQL 16 + pgvector<br/>document_chunks · vector(768)<br/>CHECK cardinality(access_roles) > 0<br/>GIN(access_roles) + B-tree indexes")]
        PDF --> NORM --> EMB --> PG
    end

    subgraph Client["3. Bilingual Presentation Layer (src/ui/)"]
        UI["Gate 5 · Streamlit Bilingual UI (AR RTL / EN LTR)<br/>HTTP-only via CAVT_API_URL · Zero direct DB/index access<br/>XSS html.escape · Never sends role or actor fields"]
    end

    subgraph Gateway["4. FastAPI Security, RBAC & Audit Gateway (src/api/)"]
        PROBES["Operational Probes (Unauthenticated)<br/>GET /health · GET /ready (pgvector + ara/eng OCR)"]
        AUTH["Gate 1 · Server Session Auth<br/>Bearer / X-Session-Token · hmac.compare_digest<br/>permission_epoch · extra=forbid (422)"]
        PRE["Gate 2 · Pre-Retrieval RBAC & Scoped Cache<br/>POST /query · AuthorizedRepository / cavt_app<br/>Filter access_roles BEFORE ranking · Strip ACLs<br/>Cache: (user_id, roles, epoch, query, lang, limit)"]
        OPEN["Gate 3 · Direct Source Re-Check<br/>GET /documents/{document_id}<br/>Live ACL re-check · Existence-masked 404"]
        HITL["Gate 4 · Simulated HITL Review & Audit<br/>POST /reviews · GET /reviews/audit<br/>manager/admin (403) · confirmed=true (422)<br/>Doc check (404) · Replay (409) · simulated=True"]
        AUTH --> PRE
        AUTH --> OPEN
        AUTH --> HITL
        OPEN -.->|"Live ACL re-check"| PRE
        HITL -.->|"Target-doc re-check"| PRE
    end

    subgraph AILayer["5. Bilingual Retrieval & Grounded Agent (src/agent/)"]
        RET["Cross-Language Retrieval & Reranking<br/>gemini-embedding-001 (RETRIEVAL_QUERY, 768d)<br/>Cosine (&lt;=&gt;) + lexical/status reranker"]
        GEN["Gate 5 · DocumentationAgent (Untrusted Text)<br/>Latest approved > newer draft · gemini-helium<br/>thinking_level=low · store=False · JSON schema<br/>Citations · T2 Conflicts · T4 Filing · UC4 Follow-ups"]
        RET --> GEN
    end

    UI <-->|"HTTP JSON + Bearer token<br/>/query · /documents/{id} · /reviews*"| AUTH
    UI <-->|"GET /ready"| PROBES

    DIWAN -->|"Read-only snapshot"| PDF
    SHARED -->|"Read-only snapshot"| PDF
    DIWAN -->|"Active main read-only"| PRE
    SHARED -->|"Active main read-only"| PRE

    PG -.->|"M2 wiring: cavt_app SELECT top-k"| PRE
    PRE <-.->|"M2 wiring: AuthorizedEvidence ↔ QueryResponse"| RET

    classDef source fill:#e8f4fd,stroke:#1d6fa5,stroke-width:1.5px,color:#0b2545
    classDef ingest fill:#eef7ee,stroke:#2e7d32,stroke-width:1.5px,color:#102a12
    classDef client fill:#fff8e1,stroke:#b28704,stroke-width:1.5px,color:#3e2723
    classDef rbac fill:#fdecea,stroke:#b71c1c,stroke-width:2px,color:#4a0d0d
    classDef ops fill:#eceff1,stroke:#546e7a,stroke-width:1.5px,color:#1c313a
    classDef ai fill:#f3e8ff,stroke:#6a1b9a,stroke-width:1.5px,color:#2a0845
    classDef db fill:#e3f2fd,stroke:#0d47a1,stroke-width:2px,color:#0a1f44

    class DIWAN,SHARED source
    class PDF,NORM,EMB ingest
    class PG db
    class UI client
    class AUTH,PRE,OPEN,HITL rbac
    class PROBES ops
    class RET,GEN ai
```

> **Diagram Legend:** **Solid arrows (`──▶` / `◀──▶`)** show paths actively wired on `origin/main` (`3472188`). **Dashed arrows (`- - ▶` / `◀- -▶`)** show internal repository re-checks and the verified `pgvector` + `DocumentationAgent` live-AI path (unit/live-tested in `tests/ingestion/`, `tests/retrieval/`, and `tests/filing/`; direct feature-flagged wiring into FastAPI `POST /query` is scheduled for Month 2). Red-bordered nodes mark fail-closed RBAC/HITL gates (`Gate 1`–`Gate 4`); gray marks unauthenticated operational probes (`GET /health`, `GET /ready`).

---

## 2. End-to-End Data Flows

### 2.1 Document Ingestion & Indexing Path

Documents flow strictly **one way** from authoritative sources into the rebuildable search index (`src/connectors/` → `src/ingestion/` → PostgreSQL/`pgvector`):

1. **Read-Only Source Extraction (`src/connectors/`):** [`DiwanReadOnlyConnector`](../src/connectors/diwan/connector.py) and [`SharedFoldersReadOnlyConnector`](../src/connectors/shared_folders/connector.py) implement [`ReadOnlyConnector`](../src/connectors/base.py) (`read_only=True`). In the MVP, both read approved synthetic JSON fixtures (`data/fixtures/initial_samples.json` by default: `8` records; `data/fixtures/mvp_corpus.json` when explicitly configured for full MVP, T3, and T6 runs: `108` records pre-chunking — `54 DIWAN`, `54 SHARED_FOLDERS`), validating paths via `resolve_safe_path` and rejecting duplicate `id` or `source_ref` entries.
2. **PDF Parsing & Arabic OCR (`src/ingestion/pdf_parser.py`, `src/ingestion/ocr.py`):**
   - [`parse_pdf_pages`](../src/ingestion/pdf_parser.py) enforces strict resource limits (`MAX_PDF_BYTES = 25 MiB`, `MAX_PDF_PAGES = 100`) and path-traversal guards before opening PDFs via `PyMuPDF`.
   - Pages with `>= 25` native characters extract text losslessly (`used_ocr=False, ocr_quality=None`).
   - Image-only scanned pages rasterize at `<= 300 DPI` (default `180 DPI`), preprocess with `Pillow` (`grayscale` → `autocontrast` → `MedianFilter(size=3)`), and run local `Tesseract tessdata_fast` (`ara+eng`, SHA-256-pinned in `.local/tessdata`).
   - [`estimate_ocr_quality`](../src/ingestion/ocr.py) scores reliability in `[0.0, 1.0]` by penalizing garbled symbols, single-character fragments, fused Arabic-digit strings, and run-on words, flagging pages below `LOW_OCR_QUALITY_THRESHOLD` (`0.65`) for human verification.
3. **Fail-Closed Validation & Dual Normalization (`src/api/schemas.py`, `src/ingestion/normalizer.py`):**
   - Every ingested record is validated by [`DocumentRecord`](../src/api/schemas.py) (`extra="forbid"`, invisible Unicode bidirectional/zero-width control characters stripped, ISO `YYYY-MM-DD` date validated, `status` preserved as `"unknown"` when absent, and **non-empty `access_roles`** required — fail-closed).
   - [`normalizer.py`](../src/ingestion/normalizer.py) produces two synchronized forms: `display_text` (`NFKC` + whitespace cleanup preserving Arabic orthography for citations) and `normalized_text` (diacritic/tatweel removal, Alef/Yeh/Teh-Marbuta unification, and Arabic-Indic digit normalization for high-recall retrieval).
4. **Structure-Aware Chunking (`src/ingestion/chunking.py`):** [`chunk_documents`](../src/ingestion/chunking.py) splits long text on paragraph/sentence/word boundaries (`max_chars=600`, `overlap_chars=100`), computes a deterministic SHA-256 `content_hash` (`document_id|page|display_text`) for idempotent re-indexing, and inherits full provenance (`id`, `family_id`, `version`, `source`, `source_ref`, `page`, `date`, `status`, `ocr_quality`) plus non-empty `access_roles` on every chunk.
5. **Embedding & `pgvector` Indexing (`src/ingestion/indexing.py`, `src/agent/embeddings.py`):**
   - Live mode calls [`GeminiEmbeddingClient.embed_documents`](../src/agent/embeddings.py) (`gemini-embedding-001`, `task_type="RETRIEVAL_DOCUMENT"`, `output_dimensionality=768`, batch size `<= 32`, L2-normalized to unit length).
   - Offline CI and local tests use deterministic [`HashEmbeddingProvider`](../src/ingestion/indexing.py) (`768` dimensions, zero external API keys).
   - [`rebuild_pgvector_index`](../src/ingestion/indexing.py) idempotently upserts chunks into PostgreSQL 16 `document_chunks` (`vector(768)`), backed by a database-level `CHECK (cardinality(access_roles) > 0)`, a `GIN (access_roles)` index for fast RBAC filtering, and B-tree indexes on `(family_id, status, version DESC)` and `(source, language)`. The admin indexing workflow then grants `SELECT` on `document_chunks` to the non-superuser `cavt_app` query role.

### 2.2 Bilingual Query Path (MVP Offline Default vs. Live Gemini Agent)

To preserve 100% transparency per [AGENTS.md](../AGENTS.md), the repository currently contains **two verified query execution layers** behind the same strict 4-key contract (`answer`, `citations`, `warnings`, `filing_suggestion`):

| Stage | Current Default `POST /query` on `origin/main` (`3472188`) | Verified Live AI & `pgvector` Layer (`src/agent/` + `src/ingestion/`) |
| :--- | :--- | :--- |
| **1. Client Request** | Streamlit UI ([`src/ui/api_client.py`](../src/ui/api_client.py)) sends `{query, language}` + `Authorization: Bearer <token>` over HTTP to FastAPI. | Identical HTTP boundary; UI never touches PostgreSQL or Gemini directly. |
| **2. Auth & Pre-Retrieval RBAC** | [`require_session`](../src/api/main.py) verifies token (`hmac.compare_digest`) in [`SessionStore`](../src/api/auth.py); [`AuthorizedRepository`](../src/api/access.py) filters records by `session.roles ∩ record.access_roles` and strips `access_roles`. | Least-privilege PostgreSQL role `cavt_app` (`NOSUPERUSER`, `SELECT`-only) executes `WHERE access_roles && %s::text[] ORDER BY embedding <=> %s::vector LIMIT k` before passing `AuthorizedEvidence` (no `access_roles`) to `src/agent/`. |
| **3. Identity-Scoped Cache** | Cached by `(user_id, frozenset(roles), auth_epoch, normalized_query, language, limit)` in `AuthorizedRepository` (unbounded `dict` on `origin/main`; hardened to thread-safe bounded LRU `max=512` + atomic `verify_token_with_epoch` in [PR `#38`](https://github.com/0xFuzzyCactus/CAVT-AI-Agent/pull/38)). | Same identity- and epoch-scoped cache key; role revocation bumps `auth_epoch` immediately, preventing stale cross-role or post-revocation hits. |
| **4. Retrieval & Reranking** | Deterministic offline bilingual token/synonym bridge + strict alphanumeric code matching + status/version sort (`AuthorizedRepository.search_authorized_documents`) for zero-secret CI and offline demos. | Asymmetric [`BilingualRetriever`](../src/agent/retrieval.py) (`gemini-embedding-001`, `RETRIEVAL_QUERY`, `768d`, L2-norm cosine) + CPU [`rerank_candidates`](../src/agent/reranker.py) (semantic similarity + lexical anchor bonus up to `+0.08` + gentle status tie-breaker `approved +0.03`, `draft -0.01`, `superseded -0.02`). |
| **5. Grounding, Versioning & Generation** | Deterministic family version resolver (`_select_authoritative_records`: latest `approved` over newer `draft`, `unknown` status and low-OCR warnings) + grounded extractive formatting. | [`DocumentationAgent`](../src/agent/agent.py) runs [`resolve_versions`](../src/agent/versioning.py), [`GeminiLLMClient`](../src/agent/llm.py) (`gemini-helium`, `google-genai` Interactions API, `thinking_level="low"`, `store=False`, Pydantic JSON schema), [`build_verified_citations`](../src/agent/citations.py) (strips hallucinated IDs), [`summarization.py`](../src/agent/summarization.py) (T2 conflicts), [`classification.py`](../src/agent/classification.py) (T4 `GUIDE-SEC-*` filing), and [`followups.py`](../src/agent/followups.py) (UC4 pending vs. uncertain). |
| **Wiring Status** | **Active on `main`** (verified by `make check` and `make smoke` without external keys). | **Unit & live-API tested in `tests/retrieval/` & `tests/filing/`**; direct feature-flagged wiring into FastAPI `POST /query` is scheduled for Month 2 in [roadmap.md](roadmap.md). |

### 2.3 Direct Source Opening & Simulated HITL Review Path

1. **Direct Source Inspection (`GET /documents/{document_id}`):** Every click on a citation card in Streamlit sends a fresh authenticated request to [`open_document`](../src/api/main.py). [`AuthorizedRepository.get_authorized_document`](../src/api/access.py) re-checks live session permissions against the read-only connector and strips `access_roles` into `SourceDocumentResponse`. Missing records and unauthorized restricted records return the **exact same HTTP `404` (`not_found`) envelope** (existence masking).
2. **Simulated Human Review (`POST /reviews` & `GET /reviews/audit`):**
   - [`ReviewDecisionRequest`](../src/api/schemas.py) (`extra="forbid"`) accepts `action_id`, `document_id`, `decision` (`approve | override | reject`), `confirmed`, optional `override` (`FilingSuggestion`), and optional `reason`. Client-supplied `actor` or `role` fields are rejected with HTTP `422`.
   - [`ReviewService.submit_review`](../src/api/reviews.py) verifies: (a) caller holds `manager` or `admin` (`403` for `staff`), (b) `confirmed=True` for `approve`/`override` (`422` otherwise), (c) caller is currently authorized to open `document_id` (existence-masked `404`), and (d) `action_id` has not been replayed (`409`).
   - Approved/overridden/rejected decisions emit a minimal [`ReviewAuditRecord`](../src/api/schemas.py) (`audit_id`, `action_id`, `document_id`, server-derived `actor`, `decision`, UTC `decided_at`, hardcoded `simulated=True`, `source_modified=False`, and `applied_filing`).
   - [`list_audit_records`](../src/api/reviews.py) requires reviewer role (`403` for `staff`) and filters every returned audit entry through a live `get_authorized_document` check so higher-privilege document IDs (e.g., `admin`-only `DOC-006`) never leak to `manager`.

---

## 3. Security & RBAC Enforcement Matrix (6 Fail-Closed Gates)

All security controls follow a **fail-closed** posture (deny by default on missing sessions, missing roles, inactive accounts, or empty ACLs):

| Enforcement Point | Module / Boundary | Mechanism & Invariant | Negative-Case Behavior | Verification Coverage |
| :--- | :--- | :--- | :--- | :--- |
| **Gate 0 · Ingestion & DB Schema** | [`src/api/schemas.py`](../src/api/schemas.py), [`src/ingestion/chunking.py`](../src/ingestion/chunking.py), [`src/ingestion/indexing.py`](../src/ingestion/indexing.py), [`scripts/init-db.sql`](../scripts/init-db.sql) | Reject empty/unknown `access_roles` in Pydantic + PostgreSQL `CHECK (cardinality(access_roles) > 0)`; `cavt_app` runs `NOSUPERUSER NOCREATEDB NOCREATEROLE` (`init-db.sql` grants `CONNECT`/`USAGE`, and the admin indexing workflow grants strictly `SELECT` on `document_chunks`, as verified in [PR `#38`](https://github.com/0xFuzzyCactus/CAVT-AI-Agent/pull/38)). | Ingestion raises `ValidationError` / `ConnectorError`; DB rejects empty ACL inserts and blocks non-`SELECT` writes by `cavt_app`. | `tests/test_contracts.py`, `tests/ingestion/`, `tests/permissions/test_t3_permissions.py` |
| **Gate 1 · Session Auth & Input Schema** | [`src/api/auth.py`](../src/api/auth.py), [`src/api/main.py`](../src/api/main.py), [`src/api/schemas.py`](../src/api/schemas.py) | Resolve `SessionUser` exclusively from server-side opaque tokens (`secrets.token_urlsafe(32)`, compared via `hmac.compare_digest`); forbid extra fields (`role`, `roles`, `access_roles`, `actor`) on request models. | Missing/invalid/revoked token → `401 unauthorized`; client-supplied role fields → `422` (`extra="forbid"`); spoofed headers (`X-Role`) ignored. | `tests/test_connectors_and_access.py`, `tests/permissions/test_t3_permissions.py` |
| **Gate 2 · Pre-Retrieval Filter & Scoped Cache** | [`src/api/access.py`](../src/api/access.py), [`src/agent/retrieval.py`](../src/agent/retrieval.py) | Filter by `session.roles ∩ record.access_roles` **before** ranking, caching, or prompt construction; strip `access_roles`; scope cache by `(user_id, roles, auth_epoch, normalized_query, language, limit)`. | Unauthorized roles receive zero titles, snippets, IDs, counts, or cached higher-role answers; `revoke_user_roles` bumps `auth_epoch` immediately. | `tests/permissions/test_t3_permissions.py` (13 vectors), T6 concurrency suite ([PR `#38`](https://github.com/0xFuzzyCactus/CAVT-AI-Agent/pull/38)) |
| **Gate 3 · Direct Source Re-Check** | [`src/api/main.py`](../src/api/main.py) (`GET /documents/{document_id}`), [`src/api/access.py`](../src/api/access.py) | Re-verify current session permissions on every document open; never trust a previously cited ID or client state. | Unauthorized and nonexistent IDs both return identical `404` (`{"error_code":"not_found","message":"Requested record is unavailable."}`). | `tests/permissions/test_t3_permissions.py` (all restricted records tested) |
| **Gate 4 · HITL Review & Audit Isolation** | [`src/api/reviews.py`](../src/api/reviews.py), [`src/api/main.py`](../src/api/main.py) (`POST /reviews`, `GET /reviews/audit`) | Require verified `manager`/`admin` role, `confirmed=True` for `approve`/`override`, live target-doc access, unique `action_id`, and permission-filtered audit reads. | `staff` → `403`; unconfirmed → `422`; inaccessible target doc → masked `404`; duplicate `action_id` → `409`; `source_modified` always `False`. | `tests/actions/test_t5_safe_actions.py`, `tests/integration/test_ui_hitl.py` |
| **Gate 5 · Untrusted Content & UI Safety** | [`src/api/schemas.py`](../src/api/schemas.py), [`src/agent/llm.py`](../src/agent/llm.py), [`src/ui/sanitize.py`](../src/ui/sanitize.py) | Strip invisible bidi/zero-width characters; instruct LLM to treat document text strictly as untrusted data; escape all rendered UI strings (`html.escape`); mask internal exceptions. | Embedded prompt injections cannot override RBAC or trigger mutations; XSS payloads rendered safely as escaped text; zero stack traces in client errors. | `tests/test_contracts.py`, `tests/permissions/test_t3_permissions.py`, `tests/integration/` |

---

## 4. Read-Only Connectors (`DIWAN` & `SHARED_FOLDERS`)

Both institutional sources sit behind the abstract [`ReadOnlyConnector`](../src/connectors/base.py) interface:

- **Interface Contract:** Exposes **only** `source_name`, `read_only` (hardcoded `True`), `list_records()`, and `get_record(document_id)`. No `write`, `update`, `move`, `approve`, or `delete` methods exist anywhere in `src/connectors/`.
- **MVP Implementations:**
  - [`DiwanReadOnlyConnector`](../src/connectors/diwan/connector.py) (`source="DIWAN"`): defaults to `data/fixtures/initial_samples.json` (`4` records) when constructed without arguments (as in default `src/api/main.py`), or loads `54` synthetic correspondence/MoU/minutes/memo records when configured with `filename="mvp_corpus.json"` (T3/T6/full-corpus runs).
  - [`SharedFoldersReadOnlyConnector`](../src/connectors/shared_folders/connector.py) (`source="SHARED_FOLDERS"`): defaults to `data/fixtures/initial_samples.json` (`4` records), or loads `54` synthetic policy/SOP/guide/report records when configured with `filename="mvp_corpus.json"`.
- **Safety Invariants:** Path traversal containment via `resolve_safe_path`, fail-closed Pydantic `DocumentRecord` validation on load, and strict uniqueness enforcement on `id` and `source_ref`.
- **Production Evolution (Month 1, per [roadmap.md](roadmap.md)):** Swap `FixtureReadOnlyConnector` for read-only service-account adapters targeting CAVT's DIWAN database/API view and departmental SMB/SharePoint shares using incremental `content_hash` + `mtime` watermarks — keeping `ReadOnlyConnector` and downstream ingestion/API boundaries unchanged.

---

## 5. AI Models, Retrieval Method & Grounding Controls

| Component | Production / Live Choice | Offline CI / Fallback Choice | Technical Rationale |
| :--- | :--- | :--- | :--- |
| **Embeddings** | `gemini-embedding-001` via `google-genai` (`output_dimensionality=768`, L2-normalized, `RETRIEVAL_DOCUMENT` / `RETRIEVAL_QUERY`) | `HashEmbeddingProvider` (`768` dims, L2-normalized) | Native Arabic ↔ English cross-language recall without downloading ~2.3 GB local `BGE-M3` weights or requiring local GPUs; compact `vector(768)` storage (`3 KiB` raw/chunk). |
| **Generation LLM** | `gemini-helium` via `google-genai` Interactions API (`thinking_level="low"`, `store=False`, structured JSON schema) | Deterministic extractive formatter in `AuthorizedRepository` | Bilingual AR/EN synthesis, low latency, structured schema enforcement, zero server-side interaction persistence (`store=False`), zero local VRAM requirement. |
| **Vector Store & Retrieval** | PostgreSQL 16 + `pgvector` (`vector(768)` cosine `<=>`) filtered pre-retrieval by `GIN(access_roles)`, followed by CPU reranking (`src/agent/reranker.py`) | In-memory bilingual token/synonym & code matcher in `AuthorizedRepository` | Single ACID database holding metadata, fail-closed ACLs, and embeddings; supports upgrade to `HNSW` + PostgreSQL `tsvector` hybrid RRF in Month 2. |
| **OCR Engine** | Local `PyMuPDF` + `Pillow` + `Tesseract tessdata_fast` (`ara` + `eng`, SHA-256-pinned) | Same local CPU engine (no external API required) | `$0` license cost, works completely offline; flags degraded Arabic scans (`ocr_quality < 0.65`) transparently instead of hiding misreads. |
| **Grounding & Version Authority** | [`versioning.py`](../src/agent/versioning.py) (latest `approved` beats newer `draft`; links `superseded` prior versions; preserves `unknown`), [`citations.py`](../src/agent/citations.py) (drops any LLM ID absent from authorized pool), [`summarization.py`](../src/agent/summarization.py) (T2 numeric conflict detection), [`classification.py`](../src/agent/classification.py) (T4 `GUIDE-SEC-*` rules), [`followups.py`](../src/agent/followups.py) (UC4 confirmed vs. uncertain). | Version-authority and low-OCR warnings mirrored in `AuthorizedRepository._select_authoritative_records`. | Prevents draft elevation, hallucinated citations, and silent fabrication when evidence is absent (`citations=[]` abstention). |

> **Portability & Data Privacy:** Model access is abstracted behind the `EmbeddingProvider` ([`src/agent/embeddings.py`](../src/agent/embeddings.py)) and `LLMProvider` ([`src/agent/llm.py`](../src/agent/llm.py)) protocols. Only approved synthetic samples are sent to external APIs during the MVP; for real CAVT records, the system can switch to Vertex AI private endpoints (zero data retention) or self-hosted open-weight models without modifying RBAC, connectors, schemas, or UI code.

---

## 6. Runtime Topology, Implemented API Surface & Dependencies

### 6.1 Implemented HTTP Routes (Verified in [`src/api/main.py`](../src/api/main.py))

| Method & Route | Auth Required | Purpose | Response / Error Semantics |
| :--- | :---: | :--- | :--- |
| `GET /health` | No | Process liveness probe (zero external I/O) | `200 {"service":"cavt-api","status":"ok"}` |
| `GET /ready` | No | Dependency readiness probe (`pgvector` via `cavt_app` + `ara`/`eng` tessdata) | `200` when both true; `503` if any dependency unavailable |
| `POST /query` | Bearer / `X-Session-Token` | Bilingual authorized query (`QueryRequest` → `QueryResponse`) | `200`, `401`, `422` (`extra="forbid"`) |
| `GET /documents/{document_id}` | Bearer / `X-Session-Token` | Open cited source after live permission re-check | `200` (`SourceDocumentResponse`), `401`, existence-masked `404` |
| `POST /reviews` | Reviewer (`manager`/`admin`) | Record explicitly confirmed simulated HITL review decision | `200` (`ReviewAuditRecord`), `401`, `403`, masked `404`, `409`, `422` |
| `GET /reviews/audit` | Reviewer (`manager`/`admin`) | List permission-filtered simulated review audit entries | `200` (`list[ReviewAuditRecord]`), `401`, `403` |

### 6.2 Local Native vs. Containerized Deployment Topology

- **Native Loopback Stack (`make dev` / `make smoke` via [`scripts/dev.py`](../scripts/dev.py)):** Launches `pgserver==0.1.4` (PostgreSQL `16.2` + `pgvector` extension `0.6.2`) over a private Unix socket (no TCP listener), initializes `cavt` and non-superuser `cavt_app` via [`scripts/init-db.sql`](../scripts/init-db.sql), and starts `Uvicorn` (`127.0.0.1:8000`) and `Streamlit` (`127.0.0.1:8501`) with `STREAMLIT_BROWSER_GATHER_USAGE_STATS=false`. Demo session tokens are generated dynamically per process startup (`create_default_demo_sessions()`), never hardcoded.
- **Docker Compose Stack (`make up` / [`compose.yaml`](../compose.yaml) + [`Dockerfile`](../Dockerfile)):** Runs three pinned services on a private Compose network (`db`: `pgvector/pgvector:pg16` pinned by SHA-256 digest; `api` and `ui`: `python:3.12-slim-bookworm` running as non-root user `cavt`, UID `10001`, exposing `127.0.0.1:8000` and `127.0.0.1:8501` only, gated by `/ready` and `/_stcore/health` healthchecks).
  - *Observed `origin/main` (`3472188`) image boundary:* [`Dockerfile`](../Dockerfile) currently copies `requirements.txt`, `scripts/setup_env.py`, and `src/` only (omitting `data/fixtures/` and `contracts/`), so readiness probes (`/health`, `/ready`, `/_stcore/health`) pass in Compose while containerized fixture queries (`POST /query`) and Filing-tab contract previews require adding or mounting `data/fixtures/` and `contracts/` in the release image update.

### 6.3 Core Locked Dependencies ([`pyproject.toml`](../pyproject.toml) / [`requirements.txt`](../requirements.txt) / `uv.lock`)

| Layer | Locked Packages & Runtime Components |
| :--- | :--- |
| **Runtime & Packaging** | Python `3.12`, `uv==0.14.0` (`uv.lock` synchronized with `requirements.txt` in CI) |
| **API & Validation** | `fastapi==0.168.5`, `uvicorn==0.58.0`, `pydantic==2.14.4` |
| **Presentation & HTTP** | `streamlit==1.69.0`, `httpx==0.29.0` |
| **Database & Vectors** | PostgreSQL `16` (`pgvector/pgvector:pg16` container or native `pgserver==0.1.4` bundling PostgreSQL `16.2` + `pgvector` server extension `0.6.2`), `pgvector==0.5.1` (Python client), `psycopg==3.3.11` (`psycopg-binary`) |
| **AI SDK & Numerics** | `google-genai==3.12.0`, `numpy==2.5.5` |
| **PDF & Local Arabic OCR** | `pymupdf==1.28.2`, `pillow==13.0.0`, Tesseract `tessdata_fast` (`ara` + `eng`, pinned SHA-256 in [`scripts/setup_env.py`](../scripts/setup_env.py)) |
| **Verification & Load Testing** | `pytest==9.2.0`, `ruff==0.17.8`, `locust==2.48.0`, `python-dotenv==1.2.5` (dev group; excluded from production container image) |

---

## 7. Known MVP Architectural Boundaries & Planned Transitions

1. **In-Memory Session & Review State:** `SessionStore` ([`src/api/auth.py`](../src/api/auth.py)) and `ReviewService` ([`src/api/reviews.py`](../src/api/reviews.py)) run in process memory for the MVP (hardened for single-process concurrency via `RLock`, bounded LRU `max=512`, and atomic `verify_token_with_epoch` in [PR `#38`](https://github.com/0xFuzzyCactus/CAVT-AI-Agent/pull/38)). Production scales out via CAVT SSO/OIDC (Month 1) and append-only PostgreSQL audit tables + Redis cache (Month 4–5).
2. **Offline Default `/query` vs. Live Agent Wiring & Default Fixture:** On `origin/main`, `POST /query` defaults to `AuthorizedRepository`'s deterministic offline engine over `initial_samples.json` (`8` records; `mvp_corpus.json` `108` records is loaded explicitly in T3/T6 harnesses), while `src/agent/` is tested directly via unit/live suites; unified feature-flagged wiring over `pgvector` HNSW + `tsvector` hybrid RRF is planned in Month 2.
3. **Container Fixture Bundling & Tracked Tech Debt:** Add read-only `data/fixtures/` and `contracts/` packaging (or volume mounts) to [`Dockerfile`](../Dockerfile) before containerized demo use; align `LOW_OCR_QUALITY_THRESHOLD` (`0.65` in `src/ingestion/ocr.py` vs. `0.75` in `src/api/access.py` and `src/agent/versioning.py`) and widen `_CODE_TOKEN_RE` in `src/api/access.py` for 3-segment hyphenated codes (`HR-SHIELD-2026`, logged in [results.md](results.md) & [roadmap.md](roadmap.md)).
