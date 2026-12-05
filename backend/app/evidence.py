import unicodedata
from dataclasses import dataclass
from datetime import datetime
from hmac import compare_digest

from fastapi import HTTPException, Request

from .config import get_settings
from .models import Citation, DocumentRecord, now_utc
from .store import MemoryStore


@dataclass(frozen=True)
class Identity:
    name: str
    roles: frozenset[str]


def identity(request: Request) -> Identity:
    settings = get_settings()
    token = request.headers.get("Authorization", "").removeprefix("Bearer ").encode()
    if settings.demo_reviewer_token and compare_digest(token, settings.demo_reviewer_token.encode()):
        return Identity("demo-reviewer", frozenset({"member", "reviewer"}))
    if settings.demo_member_token and compare_digest(token, settings.demo_member_token.encode()):
        return Identity("demo-member", frozenset({"member"}))
    if token or settings.demo_member_token or settings.env != "development":
        raise HTTPException(401, "A configured demo identity is required")
    return Identity("local-demo", frozenset({"member"}))


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def verified_citation(document: DocumentRecord, quote: str) -> Citation | None:
    normalized = normalize(quote)
    if not normalized or normalized not in normalize(document.content):
        return None
    offset = document.content.find(quote)
    locator = f"Characters {offset + 1}–{offset + len(quote)}" if offset >= 0 else "Normalized document text"
    return Citation(document_id=document.id, title=document.title, locator=locator, quote=quote)


def authorized_view(store: MemoryStore, actor: Identity, cutoff: datetime | None = None) -> MemoryStore:
    view = MemoryStore()
    cutoff = min(cutoff, now_utc()) if cutoff else now_utc()
    view.documents = {key: doc for key, doc in store.documents.items()
                      if actor.roles.intersection(doc.access_roles)
                      and doc.uploaded_at <= cutoff and doc.doc_date <= cutoff}

    def supported(citation: Citation) -> bool:
        doc = view.documents.get(citation.document_id)
        return bool(doc and verified_citation(doc, citation.quote))

    view.experiences = {key: value for key, value in store.experiences.items()
                        if value.known_at <= cutoff and value.citations and all(map(supported, value.citations))}
    view.premises = [value for value in store.premises
                     if value.known_at <= cutoff and value.evidence and supported(value.evidence)]
    view.evaluations = {key: value for key, value in store.evaluations.items()
                        if value.owner == actor.name and all(map(supported, value.citations))
                        and all(not p.evidence or supported(p.evidence) for p in value.draft_answers.values())}
    view.intelligence = [value for value in store.intelligence if value.citations and all(map(supported, value.citations))]
    view.alternatives = {key: value for key, value in store.alternatives.items() if supported(value.citation)}
    view.dependencies = [value for value in store.dependencies if supported(value.citation)]
    view.vectors = store.vectors
    view.vector_search = store.vector_search
    return view
