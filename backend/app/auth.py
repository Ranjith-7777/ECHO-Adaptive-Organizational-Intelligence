from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest
from secrets import token_urlsafe
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from .config import get_settings

NEXUS = "nexus-technologies"
LEGACY = "legacy-demo"
DEMO_NEXUS = "nexus-synthetic-demo"
SESSION = "echo_session"
DEMO_SESSION = "echo_department_demo_session"
CHALLENGE = "echo_google_nonce"
DEPARTMENTS = {"engineering", "finance", "security", "product"}
ROLES = {"organization_admin", "department_member"}
router = APIRouter(prefix="/api")


@dataclass(frozen=True)
class Identity:
    name: str
    roles: frozenset[str]
    organization_id: str = LEGACY
    department_id: str | None = None
    profile: dict | None = None


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


@contextmanager
def database(request: Request):
    url = request.app.state.database_url()
    if not url:
        raise HTTPException(503, "Organization authentication requires PostgreSQL")
    with psycopg.connect(url, row_factory=dict_row) as connection:
        yield connection


def trusted_origin(request: Request, *, required: bool = False) -> None:
    origin = request.headers.get("Origin")
    if (required or origin) and origin not in get_settings().cors_origin_list:
        raise HTTPException(403, "Request origin is not allowed")


def assignment(email: str) -> tuple[str, str] | None:
    for approved_email, mapping in get_settings().membership_assignments.items():
        if approved_email.strip().casefold() == email.casefold():
            department, role = mapping.get("department"), mapping.get("role", "department_member")
            if department in DEPARTMENTS and role in ROLES:
                return department, role
    return None


PROFILE_QUERY = """
    SELECT u.id, u.email, u.display_name, u.avatar_url, m.role,
           o.id AS organization_id, o.name AS organization_name,
           d.id AS department_id, d.name AS department_name
    FROM organization_users u JOIN memberships m ON m.user_id = u.id
    JOIN organizations o ON o.id = m.organization_id
    JOIN departments d ON d.id = m.department_id
"""


def identity(request: Request) -> Identity:
    settings = get_settings()
    cookie = DEMO_SESSION if settings.department_demo_active else SESSION
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        trusted_origin(request, required=bool(request.cookies.get(cookie)))
    token = request.cookies.get(cookie)
    if token and (not settings.demo_active or settings.department_demo_active):
        with database(request) as connection:
            profile = connection.execute(PROFILE_QUERY + """
                JOIN organization_sessions s ON s.user_id = m.user_id AND s.organization_id = m.organization_id
                WHERE s.token_hash = %s AND s.expires_at > now() AND m.status = 'active'
            """, (digest(token),)).fetchone()
        demo = profile and profile["organization_id"] == DEMO_NEXUS
        if profile and ((demo and settings.department_demo_active)
                        or (not demo and assignment(profile["email"]) == (profile["department_id"], profile["role"]))):
            profile["mode"] = "department_demo" if demo else "google"
            return Identity(profile["id"], frozenset({"member"}), profile["organization_id"],
                            profile["department_id"], profile)
    if settings.demo_active and not settings.department_demo_active:
        bearer = request.headers.get("Authorization", "").removeprefix("Bearer ").encode()
        if settings.demo_reviewer_token and compare_digest(bearer, settings.demo_reviewer_token.encode()):
            return Identity("demo-reviewer", frozenset({"member", "reviewer"}))
        if settings.demo_member_token and compare_digest(bearer, settings.demo_member_token.encode()):
            return Identity("demo-member", frozenset({"member"}))
        if not bearer and not settings.demo_member_token:
            return Identity("local-demo", frozenset({"member"}))
    raise HTTPException(401, "Sign in to access ECHO")


def set_cookie(response: Response, name: str, value: str, max_age: int) -> None:
    settings = get_settings()
    response.set_cookie(name, value, httponly=True, secure=settings.secure_cookies,
                        samesite="none" if settings.session_cookie_cross_site else "lax", max_age=max_age)


def clear_cookie(response: Response, name: str) -> None:
    set_cookie(response, name, "", 0)


class GoogleCredential(BaseModel):
    credential: str = Field(min_length=1, max_length=8192, repr=False)


def verify_google_token(credential: str, client_id: str) -> dict:
    transport = GoogleRequest()

    def bounded_transport(url, **kwargs):
        kwargs["timeout"] = 8
        return transport(url, **kwargs)

    return id_token.verify_oauth2_token(credential, bounded_transport, audience=client_id)


