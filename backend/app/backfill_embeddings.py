"""Backfill embeddings for explicitly selected, provider-approved documents."""

import argparse

from .config import get_settings
from .postgres import PostgresRepository
from .providers import OpenAICompatibleProvider, build_providers
from .retrieval import index_document


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document_ids", nargs="+")
    args = parser.parse_args()
    settings = get_settings()
    embedder = build_providers(settings).embedder
    if not settings.database_url or not isinstance(embedder, OpenAICompatibleProvider):
        parser.error("PostgreSQL and a semantic embedding provider are required")
    repository = PostgresRepository(settings.database_url, seed_demo=False)
    repository.initialize()
    failed = 0
    for document_id in dict.fromkeys(args.document_ids):
        with repository.session(write=True) as records:
            document = records.documents.get(document_id)
            if not document or not index_document(records, document, embedder):
                failed += 1
    print(f"Indexed {len(set(args.document_ids)) - failed} document(s). Skipped or failed: {failed}.")
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    main()
