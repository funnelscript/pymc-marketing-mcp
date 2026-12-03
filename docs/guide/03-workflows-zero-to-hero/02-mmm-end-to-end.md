# MMM end to end

[Documentation home](../README.md) · Previous: [Dataset readiness](01-dataset-readiness.md)

## Objective

Estimate how media activity relates to an outcome over time, then evaluate budget decisions only when the model has passed the diagnostic policy. A marketing mix model (MMM) represents delayed effects (adstock), diminishing returns (saturation), baseline and controls with uncertainty over parameters and predictions.

Start with a validated dataset from the [data guide](01-dataset-readiness.md). The following JSON examples are argument objects for the named tools. Replace uppercase IDs with actual returned values. They illustrate a two-channel dataset; results depend on your observations and assumptions.

## 1. Fit the model

Send to `fit_mmm` (or use the same `config` with `submit_fit_mmm_job`):

```json
{
  "config": {
    "dataset_id":"DATASET_ID",
    "date_column":"date",
    "target_column":"revenue",
    "channel_columns":["search_spend","social_spend"],
    "control_columns":["promotion"],
    "adstock":{"type":"geometric","l_max":8,"normalize":true},
    "saturation":{"type":"logistic"},
    "sampler":{"draws":1000,"chains":4,"random_seed":42}
  }
}
```

Choose the lag based on frequency and expected effects. Weekly lag 8 represents eight weeks; daily lag 8 represents eight days. Review alternatives and `channel_priors` where there is evidence for channel-specific priors or transforms. These settings are illustrative starting assumptions, not a validated specification. Retain requested, resolved and effective configuration, dataset fingerprint and package provenance.

## 2. Diagnose and inspect

Call `get_model_status`, then `diagnose_mmm` with `{"model_id":"MODEL_ID"}`. Check `decision_status`, `decision_tools_enabled`, warnings and failures. If rejected, stop before gated calls. Inspect posterior plots, contributions and residual behavior; investigate prior assumptions, model specification and data instead of changing thresholds to get approval.

Consider time-slice `cross_validate_mmm` and `evaluate_prior_sensitivity`. When comparing candidate models, enforce compatible dataset fingerprints and evaluate the selected model's own diagnostics. A predictive ranking is not a causal test.

## 3. Measure response

Call `get_channel_contributions` and `get_response_curves` for descriptive evidence. Once permitted, call `get_incremental_roas` with the model ID. Read total and marginal iROAS separately and preserve the interval and units. A high historical average return does not ensure the next unit of spend has a high expected return.

## 4. Evaluate a requested scenario

Send to `simulate_budget`:

```json
{
  "config": {
    "model_id":"MODEL_ID",
    "planning_periods":8,
    "changes":{"search_spend":{"type":"set_spend","value":12000}}
  }
}
```

Verify the tool's returned baseline, period semantics, spend changes and outcome interval. The numerical inputs are illustrative. Review support and extrapolation before comparing against other scenarios.

## 5. Allocate a fixed budget

Send to `optimize_budget`:

```json
{
  "config": {
    "model_id":"MODEL_ID",
    "budget":100000,
    "planning_periods":8,
    "constraints":{
      "search_spend":{"min":30000,"max":65000},
      "social_spend":{"min":20000,"max":70000}
    }
  }
}
```

Validate the allocation total, each channel bound, response estimates and uncertainty. When dimensions are present, use exact `cell_constraints` selectors rather than ambiguous aggregate bounds. An infeasible allocation is an actionable finding; request revised business constraints explicitly.

## 6. Plan timing

Use `optimize_flighting` when timing matters. The following minimal argument object uses the pinned schema; discover the nested `channel_constraints` schema before adding business bounds.

```json
{"config":{"model_id":"MODEL_ID","total_budget":100000,"planning_weeks":8}}
```
 A flighting plan is a multi-period schedule with carryover, not an independent allocation for each week. Confirm total and period spend, channel bounds, carryover treatment and posterior comparison with the baseline. Long runs can use `submit_flighting_optimization_job`.

## 7. Deliver a decision memo

Record dataset/model IDs, diagnostic status and warnings, analysis horizon, currency, baseline, proposed allocation, predictive uncertainty and extrapolation. State which assumptions would change the recommendation and whether additional lift evidence is warranted. Send recommendations for human review; the MCP does not change live campaigns.

## Related reading

- [Decision safety and gates](../02-core-concepts/02-decision-safety-and-gates.md)
- [Async jobs and resilience](../02-core-concepts/03-async-jobs-and-resilience.md)
- [Calibration and forecasting](03-calibration-and-forecasting.md)
- [Visualization and artifacts](05-visualization-and-artifacts.md)

## Repository sources

- [`src/marketing_mcp/schemas/models.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/schemas/models.py)
- [`src/marketing_mcp/mcp/tools/mmm.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/mcp/tools/mmm.py)
- [`src/marketing_mcp/mcp/tools/decisions.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/mcp/tools/decisions.py)
- [`docs/DECISION-INTEGRITY.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/DECISION-INTEGRITY.md)

## Next step

[Calibration and forecasting](03-calibration-and-forecasting.md)
