"""Evidence-bound proposal alerts over the same authorized memory as Guard."""

import re
from hashlib import sha256

from .evidence import normalize, verified_citation
from .models import DocumentedRequirement, Experience, IntelligenceItem, now_utc
from .providers import LocalHashEmbedder
from .retrieval import rank_documents, tokens


RETRY = re.compile(r"\b(?:retr(?:y|ies|ied|ying)|replay(?:ed|ing)?|redeliver\w*|repeated execution)\b", re.I)
DUPLICATION = re.compile(r"\b(?:duplicat\w*|twice|non[- ]idempotent)\b", re.I)
IDEMPOTENCY = re.compile(r"\bidempotency keys?\b", re.I)
FAILURE = re.compile(r"\b(?:caused|created|produced|resulted in|led to)\b", re.I)
SUCCESS = re.compile(r"\b(?:prevented|eliminated|resolved|stopped)\b", re.I)
CONDITIONAL = re.compile(r"\b(?:may|might|could|would|should|never|not|if|without)\b", re.I)
REQUIREMENT = re.compile(
    r"^\s*(?:for|before) (?P<scope>[^,:.!?]{4,120})[:,]\s*(?P<topic>[^.!?]{4,120}?) "
    r"(?:is mandatory|is required|must be (?:completed|performed|approved|documented))\b", re.I,
)


def statements(text):
    return (match.group().strip() for match in re.finditer(r"[^.!?\r\n]+[.!?]?", text))


def retry_experience(document):
    """Recognize explicit retry outcomes when no extraction provider is available."""
    failure = solution = None
    for line in statements(document.content):
        if CONDITIONAL.search(line) or not RETRY.search(line) or not DUPLICATION.search(line):
            continue
        if IDEMPOTENCY.search(line) and SUCCESS.search(line):
            solution = line
        elif FAILURE.search(line):
            failure = line
    if not (failure or solution):
        return None
    preconditions = [line.partition(":")[2].strip() for line in statements(document.content)
                     if line.casefold().startswith("precondition:") and line.partition(":")[2].strip()]
    return Experience(
        organization_id=document.organization_id, department_id=document.department_id,
        owner_user_id=document.owner_user_id, project=document.project, service=document.service or "",
        environment=document.environment, event_date=document.doc_date, known_at=document.uploaded_at,
        problem=failure or solution, root_cause=None, failed_action=failure, outcome=solution or failure,
        trigger="Retries", operating_context=document.environment,
        failure_mechanism="Repeated execution of non-idempotent operations" if failure else None,
        solution_mechanism="Idempotency keys guard repeated execution" if solution else None,
        successful_action=solution, preconditions=preconditions, premise_keys=[],
        citations=[verified_citation(document, quote) for quote in (failure, solution, *preconditions) if quote],
    )


def document_requirements(document):
    # Use the exact mandatory statement for both model-extracted and offline requirements.
    extracted = [fact["evidence_span"] for fact in (document.analysis or {}).get("requirements", [])]
    for line in dict.fromkeys([*extracted, *statements(document.content)]):
        match = REQUIREMENT.match(line)
        if match and (citation := verified_citation(document, line)):
            yield DocumentedRequirement(applicable_activity=match["scope"],
                                        consideration=match["topic"], citation=citation)


def retry_proposed(text):
    return any(RETRY.search(line) and not re.search(
        r"\b(?:no|never|disable\w*|avoid\w*|without|not)\b.{0,40}" + RETRY.pattern,
        line, re.I,
    ) for line in statements(text))


def prerequisite_status(text, condition):
    wanted = normalize(condition).rstrip(".").casefold()
    lines = [normalize(line).rstrip(".").casefold() for line in statements(text)]
    if any(wanted in line and re.search(r"\b(?:no|cannot|without|not|unavailable)\b", line) for line in lines):
        return "Incompatible"
    if wanted in lines or f"precondition: {wanted}" in lines:
        return "Documented"
    return "Unknown"


def save_alert(store, actor, mechanism, trigger, *, title, detail, citations, affected_ids, **fields):
    citations = list({(c.document_id, c.quote): c for c in citations}.values())
    if not citations:
        return None
    fingerprint = sha256(repr((actor.organization_id, actor.name, mechanism, trigger, affected_ids,
                               sorted((c.document_id, c.quote) for c in citations))).encode()).hexdigest()
    existing = next((item for item in store.intelligence if item.fingerprint == fingerprint), None)
    if existing:
        return existing
    item = IntelligenceItem(
        organization_id=actor.organization_id, owner_user_id=actor.name, department_id=actor.department_id,
        mechanism=mechanism, title=title, detail=detail, citations=citations, affected_ids=affected_ids,
        fingerprint=fingerprint, source_department=citations[0].department,
        target_department=fields.pop("target_department", None) or (actor.profile or {}).get("department_name"),
        **fields,
    )
    store.intelligence.append(item)
    return item


