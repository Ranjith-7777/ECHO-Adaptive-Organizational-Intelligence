from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .models import DocumentRecord, Evaluation, Experience, IntelligenceItem, PremiseRevision
from .seed import seed
from .store import MemoryStore


class PostgresRepository:
    """Store the prototype's records in one transaction per API operation."""

    def __init__(self, url: str) -> None:
        self.url = url

    def initialize(self) -> None:
        schema = Path(__file__).resolve().parents[1] / "sql" / "001_init.sql"
        with psycopg.connect(self.url) as db:
            db.execute("SELECT pg_advisory_xact_lock(4025173)")
            db.execute(schema.read_text(encoding="utf-8"))

    @contextmanager
    def session(self, *, write: bool = False):
        with psycopg.connect(self.url, row_factory=dict_row) as db:
            if write:
                db.execute("SELECT pg_advisory_xact_lock(4025173)")
            else:
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            memory = MemoryStore()
            seed(memory)
            stored_experiences = set()
            stored_premises = set()
            for row in db.execute("""
                SELECT d.*, c.text AS content FROM documents d
                JOIN chunks c ON c.id = d.id || ':source'
            """):
                document = DocumentRecord.model_validate(row)
                memory.documents[document.id] = document
            for row in db.execute("SELECT payload FROM experiences ORDER BY id"):
                experience = Experience.model_validate(row["payload"])
                memory.experiences[experience.id] = experience
                stored_experiences.add(experience.id)
            seeded_premises = {item.id: item for item in memory.premises}
            for row in db.execute("SELECT * FROM premise_revisions ORDER BY known_at, id"):
                revision = PremiseRevision.model_validate(row)
                seeded_premises[revision.id] = revision
                stored_premises.add(revision.id)
            memory.premises = list(seeded_premises.values())
            for row in db.execute("SELECT result FROM evaluations"):
                evaluation = Evaluation.model_validate(row["result"])
                memory.evaluations[evaluation.id] = evaluation
            for row in db.execute("SELECT payload FROM intelligence_items ORDER BY payload->>'created_at', id"):
                memory.intelligence.append(IntelligenceItem.model_validate(row["payload"]))

            existing = (
                set(memory.documents), stored_experiences, stored_premises,
                set(memory.evaluations), {item.id for item in memory.intelligence},
            )
            yield memory
            if write:
                self._insert_new(db, memory, existing)

    @staticmethod
    def _insert_new(db, memory: MemoryStore, existing) -> None:
        documents, experiences, premises, evaluations, intelligence = existing
        for item in memory.documents.values():
            if item.id in documents:
                continue
            db.execute(
                """INSERT INTO documents (id, title, team, project, doc_type, uploaded_at, doc_date, access_roles)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (item.id, item.title, item.team, item.project, item.doc_type,
                 item.uploaded_at, item.doc_date, item.access_roles),
            )
            db.execute(
                "INSERT INTO chunks (id, document_id, locator, text) VALUES (%s, %s, %s, %s)",
                (f"{item.id}:source", item.id, "Document text", item.content),
            )
        for item in memory.experiences.values():
            if item.id in experiences:
                continue
            db.execute(
                """INSERT INTO experiences (id, project, service, event_date, known_at, payload)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (item.id, item.project, item.service, item.event_date, item.known_at,
                 Jsonb(item.model_dump(mode="json"))),
            )
        for item in memory.premises:
            if item.id in premises:
                continue
            db.execute(
                """INSERT INTO premise_revisions
                   (id, key, operator, value, unit, scope, evidence, valid_from, valid_to,
                    known_at, supersedes_id, is_registry_key)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (item.id, item.key, item.operator, Jsonb(item.value), item.unit,
                 Jsonb(item.scope.model_dump(mode="json")),
                 Jsonb(item.evidence.model_dump(mode="json")) if item.evidence else None,
                 item.valid_from, item.valid_to, item.known_at,
                 item.supersedes_id, item.is_registry_key),
            )
        for item in memory.evaluations.values():
            if item.id not in evaluations:
                db.execute(
                    "INSERT INTO evaluations (id, created_at, verdict, request, result) VALUES (%s, %s, %s, %s, %s)",
                    (item.id, item.created_at, item.verdict, Jsonb(item.request.model_dump(mode="json")),
                     Jsonb(item.model_dump(mode="json"))),
                )
        for item in memory.intelligence:
            if item.id not in intelligence:
                db.execute(
                    "INSERT INTO intelligence_items (id, payload) VALUES (%s, %s)",
                    (item.id, Jsonb(item.model_dump(mode="json"))),
                )
