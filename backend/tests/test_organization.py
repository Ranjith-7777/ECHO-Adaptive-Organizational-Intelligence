import json
import os
from datetime import datetime, timedelta, timezone

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from app import auth, main
from app.postgres import PostgresRepository
from app.providers import DisabledLLM, LocalHashEmbedder, ProviderBundle

ORIGIN = "http://localhost:5173"
DEPARTMENTS = ("engineering", "finance", "security", "product")


@pytest.fixture
def organization(monkeypatch):
    url = os.getenv("ECHO_TEST_DATABASE_URL")
    if not url:
        pytest.skip("requires PostgreSQL")
    from uuid import uuid4

    suffix = uuid4().hex[:8]
    emails = {key: f"{key}.{suffix}@gmail.com" for key in DEPARTMENTS}
    schema = f"organization_test_{suffix}"
    with psycopg.connect(url, autocommit=True) as db:
        db.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        db.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    isolated_url = make_conninfo(url, options=f"-c search_path={schema},public")
    monkeypatch.setattr(main, "repository", PostgresRepository(isolated_url, seed_demo=True))
    monkeypatch.setattr(main.settings, "demo_enabled", True)  # A configured Google client still requires sign-in.
    monkeypatch.setattr(main.settings, "google_client_id", "echo-controlled-test")
    monkeypatch.setattr(main.settings, "cors_origins", ORIGIN)
    monkeypatch.setattr(main.settings, "membership_assignments", {
        email: {"department": key, "role": "organization_admin" if key == "engineering" else "department_member"}
        for key, email in emails.items()
    })
    issued = {}

    def verifier(credential, audience):
        assert audience == "echo-controlled-test"
        return issued[credential]

    monkeypatch.setattr(auth, "verify_google_token", verifier)
    try:
        yield isolated_url, suffix, emails, issued
    finally:
        with psycopg.connect(url, autocommit=True) as db:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def sign_in(client, issued, email, *, replay=False):
    nonce = client.post("/api/auth/google/challenge").json()["nonce"]
    issued[email] = {"email": email, "email_verified": True, "sub": f"mock-google-{email}", "nonce": nonce,
                     "name": email.split(".")[0].title()}
    if replay:
        return nonce
    return client.post("/api/auth/google", json={"credential": email, "department": "engineering", "role": "organization_admin"})


def upload(client, project, content, visibility=None):
    payload = {"title": content[:32], "team": "Forged Department", "project": project,
               "doc_date": "2026-01-01T00:00:00Z", "content": content, "share_with_provider": True}
    if visibility:
        payload["visibility"] = visibility
    response = client.post("/api/documents/ingest", json=payload)
    assert response.status_code == 200, response.text
    return response.json()["document"]


def test_hosted_synthetic_seed_uses_approved_google_members(organization, monkeypatch):
    from app.nexus_demo import BASE, FINAL, NEGATIVE, PROJECT, UPDATES
    from app.seed_hosted_nexus import seed_demo

    database_url, _, emails, issued = organization
    for name, value in {
        "database_url": database_url, "env": "production", "seed_demo": False, "demo_enabled": False,
        "department_demo_enabled": False, "llm_provider": "disabled", "embedding_provider": "local",
    }.items():
        monkeypatch.setattr(main.settings, name, value)
    monkeypatch.setattr(main, "repository", PostgresRepository(database_url, seed_demo=False))
    monkeypatch.setattr(main, "providers", ProviderBundle(LocalHashEmbedder(), DisabledLLM(), "local", "disabled"))
    with TestClient(main.app, base_url="https://api.example.test", headers={"Origin": ORIGIN}) as anonymous:
        assert anonymous.post("/api/auth/demo/engineering").status_code == 404
        assert anonymous.get("/api/documents").status_code == 401
        with pytest.raises(ValueError, match="four approved department accounts"):
            seed_demo()
        clients = {department: TestClient(main.app, base_url="https://api.example.test", headers={"Origin": ORIGIN})
                   for department in DEPARTMENTS}
        for department, client in clients.items():
            login = sign_in(client, issued, emails[department])
            assert login.status_code == 200
            assert "Secure" in login.headers["set-cookie"]
        expected = len(BASE + UPDATES + FINAL)
        assert seed_demo() == seed_demo() == expected
        with main.repository.session() as records:
            assert len(records.documents) == expected
            assert all(not doc.share_with_provider for doc in records.documents.values())

        observed = {item["mechanism"] for client in clients.values() for item in client.get("/api/intelligence").json()}
        assert observed == {"ANTIBODY", "REWIND", "BUTTERFLY", "BRIDGE", "BLINDSPOT"}
        product = clients["product"]
        result = product.post("/api/guard/evaluate", json={"project": PROJECT, "service": "workplace", "text": NEGATIVE})
        assert result.json()["verdict"] == "SILENT"
        assert result.json()["intelligence"] == []
        assert product.post("/api/replay/run").status_code == 200
        assert product.get("/api/replay/adaptive").status_code == 200


