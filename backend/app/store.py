from __future__ import annotations

from datetime import datetime
from threading import RLock

from .models import (
    Dependency,
    DocumentRecord,
    Evaluation,
    Experience,
    FeedbackRecord,
    IntelligenceItem,
    PremiseRevision,
    RejectedAlternative,
    Scope,
)


class MemoryStore:
    """In-process store and working view for a database transaction."""

    def __init__(self) -> None:
        self.lock = RLock()
        self.organization_id = "legacy-demo"
        self.documents: dict[str, DocumentRecord] = {}
        self.experiences: dict[str, Experience] = {}
        self.premises: list[PremiseRevision] = []
        self.evaluations: dict[str, Evaluation] = {}
        self.intelligence: list[IntelligenceItem] = []
        self.feedback: dict[str, FeedbackRecord] = {}
        self.dependencies: list[Dependency] = []
        self.alternatives: dict[str, RejectedAlternative] = {}
        self.vectors: dict[tuple[str, str, str], list[float]] = {}
        self.vector_search = None
        self.vector_inventory = None

    def add_revision(self, revision: PremiseRevision) -> PremiseRevision:
        with self.lock:
            current = self.latest_revision(
                revision.key, revision.scope, known_at=revision.known_at,
                valid_at=revision.valid_from, exact=True,
            )
            if current:
                old_doc = self.documents.get(current.evidence.document_id) if current.evidence else None
                new_doc = self.documents.get(revision.evidence.document_id) if revision.evidence else None
                if old_doc is None or new_doc is None or (
                    old_doc.organization_id == new_doc.organization_id
                    and set(old_doc.access_roles) == set(new_doc.access_roles)
                    and old_doc.visibility == new_doc.visibility
                    and (old_doc.visibility == "ORGANIZATION"
                         or old_doc.visibility == "PRIVATE" and old_doc.owner_user_id == new_doc.owner_user_id
                         or old_doc.visibility == "DEPARTMENT" and old_doc.department_id == new_doc.department_id)
                ):
                    revision.supersedes_id = current.id
            self.premises.append(revision)
            return revision

    def latest_revision(
        self,
        key: str,
        scope: Scope,
        *,
        known_at: datetime | None = None,
        valid_at: datetime | None = None,
        exact: bool = False,
        exact_resource: bool = False,
    ) -> PremiseRevision | None:
        candidates = [
            item for item in self.premises
            if item.key == key and (item.scope == scope if exact else all(
                value is None or getattr(scope, field) == value or (field == "team" and scope.team is None)
                for field, value in item.scope.model_dump().items()
            ))
            and (not exact_resource or (
                item.scope.project == scope.project and item.scope.service == scope.service
                and item.scope.environment == scope.environment and item.scope.resource == scope.resource
            ) or exact)
            and (known_at is None or item.known_at <= known_at)
            and (valid_at is None or (item.valid_from <= valid_at and (item.valid_to is None or valid_at < item.valid_to)))
        ]
        if not candidates:
            return None
        return max(candidates, key=lambda item: (item.scope.specificity(), item.valid_from, item.known_at, item.id))

    def premise_history(self, key: str | None = None) -> list[PremiseRevision]:
        items = [p for p in self.premises if key is None or p.key == key]
        return sorted(items, key=lambda item: (item.key, item.known_at, item.valid_from))

    def find_experience(self, premise_key: str, service: str, as_of: datetime) -> Experience | None:
        candidates = (
            item for item in self.experiences.values()
            if premise_key in item.premise_keys and item.citations
            and item.known_at <= as_of and (item.event_date is None or item.event_date <= as_of)
        )
        return max(candidates, key=lambda item: (
            item.service.casefold() == service.casefold(), item.event_date or item.known_at, item.known_at, item.id,
        ), default=None)


store = MemoryStore()

