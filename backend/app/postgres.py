from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .models import Dependency, DocumentRecord, Evaluation, Experience, FeedbackRecord, IntelligenceItem, PremiseRevision, RejectedAlternative
from .seed import seed
from .store import MemoryStore


class PostgresRepository:
    """Store the prototype's records in one transaction per API operation."""

    def __init__(self, url: str, *, seed_demo: bool = True) -> None:
        self.url = url
        self.seed_demo = seed_demo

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
            demo_experiences = set(memory.experiences)
            demo_premises = {item.id for item in memory.premises}
            demo_documents = set(memory.documents)
            if not self.seed_demo:
                memory = MemoryStore()
            stored_experiences = set()
            stored_premises = set()
            stored_documents = set()
            for row in db.execute("""
                SELECT d.*, c.text AS content FROM documents d
                JOIN chunks c ON c.id = d.id || ':source'
            """):
                document = DocumentRecord.model_validate({**row, **row["metadata"]})
                if not self.seed_demo and document.id in demo_documents:
                    continue
                memory.documents[document.id] = document
                stored_documents.add(document.id)
            for row in db.execute("SELECT payload FROM experiences ORDER BY id"):
                experience = Experience.model_validate(row["payload"])
                if not self.seed_demo and experience.id in demo_experiences:
                    continue
                memory.experiences[experience.id] = experience
                stored_experiences.add(experience.id)
            seeded_premises = {item.id: item for item in memory.premises}
            for row in db.execute("SELECT * FROM premise_revisions ORDER BY known_at, id"):
                revision = PremiseRevision.model_validate(row)
                if not self.seed_demo and revision.id in demo_premises:
                    continue
                seeded_premises[revision.id] = revision
                stored_premises.add(revision.id)
            memory.premises = list(seeded_premises.values())
            for row in db.execute("SELECT result FROM evaluations"):
                evaluation = Evaluation.model_validate(row["result"])
                memory.evaluations[evaluation.id] = evaluation
            for row in db.execute("SELECT payload FROM intelligence_items ORDER BY payload->>'created_at', id"):
                memory.intelligence.append(IntelligenceItem.model_validate(row["payload"]))
            for row in db.execute("SELECT payload FROM intelligence_feedback"):
                item = FeedbackRecord.model_validate(row["payload"])
                memory.feedback[item.id] = item
            for row in db.execute("SELECT payload FROM rejected_alternatives ORDER BY id"):
                alternative = RejectedAlternative.model_validate(row["payload"])
                memory.alternatives[alternative.id] = alternative
            for row in db.execute("SELECT payload FROM dependencies ORDER BY source_key, target_id, target_kind"):
                memory.dependencies.append(Dependency.model_validate(row["payload"]))

            original_feedback = memory.feedback.copy()
            existing = (
                stored_documents, stored_experiences, stored_premises,
                set(memory.evaluations), {item.id for item in memory.intelligence},
                set(memory.alternatives),
                {(item.source_key, item.target_id, item.target_kind) for item in memory.dependencies},
            )
            def vector_search(vector, model, ids, representation):
                return [(row["document_id"], row["distance"]) for row in db.execute("""
                    SELECT document_id, embedding <=> %s::vector AS distance
                    FROM semantic_embeddings
                    WHERE document_id = ANY(%s) AND model = %s AND dimensions = %s
                      AND representation = %s
                    ORDER BY distance, document_id LIMIT 20
                """, (str(vector), ids, model, len(vector), representation))]

            memory.vector_search = vector_search
            def vector_inventory(ids, model):
                return {(row["document_id"], row["representation"]) for row in db.execute("""
                    SELECT document_id, representation FROM semantic_embeddings
                    WHERE document_id = ANY(%s) AND model = %s
                """, (ids, model))}

            memory.vector_inventory = vector_inventory
            yield memory
            if write:
                self._insert_new(db, memory, existing)
                for item in memory.feedback.values():
                    if item != original_feedback.get(item.id):
                        db.execute("""
                            INSERT INTO intelligence_feedback (id, payload) VALUES (%s,%s)
                            ON CONFLICT (id) DO UPDATE SET payload = EXCLUDED.payload
                        """, (item.id, Jsonb(item.model_dump(mode="json"))))

    @staticmethod
    def _insert_new(db, memory: MemoryStore, existing) -> None:
        documents, experiences, premises, evaluations, intelligence, alternatives, dependencies = existing
        for item in memory.documents.values():
            if item.id in documents:
                continue
            db.execute(
                """INSERT INTO documents (id, title, team, project, doc_type, uploaded_at, doc_date, access_roles,
                                           content_hash, metadata, organization_id, department_id, owner_user_id, visibility)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (item.id, item.title, item.team, item.project, item.doc_type,
                 item.uploaded_at, item.doc_date, item.access_roles, item.content_hash,
                 Jsonb(item.model_dump(mode="json", include={"service", "environment", "resource",
                                                            "analysis", "extraction_version", "share_with_provider",
                                                            "source_type", "source_metadata", "updated_at",
                                                            "documented_requirements"})),
                 item.organization_id, item.department_id, item.owner_user_id, item.visibility),
            )
            db.execute(
                "INSERT INTO chunks (id, document_id, locator, text) VALUES (%s, %s, %s, %s)",
                (f"{item.id}:source", item.id, "Document text", item.content),
            )
        for item in memory.experiences.values():
            if item.id in experiences:
                continue
            db.execute(
                """INSERT INTO experiences (id, document_id, project, service, event_date, known_at, payload)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (item.id, next((c.document_id for c in item.citations if c.document_id in memory.documents), None),
                 item.project, item.service, item.event_date, item.known_at,
                 Jsonb(item.model_dump(mode="json"))),
            )
        for item in memory.premises:
            if item.id in premises:
                continue
            db.execute(
                """INSERT INTO premise_revisions
                   (id, key, operator, value, unit, scope, evidence, valid_from, valid_to,
                     known_at, supersedes_id, is_registry_key, organization_id, department_id, owner_user_id)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (item.id, item.key, item.operator, Jsonb(item.value), item.unit,
                 Jsonb(item.scope.model_dump(mode="json")),
                 Jsonb(item.evidence.model_dump(mode="json")) if item.evidence else None,
                 item.valid_from, item.valid_to, item.known_at,
                 item.supersedes_id, item.is_registry_key, item.organization_id, item.department_id, item.owner_user_id),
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
        for item in memory.alternatives.values():
            if item.id not in alternatives:
                db.execute(
                    "INSERT INTO rejected_alternatives (id, payload) VALUES (%s, %s)",
                    (item.id, Jsonb(item.model_dump(mode="json"))),
                )
        for item in memory.dependencies:
            identity = (item.source_key, item.target_id, item.target_kind)
            if identity not in dependencies:
                db.execute(
                    """INSERT INTO dependencies (source_key, target_id, target_kind, payload)
                       VALUES (%s, %s, %s, %s)""",
                    (*identity, Jsonb(item.model_dump(mode="json"))),
                )
        for (document_id, representation, model), vector in memory.vectors.items():
            db.execute("""
                INSERT INTO semantic_embeddings (document_id, representation, model, dimensions, embedding)
                VALUES (%s, %s, %s, %s, %s::vector)
                ON CONFLICT (document_id, representation, model) DO NOTHING
            """, (document_id, representation, model, len(vector), str(vector)))
