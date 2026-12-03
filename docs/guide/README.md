# PyMC Marketing MCP: Zero-to-Hero documentation

Version target: `0.4.0` · Source revision: `6e8fcfa` · License: Apache-2.0

This independent documentation package follows the pinned repository implementation. It covers local installation, MCP clients, statistical workflows, reference contracts, operational boundaries and contribution practices. Start with synthetic data. The release remains an advanced beta/release candidate, not release-approved.

## Reading paths

| Reader | Recommended sequence |
|---|---|
| First-time developer | [What is PyMC Marketing MCP?](01-getting-started/01-what-is-pymc-marketing-mcp.md) → [Installation and quickstart](01-getting-started/02-installation-and-quickstart.md) → [Connecting MCP clients](01-getting-started/03-connecting-mcp-clients.md) → [Dataset readiness](03-workflows-zero-to-hero/01-dataset-readiness.md) → [MMM end to end](03-workflows-zero-to-hero/02-mmm-end-to-end.md) |
| Data scientist | [Decision safety and gates](02-core-concepts/02-decision-safety-and-gates.md) → [Dataset readiness](03-workflows-zero-to-hero/01-dataset-readiness.md) → [MMM end to end](03-workflows-zero-to-hero/02-mmm-end-to-end.md) → [Calibration and forecasting](03-workflows-zero-to-hero/03-calibration-and-forecasting.md) → [CLV and customer analytics](03-workflows-zero-to-hero/04-clv-customer-analytics.md) → [Visualization and artifacts](03-workflows-zero-to-hero/05-visualization-and-artifacts.md) |
| AI engineer | [Connecting MCP clients](01-getting-started/03-connecting-mcp-clients.md) → [Architecture overview](02-core-concepts/01-architecture-overview.md) → [Decision safety and gates](02-core-concepts/02-decision-safety-and-gates.md) → [Async jobs and resilience](02-core-concepts/03-async-jobs-and-resilience.md) → [Tools reference](04-reference/01-tools-reference.md) → [Resources reference](04-reference/02-resources-reference.md) → [Agent skill pack](04-reference/04-agent-skill-pack.md) |
| Operator/security reviewer | [Architecture overview](02-core-concepts/01-architecture-overview.md) → [CLI and environment variables](04-reference/03-cli-and-env-vars.md) → [Security and authentication](05-operations-and-security/01-security-and-auth.md) → [Cloud Run deployment](05-operations-and-security/02-cloud-run-deployment.md) → [Troubleshooting and FAQ](05-operations-and-security/03-troubleshooting-and-faq.md) → [Decision safety and gates](02-core-concepts/02-decision-safety-and-gates.md) |
| Contributor | [Architecture overview](02-core-concepts/01-architecture-overview.md) → [Tools reference](04-reference/01-tools-reference.md) → [Agent skill pack](04-reference/04-agent-skill-pack.md) → [Development setup and testing](06-contributing/01-dev-setup-and-testing.md) → [Rust accelerator](06-contributing/02-rust-accelerator.md) |

## Full index

### 01. Getting started

- [What is PyMC Marketing MCP?](01-getting-started/01-what-is-pymc-marketing-mcp.md)
- [Installation and quickstart](01-getting-started/02-installation-and-quickstart.md)
- [Connecting MCP clients](01-getting-started/03-connecting-mcp-clients.md)

### 02. Core concepts

- [Architecture overview](02-core-concepts/01-architecture-overview.md)
- [Decision safety and gates](02-core-concepts/02-decision-safety-and-gates.md)
- [Async jobs and resilience](02-core-concepts/03-async-jobs-and-resilience.md)

### 03. Workflows: zero to hero

