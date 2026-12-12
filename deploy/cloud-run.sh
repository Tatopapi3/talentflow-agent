#!/usr/bin/env bash
# Deploy TalentFlow's public demo to Google Cloud Run (builds in the cloud
# with Cloud Build: no local Docker needed).
#
# Prerequisites (once):
#   gcloud auth login
#   gcloud config set project YOUR_PROJECT_ID     # a project with billing enabled
#
# Usage:
#   ANTHROPIC_API_KEY=sk-ant-... ./deploy/cloud-run.sh
set -euo pipefail

: "${ANTHROPIC_API_KEY:?Set ANTHROPIC_API_KEY in the environment (it is stored in Secret Manager, never in the image)}"
PROJECT="$(gcloud config get-value project 2>/dev/null)"
REGION="${REGION:-us-east1}"
SERVICE="${SERVICE:-talentflow-demo}"
SECRET="talentflow-anthropic-key"

[ -n "$PROJECT" ] || { echo "No gcloud project set. Run: gcloud config set project YOUR_PROJECT_ID"; exit 1; }

echo "Enabling APIs (first run only)..."
gcloud services enable run.googleapis.com cloudbuild.googleapis.com secretmanager.googleapis.com artifactregistry.googleapis.com

echo "Storing the API key in Secret Manager..."
if gcloud secrets describe "$SECRET" >/dev/null 2>&1; then
  printf '%s' "$ANTHROPIC_API_KEY" | gcloud secrets versions add "$SECRET" --data-file=-
else
  printf '%s' "$ANTHROPIC_API_KEY" | gcloud secrets create "$SECRET" --data-file=- --replication-policy=automatic
fi

# Let the Cloud Run runtime account read the secret.
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"
gcloud secrets add-iam-policy-binding "$SECRET" \
  --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor" >/dev/null

echo "Deploying $SERVICE to $REGION..."
gcloud run deploy "$SERVICE" \
  --source . \
  --region "$REGION" \
  --allow-unauthenticated \
  --max-instances 1 \
  --min-instances 0 \
  --concurrency 8 \
  --cpu 1 --memory 1Gi \
  --timeout 120 \
  --set-env-vars "DEMO_MODE=1,DEMO_DAILY_LIMIT=5,DEMO_GLOBAL_DAILY_LIMIT=150" \
  --set-secrets "ANTHROPIC_API_KEY=${SECRET}:latest"

gcloud run services describe "$SERVICE" --region "$REGION" --format='value(status.url)'
