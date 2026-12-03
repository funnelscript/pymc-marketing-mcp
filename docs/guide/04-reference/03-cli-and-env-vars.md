# CLI and environment variables

[Documentation home](../README.md) · Previous: [Resources reference](02-resources-reference.md)

## Executables

| Command | Responsibility |
|---|---|
| `marketing-mcp` | MCP server (stdio or Streamable HTTP) and error lookup |
| `marketing-mcp-demo` | Synthetic analytical demonstration |
| `marketing-mcp-auth` | Local credential utilities: `generate-api-key`, `mint-jwt`, `verify` |
| `marketing-mcp-worker` | Standalone job worker loop |

Run `uv run <command> --help` for the installed version. Do not publish raw output from credential commands. The local auth utilities do not replace the portal's backend-managed credential lifecycle or external OAuth provider qualification.

## Server arguments

| Argument | Accepted input or behavior |
|---|---|
| `--transport` | `stdio` or `streamable-http` |
| `--host` / `--port` | HTTP bind address and port; set explicitly for local testing |
| `--api-key` | Key material; prefer secret injection through environment |
| `--read-only` | Restrict exposed/allowed tools to read-only operations |
| `--toolsets` / `--exclude-toolsets` | Comma-separated domains |
| `--tools` / `--exclude-tools` | Comma-separated tool names |
| `--modes` | Comma-separated operating modes |
| `--version` | Print version and exit |
| `--lookup-error` or `lookup-error ERROR_ID` | Look up an error record in the in-memory registry (not a durable cross-process lookup) |

The CLI's HTTP fallback host/port are `0.0.0.0` and `8080`; the settings model's defaults differ. Use `--host 127.0.0.1 --port 8000` for local HTTP. The configured security posture can refuse an unsafe bind. `HOST` and `PORT` also affect CLI resolution.

## Environment variables

All names below are read by pinned settings, CLI, accelerator or deployment code. Defaults are settings-model values unless otherwise stated. Check the live configuration and `--help` when a launcher overrides them.

| Variable | Default / purpose |
|---|---|
| `MARKETING_MCP_TRANSPORT` | `stdio` |
| `MARKETING_MCP_HOST` | Settings `127.0.0.1`; CLI fallback differs |
| `MARKETING_MCP_PORT` | Settings `8000`; CLI fallback differs |
| `MARKETING_MCP_DATA_DIR` | `data` |
| `MARKETING_MCP_INGEST_DIR` | `inbox` |
| `MARKETING_MCP_ARTIFACT_DIR` | `artifacts` |
| `MARKETING_MCP_METADATA_DB` | `metadata.db` |
| `MARKETING_MCP_METADATA_SNAPSHOT` | Unset; optional snapshot path |
| `MARKETING_MCP_SNAPSHOT_INTERVAL_SECONDS` | `300` seconds |
| `MARKETING_MCP_MAX_DATASET_MB` | `100` |
| `MARKETING_MCP_LOG_LEVEL` | `INFO` |
| `MARKETING_MCP_SECURITY_PROFILE` | Explicit `stdio-local`, `http-private-api-key` or `http-production-oauth` |
| `MARKETING_MCP_AUTH_ENABLED` | Auth configuration switch |
| `MARKETING_MCP_API_KEY` | Secret or comma-separated keys; never commit |
| `MARKETING_MCP_JWT_SECRET` | Local JWT secret material |
| `MARKETING_MCP_JWT_ISSUER` | `pymc-marketing-mcp` |
| `MARKETING_MCP_JWT_AUDIENCE` | `mcp-clients` |
| `MARKETING_MCP_TOKEN_SECRET` | Artifact/download signing secret in deployment |
| `MARKETING_MCP_OAUTH_ISSUER` | Required issuer for production OAuth profile |
| `MARKETING_MCP_OAUTH_AUDIENCE` | Required audience for production OAuth profile |
| `MARKETING_MCP_OAUTH_JWKS_URL` | Verification key discovery URL |
| `MARKETING_MCP_OAUTH_REQUIRED_SCOPES` | `marketing:read` |
| `MARKETING_MCP_OAUTH_ALGORITHMS` | `RS256` |
| `MARKETING_MCP_OAUTH_TENANT_CLAIM` | `tenant_id` |
| `MARKETING_MCP_OAUTH_REQUIRE_TENANT` | `true` |
| `MARKETING_MCP_ALLOW_ANONYMOUS_HTTP` | Explicit unsafe beta override; synthetic demos only |
| `MARKETING_MCP_RATE_LIMIT_PER_MINUTE` | `120`; positive integer |
| `MARKETING_MCP_JOB_EXECUTION_MODE` | `in-process` normally; OAuth uses `enqueue-only` |
| `MARKETING_MCP_PERSISTENCE_BACKEND` | `sqlite` or `shared-sql` (settings default `sqlite`) |
| `MARKETING_MCP_SHARED_SQL_URL` | Required for shared SQL; invalid with SQLite |
| `MARKETING_MCP_READ_ONLY` | Enable read-only tool filter |
| `MARKETING_MCP_TOOLSETS` / `MARKETING_MCP_EXCLUDE_TOOLSETS` | Domain filters |
| `MARKETING_MCP_TOOLS` / `MARKETING_MCP_EXCLUDE_TOOLS` | Tool-name filters |
| `MARKETING_MCP_MODES` | Operating-mode filter |
| `MARKETING_MCP_DISABLE_RUST` | Disable native module at process startup |
| `MARKETING_MCP_GATEWAY_URL` | `http://127.0.0.1:8080` |
| `MARKETING_MCP_ORGANIZATION_ID` | Optional platform organization identifier |
| `MARKETING_MCP_PRINCIPAL_ID` | Optional platform principal identifier |
| `MARKETING_MCP_PRINCIPAL_ROLE` | `analyst` |
| `MARKETING_MCP_PLATFORM_CLIENT_ENABLED` | `false`; platform-client switch |

## Example: private loopback HTTP

Set the API key in a secret-managed environment first; the following command does not generate or reveal it.

```bash
export MARKETING_MCP_SECURITY_PROFILE=http-private-api-key
uv run marketing-mcp --transport streamable-http --host 127.0.0.1 --port 8000
```

For a supported remote topology, explicitly set SQLite, a local database path and a durable snapshot path. Do not copy the development environment into public deployment without the [security guide](../05-operations-and-security/01-security-and-auth.md).

## Related reading

- [Connecting MCP clients](../01-getting-started/03-connecting-mcp-clients.md)
- [Async jobs and resilience](../02-core-concepts/03-async-jobs-and-resilience.md)
- [Security and authentication](../05-operations-and-security/01-security-and-auth.md)
- [Cloud Run deployment](../05-operations-and-security/02-cloud-run-deployment.md)

## Repository sources

- [`pyproject.toml`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/pyproject.toml)
- [`src/marketing_mcp/config.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/config.py)
- [`src/marketing_mcp/cli.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/cli.py)
- [`src/marketing_mcp/auth_cli.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/auth_cli.py)
- [`src/marketing_mcp/jobs/worker_cli.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/jobs/worker_cli.py)
- [`src/marketing_mcp/accelerators/__init__.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/accelerators/__init__.py)
- [`scripts/deploy_cloud_run.sh`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/scripts/deploy_cloud_run.sh)

## Next step

[Agent skill pack](04-agent-skill-pack.md)
