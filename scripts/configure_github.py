"""Maintainer-only commands for the CAVT project and first-time main protection."""

import sys

from scripts.team_board import FIELD, OWNER, REPO, TITLE, gh, sync

API = f"repos/{REPO}"
VERSION = "X-GitHub-Api-Version: 2026-03-10"


def protect() -> None:
    branch = gh("api", f"{API}/branches/main")
    path = f"{API}/branches/main/protection"
    if branch["protected"]:
        print("Existing protection found. Inspect rules before changing them.")
    else:
        checks = gh("api", f"{API}/commits/main/check-runs")["check_runs"]
        if not any(c["name"] == "verify" and c["app"]["slug"] == "github-actions" for c in checks):
            raise SystemExit("Confirm the verify check is available before requiring it.")
        gh(
            "api",
            "--method",
            "PUT",
            path,
            payload={
                "required_status_checks": {"strict": True, "contexts": ["verify"]},
                "required_pull_request_reviews": {
                    "required_approving_review_count": 1,
                    "dismiss_stale_reviews": True,
                },
                "enforce_admins": True,
                "restrictions": None,
                "allow_force_pushes": False,
                "allow_deletions": False,
                "required_conversation_resolution": True,
            },
        )
    rules = gh("api", path)
    print("Checks", rules.get("required_status_checks", {}).get("contexts"))
    print(
        "Approvals",
        rules.get("required_pull_request_reviews", {}).get("required_approving_review_count"),
    )
    print("Enforce for admins", rules.get("enforce_admins", {}).get("enabled"))


def board() -> None:
    if gh("api", "user")["login"].lower() != OWNER.lower():
        raise SystemExit("Run this command as the project owner.")
    args = ["--owner", OWNER, "--format", "json"]
    projects = gh("project", "list", *args, "--limit", "100")["projects"]
    matches = [p for p in projects if p["title"] == TITLE]
    if len(matches) > 1:
        raise SystemExit("Multiple matches, verify the dedicated project first.")
    project = matches[0] if matches else gh("project", "create", *args, "--title", TITLE)
    n = str(project["number"])
    if project.get("public"):
        raise SystemExit("Expected a private board.")
    print(project["url"], flush=True)
    gh("project", "link", n, "--owner", OWNER, "--repo", REPO)
    sync(n, add=True)
    fields = gh("api", "-H", VERSION, f"users/{OWNER}/projectsV2/{n}/fields")
    if isinstance(fields, dict):
        fields = fields["fields"]
    stage_id = next(f["id"] for f in fields if f["name"] == FIELD)
    views = gh(
        "api",
        "graphql",
        "-f",
        """query=query($login:String!, $num:Int!) {
      user(login:$login) {projectV2(number:$num){views(first:50){nodes{name layout number}}}}
    }""",
        "-f",
        f"login={OWNER}",
        "-F",
        f"num={n}",
    )["data"]["user"]["projectV2"]["views"]["nodes"]
    view = next(
        (v for v in views if v["name"] == "Team board" and v["layout"] == "BOARD_LAYOUT"), None
    )
    if not view:
        uid = gh("api", "user")["id"]
        result = gh(
            "api",
            "-H",
            VERSION,
            f"users/{uid}/projectsV2/{n}/views",
            payload={"name": "Team board", "layout": "board", "vertical_group_by": [stage_id]},
        )
        view = result.get("value", result)
    print(f"{project['url']}/views/{view['number']}")
    gh("variable", "set", "CAVT_PROJECT_NUMBER", "--repo", REPO, "--body", n)


if __name__ == "__main__":
    if sys.argv[1:] == ["protect"]:
        protect()
    elif sys.argv[1:] == ["board"]:
        board()
    else:
        raise SystemExit("Choose board or protect")
