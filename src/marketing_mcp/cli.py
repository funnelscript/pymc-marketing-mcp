from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

from starlette.responses import HTMLResponse, JSONResponse
from starlette.staticfiles import StaticFiles

from marketing_mcp import __version__
from marketing_mcp.accelerators import get_engine_info, get_native_invocation_stats
from marketing_mcp.app import Application
from marketing_mcp.auth import AuthManager, MCPAuthMiddleware
from marketing_mcp.config import Settings
from marketing_mcp.http.artifacts import create_artifact_download_handler
from marketing_mcp.http.credentials import CredentialControlAPI
from marketing_mcp.http.health import create_readiness_handler, liveness_handler
from marketing_mcp.http.native_middleware import NativeAdmissionMiddleware
from marketing_mcp.http.oauth import OAuthControlAPI, _signing_secret
from marketing_mcp.http.portal import PortalControlAPI
from marketing_mcp.http.safety import RequestSafetyMiddleware
from marketing_mcp.http.viz import VizControlAPI
from marketing_mcp.mcp.context import RequestScopedContextProvider
from marketing_mcp.mcp.inventory import ToolFilterConfig, parse_csv_tokens
from marketing_mcp.mcp.server import create_server

SERVICE_NAME = "pymc-marketing-mcp"


def health_payload(*, auth_enabled: bool) -> dict[str, Any]:
    """Build the health response body from the canonical runtime version."""
    return {
        "status": "healthy",
        "service": SERVICE_NAME,
        "version": __version__,
        "transport": "streamable-http",
        "auth_enabled": auth_enabled,
        "interaction_engine": get_engine_info(),
        "native_invocation_stats": get_native_invocation_stats(),
        "endpoints": {
            "mcp": "/mcp",
            "health": "/health",
        },
    }


def _dashboard_dist() -> Path:
    dist_path = Path(__file__).resolve().parent.parent.parent / "dashboard" / "dist"
    if not dist_path.exists():
        dist_path = Path("/app/dashboard/dist")
    return dist_path


