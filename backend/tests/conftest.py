import pytest
from fastapi.testclient import TestClient

from app import main
from app.seed import seed
from app.store import store

app = main.app


@pytest.fixture(autouse=True)
def reset_store(monkeypatch):
    # Unit tests must remain isolated from a developer's local .env/database.
    # PostgreSQL acceptance tests opt in by replacing this repository explicitly.
    monkeypatch.setattr(main, "repository", None)
    store.documents.clear()
    store.experiences.clear()
    store.premises.clear()
    store.evaluations.clear()
    store.intelligence.clear()
    store.dependencies.clear()
    store.alternatives.clear()
    seed(store)
    yield


@pytest.fixture
def client():
    return TestClient(app)

