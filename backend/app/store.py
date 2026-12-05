from __future__ import annotations

from datetime import datetime
from threading import RLock

from .models import (
    Dependency,
    DocumentRecord,
    Evaluation,
    Experience,
    IntelligenceItem,
    PremiseRevision,
    RejectedAlternative,
    Scope,
)


class MemoryStore:
    """In-process store and working view for a database transaction."""

    def __init__(self) -> None:
        self.lock = RLock()
        self.documents: dict[str, DocumentRecord] = {}
        self.experiences: dict[str, Experience] = {}
        self.premises: list[PremiseRevision] = []
        self.evaluations: dict[str, Evaluation] = {}
        self.intelligence: list[IntelligenceItem] = []
        self.dependencies: list[Dependency] = []
        self.alternatives: dict[str, RejectedAlternative] = {}

    def add_revision(self, revision: PremiseRevision) -> PremiseRevision:
        with self.lock:
            current = self.latest_revision(
                revision.key, revision.scope, known_at=revision.known_at,
                valid_at=revision.valid_from, exact=True,
            )
            if current:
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
    ) -> PremiseRevision | None:
        candidates = [
            item for item in self.premises
            if item.key == key and (item.scope == scope if exact else all(
                value is None or getattr(scope, field) == value
                for field, value in item.scope.model_dump().items()
            ))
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
            and item.known_at <= as_of and item.event_date <= as_of
        )
        return max(candidates, key=lambda item: (
            item.service.casefold() == service.casefold(), item.event_date, item.known_at, item.id,
        ), default=None)


store = MemoryStore()

