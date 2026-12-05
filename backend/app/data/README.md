# Adaption artifacts

The example pack and Replay report are offline artifacts produced by the reviewed export and paired benchmark scripts. Runtime code reads only this directory and never requests Adaption credentials.

`adaptive_benchmark.json` exposes the recorded, 60-case frozen ECHO-1K
independent extraction result in Replay → Adaptive Intelligence. It carries
the candidate, split, report and predictions hashes, a development reference,
and the archived 15-case comparison. These aggregates contain no per-case
source text and do not configure extraction or change the deterministic Replay.
