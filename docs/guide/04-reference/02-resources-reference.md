# Resources reference

[Documentation home](../README.md) · Previous: [Tools reference](01-tools-reference.md)

All 16 resources at the pinned commit are **experimental**. Do not describe them as stable endpoints. MCP resources are read through the resource API; `marketing://` URIs are identifiers, not HTTP download URLs.

| URI | Discovery | Status | Purpose |
|---|---|---|---|
| `marketing://clv/{model_id}` | template | experimental | CLV model record and configuration |
| `marketing://datasets/{dataset_id}` | template | experimental | Registered metadata and fingerprint |
| `marketing://models/{model_id}/diagnostics` | template | experimental | Persisted diagnostics and decision state |
| `marketing://models/{model_id}` | template | experimental | Model record, configuration and provenance |
| `marketing://models/{model_id}/lineage` | template | experimental | Direct record and parent model ID; not full traversed ancestry |
| `marketing://models/{model_id}/plots/{plot_type}` | template | experimental | Rendered posterior plot |
| `marketing://skills` | static | experimental | Scientific workflow catalog |
| `marketing://skills/decision-gates` | static | experimental | Registry-derived decision-gated tool map |
| `marketing://skills/references/agent-operating-protocol` | static | experimental | Agent operating protocol |
| `marketing://skills/references/marketing-decision-playbook` | static | experimental | Marketing question and workflow guidance |
| `marketing://skills/references/scientific-answer-contract` | static | experimental | Scientific answer and uncertainty contract |
| `marketing://skills/references/scientific-source-ledger` | static | experimental | Versioned scientific source ledger |
| `marketing://skills/tool-map` | static | experimental | Tool classification and guidance map |
| `marketing://skills/workflow-map` | static | experimental | Prerequisites, gates, fallback and continuations |
| `marketing://skills/{skill_name}` | template | experimental | Canonical skill Markdown |
| `marketing://skills/{skill_name}/manifest` | template | experimental | Machine-readable skill manifest |

## Discovery and fallback

Use MCP `resources/list` for fixed URIs and `resources/templates/list` for parameterized templates. Substitute server-returned identifiers for placeholders, then use `resources/read`. Authorization applies to the requested object. Do not attempt enumeration across tenants or guess identifiers.

For posterior plots, the unsuffixed legacy plot URI resolves PNG; SVG uses an `.svg` suffix. For clients without resource support, use `inspect_dataset`, `get_model_status`, `diagnose_mmm`, `get_posterior_plots`, `list_agentic_skills`, `get_skill_workflow_map` or `get_skill_guidance` with the appropriate named reference. Not every resource has a one-to-one tool equivalent.

The security implementation includes resource scope and ownership checks, but H2 and remote production evidence are pending. Validate both permitted and denied resource reads under real remote sessions before any broader rollout.

## Related reading

- [Connecting MCP clients](../01-getting-started/03-connecting-mcp-clients.md)
- [Visualization and artifacts](../03-workflows-zero-to-hero/05-visualization-and-artifacts.md)
- [Agent skill pack](04-agent-skill-pack.md)
- [Security and authentication](../05-operations-and-security/01-security-and-auth.md)

## Repository sources

- [`src/marketing_mcp/capabilities.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/capabilities.py)
- [`docs/CAPABILITIES.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/CAPABILITIES.md)
- [`docs/TOOL-CONTRACTS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/TOOL-CONTRACTS.md)
- [`docs/SECURITY.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/SECURITY.md)

## Next step

[CLI and environment variables](03-cli-and-env-vars.md)
