# Adaption Labs for ECHO

See [ECHO-1K supervised fine-tuning](ECHO_1K.md) for the synthetic AutoScientist corpus, training plan, independent evaluation and model registry.

The offline Adaption workflow uses ECHO's Extraction schema and premise registry. Optional local few-shot retrieval adds approved examples to provider-approved document extraction. EGER, authorization, temporal filtering, Guard verdicts and alert routing are unchanged.

## What was measured

- The official Python package installed in the existing environment was adaption 0.20.0. An authenticated datasets.list request returned HTTP 200.
- Adaption ingested all 25 rows in dataset 4a22533f-69b6-4d52-bcea-9d593a3c7d66. The existing run succeeded and exported 25 rows.
- The estimate-only request for the recipe below quoted 1 credit and 11 minutes. An estimate is a quote for that configuration; refresh it immediately before launch.
- The tabular dataset returned HTTP 400 for the document-preprocessing quote. A separate placeholder HTML probe with no organizational content (45a5a31e-512d-4b5c-bfff-54ed75e2c2c6) returned a team balance of 1,250 credits and a final quote of 1 credit for extracting the probe. Extraction was never launched. The probe is separate from the instruction dataset.
- Only the existing submitted run (dataset-57fe702c-59c9-4012-9a9f-9c63e1ec6d1a-1796488570778) is followed here. No additional external job or model training was started.
- The team balance observed after submission was 1,249 credits, versus 1,250 before submission. The estimate was 1 credit. Read-only run metadata does not itemize settled charges or expose the applied recipe flags.
- The dataset evaluation endpoint returned null for both status and quality before adaptation.

## Data design

The 17 existing Nexus documents, 13 Replay scenarios, and the ECHO extraction schema were reviewed. Replay reuses Nexus documents, so the training split uses newly authored fictional sources. This prevents training on Replay's own source text. The independently authored 15-row local holdout has different sources and stays outside upload. The validator checks normalized exact overlap against the Nexus documents, the direct Guard Replay prompts, and the other split. This is a small controlled dataset, with no claim of semantic deduplication or real-world representativeness.

| Split | Rows | Examples per mechanism | Exact citation spans checked | Empty targets |
| --- | ---: | ---: | ---: | ---: |
| Training | 25 | 5 | 21 | 11 |
| Local holdout | 15 | 3 | 13 | 5 |

