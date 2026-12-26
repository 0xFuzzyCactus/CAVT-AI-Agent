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
        ({**OPEN, "assignees": ["owner"]}, [], [], "In progress"),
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
