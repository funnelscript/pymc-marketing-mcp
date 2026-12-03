# What is PyMC Marketing MCP?

[Documentation home](../README.md)

PyMC Marketing MCP exposes Bayesian marketing analysis through the Model Context Protocol (MCP). An MCP host, such as an IDE or AI assistant, discovers tools and invokes them with structured arguments. The server validates those arguments, runs statistical computation and returns evidence that the host can interpret.

Use it to investigate marketing performance, quantify uncertainty and compare proposed decisions. The project delegates model-dependent calculations to PyMC-Marketing, PyMC and ArviZ. It manages the surrounding data, model records, jobs, authorization and decision policy.

## Choose a workflow

| Question | Workflow | Deliverable |
|---|---|---|
| Can we model this ad export? | Register, inspect, transform, validate | Dataset identity and findings |
| What explains weekly revenue? | Fit and diagnose a marketing mix model (MMM) | Posterior evidence and decision status |
| Where should additional spend go? | Incremental ROAS, scenarios, constrained allocation | Model-based comparison with uncertainty |
| How should spend vary by week? | Flighting optimization | Time-indexed allocation |
| How much are customers worth? | Purchase and monetary-value models | Discounted lifetime value estimates |
| Did a launch change an outcome? | Interrupted time series | Conditional counterfactual evidence |

## What the server does and does not authorize

The server does not place ads, spend money, execute arbitrary user-supplied Python or approve causal claims. A completed model fit only means a statistical artifact exists. Diagnose it before requesting decision-grade outputs. Even an approved model depends on assumptions about data, confounding and future conditions.

## Release scope

This guide targets package version `0.4.0` at commit `6e8fcfa`. The implementation is an advanced beta/release candidate. The supported deployment is one private API-key instance with SQLite on local disk and durable snapshots. Shared SQL and OAuth functionality require separate qualification. See the [release gates](../02-core-concepts/02-decision-safety-and-gates.md) before deploying anything beyond a local experiment.

## First success criterion

Run the synthetic demo, connect a client, list the exposed tools and complete a dataset inspection. A successful call demonstrates connectivity; a diagnosed real model and current release evidence are separate milestones.

## Related reading

- [Decision safety and gates](../02-core-concepts/02-decision-safety-and-gates.md)
- [Dataset readiness](../03-workflows-zero-to-hero/01-dataset-readiness.md)
- [MMM end to end](../03-workflows-zero-to-hero/02-mmm-end-to-end.md)

## Repository sources

- [`README.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/README.md)
- [`pyproject.toml`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/pyproject.toml)
- [`docs/PRODUCTION-READINESS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/PRODUCTION-READINESS.md)

## Next step

[Installation and quickstart](02-installation-and-quickstart.md)
