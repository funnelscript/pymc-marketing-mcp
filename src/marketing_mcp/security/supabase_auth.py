"""Supabase Auth (GoTrue) integration with clean fallback when unconfigured."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from marketing_mcp.errors import DomainError


@dataclass(frozen=True)
class SupabaseUser:
    """Authenticated Supabase user profile."""

    id: str
    email: str
    display_name: str
    access_token: str | None = None
    email_confirmed: bool = True


class SupabaseAuthClient:
    """Thin async client for Supabase GoTrue REST endpoints."""

    def __init__(
        self,
        *,
        url: str | None = None,
        anon_key: str | None = None,
        timeout_seconds: float = 10.0,
    ) -> None:
        self.url = (url or os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
        self.anon_key = (
            anon_key
            or os.getenv("SUPABASE_ANON_KEY")
            or os.getenv("SUPABASE_PUBLISHABLE_KEY")
            or ""
        ).strip()
        self.timeout_seconds = timeout_seconds

    @property
    def enabled(self) -> bool:
        return bool(self.url and self.anon_key)

    def _headers(self, bearer: str | None = None) -> dict[str, str]:
        headers = {
            "apikey": self.anon_key,
            "Content-Type": "application/json",
        }
        if bearer:
            headers["Authorization"] = f"Bearer {bearer}"
        return headers

    def oauth_authorize_url(self, *, provider: str, redirect_to: str) -> str:
        """Build a Supabase third-party OAuth URL (e.g., google, github)."""
        if not self.enabled:
            raise DomainError("CONFIG_INVALID", "Supabase Auth is not configured.")
        params = urlencode({"provider": provider, "redirect_to": redirect_to})
        return f"{self.url}/auth/v1/authorize?{params}"

    async def sign_up(
        self,
        *,
        email: str,
        password: str,
        display_name: str = "",
    ) -> SupabaseUser:
        """Register a new user in Supabase Auth."""
        if not self.enabled:
            raise DomainError("CONFIG_INVALID", "Supabase Auth is not configured.")
        payload: dict[str, Any] = {
            "email": email.strip().lower(),
            "password": password,
            "data": {"display_name": display_name.strip()} if display_name.strip() else {},
        }
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.post(
                f"{self.url}/auth/v1/signup",
                headers=self._headers(),
                json=payload,
            )
        data = _parse_json_response(resp)
        if resp.status_code >= 400:
            msg = _extract_supabase_error(data, "Supabase sign-up failed.")
            code = "CONFLICT" if "already registered" in msg.lower() else "INPUT_INVALID"
            raise DomainError(code, msg)

        raw_user = data.get("user")
        user_obj: dict[str, Any] = raw_user if isinstance(raw_user, dict) else data
        user_id = str(user_obj.get("id") or "")
        user_email = str(user_obj.get("email") or email).strip().lower()
        raw_meta = user_obj.get("user_metadata")
        meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
        raw_session = data.get("session")
        session: dict[str, Any] = raw_session if isinstance(raw_session, dict) else {}
        access_token = session.get("access_token") or data.get("access_token")
        confirmed = bool(user_obj.get("email_confirmed_at") or user_obj.get("confirmed_at") or access_token)
        return SupabaseUser(
            id=user_id,
            email=user_email,
            display_name=str(meta.get("display_name") or display_name or user_email.split("@", 1)[0]),
            access_token=str(access_token) if access_token else None,
            email_confirmed=confirmed,
        )

    async def sign_in(self, *, email: str, password: str) -> SupabaseUser:
        """Authenticate an existing user with email + password in Supabase Auth."""
        if not self.enabled:
            raise DomainError("CONFIG_INVALID", "Supabase Auth is not configured.")
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.post(
                f"{self.url}/auth/v1/token?grant_type=password",
                headers=self._headers(),
                json={"email": email.strip().lower(), "password": password},
            )
        data = _parse_json_response(resp)
        if resp.status_code >= 400:
            msg = _extract_supabase_error(data, "Invalid email or password.")
            raise DomainError("AUTH_REQUIRED", msg)

        raw_user = data.get("user")
        user_obj: dict[str, Any] = raw_user if isinstance(raw_user, dict) else {}
        user_id = str(user_obj.get("id") or "")
        user_email = str(user_obj.get("email") or email).strip().lower()
        raw_meta = user_obj.get("user_metadata")
        meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
        return SupabaseUser(
            id=user_id,
            email=user_email,
            display_name=str(meta.get("display_name") or user_email.split("@", 1)[0]),
            access_token=str(data.get("access_token") or ""),
            email_confirmed=True,
        )

    async def get_user(self, access_token: str) -> SupabaseUser:
        """Verify a Supabase access token and fetch the user profile."""
        if not self.enabled:
            raise DomainError("CONFIG_INVALID", "Supabase Auth is not configured.")
        if not access_token:
            raise DomainError("AUTH_REQUIRED", "Supabase access token is required.")
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            resp = await client.get(
                f"{self.url}/auth/v1/user",
                headers=self._headers(bearer=access_token),
            )
        data = _parse_json_response(resp)
        if resp.status_code >= 400 or not data.get("email"):
            msg = _extract_supabase_error(data, "Invalid or expired Supabase session.")
            raise DomainError("AUTH_REQUIRED", msg)
        raw_meta = data.get("user_metadata")
        meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
        user_email = str(data["email"]).strip().lower()
        return SupabaseUser(
            id=str(data.get("id") or ""),
            email=user_email,
            display_name=str(meta.get("display_name") or meta.get("full_name") or user_email.split("@", 1)[0]),
            access_token=access_token,
            email_confirmed=True,
        )


def _parse_json_response(resp: httpx.Response) -> dict[str, Any]:
    try:
        payload = resp.json()
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def _extract_supabase_error(data: dict[str, Any], default: str) -> str:
    for key in ("msg", "error_description", "message", "error"):
        val = data.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return default
