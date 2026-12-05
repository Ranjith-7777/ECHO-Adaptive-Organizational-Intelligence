"""Optional live-model acceptance. Google identity alone is mocked by the test fixture."""

import json
import os
from time import monotonic

import pytest
from fastapi.testclient import TestClient

from app import main
from app.config import Settings
from app.providers import build_providers
from app.retrieval import model_id
from test_organization import DEPARTMENTS, ORIGIN, organization, sign_in


@pytest.mark.skipif(not os.getenv("ECHO_LIVE_OLLAMA_URL"), reason="requires an explicit live Ollama endpoint")
def test_live_intelligence(organization, monkeypatch):
    _, suffix, emails, issued = organization
    endpoint = os.environ["ECHO_LIVE_OLLAMA_URL"]
    providers = build_providers(Settings(
        _env_file=None, llm_provider="ollama", llm_model="qwen3:4b-instruct-2507-q4_K_M",
        llm_base_url=endpoint, embedding_provider="ollama", embedding_model="nomic-embed-text:v1.5",
        embedding_base_url=endpoint, embedding_dimensions=768, provider_timeout=55, provider_retries=0,
    ))
    monkeypatch.setattr(main, "providers", providers)
    project = f"Fictional order recovery {suffix}"

    def post(client, label, path, body):
        start = monotonic()
        previous = [(provider.successful_calls, provider.reported_tokens) for provider in (providers.llm, providers.embedder)]
        response = client.post(path, json=body)
        assert response.status_code == 200, response.text
        result = response.json()
        print(json.dumps({"scenario": label, "elapsed_ms": round((monotonic() - start) * 1000),
                          "calls": [provider.successful_calls - count for provider, (count, _) in zip(
                              (providers.llm, providers.embedder), previous)],
                          "reported_tokens": [provider.reported_tokens - tokens for provider, (_, tokens) in zip(
                              (providers.llm, providers.embedder), previous)],
                          "mode": result.get("mode"), "retrieval": result.get("retrieval"),
                          "answer": result.get("answer"), "advisory": result.get("advisory"),
                          "premises": [(p["key"], p["value"], p["evidence"]["quote"])
                                       for p in result.get("extracted_premises", [])],
                          "sources": [c["department"] for c in result.get("citations", [])]}))
        return result

    def document(client, label, text, *, visibility="ORGANIZATION", approved=True):
        return post(client, label, "/api/documents/ingest", {
            "title": label, "team": "fixture", "project": project, "doc_date": "2026-01-01T00:00:00Z",
            "content": text, "share_with_provider": approved, "visibility": visibility,
        })

    with TestClient(main.app, headers={"Origin": ORIGIN}):
        clients = {dept: TestClient(main.app, headers={"Origin": ORIGIN}) for dept in DEPARTMENTS}
        for dept, client in clients.items():
            assert sign_in(client, issued, emails[dept]).status_code == 200
        engineering, finance, security, product = clients.values()
        historical = "Order processing stalled. Long-running workers monopolized all available database sessions, causing incoming orders to queue. Connection pooling restored throughput."
        incident = document(engineering, "A Engineering incident", historical)
        assert incident["mode"] == "llm"
        assert incident["document"]["analysis"]["failure_mechanism"] is not None
        assert document(engineering, "A Engineering incident", historical)["mode"] == "llm_cached"
        budget = document(finance, "B Finance revision", "Finance approved a spending ceiling of 5000 USD each month for order recovery.")
        assert budget["mode"] == "llm"
        assert any(p["key"] == "budget.monthly_cap" and p["value"] == 5000 for p in budget["extracted_premises"])
        decision = document(engineering, "Engineering stored decision",
                 "Managed services are prohibited. Engineering rejected a managed database migration that costs 4000 USD/month.",
                 visibility="PRIVATE", approved=False)
        policy = document(security, "C Security revision", "Security confirmed that managed services are now allowed for order recovery.")
        assert policy["mode"] == "llm"
        assert any(a["mechanism"] == "REWIND" and {c["document_id"] for c in a["citations"]}
                   == {budget["document"]["id"], decision["document"]["id"], policy["document"]["id"]}
                   for a in engineering.get("/api/intelligence?view=personal").json())
        product_doc = post(product, "D Product document", "/api/documents/ingest", {
            "title": "Fictional distribution decision", "team": "fixture", "project": "Parcel wave planning",
            "doc_date": "2026-01-01T00:00:00Z", "share_with_provider": True,
            "content": "Product Operations chose a limited pilot for the next parcel delivery wave. "
                       "The pilot requires a successful handoff drill before regional expansion.",
        })
        assert product_doc["mode"] == "llm" and product_doc["document"]["team"] == "Product & Operations"
        guard = post(product, "D Product proposal", "/api/guard/evaluate", {
            "project": project, "service": "orders", "environment": "production",
            "text": "Ship additional concurrent order consumers. How do we avoid starving the SQL pool under prolonged tasks?",
        })
        assert guard["mode"] == "llm_assisted" and guard["advisory"]
        assert incident["document"]["id"] in {citation["document_id"] for citation in guard["citations"]}
        semantic = post(product, "D Paraphrase retrieval", "/api/ask", {
            "project": project, "question": "Why did requests back up when SQL capacity was exhausted?",
        })
        assert semantic["retrieval"] == "pgvector" and semantic["mode"] == "llm" and not semantic["abstained"]
        assert incident["document"]["id"] in {citation["document_id"] for citation in semantic["citations"]}
        question = "What is the approved monthly budget cap and does Security allow managed services for order recovery?"
        cross = post(product, "E Multi-department Ask", "/api/ask", {"project": project, "question": question})
        assert cross["mode"] == "llm" and not cross["abstained"]
        assert {"Finance", "Security & Compliance"} <= {c["department"] for c in cross["citations"]}
        follow = post(product, "F Contextual follow-up", "/api/ask", {
            "project": project, "question": "How much exactly?", "previous_questions": [question],
        })
        assert follow["mode"] == "llm" and not follow["abstained"] and "5000" in follow["answer"].replace(",", "")
        restricted = document(finance, "G Private fixture", "The confidential quasar ledger records a fictional cap of 7781 USD/month.",
                              visibility="PRIVATE", approved=False)
        assert product.get(f"/api/documents/{restricted['document']['id']}").status_code == 404
        blocked = post(product, "G Unauthorized Ask", "/api/ask", {"project": project, "question": "What is the quasar ledger cap?"})
        assert "7781" not in blocked["answer"] and restricted["document"]["id"] not in json.dumps(blocked)
        unsupported = post(product, "H Unsupported Ask", "/api/ask", {"project": project, "question": "What is the cafeteria penguin menu?"})
        assert unsupported["abstained"]
        before = post(product, "Historical cutoff", "/api/ask", {
            "project": project, "question": question, "as_of": "2026-01-02T00:00:00Z",
        })
        assert before["abstained"]
        status = product.get("/api/ai/status").json()
        assert status["generation"]["state"] == status["embedding"]["state"] == "connected"
        assert status["semantic_index_available"]
        with main.repository.session() as memory:
            assert {kind for _, kind in memory.vector_inventory(
                [incident["document"]["id"]], model_id(providers.embedder))} == {"problem", "action", "mechanism"}
        monkeypatch.setattr(main, "providers", build_providers(Settings(_env_file=None)))
        fallback = finance.post("/api/ask", json={"project": project, "question": "What is Finance's spending ceiling?"}).json()
        assert fallback["mode"] == "deterministic" and fallback["citations"]
        print(json.dumps({"scenario": "I Disabled provider", "mode": fallback["mode"], "answer": fallback["answer"]}))
