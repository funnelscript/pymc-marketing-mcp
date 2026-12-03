"""Integration tests for OAuth 2.1 DCR, Admin Control Plane, and Member Portal."""

from __future__ import annotations

import base64
import hashlib
import tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from starlette.testclient import TestClient

from marketing_mcp.cli import create_http_app
from marketing_mcp.config import Settings


def _make_test_app(tmp_dir: Path, monkeypatch):
    monkeypatch.setenv("MARKETING_MCP_PUBLIC_BASE_URL", "https://mcp.example.com")
    monkeypatch.setenv("MARKETING_MCP_TOKEN_SECRET", "jwt_signing_test_secret_67890_0123456789")
    settings = Settings(
        data_dir=tmp_dir / "data",
        artifact_dir=tmp_dir / "artifacts",
        ingest_dir=tmp_dir / "inbox",
        metadata_db=tmp_dir / "metadata.db",
        auth_enabled=True,
        api_key="mcp_master_test_secret_12345",
    )
    return create_http_app(host="0.0.0.0", api_key=settings.api_key, settings=settings)


def test_oauth_discovery_and_dcr_flow(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        app = _make_test_app(Path(tmp), monkeypatch)
        with TestClient(app, base_url="http://127.0.0.1") as client:

            # 1. Discovery metadata
            meta = client.get("/.well-known/oauth-authorization-server")
            assert meta.status_code == 200
            mjson = meta.json()
            assert mjson["issuer"] == "https://mcp.example.com"
            assert mjson["registration_endpoint"] == "https://mcp.example.com/register"
            assert "S256" in mjson["code_challenge_methods_supported"]

            res_meta = client.get("/.well-known/oauth-protected-resource/mcp")
            assert res_meta.status_code == 200
            assert res_meta.json()["resource"] == "https://mcp.example.com/mcp"

            # 2. DCR rejects disallowed redirect_uri
            bad_reg = client.post("/register", json={"redirect_uris": ["https://evil.example.org/cb"]})
            assert bad_reg.status_code == 400

            # 3. DCR succeeds for ChatGPT callback
            reg = client.post(
                "/register",
                json={
                    "client_name": "ChatGPT",
                    "redirect_uris": ["https://chatgpt.com/connector/oauth/test123"],
                },
            )
            assert reg.status_code == 201
            client_id = reg.json()["client_id"]
            assert client_id.startswith("dcr.")

            # 4. Full PKCE Authorization Code -> JWT Bearer Token -> /mcp initialize
            verifier = "test-pkce-verifier-0123456789abcdef"
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")

            auth_resp = client.post(
                "/oauth/authorize",
                data={
                    "client_id": client_id,
                    "redirect_uri": "https://chatgpt.com/connector/oauth/test123",
                    "state": "st_1",
                    "scope": "marketing:read marketing:model",
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                    "email": "",
                    "password": "mcp_master_test_secret_12345",
                },
                follow_redirects=False,
            )
            assert auth_resp.status_code == 302
            loc = auth_resp.headers["location"]
            qs = parse_qs(urlparse(loc).query)
            assert qs["state"] == ["st_1"]
            code = qs["code"][0]

            tok_resp = client.post(
                "/oauth/token",
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": "https://chatgpt.com/connector/oauth/test123",
                    "code_verifier": verifier,
                },
            )
            assert tok_resp.status_code == 200
            access_token = tok_resp.json()["access_token"]
            assert access_token

            # 5. Use OAuth Bearer token against /mcp
            mcp_resp = client.post(
                "/mcp",
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Accept": "application/json, text/event-stream",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "pytest", "version": "1.0"},
                    },
                },
            )
            assert mcp_resp.status_code == 200

