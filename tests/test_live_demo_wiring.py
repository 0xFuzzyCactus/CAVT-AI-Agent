"""Integration and security tests for Issue #20 live demo wiring."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient

from scripts import check_repo_hygiene, setup_env
from src.agent.agent import DocumentationAgent
from src.agent.classification import FilingLLMOutput
from src.agent.llm import GroundedLLMOutput
from src.agent.schemas import AuthorizedEvidence, LanguageCode
from src.agent.versioning import VersioningReport
from src.api.access import AuthorizedRepository, detect_query_intent
from src.api.auth import create_default_demo_sessions
from src.api.main import create_app
from src.api.schemas import QueryRequest
from src.connectors import DiwanReadOnlyConnector, SharedFoldersReadOnlyConnector

ROOT = Path(__file__).resolve().parents[1]


class _SpyLLM:
    """Offline LLM stub verifying RBAC-filtered evidence and routing across UC1–UC4."""

    model_name = "spy-offline-llm"

    def __init__(self, *, raise_error: bool = False) -> None:
        self.raise_error = raise_error
        self.seen_evidence_ids: list[list[str]] = []
        self.calls: int = 0

    def generate_grounded_answer(
        self,
        *,
        query: str,
        response_language: LanguageCode,
        evidence: Sequence[AuthorizedEvidence],
        versioning: VersioningReport,
    ) -> GroundedLLMOutput:
        self.calls += 1
        self.seen_evidence_ids.append([item.id for item in evidence])
        if self.raise_error:
            raise RuntimeError("Simulated upstream Gemini outage (secret-stack-detail)")
        selected = (
            versioning.primary_family.selected_approved
            if versioning.primary_family and versioning.primary_family.selected_approved
            else evidence[0]
        )
        return GroundedLLMOutput(
            answer=f"Grounded answer from {selected.id} ({selected.source_ref}).",
            cited_document_ids=[selected.id],
            warnings=[],
            insufficient_evidence=False,
        )

    def generate_with_prompt(
        self,
        *,
        system_instruction: str,
        user_payload: str,
    ) -> GroundedLLMOutput:
        self.calls += 1
        if self.raise_error:
            raise RuntimeError("Simulated upstream Gemini outage")
        cited: list[str] = []
        for candidate in ("DOC-009", "DOC-010", "DOC-011", "DOC-013", "DOC-014"):
            if candidate in user_payload:
                cited.append(candidate)
        self.seen_evidence_ids.append(list(cited))
        return GroundedLLMOutput(
            answer="Dated summary / follow-up grounded output.",
            cited_document_ids=cited,
            warnings=[],
            insufficient_evidence=False,
        )

    def generate_structured(
        self,
        *,
        system_instruction: str,
        user_payload: str,
        response_model: type[Any],
    ) -> Any:
        self.calls += 1
        if self.raise_error:
            raise RuntimeError("Simulated upstream Gemini outage")
        assert response_model is FilingLLMOutput
        cited = [doc_id for doc_id in ("DOC-008", "DOC-012") if doc_id in user_payload]
        self.seen_evidence_ids.append(list(cited))
        return FilingLLMOutput(
            answer="File the 2026 training report under Training & Quality per GUIDE-SEC-3.2.",
            cited_document_ids=cited or ["DOC-008"],
            warnings=[],
            category="Training Reports",
            owner_department="Training & Quality",
            folder="/Shared/Training/Reports/2026",
            tags=["training", "report", "quality"],
            guide_ref="GUIDE-SEC-3.2",
            rationale="Matched section GUIDE-SEC-3.2 in the Classification Guide.",
            insufficient_evidence=False,
        )


def test_setup_env_generates_and_preserves_demo_tokens(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text(
        (ROOT / ".env.example").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    setup_env.create_env(tmp_path)
    env_file = tmp_path / ".env"
    values = dotenv_values(env_file)

    tokens = [
        values.get("CAVT_DEMO_STAFF_TOKEN"),
        values.get("CAVT_DEMO_MANAGER_TOKEN"),
        values.get("CAVT_DEMO_ADMIN_TOKEN"),
    ]
    assert all(tok and len(tok) >= 16 for tok in tokens)
    assert len(set(tokens)) == 3

    # Running create_env again must preserve existing passwords and tokens untouched.
    original_db_pw = values["CAVT_DB_PASSWORD"]
    original_staff = values["CAVT_DEMO_STAFF_TOKEN"]
    setup_env.create_env(tmp_path)
    after = dotenv_values(env_file)
    assert after["CAVT_DB_PASSWORD"] == original_db_pw
    assert after["CAVT_DEMO_STAFF_TOKEN"] == original_staff

    # Upgrading an older .env missing demo tokens adds them without overwriting DB passwords.
    legacy = tmp_path / "legacy.env"
    legacy.write_text("POSTGRES_PASSWORD=keep-pg\nCAVT_DB_PASSWORD=keep-app\n", encoding="utf-8")
    setup_env.ensure_demo_tokens(legacy)
    upgraded = dotenv_values(legacy)
    assert upgraded["POSTGRES_PASSWORD"] == "keep-pg"
    assert upgraded["CAVT_DB_PASSWORD"] == "keep-app"
    assert upgraded["CAVT_DEMO_STAFF_TOKEN"]
    assert upgraded["CAVT_DEMO_MANAGER_TOKEN"]
    assert upgraded["CAVT_DEMO_ADMIN_TOKEN"]


def test_hygiene_rejects_non_empty_demo_tokens_in_env_example() -> None:
    hits = check_repo_hygiene.scan_text_content(
        ".env.example",
        "CAVT_DEMO_STAFF_TOKEN=hardcoded-demo-secret\n",
    )
    assert len(hits) == 1
    assert "CAVT_DEMO_STAFF_TOKEN" in hits[0]
    assert "hardcoded-demo-secret" not in hits[0]


def test_demo_sessions_read_env_tokens_and_reject_duplicates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CAVT_DEMO_STAFF_TOKEN", "tok-staff-env-123")
    monkeypatch.setenv("CAVT_DEMO_MANAGER_TOKEN", "tok-manager-env-456")
    monkeypatch.setenv("CAVT_DEMO_ADMIN_TOKEN", "tok-admin-env-789")

    store, tokens = create_default_demo_sessions()
    assert tokens == {
        "staff": "tok-staff-env-123",
        "manager": "tok-manager-env-456",
        "admin": "tok-admin-env-789",
    }
    assert store.verify_token("tok-manager-env-456") is not None

    monkeypatch.setenv("CAVT_DEMO_ADMIN_TOKEN", "tok-staff-env-123")
    with pytest.raises(ValueError, match="distinct"):
        create_default_demo_sessions()


def test_default_live_app_loads_full_108_record_corpus_and_enforces_rbac(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("CAVT_CORPUS_FILE", raising=False)
    monkeypatch.setenv("CAVT_DEMO_STAFF_TOKEN", "live-staff-token")
    monkeypatch.setenv("CAVT_DEMO_MANAGER_TOKEN", "live-manager-token")
    monkeypatch.setenv("CAVT_DEMO_ADMIN_TOKEN", "live-admin-token")

    app = create_app()
    client = TestClient(app)

    # Staff can open Partner X, Training Report, Follow-ups, and OCR records from mvp_corpus.json.
    for doc_id in ("DOC-009", "DOC-012", "DOC-013", "DOC-014", "DOC-016"):
        res = client.get(
            f"/documents/{doc_id}",
            headers={"Authorization": "Bearer live-staff-token"},
        )
        assert res.status_code == 200
        assert res.json()["id"] == doc_id

    # Restricted records stay existence-masked (404) for staff.
    for restricted_id in ("DOC-005", "DOC-006", "DOC-017", "DOC-018"):
        res = client.get(
            f"/documents/{restricted_id}",
            headers={"Authorization": "Bearer live-staff-token"},
        )
        assert res.status_code == 404

    # 3-segment code HR-SHIELD-2026 resolves for manager (DOC-017) and returns 0 for staff.
    mgr_res = client.post(
        "/query",
        json={"query": "HR-SHIELD-2026", "language": "ar"},
        headers={"Authorization": "Bearer live-manager-token"},
    )
    assert mgr_res.status_code == 200
    assert any(c["document_id"] == "DOC-017" for c in mgr_res.json()["citations"])

    staff_res = client.post(
        "/query",
        json={"query": "HR-SHIELD-2026", "language": "ar"},
        headers={"Authorization": "Bearer live-staff-token"},
    )
    assert staff_res.status_code == 200
    assert staff_res.json()["citations"] == []
    assert "DOC-017" not in str(staff_res.json())


def test_agent_integration_routes_uc1_to_uc4_with_pre_retrieval_rbac_and_fallback() -> None:
    assert detect_query_intent("ما أحدث إجراء مشتريات معتمد؟") == "qa"
    assert detect_query_intent("لخّص اتفاقية الشريك X وهل هناك تعارض؟") == "summary"
    assert detect_query_intent("Where should a 2026 training report be filed?") == "filing"
    assert detect_query_intent("ما المراسلات المعلقة التي تحتاج متابعة؟") == "followups"

    store, tokens = create_default_demo_sessions(use_env=False)
    staff_session = store.verify_token(tokens["staff"])
    assert staff_session is not None

    spy_llm = _SpyLLM()
    repo = AuthorizedRepository(
        connectors=(
            DiwanReadOnlyConnector(filename="mvp_corpus.json"),
            SharedFoldersReadOnlyConnector(filename="mvp_corpus.json"),
        ),
        agent=DocumentationAgent(llm=spy_llm),
    )

    # 1) Pre-retrieval RBAC: staff querying FALCON-900 NEVER invokes the LLM or passes DOC-005.
    denied = repo.answer_authorized_query(
        staff_session,
        QueryRequest(query="ما هو سقف التفاوض السري في مشروع FALCON-900؟", language="ar"),
    )
    assert denied.citations == []
    assert spy_llm.calls == 0

    # 2) UC1 / T1 procurement: agent receives PROC-001 siblings and selects approved DOC-001.
    t1 = repo.answer_authorized_query(
        staff_session,
        QueryRequest(query="ما أحدث إجراء مشتريات معتمد؟", language="ar"),
    )
    assert any(c.document_id == "DOC-001" for c in t1.citations)
    assert "DOC-005" not in spy_llm.seen_evidence_ids[-1]

    # 3) UC2 / T2 Partner X summary: routes to summarize_agreement_from_evidence.
    t2 = repo.answer_authorized_query(
        staff_session,
        QueryRequest(
            query="Summarize the Partner X agreement and flag any conflict",
            language="en",
        ),
    )
    assert any(c.document_id in {"DOC-009", "DOC-010"} for c in t2.citations)

    # 4) UC3 / T4 filing recommendation: returns populated guide-backed filing_suggestion!
    t4 = repo.answer_authorized_query(
        staff_session,
        QueryRequest(
            query="Where should a 2026 vocational training report be filed?",
            language="en",
        ),
    )
    assert t4.filing_suggestion is not None
    assert t4.filing_suggestion.guide_ref == "GUIDE-SEC-3.2"
    assert t4.filing_suggestion.folder == "/Shared/Training/Reports/2026"

    # 5) UC4 / Task 12 follow-ups: routes to identify_followups_from_evidence.
    uc4 = repo.answer_authorized_query(
        staff_session,
        QueryRequest(query="ما المراسلات المعلقة التي تحتاج متابعة؟", language="ar"),
    )
    assert uc4.citations

    # 6) Live-LLM outage falls back safely to offline deterministic gateway without leaking errors.
    failing_repo = AuthorizedRepository(
        connectors=(
            DiwanReadOnlyConnector(filename="mvp_corpus.json"),
            SharedFoldersReadOnlyConnector(filename="mvp_corpus.json"),
        ),
        agent=DocumentationAgent(llm=_SpyLLM(raise_error=True)),
    )
    fallback = failing_repo.answer_authorized_query(
        staff_session,
        QueryRequest(query="ما أحدث إجراء مشتريات معتمد؟", language="ar"),
    )
    assert any(c.document_id == "DOC-001" for c in fallback.citations)
    assert "secret-stack-detail" not in fallback.answer
    assert any("Gemini" in w for w in fallback.warnings)
