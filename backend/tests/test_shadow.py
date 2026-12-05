import json
import os
from pathlib import Path
import subprocess
from datetime import datetime, timezone
from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from app import main, shadow
from app.auth import Identity, identity
from app.config import Settings
from app.providers import LocalHashEmbedder, ProviderBundle
from test_grounded_generation import Model
from test_organization import ORIGIN, organization, sign_in


QUOTE = "Release approval depends on a signed inventory."
LIMIT = "The API rate limit is 12 requests per minute."


def upload(client, text, *, consent=True, visibility="ORGANIZATION", when="2025-01-01T00:00:00Z"):
    response = client.post("/api/documents/ingest", json={
        "title": text[:35], "team": "ignored", "project": "Shadow isolation fixture",
        "content": text, "doc_date": when, "share_with_provider": consent, "visibility": visibility,
    })
    assert response.status_code == 200, response.text
    return response.json()["document"]["id"]


def candidate(quote=QUOTE, *, output_quote=QUOTE):
    return shadow.Prediction.model_validate({
        "candidate_sha256": shadow.CANDIDATE_SHA,
        "extraction": {"dependencies": [{"text": quote, "evidence_span": output_quote}],
                       "premises": [{"key": "api.rate_limit", "value": 12, "unit": "requests/minute",
                                     "evidence_span": LIMIT}]},
        "relationships": [{"subject": "Release approval", "relation": "depends_on",
                           "object": "a signed inventory", "evidence_span": output_quote}],
    })


def clients(issued, emails):
    result = [TestClient(main.app, headers={"Origin": ORIGIN}) for _ in range(2)]
    for client, dept in zip(result, ("engineering", "finance")):
        assert sign_in(client, issued, emails[dept]).status_code == 200
    return result


def test_disabled_adds_no_calls_and_exports_keep_existing_shape(organization, monkeypatch):
    _, _, emails, issued = organization
    worker = Mock(side_effect=AssertionError("Shadow must not run"))
    model = Model([{}, {}])
    monkeypatch.delenv("ECHO_SHADOW_ENABLED", raising=False)
    monkeypatch.setattr(shadow, "worker", worker)
    monkeypatch.setattr(main, "providers", ProviderBundle(LocalHashEmbedder(), model, "local", "ollama"))
    assert not Settings(_env_file=None).shadow_enabled
    monkeypatch.setattr(main.settings, "shadow_enabled", False)
    with TestClient(main.app):
        reviewer, _ = clients(issued, emails)
        first = upload(reviewer, "First distinct stored source for default mode.")
        assert reviewer.post("/api/shadow/documents/" + first).status_code == 404
        assert "shadow_available" not in reviewer.get("/api/replay/adaptive").json()
        assert reviewer.get("/api/feedback/candidates").json() == []
        monkeypatch.setattr(main.settings, "shadow_enabled", True)
        upload(reviewer, "Second distinct stored source for optional mode.")
        assert len(model.prompts) == 2
        worker.assert_not_called()


def test_observation_and_approved_correction_never_write_production_memory(organization, monkeypatch):
    _, _, emails, issued = organization
    worker = Mock(return_value=candidate())
    monkeypatch.setattr(shadow, "worker", worker)
    monkeypatch.setattr(main.settings, "shadow_enabled", True)
    with TestClient(main.app):
        reviewer, member = clients(issued, emails)
        document_id = upload(member, QUOTE + " " + LIMIT)
        url = "/api/shadow/documents/" + document_id
        assert member.post(url).status_code == 403
        worker.assert_not_called()

        def production():
            return [reviewer.get(path).json() for path in (
                "/api/documents/" + document_id, "/api/intelligence", "/api/memory/relationships",
                "/api/premises/history",
            )]

        unchanged = production()
        proposal = {"project": "Shadow isolation fixture", "service": "review", "text": "Increase to 5 replicas."}
        guard = reviewer.post("/api/guard/evaluate", json=proposal).json()
        assert "verdict" in guard
        response = reviewer.post(url)
        assert response.status_code == 200, response.text
        observed = response.json()
        assert observed["status"] == "completed"
        assert observed["differences"][0]["evidence"]["quote"] == QUOTE
        assert observed["premises"]["shadow_only"][0]["value"] == 12
        assert observed["relationships"][0]["relation"] == "depends_on"
        assert worker.call_args.args[1].content == QUOTE + " " + LIMIT
        assert reviewer.post(url).json()["id"] == observed["id"]
        worker.assert_called_once()
        index = reviewer.get("/api/shadow").json()
        assert index["stats"]["with_disagreements"] == 1
        assert reviewer.get("/api/shadow", params={"as_of": "2020-01-01T00:00:00Z"}).json()["observations"] == []
        assert reviewer.get("/api/replay/adaptive").json()["shadow_available"] is True
        assert production() == unchanged

        path = "/api/shadow/observations/" + observed["id"] + "/corrections"
        body = {"field": "dependencies", "quote": QUOTE, "note": "This is an approval dependency."}
        assert member.post(path, json={**body, "quote": "Invented evidence"}).status_code == 422
        correction = member.post(path, json=body)
        assert correction.status_code == 200, correction.text
        review_path = "/api/shadow/corrections/" + correction.json()["id"] + "/review"
        review = {"decision": "approved", "note": "Verified the exact approval condition."}
        assert member.post(review_path, json=review).status_code == 403
        assert reviewer.get("/api/feedback/candidates").json() == []
        assert reviewer.post(review_path, json=review).status_code == 200
        rows = reviewer.get("/api/feedback/candidates").json()
        assert len(rows) == 1 and rows[0]["mechanism"] == "butterfly" and rows[0]["input"] == QUOTE
        assert json.loads(rows[0]["output"])["dependencies"][0]["evidence_span"] == QUOTE
        assert production() == unchanged
        next_guard = reviewer.post("/api/guard/evaluate", json=proposal).json()
        assert (next_guard["verdict"], next_guard["intelligence"]) == (guard["verdict"], guard["intelligence"])
        monkeypatch.setattr(main.settings, "shadow_enabled", False)
        assert reviewer.get("/api/feedback/candidates").json() == []


