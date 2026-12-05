# ECHO judge brief

An engineering team can remember its own incident, yet miss the funding change, policy revision or experiment another team recorded. ECHO links those sources to the proposal under review. Each alert gives the reviewer the historical record, the current trigger, and the next check. Guard’s verdict comes from scoped rules. Optional AI helps extract and find source material.

## Implemented application

The local Workspace supports scoped source ingestion, the five intelligence mechanisms,
deterministic Guard verdicts, cited Ask and Memory views, reviewed alert feedback, and
synthetic Replay. The demo uses four fictional department identities. Optional extraction
providers run only under the configured sharing rules. ECHO-1K fine-tuning is a separate
research workflow.

## Three-minute walkthrough

1. Open [the local demo](http://localhost:15181) and choose Engineering. Expand the brief and open Rewind. The USD 4,000 migration now fits Finance’s USD 5,000 cap after Security’s policy update. The alert explicitly leaves approval, capacity, and implementation checks open.
2. Switch to Finance and Security & Compliance to inspect their recorded approvals in Memory. Switch to Product & Operations and load the shared proposal.
3. Check organizational memory. Antibody cites duplicate payment capture, Bridge cites Engineering’s successful idempotency trial and its storage prerequisite, and Blindspot cites the international residency requirement. Expand Butterfly to see the capacity change reach regional rollout and partner support readiness. Highlight the documented path in Memory.
4. Run Replay and open the one mismatch. A safe-looking scaling proposal lacks exact-scope capacity evidence, so Guard asks a question.

## Measured results

The bundled benchmark executes 13 synthetic scenarios with generation disabled. The latest benchmark classified 7 true positives, 5 true negatives, 1 false positive, and 0 false negatives. Precision was 87.5%, recall 100%, F1 93.3%, and Guard verdict accuracy 90% (9 of 10 verdicts). A local CLI run measured 0.318 ms median in-process scenario latency. This excludes API transport, database I/O, model inference, and UI rendering.

| Mechanism | Matched positives | False positives | False negatives |
| --- | ---: | ---: | ---: |
| Antibody | 2 | 0 | 0 |
| Rewind | 1 | 0 | 0 |
| Butterfly | 3 | 0 | 0 |
| Bridge | 2 | 0 | 0 |
| Blindspot | 2 | 0 | 0 |

Each mechanism had 100% precision, recall and F1 on those specific cases. The benchmark checks a multi-level Butterfly path and the incompatible Bridge prerequisite. The fixture set is small, authored for this prototype, and shares concepts with the walkthrough. It is unsuitable for inferring production performance. No incident outcome timestamps support warning lead time, and no comparative retrieval baseline has been measured.

The submission run passed 32 backend tests with disposable PostgreSQL/pgvector and live local Ollama, plus 8 frontend tests. Vite and both Docker images built successfully. The browser walkthrough verified all four synthetic identities, source evidence, and the highlighted three-edge Butterfly path. The local Replay container returned the same benchmark counts over HTTP. These checks do not verify Cloud Run IAM or real Google sign-in.

The previously verified demo rebuilt both images, served the web shell and
bundle, and demonstrated all five alerts across the four demo identities and
a silent negative control. The private Replay entry point reproduced the
13-scenario scores in the API image.

## Hosted submission

The [public ECHO deployment runbook](FRONTEND_DEPLOYMENT.md) uses Vercel
for all seven views, a separate FastAPI host, and an isolated synthetic
database. Hosting and Google sign-in still need verification on the real URLs.

The private, synthetic-only
[Cloud Run Replay service](../deploy/README.md). It requires an approved Google Cloud
project, billing, region and deployer/build permissions. Deploy, verify the authenticated
benchmark and the unauthenticated denial, and grant approved reviewers invoker access.
The full Workspace runs locally against PostgreSQL. Hosting that Workspace also requires
the database, secrets, images, allowed origins and Google Sign-In configuration.
See the [final submission checklist](SUBMISSION_CHECKLIST.md) for the exact
remaining cloud access, build and reviewer-verification steps.

## Experimental research

[ECHO-1K](ECHO_1K.md#independent-results) evaluates evidence extraction in
isolation. On the authorized 60-case frozen test, the no-example relationship
extractor measured **96.6% precision, 66.7% recall and 0.789 evidence F1**
(56 TP, 2 FP and 28 FN), versus 0.956 F1 on development. Grounded premise F1
was 0.875. It recovered 8 of 12 dependencies and 6 of 9 event dates, correctly
abstained on all 15 negative controls and found an exact hit on 27 of 45
positive cases. Antibody and Blindspot were the largest recall gaps. Median
local latency was 1.42 s and p95 was 2.57 s.

Replay’s Adaptive Intelligence panel displays the recorded independent
aggregate. The result is experimental and the extractor remains unpromoted.
The 13-scenario deterministic Replay and hosted submission are separate
from the extraction study. Trained-checkpoint evaluation remains pending.

The optional [shadow pilot](SHADOW.md) compares stored shipping extractions
with the pinned candidate on consented sources. Observations, reviewed
learning corrections and timing statistics are separate from shipping
decisions and the frozen benchmark. The default demo keeps it disabled.
