from contextlib import asynccontextmanager, contextmanager
from collections import Counter

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse
from pydantic import AwareDatetime

from .config import get_settings
from .engine import CONNECTION_CEILING, ReasoningEngine, request_scope
from .auth import Identity, LEGACY, identity, router as auth_router
from .evidence import authorized_view, normalize, verified_citation
from . import feedback
from . import shadow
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
    now_utc,
)
from .replay import run_replay
from .adaption_examples import DATA, read_artifact, replay_report
from .providers import OpenAICompatibleProvider, build_providers
from .postgres import PostgresRepository
from .registry import PREMISE_ALIASES, PREMISE_REGISTRY
from .seed import seed
from .services import ask, ingest
from .routing import dependency_graph, route_revision_impacts
from .proactive import proposal_brief
from .retrieval import model_id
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
def raw_records(*, write: bool):
    with (repository.session(write=write) if repository else store.lock) as memory:
        yield memory if repository else store


@contextmanager
def records(actor: Identity, *, write: bool = False, cutoff=None):
    with raw_records(write=write) as memory:
        view = authorized_view(memory, actor, cutoff)
        existing_documents = set(view.documents)
        counts = {name: len(getattr(view, name)) for name in ("premises", "dependencies", "intelligence")}
        yield view
        if write:
            for name, count in counts.items():
                getattr(memory, name).extend(getattr(view, name)[count:])
            for name in ("documents", "experiences", "evaluations", "alternatives"):
                getattr(memory, name).update(getattr(view, name))
            for key in view.documents.keys() - existing_documents:
                route_revision_impacts(memory, view.documents[key], actor)


app = FastAPI(title="ECHO API", version="0.1.0", description="Premise-aware organizational memory", lifespan=lifespan)
app.state.database_url = lambda: repository.url if repository else None
app.include_router(auth_router)
app.include_router(shadow.build_router(lambda: repository, settings))


@app.exception_handler(RequestValidationError)
async def validation_error(_request, error):
    return JSONResponse({"detail": [{"loc": issue["loc"], "msg": issue["msg"], "type": issue["type"]}
                                    for issue in error.errors()]}, status_code=422)


class RequestSizeLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > settings.max_request_bytes:
                await JSONResponse({"detail": "Request exceeds size limit"}, status_code=413)(scope, receive, send)
                return
            if not message.get("more_body", False):
                break

        delivered = False

        async def buffered():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, buffered, send)


app.add_middleware(RequestSizeLimit)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def prevent_api_caching(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "storage": "postgresql" if repository else "memory", "llm_provider": providers.llm_name, "embedding_provider": providers.embedding_name}


@app.get("/health/provider")
def provider_health():
    llm = providers.llm
    configured = isinstance(llm, OpenAICompatibleProvider)
    return {"provider": providers.llm_name, "model_configured": configured,
            "credential_present": configured and llm.credential_present,
            "successful_call_observed": configured and llm.last_success,
            "last_latency_ms": getattr(llm, "last_latency_ms", None),
            "last_total_tokens": getattr(llm, "last_total_tokens", None)}


def provider_status(adapter, name, fallback):
    if isinstance(adapter, OpenAICompatibleProvider):
        state = adapter.last_status if adapter.credential_present else "unavailable"
        return {"provider": name, "model": adapter.model, "state": state,
                "last_success_at": adapter.last_success_at, "last_operation": adapter.last_operation,
                "latency_ms": adapter.last_latency_ms, "tokens": adapter.last_total_tokens,
                "successful_calls": adapter.successful_calls, "reported_tokens": adapter.reported_tokens,
                "fallback": fallback}
    return {"provider": name, "model": None, "state": "fallback", "fallback": fallback}


@app.get("/api/ai/status")
def ai_status(actor: Identity = Depends(identity)):
    embedder = providers.embedder
    with records(actor) as memory:
        approved = [doc.id for doc in memory.documents.values() if doc.share_with_provider]
        indexed = bool(approved and isinstance(embedder, OpenAICompatibleProvider)
                       and memory.vector_inventory and memory.vector_inventory(approved, model_id(embedder)))
    return {"generation": provider_status(providers.llm, providers.llm_name, "deterministic"),
            "embedding": provider_status(embedder, providers.embedding_name, "local hash"),
            "semantic_index_available": indexed}


