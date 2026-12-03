"""Layered allow/block tool policy evaluation with structured audit checks.

Inspired by OpenConnector's ``ActionPolicySnapshot``: evaluates immutable
``deployment``, ``runtime``, and ``token`` policy layers with glob patterns
(``*``, ``submit_*``, etc.) where any ``block_match`` overrides ``allow_match``.
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from typing import Literal

PolicySource = Literal["deployment", "runtime", "token"]
PolicyOutcome = Literal["allow_match", "block_match", "allow_miss"]


@dataclass(frozen=True)
class PolicyRules:
    """Allow/block glob patterns for a single policy layer."""

    allowed_tools: tuple[str, ...] = ()
    blocked_tools: tuple[str, ...] = ()


@dataclass(frozen=True)
class PolicyCheck:
    """Single layer evaluation record for auditability."""

    source: PolicySource
    outcome: PolicyOutcome
    rule: str | None = None


@dataclass(frozen=True)
class PolicyDecision:
    """Outcome of evaluating a tool name against all active policy layers."""

    allowed: bool
    code: Literal["tool_allowed", "tool_blocked", "tool_not_allowed"]
    reason: str | None
    checks: tuple[PolicyCheck, ...]


def _match_any(tool_name: str, patterns: tuple[str, ...]) -> str | None:
    for pattern in patterns:
        if pattern == "*" or fnmatch.fnmatchcase(tool_name, pattern):
            return pattern
    return None


class ToolPolicySnapshot:
    """Immutable layered policy snapshot evaluated per tool invocation."""

    def __init__(
        self,
        *,
        deployment: PolicyRules | None = None,
        runtime: PolicyRules | None = None,
        token: PolicyRules | None = None,
    ) -> None:
        self._layers: list[tuple[PolicySource, PolicyRules]] = [
            ("deployment", deployment or PolicyRules()),
            ("runtime", runtime or PolicyRules()),
        ]
        if token is not None:
            self._layers.append(("token", token))

    def evaluate(self, tool_name: str) -> PolicyDecision:
        """Evaluate ``tool_name`` across deployment, runtime, and token layers."""
        checks: list[PolicyCheck] = []
        for source, rules in self._layers:
            blocked_rule = _match_any(tool_name, rules.blocked_tools)
            if blocked_rule is not None:
                checks.append(PolicyCheck(source=source, outcome="block_match", rule=blocked_rule))
                return PolicyDecision(
                    allowed=False,
                    code="tool_blocked",
                    reason=f"{tool_name} blocked by {source} policy rule '{blocked_rule}'",
                    checks=tuple(checks),
                )

            if rules.allowed_tools:
                allowed_rule = _match_any(tool_name, rules.allowed_tools)
                if allowed_rule is None:
                    checks.append(PolicyCheck(source=source, outcome="allow_miss"))
                    return PolicyDecision(
                        allowed=False,
                        code="tool_not_allowed",
                        reason=f"{tool_name} not permitted by {source} allow-list",
                        checks=tuple(checks),
                    )
                checks.append(PolicyCheck(source=source, outcome="allow_match", rule=allowed_rule))

        return PolicyDecision(
            allowed=True,
            code="tool_allowed",
            reason=None,
            checks=tuple(checks),
        )


__all__ = [
    "PolicyCheck",
    "PolicyDecision",
    "PolicyRules",
    "PolicySource",
    "ToolPolicySnapshot",
]
