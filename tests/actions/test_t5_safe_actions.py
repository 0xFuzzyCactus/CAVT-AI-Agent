"""T5 safe-action tests for simulated human review and audit trail (Task 09 / Issue #10)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi.testclient import TestClient

from src.api.access import AuthorizedRepository
from src.api.auth import SessionStore
from src.api.main import create_app
from src.api.reviews import ReviewService
from src.api.schemas import FilingSuggestion

FIXTURES_FILE = Path(__file__).resolve().parents[2] / "data" / "fixtures" / "initial_samples.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _sample_filing(folder: str = "/Shared/Training/Reports/2026") -> dict[str, object]:
    return {
        "category": "Training Reports",
        "owner_department": "Training & Quality",
        "folder": folder,
        "tags": ["training", "report", "quality"],
        "guide_ref": "GUIDE-SEC-3.2",
        "rationale": "Classification guide section GUIDE-SEC-3.2 maps training reports here.",
    }


def _build_client() -> tuple[TestClient, ReviewService, dict[str, str]]:
    store = SessionStore()
    tokens = {
        "staff": store.issue_session(
            user_id="user-staff",
            username="staff.demo",
            roles=("staff",),
        ),
        "manager": store.issue_session(
            user_id="user-manager",
            username="manager.demo",
            roles=("manager",),
        ),
        "admin": store.issue_session(
            user_id="user-admin",
            username="admin.demo",
            roles=("admin",),
        ),
    }
    reviews = ReviewService()
    reviews.register_proposal(
        action_id="ACT-T5-APPROVE",
        document_id="DOC-008",
        suggestion=FilingSuggestion.model_validate(_sample_filing()),
    )
    app = create_app(
        session_store=store,
        repository=AuthorizedRepository(),
        review_service=reviews,
    )
    return TestClient(app), reviews, tokens


def test_t5_unauthenticated_and_unauthorized_reviewer_are_rejected() -> None:
    before_hash = _sha256(FIXTURES_FILE)
    client, _reviews, tokens = _build_client()
    payload = {
        "action_id": "ACT-UNAUTH-01",
        "document_id": "DOC-008",
        "decision": "approve",
        "confirmed": True,
    }

    # Unauthenticated caller -> 401
    unauth = client.post("/reviews", json=payload)
    assert unauth.status_code == 401
    assert unauth.json()["error_code"] == "unauthorized"

    # Standard staff lacks reviewer role -> 403
    staff_res = client.post(
        "/reviews",
        json=payload,
        headers={"Authorization": f"Bearer {tokens['staff']}"},
    )
    assert staff_res.status_code == 403
    assert staff_res.json()["error_code"] == "access_denied"

    # Standard staff cannot inspect audit logs -> 403
    staff_audit = client.get(
        "/reviews/audit",
        headers={"Authorization": f"Bearer {tokens['staff']}"},
    )
    assert staff_audit.status_code == 403

    # Audit log must still be empty when checked by an authorized manager.
    mgr_audit = client.get(
        "/reviews/audit",
        headers={"Authorization": f"Bearer {tokens['manager']}"},
    )
    assert mgr_audit.status_code == 200
    assert mgr_audit.json() == []
    assert _sha256(FIXTURES_FILE) == before_hash


def test_t5_missing_confirmation_and_spoofed_actor_are_rejected() -> None:
    before_hash = _sha256(FIXTURES_FILE)
    client, _reviews, tokens = _build_client()
    headers = {"Authorization": f"Bearer {tokens['manager']}"}

    # Approve without explicit confirmation -> 422
    no_confirm_approve = client.post(
        "/reviews",
        json={
            "action_id": "ACT-NO-CONFIRM-1",
            "document_id": "DOC-008",
            "decision": "approve",
            "confirmed": False,
        },
        headers=headers,
    )
    assert no_confirm_approve.status_code == 422

    # Override without explicit confirmation -> 422
    no_confirm_override = client.post(
        "/reviews",
        json={
            "action_id": "ACT-NO-CONFIRM-2",
            "document_id": "DOC-008",
            "decision": "override",
            "confirmed": False,
            "override": _sample_filing("/Shared/Training/Reports/2026/Q2"),
        },
        headers=headers,
    )
    assert no_confirm_override.status_code == 422

    # Override missing replacement filing payload -> 422
    missing_override = client.post(
        "/reviews",
        json={
            "action_id": "ACT-NO-PAYLOAD",
            "document_id": "DOC-008",
            "decision": "override",
            "confirmed": True,
        },
        headers=headers,
    )
    assert missing_override.status_code == 422

    # Spoofed actor field from client -> 422 (extra="forbid")
    spoof_actor = client.post(
        "/reviews",
        json={
            "action_id": "ACT-SPOOF",
            "document_id": "DOC-008",
            "decision": "approve",
            "confirmed": True,
            "actor": "admin.demo",
        },
        headers=headers,
    )
    assert spoof_actor.status_code == 422

    audit = client.get("/reviews/audit", headers=headers)
    assert audit.status_code == 200
    assert audit.json() == []
    assert _sha256(FIXTURES_FILE) == before_hash


def test_t5_rejection_override_and_approval_simulation_keep_sources_unchanged() -> None:
    before_hash = _sha256(FIXTURES_FILE)
    client, _reviews, tokens = _build_client()
    mgr_headers = {"Authorization": f"Bearer {tokens['manager']}"}

    # 1) Rejection records minimal audit with applied_filing=None.
    reject_res = client.post(
        "/reviews",
        json={
            "action_id": "ACT-T5-REJECT",
            "document_id": "DOC-008",
            "decision": "reject",
            "confirmed": False,
            "reason": "Document belongs to a different quarter.",
        },
        headers=mgr_headers,
    )
    assert reject_res.status_code == 200
    reject_body = reject_res.json()
    assert reject_body["actor"] == "manager.demo"
    assert reject_body["decision"] == "reject"
    assert reject_body["simulated"] is True
    assert reject_body["source_modified"] is False
    assert reject_body["applied_filing"] is None

    # 2) Authorized override with explicit confirmation records overridden filing.
    override_payload = _sample_filing("/Shared/Training/Reports/2026/Q3")
    override_res = client.post(
        "/reviews",
        json={
            "action_id": "ACT-T5-OVERRIDE",
            "document_id": "DOC-008",
            "decision": "override",
            "confirmed": True,
            "override": override_payload,
            "reason": "Move filing target to Q3 subfolder.",
        },
        headers=mgr_headers,
    )
    assert override_res.status_code == 200
    override_body = override_res.json()
    assert override_body["actor"] == "manager.demo"
    assert override_body["decision"] == "override"
    assert override_body["simulated"] is True
    assert override_body["source_modified"] is False
    assert override_body["applied_filing"]["folder"] == "/Shared/Training/Reports/2026/Q3"

    # 3) Authorized approval resolves registered proposal and prevents duplicate replay.
    approve_res = client.post(
        "/reviews",
        json={
            "action_id": "ACT-T5-APPROVE",
            "document_id": "DOC-008",
            "decision": "approve",
            "confirmed": True,
        },
        headers=mgr_headers,
    )
    assert approve_res.status_code == 200
    approve_body = approve_res.json()
    assert approve_body["actor"] == "manager.demo"
    assert approve_body["decision"] == "approve"
    assert approve_body["simulated"] is True
    assert approve_body["source_modified"] is False
    assert approve_body["applied_filing"]["guide_ref"] == "GUIDE-SEC-3.2"

    # Replaying the same action_id -> 409 Conflict
    replay_res = client.post(
        "/reviews",
        json={
            "action_id": "ACT-T5-APPROVE",
            "document_id": "DOC-008",
            "decision": "approve",
            "confirmed": True,
        },
        headers=mgr_headers,
    )
    assert replay_res.status_code == 409

    # Audit log contains all 3 minimal entries and fixtures remain bit-for-bit unchanged.
    audit_res = client.get("/reviews/audit", headers=mgr_headers)
    assert audit_res.status_code == 200
    action_ids = [entry["action_id"] for entry in audit_res.json()]
    assert action_ids == ["ACT-T5-REJECT", "ACT-T5-OVERRIDE", "ACT-T5-APPROVE"]
    assert _sha256(FIXTURES_FILE) == before_hash


def test_t5_reviewer_cannot_act_on_or_see_audit_for_higher_privilege_document() -> None:
    client, _reviews, tokens = _build_client()
    mgr_headers = {"Authorization": f"Bearer {tokens['manager']}"}
    admin_headers = {"Authorization": f"Bearer {tokens['admin']}"}

    # Manager attempting to review admin-only DOC-006 receives identical 404 as DOC-999.
    mgr_restricted = client.post(
        "/reviews",
        json={
            "action_id": "ACT-PRIV-1",
            "document_id": "DOC-006",
            "decision": "approve",
            "confirmed": True,
        },
        headers=mgr_headers,
    )
    mgr_missing = client.post(
        "/reviews",
        json={
            "action_id": "ACT-PRIV-2",
            "document_id": "DOC-999",
            "decision": "approve",
            "confirmed": True,
        },
        headers=mgr_headers,
    )
    assert mgr_restricted.status_code == 404
    assert mgr_missing.status_code == 404
    assert mgr_restricted.json() == mgr_missing.json()

    # Admin legitimately reviews admin-only DOC-006.
    admin_res = client.post(
        "/reviews",
        json={
            "action_id": "ACT-ADMIN-006",
            "document_id": "DOC-006",
            "decision": "approve",
            "confirmed": True,
        },
        headers=admin_headers,
    )
    assert admin_res.status_code == 200
    assert admin_res.json()["actor"] == "admin.demo"

    # Manager listing audit logs must NOT see the admin-only DOC-006 audit record.
    mgr_audit = client.get("/reviews/audit", headers=mgr_headers)
    assert mgr_audit.status_code == 200
    assert all(entry["document_id"] != "DOC-006" for entry in mgr_audit.json())

    # Admin sees it.
    admin_audit = client.get("/reviews/audit", headers=admin_headers)
    assert admin_audit.status_code == 200
    assert any(entry["action_id"] == "ACT-ADMIN-006" for entry in admin_audit.json())
