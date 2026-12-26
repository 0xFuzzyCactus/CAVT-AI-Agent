# Working together

Read [AGENTS.md](AGENTS.md) first. In your coding assistant, verify that it can
summarize the paths it owns, the API boundary and the commands to run. Attach
the file manually if your tool does not load it. For plan task 00 each developer
should record that review on the team's tracking issue.

1. Pick a row from [TASKS.csv](TASKS.csv). Use the task template and record the
   plan ID, reviewer, acceptance criteria and dependencies. GitHub issue numbers
   can differ from plan IDs.
2. Start a short branch from the latest main, for example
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
