"""Reviewer-initiated shadow observations stored outside organizational memory."""

from datetime import date, datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from statistics import median
import subprocess
import sys
from time import perf_counter
from typing import Literal
from uuid import uuid4

import psycopg
from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from psycopg.types.json import Jsonb

from .auth import LEGACY, Identity, identity
from .evidence import authorized_view, verified_citation
from .feedback import FeedbackReview, may_review
from .generation import Extraction, ExtractedPremise, canonical_premise, supports_number
from .models import now_utc
from .selective import verified_output


CANDIDATE_SHA = "61e89fc8a2e43a366a5a7081384c05958dc3fd86a6080922f29d6d1b367f5ede"
RELATIONS = {"depends_on": "dependencies", "transfer_requires": "preconditions",
             "obligates": "requirements", "enabled_outcome": "solution_mechanism"}
CORRECTIONS = {"failure_mechanism": "antibody", "rejected_action": "rewind", "premises": "rewind",
               "dependencies": "butterfly", "solution_mechanism": "bridge", "preconditions": "bridge",
               "operating_context": "bridge", "requirements": "blindspot"}
RESEARCH_SOURCE = re.compile(r"(?mi)^scope:.*\brecord cutoff:.*\bfictional exercise\b")
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


class Relationship(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str = Field(min_length=1, max_length=900)
    relation: Literal["depends_on", "transfer_requires", "obligates", "enabled_outcome"]
    object: str = Field(min_length=1, max_length=900)
    evidence_span: str = Field(min_length=1, max_length=900)


class Prediction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    candidate_sha256: Literal[CANDIDATE_SHA]
    extraction: Extraction
    relationships: list[Relationship] = Field(max_length=60)


class Correction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: Literal["failure_mechanism", "rejected_action", "premises", "dependencies", "solution_mechanism",
                   "preconditions", "operating_context", "requirements"]
    quote: str = Field(min_length=1, max_length=900)
    note: str = Field(min_length=5, max_length=1000)
    premise: ExtractedPremise | None = None


def worker(settings, document, cutoff):
    root = Path(settings.shadow_checkout or ".").resolve()
    script = root / "scripts" / "adaption" / "shadow_worker.py"
    # Limit the subprocess environment to platform necessities and local imports.
    allowed = {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "SYSTEMDRIVE"}
    environment = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    environment["PYTHONPATH"] = str(root / "backend")
    command = subprocess.run(
        [sys.executable, str(script)], cwd=root, env=environment, capture_output=True, check=True,
        input=json.dumps({"content": document.content, "cutoff": cutoff.date().isoformat(),
                          "scope": {"resource": document.resource, "environment": document.environment}}).encode(),
        timeout=settings.shadow_timeout_seconds,
    )
    if len(command.stdout) > 512_000:
        raise ValueError("Oversized shadow output")
    return Prediction.model_validate_json(command.stdout)


def eligible_doc(document):
    return (document.share_with_provider and 10 <= len(document.content) <= 12000
            and not RESEARCH_SOURCE.search(document.content))


def version(document):
    data = document.model_dump(mode="json", include={
        "id", "content", "doc_date", "uploaded_at", "project", "service", "resource", "environment",
        "organization_id", "owner_user_id", "department_id", "share_with_provider", "visibility",
        "analysis", "extraction_version", "documented_requirements",
    })
    return sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def exact_cite(document, quote):
    return verified_citation(document, quote) if quote.strip() and quote in document.content else None


def after_cutoff(quote, cutoff):
    for token in ISO_DATE.findall(quote):
        try:
            if date.fromisoformat(token) > cutoff.date():
                return True
        except ValueError:
            return True
    return False


def evidence_spans(data):
    if isinstance(data, dict):
        for key, item in data.items():
            if key in {"evidence_span", "date_evidence"} and isinstance(item, str):
                yield item
            else:
                yield from evidence_spans(item)
    elif isinstance(data, list):
        for item in data:
            yield from evidence_spans(item)


def validate_prediction(prediction, document, cutoff):
    result = prediction.extraction
    if any(not exact_cite(document, quote) or after_cutoff(quote, cutoff)
           for quote in evidence_spans(result.model_dump())):
        raise ValueError("Unverifiable shadow evidence")
    if result.event_date or result.date_evidence:
        if (not result.event_date or not result.date_evidence or result.event_date > cutoff.date()
                or result.event_date.isoformat() not in result.date_evidence):
            raise ValueError("Unverifiable event date")
    for premise in result.premises:
        if (not canonical_premise(premise) or not supports_number(premise)
                or (premise.resource and premise.resource != document.resource)):
            raise ValueError("Unsupported or out-of-scope shadow premise")
    for relation in prediction.relationships:
        quote = relation.evidence_span
        field = getattr(result, RELATIONS[relation.relation])
        values = field if isinstance(field, list) else [field]
        if (not exact_cite(document, quote) or relation.subject not in quote or relation.object not in quote
                or not relation.subject.strip() or not relation.object.strip() or relation.subject == relation.object
                or not any(item and item.evidence_span == quote for item in values)):
            raise ValueError("Unsupported shadow relationship")


def project(extraction, document):
    claims = {}
    for field, payload in extraction.model_dump(exclude_defaults=True, exclude_none=True).items():
        if field == "premises":
            continue
        for item in payload if isinstance(payload, list) else [payload]:
            if isinstance(item, dict) and (quote := item.get("evidence_span")) and exact_cite(document, quote):
                claims.setdefault(quote, set()).add(f"{field}:{item['role']}" if item.get("role") else field)
    if extraction.event_date and extraction.date_evidence and exact_cite(document, extraction.date_evidence):
        claims.setdefault(extraction.date_evidence, set()).add("event_date")
    return claims


def compare(document, shipping_premises, prediction):
    shipping = project(Extraction.model_validate(document.analysis or {}), document)
    for item in document.documented_requirements:
        cite = item.citation
        if cite.document_id == document.id and exact_cite(document, cite.quote):
            shipping.setdefault(cite.quote, set()).add("requirements")
    experimental = project(prediction.extraction, document)
    differences = []
    for quote in sorted(shipping.keys() | experimental.keys(), key=document.content.index):
        before, after = shipping.get(quote, set()), experimental.get(quote, set())
        if before != after:
            differences.append({
                "kind": "category" if before and after else "shipping_only" if before else "shadow_only",
                "evidence": exact_cite(document, quote).model_dump(), "shipping": sorted(before), "shadow": sorted(after),
            })
    before = {}
    for revision in shipping_premises:
        quote = revision.evidence.quote
        if exact_cite(document, quote):
            resource = revision.scope.resource
            key = (revision.key, type(revision.value) is bool, revision.value, revision.unit, resource, quote)
            before[key] = {"key": revision.key, "value": revision.value, "unit": revision.unit,
                           "resource": resource, "evidence": exact_cite(document, quote).model_dump()}
    after = {}
    for item in prediction.extraction.premises:
        key, value, unit = canonical_premise(item)
        resource = item.resource or document.resource
        after[(key, type(value) is bool, value, unit, resource, item.evidence_span)] = {
            "key": key, "value": value, "unit": unit, "resource": resource,
            "evidence": exact_cite(document, item.evidence_span).model_dump(),
        }
    return {"differences": differences,
            "premises": {"shipping_only": [value for key, value in before.items() if key not in after],
                         "shadow_only": [value for key, value in after.items() if key not in before]},
            "relationships": [edge.model_dump() for edge in prediction.relationships]}


def corrected_target(request, document, cutoff):
    if (len(request.note.strip()) < 5 or not exact_cite(document, request.quote)
            or after_cutoff(request.quote, cutoff)):
        raise HTTPException(422, "Supply a rationale and an exact source quote valid at the observation cutoff")
    fact = {"text": request.quote, "evidence_span": request.quote}
    if request.field == "premises":
        item = request.premise
        if (not item or item.evidence_span != request.quote or not canonical_premise(item)
                or not supports_number(item) or (item.resource and item.resource != document.resource)):
            raise HTTPException(422, "Supply a source-supported premise, unit and resource")
        key, _, _ = canonical_premise(item)
        # Training input is the quote alone. Never include document metadata not present in it.
        target = Extraction(premises=[item.model_copy(update={"key": key, "resource": None})])
    elif request.premise is not None:
        raise HTTPException(422, "A typed premise is only accepted for premise corrections")
    elif request.field == "rejected_action":
        target = Extraction.model_validate({"actions": [{**fact, "role": "rejected"}]})
    else:
        target = Extraction.model_validate({request.field: [fact] if request.field in
                                            {"dependencies", "preconditions", "requirements"} else fact})
    if not verified_output(target, request.quote):
        raise HTTPException(422, "The correction does not meet existing learning-candidate evidence controls")
    return target.model_dump_json(exclude_none=True, exclude_defaults=True)


def authorized_sources(repository, actor, as_of=None):
    with repository.session() as memory:
        return authorized_view(memory, actor, as_of)


def visible_observations(db, organization_id, view, cutoff):
    for (row,) in db.execute("SELECT payload FROM shadow_observations WHERE organization_id=%s", (organization_id,)):
        doc = view.documents.get(row["document_id"])
        if doc and eligible_doc(doc) and row["source_version"] == version(doc) and row["finished_at"] <= cutoff:
            yield row


def approved_candidates(repository, actor):
    """Expose the established local Adaption candidate shape without writing to production memory."""
    if not repository or not may_review(actor):
        return []
    view = authorized_sources(repository, actor)
    with psycopg.connect(repository.url) as db:
        observations = {row["id"]: row for row in visible_observations(db, actor.organization_id, view,
                                                                          now_utc().isoformat())}
        result = []
        for (review,) in db.execute("""
            SELECT payload FROM shadow_corrections
            WHERE organization_id=%s AND payload->>'status'='approved' ORDER BY id
        """, (actor.organization_id,)):
            if (row := observations.get(review["observation_id"])) is None:
                continue
            doc = view.documents[row["document_id"]]
            if doc.visibility != "ORGANIZATION" or not exact_cite(doc, review["quote"]):
                continue
            target = Extraction.model_validate_json(review["output"])
            if verified_output(target, review["quote"]):
                result.append({key: review[key] for key in ("mechanism", "input", "output")}
                              | {"example_id": review["id"]})
        return result


def build_router(get_repository, settings):
    router = APIRouter(prefix="/api/shadow")

    def access(actor, *, reviewer=False):
        if not settings.shadow_enabled:
            raise HTTPException(404, "Shadow extraction is disabled")
        if not actor.profile or actor.organization_id == LEGACY or (reviewer and not may_review(actor)):
            raise HTTPException(403, "An authorized organization session is required")
        repository = get_repository()
        if repository is None:
            raise HTTPException(503, "Shadow extraction requires PostgreSQL")
        return repository

    def get_observation(db, actor, run_id, view):
        match = db.execute("SELECT payload FROM shadow_observations WHERE id=%s AND organization_id=%s",
                           (run_id, actor.organization_id)).fetchone()
        row = match[0] if match else None
        doc = view.documents.get(row["document_id"]) if row else None
        if not doc or not eligible_doc(doc) or row["source_version"] != version(doc):
            raise HTTPException(404, "Shadow observation not found")
        return row, doc

    @router.get("")
    def index(as_of: AwareDatetime | None = None, actor: Identity = Depends(identity)):
        repository = access(actor)
        cutoff = min(as_of, now_utc()) if as_of else now_utc()
        view = authorized_sources(repository, actor, cutoff)
        with psycopg.connect(repository.url) as db:
            observations = sorted(visible_observations(db, actor.organization_id, view, cutoff.isoformat()),
                                  key=lambda item: item["finished_at"], reverse=True)
            shown = {row["id"] for row in observations[:100]}
            reviews = [row for (row,) in db.execute(
                "SELECT payload FROM shadow_corrections WHERE organization_id=%s", (actor.organization_id,))
                       if row["observation_id"] in shown and row["submitted_at"] <= cutoff.isoformat()
                       and (row["author"] == actor.name or may_review(actor))]
        for row in reviews:
            if row.get("reviewed_at", "") > cutoff.isoformat():
                for field in ("reviewed_at", "reviewer", "review_note"):
                    row.pop(field, None)
                row["status"] = "pending"
        succeeded = [row for row in observations if row["status"] == "completed"]
        return {
            "can_review": may_review(actor),
            "documents": [{"id": doc.id, "title": doc.title} for doc in sorted(
                view.documents.values(), key=lambda doc: doc.uploaded_at, reverse=True) if eligible_doc(doc)][:100],
            "observations": observations[:100], "corrections": reviews,
            "stats": {"completed": len(succeeded), "failed": len(observations) - len(succeeded),
                      "median_latency_ms": median(row["latency_ms"] for row in succeeded) if succeeded else None,
                      "with_disagreements": sum(bool(row["differences"] or any(row["premises"].values()))
                                                for row in succeeded)},
        }

    @router.post("/documents/{document_id}")
    def observe(document_id: str, actor: Identity = Depends(identity)):
        repository = access(actor, reviewer=True)
        cutoff = now_utc()
        view = authorized_sources(repository, actor, cutoff)
        doc = view.documents.get(document_id)
        if not doc:
            raise HTTPException(404, "Document not found")
        if not eligible_doc(doc):
            raise HTTPException(422, "Shadow requires provider consent, a non-benchmark source and at most 12,000 characters")
        revision = version(doc)
        with psycopg.connect(repository.url, autocommit=True) as db:
            # Separate lock, outside all shipping transactions. Releases if this process exits.
            if not db.execute("SELECT pg_try_advisory_lock(926473091)").fetchone()[0]:
                raise HTTPException(429, "A shadow extraction is already running")
            try:
                previous = db.execute("""
                    SELECT payload FROM shadow_observations WHERE organization_id=%s AND document_id=%s
                    AND payload->>'source_version'=%s AND payload->>'status'='completed' LIMIT 1
                """, (actor.organization_id, document_id, revision)).fetchone()
                if previous:
                    return previous[0]
                started = perf_counter()
                status, failure = "completed", None
                values = {"differences": [], "premises": {"shipping_only": [], "shadow_only": []}, "relationships": []}
                try:
                    prediction = worker(settings, doc, cutoff)
                    validate_prediction(prediction, doc, cutoff)
                    shipping = [item for item in view.premises if item.evidence.document_id == doc.id
                                and item.valid_from <= cutoff]
                    values = compare(doc, shipping, prediction)
                except subprocess.TimeoutExpired:
                    status, failure = "failed", "timeout"
                except (OSError, subprocess.CalledProcessError):
                    status, failure = "failed", "candidate_unavailable"
                except (ValidationError, ValueError):
                    status, failure = "failed", "unverifiable_output"
                latency = round((perf_counter() - started) * 1000)
                current = authorized_sources(repository, actor).documents.get(document_id)
                if not current or not eligible_doc(current) or version(current) != revision:
                    raise HTTPException(404, "Document is no longer available for shadow extraction")
                row = {"id": uuid4().hex, "document_id": doc.id, "title": doc.title, "source_version": revision,
                       "candidate_sha256": CANDIDATE_SHA, "shipping_version": doc.extraction_version or "deterministic",
                       "cutoff": cutoff.isoformat(), "finished_at": now_utc().isoformat(),
                       "latency_ms": latency, "status": status, "failure": failure, **values}
                db.execute("INSERT INTO shadow_observations VALUES (%s,%s,%s,%s)",
                           (row["id"], actor.organization_id, doc.id, Jsonb(row)))
                return row
            finally:
                db.execute("SELECT pg_advisory_unlock(926473091)")

    @router.post("/observations/{run_id}/corrections")
    def propose(run_id: str, request: Correction, actor: Identity = Depends(identity)):
        repository = access(actor)
        view = authorized_sources(repository, actor)
        with psycopg.connect(repository.url) as db:
            observation, doc = get_observation(db, actor, run_id, view)
            if observation["status"] != "completed" or doc.visibility != "ORGANIZATION":
                raise HTTPException(422, "Learning corrections require a completed organization-visible observation")
            target = corrected_target(request, doc, datetime.fromisoformat(observation["cutoff"]))
            row = {"id": uuid4().hex, "observation_id": run_id, "author": actor.name,
                   "mechanism": CORRECTIONS[request.field], "input": request.quote, "output": target,
                   "quote": request.quote, "field": request.field, "note": request.note.strip(),
                   "submitted_at": now_utc().isoformat(), "status": "pending"}
            db.execute("INSERT INTO shadow_corrections VALUES (%s,%s,%s,%s)",
                       (row["id"], run_id, actor.organization_id, Jsonb(row)))
            return row

    @router.post("/corrections/{correction_id}/review")
    def review(correction_id: str, request: FeedbackReview, actor: Identity = Depends(identity)):
        repository = access(actor, reviewer=True)
        view = authorized_sources(repository, actor)
        with psycopg.connect(repository.url) as db:
            match = db.execute("""
                SELECT payload FROM shadow_corrections WHERE id=%s AND organization_id=%s FOR UPDATE
            """, (correction_id, actor.organization_id)).fetchone()
            if not match:
                raise HTTPException(404, "Correction not found")
            row = match[0]
            _, doc = get_observation(db, actor, row["observation_id"], view)
            if doc.visibility != "ORGANIZATION" or not exact_cite(doc, row["quote"]):
                raise HTTPException(404, "Correction not found")
            if row["author"] == actor.name or row["status"] != "pending":
                raise HTTPException(409, "A different reviewer must review a pending correction")
            if len(request.note.strip()) < 5:
                raise HTTPException(422, "Record a review rationale")
            row.update(status=request.decision, reviewer=actor.name, review_note=request.note.strip(),
                       reviewed_at=now_utc().isoformat())
            db.execute("UPDATE shadow_corrections SET payload=%s WHERE id=%s", (Jsonb(row), correction_id))
            return row

    return router