- [Dataset readiness](03-workflows-zero-to-hero/01-dataset-readiness.md)
- [MMM end to end](03-workflows-zero-to-hero/02-mmm-end-to-end.md)
- [Calibration and forecasting](03-workflows-zero-to-hero/03-calibration-and-forecasting.md)
- [CLV and customer analytics](03-workflows-zero-to-hero/04-clv-customer-analytics.md)
- [Visualization and artifacts](03-workflows-zero-to-hero/05-visualization-and-artifacts.md)

### 04. Reference

- [Tools reference](04-reference/01-tools-reference.md)
- [Resources reference](04-reference/02-resources-reference.md)
- [CLI and environment variables](04-reference/03-cli-and-env-vars.md)
- [Agent skill pack](04-reference/04-agent-skill-pack.md)

### 05. Operations and security

- [Security and authentication](05-operations-and-security/01-security-and-auth.md)
- [Cloud Run deployment](05-operations-and-security/02-cloud-run-deployment.md)
- [Troubleshooting and FAQ](05-operations-and-security/03-troubleshooting-and-faq.md)

### 06. Contributing

- [Development setup and testing](06-contributing/01-dev-setup-and-testing.md)
- [Rust accelerator](06-contributing/02-rust-accelerator.md)

## Source hierarchy and revision notes

The package follows the repository's own [truth hierarchy](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/README.md): current code and tests, canonical capability registry, exact-commit release evidence, release-gate interpretation, current architecture/contracts, then plans and historical material. References throughout this package use the requested commit rather than a moving `main` link.

The pinned generated inventory and registry identify 60 tools (58 stable, 2 deprecated) and 16 experimental resources. The pinned skill registry lists 11 skills, not the 12 in the handoff. The requested `pymc-durable-learnings` skill is not in the registry; insight recording/retrieval tools are documented separately.

The deployment script includes a shared-SQL branch and defaults to two instances if a database secret is available. The pinned persistence code implements Postgres, although older prose describes it as absent. The readiness contract still supports only one private API-key instance using SQLite with durable snapshots. The deployment guide pins those settings explicitly. OAuth and shared-SQL implementation remain distinct from release certification.

The README dependency summary and some older tool-contract descriptions lag the pinned package and registry. The reference follows `pyproject.toml` and the generated inventory rather than promoting outdated labels.

## Verification scope

Repository source files were read through the GitHub connector using `6e8fcfa`; selected moving-branch material was cross-checked via Parallel. A direct network Git checkout was unavailable in the documentation environment. The `v0.4.0` tag returned identical Git blob SHAs to `6e8fcfa` for the README, package metadata, capability inventory and skill registry. The complete tag-to-commit mapping and current main head were not independently established. The examples are source/schema-based and have not been executed against a running server, client applications, PyMC sampler, Rust toolchain or cloud deployment. No release gate is marked green on that basis.

The package's relative links, document paths, inventory counts, gate flags and ZIP integrity were checked locally. Use the contribution checks and live discovery to qualify the examples against your installed runtime. This package is a reading and integration guide, not a replacement for source or release evidence.

## Canonical repository entry points

- [`README.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/README.md)
- [`pyproject.toml`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/pyproject.toml)
- [`docs/README.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/README.md)
- [`src/marketing_mcp/capabilities.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/capabilities.py)
- [`docs/CAPABILITIES.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/CAPABILITIES.md)
- [`docs/TOOL-CONTRACTS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/TOOL-CONTRACTS.md)
- [`docs/ARCHITECTURE.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/ARCHITECTURE.md)
- [`docs/DECISION-INTEGRITY.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/DECISION-INTEGRITY.md)
- [`docs/STATISTICAL-SAFETY.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/STATISTICAL-SAFETY.md)
- [`docs/SECURITY.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/SECURITY.md)
- [`docs/DEPLOYMENT-GCP.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/DEPLOYMENT-GCP.md)
- [`docs/OPERATIONS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/OPERATIONS.md)
- [`docs/PRODUCTION-READINESS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/PRODUCTION-READINESS.md)
- [`dashboard/README.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/dashboard/README.md)
- [`AGENTS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/AGENTS.md)
