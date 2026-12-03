"""OAuth 2.1 Authorization Server & RFC 7591 Dynamic Client Registration for MCP clients."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from typing import Any
from urllib.parse import urlencode

import jwt
from pydantic import BaseModel, ConfigDict, field_validator, model_validator
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from marketing_mcp.app import Application
from marketing_mcp.auth import GLOBAL_REVOCATION_STORE, create_jwt_token
from marketing_mcp.credentials.members import get_free_starter_credits
from marketing_mcp.errors import DomainError
from marketing_mcp.http.oauth_ui import render_authorize_html
from marketing_mcp.mcp.clients import (
    PRE_REGISTERED_CLIENT_PREFIXES,
    is_allowed_redirect_uri,
    resolve_client_brand,
)
from marketing_mcp.security import supabase_auth

OAUTH_SESSION_COOKIE = "pymc_oauth_session"
SUPABASE_PENDING_COOKIE = "pymc_sb_pending"


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _sign_payload(payload: dict[str, Any], secret: str, prefix: str) -> str:
    body = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = _b64url_encode(hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest())
    return f"{prefix}.{body}.{sig}"


def _verify_payload(token: str, secret: str, prefix: str) -> dict[str, Any] | None:
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != prefix:
        return None
    _, body, sig = parts
    expected = _b64url_encode(hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest())
    if not secrets.compare_digest(sig, expected):
        return None
    try:
        data = json.loads(_b64url_decode(body).decode("utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _resolve_oauth_client(client_id: str, redirect_uri: str, secret: str) -> dict[str, Any] | None:
    if not client_id or not redirect_uri or not is_allowed_redirect_uri(redirect_uri):
        return None
    if client_id.startswith("dcr."):
        claims = _verify_payload(client_id, secret, "dcr")
        if not claims:
            return None
        uris = claims.get("redirect_uris") or []
        if uris and redirect_uri not in uris:
            return None
        raw_name = str(claims.get("client_name") or "MCP Client")
        return {
            "client_id": client_id,
            "client_name": resolve_client_brand(raw_name, redirect_uri),
            "auth_method": "none",
        }
    if client_id.startswith(PRE_REGISTERED_CLIENT_PREFIXES):
        return {
            "client_id": client_id,
            "client_name": resolve_client_brand(client_id, redirect_uri),
            "auth_method": "none",
        }
    return None


def _public_base_url(request: Request, application: Application) -> str:
    configured = getattr(application.settings, "public_base_url", None) or os.getenv("MARKETING_MCP_PUBLIC_BASE_URL")
    if configured:
        return configured.rstrip("/")
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme or "https"
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{proto}://{host}".rstrip("/")


def _signing_secret(application: Application) -> str:
    secret = (
        getattr(application.settings, "token_secret", None)
        or os.getenv("MARKETING_MCP_TOKEN_SECRET")
        or os.getenv("MARKETING_MCP_API_KEY")
    )
    if not secret:
        # Ephemeral fallback only for local/test environments without configured secrets.
        secret = application.settings.data_dir.as_posix()
    return str(secret)


def _master_secrets(application: Application) -> list[str]:
    candidates: list[str] = []
    for raw in (
        os.getenv("MARKETING_MCP_ADMIN_SECRET", ""),
        os.getenv("MARKETING_MCP_API_KEY", ""),
        getattr(application.settings, "api_key", "") or "",
    ):
        for item in raw.split(","):
            val = item.strip()
            if val:
                candidates.append(val)
    return candidates


def _verify_master_secret(candidate: str, application: Application) -> bool:
    if not candidate:
        return False
    return any(secrets.compare_digest(candidate.strip(), expected) for expected in _master_secrets(application))


# (Replaced by marketing_mcp.http.oauth_ui.render_authorize_html)


_DEFAULT_OAUTH_SCOPE = "marketing:read marketing:model marketing:decide"


class OAuthMetadata(BaseModel):
    """RFC 8414 OAuth 2.0 Authorization Server Metadata with null-field suppression."""

    model_config = ConfigDict(extra="ignore")

    issuer: str
    authorization_endpoint: str | None = None
    token_endpoint: str
    registration_endpoint: str | None = None
    revocation_endpoint: str | None = None
    introspection_endpoint: str | None = None
    scopes_supported: list[str] = ["marketing:read", "marketing:model", "marketing:decide"]
    response_types_supported: list[str] = ["code"]
    grant_types_supported: list[str] = ["authorization_code"]
    token_endpoint_auth_methods_supported: list[str] = ["none", "client_secret_post"]
    code_challenge_methods_supported: list[str] = ["S256"]

    @field_validator(
        "scopes_supported",
        "response_types_supported",
        "grant_types_supported",
        "token_endpoint_auth_methods_supported",
        "code_challenge_methods_supported",
    )
    @classmethod
    def _non_empty_list(cls, value: list[str], info: Any) -> list[str]:
        if not value:
            raise ValueError(f"{info.field_name} cannot be empty")
        return value

    @model_validator(mode="after")
    def _require_authorize_for_auth_code(self) -> OAuthMetadata:
        if "authorization_code" in self.grant_types_supported and not self.authorization_endpoint:
            raise ValueError(
                "authorization_endpoint is required when authorization_code grant is supported"
            )
        return self


class _ConsumedCodeStore:
    """Thread-safe, bounded single-use authorization code tracker (RFC 6749 §4.1.2)."""

    def __init__(self, max_entries: int = 2048) -> None:
        self._max_entries = max(1, max_entries)
        self._consumed: dict[str, int] = {}
        self._lock = threading.Lock()

    def consume(self, jti: str, exp: int) -> bool:
        now = int(time.time())
        with self._lock:
            expired = [k for k, v in self._consumed.items() if v < now]
            for k in expired:
                del self._consumed[k]
            if jti in self._consumed:
                return False
            if len(self._consumed) >= self._max_entries:
                oldest = next(iter(self._consumed))
                del self._consumed[oldest]
            self._consumed[jti] = exp
            return True


class OAuthControlAPI:
    """Starlette routes implementing OAuth 2.1 + RFC 7591 DCR for MCP clients."""

    def __init__(self, application: Application):
        self.app = application
        self._consumed_codes = _ConsumedCodeStore()

    async def authorization_server_metadata(self, request: Request) -> Response:
        base = _public_base_url(request, self.app)
        metadata = OAuthMetadata(
            issuer=base,
            authorization_endpoint=f"{base}/oauth/authorize",
            token_endpoint=f"{base}/oauth/token",
            registration_endpoint=f"{base}/register",
            revocation_endpoint=f"{base}/oauth/revoke",
            introspection_endpoint=f"{base}/oauth/introspect",
        )
        return JSONResponse(metadata.model_dump(exclude_none=True))

    async def protected_resource_metadata(self, request: Request) -> Response:
        base = _public_base_url(request, self.app)
        return JSONResponse(
            {
                "resource": f"{base}/mcp",
                "authorization_servers": [base],
                "bearer_methods_supported": ["header"],
                "scopes_supported": ["marketing:read", "marketing:model", "marketing:decide"],
            }
        )

    async def register_client(self, request: Request) -> Response:
        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"error": "invalid_client_metadata", "error_description": "Invalid JSON body"}, status_code=400)

        redirect_uris = body.get("redirect_uris")
        if not isinstance(redirect_uris, list) or not redirect_uris:
            return JSONResponse(
                {"error": "invalid_redirect_uri", "error_description": "redirect_uris must be a non-empty list"},
                status_code=400,
            )
        for uri in redirect_uris:
            if not isinstance(uri, str) or not is_allowed_redirect_uri(uri):
                return JSONResponse(
                    {"error": "invalid_redirect_uri", "error_description": f"Disallowed redirect_uri: {uri}"},
                    status_code=400,
                )

        client_name = str(body.get("client_name") or "MCP Client")[:120]
        secret = _signing_secret(self.app)
        client_id = _sign_payload(
            {
                "client_name": client_name,
                "redirect_uris": redirect_uris,
                "iat": int(time.time()),
                "jti": secrets.token_hex(8),
            },
            secret,
            "dcr",
        )
        return JSONResponse(
            {
                "client_id": client_id,
                "client_name": client_name,
                "redirect_uris": redirect_uris,
                "grant_types": ["authorization_code"],
                "response_types": ["code"],
                "token_endpoint_auth_method": "none",
            },
            status_code=201,
        )

    def _read_session_cookie(self, request: Request) -> dict[str, Any] | None:
        raw = request.cookies.get(OAUTH_SESSION_COOKIE, "")
        if not raw:
            return None
        claims = _verify_payload(raw, _signing_secret(self.app), "oauthsess")
        if not claims or int(claims.get("exp", 0)) < int(time.time()):
            return None
        return claims

    def _issue_auth_code_redirect(
        self,
        *,
        subject: str,
        tenant_id: str,
        email: str | None,
        client_id: str,
        redirect_uri: str,
        state: str,
        scope: str,
        code_challenge: str,
        code_challenge_method: str,
    ) -> RedirectResponse:
        secret = _signing_secret(self.app)
        code_payload = {
            "sub": subject,
            "tenant_id": tenant_id or "default",
            "scopes": [s for s in scope.split() if s] or ["marketing:read", "marketing:model", "marketing:decide"],
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "code_challenge": code_challenge,
            "code_challenge_method": code_challenge_method,
            "exp": int(time.time()) + 300,
            "jti": secrets.token_hex(8),
        }
        auth_code = _sign_payload(code_payload, secret, "oauthcode")
        params = {"code": auth_code}
        if state:
            params["state"] = state
        sep = "&" if "?" in redirect_uri else "?"
        resp = RedirectResponse(f"{redirect_uri}{sep}{urlencode(params)}", status_code=302)
        if email and subject.startswith("usr_"):
            sess = _sign_payload(
                {
                    "sub": subject,
                    "tenant_id": tenant_id or "default",
                    "email": email,
                    "exp": int(time.time()) + 86400 * 7,
                },
                secret,
                "oauthsess",
            )
            resp.set_cookie(
                OAUTH_SESSION_COOKIE,
                sess,
                max_age=86400 * 7,
                httponly=True,
                samesite="lax",
            )
        return resp

    async def authorize_get(self, request: Request) -> Response:
        q = request.query_params
        client_id = q.get("client_id", "")
        redirect_uri = q.get("redirect_uri", "")
        state = q.get("state", "")
        scope = (q.get("scope") or "").strip() or _DEFAULT_OAUTH_SCOPE
        code_challenge = q.get("code_challenge", "")
        code_challenge_method = q.get("code_challenge_method", "S256")
        mode = q.get("mode", "signin")

        client = _resolve_oauth_client(client_id, redirect_uri, _signing_secret(self.app))
        if not client:
            return JSONResponse(
                {"error": "invalid_client", "error_description": "Unknown client_id or disallowed redirect_uri"},
                status_code=400,
            )
        sess = self._read_session_cookie(request)
        sb = supabase_auth.SupabaseAuthClient()
        return HTMLResponse(
            render_authorize_html(
                client_name=client["client_name"],
                client_id=client_id,
                redirect_uri=redirect_uri,
                state=state,
                scope=scope,
                code_challenge=code_challenge,
                code_challenge_method=code_challenge_method,
                free_credits=get_free_starter_credits(),
                active_tab="signup" if mode == "signup" else "signin",
                session_email=str(sess["email"]) if sess else None,
                supabase_enabled=sb.enabled,
            )
        )

    async def authorize_post(self, request: Request) -> Response:
        form = await request.form()
        action = str(form.get("action", "signin")).strip().lower()
        client_id = str(form.get("client_id", ""))
        redirect_uri = str(form.get("redirect_uri", ""))
        state = str(form.get("state", ""))
        scope = str(form.get("scope", "")).strip() or _DEFAULT_OAUTH_SCOPE
        code_challenge = str(form.get("code_challenge", ""))
        code_challenge_method = str(form.get("code_challenge_method", "S256"))
        email = str(form.get("email", "")).strip()
        password = str(form.get("password", ""))
        display_name = str(form.get("display_name", "")).strip()
        activation_code = str(form.get("activation_code", "")).strip()

        secret = _signing_secret(self.app)
        client = _resolve_oauth_client(client_id, redirect_uri, secret)
        if not client:
            return JSONResponse({"error": "invalid_client"}, status_code=400)

        sb = supabase_auth.SupabaseAuthClient()
        sess = self._read_session_cookie(request)

        def fail(msg: str, *, tab: str = "signin", suggest_signup: bool = False) -> HTMLResponse:
            return HTMLResponse(
                render_authorize_html(
                    client_name=client["client_name"],
                    client_id=client_id,
                    redirect_uri=redirect_uri,
                    state=state,
                    scope=scope,
                    code_challenge=code_challenge,
                    code_challenge_method=code_challenge_method,
                    free_credits=get_free_starter_credits(),
                    active_tab=tab,
                    prefill_email=email,
                    error_message=msg,
                    suggest_signup=suggest_signup,
                    session_email=str(sess["email"]) if sess else None,
                    supabase_enabled=sb.enabled,
                ),
                status_code=401,
            )

        subject: str
        tenant_id: str | None = None
        authed_email: str | None = None

        if action == "session" and sess:
            subject = str(sess["sub"])
            tenant_id = str(sess.get("tenant_id") or "default")
            authed_email = str(sess.get("email") or "")
            if not self.app.members.has_active_credits(subject):
                return fail("Your account has no remaining credits or is suspended.")
        elif action == "owner" or (not email and _verify_master_secret(password, self.app)):
            if not _verify_master_secret(password, self.app):
                return fail("Invalid Owner API Key.")
            subject = "owner"
            tenant_id = "default"
        elif action == "signup":
            try:
                if activation_code:
                    member = self.app.members.register_member(
                        email=email,
                        password=password,
                        activation_code=activation_code,
                        display_name=display_name,
                    )
                    subject, tenant_id, authed_email = member["id"], member["tenant_id"], member["email"]
                elif sb.enabled:
                    sb_user = await sb.sign_up(email=email, password=password, display_name=display_name)
                    overview = self.app.members.provision_external_member(
                        email=sb_user.email,
                        display_name=sb_user.display_name,
                    )
                    if not sb_user.email_confirmed:
                        return fail("Check your email to confirm your account, then sign in.", tab="signin")
                    subject, tenant_id, authed_email = overview["id"], overview["tenant_id"], overview["email"]
                else:
                    overview = self.app.members.register_free_member(
                        email=email,
                        password=password,
                        display_name=display_name,
                    )
                    subject, tenant_id, authed_email = overview["id"], overview["tenant_id"], overview["email"]
            except DomainError as exc:
                return fail(exc.message, tab="signup")
        elif email:
            try:
                if sb.enabled:
                    sb_user = await sb.sign_in(email=email, password=password)
                    member = self.app.members.provision_external_member(
                        email=sb_user.email,
                        display_name=sb_user.display_name,
                    )
                else:
                    member = self.app.members.authenticate_member(email=email, password=password)
                if not self.app.members.has_active_credits(member["id"]):
                    return fail("Your account has no remaining credits or is suspended.")
                subject, tenant_id, authed_email = member["id"], member["tenant_id"], member["email"]
            except DomainError as exc:
                suggest = not sb.enabled and not self.app.members.member_exists(email)
                return fail(exc.message, tab="signin", suggest_signup=suggest)
        else:
            return fail("Enter your email and password, or create a free account.")

        return self._issue_auth_code_redirect(
            subject=subject,
            tenant_id=tenant_id or "default",
            email=authed_email,
            client_id=client_id,
            redirect_uri=redirect_uri,
            state=state,
            scope=scope,
            code_challenge=code_challenge,
            code_challenge_method=code_challenge_method,
        )

    async def supabase_oauth_start(self, request: Request) -> Response:
        """Initiate Google/GitHub login via Supabase while preserving pending MCP OAuth PKCE state."""
        sb = supabase_auth.SupabaseAuthClient()
        if not sb.enabled:
            return JSONResponse({"error": "supabase_not_configured"}, status_code=400)
        q = request.query_params
        provider = q.get("provider", "google").strip().lower()
        if provider not in {"google", "github"}:
            return JSONResponse({"error": "unsupported_provider"}, status_code=400)
        pending = {
            "client_id": q.get("client_id", ""),
            "redirect_uri": q.get("redirect_uri", ""),
            "state": q.get("state", ""),
            "scope": (q.get("scope") or "").strip() or _DEFAULT_OAUTH_SCOPE,
            "code_challenge": q.get("code_challenge", ""),
            "code_challenge_method": q.get("code_challenge_method", "S256"),
            "exp": int(time.time()) + 600,
        }
        base = _public_base_url(request, self.app)
        auth_url = sb.oauth_authorize_url(provider=provider, redirect_to=f"{base}/oauth/supabase/callback")
        resp = RedirectResponse(auth_url, status_code=302)
        resp.set_cookie(
            SUPABASE_PENDING_COOKIE,
            _sign_payload(pending, _signing_secret(self.app), "sbpending"),
            max_age=600,
            httponly=True,
            samesite="lax",
        )
        return resp

    async def supabase_oauth_callback(self, request: Request) -> Response:
        """Complete Supabase social OAuth (fragment or query token) and redirect back to the AI client."""
        access_token = request.query_params.get("access_token", "").strip()
        if not access_token:
            # Supabase implicit flow returns access_token in URL fragment; extract & POST cleanly.
            return HTMLResponse(
                """<!doctype html><html><body><script>
