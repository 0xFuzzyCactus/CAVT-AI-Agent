# Shared Contracts · Task 01 (Issue #2)

Canonical UTF-8 schemas and fixtures shared across Member A (`src/agent/`),
Member B (`src/api/`, `src/connectors/`), and Member C (`src/ingestion/`,
`src/ui/`). All Pydantic v2 validators live in [`src/api/schemas.py`](../src/api/schemas.py)
and are verified by [`tests/test_contracts.py`](../tests/test_contracts.py).

> **Implementation status:** Only `GET /health` and `GET /ready` are live in
> `src/api/main.py` as of Task 01. The planned document, query, and review
> endpoints below define the agreed HTTP contracts for Tasks 02–11.

## Contract Examples

| Example | Pydantic Model | Boundary |
| --- | --- | --- |
| [`document.json`](document.json) | `DocumentRecord` | Internal ingested record. Contains `access_roles`; never returned to the UI or prompts. |
| [`query.json`](query.json) | `QueryRequest` | Client request body (`query`, `language` only). Identity and roles come strictly from the verified session. |
| [`response.json`](response.json) | `QueryResponse` | Grounded answer with verifiable `citations`, `warnings`, and nullable `filing_suggestion`. |
| [`response_filing.json`](response_filing.json) | `QueryResponse` + `FilingSuggestion` | Grounded answer with a guide-backed filing recommendation awaiting human review. |
| [`review_decision.json`](review_decision.json) | `ReviewDecisionRequest` + `ReviewAuditRecord` | Simulated human review (`approve`, `override`, `reject`) and minimal read-only audit record. |
| [`error.json`](error.json) | `ErrorResponse` | Safe, non-leaking error envelope with existence masking. |

## Canonical Enums & Conventions

- **Naming & encoding:** `snake_case`, UTF-8, stable `id` and `family_id`, ISO dates (`YYYY-MM-DD`) and ISO 8601 UTC timestamps (`YYYY-MM-DDTHH:MM:SSZ`).
- **`DocumentStatus`:** `"approved" | "draft" | "superseded" | "unknown"`. Missing approval metadata must stay `"unknown"` — never inferred from date or version.
- **`LanguageCode`:** `"ar" | "en"`. Answers are returned in the requested language even across cross-language retrieval.
- **`SourceName`:** `"DIWAN" | "SHARED_FOLDERS"`. Both sources are strictly read-only.
- **`RoleName`:** `"staff" | "manager" | "admin"`.
- **`ReviewDecision`:** `"approve" | "override" | "reject"`.
- **`ErrorCode`:** `"invalid_request" | "unauthorized" | "access_denied" | "not_found" | "rate_limited" | "service_unavailable" | "internal_error"`.

## Version Authority Rules

1. Within a `family_id`, select the latest explicitly `"approved"` version even when a `"draft"` has a higher version number or newer date.
2. Link authorized `"superseded"` prior versions when relevant and distinguish competing `"draft"` records in warnings.
3. Preserve `"unknown"` status when approval metadata is absent and flag missing or conflicting evidence in `warnings`.

## Security & Permission Boundaries

- **Fail-closed ACLs:** Every `DocumentRecord` must declare a non-empty `access_roles` list of valid `RoleName` values. Records with empty or missing permissions are rejected at ingestion and denied by default at retrieval.
- **No client-supplied roles:** `QueryRequest` and `ReviewDecisionRequest` use `extra="forbid"` and reject any client-supplied `role`, `roles`, `access_roles`, or `actor` field with HTTP `422`.
- **No internal metadata leakage:** `AuthorizedDocument`, `SourceDocumentResponse`, `QueryResponse`, and `ErrorResponse` never expose `access_roles`, raw internal rows, or restricted titles/counts/snippets.
- **Re-check on source opening:** Opening a cited document re-verifies current session permissions on every request.
- **Existence masking:** Unauthorized (`401`/`403`) and missing (`404`) document responses must not reveal whether a restricted record exists.
- **Read-only simulated review:** `approve` and `override` require `confirmed: true` from an authorized reviewer session; `override` requires a replacement `FilingSuggestion`; `reject` forbids an override payload. Every `ReviewAuditRecord` records `simulated: true` and `source_modified: false`.

## Planned API Surface

| Method & Path | Request Model | Success Response | Error / Security Notes |
| --- | --- | --- | --- |
| `GET /health` *(live)* | — | `200` liveness JSON | Process probe only. |
| `GET /ready` *(live)* | — | `200` / `503` readiness JSON | Verifies pgvector (`cavt_app`) and Arabic/English OCR data. |
| `POST /query` *(planned · #5)* | `QueryRequest` | `200` `QueryResponse` | Server-verified session; `401`/`403` masked, `422` invalid body, `429` busy, `503` unavailable. |
| `GET /documents/{document_id}` *(planned · #5)* | — | `200` `SourceDocumentResponse` | Re-checks session permissions; masks restricted vs missing records. |
| `POST /reviews` *(planned · #10)* | `ReviewDecisionRequest` | `200` `ReviewAuditRecord` | Requires authorized reviewer role and explicit confirmation; sources remain read-only. |
