# pymc-marketing-mcp Agent Guide

Decision-safe MCP interface over PyMC-Marketing for Bayesian marketing science

> 🚨 **UNBREAKABLE OPERATIONAL INVARIANT: SOLE ACTIVE REPOSITORY LAW**
> 
> **THIS IS THE ONLY ACTIVE REPOSITORY LOCALLY AND REMOTELY ACROSS THE PROJECT:**
> 👉 **`https://github.com/funnelscript/pymc-marketing-mcp`**
> 
> - Every git commit, PR, and remote push MUST be executed within this repository.
> - Pushing to any other repository (such as `pymc-marketing-platform`) is strictly forbidden.
> - Always verify `git remote -v` points to `funnelscript/pymc-marketing-mcp.git`.

Supported runtime: Python `>=3.12,<3.14` (3.12 and 3.13). The Ruff `py311` target is a lint/parser compatibility setting, not the declared runtime support floor

## Read before changing code

1. `docs/README.md` for documentation truth hierarchy
2. `docs/PRODUCTION-READINESS.md` for current status and blockers
3. `docs/CAPABILITIES.md` and `docs/TOOL-CONTRACTS.md` for the public MCP surface
4. `docs/DECISION-INTEGRITY.md` for decision-gate behavior
5. `docs/superpowers/plans/README.md` for the active stabilization/hardening execution order

Do not infer that a planned task, existing test file or historical review means a production property is already complete

## Commands

```bash
uv run pytest -m "not statistical" -v
uv run pytest -m statistical -v
uv run pytest -v
uv run ruff check src tests scripts
uv run python scripts/generate_capability_inventory.py --check
uv run python scripts/check_docs_drift.py
uv build
```

Bare `uv run pytest` includes the real statistical suite. Use `-m "not statistical"` for a bounded development loop

## Engineering workflow

Material work follows

```text
Inspect current source + evidence
  -> select focused skills/workflows
  -> write failing test
  -> implement the smallest correct change
  -> run focused tests
  -> independent review
  -> run wider verification
  -> update capability/docs/evidence
  -> commit
```

For multi-step work, use the repository Superpowers planning/TDD workflow defined by the active plans. Do not implement directly from an old plan without checking current source first

## Focused skills

Use only the skills relevant to the change rather than loading every available skill

| Change | Focus |
|---|---|
| Tests | Python testing / pytest coverage patterns |
| Service/repository design | Python design patterns + Superpowers TDD |
| MCP tool/resource changes | MCP server patterns + capability contract review |
| Docker/deployment | Docker patterns + production-readiness requirements |
| pandas/numpy/xarray performance | Python performance patterns + statistical invariants |
| Statistical semantics | PyMC-Marketing source/API review + real statistical tests |
| Security boundary | scope/ownership/request-safety review + negative authorization tests |
| Agent skill/eval changes | capability routing + tool-trace negative evals |

Skill/router advice never overrides executable repository contracts or release gates

## Public contract rules

- Public capability names/status live in `src/marketing_mcp/capabilities.py`
- Regenerate `docs/CAPABILITIES.md` whenever the registry changes
- Every public tool must remain documented in `docs/TOOL-CONTRACTS.md`
- Every decision-gated capability must match actual service enforcement and `docs/DECISION-INTEGRITY.md`
- Deprecated capabilities remain explicit until removal is a deliberate compatibility change
- Experimental capabilities must not be described as verified/stable without executable evidence

## Statistical rules

- Model-dependent quantities come from PyMC-Marketing/PyMC/ArviZ, never an LLM calculation
- Release-critical statistical behavior requires real-library tests
- Rejected models block decision-grade operations
- Warnings and extrapolation caveats remain visible
- Causal certainty must not be inferred from diagnostic approval
- Changing diagnostic thresholds is a statistical/decision-policy change, not a copy edit

## Security rules

- Remote clients are untrusted
- Do not add arbitrary code, shell, SQL or unsafe deserialization surfaces
- Do not accept credentials in query strings
- Never log raw credentials or raw customer/dataset rows
- New remote tools/resources must use the authenticated request principal, required scope and object/tenant authorization
- Trusted stdio behavior must not accidentally become the fallback identity for protected remote requests
- Security changes require bypass, cross-tenant and secret-exposure negative tests

## Jobs and persistence rules

