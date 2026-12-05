from fastapi import HTTPException
import pytest

from app import feedback, main
from app.adaption_examples import Example, select_examples
from app.auth import Identity
from app.generation import extract
from app.models import DocumentRecord, IntelligenceItem, now_utc
from app.store import MemoryStore
from app.evidence import verified_citation
from test_grounded_generation import Model
from test_organization import ORIGIN, organization, sign_in
from fastapi.testclient import TestClient


def setup_records():
    memory = MemoryStore()
    members = frozenset({"member"})
    actor = Identity("analyst", members, "test-org", "eng", {"role": "department_member"})
    reviewer = Identity("reviewer", members, "test-org", "eng", {"role": "organization_admin"})
    source = DocumentRecord(
        id="public-source", title="Observed limit", team="Engineering", project="Test",
        content="Database ceiling was 145 connections.", doc_date=now_utc(), visibility="ORGANIZATION",
        organization_id=actor.organization_id, owner_user_id=actor.name, department_id=actor.department_id,
        share_with_provider=True, extraction_version="fixture:qwen",
    )
    secret = source.model_copy(update={"id": "secret-source", "visibility": "PRIVATE", "owner_user_id": "other"})
    memory.documents = {doc.id: doc for doc in (source, secret)}
    alert = IntelligenceItem(mechanism="ANTIBODY", title="Connection alert", detail="Current ceiling may be wrong",
                             citations=[verified_citation(source, source.content)], owner_user_id=actor.name,
                             organization_id=actor.organization_id, department_id=actor.department_id)
    memory.intelligence.append(alert)
    return memory, actor, reviewer, source, alert


def correction(document, value=145, quote=None):
    span = quote or document.content
    return feedback.FeedbackSubmission(
        kind="premise_correction", explanation="Correct the ceiling using the approved record.",
        evidence=feedback.EvidenceReference(document_id=document.id, quote=span),
        premise={"key": "db.max_connections", "unit": "connections", "value": value, "evidence_span": span},
    )


def test_premise_review_uses_evidence_and_does_not_change_memory():
    memory, actor, reviewer, source, alert = setup_records()
    original = feedback.submit(memory, actor, alert.id, correction(source))
    assert feedback.submit(memory, actor, alert.id, correction(source)).id == original.id
    assert original.original_prediction == alert
    assert original.model_versions[source.id] == "fixture:qwen"
    assert len(list(feedback.candidates(memory, reviewer, pending=True))) == 1
    assert not list(feedback.candidates(memory, reviewer))
    approved = feedback.review(memory, reviewer, original.id,
                               feedback.FeedbackReview(decision="approved", note="Checked exact source."))
    assert approved.status == "approved"
    assert len(list(feedback.candidates(memory, reviewer))) == 1
    assert not memory.premises
    memory.documents[source.id] = source.model_copy(update={"share_with_provider": False})
    assert not list(feedback.candidates(memory, reviewer))
    with pytest.raises(HTTPException) as error:
        feedback.review(memory, reviewer, original.id,
                        feedback.FeedbackReview(decision="approved", note="Checked exact source."))
    assert error.value.status_code == 409


def test_unsourced_private_and_unauthorized_feedback_is_rejected():
    memory, actor, reviewer, source, alert = setup_records()
    for invalid in (correction(source, value=144), correction(source, quote="A fabricated quote"),
                    correction(memory.documents["secret-source"])):
        with pytest.raises(HTTPException) as error:
            feedback.submit(memory, actor, alert.id, invalid)
        assert error.value.status_code == 422
    row = feedback.submit(memory, actor, alert.id, feedback.FeedbackSubmission(kind="useful"))
    for outsider in (Identity("stranger", actor.roles, "other-org", "eng", {"role": "organization_admin"}),
                     Identity("peer", actor.roles, actor.organization_id, "other", {"role": "department_member"})):
        assert not list(feedback.visible_records(memory, outsider))
        with pytest.raises(HTTPException):
            feedback.review(memory, outsider, row.id, feedback.FeedbackReview(decision="approved", note="Reviewed."))
    with pytest.raises(HTTPException):
        feedback.submit(memory, reviewer, "other-alert", feedback.FeedbackSubmission(kind="useful"))


def test_selective_retrieval_and_fallback():
    positive = Example("p", "Automatic retries caused duplicate fees.", {"outcome_status": "failure"}, "antibody")
    negative = Example("n", "Automatic retries might cause duplicate fees.", {}, "antibody")
    other = Example("o", "Automatic retries caused duplicate invoices.", {"outcome_status": "failure"}, "antibody")
    selected = {example.row_id for example in select_examples(
        "Automatic retries caused duplicate charges.", [positive, negative, other], selective=True,
    )}
    assert len(selected) == 2 and "n" in selected and selected & {"p", "o"}
    conditional = "The draft said the database limit is 123 connections if approved."
    assert extract(Model([{"premises": [{"key": "db.max_connections", "value": 123, "unit": "connections",
                                         "evidence_span": "database limit is 123 connections"}]}]), conditional,
                   examples=[negative], selective=True) is None
    assert extract(Model(["invalid JSON"]), conditional, selective=True) is None


def test_feedback_persists_in_postgres_and_other_department_cannot_read_private(organization):
    _, suffix, emails, issued = organization
    with TestClient(main.app, headers={"Origin": ORIGIN}):
        finance = TestClient(main.app, headers={"Origin": ORIGIN})
        engineering = TestClient(main.app, headers={"Origin": ORIGIN})
        assert sign_in(finance, issued, emails["finance"]).status_code == 200
        assert sign_in(engineering, issued, emails["engineering"]).status_code == 200
        project = f"Feedback-{suffix}"
        source = finance.post("/api/documents/ingest", json={
            "title": "Private requirement", "team": "Finance", "project": project, "doc_type": "policy",
            "content": "For international expansion, a customs assessment is required.",
            "doc_date": "2026-01-01T00:00:00Z",
        })
        assert source.status_code == 200
        result = finance.post("/api/guard/evaluate", json={
            "project": project, "service": "orders", "text": "Plan international expansion with new routing.",
        }).json()
        alert = next(item for item in result["intelligence"] if item["mechanism"] == "BLINDSPOT")
        url = f"/api/intelligence/{alert['id']}/feedback"
        saved = finance.post(url, json={"kind": "irrelevant", "explanation": "The pilot targets a different route."})
        assert saved.status_code == 200
        item_id = saved.json()["id"]
        assert finance.get("/api/feedback").json()["items"][0]["id"] == item_id
        assert engineering.get("/api/feedback").json()["items"] == []
        assert engineering.post(url, json={"kind": "useful"}).status_code == 404
        assert engineering.post(f"/api/feedback/{item_id}/review",
                                json={"decision": "approved", "note": "Inspected."}).status_code == 404
