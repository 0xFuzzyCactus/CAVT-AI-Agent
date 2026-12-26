# Shared examples · task 01

Review these examples together before developing dependent features. They describe
a synthetic authorized manager session and can be loaded locally to build mocks.
Only /health and /ready are implemented application endpoints so far.

| Example | Boundary |
| --- | --- |
| [Document](document.json) | Internal source record for ingestion. Do not pass access roles or raw records to the UI. |
| [Query](query.json) | User question and desired answer language. Identity and role come from the verified session. |
| [Response](response.json) | A grounded answer with a reference to the record and page. Recheck access when opening it. |

Use ISO dates, UTF-8, stable source IDs and family IDs. Missing approval data must
remain unknown. Missing authorization must deny access. When applicable,
`filing_suggestion` will carry category, owning department, folder, tags and
guide reference for review. Agree on its schema and error cases in task 01.
