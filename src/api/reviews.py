"""Simulated human review and minimal audit service for filing suggestions (Task 09 / T5).

Security and governance invariants:
- Only server-verified reviewer roles (``manager``, ``admin``) may submit or view
  review decisions; ``staff`` and unauthenticated callers are rejected.
- Reviewers may only act on documents they are currently authorized to access
  (existence-masked ``404`` for missing or higher-privilege documents).
- Approvals and overrides require explicit human confirmation (``confirmed=True``).
- Every executed decision is strictly simulated (``simulated=True``) and never
  modifies, moves, approves, or deletes official records (``source_modified=False``).
- Audit records retain minimal metadata (actor, timestamp, decision, action ID)
  and are permission-filtered when listed so restricted document IDs never leak.
"""

from __future__ import annotations

import datetime
import secrets
import threading

from src.api.access import AuthorizedRepository
from src.api.auth import SessionUser
from src.api.schemas import (
    FilingSuggestion,
    ReviewAuditRecord,
    ReviewDecisionRequest,
    RoleName,
)

REVIEWER_ROLES: frozenset[RoleName] = frozenset({"manager", "admin"})


class ReviewError(Exception):
    """Base exception for simulated human review failures."""


class ReviewerForbiddenError(ReviewError):
    """Raised when a verified session lacks an authorized reviewer role."""


class ReviewTargetUnavailableError(ReviewError):
    """Raised when the target document is missing or unauthorized (existence-masked)."""


class ReviewConfirmationRequiredError(ReviewError):
    """Raised when an approval or override lacks explicit human confirmation."""


class DuplicateActionError(ReviewError):
    """Raised when a review decision is replayed for an already-decided action_id."""


def _utc_now_iso() -> str:
    return datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _has_reviewer_role(session: SessionUser) -> bool:
    return bool(session.active and session.roles and session.roles.intersection(REVIEWER_ROLES))


class ReviewService:
    """In-memory simulated human approval processor with minimal audit logging."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._pending_proposals: dict[str, tuple[str, FilingSuggestion]] = {}
        self._decided_action_ids: set[str] = set()
        self._audit_log: list[ReviewAuditRecord] = []

    def register_proposal(
        self,
        *,
        action_id: str,
        document_id: str,
        suggestion: FilingSuggestion,
    ) -> None:
        """Register a pending filing suggestion so ``approve`` can capture it automatically."""
        with self._lock:
            self._pending_proposals[action_id] = (document_id, suggestion.model_copy(deep=True))

    def submit_review(
        self,
        session: SessionUser,
        request: ReviewDecisionRequest,
        repository: AuthorizedRepository,
    ) -> ReviewAuditRecord:
        """Validate authorization, confirmation, and document access, then log a simulation."""
        if not _has_reviewer_role(session):
            raise ReviewerForbiddenError("Reviewer role is required for human approval actions.")

        if request.decision in ("approve", "override") and not request.confirmed:
            raise ReviewConfirmationRequiredError(
                "Explicit human confirmation (confirmed=true) is required."
            )

        # Re-check live document access before accepting a review decision (existence-masked).
        authorized_doc = repository.get_authorized_document(session, request.document_id)
        if authorized_doc is None:
            raise ReviewTargetUnavailableError("Requested record is unavailable.")

        with self._lock:
            if request.action_id in self._decided_action_ids:
                raise DuplicateActionError("Review action has already been recorded.")

            applied_filing: FilingSuggestion | None
            if request.decision == "reject":
                applied_filing = None
            elif request.decision == "override":
                applied_filing = request.override
            else:
                # approve: use explicit override payload if supplied, else registered proposal.
                pending = self._pending_proposals.get(request.action_id)
                if request.override is not None:
                    applied_filing = request.override
                elif pending is not None and pending[0] == request.document_id:
                    applied_filing = pending[1]
                else:
                    applied_filing = None

            audit_record = ReviewAuditRecord(
                audit_id=f"AUD-{secrets.token_hex(4).upper()}",
                action_id=request.action_id,
                document_id=request.document_id,
                actor=session.username,
                decision=request.decision,
                decided_at=_utc_now_iso(),
                simulated=True,
                source_modified=False,
                applied_filing=applied_filing,
            )

            self._decided_action_ids.add(request.action_id)
            self._pending_proposals.pop(request.action_id, None)
            self._audit_log.append(audit_record)
            return audit_record.model_copy(deep=True)

    def list_audit_records(
        self,
        session: SessionUser,
        repository: AuthorizedRepository,
    ) -> list[ReviewAuditRecord]:
        """Return audit records visible to an authorized reviewer without restricted-doc leaks."""
        if not _has_reviewer_role(session):
            raise ReviewerForbiddenError("Reviewer role is required to inspect review audit logs.")

        with self._lock:
            snapshot = tuple(self._audit_log)

        # Deduplicate live permission checks within this single request only
        # (never cached across requests) while preserving get_authorized_document semantics.
        checked_doc_ids: dict[str, bool] = {}
        visible: list[ReviewAuditRecord] = []
        for record in snapshot:
            allowed = checked_doc_ids.get(record.document_id)
            if allowed is None:
                allowed = (
                    repository.get_authorized_document(session, record.document_id) is not None
                )
                checked_doc_ids[record.document_id] = allowed
            if allowed:
                visible.append(record.model_copy(deep=True))
        return visible
