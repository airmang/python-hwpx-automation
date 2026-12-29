#!/usr/bin/env bash
# Deploys the text-check server to Cloud Run behind a Firebase Hosting name (<project>.web.app).
# Run in Cloud Shell. Billing must be linked and the Firebase terms accepted once in its console.
#   ./deploy.sh <project-id> [monthly-budget-alert, default 5000KRW]
# A challenge token from the submission portal: OPENAI_APPS_CHALLENGE=<token> ./deploy.sh <project-id>
set -euo pipefail

PROJECT=${1:?usage: deploy.sh <project-id> [budget]}
BUDGET=${2:-5000KRW}
REGION=asia-northeast1
SERVICE=hwpx-text-checks
HOST="$PROJECT.web.app"
cd "$(dirname "$0")"
export CLOUDSDK_CORE_PROJECT="$PROJECT" CLOUDSDK_CORE_DISABLE_PROMPTS=1

echo "== APIs"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  firebase.googleapis.com firebasehosting.googleapis.com billingbudgets.googleapis.com

echo "== budget alert"
# Alerts only: a budget does not stop spending. The single-instance limit below is what bounds it.
ACCOUNT=$(gcloud billing projects describe "$PROJECT" --format='value(billingAccountName.basename())')
if [ -z "$(gcloud billing budgets list --billing-account="$ACCOUNT" --filter="displayName=$SERVICE" --format='value(name)')" ]; then
  gcloud billing budgets create --billing-account="$ACCOUNT" --display-name="$SERVICE" --budget-amount="$BUDGET" \
    --filter-projects="projects/$PROJECT" --threshold-rule=percent=0.2 --threshold-rule=percent=1.0
fi

echo "== service accounts"
# The server runs with no roles at all; the build has only what a source build needs.
for name in "$SERVICE" "$SERVICE-build"; do
  gcloud iam service-accounts describe "$name@$PROJECT.iam.gserviceaccount.com" >/dev/null 2>&1 ||
    gcloud iam service-accounts create "$name"
done
BUILDER="$SERVICE-build@$PROJECT.iam.gserviceaccount.com"
for _ in 1 2 3 4 5 6; do # a new account takes a moment to become visible
  gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$BUILDER" \
    --role=roles/run.builder --condition=None >/dev/null && break
  sleep 10
done

echo "== Cloud Run"
NUMBER=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
HOSTS="$HOST,$SERVICE-$NUMBER.$REGION.run.app"
deploy_env() { echo "^;^PUBLIC_HOST=$1${OPENAI_APPS_CHALLENGE:+;OPENAI_APPS_CHALLENGE=$OPENAI_APPS_CHALLENGE}"; }
gcloud run deploy "$SERVICE" --source . --region="$REGION" --allow-unauthenticated \
  --min-instances=0 --max-instances=1 --cpu=1 --memory=512Mi --concurrency=20 --timeout=30 \
  --service-account="$SERVICE@$PROJECT.iam.gserviceaccount.com" \
  --build-service-account="projects/$PROJECT/serviceAccounts/$BUILDER" \
  --update-env-vars="$(deploy_env "$HOSTS")"
# Cloud Run also gives the service a hashed name, known only now; Hosting may forward under either.
HASHED=$(gcloud run services describe "$SERVICE" --region="$REGION" --format='value(status.url)')
gcloud run services update "$SERVICE" --region="$REGION" \
  --update-env-vars="$(deploy_env "$HOSTS,${HASHED#https://}")"

echo "== Firebase Hosting"
SITE=$(mktemp -d)
cp -R site "$SITE/public" # static files (the review demo video) win over the rewrite below
cat >"$SITE/firebase.json" <<JSON
{"hosting": {"site": "$PROJECT", "public": "public",
  "rewrites": [{"source": "**", "run": {"serviceId": "$SERVICE", "region": "$REGION"}}]}}
JSON
firebase projects:list | grep -qw "$PROJECT" || firebase projects:addfirebase "$PROJECT"
(cd "$SITE" && firebase deploy --only hosting --project "$PROJECT" --non-interactive)

echo "== check"
call() { # name text
  curl -fsS "https://$HOST/mcp" -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
    -d "{\"jsonrpc\":\"2.0\",\"id\":1,\"method\":\"tools/call\",\"params\":{\"name\":\"$1\",\"arguments\":{\"text\":\"$2\"}}}"
  echo
}
curl -fsS "https://$HOST/health" && echo
call check_official_notation "회의 2026-07-18 개최"
call check_totals "20명 중 15명(70%) 참석"
echo "DONE https://$HOST/mcp"
