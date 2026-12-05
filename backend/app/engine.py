from __future__ import annotations

import re
from datetime import datetime, timezone

from .models import (
    Citation,
    EvaluateRequest,
    Evaluation,
    IntelligenceItem,
    PremiseAnswer,
    PremiseRevision,
    Question,
    RuleCheck,
    Scope,
    Verdict,
)
from .store import MemoryStore
from .registry import PREMISE_REGISTRY


CONNECTION_CEILING = "db.max_connections"


def request_scope(request: EvaluateRequest, organization: str = "nexus") -> Scope:
    return Scope(organization=organization, project=request.project, service=request.service,
                 environment=request.environment, resource=request.resource)


def extract_numbers(request: EvaluateRequest) -> dict[str, float | int | None]:
    values = request.premises.model_dump()
    patterns = {
        "replica_count": r"(?:scale|increase|run|to)\s+(\d+)\s+replicas?",
        "connections_per_replica": r"(\d+)\s+connections?\s+per\s+replica",
        "request_rate": r"([\d,.]+)\s+requests?\s+per\s+minute",
        "rate_limit": r"(?:limit|ceiling)\s+(?:is\s+)?([\d,.]+)\s+requests?\s+per\s+minute",
        "monthly_cost": r"(?:cost|spend)\s+(?:of\s+)?\$?([\d,.]+)\s*(?:per\s+month|monthly)",
        "budget_cap": r"(?:budget|cap)\s+(?:of\s+|is\s+)?\$?([\d,.]+)\s*(?:per\s+month|monthly)?",
    }
    lowered = request.text.lower()
    for key, pattern in patterns.items():
        if values[key] is None and (match := re.search(pattern, lowered)):
            raw = match.group(1).replace(",", "")
            try:
                values[key] = int(raw) if raw.isdigit() else float(raw)
            except ValueError:
                continue
    return values


