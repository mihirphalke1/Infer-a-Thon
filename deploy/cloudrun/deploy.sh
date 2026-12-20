#!/usr/bin/env bash
# Deploy Landmark to Google Cloud Run: an API service, a pool of workers, Cloud SQL (Postgres).
#
#   PROJECT=my-project REGION=asia-south1 ./deploy/cloudrun/deploy.sh
#   DRY_RUN=1 PROJECT=x ./deploy/cloudrun/deploy.sh      # print the commands, run nothing
#
# Before: gcloud auth login; billing on; the SIE key stored once with
#   printf %s "$SIE_API_KEY" | gcloud secrets create landmark-sie-key --data-file=-
# Costs: Cloud Run bills only while requests and workers run; workers scale to zero when idle.
set -euo pipefail

PROJECT="${PROJECT:?Set PROJECT to your Google Cloud project id}"
REGION="${REGION:-asia-south1}"
WORKERS_MAX="${WORKERS_MAX:-20}"
IMAGE="${REGION}-docker.pkg.dev/${PROJECT}/landmark/landmark:$(git rev-parse --short HEAD 2>/dev/null || echo latest)"
SQL="${SQL_INSTANCE:-landmark-db}"
DB_PASSWORD_SECRET="landmark-db-password"

run() { if [ "${DRY_RUN:-0}" = "1" ]; then printf '+ %s\n' "$*"; else "$@"; fi; }

run gcloud config set project "$PROJECT"
run gcloud services enable run.googleapis.com sqladmin.googleapis.com artifactregistry.googleapis.com \
    secretmanager.googleapis.com cloudbuild.googleapis.com
run gcloud artifacts repositories create landmark --repository-format=docker --location="$REGION" || true
run gcloud builds submit --tag "$IMAGE" .

# Postgres for the queue, keys and history. The smallest tier is enough to start.
run gcloud sql instances create "$SQL" --database-version=POSTGRES_17 --tier=db-f1-micro --region="$REGION" || true
run gcloud sql databases create landmark --instance="$SQL" || true
if [ "${DRY_RUN:-0}" != "1" ] && ! gcloud secrets describe "$DB_PASSWORD_SECRET" >/dev/null 2>&1; then
  password="$(openssl rand -hex 24)"
  gcloud sql users create landmark --instance="$SQL" --password="$password"
  printf 'postgresql://landmark:%s@/landmark?host=/cloudsql/%s:%s:%s' "$password" "$PROJECT" "$REGION" "$SQL" \
    | gcloud secrets create "$DB_PASSWORD_SECRET" --data-file=-
fi
CONNECTION="${PROJECT}:${REGION}:${SQL}"

# The API: stateless, scales with requests.
run gcloud run deploy landmark-api --image "$IMAGE" --region "$REGION" --allow-unauthenticated \
    --command landmark-service --args api --memory 512Mi --cpu 1 --concurrency 80 --max-instances 10 \
    --add-cloudsql-instances "$CONNECTION" --set-secrets "DATABASE_URL=${DB_PASSWORD_SECRET}:latest"

# Workers: one page at a time each, Chromium inside. They pull from the queue, so they need no traffic.
run gcloud beta run worker-pools deploy landmark-worker --image "$IMAGE" --region "$REGION" \
    --command landmark-service --args worker --memory 2Gi --cpu 2 --instances 1 \
    --add-cloudsql-instances "$CONNECTION" \
    --set-secrets "DATABASE_URL=${DB_PASSWORD_SECRET}:latest,SIE_API_KEY=landmark-sie-key:latest"

# A one-off job that makes the first API key. The key is printed once, in the job's log.
run gcloud run jobs deploy landmark-key --image "$IMAGE" --region "$REGION" --command landmark-service \
    --args keys,create,first-key --add-cloudsql-instances "$CONNECTION" \
    --set-secrets "DATABASE_URL=${DB_PASSWORD_SECRET}:latest" --execute-now
echo "Your first API key is in the landmark-key job's log. API: $(gcloud run services describe landmark-api --region "$REGION" --format 'value(status.url)' 2>/dev/null || echo '<url>')"
echo "Scale workers: gcloud beta run worker-pools update landmark-worker --instances N (up to ${WORKERS_MAX})."