- Local and staging jobs use SQLite or shared-SQL with atomic state transitions and idempotency hashing
- Both in-process async execution (`AsyncioJobExecutor`) and process-isolated worker loops (`ProcessJobWorker` / `marketing-mcp-worker` CLI) are implemented
- Interrupted jobs are automatically recovered on server startup (`recover_stale_running_jobs()`)
- Keep JobService transport-neutral so future MCP Tasks support can be an adapter rather than a second state model
- Persistence changes require restart, partial-write and integrity tests

## Documentation truth rules

Documentation is part of the release contract

When changing versions, tools, transforms, transports, decision gates, security boundaries, persistence behavior or deployment topology, update the relevant current-state docs in the same change

Historical docs must say `historical` or clearly name their historical release scope

No document may mark G0-G5, H0-H6 or AQG green from assertion alone. Current-head machine evidence is required

## Cloud Run & Remote MCP Deployment Architecture

- **Transport**: Streamable HTTP (`MARKETING_MCP_TRANSPORT=streamable-http`) on port `8080`.
- **Compute Sizing**: 4 vCPUs, 8GiB RAM, `--no-cpu-throttling`, 1800s timeout to accommodate PyTensor C++/BLAS JIT compilation and MCMC multi-chain sampling.
- **Persistent Storage**: Google Cloud Storage (GCS) FUSE volume mounted at `/var/lib/marketing-mcp` for durable storage of inbox datasets and posterior NetCDF traces across container lifecycles.
- **Fail-Closed Default**: Public binding (`0.0.0.0`) requires authentication unless explicitly overridden by `MARKETING_MCP_ALLOW_ANONYMOUS_HTTP=true` for public beta deployments. With authentication off, `/control/credentials` refuses to issue keys.
- **Metadata durability**: `metadata.db` stays on instance disk; `MARKETING_MCP_METADATA_SNAPSHOT` receives a consistent copy on an interval and at shutdown and is restored when the local file is missing.

## Public Beta & MCP Execution Context Rules

- The MCP server is built using the official Model Context Protocol Python SDK (`mcp.server.mcpserver.MCPServer`).
- When `AUTH_ENABLED=false` and `MARKETING_MCP_ALLOW_ANONYMOUS_HTTP=true`, the server defaults its context provider to `stdio_context_provider`.
- The MCP Python SDK streamable HTTP transport executes tools asynchronously in background coroutine pools where ASGI request context is decoupled. The ambient `stdio_context_provider` ensures all tools execute with valid scopes (`all_scopes()`) and default tenant ownership without dropping context during public beta.
- When `AUTH_ENABLED=true`, `RequestScopedContextProvider` propagates authenticated credentials and strictly fails closed (`AUTH_REQUIRED`) on unauthenticated requests.

## Storage Resiliency & Cloud Storage FUSE Invariants

- Cloud Storage FUSE mounts emulate POSIX filesystems without native inode hardlinks.
- `LocalArtifactStore` must never assume `os.link` is supported. If `os.link` fails with `OSError` (Errno 38 `ENOSYS`), it must gracefully fall back to atomic rename (`os.replace` / `shutil.move`).
- Mode flag changes (`chmod`) must tolerate filesystem-level `OSError` without aborting dataset or artifact operations.
- Materialization context managers must write raw payload bytes to temporary disk paths before yielding to native C libraries (NetCDF4 / HDF5).
- Multi-gigabyte artifacts (up to 2GB) must be streamed and hashed in 1MB chunks using `read_chunks` and `put_stream`. Never use `read_bytes` for traces or large datasets.
- Use `materialize()` with `symlink_to` rather than copying files into `/tmp`, preventing RAM exhaustion on Cloud Run's in-memory `tmpfs`.
- Resumable downloads are served via `GET /artifacts/{namespace}/{digest}/download` with HTTP Range (`206 Partial Content`) support.

## Deploy Workflow & Credential Hygiene

`scripts/deploy_cloud_run.sh` is the single deploy path; `scripts/fast_deploy.sh` forwards to it. Operating details live in `docs/OPERATIONS.md`

```bash
./scripts/deploy_cloud_run.sh          # API-key protected (default)
./scripts/deploy_cloud_run.sh --beta   # anonymous, throwaway demos with synthetic data only
```

