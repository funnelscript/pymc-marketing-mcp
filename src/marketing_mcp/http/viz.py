"""Stateless HTTP endpoints for the visualization spec & compact handle language."""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from marketing_mcp.app import Application
from marketing_mcp.errors import DomainError
from marketing_mcp.mcp.context import get_current_execution_context
from marketing_mcp.viz.spec import DashboardSpec, decode_spec


def _resolve_principal(auth_enabled: bool):
    context = get_current_execution_context()
    principal = context.principal if context is not None else None
    if auth_enabled and principal is None:
        return None, JSONResponse(
            {"error": "AUTH_REQUIRED", "message": "Authentication required for visualization endpoints"},
            status_code=401,
        )
    return principal, None


class VizControlAPI:
    """Stateless HTTP routes for handle lookup and spec evaluation."""

    def __init__(self, app: Application, *, auth_enabled: bool = True):
        self.app = app
        self.auth_enabled = auth_enabled

    async def get_handle(self, request: Request) -> JSONResponse:
        principal, err = _resolve_principal(self.auth_enabled)
        if err is not None:
            return err
        handle_num = request.path_params.get("handle_id", "")
        handle = f"viz:{handle_num}"
        owner = principal.subject if principal else "local"
        tenant_id = principal.tenant_id if principal and principal.auth_type != "stdio" else None
        try:
            entry, spec = self.app.viz_handles.decode(handle, owner=owner, tenant_id=tenant_id)
            rendered = self.app.viz.evaluate_dashboard(spec, principal=principal)
        except DomainError as exc:
            status = 404 if exc.code in ("ARTIFACT_NOT_FOUND", "DATASET_NOT_FOUND", "MODEL_NOT_FOUND") else 400
            return JSONResponse(exc.to_dict(), status_code=status)
        return JSONResponse(
            {
                "handle": entry.handle,
                "revision": entry.revision,
                "encoded_spec": entry.encoded_spec,
                "spec": spec.model_dump(mode="json"),
                "rendered": rendered,
            }
        )

    async def query_spec(self, request: Request) -> JSONResponse:
        principal, err = _resolve_principal(self.auth_enabled)
        if err is not None:
            return err
        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"error": "INPUT_INVALID", "message": "Invalid JSON body"}, status_code=400)

        try:
            if "encoded_spec" in body and isinstance(body["encoded_spec"], str):
                spec = decode_spec(body["encoded_spec"])
            elif "spec" in body and isinstance(body["spec"], dict):
                spec = DashboardSpec.model_validate(body["spec"])
            else:
                return JSONResponse(
                    {"error": "INPUT_INVALID", "message": "Provide 'spec' object or 'encoded_spec' string"},
                    status_code=400,
                )
            rendered = self.app.viz.evaluate_dashboard(spec, principal=principal)
        except DomainError as exc:
            status = 403 if exc.code == "AUTH_FORBIDDEN" else 400
            return JSONResponse(exc.to_dict(), status_code=status)
        except Exception as exc:
            return JSONResponse({"error": "INPUT_INVALID", "message": str(exc)}, status_code=400)

        return JSONResponse(rendered)

    def routes(self) -> list[Route]:
        return [
            Route("/viz/h/{handle_id}", self.get_handle, methods=["GET"]),
            Route("/viz/query", self.query_spec, methods=["POST"]),
        ]