def create_http_app(
    host: str = "127.0.0.1",
    api_key: str | None = None,
    application: Application | None = None,
    auth_manager: AuthManager | None = None,
    context_provider: Any = None,
    settings: Settings | None = None,
    tool_filter: ToolFilterConfig | None = None,
):
    actual_settings = settings or Settings.from_env()
    app_instance = application or Application(actual_settings)
    auth_mgr = auth_manager or AuthManager.from_settings(actual_settings)
    if auth_mgr.credential_service is None and hasattr(app_instance, "credentials"):
        auth_mgr.credential_service = app_instance.credentials
        auth_mgr.api_key_validator.credential_service = app_instance.credentials

    if api_key:
        auth_mgr.api_key_validator.add_key(api_key)
        auth_mgr.enabled = True
    if not auth_mgr.jwt_validator.secret:
        auth_mgr.jwt_validator.secret = _signing_secret(app_instance)

    if context_provider is not None:
        ctx_provider = context_provider
    elif not auth_mgr.enabled:
        from marketing_mcp.mcp.context import stdio_context_provider

        ctx_provider = stdio_context_provider
    else:
        ctx_provider = RequestScopedContextProvider()

    mcp = create_server(app_instance, context_provider=ctx_provider, tool_filter=tool_filter)
    app = mcp.streamable_http_app(host=host)

    # Starlette middleware is LIFO. Authentication is outermost, request safety
    # supplies rate limiting/correlation next, then native admission rejects malformed
    # authorized MCP traffic before the SDK parses it.
    app.add_middleware(NativeAdmissionMiddleware, mcp_path="/mcp")
    app.add_middleware(
        RequestSafetyMiddleware,
        requests_per_minute=getattr(actual_settings, "rate_limit_per_minute", 120),
    )
    app.add_middleware(MCPAuthMiddleware, auth_manager=auth_mgr)

    async def health_check(_request):
        return JSONResponse(health_payload(auth_enabled=auth_mgr.enabled))

    dist_path = _dashboard_dist()
    index_file = dist_path / "index.html"

    async def root_handler(request):
        accept = request.headers.get("accept", "")
        if "text/html" in accept and index_file.exists():
            return HTMLResponse(index_file.read_text(encoding="utf-8"))
        return await health_check(request)

    async def well_known_mcp(_request):
        return JSONResponse({
            "name": "PyMC Marketing MCP",
            "version": __version__,
            "description": "Production Marketing Mix Modeling (MMM) & Customer Lifetime Value (CLV) Bayesian Platform",
            "protocol_version": "2024-11-05",
            "mcp_endpoint": "/mcp",
            "transports": ["streamable-http", "stdio"],
            "authentication": {
                "type": "bearer" if auth_mgr.enabled else "none",
                "schemes": ["Authorization: Bearer <TOKEN>", "X-API-Key: <KEY>"],
            },
            "capabilities": {
                "tools": True,
                "resources": True,
                "prompts": False,
            },
        })

    app.add_route("/health", health_check, methods=["GET"])
    app.add_route("/health/live", liveness_handler, methods=["GET"])
    app.add_route("/health/ready", create_readiness_handler(app_instance), methods=["GET"])
    app.add_route("/.well-known/mcp.json", well_known_mcp, methods=["GET"])
    app.add_route(
        "/artifacts/{namespace}/{digest}/download",
        create_artifact_download_handler(app_instance, auth_enabled=auth_mgr.enabled),
        methods=["GET"],
    )
    app.add_route("/", root_handler, methods=["GET"])

    # Mount Control Plane credential management, OAuth 2.1 DCR, and Admin/Member Portal routes
    control_api = CredentialControlAPI(app_instance.credentials, auth_enabled=auth_mgr.enabled)
    for route in control_api.routes():
        app.routes.append(route)

    oauth_api = OAuthControlAPI(app_instance)
    for route in oauth_api.routes():
        app.routes.append(route)

    portal_api = PortalControlAPI(app_instance)
    for route in portal_api.routes():
        app.routes.append(route)

    viz_api = VizControlAPI(app_instance, auth_enabled=auth_mgr.enabled)
    for route in viz_api.routes():
        app.routes.append(route)

    async def spa_handler(_request):
        if index_file.exists():
            return HTMLResponse(index_file.read_text(encoding="utf-8"))
        return JSONResponse({"error": "Dashboard assets not built"}, status_code=404)

    for spa_path in ("/admin", "/admin/{path:path}", "/users", "/users/{path:path}"):
        app.add_route(spa_path, spa_handler, methods=["GET"])

    if dist_path.exists() and (dist_path / "assets").exists():
        app.mount("/assets", StaticFiles(directory=str(dist_path / "assets")), name="assets")

    return app


