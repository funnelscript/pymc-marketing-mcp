"""Tests for Casdoor & OpenConnector-inspired OAuth 2.1 replay, revocation, and introspection."""

from __future__ import annotations

import base64
import hashlib
from urllib.parse import parse_qs, urlparse

from starlette.applications import Starlette
from starlette.testclient import TestClient

from marketing_mcp.app import Application
from marketing_mcp.auth import JWTValidator
from marketing_mcp.config import Settings
from marketing_mcp.http.oauth import OAuthControlAPI, _signing_secret


def _make_oauth_client(tmp_path) -> tuple[TestClient, Application]:
    settings = Settings(
        data_dir=tmp_path / "data",
        artifact_dir=tmp_path / "artifacts",
        metadata_db=tmp_path / "metadata.db",
        ingest_dir=tmp_path,
        api_key="test-master-secret-32-bytes-long-key!",
    )
    app = Application(settings)
    oauth = OAuthControlAPI(app)
    starlette_app = Starlette(routes=oauth.routes())
    return TestClient(starlette_app), app


def _pkce_pair() -> tuple[str, str]:
    verifier = "test-verifier-1234567890-abcdef"
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
    return verifier, challenge


def test_oauth_metadata_advertises_revocation_and_introspection(tmp_path) -> None:
    client, _ = _make_oauth_client(tmp_path)
    resp = client.get("/.well-known/oauth-authorization-server")
    assert resp.status_code == 200
    body = resp.json()
    assert body["revocation_endpoint"].endswith("/oauth/revoke")
    assert body["introspection_endpoint"].endswith("/oauth/introspect")


def test_oauth_code_replay_is_rejected_and_token_revocation_works(tmp_path) -> None:
    client, app = _make_oauth_client(tmp_path)

    reg = client.post(
        "/register",
        json={"client_name": "Test Client", "redirect_uris": ["http://localhost:8765/callback"]},
    )
    assert reg.status_code == 201
    client_id = reg.json()["client_id"]

    verifier, challenge = _pkce_pair()
    auth_resp = client.post(
        "/oauth/authorize",
        data={
            "client_id": client_id,
            "redirect_uri": "http://localhost:8765/callback",
            "state": "xyz",
            "scope": "marketing:read marketing:model",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "email": "",
            "password": "test-master-secret-32-bytes-long-key!",
        },
        follow_redirects=False,
    )
    assert auth_resp.status_code == 302
    location = auth_resp.headers["location"]
    code = parse_qs(urlparse(location).query)["code"][0]

    # First exchange succeeds
    tok1 = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": "http://localhost:8765/callback",
            "code_verifier": verifier,
        },
    )
    assert tok1.status_code == 200
    access_token = tok1.json()["access_token"]

    # Replay of the same authorization code is rejected
    tok2 = client.post(
        "/oauth/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": "http://localhost:8765/callback",
            "code_verifier": verifier,
        },
    )
    assert tok2.status_code == 400
    assert tok2.json()["error"] == "invalid_grant"

    # Introspection reports active=True before revocation
    intro1 = client.post("/oauth/introspect", data={"token": access_token})
    assert intro1.status_code == 200
    assert intro1.json()["active"] is True
    assert "marketing:read" in intro1.json()["scope"]

    # JWTValidator accepts token before revocation
    validator = JWTValidator(secret=_signing_secret(app))
    ctx_before = validator.validate(access_token)
    assert ctx_before is not None and ctx_before.authenticated is True

    # Revoke token (RFC 7009)
    rev = client.post("/oauth/revoke", data={"token": access_token})
    assert rev.status_code == 200

    # Introspection reports active=False after revocation
    intro2 = client.post("/oauth/introspect", data={"token": access_token})
    assert intro2.status_code == 200
    assert intro2.json()["active"] is False

    # JWTValidator rejects revoked token
    ctx_after = validator.validate(access_token)
    assert ctx_after is not None and ctx_after.authenticated is False
    assert "revoked" in (ctx_after.error_message or "").lower()
