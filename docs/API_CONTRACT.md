# Shared API contract

## Adaptive Intelligence

An authenticated organization member can submit feedback for a visible alert with POST /api/intelligence/{alert_id}/feedback. Premise corrections require a typed claim and a verbatim quote from a visible source. GET /api/feedback returns only entries the caller can see, including reviewer access when permitted. POST /api/feedback/{feedback_id}/review requires a different authorized reviewer and a rationale. GET /api/feedback/candidates exports approved corrections only when the underlying source remains organization-visible and provider-shareable. Feedback and candidate review do not update premises or decisions.

GET /api/replay/adaptive returns the independent comparison, adaptation history, synthetic version snapshot, observed provider status, current extraction configuration, and caller-visible feedback counts. It does not start provider jobs.

When shadow is enabled for a PostgreSQL-backed organization, the dashboard
includes `shadow_available`. The separately scoped `GET /api/shadow` lists
authorized observations and aggregate pilot statistics, optionally as of a
timestamp. Reviewers request a run with `POST /api/shadow/documents/{id}`.
Authorized readers can submit exact-quote corrections at
`POST /api/shadow/observations/{id}/corrections`. A different reviewer can
approve or reject them at `POST /api/shadow/corrections/{id}/review`.
Approved, still-shareable corrections appear in the existing candidate
export. These routes return 404 when disabled and leave verified memory
and the decision pipeline untouched.

All routes are rooted at `/api`. JSON uses ISO-8601 timestamps and stable string identifiers. The closed verdict set is `BLOCK`, `VERIFY`, `PREMISE_CHANGED`, `CLEAR`, `SILENT`.

## Guard

- `POST /guard/evaluate` accepts a project, service, environment, draft text, and optional typed premises. It returns the verdict, cited historical evidence, deterministic checks, and targeted questions.
- `POST /guard/evaluations/{id}/answer` accepts one evidence-backed premise answer. It appends a premise revision and returns the updated evaluation.
- `GET /guard/evaluations/{id}` returns a prior result.

For a draft with replica count and connections per replica, Guard retrieves a stored experience tied to `db.max_connections`. Matching service takes priority, followed by event date and recorded date. Both dates must be on or before the evaluation's `as_of` cutoff. The response uses the existing `matched_experience_ids`, `summary`, and `citations` fields. The historical ceiling appears in the explanation. Only a current revision applicable to the draft's scope can set the rule's `threshold`. A scaling draft with no current ceiling gets `VERIFY` even when there is no precedent, in which case the historical citation and match lists are empty.

Connection-ceiling answers accept a non-negative whole number. Send no `evidence` to record a draft-only user assertion. A cited answer must match an authorized, stored premise with the same project, service, environment and resource. Cite the actual uploaded quote. Follow-up corrections use the returned evaluation ID. Answers never enter organizational premise history. Ingest a new source with the correct scope to amend shared history.

## Memory and ingestion

- `POST /documents/ingest` accepts text plus document metadata, persists a source chunk, extracts typed premises and memories, and returns intelligence and extraction mode. Identical text and metadata reuse the stored upload. Set `share_with_provider: true` only for synthetic or explicitly approved content.
- `GET /premises/history` accepts optional `key` and `as_of` filters. The cutoff only includes revisions recorded by that time. A Guard evaluation at that cutoff also respects each revision’s effective date.
- `GET /intelligence` lists authorized Antibody, Rewind, Butterfly, Bridge and Blindspot alerts. It accepts an optional `as_of` cutoff. `POST /guard/evaluate` returns proposal alerts in `intelligence` independently of the Guard verdict. Uploads with `doc_type: "proposal"` also return proposal alerts. See the [Nexus intelligence demo](INTELLIGENCE_DEMO.md) for supported decision references and requirement syntax.

