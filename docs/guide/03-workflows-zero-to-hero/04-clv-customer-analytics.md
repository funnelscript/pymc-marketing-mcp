# CLV and customer analytics

[Documentation home](../README.md) · Previous: [Calibration and forecasting](03-calibration-and-forecasting.md)

## Prepare customer data

Customer lifetime value (CLV) estimates future customer value over a specified time horizon. Use a consistent observation window and period unit. In repeat-purchase analysis, prepare customer ID, frequency (repeat transactions), recency and customer age/exposure where required by the selected model, commonly `T`. Include monetary value for value modeling. Review refunds, currency conversion, zero-repeat customers, censoring and inconsistent customer identifiers. Use pseudonymous identifiers when possible.

Illustrative schema:

```csv
customer_id,frequency,recency,T,monetary_value
c001,3,8,12,42.50
c002,1,4,12,20.00
c003,5,11,12,60.00
```

These three rows illustrate columns only. They cannot support meaningful model fitting. Register a representative, privacy-reviewed dataset.

## Purchase frequency: BG/NBD

Call `fit_purchase_model` with the following argument object:

```json
{
  "config":{
    "dataset_id":"RFM_DATASET_ID",
    "customer_id_col":"customer_id",
    "frequency_col":"frequency",
    "recency_col":"recency",
    "model_type":"bg_nbd"
  }
}
```

BG/NBD estimates repeat purchase behavior under its transaction and dropout assumptions. Confirm the observation-period requirements from the selected schema and underlying adapter before fitting. Retain the purchase model ID.

Call `predict_expected_purchases` with `{"config":{"model_id":"PURCHASE_ID","future_t":12,"top_n":100}}`. Call `predict_probability_alive` with the compatible model ID inside `config`. Probability alive is a model estimate, not an observed customer status. Validate performance against a subsequent observation window.

## Contractual churn: shifted beta-geometric

For a cohort/retention workflow, use `fit_purchase_model` with `model_type` set to `shifted_beta_geo` and the required `cohort_col`. Ensure the data represents the appropriate cohort retention/churn process. Do not substitute a purchase frequency prediction when the fitted model family does not support it. Use model-compatible retention outputs and inspect the returned evidence.

## Monetary value: Gamma-Gamma

Call `fit_value_model` with:

```json
{"config":{"dataset_id":"VALUE_DATASET_ID","customer_id_col":"customer_id","frequency_col":"frequency","monetary_value_col":"monetary_value","model_type":"gamma_gamma"}}
```

Check the family assumptions, positive transaction amounts and eligible repeat-purchase population. Use `predict_expected_spend` with the returned value-model ID. This estimates average transaction value, not total future customer revenue.

## Combine compatible models

Call `estimate_customer_lifetime_value`:

```json
{"config":{"purchase_model_id":"PURCHASE_ID","value_model_id":"VALUE_ID","future_t":12,"discount_rate":0.01,"top_n":100}}
```

Here the discount rate is per period, and the horizon is expressed in compatible periods. Verify currency, observation window, customer population, data lineage and model family compatibility. Record uncertainty and the model's value definition; revenue CLV is not contribution margin unless the inputs and method represent margin.

Call `get_churn_risk_cohorts` with `model_id` and, if desired, `threshold_p_alive` (default 0.3). A risk threshold is a segmentation choice; validate it against retention outcomes before targeting customers.

The deprecated `fit_clv_model` and `predict_customer_clv` wrappers remain for compatibility. Use the explicit model-specific tools for new integrations. The MMM decision gate is not a CLV validation mechanism; evaluate CLV model fit and applicability independently.

## Related reading

- [Dataset readiness](01-dataset-readiness.md)
- [Visualization and artifacts](05-visualization-and-artifacts.md)
- [Tools reference](../04-reference/01-tools-reference.md)

## Repository sources

- [`src/marketing_mcp/schemas/models.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/schemas/models.py)
- [`src/marketing_mcp/mcp/tools/clv.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/mcp/tools/clv.py)
- [`docs/TOOL-CONTRACTS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/TOOL-CONTRACTS.md)
- [`docs/CAPABILITIES.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/CAPABILITIES.md)

## Next step

[Visualization and artifacts](05-visualization-and-artifacts.md)
