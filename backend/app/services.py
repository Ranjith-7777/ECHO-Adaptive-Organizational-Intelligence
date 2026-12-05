from __future__ import annotations

import re

import httpx

from .engine import ReasoningEngine
from .models import (
    AskRequest,
    AskResponse,
    Citation,
    Dependency,
    DocumentRecord,
    Experience,
    IngestRequest,
    IngestResponse,
    PremiseRevision,
    RejectedAlternative,
    Scope,
)
from .registry import PREMISE_REGISTRY
from .providers import ProviderBundle, cosine
from .store import MemoryStore


PREMISE_PATTERNS = {
    "db.max_connections": (
        r"\b(?:database|postgres(?:ql)?|db)[^.!?\n]{0,40}?\b(?:ceiling|limit|supports?|raised to)\s+(?:(?:is|was|of)\s+)?(\d+)\s+(?:concurrent\s+)?connections?\b",
        r"\b(\d+)[- ]connections?\s+(?:(?:database|postgres(?:ql)?|db)\s+)?(?:ceiling|limit)\b",
    ),
    "service.replica_count": (
        r"\b(?:scal(?:ed?|ing)\s+to|increas(?:ed?|ing)\s+to|at|ran)\s+(\d+)\s+replicas?\b",
    ),
    "service.connections_per_replica": (
        r"\b(\d+)\s+(?:database\s+)?connections?\s+per\s+replica\b",
        r"\beach replica (?:opened|used|held)\s+(\d+)\s+(?:database\s+)?connections?\b",
    ),
    "cloud.managed_services_allowed": (
        r"\bmanaged services? (?:are |is )?(?:now )?(allowed|permitted|prohibited|not allowed)\b",
    ),
}

CONNECTION_FAILURE = (
    re.compile(r"\b(?:replicas?|scal\w+|connection pools?)\b", re.I),
    re.compile(r"\bconnections?\b", re.I),
    re.compile(r"\b(?:exhaust\w*|exceed\w*|saturat\w*|too many connections)\b", re.I),
)


def source_citation(document: DocumentRecord, quote: str, start: int) -> Citation:
    return Citation(document_id=document.id, title=document.title,
                    locator=f"Characters {start + 1}–{start + len(quote)}", quote=quote)


def mechanism_evidence(document: DocumentRecord, providers: ProviderBundle) -> Citation | None:
    # Only accept complete source lines/sentences that support this mechanism.
    spans = list(re.finditer(r"[^.!?\r\n]+[.!?]?", document.content))
    supported = {
        match.group().strip(): match.start() + len(match.group()) - len(match.group().lstrip())
        for match in spans if all(pattern.search(match.group()) for pattern in CONNECTION_FAILURE)
        and not re.search(r"\b(?:not|never|could|might|would|if|risk|prevent\w*)\b", match.group(), re.I)
    }
    if not supported:
        return None
    try:
        proposed = providers.llm.complete(
            system="Select the single strongest verbatim sentence from the supplied excerpts "
                   "showing that scaling exhausted database connections. Return only the excerpt.",
            user="\n\n".join(supported),
        )
    except (httpx.HTTPError, RuntimeError, ValueError, KeyError, IndexError, AttributeError, TypeError):
        proposed = None
    quote = proposed if isinstance(proposed, str) and proposed in supported else next(iter(supported))
    return source_citation(document, quote, supported[quote])


