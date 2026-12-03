# Installation and quickstart

[Documentation home](../README.md) · Previous: [What is PyMC Marketing MCP?](01-what-is-pymc-marketing-mcp.md)

## Requirements

Use Python 3.12 or 3.13, Git and [uv](https://docs.astral.sh/uv/). Use a writable local workspace. Start with synthetic data and trusted local stdio; remote authentication and deployment are covered separately.

## Install the pinned checkout

```bash
git clone https://github.com/funnelscript/pymc-marketing-mcp.git
cd pymc-marketing-mcp
git checkout --detach 6e8fcfa
uv sync --frozen --extra dev
uv run marketing-mcp --version
```

Confirm that the reported version is `0.4.0` and that `git rev-parse --short HEAD` identifies the intended commit. A detached checkout is suitable for reading and trying a release; create a branch before contributing.

## Run the synthetic demonstration

```bash
uv run marketing-mcp-demo --fast
```

The demo exercises a synthetic analytical workflow. Inspect its output and any diagnostic findings. A fast sampler configuration is useful for a demonstration; it is not evidence of decision suitability on business data. Do not reuse synthetic outputs as real marketing estimates.

## Launch a local server

```bash
uv run marketing-mcp --transport stdio
```

A stdio server exchanges protocol messages with its parent process. Configure the client to launch it as shown in the [client guide](03-connecting-mcp-clients.md); do not type MCP requests into an interactive terminal.

Alternatively, use loopback HTTP:

```bash
uv run marketing-mcp --transport streamable-http --host 127.0.0.1 --port 8000
```

From another terminal:

```bash
curl --fail http://127.0.0.1:8000/health/live
curl --fail http://127.0.0.1:8000/health/ready
curl --fail http://127.0.0.1:8000/health
```

Use `http://127.0.0.1:8000/mcp` as the MCP endpoint. Health responses verify different aspects of the service; they do not verify authorization, statistical correctness or release approval. Do not bind unauthenticated HTTP to a public address.

## Complete a first tool call

Connect a client, list tools, call `get_server_instructions` and ask it to show the input schema of `register_dataset`. Continue with the dataset walkthrough. Use a dedicated working directory for each local experiment, because the default database and artifact paths are relative to the process working directory.

If installation fails, confirm the interpreter version and lockfile consistency before changing dependencies. Keep the checkout and error output for investigation.

## Related reading

- [Connecting MCP clients](03-connecting-mcp-clients.md)
- [CLI and environment variables](../04-reference/03-cli-and-env-vars.md)
- [Troubleshooting and FAQ](../05-operations-and-security/03-troubleshooting-and-faq.md)

## Repository sources

- [`README.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/README.md)
- [`pyproject.toml`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/pyproject.toml)
- [`src/marketing_mcp/cli.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/cli.py)
- [`src/marketing_mcp/config.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/config.py)

## Next step

[Connecting MCP clients](03-connecting-mcp-clients.md)
