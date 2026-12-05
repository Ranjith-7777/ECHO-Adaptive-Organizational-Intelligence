import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.seed import seed
from app.store import store


@pytest.fixture(autouse=True)
def reset_store():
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