@app.post("/api/guard/evaluate", response_model=Evaluation)
def evaluate(request: EvaluateRequest, actor: Identity = Depends(identity)) -> Evaluation:
    with records(actor, write=True, cutoff=request.as_of) as memory:
        evaluation = ReasoningEngine(memory, providers).evaluate(request)
        evaluation.owner = actor.name
        evaluation.organization_id = actor.organization_id
        evaluation.department_id = actor.department_id
        evaluation.owner_user_id = actor.name if actor.organization_id != LEGACY else None
        alert_count = len(memory.intelligence)
        evaluation.intelligence = proposal_brief(memory, actor, request, providers, evaluation)
        if request.as_of:
            del memory.intelligence[alert_count:]
        return evaluation


@app.get("/api/guard/evaluations/{evaluation_id}", response_model=Evaluation)
def get_evaluation(evaluation_id: str, actor: Identity = Depends(identity)) -> Evaluation:
    with records(actor) as memory:
        if evaluation_id not in memory.evaluations:
            raise HTTPException(404, "Evaluation not found")
        return memory.evaluations[evaluation_id]


@app.post("/api/guard/evaluations/{evaluation_id}/answer", response_model=Evaluation)
def answer_evaluation(evaluation_id: str, answer: PremiseAnswer, actor: Identity = Depends(identity)) -> Evaluation:
    with records(actor, write=True) as memory:
        if evaluation_id not in memory.evaluations:
            raise HTTPException(404, "Evaluation not found")
        evaluation = memory.evaluations[evaluation_id]
        if answer.key not in {q.premise_key for q in evaluation.questions} | evaluation.draft_answers.keys():
            raise HTTPException(422, "Answer does not match an open premise question")
        if answer.key in {CONNECTION_CEILING, "service.replica_count", "service.connections_per_replica"}:
            unit = PREMISE_REGISTRY[answer.key].unit
            value = answer.value
            minimum = 0 if answer.key == CONNECTION_CEILING else 1
            if (type(value) not in (int, float) or value < minimum
                    or (isinstance(value, float) and not value.is_integer())
                    or answer.unit not in (None, unit)):
                raise HTTPException(422, f"Enter a whole number of {unit} of at least {minimum}")
            answer = answer.model_copy(update={"unit": unit, "value": int(value)})
        elif type(answer.value) not in (int, float) or not 0 <= answer.value < float("inf"):
            raise HTTPException(422, "Enter a finite non-negative value")
        if answer.evidence:
            cutoff = evaluation.request.as_of
            document = memory.documents.get(answer.evidence.document_id)
            verified = document and verified_citation(document, answer.evidence.quote)
            scope = request_scope(evaluation.request, "nexus" if actor.organization_id == LEGACY else actor.organization_id)
            if not verified or not any(
                p.key == answer.key and p.value == answer.value and p.evidence
                and p.evidence.document_id == verified.document_id
                and normalize(p.evidence.quote) == normalize(answer.evidence.quote)
                and (cutoff is None or (p.known_at <= cutoff and p.valid_from <= cutoff
                     and (p.valid_to is None or cutoff < p.valid_to)))
                and all(getattr(p.scope, field) == getattr(scope, field)
                        for field in ("project", "service", "environment", "resource"))
                for p in memory.premises
            ):
                raise HTTPException(422, "Evidence must support this value, scope and cutoff")
            answer = answer.model_copy(update={"evidence": verified})
        updated = ReasoningEngine(memory, providers).answer(evaluation, answer)
        proposal_memory = authorized_view(memory, actor, updated.request.as_of) if updated.request.as_of else memory
        updated.intelligence = proposal_brief(proposal_memory, actor, updated.request, providers, updated)
        return updated


