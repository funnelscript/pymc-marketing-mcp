"""Admin and Member portal HTTP endpoints (control plane, activation codes, analytics)."""

from __future__ import annotations

import os

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from marketing_mcp import __version__
from marketing_mcp.app import Application
from marketing_mcp.auth import JWTValidator, create_jwt_token
from marketing_mcp.credentials.members import get_free_starter_credits
from marketing_mcp.errors import DomainError
from marketing_mcp.http.health import check_readiness
from marketing_mcp.http.oauth import _public_base_url, _signing_secret, _verify_master_secret
from marketing_mcp.mcp.clients import build_supported_clients
from marketing_mcp.security import supabase_auth


def _is_admin_request(request: Request, application: Application) -> bool:
    secret_hdr = request.headers.get("x-admin-secret", "")
    if secret_hdr and _verify_master_secret(secret_hdr, application):
        return True
    auth_hdr = request.headers.get("authorization", "")
    if auth_hdr.lower().startswith("bearer "):
        token = auth_hdr[7:].strip()
        if _verify_master_secret(token, application):
            return True
        ctx = JWTValidator(secret=_signing_secret(application)).validate(token)
        if ctx and ctx.authenticated and ctx.client_id == "admin":
            return True
    return False


def _extract_member_id(request: Request, application: Application) -> str:
    auth_hdr = request.headers.get("authorization", "")
    if not auth_hdr.lower().startswith("bearer "):
        raise DomainError("AUTH_REQUIRED", "Bearer token required.")
    token = auth_hdr[7:].strip()
    ctx = JWTValidator(secret=_signing_secret(application)).validate(token)
    if not ctx or not ctx.authenticated or not ctx.client_id.startswith("usr_"):
        raise DomainError("AUTH_REQUIRED", ctx.error_message if ctx and ctx.error_message else "Invalid member session.")
    return ctx.client_id