def test_admin_and_member_portal_lifecycle(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        app = _make_test_app(Path(tmp), monkeypatch)
        client = TestClient(app)

        # Unauthenticated admin & member endpoints fail closed
        assert client.get("/admin-api/users").status_code == 401
        assert client.get("/api/member/overview").status_code == 401
        assert client.post("/admin-api/login", json={"secret": "wrong"}).status_code == 401

        # Admin login
        login = client.post("/admin-api/login", json={"secret": "mcp_master_test_secret_12345"})
        assert login.status_code == 200
        admin_token = login.json()["token"]
        admin_hdrs = {"Authorization": f"Bearer {admin_token}"}

        # Create activation code
        created = client.post(
            "/admin-api/codes",
            headers=admin_hdrs,
            json={"label": "Growth Team", "max_calls": 100},
        )
        assert created.status_code == 201
        activation_code = created.json()["code"]
        code_id = created.json()["record"]["id"]
        assert activation_code.startswith("PYMC-")

        # Member registration fails with invalid code
        bad_reg = client.post(
            "/api/member/register",
            json={
                "email": "member@company.com",
                "password": "strongpassword123",
                "activation_code": "PYMC-0000-0000-0000",
            },
        )
        assert bad_reg.status_code == 400

        # Member registration succeeds with valid code
        reg = client.post(
            "/api/member/register",
            json={
                "email": "member@company.com",
                "password": "strongpassword123",
                "display_name": "Growth Lead",
                "activation_code": activation_code,
            },
        )
        assert reg.status_code == 201
        member_token = reg.json()["token"]
        assert reg.json()["member"]["credits"]["remaining"] == 100

        # Member overview & Admin analytics
        ov = client.get("/api/member/overview", headers={"Authorization": f"Bearer {member_token}"})
        assert ov.status_code == 200
        assert ov.json()["member"]["email"] == "member@company.com"

        users = client.get("/admin-api/users", headers=admin_hdrs)
        assert users.status_code == 200
        assert len(users.json()["users"]) == 1
        assert users.json()["users"][0]["email"] == "member@company.com"

        # Admin suspend & update credits
        assert client.patch(f"/admin-api/codes/{code_id}/suspend", headers=admin_hdrs, json={"suspended": True}).status_code == 200
        assert client.put(f"/admin-api/codes/{code_id}", headers=admin_hdrs, json={"max_calls": 200, "used_calls": 10}).status_code == 200
        assert client.get("/admin-api/system-health", headers=admin_hdrs).status_code == 200
        assert client.get("/admin-api/analytics", headers=admin_hdrs).status_code == 200


def test_free_signup_1000_credits_and_oauth_signup_flow(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        app = _make_test_app(Path(tmp), monkeypatch)
        with TestClient(app, base_url="http://127.0.0.1") as client:
            # 1. Free portal signup without activation code grants 1000 credits
            reg = client.post(
                "/api/member/register",
                json={
                    "email": "freeuser@company.com",
                    "password": "strongpassword123",
                    "display_name": "Free Analyst",
                },
            )
            assert reg.status_code == 201
            assert reg.json()["member"]["credits"]["max_calls"] == 1000
            assert reg.json()["member"]["credits"]["remaining"] == 1000

            # 2. Direct OAuth Sign-Up right inside /oauth/authorize for Claude
            dcr = client.post(
                "/register",
                json={
                    "client_name": "Claude",
                    "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"],
                },
            )
            assert dcr.status_code == 201
            client_id = dcr.json()["client_id"]

            verifier = "oauth-signup-pkce-verifier-0123456789abcdef"
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")

            auth_page = client.get(
                "/oauth/authorize",
                params={
                    "client_id": client_id,
                    "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
                    "state": "st_signup",
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                },
            )
            assert auth_page.status_code == 200
            assert "1,000" in auth_page.text
            assert "Create Free Account" in auth_page.text

            auth_resp = client.post(
                "/oauth/authorize",
                data={
                    "action": "signup",
                    "client_id": client_id,
                    "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
                    "state": "st_signup",
                    "scope": "marketing:read marketing:model",
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                    "display_name": "New OAuth User",
                    "email": "oauthnew@company.com",
                    "password": "strongpassword123",
                },
                follow_redirects=False,
            )
            assert auth_resp.status_code == 302
            qs = parse_qs(urlparse(auth_resp.headers["location"]).query)
            assert qs["state"] == ["st_signup"]
            code = qs["code"][0]

            tok = client.post(
                "/oauth/token",
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": "https://claude.ai/api/mcp/auth_callback",
                    "code_verifier": verifier,
                },
            )
            assert tok.status_code == 200
            assert tok.json()["access_token"]

            # Verify newly signed-up OAuth user has 1000 credits
            login = client.post(
                "/api/member/login",
                json={"email": "oauthnew@company.com", "password": "strongpassword123"},
            )
            assert login.status_code == 200
            assert login.json()["member"]["credits"]["remaining"] == 1000