@router.get("/auth/config")
def auth_config():
    settings = get_settings()
    return {"google_client_id": settings.google_client_id or None,
            "demo_enabled": settings.demo_active and not settings.department_demo_active,
            **({"department_demo": sorted(DEPARTMENTS)} if settings.department_demo_active else {})}


@router.post("/auth/demo/{department}")
def department_demo_login(department: str, request: Request, response: Response):
    settings = get_settings()
    if not settings.department_demo_active or department not in DEPARTMENTS:
        raise HTTPException(404, "Department demo unavailable")
    trusted_origin(request, required=True)
    if urlsplit(request.headers["Origin"]).hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise HTTPException(403, "Department demo requires a loopback origin")
    user = f"echo-demo-{department}"
    token = token_urlsafe(32)
    with database(request) as connection:
        connection.execute("INSERT INTO organizations(id,name) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                           (DEMO_NEXUS, "Nexus Technologies · Synthetic Demo"))
        connection.execute("""
            INSERT INTO departments(id,organization_id,name,description)
            SELECT 'demo-' || id, %s, name, description FROM departments WHERE organization_id = %s
            ON CONFLICT DO NOTHING
        """, (DEMO_NEXUS, NEXUS))
        connection.execute("""
            INSERT INTO organization_users(id,google_subject,email,display_name)
            SELECT %s,%s,%s,name || ' Demo' FROM departments WHERE id=%s ON CONFLICT DO NOTHING
        """, (user, f"synthetic:{department}", f"{department}@echo-demo.invalid", f"demo-{department}"))
        connection.execute("""
            INSERT INTO memberships VALUES (%s,%s,%s,'department_member','active') ON CONFLICT DO NOTHING
        """, (user, DEMO_NEXUS, f"demo-{department}"))
        connection.execute("DELETE FROM organization_sessions WHERE expires_at <= now()")
        if old_token := request.cookies.get(DEMO_SESSION):
            connection.execute("DELETE FROM organization_sessions WHERE token_hash=%s", (digest(old_token),))
        connection.execute("INSERT INTO organization_sessions VALUES (%s,%s,%s,now() + make_interval(secs => %s))",
                           (digest(token), user, DEMO_NEXUS, settings.session_ttl_seconds))
        profile = connection.execute(PROFILE_QUERY + " WHERE u.id=%s AND o.id=%s", (user, DEMO_NEXUS)).fetchone()
    set_cookie(response, DEMO_SESSION, token, settings.session_ttl_seconds)
    return {**profile, "mode": "department_demo"}


@router.post("/auth/google/challenge")
def google_challenge(request: Request, response: Response):
    trusted_origin(request, required=True)
    if not get_settings().google_client_id:
        raise HTTPException(503, "Google Sign-In is not configured")
    nonce = token_urlsafe(32)
    with database(request) as connection:
        connection.execute("DELETE FROM google_login_challenges WHERE expires_at <= now()")
        connection.execute("INSERT INTO google_login_challenges VALUES (%s, now() + interval '5 minutes')",
                           (digest(nonce),))
    set_cookie(response, CHALLENGE, nonce, 300)
    response.headers["Cache-Control"] = "no-store"
    return {"nonce": nonce}


@router.post("/auth/google")
def google_login(body: GoogleCredential, request: Request, response: Response):
    trusted_origin(request, required=True)
    settings = get_settings()
    nonce = request.cookies.get(CHALLENGE)
    if not settings.google_client_id:
        raise HTTPException(503, "Google Sign-In is not configured")
    if not nonce:
        raise HTTPException(401, "Start Google Sign-In again")
    try:
        claims = verify_google_token(body.credential, settings.google_client_id)
    except TransportError:
        raise HTTPException(503, "Google identity verification is temporarily unavailable") from None
    except (ValueError, GoogleAuthError):
        raise HTTPException(401, "Google identity could not be verified") from None
    subject, email = claims.get("sub"), claims.get("email")
    if (not isinstance(subject, str) or not subject or not isinstance(email, str)
            or claims.get("email_verified") is not True
            or not (email.casefold().endswith("@gmail.com") or claims.get("hd"))
            or not isinstance(claims.get("nonce"), str) or not compare_digest(claims["nonce"].encode(), nonce.encode())):
        raise HTTPException(401, "Google identity could not be verified")
    approved = assignment(email)
    if not approved:
        raise HTTPException(403, "This Google account is not approved for Nexus Technologies")
    department, role = approved
    token = token_urlsafe(32)
    avatar = claims.get("picture")
    if (not isinstance(avatar, str) or len(avatar) > 2048 or
            urlsplit(avatar).scheme != "https" or urlsplit(avatar).hostname not in {"lh3.googleusercontent.com", "lh4.googleusercontent.com"}):
        avatar = None
    with database(request) as connection:
        consumed = connection.execute("""
            DELETE FROM google_login_challenges WHERE nonce_hash = %s AND expires_at > now() RETURNING nonce_hash
        """, (digest(nonce),)).fetchone()
        if not consumed:
            raise HTTPException(401, "Start Google Sign-In again")
        connection.execute("SELECT pg_advisory_xact_lock(4025174)")
        previous = connection.execute("SELECT google_subject FROM organization_users WHERE lower(email) = %s",
                                      (email.casefold(),)).fetchone()
        if previous and previous["google_subject"] != subject:
            raise HTTPException(403, "This account requires administrator review")
        user = connection.execute("""
            INSERT INTO organization_users (id, google_subject, email, display_name, avatar_url)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (google_subject) DO UPDATE SET email = EXCLUDED.email,
                display_name = EXCLUDED.display_name, avatar_url = EXCLUDED.avatar_url
            RETURNING id
        """, (uuid4().hex, subject, email.casefold(), str(claims.get("name") or email)[:200], avatar)).fetchone()
        connection.execute("""
            INSERT INTO memberships VALUES (%s, %s, %s, %s, 'active')
            ON CONFLICT (user_id, organization_id) DO UPDATE
            SET department_id = EXCLUDED.department_id, role = EXCLUDED.role
        """, (user["id"], NEXUS, department, role))
        profile = connection.execute(PROFILE_QUERY + " WHERE u.id = %s AND o.id = %s AND m.status = 'active'",
                                     (user["id"], NEXUS)).fetchone()
        if not profile:
            raise HTTPException(403, "Membership is disabled")
        connection.execute("DELETE FROM organization_sessions WHERE expires_at <= now()")
        if old_token := request.cookies.get(SESSION):
            connection.execute("DELETE FROM organization_sessions WHERE token_hash = %s", (digest(old_token),))
        connection.execute("""
            INSERT INTO organization_sessions VALUES (%s, %s, %s, now() + make_interval(secs => %s))
        """, (digest(token), user["id"], NEXUS, settings.session_ttl_seconds))
    clear_cookie(response, CHALLENGE)
    set_cookie(response, SESSION, token, settings.session_ttl_seconds)
    response.headers["Cache-Control"] = "no-store"
    return {**profile, "mode": "google"}


@router.post("/auth/logout")
def logout(request: Request, response: Response):
    trusted_origin(request, required=True)
    cookie = DEMO_SESSION if get_settings().department_demo_active else SESSION
    if token := request.cookies.get(cookie):
        with database(request) as connection:
            connection.execute("DELETE FROM organization_sessions WHERE token_hash = %s", (digest(token),))
    clear_cookie(response, cookie)
    clear_cookie(response, CHALLENGE)
    return {"signed_out": True}


@router.get("/auth/me")
def me(response: Response, actor: Identity = Depends(identity)):
    response.headers["Cache-Control"] = "no-store"
    return actor.profile or {"id": actor.name, "display_name": "Local demo user", "mode": "demo",
                             "organization_id": LEGACY, "organization_name": "ECHO Development Demo",
                             "department_name": "Development Demo"}


@router.get("/organization")
def organization(request: Request, actor: Identity = Depends(identity)):
    if actor.organization_id == LEGACY and not request.app.state.database_url():
        return {"id": LEGACY, "name": "ECHO Development Demo", "departments": []}
    with database(request) as connection:
        result = connection.execute("SELECT * FROM organizations WHERE id = %s", (actor.organization_id,)).fetchone()
        result["departments"] = connection.execute("SELECT * FROM departments WHERE organization_id = %s ORDER BY name",
                                                   (actor.organization_id,)).fetchall()
        return result


@router.get("/organization/departments/{department_id}")
def department_details(department_id: str, request: Request, actor: Identity = Depends(identity)):
    with database(request) as connection:
        result = connection.execute("SELECT * FROM departments WHERE id = %s AND organization_id = %s",
                                    (department_id, actor.organization_id)).fetchone()
    if not result:
        raise HTTPException(404, "Department not found")
    return result


@router.get("/organization/members")
def members(request: Request, actor: Identity = Depends(identity)):
    if actor.organization_id == LEGACY:
        return []
    with database(request) as connection:
        profiles = connection.execute(PROFILE_QUERY + " WHERE o.id = %s AND m.status = 'active' ORDER BY u.display_name",
                                      (actor.organization_id,)).fetchall()
    return [{key: value for key, value in profile.items() if key != "email"} for profile in profiles
            if actor.organization_id == DEMO_NEXUS
            or assignment(profile["email"]) == (profile["department_id"], profile["role"])]