def proposal_brief(store, actor, request, providers, evaluation=None, source=None):
    cutoff = min(request.as_of or now_utc(), now_utc())
    trigger = (request.project, request.service, request.environment, request.resource,
               normalize(request.text), source.id if source else None)
    embedder = LocalHashEmbedder() if source and not source.share_with_provider else providers.embedder
    trigger_document = source.id if source else None
    trigger_fields = {"trigger_document_id": trigger_document, "trigger_excerpt": request.text[:450]}
    grounded = {}
    for exp in store.experiences.values():
        if not exp.citations or exp.known_at > cutoff or (exp.event_date and exp.event_date > cutoff):
            continue
        key = exp.citations[0].document_id
        if key != (source.id if source else None):
            grounded.setdefault(key, []).append(exp)
    retry = retry_proposed(request.text)
    protected = bool(IDEMPOTENCY.search(request.text)) and not any(
        IDEMPOTENCY.search(line) and CONDITIONAL.search(line) for line in statements(request.text)
    )
    items = []
    for mechanism in ("ANTIBODY", "BRIDGE"):
        if retry and protected:
            continue
        is_bridge = mechanism == "BRIDGE"
        candidates = [key for key, experiences in grounded.items() if any(
            exp.solution_mechanism and exp.successful_action if is_bridge else exp.failure_mechanism
            for exp in experiences
        ) and (not is_bridge or store.documents[key].project.casefold() != request.project.casefold())]
        ranked, retrieval = rank_documents(store, candidates, request.text[:3000], embedder,
                                           representations=("mechanism",) if is_bridge else ("problem", "action", "mechanism"),
                                           semantic_only=True)
        semantic = set(ranked)
        ordered = [*ranked, *sorted(set(candidates) - semantic)]
        if is_bridge:
            ordered.sort(key=lambda key: store.documents[key].department_id == actor.department_id)
        for key in ordered:
            doc = store.documents[key]
            if doc.environment and doc.environment != request.environment and mechanism == "ANTIBODY":
                continue
            for exp in grounded[key]:
                mechanism_text = exp.solution_mechanism if is_bridge else exp.failure_mechanism
                action = exp.successful_action if is_bridge else exp.failed_action
                if not mechanism_text or (is_bridge and not action):
                    continue
                mechanism_context = " ".join(filter(None, (mechanism_text, exp.problem, action)))
                known_retry = retry and bool(RETRY.search(mechanism_context) and DUPLICATION.search(mechanism_context))
                shared = tokens(request.text) & tokens(mechanism_context)
                matched = known_retry or len(shared) >= 3 or key in semantic
                if not matched:
                    continue
                applicability = [f"{prerequisite_status(request.text, condition)} — {condition}" for condition in exp.preconditions]
                if doc.environment and doc.environment != request.environment:
                    applicability.append(f"Different environments: {doc.environment} and {request.environment}")
                if not applicability:
                    applicability.append("No transfer prerequisites are documented; verify the current operating conditions.")
                detail = (f"The proposal and the historical record involve repeated execution. {mechanism_text}."
                          if known_retry else f"The proposal matches the documented mechanism: {mechanism_text}.")
                if is_bridge:
                    detail += f" Historical action: {action}"
                items.append(save_alert(
                    store, actor, mechanism, trigger, citations=exp.citations, affected_ids=[exp.id],
                    title="Investigate a prior solution" if is_bridge else "A historical failure may recur",
                    detail=detail, applicability=applicability,
                    recommendation=("Check prerequisites and test transfer before adoption."
                                    if is_bridge else "Verify whether the proposal prevents the historical failure."),
                    retrieval=retrieval if key in semantic and not known_retry and len(shared) < 3 else "deterministic",
                    severity="review" if is_bridge else "warning", personal=True,
                    prediction_model=getattr(embedder, "model", None) if key in semantic and not known_retry and len(shared) < 3 else None,
                    **trigger_fields,
                ))
                break
            else:
                continue
            break
    if (evaluation and evaluation.citations and (evaluation.verdict in {"BLOCK", "VERIFY"} or evaluation.advisory)
            and not any(item.mechanism == "ANTIBODY" for item in items)):
        items.append(save_alert(
            store, actor, "ANTIBODY", trigger, title="Review a historical Guard precedent",
            detail=evaluation.advisory or evaluation.summary, citations=evaluation.citations, affected_ids=evaluation.matched_experience_ids,
            recommendation=(evaluation.questions[0].prompt if evaluation.questions else evaluation.advisory_question)
            or "Review the applicable Guard checks.",
            severity="warning", retrieval=evaluation.retrieval or "deterministic", personal=True, **trigger_fields,
            prediction_model=getattr(providers.llm, "model", None) if evaluation.advisory else None,
        ))
    stop_words = {"a", "an", "of", "to", "in", "our", "new"}
    proposal_terms = tokens(request.text) - stop_words
    for doc in sorted(store.documents.values(), key=lambda item: (item.doc_date, item.id), reverse=True):
        if (source and doc.id == source.id) or doc.doc_type not in {"policy", "requirement"}:
            continue
        for requirement in doc.documented_requirements or document_requirements(doc):
            scope, topic, citation = requirement.applicable_activity, requirement.consideration, requirement.citation
            if not verified_citation(doc, citation.quote):
                continue
            scope_terms = tokens(scope) - stop_words
            topic_terms = tokens(topic) - stop_words - {"assessment", "review", "check"}
            if not scope_terms or not scope_terms <= proposal_terms or not topic_terms or topic_terms <= proposal_terms:
                continue
            items.append(save_alert(
                store, actor, "BLINDSPOT", trigger, title=f"Check {topic.strip()}",
                detail="The historical requirement applies to the documented activity. The proposal does not mention the consideration.",
                citations=[citation], affected_ids=[doc.id], applicability=[scope],
                recommendation="Confirm applicability and record how the proposal addresses the requirement.",
                retrieval="deterministic", personal=True, **trigger_fields,
            ))
            return items
    return items