- API key and download-link secret live in Secret Manager and reach Cloud Run through `--set-secrets`; scripts never print or commit them
- `--max-instances 1` is required: SQLite runs on instance disk and is snapshotted to `MARKETING_MCP_METADATA_SNAPSHOT` on the GCS mount, which supports one writer
- The container runs as uid 10001; the GCS volume is mounted with matching `uid`/`gid` options
- Never commit `.env` files, API keys, service account JSON files, or personal emails

## Resilience, Checkpoints & Sandbox Tools

The following resilient tools are exposed to prevent MCP connection dropouts and simplify sandbox export:
- `poll_job_progress(job_id, timeout_seconds=5)`: Non-blocking heartbeat polling across MCMC sub-stages.
- `recover_execution_state(job_id)`: Inspects recorded checkpoints after container restarts.
- `resume_job(job_id)`: Resumes execution of failed/interrupted jobs from the latest valid checkpoint.
- `export_artifact_to_sandbox(model_id=None, artifact_uri=None, export_name=None)`: Provides direct download URLs, resumable `curl` commands, SHA256 checksum verification, and Python load scripts.
- `cleanup_server_storage(older_than_hours=24, dry_run=False)`: Purges `/tmp` scratch directories, expired delivered artifacts, and orphan blobs.

## Native Rust Acceleration Engine (`marketing_mcp_fast`)

To optimize latency and eliminate timeouts for conversational AI clients (Claude, Cursor, ChatGPT):
- **C-Extension Module**: Compiled Rust crate `crates/marketing_mcp_fast` exposing native PyO3 functions loaded dynamically from `src/marketing_mcp/accelerators/` or cargo release targets.
- **Pillar 1 (Native CSV Preflight)**: Sniffs delimiters, counts rows, detects nulls, and validates non-negative spend in Rust before touching pandas (`csv_preflight.rs`). Performance claims require current-commit benchmark evidence; historical benchmark numbers are not release evidence.
- **Pillar 2 (Native Request Admission & Protocol Validation)**: Enforces request payload size limits, validates JSON-RPC framing and `tools/call` parameters, parses HTTP Range headers, and issues lightweight interaction tokens (`engine.rs`). Note: Statistical diagnostics and decision gating (R-hat, ESS, divergences, model acceptance/rejection) are 100% authoritative in Python (`PyMC-Marketing` / `ArviZ`); native MCMC functions are experimental benchmarks only (Failure Lesson 28).
- **Pillar 3 (Curve Compression & Sparklines)**: Employs Largest-Triangle-Three-Buckets (LTTB) in `sparklines.rs` to compress 1,000-point response curves down to 25–50 points to preserve LLM token budgets; generates inline Unicode sparklines (` ▂▃▄▅▆▇█`).
- **Pillar 4 (Zero-Downtime Fallback Parity)**: If the native Rust binary is absent, pure Python implementations execute transparently with 100% test parity.
- **Darwin/Linux Linker Flag**: Builds must use `RUSTFLAGS="-C link-arg=-undefined -C link-arg=dynamic_lookup"` so Python runtime symbols resolve dynamically. Rust unit tests run with `cargo test --no-default-features`.

## Failure Lessons & Operational Hardening

All real-world post-mortems, architectural bug fixes, and engineering memory invariants are codified in `Failure-lessons/` (see `Failure-lessons/README.md` and `Failure-lessons/lessons-index.md` for the complete 64-lesson catalog across 11 primary failure classes):
- Decision Integrity: `decision-integrity.md`, lessons 12, 22, 28, 39, 45, 62, 63, 64
- Model Lineage & Validation: `model-lineage.md`, `validation-contracts.md`, lessons 04, 06, 20, 24, 25, 46, 47
- Artifact & Storage Lifecycle: `artifact-lifecycle.md`, lessons 03, 05, 08, 11, 16, 17
- Job Lifecycle & Worker Isolation: `job-lifecycle.md`, lessons 02, 09, 10, 18, 19, 21, 32, 51, 53, 54
- Native Acceleration & Boundary Safety: lessons 13, 14, 27, 28, 29, 30, 31, 33, 35, 37, 38
- Remote Security, OAuth & Credential Authority: lessons 01, 02, 16, 23, 36, 43, 57
- Release Integrity, CI Status Checks & Quality Gates: lessons 41, 42, 44, 48, 50, 56, 58, 60


