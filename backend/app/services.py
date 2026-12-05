from __future__ import annotations

import re
from datetime import timezone

from .engine import ReasoningEngine
from .models import (
    AskRequest,
    AskResponse,
    Citation,
    DocumentRecord,
    IngestRequest,
    IngestResponse,
    PremiseRevision,
    Scope,
)
from .registry import PREMISE_REGISTRY
from .providers import ProviderBundle, cosine
from .store import MemoryStore


PREMISE_PATTERNS = {
    "db.max_connections": (r"(?:database|postgres|db).{0,40}?(?:ceiling|limit|supports?|raised to)\s+(\d+)\s+(?:concurrent\s+)?connections?", "connections"),
    "cloud.managed_services_allowed": (r"managed services? (?:are |is )?(?:now )?(allowed|permitted|prohibited|not allowed)", None),
}


def ingest(store: MemoryStore, engine: ReasoningEngine, request: IngestRequest) -> IngestResponse:
    document = DocumentRecord(**request.model_dump())
    store.documents[document.id] = document
    extracted: list[PremiseRevision] = []
    flagged: list[str] = []
    citation = Citation(document_id=document.id, title=document.title, locator="Extracted source text", quote=document.content[:280])
    scope = Scope(team=document.team, project=document.project)
    for key, (pattern, unit) in PREMISE_PATTERNS.items():
        if match := re.search(pattern, document.content, flags=re.IGNORECASE | re.DOTALL):
            raw = match.group(1).lower()
            if raw.isdigit():
                value: int | bool = int(raw)
            else:
                value = raw in {"allowed", "permitted"}
            revision = PremiseRevision(key=key, value=value, unit=unit, scope=scope, evidence=citation, valid_from=request.doc_date, known_at=document.uploaded_at)
            store.add_revision(revision)
            extracted.append(revision)
    for phrase in re.findall(r"\b([a-z]+(?:\.[a-z_]+){1,3})\b", document.content.lower()):
        if phrase not in PREMISE_REGISTRY:
            flagged.append(phrase)
    intelligence = [item for revision in extracted for item in engine.activation_for_revision(revision)]
    return IngestResponse(document=document, extracted_premises=extracted, intelligence=intelligence, flagged_new_registry_keys=sorted(set(flagged)))


def ask(store: MemoryStore, request: AskRequest, providers: ProviderBundle) -> AskResponse:
    terms = {term for term in re.findall(r"[a-z0-9]+", request.question.lower()) if len(term) > 2}
    query_embedding = providers.embedder.embed(request.question)
    candidates: list[tuple[float, int, str, Citation]] = []
    for exp in store.experiences.values():
        if request.project and exp.project.lower() != request.project.lower():
            continue
        text = f"{exp.project} {exp.problem} {exp.root_cause} {exp.failed_action} {exp.outcome}".lower()
        score = sum(term in text for term in terms)
        for citation in exp.citations:
            summary = f"{exp.project}: {exp.root_cause}. The documented response was: {exp.outcome}."
            semantic = cosine(query_embedding, providers.embedder.embed(text))
            candidates.append((semantic, score, summary, citation))
    for document in store.documents.values():
        if request.project and document.project.lower() != request.project.lower():
            continue
        score = sum(term in document.content.lower() for term in terms)
        citation = Citation(document_id=document.id, title=document.title, locator="Document text", quote=document.content[:280])
        semantic = cosine(query_embedding, providers.embedder.embed(document.content))
        candidates.append((semantic, score, document.content[:420], citation))
    candidates.sort(key=lambda item: (item[1], item[0]), reverse=True)
    # A single common-token overlap is too weak to support an answer.
    supported = [item for item in candidates if item[1] >= 2][:3]
    if not supported:
        return AskResponse(answer="I could not find enough cited organizational evidence to answer that question.", citations=[], follow_ups=["Which project or service should I search?", "Can you upload the relevant decision or incident record?"], abstained=True)
    fallback = " ".join(item[2] for item in supported)
    citations = list({(item[3].document_id, item[3].locator): item[3] for item in supported}.values())
    evidence = "\n\n".join(f"[{item[3].title} — {item[3].locator}] {item[3].quote}" for item in supported)
    generated = providers.llm.complete(
        system="Answer only from the supplied evidence. State uncertainty explicitly. Do not invent facts or citations.",
        user=f"Question: {request.question}\n\nEvidence:\n{evidence}",
    )
    answer = generated or fallback
    return AskResponse(answer=answer, citations=citations, follow_ups=["Which premise made this experience applicable?", "What changed after this outcome?", "Show the as-of premise history."], abstained=False)

