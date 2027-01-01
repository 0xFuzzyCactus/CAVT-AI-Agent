# CAVT × School 42 · Six-Month Development & Productionization Roadmap

> **Owner:** Member A (`Ahmad` · `YAZALAMEEH`) · **Task:** 17 (GitHub Issue `#18`)
>
> **Scope:** Clear transition plan from the Hackathon MVP (108 synthetic records, read-only local fixtures, simulated human approval) to an operational, security-audited CAVT production solution during the six-month apprenticeship (**M1–M6**).

---

## 1. Current MVP Baseline & Honest Limitations

Before scaling to production CAVT records, the following MVP boundaries are explicitly acknowledged:

| Area | Current Hackathon MVP State | Gap to Production CAVT Deployment |
| --- | --- | --- |
| **Data Sources** | Read-only local JSON fixtures (`108` synthetic records across `DIWAN` and `SHARED_FOLDERS`). | Live read-only connectors to CAVT's actual DIWAN database/API and departmental network shares (SMB/SharePoint) with incremental sync. |
| **Identity & RBAC** | Server-side in-memory demo session tokens (`staff`, `manager`, `admin`) with fail-closed role checks and revocation epochs. | Enterprise SSO (Active Directory / LDAP / OIDC) mapping real CAVT staff accounts and live departmental group memberships to document ACLs. |
| **AI Model & Data Residency** | Google Gemini API (`gemini-helium` + `gemini-embedding-001`, 768 dims) used strictly on approved synthetic samples. | Formal CAVT InfoSec data authorization and deployment under private enterprise controls (Vertex AI VPC / regional data residency, or on-premise open-weight fallback if policy prohibits external inference). |
| **Retrieval & Live Wiring** | Full Gemini agent (`src/agent/`: T1 versioning, T2 conflicts, T4 filing, follow-ups) and `pgvector` indexing (`src/ingestion/`) verified; `/query` defaults to deterministic offline gateway for CI/demo reliability. | Unified hybrid search (`pgvector` HNSW cosine + PostgreSQL Arabic/English `tsvector` BM25) wired directly into `DocumentationAgent` with feature-flagged fallback. |
| **Arabic OCR Quality** | Local `Tesseract tessdata_fast (ara+eng)` achieves `1.54% CER` on clean scans, degrades to `20.0% CER` on low-DPI/skewed scans (`85 DPI`), and surfaces explicit low-quality warnings. | Higher-accuracy Arabic OCR (`tessdata_best` / PaddleOCR / approved multimodal vision OCR) plus deskewing, table extraction, and a human-verified OCR correction queue for critical DIWAN scans. |
| **Human Review & Audit** | Simulated review decisions (`POST /reviews`, `simulated=True, source_modified=False`) stored in memory. | Durable append-only PostgreSQL audit logs, reviewer assignment notifications, and controlled export/staging workflows (still strictly human-confirmed; zero autonomous record mutation). |
| **Known Minor Tech Debt** | OCR warning threshold differs (`0.65` in `src/ingestion/ocr.py` vs `0.75` in `src/api/access.py` and `src/agent/versioning.py`); 3-segment hyphenated code regex edge case (`HR-SHIELD-2026`) logged in `docs/results.md`. | Unify shared constants module and widen hyphenated code regex in Month 1. |

---

## 2. Six-Month Implementation Plan (`M1` – `M6`)

