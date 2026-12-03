# Troubleshooting and FAQ

[Documentation home](../README.md) · Previous: [Cloud Run deployment](02-cloud-run-deployment.md)

## Troubleshoot in dependency order

Start with the actual failing boundary: process startup, HTTP transport, authentication, authorization, dataset validation, statistical computation, diagnostic policy or artifact retrieval. Capture redacted error codes, request IDs, job IDs, model IDs and the deployed commit. Preserve the original failure before changing configuration.

| Symptom | Check | Recovery |
|---|---|---|
| CLI does not start | Python range, lockfile, working directory | Recreate the pinned `uv` environment; inspect stderr |
| `refusing to start` | Profile, bind, required auth, snapshot integrity | Correct configuration or restore a known-good snapshot |
| HTTP 401 | Credential expiry/revocation, secret injection, correct header | Reissue/rotate approved credential; verify a real request |
| `AUTH_FORBIDDEN` | Scope, owner and tenant | Correct entitlement; do not switch to a broad principal to bypass it |
| Missing tool | Active toolset, mode, read-only filters | Call `get_server_config` and inspect discovery |
| Dataset missing | Server path, active tenant, persisted metadata | Register via an allowed source or restore verified state |
| Data invalid | Returned findings and semantic roles | Resolve the source issue, register corrected data and validate |
| Model fit stalls or times out | Job state, worker consumption, memory | Poll/recover the existing job; submit long fits asynchronously |
| Gated call rejected | Persisted diagnostics | Investigate evidence or collect new data; do not weaken thresholds |
| Allocation infeasible | Budget and lower/upper/fixed constraints | Obtain explicit revised constraints; retry only when feasible |
| `IDEMPOTENCY_CONFLICT` | Same key used for different type or payload | Inspect original job; use a new key only for a new operation |
| Lost metadata after restart | Snapshot mount, snapshot timestamp, one writer | Quiesce, restore a known-good generation and verify references |
| Artifact download fails | Credential, signing-secret rotation, expiry, checksum | Re-export with authorized identity; verify returned checksum |
| Shared SQL cleanup rejected | `dry_run` flag and backend | Use dry-run only; do not delete blobs directly |

## Health and alerts

`/health/live` establishes process liveness. `/health/ready` checks configured dependencies. `/health` returns a compatibility summary including runtime version and native engine information. Alert on repeated readiness failures, snapshot failures, rising HTTP 5xx and frequent restarts. The operations runbook suggests example alert thresholds; tune them to observed service needs. Protect customer and credential data in logs and keep IDs out of high-cardinality metric labels.

## FAQ

**Why does a stable tool still fail?** Stable describes referenced evidence for its contract. Invalid data, missing authorization, rejected models and infeasible constraints are legitimate failure cases.

**Can I use a fitted model's iROAS immediately?** No. Run `diagnose_mmm` and verify that the persisted decision state permits it. An approved model still has causal and extrapolation limitations.

**Can I resume from the last individual MCMC draw?** No. Resume can use a completed result checkpoint or retry the unfinished stage.

**Can I autoscale Cloud Run?** The supported SQLite topology requires a single writer. The shared-SQL implementation does not establish readiness for multiple instances; qualify all distributed properties first.

**Is version 0.4.0 production-certified?** No. It is a release candidate with incomplete release evidence. Current-commit CI evidence, signed artifacts and the outstanding gates determine readiness.

## Escalation package

Record the exact version/commit, transport/profile, relevant configuration with secrets removed, reproduction steps, observed and expected results, IDs, redacted logs and whether the issue persists after a controlled restart. Include diagnostic warnings and artifact checksums where relevant. Distinguish a tested root cause from a hypothesis.

## Related reading

- [Decision safety and gates](../02-core-concepts/02-decision-safety-and-gates.md)
- [Async jobs and resilience](../02-core-concepts/03-async-jobs-and-resilience.md)
- [Security and authentication](01-security-and-auth.md)
- [Cloud Run deployment](02-cloud-run-deployment.md)
- [Development setup and testing](../06-contributing/01-dev-setup-and-testing.md)

## Repository sources

- [`docs/OPERATIONS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/OPERATIONS.md)
- [`docs/SECURITY.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/SECURITY.md)
- [`docs/TOOL-CONTRACTS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/TOOL-CONTRACTS.md)
- [`docs/PRODUCTION-READINESS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/PRODUCTION-READINESS.md)
- [`src/marketing_mcp/cli.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/cli.py)

## Next step

[Development setup and testing](../06-contributing/01-dev-setup-and-testing.md)
