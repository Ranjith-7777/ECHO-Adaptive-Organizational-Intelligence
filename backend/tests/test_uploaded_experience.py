import os
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from app import main
from app.store import MemoryStore


POSTMORTEM = (
    "Database ceiling was 100 connections. Each replica opened 25 connections. "
    "At 6 replicas we exceeded the database connection ceiling, causing checkout failures."
)


def post(client, path, body):
    response = client.post(f"/api/{path}", json=body)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def acceptance_database():
    url = os.getenv("ECHO_TEST_DATABASE_URL")
    if not url:
        pytest.skip("requires a PostgreSQL/pgvector test database")
    schema = f"upload_test_{uuid4().hex}"
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            yield make_conninfo(url, options=f"-c search_path={schema},public")
        finally:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


@contextmanager
def postgres_api(url):
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    env = {
        **os.environ, "ECHO_DATABASE_URL": url, "ECHO_SEED_DEMO": "false",
        "ECHO_LLM_PROVIDER": "disabled",
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=Path(__file__).resolve().parents[1], env=env,
    )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}") as client:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    if client.get("/health").json()["storage"] == "postgresql":
                        break
                except httpx.ConnectError:
                    time.sleep(0.1)
            else:
                pytest.fail("PostgreSQL-backed API did not start")
            yield client
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.mark.parametrize("storage", ["memory", "postgres"])
def test_uploaded_postmortem_drives_guard(storage, monkeypatch, request):
    url = request.getfixturevalue("acceptance_database") if storage == "postgres" else None
    if storage == "memory":
        monkeypatch.setattr(main, "store", MemoryStore())
        monkeypatch.setattr(main, "repository", None)

    def open_api():
        return postgres_api(url) if storage == "postgres" else TestClient(main.app)

    project = f"Atlas-{uuid4().hex[:8]}"
    draft = {"project": project, "service": "checkout-api", "environment": "production",
             "text": "Scale to 6 replicas with 25 connections per replica."}
    with open_api() as client:
        before = post(client, "guard/evaluate", draft)
        assert before["verdict"] == "VERIFY"
        assert before["matched_experience_ids"] == before["citations"] == []
        uploaded = post(client, "documents/ingest", {
            "title": "Fictional Orion postmortem", "team": "platform", "project": "Orion",
            "service": "checkout-api", "environment": "production",
            "doc_type": "postmortem", "doc_date": "2026-03-12T00:00:00Z", "content": POSTMORTEM,
        })
        document = uploaded["document"]
        premises = {item["key"]: item for item in uploaded["extracted_premises"]}
        assert {key: (p["value"], p["unit"]) for key, p in premises.items()} == {
            "db.max_connections": (100, "connections"),
            "service.replica_count": (6, "replicas"),
            "service.connections_per_replica": (25, "connections/replica"),
        }
        for premise in premises.values():
            assert premise["scope"] == {
                "organization": "nexus", "team": "platform", "project": "Orion",
                "service": "checkout-api", "environment": "production",
            }
            assert premise["known_at"] == document["uploaded_at"]
            assert premise["evidence"]["quote"] in POSTMORTEM

    # In the PostgreSQL case the first process is gone and the new process
    # must load both the experience and its premises from the database.
    with open_api() as client:
        initial = post(client, "guard/evaluate", draft)
        assert initial["verdict"] == "VERIFY"
        assert initial["checks"][0]["threshold"] is None
        assert initial["questions"][0]["premise_key"] == "db.max_connections"
        assert len(initial["matched_experience_ids"]) == 1
        assert "Orion" in initial["summary"] and "100 connections" in initial["summary"]
        assert "causing checkout failures" in initial["citations"][0]["quote"]
        assert all(c["document_id"] == document["id"] and c["quote"] in POSTMORTEM
                   for c in initial["citations"])

        cutoff = datetime.fromisoformat(document["uploaded_at"]) - timedelta(microseconds=1)
        earlier = post(client, "guard/evaluate", {**draft, "as_of": cutoff.isoformat()})
        for field in ("verdict", "summary", "checks", "questions", "citations", "matched_experience_ids"):
            assert earlier[field] == before[field]
        unrelated = post(client, "guard/evaluate", {**draft, "text": "Update the legal footer copy."})
        assert unrelated["verdict"] == "SILENT"
        assert unrelated["matched_experience_ids"] == unrelated["citations"] == []

        path = f"guard/evaluations/{initial['id']}/answer"
        answer = {"key": "db.max_connections", "unit": "connections", "value": 100,
                  "effective_at": "2026-04-02T00:00:00Z"}
        wrong_scope = client.post(f"/api/{path}", json={
            **answer, "evidence": premises["db.max_connections"]["evidence"],
        })
        assert wrong_scope.status_code == 422

        def confirm(value, effective_at):
            return post(client, path, {
                **answer, "value": value, "effective_at": effective_at,
                "evidence": {"document_id": "atlas-capacity", "title": "Atlas capacity report",
                             "locator": "Capacity", "quote": f"Atlas database ceiling is {value} connections."},
            })

        blocked = confirm(100, answer["effective_at"])
        assert blocked["verdict"] == "BLOCK"
        assert blocked["checks"][0]["threshold"] == "100 connections"
        blocked_cutoff = blocked["created_at"]
        # A revision effective before the currently selected one cannot displace it.
        corrected = confirm(500, "2026-04-01T00:00:00Z")
        assert corrected["verdict"] == "BLOCK"
        changed = confirm(500, "2026-04-03T00:00:00Z")
        assert changed["verdict"] == "PREMISE_CHANGED"
        current = post(client, "guard/evaluate", draft)
        assert current["verdict"] == "CLEAR"
        assert current["checks"][0]["threshold"] == "500 connections"
        replay = post(client, "guard/evaluate", {**draft, "as_of": blocked_cutoff})
        assert replay["verdict"] == "BLOCK"
        assert replay["checks"] == blocked["checks"]
        assert replay["citations"] == blocked["citations"]