### Month 1 (`M1`) — Governance, Data Authorization & Enterprise Identity
- **InfoSec & Data Governance Sign-Off:** Finalize CAVT data classification policy, confirm approved LLM/embedding hosting model (Vertex AI private endpoint with zero data retention vs self-hosted on-premise GPU server), and obtain written authorization for anonymized/real pilot documents.
- **SSO & Real ACL Mapping:** Replace demo session tokens with CAVT SSO (Active Directory / OIDC) and bind document `access_roles` dynamically to departmental/role ACLs (fail-closed on missing or stale ACLs).
- **Read-Only Production Connectors:** Implement read-only connectors for CAVT's live **DIWAN** registry and **Shared Departmental Folders** with incremental change detection (hash/mtime watermarks) and strict service-account least privilege.
- **MVP Tech-Debt Cleanup:** Unify `LOW_OCR_QUALITY_THRESHOLD` across ingestion, API, and agent; widen 3-segment code matching regex in `src/api/access.py`.
- **Exit Gate M1:** Authenticated CAVT pilot user signs in via SSO and retrieves read-only metadata from live DIWAN + 1 pilot shared folder with verified zero-leakage RBAC tests.

### Month 2 (`M2`) — Live Hybrid RAG Integration & Arabic OCR Upgrade
- **End-to-End Live Agent Wiring:** Connect FastAPI `POST /query` directly to `DocumentationAgent` (`src/agent/agent.py`) over `pgvector` HNSW indexes + PostgreSQL full-text (`tsvector`) hybrid ranking (Reciprocal Rank Fusion) with automatic deterministic fallback on upstream timeout.
- **Arabic OCR Pipeline Upgrade:** Add automatic deskewing, DPI upscaling, `tessdata_best` / multimodal Arabic OCR evaluation for degraded scans (`< 0.70`), and preserve page-level coordinates for deep source citation links.
- **Incremental Indexing & Re-Index Jobs:** Scheduled nightly + event-driven ingestion worker handling thousands of PDFs/DOCX files with idempotent upserts, versioned embedding metadata (`model_id`, `dimensions`), and dead-letter queues for corrupt/password-protected files.
- **Exit Gate M2:** End-to-end bilingual queries (`AR ↔ EN`) run over 1,000+ real CAVT pilot records with `< 4s` median latency (`thinking_level="low"`) and measured OCR CER reduction on degraded Arabic scans.

### Month 3 (`M3`) — Grounding Evaluation Harness & Document Lineage Graph
- **CAVT Gold Evaluation Benchmark:** Curate 100+ representative Arabic and English institutional questions across Procurement, Partnerships, Academic Training, HR, and Facilities (verified by CAVT domain owners) covering T1–T5 scenarios, conflicts, and unanswerable queries.
- **Automated Quality Regression Gate:** Add offline + scheduled evaluation metrics (Retrieval Recall@5, Citation Precision, Unsupported Claim Rate, Version Authority Accuracy, Conflict Detection Recall) integrated into CI/release gating.
- **Cross-Source Document Lineage:** Automatically link correspondence threads across DIWAN outgoing/incoming reference numbers and Shared Folder procedure versions (`family_id` graph) so superseded policies and open follow-ups update automatically when a closing reply arrives.
- **Exit Gate M3:** `>= 95%` version-authority accuracy, `>= 95%` verified citation precision, `0` hallucinated/unauthorized citations, and automated follow-up closure tracking validated by QA.

### Month 4 (`M4`) — Persistent Governance, Human-in-the-Loop Workflows & Auditability
- **Durable Audit & Review Store:** Migrate `ReviewService` from in-memory state to append-only PostgreSQL audit tables with immutable timestamps, actor IDs, before/after override diffs, and exportable compliance reports.
- **Departmental Filing Workflow:** Connect T4 filing recommendations (`src/agent/classification.py`) to CAVT's official Documentation Classification Guide repository so guide updates automatically refresh suggestions; add reviewer queues and email/portal notifications for pending approvals.
- **Controlled Staging (Human-Approved Only):** Optionally support exporting an approved filing package to a controlled staging queue or generating a structured DIWAN filing ticket — while keeping official records protected from autonomous deletion, relocation, or modification.
- **Exit Gate M4:** Department managers complete end-to-end filing reviews, overrides, and rejections with durable audit logs verified by CAVT Internal Audit.