def main():
    p = argparse.ArgumentParser(prog="marketing-mcp")
    p.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default=os.getenv("MARKETING_MCP_TRANSPORT", "stdio"),
    )
    p.add_argument(
        "--host",
        default=os.getenv("HOST", os.getenv("MARKETING_MCP_HOST", "0.0.0.0")),
    )
    p.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("PORT", os.getenv("MARKETING_MCP_PORT", "8080"))),
    )
    p.add_argument(
        "--api-key",
        default=os.getenv("MARKETING_MCP_API_KEY", None),
        help="Optional API key to secure the MCP server",
    )
    p.add_argument(
        "--lookup-error",
        dest="flag_error_id",
        help="Look up diagnostic record by error_id and exit",
    )
    p.add_argument(
        "--read-only",
        action="store_true",
        default=os.getenv("MARKETING_MCP_READ_ONLY", "").strip().lower() in ("1", "true", "yes"),
        help="Expose and allow only read-only MCP tools",
    )
    p.add_argument(
        "--toolsets",
        default=os.getenv("MARKETING_MCP_TOOLSETS"),
        help="Comma-separated list of enabled capability domains (e.g. datasets,modeling,decisions)",
    )
    p.add_argument(
        "--exclude-toolsets",
        default=os.getenv("MARKETING_MCP_EXCLUDE_TOOLSETS"),
        help="Comma-separated list of capability domains to exclude",
    )
    p.add_argument(
        "--tools",
        default=os.getenv("MARKETING_MCP_TOOLS"),
        help="Comma-separated additive list of specific tool names to enable",
    )
    p.add_argument(
        "--exclude-tools",
        default=os.getenv("MARKETING_MCP_EXCLUDE_TOOLS"),
        help="Comma-separated list of specific tool names to exclude",
    )
    p.add_argument(
        "--modes",
        default=os.getenv("MARKETING_MCP_MODES"),
        help="Comma-separated list of operating modes (e.g. explore,modeling,decision-review)",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    subparsers = p.add_subparsers(dest="subcommand")
    lookup_parser = subparsers.add_parser("lookup-error", help="Look up diagnostic record by error_id")
    lookup_parser.add_argument("error_id", help="Error ID (e.g. err_...)")

    args = p.parse_args()

    error_id_to_lookup = getattr(args, "error_id", None) or args.flag_error_id
    if error_id_to_lookup:
        import json
        import sys

        from marketing_mcp.observability.errors import GLOBAL_ERROR_REGISTRY

        rec = GLOBAL_ERROR_REGISTRY.lookup(error_id_to_lookup)
        if not rec:
            print(f"Error '{error_id_to_lookup}' not found in in-memory diagnostic registry.", file=sys.stderr)
            raise SystemExit(1)
        print(json.dumps(rec, indent=2))
        return

    env_filter = ToolFilterConfig.from_env()
    tool_filter = ToolFilterConfig(
        toolsets=parse_csv_tokens(args.toolsets),
        tools=parse_csv_tokens(args.tools) or (),
        exclude_toolsets=parse_csv_tokens(args.exclude_toolsets) or (),
        exclude_tools=parse_csv_tokens(args.exclude_tools) or (),
        read_only=bool(args.read_only),
        modes=parse_csv_tokens(args.modes) or (),
        openai_tool_compatible=env_filter.openai_tool_compatible,
        max_answer_chars=env_filter.max_answer_chars,
    )

    if args.transport == "stdio":
        create_server(tool_filter=tool_filter).run("stdio")
        return

    # Fail closed BEFORE Uvicorn starts: validate the security posture of the
    # HTTP deployment against its profile.
    from marketing_mcp.errors import DomainError

    snapshotter = None
    try:
        settings = Settings.from_env()
        settings.security_profile.validate_http_posture(
            host=args.host,
            auth_enabled=bool(args.api_key) or settings.auth_enabled,
        )
        if settings.persistence_backend == "sqlite" and settings.metadata_snapshot is not None:
            from marketing_mcp.storage.snapshot import MetadataSnapshotter, restore_if_missing

            restore_if_missing(settings.metadata_db, settings.metadata_snapshot)
            snapshotter = MetadataSnapshotter(
                settings.metadata_db,
                settings.metadata_snapshot,
                settings.snapshot_interval_seconds,
            )
        app = create_http_app(
            host=args.host,
            api_key=args.api_key,
            settings=settings,
            tool_filter=tool_filter,
        )
    except DomainError as exc:
        import sys

        print(f"refusing to start: {exc.message}", file=sys.stderr)
        raise SystemExit(2) from exc

    import uvicorn

    if snapshotter is not None:
        snapshotter.start()
    try:
        uvicorn.run(app, host=args.host, port=args.port)
    finally:
        # Uvicorn returns after a graceful SIGTERM shutdown; persist the final state.
        if snapshotter is not None:
            snapshotter.stop()


if __name__ == "__main__":
    main()
