# ECHO

ECHO — Adaptive Organizational Intelligence checks proposals against sources and decisions an organization has already recorded. It preserves when evidence became known, who may see it, and the conditions under which it applies.

Decision context is often scattered across incident reports, funding decisions, and policy updates. Teams can repeat failures or overlook new options when the records are available but disconnected. ECHO turns exact source excerpts into scoped premises and documented relationships, then brings relevant history into the decision workflow. Nexus Technologies is a fictional organization with four departments.

| Mechanism | Review question |
| --- | --- |
| Antibody | Has a similar action previously caused a failure? |
| Rewind | Have the documented blockers on a rejected alternative cleared? |
| Butterfly | Which decisions depend on this changed premise? |
| Bridge | Is there a successful approach another team used under comparable conditions? |
| Blindspot | Does the proposal address applicable requirements recorded in policy? |

## EGER reasoning pipeline

1. **Ingest evidence.** Store original text, document dates, upload times, project scope, attribution, and visibility.
2. **Ground extraction.** Extract typed premises, experience mechanisms, and requirements. Validate source excerpts against stored text. Optional generation helps extract records and propose advisory questions.
3. **Evaluate the current scope.** Apply organization membership, source permissions, and the as-of cutoff before retrieval. Check scoped premises and traverse bounded documented dependencies.
4. **Return a reviewable brief.** Present exact citations, the triggering input, conditions, and the next verification step. Guard issues its own deterministic verdict. Replay measures outcomes against separately supplied labels.

```mermaid
flowchart LR
    W["Workspace · React / TypeScript"] --> A["API · FastAPI"]
    A --> S["Authorized and time-scoped memory"]
    S <--> P["PostgreSQL + pgvector"]
    S --> E["Premises, experiences and dependencies"]
    E --> G["Guard rules + proactive intelligence"]
    A -. approved extraction / retrieval .-> O["Optional Ollama or compatible provider"]
    G --> W
    R["Synthetic Replay fixtures"] --> G
```

The stack uses Python, FastAPI, Pydantic, psycopg, React, TypeScript, Vite, Nginx, PostgreSQL/pgvector and Docker Compose. The cloud submission route packages the same Replay engine as a private Cloud Run service.

## Reproduce the four-department demo

From a Windows PowerShell prompt in the repository, with Docker Desktop running:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\scripts\start-demo.ps1
```

Open [the synthetic Workspace](http://localhost:15181). The [demo API](http://localhost:18081/docs) and demo database use separate loopback ports. The script creates a dedicated Compose project and ingests 17 fictional records through the normal API. It verifies all five alert types and a negative control. The four account buttons are local department identities with real database-backed sessions and authorization boundaries. Google Sign-In is configured separately.

```powershell
# For a staged walkthrough, start the containers without importing the dataset.
.\scripts\start-demo.ps1 -SkipIngestion
.\.venv\Scripts\python.exe scripts\nexus_demo.py --stage base
.\.venv\Scripts\python.exe scripts\nexus_demo.py --stage updates
# Import the shared proposal and verify. Identical imports reuse the records.
.\.venv\Scripts\python.exe scripts\nexus_demo.py --stage all
```

1. Sign in as **Engineering** and open **Organizational intelligence brief**. Open **Rewind** to see how Finance’s revised funding and Security’s revised policy affected the prior migration decision.
2. Sign out and choose **Finance** or **Security & Compliance** to inspect their contributions in **Memory**. The own-department and organization views preserve source visibility.
3. Choose **Product & Operations**, select **Load shared demo proposal**, and check organizational memory. Compare the separate Guard verdict with Antibody, Bridge, and Blindspot. Open the Butterfly path in the brief and highlight it in **Memory → Explore knowledge relationships**.
4. Run **Replay** to inspect the measured outputs and the safe lookalike that still asks for verification.

See the [demo guide](docs/INTELLIGENCE_DEMO.md), [judge brief](docs/SUBMISSION.md), and [cloud runbook](deploy/README.md).

For the independent synthetic extraction dataset and approval-gated Adaptive Data workflow, see the [Adaption Labs integration](docs/ADAPTION.md).

## First vertical slice

1. Orion records a database connection-exhaustion failure and the evidence that supported it.
2. Atlas proposes increasing replicas.
3. ECHO retrieves Orion, notices the current connection ceiling is not established for Atlas, and returns `VERIFY`.
4. A user supplies the current ceiling with evidence.
5. ECHO appends a bitemporal premise revision and deterministically returns `BLOCK`, `CLEAR`, or `PREMISE_CHANGED` while preserving the previous as-of view.

The verdict is never generated by an LLM. LLMs and embeddings are configurable assistants for extraction and retrieval; both have deterministic local fallbacks.

## Run locally

```powershell
Copy-Item .env.example .env
docker compose up --build
```

Open `http://localhost:5173`. The API is at `http://localhost:8000/docs`. Configure Google Sign-In or explicitly set `ECHO_DEMO_ENABLED=true` for the isolated local demo. See [organization setup](docs/ORGANIZATION.md).

