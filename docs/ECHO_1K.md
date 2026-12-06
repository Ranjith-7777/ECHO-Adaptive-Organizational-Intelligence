# ECHO-1K supervised fine-tuning experiment

## ECHO-Adapt v1 dashboard experiment

Adaption confirmed that experiment `3845861a-9f43-49ee-8253-cb6c2e381727` succeeded on
6 December 2026 at 05:17 IST. It used the 1,200-row synthetic raw dataset
`c4c33034-9eee-4d28-93fc-ec5f66f1d187`. The dashboard model ID is
`adaption_qwen3_5_2b_echo_1k_66aa58324301_3845861a`. A balance check returned
1,249 credits, equal to the pre-training balance. The operator reported a
zero-credit training quote through the free-training voucher.

| Provider result | Verified value |
| --- | --- |
| Training | Instruction SFT, completion-only loss, LoRA rank 16, alpha 32 |
| Schedule | Three epochs, 72 global steps, learning rate 0.00005, cosine decay |
| Iterations | One of up to three, with a target win rate of 70% |
| Adaption win rate | 76.95% |
| Per-step training loss | 0.373993 at step 1, 0.000891 at step 72 |
| Final provider validation loss | 0.001030 at step 72 |
| Checkpoint | 44,476,445-byte Zstandard tar archive containing 192 PEFT SafeTensors tensors |

The win rate and validation loss come from Adaption's evaluation. The independent
comparison uses the committed ECHO-1K test manifest and scores each model on the
same 60 cases. EGER outcome changes are measured with the separate synthetic Replay
suite in isolated memory. The experiment remains research-only.

### Frozen extraction results

| Metric | Public Qwen base | ECHO-Adapt v1 |
| --- | ---: | ---: |
| Exact evidence precision | 33.33% | 96.43% |
| Exact evidence recall | 3.57% | 96.43% |
| Exact evidence F1 | 6.45% | 96.43% |
| Macro evidence F1 across the five positive mechanisms | 7.49% | 93.33% |
| Grounded canonical premise F1 | 16.67% | 100% |
| Valid JSON | 60/60 | 60/60 |
| Valid ECHO extraction schema | 47/60 | 60/60 |
| Grounded nonempty outputs | 28/60 | 45/60 |
| Correct abstentions | 5/15 | 15/15 |
| Nonempty schema-valid extractions on silent cases | 7/15 | 0/15 |
| Unsupported claims among checkable claims | 8/59 | 0/93 |
| Median generation latency per batch of three | 15.29 s | 8.51 s |

The adapter recovered 81 of 84 exact evidence targets. All three missed
targets were Blindspot cases. Blindspot exact evidence F1 was 66.67%.
The other four positive mechanisms each reached 100%. The test holds out document
families and domains, while sharing authoring templates with the synthetic
training corpus. Exact evidence scores measure extraction against those
fixtures. The grounding checks do not establish semantic entailment.

### Downstream EGER replay

Deterministic EGER and EGER plus public-base extractions each matched 12 of
13 expected outcomes. EGER plus adapted extractions matched 11 of 13. All
three arms emitted the expected mechanism labels, including Bridge in the
incompatible-solution case. The adapted arm lost the explicit incompatibility
warning for that Bridge alert. All three arms also returned `VERIFY` for the
safe-connections case, where the fixture expects `CLEAR`. The extraction gate
accepted 13 of 16 source outputs from the base model and 14 of 16 from the
adapted model. Grounded extraction alone was insufficient to preserve the
applicability warning. Live shadow deployment and promotion remain disabled
for this checkpoint.

The exported adapter names `togethercomputer/Qwen3.5-2B` without a revision.
That repository returned HTTP 401 to an anonymous metadata query. The reproducible
local comparison uses public `Qwen/Qwen3.5-2B` revision
`15852e8c16360a2fea060d615a32b45270f8a8fc` for both arms, toggling the adapter on
the same locally loaded weights. Exact equality with the provider's training
weights could not be established.
The exported tokenizer and public tokenizer have the same 248,044-entry base
vocabulary, BPE merge order, and IDs for shared added tokens. The export adds
seven added tokens and carries a different chat template. Both local arms
use the public tokenizer and template to isolate the adapter.

The provider JSONL export matched all 1,200 original prompt–completion pairs
exactly, including multiplicities. All 1,200 original prompts and completions
were populated. The mean whitespace-delimited lengths were 553.64 and 37.52
words, respectively. Both enhanced columns had zero populated rows, and the
dataset-level configured column mapping was null. The run explicitly used
`original_prompt` and `original_completion`. The evidence points to the dashboard
summary deriving statistics from unmapped or enhanced columns on this raw
dataset. Adaption would need to confirm the summary's implementation.

