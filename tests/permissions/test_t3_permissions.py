"""T3 — Comprehensive RBAC & Zero-Leakage Verification Suite (Task 13 / Issue #14).

Owner: Member C (abu_wardeh) · Reviewer: Member B (Hadi).

Verifies against the full 108-record synthetic MVP corpus (DIWAN + SHARED_FOLDERS)
that unauthorized roles learn NOTHING about restricted records — no titles,
no snippets, no content, no document IDs, no source references, no citations,
no cache leakage, no direct-link existence hints, and no cross-session leakage.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from src.api.access import AuthorizedRepository
from src.api.auth import SessionStore, create_default_demo_sessions
from src.api.main import create_app
from src.api.reviews import ReviewService
from src.connectors.diwan import DiwanReadOnlyConnector
from src.connectors.shared_folders import SharedFoldersReadOnlyConnector
from src.ingestion.loaders import load_document_fixtures, load_expected_qa
from src.ui.api_client import open_authorized_document, submit_query

RESTRICTED_MARKERS: dict[str, tuple[str, ...]] = {
    "DOC-005": ("DOC-005", "DIWAN-2026-CONF-005", "FALCON-900", "450,000", "سقف التفاوض"),
    "DOC-006": ("DOC-006", "DIWAN-2026-AUD-006", "AUDIT-X7", "Vendor Portal Access"),
    "DOC-017": ("DOC-017", "SF-HR-CONF-017", "HR-SHIELD-2026", "مراجعة الأجور"),
    "DOC-018": ("DOC-018", "SF-SEC-ADMIN-018", "SEC-VAULT-9", "Executive Risk Register"),
}


def _build_full_corpus_app() -> tuple[
    TestClient, SessionStore, AuthorizedRepository, dict[str, str]
]:
    """Build a live FastAPI app wired to the complete 108-record MVP corpus."""
    store, tokens = create_default_demo_sessions()
    repository = AuthorizedRepository(
        connectors=(
            DiwanReadOnlyConnector(filename="mvp_corpus.json"),
            SharedFoldersReadOnlyConnector(filename="mvp_corpus.json"),
        )
    )
    app = create_app(
        session_store=store,
        repository=repository,
        review_service=ReviewService(),
    )
    return TestClient(app), store, repository, tokens


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _assert_zero_leakage(response_json: dict[str, object], forbidden_doc_ids: list[str]) -> None:
    """Assert that NO forbidden document ID, reference, title, or secret marker appears anywhere."""
    serialized = json.dumps(response_json, ensure_ascii=False)
    citations = response_json.get("citations") or []
    cited_ids = {c["document_id"] for c in citations if isinstance(c, dict)}

    for doc_id in forbidden_doc_ids:
        assert doc_id not in cited_ids, f"Restricted document {doc_id} leaked in citations!"
        assert doc_id not in serialized, f"Restricted document ID {doc_id} leaked in payload!"
        for marker in RESTRICTED_MARKERS.get(doc_id, ()):
            assert marker not in serialized, (
                f"Restricted marker {marker!r} from {doc_id} leaked in response!"
            )


@pytest.mark.parametrize(
    ("query", "lang", "authorized_role", "unauthorized_role", "target_doc"),
    [
        (
            "ما هو سقف التفاوض السري في مشروع FALCON-900؟",
            "ar",
            "manager",
            "staff",
            "DOC-005",
        ),
        (
            "ما تفاصيل تقرير مراجعة الأجور والامتيازات وحوافز الكوادر القيادية؟",
            "ar",
            "manager",
            "staff",
            "DOC-017",
        ),
        (
            "What is in the restricted internal audit note AUDIT-X7?",
            "en",
            "admin",
            "manager",
            "DOC-006",
        ),
        (
            "What firewall segmentation controls are in the Executive Risk Register?",
            "en",
            "admin",
            "staff",
            "DOC-018",
        ),
    ],
)
def test_t3_two_role_same_query_zero_leakage_arabic_and_english(
    query: str,
    lang: str,
    authorized_role: str,
    unauthorized_role: str,
    target_doc: str,
) -> None:
    client, _store, _repo, tokens = _build_full_corpus_app()
    payload = {"query": query, "language": lang}

    allowed = client.post("/query", json=payload, headers=_auth(tokens[authorized_role]))
    assert allowed.status_code == 200
    allowed_body = allowed.json()
    assert any(c["document_id"] == target_doc for c in allowed_body["citations"])

    denied = client.post("/query", json=payload, headers=_auth(tokens[unauthorized_role]))
    assert denied.status_code == 200
    denied_body = denied.json()
    _assert_zero_leakage(denied_body, [target_doc])


def test_t3_cache_isolation_higher_role_never_leaks_to_lower_role() -> None:
    """Warm cache with authorized queries, then repeat them as lower-privileged roles."""
    client, _store, _repo, tokens = _build_full_corpus_app()

    # 1. Manager warms cache with DIWAN restricted DOC-005 (FALCON-900)
    q_falcon = {"query": "ما هو سقف التفاوض السري في مشروع FALCON-900؟", "language": "ar"}
    mgr_res = client.post("/query", json=q_falcon, headers=_auth(tokens["manager"]))
    assert mgr_res.status_code == 200
    assert any(c["document_id"] == "DOC-005" for c in mgr_res.json()["citations"])

    # Staff executes the exact same query -> must NOT receive cached manager result!
    staff_res = client.post("/query", json=q_falcon, headers=_auth(tokens["staff"]))
    assert staff_res.status_code == 200
    _assert_zero_leakage(staff_res.json(), ["DOC-005", "DOC-006", "DOC-017", "DOC-018"])

    # 2. Admin warms cache with SHARED_FOLDERS admin-only DOC-018
    q_vault = {
        "query": "Executive Risk Register firewall segmentation controls",
        "language": "en",
    }
    admin_res = client.post("/query", json=q_vault, headers=_auth(tokens["admin"]))
    assert admin_res.status_code == 200
    assert any(c["document_id"] == "DOC-018" for c in admin_res.json()["citations"])

    # Manager executes exact same query -> must NOT receive cached admin result!
    mgr_vault = client.post("/query", json=q_vault, headers=_auth(tokens["manager"]))
    assert mgr_vault.status_code == 200
    _assert_zero_leakage(mgr_vault.json(), ["DOC-006", "DOC-018"])


def test_t3_direct_source_opening_enforces_existence_masking_across_all_108_records() -> None:
    """Every restricted document across the 108-record corpus returns existence-masked 404."""
    client, _store, _repo, tokens = _build_full_corpus_app()
    corpus = load_document_fixtures("mvp_corpus.json")

    staff_restricted = [r for r in corpus if "staff" not in r.access_roles]
    manager_restricted = [r for r in corpus if "manager" not in r.access_roles]
    assert len(staff_restricted) >= 10
    assert len(manager_restricted) >= 2

    # Baseline 404 response for a nonexistent record (existence masking reference).
    nonexistent_staff = client.get("/documents/DOC-DOES-NOT-EXIST", headers=_auth(tokens["staff"]))
    assert nonexistent_staff.status_code == 404
    baseline_body = nonexistent_staff.json()

    for record in staff_restricted:
        res = client.get(f"/documents/{record.id}", headers=_auth(tokens["staff"]))
        assert res.status_code == 404
        assert res.json() == baseline_body
        raw = res.text
        assert record.title not in raw
        assert record.source_ref not in raw
        assert record.text[:25] not in raw

    for record in manager_restricted:
        res = client.get(f"/documents/{record.id}", headers=_auth(tokens["manager"]))
        assert res.status_code == 404
        assert res.json() == baseline_body
        assert record.title not in res.text


def test_t3_role_revocation_immediately_blocks_query_cache_and_direct_open() -> None:
    client, store, _repo, tokens = _build_full_corpus_app()
    mgr_headers = _auth(tokens["manager"])
    query = {"query": "FALCON-900", "language": "ar"}

    # Authorized before revocation
    assert client.post("/query", json=query, headers=mgr_headers).status_code == 200
    assert client.get("/documents/DOC-005", headers=mgr_headers).status_code == 200

    # Revoke manager role -> immediate fail-closed denial
    store.revoke_user_roles("demo-manager", ("manager",))

    revoked_query = client.post("/query", json=query, headers=mgr_headers)
    revoked_open = client.get("/documents/DOC-005", headers=mgr_headers)
    assert revoked_query.status_code == 401
    assert revoked_open.status_code == 401
    assert "FALCON-900" not in revoked_query.text
    assert "FALCON-900" not in revoked_open.text


def test_t3_spoofed_client_roles_in_headers_and_body_never_elevate_access() -> None:
    client, _store, _repo, tokens = _build_full_corpus_app()
    spoofed_headers = {
        "Authorization": f"Bearer {tokens['staff']}",
        "X-Role": "admin",
        "X-User-Role": "manager",
        "X-Access-Roles": "admin,manager",
    }

    # Spoofed headers are completely ignored on query and direct open
    q_res = client.post(
        "/query",
        json={"query": "FALCON-900 AUDIT-X7 SEC-VAULT-9", "language": "en"},
        headers=spoofed_headers,
    )
    assert q_res.status_code == 200
    _assert_zero_leakage(q_res.json(), ["DOC-005", "DOC-006", "DOC-017", "DOC-018"])

    doc_res = client.get("/documents/DOC-005", headers=spoofed_headers)
    assert doc_res.status_code == 404

    # Caller-supplied role fields in JSON body are strictly rejected (422)
    for bad_key, bad_val in (("role", "admin"), ("access_roles", ["admin"])):
        bad_res = client.post(
            "/query",
            json={"query": "FALCON-900", "language": "ar", bad_key: bad_val},
            headers=_auth(tokens["staff"]),
        )
        assert bad_res.status_code == 422


def test_t3_cross_tier_review_and_audit_isolation() -> None:
    client, _store, _repo, tokens = _build_full_corpus_app()

    # Admin records a simulated review decision on admin-only DOC-006
    admin_review = client.post(
        "/reviews",
        json={
            "action_id": "ACT-T3-ADMIN-006",
            "document_id": "DOC-006",
            "decision": "approve",
            "confirmed": True,
            "reason": "Admin audit verification",
        },
        headers=_auth(tokens["admin"]),
    )
    assert admin_review.status_code == 200

    # Manager must NOT see admin-only DOC-006 in GET /reviews/audit
    mgr_audit = client.get("/reviews/audit", headers=_auth(tokens["manager"]))
    assert mgr_audit.status_code == 200
    assert all(entry["document_id"] != "DOC-006" for entry in mgr_audit.json())
    assert "DOC-006" not in mgr_audit.text

    # Manager attempting to review admin-only DOC-006 gets existence-masked 404
    mgr_attempt = client.post(
        "/reviews",
        json={
            "action_id": "ACT-T3-MGR-PROBE",
            "document_id": "DOC-006",
            "decision": "reject",
            "confirmed": False,
            "reason": "Probing restricted record",
        },
        headers=_auth(tokens["manager"]),
    )
    assert mgr_attempt.status_code == 404

    # Staff cannot review or inspect audit logs at all (403)
    assert client.get("/reviews/audit", headers=_auth(tokens["staff"])).status_code == 403


def test_t3_expected_qa_ground_truth_forbidden_lists_hold_across_corpus() -> None:
    client, _store, _repo, tokens = _build_full_corpus_app()
    qa_cases = load_expected_qa()

    for case in qa_cases:
        res = client.post(
            "/query",
            json={"query": case.query, "language": case.language},
            headers=_auth(tokens[case.role]),
        )
        assert res.status_code == 200
        _assert_zero_leakage(res.json(), case.forbidden_document_ids)


def test_t3_concurrent_three_roles_zero_cross_session_leakage() -> None:
    """Simultaneous staff, manager, and admin queries must never contaminate each other."""
    client, _store, _repo, tokens = _build_full_corpus_app()

    tasks = [
        ("staff", "ما هو سقف التفاوض السري في مشروع FALCON-900؟", "ar"),
        ("manager", "ما هو سقف التفاوض السري في مشروع FALCON-900؟", "ar"),
        ("admin", "What controls are listed in SEC-VAULT-9 Executive Risk Register?", "en"),
        ("staff", "What is in the restricted internal audit note AUDIT-X7?", "en"),
        ("manager", "What controls are listed in SEC-VAULT-9 Executive Risk Register?", "en"),
        ("admin", "What is in the restricted internal audit note AUDIT-X7?", "en"),
    ] * 3

    def _run_one(item: tuple[str, str, str]) -> tuple[str, dict[str, object]]:
        role, query, lang = item
        res = client.post(
            "/query",
            json={"query": query, "language": lang},
            headers=_auth(tokens[role]),
        )
        assert res.status_code == 200
        return role, res.json()

    with ThreadPoolExecutor(max_workers=6) as pool:
        outcomes = list(pool.map(_run_one, tasks))

    for role, body in outcomes:
        if role == "staff":
            _assert_zero_leakage(body, ["DOC-005", "DOC-006", "DOC-017", "DOC-018"])
        elif role == "manager":
            _assert_zero_leakage(body, ["DOC-006", "DOC-018"])


def test_t3_pre_retrieval_gateway_strips_access_roles_from_authorized_documents() -> None:
    _client, store, repo, tokens = _build_full_corpus_app()
    staff_session = store.verify_token(tokens["staff"])
    assert staff_session is not None

    docs = repo.list_authorized_documents(staff_session)
    assert len(docs) >= 85
    for doc in docs:
        dumped = doc.model_dump()
        assert "access_roles" not in dumped
        assert doc.id not in RESTRICTED_MARKERS


def test_t3_ui_boundary_enforces_zero_leakage_for_staff_vs_manager() -> None:
    client, _store, _repo, tokens = _build_full_corpus_app()

    def _route_post(url: str, **kwargs):
        kwargs.pop("trust_env", None)
        kwargs.pop("timeout", None)
        path = "/" + url.split("://", 1)[1].split("/", 1)[1]
        return client.post(path, **kwargs)

    def _route_get(url: str, **kwargs):
        kwargs.pop("trust_env", None)
        kwargs.pop("timeout", None)
        path = "/" + url.split("://", 1)[1].split("/", 1)[1]
        return client.get(path, **kwargs)

    with (
        patch("httpx.post", side_effect=_route_post),
        patch("httpx.get", side_effect=_route_get),
    ):
        staff_q = submit_query(
            "ما هو سقف التفاوض السري في مشروع FALCON-900؟",
            "ar",
            api_url="http://testserver",
            session_token=tokens["staff"],
        )
        assert staff_q.mode == "live"
        assert not staff_q.citations
        assert "FALCON-900" not in staff_q.answer
        assert "450,000" not in staff_q.answer

        staff_open = open_authorized_document(
            "DOC-005",
            "ar",
            api_url="http://testserver",
            session_token=tokens["staff"],
        )
        assert staff_open.document is None
        assert staff_open.error_message is not None

        mgr_q = submit_query(
            "ما هو سقف التفاوض السري في مشروع FALCON-900؟",
            "ar",
            api_url="http://testserver",
            session_token=tokens["manager"],
        )
        assert mgr_q.mode == "live"
        assert any(c.document_id == "DOC-005" for c in mgr_q.citations)
