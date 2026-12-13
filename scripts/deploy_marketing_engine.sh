#!/usr/bin/env bash
set -euo pipefail

# One-command OpenTofu + Cloud Build deployer for The Genie Marketing Engine.
# No local Docker Desktop needed — builds directly on Google Cloud Build!
#
# Usage:
#   ./scripts/deploy_marketing_engine.sh <GCP_PROJECT_ID> [REGION]

PROJECT_ID="${1:-$(gcloud config get-value project 2>/dev/null || true)}"
REGION="${2:-us-west1}"

if [ -z "$PROJECT_ID" ] || [ "$PROJECT_ID" = "(unset)" ]; then
  echo "Usage: $0 <GCP_PROJECT_ID> [REGION]"
  echo "Tip: Run 'gcloud auth login && gcloud auth application-default login' first."
  exit 1
fi

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
INFRA="$ROOT/infra/gcp-marketing"
APP_SRC="$ROOT/cloud/marketing-engine"

echo "============================================================"
echo " The Genie — GMix Marketing Engine Deploy (OpenTofu + GCP)"
echo " Project: $PROJECT_ID | Region: $REGION"
echo "============================================================"

gcloud config set project "$PROJECT_ID" >/dev/null

# Ensure Firestore flag is auto-detected if a (default) database already exists (--quiet avoids interactive API prompt)
CREATE_FS="true"
if gcloud firestore databases describe --database="(default)" --project="$PROJECT_ID" --quiet >/dev/null 2>&1; then
  echo "Existing Firestore (default) database detected — reusing it."
  CREATE_FS="false"
fi

echo ""
echo "1/4 Initializing & applying base OpenTofu infrastructure..."
cd "$INFRA"
tofu init -input=false
tofu apply -auto-approve -input=false \
  -var="project_id=$PROJECT_ID" \
  -var="region=$REGION" \
  -var="create_firestore_db=$CREATE_FS"

REPO="$(tofu output -raw artifact_registry_repo)"
IMAGE="$REPO/engine:$(date +%Y%m%d-%H%M%S)"

echo ""
echo "2/4 Building container image in Google Cloud Build: $IMAGE"
gcloud builds submit "$APP_SRC" --project="$PROJECT_ID" --tag="$IMAGE"

echo ""
echo "3/4 Updating Cloud Run service via OpenTofu with freshly built image..."
tofu apply -auto-approve -input=false \
  -var="project_id=$PROJECT_ID" \
  -var="region=$REGION" \
  -var="create_firestore_db=$CREATE_FS" \
  -var="container_image=$IMAGE"

SERVICE_URL="$(tofu output -raw service_url)"
WEBHOOK_URL="$(tofu output -raw meta_webhook_callback_url)"
RSVP_URL="$(tofu output -raw rsvp_landing_page_url)"
BUCKET="$(tofu output -raw flyers_bucket_name)"

echo ""
echo "4/4 Initializing GMix API key & Webhook Verify Token (if not yet set)..."
python3 "$ROOT/scripts/social_oauth_setup.py" --project "$PROJECT_ID" --service-url "$SERVICE_URL" --init-keys

echo ""
echo "============================================================"
echo " DEPLOYMENT LIVE!"
echo "============================================================"
echo " Cloud Run URL:       $SERVICE_URL"
echo " Meta Webhook URL:    $WEBHOOK_URL"
echo " Genie VIP RSVP URL:  $RSVP_URL"
echo " Flyers GCS Bucket:   gs://$BUCKET"
echo ""
echo " Next: Connect your social accounts (zero secrets saved in git):"
echo "   Meta (IG + FB):  python3 $ROOT/scripts/social_oauth_setup.py --project $PROJECT_ID --meta"
echo "   TikTok:          python3 $ROOT/scripts/social_oauth_setup.py --project $PROJECT_ID --tiktok"
echo "   Snapchat:        python3 $ROOT/scripts/social_oauth_setup.py --project $PROJECT_ID --snapchat"
echo "============================================================"
