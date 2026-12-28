# Working together

Read [AGENTS.md](AGENTS.md) first. In your coding assistant, verify that it can
summarize the paths it owns, the API boundary and the commands to run. Attach
the file manually if your tool does not load it. For plan task 00 each developer
should record that review on the team's tracking issue.

1. Find the existing issue matching [TASKS.csv](TASKS.csv). For new work record the
   plan ID, reviewer, acceptance criteria and dependencies. GitHub issue numbers
   can differ from plan IDs.
2. Use your personal branch from [AGENTS.md](AGENTS.md) for one issue at a time. For separate work start a short branch from the latest main, for example
   `git switch -c feat/12-citations origin/main` after `git fetch origin`.
3. Work within the affected module. Update the relevant tests. Run `make check`
   and, for integration or runtime changes, `make smoke`. Restart native services
   after changing API code.
4. Check `git status --short` and `git diff --cached`. Stage only relevant files,
   commit and open a pull request linking the actual issue. Include results and
   limitations. Get a teammate's review before merging.

Use Backlog → Ready → In progress → Review → Done. If blocked, link the blocking
issue. Use the checklist in [the PR template](.github/pull_request_template.md).
The GitHub Actions workflow runs on PRs and pushes to main without model credentials.

## Board operations

[Team board](https://github.com/users/0xFuzzyCactus/projects/1/views/2) uses the built-in Status field on issues. Backlog holds tasks
with incomplete dependencies or a `blocked` label. Unblocked work is Ready.
The working label or a linked draft means In progress. A linked open non-draft PR
targeting main means Review. GitHub closure as completed means Done.
Include `Closes #N` in the PR body for automatic linking and closure. Reopening
or closing a PR without merge recomputes the stage from current data.

The maintainer uses GitHub CLI with repository and project access and Python 3.12.
Run `python3 scripts/team_board.py issues` to import missing plan issues.
Use a dedicated private project named `CAVT AI Agent · Team delivery` linked
to the repo. Run `python3 scripts/team_board.py seed NUMBER` to populate the
project. Group the board columns by Status. To refresh on demand run
`python3 scripts/team_board.py sync NUMBER`. Use the actual project number.

Issues are preassigned. Add `working` when you start and remove it when releasing
a task. Native project workflows cover new items, linked pull requests and closure.
Leave the auto-close rule in mind when moving cards to Done.

After review and merge, the team-board workflow handles issue assignments,
labels, closure, reopening, and PR lifecycle events. It also reconciles daily
and supports manual dispatch. Set repository variable `CAVT_PROJECT_NUMBER`
and Actions secret `CAVT_PROJECT_TOKEN` with project write and issue and PR
read access. Use a dedicated credential, never a developer's CLI session.
Do not expose it to PR code. The workflow reads only trusted main.

See [the issue index](docs/issue-index.md) for the actual issue numbers. The
workflow also updates one stage label per issue with the repository token.
Other labels are preserved. The blocked label takes precedence for open tasks.
The project step needs the separate project credential described above.

For initial setup, configure the five Status options listed above first. Then the owner can run `python3 -m scripts.configure_github board`
to link the private project, seed cards, create the Status view and set the
project number. The separate admin command `python3 -m scripts.configure_github protect`
requests one approval, dismissal of stale reviews, resolution of discussions,
an up-to-date branch with a passing verify check, enforcement for admins and
no force pushes or deletion. Existing rules are left untouched.
