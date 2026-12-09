#!/usr/bin/env bash
# One-time setup for EarningsPulse on the web (Google Cloud Run). Run it in Google Cloud Shell
# (https://shell.cloud.google.com) after creating a project with billing turned on:
#
#   PROJECT=your-project-id bash setup-gcp.sh
#   (optional) BILLING_ACCOUNT=XXXXXX-XXXXXX-XXXXXX  adds a $5 monthly budget alert by e-mail
#
# It creates: a storage bucket for shared data, an image repository that keeps only the newest images,
# a service account the website runs as (it can only use its bucket), and a deploy account that only this
# GitHub repository's main branch can use (no keys are created or downloaded).
# At the end it prints the values to add to GitHub (Settings -> Secrets and variables -> Actions -> Variables).
set -euo pipefail

PROJECT="${PROJECT:-$(gcloud config get-value project 2>/dev/null)}"
REGION="${REGION:-us-central1}"
GITHUB_REPO="${GITHUB_REPO:-zabriskieone/earnings-sentiment}"
BUCKET="${BUCKET:-${PROJECT}-earningspulse-data}"
RUN_SA="earningspulse-run@${PROJECT}.iam.gserviceaccount.com"
DEPLOY_SA="earningspulse-deploy@${PROJECT}.iam.gserviceaccount.com"
[ -n "$PROJECT" ] || { echo "Set PROJECT=your-project-id"; exit 1; }
gcloud config set project "$PROJECT" >/dev/null
NUMBER="$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')"

echo "== Turning on the services"
gcloud services enable run.googleapis.com artifactregistry.googleapis.com storage.googleapis.com \
  iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com billingbudgets.googleapis.com

echo "== Image repository (keeps the 2 newest images)"
gcloud artifacts repositories describe earningspulse --location="$REGION" >/dev/null 2>&1 ||
  gcloud artifacts repositories create earningspulse --repository-format=docker --location="$REGION" \
    --description="EarningsPulse web images"
cat > /tmp/ep-cleanup.json <<'JSON'
[{"name": "keep-newest", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 2}},
 {"name": "delete-rest", "action": {"type": "Delete"}, "condition": {"tagState": "ANY"}}]
JSON
gcloud artifacts repositories set-cleanup-policies earningspulse --location="$REGION" --policy=/tmp/ep-cleanup.json --no-dry-run

echo "== Storage bucket for shared data (SEC downloads, finished analyses)"
gcloud storage buckets describe "gs://${BUCKET}" >/dev/null 2>&1 ||
  gcloud storage buckets create "gs://${BUCKET}" --location="$REGION" --uniform-bucket-level-access

echo "== Service account the website runs as"
gcloud iam service-accounts describe "$RUN_SA" >/dev/null 2>&1 ||
  gcloud iam service-accounts create earningspulse-run --display-name="EarningsPulse website"
gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" --member="serviceAccount:${RUN_SA}" \
  --role=roles/storage.objectUser >/dev/null

echo "== Deploy account for GitHub Actions"
gcloud iam service-accounts describe "$DEPLOY_SA" >/dev/null 2>&1 ||
  gcloud iam service-accounts create earningspulse-deploy --display-name="EarningsPulse deploys from GitHub"
for role in roles/run.admin roles/artifactregistry.writer; do
  gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:${DEPLOY_SA}" --role="$role" \
    --condition=None >/dev/null
done
gcloud iam service-accounts add-iam-policy-binding "$RUN_SA" --member="serviceAccount:${DEPLOY_SA}" \
  --role=roles/iam.serviceAccountUser >/dev/null

echo "== Let only ${GITHUB_REPO} (main branch) deploy, without keys"
gcloud iam workload-identity-pools describe github --location=global >/dev/null 2>&1 ||
  gcloud iam workload-identity-pools create github --location=global --display-name="GitHub Actions"
gcloud iam workload-identity-pools providers describe earningspulse --location=global --workload-identity-pool=github >/dev/null 2>&1 ||
  gcloud iam workload-identity-pools providers create-oidc earningspulse --location=global \
    --workload-identity-pool=github --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
    --attribute-condition="assertion.repository=='${GITHUB_REPO}' && assertion.ref=='refs/heads/main'"
gcloud iam service-accounts add-iam-policy-binding "$DEPLOY_SA" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/${NUMBER}/locations/global/workloadIdentityPools/github/attribute.repository/${GITHUB_REPO}" >/dev/null

if [ -n "${BILLING_ACCOUNT:-}" ]; then
  echo "== \$5 monthly budget with e-mail alerts at 50%, 90% and 100%"
  gcloud billing budgets create --billing-account="$BILLING_ACCOUNT" --display-name="EarningsPulse" \
    --budget-amount=5USD --filter-projects="projects/${NUMBER}" \
    --threshold-rule=percent=0.5 --threshold-rule=percent=0.9 --threshold-rule=percent=1.0
fi

cat <<OUT

Done. Add these as GitHub repository *variables* (Settings -> Secrets and variables -> Actions -> Variables):
  GCP_PROJECT       ${PROJECT}
  GCP_REGION        ${REGION}
  GCP_BUCKET        ${BUCKET}
  GCP_RUN_SA        ${RUN_SA}
  GCP_DEPLOY_SA     ${DEPLOY_SA}
  GCP_WIF_PROVIDER  projects/${NUMBER}/locations/global/workloadIdentityPools/github/providers/earningspulse
And one repository *secret*:
  SEC_USER_AGENT    EarningsPulse your-project-mailbox@example.com
Then run the "web-deploy" workflow from the Actions tab.
OUT
