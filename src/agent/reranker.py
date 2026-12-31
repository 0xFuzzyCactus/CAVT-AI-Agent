"""Lightweight reranking over already-authorized retrieval candidates.

Designed to run in under 1 ms on low-RAM CPUs with zero extra API calls while
improving precision for exact document identifiers, references, and approved
versions.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from src.agent.schemas import AuthorizedEvidence

_TOKEN_RE = re.compile(r"[A-Za-z0-9\u0600-\u06FF_-]{2,}")

# Gentle tie-breaker weights: semantic similarity stays dominant while approved
# records win close ties over drafts/superseded copies without hiding them.
_STATUS_BONUS: dict[str, float] = {
    "approved": 0.03,
    "unknown": 0.0,
    "draft": -0.01,
    "superseded": -0.02,
}


def _extract_tokens(text: str) -> set[str]:
    return {match.group(0).casefold() for match in _TOKEN_RE.finditer(text)}


def rerank_candidates(
    query: str,
    candidates: Sequence[AuthorizedEvidence],
    *,
    top_k: int | None = None,
) -> list[AuthorizedEvidence]:
    """Rerank authorized candidates by semantic score, lexical anchor match, and status."""
    query_tokens = _extract_tokens(query)
    reranked: list[AuthorizedEvidence] = []

    for item in candidates:
        lexical_bonus = 0.0
        if query_tokens:
            doc_tokens = _extract_tokens(
                f"{item.id} {item.source_ref} {item.family_id} {item.title} {item.department}"
            )
            overlap = len(query_tokens & doc_tokens)
            if overlap:
                lexical_bonus = min(0.08, 0.02 * overlap)

        status_bonus = _STATUS_BONUS.get(item.status, 0.0)
        final_score = round(item.similarity_score + lexical_bonus + status_bonus, 6)
        reranked.append(item.model_copy(update={"rerank_score": final_score}))

    reranked.sort(
        key=lambda item: (item.rerank_score, item.similarity_score, item.version, item.date),
        reverse=True,
    )
    if top_k is not None:
        return reranked[:top_k]
    return reranked