### Registered failure lesson files

| Lesson 1 | Lesson 2 | Lesson 3 | Lesson 4 |
| :--- | :--- | :--- | :--- |
| `Failure-lessons/01-fail-closed-anonymous-http-binding.md` | `Failure-lessons/02-fastmcp-async-worker-context-decoupling.md` | `Failure-lessons/03-gcs-fuse-posix-hardlink-incompatibility.md` | `Failure-lessons/04-relative-ingest-path-resolution-boundary.md` |
| `Failure-lessons/05-netcdf-materialization-file-write-omission.md` | `Failure-lessons/06-bayesian-rfm-domain-invariants.md` | `Failure-lessons/07-remote-client-sandbox-data-ingestion.md` | `Failure-lessons/08-large-artifact-streaming-and-ram-limits.md` |
| `Failure-lessons/09-mcp-call-collapse-and-intermediate-checkpointing.md` | `Failure-lessons/10-state-recovery-and-crash-resumption.md` | `Failure-lessons/11-artifact-sandbox-push-and-server-garbage-collection.md` | `Failure-lessons/12-saturation-curves-response-fidelity-and-decision-caveats.md` |
| `Failure-lessons/13-native-rust-acceleration-pyo3-and-mcmc-gatekeeper.md` | `Failure-lessons/14-pyo3-major-version-breaking-api-changes.md` | `Failure-lessons/15-universal-mcp-agent-transport-interop.md` | `Failure-lessons/16-artifact-export-credential-leakage.md` |
| `Failure-lessons/17-dataset-ingestion-ssrf-and-memory-exhaustion.md` | `Failure-lessons/18-silent-sqlite-cleanup-syntax-error.md` | `Failure-lessons/19-job-recovery-unhandled-exceptions.md` | `Failure-lessons/20-daily-time-series-continuity-gaps.md` |
| `Failure-lessons/21-deceptive-async-job-checkpoints.md` | `Failure-lessons/22-budget-optimizer-line-search-instability.md` | `Failure-lessons/23-default-tenant-metadata-leakage.md` | `Failure-lessons/24-prior-sensitivity-contract-fidelity.md` |
| `Failure-lessons/25-remote-dataset-content-type-verification.md` | `Failure-lessons/26-adversarial-harsh-regression-matrix.md` | `Failure-lessons/27-silent-rust-exclusion-in-production-packaging.md` | `Failure-lessons/28-statistical-authority-duplication-and-fallback-attribute-error.md` |
| `Failure-lessons/29-pseudonative-serialization-roundtrip-penalty.md` | `Failure-lessons/30-unconnected-edge-accelerators-and-llm-token-bloat.md` | `Failure-lessons/31-mcp-protocol-inversion-and-admission-boundary.md` | `Failure-lessons/32-deceptive-cancellation-and-orphan-compute-fence.md` |
| `Failure-lessons/33-pyo3-build-in-rust-slim-missing-python-interpreter.md` | `Failure-lessons/34-dockerfile-posix-sh-process-substitution-syntax-error.md` | `Failure-lessons/35-fictional-crypto-acceleration-and-streaming-claims.md` | `Failure-lessons/36-rate-limiter-choke-on-high-throughput-benchmarks.md` |
| `Failure-lessons/37-macos-pyo3-linker-symbol-resolution-and-virtualenv.md` | `Failure-lessons/38-dual-parse-protocol-boundary-and-typed-contracts.md` | `Failure-lessons/39-statistical-test-assertion-drift-and-budget-conservation.md` | `Failure-lessons/40-multi-virtualenv-submodule-import-collision.md` |
| `Failure-lessons/41-phantom-open-issue-accumulation-vs-branch-landing-drift.md` | `Failure-lessons/42-private-repo-branch-protection-api-entitlement-boundary.md` | `Failure-lessons/43-release-evidence-environment-allowlist-hygiene.md` | `Failure-lessons/44-exact-candidate-sha-binding-and-single-build-promotion.md` |
| `Failure-lessons/45-multidimensional-allocation-normalization.md` | `Failure-lessons/46-bogus-provenance-acceptance-on-uncalibrated-confidence.md` | `Failure-lessons/47-conflation-of-media-response-and-customer-acquisition-cohorts.md` | `Failure-lessons/48-registry-negative-guards-and-rfc-gated-objectives.md` |
| `Failure-lessons/49-boundary-overlap-in-text-replacement-code-modifications.md` | `Failure-lessons/50-pre-push-quality-gate-bounded-execution-drift.md` | `Failure-lessons/51-resource-bound-recovery-and-lifecycle-reset.md` | `Failure-lessons/52-composite-workspace-git-remote-misdirection.md` |
| `Failure-lessons/53-positional-parameter-inspection-and-worker-dispatch.md` | `Failure-lessons/54-atomic-operation-admission-and-canonical-scoping.md` | `Failure-lessons/55-evaluator-schema-fidelity-and-contract-alignment.md` | `Failure-lessons/56-deterministic-contract-injection-for-stochastic-failure-gates.md` |
| `Failure-lessons/57-desktop-keychain-hang-in-headless-agentic-subshells.md` | `Failure-lessons/58-automated-security-patch-container-linter-compliance.md` | `Failure-lessons/59-frontend-accessibility-wcag-compliance-in-analytical-dashboards.md` | `Failure-lessons/60-programmatic-branch-protection-ci-status-check-binding.md` |
| `Failure-lessons/61-mcmc-posterior-sampler-step-size-calibration-across-cpu-architectures.md` | `Failure-lessons/62-period-by-period-reconciliation-vs-grand-total-conservation.md` | `Failure-lessons/63-fallback-response-fabrication-in-cohort-accounting.md` | `Failure-lessons/64-unvalidated-financial-assumptions-in-decision-builders.md` |
| `Failure-lessons/api-contracts.md` | `Failure-lessons/model-registry.md` | `Failure-lessons/panel-mmm.md` | `Failure-lessons/statistical-workflows.md` |

