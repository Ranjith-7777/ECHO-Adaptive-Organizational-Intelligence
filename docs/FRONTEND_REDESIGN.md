# Frontend redesign and walkthrough

The original local demo used four top tabs, mixed serif and sans-serif
typography, and placed the alert feed and research views inside nested
disclosures. The rendered narrow layout wrapped navigation and used large
panel padding and a tall initial editor. Memory put upload first and lacked
source search and category filters. Ask showed only the latest answer.

The redesign uses Geist, Lucide, persistent dark/light tokens, a collapsible
navigation rail, a mobile drawer with Escape dismissal, breadcrumbs, and
reusable status badges, evidence cards and empty/loading states. It retains the
shipping API and access checks. Overview derives its counts and department
bars from the union of source documents returned to the current identity.
Findings and relationship counts use the authorized endpoints. Guard activity
is limited to the current browser session. Replay and the frozen evaluation
have their own provenance labels.

- **Workspace and Intelligence:** side-by-side editing and review where space
  permits, the existing premise verification flow, evidence disclosures, and a
  mechanism-filtered alert feed.
- **Memory:** search visible source metadata, filter by department or category,
  see access and knowledge dates, preview original text, and use the existing
  upload and Butterfly path highlighting.
- **Ask:** session-local transcript, editable and suggested questions,
  expandable citations, follow-ups, UTC cutoff, and explicit abstention.
- **Replay and Adaptive Intelligence:** actual benchmark scores, per-mechanism
  comparisons, archived Adaption ablations, shipping model and frozen
  candidate status, review/export, and the optional shadow panel.

The redesigned Workspace retains Guard’s historical advisory, verification,
interpretations, premise changes and recommendations. The original checkout
had no standalone pre-mortem workflow.

## Verification

Browser checks used the running synthetic Nexus app at 1440 × 1000,
768 × 900 and 390 × 844. They covered the responsive navigation and theme,
Guard proposal review, Memory search and source preview, cited Ask answers
and abstention, Intelligence filtering, Replay and the frozen comparison.
The rebuilt demo emitted all five mechanisms across its department feeds.
The negative control stayed Silent with zero intelligence alerts.

All 14 frontend tests and all 34 Adaption tooling tests passed. The normal
production build and the Vercel build passed. The Vercel build also rejected
a missing API origin.

Two backend suite runs with PostgreSQL, local Ollama and live shadow enabled
each finished with 44 passes and one failure in `test_live_intelligence`.
The first run omitted an expected Security citation. The second used the
deterministic Guard fallback where the test expected a model advisory. The
same test passed in isolation between the two runs. Backend code, the frozen
extractor and benchmark artifacts are unchanged by this frontend redesign.

See [frontend deployment](FRONTEND_DEPLOYMENT.md) for the proposed Vercel and
separate API setup. Remote deployment and hosted Google sign-in are intentionally
outside this local redesign verification.
