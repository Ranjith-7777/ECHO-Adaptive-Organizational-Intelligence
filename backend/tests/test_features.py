def test_ingestion_reactivates_rewind_and_butterfly(client):
    response = client.post("/api/documents/ingest", json={
        "title": "Cloud policy update",
        "team": "platform",
        "project": "Nexus",
        "doc_date": "2026-10-01T00:00:00Z",
        "content": "Managed services are now allowed. The policy change is effective immediately.",
    })
    assert response.status_code == 200
    mechanisms = {item["mechanism"] for item in response.json()["intelligence"]}
    assert mechanisms == {"REWIND", "BUTTERFLY"}


def test_ask_cites_or_abstains(client):
    grounded = client.post("/api/ask", json={"question": "Why did checkout scaling fail in Orion?"}).json()
    assert grounded["abstained"] is False
    assert grounded["citations"]
    assert grounded["answer"].count("Orion:") == 1
    follow_up = client.post("/api/ask", json={"question": grounded["follow_ups"][0]}).json()
    assert follow_up["abstained"] is False
    assert follow_up["citations"]
    assert "db.max_connections" in follow_up["answer"]
    unknown = client.post("/api/ask", json={"question": "What is the office lunch menu?"}).json()
    assert unknown["abstained"] is True


def test_replay_reports_computed_confusion_matrix(client):
    result = client.post("/api/replay/run").json()
    assert result["total"] == len(result["cases"])
    assert result["true_positives"] + result["false_positives"] + result["true_negatives"] + result["false_negatives"] == result["total"]

