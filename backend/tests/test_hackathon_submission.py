import pytest
from fastapi.testclient import TestClient

from app import main
from app.replay import run_replay
from test_organization import ORIGIN, organization


def test_replay_scores_independent_labels():
    result = run_replay()
    assert result.total == 13
    assert result.true_positives == 7 and result.false_positives == 1 and result.false_negatives == 0
    assert result.verdict_accuracy == 0.9
    assert result.f1 == pytest.approx(14 / 15)
    assert next(case for case in result.cases if case["id"] == "downstream_capacity_change")["condition_verified"]
    assert next(case for case in result.cases if case["id"] == "incompatible_solution")["condition_verified"]
    assert len(result.per_mechanism) == 5
    assert result.warning_lead_time_seconds is None
    assert result.median_latency_ms >= 0


def test_department_demo_is_isolated_and_development_only(organization, monkeypatch):
    monkeypatch.setattr(main.settings, "google_client_id", "")
    monkeypatch.setattr(main.settings, "department_demo_enabled", True)
    monkeypatch.setattr(main.settings, "env", "development")
    with TestClient(main.app, headers={"Origin": ORIGIN}) as client:
        assert client.get("/api/auth/me").status_code == 401
        for key in ("engineering", "finance", "security", "product"):
            result = client.post(f"/api/auth/demo/{key}")
            assert result.status_code == 200
            profile = result.json()
            assert profile["department_id"] == f"demo-{key}"
            assert profile["organization_id"] == "nexus-synthetic-demo"
            assert client.get("/api/auth/me").json()["mode"] == "department_demo"
        result = client.post("/api/documents/ingest", json={
            "title": "Private support notes", "team": "forged", "project": "Demo",
            "content": "Internal support note for the synthetic demo.", "doc_date": "2025-11-20T00:00:00Z",
        })
        assert result.status_code == 200
        document = result.json()["document"]
        assert document["team"] == "Product & Operations"
        client.post("/api/auth/demo/engineering")
        assert client.get(f'/api/documents/{document["id"]}').status_code == 404
        assert client.get("/api/memory/relationships").status_code == 200
        monkeypatch.setattr(main.settings, "env", "production")
        assert client.get("/api/auth/me").status_code == 401
        assert client.post("/api/auth/demo/product").status_code == 404
