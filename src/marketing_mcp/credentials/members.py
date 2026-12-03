"""Member accounts, activation codes, credit metering, and usage analytics backed by SQLite."""

from __future__ import annotations

import hashlib
import os
import secrets
from datetime import UTC, datetime
from typing import Any

from marketing_mcp.errors import DomainError
from marketing_mcp.storage.metadata import SQLiteMetadataStore

DEFAULT_FREE_CREDITS = 1000


def get_free_starter_credits() -> int:
    """Return configured starter credit grant for self-signup accounts."""
    raw = os.getenv("MARKETING_MCP_FREE_CREDITS", str(DEFAULT_FREE_CREDITS)).strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return DEFAULT_FREE_CREDITS


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def hash_password(password: str) -> str:
    """Hash a password with scrypt and a 16-byte random salt."""
    if not password or len(password) < 6:
        raise DomainError("INPUT_INVALID", "Password must be at least 6 characters long.")
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a password against a stored scrypt hash in constant time."""
    if not password or not stored_hash or not stored_hash.startswith("scrypt$"):
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3:
        return False
    try:
        salt = bytes.fromhex(parts[1])
        expected = bytes.fromhex(parts[2])
    except ValueError:
        return False
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return secrets.compare_digest(derived, expected)


class MemberService:
    """Manages members, activation codes, credits, and tool usage analytics."""

    def __init__(self, metadata: SQLiteMetadataStore):
        self.metadata = metadata

    @property
    def _conn(self):
        return self.metadata.conn

    @property
    def _lock(self):
        return self.metadata._lock

    # ------------------------------------------------------------------
    # Global rate & settings
    # ------------------------------------------------------------------
    def get_global_rate(self) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT global_call_cost FROM admin_settings WHERE id = 1 LIMIT 1"
            ).fetchone()
            return int(row["global_call_cost"]) if row else 1

    def set_global_rate(self, rate: int) -> int:
        if rate < 0:
            raise DomainError("INPUT_INVALID", "Global call cost cannot be negative.")
        now = _now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO admin_settings (id, global_call_cost, updated_at)
                VALUES (1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    global_call_cost = excluded.global_call_cost,
                    updated_at = excluded.updated_at
                """,
                (int(rate), now),
            )
            self._conn.commit()
        return int(rate)

    # ------------------------------------------------------------------
    # Activation codes (Admin)
    # ------------------------------------------------------------------
    def create_activation_code(
        self,
        *,
        label: str | None = None,
        max_calls: int = 50,
        call_cost: int | None = None,
    ) -> dict[str, Any]:
        if max_calls < 1:
            raise DomainError("INPUT_INVALID", "max_calls must be at least 1.")
        cost = self.get_global_rate() if call_cost is None else int(call_cost)
        if cost < 0:
            raise DomainError("INPUT_INVALID", "call_cost cannot be negative.")
        code_id = f"code_{secrets.token_hex(8)}"
        raw = secrets.token_hex(6).upper()
        code = f"PYMC-{raw[0:4]}-{raw[4:8]}-{raw[8:12]}"
        now = _now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO activation_codes
                (id, code, label, max_calls, used_calls, call_cost, suspended, is_used, account_id, created_at)
                VALUES (?, ?, ?, ?, 0, ?, 0, 0, NULL, ?)
                """,
                (code_id, code, (label or "").strip() or None, int(max_calls), cost, now),
            )
            self._conn.commit()
        return {
            "id": code_id,
            "code": code,
            "label": (label or "").strip() or None,
            "max_calls": int(max_calls),
            "used_calls": 0,
            "remaining": int(max_calls),
            "call_cost": cost,
            "suspended": False,
            "is_used": False,
            "account_id": None,
            "email": None,
            "created_at": now,
            "activated_at": None,
        }

    def list_users_and_codes(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT
                    ac.id, ac.code, ac.is_used, ac.account_id, m.email, m.display_name,
                    m.tenant_id, ac.used_calls, ac.max_calls, ac.activated_at, ac.label,
                    ac.call_cost, ac.suspended, ac.created_at
                FROM activation_codes ac
                LEFT JOIN members m ON ac.account_id = m.id
                ORDER BY ac.created_at DESC
                """
            ).fetchall()
        result: list[dict[str, Any]] = []
        for r in rows:
            max_calls = int(r["max_calls"])
            used_calls = int(r["used_calls"])
            result.append(
                {
                    "id": r["id"],
                    "code": r["code"],
                    "is_used": bool(r["is_used"]),
                    "account_id": r["account_id"],
                    "email": r["email"],
                    "display_name": r["display_name"],
                    "tenant_id": r["tenant_id"],
                    "used_calls": used_calls,
                    "max_calls": max_calls,
                    "remaining": max(0, max_calls - used_calls),
                    "activated_at": r["activated_at"],
                    "label": r["label"],
                    "call_cost": int(r["call_cost"]),
                    "suspended": bool(r["suspended"]),
                    "created_at": r["created_at"],
                }
            )
        return result

    def update_activation_code(self, code_id: str, *, max_calls: int, used_calls: int) -> None:
        if max_calls < 0 or used_calls < 0:
            raise DomainError("INPUT_INVALID", "Credit counts cannot be negative.")
        with self._lock:
            cur = self._conn.execute(
                "UPDATE activation_codes SET max_calls = ?, used_calls = ? WHERE id = ?",
                (int(max_calls), int(used_calls), code_id),
            )
            if cur.rowcount == 0:
                raise DomainError("NOT_FOUND", f"Activation code '{code_id}' not found.")
            self._conn.commit()

    def set_code_rate(self, code_id: str, call_cost: int) -> None:
        if call_cost < 0:
            raise DomainError("INPUT_INVALID", "call_cost cannot be negative.")
        with self._lock:
            cur = self._conn.execute(
                "UPDATE activation_codes SET call_cost = ? WHERE id = ?",
                (int(call_cost), code_id),
            )
            if cur.rowcount == 0:
                raise DomainError("NOT_FOUND", f"Activation code '{code_id}' not found.")
            self._conn.commit()

    def set_code_suspended(self, code_id: str, suspended: bool) -> None:
        with self._lock:
            cur = self._conn.execute(
                "UPDATE activation_codes SET suspended = ? WHERE id = ?",
                (1 if suspended else 0, code_id),
            )
            if cur.rowcount == 0:
                raise DomainError("NOT_FOUND", f"Activation code '{code_id}' not found.")
            self._conn.commit()

    def delete_activation_code(self, code_id: str) -> None:
        with self._lock:
            row = self._conn.execute(
                "SELECT account_id FROM activation_codes WHERE id = ?",
                (code_id,),
            ).fetchone()
            if not row:
                raise DomainError("NOT_FOUND", f"Activation code '{code_id}' not found.")
            account_id = row["account_id"]
            self._conn.execute("DELETE FROM activation_codes WHERE id = ?", (code_id,))
            if account_id:
                self._conn.execute("DELETE FROM members WHERE id = ?", (account_id,))
            self._conn.commit()

    # ------------------------------------------------------------------
    # Member registration, authentication & credit overview
    # ------------------------------------------------------------------
    def register_member(
        self,
        *,
        email: str,
        password: str,
        activation_code: str,
        display_name: str = "",
    ) -> dict[str, Any]:
        normalized_email = email.strip().lower()
        if not normalized_email or "@" not in normalized_email:
            raise DomainError("INPUT_INVALID", "A valid email address is required.")
        normalized_code = activation_code.strip().upper()
        if not normalized_code:
            raise DomainError("INPUT_INVALID", "Activation code is required.")
        pw_hash = hash_password(password)
        now = _now_iso()

        with self._lock:
            existing = self._conn.execute(
                "SELECT id FROM members WHERE email = ?",
                (normalized_email,),
            ).fetchone()
            if existing:
                raise DomainError("CONFLICT", "An account with this email already exists.")

            code_row = self._conn.execute(
                "SELECT id, is_used, suspended, max_calls, call_cost FROM activation_codes WHERE code = ?",
                (normalized_code,),
            ).fetchone()
            if not code_row:
                raise DomainError("INPUT_INVALID", "Invalid activation code.")
            if code_row["suspended"]:
                raise DomainError("AUTH_FORBIDDEN", "This activation code has been suspended.")
            if code_row["is_used"]:
                raise DomainError("CONFLICT", "This activation code has already been used.")

            member_id = f"usr_{secrets.token_hex(8)}"
            tenant_id = f"tenant_{secrets.token_hex(6)}"
            name = display_name.strip() or normalized_email.split("@", 1)[0]
            self._conn.execute(
                """
                INSERT INTO members (id, email, password_hash, display_name, role, tenant_id, suspended, created_at, last_login_at)
                VALUES (?, ?, ?, ?, 'member', ?, 0, ?, ?)
                """,
                (member_id, normalized_email, pw_hash, name, tenant_id, now, now),
            )
            self._conn.execute(
                """
                UPDATE activation_codes
                SET is_used = 1, account_id = ?, activated_at = ?
                WHERE id = ?
                """,
                (member_id, now, code_row["id"]),
            )
            self._conn.commit()

        return {
            "id": member_id,
            "email": normalized_email,
            "display_name": name,
            "role": "member",
            "tenant_id": tenant_id,
            "max_calls": int(code_row["max_calls"]),
            "used_calls": 0,
            "remaining": int(code_row["max_calls"]),
            "call_cost": int(code_row["call_cost"]),
        }

    def member_exists(self, email: str) -> bool:
        """Check whether an account exists for the given email."""
        normalized_email = email.strip().lower()
        if not normalized_email:
            return False
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM members WHERE email = ? LIMIT 1",
                (normalized_email,),
            ).fetchone()
            return row is not None

    def _create_member_with_free_credits(
        self,
        *,
        normalized_email: str,
        pw_hash: str,
        display_name: str,
        free_credits: int,
    ) -> str:
        now = _now_iso()
        member_id = f"usr_{secrets.token_hex(8)}"
        tenant_id = f"tenant_{secrets.token_hex(6)}"
        name = display_name.strip() or normalized_email.split("@", 1)[0]
        code_id = f"code_{secrets.token_hex(8)}"
        raw = secrets.token_hex(4).upper()
        free_code = f"PYMC-FREE-{raw[0:4]}-{raw[4:8]}"
        cost = self.get_global_rate()

        self._conn.execute(
            """
            INSERT INTO members (id, email, password_hash, display_name, role, tenant_id, suspended, created_at, last_login_at)
            VALUES (?, ?, ?, ?, 'member', ?, 0, ?, ?)
            """,
            (member_id, normalized_email, pw_hash, name, tenant_id, now, now),
        )
        self._conn.execute(
            """
            INSERT INTO activation_codes
            (id, code, label, max_calls, used_calls, call_cost, suspended, is_used, account_id, created_at, activated_at)
            VALUES (?, ?, ?, ?, 0, ?, 0, 1, ?, ?, ?)
            """,
            (
                code_id,
                free_code,
                f"Free Starter ({free_credits} credits)",
                int(free_credits),
                cost,
                member_id,
                now,
                now,
            ),
        )
        return member_id

    def register_free_member(
        self,
        *,
        email: str,
        password: str,
        display_name: str = "",
        free_credits: int | None = None,
    ) -> dict[str, Any]:
        """Register a self-serve member account with default free starter credits."""
        normalized_email = email.strip().lower()
        if not normalized_email or "@" not in normalized_email:
            raise DomainError("INPUT_INVALID", "A valid email address is required.")
        pw_hash = hash_password(password)
        credits_grant = get_free_starter_credits() if free_credits is None else int(free_credits)

        with self._lock:
            existing = self._conn.execute(
                "SELECT id FROM members WHERE email = ?",
                (normalized_email,),
            ).fetchone()
            if existing:
                raise DomainError("CONFLICT", "An account with this email already exists.")
            member_id = self._create_member_with_free_credits(
                normalized_email=normalized_email,
                pw_hash=pw_hash,
                display_name=display_name,
                free_credits=credits_grant,
            )
            self._conn.commit()
        return self.get_member_overview(member_id)

    def provision_external_member(
        self,
        *,
        email: str,
        display_name: str = "",
        free_credits: int | None = None,
    ) -> dict[str, Any]:
        """Idempotently provision or fetch a member authenticated via Supabase Auth."""
        normalized_email = email.strip().lower()
        if not normalized_email or "@" not in normalized_email:
            raise DomainError("INPUT_INVALID", "A valid email address is required.")
        credits_grant = get_free_starter_credits() if free_credits is None else int(free_credits)

        with self._lock:
            row = self._conn.execute(
                "SELECT id, suspended FROM members WHERE email = ?",
                (normalized_email,),
            ).fetchone()
            if row:
                if row["suspended"]:
                    raise DomainError("AUTH_FORBIDDEN", "Account is suspended.")
                self._conn.execute(
                    "UPDATE members SET last_login_at = ? WHERE id = ?",
                    (_now_iso(), row["id"]),
                )
                self._conn.commit()
                member_id = row["id"]
            else:
                # External-auth accounts authenticate via Supabase; store an unguessable random hash locally.
                pw_hash = hash_password(secrets.token_urlsafe(32))
                member_id = self._create_member_with_free_credits(
                    normalized_email=normalized_email,
                    pw_hash=pw_hash,
                    display_name=display_name,
                    free_credits=credits_grant,
                )
                self._conn.commit()
        return self.get_member_overview(member_id)

    def authenticate_member(self, *, email: str, password: str) -> dict[str, Any]:
        normalized_email = email.strip().lower()
        if not normalized_email or not password:
            raise DomainError("AUTH_REQUIRED", "Email and password are required.")
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM members WHERE email = ?",
                (normalized_email,),
            ).fetchone()
            if not row or not verify_password(password, row["password_hash"]):
                raise DomainError("AUTH_REQUIRED", "Invalid email or password.")
            if row["suspended"]:
                raise DomainError("AUTH_FORBIDDEN", "Account is suspended.")
            now = _now_iso()
            self._conn.execute("UPDATE members SET last_login_at = ? WHERE id = ?", (now, row["id"]))
            self._conn.commit()
            member_id = row["id"]
        return self.get_member_overview(member_id)

    def get_member_overview(self, member_id: str) -> dict[str, Any]:
        with self._lock:
            member = self._conn.execute("SELECT * FROM members WHERE id = ?", (member_id,)).fetchone()
            if not member:
                raise DomainError("NOT_FOUND", "Member account not found.")
            code_row = self._conn.execute(
                "SELECT * FROM activation_codes WHERE account_id = ? ORDER BY created_at DESC LIMIT 1",
                (member_id,),
            ).fetchone()
            logs = self._conn.execute(
                """
                SELECT id, tool_name, status, duration_ms, credits_charged, created_at
                FROM tool_usage_logs
                WHERE member_id = ? OR tenant_id = ?
                ORDER BY created_at DESC
                LIMIT 50
                """,
                (member_id, member["tenant_id"]),
            ).fetchall()

        max_calls = int(code_row["max_calls"]) if code_row else 0
        used_calls = int(code_row["used_calls"]) if code_row else 0
        call_cost = int(code_row["call_cost"]) if code_row else self.get_global_rate()
        suspended = bool(member["suspended"]) or (bool(code_row["suspended"]) if code_row else False)
        return {
            "id": member["id"],
            "email": member["email"],
            "display_name": member["display_name"],
            "role": member["role"],
            "tenant_id": member["tenant_id"],
            "suspended": suspended,
            "created_at": member["created_at"],
            "last_login_at": member["last_login_at"],
            "credits": {
                "code": code_row["code"] if code_row else None,
                "max_calls": max_calls,
                "used_calls": used_calls,
                "remaining": max(0, max_calls - used_calls),
                "call_cost": call_cost,
            },
            "recent_activity": [dict(r) for r in logs],
        }

    def has_active_credits(self, member_id: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT ac.max_calls, ac.used_calls, ac.suspended, m.suspended AS member_suspended
                FROM activation_codes ac
                JOIN members m ON m.id = ac.account_id
                WHERE ac.account_id = ?
                ORDER BY ac.created_at DESC LIMIT 1
                """,
                (member_id,),
            ).fetchone()
            if not row:
                return False
            if row["suspended"] or row["member_suspended"]:
                return False
            return int(row["used_calls"]) < int(row["max_calls"])

    # ------------------------------------------------------------------
    # Usage logging & Admin analytics
    # ------------------------------------------------------------------
    def record_tool_usage(
        self,
        *,
        member_id: str | None,
        tenant_id: str,
        tool_name: str,
        status: str = "success",
        duration_ms: float = 0.0,
        credits_charged: int = 0,
    ) -> None:
        log_id = f"log_{secrets.token_hex(8)}"
        now = _now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO tool_usage_logs (id, member_id, tenant_id, tool_name, status, duration_ms, credits_charged, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (log_id, member_id, tenant_id, tool_name, status, float(duration_ms), int(credits_charged), now),
            )
            if member_id and credits_charged > 0:
                self._conn.execute(
                    "UPDATE activation_codes SET used_calls = used_calls + ? WHERE account_id = ?",
                    (int(credits_charged), member_id),
                )
            self._conn.commit()

    def get_admin_overview(self) -> dict[str, Any]:
        with self._lock:
            members_count = self._conn.execute("SELECT COUNT(*) AS c FROM members").fetchone()["c"]
            codes_total = self._conn.execute("SELECT COUNT(*) AS c FROM activation_codes").fetchone()["c"]
            codes_active = self._conn.execute(
                "SELECT COUNT(*) AS c FROM activation_codes WHERE is_used = 1 AND suspended = 0"
            ).fetchone()["c"]
            usage_agg = self._conn.execute(
                "SELECT COALESCE(SUM(used_calls), 0) AS used, COALESCE(SUM(max_calls), 0) AS total FROM activation_codes"
            ).fetchone()
            logs_count = self._conn.execute("SELECT COUNT(*) AS c FROM tool_usage_logs").fetchone()["c"]
            recent_logs = self._conn.execute(
                "SELECT id, member_id, tenant_id, tool_name, status, duration_ms, created_at FROM tool_usage_logs ORDER BY created_at DESC LIMIT 20"
            ).fetchall()
        return {
            "total_members": int(members_count),
            "total_codes": int(codes_total),
            "active_codes": int(codes_active),
            "total_calls_used": int(usage_agg["used"]),
            "total_calls_allocated": int(usage_agg["total"]),
            "total_tool_events": int(logs_count),
            "global_call_cost": self.get_global_rate(),
            "recent_activity": [dict(r) for r in recent_logs],
        }

    def get_skills_analytics(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT
                    tool_name,
                    COUNT(*) AS total_calls,
                    SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) AS success_calls,
                    SUM(CASE WHEN status != 'success' THEN 1 ELSE 0 END) AS error_calls,
                    ROUND(AVG(duration_ms), 2) AS avg_duration_ms
                FROM tool_usage_logs
                GROUP BY tool_name
                ORDER BY total_calls DESC
                LIMIT 50
                """
            ).fetchall()
        return [
            {
                "tool_name": r["tool_name"],
                "total_calls": int(r["total_calls"]),
                "success_calls": int(r["success_calls"] or 0),
                "error_calls": int(r["error_calls"] or 0),
                "avg_duration_ms": float(r["avg_duration_ms"] or 0.0),
            }
            for r in rows
        ]
