# Cloud deployment

## Private Replay service for submission

Replay executes the ECHO engine against isolated, versioned synthetic scenarios and returns case-level results and metrics. It has no database, browser CORS dependency, Google OAuth requirement, or access to user documents. It uses deterministic reasoning and local retrieval. Cloud Run IAM authenticates invocations. Keep the invoker check enabled. This route is separate from the full Workspace.

From this repository in PowerShell, package the verified commit and upload the ZIP to your own Google Cloud Shell through its **Upload** menu:

```powershell
git archive --format=zip --output echo-cloud-replay.zip HEAD backend
```

Use an approved account, project, billing policy, and region. Cloud Run, Cloud Build and Artifact Registry may incur charges. In [Google Cloud Shell](https://shell.cloud.google.com/), run:

```bash
gcloud auth list
PROJECT=YOUR_APPROVED_PROJECT_ID
REGION=YOUR_APPROVED_REGION
gcloud config set project "$PROJECT"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com
mkdir -p echo-cloud-source
unzip -n echo-cloud-replay.zip -d echo-cloud-source
gcloud run deploy echo-replay --source echo-cloud-source/backend --region "$REGION" \
  --no-allow-unauthenticated --min-instances 0 --max-instances 1 --port 8080 \
  --set-env-vars ECHO_CLOUD_REPLAY=synthetic-only \
  --command uvicorn --args app.cloud_replay:app,--host,0.0.0.0,--port,8080
URL=$(gcloud run services describe echo-replay --region "$REGION" --format='value(status.url)')
curl --fail-with-body -sS -H "Authorization: Bearer $(gcloud auth print-identity-token)" "$URL/" \
  | jq '{total, precision, recall, f1, verdict_accuracy, per_mechanism}'
curl -sS -o /dev/null -w '%{http_code}\n' "$URL/"
```

The authenticated request should return scenario metrics. The unauthenticated request should be denied. Give only approved reviewers `roles/run.invoker` if account policy permits. Source deployment prerequisites and required build roles are in the [Cloud Run source deployment guide](https://docs.cloud.google.com/run/docs/deploying-source-code).

For submission, record the deployed revision, service URL, authenticated response
(13 scenarios, F1 0.9333, verdict accuracy 0.90) and anonymous HTTP status (401 or
403). Replay can be submitted independently of Workspace hosting or training.

## Full Workspace

The manifests are templates only; nothing is provisioned or billed automatically.

1. Supply a PostgreSQL 16 database with the `vector` extension and run `backend/sql/001_init.sql`.
2. Build the API and web containers with immutable tags.
3. Put the database URL in the platform secret manager; do not commit it.
4. Replace `REGION`, `PROJECT`, `TAG`, `WEB_HOST`, and `GOOGLE_WEB_CLIENT_ID` in the Cloud Run templates. Supply the membership JSON in the `echo-membership-assignments` secret. See [organization setup](../docs/ORGANIZATION.md).
5. Build the web image with `VITE_API_URL` set to the deployed API URL.
6. Deploy only after confirming the account, project, region, budget, and public-access policy.

The local Docker Compose setup is the no-cloud verification path.

