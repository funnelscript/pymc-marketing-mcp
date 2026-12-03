# Tools reference

[Documentation home](../README.md) · Previous: [Visualization and artifacts](../03-workflows-zero-to-hero/05-visualization-and-artifacts.md)

The pinned generated inventory contains 60 tools: 58 stable and 2 deprecated. Status means the registry references executable evidence; it does not certify the deployment or imply every input is scientifically valid. The decision-gate flag denotes direct MMM decision gating in the registry. Job submissions remain subject to the corresponding underlying service policy.

Use MCP `tools/list` to obtain the active input schemas. Runtime filters, scope and transport can restrict available operations. For exact argument definitions use the server's current schema and the pinned [typed models](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/schemas/models.py). The tables below describe all registry entries; they are not a substitute for argument validation.

## Artifacts

| Tool | Status | Decision gate | Contract summary |
|---|---|---|---|
| `cleanup_server_storage` | stable | not enforced | Collect expired or unreferenced storage; inspect a dry run first. |
| `export_artifact_to_sandbox` | stable | not enforced | Stage an authorized model or dataset artifact for client retrieval. |

## Clv

| Tool | Status | Decision gate | Contract summary |
|---|---|---|---|
| `estimate_customer_lifetime_value` | stable | not enforced | Combine compatible purchase and monetary-value models for discounted CLV. |
| `fit_clv_model` | deprecated | not enforced | Legacy CLV fitting wrapper; migrate to model-specific tools. |
| `fit_purchase_model` | stable | not enforced | Fit BG/NBD or shifted beta-geometric purchase/churn model. |
| `fit_value_model` | stable | not enforced | Fit Gamma-Gamma transaction value model. |
| `get_churn_risk_cohorts` | stable | not enforced | Group customers by modeled churn risk. |
| `predict_customer_clv` | deprecated | not enforced | Legacy customer prediction wrapper; migrate to explicit predictions. |
| `predict_expected_purchases` | stable | not enforced | Forecast repeat-purchase counts. |
| `predict_expected_spend` | stable | not enforced | Estimate expected monetary value per transaction. |
| `predict_probability_alive` | stable | not enforced | Estimate model-compatible retention/probability alive. |

## Datasets

| Tool | Status | Decision gate | Contract summary |
|---|---|---|---|
| `inspect_dataset` | stable | not enforced | Inspect schema, time range, roles and findings. |
| `list_datasets` | stable | not enforced | List visible registered datasets; shared inbox enumeration is local only. |
| `register_dataset` | stable | not enforced | Register and fingerprint allowed input data. |
| `transform_ad_export` | stable | not enforced | Pivot and reconcile long-form ad exports. |
| `validate_dataset` | stable | not enforced | Check modeling roles, calendar, dimensions and quality. |

## Decisions

| Tool | Status | Decision gate | Contract summary |
|---|---|---|---|
| `get_channel_contributions` | stable | not enforced | Report descriptive posterior contributions. |
| `get_incremental_roas` | stable | required | Report total and marginal incremental ROAS with uncertainty. |
| `get_response_curves` | stable | not enforced | Report modeled channel saturation curves. |
| `optimize_budget` | stable | required | Allocate a fixed budget subject to explicit constraints. |
| `optimize_flighting` | stable | required | Evaluate a constrained weekly allocation schedule. |
| `predict_bass_adoption` | stable | not enforced | Forecast incremental and cumulative adoption from a Bass model. |
| `predict_mmm` | stable | required | Generate conditional future MMM predictions. |
| `recommend_next_measurement` | stable | not enforced | Suggest evidence-gathering work where warranted. |
| `simulate_budget` | stable | required | Evaluate a caller-specified counterfactual spend scenario. |

## Diagnostics

| Tool | Status | Decision gate | Contract summary |
|---|---|---|---|
| `diagnose_mmm` | stable | not enforced | Persist the sampler/predictive decision state. |

## Insights

| Tool | Status | Decision gate | Contract summary |
|---|---|---|---|
| `get_agent_insights` | stable | not enforced | Retrieve recorded insights by model, dataset, category or tag. |
| `record_agent_insight` | stable | not enforced | Persist a structured observation, finding or decision. |

## Jobs

