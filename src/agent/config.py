"""Configuration for the CAVT AI Documentation Officer agent (Member A)."""

from __future__ import annotations

import os
from dataclasses import dataclass

DEFAULT_LLM_MODEL = "gemini-helium"
DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
DEFAULT_EMBEDDING_DIMENSIONS = 768
DEFAULT_TOP_K = 5


@dataclass(frozen=True, slots=True)
class AgentConfig:
    """Runtime model and retrieval parameters coordinated across A, B, and C.

    Member C must use the same ``embedding_model`` and ``embedding_dimensions``
    when indexing chunks into PostgreSQL/pgvector.
    """

    llm_model: str = DEFAULT_LLM_MODEL
    embedding_model: str = DEFAULT_EMBEDDING_MODEL
    embedding_dimensions: int = DEFAULT_EMBEDDING_DIMENSIONS
    top_k: int = DEFAULT_TOP_K
    min_similarity: float = 0.0

    @classmethod
    def from_env(cls) -> AgentConfig:
        """Load model settings from environment variables without network calls."""
        raw_dims = os.environ.get("EMBEDDING_DIMENSIONS", str(DEFAULT_EMBEDDING_DIMENSIONS))
        raw_top_k = os.environ.get("AGENT_TOP_K", str(DEFAULT_TOP_K))
        return cls(
            llm_model=os.environ.get("GEMINI_LLM_MODEL", DEFAULT_LLM_MODEL).strip()
            or DEFAULT_LLM_MODEL,
            embedding_model=os.environ.get(
                "GEMINI_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL
            ).strip()
            or DEFAULT_EMBEDDING_MODEL,
            embedding_dimensions=int(raw_dims),
            top_k=int(raw_top_k),
        )
