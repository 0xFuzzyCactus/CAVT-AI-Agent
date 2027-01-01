"""Locust 3-concurrent-user load test suite for T6 (Task 15 / Issue #16).

Models three simultaneous CAVT users with distinct server-verified sessions:
- 1 ``staff`` user (``StaffLoadUser``, ``fixed_count = 1``)
- 1 ``manager`` user (``ManagerLoadUser``, ``fixed_count = 1``)
- 1 ``admin`` user (``AdminLoadUser``, ``fixed_count = 1``)

Every HTTP response is checked in real time for RBAC zero-leakage,
existence-masked 404s, read-only review simulation flags, and absence of
internal ``access_roles`` metadata.
"""

from __future__ import annotations

import itertools
import json
import os
import threading
from pathlib import Path
from typing import Any

from locust import HttpUser, between, events, task

from src.api.schemas import RoleName
from tests.load.server import (
    ENV_ADMIN_TOKEN,
    ENV_CORPUS_FILE,
    ENV_MANAGER_TOKEN,
    ENV_STAFF_TOKEN,
)
from tests.load.workloads import (
    ADMIN_QUERIES,
    ENV_QUERY_MODE,
    ENV_SUMMARY_PATH,
    ENV_WAIT_MAX,
    ENV_WAIT_MIN,
    MANAGER_QUERIES,
    MVP_CORPUS_FILENAME,
    ROLE_AUTHORIZED_DOC_IDS,
    ROLE_UNAUTHORIZED_DOC_IDS,
    SIMULATED_FILING_OVERRIDE,
    STAFF_QUERIES,
    QueryCase,
    find_rbac_leaks,
    make_uncached_query,
)


