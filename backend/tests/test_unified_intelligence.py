"""Fictional Nexus walkthrough through the ingestion and Guard API."""

from datetime import timedelta

from fastapi.testclient import TestClient
import pytest

from app import main
from app.auth import Identity, identity
from app.models import now_utc
from app.providers import LocalHashEmbedder, ProviderBundle, DisabledLLM
from app.proactive import retry_experience
from app.models import DocumentRecord
from test_organization import ORIGIN, organization, sign_in


PROJECT = "Nexus international expansion"
DEPARTMENTS = {
    "engineering": "Engineering", "finance": "Finance",
    "security": "Security & Compliance", "product": "Product & Operations",
}
PROPOSAL = "For international expansion, enable automatic retries for orders and increase demand capacity."
DOCUMENTS = [
    ("engineering", "Payment retries", "postmortem", "Payments",
     "Automatic retries caused duplicate payment transactions."),
    ("product", "Shipment recovery", "postmortem", "Logistics",
     "Idempotency keys prevented duplicate shipments during message redelivery.\nPrecondition: Shared transaction storage."),
    ("finance", "Original budget", "text", PROJECT, "Monthly budget cap is 3000 USD/month."),
    ("security", "Original cloud policy", "policy", PROJECT, "Managed services are prohibited."),
    ("engineering", "Rejected cloud migration", "decision", PROJECT,
     "Managed services are prohibited. Engineering rejected a managed database migration that costs 4000 USD/month."),
    ("engineering", "Capacity limit", "text", PROJECT, "Database ceiling was 100 connections."),
    ("engineering", "Infrastructure capacity", "decision", PROJECT, "Depends on: db.max_connections\nDepends on: Regional rollout"),
    ("product", "Regional rollout", "decision", PROJECT, "Depends on: Infrastructure capacity"),
    ("security", "Residency policy", "policy", "Security policy",
     "For international expansion, a data residency assessment is mandatory."),
]


