"""A owns retrieval, ranking and model orchestration over authorized evidence."""

from src.agent.config import (
    DEFAULT_EMBEDDING_DIMENSIONS,
    DEFAULT_EMBEDDING_MODEL,
    DEFAULT_LLM_MODEL,
    AgentConfig,
)
from src.agent.embeddings import EmbeddingProvider, GeminiEmbeddingClient, normalize_vector
from src.agent.reranker import rerank_candidates
from src.agent.retrieval import BilingualRetriever, IndexedDocument, RetrievalOutput

__all__ = [
    "AgentConfig",
    "BilingualRetriever",
    "DEFAULT_EMBEDDING_DIMENSIONS",
    "DEFAULT_EMBEDDING_MODEL",
    "DEFAULT_LLM_MODEL",
    "EmbeddingProvider",
    "GeminiEmbeddingClient",
    "IndexedDocument",
    "RetrievalOutput",
    "normalize_vector",
    "rerank_candidates",
]
