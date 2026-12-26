"""Provision CAVT issues and reconcile the team's dedicated GitHub Projects board."""

import csv
import json
import subprocess
import sys
from pathlib import Path

REPO = "0xFuzzyCactus/CAVT-AI-Agent"
OWNER = REPO.split("/")[0]
TITLE = "CAVT AI Agent · Team delivery"
FIELD = "Stage"
STAGES = ["Backlog", "Ready", "In progress", "Review", "Done"]
CSV = Path(__file__).resolve().parents[1] / "TASKS.csv"


def gh(*args: str, payload: dict | None = None) -> dict | list:
    cmd = ["gh", *args]
    if payload is not None:
        cmd.extend(["--input", "-"])
    result = subprocess.run(
        cmd,
        input=json.dumps(payload) if payload else None,
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    )
    return json.loads(result.stdout or "{}")


def tasks() -> list:
    with CSV.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))[1:]
    seen = set()
    for key, _, _, _, deps, _, _ in rows:
        if key in seen or not set(deps.split()) - {"-"} <= seen:
            raise ValueError(f"Unexpected dependency or duplicate in {key}")
        seen.add(key)
    if seen != {f"{n:02d}" for n in range(20)}:
        raise ValueError("Expected exactly tasks 00 through 19")
    return rows


def issues(create: bool = False) -> dict:
    existing = gh("api", "--paginate", "--slurp", f"repos/{REPO}/issues?state=all&per_page=100")
    found = {}
    for key, day, owner, reviewer, deps, title, criteria in tasks():
        marker = f"<!-- cavt-task:{key} -->"
        name = f"[{key}] {title}"
        matches = [
            item
            for page in existing
            for item in page
            if "pull_request" not in item
            and (marker in (item.get("body") or "") or item["title"] == name)
        ]
        if len(matches) > 1:
            raise ValueError(f"Duplicate task {key}. Review before continuing.")
        if matches:
            item = matches[0]
        elif create:
            links = " ".join(f"#{found[d]['number']}" for d in deps.split() if d != "-")
            body = (
                f"{marker}\n**المسؤول** {owner} · **المراجع** {reviewer} · **اليوم** {day}\n\n"
                f"**يعتمد على** {links or 'لا يوجد'}\n\n## شرط الإنجاز\n- [ ] {criteria}\n\n"
                f"[تعليمات الفريق](https://github.com/{REPO}/blob/main/AGENTS.md)"
            )
            if key == "00":
                body += "\n\n## مراجعة الأعضاء\n- [ ] A\n- [ ] B\n- [ ] C"
            item = gh("api", f"repos/{REPO}/issues", payload={"title": name, "body": body})
        else:
            raise ValueError(f"Missing issue for task {key}")
        found[key] = item
        print(key, item["html_url"], flush=True)
    return found


def stage(issue: dict, deps: list, prs: list) -> str:
    if issue["state"] == "closed":
        return "Done" if issue.get("state_reason") == "completed" else "Backlog"
    if any(dep.get("state_reason") != "completed" or dep["state"] != "closed" for dep in deps):
        return "Backlog"
    if any(label["name"] == "blocked" for label in issue["labels"]):
        return "Backlog"
    if any(not pr["isDraft"] for pr in prs):
        return "Review"
    return "In progress" if prs or issue["assignees"] else "Ready"


def targets(plan: dict) -> dict:
    pulls = gh(
        "pr",
        "list",
        "--repo",
        REPO,
        "--base",
        "main",
        "--limit",
        "100",
        "--json",
        "isDraft,closingIssuesReferences",
    )
    result = {}
    for key, _, _, _, deps, _, _ in tasks():
        issue = plan[key]
        url = issue["html_url"]
        linked = [p for p in pulls if any(r["url"] == url for r in p["closingIssuesReferences"])]
        target = stage(issue, [plan[d] for d in deps.split() if d != "-"], linked)
        result[key] = target
    return result


def labels() -> None:
    from urllib.parse import quote

    plan = issues()
    desired = targets(plan)
    names = {f"stage: {name}" for name in STAGES}
    path = f"repos/{REPO}"
    present = {label["name"] for label in gh("api", f"{path}/labels?per_page=100")}
    colors = ["cfd3d7", "a2eeef", "1d76db", "8957e5", "0e8a16"]
    palette = dict(zip([f"stage: {s}" for s in STAGES], colors, strict=True))
    palette["blocked"] = "b60205"
    for name, color in palette.items():
        if name not in present:
            gh("api", f"{path}/labels", payload={"name": name, "color": color})
    for key, issue in plan.items():
        url = f"{path}/issues/{issue['number']}/labels"
        expected = f"stage: {desired[key]}"
        current = names & {label["name"] for label in issue["labels"]}
        if expected not in current:
            gh("api", url, payload={"labels": [expected]})
        for old in current - {expected}:
            gh("api", "--method", "DELETE", f"{url}/{quote(old, safe='')}")
    verified = issues()
    for key, issue in verified.items():
        stages = names & {label["name"] for label in issue["labels"]}
        if stages != {f"stage: {desired[key]}"}:
            raise RuntimeError(f"Unverified stage on task {key}")


def sync(number: str, add: bool = False) -> None:
    plan = issues()
    project = gh("project", "view", number, "--owner", OWNER, "--format", "json")
    if project["title"] != TITLE:
        raise ValueError("Unexpected project name")
    args = [number, "--owner", OWNER, "--format", "json"]
    fields = gh("project", "field-list", *args)["fields"]
    field = next((f for f in fields if f["name"] == FIELD), None)
    if not field and add:
        field = gh(
            "project",
            "field-create",
            *args,
            "--name",
            FIELD,
            "--data-type",
            "SINGLE_SELECT",
            "--single-select-options",
            ",".join(STAGES),
        )
    if not field:
        raise ValueError("Missing project field")
    options = {opt["name"]: opt["id"] for opt in field["options"]}
    items = gh("project", "item-list", *args, "--limit", "100")["items"]
    by_url = {i["content"].get("url"): i for i in items}
    desired = targets(plan)
    for key in plan:
        issue = plan[key]
        url = issue["html_url"]
        item = by_url.get(url)
        if not item and add:
            item = gh("project", "item-add", *args, "--url", url)
        if not item:
            raise ValueError(f"Missing board item {url}")
        target = desired[key]
        if item.get(FIELD.lower()) != target:
            gh(
                "project",
                "item-edit",
                "--id",
                item["id"],
                "--project-id",
                project["id"],
                "--field-id",
                field["id"],
                "--single-select-option-id",
                options[target],
                "--format",
                "json",
            )
            print(key, target)


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["labels"]:
            labels()
        case ["issues"]:
            issues(create=True)
        case ["sync", n] | ["seed", n] if n.isdecimal():
            sync(n, add=sys.argv[1] == "seed")
        case _:
            raise SystemExit("Use issues, labels, seed PROJECT_NUMBER or sync PROJECT_NUMBER")