def test_unverified_model_quote_falls_back_to_exact_source(client, monkeypatch):
    monkeypatch.setattr(main.providers.llm, "complete", lambda **_: "500 connections caused failures.")
    uploaded = post(client, "documents/ingest", {
        "title": "Fictional incident", "team": "platform", "project": "Other project",
        "service": "a different service", "doc_date": "2026-03-15T00:00:00Z",
        "content": POSTMORTEM,
    })
    result = post(client, "guard/evaluate", {
        "project": "Next project", "service": "a different service",
        "text": "Scale to 6 replicas with 25 connections per replica.",
    })
    assert result["citations"][0]["document_id"] == uploaded["document"]["id"]
    assert result["citations"][0]["quote"] in POSTMORTEM
    assert "500" not in result["summary"]


def test_unseeded_postgres_persists_rewind_and_butterfly_inputs(acceptance_database):
    project = f"Nexus-{uuid4().hex[:8]}"
    common = {"team": "platform", "project": project, "doc_type": "postmortem"}
    with postgres_api(acceptance_database) as client:
        prior = post(client, "documents/ingest", {
            **common, "title": "Synthetic rejected alternative",
            "doc_date": "2026-09-01T00:00:00Z",
            "content": "Managed services are prohibited. The managed database option was rejected by architecture review.",
        })
        assert {item["mechanism"] for item in prior["intelligence"]} == {"BUTTERFLY"}

    # A fresh API process must reload the rejected alternative and dependency.
    with postgres_api(acceptance_database) as client:
        corrected = post(client, "documents/ingest", {
            **common, "title": "Synthetic cloud policy correction",
            "doc_date": "2026-11-01T00:00:00Z",
            "content": "Managed services are now allowed. The policy change is effective immediately.",
        })
        assert {item["mechanism"] for item in corrected["intelligence"]} == {"REWIND", "BUTTERFLY"}