@pytest.mark.parametrize("storage", ["memory", "postgres"])
def test_nexus_walkthrough(monkeypatch, request, storage):
    current = ["engineering"]
    if storage == "postgres":
        _, suffix, emails, issued = request.getfixturevalue("organization")
        main.repository.initialize()
        peer_email = f"peer.{suffix}@gmail.com"
        main.settings.membership_assignments[peer_email] = {"department": "product", "role": "department_member"}
        clients = {}
        for key, email in {**emails, "peer": peer_email}.items():
            clients[key] = TestClient(main.app, headers={"Origin": ORIGIN})
            assert sign_in(clients[key], issued, email).status_code == 200
    else:
        roles = frozenset({"member"})
        actors = {key: Identity(key, roles, "nexus-demo-test", key, {"department_name": name})
                  for key, name in DEPARTMENTS.items()}
        actors["peer"] = Identity("peer", roles, "nexus-demo-test", "product", {"department_name": DEPARTMENTS["product"]})
        monkeypatch.setitem(main.app.dependency_overrides, identity, lambda: actors[current[0]])
        client = TestClient(main.app)
        clients = dict.fromkeys(actors, client)
    monkeypatch.setattr(main, "providers", ProviderBundle(LocalHashEmbedder(), DisabledLLM(), "local_hash", "disabled"))
    cutoff = now_utc() - timedelta(seconds=1)
    sources = {}

    def upload(department, title, kind, project, content, *, date="2026-01-01", visibility="ORGANIZATION"):
        current[0] = department
        result = clients[department].post("/api/documents/ingest", json={
            "title": title, "project": project, "team": department, "doc_type": kind,
            "content": content, "doc_date": date + "T00:00:00Z", "visibility": visibility,
        })
        assert result.status_code == 200, result.text
        payload = result.json()
        sources[payload["document"]["id"]] = content
        return payload

    def alerts(department):
        current[0] = department
        result = clients[department].get("/api/intelligence")
        assert result.status_code == 200
        return result.json()

    def evaluate(text, department="product", **fields):
        current[0] = department
        response = clients[department].post("/api/guard/evaluate", json={
            "project": PROJECT, "service": "orders", "text": text, **fields,
        })
        assert response.status_code == 200, response.text
        return response.json()

    for doc in DOCUMENTS:
        upload(*doc)
    upload("finance", "Budget revision", "text", PROJECT, "Monthly budget cap is 5000 USD/month.", date="2026-02-01")
    assert "REWIND" not in {item["mechanism"] for item in alerts("engineering")}
    upload("security", "Cloud permission", "policy", PROJECT, "Managed services are now allowed.", date="2026-02-02")
    rewind = [item for item in alerts("engineering") if item["mechanism"] == "REWIND"]
    assert len(rewind) == 1
    assert {c["department"] for c in rewind[0]["citations"]} == {"Engineering", "Security & Compliance", "Finance"}
    upload("finance", "Identical budget", "text", PROJECT, "Monthly budget cap is 5000 USD/month.", date="2026-02-03")
    assert [item["id"] for item in alerts("engineering") if item["mechanism"] == "REWIND"] == [rewind[0]["id"]]
    upload("engineering", "Capacity revision", "text", PROJECT, "Database ceiling was 180 connections.", date="2026-02-04")
    direct = [item for item in alerts("engineering") if item["title"].endswith("Infrastructure capacity")]
    downstream = [item for item in alerts("product") if item["mechanism"] == "BUTTERFLY"]
    assert len(direct) == len(downstream) == 1
    assert downstream[0]["dependency_paths"] == [["db.max_connections", "Infrastructure capacity", "Regional rollout"]]
    assert "potential downstream" in downstream[0]["detail"]

    upload("security", "Private requirement", "policy", PROJECT,
           "For international expansion, a secret review is mandatory.", visibility="PRIVATE")
    proposal = upload("product", "International expansion proposal", "proposal", PROJECT, PROPOSAL)
    expected = {"ANTIBODY", "BRIDGE", "BLINDSPOT"}
    assert {item["mechanism"] for item in proposal["intelligence"]} == expected
    duplicate_proposal = upload("product", "International expansion proposal", "proposal", PROJECT, PROPOSAL)
    assert {item["id"] for item in duplicate_proposal["intelligence"]} == {item["id"] for item in proposal["intelligence"]}
    cross_department = evaluate(PROPOSAL, department="engineering")
    assert next(item for item in cross_department["intelligence"] if item["mechanism"] == "BRIDGE")[
        "source_department"
    ] == "Product & Operations"
    evaluated = evaluate(PROPOSAL + " Shared transaction storage is unavailable.")
    assert evaluated["verdict"] == "SILENT"
    assert {item["mechanism"] for item in evaluated["intelligence"]} == expected
    bridge = next(item for item in evaluated["intelligence"] if item["mechanism"] == "BRIDGE")
    assert any(condition.startswith("Incompatible") for condition in bridge["applicability"])
    assert bridge["retrieval"] == "deterministic"
    assert next(item for item in evaluated["intelligence"] if item["mechanism"] == "BLINDSPOT")["source_department"] == "Security & Compliance"
    assert {i["id"] for i in evaluated["intelligence"]} == {
        i["id"] for i in evaluate(PROPOSAL + " Shared transaction storage is unavailable.")["intelligence"]
    }
    assert not evaluate(PROPOSAL, as_of=cutoff.isoformat())["intelligence"]
    assert not evaluate("Redesign the color palette for domestic operations.", project="Design")["intelligence"]
    assert not evaluate(PROPOSAL + " Use idempotency keys and conduct a data residency assessment.")["intelligence"]
    assert not {i["mechanism"] for i in alerts("peer")} & expected
    all_alerts = [*alerts("engineering"), *alerts("product")]
    assert {item["mechanism"] for item in all_alerts} == expected | {"REWIND", "BUTTERFLY"}
    assert all(c["quote"] in sources[c["document_id"]] for item in all_alerts for c in item["citations"])


@pytest.mark.parametrize(("text", "failure", "solution"), [
    ("Retries caused duplicate payments.", True, False),
    ("Idempotency keys prevented duplicate shipments during redelivery.", False, True),
    ("Retries might have caused duplicate payments.", False, False),
    ("The project uses automated retries for telemetry.", False, False),
])
def test_retry_extraction_requires_a_documented_outcome(text, failure, solution):
    document = DocumentRecord(title="Incident", project="Fixture", team="Engineering", content=text, doc_date=now_utc())
    exp = retry_experience(document)
    assert bool(exp and exp.failure_mechanism) is failure
    assert bool(exp and exp.solution_mechanism) is solution
