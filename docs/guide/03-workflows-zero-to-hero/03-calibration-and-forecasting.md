# Calibration and forecasting

[Documentation home](../README.md) · Previous: [MMM end to end](02-mmm-end-to-end.md)

## Calibrate MMM with lift evidence

A lift experiment can constrain an MMM's channel response. Verify the test design, channel, period, geo, incremental spend/exposure, incremental outcome and uncertainty before calibrating. Align measurement units and treatment definition with the trained dataset. Preserve the original experiment ID and provenance.

Example argument object for `calibrate_mmm` (fictional input values):

```json
{
  "config": {
    "model_id":"PARENT_MODEL_ID",
    "lift_tests":[{"channel":"search_spend","delta_x":10000,"delta_y":16000,"sigma":4000}],
    "experiment_ids":["EXPERIMENT_ID"]
  }
}
```

Calibration creates a child model. Compare parent/child evidence, verify fingerprints and lineage, and run `diagnose_mmm` on the child before using its iROAS, predictions or optimization. The example does not establish experimental validity or causal identification.

## Forecast an approved MMM

Use `predict_mmm` with the approved model ID, future period records matching trained columns and dimensions, and an interval probability. Example shape for the two-channel model:

```json
{
  "config": {
    "model_id":"MODEL_ID",
    "future_periods":[{"date":"2026-12-07","search_spend":1500,"social_spend":1000,"promotion":0}],
    "hdi_prob":0.90,
    "include_last_observations":true
  }
}
```

The actual date must follow the model's training data at its correct frequency. Review whether historical observations are included for carryover. Do not compare a conditional media forecast with an unconditional forecast without stating the assumed spend and controls.

## Bass diffusion

Use Bass diffusion to model adoption over time, when the outcome represents new adopters or an appropriate sales-count proxy. The model estimates innovation (`p`), imitation (`q`) and market potential (`m`). Register appropriate per-period adoption data before fitting.

Call `fit_bass_model` with `config` containing `dataset_id`, `value_col` and, where appropriate, `time_col`. Then call `predict_bass_adoption` with `config` containing `model_id`, `horizon_periods` and `hdi_prob`. Check incremental versus cumulative adoption, observation frequency and uncertainty about market potential. This is a distinct model family; the MMM-specific registry gate does not apply to the Bass prediction.

## Interrupted time series (MVITS)

For an intervention such as a price change or launch, construct a credible treated series and unaffected controls with adequate pre/post periods. Call `analyze_interrupted_time_series` with a `config` object containing `dataset_id`, `date_col`, `treated_col`, `control_cols` and `intervention_date` (ISO date). Review pre-period fit, concurrent interventions and the posterior counterfactual interval. Avoid a causal claim if the design cannot separate the intervention from other changes.

## Choose more measurement when warranted

Use `cross_validate_mmm` for time-ordered out-of-sample evaluation, `evaluate_prior_sensitivity` for alternative priors and `recommend_next_measurement` for possible experiments. A recommendation may be absent if the evidence does not support one experiment in particular. Keep the difference between a forecast, an observed lift estimate and a counterfactual model explicit in the final report.

## Related reading

- [Decision safety and gates](../02-core-concepts/02-decision-safety-and-gates.md)
- [MMM end to end](02-mmm-end-to-end.md)
- [CLV and customer analytics](04-clv-customer-analytics.md)

## Repository sources

- [`src/marketing_mcp/schemas/models.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/schemas/models.py)
- [`docs/TOOL-CONTRACTS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/TOOL-CONTRACTS.md)
- [`docs/DECISION-INTEGRITY.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/DECISION-INTEGRITY.md)

## Next step

[CLV and customer analytics](04-clv-customer-analytics.md)
