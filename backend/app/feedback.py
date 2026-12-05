"""Authorization-aware feedback review. Records never mutate organizational truth."""

import hashlib
import json
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .auth import DEMO_NEXUS, LEGACY
from .evidence import authorized_view, verified_citation
from .generation import Extraction, ExtractedPremise, canonical_premise, supports_number
from .models import FeedbackRecord, now_utc
from .selective import verified_output


class EvidenceReference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: str = Field(min_length=1, max_length=150)
    quote: str = Field(min_length=1, max_length=900)


class FeedbackSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["useful", "irrelevant", "incorrect_evidence", "premise_correction",
                  "missing_experience", "corrected_explanation"]
    explanation: str = Field(default="", max_length=2000)
    evidence: EvidenceReference | None = None
    premise: ExtractedPremise | None = None


class FeedbackReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["approved", "rejected"]
    note: str = Field(min_length=5, max_length=1000)


def may_review(actor):
    profile = actor.profile or {}
    return profile.get("role") == "organization_admin" or (
        actor.organization_id == DEMO_NEXUS and profile.get("mode") == "department_demo"
        and actor.department_id == "demo-engineering"
    )


def visible_records(memory, actor, view=None):
    view = view or authorized_view(memory, actor)
    alerts = {alert.id for alert in view.intelligence}
    reviewer = may_review(actor)
    for row in memory.feedback.values():
        if row.organization_id != actor.organization_id or not (row.author == actor.name or reviewer):
            continue
        prediction = row.original_prediction
        if row.alert_id not in alerts and (not reviewer or prediction.personal):
            continue
        if prediction.trigger_document_id and prediction.trigger_document_id not in view.documents:
            continue
        if all(c.document_id in view.documents and c.quote in view.documents[c.document_id].content
               for c in row.evidence) and all(
                   c.document_id in view.documents and verified_citation(view.documents[c.document_id], c.quote)
                   for c in prediction.citations
               ):
            yield row


def submit(memory, actor, alert_id, request):
    if actor.organization_id == LEGACY or not actor.profile:
        raise HTTPException(403, "An organization session is required to submit feedback")
    view = authorized_view(memory, actor)
    alert = next((item for item in view.intelligence if item.id == alert_id), None)
    if alert is None:
        raise HTTPException(404, "Alert not found")
    text = request.explanation.strip()
    if request.kind not in {"useful", "irrelevant"} and len(text) < 5:
        raise HTTPException(422, "Describe the correction or evidence problem")
    evidence = []
    if request.evidence:
        document = view.documents.get(request.evidence.document_id)
        quote = request.evidence.quote
        if not document or not quote.strip() or quote not in document.content:
            raise HTTPException(422, "Use a verbatim quote from an accessible source")
        evidence = [verified_citation(document, quote)]
    if request.kind in {"premise_correction", "missing_experience", "corrected_explanation"} and not evidence:
        raise HTTPException(422, "A verified source quote is required for this correction")
    if request.kind == "premise_correction":
        p = request.premise
        if (not p or p.evidence_span != evidence[0].quote or not canonical_premise(p) or not supports_number(p)
                or not verified_output(Extraction(premises=[p]), document.content)):
            raise HTTPException(422, "Premise must use an established value, supported unit and the verified quote")
    elif request.premise:
        raise HTTPException(422, "A typed premise is only accepted for premise corrections")
    correction = {"explanation": text, "premise": request.premise.model_dump(mode="json") if request.premise else None}
    payload = [actor.organization_id, actor.name, alert_id, request.kind, correction,
               [(c.document_id, c.quote) for c in evidence]]
    key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    if key not in memory.feedback:
        versions = {c.document_id: view.documents[c.document_id].extraction_version
                    for c in [*alert.citations, *evidence] if c.document_id in view.documents}
        versions["prediction"] = alert.prediction_model
        memory.feedback[key] = FeedbackRecord(id=key, organization_id=actor.organization_id, author=actor.name,
                                              alert_id=alert_id, kind=request.kind, original_prediction=alert,
                                              correction=correction, evidence=evidence, model_versions=versions)
    return memory.feedback[key]


def review(memory, actor, feedback_id, request):
    if not may_review(actor):
        raise HTTPException(403, "An organization reviewer is required")
    row = next((item for item in visible_records(memory, actor) if item.id == feedback_id), None)
    if row is None:
        raise HTTPException(404, "Feedback not found")
    if row.author == actor.name or row.status != "pending":
        raise HTTPException(409, "This feedback needs a different reviewer and a pending decision")
    if len(request.note.strip()) < 5:
        raise HTTPException(422, "Record a review rationale")
    updated = row.model_copy(update={"status": request.decision, "reviewer": actor.name,
                                     "reviewed_at": now_utc(), "review_note": request.note.strip()})
    memory.feedback[row.id] = updated
    return updated


def candidates(memory, actor, *, pending=False):
    """Derive shareable candidates only; review is not authorization to upload."""
    view = authorized_view(memory, actor)
    for row in visible_records(memory, actor, view):
        if row.status != ("pending" if pending else "approved") or not row.evidence:
            continue
        cite = row.evidence[0]
        doc = view.documents[cite.document_id]
        if doc.visibility != "ORGANIZATION" or not doc.share_with_provider:
            continue
        if row.kind == "premise_correction":
            item = ExtractedPremise.model_validate(row.correction["premise"])
            key, _, _ = canonical_premise(item)
            target = Extraction(premises=[item.model_copy(update={"key": key})])
        elif row.kind in {"missing_experience", "corrected_explanation"}:
            field = "problem" if row.kind == "missing_experience" else "summary"
            target = Extraction.model_validate({field: {"text": cite.quote, "evidence_span": cite.quote}})
        else:
            continue
        if verified_output(target, doc.content):
            yield {"example_id": row.id, "mechanism": row.original_prediction.mechanism.lower(),
                   "input": cite.quote, "output": target.model_dump_json(exclude_defaults=True, exclude_none=True)}
