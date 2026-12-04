#!/usr/bin/env bash
# =============================================================================
# Imperative fallback helper for Cloud Run (prefer declarative Terraform in ./terraform)
# =============================================================================
set -euo pipefail

: "${GCP_PROJECT_ID:?Set GCP_PROJECT_ID before running this script.}"
GCP_REGION="${GCP_REGION:-us-central1}"
SERVICE_NAME="${SERVICE_NAME:-voyager-concierge}"
VOYAGER_COORDINATOR_MODEL="${VOYAGER_COORDINATOR_MODEL:-gemini-4-hydrogen}"
VOYAGER_FAST_MODEL="${VOYAGER_FAST_MODEL:-gemini-3.8-flash}"
VOYAGER_REASONING_MODEL="${VOYAGER_REASONING_MODEL:-gemini-4-neon}"

echo "Deploying ${SERVICE_NAME} to Cloud Run (${GCP_PROJECT_ID} / ${GCP_REGION})..."

gcloud run deploy "${SERVICE_NAME}" \
  --source . \
  --project "${GCP_PROJECT_ID}" \
  --region "${GCP_REGION}" \
  --no-allow-unauthenticated \
  --memory 1Gi \
  --cpu 1 \
  --min-instances 0 \
  --max-instances 5 \
  --set-env-vars "GOOGLE_GENAI_USE_VERTEXAI=TRUE,GOOGLE_CLOUD_PROJECT=${GCP_PROJECT_ID},GOOGLE_CLOUD_LOCATION=${GCP_REGION},VOYAGER_COORDINATOR_MODEL=${VOYAGER_COORDINATOR_MODEL},VOYAGER_FAST_MODEL=${VOYAGER_FAST_MODEL},VOYAGER_REASONING_MODEL=${VOYAGER_REASONING_MODEL},ENABLE_CLOUD_DLP=true,OTEL_SERVICE_NAME=${SERVICE_NAME},OTEL_TRACING_ENABLED=true,LOG_LEVEL=INFO"

echo "Deployment complete."
