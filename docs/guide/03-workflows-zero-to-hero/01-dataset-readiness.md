# Dataset readiness

[Documentation home](../README.md) · Previous: [Async jobs and resilience](../02-core-concepts/03-async-jobs-and-resilience.md)

## Prepare an analytical dataset

An MMM table needs an ordered time axis, a target such as revenue, channel exposures or spend, and relevant controls. For panel data, define dimensions and ensure the date/dimension keys identify rows uniquely. Use a consistent frequency, spend currency, target unit and attribution convention. Keep a record of source exports and transformations.

Example schema (illustrative rows, not sufficient training data):

```csv
date,revenue,search_spend,social_spend,promotion
2026-01-05,12000,1200,800,0
2026-01-12,13500,1250,950,1
2026-01-19,11000,1000,700,0
```

Place a real, reviewed file in the configured ingest directory for local file registration. For a remote client, use supported inline content/base64 or an approved accessible URL. A client-side sandbox path is not a server-side file path. Limit sensitive data and verify retention policy before uploading.

## Register and inspect

In your connected MCP client, send the following arguments to `register_dataset` for a local file in the default ingest directory (adjust for your settings):

```json
{"path":"campaigns.csv"}
```

Alternatively pass `filename` and `content` for a small CSV. Use one source mode at a time. Retain the returned `dataset_id`, fingerprint, format and row count. `list_datasets` can locate datasets under the active principal.

Call `inspect_dataset` with `{"dataset_id":"DATASET_ID"}`. Inspect date range, possible targets/channels/controls, missing periods, findings and semantic role suggestions. For compact responses, inspect `evidence.semantic_contract` and omission metadata. Ask a domain owner about ambiguous columns before selecting roles. Do not infer that a number is spend solely from its column name.

## Transform long-form exports

If the source has one row per date, channel and market, pivot it before MMM fitting. Example `transform_ad_export` arguments:

```json
{
  "dataset_id":"RAW_DATASET_ID",
  "date_column":"date",
  "channel_column":"channel",
  "spend_column":"spend",
  "target_columns":["revenue"],
  "dimension_columns":["market"],
  "frequency":"D"
}
```

Review `channel_aliases` and `merge_normalized_aliases` in the live schema before normalizing channel names. Confirm targets are not multiplied by repeated channel rows, date boundaries are consistent, spend is reconciled and inserted periods are explainable. The transformed dataset has a new identity; continue using its returned ID.

## Validate explicitly

```json
{
  "dataset_id":"DATASET_ID",
  "date_column":"date",
  "target_column":"revenue",
  "channel_columns":["search_spend","social_spend"],
  "control_columns":["promotion"]
}
```

Call `validate_dataset` with the above arguments. For panel data, include `dims` and validate the selected dimensions. Inspect `valid_for_modeling` and all findings. Resolve missing periods, duplicates, invalid numeric values, ambiguous roles and materially insufficient variation where applicable. Do not silently impute an outcome or treat an absent spend observation as zero without evidence.

## Acceptance checklist

Proceed to modeling when the dataset is registered, the fingerprint and units are recorded, chosen columns are confirmed, spend reconciles after transformation and the validation result permits modeling. Keep limitations such as confounded promotions or short time spans visible. Validation is a prerequisite, not proof that a model will be scientifically adequate.

## Related reading

- [Decision safety and gates](../02-core-concepts/02-decision-safety-and-gates.md)
- [MMM end to end](02-mmm-end-to-end.md)
- [Tools reference](../04-reference/01-tools-reference.md)

## Repository sources

- [`src/marketing_mcp/mcp/tools/datasets.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/mcp/tools/datasets.py)
- [`src/marketing_mcp/schemas/models.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/schemas/models.py)
- [`docs/TOOL-CONTRACTS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/TOOL-CONTRACTS.md)

## Next step

[MMM end to end](02-mmm-end-to-end.md)
