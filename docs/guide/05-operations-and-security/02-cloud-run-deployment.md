# Cloud Run deployment

[Documentation home](../README.md) · Previous: [Security and authentication](01-security-and-auth.md)

## Supported topology and explicit deployment selection

The readiness contract supports one private API-key instance. SQLite stays on the instance filesystem at `/var/lib/marketing-mcp-local/metadata.db`. Artifacts and the metadata snapshot reside on a durable GCS FUSE mount at `/var/lib/marketing-mcp`. Never open the live SQLite database on an object-store mount.

**Source discrepancy:** the pinned script defaults `MARKETING_MCP_PERSISTENCE_BACKEND` to `shared-sql` and `MAX_INSTANCES` to `2`. If the database URL secret is present, those defaults select shared SQL. The readiness document and operations runbook still describe only the single-instance SQLite topology as supported. Set both variables explicitly. Do not treat script defaults as production approval.

## Prerequisites

Use an approved Google Cloud project with billing, authenticated `gcloud`, IAM permissions for the deployment operations, Cloud Build, Artifact Registry, Secret Manager, Cloud Storage and Cloud Run. Review the script before executing; it creates or configures cloud resources and may incur costs. Review service-account permissions with the project owner. Use a separate staging project and synthetic data for qualification.

From the pinned repository checkout:

```bash
export GCP_PROJECT_ID=YOUR_APPROVED_PROJECT
export GCP_REGION=YOUR_REGION
export MARKETING_MCP_PERSISTENCE_BACKEND=sqlite
export MAX_INSTANCES=1
export MIN_INSTANCES=1
./scripts/deploy_cloud_run.sh --secure
```

The secure script provisions a versioned bucket, container repository and Secret Manager material, and deploys Streamable HTTP. `MIN_INSTANCES=1` keeps a warm instance and incurs ongoing resource cost; it does not guarantee that long jobs survive instance replacement. `scripts/fast_deploy.sh` is a compatibility entry point that forwards its arguments to `deploy_cloud_run.sh`; prefer the primary deployment script.

Confirm the deployed revision's actual settings, image identity, mount, secret references, authentication and scaling before allowing users. Cloud Run ingress IAM and application-level MCP auth are distinct; the script allows unauthenticated Cloud Run ingress, while the application must enforce the private API key. Restrict access further where your deployment/client supports it.

## Verify deployment

- Confirm max instances is one and avoid overlapping writers during revision changes.
- Check `/health/live`, `/health/ready` and `/health`; verify package version and engine information.
- Initialize an authenticated real MCP session at `/mcp`, discover tools and perform a synthetic read/write workflow.
- Verify denied unauthenticated access and tenant/scope isolation where applicable.
- Record image digest, source commit, dependency identity, and redacted test results.

## Durability and recovery

`MARKETING_MCP_METADATA_SNAPSHOT` defaults in the image to `/var/lib/marketing-mcp/state/metadata.db`; the interval defaults to 300 seconds. A consistent snapshot is written periodically and on graceful shutdown. A hard crash can lose metadata changes since the last successful snapshot. The job recovery API cannot restore records that were never snapshotted. Monitor snapshot failures, versioned bucket generations and artifact consistency.

For restore, quiesce writers, identify a known-good snapshot generation, preserve the current generation, restore the selected generation and start a fresh instance with no stale local database. The startup restore checks SQLite integrity. Validate readiness, metadata, job state and referenced artifacts before reopening access. Do not copy a live SQLite file from an active writer as a backup strategy.

## Shared SQL and OAuth boundary

The `shared-sql` backend uses `PostgresPersistenceBackend` with `MARKETING_MCP_SHARED_SQL_URL`. It does not fall back silently. The production OAuth profile rejects SQLite and requires shared SQL. The deploy script supports a database URL secret and optional portal configuration, but that path is not qualified by the pinned readiness contract. Before any multi-instance rollout, demonstrate distributed leases and fencing, concurrency-safe artifact publication, shared storage integrity, backup/restore, external OAuth integration and exact-commit release evidence. Destructive artifact GC under shared SQL is explicitly unavailable.

## Local Docker alternative

The runbook supports a single host using `docker compose up -d --build` with API-key and token secrets supplied in the environment. The compose service binds to loopback port 8080. Review the actual compose configuration, set up TLS before remote exposure, and use the same one-writer and backup rules.

## Related reading

- [Decision safety and gates](../02-core-concepts/02-decision-safety-and-gates.md)
- [Async jobs and resilience](../02-core-concepts/03-async-jobs-and-resilience.md)
- [CLI and environment variables](../04-reference/03-cli-and-env-vars.md)
- [Security and authentication](01-security-and-auth.md)
- [Troubleshooting and FAQ](03-troubleshooting-and-faq.md)

## Repository sources

- [`scripts/fast_deploy.sh`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/scripts/fast_deploy.sh)
- [`scripts/deploy_cloud_run.sh`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/scripts/deploy_cloud_run.sh)
- [`Dockerfile`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/Dockerfile)
- [`docs/DEPLOYMENT-GCP.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/DEPLOYMENT-GCP.md)
- [`docs/OPERATIONS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/OPERATIONS.md)
- [`docs/PRODUCTION-READINESS.md`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/docs/PRODUCTION-READINESS.md)
- [`src/marketing_mcp/persistence.py`](https://github.com/funnelscript/pymc-marketing-mcp/blob/6e8fcfa/src/marketing_mcp/persistence.py)

## Next step

[Troubleshooting and FAQ](03-troubleshooting-and-faq.md)
