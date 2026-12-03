"""Composable operating modes inspired by Serena's mode/context presets."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OperatingMode:
    """Named operational preset governing tool domains, mutability, and guidance."""

    name: str
    description: str
    domains: frozenset[str] | None
    read_only: bool
    instruction: str


OPERATING_MODES: dict[str, OperatingMode] = {
    "full": OperatingMode(
        name="full",
        description="Full marketing science surface (datasets, MMM, diagnostics, decisions, CLV, jobs, skills).",
        domains=None,
        read_only=False,
        instruction="Mode [full]: all marketing science workflows enabled.",
    ),
    "explore": OperatingMode(
        name="explore",
        description="Read-only exploration of datasets, model status, diagnostics, and stored insights.",
        domains=frozenset({"datasets", "diagnostics", "insights", "artifacts", "skills"}),
        read_only=True,
        instruction="Mode [explore]: read-only inspection; mutations and model fitting are disabled.",
    ),
    "modeling": OperatingMode(
        name="modeling",
        description="End-to-end Bayesian MMM fitting, diagnostics, and async job execution.",
        domains=frozenset({"datasets", "modeling", "diagnostics", "jobs", "artifacts", "skills"}),
        read_only=False,
        instruction="Mode [modeling]: prefer submit_fit_mmm_job for MCMC fits and verify diagnose_mmm before decisions.",
    ),
    "decision-review": OperatingMode(
        name="decision-review",
        description="Read-only budget simulation, optimization, flighting, and executive insight review.",
        domains=frozenset({"diagnostics", "decisions", "insights", "skills"}),
        read_only=True,
        instruction="Mode [decision-review]: read-only decision analysis; surface all diagnostic gates and credible intervals.",
    ),
    "clv": OperatingMode(
        name="clv",
        description="Customer lifetime value, purchase frequency, monetary value, and churn cohort modeling.",
        domains=frozenset({"datasets", "clv", "jobs", "artifacts", "skills"}),
        read_only=False,
        instruction="Mode [clv]: validate RFM dataset schema before fitting purchase or value models.",
    ),
}


def resolve_operating_modes(mode_names: tuple[str, ...]) -> tuple[list[OperatingMode], tuple[str, ...]]:
    """Resolve requested mode names into registered ``OperatingMode`` objects and unknown names."""
    resolved: list[OperatingMode] = []
    unknown: list[str] = []
    for name in mode_names:
        mode = OPERATING_MODES.get(name)
        if mode is None:
            unknown.append(name)
        else:
            resolved.append(mode)
    return resolved, tuple(unknown)


__all__ = ["OPERATING_MODES", "OperatingMode", "resolve_operating_modes"]
