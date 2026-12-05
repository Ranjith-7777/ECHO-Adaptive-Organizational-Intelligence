import json

from app import main, services
from app.adaption_examples import Example, load_examples, select_examples
from app.generation import extraction_input
from app.providers import LocalHashEmbedder, ProviderBundle
from test_grounded_generation import Model, upload


QUOTE = "The billing queue retries caused duplicate order entries."
EXAMPLE = Example("train-01", QUOTE,
                  {"failure_mechanism": {"text": QUOTE, "evidence_span": QUOTE}}, "antibody")


def test_retrieval_is_relevant_bounded_and_excludes_exact_lookup():
    assert not select_examples(QUOTE, [EXAMPLE])
    assert not select_examples("Replace the stationery in the office.", [EXAMPLE])
    _, data, ids = extraction_input("Automatic retries caused duplicate license entries.", [EXAMPLE])
    assert ids == ["train-01"]
    assert data["document"].endswith("license entries.")
    assert data["examples"][0]["source"] == QUOTE
    assert "examples" not in extraction_input(data["document"])[1]


def test_ingest_uses_examples_only_with_opt_in_and_different_cache_revision(client, monkeypatch):
    model = Model([
        {"problem": {"text": "Baseline", "evidence_span": "Automatic retries caused duplicate license entries."}},
        EXAMPLE.target,
    ])
    monkeypatch.setattr(main, "providers", ProviderBundle(LocalHashEmbedder(), model, "local", "openai_compatible"))
    monkeypatch.setattr(services, "load_examples", lambda: ((EXAMPLE,), "example-sha"))
    document = "Automatic retries caused duplicate license entries."
    assert upload(client, document).json()["mode"] == "llm"
    monkeypatch.setattr(main.settings, "adaption_examples_enabled", True)
    response = upload(client, document, title="New intake label").json()
    assert "examples" not in json.loads(model.prompts[0][1])
    assert "examples" in json.loads(model.prompts[1][1])
    assert response["mode"] == "deterministic"  # The example's unrelated quote did not pass grounding.
    assert response["document"]["analysis"] is None


def test_missing_or_incompatible_pack_falls_back(tmp_path):
    path = tmp_path / "examples.json"
    assert load_examples(path) == ((), "")
    invalid = tmp_path / "stale.json"
    invalid.write_text(json.dumps({"run_id": "run", "schema_version": "different", "examples": []}))
    assert load_examples(invalid) == ((), "")
