import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import main
from app.postgres import PostgresRepository


@pytest.mark.skipif(not os.getenv("ECHO_TEST_DATABASE_URL"), reason="requires a PostgreSQL/pgvector test database")
def test_records_survive_application_restart(monkeypatch):
    url = os.environ["ECHO_TEST_DATABASE_URL"]
    monkeypatch.setattr(main, "repository", PostgresRepository(url))
    project = f"Atlas-{uuid4().hex}"
    draft = {
        "project": project, "service": "checkout-api",
        "text": "Scale to 6 replicas with 25 connections per replica.",
    }
    with TestClient(main.app) as client:
        uploaded = client.post("/api/documents/ingest", json={
            "title": "Capacity status", "team": "platform", "project": project,
            "doc_date": "2026-04-01T00:00:00Z", "content": "Database ceiling 100 connections.",
        })
        assert uploaded.status_code == 200, uploaded.text
        old = uploaded.json()["extracted_premises"][0]
        first = client.post("/api/guard/evaluate", json=draft).json()
        assert first["verdict"] == "VERIFY"
        answer_url = f"/api/guard/evaluations/{first['id']}/answer"
        answer = {
            "key": "db.max_connections", "value": 100, "unit": "connections",
            "effective_at": "2026-04-02T00:00:00Z",
            "evidence": {"document_id": "test-capacity", "title": "Capacity confirmation",
                         "locator": "Operator answer", "quote": "The ceiling is 100 connections."},
        }
        blocked = client.post(answer_url, json=answer)
        assert blocked.status_code == 200, blocked.text
        assert blocked.json()["verdict"] == "BLOCK"
        old_id = blocked.json()["answered_revision_id"]
        history = client.get("/api/premises/history").json()
        cutoff = next(item["known_at"] for item in history if item["id"] == old_id)
        answer["value"] = 500
        answer["evidence"]["quote"] = "The ceiling is 500 connections."
        update = client.post(answer_url, json=answer)
        assert update.status_code == 200, update.text
        updated = update.json()
        assert updated["verdict"] == "PREMISE_CHANGED"
    monkeypatch.setattr(main, "repository", PostgresRepository(url))
    with TestClient(main.app) as client:
        assert client.get(f"/api/guard/evaluations/{updated['id']}").json()["verdict"] == "PREMISE_CHANGED"
        assert client.post("/api/guard/evaluate", json=draft).json()["verdict"] == "CLEAR"
        assert client.post("/api/guard/evaluate", json={**draft, "as_of": cutoff}).json()["verdict"] == "BLOCK"
        earlier = client.get("/api/premises/history", params={"as_of": cutoff}).json()
        assert old["id"] in {item["id"] for item in earlier}
        assert updated["answered_revision_id"] not in {item["id"] for item in earlier}
        latest = client.get("/api/premises/history").json()
        revision = next(item for item in latest if item["id"] == updated["answered_revision_id"])
        assert revision["supersedes_id"] == old_id
        with main.repository.session() as records:
            assert records.documents[uploaded.json()["document"]["id"]].content == "Database ceiling 100 connections."

