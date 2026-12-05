from __future__ import annotations

from datetime import datetime, timezone

from statistics import median
from time import perf_counter

from .auth import Identity
from .config import Settings
from .engine import ReasoningEngine
from .evidence import authorized_view
from .models import DraftPremises, EvaluateRequest, ReplayCase, ReplayMetrics, Verdict
from .nexus_demo import BASE, NEGATIVE, PROJECT, PROPOSAL, UPDATES
from .proactive import proposal_brief
from .providers import build_providers
from .routing import route_revision_impacts
from .seed import seed
from .services import ingest
from .store import MemoryStore


CASES = [
    ReplayCase(id="connections_over", known_at=datetime(2026, 4, 1, tzinfo=timezone.utc), request=EvaluateRequest(project="Atlas", service="checkout-api", text="Scale to 6 replicas with 25 connections per replica.", premises=DraftPremises(replica_count=6, connections_per_replica=25))),
    ReplayCase(id="connections_safe", known_at=datetime(2026, 4, 2, tzinfo=timezone.utc), request=EvaluateRequest(project="Atlas", service="checkout-api", text="Run 2 replicas with 20 connections per replica and a known limit of 100.", premises=DraftPremises(replica_count=2, connections_per_replica=20))),
    ReplayCase(id="rate_over", known_at=datetime(2026, 4, 3, tzinfo=timezone.utc), request=EvaluateRequest(project="Pulse", service="partner-api", text="Send 1200 requests per minute where the rate limit is 1000 requests per minute.", premises=DraftPremises(request_rate=1200, rate_limit=1000))),
    ReplayCase(id="budget_safe", known_at=datetime(2026, 4, 4, tzinfo=timezone.utc), request=EvaluateRequest(project="Nova", service="analytics", text="Monthly cost 4000 under a monthly budget cap of 5000.", premises=DraftPremises(monthly_cost=4000, budget_cap=5000))),
]


MECHANISMS = ("ANTIBODY", "REWIND", "BUTTERFLY", "BRIDGE", "BLINDSPOT")

# Labels describe desired outcomes independently of the engine inputs.
LABELS = {
    "connections_over": ("VERIFY", set()),
    "connections_safe": ("CLEAR", set()),
    "rate_over": ("BLOCK", set()),
    "budget_safe": ("CLEAR", set()),
    "retry_repeat": ("SILENT", {"ANTIBODY", "BRIDGE", "BLINDSPOT"}),
    "safe_lookalike": ("SILENT", set()),
    "incompatible_solution": ("SILENT", {"ANTIBODY", "BRIDGE", "BLINDSPOT"}),
    "unrelated": ("SILENT", set()),
    "private_requirement": ("SILENT", set()),
    "historical_cutoff": ("SILENT", set()),
    "budget_only": (None, {"BUTTERFLY"}),
    "blockers_resolved": (None, {"BUTTERFLY", "REWIND"}),
    "downstream_capacity_change": (None, {"BUTTERFLY"}),
}


def score(expected, predicted):
    pairs = list(zip(expected, predicted, strict=True))
    tp = sum(expect and got for expect, got in pairs)
    fp = sum(not expect and got for expect, got in pairs)
    fn = sum(expect and not got for expect, got in pairs)
    tn = len(pairs) - tp - fp - fn
    return {"true_positives": tp, "false_positives": fp, "false_negatives": fn, "true_negatives": tn,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None}


