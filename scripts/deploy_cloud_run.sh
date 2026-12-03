#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# PyMC Marketing MCP - Google Cloud Run deployment (single instance)
#
#   scripts/deploy_cloud_run.sh            # API-key protected (default)
#   scripts/deploy_cloud_run.sh --beta     # anonymous, for throwaway demos only
#
# Topology: one Cloud Run instance, SQLite on instance disk snapshotted into a GCS
# bucket mounted at /var/lib/marketing-mcp, secrets from Secret Manager.
# max-instances stays at 1: the SQLite snapshot supports exactly one writer.
# ==============================================================================

if [ -f ".env" ]; then
    set -a
    # shellcheck disable=SC1091
    source .env
    set +a
fi

MODE="secure"
case "${1:-}" in
    --beta|beta) MODE="beta" ;;
    ""|--secure|secure) MODE="secure" ;;
    *) echo "usage: $0 [--secure|--beta]" >&2; exit 64 ;;
esac

if ! command -v gcloud >/dev/null 2>&1; then
    echo "ERROR: gcloud CLI is required (https://cloud.google.com/sdk/docs/install)" >&2
    exit 1
fi

PROJECT_ID="${GCP_PROJECT_ID:-$(gcloud config get-value project 2>/dev/null || echo '')}"
if [ -z "${PROJECT_ID}" ]; then
    echo "ERROR: set GCP_PROJECT_ID or run 'gcloud config set project <PROJECT_ID>'" >&2
    exit 1
fi
# Every gcloud call below targets this project, whatever the active gcloud config says.
export CLOUDSDK_CORE_PROJECT="${PROJECT_ID}"
REGION="${GCP_REGION:-us-central1}"
SERVICE_NAME="${GCP_SERVICE_NAME:-pymc-marketing-mcp}"
REPO_NAME="${GCP_REPO_NAME:-mcp-servers}"
BUCKET_NAME="${GCS_BUCKET_NAME:-${PROJECT_ID}-pymc-mcp-artifacts}"
MIN_INSTANCES="${MIN_INSTANCES:-0}"
APP_VERSION="${APP_VERSION:-$(python3 -c 'import marketing_mcp; print(marketing_mcp.__version__)' 2>/dev/null || echo 'unknown')}"
GIT_SHA="${GIT_SHA:-$(git rev-parse --short=12 HEAD 2>/dev/null || echo 'unknown')}"
IMAGE_TAG="${IMAGE_TAG:-${APP_VERSION}-g${GIT_SHA}}"
IMAGE_URI="${REGION}-docker.pkg.dev/${PROJECT_ID}/${REPO_NAME}/${SERVICE_NAME}:${IMAGE_TAG}"
API_KEY_SECRET="${SERVICE_NAME}-api-key"
TOKEN_SECRET="${SERVICE_NAME}-token-secret"
DATABASE_URL_SECRET="${SERVICE_NAME}-database-url"
PERSISTENCE_BACKEND="${MARKETING_MCP_PERSISTENCE_BACKEND:-shared-sql}"
MAX_INSTANCES="${MAX_INSTANCES:-2}"

echo "Project ${PROJECT_ID} | region ${REGION} | service ${SERVICE_NAME} | mode ${MODE}"
echo "Image   ${IMAGE_URI}"
echo "Bucket  gs://${BUCKET_NAME}"

gcloud services enable run.googleapis.com artifactregistry.googleapis.com \
    cloudbuild.googleapis.com storage.googleapis.com secretmanager.googleapis.com >/dev/null

if ! gcloud artifacts repositories describe "${REPO_NAME}" --location="${REGION}" >/dev/null 2>&1; then
    gcloud artifacts repositories create "${REPO_NAME}" --repository-format=docker \
        --location="${REGION}" --description="PyMC Marketing MCP images" >/dev/null
fi

if ! gcloud storage buckets describe "gs://${BUCKET_NAME}" >/dev/null 2>&1; then
    gcloud storage buckets create "gs://${BUCKET_NAME}" --location="${REGION}" \
        --uniform-bucket-level-access >/dev/null
fi
# Object versioning keeps earlier metadata snapshots recoverable after a bad write.
gcloud storage buckets update "gs://${BUCKET_NAME}" --versioning >/dev/null

PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)')"
RUNTIME_SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"

# Create a secret with a random value once; later deploys reuse it.
ensure_secret() {
    local name="$1"
    if ! gcloud secrets describe "${name}" >/dev/null 2>&1; then
        python3 -c 'import secrets; print("mcp_" + secrets.token_hex(32), end="")' |
            gcloud secrets create "${name}" --replication-policy=automatic --data-file=- >/dev/null
        echo "Created secret ${name}"
    fi
    gcloud secrets add-iam-policy-binding "${name}" \
        --member="serviceAccount:${RUNTIME_SA}" \
        --role=roles/secretmanager.secretAccessor >/dev/null
}

ensure_secret "${TOKEN_SECRET}"
SECRETS="MARKETING_MCP_TOKEN_SECRET=${TOKEN_SECRET}:latest"
if [ "${PERSISTENCE_BACKEND}" = "shared-sql" ] && gcloud secrets describe "${DATABASE_URL_SECRET}" >/dev/null 2>&1; then
    gcloud secrets add-iam-policy-binding "${DATABASE_URL_SECRET}" \
        --member="serviceAccount:${RUNTIME_SA}" \
        --role=roles/secretmanager.secretAccessor >/dev/null
    SECRETS="${SECRETS},MARKETING_MCP_SHARED_SQL_URL=${DATABASE_URL_SECRET}:latest"
    DB_ENV=",MARKETING_MCP_PERSISTENCE_BACKEND=shared-sql"
