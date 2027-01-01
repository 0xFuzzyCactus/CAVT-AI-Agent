"""Pending follow-up extraction and uncertain-status flagging (Task 12 / Issue #13).

Scans authorized correspondence records for confirmed pending actions (awaited
replies, open deadlines, required reports) and explicitly separates items with
uncertain/unconfirmed closure status (``status == "unknown"``, verbal/unarchived
confirmations, or low-quality scans).
"""

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from src.agent.citations import build_verified_citations, default_citations_from_evidence
from src.agent.llm import LLMProvider, load_prompt
from src.agent.schemas import AgentResponse, AuthorizedEvidence, LanguageCode, QueryRequest
from src.agent.versioning import LOW_OCR_QUALITY_THRESHOLD

FollowUpCertainty = Literal["confirmed_pending", "uncertain"]

_FOLLOWUP_CUES = (
    "متابعة معلّقة",
    "متابعة معلقة",
    "متابعة فورية",
    "تحتاج المراسلة إلى متابعة",
    "تحتاج إلى متابعة",
    "بانتظار رد",
    "بانتظار الرد",
    "لم يرد رد",
    "لم يصل أي كتاب",
    "follow-up",
    "follow up",
    "pending",
    "awaiting reply",
    "awaiting response",
    "no confirmation",
    "no receiving inspection",
    "action required",
    "corrective action",
)

_UNCERTAIN_CUES = (
    "غير محسومة",
    "غير مؤكدة",
    "غير مؤكد",
    "لا يوجد إشعار رسمي",
    "لا تحتوي هذه المراسلة على ختم اعتماد",
    "uncertain",
    "unconfirmed",
    "not archived",
    "no receiving inspection sign-off",
    "status remains unconfirmed",
)