class PortalControlAPI:
    """Admin (/admin-api/*) and Member (/api/member/*) HTTP routes."""

    def __init__(self, application: Application):
        self.app = application

    # ------------------------------------------------------------------
    # Admin Endpoints
    # ------------------------------------------------------------------
    async def admin_login(self, request: Request) -> Response:
        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"error": {"code": "INPUT_INVALID", "message": "Invalid JSON"}}, status_code=400)
        secret_input = str(body.get("secret", "")).strip()
        if not _verify_master_secret(secret_input, self.app):
            return JSONResponse({"error": {"code": "AUTH_REQUIRED", "message": "Invalid admin secret or master API key."}}, status_code=401)
        token = create_jwt_token(
            secret=_signing_secret(self.app),
            client_id="admin",
            scopes=["*"],
            tenant_id="default",
            expires_in_seconds=86400 * 7,
        )
        return JSONResponse({"token": token, "role": "admin", "email": "admin@pymc-marketing-mcp"})

    async def admin_overview(self, request: Request) -> Response:
        if not _is_admin_request(request, self.app):
            return JSONResponse({"error": {"code": "AUTH_REQUIRED", "message": "Admin authentication required."}}, status_code=401)
        return JSONResponse(self.app.members.get_admin_overview())

    async def admin_list_users(self, request: Request) -> Response:
        if not _is_admin_request(request, self.app):
            return JSONResponse({"error": {"code": "AUTH_REQUIRED", "message": "Admin authentication required."}}, status_code=401)
        return JSONResponse({"users": self.app.members.list_users_and_codes()})

    async def admin_create_code(self, request: Request) -> Response:
        if not _is_admin_request(request, self.app):
            return JSONResponse({"error": {"code": "AUTH_REQUIRED", "message": "Admin authentication required."}}, status_code=401)
        try:
            body = await request.json()
            created = self.app.members.create_activation_code(
                label=body.get("label"),
                max_calls=int(body.get("max_calls", 50)),
                call_cost=int(body["call_cost"]) if body.get("call_cost") is not None else None,
            )
            return JSONResponse({"code": created["code"], "record": created}, status_code=201)
        except (DomainError, ValueError, TypeError) as exc:
            msg = exc.message if isinstance(exc, DomainError) else str(exc)
            return JSONResponse({"error": {"code": "INPUT_INVALID", "message": msg}}, status_code=400)

    async def admin_update_code(self, request: Request) -> Response:
        if not _is_admin_request(request, self.app):
            return JSONResponse({"error": {"code": "AUTH_REQUIRED", "message": "Admin authentication required."}}, status_code=401)
        code_id = request.path_params.get("code_id", "")
        try:
            body = await request.json()
            self.app.members.update_activation_code(
                code_id,
                max_calls=int(body["max_calls"]),
                used_calls=int(body["used_calls"]),
            )
            return JSONResponse({"success": True})
        except (DomainError, KeyError, ValueError, TypeError) as exc:
            msg = exc.message if isinstance(exc, DomainError) else str(exc)
            status = 404 if isinstance(exc, DomainError) and exc.code == "NOT_FOUND" else 400
            return JSONResponse({"error": {"code": "INPUT_INVALID", "message": msg}}, status_code=status)

    async def admin_patch_code_rate(self, request: Request) -> Response:
        if not _is_admin_request(request, self.app):
            return JSONResponse({"error": {"code": "AUTH_REQUIRED", "message": "Admin authentication required."}}, status_code=401)
        code_id = request.path_params.get("code_id", "")
        try:
            body = await request.json()
            self.app.members.set_code_rate(code_id, int(body["rate"]))
            return JSONResponse({"success": True})
        except (DomainError, KeyError, ValueError, TypeError) as exc:
            msg = exc.message if isinstance(exc, DomainError) else str(exc)
            return JSONResponse({"error": {"code": "INPUT_INVALID", "message": msg}}, status_code=400)

    async def admin_patch_code_suspend(self, request: Request) -> Response:
        if not _is_admin_request(request, self.app):
            return JSONResponse({"error": {"code": "AUTH_REQUIRED", "message": "Admin authentication required."}}, status_code=401)
        code_id = request.path_params.get("code_id", "")
        try:
            body = await request.json()
            self.app.members.set_code_suspended(code_id, bool(body["suspended"]))
            return JSONResponse({"success": True})
        except (DomainError, KeyError, ValueError, TypeError) as exc:
            msg = exc.message if isinstance(exc, DomainError) else str(exc)
            return JSONResponse({"error": {"code": "INPUT_INVALID", "message": msg}}, status_code=400)

    async def admin_delete_code(self, request: Request) -> Response:
        if not _is_admin_request(request, self.app):
            return JSONResponse({"error": {"code": "AUTH_REQUIRED", "message": "Admin authentication required."}}, status_code=401)
        code_id = request.path_params.get("code_id", "")
        try:
            self.app.members.delete_activation_code(code_id)
            return JSONResponse({"success": True})
        except DomainError as exc:
            return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=404)

    async def admin_get_rate(self, request: Request) -> Response:
        if not _is_admin_request(request, self.app):
            return JSONResponse({"error": {"code": "AUTH_REQUIRED", "message": "Admin authentication required."}}, status_code=401)
        return JSONResponse({"rate": self.app.members.get_global_rate()})

    async def admin_patch_rate(self, request: Request) -> Response:
        if not _is_admin_request(request, self.app):
            return JSONResponse({"error": {"code": "AUTH_REQUIRED", "message": "Admin authentication required."}}, status_code=401)
        try:
            body = await request.json()
            rate = self.app.members.set_global_rate(int(body["rate"]))
            return JSONResponse({"success": True, "rate": rate})
        except (DomainError, KeyError, ValueError, TypeError) as exc:
            msg = exc.message if isinstance(exc, DomainError) else str(exc)
            return JSONResponse({"error": {"code": "INPUT_INVALID", "message": msg}}, status_code=400)

    async def admin_system_health(self, request: Request) -> Response:
        if not _is_admin_request(request, self.app):
            return JSONResponse({"error": {"code": "AUTH_REQUIRED", "message": "Admin authentication required."}}, status_code=401)
        is_ready, checks = check_readiness(self.app)
        base = _public_base_url(request, self.app)
        return JSONResponse(
            {
                "status": "ready" if is_ready else "unready",
                "version": __version__,
                "checks": checks,
                "endpoints": {
                    "mcp": f"{base}/mcp",
                    "oauth_metadata": f"{base}/.well-known/oauth-authorization-server",
                    "dcr": f"{base}/register",
                    "health_ready": f"{base}/health/ready",
                },
                "overview": self.app.members.get_admin_overview(),
            }
        )

    async def admin_analytics(self, request: Request) -> Response:
        if not _is_admin_request(request, self.app):
            return JSONResponse({"error": {"code": "AUTH_REQUIRED", "message": "Admin authentication required."}}, status_code=401)
        return JSONResponse({"tools": self.app.members.get_skills_analytics()})

    # ------------------------------------------------------------------
    # Member Endpoints
    # ------------------------------------------------------------------
    def _issue_member_token(self, member_id: str, tenant_id: str) -> str:
        return create_jwt_token(
            secret=_signing_secret(self.app),
            client_id=member_id,
            scopes=["marketing:read", "marketing:model", "marketing:decide"],
            tenant_id=tenant_id,
            expires_in_seconds=86400 * 30,
        )

    async def member_register(self, request: Request) -> Response:
        try:
            body = await request.json()
            email = str(body.get("email", ""))
            password = str(body.get("password", ""))
            activation_code = str(body.get("activation_code", "")).strip()
            display_name = str(body.get("display_name", ""))

            if activation_code:
                member = self.app.members.register_member(
                    email=email,
                    password=password,
                    activation_code=activation_code,
                    display_name=display_name,
                )
                overview = self.app.members.get_member_overview(member["id"])
            else:
                sb = supabase_auth.SupabaseAuthClient()
                if sb.enabled:
                    sb_user = await sb.sign_up(email=email, password=password, display_name=display_name)
                    overview = self.app.members.provision_external_member(
                        email=sb_user.email,
                        display_name=sb_user.display_name,
                    )
                    if not sb_user.email_confirmed:
                        return JSONResponse(
                            {
                                "email_confirmation_required": True,
                                "message": "Check your email to confirm your account, then sign in.",
                                "member": overview,
                            },
                            status_code=201,
                        )
                else:
                    overview = self.app.members.register_free_member(
                        email=email,
                        password=password,
                        display_name=display_name,
                    )

            token = self._issue_member_token(overview["id"], overview["tenant_id"])
            return JSONResponse({"token": token, "member": overview}, status_code=201)
        except DomainError as exc:
            status = 409 if exc.code == "CONFLICT" else (403 if exc.code == "AUTH_FORBIDDEN" else 400)
            return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=status)

    async def member_login(self, request: Request) -> Response:
        try:
            body = await request.json()
            email = str(body.get("email", ""))
            password = str(body.get("password", ""))
            sb = supabase_auth.SupabaseAuthClient()
            if sb.enabled:
                sb_user = await sb.sign_in(email=email, password=password)
                overview = self.app.members.provision_external_member(
                    email=sb_user.email,
                    display_name=sb_user.display_name,
                )
            else:
                overview = self.app.members.authenticate_member(email=email, password=password)
            token = self._issue_member_token(overview["id"], overview["tenant_id"])
            return JSONResponse({"token": token, "member": overview})
        except DomainError as exc:
            status = 403 if exc.code == "AUTH_FORBIDDEN" else 401
            return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=status)

    async def member_supabase_exchange(self, request: Request) -> Response:
        """Exchange a Supabase OAuth/Magic-Link access token for a PyMC MCP member session."""
        try:
            body = await request.json()
            access_token = str(body.get("access_token", "")).strip()
            sb = supabase_auth.SupabaseAuthClient()
            if not sb.enabled:
                raise DomainError("CONFIG_INVALID", "Supabase Auth is not configured.")
            sb_user = await sb.get_user(access_token)
            overview = self.app.members.provision_external_member(
                email=sb_user.email,
                display_name=sb_user.display_name,
            )
            token = self._issue_member_token(overview["id"], overview["tenant_id"])
            return JSONResponse({"token": token, "member": overview})
        except DomainError as exc:
            status = 403 if exc.code == "AUTH_FORBIDDEN" else 401
            return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=status)

    async def member_overview(self, request: Request) -> Response:
        try:
            member_id = _extract_member_id(request, self.app)
            overview = self.app.members.get_member_overview(member_id)
            return JSONResponse({"member": overview})
        except DomainError as exc:
            status = 404 if exc.code == "NOT_FOUND" else 401
            return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=status)

    async def member_mcp_config(self, request: Request) -> Response:
        base = _public_base_url(request, self.app)
        mcp_url = f"{base}/mcp"
        sb = supabase_auth.SupabaseAuthClient()
        return JSONResponse(
            {
                "base_url": base,
                "mcp_url": mcp_url,
                "oauth_authorization_server": f"{base}/.well-known/oauth-authorization-server",
                "oauth_registration": f"{base}/register",
                "auth_enabled": bool(os.getenv("MARKETING_MCP_API_KEY") or self.app.settings.auth_enabled),
                "free_credits": get_free_starter_credits(),
                "supabase_enabled": sb.enabled,
                "supabase_url": sb.url if sb.enabled else None,
                "supabase_anon_key": sb.anon_key if sb.enabled else None,
                "supported_clients": build_supported_clients(mcp_url),
            }
        )

    def routes(self) -> list[Route]:
        return [
            Route("/admin-api/login", self.admin_login, methods=["POST"]),
            Route("/admin-api/overview", self.admin_overview, methods=["GET"]),
            Route("/admin-api/users", self.admin_list_users, methods=["GET"]),
            Route("/admin-api/codes", self.admin_create_code, methods=["POST"]),
            Route("/admin-api/codes/{code_id}", self.admin_update_code, methods=["PUT"]),
            Route("/admin-api/codes/{code_id}/rate", self.admin_patch_code_rate, methods=["PATCH"]),
            Route("/admin-api/codes/{code_id}/suspend", self.admin_patch_code_suspend, methods=["PATCH"]),
            Route("/admin-api/codes/{code_id}", self.admin_delete_code, methods=["DELETE"]),
            Route("/admin-api/settings/rate", self.admin_get_rate, methods=["GET"]),
            Route("/admin-api/settings/rate", self.admin_patch_rate, methods=["PATCH"]),
            Route("/admin-api/system-health", self.admin_system_health, methods=["GET"]),
            Route("/admin-api/analytics", self.admin_analytics, methods=["GET"]),
            Route("/api/member/register", self.member_register, methods=["POST"]),
            Route("/api/member/login", self.member_login, methods=["POST"]),
            Route("/api/member/supabase-exchange", self.member_supabase_exchange, methods=["POST"]),
            Route("/api/member/overview", self.member_overview, methods=["GET"]),
            Route("/api/member/mcp-config", self.member_mcp_config, methods=["GET"]),
        ]
