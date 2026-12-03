# Architecture overview

[Documentation home](../README.md) · Previous: [Connecting MCP clients](../01-getting-started/03-connecting-mcp-clients.md)

## Component boundaries

```mermaid
flowchart TD
    C[MCP client] --> T[stdio or Streamable HTTP]
    T --> A[Authentication and request context]
    A --> M[MCP tools and resources]
    M --> S[Application services]
    S --> D[Domain validation and decision policy]
    S --> P[PyMC-Marketing adapter]
    P --> B[PyMC and ArviZ]
    S --> R[Metadata, credentials, jobs and artifacts]
    S --> J[Job service and worker]
    J --> P
    J --> R
    W[Dashboard and portal] --> H[HTTP control APIs]
    H --> A
    T -. request admission .-> N[Rust accelerator or Python fallback]
```

| Location | Responsibility |
|---|---|
| `src/marketing_mcp/mcp/` | Discovery, tool registration, envelopes, request context |
| `src/marketing_mcp/services/` | Dataset, model, decision, diagnostics and customer workflows |
| `src/marketing_mcp/domain/` | Scientific validation and decision policy |
| `src/marketing_mcp/adapters/` | Library computation boundary |
| `src/marketing_mcp/storage/`, `repositories/`, `credentials/` | Durable metadata, artifacts and credential verifiers |
| `src/marketing_mcp/jobs/` | Job submission, execution, recovery and worker CLI |
| `src/marketing_mcp/security/`, `http/` | Identity, scopes, ownership, HTTP routes and safety |
| `crates/marketing_mcp_fast/` | Native acceleration of selected interaction paths |
| `dashboard/` | Vite/React/TypeScript developer portal |

## Request lifecycle

The server resolves the principal, checks scope and ownership, validates typed input, invokes a service and returns structured results. A normal successful envelope contains `summary`, `evidence`, `warnings`, `provenance` and `next_actions`. Domain errors use their own structured representation. A client must distinguish transport success from domain success.

The model library owns statistical computation. The diagnostic policy controls downstream permission to use a model. A presentation client should retain both status and uncertainty, even when it renders only a short summary.

## Persistence and workers

The local backend uses SQLite metadata, jobs and credentials; model artifacts and inputs live in controlled storage. `build_persistence` also supports `shared-sql` via the Postgres backend. The existence of the adapter does not establish distributed durability or production approval. Jobs may run in process or through the standalone worker; configure a single execution strategy deliberately.

The supported Cloud Run topology keeps SQLite on instance disk and snapshots it to the durable mount. Shared artifact storage and a common SQL database alone do not establish safe concurrent publication, recovery or backup/restore behavior.

## Dashboard

The portal manages client setup, credential issuance and revocation, and analytical/usage views. Backend authorization remains authoritative. The dashboard must not generate or retain raw API keys in browser storage. The pinned README describes portal and admin behavior; confirm current provider configuration and permissions against the actual HTTP implementation before relying on any UI feature.

```bash
cd dashboard
bun install
bun run dev
# Production bundle:
bun run build
```

Local development URL: `http://localhost:5173`. A UI build is not an integration or security test.

## Related reading

- [Async jobs and resilience](03-async-jobs-and-resilience.md)
- [Security and authentication](../05-operations-and-security/01-security-and-auth.md)
- [Cloud Run deployment](../05-operations-and-security/02-cloud-run-deployment.md)
- [Rust accelerator](../06-contributing/02-rust-accelerator.md)

## Repository sources

- [`docs/ARCHITECTURE.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/ARCHITECTURE.md)
- [`src/marketing_mcp/persistence.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/persistence.py)
- [`src/marketing_mcp/mcp/envelope.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/mcp/envelope.py)
- [`dashboard/README.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/dashboard/README.md)
- [`src/marketing_mcp/cli.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/cli.py)

## Next step

[Decision safety and gates](02-decision-safety-and-gates.md)
