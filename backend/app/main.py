import re
from contextlib import asynccontextmanager, contextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import AwareDatetime

from .config import get_settings
from .engine import CONNECTION_CEILING, ReasoningEngine, request_scope
from .models import (
    AskRequest,
    AskResponse,
    EvaluateRequest,
    Evaluation,
    IngestRequest,
    IngestResponse,
    IntelligenceItem,
    PremiseAnswer,
    PremiseRevision,
    ReplayMetrics,
)
from .replay import run_replay
from .providers import build_providers
from .postgres import PostgresRepository
from .registry import PREMISE_REGISTRY
from .seed import seed
from .services import ask, ingest
from .store import store


settings = get_settings()
if settings.seed_demo:
    seed(store)
providers = build_providers(settings)
repository = PostgresRepository(settings.database_url, seed_demo=settings.seed_demo) if settings.database_url else None


@asynccontextmanager
async def lifespan(app: FastAPI):
    if repository:
        repository.initialize()
    yield


@contextmanager
def records(*, write: bool = False):
    if repository:
        with repository.session(write=write) as memory:
            yield memory
    else:
        with store.lock:
            yield store


app = FastAPI(title="ECHO API", version="0.1.0", description="Premise-aware organizational memory", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "storage": "postgresql" if repository else "memory", "llm_provider": providers.llm_name, "embedding_provider": providers.embedding_name}


@app.post("/api/guard/evaluate", response_model=Evaluation)
def evaluate(request: EvaluateRequest) -> Evaluation:
    with records(write=True) as memory:
        return ReasoningEngine(memory).evaluate(request)


@app.get("/api/guard/evaluations/{evaluation_id}", response_model=Evaluation)
def get_evaluation(evaluation_id: str) -> Evaluation:
    with records() as memory:
        if evaluation_id not in memory.evaluations:
            raise HTTPException(404, "Evaluation not found")
        return memory.evaluations[evaluation_id]


@app.post("/api/guard/evaluations/{evaluation_id}/answer", response_model=Evaluation)
def answer_evaluation(evaluation_id: str, answer: PremiseAnswer) -> Evaluation:
    with records(write=True) as memory:
        if evaluation_id not in memory.evaluations:
            raise HTTPException(404, "Evaluation not found")
        evaluation = memory.evaluations[evaluation_id]
        if answer.key not in {q.premise_key for q in evaluation.questions}:
            raise HTTPException(422, "Answer does not match an open premise question")
        if answer.key == CONNECTION_CEILING:
            unit = PREMISE_REGISTRY[answer.key].unit
            value = answer.value
            if (type(value) not in (int, float) or value < 0
                    or (isinstance(value, float) and not value.is_integer())
                    or answer.unit not in (None, unit)):
                raise HTTPException(422, "Enter a non-negative whole number of connections")
            quote = answer.evidence.quote
            amounts = {
                amount.replace(",", "") for amount in re.findall(r"(?<![\w.])\d+(?:,\d{3})*(?![\w.,]\d|\w)", quote)
            }
            if (str(int(value)) not in amounts
                    or not re.search(r"\b(?:ceiling|limit|max(?:imum)?|capacity|supports?)\b", quote, re.I)
                    or not all(field.strip() for field in answer.evidence.model_dump().values())):
                raise HTTPException(422, "Provide a source excerpt that states the connection ceiling")
            document = memory.documents.get(answer.evidence.document_id)
            if document and (document.project != evaluation.request.project or quote not in document.content):
                raise HTTPException(422, "The quote must occur in the cited upload for this project")
            if any(
                experience.project != evaluation.request.project
                and any(c.document_id == answer.evidence.document_id for c in experience.citations)
                for experience in memory.experiences.values()
            ):
                raise HTTPException(422, "A historical experience from another project cannot confirm this ceiling")
            # A stored extraction also carries scope and a typed value. Reusing
            # it as evidence must respect both.
            cited = [
                revision for revision in memory.premises
                if document and revision.evidence
                and revision.evidence.document_id == document.id and revision.evidence.quote == quote
            ]
            if cited and not any(
                revision.key == answer.key and revision.value == value
                and revision.scope.compatible_with(request_scope(evaluation.request))
                for revision in cited
            ):
                raise HTTPException(422, "The cited premise must support this value and scope")
            answer = answer.model_copy(update={"unit": unit, "value": int(value)})
        return ReasoningEngine(memory).answer(evaluation, answer)


@app.post("/api/documents/ingest", response_model=IngestResponse)
def ingest_document(request: IngestRequest) -> IngestResponse:
    with records(write=True) as memory:
        return ingest(memory, ReasoningEngine(memory), request, providers)


@app.get("/api/premises/history", response_model=list[PremiseRevision])
def premise_history(key: str | None = Query(default=None), as_of: AwareDatetime | None = None) -> list[PremiseRevision]:
    with records() as memory:
        return [item for item in memory.premise_history(key) if as_of is None or item.known_at <= as_of]


@app.get("/api/intelligence", response_model=list[IntelligenceItem])
def intelligence() -> list[IntelligenceItem]:
    with records() as memory:
        return list(reversed(memory.intelligence))


@app.post("/api/ask", response_model=AskResponse)
def ask_echo(request: AskRequest) -> AskResponse:
    with records() as memory:
        return ask(memory, request, providers)


@app.post("/api/replay/run", response_model=ReplayMetrics)
def replay() -> ReplayMetrics:
    with records() as memory:
        return run_replay(ReasoningEngine(memory))