const hash = new URLSearchParams(window.location.hash.slice(1));
const token = hash.get('access_token');
if (!token) { document.body.textContent = 'Missing Supabase access token.'; }
else {
  const f = document.createElement('form'); f.method = 'POST'; f.action = '/oauth/supabase/callback';
  const i = document.createElement('input'); i.type = 'hidden'; i.name = 'access_token'; i.value = token;
  f.appendChild(i); document.body.appendChild(f); f.submit();
}
</script></body></html>"""
            )
        return await self._complete_supabase_callback(request, access_token)

    async def supabase_oauth_callback_post(self, request: Request) -> Response:
        form = await request.form()
        access_token = str(form.get("access_token", "")).strip()
        return await self._complete_supabase_callback(request, access_token)

    async def _complete_supabase_callback(self, request: Request, access_token: str) -> Response:
        raw_pending = request.cookies.get(SUPABASE_PENDING_COOKIE, "")
        pending = _verify_payload(raw_pending, _signing_secret(self.app), "sbpending")
        if not pending or int(pending.get("exp", 0)) < int(time.time()):
            return JSONResponse({"error": "invalid_request", "error_description": "Expired OAuth state"}, status_code=400)
        sb = supabase_auth.SupabaseAuthClient()
        sb_user = await sb.get_user(access_token)
        member = self.app.members.provision_external_member(
            email=sb_user.email,
            display_name=sb_user.display_name,
        )
        resp = self._issue_auth_code_redirect(
            subject=member["id"],
            tenant_id=member["tenant_id"],
            email=member["email"],
            client_id=str(pending["client_id"]),
            redirect_uri=str(pending["redirect_uri"]),
            state=str(pending.get("state", "")),
            scope=str(pending.get("scope", _DEFAULT_OAUTH_SCOPE)),
            code_challenge=str(pending.get("code_challenge", "")),
            code_challenge_method=str(pending.get("code_challenge_method", "S256")),
        )
        resp.delete_cookie(SUPABASE_PENDING_COOKIE)
        return resp

    async def token_exchange(self, request: Request) -> Response:
        content_type = request.headers.get("content-type", "")
        if "application/json" in content_type:
            data = await request.json()
        else:
            form = await request.form()
            data = {k: str(v) for k, v in form.items()}

        grant_type = data.get("grant_type")
        if grant_type != "authorization_code":
            return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)

        code = str(data.get("code", ""))
        redirect_uri = str(data.get("redirect_uri", ""))
        code_verifier = str(data.get("code_verifier", ""))

        secret = _signing_secret(self.app)
        claims = _verify_payload(code, secret, "oauthcode")
        if not claims or int(claims.get("exp", 0)) < int(time.time()):
            return JSONResponse({"error": "invalid_grant", "error_description": "Authorization code is invalid or expired"}, status_code=400)

        code_jti = str(claims.get("jti") or "")
        if not code_jti or not self._consumed_codes.consume(code_jti, int(claims.get("exp", 0))):
            return JSONResponse({"error": "invalid_grant", "error_description": "Authorization code has already been used"}, status_code=400)

        if redirect_uri and claims.get("redirect_uri") != redirect_uri:
            return JSONResponse({"error": "invalid_grant", "error_description": "redirect_uri mismatch"}, status_code=400)

        expected_challenge = claims.get("code_challenge") or ""
        if expected_challenge:
            if not code_verifier:
                return JSONResponse({"error": "invalid_grant", "error_description": "Missing code_verifier"}, status_code=400)
            computed = _b64url_encode(hashlib.sha256(code_verifier.encode("ascii")).digest())
            if not secrets.compare_digest(computed, expected_challenge):
                return JSONResponse({"error": "invalid_grant", "error_description": "PKCE verification failed"}, status_code=400)

        scopes = claims.get("scopes") or ["marketing:read", "marketing:model", "marketing:decide"]
        expires_in = 86400 * 30
        access_token = create_jwt_token(
            secret=secret,
            client_id=str(claims["sub"]),
            scopes=scopes,
            tenant_id=str(claims.get("tenant_id", "default")),
            expires_in_seconds=expires_in,
        )
        return JSONResponse(
            {
                "access_token": access_token,
                "token_type": "Bearer",
                "expires_in": expires_in,
                "scope": " ".join(scopes),
            }
        )

    async def _parse_token_param(self, request: Request) -> str:
        content_type = request.headers.get("content-type", "")
        if "application/json" in content_type:
            try:
                data = await request.json()
            except ValueError:
                return ""
            return str(data.get("token", "")).strip() if isinstance(data, dict) else ""
        form = await request.form()
        return str(form.get("token", "")).strip()

    async def revoke_token(self, request: Request) -> Response:
        """RFC 7009 token revocation endpoint."""
        token = await self._parse_token_param(request)
        if token:
            secret = _signing_secret(self.app)
            try:
                payload = jwt.decode(
                    token,
                    secret,
                    algorithms=["HS256"],
                    issuer="pymc-marketing-mcp",
                    audience="mcp-clients",
                )
                jti = payload.get("jti")
                exp = int(payload.get("exp", 0))
                GLOBAL_REVOCATION_STORE.revoke(token, jti=str(jti) if jti else None, exp=exp)
            except jwt.InvalidTokenError:
                # Per RFC 7009 §2.2, invalid/expired tokens still return 200 OK.
                pass
        return JSONResponse({}, status_code=200)

    async def introspect_token(self, request: Request) -> Response:
        """RFC 7662 token introspection endpoint."""
        token = await self._parse_token_param(request)
        if not token:
            return JSONResponse({"active": False}, status_code=200)
        secret = _signing_secret(self.app)
        try:
            payload = jwt.decode(
                token,
                secret,
                algorithms=["HS256"],
                issuer="pymc-marketing-mcp",
                audience="mcp-clients",
            )
        except jwt.InvalidTokenError:
            return JSONResponse({"active": False}, status_code=200)
        jti = payload.get("jti")
        if GLOBAL_REVOCATION_STORE.is_revoked(token, jti=str(jti) if jti else None):
            return JSONResponse({"active": False}, status_code=200)
        scopes = payload.get("scopes") or []
        return JSONResponse(
            {
                "active": True,
                "sub": payload.get("sub"),
                "tenant_id": payload.get("tenant_id"),
                "scope": " ".join(scopes) if isinstance(scopes, list) else str(scopes),
                "token_type": "Bearer",
                "exp": payload.get("exp"),
                "iat": payload.get("iat"),
                "iss": payload.get("iss"),
                "jti": jti,
            },
            status_code=200,
        )

    def routes(self) -> list[Route]:
        return [
            Route("/.well-known/oauth-authorization-server", self.authorization_server_metadata, methods=["GET"]),
            Route("/.well-known/oauth-protected-resource", self.protected_resource_metadata, methods=["GET"]),
            Route("/.well-known/oauth-protected-resource/mcp", self.protected_resource_metadata, methods=["GET"]),
            Route("/register", self.register_client, methods=["POST"]),
            Route("/oauth/authorize", self.authorize_get, methods=["GET"]),
            Route("/oauth/authorize", self.authorize_post, methods=["POST"]),
            Route("/oauth/supabase/start", self.supabase_oauth_start, methods=["GET"]),
            Route("/oauth/supabase/callback", self.supabase_oauth_callback, methods=["GET"]),
            Route("/oauth/supabase/callback", self.supabase_oauth_callback_post, methods=["POST"]),
            Route("/oauth/token", self.token_exchange, methods=["POST"]),
            Route("/oauth/revoke", self.revoke_token, methods=["POST"]),
            Route("/oauth/introspect", self.introspect_token, methods=["POST"]),
        ]
