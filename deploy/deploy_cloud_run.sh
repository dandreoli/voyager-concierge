#!/usr/bin/env bash
# =============================================================================
# Deploy Voyager Concierge to Google Cloud Run (source-based build)
#
# Prerequisites:
#   - gcloud CLI authenticated (`gcloud auth login`)
#   - Required env vars exported:
#       export GCP_PROJECT_ID="your-gcp-project-id"
#       export GCP_REGION="us-central1"           # optional, defaults to us-central1
#       export SERVICE_NAME="voyager-concierge"   # optional
#
# Notes:
#   - Uses Vertex AI via the Cloud Run service account (GOOGLE_GENAI_USE_VERTEXAI=TRUE)
#     so no static API keys are stored in the container.
#   - Requires IAM authentication (--no-allow-unauthenticated) by default.
# =============================================================================
set -euo pipefail

: "${GCP_PROJECT_ID:?Set GCP_PROJECT_ID before running this script.}"
GCP_REGION="${GCP_REGION:-us-central1}"
SERVICE_NAME="${SERVICE_NAME:-voyager-concierge}"
VOYAGER_MODEL="${VOYAGER_MODEL:-gemini-2.5-flash}"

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
  --set-env-vars "GOOGLE_GENAI_USE_VERTEXAI=TRUE,GOOGLE_CLOUD_PROJECT=${GCP_PROJECT_ID},GOOGLE_CLOUD_LOCATION=${GCP_REGION},VOYAGER_MODEL=${VOYAGER_MODEL},OTEL_SERVICE_NAME=${SERVICE_NAME},OTEL_TRACING_ENABLED=true,LOG_LEVEL=INFO"

echo "Deployment complete."
