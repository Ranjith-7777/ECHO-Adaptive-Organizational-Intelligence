# Generative AI and semantic memory

## Local Ollama

The optional Compose override uses Qwen 3 4B Instruct and Nomic Embed Text v1.5 (768 dimensions). It keeps inference on this machine, disables Ollama cloud features, and publishes Ollama only on loopback. It expects a Docker Desktop GPU runtime. If running Ollama natively instead, set the provider modes and base URLs described below. Ollama local mode needs no API key.

```powershell
$env:ECHO_API_PORT='18000'
$env:ECHO_WEB_PORT='15173'
# Set only for the isolated development demo without Google credentials.
$env:ECHO_DEMO_ENABLED='true'
docker compose -f docker-compose.yml -f docker-compose.ollama.yml up -d ollama
docker compose -f docker-compose.yml -f docker-compose.ollama.yml exec ollama ollama pull qwen3:4b-instruct-2507-q4_K_M
docker compose -f docker-compose.yml -f docker-compose.ollama.yml exec ollama ollama pull nomic-embed-text:v1.5
docker compose -f docker-compose.yml -f docker-compose.ollama.yml up -d --build
```

For native Ollama, use `ECHO_LLM_PROVIDER=ollama` and `ECHO_EMBEDDING_PROVIDER=ollama` with the same model IDs, `ECHO_EMBEDDING_DIMENSIONS=768`, and both base URLs set to `http://127.0.0.1:11434/v1` for a native API or `http://host.docker.internal:11434/v1` for a Docker API. The Ollama endpoint must be reachable from the API runtime.

## Hosted options

Use your approved provider account and verify its limits before enabling it. Keys belong in the ignored root `.env` or a deployment secret store. Set `ECHO_LLM_PROVIDER=openai_compatible`, then use the corresponding `ECHO_LLM_BASE_URL`, `ECHO_LLM_MODEL`, and `ECHO_LLM_API_KEY_ENV` below. Define the named credential variable in that same environment.

| Provider | Base URL | Example chat model | Key variable and source |
|---|---|---|---|
| Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | `gemini-4-hydrogen` | `GEMINI_API_KEY` from [Google AI Studio](https://aistudio.google.com/apikey) |
| OpenAI | `https://api.openai.com/v1` | `gpt-4.1-mini` | `OPENAI_API_KEY` from the [API keys dashboard](https://platform.openai.com/api-keys) |
| Groq | `https://api.groq.com/openai/v1` | `openai/gpt-oss-20b` | `GROQ_API_KEY` from the [Groq keys dashboard](https://console.groq.com/keys) |

Choose embeddings independently. For OpenAI, set `ECHO_EMBEDDING_PROVIDER=openai_compatible`, `ECHO_EMBEDDING_BASE_URL=https://api.openai.com/v1`, `ECHO_EMBEDDING_MODEL=text-embedding-3-small`, `ECHO_EMBEDDING_DIMENSIONS=1536` and `ECHO_EMBEDDING_API_KEY_ENV=OPENAI_API_KEY`. Google documents `gemini-embedding-001` at the same Gemini compatibility URL with a default 3072-dimensional output. For Groq generation use a separate compatible embedder.

See the official [Gemini compatibility](https://ai.google.dev/gemini-api/docs/openai), [OpenAI model](https://platform.openai.com/docs/models/gpt-4.1-mini), [Groq compatibility](https://console.groq.com/docs/openai), and [Ollama compatibility](https://docs.ollama.com/api/openai-compatibility) references.

## Verification

The authenticated AI status panel distinguishes provider configuration from observed successes and authorized index availability. It reports the most recent call latency and token usage if the provider supplies it. Diagnostics do not test a provider by making a billable call.

Opt in to sending each synthetic or approved document to the configured provider at upload. Guard checks run only on explicit submission. Generated Guard advisories are separate from deterministic verdicts. Ask keeps up to three previous questions in the browser and accepts an explicit historical cutoff. Evidence is filtered before retrieval or provider context construction.

The pgvector records are isolated by model, base URL, dimension, and the Nomic retrieval prefix version where applicable. Backfill approved documents by ID using `python -m app.backfill_embeddings DOC_ID ...` from `backend` with the configured database and provider environment. Existing vectors for that representation and model are reused. Switching models leaves the old index intact and requires backfill for the new model.

Run the opt-in acceptance test against a disposable PostgreSQL database with pgvector and an Ollama server:

```powershell
$env:ECHO_LIVE_OLLAMA_URL='http://127.0.0.1:11434/v1'
# Set ECHO_TEST_DATABASE_URL to a disposable PostgreSQL database before running.
.\.venv\Scripts\python.exe -m pytest backend/tests/test_live_intelligence.py -s -q
```

The acceptance test uses fictional data and a disposable schema. It tests real generation and embeddings. Google claims are supplied by a controlled test fixture.
