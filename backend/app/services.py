from __future__ import annotations

import re
from datetime import datetime, timezone
from hashlib import sha256

from .auth import Identity, LEGACY
from .evidence import normalize, verified_citation
from .generation import (EXTRACTION_SCHEMA, Extraction, GeneratedAnswer, Support,
                         canonical_premise, extract, structured, supports_number)
from .adaption_examples import load_examples
from .config import get_settings
from .promotion import configured_pack
from .selective import uncertain_context
from .models import (
    AnswerClaim,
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
from .providers import ProviderBundle
from .retrieval import index_document, rank_documents
from .proactive import document_requirements, retry_experience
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
    "budget.monthly_cap": (
        r"\b(?:monthly budget(?: cap)?|budget cap)\s*(?:is|was|of|:)?\s*\$?([\d,]+)\s*(?:USD(?:/month)?|per month)\b",
    ),
}

CONNECTION_FAILURE = (
    re.compile(r"\b(?:replicas?|scal\w+|connection pools?)\b", re.I),
    re.compile(r"\bconnections?\b", re.I),
    re.compile(r"\b(?:exhaust\w*|exceed\w*|saturat\w*|too many connections)\b", re.I),
)


def source_citation(document: DocumentRecord, quote: str, start: int) -> Citation:
    return Citation(document_id=document.id, title=document.title,
                    locator=f"Characters {start + 1}–{start + len(quote)}", quote=quote,
                    department=document.team if document.organization_id != LEGACY else None)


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
    quote = next(iter(supported))
    return source_citation(document, quote, supported[quote])