| Tool | Status | Decision gate | Contract summary |
|---|---|---|---|
| `cancel_job` | stable | not enforced | Request cancellation of a queued or running job. |
| `get_job_status` | stable | not enforced | Read persisted job status, result or error. |
| `list_jobs` | stable | not enforced | List recent jobs visible to the current tenant. |
| `poll_job_progress` | stable | not enforced | Wait for bounded progress or heartbeat. |
| `recover_execution_state` | stable | not enforced | Recover state or checkpoints using a job ID or key. |
| `resume_job` | stable | not enforced | Resume eligible job from persisted state. |
| `submit_budget_optimization_job` | stable | not enforced | Queue budget allocation. |
| `submit_cross_validate_mmm_job` | stable | not enforced | Queue time-slice cross-validation. |
| `submit_fit_mmm_job` | stable | not enforced | Queue MMM fitting. |
| `submit_flighting_optimization_job` | stable | not enforced | Queue flighting optimization. |
| `submit_prior_sensitivity_job` | stable | not enforced | Queue prior sensitivity evaluation. |
| `submit_transform_ad_export_job` | stable | not enforced | Queue transformation and reconciliation. |

## Modeling

| Tool | Status | Decision gate | Contract summary |
|---|---|---|---|
| `analyze_interrupted_time_series` | stable | not enforced | Estimate MVITS counterfactual/intervention impact. |
| `archive_model` | stable | not enforced | Archive a model while retaining artifact and lineage. |
| `calibrate_mmm` | stable | not enforced | Create a child model using lift evidence. |
| `compare_models` | stable | not enforced | Compare compatible stored model records. |
| `cross_validate_mmm` | stable | not enforced | Evaluate out-of-sample predictions over time slices. |
| `evaluate_prior_sensitivity` | stable | not enforced | Compare findings under alternative priors. |
| `fit_bass_model` | stable | not enforced | Fit a Bayesian diffusion model. |
| `fit_mmm` | stable | not enforced | Fit a typed Bayesian MMM. |
| `get_model_status` | stable | not enforced | Read model state, configuration and diagnostic summary. |
| `select_best_model` | stable | not enforced | Rank compatible models using information criteria and weights. |

## Plots

| Tool | Status | Decision gate | Contract summary |
|---|---|---|---|
| `create_viz_spec` | stable | not enforced | Create a validated declarative visualization handle. |
| `get_posterior_plots` | stable | not enforced | Generate posterior plot artifacts. |
| `query_viz_spec` | stable | not enforced | Evaluate a visualization under updated interaction state. |
| `read_viz_state` | stable | not enforced | Read viewport, filters, revision and slice counts. |

## Skills

| Tool | Status | Decision gate | Contract summary |
|---|---|---|---|
| `discover_tools` | stable | not enforced | Search tools available under active filters. |
| `get_server_config` | stable | not enforced | Inspect active configuration and operating limits. |
| `get_server_instructions` | stable | not enforced | Read active operating instructions. |
| `get_skill_guidance` | stable | not enforced | Route a task or fetch guidance/reference. |
| `get_skill_workflow_map` | stable | not enforced | Read workflow prerequisites and gates. |
| `list_agentic_skills` | stable | not enforced | List registered scientific skills. |

## Calling conventions

A tool may accept flat arguments (`diagnose_mmm`, `validate_dataset`) or a typed `config` object (`fit_mmm`, `optimize_budget`). The cross-validation and prior-sensitivity job submitters use an `input` object rather than `config`. Never infer the parameter name from a related tool. Successful envelopes include `summary`, `evidence`, `warnings`, `provenance` and `next_actions`. Inspect errors before reading result fields.

Some descriptions in the pinned `TOOL-CONTRACTS.md` still call `select_best_model`, `archive_model`, `get_response_curves`, `recommend_next_measurement` and `get_churn_risk_cohorts` experimental. The registry and generated inventory mark these stable, so this reference follows those canonical sources. Their domain and production limitations still apply.

For machine-assisted discovery, start with `get_server_instructions`, `get_server_config`, `discover_tools` and `get_skill_guidance`. Preserve the live schema in integration tests and compare it against the pinned inventory during upgrades.

## Related reading

- [Decision safety and gates](../02-core-concepts/02-decision-safety-and-gates.md)
- [Resources reference](02-resources-reference.md)
- [Agent skill pack](04-agent-skill-pack.md)
- [Development setup and testing](../06-contributing/01-dev-setup-and-testing.md)

## Repository sources

- [`src/marketing_mcp/capabilities.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/capabilities.py)
- [`docs/CAPABILITIES.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/CAPABILITIES.md)
- [`docs/TOOL-CONTRACTS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/TOOL-CONTRACTS.md)
- [`src/marketing_mcp/schemas/models.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/schemas/models.py)

## Next step

[Resources reference](02-resources-reference.md)
