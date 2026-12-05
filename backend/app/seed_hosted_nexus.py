"""Load the bundled synthetic Nexus walkthrough for existing Google members."""

import argparse
from hashlib import sha256

import psycopg
from psycopg.rows import dict_row

from .auth import DEPARTMENTS, NEXUS, PROFILE_QUERY, Identity, assignment
from .config import get_settings
from .nexus_demo import BASE, FINAL, UPDATES


def seed_demo() -> int:
    settings = get_settings()
    if (settings.env != "production" or not settings.database_url or not settings.google_client_id
            or settings.seed_demo or settings.demo_enabled or settings.department_demo_enabled):
        raise ValueError("Use the dedicated production demo database with Google auth and local demo flags disabled.")
    if settings.llm_provider != "disabled" or settings.embedding_provider != "local":
        raise ValueError("Seed with generation disabled and local embeddings.")

    from .main import ingest_document, repository

    fixtures = BASE + UPDATES + FINAL
    with psycopg.connect(settings.database_url, row_factory=dict_row) as db:
        profiles = db.execute(PROFILE_QUERY + """
            WHERE o.id = %s AND m.status = 'active' ORDER BY u.id
        """, (NEXUS,)).fetchall()
    actors = {}
    for profile in profiles:
        department = profile["department_id"]
        if assignment(profile["email"]) == (department, profile["role"]):
            if department in actors:
                raise ValueError("Run before adding reviewers. Exactly one active seed member per department is required.")
            actors[department] = Identity(profile["id"], frozenset({"member"}), NEXUS, department, profile)
    if actors.keys() != DEPARTMENTS:
        raise ValueError("Each of the four approved department accounts must sign in to Google once before seeding.")

    expected = {(NEXUS, actors[department].name, doc.title, sha256(doc.content.encode()).hexdigest())
                for department, doc in fixtures}
    with repository.session() as memory:
        existing = {(doc.organization_id, doc.owner_user_id, doc.title, doc.content_hash)
                    for doc in memory.documents.values()}
    if existing - expected:
        raise ValueError("The database contains documents outside the bundled fixture for these seed members.")

    for department, doc in fixtures:
        ingest_document(doc.model_copy(update={"share_with_provider": False}), actors[department])
    return len(fixtures)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-synthetic-demo-db", required=True, action="store_true")
    parser.parse_args()
    try:
        count = seed_demo()
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    print(f"Verified {count} bundled synthetic fixture uploads.")


if __name__ == "__main__":
    main()