def run_replay() -> ReplayMetrics:
    """Execute versioned fictional stimuli in isolated memory with providers disabled."""
    guard_memory = MemoryStore()
    seed(guard_memory)
    engine = ReasoningEngine(guard_memory)
    memory = MemoryStore()
    providers = build_providers(Settings(_env_file=None, llm_provider="disabled", embedding_provider="local"))
    results = []

    def append(case_id, started, verdict, alerts):
        expected_verdict, expected_alerts = LABELS[case_id]
        actual = {item.mechanism for item in alerts}
        condition_verified = (
            any(item.mechanism == "BRIDGE" and any(value.startswith("Incompatible") for value in item.applicability)
                for item in alerts) if case_id == "incompatible_solution" else
            any(len(path) >= 4 for item in alerts for path in item.dependency_paths)
            if case_id == "downstream_capacity_change" else True
        )
        expected_warning = bool(expected_alerts) or expected_verdict in {"VERIFY", "BLOCK"}
        warned = bool(actual) or verdict in {"VERIFY", "BLOCK"}
        results.append({"id": case_id, "expected_warning": expected_warning, "warned": warned,
                        "verdict": verdict, "expected_verdict": expected_verdict,
                        "mechanisms": sorted(actual), "expected_mechanisms": sorted(expected_alerts),
                        "condition_verified": condition_verified,
                        "correct": verdict == expected_verdict and actual == expected_alerts and condition_verified,
                        "latency_ms": round((perf_counter() - started) * 1000, 3)})

    def upload(department, document):
        actor = Identity(department, frozenset({"member"}), "replay-nexus", department,
                         {"department_name": department})
        view = authorized_view(memory, actor)
        result = ingest(view, document, providers, actor)
        memory.documents.update(view.documents)
        memory.experiences.update(view.experiences)
        memory.alternatives.update(view.alternatives)
        memory.premises = list({item.id: item for item in [*memory.premises, *view.premises]}.values())
        memory.dependencies.extend(item for item in view.dependencies if item not in memory.dependencies)
        route_revision_impacts(memory, result.document, actor)

    for case in sorted(CASES, key=lambda item: item.known_at):
        started = perf_counter()
        result = engine.evaluate(case.request.model_copy(update={"as_of": case.known_at}), record=False)
        append(case.id, started, result.verdict, [])
    for department, document in BASE:
        upload(department, document)
    for case_id, (department, document) in zip(
        ("budget_only", "blockers_resolved", "downstream_capacity_change"), UPDATES, strict=True,
    ):
        started = perf_counter()
        before = len(memory.intelligence)
        upload(department, document)
        append(case_id, started, None, memory.intelligence[before:])

    product = Identity("product", frozenset({"member"}), "replay-nexus", "product")
    for case_id, project, draft, cutoff in [
        ("retry_repeat", PROJECT, PROPOSAL, None),
        ("safe_lookalike", PROJECT, PROPOSAL + " Use idempotency keys and conduct a data residency assessment.", None),
        ("incompatible_solution", PROJECT, PROPOSAL + " Shared transaction storage is unavailable.", None),
        ("unrelated", PROJECT, NEGATIVE, None),
        ("private_requirement", PROJECT,
         "Plan international expansion with a data residency assessment, regional documentation and local support.", None),
        ("historical_cutoff", PROJECT, PROPOSAL, datetime(2025, 11, 1, tzinfo=timezone.utc)),
    ]:
        started = perf_counter()
        request = EvaluateRequest(project=project, service="partner-orders", text=draft, as_of=cutoff)
        view = authorized_view(memory, product, cutoff)
        evaluation = ReasoningEngine(view).evaluate(request, record=False)
        append(case_id, started, evaluation.verdict, proposal_brief(view, product, request, providers, evaluation))

    metrics = score((row["expected_warning"] for row in results), (row["warned"] for row in results))
    negatives = metrics["false_positives"] + metrics["true_negatives"]
    verdicts = [row for row in results if row["expected_verdict"] is not None]
    return ReplayMetrics(
        total=len(results), **metrics,
        false_alarm_rate=metrics["false_positives"] / negatives if negatives else None,
        cases=results, verdict_accuracy=sum(row["verdict"] == row["expected_verdict"] for row in verdicts) / len(verdicts),
        median_latency_ms=median(row["latency_ms"] for row in results),
        per_mechanism={kind: score((kind in row["expected_mechanisms"] for row in results),
                                   (kind in row["mechanisms"] for row in results)) for kind in MECHANISMS},
    )


if __name__ == "__main__":
    print(run_replay().model_dump_json(indent=2))

