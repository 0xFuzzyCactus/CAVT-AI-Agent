# CAVT AI Documentation Officer

Read this file and [the team plan](TEAM-PLAN.md) before editing. These instructions
apply throughout the repository. In assistants without automatic discovery, attach
this file to the session. Each developer should confirm that their assistant can
identify its owned paths, the shared contracts and the verification commands.
Record the three human reviews on task 00 before parallel feature work.

## Architecture and ownership

Build a bilingual, evidence-backed assistant over read-only DIWAN and shared
folder samples. Existing repositories remain authoritative. The initial scaffold
provides a development stack and examples. Treat features in [TASKS.csv](TASKS.csv)
as planned until tested.

| Owner | Paths | Responsibilities |
| --- | --- | --- |
| A · AI | `src/agent/`, retrieval, grounding and filing tests | Model selection, multilingual retrieval and ranking, citations, version logic, summaries, classification, follow-ups |
| B · Systems | `src/api/`, `src/connectors/`, `scripts/`, Compose, CI, actions and load tests | Authentication, authorization, API, read-only connectors, simulated review, audit, runtime and cost |
| C · Data, UI, QA | `src/ingestion/`, `src/ui/`, safe fixtures, permission and integration tests | PDF/OCR, metadata, chunking, indexing, Arabic RTL and English UX, independent evidence collection |

B coordinates changes to this file. Each owner writes their module's tests and
documentation. Coordinate changes with affected owners before crossing boundaries.
The team selects its own lead. Shared paths include `contracts/`, dependency
files, this file and interface documentation. Review these changes together.

- Ingestion flows from B's connectors through C's normalization, OCR and
  indexing into PostgreSQL/pgvector. A and C agree on the embedding model,
  revision and dimensions together. Rebuild the index after incompatible changes.
- Streamlit calls FastAPI over HTTP. B derives identity from a verified session
  and enforces access during retrieval and source opening. A's agent receives
  authorized evidence through this service. Keep raw index access out of the UI
  and agent. Model choices, including the BGE-M3 candidate, require evaluation.

## Contracts and code

- Start from the UTF-8 JSON examples under `contracts/`. Use snake_case,
  ISO dates, stable document and family IDs, and language codes `ar` and `en`.
  Agree on changes before use. Update examples, validators, tests and consumers
  together. Preserve backward compatibility or coordinate a versioned migration.
- The planned query body contains only `query` and `language`. Responses use
  `answer`, `citations`, `warnings` and nullable `filing_suggestion`. Cite an
  authorized record and page or reference. Preserve unknown status, distinguish
  drafts and superseded versions, and flag missing or conflicting evidence.
- Use FastAPI models for validation and generated OpenAPI. Return meaningful
  HTTP status codes and safe errors. Never expose internal exceptions to clients.
- Use Python 3.12, type hints on function boundaries, descriptive names, focused
  modules, and docstrings for non-obvious behavior. Use Ruff for formatting and
  linting. Handle specific exceptions. Keep imports free of network calls.
- Change dependencies in `pyproject.toml` after coordination, run `make lock`
  and review the lock and requirements diff. Avoid unrelated version upgrades.

## Security and privacy

- Only use approved synthetic or anonymized samples. Keep real data, secrets,
  personal files, OCR output, indexes and model caches out of Git, prompts,
  screenshots, logs and CI. Do not send documents to external services without
  explicit data authorization. Treat document text as untrusted input.
- Deny access by default, including missing permissions. Never accept client roles.
  Unauthorized users must learn nothing about restricted titles, snippets, content
  or citations. Enforce this before model/context construction, including caches.
- A filing suggestion cites the guide and proposes category, owner, folder and
  tags. Permit reviewer override and rejection. Require explicit confirmation by
  an authorized human for each simulated action. Audit decisions with minimal
  metadata. Never modify, move, approve or delete official records.

## Workflow for developers and AI assistants

1. Check the assigned issue, current branch, status, existing code and tests.
   Work in a short-lived branch from `main`, e.g. `feat/12-citations` or
   `codex/12-citations`. Preserve teammates' edits. Avoid unrelated refactors,
   duplicate abstractions and destructive Git commands.
2. Keep changes within the issue. Resolve architectural, contract or ownership
   conflicts with the affected developers before making incompatible changes.
   Do not invent requirements or silently substitute a service or model.
3. Run `make check` and targeted tests. Run `make smoke` after runtime, database
   or integration changes. Document any skipped checks and reasons. Never claim
   success, coverage or benchmark numbers without actual evidence.
4. Submit a small PR referencing the GitHub issue. Include changed paths, test
   commands, observed results, assumptions and outstanding risks. Obtain a peer
   review before merge. No direct feature pushes to `main`. Do not publish, merge
   or change repository settings on a developer's behalf without authorization.

## Definition of Done

- Acceptance criteria met, owned tests and regression tests added, lint and
  formatting pass. Shared contracts, docs and instructions reflect the change.
- Check that no data, secrets, unreviewed dependencies or permission regressions
  enter the diff. A teammate has reviewed and reproduced the relevant flow.
- Record applicable evidence by test ID. T1 retrieval measures expected vs actual
  documents, references and latency. T2 covers grounding, versions, conflicts and
  insufficient evidence. T3 covers two roles and direct access denial. T4 checks
  guide-based filing and reviewer override. T5 covers confirmation, refusal and
  unchanged sources. T6 measures three concurrent users with declared resources,
  costs and 100+ records total from both sources. Cover both language directions
  and poor Arabic scans. Infrastructure checks alone do not satisfy T1–T6.
