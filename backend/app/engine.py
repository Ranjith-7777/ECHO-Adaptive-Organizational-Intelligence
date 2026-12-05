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


def request_scope(request: EvaluateRequest) -> Scope:
    return Scope(project=request.project, service=request.service, environment=request.environment)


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
            values[key] = int(raw) if raw.isdigit() else float(raw)
    return values


class ReasoningEngine:
    def __init__(self, store: MemoryStore) -> None:
        self.store = store

    def evaluate(
        self, request: EvaluateRequest, previous: Evaluation | None = None, *, record: bool = True,
    ) -> Evaluation:
        values = extract_numbers(request)
        scope = request_scope(request)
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
        if replicas is not None and per_replica is not None:
            comparable = True
            experience = self.store.find_experience(CONNECTION_CEILING, request.service, as_of)
            historical = None
            if experience:
                citations.extend(experience.citations)
                matched.append(experience.id)
                historical = next((
                    revision for revision in reversed(self.store.premise_history(CONNECTION_CEILING))
                    if revision.scope.project == experience.project
                    and revision.evidence in experience.citations
                    and revision.known_at <= experience.known_at
                    and revision.valid_from <= experience.event_date
                    and (revision.valid_to is None or experience.event_date < revision.valid_to)
                ), None)
                history_context = f" {experience.project} precedent: {experience.root_cause}."
                if historical:
                    history_context += f" Its ceiling at the time was {historical.value} {historical.unit}."
            limit = self.store.latest_revision(CONNECTION_CEILING, scope, known_at=as_of, valid_at=as_of)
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
            ("rate_limit", "request_rate", "rate_limit", "request_rate <= api.rate_limit", "request rate", "rate limit"),
            ("budget", "monthly_cost", "budget_cap", "monthly_cost <= budget.monthly_cap", "monthly cost", "budget cap"),
        ):
            left, right = values[left_key], values[right_key]
            if left is not None or right is not None:
                comparable = True
                if left is None or right is None:
                    missing = left_label if left is None else right_label
                    questions.append(Question(premise_key=f"{family}.{left_key if left is None else right_key}", prompt=f"What is the current {missing}?"))
                    checks.append(RuleCheck(family=family, expression=expression, observed="incomplete", passed=None))
                else:
                    passed = float(left) <= float(right)
                    blocking = blocking or not passed
                    checks.append(RuleCheck(family=family, expression=expression, observed=str(left), threshold=str(right), passed=passed))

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
            verdict, summary = Verdict.CLEAR, "All applicable deterministic checks pass with the currently evidenced premises."
        evaluation = Evaluation(request=request, verdict=verdict, summary=summary + history_context, checks=checks, questions=questions, citations=citations, matched_experience_ids=matched)
        if record:
            self.store.evaluations[evaluation.id] = evaluation
        return evaluation

    def answer(self, evaluation: Evaluation, answer: PremiseAnswer) -> Evaluation:
        scope = request_scope(evaluation.request)
        known_at = datetime.now(timezone.utc)
        prior = self.store.latest_revision(answer.key, scope, known_at=known_at, valid_at=known_at)
        revision = PremiseRevision(
            key=answer.key,
            value=answer.value,
            unit=answer.unit,
            scope=scope,
            evidence=answer.evidence,
            valid_from=answer.effective_at,
            known_at=known_at,
            is_registry_key=answer.key in PREMISE_REGISTRY,
        )
        self.store.add_revision(revision)
        updated = self.evaluate(evaluation.request.model_copy(update={"as_of": None}), previous=evaluation)
        updated.answered_revision_id = revision.id
        if (prior and prior.value != revision.value and revision.valid_from <= known_at
                and updated.verdict == Verdict.CLEAR
                and self.store.latest_revision(answer.key, scope, known_at=known_at, valid_at=known_at) == revision):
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
                if dep.source_key == current:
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