Uploads may include `service`, `environment`, and `resource` metadata. Capacity confirmation requires matching resource scope. Cross-project experiences remain historical context. Citations must resolve to authorized stored text after Unicode NFC and whitespace normalization. Set `ECHO_SEED_DEMO=false` for upload-only memory. The offline extractor still supports connection exhaustion and managed-service policy. With approval and a provider, the API validates structured extraction and source spans, canonicalizes known keys, and flags unknown keys. Cache entries use the content hash, extraction schema version, and configured model identifier.

A fictional Orion upload can use `project: "Orion"`, `team: "platform"`, `service: "checkout-api"`, `environment: "production"`, `doc_type: "postmortem"`, and a historical `doc_date`, with this `content`:

> Database ceiling was 100 connections. Each replica opened 25 connections. At 6 replicas we exceeded the database connection ceiling, causing checkout failures.

## Ask and Replay

- `POST /ask` accepts optional project, environment, resource, cutoff and previous question. It returns claim-level citations, follow-ups, generation mode and retrieval mode. Identity is assigned on the server.
- `POST /replay/run` runs a fixed synthetic benchmark in isolated memory. Results include case-level expected and observed outputs, binary warning scores, verdict accuracy, per-mechanism scores and in-process scenario latency. No organizational records or model credentials enter the benchmark.
- `GET /replay/adaption` returns a recorded synthetic extraction comparison or null if no report is bundled. This authenticated route reads a local aggregate and never starts provider calls.
- `GET /memory/relationships` returns visible experiences, premise revisions, rejected alternatives, documented edges, and Butterfly paths. The optional `as_of` cutoff uses the same authorized view as the intelligence feed.

OpenAPI generated by FastAPI is the executable contract. Frontend types mirror the Pydantic models in `frontend/src/types.ts`.

## Providers and demo access

Set `ECHO_LLM_PROVIDER=openai_compatible`, `ECHO_LLM_MODEL` to a model available on the configured endpoint, and `ECHO_LLM_BASE_URL` to the API prefix supporting `POST /chat/completions`. Set `ECHO_LLM_API_KEY_ENV` to the name of the credential environment variable, normally `OPENAI_API_KEY`, and export the credential through the process environment or inject it via Compose or a secret manager. The legacy `ECHO_PROVIDER_API_KEY_ENV` remains the fallback. Restart after configuration changes. `GET /health/provider` reports whether the process has observed a successful model response.

Hosted semantic retrieval uses `ECHO_EMBEDDING_PROVIDER=openai_compatible`, `ECHO_EMBEDDING_MODEL`, `ECHO_EMBEDDING_BASE_URL`, `ECHO_EMBEDDING_DIMENSIONS`, and optionally `ECHO_EMBEDDING_API_KEY_ENV`. The endpoint must support `POST /embeddings` with the configured model and dimension. The additive table stores problem and action representations by model and dimension. To backfill provider-approved documents, run `python -m app.backfill_embeddings DOC_ID ...` from `backend` with the database and provider configuration exported. When semantic retrieval is unavailable, Ask uses keyword overlap and a 256-dimensional hash vector.

Google-authenticated requests use a PostgreSQL-backed session cookie. The API binds organization, department, role and ownership from that session. Configuration and identity routes live under `/api/auth`. Organization and member endpoints live under `/api/organization`. The documents and intelligence endpoints expose authorized views. See [organization setup](ORGANIZATION.md).

An isolated legacy identity is available only with explicit `ECHO_DEMO_ENABLED=true` in development and no Google client ID. The optional demo bearer tokens apply only there. Google-authenticated users use document visibility instead of legacy `access_roles`.

The four-identity walkthrough uses `POST /auth/demo/{department}`. It requires PostgreSQL, a trusted loopback origin, explicit department demo mode, development, and no Google client ID. Its synthetic organization and session cookie are separate from Google accounts.

Compose binds the API and browser to loopback by default. If ports 8000 or 5173 are occupied, set `ECHO_API_PORT` and `ECHO_WEB_PORT` before running `docker compose up -d --build`. Compose updates the browser's baked-in API URL and the API's CORS origins together.