def test_four_departments_sharing_and_routed_rewind(organization, monkeypatch):
    _, suffix, emails, issued = organization
    with TestClient(main.app, headers={"Origin": ORIGIN}) as bootstrap:
        assert bootstrap.get("/api/documents").status_code == 401
        assert bootstrap.get("/api/organization").status_code == 401
        assert sign_in(bootstrap, issued, f"unknown.{suffix}@gmail.com").status_code == 403
        assert bootstrap.get("/api/auth/me").status_code == 401
        clients = {key: TestClient(main.app, headers={"Origin": ORIGIN}) for key in DEPARTMENTS}
        for key, client in clients.items():
            response = sign_in(client, issued, emails[key])
            assert response.status_code == 200, response.text
            assert "HttpOnly" in response.headers["set-cookie"]
            assert client.get("/api/auth/me").json()["department_id"] == key
        eng, finance, security, product = clients.values()
        assert finance.get("/api/auth/me").json()["role"] == "department_member"
        assert {dept["id"] for dept in eng.get("/api/organization").json()["departments"]} == set(DEPARTMENTS)
        assert {member["department_id"] for member in eng.get("/api/organization/members").json()} == set(DEPARTMENTS)
        assert eng.get("/api/organization/departments/legacy-department").status_code == 404
        assert eng.get("/api/documents/doc_orion_postmortem").status_code == 404
        project = f"Shared migration {suffix}"
        private = upload(finance, project, "Database ceiling was 111 connections. PRIVATE_SENTINEL")
        department = upload(finance, project, "Database ceiling was 222 connections. DEPARTMENT_SENTINEL", "DEPARTMENT")
        budget = upload(finance, project, "Monthly budget cap is 5000 USD/month. Shared migration spending.", "ORGANIZATION")
        assert private["visibility"] == "PRIVATE" and private["team"] == "Finance"
        for client in (eng, security, product):
            assert client.get(f"/api/documents/{private['id']}").status_code == 404
            assert client.get(f"/api/documents/{department['id']}").status_code == 404
            assert client.get(f"/api/documents/{budget['id']}").status_code == 200
            assert client.get("/api/premises/history?key=db.max_connections").json() == []
        assert {
            doc["id"] for doc in finance.get("/api/documents?view=department").json()
        } == {department["id"], budget["id"]}
        decision = upload(eng, project, "Managed services are prohibited. Engineering rejected a managed database migration that costs 4000 USD/month.")
        policy = upload(security, project, "Managed services are now allowed. The new cloud policy applies to the shared migration.", "ORGANIZATION")
        alerts = eng.get("/api/intelligence?view=personal").json()
        rewind = next(item for item in alerts if item["mechanism"] == "REWIND")
        assert {citation["document_id"] for citation in rewind["citations"]} == {decision["id"], budget["id"], policy["id"]}
        assert {citation["department"] for citation in rewind["citations"]} == {"Engineering", "Finance", "Security & Compliance"}
        assert any(item["mechanism"] == "BUTTERFLY" for item in alerts)
        assert security.get("/api/intelligence").json() == []
        assert finance.get("/api/intelligence").json() == []
        assert product.get("/api/intelligence").json() == []

        prompts = []

        class Model:
            def complete(self, **message):
                prompts.append(message)
                return '{"claims":[]}'

        monkeypatch.setattr(main, "providers", ProviderBundle(LocalHashEmbedder(), Model(), "local", "openai_compatible"))
        response = eng.post("/api/ask", json={"question": "What is the database ceiling and shared migration budget?", "project": project})
        assert response.status_code == 200 and prompts
        for secret in ("111 connections", "222 connections", private["id"], department["id"]):
            assert secret not in json.dumps(prompts) and secret not in response.text


