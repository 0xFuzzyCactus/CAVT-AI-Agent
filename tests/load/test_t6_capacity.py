"""T6 — Capacity, Concurrency & RBAC Safety Verification Suite (Task 15 / Issue #16).

Owner: Member B (Hadi · 0xFuzzyCactus) · Reviewer: Member A (Ahmad · YAZALAMEEH).

Verifies:
1. Pre-chunking corpus baseline (>= 100 records across DIWAN + SHARED_FOLDERS,
   Arabic, English, OCR metadata) and live PDF/OCR ingestion metrics.
2. Fail-closed load-harness configuration and negative-case validation of the
   RBAC leak detector itself.
3. Thread-safety of ``SessionStore``, ``AuthorizedRepository`` bounded LRU cache,
   and atomic duplicate-action rejection in ``ReviewService`` under concurrency.
4. Real headless 3-simultaneous-user Locust HTTP load test (``staff``, ``manager``,
   ``admin``) against a live Uvicorn loopback server with zero failures and zero leaks.
5. Real PostgreSQL/``pgvector`` 108-record index footprint and 3-concurrent-session
   RBAC-filtered cosine vector queries via the least-privilege ``cavt_app`` role.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import PackageNotFoundError, distribution

import pytest
from fastapi.testclient import TestClient

from src.api.access import AuthorizedRepository
from src.api.auth import SessionStore, create_default_demo_sessions
from src.api.main import create_app
from src.api.reviews import DuplicateActionError, ReviewService
from src.api.schemas import QueryRequest, ReviewDecisionRequest
from src.connectors.diwan import DiwanReadOnlyConnector
from src.connectors.shared_folders import SharedFoldersReadOnlyConnector
from src.ingestion.loaders import load_document_fixtures
from tests.load.benchmark import (
    _collect_benchmark_failures,
    collect_hardware_specs,
    measure_corpus_stats,
    measure_pdf_and_ocr_workload,
    measure_pgvector_concurrent_capacity,
    run_locust_http_benchmark,
)
from tests.load.server import (
    ENV_ADMIN_TOKEN,
    ENV_CACHE_MAX_ENTRIES,
    ENV_MANAGER_TOKEN,
    ENV_STAFF_TOKEN,
    build_load_app,
)
from tests.load.workloads import (
    ADMIN_QUERIES,
    MANAGER_QUERIES,
    MVP_CORPUS_FILENAME,
    SIMULATED_FILING_OVERRIDE,
    STAFF_QUERIES,
    find_rbac_leaks,
    make_uncached_query,
)


def _has_native_pgserver() -> bool:
    try:
        distribution("pgserver")
        return True
    except PackageNotFoundError:
        return False


def test_t6_corpus_preconditions_100_plus_two_sources_bilingual_and_pdfs() -> None:
    hardware = collect_hardware_specs()
    assert hardware["basis"] == "OBSERVED"
    assert hardware["logical_cpus"] >= 1

    corpus = measure_corpus_stats(MVP_CORPUS_FILENAME)
    assert corpus["records_pre_chunking"] >= 100
    assert corpus["sources_count"]["DIWAN"] >= 50
    assert corpus["sources_count"]["SHARED_FOLDERS"] >= 50
    assert corpus["languages_count"]["ar"] >= 40
    assert corpus["languages_count"]["en"] >= 30
    assert corpus["restricted_total"] >= 10
    assert corpus["ocr_scored_records"] >= 5
    assert corpus["embedding_dimensions"] == 768
    assert corpus["raw_fixture_json_bytes"] > 0
    assert corpus["raw_float32_vectors_bytes"] == corpus["chunks_post_chunking"] * 768 * 4

    pdf_metrics = measure_pdf_and_ocr_workload()
    assert pdf_metrics["basis"] == "OBSERVED"
    by_name = {item["sample"]: item for item in pdf_metrics["samples"]}
    assert by_name["native_bilingual_pdf"]["used_ocr"] is False
    assert by_name["native_bilingual_pdf"]["pages"] == 2
    assert by_name["clean_arabic_scan_160dpi"]["used_ocr"] is True
    assert by_name["clean_arabic_scan_160dpi"]["low_quality_scan"] is False
    assert by_name["degraded_arabic_scan_85dpi"]["used_ocr"] is True
    assert by_name["degraded_arabic_scan_85dpi"]["low_quality_scan"] is True


def test_t6_leak_detector_catches_restricted_ids_markers_and_access_roles() -> None:
    # Clean authorized payload produces zero violations.
    clean = {
        "answer": "Approved v3 procurement procedure.",
        "citations": [
            {
                "document_id": "DOC-001",
                "source": "SHARED_FOLDERS",
                "source_ref": "SF-PROC-2026-001",
                "page": 1,
                "status": "approved",
            }
        ],
        "warnings": [],
        "filing_suggestion": None,
    }
    assert find_rbac_leaks("staff", clean) == []
    assert find_rbac_leaks("manager", clean) == []
    assert find_rbac_leaks("admin", clean) == []

    # Simulated restricted citation and content marker leak for staff must be caught.
    leaked_to_staff = {
        "answer": "Secret ceiling 450,000 for FALCON-900.",
        "citations": [{"document_id": "DOC-005", "source": "DIWAN", "source_ref": "X"}],
    }
    staff_leaks = find_rbac_leaks("staff", leaked_to_staff)
    assert staff_leaks
    assert any("DOC-005" in item for item in staff_leaks)
    assert any("FALCON-900" in item for item in staff_leaks)

    # Admin-only marker leaked to manager must be caught, but allowed for admin.
    leaked_admin_doc = {"answer": "See AUDIT-X7 in DOC-006.", "citations": []}
    assert find_rbac_leaks("manager", leaked_admin_doc)
    assert find_rbac_leaks("admin", leaked_admin_doc) == []

    # Internal access_roles field must be caught for EVERY role including admin.
    leaked_acl = {"id": "DOC-001", "access_roles": ["staff", "manager", "admin"]}
    for role in ("staff", "manager", "admin"):
        acl_leaks = find_rbac_leaks(role, leaked_acl)
        assert any("access_roles" in item for item in acl_leaks)

    # Case-insensitive IDs/markers and Arabic spelling normalization must be caught.
    assert find_rbac_leaks("staff", {"answer": "See doc-005 and falcon-900", "citations": []})
    assert find_rbac_leaks("staff", {"answer": "Ref diwan-2026-conf-005", "citations": []})
    assert find_rbac_leaks("manager", {"answer": "See audit-x7 and sec-vault-9", "citations": []})
    assert find_rbac_leaks(
        "staff", {"answer": "تقرير مراجعه الاجور والامتيازات الداخليه", "citations": []}
    )

    # Every restricted title and first-sentence snippet must be caught with zero false positives.
    records = load_document_fixtures(MVP_CORPUS_FILENAME)
    for role in ("staff", "manager"):
        for record in records:
            if role not in record.access_roles:
                assert find_rbac_leaks(role, {"answer": record.title, "citations": []}), (
                    f"Missed restricted title for {role}: {record.id}"
                )
                first_sentence = record.text.split(".")[0].strip()
                if len(first_sentence) >= 20:
                    assert find_rbac_leaks(role, {"answer": first_sentence, "citations": []}), (
                        f"Missed restricted snippet for {role}: {record.id}"
                    )
            else:
                authorized_payload = record.model_dump(exclude={"access_roles"})
                assert find_rbac_leaks(role, authorized_payload) == [], (
                    f"False positive on authorized {record.id} for {role}"
                )


def test_t6_uncached_query_bypasses_lru_cache_without_changing_citations() -> None:
    store, tokens = create_default_demo_sessions()
    sessions = {role: store.verify_token(tokens[role]) for role in ("staff", "manager", "admin")}
    assert all(s is not None for s in sessions.values())

    repo = AuthorizedRepository(
        connectors=(
            DiwanReadOnlyConnector(filename=MVP_CORPUS_FILENAME),
            SharedFoldersReadOnlyConnector(filename=MVP_CORPUS_FILENAME),
        ),
        max_cache_entries=512,
    )

    # 9 steps of the same query must create 9 distinct cache entries (zero silent cache hits).
    staff_session = sessions["staff"]
    assert staff_session is not None
    for step in range(1, 10):
        busted = make_uncached_query(STAFF_QUERIES[0].query, step)
        resp = repo.answer_authorized_query(
            staff_session, QueryRequest(query=busted, language=STAFF_QUERIES[0].language)
        )
        assert any(c.document_id in STAFF_QUERIES[0].expected_any_doc_ids for c in resp.citations)
    assert repo.cache_size == 9

    # Verify all 21 workload queries yield identical citations before and after cache busting.
    for role, cases in (
        ("staff", STAFF_QUERIES),
        ("manager", MANAGER_QUERIES),
        ("admin", ADMIN_QUERIES),
    ):
        session = sessions[role]
        assert session is not None
        for idx, case in enumerate(cases, 1):
            base_resp = repo.answer_authorized_query(
                session, QueryRequest(query=case.query, language=case.language)
            )
            busted_resp = repo.answer_authorized_query(
                session,
                QueryRequest(query=make_uncached_query(case.query, idx), language=case.language),
            )
            assert [c.document_id for c in base_resp.citations] == [
                c.document_id for c in busted_resp.citations
            ], f"Cache bust changed retrieval for {role}/{case.label}"


def test_t6_load_server_fails_closed_without_ephemeral_tokens() -> None:
    with pytest.raises(ValueError, match="CAVT_LOAD_STAFF_TOKEN"):
        build_load_app({})

    with pytest.raises(ValueError, match="distinct"):
        build_load_app(
            {
                ENV_STAFF_TOKEN: "duplicate-token-value",
                ENV_MANAGER_TOKEN: "duplicate-token-value",
                ENV_ADMIN_TOKEN: "ephemeral-admin-test-token",
            }
        )

    with pytest.raises(ValueError, match="max_cache_entries"):
        build_load_app(
            {
                ENV_STAFF_TOKEN: "ephemeral-staff-test-token",
                ENV_MANAGER_TOKEN: "ephemeral-manager-test-token",
                ENV_ADMIN_TOKEN: "ephemeral-admin-test-token",
                ENV_CACHE_MAX_ENTRIES: "-1",
            }
        )

    # Blank cache env var falls back cleanly to DEFAULT_MAX_CACHE_ENTRIES.
    app = build_load_app(
        {
            ENV_STAFF_TOKEN: "ephemeral-staff-test-token",
            ENV_MANAGER_TOKEN: "ephemeral-manager-test-token",
            ENV_ADMIN_TOKEN: "ephemeral-admin-test-token",
            ENV_CACHE_MAX_ENTRIES: "",
        }
    )
    assert app.state.repository.cache_size == 0


def test_t6_benchmark_cli_and_invariants_reject_invalid_inputs_and_leaks() -> None:
    with pytest.raises(ValueError, match="duration_seconds"):
        run_locust_http_benchmark(duration_seconds=0)
    with pytest.raises(ValueError, match="queries_per_user"):
        measure_pgvector_concurrent_capacity(queries_per_user=0)

    proc = subprocess.run(
        [sys.executable, "-m", "tests.load.benchmark", "--duration", "0"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    assert proc.returncode == 2
    assert "value must be >= 1" in proc.stderr

    failing_report = {
        "pgvector": {
            "rbac_leak_count": 1,
            "rbac_divergence_verified": False,
            "min_rows_per_query": 0,
        },
        "locust_http_uncached": {
            "locust_exit_code": 1,
            "aggregated": {"failures": 2},
            "rbac_leak_count": 1,
            "contract_error_count": 1,
            "source_fixture_unchanged": False,
        },
        "locust_http_mixed": {
            "locust_exit_code": 0,
            "aggregated": {"failures": 0},
            "rbac_leak_count": 0,
            "contract_error_count": 0,
            "source_fixture_unchanged": True,
        },
    }
    failures = _collect_benchmark_failures(failing_report)
    assert len(failures) == 8


def test_t6_authorized_repository_bounded_lru_cache_and_zero_cache_mode() -> None:
    with pytest.raises(ValueError, match="max_cache_entries"):
        AuthorizedRepository(max_cache_entries=-5)
    with pytest.raises(ValueError, match="max_cache_entries"):
        AuthorizedRepository(max_cache_entries=True)

    store, tokens = create_default_demo_sessions()
    staff = store.verify_token(tokens["staff"])
    manager = store.verify_token(tokens["manager"])
    assert staff is not None and manager is not None

    # Cache disabled (max_cache_entries=0) stores zero entries.
    uncached_repo = AuthorizedRepository(
        connectors=(
            DiwanReadOnlyConnector(filename=MVP_CORPUS_FILENAME),
            SharedFoldersReadOnlyConnector(filename=MVP_CORPUS_FILENAME),
        ),
        max_cache_entries=0,
    )
    uncached_repo.answer_authorized_query(
        staff, QueryRequest(query="procurement procedure", language="en")
    )
    assert uncached_repo.cache_size == 0

    # Bounded LRU cache never exceeds max_cache_entries and isolates roles.
    bounded_repo = AuthorizedRepository(
        connectors=(
            DiwanReadOnlyConnector(filename=MVP_CORPUS_FILENAME),
            SharedFoldersReadOnlyConnector(filename=MVP_CORPUS_FILENAME),
        ),
        max_cache_entries=4,
    )
    for idx in range(12):
        bounded_repo.answer_authorized_query(
            staff,
            QueryRequest(query=f"procurement query variant {idx}", language="en"),
        )
        assert bounded_repo.cache_size <= 4

    mgr_res = bounded_repo.answer_authorized_query(
        manager,
        QueryRequest(query="FALCON-900", language="ar"),
    )
    assert any(c.document_id == "DOC-005" for c in mgr_res.citations)

    staff_res = bounded_repo.answer_authorized_query(
        staff,
        QueryRequest(query="FALCON-900", language="ar"),
    )
    assert staff_res.citations == []
    assert find_rbac_leaks("staff", staff_res.model_dump()) == []

    bounded_repo.clear_cache()
    assert bounded_repo.cache_size == 0


def test_t6_session_store_thread_safety_under_concurrent_revocation() -> None:
    store = SessionStore()
    stable_tokens = [
        store.issue_session(
            user_id=f"stable-{i}",
            username=f"stable.{i}",
            roles=("staff",),
        )
        for i in range(6)
    ]
    transient_tokens = [
        store.issue_session(
            user_id=f"transient-{i}",
            username=f"transient.{i}",
            roles=("manager",),
        )
        for i in range(12)
    ]

    barrier = threading.Barrier(4)
    errors: list[Exception] = []

    def _verifier() -> None:
        try:
            barrier.wait(timeout=10)
            for _ in range(40):
                for tok in stable_tokens:
                    assert store.verify_token(tok) is not None
                for tok in transient_tokens:
                    store.verify_token(tok)
        except Exception as exc:  # pragma: no cover - assertion target
            errors.append(exc)

    def _mutator() -> None:
        try:
            barrier.wait(timeout=10)
            for idx, tok in enumerate(transient_tokens):
                store.revoke_user_roles(f"transient-{idx}", ("manager",))
                store.revoke_session(tok)
                temp = store.issue_session(
                    user_id=f"ephemeral-{idx}",
                    username=f"ephemeral.{idx}",
                    roles=("staff",),
                )
                assert store.revoke_session(temp) is True
        except Exception as exc:  # pragma: no cover - assertion target
            errors.append(exc)

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [
            pool.submit(_verifier),
            pool.submit(_verifier),
            pool.submit(_verifier),
            pool.submit(_mutator),
        ]
        for future in futures:
            future.result()

    assert errors == []
    for tok in transient_tokens:
        assert store.verify_token(tok) is None
    for tok in stable_tokens:
        assert store.verify_token(tok) is not None


def test_t6_concurrent_http_mid_flight_role_revocation_prevents_stale_cache_leaks() -> None:
    """Revoking manager role mid-flight during concurrent HTTP traffic must stop leaks instantly."""
    store = SessionStore()
    staff_token = store.issue_session(
        user_id="t6-rev-staff", username="staff.rev", roles=("staff",)
    )
    dual_token = store.issue_session(
        user_id="t6-rev-dual", username="dual.rev", roles=("staff", "manager")
    )
    repo = AuthorizedRepository(
        connectors=(
            DiwanReadOnlyConnector(filename=MVP_CORPUS_FILENAME),
            SharedFoldersReadOnlyConnector(filename=MVP_CORPUS_FILENAME),
        ),
        max_cache_entries=64,
    )
    app = create_app(session_store=store, repository=repo, review_service=ReviewService())

    # Warm dual user's authorized cache entry before revocation.
    with TestClient(app) as warmup_client:
        warm = warmup_client.post(
            "/query",
            json={"query": "FALCON-900", "language": "ar"},
            headers={"Authorization": f"Bearer {dual_token}"},
        )
        assert warm.status_code == 200
        assert any(c["document_id"] == "DOC-005" for c in warm.json()["citations"])

    resolved_before = store.verify_token_with_epoch(dual_token)
    assert resolved_before is not None and resolved_before[1] == 0

    revoked_event = threading.Event()
    post_revoke_leaks: list[str] = []
    staff_leaks: list[str] = []

    def _dual_worker() -> None:
        with TestClient(app) as client:
            headers = {"Authorization": f"Bearer {dual_token}"}
            for _ in range(25):
                is_after = revoked_event.is_set()
                q_res = client.post(
                    "/query",
                    json={"query": "FALCON-900", "language": "ar"},
                    headers=headers,
                )
                assert q_res.status_code == 200
                d_res = client.get("/documents/DOC-005", headers=headers)
                assert d_res.status_code in (200, 404)
                if is_after:
                    leaks = find_rbac_leaks("staff", q_res.json())
                    if leaks:
                        post_revoke_leaks.extend(leaks)
                    if d_res.status_code != 404:
                        post_revoke_leaks.append(f"post-revoke open returned {d_res.status_code}")

    def _staff_worker() -> None:
        with TestClient(app) as client:
            headers = {"Authorization": f"Bearer {staff_token}"}
            for _ in range(25):
                res = client.post(
                    "/query",
                    json={"query": "FALCON-900", "language": "ar"},
                    headers=headers,
                )
                assert res.status_code == 200
                staff_leaks.extend(find_rbac_leaks("staff", res.json()))

    def _revoker() -> None:
        store.revoke_user_roles("t6-rev-dual", ("manager",))
        revoked_event.set()

    with ThreadPoolExecutor(max_workers=3) as pool:
        f_dual = pool.submit(_dual_worker)
        f_staff = pool.submit(_staff_worker)
        f_rev = pool.submit(_revoker)
        for fut in (f_dual, f_staff, f_rev):
            fut.result()

    resolved_after = store.verify_token_with_epoch(dual_token)
    assert resolved_after is not None
    assert resolved_after[0].roles == frozenset({"staff"})
    assert resolved_after[1] == 1
    assert staff_leaks == []
    assert post_revoke_leaks == []

    # Final sequential confirmation after revocation: zero DOC-005 citations and masked 404.
    with TestClient(app) as verify_client:
        final_q = verify_client.post(
            "/query",
            json={"query": "FALCON-900", "language": "ar"},
            headers={"Authorization": f"Bearer {dual_token}"},
        )
        assert final_q.status_code == 200
        assert final_q.json()["citations"] == []
        assert find_rbac_leaks("staff", final_q.json()) == []
        final_d = verify_client.get(
            "/documents/DOC-005",
            headers={"Authorization": f"Bearer {dual_token}"},
        )
        assert final_d.status_code == 404
        assert json.loads(final_d.text)["error_code"] == "not_found"


def test_t6_review_service_atomic_duplicate_rejection_under_concurrency() -> None:
    store, tokens = create_default_demo_sessions()
    manager_session = store.verify_token(tokens["manager"])
    assert manager_session is not None

    repo = AuthorizedRepository(
        connectors=(
            DiwanReadOnlyConnector(filename=MVP_CORPUS_FILENAME),
            SharedFoldersReadOnlyConnector(filename=MVP_CORPUS_FILENAME),
        )
    )
    reviews = ReviewService()
    decision_request = ReviewDecisionRequest(
        action_id="ACT-CONCURRENT-RACE-001",
        document_id="DOC-012",
        decision="override",
        confirmed=True,
        override=SIMULATED_FILING_OVERRIDE,
        reason="Concurrent duplicate action replay test",
    )

    workers = 6
    barrier = threading.Barrier(workers)

    def _submit(_idx: int) -> int:
        barrier.wait(timeout=10)
        try:
            reviews.submit_review(manager_session, decision_request, repo)
            return 200
        except DuplicateActionError:
            return 409

    with ThreadPoolExecutor(max_workers=workers) as pool:
        statuses = list(pool.map(_submit, range(workers)))

    assert statuses.count(200) == 1
    assert statuses.count(409) == workers - 1

    # Confirm HTTP layer maps the recorded action cleanly (409 on replay, 1 audit entry).
    app = create_app(session_store=store, repository=repo, review_service=reviews)
    headers = {"Authorization": f"Bearer {tokens['manager']}"}
    with TestClient(app) as client:
        replay = client.post(
            "/reviews",
            json=decision_request.model_dump(),
            headers=headers,
        )
        assert replay.status_code == 409

        audit = client.get("/reviews/audit", headers=headers)
        assert audit.status_code == 200
        entries = [e for e in audit.json() if e["action_id"] == "ACT-CONCURRENT-RACE-001"]
        assert len(entries) == 1
        assert entries[0]["simulated"] is True
        assert entries[0]["source_modified"] is False


def test_t6_locust_three_concurrent_users_live_http_zero_leakage() -> None:
    """Exercise 3 simultaneous Locust HTTP users (staff/manager/admin) over 108 records."""
    result = run_locust_http_benchmark(
        duration_seconds=4,
        cache_max_entries=0,
        query_mode="uncached",
        wait_min=0.01,
        wait_max=0.03,
        corpus_file=MVP_CORPUS_FILENAME,
    )

    assert result["locust_exit_code"] == 0, f"Locust failed: {result}"
    assert result["source_fixture_unchanged"] is True
    assert result["rbac_leak_count"] == 0, f"RBAC leaks detected: {result['rbac_leaks']}"
    assert result["contract_error_count"] == 0, (
        f"Contract errors detected: {result['contract_errors']}"
    )

    aggregated = result["aggregated"]
    assert aggregated["requests"] >= 30
    assert aggregated["failures"] == 0
    assert aggregated["rps"] > 0
    assert aggregated["p95_ms"] < 2000.0

    role_requests = result["role_requests"]
    for role in ("staff", "manager", "admin"):
        assert role_requests.get(role, 0) >= 5, f"Role {role} under-exercised: {role_requests}"
    assert sum(role_requests.values()) == aggregated["requests"]


@pytest.mark.skipif(not _has_native_pgserver(), reason="Native pgserver unavailable on platform")
def test_t6_pgvector_index_size_and_three_concurrent_rbac_sessions() -> None:
    """Verify real 108-record pgvector index footprint and 3-user RBAC vector search."""
    result = measure_pgvector_concurrent_capacity(queries_per_user=10)

    assert result["basis"] == "OBSERVED"
    assert result["documents_indexed"] == 108
    assert result["chunks_indexed"] >= 108
    assert result["embedding_dimensions"] == 768
    assert result["index_build_ms"] > 0
    assert result["table_heap_bytes"] > 0
    assert result["indexes_bytes"] > 0
    assert result["total_relation_bytes"] >= result["table_heap_bytes"] + result["indexes_bytes"]
    assert result["database_bytes"] > result["total_relation_bytes"]
    assert result["concurrent_users"] == 3
    assert result["total_queries"] == 30
    assert result["total_rows_returned"] >= 30
    assert result["min_rows_per_query"] >= 1
    assert result["rbac_divergence_verified"] is True
    assert result["queries_per_second"] > 0
    assert result["rbac_leak_count"] == 0
