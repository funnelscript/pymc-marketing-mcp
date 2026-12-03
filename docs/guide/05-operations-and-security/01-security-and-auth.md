# Security and authentication

[Documentation home](../README.md) · Previous: [Agent skill pack](../04-reference/04-agent-skill-pack.md)

## Select a security posture

| Profile | Intended use | Boundary |
|---|---|---|
| `stdio-local` | Trusted local process | Local principal with broad scopes; no remote tenancy guarantee |
| `http-private-api-key` | Private authenticated HTTP | API key or backend credential authority; supported single-instance use |
| `http-production-oauth` | Intended production OAuth posture | Requires issuer, audience, allowed asymmetric algorithms, tenant mapping and shared SQL; not release-approved |

The public bind guard refuses unauthenticated HTTP. The explicit anonymous beta override gives callers access under a shared ambient context; never use it with sensitive or real customer data.

## Authentication and authorization

Present credentials in HTTP headers only:

```text
Authorization: Bearer TOKEN
X-API-Key: KEY
```

Use the applicable header, not both unless your integration contract requires it. Query-string credentials are rejected. HTTPS is required for remote access; application authentication does not encrypt traffic.

The request middleware authenticates the credential and binds an immutable principal to request context. The tool/resource handler checks scope and object ownership before domain work. Available scopes are `marketing:read`, `marketing:model`, `marketing:decide`, `marketing:clv` and `marketing:admin`. Grant only the necessary scopes. An administrative scope is not an exemption from tenant boundaries in MCP object authorization.

## Credential and portal lifecycle

Issue a key through the backend credential control plane (`/control/credentials`). The server generates a high-entropy key, returns raw material once and stores a salted verifier and prefix. Store the secret in the client's approved secret manager. List metadata without retrieving the raw key; revoke through the authorized credential endpoint when access ends. Test revocation through a real MCP request. Never put secrets in browser persistent storage, URL query parameters, screenshots or logs.

The pinned source includes OAuth and portal HTTP components, along with a Postgres persistence backend. Do not infer that an external identity provider, browser flow, cross-tenant administration or multitenant scale has been qualified merely because implementation exists. Verify issuer, audience, signing keys, scopes and tenant claim mapping in your own controlled environment.

## Negative integration tests before remote use

| Test | Required result |
|---|---|
| No credential / invalid credential | Protected operation denied |
| Revoked backend key | Authentication denied |
| Query-string token | Request rejected |
| Insufficient scope | Authorization denied |
| Other tenant dataset, model, job or resource ID | Authorization denied without leaking object data |
| Rejected MMM and valid decision scope | Decision operation remains blocked |
| Malformed request or unauthorized arbitrary path | Input rejected without exposing internal data |

Use isolated test tenants and synthetic data. Capture redacted request IDs and results. Do not treat a `/health` response as proof of any test above. H1-H3 and G3 require exact-commit evidence; external identity-provider integration and production certificate evidence remain outstanding.

## Related reading

- [Connecting MCP clients](../01-getting-started/03-connecting-mcp-clients.md)
- [Decision safety and gates](../02-core-concepts/02-decision-safety-and-gates.md)
- [CLI and environment variables](../04-reference/03-cli-and-env-vars.md)
- [Cloud Run deployment](02-cloud-run-deployment.md)

## Repository sources

- [`docs/SECURITY.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/SECURITY.md)
- [`src/marketing_mcp/config.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/config.py)
- [`src/marketing_mcp/persistence.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/persistence.py)
- [`src/marketing_mcp/cli.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/cli.py)
- [`docs/PRODUCTION-READINESS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/PRODUCTION-READINESS.md)

## Next step

[Cloud Run deployment](02-cloud-run-deployment.md)