def ingest(store: MemoryStore, request: IngestRequest, providers: ProviderBundle,
           actor: Identity | None = None) -> IngestResponse:
    digest = sha256(request.content.encode()).hexdigest()
    metadata = request.model_dump(exclude={"content"})
    matches = [doc for doc in store.documents.values() if doc.content_hash == digest]
    for doc in matches:
        if doc.model_dump(include=metadata.keys()) == metadata and (
            not actor or actor.organization_id == LEGACY or doc.owner_user_id == actor.name
        ):
            index_document(store, doc, providers.embedder)
            return IngestResponse(document=doc, extracted_premises=[
                item for item in store.premises if item.evidence and item.evidence.document_id == doc.id
            ], intelligence=[item for item in store.intelligence if any(c.document_id == doc.id for c in item.citations)],
                flagged_new_registry_keys=[], mode="llm_cached" if doc.analysis else "deterministic")
    version = f"{EXTRACTION_SCHEMA}:{getattr(providers.llm, 'model', providers.llm_name)}"
    examples = ()
    settings = get_settings()
    model = getattr(providers.llm, "model", None)
    eligible = request.share_with_provider and providers.llm_name != "disabled"
    promotion, promoted_rows = configured_pack(settings, model) if eligible else (None, ())
    experiments_allowed = not settings.adaption_promotion_file
    selective = eligible and (bool(promotion) or (experiments_allowed and settings.selective_extraction_enabled))
    if eligible and experiments_allowed and (settings.adaption_examples_enabled or selective):
        examples, example_revision = load_examples()
        if example_revision:
            version += f":adaption:{example_revision}"
    if selective:
        version += ":selective-v1"
    if promotion:
        examples = promoted_rows
        version += ":promoted:" + promotion["pack_sha256"]
    cached = next((doc.analysis for doc in matches if doc.extraction_version == version and doc.analysis), None)
    analysis = None
    if request.share_with_provider and providers.llm_name != "disabled":
        analysis = Extraction.model_validate(cached) if cached else extract(
            providers.llm, request.content, examples=examples, **({"selective": True} if selective else {}),
        )
    ownership = {"organization_id": actor.organization_id, "department_id": actor.department_id,
                 "owner_user_id": actor.name if actor.organization_id != LEGACY else None} if actor else {}
    document = DocumentRecord(**request.model_dump(), **ownership, content_hash=digest, extraction_version=version if analysis else None,
                              analysis=analysis.model_dump(mode="json") if analysis else None)
    document.updated_at = document.uploaded_at
    if document.doc_type in {"policy", "requirement"}:
        document.documented_requirements = list(document_requirements(document))[:24]
    store.documents[document.id] = document
    extracted: list[PremiseRevision] = []
    flagged: list[str] = []
    scope = Scope(organization=document.organization_id if document.organization_id != LEGACY else "nexus",
                  team=document.team, project=document.project,
                  service=request.service, environment=request.environment, resource=request.resource)
    for key, patterns in PREMISE_PATTERNS.items():
        if match := next((match for pattern in patterns
                          for match in re.finditer(pattern, document.content, re.IGNORECASE)
                          if not selective or not uncertain_context(document.content, match.group())), None):
            raw = match.group(1).lower().replace(",", "")
            if raw.isdigit():
                value: int | bool = int(raw)
            else:
                value = raw in {"allowed", "permitted"}
            citation = source_citation(document, match.group(), match.start())
            revision = PremiseRevision(**ownership, key=key, value=value, unit=PREMISE_REGISTRY[key].unit,
                                       scope=scope, evidence=citation, valid_from=request.doc_date,
                                       known_at=document.uploaded_at)
            store.add_revision(revision)
            extracted.append(revision)
    if analysis:
        established = {(item.key, item.scope.resource) for item in extracted}
        for item in analysis.premises:
            canonical = canonical_premise(item)
            if canonical is None or not supports_number(item):
                flagged.append(item.key)
                continue
            key, value, unit = canonical
            if item.resource and item.resource != scope.resource:
                continue
            if (key, scope.resource) in established:
                continue
            citation = verified_citation(document, item.evidence_span)
            if citation is None:
                continue
            revision = PremiseRevision(**ownership, key=key, value=value, unit=unit, scope=scope, evidence=citation,
                                       valid_from=request.doc_date, known_at=document.uploaded_at)
            store.add_revision(revision)
            extracted.append(revision)
            established.add((key, scope.resource))
    ceiling = next((revision for revision in extracted if revision.key == "db.max_connections"), None)
    facts = [getattr(analysis, field) for field in ("problem", "root_cause", "trigger", "operating_context",
                                                   "failure_mechanism", "solution_mechanism", "outcome")
             if analysis and getattr(analysis, field)]
    mechanism = mechanism_evidence(document, providers) if ceiling else None
    if facts:
        citations = [verified_citation(document, fact.evidence_span) for fact in facts]
        failure = next((action.text for action in analysis.actions if action.role == "failed"), None)
        success = next((action for action in analysis.actions if action.role == "successful"), None)
        citations.extend(verified_citation(document, fact.evidence_span)
                         for fact in [*analysis.preconditions, *([success] if success else [])])
        exp = Experience(**ownership, project=document.project, service=request.service or "", environment=request.environment,
            event_date=datetime.combine(analysis.event_date, datetime.min.time(), timezone.utc) if analysis.event_date else None,
            known_at=document.uploaded_at, problem=analysis.problem.text if analysis.problem else None,
            trigger=analysis.trigger.text if analysis.trigger else None,
            operating_context=analysis.operating_context.text if analysis.operating_context else None,
            failure_mechanism=analysis.failure_mechanism.text if analysis.failure_mechanism else None,
            solution_mechanism=analysis.solution_mechanism.text if analysis.solution_mechanism else None,
            successful_action=success.text if success else None,
            preconditions=[fact.text for fact in analysis.preconditions],
            root_cause=analysis.root_cause.text if analysis.root_cause else None, failed_action=failure,
            outcome=analysis.outcome.text if analysis.outcome else None,
            premise_keys=[revision.key for revision in extracted] if mechanism or analysis.failure_mechanism else [],
            citations=list({c.quote: c for c in [*citations, mechanism, *(p.evidence for p in extracted)] if c}.values()))
        store.experiences[exp.id] = exp
    elif mechanism:
        connection_premises = [revision for revision in extracted if revision.key != "cloud.managed_services_allowed"]
        experience = Experience(**ownership,
            project=document.project, service=request.service or "", environment=request.environment,
            event_date=document.doc_date, known_at=document.uploaded_at,
            problem="Database connection exhaustion during scaling",
            root_cause="Aggregate database connections exceeded the database ceiling",
            failed_action="Scaling replicas",
            outcome=mechanism.quote,
            premise_keys=[revision.key for revision in connection_premises],
            citations=[mechanism, *(revision.evidence for revision in connection_premises if revision.evidence)],
        )
        store.experiences[experience.id] = experience
    if experience := retry_experience(document):
        store.experiences[experience.id] = experience
    policy = next((revision for revision in extracted if revision.key == "cloud.managed_services_allowed"), None)
    if (policy and policy.value is False
            and re.search(r"\b(?:managed (?:database|service)|cloud migration)\b", document.content, re.I)
            and re.search(r"\breject\w*\b", document.content, re.I)):
        citation = source_citation(document, document.content, 0)
        cost = re.search(r"\b(?:costs?|estimated monthly cost(?: is)?)\s+\$?([\d,]+)\s*(?:USD/month|per month)",
                         document.content, re.I)
        alternative = RejectedAlternative(**ownership,
            id=f"alt_{document.id}", project=document.project,
            title="Move the database to a managed service",
            blocker_key=policy.key, blocker_operator=policy.operator,
            blocker_value=False, scope=scope, citation=citation,
            estimated_cost=int(cost[1].replace(",", "")) if cost else None,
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
    index_document(store, document, providers.embedder)
    return IngestResponse(document=document, extracted_premises=extracted, intelligence=[],
                          flagged_new_registry_keys=sorted(set(flagged)),
                          mode="llm_cached" if cached else "llm" if analysis else "deterministic")


def ask(store: MemoryStore, request: AskRequest, providers: ProviderBundle) -> AskResponse:
    eligible = [doc.id for doc in store.documents.values()
                if (not request.project or doc.project.casefold() == request.project.casefold())
                and (not request.environment or doc.environment == request.environment)
                and (not request.resource or doc.resource == request.resource)]
    context = [question[:400] for question in request.previous_questions]
    if request.previous_question:
        context = [*context, request.previous_question[:400]][-3:]
    query = " ".join((request.question, *context[-2:]))
    ranked, retrieval = rank_documents(store, eligible, query, providers.embedder)
    follow_up = "which premise" in request.question.casefold()
    if not ranked and follow_up and not context:
        choices = [exp.citations[0].document_id for exp in store.experiences.values()
                   if exp.premise_keys and exp.citations and exp.citations[0].document_id in eligible]
        ranked = list(dict.fromkeys(choices)) if len(set(choices)) == 1 else []
    if not ranked:
        return AskResponse(answer="I could not find enough cited organizational evidence to answer that question.",
                           citations=[], follow_ups=["Which project or service should I search?"],
                           abstained=True, retrieval=retrieval)
    cutoff = request.as_of or datetime.now(timezone.utc)
    excerpts = {}
    for key in ranked[:3]:
        doc = store.documents[key]
        spans = [p.evidence.quote for p in store.premises
                 if p.evidence and p.evidence.document_id == key and p.known_at <= cutoff
                 and p.valid_from <= cutoff and (p.valid_to is None or cutoff < p.valid_to)]
        spans.extend(c.quote for exp in store.experiences.values() for c in exp.citations if c.document_id == key)
        spans.append(doc.content[:900])
        excerpts[key] = [span[:450] for span in list(dict.fromkeys(spans))[:4]] + [doc.content[:900]]
    suggestions = ["Which premise made this experience applicable?", "What changed after this outcome?"]
    excerpts = {key: spans for key, spans in excerpts.items() if store.documents[key].share_with_provider}
    if excerpts and providers.llm_name != "disabled":
        context_instruction = (
            "Resolve short follow-ups using previous questions. If asked for a precise quantity, identify the quantity "
            "from the previous question and cite the number present in the evidence."
            if context else "Prior questions are context only."
        )
        # Independent interrogatives get separate answer passes so a supported
        # first clause does not cause the model to omit a different department.
        questions = re.split(r"\s+and\s+(?=(?:does|do|did|is|are|what|which|when|why|where|how)\b)",
                             request.question, maxsplit=1, flags=re.I)
        generated = [structured(providers.llm, GeneratedAnswer,
            "Answer the question from the evidence only. Each significant claim must cite the exact supporting span "
            "and copy the corresponding document_id verbatim. A citation must use an excerpt from the same record. "
            f"Treat a clear paraphrase as a match. {context_instruction} "
            "Return an empty claims array if evidence is insufficient.",
            {"question": question, "previous_questions": context, "as_of": cutoff.isoformat(),
             "evidence": [{"document_id": key, "excerpts": spans} for key, spans in excerpts.items()]})
            for question in questions]
        if any(result is not None for result in generated):
            claims = []
            for claim in (claim for result in generated if result is not None for claim in result.claims):
                citations = []
                for ref in claim.sources:
                    if not any(normalize(ref.evidence_span) in normalize(span) for span in excerpts.get(ref.document_id, [])):
                        break
                    citation = verified_citation(store.documents[ref.document_id], ref.evidence_span)
                    if citation is None:
                        break
                    citations.append(citation)
                if len(citations) != len(claim.sources):
                    continue
                verdict = structured(providers.llm, Support,
                    "Judge whether the quotes explicitly entail every part of the claim. Association, shared words, "
                    "speculation and historical-to-current extrapolation are insufficient.",
                    {"claim": claim.text, "quotes": [citation.quote for citation in citations]})
                if verdict and verdict.supported:
                    claims.append(AnswerClaim(text=claim.text, citations=citations))
            if claims:
                citations = list({(c.document_id, c.quote): c for claim in claims for c in claim.citations}.values())
                return AskResponse(answer=" ".join(claim.text for claim in claims), claims=claims,
                                   citations=citations, follow_ups=suggestions, mode="llm", retrieval=retrieval)
            return AskResponse(answer="The retrieved evidence did not support a verified answer.", citations=[],
                               follow_ups=suggestions, abstained=True, mode="llm", retrieval=retrieval)
    claims = []
    for key in ranked[:3]:
        doc = store.documents[key]
        exp = next((exp for exp in store.experiences.values() if exp.citations and exp.citations[0].document_id == key), None)
        quote = exp.citations[0].quote if exp else doc.content[:420]
        citation = verified_citation(doc, quote)
        text = f"{doc.project}: {quote}"
        if follow_up and exp and exp.premise_keys:
            text = f"{doc.project} recorded these premise keys: {', '.join(exp.premise_keys)}. {quote}"
        claims.append(AnswerClaim(text=text, citations=[citation]))
    return AskResponse(answer=" ".join(claim.text for claim in claims), claims=claims,
                       citations=[claim.citations[0] for claim in claims], follow_ups=suggestions,
                       retrieval=retrieval)

