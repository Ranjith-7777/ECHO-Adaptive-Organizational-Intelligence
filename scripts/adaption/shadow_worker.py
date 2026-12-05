"""Run the frozen candidate on one authorized source from stdin, without loading any test split."""

from datetime import date
import json
from pathlib import Path
import sys

from benchmark_relationships import ENDPOINT, RUNTIME, configuration, example_libraries
from dataset import sha
from echo1k_diagnose import TracedOllama
from echo1k_relationships import discover, event_date_proposal, predict, relationship_proposal
from echo1k_two_stage import Context, index_source, propose_premises


CANDIDATE = Path(__file__).with_name("echo1k_relationship_candidate.json")
PIN = "61e89fc8a2e43a366a5a7081384c05958dc3fd86a6080922f29d6d1b367f5ede"


def run(request):
    if sha(CANDIDATE) != PIN:
        raise ValueError("Candidate manifest changed")
    frozen = json.loads(CANDIDATE.read_text(encoding="utf-8"))
    if frozen["arm"] != "none" or configuration(example_libraries()) != frozen["configuration"]:
        raise ValueError("Frozen configuration mismatch")
    source = request["content"]
    if not isinstance(source, str) or not 10 <= len(source) <= 12000:
        raise ValueError("Full source is required")
    embedded, excerpts = index_source(source)
    cutoff = date.fromisoformat(request["cutoff"])
    scope = " ".join(f"{key}={value}" for key, value in request["scope"].items()
                     if key in {"environment", "resource"} and value)
    context = Context(f"{embedded.scope} {scope}".strip(), min(cutoff, embedded.cutoff or cutoff))
    proposals = {i: edge for i, quote in excerpts.items() if (edge := relationship_proposal(quote, context))}
    dates = {i: day for i, quote in excerpts.items() if (day := event_date_proposal(quote, context))}
    options = {i: values for i, quote in excerpts.items() if (values := propose_premises(quote, context))}
    prepared = (context, excerpts, proposals, dates, options)
    runner = TracedOllama(base_url=ENDPOINT + "/v1", kind="ollama", api_key_env="",
                          model=RUNTIME, timeout=15, retries=0)
    discovery, trace = discover(runner, prepared)
    result = predict(runner, {"example_id": "shadow-source", "input": source},
                     prepared, discovery, trace, (), "none")
    if result["provider_failed"] or not result["raw_schema_valid"] or result["output"] is None:
        raise ValueError("Candidate failed")
    return {"candidate_sha256": PIN, "extraction": json.loads(result["output"]),
            "relationships": result["relations"]}


if __name__ == "__main__":
    try:
        request = json.loads(sys.stdin.buffer.read(260_000))
        response = run(request)
        sys.stdout.buffer.write(json.dumps(response, ensure_ascii=True).encode("utf-8"))
    except Exception:
        # Never log an uploaded document, model output, or a credential-bearing exception.
        raise SystemExit(1) from None