def ingest(store: MemoryStore, engine: ReasoningEngine, request: IngestRequest, providers: ProviderBundle) -> IngestResponse:
    document = DocumentRecord(**request.model_dump())
    store.documents[document.id] = document
    extracted: list[PremiseRevision] = []
    flagged: list[str] = []
    scope = Scope(team=document.team, project=document.project,
                  service=request.service, environment=request.environment)
    for key, patterns in PREMISE_PATTERNS.items():
        if match := next((match for pattern in patterns
                          if (match := re.search(pattern, document.content, re.IGNORECASE))), None):
            raw = match.group(1).lower()
            if raw.isdigit():
                value: int | bool = int(raw)
            else:
                value = raw in {"allowed", "permitted"}
            citation = source_citation(document, match.group(), match.start())
            revision = PremiseRevision(key=key, value=value, unit=PREMISE_REGISTRY[key].unit,
                                       scope=scope, evidence=citation, valid_from=request.doc_date,
                                       known_at=document.uploaded_at)
            store.add_revision(revision)
            extracted.append(revision)
    ceiling = next((revision for revision in extracted if revision.key == "db.max_connections"), None)
    if ceiling and (mechanism := mechanism_evidence(document, providers)):
        connection_premises = [revision for revision in extracted if revision.key != "cloud.managed_services_allowed"]
        experience = Experience(
            project=document.project, service=request.service or "",
            event_date=document.doc_date, known_at=document.uploaded_at,
            problem="Database connection exhaustion during scaling",
            root_cause="Aggregate database connections exceeded the database ceiling",
            failed_action="Scaling replicas",
            outcome=mechanism.quote,
            premise_keys=[revision.key for revision in connection_premises],
            citations=[mechanism, *(revision.evidence for revision in connection_premises if revision.evidence)],
        )
        store.experiences[experience.id] = experience
    policy = next((revision for revision in extracted if revision.key == "cloud.managed_services_allowed"), None)
    if (policy and policy.value is False
            and re.search(r"\b(?:managed (?:database|service)|cloud migration)\b", document.content, re.I)
            and re.search(r"\breject\w*\b", document.content, re.I)):
        citation = policy.evidence or source_citation(document, document.content, 0)
        alternative = RejectedAlternative(
            id=f"alt_{document.id}", project=document.project,
            title="Move the database to a managed service",
            blocker_key=policy.key, blocker_operator=policy.operator,
            blocker_value=False, scope=scope, citation=citation,
        )
        store.alternatives[alternative.id] = alternative
        identity = (policy.key, alternative.id, "alternative")
        if not any((item.source_key, item.target_id, item.target_kind) == identity for item in store.dependencies):
            store.dependencies.append(Dependency(
                source_key=policy.key, target_id=alternative.id, target_kind="alternative",
                description="The managed database alternative was rejected while policy prohibited managed services.",
                citation=citation,
            ))
    for phrase in re.findall(r"\b([a-z]+(?:\.[a-z_]+){1,3})\b", document.content.lower()):
        if phrase not in PREMISE_REGISTRY:
            flagged.append(phrase)
    intelligence = [item for revision in extracted for item in engine.activation_for_revision(revision)]
    return IngestResponse(document=document, extracted_premises=extracted, intelligence=intelligence, flagged_new_registry_keys=sorted(set(flagged)))


def ask(store: MemoryStore, request: AskRequest, providers: ProviderBundle) -> AskResponse:
    terms = {term for term in re.findall(r"[a-z0-9]+", request.question.lower()) if len(term) > 2}
    premise_follow_up = "premise" in terms and bool({"experience", "applicable"} & terms)
    query_embedding = providers.embedder.embed(request.question)
    candidates: list[tuple[float, int, str, Citation]] = []
    for exp in store.experiences.values():
        if request.project and exp.project.lower() != request.project.lower():
            continue
        text = f"{exp.project} {exp.problem} {exp.root_cause} {exp.failed_action} {exp.outcome}".lower()
        score = sum(term in text for term in terms)
        if premise_follow_up:
            score = max(score, 2)
            summary = f"{exp.project} was applicable because it shares these evidenced premise keys: {', '.join(exp.premise_keys)}."
        else:
            summary = f"{exp.project}: {exp.root_cause}. The documented response was: {exp.outcome}."
        if exp.citations:
            semantic = cosine(query_embedding, providers.embedder.embed(text))
            candidates.append((semantic, score, summary, exp.citations[0]))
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

