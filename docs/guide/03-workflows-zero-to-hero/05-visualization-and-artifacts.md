# Visualization and artifacts

[Documentation home](../README.md) · Previous: [CLV and customer analytics](04-clv-customer-analytics.md)

## Posterior evidence

Use `get_posterior_plots` after fitting to obtain model plots as artifacts. Discover the typed input schema and select supported plot types and format. The contract reports format, MIME type, size, SHA-256 and an authorized resource URI; persisted outputs may include an artifact URI. PNG and SVG are supported. Inline base64 is optional and can be omitted under the response budget (`PLOT_INLINE_OMITTED`).

Use trace and predictive plots to investigate sampling and model fit. Use numerical tool output for quantitative claims rather than estimating values visually from a chart. Keep the model's decision state attached to the visualization.

## Interactive visualization specs

`create_viz_spec` validates a declarative `DashboardSpec` containing `version`, `figures`, `state` and `layout`. Inspect the live schema to determine allowed figure and field types. Use server-owned identifiers for inputs. The result includes a tenant-scoped handle (`viz:<n>`), a bounded encoded specification and a compact preview.

- `query_viz_spec` evaluates a handle or encoded spec using viewport and filter state. `cross_filter_mode` supports `update` or `overlay`; `record_state=true` persists a new handle revision.
- `read_viz_state` reports active viewport, selections, revision and filtered slice counts without returning all raw dataset rows.
- LTTB (Largest Triangle Three Buckets) downsampling and sparklines summarize display data. Use full evidence for statistical calculations.

Treat revision changes as explicit state updates. On a stale handle, recover its state or create a new spec rather than silently presenting old selections as current.

## Export and verify

Call `export_artifact_to_sandbox` using its discovered schema and an authorized artifact identifier. The inventory describes staging model/dataset artifacts up to 1 GB; runtime configuration and client transport may impose tighter limits. Use the returned export mechanism and respect expiry. Verify checksums and MIME type before importing artifacts into another process. Avoid putting download tokens into logs.

An experimental resource URI is not necessarily a downloadable file URL. Use the client resource interface where available or the approved export tool. Do not access an artifact using a guessed filesystem path.

## Cleanup

Run `cleanup_server_storage` with `dry_run=true` and review candidates. Referenced models, plots, checkpoints and active export leases must be preserved. Shared SQL currently supports dry runs only for this operation until concurrent publication is coordinated. Destructive SQLite cleanup requires an isolated or quiescent writer workload. Keep backups and confirm retention policy before deleting data.

For repeatable analysis, retain the model ID, input fingerprint, visualization parameters/revision and artifact checksum with the final report.

## Related reading

- [Decision safety and gates](../02-core-concepts/02-decision-safety-and-gates.md)
- [Resources reference](../04-reference/02-resources-reference.md)
- [Cloud Run deployment](../05-operations-and-security/02-cloud-run-deployment.md)
- [Rust accelerator](../06-contributing/02-rust-accelerator.md)

## Repository sources

- [`docs/TOOL-CONTRACTS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/TOOL-CONTRACTS.md)
- [`docs/CAPABILITIES.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/CAPABILITIES.md)
- [`docs/OPERATIONS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/OPERATIONS.md)

## Next step

[Tools reference](../04-reference/01-tools-reference.md)
