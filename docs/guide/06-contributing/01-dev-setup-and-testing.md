# Development setup and testing

[Documentation home](../README.md) · Previous: [Troubleshooting and FAQ](../05-operations-and-security/03-troubleshooting-and-faq.md)

## Establish a development baseline

Clone the canonical repository and create a working branch from the pinned commit:

```bash
git clone https://github.com/funnelscript/pymc-marketing-mcp.git
cd pymc-marketing-mcp
git switch -c docs-or-feature-work 6e8fcfa
uv sync --frozen --extra dev
```

Confirm `git remote -v` points to the intended repository. Read `AGENTS.md`, the documentation truth map, public contracts and decision rules before changing a service.

## Run the checks

```bash
# Bounded development loop
uv run pytest -m "not statistical" -v
# Actual Bayesian sampling tests
uv run pytest -m statistical -v
# Full suite
uv run pytest -v
# Static analysis
uv run ruff check src tests scripts
uv run pyright
# Documentation truth checks
uv run python scripts/generate_capability_inventory.py --check
uv run python scripts/check_docs_drift.py
uv run pytest tests/unit/test_docs_drift.py tests/release/test_g0_production_truth.py -v
# Package build
uv build
```

The markers declared in `pyproject.toml` include `statistical`, `mcp` and `integration`. Run real sampling tests when changing statistical meaning. Fast tests, mocked adapters and schema checks cannot establish numerical correctness on their own. Preserve the test oracle: the test should fail on the original defect and pass on the fix.

## Extend a tool or service

1. Define the public input and output contract and identify the service that owns the behavior.
2. Add a failing test for the intended behavior and relevant negative cases. Keep the change focused.
3. Implement typed input validation, scope/ownership checks and the service call. Use the statistical adapter for model-dependent quantities.
4. Return an appropriate result envelope; retain warnings and provenance. Do not invent success on dependency failure.
5. Update `src/marketing_mcp/capabilities.py` with domain, maturity, decision-gate flag and evidence references. Generate the derived inventory using `uv run python scripts/generate_capability_inventory.py`.
6. Update tool contracts and affected skill manifests/bundle; verify discovery, drift, authorization and scientific invariants.
7. Review the change and rerun the relevant suite before opening a PR. Do not edit generated inventories by hand.

For a dashboard change, use the Bun setup in the architecture guide. Test real API/auth flows as well as UI build output. For a native change, use the next guide and test both backends.

## Release evidence

Local test output is useful development evidence. Production approval requires the exact release commit, current statistical CI, security and compatibility evidence, artifact hashes/digests, clean install and smoke tests, and signed release workflow artifacts. Keep failures visible. Do not edit status prose to make the release appear approved.

## Related reading

- [Architecture overview](../02-core-concepts/01-architecture-overview.md)
- [Decision safety and gates](../02-core-concepts/02-decision-safety-and-gates.md)
- [Tools reference](../04-reference/01-tools-reference.md)
- [Agent skill pack](../04-reference/04-agent-skill-pack.md)
- [Rust accelerator](02-rust-accelerator.md)

## Repository sources

- [`AGENTS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/AGENTS.md)
- [`pyproject.toml`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/pyproject.toml)
- [`README.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/README.md)
- [`docs/README.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/README.md)
- [`docs/PRODUCTION-READINESS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/PRODUCTION-READINESS.md)
- [`src/marketing_mcp/capabilities.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/capabilities.py)

## Next step

[Rust accelerator](02-rust-accelerator.md)
