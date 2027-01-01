"""Citation verification and construction against authorized evidence.

Ensures that every citation in ``AgentResponse`` maps to a real, authorized
``DocumentRecord`` returned for the current request. Any ID hallucinated by the
LLM is stripped and surfaced as a grounding warning.
"""

from __future__ import annotations

from collections.abc import Sequence

from src.agent.schemas import AuthorizedEvidence, Citation, LanguageCode


def evidence_to_citation(item: AuthorizedEvidence) -> Citation:
    """Build a contract-compliant ``Citation`` from an authorized evidence record."""
    return Citation(
        document_id=item.id,
        source=item.source,
        source_ref=item.source_ref,
        page=item.page,
        status=item.status,
    )


def build_verified_citations(
    cited_document_ids: Sequence[str],
    authorized_evidence: Sequence[AuthorizedEvidence],
    *,
    response_language: LanguageCode = "ar",
) -> tuple[list[Citation], list[str]]:
    """Verify LLM-cited document IDs strictly against the authorized evidence pool.

    Returns ``(verified_citations, warnings)``. Unknown or unauthorized IDs are
    never included in the returned citations list.
    """
    evidence_by_id = {item.id: item for item in authorized_evidence}
    verified: list[Citation] = []
    seen_ids: set[str] = set()
    invalid_ids: list[str] = []

    for doc_id in cited_document_ids:
        cleaned = doc_id.strip()
        if not cleaned or cleaned in seen_ids:
            continue
        record = evidence_by_id.get(cleaned)
        if record is None:
            invalid_ids.append(cleaned)
            continue
        seen_ids.add(cleaned)
        verified.append(evidence_to_citation(record))

    warnings: list[str] = []
    if invalid_ids:
        if response_language == "ar":
            warnings.append(
                "تم استبعاد مراجع غير موثقة لم تظهر ضمن الأدلة المصرح بها في هذا الاستعلام."
            )
        else:
            warnings.append(
                "Unverified citation IDs not present in the authorized evidence were removed."
            )

    return verified, warnings


def default_citations_from_evidence(
    evidence: Sequence[AuthorizedEvidence],
    *,
    max_items: int = 3,
) -> list[Citation]:
    """Create verified citations directly from resolved authorized records."""
    seen: set[str] = set()
    citations: list[Citation] = []
    for item in evidence:
        if item.id in seen:
            continue
        seen.add(item.id)
        citations.append(evidence_to_citation(item))
        if len(citations) >= max_items:
            break
    return citations
