# Decision safety and gates

[Documentation home](../README.md) · Previous: [Architecture overview](01-architecture-overview.md)

## Model state and decision state

`fit_mmm` persists a model. `diagnose_mmm` evaluates its sampler and posterior-predictive evidence and persists a decision state. The registry identifies five gated operations: `get_incremental_roas`, `simulate_budget`, `optimize_budget`, `optimize_flighting` and `predict_mmm`.

| Decision state | Client behavior |
|---|---|
| Not diagnosed | Run diagnostics; withhold decision outputs |
| `approved` | Gated calls permitted; retain assumptions and uncertainty |
| `approved_with_caution` | Gated calls permitted; surface all warnings |
| `rejected` | Stop gated work; inspect descriptive evidence or request further measurement |

Descriptive contributions, response curves and posterior plots may help investigate a rejected model. Label them with its status and do not convert them into actionable allocation advice.

## Diagnostic policy thresholds

| Metric | Hard rejection | Caution when no hard failure exists |
|---|---|---|
| Divergences | Greater than 0 | None specified here |
| Maximum R-hat | Greater than 1.05 | Greater than 1.01 through 1.05 |
| Minimum ESS | Below 50 | 50 through below 400 |
| Posterior predictive coverage | Below 0.50 | 0.50 through below 0.80 |
| Normalized predictive RMSE | None specified here | Greater than 1.0 |
| Absolute lag-1 residual autocorrelation | None specified here | At least 0.70 |

These are the project's decision-policy thresholds. They are not universal statistical standards. Review the model specification, priors, identification assumptions, holdout performance and channel variation independently. A low R-hat cannot prove causal identification.

## Decision rules for agents

- Use the server for posterior quantities; do not derive iROAS from attributed revenue divided by spend.
- Total iROAS answers a different question from marginal iROAS, which estimates the response to an additional unit of spend.
- Preserve budget totals and cell-specific bounds. Report infeasibility instead of silently changing constraints.
- Show extrapolation warnings and the relevant spend, period and outcome units.
- Calibrated child models require their own diagnostics. Do not inherit parental approval.

## Release gates are independent of model approval

| Gate | Pinned status | Missing evidence or property |
|---|---|---|
| G0 Baseline Truth | Evidence pending | Current-head inventory and contract checks |
| G1 Scientific Correctness | Strong implementation; evidence pending | Current-head statistical CI |
| G2 Service Recovery | Partial | Distributed worker and backup/restore proof |
| G3 Remote Security | Partial | Production certificate and external IdP integration |
| G4 Operability | Partial | Trace exporter and alerting integration |
| G5 Release Evidence | Blocked | Signed tagged CI release artifacts |
| AQG Agent Quality Gate | Partial | Holdout evaluations across frontier model APIs |
| H0 Runtime truth | Evidence pending | Current-commit evidence |
| H1 Request principal | Evidence pending | Live HTTP identity proof |
| H2 Object/tenant isolation | Evidence pending | Tool and resource isolation proof |
| H3 Credential authority | Evidence pending | Dashboard/backend end-to-end evidence |
| H4 Durable jobs | Evidence pending | Worker isolation and recovery evidence |
| H5 Agent evaluations | Evidence pending | Executable traces |
| H6 Compatibility | Evidence pending | Upstream and capability admission evidence |

Only machine-collected evidence tied to the assessed commit can establish green release gates. This guide does not supply such evidence. A supported single-instance deployment is an operational decision, not release certification.

## Related reading

- [MMM end to end](../03-workflows-zero-to-hero/02-mmm-end-to-end.md)
- [Calibration and forecasting](../03-workflows-zero-to-hero/03-calibration-and-forecasting.md)
- [Cloud Run deployment](../05-operations-and-security/02-cloud-run-deployment.md)

## Repository sources

- [`docs/DECISION-INTEGRITY.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/DECISION-INTEGRITY.md)
- [`docs/STATISTICAL-SAFETY.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/STATISTICAL-SAFETY.md)
- [`docs/CAPABILITIES.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/CAPABILITIES.md)
- [`docs/PRODUCTION-READINESS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/PRODUCTION-READINESS.md)

## Next step

[Async jobs and resilience](03-async-jobs-and-resilience.md)
