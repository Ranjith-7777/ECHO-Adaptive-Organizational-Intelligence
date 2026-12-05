from datetime import datetime, timezone

from .models import Citation, Dependency, DocumentRecord, Experience, Operator, PremiseRevision, RejectedAlternative, Scope
from .store import MemoryStore


UTC = timezone.utc


def dt(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


def seed(store: MemoryStore) -> None:
    if store.experiences:
        return
    orion_citation = Citation(
        document_id="doc_orion_postmortem",
        title="Orion connection exhaustion postmortem",
        locator="Root cause, paragraph 2",
        quote="Each replica opened 25 connections. At six replicas the 100-connection database ceiling was exceeded, causing request failures.",
    )
    store.experiences["exp_orion_connections"] = Experience(
        id="exp_orion_connections",
        project="Orion",
        service="checkout-api",
        event_date=dt("2026-03-12T00:00:00"),
        known_at=dt("2026-03-14T00:00:00"),
        problem="Intermittent checkout request failures after horizontal scaling",
        root_cause="Aggregate database connections exceeded the database ceiling",
        failed_action="Increase application replicas without validating connection capacity",
        outcome="Roll back replicas and introduce connection pooling",
        premise_keys=["db.max_connections", "service.replica_count", "service.connections_per_replica"],
        citations=[orion_citation],
    )
    store.premises.append(PremiseRevision(
        id="prem_orion_db_limit",
        key="db.max_connections",
        value=100,
        unit="connections",
        scope=Scope(team="platform", project="Orion", service="checkout-api", environment="production"),
        evidence=orion_citation,
        valid_from=dt("2026-03-01T00:00:00"),
        known_at=dt("2026-03-14T00:00:00"),
    ))
    cloud_citation = Citation(
        document_id="doc_nexus_arch_review",
        title="Nexus architecture review",
        locator="Decision 4",
        quote="Managed cloud migration was rejected because managed services were not permitted by policy.",
    )
    for citation, project in ((orion_citation, "Orion"), (cloud_citation, "Nexus")):
        store.documents[citation.document_id] = DocumentRecord(
            id=citation.document_id, title=citation.title, team="platform", project=project,
            content=citation.quote, doc_date=dt("2026-03-12T00:00:00"),
            uploaded_at=dt("2026-03-14T00:00:00"),
        )
    store.alternatives["alt_managed_db"] = RejectedAlternative(
        id="alt_managed_db",
        project="Nexus",
        title="Move the database to a managed service",
        blocker_key="cloud.managed_services_allowed",
        blocker_operator=Operator.EQ,
        blocker_value=False,
        scope=Scope(team="platform", project="Nexus", service="database", environment="production"),
        citation=cloud_citation,
    )
    store.dependencies.extend([
        Dependency(source_key="db.max_connections", target_id="decision_atlas_scaling", target_kind="decision", description="Atlas scaling capacity depends on the database connection ceiling.", citation=orion_citation),
        Dependency(source_key="cloud.managed_services_allowed", target_id="alt_managed_db", target_kind="alternative", description="The managed database alternative was rejected only while policy prohibited managed services.", citation=cloud_citation),
    ])

