# ECHO frontend and integrated walkthrough

All names, incidents, capacity reports, policy records, and Replay labels in this walkthrough are synthetic fixtures. The measured results below are local prototype results, not production-effectiveness claims.

## Start an isolated local stack

Use a unique Compose project name so PostgreSQL gets a fresh named volume and existing ECHO data is preserved. Keep the local password in `.env`, which is gitignored; do not commit it.

```powershell
Copy-Item .env.example .env
# Edit .env and replace ECHO_POSTGRES_PASSWORD with a local value.
$env:COMPOSE_PROJECT_NAME = "echo_acceptance"
docker compose up --build -d
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/health
```

The checked-in example sets `ECHO_SEED_DEMO=false`. Open `http://127.0.0.1:5173`. The API is at `http://127.0.0.1:8000/docs`. A different Compose project name creates a different volume; do not run `docker compose down -v` against a project whose data must be retained.

For the developer-process variant used during the 2026-12-05 acceptance run, start a uniquely named `pgvector/pgvector:pg16` container, set `ECHO_DATABASE_URL` and `ECHO_SEED_DEMO=false`, run Uvicorn from `backend`, and run `VITE_API_URL=http://127.0.0.1:8000 npm run dev -- --host 127.0.0.1 --port 5173` from `frontend`.

## Synthetic Orion to Atlas browser flow

1. In **Workspace**, leave the synthetic Atlas draft at 6 replicas and 25 connections per replica. Select **Check organizational memory** before uploading anything. Confirm `VERIFY`, `6 x 25 = 150`, `Pending evidence`, and no Evidence card.
2. In **Memory**, ingest this synthetic record with title `Fictional Orion postmortem`, project `Orion`, team `platform`, document date `2026-03-12`, service `checkout-api`, and environment `production`:

   > Database ceiling was 100 connections. Each replica opened 25 connections. At 6 replicas we exceeded the database connection ceiling, causing checkout failures.

3. Return to **Workspace** and check again. Confirm `VERIFY`; the current Atlas ceiling is still pending. Expand Evidence and confirm the exact quote `At 6 replicas we exceeded the database connection ceiling, causing checkout failures.`
4. Submit `100` connections with effective date `2026-04-02`, source ID `atlas-capacity-100`, title `Atlas capacity report`, location `Capacity section`, and excerpt `Atlas database ceiling is 100 connections.` Confirm `BLOCK` and limit `100 connections`.
5. The same evidence thread remains open for a correction. Submit `500` with effective date `2026-04-03`, source ID `atlas-capacity-500`, title `Atlas corrected capacity report`, location `Capacity correction`, and excerpt `Atlas database ceiling is 500 connections.` Confirm `PREMISE_CHANGED` and limit `500 connections`.
6. Select **Check organizational memory** again. Confirm a fresh `CLEAR` verdict with limit `500 connections`.

The effective dates are intentionally backdated synthetic fixture dates. `known_at` is still the actual submission time, preserving the bitemporal audit.

## As-of and restart checks through the API

The following PowerShell retrieves the Atlas revisions, evaluates at the first revision's `known_at`, and asserts that the earlier view remains blocked:

```powershell
$history = Invoke-RestMethod 'http://127.0.0.1:8000/api/premises/history?key=db.max_connections'
$atlas = @($history | Where-Object { $_.scope.project -eq 'Atlas' } | Sort-Object known_at)
$body = @{
  project = 'Atlas'
  service = 'checkout-api'
  environment = 'production'
  text = 'For the Atlas holiday launch, scale to 6 replicas with 25 connections per replica.'
  as_of = $atlas[0].known_at
} | ConvertTo-Json
$earlier = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/api/guard/evaluate' -ContentType 'application/json' -Body $body
if ($earlier.verdict -ne 'BLOCK' -or $earlier.checks[0].threshold -ne '100 connections') { throw 'Historical cutoff failed' }
$earlier
```

Save evaluation IDs returned by `POST /api/guard/evaluate` and `POST /api/guard/evaluations/{id}/answer`. After `docker compose restart api`, verify each with `GET /api/guard/evaluations/{id}`. Re-run the current Guard check and Ask query; their Orion citation proves the uploaded document and extracted experience were reloaded from PostgreSQL.

## Ask, Rewind, Butterfly, and Replay smoke tests

For cited Ask, ask `Why did checkout scaling fail in Orion?`, expand its Orion evidence, then select `Which premise made this experience applicable?` and press **Ask**. The follow-up should cite Orion and list `db.max_connections`, `service.replica_count`, and `service.connections_per_replica`.

With demo seeding disabled, create the synthetic prior record rather than relying on hidden fixtures:

1. In **Memory**, ingest `Synthetic rejected alternative`, project `Nexus`, team `platform`, date `2026-09-01`, with `Managed services are prohibited. The managed database option was rejected by architecture review.`
2. Ingest `Synthetic cloud policy correction`, same project and team, date `2026-11-01`, with `Managed services are now allowed. The policy change is effective immediately.`
3. Confirm the second upload returns two activations: `REWIND` for the rejected managed-database alternative and `BUTTERFLY` for its persisted dependency edge.

In **Replay**, select **Run replay**. The 2026-12-05 local acceptance run produced this synthetic confusion matrix:

| Result | Count |
| --- | ---: |
| True positives | 2 |
| False positives | 1 |
| True negatives | 1 |
| False negatives | 0 |
| Precision | 66.7% |
| Recall | 100% |
| False-alarm rate | 50% |

Case results were: `connections_over` → `VERIFY` (correct warning), `connections_safe` → `VERIFY` (false positive), `rate_over` → `BLOCK` (correct warning), and `budget_safe` → `CLEAR` (correct non-warning).

## Verification commands

```powershell
$env:ECHO_TEST_DATABASE_URL = 'postgresql://USER:PASSWORD@127.0.0.1:55432/DISPOSABLE_DB'
.\.venv\Scripts\python.exe -m pytest backend\tests -q
Push-Location frontend
npm test -- --run
npm run build
Pop-Location

$env:ECHO_POSTGRES_DB = 'echo'
$env:ECHO_POSTGRES_USER = 'echo'
$env:ECHO_POSTGRES_PASSWORD = 'local-only-value'
$env:ECHO_SEED_DEMO = 'false'
docker compose config --quiet
docker build -t echo-api-local ./backend
docker build --build-arg VITE_API_URL=http://127.0.0.1:8000 -t echo-web-local ./frontend
```

## Remaining gaps

- Replay fixtures are only four synthetic cases and currently include one false positive; expand and version the corpus before drawing quality conclusions.
- The prototype has no evaluation-list or document-detail endpoint. Persisted evaluations can be fetched when their IDs are retained; upload persistence is revalidated indirectly through cited Guard/Ask responses.
- The local extractor and embedder were used with the LLM disabled. Hosted-provider behavior, authentication/authorization, multi-user isolation, and production load have not been validated.
- Cloud Run files are templates with `REGION`, `PROJECT`, `TAG`, `WEB_HOST`, and the web API build argument still requiring deployment-specific substitution. No cloud resources were provisioned.