@app.post("/api/documents/ingest", response_model=IngestResponse)
def ingest_document(request: IngestRequest, actor: Identity = Depends(identity)) -> IngestResponse:
    if len(request.content) > settings.max_upload_chars:
        raise HTTPException(413, "Upload exceeds character limit")
    if actor.organization_id == LEGACY and (not request.access_roles or not set(request.access_roles) <= actor.roles):
        raise HTTPException(403, "Invalid document access roles")
    if "\0" in request.content or len(request.content.strip()) < 10:
        raise HTTPException(422, "Provide at least 10 characters of plain text")
    if actor.profile:
        request = request.model_copy(update={"team": actor.profile["department_name"], "access_roles": ["member"]})
    with records(actor, write=True) as memory:
        existing = set(memory.documents)
        response = ingest(memory, request, providers, actor)
        doc = response.document
        if doc.id not in existing and doc.doc_type == "proposal" and doc.doc_date <= now_utc():
            proposal = EvaluateRequest(project=doc.project, service=doc.service or "", resource=doc.resource,
                                       environment=doc.environment or "production", text=doc.content)
            response.intelligence = proposal_brief(memory, actor, proposal, providers, source=doc)
    with records(actor) as memory:
        related = [item for item in reversed(memory.intelligence)
                   if item.trigger_document_id == doc.id or any(c.document_id == doc.id for c in item.citations)]
    response.intelligence = list({item.id: item for item in [*response.intelligence, *related]}.values())[:8]
    return response


@app.get("/api/documents")
def document_list(view: str = Query("personal", pattern="^(personal|department|organization)$"),
                  actor: Identity = Depends(identity)):
    with records(actor) as memory:
        return [doc.model_dump(exclude={"content", "analysis", "source_metadata", "content_hash", "access_roles",
                                         "extraction_version", "documented_requirements"})
                for doc in sorted(memory.documents.values(), key=lambda item: item.uploaded_at, reverse=True)
                if (view == "personal" and (doc.owner_user_id == actor.name or actor.organization_id == LEGACY)
                    or view == "department" and doc.department_id == actor.department_id and doc.visibility != "PRIVATE"
                    or view == "organization" and doc.visibility == "ORGANIZATION")]


@app.get("/api/documents/{document_id}")
def document_detail(document_id: str, actor: Identity = Depends(identity)):
    with records(actor) as memory:
        if document_id not in memory.documents:
            raise HTTPException(404, "Document not found")
        return memory.documents[document_id]


@app.get("/api/premises/history", response_model=list[PremiseRevision])
def premise_history(key: str | None = Query(default=None), as_of: AwareDatetime | None = None, actor: Identity = Depends(identity)) -> list[PremiseRevision]:
    with records(actor, cutoff=as_of) as memory:
        return memory.premise_history(PREMISE_ALIASES.get(key, key) if key else None)


@app.get("/api/memory/relationships")
def memory_relationships(as_of: AwareDatetime | None = None, actor: Identity = Depends(identity)):
    with records(actor, cutoff=as_of) as memory:
        nodes, outgoing = dependency_graph(memory)
        edges = [{"source": source, "source_label": nodes[source].title if source in nodes else source,
                  "target": target, "target_label": nodes[target].title, "citation": citation}
                 for source, targets in outgoing.items() for target, citation in targets]
        return {
            "experiences": sorted(memory.experiences.values(), key=lambda exp: exp.known_at, reverse=True)[:100],
            "premises": memory.premise_history()[-100:],
            "alternatives": list(memory.alternatives.values())[:100],
            "edges": edges[:150],
            "butterfly_paths": [path for item in reversed(memory.intelligence) if item.mechanism == "BUTTERFLY"
                                for path in item.dependency_paths][:50],
        }


@app.get("/api/intelligence", response_model=list[IntelligenceItem])
def intelligence(view: str = Query("all", pattern="^(all|personal|department)$"),
                 as_of: AwareDatetime | None = None,
                 actor: Identity = Depends(identity)) -> list[IntelligenceItem]:
    with records(actor, cutoff=as_of) as memory:
        return [item for item in reversed(memory.intelligence)
                if view == "all" or actor.organization_id == LEGACY
                or view == "personal" and item.owner_user_id == actor.name
                or view == "department" and item.department_id == actor.department_id]