### Month 5 (`M5`) — Scale, Reliability, Backups & Security Hardening
- **Scale & Concurrency Validation:** Scale beyond the MVP 3-user / 100-record baseline using `Locust` to validate **50–150 concurrent CAVT staff** over **10,000–50,000 indexed chunks**, tuning PostgreSQL connection pooling, HNSW index parameters, and per-role cache TTLs/revocation invalidation.
- **Backup, Disaster Recovery & Observability:** Automated encrypted daily PostgreSQL backups (tested restore drills), full index-rebuild runbooks, Prometheus/OpenTelemetry dashboards tracking p50/p95 latency, error rates, abstention rates, OCR warning volume, and monthly API token spend alerts/quotas.
- **Security & Red-Team Audit:** Formal penetration test targeting RBAC bypass, cache poisoning, direct document ID enumeration, path traversal, PDF bombs, and indirect prompt injection embedded inside Arabic/English correspondence.
- **Exit Gate M5:** Zero critical/high security findings, passing 50+ concurrent-user load test within SLA, and verified backup restore drill.

### Month 6 (`M6`) — Departmental Pilot, Training, Acceptance & Handover
- **Controlled Pilot Rollout:** Launch a 3-week pilot across three CAVT departments (Procurement, Partnerships, and Training & Quality Assurance) with structured weekly feedback loops and thumbs-up/down groundedness reporting.
- **Staff Training & Operational Runbooks:** Deliver bilingual user guides (Arabic & English), reviewer SOPs, IT operations runbooks (deployment, key rotation, index rebuild, incident response), and cost-governance checklists.
- **Formal Acceptance & Handover:** Execute final acceptance tests against CAVT production criteria (matching Slide 17 of the kickoff package: validation, documentation, deployment, IP/code handover), close remaining pilot defects, and transition to operational support.
- **Exit Gate M6:** Signed CAVT Production Acceptance, live operational dashboard, and complete handover package.

---

## 3. Scaling & Cost Governance Principles

- **Storage & Compute Growth:** At `768` float32 dimensions (`~3 KB` raw vector per chunk + HNSW index overhead), `50,000` chunks require `< 1 GB` of vector storage in PostgreSQL/`pgvector`, keeping infrastructure affordable on modest institutional VMs without requiring local GPUs when enterprise API inference is authorized.
- **API Spend Control:** Enforce `thinking_level="low"` for routine retrieval/summarization, cap context chunks (`top_k <= 6`), cache authorized embeddings permanently per content hash (so unchanged documents are never re-embedded), and enforce daily/monthly budget alerts.
- **Portability / Vendor Independence:** Because `src/agent/` isolates models behind clean `EmbeddingProvider` and `LLMProvider` protocols (`src/agent/embeddings.py`, `src/agent/llm.py`), CAVT can swap to Vertex AI private endpoints or self-hosted open-weight models (e.g., Gemma / Qwen / BGE-M3 on an institutional GPU server) without rewriting RBAC, UI, connectors, or versioning logic.

---

## 4. Key Risks & Mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| **Data residency prohibits public Gemini API for real CAVT documents** | Blocks Month 2 live pilot on real records | Deploy via Vertex AI with private VPC & zero-retention enterprise terms, or swap `LLMProvider`/`EmbeddingProvider` to an on-premise model behind the existing interfaces. |
| **Degraded historical Arabic scans in DIWAN** | Missed keywords or misread dates/numbers | Combine image deskewing + upgraded Arabic OCR + mandatory `ocr_quality` warning badges + human verification workflow. |
| **Stale ACL permissions after staff role changes** | Potential unauthorized access | Sync roles from CAVT SSO/AD on session validation, keep permission-epoch cache invalidation (`src/api/auth.py`), and re-verify ACLs on every direct document open. |
| **Unlinked document versions in legacy folders** | Agent cannot prove which policy supersedes another | Enforce metadata normalization rules during onboarding and require explicit `unknown` status flagging whenever approval metadata is missing. |
