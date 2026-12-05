# ECHO judge brief

An engineering team can remember its own incident, yet miss the funding change, policy revision or experiment another team recorded. ECHO links those sources to the proposal under review. Each alert gives the reviewer the historical record, the current trigger, and the next check. Guard’s verdict comes from scoped rules. Optional AI helps extract and find source material.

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

## Hosted submission

Deploy the private, synthetic-only [Cloud Run Replay service](../deploy/README.md) after project and billing authorization. The full browser demo runs locally against PostgreSQL. Live Ollama acceptance uses an existing local runner and synthetic inputs. The cloud entry point and reproducible local demo use deterministic processing.
