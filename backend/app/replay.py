from __future__ import annotations

from datetime import datetime, timezone

from .engine import ReasoningEngine
from .models import DraftPremises, EvaluateRequest, ReplayCase, ReplayMetrics, Verdict


CASES = [
    ReplayCase(id="connections_over", known_at=datetime(2026, 4, 1, tzinfo=timezone.utc), request=EvaluateRequest(project="Atlas", service="checkout-api", text="Scale to 6 replicas with 25 connections per replica.", premises=DraftPremises(replica_count=6, connections_per_replica=25)), expected_warning=True),
    ReplayCase(id="connections_safe", known_at=datetime(2026, 4, 2, tzinfo=timezone.utc), request=EvaluateRequest(project="Atlas", service="checkout-api", text="Run 2 replicas with 20 connections per replica and a known limit of 100.", premises=DraftPremises(replica_count=2, connections_per_replica=20)), expected_warning=False),
    ReplayCase(id="rate_over", known_at=datetime(2026, 4, 3, tzinfo=timezone.utc), request=EvaluateRequest(project="Pulse", service="partner-api", text="Send 1200 requests per minute where the rate limit is 1000 requests per minute.", premises=DraftPremises(request_rate=1200, rate_limit=1000)), expected_warning=True),
    ReplayCase(id="budget_safe", known_at=datetime(2026, 4, 4, tzinfo=timezone.utc), request=EvaluateRequest(project="Nova", service="analytics", text="Monthly cost 4000 under a monthly budget cap of 5000.", premises=DraftPremises(monthly_cost=4000, budget_cap=5000)), expected_warning=False),
]


def run_replay(engine: ReasoningEngine) -> ReplayMetrics:
    tp = fp = tn = fn = 0
    results = []
    for case in sorted(CASES, key=lambda item: item.known_at):
        result = engine.evaluate(case.request.model_copy(update={"as_of": case.known_at}), record=False)
        warned = result.verdict in {Verdict.BLOCK, Verdict.VERIFY}
        if warned and case.expected_warning:
            tp += 1
        elif warned:
            fp += 1
        elif case.expected_warning:
            fn += 1
        else:
            tn += 1
        results.append({"id": case.id, "expected_warning": case.expected_warning, "verdict": result.verdict, "correct": warned == case.expected_warning})
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    false_alarm_rate = fp / (fp + tn) if fp + tn else None
    return ReplayMetrics(total=len(CASES), true_positives=tp, false_positives=fp, true_negatives=tn, false_negatives=fn, precision=precision, recall=recall, false_alarm_rate=false_alarm_rate, cases=results)

