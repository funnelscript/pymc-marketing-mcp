"""Tool inventory filtering, read-only enforcement, and dynamic server instructions.

Uses ``marketing_mcp.capabilities`` and ``marketing_mcp.mcp.annotations`` as
the single sources of truth for tool domains and read-only semantics.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from marketing_mcp.capabilities import CAPABILITY_DOMAINS, get_capability_inventory
from marketing_mcp.mcp.annotations import get_tool_annotations
from marketing_mcp.mcp.modes import OperatingMode, resolve_operating_modes
from marketing_mcp.mcp.policy_snapshot import PolicyDecision, PolicyRules, ToolPolicySnapshot
from marketing_mcp.mcp.serialization import DEFAULT_MAX_ANSWER_CHARS

DEFAULT_TOOLSETS: tuple[str, ...] = CAPABILITY_DOMAINS

_DOMAIN_INSTRUCTIONS: dict[str, str] = {
    "datasets": "Datasets: register_dataset -> inspect_dataset -> validate_dataset before modeling.",
    "modeling": "Modeling: prefer submit_fit_mmm_job for async MCMC fits; inspect with get_model_status.",
    "diagnostics": "Diagnostics: run diagnose_mmm and verify approval before any budget decision.",
    "decisions": "Decisions: keep user budget constraints exact and surface all caution/interval caveats.",
    "clv": "CLV: fit purchase and value models before predicting customer lifetime value or churn.",
    "jobs": "Jobs: pass idempotency_key on submit_*_job and poll at most 3 consecutive times with poll_job_progress.",
    "skills": "Skills: call discover_tools or get_skill_guidance(task=...) to route workflows.",
}


def parse_csv_tokens(raw: str | None) -> tuple[str, ...] | None:
    """Parse a comma-separated env/CLI string into deduplicated, trimmed tokens."""
    if raw is None:
        return None
    stripped = raw.strip()
    if not stripped:
        return None
    seen: dict[str, None] = {}
    for part in stripped.split(","):
        token = part.strip()
        if token:
            seen[token] = None
    return tuple(seen.keys()) if seen else ()


def _parse_bool_env(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in ("1", "true", "yes")


def _parse_int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class ToolFilterConfig:
    """Policy controlling which MCP tools are exposed and callable."""

    toolsets: tuple[str, ...] | None = None
    tools: tuple[str, ...] = ()
    exclude_toolsets: tuple[str, ...] = ()
    exclude_tools: tuple[str, ...] = ()
    read_only: bool = False
    modes: tuple[str, ...] = ()
    allowed_tools: tuple[str, ...] = ()
    blocked_tools: tuple[str, ...] = ()
    openai_tool_compatible: bool = False
    max_answer_chars: int = DEFAULT_MAX_ANSWER_CHARS

    def __post_init__(self) -> None:
        if self.toolsets is not None and self.exclude_toolsets:
            raise ValueError("Cannot specify both toolsets and exclude_toolsets")
        overlap = sorted(set(self.tools) & set(self.exclude_tools))
        if overlap:
            raise ValueError(
                f"Tools cannot be in both tools and exclude_tools: {', '.join(overlap)}"
            )

    @classmethod
    def from_env(cls) -> ToolFilterConfig:
        """Build filter configuration from ``MARKETING_MCP_*`` environment variables."""
        read_only = _parse_bool_env("MARKETING_MCP_READ_ONLY")
        openai_compat = _parse_bool_env("MARKETING_MCP_OPENAI_TOOL_COMPAT")
        max_chars = _parse_int_env("MARKETING_MCP_MAX_ANSWER_CHARS", DEFAULT_MAX_ANSWER_CHARS)
        toolsets = parse_csv_tokens(os.getenv("MARKETING_MCP_TOOLSETS"))
        tools = parse_csv_tokens(os.getenv("MARKETING_MCP_TOOLS")) or ()
        exclude_toolsets = parse_csv_tokens(os.getenv("MARKETING_MCP_EXCLUDE_TOOLSETS")) or ()
        exclude_tools = parse_csv_tokens(os.getenv("MARKETING_MCP_EXCLUDE_TOOLS")) or ()
        modes = parse_csv_tokens(os.getenv("MARKETING_MCP_MODES")) or ()
        allowed_tools = parse_csv_tokens(os.getenv("MARKETING_MCP_ALLOWED_TOOLS")) or ()
        blocked_tools = parse_csv_tokens(os.getenv("MARKETING_MCP_BLOCKED_TOOLS")) or ()
        return cls(
            toolsets=toolsets,
            tools=tools,
            exclude_toolsets=exclude_toolsets,
            exclude_tools=exclude_tools,
            read_only=read_only,
            modes=modes,
            allowed_tools=allowed_tools,
            blocked_tools=blocked_tools,
            openai_tool_compatible=openai_compat,
            max_answer_chars=max_chars,
        )


def _tool_domain_map() -> dict[str, str]:
    return {
        cap.name: cap.domain
        for cap in get_capability_inventory()
        if cap.kind == "tool"
    }


class ToolInventory:
    """Evaluates tool visibility, callability, and dynamic server instructions."""

    def __init__(self, config: ToolFilterConfig | None = None) -> None:
        self.config = config or ToolFilterConfig()
        self._tool_domains = _tool_domain_map()
        self._known_domains = frozenset(CAPABILITY_DOMAINS)
        self._active_modes, self._unrecognized_modes = resolve_operating_modes(self.config.modes)
        self._effective_read_only = self.config.read_only or any(
            mode.read_only for mode in self._active_modes
        )
        self._enabled_domains, self._unrecognized = self._resolve_domains()
        self._additional_tools = frozenset(self.config.tools)
        self._excluded_tools = frozenset(self.config.exclude_tools)
        self._unrecognized_excluded = tuple(
            t for t in self.config.exclude_toolsets if t not in self._known_domains
        )
        self._policy_snapshot = ToolPolicySnapshot(
            deployment=PolicyRules(
                allowed_tools=self.config.allowed_tools,
                blocked_tools=self.config.blocked_tools,
            )
        )

    def _mode_domains(self) -> frozenset[str] | None:
        if not self._active_modes:
            return None
        combined: set[str] = set()
        for mode in self._active_modes:
            if mode.domains is None:
                return None
            combined.update(mode.domains)
        return frozenset(combined)

    def _resolve_domains(self) -> tuple[frozenset[str] | None, tuple[str, ...]]:
        mode_domains = self._mode_domains()
        if self.config.exclude_toolsets:
            base = set(mode_domains) if mode_domains is not None else set(self._known_domains)
            excluded = {t for t in self.config.exclude_toolsets if t in self._known_domains}
            return frozenset(base - excluded), ()
        if self.config.toolsets is None:
            return mode_domains, ()
        resolved: set[str] = set()
        unrecognized: list[str] = []
        for token in self.config.toolsets:
            if token == "all":
                return mode_domains, ()
            if token == "default":
                resolved.update(DEFAULT_TOOLSETS)
            elif token in self._known_domains:
                resolved.add(token)
            else:
                unrecognized.append(token)
        explicit = frozenset(resolved)
        if mode_domains is not None:
            return explicit & mode_domains, tuple(unrecognized)
        return explicit, tuple(unrecognized)

    @property
    def effective_read_only(self) -> bool:
        """Return True when server read-only policy or any active mode forbids mutations."""
        return self._effective_read_only

    def active_modes(self) -> tuple[OperatingMode, ...]:
        """Return resolved active operating modes."""
        return tuple(self._active_modes)

    def unrecognized_modes(self) -> tuple[str, ...]:
        """Return requested mode names not matching any registered mode."""
        return self._unrecognized_modes

    def unrecognized_toolsets(self) -> tuple[str, ...]:
        """Return requested toolset names not matching any registered domain."""
        return self._unrecognized

    def unrecognized_exclude_toolsets(self) -> tuple[str, ...]:
        """Return excluded toolset names not matching any registered domain."""
        return self._unrecognized_excluded

    def enabled_domains(self) -> tuple[str, ...]:
        """Return the ordered tuple of enabled domain names."""
        if self._enabled_domains is None:
            return CAPABILITY_DOMAINS
        return tuple(d for d in CAPABILITY_DOMAINS if d in self._enabled_domains)

    def evaluate_policy(self, tool_name: str) -> PolicyDecision:
        """Return structured layered policy decision for ``tool_name``."""
        return self._policy_snapshot.evaluate(tool_name)

    def is_tool_enabled(self, tool_name: str) -> bool:
        """Return True when ``tool_name`` passes read-only, policy, and domain/tool allowlists."""
        if tool_name in self._excluded_tools:
            return False
        if not self._policy_snapshot.evaluate(tool_name).allowed:
            return False

        if self._effective_read_only:
            ann = get_tool_annotations(tool_name)
            if ann is None or ann.read_only_hint is not True:
                return False

        if tool_name in self._additional_tools:
            return True

        if self._enabled_domains is None:
            return True

        domain = self._tool_domains.get(tool_name)
        return domain in self._enabled_domains

    def build_instructions(self, base_instructions: str) -> str:
        """Compose server instructions reflecting active modes, toolsets, and read-only policy."""
        parts = [base_instructions.strip()]
        if self._effective_read_only:
            parts.append(
                "[READ-ONLY MODE] Mutating and destructive tools are disabled by server policy."
            )
        if self._active_modes:
            mode_lines = [m.instruction for m in self._active_modes if m.instruction]
            parts.append(
                "Active modes: "
                + ", ".join(m.name for m in self._active_modes)
                + ".\n"
                + "\n".join(f"- {line}" for line in mode_lines)
            )
        enabled = self.enabled_domains()
        if self._enabled_domains is not None:
            parts.append(f"Enabled toolsets: {', '.join(enabled) or '(none)'}.")
        domain_notes = [_DOMAIN_INSTRUCTIONS[d] for d in enabled if d in _DOMAIN_INSTRUCTIONS]
        if domain_notes:
            parts.append("Toolset guidance:\n" + "\n".join(f"- {n}" for n in domain_notes))
        return "\n\n".join(parts)


__all__ = [
    "DEFAULT_TOOLSETS",
    "ToolFilterConfig",
    "ToolInventory",
    "parse_csv_tokens",
]
