# ECHO public deployment runbook

Deploy the Vite frontend to Vercel, the existing FastAPI container to Render,
and PostgreSQL with pgvector to Neon. The public URL serves sign-in. Google
identity and the ECHO membership allowlist protect organization data. Start
with a separate synthetic judges environment and the shipping deterministic
provider settings. Workspace, cited Ask, all five intelligence mechanisms,
and Replay work in that configuration. Hosted generation and semantic search
are a separate activation step.

## 1. Publish the approved code to GitHub

The local checkout has no Git remote. GitHub CLI authentication was verified,
but an ECHO/SNS repository was not identified in the authenticated account.
The owner should select an existing repository or create an **empty private**
repository. Keep it private even though the web URL will be public. From the
repository root, substitute the approved origin:

```powershell
gh auth status
git remote add origin https://github.com/OWNER/REPOSITORY.git
git ls-remote origin
git status --short --branch
git push -u origin main
git ls-remote origin refs/heads/main
git rev-parse HEAD
```

If using an existing repository with history, compare the histories before
pushing and merge through the normal review flow. Use the matching remote SHA
for both services. Approve the GitHub Apps for just this repository. On Vercel
Hobby, check the Git account and commit author are linked to the Hobby owner.
Hobby cannot import an organization-owned Git repository. Confirm eligibility
for personal, non-commercial use before choosing that plan. [Vercel limits](https://vercel.com/docs/limits) · [Git collaboration](https://vercel.com/docs/deployments/troubleshoot-project-collaboration) · [Fair use](https://vercel.com/docs/limits/fair-use-guidelines)

The local audit checked tracked filenames in the commit and reachable Git
history, plus common credential patterns. Hits were local test/example DSNs
or Compose variable references. The root `.env` is ignored. Code, synthetic
fixtures and packaged evaluation artifacts are intentional. The pattern scan
does not establish the provenance of files outside this checkout or of any
data later uploaded to the demo.

## 2. Create an isolated database and configure Google

1. In Neon, create a separate project or dedicated database for the judges.
   Use a database owner with permission to install `vector` and create and
   update ECHO's tables. Open the Neon SQL Editor for that database and run
   `CREATE EXTENSION IF NOT EXISTS vector;` followed by
   `SELECT extversion FROM pg_extension WHERE extname = 'vector';`.
   Take the **direct** TLS connection string from Connect and put it in the
   backend secret store as `ECHO_DATABASE_URL`. Use the provider's TLS options
   and add `connect_timeout=10` if absent. Keep the direct connection for
   schema initialization and maintenance. FastAPI startup applies the checked-in
   `backend/sql/001_init.sql` under a transaction lock. [Neon pgvector](https://neon.com/docs/extensions/pgvector)
2. Choose a stable frontend URL and, for separate origins, an API hostname
   under the same registrable domain. For example, use
   `https://echo.example.com` on Vercel and `https://api.echo.example.com` on
   Render. Follow each host's DNS verification and TLS instructions. If a
   shared domain is unavailable, use the same-origin route in step 5.
3. In Google Auth Platform, configure Branding and Audience. Use External for
   judges outside your Workspace and add test users where required by the
   selected audience. Create a **Web application** client. Add the exact
   public **frontend** URL as an Authorized JavaScript origin. The GIS button
   uses a credential callback and has no ECHO redirect URI. Put the web client
   ID in `ECHO_GOOGLE_CLIENT_ID`. ECHO verifies Google ID-token audience,
   identity and nonce. The OAuth client secret is unnecessary. [Google Identity Services setup](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid)
4. Initially allow one controlled Google account per department to own the
   bundled fixtures. Give judges department-member access after seeding. Reserve
   `organization_admin` for an operator who needs to review feedback. Only the
   controlling account should access that department's private demo records.
   Use [membership setup](ORGANIZATION.md) for allowlist changes and revocation.

## 3. Deploy FastAPI on Render

In Render, choose **New → Web Service** and connect the approved GitHub repo.
Set branch `main`, runtime **Docker**, root directory `backend`, Dockerfile
path `./Dockerfile` relative to that root, and health check path `/health`.
Choose the **Free** instance only if the demo accepts cold starts. Turn off
automatic deployments for the event so the verified SHA stays pinned. Render
terminates HTTPS and injects `PORT`. The Docker image defaults to `8000` for
the existing local Compose setup. Use one app instance for the initial demo.
[Render web services](https://render.com/docs/web-services) · [Docker deployments](https://render.com/docs/docker)

Set these variables in the Render dashboard. The table uses placeholders for
account-specific values.

| Variable | Value for the first deployment |
| --- | --- |
| `ECHO_ENV` | `production` |
| `ECHO_DATABASE_URL` | Direct Neon PostgreSQL TLS URL from step 2 |
| `ECHO_GOOGLE_CLIENT_ID` | Actual Google web client ID |
| `ECHO_MEMBERSHIP_ASSIGNMENTS` | JSON allowlist, initially the four fixture owners |
| `ECHO_CORS_ORIGINS` | Exact public frontend origin, no trailing slash or wildcard |
| `ECHO_SESSION_COOKIE_SECURE` | `true` |
| `ECHO_SESSION_COOKIE_CROSS_SITE` | `false` |
| `ECHO_SESSION_TTL_SECONDS` | `28800` unless a shorter session is desired |
| `ECHO_SEED_DEMO` | `false` |
| `ECHO_DEMO_ENABLED` | `false` |
| `ECHO_DEPARTMENT_DEMO_ENABLED` | `false` |
| `ECHO_LLM_PROVIDER` | `disabled` |
| `ECHO_EMBEDDING_PROVIDER` | `local` |
| `ECHO_ADAPTION_EXAMPLES_ENABLED` | `false` |
| `ECHO_SELECTIVE_EXTRACTION_ENABLED` | `false` |
| `ECHO_SHADOW_ENABLED` | `false` |

Leave `ECHO_DEMO_MEMBER_TOKEN`, `ECHO_DEMO_REVIEWER_TOKEN`,
`ECHO_ADAPTION_PROMOTION_FILE`, `ECHO_SHADOW_CHECKOUT` and all paid-provider
credentials unset. Membership JSON structure:

```json
{
  "ENGINEERING_GOOGLE_EMAIL": {"department":"engineering","role":"organization_admin"},
  "FINANCE_GOOGLE_EMAIL": {"department":"finance"},
  "SECURITY_GOOGLE_EMAIL": {"department":"security"},
  "PRODUCT_GOOGLE_EMAIL": {"department":"product"}
}
```

Deploy the selected commit from Render. Confirm startup completed before
proceeding. `/health` must report `storage: postgresql` and the intended
provider modes. `/health` reports configuration after schema startup. A
persistent read/write test later in this checklist checks the database at
request time.

## 4. Deploy the static frontend to Vercel

Import the same GitHub repo in Vercel, choose root directory `frontend`, and
production branch `main`. Keep the checked-in Vite, `npm ci`,
`npm run build:vercel`, and `dist` settings. Set **Production** `VITE_API_URL`
to the exact HTTPS API origin, such as `https://api.echo.example.com`. It is a
public build-time variable. Put no credentials or `.env` files in Vercel.
Add the chosen frontend domain to Vercel and verify HTTPS. Deploy the matching
Git commit. Hash links such as `/#ask` work with the SPA fallback. A new
deployment is needed after changing `VITE_API_URL`.

To reproduce the frontend build without deploying:

```powershell
Set-Location frontend
$env:VITE_API_URL='https://api.echo.example.com'
npm ci
npm run build:vercel
npm test
```

The existing client sends `credentials: include`. On the same HTTPS site,
host-only `Secure`, `HttpOnly`, `SameSite=Lax` cookies are sent to FastAPI.
Credentialed CORS allows the exact frontend origin. ECHO separately checks
the `Origin` of cookie-authenticated writes and Google sign-in. Vercel's COOP
header allows the Google popup. An unrelated `*.vercel.app` and
`*.onrender.com` pair is cross-site. `SameSite=None` cannot override blocked
third-party cookies. [Same-site versus same-origin](https://web.dev/articles/same-site-same-origin) · [Credentialed CORS](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS)

## 5. Same-origin option when a shared domain is unavailable

Once Render provides the final HTTPS origin, put an external rewrite **before**
the SPA fallback in `frontend/vercel.json`. Retain existing headers and use the
stable Vercel project URL as both `VITE_API_URL` and `ECHO_CORS_ORIGINS`. For
example, with API `https://echo-judges-api.onrender.com`:

```json
"rewrites": [
  {"source":"/api/:path*","destination":"https://echo-judges-api.onrender.com/api/:path*"},
  {"source":"/((?!assets/|echo.svg).*)","destination":"/index.html"}
]
```

The browser sees both the UI and API on the Vercel origin. Leave cookies
host-only with `SameSite=Lax`. Keep the Vercel origin in Google's JavaScript
origin list. The Render `/health` endpoint remains directly reachable for
health checks. Before selecting this route for the event, verify the rewrite
forwards `Origin`, `Set-Cookie` and `Cookie`, that the browser stores its
cookies on the public frontend host, and that `/api/*` returns JSON with
`Cache-Control: no-store` across two different sessions. Confirm writes and
logout through the proxy. The destination is deployment-specific and the
example was not deployed. The documented proxy timeout is 120 seconds. Check
cold starts and provider latency before using it for model-assisted Ask.
[Vercel rewrites](https://vercel.com/docs/routing/rewrites) · [Proxy limits](https://vercel.com/docs/limits) · [Cache behavior](https://vercel.com/changelog/vercels-cdn-now-respects-cache-control-headers-from-external-origins-by-default)

## 6. Seed the judges database

After deployment, sign in once with each of the four approved fixture-owner
accounts using the real frontend and Google. Use separate browser profiles
or sign out between accounts. The seed command uses those existing active
members, creates no users or sessions, and only ingests the 17 bundled
synthetic Nexus records. Run before adding judges, with no concurrent uploads.
It refuses a database containing documents outside the fixture set for those
owners. Repeating it with the same owners reuses existing documents.

From a trusted terminal at the repository root, inject the same private
`ECHO_DATABASE_URL` and exact `ECHO_MEMBERSHIP_ASSIGNMENTS` used on Render.
Use your shell's secret manager or an ignored `.env` for these two values.
Do not pass a database URL on the command line. Then run:

```powershell
$env:PYTHONPATH='backend'
$env:ECHO_ENV='production'
$env:ECHO_GOOGLE_CLIENT_ID='<actual-google-web-client-id>'
$env:ECHO_SEED_DEMO='false'
$env:ECHO_DEMO_ENABLED='false'
$env:ECHO_DEPARTMENT_DEMO_ENABLED='false'
$env:ECHO_LLM_PROVIDER='disabled'
$env:ECHO_EMBEDDING_PROVIDER='local'
.\.venv\Scripts\python.exe -m app.seed_hosted_nexus --confirm-synthetic-demo-db
```

Use a fresh shell if your regular environment points at organizational data.
If running from the built backend image in a trusted terminal with the same
environment, the command is `python -m app.seed_hosted_nexus
--confirm-synthetic-demo-db`. Keep demo documents and users separate from any
real organization data. Add the judges' approved emails and restart the API
to load the updated allowlist. Have one controlled presenter demonstrate the
owner-only Engineering feed. Give each judge their own approved account.

## 7. Optional hosted AI and index migration

The adapter uses OpenAI-style `/chat/completions` and `/embeddings`. `ollama`
mode accepts local hosts only. A hosted Ollama stack would need the same
local/private topology and an approved compute plan. No hosted provider call
was made for this preparation.

| Function | Example deployment settings |
| --- | --- |
| Hosted generation | `ECHO_LLM_PROVIDER=openai_compatible`, `ECHO_LLM_BASE_URL=https://api.openai.com/v1`, `ECHO_LLM_MODEL=gpt-4.1-mini`, `ECHO_LLM_API_KEY_ENV=OPENAI_API_KEY` |
| Alternative generation | `ECHO_LLM_PROVIDER=openai_compatible`, `ECHO_LLM_BASE_URL=https://api.groq.com/openai/v1`, `ECHO_LLM_MODEL=openai/gpt-oss-20b`, `ECHO_LLM_API_KEY_ENV=GROQ_API_KEY` |
| Hosted embeddings | `ECHO_EMBEDDING_PROVIDER=openai_compatible`, `ECHO_EMBEDDING_BASE_URL=https://api.openai.com/v1`, `ECHO_EMBEDDING_MODEL=text-embedding-3-small`, `ECHO_EMBEDDING_DIMENSIONS=1536`, `ECHO_EMBEDDING_API_KEY_ENV=OPENAI_API_KEY` |

Set only the corresponding secret key on the backend or trusted backfill
runner. Google Gemini also documents an OpenAI-compatible endpoint, but use
only account-enabled model IDs and validate actual chat and embedding output
before switching traffic. Use `ECHO_PROVIDER_TIMEOUT` and
`ECHO_PROVIDER_RETRIES` according to measured request latency and upstream
timeouts. For example, start staging with `12` seconds and `0` retries and
measure whole Ask latency, which can exceed a single call's timeout.
[OpenAI model](https://developers.openai.com/api/docs/models/gpt-4.1-mini) · [Groq compatibility](https://console.groq.com/docs/openai) · [Gemini compatibility](https://ai.google.dev/gemini-api/docs/openai)

The local hash fallback is 256-dimensional and needs no semantic backfill.
The existing Nomic lane is 768-dimensional, with separate prefixes for search
documents and queries. The hosted OpenAI option emits 1536 dimensions by
default. The current ECHO adapter validates dimensions and sends only `model`
and `input` to `/embeddings`. Changing `ECHO_EMBEDDING_DIMENSIONS` alone will
reject a provider's mismatched output. The `semantic_embeddings` table keeps
model identities separate by endpoint, model, dimensions and Nomic prefix
version, and queries filter by representation. Identical dimensions alone do
not make two models compatible.

For an existing semantic database, snapshot first. Keep the serving model
active while a separate staging instance or runner with the new configuration
backfills a small explicit list of provider-approved synthetic document IDs.
Use `python -m app.backfill_embeddings DOC_ID1 DOC_ID2` with `PYTHONPATH=backend`
from the repository root. Run batches serially and check the exit code and
inventory. The bundled fixture loader leaves provider consent off. Use the
authorized upload workflow to opt in with a separate synthetic probe document
for hosted smoke tests. Never change consent by SQL. Confirm index coverage:

```sql
SELECT model, dimensions, representation, count(*) AS vectors
FROM semantic_embeddings GROUP BY 1, 2, 3 ORDER BY 1, 2, 3;
```

Compare cited Ask, abstention, temporal cutoffs, source permissions and
retrieval quality in staging before switching environment settings. Keep the
previous index and its config for rollback. Revert to `disabled` and `local`
if the provider is unavailable or approval ends. Changes to the hosted
provider should leave deterministic Guard verdicts and recorded evaluation
artifacts intact.

## 8. Release checks on the real URLs

Before sending the link, warm the API once and verify the deployed commit IDs.
From a shell, set the actual origins and probe the public routes:

```powershell
$echoWeb='https://echo.example.com'
$echoApi='https://api.echo.example.com'
curl.exe -fsS "$echoApi/health"
curl.exe -i -H "Origin: $echoWeb" "$echoApi/api/auth/config"
curl.exe -i -H "Origin: $echoWeb" "$echoApi/api/documents"
curl.exe -i -X POST -H "Origin: $echoWeb" "$echoApi/api/auth/demo/engineering"
curl.exe -i -X OPTIONS -H "Origin: $echoWeb" -H "Access-Control-Request-Method: POST" "$echoApi/api/ask"
curl.exe -i -X OPTIONS -H "Origin: https://unapproved.example" -H "Access-Control-Request-Method: POST" "$echoApi/api/ask"
```

Expect `postgresql` storage, a real Google client ID, `demo_enabled: false`,
anonymous Memory `401`, demo switch `404`, allowed CORS with credentials, and
no allowed-origin header for the unapproved site. For same-origin mode,
repeat the API calls through `$echoWeb` and validate cookies in the browser.
With two real Google users, confirm sign-in, page reload, sign-out, a rejected
unassigned Google account and private document access restricted to its owner.

| View | Hosted acceptance check |
| --- | --- |
| Overview | Live counts reflect the signed-in user's visible sources. Benchmark cards retain their evaluation labels. |
| Workspace | Run the Nexus partner-orders proposal and inspect verdict, citations and premise review. The cafeteria control stays `SILENT`. |
| Memory | Search and preview permitted sources across views. Upload a small synthetic `PRIVATE` source, re-read after restart, and confirm a second identity cannot open it. |
| Ask ECHO | Ask about partner order retries for a cited answer, then an unrelated question for abstention. Verify an older as-of cutoff excludes sources that were not yet known. |
| Intelligence | Across the controlled department accounts verify Antibody, Rewind, Butterfly, Bridge and Blindspot. Inspect the source evidence for routed alerts. |
| Replay | Run the existing deterministic replay and compare with its recorded fixture result. |
| Adaptive Intelligence | Inspect the frozen comparison, Adaption status and disabled shadow panel. Verify those views remain clearly labeled as research and recorded results. |

Stop before public sharing if authorization, database persistence, or any
workflow fails. Keep the prior Vercel deployment and Render image ready for
rollback. Preserve the database and take a snapshot before changing schema or
embedding providers. After the event, remove judge memberships and revoke any
temporary provider key.

## Local verification and Ollama finding

The Vercel production build with a placeholder HTTPS API and all 14 frontend
tests passed. The backend image built and bound `PORT=10000`. Against local
PostgreSQL/pgvector, 44 backend tests passed and two live model checks were
opt-in. The live shadow test passed separately on a new synthetic source.
Local container probes confirmed credentialed CORS only for the configured
origin, `no-store` on API responses, anonymous Memory `401`, and the production
demo switch `404` even with development demo flags set. The new seed test used
HTTPS test clients and controlled Google claims.
It loaded 17 records twice without creating duplicates, verified Secure cookies,
demo identity switching denial, all five mechanisms, and the Silent control.
The running local browser demo was checked across all seven views. Replay
reported 93.3% F1 and Adaptive Intelligence showed the recorded 96.6%
independent evidence precision.

The unchanged live Ollama acceptance test passed in a separate instrumented
run. Guard selected a valid historical document and Ask cited both Finance
and Security. Previous full-suite runs reached different failure points.
One omitted the required Security citation. Another completed both generation
calls and pgvector retrieval, but fell back to deterministic Guard without a
model advisory. The Guard code accepts an advisory only when the structured
result selects an exact supplied document ID. Ask keeps only authorized,
source-supported claims. These observations locate the failures downstream of
successful transport and retrieval on those paths. They do not identify the
specific rejected payload from the failed runs. The local diagnostic emitted
only outcome labels for Guard and proposed claim counts for Ask. No assertions,
prompts or evidence checks were changed. Keep model-assisted behavior an
optional hosted activation until the selected provider passes the same
acceptance cases in staging.

## Costs and owner actions

- **GitHub and Vercel owner:** choose the private repo and Vercel organization,
  authorize the GitHub connections, confirm the event's plan eligibility, and
  approve the eventual public deployment. Hobby is free within its limits.
  A domain purchase or a paid Vercel plan needs explicit approval.
- **Render and Neon operator:** create the isolated database and web service,
  enter the DB URL in Render, verify TLS, and choose the region. Render Free
  offers 750 instance-hours per workspace per month and sleeps after 15 idle
  minutes. Its listed always-on option starts at $7/month. Neon Free lists
  100 CU-hours/month, 1 GB of storage and 5 GB of public transfer per project,
  with scale-to-zero after five idle minutes. Check account allowances and
  overage settings before launch. [Render plans and limits](https://render.com/docs/free) · [Render hosting price](https://render.com/hosting/docker) · [Neon plan limits](https://neon.com/docs/introduction/plans)
- **Google and DNS owner:** configure the real OAuth web client, authorized
  origin and judge accounts. Provide four controlled Google logins for seed
  ownership. If using sibling hostnames, add the two DNS records. Confirm the
  HTTPS sign-in and membership boundaries before releasing the URL.
- **Optional AI account owner:** approve the provider and its handling of
  synthetic source data, then create a restricted key in a dedicated project
  and set actual rate/spend controls. Published OpenAI rates for GPT-4.1 mini
  are $0.40 input and $1.60 output per million tokens, with `text-embedding-3-small`
  at $0.02 per million input tokens. Groq publishes free limits for
  `openai/gpt-oss-20b` of 30 RPM, 1,000 requests/day, 8,000 TPM and 200,000
  tokens/day. Account limits and model availability must be confirmed before
  enabling. Budget alerts alone do not cap spend. The first deployment needs
  no paid model calls. [OpenAI generation pricing](https://developers.openai.com/api/docs/models/gpt-4.1-mini) · [Embedding pricing](https://developers.openai.com/api/docs/models/text-embedding-3-small) · [Spend controls](https://developers.openai.com/api/docs/guides/spend-limits) · [Groq rate limits](https://console.groq.com/docs/rate-limits)

Vercel, Render, Neon, Google OAuth and paid model accounts were not created
or changed during this preparation. AutoScientist training remains pending.