def test_all_known_ai_clients_dcr_and_registry(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        app = _make_test_app(Path(tmp), monkeypatch)
        with TestClient(app, base_url="http://127.0.0.1") as client:
            redirect_cases = [
                ("Claude Chat", "https://claude.ai/api/mcp/auth_callback"),
                ("Claude Cowork", "https://claude.com/oauth/callback"),
                ("ChatGPT", "https://chatgpt.com/connector/oauth/cb"),
                ("ChatGPT Work", "https://chat.openai.com/aip/oauth/callback"),
                ("Codex", "https://codex.openai.com/oauth/callback"),
                ("Antigravity", "https://antigravity.google/oauth/callback"),
                ("Gemini", "https://gemini.google.com/oauth/callback"),
                ("Gemini Spark", "https://aistudio.google.com/oauth/callback"),
                ("OpenCode", "https://opencode.ai/oauth/callback"),
                ("Kimi", "https://kimi.moonshot.cn/oauth/callback"),
                ("Minimax", "https://minimaxi.com/oauth/callback"),
                ("DeepSeek", "https://chat.deepseek.com/oauth/callback"),
                ("AnythingLLM", "http://127.0.0.1:3001/oauth/callback"),
                ("IDE Desktop", "cursor://anysphere.cursor-mcp/callback"),
            ]
            for name, uri in redirect_cases:
                res = client.post("/register", json={"client_name": name, "redirect_uris": [uri]})
                assert res.status_code == 201, f"Failed DCR for {name}: {res.text}"

            cfg = client.get("/api/member/mcp-config")
            assert cfg.status_code == 200
            cjson = cfg.json()
            assert cjson["free_credits"] == 1000
            client_ids = {item["id"] for item in cjson["supported_clients"]}
            for expected in (
                "claude",
                "chatgpt",
                "codex",
                "antigravity",
                "gemini",
                "opencode",
                "kimi",
                "minimax",
                "deepseek",
                "anything",
            ):
                assert expected in client_ids, f"Missing {expected} in supported_clients"


def test_supabase_auth_signup_and_oauth_provisioning(monkeypatch):
    from marketing_mcp.security import supabase_auth

    class _FakeSupabaseClient:
        def __init__(self, **_kwargs):
            self.enabled = True

        async def sign_up(self, *, email: str, password: str, display_name: str = ""):
            return supabase_auth.SupabaseUser(
                id="sb-user-123",
                email=email,
                display_name=display_name or "SB User",
                access_token="sb-access-token-xyz",
                email_confirmed=True,
            )

        async def sign_in(self, *, email: str, password: str):
            return supabase_auth.SupabaseUser(
                id="sb-user-123",
                email=email,
                display_name="SB User",
                access_token="sb-access-token-xyz",
                email_confirmed=True,
            )

    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "sb_anon_test_key")
    monkeypatch.setattr(supabase_auth, "SupabaseAuthClient", _FakeSupabaseClient)

    with tempfile.TemporaryDirectory() as tmp:
        app = _make_test_app(Path(tmp), monkeypatch)
        with TestClient(app, base_url="http://127.0.0.1") as client:
            reg = client.post(
                "/api/member/register",
                json={
                    "email": "sb@company.com",
                    "password": "strongpassword123",
                    "display_name": "Supabase User",
                },
            )
            assert reg.status_code == 201
            assert reg.json()["member"]["credits"]["remaining"] == 1000

            login = client.post(
                "/api/member/login",
                json={"email": "sb@company.com", "password": "strongpassword123"},
            )
            assert login.status_code == 200
            assert login.json()["member"]["email"] == "sb@company.com"


def test_supabase_publishable_key_and_oauth_public_routes(monkeypatch):
    monkeypatch.delenv("SUPABASE_ANON_KEY", raising=False)
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test_key")

    with tempfile.TemporaryDirectory() as tmp:
        app = _make_test_app(Path(tmp), monkeypatch)
        with TestClient(app, base_url="http://127.0.0.1") as client:
            cfg = client.get("/api/member/mcp-config")
            assert cfg.status_code == 200
            assert cfg.json()["supabase_enabled"] is True
            assert cfg.json()["supabase_anon_key"] == "sb_publishable_test_key"

            # Public OAuth/Supabase routes must not be blocked with 401 by MCPAuthMiddleware
            start_resp = client.get(
                "/oauth/supabase/start?provider=google&client_id=claude&redirect_uri=https://claude.ai/api/mcp/auth_callback",
                follow_redirects=False,
            )
            assert start_resp.status_code == 302
            assert "example.supabase.co/auth/v1/authorize" in start_resp.headers["location"]

            cb_resp = client.get("/oauth/supabase/callback")
            assert cb_resp.status_code == 200

            intro_resp = client.post("/oauth/introspect", data={"token": "invalid"})
            assert intro_resp.status_code == 200
            assert intro_resp.json()["active"] is False

            rev_resp = client.post("/oauth/revoke", data={"token": "invalid"})
            assert rev_resp.status_code == 200

            exch_resp = client.post("/api/member/supabase-exchange", json={"access_token": ""})
            assert exch_resp.status_code == 401
            assert exch_resp.json()["error"]["code"] == "AUTH_REQUIRED"
