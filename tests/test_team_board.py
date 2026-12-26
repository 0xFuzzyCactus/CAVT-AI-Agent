from unittest.mock import patch

import pytest

from scripts.team_board import issues, stage, tasks

OPEN = {"state": "open", "labels": [], "assignees": []}
DONE = {"state": "closed", "state_reason": "completed"}


@pytest.mark.parametrize(
    ("issue", "deps", "pulls", "expected"),
    [
        (OPEN, [OPEN], [], "Backlog"),
        (OPEN, [DONE], [], "Ready"),
        ({**OPEN, "assignees": ["owner"]}, [], [], "Ready"),
        ({**OPEN, "labels": [{"name": "working"}]}, [], [], "In progress"),
        (OPEN, [], [{"isDraft": True}], "In progress"),
        (OPEN, [], [{"isDraft": False}], "Review"),
        ({**OPEN, "labels": [{"name": "blocked"}]}, [], [], "Backlog"),
        (DONE, [], [], "Done"),
        ({"state": "closed", "state_reason": "not_planned"}, [], [], "Backlog"),
    ],
)
def test_stage(issue: dict, deps: list, pulls: list, expected: str) -> None:
    assert stage(issue, deps, pulls) == expected


def test_issue_import_reuses_existing_numbers() -> None:
    stored = []

    def fake(*args: str, payload: dict | None = None) -> list | dict:
        if not payload:
            return [stored.copy()]
        number = 100 + len(stored)
        stored.append({**payload, "number": number, "html_url": f"example/{number}"})
        return stored[-1]

    with patch("scripts.team_board.gh", side_effect=fake):
        first = issues(create=True)
        assert first == issues(create=True)
    assert len(tasks()) == len(stored) == 20
    assert "#103 #104 #105" in first["06"]["body"]
    assert first["00"]["body"].count("- [ ]") == 4


def test_sync_uses_closing_reference_and_actual_url() -> None:
    from scripts.team_board import targets

    plan = {row[0]: {**DONE, "html_url": "example/" + row[0]} for row in tasks()}
    plan["03"] = {**OPEN, "html_url": "example/44"}
    linked = [{"isDraft": False, "closingIssuesReferences": [{"url": "example/44"}]}]
    with patch("scripts.team_board.gh", return_value=linked):
        assert targets(plan)["03"] == "Review"


def test_existing_protection_is_never_replaced() -> None:
    from scripts.configure_github import protect

    with patch("scripts.configure_github.gh", side_effect=[{"protected": True}, {}]) as api:
        protect()
    assert all("payload" not in call.kwargs for call in api.call_args_list)


def test_new_protection_requires_review_and_ci() -> None:
    from scripts.configure_github import protect

    checks = {"check_runs": [{"name": "verify", "app": {"slug": "github-actions"}}]}
    with patch(
        "scripts.configure_github.gh", side_effect=[{"protected": False}, checks, {}, {}]
    ) as api:
        protect()
    rules = api.call_args_list[2].kwargs["payload"]
    assert rules["required_pull_request_reviews"]["required_approving_review_count"] == 1
    assert rules["required_status_checks"] == {"strict": True, "contexts": ["verify"]}
    assert rules["enforce_admins"]
    assert not rules["allow_deletions"] and not rules["allow_force_pushes"]
