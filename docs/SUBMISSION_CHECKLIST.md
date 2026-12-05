# Final submission checklist

## Local submission

- [x] Nexus demo exercises all five mechanisms and a silent negative control.
- [x] Deterministic Replay reproduces 13 scenarios, 93.3% warning F1 and 90% Guard verdict accuracy.
- [x] Replay presents the frozen 60-case extraction evaluation separately.
- [x] Shadow is opt-in, locally verified and separate from production decisions.
- [x] Adaption dataset contributions are distinct from the frozen evaluation and shadow observations.

## Cloud blockers

The shortest hosted submission is private, synthetic-only Replay. It still
needs an approved project ID, billing and budget authorization, an approved
region and a deployer identity. The local host has no available `gcloud`
command. Use the approved account’s Cloud Shell after those inputs are
confirmed. No cloud resources were provisioned.

- [ ] Enable Cloud Run, Cloud Build and Artifact Registry. Confirm the deployer
  has Cloud Run Source Developer, Service Usage Consumer and service-account
  impersonation access. Confirm the chosen build service account can build
  and push the image. [Cloud Run prerequisites](https://docs.cloud.google.com/run/docs/deploying-source-code)
- [ ] Deploy via the [private Replay runbook](../deploy/README.md), confirm
  authenticated results match the local benchmark, and verify anonymous denial.
- [ ] Grant approved reviewers Cloud Run Invoker. Record service URL, revision,
  authenticated metrics and anonymous status.

Full Workspace hosting also requires PostgreSQL/pgvector connectivity and
secrets, immutable API and web images, the Google web OAuth client and exact
origins, membership settings and a real sign-in acceptance run. These are
separate from private Replay hosting.

## Research blockers

- [ ] AutoScientist requires authorization to upload the pinned synthetic
  dataset, an exact provider quote and separate spend approval. Checkpoint
  comparison and any promotion remain separate decisions.