The [recorded run evidence](../backend/app/data/echo_adapt_run.json) contains the
authenticated results, all exported curve points, and the checkpoint digests.
The Adaptive Intelligence page displays those curves and the
[paired benchmark and replay report](../backend/app/data/echo_adapt_comparison.json).

From the repository root, with `zstandard`, `safetensors` and `numpy` installed
in the Adaption utility environment:

```powershell
.\.venv\Scripts\python.exe scripts/adaption/echo_adapt_evidence.py --report backend/app/data/echo_adapt_run.json
```

Add `--figure scripts/adaption/output/echo1k-v1/echo-adapt-training-curves.png`
with Matplotlib installed to regenerate the presentation image.

With CUDA PyTorch, a Qwen3.5-compatible Transformers release and PEFT, the
backend Python dependencies, and the pinned public Hugging Face snapshot cached:

```powershell
$bundle = 'scripts/adaption/output/echo1k-v1'
python scripts/adaption/echo_adapt_benchmark.py --batch-size 3 --evidence backend/app/data/echo_adapt_run.json --predictions "$bundle/echo-adapt-test-predictions.jsonl" --report "$bundle/echo-adapt-test-report.json"
```

Review the generated report before publishing it to
`backend/app/data/echo_adapt_comparison.json`. Chart latency is measured per
generation batch, and unsupported claims are deterministic citation, value and
date violations among measurable claims.

## Two-minute hackathon demo

**Opening:** Organizational records contain lessons that are easy to miss in a
new proposal. EGER decides what to surface using authoritative rules. Adaption
helps a small extraction model turn source text into structured evidence that
those rules can evaluate.

Before presenting, sign in to the deployed frontend with an authorized demo
account and open **Adaptive Intelligence**. Check the AutoScientist success
indicator, three example options, and Bridge regression. Keep this guide and
the exported benchmark charts open as a fallback if the network drops.

| Time | Show | Say |
| --- | --- | --- |
| 0:00–0:20 | ECHO-Adapt v1 and the comparison chart | “Evidence F1 rose from 6.45% to 96.43% on 60 frozen synthetic cases. Median GPU generation time fell from 15.29 to 8.51 seconds per batch of three.” |
| 0:20–0:40 | Feedback-to-adaptation lifecycle | “EGER findings can be reviewed by employees and administrators. Our separate Adaptive Data pilot reviewed 25 records and retained 18. AutoScientist trained on 1,200 curated synthetic examples.” |
| 0:40–1:10 | Recorded extraction outputs → Bridge, then Silent case | “Here are the original outputs from the completed benchmark. The adapter extracted the solution, prerequisite, and operating context on Bridge. It returned an empty object on the unapproved-estimates case.” |
| 1:10–1:35 | Training curves and Model, run and checkpoint | “Voucher-funded AutoScientist ran three SFT epochs, 72 steps, and rank-16 LoRA. The provider recorded 76.95% win rate and exported the verified adapter.” |
| 1:35–2:00 | EGER replay and research-only status | “The adapted replay fell from 12/13 to 11/13 when a Bridge alert lost its explicit incompatibility warning. The safety gate blocks promotion. Deterministic EGER remains authoritative.” |

### Judge questions

- **Why adapt a small model?** ECHO needs strict schema fields, exact evidence
  and calibrated abstention. Fine-tuning improved those outcomes on the frozen
  synthetic set. The 44.34% latency reduction is measured on the local GPU under
  the same decoding settings and batch size. It is specific to this workload.
- **What did Adaptive Data do?** It optimized a separate synthetic pilot.
  Review accepted 18 of its 25 outputs and rejected seven. The later SFT
  experiment used 1,200 synthetic prompt–completion pairs. The pilot did not
  measure the effect of optimizing the SFT corpus.
- **How independent were the tests?** The 60 frozen cases use held-out domains
  and document families. Authoring templates are shared with training. Both
  arms used an identical pinned public Qwen revision and prompt. Equivalence
  with the provider’s Together base remains unverified.
- **Did hallucinations disappear?** The adapter had zero unsupported claims
  out of 93 checkable claims, using citation, value and date checks. Three
  Blindspot targets were still missed. Semantic correctness and production
  performance require further evidence.
- **Is this model serving users or retraining itself?** The deployed dashboard
  reads recorded evidence through an authenticated endpoint. Production
  shadow inference is disabled. Any future run requires reviewed data and
  evaluation, and promotion requires passing the downstream checks.

## Original training plan

ECHO-1K prepares a synthetic instruction SFT experiment for Qwen3-4B-Base. The corpus, runner and model registry live under `scripts/adaption`. Registry decisions are local records. Deployment is a separate application configuration change.

## Frozen corpus

