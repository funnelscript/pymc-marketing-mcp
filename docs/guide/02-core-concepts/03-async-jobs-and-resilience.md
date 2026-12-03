# Async jobs and resilience

[Documentation home](../README.md) · Previous: [Decision safety and gates](02-decision-safety-and-gates.md)

Long sampling calls can outlive a client's timeout. A durable job gives the client a persistent identifier with which to inspect progress, recover or request cancellation.

## Submit and track

Discover the schema for `submit_fit_mmm_job`. Its parameters are `config` (the same typed input as `fit_mmm`) and optional `idempotency_key`. Store the returned job ID. Use a stable key for retries of the same semantic operation, scoped to the intended tenant.

```json
{"job_id": "JOB_ID_FROM_SUBMISSION", "timeout_seconds": 25}
```

Send these arguments to `poll_job_progress`. Use `get_job_status` to inspect the stored result or error. Do not infer a completed model from a successful submission. The job must finish and return the model identifier before diagnosis.

Other submit tools cover ad-export transformation, budget and flighting optimization, cross-validation, and prior sensitivity. The job registry flag does not exempt a worker from the underlying decision gate. Diagnose and check permission before submitting gated work.

## State and recovery

| Situation | Action |
|---|---|
| Client disconnects | Keep job ID/key; use `recover_execution_state(job_id_or_key)` |
| Still queued/running | Poll with bounded intervals; avoid duplicate submissions |
| Succeeded | Read stored result; continue from returned IDs |
| Failed/cancelled/queued and eligible for resume | Call `resume_job(job_id)` after inspecting cause |
| User wants to stop queued/running work | Call `cancel_job(job_id)` and verify state |
| Same idempotency key, different payload | Treat `IDEMPOTENCY_CONFLICT` as non-retryable; inspect existing job |

Resume returns a completed checkpoint directly if one exists. Without such a checkpoint, execution retries the unfinished stage using persisted configuration. It cannot resume at an arbitrary MCMC draw. Cancellation is a state transition and request to stop; confirm actual completion and resource usage before assuming compute ended.

## Worker operation

The standalone worker is invoked using:

```bash
uv run marketing-mcp-worker --poll-interval 2.0
```

For a deliberate enqueue-only configuration, set `MARKETING_MCP_JOB_EXECUTION_MODE=enqueue-only` on the API process and ensure the worker uses the same approved database/artifact configuration. Confirm the worker is consuming jobs before submitting expensive work. Do not launch competing workers against an unqualified deployment. The private single-instance runbook remains the supported topology; a separate worker loop is implemented but distributed production operation is still gated.

## Client retry policy

Persist correlation IDs, job ID, input fingerprint and the semantic key. Retry transient transport failures with backoff and bounded attempts. Do not retry validation, authorization, diagnostic rejection or infeasible constraints without changing the relevant cause. Confirm a resumed job's tenant and configuration match the intended request.

## Related reading

- [Decision safety and gates](02-decision-safety-and-gates.md)
- [MMM end to end](../03-workflows-zero-to-hero/02-mmm-end-to-end.md)
- [Cloud Run deployment](../05-operations-and-security/02-cloud-run-deployment.md)
- [Troubleshooting and FAQ](../05-operations-and-security/03-troubleshooting-and-faq.md)

## Repository sources

- [`docs/TOOL-CONTRACTS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/TOOL-CONTRACTS.md)
- [`src/marketing_mcp/mcp/tools/jobs.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/mcp/tools/jobs.py)
- [`src/marketing_mcp/jobs/worker_cli.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/jobs/worker_cli.py)
- [`src/marketing_mcp/config.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/config.py)
- [`docs/PRODUCTION-READINESS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/PRODUCTION-READINESS.md)

## Next step

[Dataset readiness](../03-workflows-zero-to-hero/01-dataset-readiness.md)
