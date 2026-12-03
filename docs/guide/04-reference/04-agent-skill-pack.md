# Agent skill pack

[Documentation home](../README.md) · Previous: [CLI and environment variables](03-cli-and-env-vars.md)

The pinned runtime registry expects **11** named skills. The supplied handoff listed 12, including `pymc-durable-learnings`, and a plugin-nested path. At commit `6e8fcfa`, `EXPECTED_SKILLS` in `src/marketing_mcp/skillpack/registry.py` contains 11 entries, and the source loader reads `.agents/skills/<name>/SKILL.md` and `skill.package.json`. The extra skill manifest was not found. Do not advertise it as a registered skill. Durable insights are available through `record_agent_insight` and `get_agent_insights` instead.

## Registered skills

| Skill | Manifest maturity | Responsibility | Manifest gates |
|---|---|---|---|
| [`pymc-marketing-router`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/.agents/skills/pymc-marketing-router/skill.package.json) | experimental | Route by task; use `get_skill_guidance`. | None |
| [`pymc-dataset-readiness`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/.agents/skills/pymc-dataset-readiness/skill.package.json) | stable | Register, inspect, transform and validate data. | None |
| [`pymc-mmm-workflow`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/.agents/skills/pymc-mmm-workflow/skill.package.json) | stable | Fit using a validated dataset and explicit roles. | `dataset_validation_passed`, `diagnostic_gate` |
| [`pymc-diagnostics-gate`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/.agents/skills/pymc-diagnostics-gate/skill.package.json) | stable | Diagnose a fitted model before decision calls. | `diagnostic_gate` |
| [`pymc-model-validation`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/.agents/skills/pymc-model-validation/skill.package.json) | experimental | Cross-validation, sensitivity and compatible model comparison. | `same_dataset_comparison` |
| [`pymc-incrementality-evidence`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/.agents/skills/pymc-incrementality-evidence/skill.package.json) | experimental | Contributions, iROAS, response curves and further measurement. | `diagnostic_gate` |
| [`pymc-budget-optimization`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/.agents/skills/pymc-budget-optimization/skill.package.json) | stable | Scenario simulation, allocation and flighting; requires completed MMM with persisted diagnostics. | `diagnostic_gate` |
| [`pymc-lift-calibration`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/.agents/skills/pymc-lift-calibration/skill.package.json) | stable | Calibrate a completed parent with lift measurements and uncertainty. | `calibrated_child_rediagnosed` |
| [`pymc-clv-customer-analytics`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/.agents/skills/pymc-clv-customer-analytics/skill.package.json) | stable | Purchase/churn, monetary value and discounted CLV. | None |
| [`pymc-job-resilience`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/.agents/skills/pymc-job-resilience/skill.package.json) | experimental | Submit, poll, recover, resume or cancel background work. | None |
| [`pymc-artifact-delivery`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/.agents/skills/pymc-artifact-delivery/skill.package.json) | experimental | Plots, visualization and artifact exchange. | `artifact_exists` |

## Route an analytical workflow

```mermaid
flowchart TD
 R[Router] --> D[Dataset readiness]
 D --> M[MMM fit]
 M --> G[Diagnostics]
 G -->|Permitted| I[Incrementality and budget]
 G -->|Rejected| V[Model validation or further evidence]
 I --> L[Lift calibration]
 L --> G
 D --> C[CLV]
 M -. async .-> J[Job resilience]
 C --> A[Artifact delivery]
 I --> A
```

This is a reading/workflow map, not an assertion that every edge is an executable dependency. The exact `prerequisites`, `forbidden_before`, `fallback_skills` and `continuations` are returned by the live workflow map and manifests.

## Bootstrap an agent

1. Call `get_server_instructions` to learn operating constraints and filters.
2. Call `get_skill_guidance` with the task or an exact `skill_name`; use the returned guidance, including its stop conditions.
3. Call `list_agentic_skills` and `get_skill_workflow_map` when composing several workflows. Use `discover_tools` to locate currently enabled tools.
4. For resource-limited clients, request a named shared reference through `get_skill_guidance` (`reference_name`). Preserve warning/provenance fields in the final answer.

Skill maturity is independent of tool maturity. The server still enforces authorization and scientific policy even if an agent ignores guidance. Evaluate agents with real tool traces, including rejection, recovery, infeasibility, extrapolation and cross-tenant denial cases.

## Related reading

- [Decision safety and gates](../02-core-concepts/02-decision-safety-and-gates.md)
- [Async jobs and resilience](../02-core-concepts/03-async-jobs-and-resilience.md)
- [Tools reference](01-tools-reference.md)
- [Resources reference](02-resources-reference.md)
- [Development setup and testing](../06-contributing/01-dev-setup-and-testing.md)

## Repository sources

- [`src/marketing_mcp/skillpack/registry.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/skillpack/registry.py)
- [`docs/TOOL-CONTRACTS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/TOOL-CONTRACTS.md)
- [`AGENTS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/AGENTS.md)

## Next step

[Security and authentication](../05-operations-and-security/01-security-and-auth.md)