Each row carries example_id, mechanism, scenario, instruction, input, and output. The mapped fields are instruction for prompt, input for context, and output for completion. Completion is a JSON string conforming to ECHO Extraction, with exact source quotes. Empty objects model abstention. The corpus includes explicit causal failures, successful solutions, incompatible prerequisites, changed budgets and capacity values, formal requirements, safe lookalikes, optional requirements, and speculative conditions. Mechanism and scenario are provenance fields, not mapped prompt or completion columns. See the [official introduction](https://docs.adaptionlabs.ai/adaptive-data/overview) and [configuration reference](https://docs.adaptionlabs.ai/adaptive-data/configure-adaptive-data).

The completion target is extraction, not a Guard verdict. Antibody uses causal failures and failed actions, Rewind uses decisions and approved or prohibited premises, Butterfly uses explicit dependencies and revised premises, Bridge separates success evidence from preconditions and operating context, and Blindspot extracts explicit requirements. Canonical key and numeric validators reuse ECHO's registry, including normalizing requests/second to requests/minute after checking the original numeric evidence.

## SDK and workflow

From the repository root in PowerShell:

~~~powershell
uv pip install --python .\.venv\Scripts\python.exe -r scripts\adaption\requirements.txt
$python = '.\.venv\Scripts\python.exe'
$adaptive = 'scripts\adaption\adaptive_data.py'
$evaluation = 'scripts\adaption\evaluate.py'
& $python $adaptive prepare
& $python $adaptive check
& $python $adaptive upload
& $python $adaptive status
& $python $adaptive estimate
~~~

The SDK uses the process ADAPTION_API_KEY or reads just that field from the ignored root .env. The client pins the official production API host. Output contains statuses and estimates, without the key, signed upload URLs or response bodies. Upload is restricted to regenerated synthetic training JSONL. It reuses the local upload receipt on subsequent runs. Keep scripts/adaption/output/upload-receipt.json on this machine to avoid duplicate uploads.

| Task | SDK |
| --- | --- |
| Authenticate and inspect | datasets.list, datasets.get_status, datasets.wait_for_completion |
| Upload | datasets.upload_file |
| Quote and adapt | datasets.adapt with estimate=True for the quote |
| Read document-preprocessing quote and team balance | datasets.get_preprocessing_credits with a document dataset ID |
| Retrieve pipeline evaluation | datasets.get_evaluation |
| Export | datasets.download with file_format="jsonl" |

The SDK also supports dataset augmentation, translation/localization, trajectories, AutoScientist, and Responses inference. These are separate operations. The proposed first experiment enables deduplication and a Blueprint that requires the ECHO schema, verbatim evidence, uncertainty, and restricted premise keys. It disables prompt rephrasing, reasoning traces, and web grounding to preserve fixture text and make any drift attributable to the adaptation run itself. Grounding in ECHO means grounding to the supplied source. [Official quickstart](https://docs.adaptionlabs.ai/adaptive-data-quickstart), [adapt API](https://docs.adaptionlabs.ai/api/python/resources/datasets/methods/adapt/), [preprocessing quote API](https://docs.adaptionlabs.ai/api/python/resources/datasets/methods/get_preprocessing_credits/)

Monitor, export, and review the existing run without launching another job:

~~~powershell
$dataset = '4a22533f-69b6-4d52-bcea-9d593a3c7d66'
$run = 'dataset-57fe702c-59c9-4012-9a9f-9c63e1ec6d1a-1796488570778'
& $python $adaptive follow --dataset-id $dataset --run-id $run --output scripts/adaption/output/existing-run.jsonl
& $python $adaptive quality
& $python scripts/adaption/review_export.py scripts/adaption/output/existing-run.jsonl --dataset-id $dataset --run-id $run --output backend/app/data/adaption_examples.json
~~~

The review checker matches sources against reviewed synthetic inputs. It rejects duplicate or unknown sources, malformed JSON, nonverbatim quotes, unsupported premise keys or values, unsupported dates, and outputs that disagree with reviewed facts, mechanisms, prerequisites, or abstentions. It records rejected row reasons and the export digest. Provider quality scores and ECHO acceptance measure different things.

## Compare baseline and adapted extraction

Both conditions use the same local model, independent holdout, runtime prompt and schema, JSON mode, temperature 0 and maximum 2,400 output tokens. The enhanced condition adds up to two relevant reviewed synthetic examples. Retrieval skips exact duplicates and uses shared words and extraction concepts locally. This is few-shot prompting. Enable it for new provider-approved ingestions with ECHO_ADAPTION_EXAMPLES_ENABLED=true and restart the API. The default is off. Identical existing uploads remain idempotent, and reusable extraction analyses include the example pack digest.

~~~powershell
$model = 'qwen3:4b-instruct-2507-q4_K_M'
& $python $evaluation predict-local --runtime --model $model --output scripts/adaption/output/runtime-baseline.jsonl
& $python $evaluation predict-local --enhanced --model $model --output scripts/adaption/output/runtime-enhanced.jsonl
& $python $evaluation compare --baseline scripts/adaption/output/runtime-baseline.jsonl --adapted scripts/adaption/output/runtime-enhanced.jsonl
& $python scripts/adaption/record_report.py --dataset-id $dataset --run-id $run --pack backend/app/data/adaption_examples.json --export scripts/adaption/output/existing-run.jsonl --baseline scripts/adaption/output/runtime-baseline.jsonl --enhanced scripts/adaption/output/runtime-enhanced.jsonl --output scripts/adaption/output/replay-report.json
~~~

For another runner, write one JSONL object per example containing example_id and output, where output is the raw Extraction JSON string. Do not pass gold outputs to inference. Comparison reports schema validity, rows whose emitted spans are all grounded, canonical premise validity, abstention correctness, exact critical-evidence precision/recall/F1 and canonical-premise precision/recall/F1. Row validity rates alone can mask omissions because abstaining emits no invalid citations. Critical-evidence scoring uses exact field/span pairs, so a differently bounded but valid quote can score as a miss. The goal is to test regression and measure improvement on a fixed independent set before considering any integration into the runtime.

Publish the reviewed aggregate as backend/app/data/adaption_report.json. The authenticated Replay panel reads that artifact without calling Adaption or running inference. Use new local filenames for repeat measurements.

### Historical and runtime baseline

The earlier benchmark prompt produced evidence F1 0.32, grounded premise F1 0.50 and 10/15 schema-valid outputs. That prompt differed from ECHO's ingestion prompt. The new runtime baseline on the same 15 cases yielded evidence F1 0.258, grounded premise F1 0.421, 15/15 schema-valid outputs and 2,304 ms median response latency.

### Verified export and paired result

Adaption's dataset-quality API reported 6.0 → 6.7 out of 10 (C → C). The downloaded JSONL has SHA-256 8cd394caed8bedff203d07812d1d07cd8a82bcefb97f1aa0d65549149f0d4772. Comparing the provider columns with the source showed 21 completion text changes and no prompt text changes, including serialization changes. ECHO accepted 18 rows and rejected 7. Six disagreed with the adjudicated extraction targets and one could not be parsed into the schema. The accepted rows included 13 Markdown-wrapped JSON objects and three keyed premise objects, which were normalized without filling in missing facts. All accepted targets matched the reviewed original labels after normalization. The only accepted Bridge example was an abstention.

| Paired metric | Original | With retrieved examples |
| --- | ---: | ---: |
| Exact critical-evidence F1 | 0.258 | 0.500 |
| Grounded canonical-premise F1 | 0.421 | 0.667 |
| Schema-valid responses | 15/15 | 13/15 |
| Correct abstentions | 1/5 | 0/5 |
| Median local response latency | 2,304 ms | 2,296 ms |
| Cases using retrieved examples | 0/15 | 13/15 |

| Mechanism evidence F1 | Original | With retrieved examples |
| --- | ---: | ---: |
| Antibody | 0.667 | 0.667 |
| Rewind | 0.800 | 0.500 |
| Butterfly | 0.667 | 0.800 |
| Bridge | 0.000 | 0.000 |
| Blindspot | 0.000 | 0.667 |

Keep the enhancement opt-in due to regressions in syntax validity, abstention and Rewind. The latency difference is small and comes from one sequential run per mode. These results compare example-free prompting with retrieved examples vetted from a real Adaption export. They do not isolate the contribution of Adaptive Data transformation from the contribution of few-shot prompting or example selection. No model weights changed.

## Feedback-driven Adaptive Intelligence

The earlier 15-case holdout is now development data. A new 15-case evaluation-only corpus has five abstention controls and is kept out of version preparation, uploads and retrieval. Exact overlap checks exclude known held-out text and fragments; they cannot guarantee semantic independence from arbitrary future paraphrases. All four arms used the same local model, schema, temperature 0, JSON mode and 2,400-token output cap, with rotating per-case request order.

| Fresh holdout | Evidence F1 | Grounded premise F1 | Output schema | Correct abstention | Median latency |
| --- | ---: | ---: | ---: | ---: | ---: |
| A. Original | 0.194 | 0.381 | 15/15 | 2/5 | 2,517 ms |
| B. Reviewed original examples | 0.643 | 0.615 | 15/15 | 3/5 | 2,453 ms |
| C. Reviewed Adaption export | 0.583 | 0.727 | 14/15 | 3/5 | 2,280 ms |
| D. Selective retrieval and validation | 0.632 | 1.000 | 15/15 | 5/5 | 1,939 ms |

D retrieved examples for 14 cases and selected a contrasting target when relevant. No D response required fallback in this run; tests exercised invalid and uncertain output. The benchmark scores the extraction layer. Production ingestion retains the deterministic text extractor on fallback and filters uncertain text matches in selective mode. D had no critical-evidence false positives and missed seven targets. B did better on overall evidence F1 and was the only arm with a nonzero Bridge F1 (0.444). The small test and one run per case limit conclusions about generalization and latency.

Both example-based modes remain off by default. ECHO_SELECTIVE_EXTRACTION_ENABLED=true opts into D for new provider-approved ingestions. This is separate from approving a promotion. To reproduce the comparison without changing the independent cases:

~~~powershell
.\.venv\Scripts\python.exe scripts/adaption/benchmark_adaptive.py --report scripts/adaption/output/fresh-repeat.json --out scripts/adaption/output/fresh-repeat-predictions.jsonl
~~~

### Dashboard and review walkthrough

1. Sign in to the local demo and open Replay → Adaptive Intelligence. The dashboard shows the latest recorded 60-case ECHO-1K result, the observed connection check and credit balance, dataset versions and history, and the active configuration. The four-arm, 15-case comparison described above is archived in the offline Replay artifact. Opening the dashboard incurs no provider call.
2. On an authorized alert choose Give feedback. Mark it useful or irrelevant, report incorrect evidence, correct a premise, identify a missing experience, or correct the explanation. Candidate-forming feedback requires a verbatim quote from an accessible document. The original alert, correction, evidence, available model and extraction versions, and timestamp are retained in PostgreSQL.
3. An organization reviewer opens Adaptive Intelligence to review accessible feedback. Demo Engineering is the reviewer in the isolated synthetic organization. Reviewers cannot approve their own feedback or view another user's personal alert. Feedback review leaves premises, alert logic and verdicts unchanged.
4. Download reviewed candidates as a reviewer. Candidate formation requires an approved correction, an organization-visible source and existing provider-sharing consent. Free-text commentary and original alert details do not enter the candidate output. Confirm rights to the exact export before uploading it externally.

### Versioning and approval

The local version beginning 61b3f1bcf8da7071 contains 25 reviewed synthetic rows. It has not been uploaded. For a reviewed candidate export, use --reviewed below; omit it to reproduce the curated synthetic version.

~~~powershell
$python = '.\.venv\Scripts\python.exe'
$life = 'scripts\adaption\lifecycle.py'
& $python $life prepare --reviewed PATH_TO_APPROVED_CANDIDATES.json
# Substitute the full SHA shown by prepare. External steps require their own approval.
& $python $life upload FULL_SHA --approve-upload
& $python $life estimate FULL_SHA
& $python $life launch FULL_SHA --approve-spend --max-credits APPROVED_CAP
& $python $life export FULL_SHA --output scripts/adaption/output/version-export.jsonl
~~~

The SHA identifies exact dataset bytes. The versioner validates grounded Extraction JSON, excludes the known evaluation and development examples, deduplicates identical sources and rejects conflicting labels. The launcher checks the latest estimate and writes a local lock before submitting a billable operation. After an ambiguous failure, reconcile the lock with the remote dashboard; do not blindly retry. Review the downloaded output before evaluating a new pack. A synthetic-only snapshot publishes version status without leaking other workspace dataset versions.

Use lifecycle.py reject with --pack, --evaluation, --output and --reason to record a rejection. A promotion uses promote and --approve-promotion with the same inputs. The gate requires the exact pack digest, actual example retrieval, at least 15 held-out cases, better evidence F1 than A, and no regressions in premise F1, raw/output schema validity or abstention. Deployment separately requires setting ECHO_ADAPTION_PROMOTION_FILE to the reviewed manifest; the serving process checks artifacts, model and digests. No configuration was promoted.

### AutoScientist options and cost

The authenticated catalog returned HTTP 200 with 17 models. Qwen/Qwen3-4B-Base, Qwen/Qwen3.5-4B and Qwen/Qwen3.5-2B each advertised SFT and DPO along with LoRA and full-weight training. The read-only sizing endpoint returned LoRA rank 16, one epoch, learning rate 0.00005, and maximum batch for all three at the 1,000-row planning size.

The first proposed experiment is instruction SFT on Qwen/Qwen3-4B-Base with LoRA. Qwen/Qwen3.5-2B is a smaller serving option. A local 25-row prompt/completion sample is ready, below the documented 1,000-row minimum for these instruction models. DPO requires at least 12,000 preference rows. No augmentation or training was launched. Reproduce the sample with lifecycle.py prepare-training FULL_SHA --output scripts/adaption/output/autoscientist-instruction-sample.jsonl.

AutoScientist's public creation endpoint has no estimate mode, and the read-only recommendation does not quote training credits or ETA. The observed balance was 1,249 credits. The earlier 1-credit, 11-minute Adaptive Data quote applies only to the prior 25-row adaptation recipe. Obtain an account quote for the planned training model, valid reviewed dataset and iteration budget before considering launch. [Supported models](https://docs.adaptionlabs.ai/autoscientist/supported-models/) · [Sizing API](https://docs.adaptionlabs.ai/api/resources/autoscientist/methods/recommend_hyperparams) · [Estimate availability](https://docs.adaptionlabs.ai/tools/mcp/)

AutoScientist documents checkpoint download after success. ECHO can target a serving runtime with a compatible Chat Completions interface after verifying authentication, model ID and JSON output. There is no verified hosted inference route for an ECHO-trained checkpoint, and exported weights or adapters may require serving setup. [Checkpoint export](https://docs.adaptionlabs.ai/autoscientist-quickstart/)
