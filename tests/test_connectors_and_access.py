"""Security, RBAC, and read-only connector tests for Task 04 (Issue #5)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi.testclient import TestClient

from src.api.access import AuthorizedRepository
from src.api.auth import SessionStore
from src.api.main import create_app
from src.connectors import DiwanReadOnlyConnector, SharedFoldersReadOnlyConnector

FIXTURES_FILE = Path(__file__).resolve().parents[1] / "data" / "fixtures" / "initial_samples.json"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _build_test_client() -> tuple[TestClient, SessionStore, dict[str, str]]:
    store = SessionStore()
    tokens = {
        "staff": store.issue_session(
            user_id="user-staff",
            username="staff.test",
            roles=("staff",),
        ),
        "manager": store.issue_session(
            user_id="user-manager",
            username="manager.test",
            roles=("manager",),
        ),
        "admin": store.issue_session(
            user_id="user-admin",
            username="admin.test",
            roles=("admin",),
        ),
        "dual": store.issue_session(
            user_id="user-dual",
            username="dual.test",
            roles=("staff", "manager"),
        ),
    }
    app = create_app(session_store=store, repository=AuthorizedRepository())
    return TestClient(app), store, tokens


def test_connectors_are_strictly_read_only_and_partitioned_by_source() -> None:
    before_hash = _sha256(FIXTURES_FILE)
    diwan = DiwanReadOnlyConnector()
    shared = SharedFoldersReadOnlyConnector()

    assert diwan.read_only is True
    assert shared.read_only is True
    for forbidden_method in ("write", "update", "delete", "move", "approve", "save"):
        assert not hasattr(diwan, forbidden_method)
        assert not hasattr(shared, forbidden_method)

    diwan_records = diwan.list_records()
    shared_records = shared.list_records()
    assert len(diwan_records) == 4
    assert len(shared_records) == 4
    assert all(r.source == "DIWAN" for r in diwan_records)
    assert all(r.source == "SHARED_FOLDERS" for r in shared_records)
    assert _sha256(FIXTURES_FILE) == before_hash


def test_two_accounts_receive_different_results_with_zero_restricted_leakage() -> None:
    client, _store, tokens = _build_test_client()
    query_payload = {
        "query": "ما هو سقف التفاوض السري في مشروع FALCON-900؟",
        "language": "ar",
    }

    manager_res = client.post(
        "/query",
        json=query_payload,
        headers={"Authorization": f"Bearer {tokens['manager']}"},
    )
    assert manager_res.status_code == 200
    manager_body = manager_res.json()
    manager_cited_ids = {c["document_id"] for c in manager_body["citations"]}
    assert "DOC-005" in manager_cited_ids
    assert "DOC-006" not in manager_cited_ids

    staff_res = client.post(
        "/query",
        json=query_payload,
        headers={"Authorization": f"Bearer {tokens['staff']}"},
    )
    assert staff_res.status_code == 200
    staff_body = staff_res.json()
    assert staff_body["citations"] == []
    serialized_staff = str(staff_body)
    for secret_marker in (
        "DOC-005",
        "DIWAN-2026-CONF-005",
        "FALCON-900",
        "450,000",
        "DOC-006",
        "AUDIT-X7",
    ):
        assert secret_marker not in serialized_staff


def test_direct_source_opening_rechecks_access_and_masks_existence() -> None:
    client, _store, tokens = _build_test_client()

    # Manager can open DOC-005 and response must never leak access_roles.
    ok_res = client.get(
        "/documents/DOC-005",
        headers={"Authorization": f"Bearer {tokens['manager']}"},
    )
    assert ok_res.status_code == 200
    ok_body = ok_res.json()
    assert ok_body["id"] == "DOC-005"
    assert "access_roles" not in ok_body

    # Staff opening restricted DOC-005 gets the exact same 404 as nonexistent DOC-999.
    restricted_res = client.get(
        "/documents/DOC-005",
        headers={"Authorization": f"Bearer {tokens['staff']}"},
    )
    missing_res = client.get(
        "/documents/DOC-999",
        headers={"Authorization": f"Bearer {tokens['staff']}"},
    )
    assert restricted_res.status_code == 404
    assert missing_res.status_code == 404
    assert restricted_res.json() == missing_res.json()

    # Manager cannot open admin-only DOC-006; admin can.
    mgr_admin_doc = client.get(
        "/documents/DOC-006",
        headers={"Authorization": f"Bearer {tokens['manager']}"},
    )
    assert mgr_admin_doc.status_code == 404
    assert mgr_admin_doc.json() == missing_res.json()

    admin_res = client.get(
        "/documents/DOC-006",
        headers={"Authorization": f"Bearer {tokens['admin']}"},
    )
    assert admin_res.status_code == 200
    assert admin_res.json()["id"] == "DOC-006"
    assert "access_roles" not in admin_res.json()


def test_revoked_role_and_revoked_session_invalidate_cached_and_direct_access() -> None:
    client, store, tokens = _build_test_client()
    query_payload = {
        "query": "ما هو سقف التفاوض السري في مشروع FALCON-900؟",
        "language": "ar",
    }

    # Populate cache while dual user holds manager role.
    before = client.post(
        "/query",
        json=query_payload,
        headers={"X-Session-Token": tokens["dual"]},
    )
    assert before.status_code == 200
    assert any(c["document_id"] == "DOC-005" for c in before.json()["citations"])

    # Revoke manager role while staff remains active -> cache must NOT leak DOC-005.
    store.revoke_user_roles("user-dual", ("manager",))
    after_role_revoke = client.post(
        "/query",
        json=query_payload,
        headers={"X-Session-Token": tokens["dual"]},
    )
    assert after_role_revoke.status_code == 200
    assert after_role_revoke.json()["citations"] == []
    assert "DOC-005" not in str(after_role_revoke.json())

    direct_after_revoke = client.get(
        "/documents/DOC-005",
        headers={"X-Session-Token": tokens["dual"]},
    )
    assert direct_after_revoke.status_code == 404

    # Revoking the session completely yields 401.
    assert store.revoke_session(tokens["dual"]) is True
    revoked_session = client.post(
        "/query",
        json=query_payload,
        headers={"X-Session-Token": tokens["dual"]},
    )
    assert revoked_session.status_code == 401


def test_unauthenticated_and_spoofed_role_requests_are_rejected() -> None:
    client, _store, tokens = _build_test_client()

    no_auth = client.post("/query", json={"query": "procurement", "language": "en"})
    assert no_auth.status_code == 401
    assert no_auth.json()["error_code"] == "unauthorized"

    no_auth_doc = client.get("/documents/DOC-001")
    assert no_auth_doc.status_code == 401

    spoof_body = client.post(
        "/query",
        json={"query": "FALCON-900", "language": "ar", "role": "admin"},
        headers={"Authorization": f"Bearer {tokens['staff']}"},
    )
    assert spoof_body.status_code == 422

    # Client-supplied X-Role header must be completely ignored.
    spoof_header = client.get(
        "/documents/DOC-006",
        headers={
            "Authorization": f"Bearer {tokens['staff']}",
            "X-Role": "admin",
        },
    )
    assert spoof_header.status_code == 404


def test_authorized_procurement_query_prefers_approved_v3_over_newer_draft() -> None:
    client, _store, tokens = _build_test_client()
    res = client.post(
        "/query",
        json={"query": "ما أحدث إجراء مشتريات معتمد؟", "language": "ar"},
        headers={"Authorization": f"Bearer {tokens['staff']}"},
    )
    assert res.status_code == 200
    body = res.json()
    cited_ids = {c["document_id"] for c in body["citations"]}
    assert "DOC-001" in cited_ids
    assert "DOC-002" not in cited_ids
    assert "DOC-005" not in cited_ids
    assert body["warnings"]
