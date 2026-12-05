# Two-developer workflow

## Developer A - backend and intelligence

Own `backend/`, the OpenAPI contract, deterministic rules, PostgreSQL migration, provider adapters, and backend tests. Keep verdict logic pure and testable.

## Developer B - frontend and deployment

Own `frontend/`, API presentation, accessibility, Docker wiring, and cloud manifests. Do not duplicate verdict logic in the browser.

## Integration checkpoints

1. Hour 1: agree on `docs/API_CONTRACT.md` and sample payloads.
2. Hour 4: Orion to Atlas vertical slice passes backend and frontend tests.
3. Hour 7: ingestion, Ask, Rewind, and Butterfly are connected.
4. Hour 10: replay and deployment smoke tests; freeze scope.
5. Hours 11-12: fix only demo-breaking issues and record measured results.

Bridge and Blindspot remain optional until the above is green.