class ReasoningEngine:
    def __init__(self, store: MemoryStore, providers=None) -> None:
        self.store = store
        self.providers = providers

    def evaluate(
        self, request: EvaluateRequest, previous: Evaluation | None = None, *, record: bool = True,
        draft_answers: dict[str, PremiseRevision] | None = None,
    ) -> Evaluation:
        values = extract_numbers(request)
        mode = "deterministic"
        actions: list[str] = []
        assumptions: list[str] = []
        advisory = advisory_question = retrieval = None
        if self.providers and self.providers.llm_name != "disabled":
            from .evidence import normalize
            from .generation import DraftInterpretation, canonical_premise, structured, supports_number

            interpretation = structured(self.providers.llm, DraftInterpretation,
                "Extract proposed actions, explicit assumptions, missing information and explicit quantities from the draft. "
                "Quote complete exact evidence spans for actions and assumptions. Use db.max_connections only for a "
                "database ceiling, service.replica_count, service.connections_per_replica, api.expected_request_rate, "
                "api.rate_limit, project.estimated_cost, or project.budget_cap. Quote the quantity and its unit. "
                "Do not infer unstated values, decisions or thresholds.",
                {"draft": request.text[:6000]})
            fields = {"service.replica_count": "replica_count", "service.connections_per_replica": "connections_per_replica",
                      "workload.request_rate": "request_rate", "api.rate_limit": "rate_limit",
                      "proposal.monthly_cost": "monthly_cost", "budget.monthly_cap": "budget_cap"}
            if interpretation:
                actions = [item.evidence_span for item in interpretation.actions
                           if normalize(item.evidence_span) and normalize(item.evidence_span) in normalize(request.text)]
                assumptions = [item.evidence_span for item in interpretation.assumptions
                               if normalize(item.evidence_span) and normalize(item.evidence_span) in normalize(request.text)]
                advisory_question = next((item for item in interpretation.missing_information if item.strip()), None)
                if actions or assumptions or advisory_question:
                    mode = "llm_assisted"
                for item in interpretation.premises:
                    canonical = canonical_premise(item)
                    if not canonical or not supports_number(item) or not normalize(item.evidence_span) in normalize(request.text):
                        continue
                    key, value, _ = canonical
                    field = fields.get(key)
                    if field and values[field] is None and item.resource in (None, request.resource):
                        values[field] = value
                        mode = "llm_assisted"
        draft_answers = draft_answers or {}
        scope = request_scope(request, "nexus" if self.store.organization_id == "legacy-demo" else self.store.organization_id)
        as_of = request.as_of or datetime.now(timezone.utc)
        checks: list[RuleCheck] = []
        questions: list[Question] = []
        citations: list[Citation] = []
        matched: list[str] = []
        blocking = False
        comparable = False
        premise_changed = False
        history_context = ""

        replicas = values["replica_count"]
        per_replica = values["connections_per_replica"]
        if replicas is not None or per_replica is not None:
            comparable = True
            for key, current in (("service.replica_count", replicas), ("service.connections_per_replica", per_replica)):
                if current is not None:
                    continue
                proposal = draft_answers.get(key)
                if proposal and proposal.known_at <= as_of and proposal.valid_from <= as_of:
                    if key == "service.replica_count":
                        replicas = proposal.value
                    else:
                        per_replica = proposal.value
                else:
                    questions.append(Question(premise_key=key, prompt=f"What {PREMISE_REGISTRY[key].description.lower()} does this draft use?",
                                              expected_unit=PREMISE_REGISTRY[key].unit))
        if replicas is not None and per_replica is not None:
            comparable = True
            experience = self.store.find_experience(CONNECTION_CEILING, request.service, as_of)
            if self.providers and self.providers.embedding_name in {"openai_compatible", "ollama"}:
                from .retrieval import rank_documents

                candidates = {exp.citations[0].document_id: exp for exp in self.store.experiences.values()
                              if exp.citations and CONNECTION_CEILING in exp.premise_keys
                              and exp.service.casefold() == request.service.casefold()
                              and exp.environment in (None, request.environment)
                              and exp.known_at <= as_of and (exp.event_date is None or exp.event_date <= as_of)}
                ranked, retrieval = rank_documents(self.store, candidates, request.text[:3000], self.providers.embedder)
                if ranked:
                    experience = candidates[ranked[0]]
            historical = None
            if experience:
                citations.extend(experience.citations)
                matched.append(experience.id)
                historical = next((
                    revision for revision in reversed(self.store.premise_history(CONNECTION_CEILING))
                    if revision.scope.project == experience.project
                    and revision.evidence in experience.citations
                    and revision.known_at <= experience.known_at
                    and experience.event_date is not None and revision.valid_from <= experience.event_date
                    and (revision.valid_to is None or experience.event_date < revision.valid_to)
                ), None)
                history_context = f" {experience.project} precedent was retrieved."
                if experience.service.casefold() != request.service.casefold() or experience.environment not in (None, request.environment):
                    history_context += " Its resource context differs from this draft."
                if historical:
                    history_context += f" Its ceiling at the time was {historical.value} {historical.unit}."
            limit = self.store.latest_revision(CONNECTION_CEILING, scope, known_at=as_of, valid_at=as_of, exact_resource=True)
            assertion = draft_answers.get(CONNECTION_CEILING)
            if assertion and assertion.known_at <= as_of and assertion.valid_from <= as_of:
                if limit is None or limit.value == assertion.value:
                    limit = assertion
                else:
                    limit = None
            demand = int(replicas) * int(per_replica)
            if limit is None:
                checks.append(RuleCheck(family="connections", expression="replicas x connections_per_replica <= db.max_connections", observed=f"{replicas} x {per_replica} = {demand}", passed=None))
                questions.append(Question(premise_key=CONNECTION_CEILING, prompt="What is the current database connection ceiling for this service and environment?", expected_unit=PREMISE_REGISTRY[CONNECTION_CEILING].unit))
            else:
                ceiling = float(limit.value)
                passed = demand <= ceiling
                blocking = not passed
                checks.append(RuleCheck(family="connections", expression="replicas x connections_per_replica <= db.max_connections", observed=f"{replicas} x {per_replica} = {demand} connections", threshold=f"{limit.value} {limit.unit or ''}".strip(), passed=passed))
                if limit.evidence:
                    citations.append(limit.evidence)
                if (previous and historical and historical.value != limit.value
                        and experience.id in previous.matched_experience_ids):
                    premise_changed = True

        for family, left_key, right_key, expression, left_label, right_label in (
            ("rate_limit", "request_rate", "rate_limit", "workload.request_rate <= api.rate_limit", "request rate", "rate limit"),
            ("budget", "monthly_cost", "budget_cap", "proposal.monthly_cost <= budget.monthly_cap", "monthly cost", "budget cap"),
        ):
            left, right = values[left_key], values[right_key]
            if left is not None or right is not None:
                for side, key in enumerate(expression.split(" <= ")):
                    assertion = draft_answers.get(key)
                    if assertion and assertion.known_at <= as_of and assertion.valid_from <= as_of:
                        if side == 0 and left is None:
                            left = assertion.value
                        if side == 1 and right is None:
                            right = assertion.value
                    revision = self.store.latest_revision(key, scope, known_at=as_of, valid_at=as_of, exact_resource=True)
                    if revision and ((side == 0 and left is None) or (side == 1 and right is None)):
                        if side == 0:
                            left = revision.value
                        else:
                            right = revision.value
                        if revision.evidence:
                            citations.append(revision.evidence)
                    elif revision and side == 1 and right != revision.value:
                        right = None
                        if revision.evidence:
                            citations.append(revision.evidence)
                comparable = True
                if left is None or right is None:
                    missing = left_label if left is None else right_label
                    questions.append(Question(premise_key=expression.split(" <= ")[0 if left is None else 1], prompt=f"What is the current {missing}?"))
                    checks.append(RuleCheck(family=family, expression=expression, observed="incomplete", passed=None))
                else:
                    passed = float(left) <= float(right)
                    blocking = blocking or not passed
                    checks.append(RuleCheck(family=family, expression=expression, observed=str(left), threshold=str(right), passed=passed))

        if self.providers and self.providers.llm_name != "disabled":
            from .evidence import normalize, verified_citation
            from .generation import GuardAdvisory, Support, structured
            from .retrieval import rank_documents

            candidates = {doc.id: doc for doc in self.store.documents.values()
                          if doc.share_with_provider and doc.doc_date <= as_of and doc.uploaded_at <= as_of
                          and doc.environment in (None, request.environment)
                          and doc.analysis and (doc.analysis.get("failure_mechanism") or doc.analysis.get("problem"))}
            ranked, provider_retrieval = rank_documents(self.store, candidates, request.text[:3000], self.providers.embedder)
            excerpts = {key: candidates[key].content[:1400] for key in ranked[:2]}
            if excerpts:
                retrieval = provider_retrieval
                result = structured(self.providers.llm, GuardAdvisory,
                    "Select one relevant historical failure mechanism, if any. State what happened historically. "
                    "Cite an exact source quote and document ID. Propose a short question about what the current draft "
                    "should verify. Do not predict failure, give a verdict or invent facts about the draft.",
                    {"draft": request.text[:3500], "evidence": excerpts})
                if result and result.precedent:
                    precedent = result.precedent
                    sources = [verified_citation(candidates[ref.document_id], ref.evidence_span)
                               for ref in precedent.sources if ref.document_id in excerpts
                               and normalize(ref.evidence_span) in normalize(excerpts[ref.document_id])]
                    if all(sources) and len(sources) == len(precedent.sources):
                        support = structured(self.providers.llm, Support,
                            "Are all historical facts in the claim explicitly supported by the quotes?",
                            {"claim": precedent.text, "quotes": [source.quote for source in sources]})
                        if support and support.supported:
                            advisory = precedent.text
                            advisory_question = result.question or advisory_question
                            citations.extend(sources)
                            mode = "llm_assisted"
        citations = list({(c.document_id, c.locator, c.quote): c for c in citations}.values())
        if not comparable:
            verdict, summary = Verdict.SILENT, "No supported risk rule matched this draft."
        elif questions:
            verdict, summary = Verdict.VERIFY, "A current premise needs evidence before a safe verdict."
        elif blocking:
            verdict, summary = Verdict.BLOCK, "At least one deterministic capacity or policy constraint is violated."
        elif premise_changed:
            verdict, summary = Verdict.PREMISE_CHANGED, "The earlier premise has changed; the historical warning is retained as context but no longer blocks this proposal."
        else:
            verdict, summary = Verdict.CLEAR, "The evaluated constraints pass under the current premises."
        evaluation = Evaluation(request=request, verdict=verdict, summary=summary + history_context, checks=checks,
                                questions=questions, citations=citations, matched_experience_ids=matched, mode=mode,
                                proposed_actions=actions, assumptions=assumptions, advisory=advisory,
                                advisory_question=advisory_question, retrieval=retrieval)
        if record:
            self.store.evaluations[evaluation.id] = evaluation
        return evaluation

    def answer(self, evaluation: Evaluation, answer: PremiseAnswer) -> Evaluation:
        scope = request_scope(evaluation.request, "nexus" if self.store.organization_id == "legacy-demo" else self.store.organization_id)
        known_at = datetime.now(timezone.utc)
        prior = evaluation.draft_answers.get(answer.key)
        revision = PremiseRevision(
            key=answer.key,
            value=answer.value,
            unit=answer.unit,
            scope=scope,
            evidence=answer.evidence,
            valid_from=answer.effective_at,
            known_at=known_at,
            supersedes_id=prior.id if prior else None,
            is_registry_key=answer.key in PREMISE_REGISTRY,
            organization_id=evaluation.organization_id,
            department_id=evaluation.department_id,
            owner_user_id=evaluation.owner_user_id,
        )
        selected = prior if prior and prior.valid_from > revision.valid_from else revision
        answers = {**evaluation.draft_answers, answer.key: selected}
        updated = self.evaluate(evaluation.request, previous=evaluation, draft_answers=answers)
        updated.owner = evaluation.owner
        updated.organization_id = evaluation.organization_id
        updated.department_id = evaluation.department_id
        updated.owner_user_id = evaluation.owner_user_id
        updated.draft_answers = answers
        updated.answer_provenance = "verified_document" if selected.evidence else "user_assertion"
        updated.answered_revision_id = revision.id
        if (prior and prior.value != revision.value and revision.valid_from <= known_at and updated.request.as_of is None
                and updated.verdict == Verdict.CLEAR
                and selected == revision):
            updated.verdict = Verdict.PREMISE_CHANGED
            updated.summary = "The current scoped premise changed and all applicable checks now pass. " + updated.summary
        self.store.evaluations[updated.id] = updated
        return updated

    def activation_for_revision(self, revision: PremiseRevision) -> list[IntelligenceItem]:
        items: list[IntelligenceItem] = []
        for alternative in self.store.alternatives.values():
            if alternative.blocker_key == revision.key and alternative.scope.compatible_with(revision.scope) and revision.value != alternative.blocker_value:
                items.append(IntelligenceItem(
                    mechanism="REWIND",
                    verdict=Verdict.VERIFY,
                    title=f"Reconsider: {alternative.title}",
                    detail="The documented blocker has changed. Revalidate the alternative's remaining prerequisites before adoption.",
                    citations=[alternative.citation] + ([revision.evidence] if revision.evidence else []),
                    affected_ids=[alternative.id],
                ))
        frontier = [revision.key]
        visited: set[str] = set()
        depth = 0
        affected: list[str] = []
        citations: list[Citation] = []
        while frontier and depth < 3:
            current = frontier.pop(0)
            if current in visited:
                continue
            visited.add(current)
            for dep in self.store.dependencies:
                alternative = self.store.alternatives.get(dep.target_id)
                if dep.source_key == current and (alternative is None or alternative.scope.compatible_with(revision.scope)):
                    affected.append(dep.target_id)
                    citations.append(dep.citation)
            depth += 1
        if affected:
            items.append(IntelligenceItem(
                mechanism="BUTTERFLY",
                verdict=Verdict.VERIFY,
                title=f"{len(set(affected))} dependent record(s) need review",
                detail=f"A bounded dependency traversal from {revision.key} found records whose supporting premise changed.",
                citations=list({(c.document_id, c.locator): c for c in citations + ([revision.evidence] if revision.evidence else [])}.values()),
                affected_ids=sorted(set(affected)),
            ))
        self.store.intelligence.extend(items)
        return items