Compose stores uploads, premise revisions, evaluations, and intelligence in its PostgreSQL volume. When running the API by itself, set `ECHO_DATABASE_URL` to use PostgreSQL, or omit it to use the in-memory demo. The startup schema setup requires a database role that can create the application tables and access pgvector.
Compose exposes the database on loopback port 55432 by default. Set `ECHO_DB_PORT` to choose a different host port.

To exercise the restart and historical-cutoff test, point `ECHO_TEST_DATABASE_URL` at a disposable PostgreSQL database with pgvector available, then run the backend suite.

For separate developer workflows, see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).
For local Ollama or hosted generation and semantic retrieval, see [AI provider setup](docs/AI_PROVIDERS.md).
For the unified five-mechanism walkthrough and evidence formats, see the [Nexus intelligence demo](docs/INTELLIGENCE_DEMO.md).

### Environment

| Settings | Purpose |
| --- | --- |
| `ECHO_ENV`, `ECHO_DEPARTMENT_DEMO_ENABLED`, `ECHO_DEMO_ENABLED` | Production or explicitly enabled development identities. The department demo requires development mode and a loopback origin. |
| `ECHO_POSTGRES_DB`, `ECHO_POSTGRES_USER`, `ECHO_POSTGRES_PASSWORD`, `ECHO_DATABASE_URL` | Compose or external database configuration. Keep real credentials in environment or secret storage. |
| `ECHO_API_PORT`, `ECHO_WEB_PORT`, `ECHO_DB_PORT`, `ECHO_CORS_ORIGINS` | Runtime ports and explicit allowed browser origins. |
| `ECHO_GOOGLE_CLIENT_ID`, `ECHO_MEMBERSHIP_ASSIGNMENTS` | Google Identity Services and the application membership allowlist. |
| `ECHO_LLM_PROVIDER`, `ECHO_LLM_MODEL`, `ECHO_LLM_BASE_URL` | Optional structured generation. |
| `ECHO_EMBEDDING_PROVIDER`, `ECHO_EMBEDDING_MODEL`, `ECHO_EMBEDDING_BASE_URL`, `ECHO_EMBEDDING_DIMENSIONS` | Optional semantic retrieval and index configuration. |
| `ECHO_CLOUD_REPLAY=synthetic-only` | Explicitly enables the separate Cloud Run Replay entrypoint. |

See [.env.example](.env.example) for defaults. The live acceptance configuration uses Ollama with `qwen3:4b-instruct-2507-q4_K_M` and `nomic-embed-text:v1.5` (768 dimensions). The bundled synthetic demo and cloud Replay use disabled generation and local deterministic retrieval. The models, database image, npm packages, and Python packages are third-party dependencies. See [provider configuration](docs/AI_PROVIDERS.md) and the repository dependency manifests.

## Test

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -q
cd frontend
npm test
npm run build
```

Run the isolated benchmark directly:

```powershell
$env:PYTHONPATH='backend'
.\.venv\Scripts\python.exe -m app.replay
```

Set `ECHO_TEST_DATABASE_URL` to a disposable pgvector database. Optionally set `ECHO_LIVE_OLLAMA_URL=http://127.0.0.1:11434/v1` to enable the live acceptance case. See [measured results and limits](docs/SUBMISSION.md).

## Security and limitations

Source sharing with a model is opt-in. Queries and alerts apply the evidence access rules and temporal cutoff. Shared sources, private records, and proposal alerts have different visibility scopes. The public internet should only reach an appropriately authenticated deployment. The development identities are synthetic and disabled in production. Google Sign-In grants identity claims; Drive and Docs import are currently absent.

Rewind handles the supported budget and managed-services blockers. Graph edges require documented dependencies, with bounded traversal. Blindspot’s scope matching and the offline experience extractor have limited vocabulary. Replay is a small synthetic benchmark without a conventional-retrieval baseline, real incident outcome times for lead time, or representative production data.

