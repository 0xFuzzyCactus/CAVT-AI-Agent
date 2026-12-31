# Agent Module — Model Selection & Bilingual Retrieval (Task 03 / Issue #4)

Owner: **A · Ahmad (`YAZALAMEEH`)**
Reviewer: **C · abu_wardeh (`AbuWardeh07`)**

## 1. Selected Models

| Component | Selected Model | SDK / Surface | Why Selected |
| --- | --- | --- | --- |
| **Generation (LLM)** | `gemini-helium` | `google-genai` (`client.interactions.create`) | Strong Arabic & English reasoning, fast response time, 1M context window, low operating cost, zero local GPU/VRAM requirement. |
| **Embeddings** | `gemini-embedding-001` | `google-genai` (`client.models.embed_content`) | Native cross-language Arabic ↔ English retrieval, supports `RETRIEVAL_DOCUMENT` / `RETRIEVAL_QUERY` task types, runs via API with zero local model weight footprint (important for low-RAM laptops on the team). |
| **Vector Dimensions** | `768` (L2-normalized) | Matryoshka (`output_dimensionality=768`) | Compact `vector(768)` storage in PostgreSQL/`pgvector`, fast cosine distance (`<=>`), and full unit-norm normalization for accurate ranking. |

### Why Gemini API Embeddings over Local `BGE-M3`?
- Local `BGE-M3` requires ~2.3 GB of weights plus PyTorch runtime overhead and is slow on CPU-only / low-RAM machines.
- `gemini-embedding-001` provides strong multilingual Arabic ↔ English retrieval out of the box while keeping `make setup` lightweight and fast across all three team machines.
- **Data privacy note:** Only approved synthetic or anonymized hackathon samples are sent to the Gemini API (never real CAVT records or restricted private data).

## 2. Shared Contract with Member B & Member C

- **Member C (`src/ingestion/`):** Import `GeminiEmbeddingClient` from `src/agent/embeddings.py` (or match `model="gemini-embedding-001"`, `task_type="RETRIEVAL_DOCUMENT"`, `output_dimensionality=768`, and L2 normalization) when populating `pgvector` (`vector(768)`).
- **Member B (`src/api/`):** Enforce session authentication and `access_roles` filtering in PostgreSQL/`pgvector` **before** calling `BilingualRetriever`. Pass only authorized candidates to `BilingualRetriever.rerank_prescored(...)` or `BilingualRetriever.retrieve(...)`. `src/agent/` never reads the raw index directly.

## 3. Retrieval & Reranking Method

1. **Asymmetric embedding:** Queries use `RETRIEVAL_QUERY`; document chunks (with title prefix) use `RETRIEVAL_DOCUMENT`. Both are L2-normalized to unit length.
2. **Authorized vector search:** Cosine similarity (`<=>` in `pgvector` or `cosine_similarity` in local tests) runs strictly over records permitted for the authenticated user's roles.
3. **Lightweight reranking (`src/agent/reranker.py`):** Combines semantic similarity with small lexical anchor boosts (matching `id`, `source_ref`, `family_id`, title/department tokens) and a gentle tie-breaker favoring `approved` records over `draft`/`superseded` copies without hiding competing versions.

## 4. Verification

- **Offline CI checks (no API key needed):**
  ```sh
  make check
  .venv/bin/python -m pytest -q tests/retrieval/
  ```
- **Live Gemini API cross-language test (Arabic → English & English → Arabic):**
  Add `GEMINI_API_KEY` to your local `.env` (never commit `.env`), then run:
  ```sh
  .venv/bin/python -m pytest -q -s tests/retrieval/test_bilingual_retrieval.py
  ```