@app.post("/api/ask", response_model=AskResponse)
def ask_echo(request: AskRequest, actor: Identity = Depends(identity)) -> AskResponse:
    with records(actor, cutoff=request.as_of) as memory:
        return ask(memory, request, providers)


@app.post("/api/replay/run", response_model=ReplayMetrics)
def replay(actor: Identity = Depends(identity)) -> ReplayMetrics:
    return run_replay()


@app.get("/api/replay/adaption")
def adaption_replay(actor: Identity = Depends(identity)):
    return replay_report()


@app.post("/api/intelligence/{alert_id}/feedback")
def submit_feedback(alert_id: str, request: feedback.FeedbackSubmission, actor: Identity = Depends(identity)):
    with raw_records(write=True) as memory:
        return feedback.submit(memory, actor, alert_id, request)


@app.get("/api/feedback")
def list_feedback(actor: Identity = Depends(identity)):
    with raw_records(write=False) as memory:
        return {"can_review": feedback.may_review(actor), "items": list(feedback.visible_records(memory, actor))}


@app.post("/api/feedback/{feedback_id}/review")
def review_feedback(feedback_id: str, request: feedback.FeedbackReview, actor: Identity = Depends(identity)):
    with raw_records(write=True) as memory:
        return feedback.review(memory, actor, feedback_id, request)


@app.get("/api/feedback/candidates")
def feedback_candidates(actor: Identity = Depends(identity)):
    if not feedback.may_review(actor):
        raise HTTPException(403, "An organization reviewer is required")
    with raw_records(write=False) as memory:
        candidates = list(feedback.candidates(memory, actor))
    if settings.shadow_enabled:
        candidates.extend(shadow.approved_candidates(repository, actor))
    return candidates


@app.get("/api/replay/adaptive")
def adaptive_dashboard(actor: Identity = Depends(identity)):
    benchmark, _ = read_artifact(DATA / "adaptive_benchmark.json")
    connection, _ = read_artifact(DATA / "adaption_connectivity.json")
    versions, _ = read_artifact(DATA / "adaption_versions.json")
    training, _ = read_artifact(DATA / "echo_adapt_run.json")
    paired, _ = read_artifact(DATA / "echo_adapt_comparison.json")
    if (
        not training
        or paired.get("run_id") != training.get("run_id")
        or paired.get("checkpoint_sha256") != training.get("checkpoint", {}).get("sha256")
        or paired.get("split_sha256") != training.get("test_sha256")
        or paired.get("split") != "test"
        or paired.get("cases") != 60
    ):
        paired = {}
    examples, _ = read_artifact(DATA / "echo_adapt_examples.json")
    recorded = (
        examples.get("cases", [])
        if paired
        and examples.get("split_sha256") == paired.get("split_sha256")
        and examples.get("predictions_sha256") == paired.get("predictions_sha256")
        else []
    )
    with raw_records(write=False) as memory:
        feedback_counts = Counter(row.status for row in feedback.visible_records(memory, actor))
        candidate_counts = {
            "pending": sum(1 for _ in feedback.candidates(memory, actor, pending=True)),
            "approved": sum(1 for _ in feedback.candidates(memory, actor)),
        }
    from .promotion import configured_pack

    promotion, _ = configured_pack(settings, getattr(providers.llm, "model", None))
    return {
        "benchmark": benchmark or None, "connection": connection or None,
        "training": training or None,
        "training_comparison": paired or None,
        "recorded_extractions": recorded,
        "dataset_versions": versions.get("versions", []),
        "history": [report] if (report := replay_report()) else [],
        "feedback": dict(feedback_counts), "candidates": candidate_counts,
        "model": getattr(providers.llm, "model", None),
        "configuration": (
            "disabled provider" if providers.llm_name == "disabled" else
            f"promoted {promotion['version']}" if promotion else
            "original (promotion manifest rejected)" if settings.adaption_promotion_file else
            "selective (opt-in)" if settings.selective_extraction_enabled else
            "Adaption examples (opt-in)" if settings.adaption_examples_enabled else "original"
        ),
        "promoted_version": promotion["version"] if promotion else None,
        **({"shadow_available": True} if settings.shadow_enabled and repository and actor.profile else {}),
    }

