"""Document version resolution, competing-draft detection, and evidence quality checks.

Enforces the core CAVT versioning policy (AGENTS.md / T1):
- Select the latest explicitly ``approved`` version within its ``family_id``,
  even when a newer ``draft`` exists.
- Surface authorized prior versions (``superseded`` or older ``approved``).
- Preserve ``unknown`` approval status without guessing approval.
- Emit explicit warnings for newer unapproved drafts, missing approved versions,
  unknown approval statuses, and low-quality Arabic/English OCR scans.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field

from src.agent.schemas import AuthorizedEvidence, LanguageCode

LOW_OCR_QUALITY_THRESHOLD = 0.75


@dataclass(frozen=True, slots=True)
class FamilyVersionResolution:
    """Version breakdown for a single ``family_id`` across authorized evidence."""

    family_id: str
    selected_approved: AuthorizedEvidence | None
    equivalent_approved: list[AuthorizedEvidence] = field(default_factory=list)
    competing_drafts: list[AuthorizedEvidence] = field(default_factory=list)
    prior_versions: list[AuthorizedEvidence] = field(default_factory=list)
    unknown_records: list[AuthorizedEvidence] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class VersioningReport:
    """Aggregated version-resolution output passed to the LLM and response builder."""

    primary_family: FamilyVersionResolution | None
    all_families: list[FamilyVersionResolution] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _version_sort_key(item: AuthorizedEvidence) -> tuple[int, str, float]:
    return (item.version, item.date, item.rerank_score)


def _deduplicate(messages: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for msg in messages:
        cleaned = msg.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            unique.append(cleaned)
    return unique


def _resolve_single_family(
    family_id: str,
    records: Sequence[AuthorizedEvidence],
    *,
    preferred_language: LanguageCode,
) -> FamilyVersionResolution:
    approved = sorted(
        (r for r in records if r.status == "approved"),
        key=lambda r: (r.version, r.date, r.language == preferred_language, r.rerank_score),
        reverse=True,
    )
    drafts = sorted(
        (r for r in records if r.status == "draft"),
        key=_version_sort_key,
        reverse=True,
    )
    superseded = sorted(
        (r for r in records if r.status == "superseded"),
        key=_version_sort_key,
        reverse=True,
    )
    unknown = sorted(
        (r for r in records if r.status == "unknown"),
        key=_version_sort_key,
        reverse=True,
    )

    selected_approved: AuthorizedEvidence | None = None
    equivalent_approved: list[AuthorizedEvidence] = []
    older_approved: list[AuthorizedEvidence] = []

    if approved:
        selected_approved = approved[0]
        for other in approved[1:]:
            if other.version == selected_approved.version:
                equivalent_approved.append(other)
            else:
                older_approved.append(other)

    prior_versions = sorted(
        [*older_approved, *superseded],
        key=_version_sort_key,
        reverse=True,
    )

    warnings: list[str] = []
    if selected_approved is not None:
        newer_drafts = [
            d
            for d in drafts
            if (d.version, d.date) > (selected_approved.version, selected_approved.date)
        ]
        for draft in newer_drafts:
            if preferred_language == "ar":
                warnings.append(
                    f"توجد مسودة أحدث غير معتمدة (الإصدار {draft.version}، {draft.id} / "
                    f"{draft.source_ref}) بتاريخ {draft.date}؛ لا يُعمل بها قبل الاعتماد الرسمي."
                )
            else:
                warnings.append(
                    f"A newer unapproved draft exists (v{draft.version}, {draft.id} / "
                    f"{draft.source_ref}, dated {draft.date}); do not treat it as approved."
                )
    elif drafts:
        latest_draft = drafts[0]
        if preferred_language == "ar":
            warnings.append(
                f"لا يوجد إصدار معتمد متاح للعائلة {family_id}؛ أحدث وثيقة متاحة هي مسودة "
                f"غير معتمدة (الإصدار {latest_draft.version}، {latest_draft.id})."
            )
        else:
            warnings.append(
                f"No approved version was found for family {family_id}; the latest available "
                f"record is an unapproved draft (v{latest_draft.version}, {latest_draft.id})."
            )

    for rec in unknown:
        if preferred_language == "ar":
            warnings.append(
                f"حالة الاعتماد غير معروفة (unknown) للوثيقة {rec.id} ({rec.source_ref})."
            )
        else:
            warnings.append(f"Approval status is unknown for record {rec.id} ({rec.source_ref}).")

    for rec in records:
        if rec.ocr_quality is not None and rec.ocr_quality < LOW_OCR_QUALITY_THRESHOLD:
            pct = int(round(rec.ocr_quality * 100))
            if preferred_language == "ar":
                warnings.append(
                    f"جودة المسح الضوئي (OCR) منخفضة ({pct}%) للوثيقة {rec.id} "
                    f"({rec.source_ref})؛ يُرجى التحقق من النص الأصلي."
                )
            else:
                warnings.append(
                    f"Low OCR quality ({pct}%) detected on scanned record {rec.id} "
                    f"({rec.source_ref}); verify against the original scan."
                )

    return FamilyVersionResolution(
        family_id=family_id,
        selected_approved=selected_approved,
        equivalent_approved=equivalent_approved,
        competing_drafts=drafts,
        prior_versions=prior_versions,
        unknown_records=unknown,
        warnings=_deduplicate(warnings),
    )


def resolve_versions(
    authorized_evidence: Sequence[AuthorizedEvidence],
    *,
    response_language: LanguageCode = "ar",
) -> VersioningReport:
    """Group authorized evidence by ``family_id`` and resolve authoritative versions."""
    if not authorized_evidence:
        return VersioningReport(primary_family=None, all_families=[], warnings=[])

    grouped: dict[str, list[AuthorizedEvidence]] = defaultdict(list)
    family_order: list[str] = []
    for item in authorized_evidence:
        if item.family_id not in grouped:
            family_order.append(item.family_id)
        grouped[item.family_id].append(item)

    resolutions = [
        _resolve_single_family(
            family_id,
            grouped[family_id],
            preferred_language=response_language,
        )
        for family_id in family_order
    ]

    primary = resolutions[0]
    all_warnings = _deduplicate([w for res in resolutions for w in res.warnings])
    return VersioningReport(
        primary_family=primary,
        all_families=resolutions,
        warnings=all_warnings,
    )
