# Connecting MCP clients

[Documentation home](../README.md) · Previous: [Installation and quickstart](02-installation-and-quickstart.md)

## Select a transport

| Transport | Where it runs | Trust model |
|---|---|---|
| `stdio` | Client launches a local process | Trusted local principal |
| `streamable-http` | Client connects to `/mcp` | Use authenticated HTTP for remote access |

Client interfaces and subscription eligibility change independently of the server. Confirm that your host supports the transport, custom server registration and required authentication. The examples below are configuration patterns; no client UI was exercised while assembling this guide.

## Claude Desktop: local stdio

Open the application's MCP server configuration, merge the following `mcpServers` entry into your existing JSON and restart the client. Replace the absolute paths with the output of `command -v uv` and the location of your checkout.

```json
{
  "mcpServers": {
    "pymc-marketing": {
      "command": "/absolute/path/to/uv",
      "args": ["--directory", "/absolute/path/to/pymc-marketing-mcp", "run", "marketing-mcp", "--transport", "stdio"]
    }
  }
}
```

Use the same working directory when you want the demo and the client to share storage. Explicitly set ingest, database and artifact paths when isolation is required. Avoid writing diagnostics to stdout from the server process; that stream carries MCP messages.

## Cursor: local or remote

In an MCP configuration file supported by your Cursor version, use the same `mcpServers` stdio entry. For an HTTP-capable client configuration, provide a URL ending in `/mcp` and the appropriate header using its secret mechanism. Example configuration shape:

```json
{
  "mcpServers": {
    "pymc-marketing": {
      "url": "https://YOUR_APPROVED_HOST/mcp",
      "headers": {"X-API-Key": "REPLACE_USING_CLIENT_SECRET_CONFIGURATION"}
    }
  }
}
```

Do not save a populated configuration to source control. If the client cannot set custom headers, use a supported authentication mechanism or a trusted local client instead of weakening the server.

## ChatGPT: remote custom MCP integration

A cloud-hosted client cannot launch the server from your laptop through stdio or reach your loopback address directly. Use a reachable HTTPS Streamable HTTP endpoint and a client account/workspace that permits custom MCP apps. Check the host's supported authentication options before deployment. The API-key profile is usable only where the host can present an accepted credential; OAuth integration requires verified compatibility and the separate release controls described in this suite. Do not enable anonymous access to work around a connector limitation.

The project's dashboard provides connection snippets for supported developer clients. Treat these as configuration aids; verify the endpoint and credentials independently.

## Verify the connection

1. Initialize the MCP session and list tools. If the client reports filtered tools, inspect the server's active configuration.
2. Call `get_server_instructions` and `get_skill_guidance` for the task at hand.
3. Call `list_datasets` under the intended identity. Confirm the tenant scope; an empty list can be correct.
4. For remote deployments, verify that a missing or invalid credential is denied and another tenant's identifiers are inaccessible.
5. Read structured outputs, including warnings and provenance. If a host cannot read experimental resources, use the documented tool alternatives.

Official client references (check the current client version): [Claude MCP](https://modelcontextprotocol.io/docs/develop/connect-local-servers), [Cursor MCP](https://cursor.com/docs/context/mcp), [OpenAI remote MCP](https://platform.openai.com/docs/guides/tools-remote-mcp).

## Related reading

- [Resources reference](../04-reference/02-resources-reference.md)
- [CLI and environment variables](../04-reference/03-cli-and-env-vars.md)
- [Security and authentication](../05-operations-and-security/01-security-and-auth.md)

## Repository sources

- [`README.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/README.md)
- [`dashboard/README.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/dashboard/README.md)
- [`src/marketing_mcp/cli.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/cli.py)
- [`docs/SECURITY.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/SECURITY.md)

## Next step

[Architecture overview](../02-core-concepts/01-architecture-overview.md)
