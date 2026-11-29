# NEEL Development Task API

Optional WSGI adapter: `NEELDevelopmentTaskAPI(chat_api, development_store)`.

- `POST /api/v1/development/tasks`: create a planned task using JSON
  `task_id`, `request`, and optional `project_id`. Optional
  `Idempotency-Key` is scoped to the authenticated owner.
- `GET /api/v1/development/tasks/{task_id}`: owner-scoped task read.
- `GET /api/v1/development/tasks/{task_id}/events?after_sequence=0&limit=100`:
  bounded owner-scoped audit pagination.

The adapter reuses the Chat API session, requires same-origin plus CSRF for
POST, and never accepts owner identity from the client. Cross-owner reads are
reported as not found. It is an opt-in adapter and is not mounted automatically;
the application composition root must route this prefix to an instance using
the same Chat API session authority and a private persistent database path.

Only planned-task intake and reads are exposed. No evidence advancement, patch
application, execution, Git write, approval, merge, or deploy route is present.
Evidence transitions must wait until artifact bytes can be verified in a guarded
workspace. The adapter does not claim to execute a development mission.