_DUE_DATE_RE = re.compile(
    r"(?:قبل\s+تاريخ|موعد\s+أقصاه|before|by|due(?:\s+date)?)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2})",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class FollowUpCandidate:
    """Structured follow-up item tied to a single authorized correspondence record."""

    document_id: str
    title: str
    source: str
    source_ref: str
    page: int | None
    date: str
    status: str
    certainty: FollowUpCertainty
    due_date: str | None
    evidence_excerpt: str


@dataclass(frozen=True, slots=True)
class FollowUpExtractionResult:
    """Follow-up response bundled with classified candidates and observed latency."""

    response: AgentResponse
    items: list[FollowUpCandidate] = field(default_factory=list)
    confirmed_ids: list[str] = field(default_factory=list)
    uncertain_ids: list[str] = field(default_factory=list)
    latency_ms: float = 0.0


def _matches_any(haystack: str, cues: Sequence[str]) -> bool:
    return any(cue in haystack for cue in cues)


def extract_followup_candidates(
    evidence: Sequence[AuthorizedEvidence],
) -> list[FollowUpCandidate]:
    """Identify authorized records that require follow-up and classify certainty."""
    candidates: list[FollowUpCandidate] = []

    for item in evidence:
        haystack = f"{item.title} {item.source_ref} {item.text}".casefold()
        has_followup_cue = _matches_any(haystack, _FOLLOWUP_CUES)
        has_uncertain_cue = _matches_any(haystack, _UNCERTAIN_CUES)
        is_unknown_status = item.status == "unknown"
        is_low_ocr = item.ocr_quality is not None and item.ocr_quality < LOW_OCR_QUALITY_THRESHOLD

        if not (has_followup_cue or has_uncertain_cue):
            continue

        certainty: FollowUpCertainty = (
            "uncertain"
            if (is_unknown_status or has_uncertain_cue or is_low_ocr)
            else "confirmed_pending"
        )
        due_match = _DUE_DATE_RE.search(item.text)
        due_date = due_match.group(1) if due_match else None

        candidates.append(
            FollowUpCandidate(
                document_id=item.id,
                title=item.title,
                source=item.source,
                source_ref=item.source_ref,
                page=item.page,
                date=item.date,
                status=item.status,
                certainty=certainty,
                due_date=due_date,
                evidence_excerpt=item.text[:260].strip(),
            )
        )

    # Show confirmed pending follow-ups first, then uncertain items, ordered by date.
    candidates.sort(
        key=lambda c: (0 if c.certainty == "confirmed_pending" else 1, c.date, c.document_id)
    )
    return candidates


def _followup_warnings(
    candidates: Sequence[FollowUpCandidate],
    evidence_by_id: dict[str, AuthorizedEvidence],
    *,
    response_language: LanguageCode,
) -> list[str]:
    warnings: list[str] = []
    for item in candidates:
        if item.certainty == "uncertain":
            if response_language == "ar":
                warnings.append(
                    f"حالة الإغلاق غير محسومة/غير مؤكدة للوثيقة {item.document_id} "
                    f"({item.source_ref}، الحالة: {item.status})؛ يُرجى التحقق المباشر من المصدر."
                )
            else:
                warnings.append(
                    f"Closure status is uncertain/unconfirmed for record {item.document_id} "
                    f"({item.source_ref}, status={item.status}); verify directly with the owner."
                )

        record = evidence_by_id.get(item.document_id)
        if (
            record is not None
            and record.ocr_quality is not None
            and record.ocr_quality < LOW_OCR_QUALITY_THRESHOLD
        ):
            pct = int(round(record.ocr_quality * 100))
            if response_language == "ar":
                warnings.append(
                    f"جودة المسح الضوئي (OCR) منخفضة ({pct}%) للوثيقة {record.id} "
                    f"({record.source_ref})."
                )
            else:
                warnings.append(
                    f"Low OCR quality ({pct}%) on scanned record {record.id} ({record.source_ref})."
                )
    return warnings


def _format_followup_context(
    *,
    query: str,
    response_language: LanguageCode,
    candidates: Sequence[FollowUpCandidate],
    evidence_by_id: dict[str, AuthorizedEvidence],
) -> str:
    lines: list[str] = [
        f"Requested response language: {response_language}",
        f"User question: {query}",
        "",
        "Pre-classified authorized follow-up candidates:",
    ]
    for idx, cand in enumerate(candidates, start=1):
        rec = evidence_by_id[cand.document_id]
        due_part = f" | due_date={cand.due_date}" if cand.due_date else ""
        lines.append(
            f"[{idx}] document_id={cand.document_id} | certainty={cand.certainty} | "
            f"status={cand.status} | source={cand.source} | source_ref={cand.source_ref} | "
            f"page={cand.page} | date={cand.date}{due_part} | title={cand.title}"
        )
        lines.append(f"TEXT: {rec.text}")
        lines.append("")

    return "\n".join(lines).strip()


def _deduplicate(*groups: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    merged: list[str] = []
    for group in groups:
        for item in group:
            cleaned = item.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                merged.append(cleaned)
    return merged


def identify_pending_followups(
    request: QueryRequest,
    authorized_evidence: Sequence[AuthorizedEvidence],
    *,
    llm: LLMProvider,
) -> FollowUpExtractionResult:
    """Extract pending follow-up correspondence and flag uncertain statuses (Task 12)."""
    started = time.perf_counter()
    candidates = extract_followup_candidates(authorized_evidence)

    if not candidates:
        if request.language == "ar":
            answer = (
                "لم يتم العثور على مراسلات مصرح لك بها تشير إلى متابعات معلقة أو حالات "
                "غير محسومة في هذا النطاق."
            )
            warn = "لا توجد أدلة على متابعات معلقة ضمن الوثائق المصرح بها."
        else:
            answer = (
                "No authorized correspondence records indicating pending or uncertain "
                "follow-ups were found."
            )
            warn = "No pending follow-up evidence was found in authorized records."

        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        return FollowUpExtractionResult(
            response=AgentResponse(
                answer=answer,
                citations=[],
                warnings=[warn],
                filing_suggestion=None,
            ),
            items=[],
            confirmed_ids=[],
            uncertain_ids=[],
            latency_ms=elapsed_ms,
        )

    evidence_by_id = {item.id: item for item in authorized_evidence}
    candidate_records = [evidence_by_id[c.document_id] for c in candidates]
    system_prompt = load_prompt("pending_followups.md")
    user_payload = _format_followup_context(
        query=request.query,
        response_language=request.language,
        candidates=candidates,
        evidence_by_id=evidence_by_id,
    )
    llm_output = llm.generate_with_prompt(
        system_instruction=system_prompt,
        user_payload=user_payload,
    )

    verified_citations, citation_warnings = build_verified_citations(
        llm_output.cited_document_ids,
        candidate_records,
        response_language=request.language,
    )
    if not verified_citations and not llm_output.insufficient_evidence:
        verified_citations = default_citations_from_evidence(candidate_records, max_items=5)

    deterministic_warnings = _followup_warnings(
        candidates,
        evidence_by_id,
        response_language=request.language,
    )
    all_warnings = _deduplicate(deterministic_warnings, citation_warnings, llm_output.warnings)

    response = AgentResponse(
        answer=llm_output.answer.strip(),
        citations=verified_citations,
        warnings=all_warnings,
        filing_suggestion=None,
    )
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    return FollowUpExtractionResult(
        response=response,
        items=candidates,
        confirmed_ids=[c.document_id for c in candidates if c.certainty == "confirmed_pending"],
        uncertain_ids=[c.document_id for c in candidates if c.certainty == "uncertain"],
        latency_ms=elapsed_ms,
    )
