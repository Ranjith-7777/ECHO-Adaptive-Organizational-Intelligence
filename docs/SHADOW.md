# Shadow extraction pilot

Shadow mode is off by default. A reviewer requests a comparison after normal
ingestion. The API compares the stored shipping extraction, documented
requirements and scoped premises with the frozen candidate’s output for the
same source. Review and export do not write to verified memory, Guard, Ask,
routing or production alerts.

## Enable locally

Use an approved PostgreSQL database and an organization login. Ollama must
serve the pinned model on loopback in the API host namespace. Run from the
frozen checkout with the project virtual environment:

```powershell
$env:ECHO_SHADOW_ENABLED='true'
$env:ECHO_SHADOW_CHECKOUT=(Get-Location).Path
$env:PYTHONPATH='backend'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

This is a host-local pilot. Regular Compose and Cloud Run Replay do not need
the worker. The API creates the additive shadow tables during existing schema
initialization. To disable it, set `ECHO_SHADOW_ENABLED=false` and restart the
API. Stored records remain in PostgreSQL and are inaccessible through shadow
endpoints while disabled.

1. Ingest an authorized source with provider consent. In Replay → Adaptive
   Intelligence → Shadow-mode observations, a reviewer chooses an eligible
   source and requests the comparison. The 12,000-character cap requires the
   whole source to fit in the frozen worker’s input. Benchmark-formatted
   sources are excluded.
2. Inspect shipping-only and shadow-only quotes, category and premise
   disagreement, relationships, the source cutoff and shadow latency.
   Differences are observations between extractors. They do not establish
   which output is correct. Historical shipping latency is unavailable from
   stored extraction snapshots.
3. Submit an evidence-backed correction from a completed, organization-visible
   observation. A different reviewer can approve or reject it. Approved rows
   can enter **Download reviewed candidates** and the existing local
   `lifecycle.py prepare --reviewed` workflow. Approval grants no permission
   to upload, train or promote.

The worker checks the frozen configuration and model digest. The API requires
the same document visibility, temporal view and provider consent on execution
and rechecks them on storage, review and export. Results with unsupported
quotes, premises or relationship arguments fail closed. Timeouts and worker
failures store a sanitized failure rather than generated output. A separate
database lock limits concurrent shadow runs, and a successfully observed
source version is reused. Establish retention for evidence-bearing pilot
records before any production rollout.

The dashboard distinguishes shipping configuration, frozen independent
evaluation, shadow observations, Adaption dataset contributions and pending
AutoScientist training.