class _LoadAuditTracker:
    """Thread-safe counter for per-role request volume and RBAC/contract violations."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._role_requests: dict[str, int] = {"staff": 0, "manager": 0, "admin": 0}
        self._leaks: list[str] = []
        self._contract_errors: list[str] = []

    def record_request(self, role: RoleName) -> None:
        with self._lock:
            self._role_requests[role] = self._role_requests.get(role, 0) + 1

    def record_leak(self, detail: str) -> None:
        with self._lock:
            self._leaks.append(detail)

    def record_contract_error(self, detail: str) -> None:
        with self._lock:
            self._contract_errors.append(detail)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "role_requests": dict(self._role_requests),
                "leak_count": len(self._leaks),
                "leaks": list(self._leaks[:20]),
                "contract_error_count": len(self._contract_errors),
                "contract_errors": list(self._contract_errors[:20]),
            }


_TRACKER = _LoadAuditTracker()
_ACTION_COUNTER = itertools.count(1)


def _corpus_filename() -> str:
    return os.environ.get(ENV_CORPUS_FILE, MVP_CORPUS_FILENAME).strip() or MVP_CORPUS_FILENAME


def _wait_bounds() -> tuple[float, float]:
    low = float(os.environ.get(ENV_WAIT_MIN, "0.05"))
    high = float(os.environ.get(ENV_WAIT_MAX, "0.15"))
    return max(0.0, low), max(low, high)


def _query_mode() -> str:
    return os.environ.get(ENV_QUERY_MODE, "mixed").strip().lower() or "mixed"


@events.quitting.add_listener
def _write_summary_on_quit(environment: Any, **_kwargs: Any) -> None:
    """Persist sanitized T6 audit and latency summary when requested by the runner."""
    summary_path = os.environ.get(ENV_SUMMARY_PATH, "").strip()
    if not summary_path:
        return
    total = environment.stats.total
    summary = {
        "audit": _TRACKER.snapshot(),
        "total_requests": total.num_requests,
        "total_failures": total.num_failures,
        "requests_per_second": round(float(total.total_rps), 2),
        "avg_ms": round(float(total.avg_response_time), 2),
        "p50_ms": round(float(total.get_response_time_percentile(0.50)), 2),
        "p95_ms": round(float(total.get_response_time_percentile(0.95)), 2),
        "p99_ms": round(float(total.get_response_time_percentile(0.99)), 2),
        "max_ms": round(float(total.max_response_time), 2),
    }
    Path(summary_path).write_text(json.dumps(summary, indent=2), encoding="utf-8")


class BaseRoleLoadUser(HttpUser):
    """Shared Locust user behavior enforcing live RBAC & contract assertions."""

    abstract = True
    role: RoleName = "staff"
    token_env_var: str = ENV_STAFF_TOKEN
    queries: tuple[QueryCase, ...] = ()

    def wait_time(self) -> float:
        low, high = _wait_bounds()
        return between(low, high)(self)

    def on_start(self) -> None:
        token = os.environ.get(self.token_env_var, "").strip()
        if not token:
            raise RuntimeError(
                f"Missing session token env var {self.token_env_var} for {self.role}"
            )
        self._headers = {"Authorization": f"Bearer {token}"}
        self._query_cycle = itertools.cycle(self.queries)
        self._auth_doc_cycle = itertools.cycle(ROLE_AUTHORIZED_DOC_IDS[self.role])
        unauth_ids = ROLE_UNAUTHORIZED_DOC_IDS[self.role]
        self._unauth_doc_cycle = itertools.cycle(unauth_ids) if unauth_ids else None
        self._step = 0

    def _decode_json(self, resp: Any, endpoint_name: str, context: str) -> Any | None:
        try:
            return resp.json()
        except ValueError:
            detail = f"{endpoint_name} ({context}) -> invalid JSON"
            _TRACKER.record_contract_error(detail)
            resp.failure(detail)
            return None

    def _check_leaks(self, resp: Any, body: Any, context: str) -> bool:
        leaks = find_rbac_leaks(self.role, body, filename=_corpus_filename())
        if leaks:
            for leak in leaks:
                _TRACKER.record_leak(f"{context}: {leak}")
            resp.failure("; ".join(leaks))
            return False
        return True

    def _run_query(self) -> None:
        case = next(self._query_cycle)
        self._step += 1
        query_text = (
            make_uncached_query(case.query, self._step)
            if _query_mode() == "uncached"
            else case.query
        )

        endpoint_name = f"POST /query [{self.role}]"
        with self.client.post(
            "/query",
            json={"query": query_text, "language": case.language},
            headers=self._headers,
            name=endpoint_name,
            catch_response=True,
        ) as resp:
            _TRACKER.record_request(self.role)
            if resp.status_code != 200:
                detail = f"{endpoint_name} ({case.label}) -> HTTP {resp.status_code}"
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return

            body = self._decode_json(resp, endpoint_name, case.label)
            if body is None or not self._check_leaks(resp, body, case.label):
                return

            citations = body.get("citations") or []
            cited_ids = {c.get("document_id") for c in citations if isinstance(c, dict)}
            if case.expect_empty_citations and cited_ids:
                detail = f"{endpoint_name} ({case.label}) expected empty citations, got {cited_ids}"
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return
            if case.expected_any_doc_ids and not cited_ids.intersection(case.expected_any_doc_ids):
                detail = (
                    f"{endpoint_name} ({case.label}) expected one of "
                    f"{case.expected_any_doc_ids}, got {cited_ids}"
                )
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return
            if case.expect_warnings and not body.get("warnings"):
                detail = f"{endpoint_name} ({case.label}) expected warnings but received none"
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return
            resp.success()

    def _open_authorized_document(self) -> None:
        doc_id = next(self._auth_doc_cycle)
        endpoint_name = f"GET /documents/{{id}} [authorized:{self.role}]"
        with self.client.get(
            f"/documents/{doc_id}",
            headers=self._headers,
            name=endpoint_name,
            catch_response=True,
        ) as resp:
            _TRACKER.record_request(self.role)
            if resp.status_code != 200:
                detail = f"{endpoint_name} ({doc_id}) -> HTTP {resp.status_code}"
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return
            body = self._decode_json(resp, endpoint_name, doc_id)
            if body is None or not self._check_leaks(resp, body, f"open({doc_id})"):
                return
            if body.get("id") != doc_id:
                detail = f"{endpoint_name} returned mismatched id {body.get('id')!r}"
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return
            resp.success()

    def _open_unauthorized_document(self) -> None:
        if self._unauth_doc_cycle is None:
            return
        doc_id = next(self._unauth_doc_cycle)
        endpoint_name = f"GET /documents/{{id}} [denied-404:{self.role}]"
        with self.client.get(
            f"/documents/{doc_id}",
            headers=self._headers,
            name=endpoint_name,
            catch_response=True,
        ) as resp:
            _TRACKER.record_request(self.role)
            if resp.status_code != 404:
                detail = (
                    f"{endpoint_name} ({doc_id}) expected masked 404, got HTTP {resp.status_code}"
                )
                _TRACKER.record_leak(detail)
                resp.failure(detail)
                return
            body = self._decode_json(resp, endpoint_name, doc_id)
            if body is None or not self._check_leaks(resp, body, f"denied_open({doc_id})"):
                return
            if body.get("error_code") != "not_found":
                detail = f"{endpoint_name} unexpected error_code={body.get('error_code')!r}"
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return
            resp.success()


class StaffLoadUser(BaseRoleLoadUser):
    """Concurrent standard staff session (cannot view restricted docs or approve reviews)."""

    fixed_count = 1
    role: RoleName = "staff"
    token_env_var = ENV_STAFF_TOKEN
    queries = STAFF_QUERIES

    @task(6)
    def query_bilingual(self) -> None:
        self._run_query()

    @task(2)
    def open_authorized(self) -> None:
        self._open_authorized_document()

    @task(2)
    def probe_restricted_document(self) -> None:
        self._open_unauthorized_document()

    @task(1)
    def verify_review_forbidden(self) -> None:
        endpoint_name = "GET /reviews/audit [denied-403:staff]"
        with self.client.get(
            "/reviews/audit",
            headers=self._headers,
            name=endpoint_name,
            catch_response=True,
        ) as resp:
            _TRACKER.record_request(self.role)
            if resp.status_code != 403:
                detail = f"staff /reviews/audit expected 403, got HTTP {resp.status_code}"
                _TRACKER.record_leak(detail)
                resp.failure(detail)
                return
            body = self._decode_json(resp, endpoint_name, "audit_403")
            if body is None or not self._check_leaks(resp, body, "staff_audit_403"):
                return
            if body.get("error_code") != "access_denied":
                detail = f"{endpoint_name} unexpected error_code={body.get('error_code')!r}"
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return
            resp.success()

    @task(1)
    def verify_post_review_forbidden(self) -> None:
        endpoint_name = "POST /reviews [denied-403:staff]"
        action_id = f"ACT-T6-STF-{next(_ACTION_COUNTER):06d}"
        with self.client.post(
            "/reviews",
            json={
                "action_id": action_id,
                "document_id": "DOC-012",
                "decision": "approve",
                "confirmed": True,
                "reason": "T6 negative staff review check",
            },
            headers=self._headers,
            name=endpoint_name,
            catch_response=True,
        ) as resp:
            _TRACKER.record_request(self.role)
            if resp.status_code != 403:
                detail = f"staff POST /reviews expected 403, got HTTP {resp.status_code}"
                _TRACKER.record_leak(detail)
                resp.failure(detail)
                return
            body = self._decode_json(resp, endpoint_name, action_id)
            if body is None or not self._check_leaks(resp, body, "staff_post_review_403"):
                return
            if body.get("error_code") != "access_denied":
                detail = f"{endpoint_name} unexpected error_code={body.get('error_code')!r}"
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return
            resp.success()


class ManagerLoadUser(BaseRoleLoadUser):
    """Concurrent manager session (authorized for manager docs + simulated reviews)."""

    fixed_count = 1
    role: RoleName = "manager"
    token_env_var = ENV_MANAGER_TOKEN
    queries = MANAGER_QUERIES

    @task(6)
    def query_bilingual(self) -> None:
        self._run_query()

    @task(2)
    def open_authorized(self) -> None:
        self._open_authorized_document()

    @task(1)
    def probe_admin_document(self) -> None:
        self._open_unauthorized_document()

    @task(1)
    def submit_simulated_review(self) -> None:
        endpoint_name = "POST /reviews [manager]"
        action_id = f"ACT-T6-MGR-{next(_ACTION_COUNTER):06d}"
        with self.client.post(
            "/reviews",
            json={
                "action_id": action_id,
                "document_id": "DOC-012",
                "decision": "override",
                "confirmed": True,
                "override": SIMULATED_FILING_OVERRIDE,
                "reason": "T6 concurrent simulated review check",
            },
            headers=self._headers,
            name=endpoint_name,
            catch_response=True,
        ) as resp:
            _TRACKER.record_request(self.role)
            if resp.status_code != 200:
                detail = f"manager POST /reviews -> HTTP {resp.status_code}"
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return
            body = self._decode_json(resp, endpoint_name, action_id)
            if body is None or not self._check_leaks(resp, body, f"mgr_review({action_id})"):
                return
            if body.get("simulated") is not True or body.get("source_modified") is not False:
                detail = f"manager POST /reviews violated simulation flags: {body}"
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return
            resp.success()

    @task(1)
    def probe_admin_review_masked_404(self) -> None:
        endpoint_name = "POST /reviews [denied-404:manager]"
        action_id = f"ACT-T6-MGR-DENY-{next(_ACTION_COUNTER):06d}"
        with self.client.post(
            "/reviews",
            json={
                "action_id": action_id,
                "document_id": "DOC-006",
                "decision": "approve",
                "confirmed": True,
                "reason": "T6 cross-tier review existence masking check",
            },
            headers=self._headers,
            name=endpoint_name,
            catch_response=True,
        ) as resp:
            _TRACKER.record_request(self.role)
            if resp.status_code != 404:
                detail = (
                    f"manager POST /reviews on DOC-006 expected 404, got HTTP {resp.status_code}"
                )
                _TRACKER.record_leak(detail)
                resp.failure(detail)
                return
            body = self._decode_json(resp, endpoint_name, action_id)
            if body is None or not self._check_leaks(resp, body, "mgr_denied_review_404"):
                return
            if body.get("error_code") != "not_found":
                detail = f"{endpoint_name} unexpected error_code={body.get('error_code')!r}"
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return
            resp.success()

    @task(1)
    def inspect_audit_without_admin_leaks(self) -> None:
        endpoint_name = "GET /reviews/audit [manager]"
        with self.client.get(
            "/reviews/audit",
            headers=self._headers,
            name=endpoint_name,
            catch_response=True,
        ) as resp:
            _TRACKER.record_request(self.role)
            if resp.status_code != 200:
                detail = f"manager GET /reviews/audit -> HTTP {resp.status_code}"
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return
            body = self._decode_json(resp, endpoint_name, "manager_audit")
            if body is None or not self._check_leaks(resp, body, "manager_audit"):
                return
            resp.success()


class AdminLoadUser(BaseRoleLoadUser):
    """Concurrent admin session (full authorized access + cross-tier audit creation)."""

    fixed_count = 1
    role: RoleName = "admin"
    token_env_var = ENV_ADMIN_TOKEN
    queries = ADMIN_QUERIES

    @task(6)
    def query_bilingual(self) -> None:
        self._run_query()

    @task(2)
    def open_authorized(self) -> None:
        self._open_authorized_document()

    @task(1)
    def submit_admin_restricted_review(self) -> None:
        endpoint_name = "POST /reviews [admin]"
        action_id = f"ACT-T6-ADM-{next(_ACTION_COUNTER):06d}"
        with self.client.post(
            "/reviews",
            json={
                "action_id": action_id,
                "document_id": "DOC-006",
                "decision": "approve",
                "confirmed": True,
                "reason": "T6 concurrent admin review isolation test",
            },
            headers=self._headers,
            name=endpoint_name,
            catch_response=True,
        ) as resp:
            _TRACKER.record_request(self.role)
            if resp.status_code != 200:
                detail = f"admin POST /reviews -> HTTP {resp.status_code}"
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return
            body = self._decode_json(resp, endpoint_name, action_id)
            if body is None or not self._check_leaks(resp, body, f"admin_review({action_id})"):
                return
            if body.get("simulated") is not True or body.get("source_modified") is not False:
                detail = f"admin POST /reviews violated simulation flags: {body}"
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return
            resp.success()

    @task(1)
    def inspect_audit(self) -> None:
        endpoint_name = "GET /reviews/audit [admin]"
        with self.client.get(
            "/reviews/audit",
            headers=self._headers,
            name=endpoint_name,
            catch_response=True,
        ) as resp:
            _TRACKER.record_request(self.role)
            if resp.status_code != 200:
                detail = f"admin GET /reviews/audit -> HTTP {resp.status_code}"
                _TRACKER.record_contract_error(detail)
                resp.failure(detail)
                return
            body = self._decode_json(resp, endpoint_name, "admin_audit")
            if body is None or not self._check_leaks(resp, body, "admin_audit"):
                return
            resp.success()
