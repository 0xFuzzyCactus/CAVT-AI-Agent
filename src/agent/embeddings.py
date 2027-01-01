"""Bilingual Arabic/English embeddings via the official Google GenAI SDK.

Uses ``gemini-embedding-001`` with Matryoshka dimensionality (default 768) and
L2 normalization so cosine similarity and inner product rankings match in
PostgreSQL/pgvector and in-memory evaluation.

Member C (``src/ingestion/``) should import ``GeminiEmbeddingClient`` or use the
same model ID, ``RETRIEVAL_DOCUMENT`` task type, dimensionality, and L2
normalization when populating the vector index.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from typing import Any, Protocol

import numpy as np

from src.agent.config import DEFAULT_EMBEDDING_DIMENSIONS, DEFAULT_EMBEDDING_MODEL

MAX_EMBED_BATCH_SIZE = 32


def normalize_vector(values: Sequence[float]) -> list[float]:
    """Return an L2-normalized unit vector.

    Required for ``gemini-embedding-001`` when ``output_dimensionality`` is less
    than 3072 so cosine distance and dot product remain consistent.
    """
    arr = np.asarray(values, dtype=np.float32)
    norm = float(np.linalg.norm(arr))
    if norm == 0.0:
        return arr.tolist()
    return (arr / norm).tolist()


class EmbeddingProvider(Protocol):
    """Protocol shared between retrieval (Member A) and indexing (Member C)."""

    @property
    def model_name(self) -> str: ...

    @property
    def dimensions(self) -> int: ...

    def embed_query(self, query: str) -> list[float]:
        """Generate a normalized retrieval vector for a user search query."""
        ...

    def embed_documents(
        self,
        texts: Sequence[str],
        *,
        titles: Sequence[str | None] | None = None,
    ) -> list[list[float]]:
        """Generate normalized retrieval vectors for indexed document chunks."""
        ...


class GeminiEmbeddingClient:
    """Lazy Gemini API embedding client with zero network calls on import."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model_name: str = DEFAULT_EMBEDDING_MODEL,
        dimensions: int = DEFAULT_EMBEDDING_DIMENSIONS,
        client: Any | None = None,
    ) -> None:
        self._api_key = api_key
        self._model_name = model_name
        self._dimensions = dimensions
        self._client = client

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client

        api_key = self._api_key or os.environ.get("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise ValueError(
                "GEMINI_API_KEY is required to call the Gemini Embeddings API. "
                "Add it to your local .env file (never commit .env)."
            )

        from google import genai

        self._client = genai.Client(api_key=api_key)
        return self._client

    def embed_query(self, query: str) -> list[float]:
        """Embed a single Arabic or English query for asymmetric retrieval."""
        cleaned = query.strip()
        if not cleaned:
            raise ValueError("Query text must not be empty.")

        from google.genai import types

        client = self._get_client()
        response = client.models.embed_content(
            model=self._model_name,
            contents=cleaned,
            config=types.EmbedContentConfig(
                task_type="RETRIEVAL_QUERY",
                output_dimensionality=self._dimensions,
            ),
        )
        return normalize_vector(response.embeddings[0].values)

    def embed_documents(
        self,
        texts: Sequence[str],
        *,
        titles: Sequence[str | None] | None = None,
    ) -> list[list[float]]:
        """Embed document chunks in safe batches using RETRIEVAL_DOCUMENT."""
        if not texts:
            return []
        if titles is not None and len(titles) != len(texts):
            raise ValueError("titles length must match texts length.")

        from google.genai import types

        client = self._get_client()
        vectors: list[list[float]] = []

        # Include title context directly in each chunk text when supplied so
        # batch calls remain efficient while preserving title semantics.
        prepared: list[str] = []
        for idx, text in enumerate(texts):
            title = titles[idx] if titles is not None else None
            prefix = f"{title.strip()}\n" if title and title.strip() else ""
            prepared.append(f"{prefix}{text.strip()}")

        for start in range(0, len(prepared), MAX_EMBED_BATCH_SIZE):
            batch = prepared[start : start + MAX_EMBED_BATCH_SIZE]
            response = client.models.embed_content(
                model=self._model_name,
                contents=batch,
                config=types.EmbedContentConfig(
                    task_type="RETRIEVAL_DOCUMENT",
                    output_dimensionality=self._dimensions,
                ),
            )
            for item in response.embeddings:
                vectors.append(normalize_vector(item.values))

        return vectors