def test_scope_consent_cutoff_and_failure_isolation(organization, monkeypatch):
    url, _, emails, issued = organization
    worker = Mock(side_effect=[subprocess.TimeoutExpired("worker", 5),
                               candidate(output_quote="This sentence was invented."), candidate()])
    monkeypatch.setattr(shadow, "worker", worker)
    monkeypatch.setattr(main.settings, "shadow_enabled", True)
    with TestClient(main.app):
        reviewer, member = clients(issued, emails)
        assert TestClient(main.app).get("/api/shadow").status_code == 401
        private = upload(member, QUOTE + " Private.", visibility="PRIVATE")
        dept = upload(member, QUOTE + " Department.", visibility="DEPARTMENT")
        future = upload(member, QUOTE + " Future.", when="2099-01-01T00:00:00Z")
        denied = upload(member, QUOTE + " Explicitly unshared.", consent=False)
        held_out = upload(member, "Scope: Example. Record cutoff: 2025-01-04. Fictional exercise.\n" + QUOTE)
        for document_id in (private, dept, future):
            assert reviewer.post("/api/shadow/documents/" + document_id).status_code == 404
        for document_id in (denied, held_out):
            assert reviewer.post("/api/shadow/documents/" + document_id).status_code == 422
        worker.assert_not_called()
        doc_id = upload(reviewer, QUOTE + " " + LIMIT, visibility="PRIVATE")
        path = "/api/shadow/documents/" + doc_id
        for reason in ("timeout", "unverifiable_output"):
            result = reviewer.post(path).json()
            assert result["status"] == "failed" and result["failure"] == reason
            assert result["differences"] == [] and result["relationships"] == []
        success = reviewer.post(path).json()
        assert success["status"] == "completed"
        assert member.get("/api/shadow").json()["observations"] == []
        correction = {"field": "dependencies", "quote": QUOTE, "note": "This is a decision dependency."}
        assert reviewer.post("/api/shadow/observations/" + success["id"] + "/corrections", json=correction).status_code == 422
        main.app.dependency_overrides[identity] = lambda: Identity(
            "external-reviewer", frozenset({"member"}), "another-org", "engineering",
            {"role": "organization_admin"},
        )
        try:
            assert reviewer.get("/api/shadow").json()["observations"] == []
            assert reviewer.post(path).status_code == 404
        finally:
            main.app.dependency_overrides.pop(identity, None)
    with main.PostgresRepository(url, seed_demo=False).session() as memory:
        assert not any(item.key == "api.rate_limit" for item in memory.premises)


def test_validator_rejects_future_date_even_with_exact_quote():
    from app.models import DocumentRecord

    quote = "The audit occurred on 2099-01-01."
    doc = DocumentRecord(title="Audit", team="Safety", project="Review", content=quote,
                         doc_date=datetime(2025, 1, 1, tzinfo=timezone.utc))
    result = shadow.Prediction.model_validate({
        "candidate_sha256": shadow.CANDIDATE_SHA,
        "extraction": {"event_date": "2099-01-01", "date_evidence": quote}, "relationships": [],
    })
    with pytest.raises(ValueError, match="Unverifiable"):
        shadow.validate_prediction(result, doc, datetime(2026, 1, 1, tzinfo=timezone.utc))


def test_compare_separates_category_and_missing_exact_evidence():
    from app.models import DocumentRecord

    extra = "This is a separate shipping observation."
    doc = DocumentRecord(title="Audit", team="Safety", project="Review", content=f"{QUOTE} {LIMIT} {extra}",
                         doc_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
                         analysis={"problem": {"text": QUOTE, "evidence_span": QUOTE},
                                   "summary": {"text": "Shipping observation", "evidence_span": extra}})
    observed = shadow.compare(doc, [], candidate())
    assert [row["kind"] for row in observed["differences"]] == ["category", "shipping_only"]
    assert observed["differences"][0]["shipping"] == ["problem"]
    assert observed["differences"][0]["shadow"] == ["dependencies"]


@pytest.mark.skipif(not os.environ.get("ECHO_LIVE_SHADOW"), reason="requires an explicit local shadow run")
def test_live_frozen_worker_on_new_synthetic_source(organization, monkeypatch):
    _, _, emails, issued = organization
    monkeypatch.setattr(main.settings, "shadow_enabled", True)
    monkeypatch.setattr(main.settings, "shadow_checkout", str(Path(__file__).resolve().parents[2]))
    with TestClient(main.app):
        reviewer, _ = clients(issued, emails)
        text = "Regional release depends on supplier clearance. The current API rate limit is 4 requests per second."
        doc_id = upload(reviewer, text)
        observation = reviewer.post("/api/shadow/documents/" + doc_id)
        assert observation.status_code == 200
        result = observation.json()
        assert result["status"] == "completed", result["failure"]
        assert result["relationships"][0]["relation"] == "depends_on"
        assert result["premises"]["shadow_only"][0]["value"] == 240
        print("Shadow worker completed synthetic comparison in", result["latency_ms"], "ms")
        assert not any(item["key"] == "api.rate_limit" for item in reviewer.get("/api/premises/history").json())