| Label | Training | Development | Test |
| --- | ---: | ---: | ---: |
| Antibody | 180 | 9 | 9 |
| Rewind | 180 | 9 | 9 |
| Butterfly | 180 | 9 | 9 |
| Bridge | 180 | 9 | 9 |
| Blindspot | 180 | 9 | 9 |
| Negative, ambiguous or abstain | 300 | 15 | 15 |
| Total | 1,200 | 60 | 60 |

The generator expands 36 authored training workflow families across engineering, finance, security, operations, logistics, healthcare administration, manufacturing, procurement and software development. Development uses eight theater administration and water utility families. Test uses eight publishing archive and marine research families. Each split has its own fictional organizations, workflows and source documents. All eight requested document formats appear in training. Mechanism templates are shared across domains and splits, which makes this a synthetic domain-transfer test with limited linguistic variation.

Of 3,068 generated candidates, 1,412 were screened before reaching the quotas. The generator admitted 1,320, rejected 92 near-duplicates, and found zero exact duplicates and zero validation failures within the screened pool. The remaining 1,656 candidates were unused. Matching uses exact normalized source comparison and word-trigram Jaccard overlap at 0.62 after normalizing names, headers and values. The previous 15-case benchmark contributes only to the overlap exclusion check. It remains available through its existing runner.

Gold JSONL stores the mechanism, family, source, Extraction target and evidence ledger. Validation checks schema, quotation, configured scope, canonical keys, numbers and units, boolean polarity, dates relative to the case cut-off, negative labels and mechanism-specific fields. Deterministic recipe checks establish consistency with the authored source. The corpus has no individual human audit of all rows or claim of semantic duplicate elimination.

From the repository root, run the following commands using the existing virtual environment. The generator requires a new output directory. The manifest pins the generated bytes and the upload command verifies the instruction file against it.

```powershell
.\.venv\Scripts\python.exe scripts/adaption/echo1k_corpus.py
.\.venv\Scripts\python.exe scripts/adaption/echo1k_training.py plan
.\.venv\Scripts\python.exe -m unittest discover -s scripts/adaption -v
```

The training file is `scripts/adaption/output/echo1k-v1/train.instruction.jsonl`. Each record contains two strings, `prompt` and `completion`. The prompt serializes the ECHO extraction instruction, schema and synthetic source. The completion is the gold Extraction JSON object serialized as text. The gold files and evaluation inputs stay local. Git tracks the authored sources and the pinned manifest so the larger artifacts can be regenerated.

## Verified AutoScientist setup

