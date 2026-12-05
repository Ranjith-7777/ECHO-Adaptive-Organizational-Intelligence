import unicodedata
from datetime import datetime
from .auth import Identity, LEGACY
from .models import Citation, DocumentRecord, now_utc
from .store import MemoryStore


def can_read_document(doc: DocumentRecord, actor: Identity) -> bool:
    if doc.organization_id != actor.organization_id:
        return False
    if actor.organization_id == LEGACY:
        return bool(actor.roles.intersection(doc.access_roles))
    return (doc.visibility == "ORGANIZATION" or doc.owner_user_id == actor.name
            or (doc.visibility == "DEPARTMENT" and doc.department_id == actor.department_id))


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def verified_citation(document: DocumentRecord, quote: str) -> Citation | None:
    normalized = normalize(quote)
    if not normalized or normalized not in normalize(document.content):
        return None
    offset = document.content.find(quote)
    locator = f"Characters {offset + 1}–{offset + len(quote)}" if offset >= 0 else "Normalized document text"
    return Citation(document_id=document.id, title=document.title, locator=locator, quote=quote,
                    department=document.team if document.organization_id != LEGACY else None)


def authorized_view(store: MemoryStore, actor: Identity, cutoff: datetime | None = None) -> MemoryStore:
    view = MemoryStore()
    view.organization_id = actor.organization_id
    cutoff = min(cutoff, now_utc()) if cutoff else now_utc()
    view.documents = {key: doc for key, doc in store.documents.items()
                      if can_read_document(doc, actor)
                      and doc.uploaded_at <= cutoff and doc.doc_date <= cutoff}

    def supported(citation: Citation) -> bool:
        doc = view.documents.get(citation.document_id)
        return bool(doc and verified_citation(doc, citation.quote))

    view.experiences = {key: value for key, value in store.experiences.items()
                        if value.known_at <= cutoff and value.citations and all(map(supported, value.citations))}
    view.premises = [value for value in store.premises
                     if value.known_at <= cutoff and value.evidence and supported(value.evidence)]
    view.evaluations = {key: value for key, value in store.evaluations.items()
                        if value.organization_id == actor.organization_id and value.owner == actor.name
                        and all(map(supported, value.citations))
                        and all(not p.evidence or supported(p.evidence) for p in value.draft_answers.values())
                        and all(all(map(supported, item.citations)) for item in value.intelligence)}
    view.intelligence = [value for value in store.intelligence
                         if value.organization_id == actor.organization_id and value.citations and value.created_at <= cutoff
                         and (value.trigger_document_id is None or value.trigger_document_id in view.documents)
                         and (value.owner_user_id == actor.name or not value.personal
                              and (actor.organization_id == LEGACY or value.department_id == actor.department_id))
                         and all(map(supported, value.citations))]
    view.alternatives = {key: value for key, value in store.alternatives.items() if supported(value.citation)}
    view.dependencies = [value for value in store.dependencies if supported(value.citation)]
    view.vectors = store.vectors
    view.vector_search = store.vector_search
    view.vector_inventory = store.vector_inventory
    return view