def test_nonce_expiry_logout_csrf_and_development_mode(organization, monkeypatch):
    url, _, emails, issued = organization
    with TestClient(main.app, headers={"Origin": ORIGIN}) as client:
        assert client.post("/api/auth/google/challenge", headers={"Origin": "https://other.invalid"}).status_code == 403
        nonce = sign_in(client, issued, emails["engineering"], replay=True)
        issued[emails["engineering"]]["nonce"] = "wrong"
        assert client.post("/api/auth/google", json={"credential": emails["engineering"]}).status_code == 401
        issued[emails["engineering"]]["nonce"] = nonce
        issued[emails["engineering"]]["email_verified"] = False
        assert client.post("/api/auth/google", json={"credential": emails["engineering"]}).status_code == 401
        issued[emails["engineering"]]["email_verified"] = True
        assert client.post("/api/auth/google", json={"credential": emails["engineering"]}).status_code == 200
        session = client.cookies.get(auth.SESSION)
        assert session
        with TestClient(main.app, headers={"Origin": ORIGIN}, cookies={auth.CHALLENGE: nonce}) as second:
            assert second.post("/api/auth/google", json={"credential": emails["engineering"]}).status_code == 401
        assert client.post("/api/auth/logout", headers={"Origin": "https://other.invalid"}).status_code == 403
        assert client.get("/api/auth/me").status_code == 200
        assert client.post("/api/auth/logout").status_code == 200
        with TestClient(main.app, cookies={auth.SESSION: session}) as logged_out:
            assert logged_out.get("/api/auth/me").status_code == 401
        assert sign_in(client, issued, emails["finance"]).status_code == 200
        with psycopg.connect(url) as db:
            db.execute("UPDATE organization_sessions SET expires_at = now() - interval '1 second' WHERE token_hash = %s",
                       (auth.digest(client.cookies.get(auth.SESSION)),))
        assert client.get("/api/auth/me").status_code == 401
        monkeypatch.setattr(main.settings, "env", "production")
        monkeypatch.setattr(main.settings, "google_client_id", "")
        assert client.get("/api/auth/config").json()["demo_enabled"] is False
        assert client.get("/api/auth/me").status_code == 401


def test_google_verification_uses_signature_audience_issuer_and_expiry(monkeypatch):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from google.auth import crypt, jwt
    from google.auth.exceptions import GoogleAuthError

    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Offline test certificate")])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(private.public_key())
            .serial_number(1).not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
            .sign(private, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode())
    signer = crypt.RSASigner.from_string(private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))

    class Response:
        status = 200
        data = json.dumps({"test-key": cert}).encode()

    monkeypatch.setattr(auth, "GoogleRequest", lambda: lambda *args, **kwargs: Response())
    valid = {"iss": "https://accounts.google.com", "aud": "unit-test-client", "iat": int(now.timestamp()),
             "exp": int(now.timestamp()) + 60, "sub": "offline-only"}

    def signed(claims):
        return jwt.encode(signer, claims, key_id="test-key").decode()

    assert auth.verify_google_token(signed(valid), "unit-test-client")["sub"] == "offline-only"
    for override in ({"aud": "other-client"}, {"iss": "https://other.invalid"}, {"exp": valid["iat"] - 60}):
        with pytest.raises((ValueError, GoogleAuthError)):
            auth.verify_google_token(signed({**valid, **override}), "unit-test-client")