## Release claim rule

Before calling work production-ready, release-ready, M4-complete or equivalent, verify that `docs/release-evidence/` contains generated evidence for the exact commit and that the required CI/security/statistical/recovery/agent gates are green

If that evidence is absent, describe the implementation and remaining blockers without promoting the maturity label

<!-- gate0-preflight:start -->
## Gate 0 Preflight & Engineering Invariants
1. **The GitHub-First Remote Diff Invariant (GitHub >> Local >> GitHub):** Before modifying ANY file in a git repository with an upstream remote, the agent MUST NOT make blind local edits. Always verify remote status (`git fetch && git diff HEAD..@{u} -- <file>`) and reconcile (`git pull --rebase`) before modifying code to prevent clobbering remote work. Details in `Failure-lessons/remote-diff-guard.md`.
2. **The Deterministic PreToolUse & High-Priority Placement Invariant:** Agent lifecycle hooks must enforce physical admission gates (`decision: deny` on PreToolUse) rather than passive advisory logging; critical behavioral invariants must reside within high-priority context to guarantee zero-truncation context ingestion. Details in `Failure-lessons/passive-hook-weakness.md`.
3. **The Autonomous Capability & Tool Routing Invariant:** The user will NOT explicitly mention, tag, or @mention skills or MCP tools. The agent MUST autonomously infer the domain from user intent, execute auto-assigned specialist capabilities, and invoke native MCPs/CLIs directly before writing code. Details in `Failure-lessons/autonomous-routing-discipline.md`.
4. **The Non-Interactive Automation Invariant:** All unattended scripts, git operations, and background tasks must execute with non-interactive flags (`--yes`, `-f`, `git branch -D`, or `input=''`) to prevent process deadlocks on standard input prompts. Details in `Failure-lessons/interactive-script-background-hang.md`.
<!-- gate0-preflight:end -->

<!-- anti-slop-engineering:start -->
## anti-slop-engineering
Follow Anti-Slop Engineering standards, Google SRE Discipline (KISS, DRY, YAGNI, Fix Issues at Scale), and clean-room gates:
- `anti-slop-engineering`: `.agents/skills/anti-slop-engineering/SKILL.md`
Before concluding tasks, verify diff triage: `bunx anti-slop-engineering diff --base HEAD` (or `check --base HEAD`).
For multi-guard verification, run: `bunx anti-slop-engineering audit --base HEAD`.
To update anti-slop-engineering across all agents: `bunx anti-slop-engineering update`.
<!-- anti-slop-engineering:end -->
