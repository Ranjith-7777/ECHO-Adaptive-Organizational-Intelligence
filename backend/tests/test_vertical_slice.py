def atlas_payload():
    return {
        "project": "Atlas",
        "service": "checkout-api",
        "environment": "production",
        "text": "Scale to 6 replicas with 25 connections per replica for the holiday launch.",
        "premises": {"replica_count": 6, "connections_per_replica": 25},
    }


def answer(client, evaluation_id, value):
    return client.post(f"/api/guard/evaluations/{evaluation_id}/answer", json={
        "key": "db.max_connections",
        "value": value,
        "unit": "connections",
        "effective_at": "2026-11-01T00:00:00Z",
        "evidence": {"document_id": "doc_infra", "title": "Infrastructure capacity report", "locator": "Database limits", "quote": f"The production database connection ceiling is {value}."},
    })


def test_orion_to_atlas_verify_then_block(client):
    initial = client.post("/api/guard/evaluate", json=atlas_payload())
    assert initial.status_code == 200
    body = initial.json()
    assert body["verdict"] == "VERIFY"
    assert body["questions"][0]["premise_key"] == "db.max_connections"
    assert body["citations"][0]["document_id"] == "doc_orion_postmortem"

    updated = answer(client, body["id"], 100)
    assert updated.status_code == 200
    assert updated.json()["verdict"] == "BLOCK"
    assert updated.json()["checks"][0]["passed"] is False


def test_new_ceiling_preserves_history_and_changes_verdict(client):
    initial = client.post("/api/guard/evaluate", json=atlas_payload()).json()
    updated = answer(client, initial["id"], 500)
    assert updated.status_code == 200
    assert updated.json()["verdict"] == "PREMISE_CHANGED"
    history = client.get("/api/premises/history", params={"key": "db.max_connections"}).json()
    assert {item["value"] for item in history} == {100, 500}
    assert any(item["supersedes_id"] for item in history if item["value"] == 500) is False  # project scopes do not overwrite each other


def test_silent_for_unrelated_draft(client):
    response = client.post("/api/guard/evaluate", json={"project": "Atlas", "service": "checkout-api", "text": "Update the home page typography and legal footer copy."})
    assert response.json()["verdict"] == "SILENT"