Authenticated read-only SDK requests on 5 December 2026 returned HTTP 200 for the 17-model catalog. The catalog listed `Qwen/Qwen3-4B-Base` with SFT, DPO, LoRA and full training, and reported a 32,768-token context. Adaption documents a 1,000-row minimum for instruction SFT on this model. The read-only hyperparameter recommender returned the proposed rank, alpha, epochs, learning rate and batch size for an effective 1,200-row sizing probe. It used the previous 25-row synthetic dataset and asked the recommender to size for 1,175 additional rows. The actual ECHO-1K launch requests zero added rows. [Supported models](https://docs.adaptionlabs.ai/autoscientist/supported-models/) · [Create run](https://docs.adaptionlabs.ai/api/resources/autoscientist/methods/create)

| Parameter | Request |
| --- | --- |
| Model | `Qwen/Qwen3-4B-Base` |
| Method and format | `instruction`, `instruction` |
| Columns | `prompt` → `prompt`, `completion` → `completion` |
| Training type | LoRA |
| LoRA rank and alpha | 16 and 32 |
| Epochs and learning rate | 1 and 0.00005 |
| Batch size | `max` |
| Loss | Completion only, `train_on_inputs=false` |
| Iterations | 1 |
| Provider-added rows | 0 domain, 0 general |

The authenticated credit probe showed **1,249 available credits** on 5 December 2026. Training cost and duration remain unknown. AutoScientist create has no estimate mode, and the hyperparameter recommendation contains no quote. The API supports a maximum iteration count, optional voucher, plan-scoped idempotency while the run is active, and cancellation. The one-iteration setting limits the experiment configuration. The CLI approval ceiling checks a provider quote before submitting. No per-run billing cap, refund on cancellation, or fixed cost was verified. [Credit and estimate behavior](https://docs.adaptionlabs.ai/tools/mcp/) · [Cancel](https://docs.adaptionlabs.ai/api/resources/autoscientist/methods/cancel)

## Approved launch and retrieval

Run `echo1k_training.py plan` first. The verified training SHA-256 is
`66aa58324301314c0f0a113ea1e9eba0f6fd113133ce517e6f6cd01e260c0de6`.
The configuration SHA-256 is
`eb37f23cd13344a0589c356d0d5d96ca4b4781644b34898d69cb59c9806417c8`.
Use the exact plan and confirm the provider account before either operation. The
recorded 1,249-credit balance is historical. The current quote, ETA and approved
credit ceiling are pending. The local ceiling compares the quoted amount before
submission. The provider API exposes an iteration limit of one in this plan,
and its create schema has no spend-cap field.

1. Review the local corpus and confirm authorization to upload its frozen synthetic training file. Run the upload command below with the exact hash printed by `plan`. The CLI uses Adaption raw upload and writes a receipt identifying the new provider dataset. Check it using `status`. The CLI requires status `succeeded` and exactly 1,200 imported rows before launch. [Raw upload and readiness](https://docs.adaptionlabs.ai/autoscientist-quickstart/)
2. Obtain a quote from Adaption for the exact dataset and launch configuration. Save a local JSON file with `dataset_id` from the upload receipt, `training_sha256` and `config_sha256` from `plan`, an integer `quoted_credits`, a `provider_quote_reference` and a timezone-aware ISO 8601 `expires_at`. A provider quote and explicit approval are launch prerequisites in this workflow. Keep the quote under the ignored output directory.
3. After separate approval for training spend, run the launch command using the approved numeric ceiling. The upload and launch commands write an exclusive attempt file before the remote mutation and reuse any matching receipt. If a request times out without a receipt, reconcile the attempt with Adaption before retrying. Provider idempotency no longer guards a terminal experiment.

```powershell
.\.venv\Scripts\python.exe scripts/adaption/echo1k_training.py upload --approve-upload --sha256 66aa58324301314c0f0a113ea1e9eba0f6fd113133ce517e6f6cd01e260c0de6
.\.venv\Scripts\python.exe scripts/adaption/echo1k_training.py status
.\.venv\Scripts\python.exe scripts/adaption/echo1k_training.py launch --approve-training --ack-no-provider-cap --max-credits APPROVED_INTEGER --quote scripts/adaption/output/echo1k-v1/provider-quote.json
```

The experiment ID is in `training-receipt.json`. Run `status` again to check the experiment and its best hyperparameters, then download after success and `download_available=true`. The download command streams the checkpoint and records the experiment ID and archive SHA-256. Cancel an active run using `client.autoscientist.cancel(experiment_id)` if authorized. The best checkpoint is documented as a compressed archive. Its exact contents and hosted inference availability for this experiment are unverified. Inspect the checkpoint and serve it in a compatible local runtime. ECHO already accepts a Chat Completions-compatible generator. Ollama requires a compatible imported model or adapter. [Checkpoint download](https://docs.adaptionlabs.ai/autoscientist/download-the-model/) · [Cancel](https://docs.adaptionlabs.ai/api/resources/autoscientist/methods/cancel)

```powershell
.\.venv\Scripts\python.exe scripts/adaption/echo1k_training.py download --archive scripts/adaption/output/echo1k-v1/best-checkpoint.tgz
```

## Paired evaluation

| Arm | Model and extraction |
| --- | --- |
| A | Existing Ollama Qwen3 4B Instruct, original prompt |
| B | Same Ollama model, reviewed selective examples, validation and empty extraction on fallback |
| C | Unadapted Qwen3-4B-Base, original prompt |
| D | AutoScientist checkpoint on the same base revision, original prompt |

A/B measures the selective extraction change. C/D measures the fine-tuning change. Use the same base revision, serving stack, precision and chat or completion serialization for C/D, and document the mapping from served IDs to the underlying revision and checkpoint. The evaluator sends identical system and user messages to C/D. The provider may render these differently from the serialized SFT prompt. Validate that rendering on development data and hold it fixed before using the test split. A/B uses Ollama JSON mode. C/D uses ECHO's OpenAI-compatible generation settings. All arms use the same source text, Extraction schema, temperature 0 and 2,400-token output limit. C/D require a local serving runtime and use the dedicated `ECHO_EVAL_LOCAL_API_KEY` environment variable.

```powershell
$echoOutput = 'scripts/adaption/output/echo1k-v1'
.\.venv\Scripts\python.exe scripts/adaption/echo1k_eval.py --split dev --out "$echoOutput/dev-predictions.jsonl" --report "$echoOutput/dev-report.json"
.\.venv\Scripts\python.exe scripts/adaption/echo1k_eval.py --split test --base-model SERVED_BASE_ID --trained-model SERVED_ECHO_ID --trained-artifact "$echoOutput/best-checkpoint.tgz" --out "$echoOutput/test-predictions.jsonl" --report "$echoOutput/test-report.json"
```

The report includes exact critical-evidence F1, grounded canonical-premise F1, raw and emitted schema validity, correct abstentions, per-mechanism metrics, fallbacks and median client latency. The unsupported-claim rate is a deterministic citation, numerical and date check over schema-valid raw claims. Exact quotations can still be misinterpreted, so the rate does not establish semantic entailment. A zero denominator is reported as null. Fallback is logged separately from raw model output. The script runs extraction in isolation and does not execute EGER or the ingestion rules that also run after an extraction fallback.

The six-case local development smoke run sampled one case per mechanism and one negative. Both arms completed every provider call. Selective extraction regressed on both F1 measures and improved schema validity and abstention on this smoke sample. C and D were unavailable.

| Smoke measure | A, original | B, selective |
| --- | ---: | ---: |
| Critical-evidence F1 | 0.235 | 0.000 |
| Grounded canonical-premise F1 | 0.667 | 0.000 |
| Schema-valid rows | 5/6 | 6/6 |
| Correct abstentions | 0/1 | 1/1 |
| Raw claims failing deterministic grounding | 3/13 | 2/3 |
| Fallbacks | 0 | 2 |
| Median latency | 3,732 ms | 2,040 ms |

## Development diagnosis and indexed extraction

The 12-case diagnostic found eight schema-valid empty model responses and four
whole-response fallbacks. Two fallbacks discarded exact target evidence: a
Butterfly dependency and a Blindspot requirement arrived in objects with a
forbidden top-level `title`. The other two emitted a date citation without a
date and contained no target evidence to recover. Replaying those four responses
with field-level validation recovered the two exact targets. The two negative
controls had already returned empty output directly from the model. The scorer
correctly counted all 18 target items as missed in the emitted output.

The prompt ablations also show suppression before validation. On this sample,
the selective instructions alone yielded one exact hit. The original instructions
with the same ordered examples yielded three. The combined selective profile
yielded zero. These are observed effects on this development sample.

Diagnostic arm E asks the same local model for numbered source excerpts and
resolves the numbers to verbatim text. It checks fields independently and
validates documented conditions separately from claims of fulfillment. It uses
no retrieved examples. All evaluation uses the existing Extraction gold schema.
For this arm, raw schema and unsupported-claim metrics refer to the materialized
output before field validation. Original provider selections are recorded in
`provider_output`. Valid excerpt IDs guarantee a source quote and can still
select the wrong evidence or label. Compare exact evidence precision and recall
alongside deterministic groundedness. An empty output counts toward abstention
only; it adds no grounded evidence.

For the same 12 development cases, A and B are from the original recording and
E is the matching subset of the new 60-case development run. F adds a
single-record-type restriction and was run on the 12-case sample separately.

| Emitted metric | A, original | B, selective | E, indexed | F, restricted |
| --- | ---: | ---: | ---: | ---: |
| Exact evidence hits / 18 | 2 | 0 | 9 | 1 |
| Exact evidence false positives | 13 | 0 | 55 | 4 |
| Exact evidence F1 | 0.121 | 0.000 | 0.220 | 0.087 |
| Positive cases with an exact hit / 10 | 2 | 0 | 8 | 1 |
| Grounded nonempty rows / 12 | 2 | 0 | 8 | 5 |
| Grounded premise F1 | 0.000 | 0.000 | 0.000 | 0.000 |
| Correct emit-or-abstain decisions / 12 | 5 | 2 | 10 | 7 |
| Correct negative abstentions / 2 | 0 | 2 | 2 | 2 |
| Unsupported / measurable claims | 9/24 | 0/0 | 0/64 | 0/5 |

Across all 60 development rows, E hit 33 of 83 exact evidence targets and
emitted 272 extra evidence items, giving 0.170 F1, 10.8% precision, and 39.8%
recall. It hit at least one exact target in 30 of 45 positive cases and produced
40 grounded nonempty rows. It correctly abstained on 8 of 15 negatives and made
46 of 60 correct emit-or-abstain decisions. It missed all nine grounded premise
targets. The emitted deterministic unsupported-claim count was 0/305. The
indexed prompt corrects the blanket abstention behavior, with excess evidence
labels and omitted premises still blocking promotion or a frozen-test run.
The restricted variant cut false positives while recovering too few targets.

```powershell
$env:PYTHONPATH='backend'
.\.venv\Scripts\python.exe scripts/adaption/echo1k_diagnose.py --arms A P X B E F --output scripts/adaption/output/echo1k-v1/paired-dev-diagnosis
.\.venv\Scripts\python.exe scripts/adaption/echo1k_diagnose.py --full --arms E --output scripts/adaption/output/echo1k-v1/full-dev-diagnosis
```

The indexed prompt lives in the development-only diagnostic. Runtime configuration,
the four-arm training evaluation protocol and the frozen test are unchanged.

## Two-stage evidence and premise experiment

This comparison runs on the 60 development cases only. A uses the original
runtime prompt in the isolated evaluator. B uses the prior indexed prompt
(diagnostic arm E). C uses model discovery and per-excerpt classification.
D shares C's exact model calls and replaces model-emitted premise values with
deterministic, registry-backed candidates. Discovery retains candidate IDs;
classification distinguishes evidence types, explicitly permits `NONE`, and
can only label discovered IDs. The deterministic premise pass can also search
outside the discovered set. It checks the literal number and unit or policy
polarity, relevant registry cues, explicit scope and the document cutoff.
Ambiguous key choices go to the classifier, and ambiguous values under the same
key are withheld. The field verifier catches explicit contradictions and is
independent of the model's classification. Its cues are limited to rules that
the experiment can check directly, so supported quotations can still receive
incorrect labels.

```powershell
$env:PYTHONPATH='backend'
$out = 'scripts/adaption/output/echo1k-v1'
.\.venv\Scripts\python.exe scripts/adaption/echo1k_diagnose.py --full --arms A E --output "$out/dev-two-stage-baselines"
.\.venv\Scripts\python.exe scripts/adaption/benchmark_two_stage.py run --output "$out/dev-two-stage-verified"
.\.venv\Scripts\python.exe scripts/adaption/benchmark_two_stage.py compare --baselines "$out/dev-two-stage-baselines/predictions.jsonl" --two-stage "$out/dev-two-stage-verified/predictions.jsonl" --output "$out/dev-two-stage-final-comparison.json"
```

Category accuracy compares the complete sets of labels on each distinct
excerpt found in either the gold or the emitted output. The shared-span metric
uses only exact quotations that occur in both, to separate classification from
span selection. The report also includes per-category precision and recall,
discovery coverage, deterministic rejections, and median and p95 wall-clock
latency. Unsupported-claim counts check quotes, numbers, canonical keys and
dates. Semantic label mistakes appear separately as evidence errors.

| Development metric | A, original | B, indexed | C, two-stage | D, deterministic premises |
| --- | ---: | ---: | ---: | ---: |
| Exact evidence hits / 83 | 8 | 33 | 48 | 54 |
| Exact evidence precision | 8.2% | 10.8% | 70.6% | 73.0% |
| Exact evidence recall | 9.6% | 39.8% | 57.8% | 65.1% |
| Exact evidence F1 | 0.088 | 0.170 | 0.636 | 0.688 |
| Grounded premise F1 | 0.113 | 0.000 | 0.500 | 1.000 |
| Category label-set accuracy | 6/133 | 2/136 | 51/96 | 56/96 |
| Category label-set accuracy, shared quotes | 6/48 | 2/69 | 51/67 | 56/72 |
| Positive cases with at least one exact hit / 45 | 7 | 30 | 31 | 31 |
| Correct negative abstentions / 15 | 0 | 8 | 15 | 15 |
| Unsupported / measurable emitted claims | 69/163 | 0/305 | 0/71 | 0/77 |
| Median / p95 latency, seconds | 4.08 / 10.37 | 2.79 / 6.16 | 0.79 / 1.70 | 0.79 / 1.70 |

Latency is observed local wall-clock time. The baseline run overlapped earlier
experiments on the same Ollama instance. The final two-stage run was separate,
so the timing does not establish a speedup. C and D share two provider calls.

Discovery retrieved 86 of 92 distinct gold spans. The six misses were event
dates, which the category audit measures separately from the 83 critical
evidence targets. D matched all nine grounded premises with no counted premise
false positives. A pre-verification run exposed a noisy operating-context label.
Requiring an explicit transfer context removed that label from all eight
affected negative controls in the final run. That check is conservative about
implicit transfer language.

The remaining errors are concentrated in classification. D found only one of
11 dependency targets and mapped six exact dependency quotes to transfer
prerequisites. It found four of nine successful solution mechanisms and labeled
two exact solution quotes as generic successful actions. It found six of nine
requirements and mislabeled two requirement quotes as prerequisites. D found
at least one exact item in 31 of 45 positive cases. The premise result covers
nine synthetic premises in this development split. Same-key value ambiguity,
implicit resource references and dates that refer to planned follow-up remain
limitations. Keep D experimental while these findings are unresolved.

## Relationship-aware development experiment

Stage 1 indexes literal excerpts and combines model discovery with explicit
relationship and event-date proposals. Stage 2 accepts only source-supported
subject–relation–object triples and retains the prior deterministic premise
parser. The four relations distinguish a downstream dependency, a condition
on transfer or reconsideration, an explicit obligation, and an intervention
that produced an observed benefit. The experimental prediction log stores the
arguments and their containing quote. The established Extraction schema and
scorer still measure evidence, so a triple with literal text can still be
wrong semantically. There are no independently adjudicated gold triples for
scoring argument boundaries.

The temporal pass looks for an explicit completed event and exactly one ISO
date within the source excerpt. It checks the document cutoff and excludes
deadline, planned and effective-date language. It emits an event date only
with another accepted finding and with an unambiguous date among proposals.
Document scopes and premises use the existing scoped validators.

The audit of the previous D run reconciled all 20 false-positive evidence
signatures. Sixteen used an exact gold excerpt with a wrong or additional
label, and four used non-target excerpts. The audit command writes the
individual case IDs, literal excerpts, offsets and matching gold labels.

| Previous false-positive label | Count | Audit finding |
| --- | ---: | --- |
| Transfer prerequisite | 9 | Six dependencies, two explicit obligations, one suggested verification step |
| Historical failure | 5 | Two conditions on a prior result, one demonstrated solution, two records noting missing comparison paperwork |
| Generic successful action | 3 | Two demonstrated solutions and one receiving-side operating condition |
| Policy requirement | 2 | One already-counted canonical policy premise and one plan-specific condition outside the evidence target |
| Solution mechanism | 1 | One adverse restoration of stale approvals |

The example ablation uses the same 18 source records from the 25 reviewed
originals and the 18 admitted Adaption export rows. It matches original IDs,
source membership, retrieval order and rendering. The normalized Extraction
targets match for all 18 pairs. Therefore the original and Adaption arms test
the same usable content; the no-example arm measures the effect of supplying
that matched pack. Any difference between the two matched arms does not
identify an Adaption content effect.

```powershell
$env:PYTHONPATH='backend'
$out = 'scripts/adaption/output/echo1k-v1'
.\.venv\Scripts\python.exe scripts/adaption/benchmark_relationships.py audit --baseline-predictions "$out/dev-two-stage-verified/predictions.jsonl" --output "$out/dev-relationship-false-positive-audit.json"
.\.venv\Scripts\python.exe scripts/adaption/benchmark_relationships.py run --output "$out/dev-relationship-final" --baseline-report "$out/dev-two-stage-final-comparison.json"
```

Output paths must be new. Candidate freezing requires a complete qualifying
development report with matching prediction bytes. Independent evaluation
requires that manifest, the same source bytes and local Ollama model digest,
and an explicit held-out evaluation flag. On Windows, use a checkout that
preserves the recorded source line endings. The command below was used for
the separately authorized independent evaluation after freezing.

| Full development metric | Previous D | No examples | Reviewed originals | Adaption export |
| --- | ---: | ---: | ---: | ---: |
| Exact evidence hits / 83 | 54 | 76 | 75 | 75 |
| Evidence precision | 73.0% | 100.0% | 100.0% | 100.0% |
| Evidence recall | 65.1% | 91.6% | 90.4% | 90.4% |
| Evidence F1 | 0.688 | 0.956 | 0.949 | 0.949 |
| Dependency targets / 11 | 1 | 11 | 11 | 11 |
| Event-date targets / 9 | 3 | 9 | 9 | 9 |
| Canonical premise targets / 9 | 9 | 9 | 9 | 9 |
| Correct negative abstentions / 15 | 15 | 15 | 15 | 15 |
| Measurable unsupported claims | 0/77 | 0/85 | 0/84 | 0/84 |

Each example arm retrieved examples for 54 cases. The two arms rendered
identical example payloads in all 60 paired cases and produced identical
aggregate scores. Neither showed an advantage over the other. The no-example
arm found one more exact item. It emitted 47 relationships with literal source
support: 18 transfer/reconsideration prerequisites, 11 dependencies, nine
solution mechanisms and nine obligations. Exact evidence metrics retain the
earlier scorer. The example arm was not used when freezing the candidate.

The seven misses were five receiving-side operating contexts and two causal
failures. The context misses include missing evidence, isolation boundaries
and mismatched clocks or operating conditions. The failure misses pair an
observed action with a consequence through coordination or juxtaposition
rather than an explicit causal marker the verifier accepts. The thresholds
were met on the same synthetic development set used to refine the rules.
Triple argument boundaries have no independent gold annotations.

The [frozen no-example manifest](../scripts/adaption/echo1k_relationship_candidate.json)
records the source, prompt, model and development-report hashes. Manifest SHA-256
is `61e89fc8a2e43a366a5a7081384c05958dc3fd86a6080922f29d6d1b367f5ede`.
The development prediction SHA-256 is
`158b8301df541484245a7d440c34a21a6be787061209dad59700bc0d87d5cbf4`.

Run the independent benchmark only with explicit authorization. The authorized
run used the following command from the repository root:

```powershell
$env:PYTHONPATH='backend'
.\.venv\Scripts\python.exe scripts/adaption/benchmark_relationships.py independent --candidate scripts/adaption/echo1k_relationship_candidate.json --output scripts/adaption/output/echo1k-v1/relationship-independent --approve-frozen-test
```

### Independent results

The frozen candidate completed all 60 held-out cases. The manifest, model,
sources, prompts and split matched before and after execution. The two cohorts
each contain 45 positive cases and 15 negative controls.

| Metric | Development | Independent |
| --- | ---: | ---: |
| Exact evidence TP / FP / FN | 76 / 0 / 7 | 56 / 2 / 28 |
| Evidence precision | 100.0% | 96.6% |
| Evidence recall | 91.6% | 66.7% |
| Evidence F1 | 0.956 | 0.789 |
| Grounded premise F1 | 1.000 | 0.875 |
| Grounded premise TP / FP / FN | 9 / 0 / 0 | 7 / 0 / 2 |
| Dependency recovery | 11/11 | 8/12 |
| Event-date recovery | 9/9 | 6/9 |
| Correct negative abstentions | 15/15 | 15/15 |
| Positive cases with at least one exact hit | 43/45 | 27/45 |
| Median / p95 local latency | 1.50 / 2.61 s | 1.42 / 2.57 s |

| Mechanism | Independent TP / FP / FN | Precision | Recall | Development F1 | Independent F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Antibody | 2 / 0 / 7 | 100.0% | 22.2% | 0.875 | 0.364 |
| Rewind | 25 / 0 / 2 | 100.0% | 92.6% | 1.000 | 0.962 |
| Butterfly | 8 / 0 / 4 | 100.0% | 66.7% | 1.000 | 0.800 |
| Bridge | 19 / 0 / 8 | 100.0% | 70.4% | 0.898 | 0.826 |
| Blindspot | 2 / 2 / 7 | 50.0% | 22.2% | 1.000 | 0.308 |

Discovery selected 87 of 93 exact gold spans, including every missed critical
evidence item. The main losses came after discovery. Exact failure wording in
the new domains often fell outside the causal verifier. Requirement detection
missed obligations expressed as conditional handoffs and “the record must
show” clauses. Dependency rules missed alternate gate names, and both premise
misses used the wording “approved workload estimate” with an explicit request
rate. The date parser found all three missing dates, but the extractor had
no companion finding to admit on those cases. Both evidence false positives
were backup proposals recorded as failed actions. Literal source checks
reported zero unsupported claims out of 64, which does not measure semantic
role correctness. All 60 outputs were schema-valid and no provider call failed.

The result retains precision and negative abstention on these synthetic
domains. Recall fell by 24.9 percentage points and positive-case coverage fell
from 95.6% to 60.0%. The development targets for recall and F1 did not carry
over to the independent split. The candidate remains experimental and
unpromoted. The existing Replay dashboard serves this aggregate as a recorded
result, separate from the 13-scenario EGER benchmark.

Independent report SHA-256:
`4a2009fe67d7f66d54702211abc0639ea0b4e2bb74b7537ed7e47d123c07aca0`.
Predictions SHA-256:
`9aab7ea0a25fd7f32bf7217deb27017cf83f9d0bc276b27ff45917a4b848f9ed`.

## Registry and rollback

The model registry starts with an existing Ollama reference, an opt-in selective profile, a pending base reference and a pending trained configuration. Show these entries without changing state. When a completed A/B/C/D test passes, an operator can explicitly approve a registry promotion. It checks the frozen test fingerprint, AutoScientist checkpoint receipt and archive hash, completed provider calls, evidence and premise F1, schema validity, abstention, and unsupported-claim rate. It requires improvement on at least one F1 metric over the candidate base. Review per-mechanism outcomes and latency before signing. Only a prior approved entry can be restored through rollback.

```powershell
.\.venv\Scripts\python.exe scripts/adaption/echo1k_registry.py --registry "$echoOutput/model-registry.json" show
.\.venv\Scripts\python.exe scripts/adaption/echo1k_registry.py --registry "$echoOutput/model-registry.json" promote --approve --reviewer REVIEWER_ID --report "$echoOutput/test-report.json" --checkpoint "$echoOutput/best-checkpoint.tgz" --checkpoint-receipt "$echoOutput/checkpoint-receipt.json"
.\.venv\Scripts\python.exe scripts/adaption/echo1k_registry.py --registry "$echoOutput/model-registry.json" rollback --approve --reviewer REVIEWER_ID
```

The registry records reviewer decisions, artifact hashes and evaluation results. Its local reviewer ID is an audit entry supplied by the operator. Launch, full paired testing, checkpoint serving and promotion are pending.
