# Nexus Technologies intelligence demo

Use an isolated local ECHO instance. The [automated walkthrough](../backend/tests/test_unified_intelligence.py) contains the complete fictional documents and submits them through the same API as the browser. It uses controlled department identities and disables external providers so it can run independently of Google, PostgreSQL and Ollama.

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests/test_unified_intelligence.py -q
```

For a signed-in browser rehearsal, use the four approved department accounts described in [organization setup](ORGANIZATION.md). Upload the walkthrough documents in Memory using their named document types, titles, and projects. Use organization visibility except for the deliberately private negative fixture. Dates must be in the past, with later dates for revisions.

1. Upload the original incident reports, rejected migration, budget and policy, capacity decision and regional rollout, and residency requirement. The capacity decision and rollout intentionally reference each other. ECHO follows each supported node once.
2. Finance raises the monthly budget cap from USD 3,000 to USD 5,000. Engineering can inspect the premise update, and Rewind waits for the policy blocker to clear. Security then permits managed services. Engineering's **Rewind** cites the rejected USD 4,000 migration, revised budget, and revised policy. It asks Engineering to verify remaining approvals, capacity, and implementation prerequisites.
3. Engineering revises the database ceiling from 100 to 180 connections. **Butterfly** gives Engineering the direct capacity dependency and gives Product & Operations the downstream path through Infrastructure capacity to Regional rollout. Open **Dependency paths** and the cited excerpts on each alert.
4. Product & Operations uploads the new document as a **Proposal** or checks its text in Workspace. **Antibody** cites the payment retry failure. **Bridge** finds the idempotency solution from Logistics and asks the reviewer to check shared transaction storage. **Blindspot** cites Security's mandatory data residency assessment. Guard can return `SILENT` because the example has no supported numerical Guard rule.
5. Sign in as Engineering and check the same proposal to demonstrate cross-department Bridge to Product & Operations. In the Product & Operations workflow the same solution is a cross-project transfer within the department. Both are supported.

Negative controls in the walkthrough cover budgeting without policy approval, unchanged budget uploads, re-submitting the same proposal, an unrelated domestic proposal, a proposal that already includes idempotency keys and residency assessment, an incompatible storage prerequisite, private requirements, same-department visibility for personal proposal alerts, historical cutoffs, and exact citation excerpts.

## Reasoning and supported evidence

| Mechanism | Evidence and decision logic |
| --- | --- |
| Antibody | Guard evaluates typed premises deterministically and collects applicable historical cases. The proposal brief also matches verified failure experiences using problem, action and mechanism embeddings when available. The offline rules recognize documented repeated execution, check for an existing safeguard, and can use overlap with structured mechanisms. |
| Rewind | Compare the recorded managed-service prohibition and documented estimated cost with the recipient's current, scoped policy and budget. Require all supported blockers to be resolved before reconsideration. Equivalent revisions suppress duplicate alerts. |
| Butterfly | Compare current and preceding scoped premise values. Traverse authorized decision and experience records breadth-first with cycle detection, up to four downstream hops including the initial affected decision and 40 visited nodes per changed premise. Cite the changed premise and every visible edge on each returned path. |
| Bridge | Rank documented successful solution mechanisms across projects, preferring another authorized department. Semantic matching uses mechanism vectors. The offline rule matches retry and redelivery failures to documented idempotency outcomes. Explicit prerequisites are compared with the proposal and shown as documented, incompatible, or unknown. |
| Blindspot | Match the applicability terms of a documented mandatory policy or requirement. Check for the consideration's terms in the proposal. A missing mention prompts verification. |

Use standalone `Depends on: db.max_connections` lines for premise dependencies and `Depends on: Infrastructure capacity` for uniquely titled documents in the same project. To reference a document elsewhere, use `Depends on: Project / Document title`. Edges are read from source text and ambiguous references are skipped. Write scoped requirements as `For international expansion, a data residency assessment is mandatory.` and offline solution prerequisites as `Precondition: Shared transaction storage.`

Provider-approved source documents can use generative structured extraction. Guard can also use the configured generator for grounded draft interpretation and historical advisory. Optional embeddings rank evidence for Antibody and Bridge. Rewind, propagation, deduplication, prerequisites, Blindspot alert decisions and Guard verdicts run as deterministic logic.

Each proposal emits at most one alert per applicable proposal mechanism. Revision processing budgets up to four alerts from each decision mechanism per recipient. Workspace shows the most recent 20 feed items. Historical draft evaluations are excluded from the live feed. Alerts depend on available scoped evidence, and the offline extraction patterns cover a limited vocabulary. An unknown prerequisite requires review even when a prior outcome looks similar. The Cloud Run manifests require environment-specific values and a deployment smoke test.