else
    PERSISTENCE_BACKEND="sqlite"
    MAX_INSTANCES="1"
    DB_ENV=",MARKETING_MCP_PERSISTENCE_BACKEND=sqlite"
fi
if [ "${MODE}" = "secure" ]; then
    ensure_secret "${API_KEY_SECRET}"
    SECRETS="${SECRETS},MARKETING_MCP_API_KEY=${API_KEY_SECRET}:latest"
    AUTH_ENV="MARKETING_MCP_SECURITY_PROFILE=http-private-api-key"
else
    echo "WARNING: --beta serves every tool and every stored dataset to anyone with the URL." >&2
    AUTH_ENV="MARKETING_MCP_ALLOW_ANONYMOUS_HTTP=true"
fi

SUPABASE_KEY="${SUPABASE_ANON_KEY:-${SUPABASE_PUBLISHABLE_KEY:-}}"
SUPABASE_ENV=""
if [ -n "${SUPABASE_URL:-}" ] && [ -n "${SUPABASE_KEY}" ]; then
    SUPABASE_ANON_SECRET="${SERVICE_NAME}-supabase-anon-key"
    printf '%s' "${SUPABASE_KEY}" |
        if gcloud secrets describe "${SUPABASE_ANON_SECRET}" >/dev/null 2>&1; then
            gcloud secrets versions add "${SUPABASE_ANON_SECRET}" --data-file=- >/dev/null
        else
            gcloud secrets create "${SUPABASE_ANON_SECRET}" --replication-policy=automatic --data-file=- >/dev/null
        fi
    gcloud secrets add-iam-policy-binding "${SUPABASE_ANON_SECRET}" \
        --member="serviceAccount:${RUNTIME_SA}" \
        --role=roles/secretmanager.secretAccessor >/dev/null
    SECRETS="${SECRETS},SUPABASE_ANON_KEY=${SUPABASE_ANON_SECRET}:latest"
    SUPABASE_ENV=",SUPABASE_URL=${SUPABASE_URL}"
fi
if [ -n "${MARKETING_MCP_FREE_CREDITS:-}" ]; then
    SUPABASE_ENV="${SUPABASE_ENV},MARKETING_MCP_FREE_CREDITS=${MARKETING_MCP_FREE_CREDITS}"
fi

BUILD_CONFIG="$(mktemp)"
trap 'rm -f "${BUILD_CONFIG}"' EXIT
cat > "${BUILD_CONFIG}" <<EOF
steps:
  - name: gcr.io/cloud-builders/docker
    args: [build, --build-arg, APP_VERSION=${APP_VERSION}, --build-arg, GIT_COMMIT=${GIT_SHA}, -t, ${IMAGE_URI}, .]
images: [${IMAGE_URI}]
EOF
gcloud builds submit --quiet --config="${BUILD_CONFIG}" .

gcloud run deploy "${SERVICE_NAME}" \
    --image "${IMAGE_URI}" \
    --region "${REGION}" \
    --cpu 4 \
    --memory 12Gi \
    --timeout 3600 \
    --concurrency 80 \
    --min-instances "${MIN_INSTANCES}" \
    --max-instances "${MAX_INSTANCES}" \
    --no-cpu-throttling \
    --execution-environment gen2 \
    --port 8080 \
    --set-env-vars "${AUTH_ENV}${DB_ENV}${SUPABASE_ENV},MARKETING_MCP_MAX_ARTIFACT_SIZE_MB=2048" \
    --set-secrets "${SECRETS}" \
    --add-volume "name=mcp-storage,type=cloud-storage,bucket=${BUCKET_NAME},mount-options=uid=10001;gid=10001" \
    --add-volume-mount "volume=mcp-storage,mount-path=/var/lib/marketing-mcp" \
    --startup-probe "httpGet.path=/health/ready,httpGet.port=8080,initialDelaySeconds=5,periodSeconds=5,timeoutSeconds=4,failureThreshold=12" \
    --liveness-probe "httpGet.path=/health/live,httpGet.port=8080,initialDelaySeconds=15,periodSeconds=30,timeoutSeconds=5,failureThreshold=3" \
    --allow-unauthenticated \
    --quiet

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" --region="${REGION}" --format='value(status.url)')"
# Artifact export links are built from this base URL.
gcloud run services update "${SERVICE_NAME}" --region="${REGION}" \
    --update-env-vars "MARKETING_MCP_PUBLIC_BASE_URL=${SERVICE_URL}" --quiet >/dev/null

echo ""
echo "Deployed ${SERVICE_URL}"
echo "  MCP endpoint: ${SERVICE_URL}/mcp"
echo "  Readiness:    ${SERVICE_URL}/health/ready"
if [ "${MODE}" = "secure" ]; then
    echo ""
    echo "Read the API key (never commit it):"
    echo "  gcloud secrets versions access latest --secret=${API_KEY_SECRET}"
    echo "Connect Claude Code:"
    echo "  claude mcp add --transport http pymc-marketing ${SERVICE_URL}/mcp --header \"Authorization: Bearer <API_KEY>\""
fi
