locals {
  required_apis = toset([
    "run.googleapis.com",
    "firestore.googleapis.com",
    "secretmanager.googleapis.com",
    "storage.googleapis.com",
    "cloudscheduler.googleapis.com",
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
    "iam.googleapis.com",
  ])

  # Secret containers provisioned in Secret Manager (values are added securely
  # via scripts/social_oauth_setup.py — never stored in OpenTofu state!)
  secret_names = toset([
    "meta-app-id",
    "meta-app-secret",
    "meta-page-access-token",
    "meta-page-id",
    "meta-ig-account-id",
    "meta-webhook-verify-token",
    "meta-ads-access-token",
    "meta-ad-account-id",
    "tiktok-client-key",
    "tiktok-client-secret",
    "tiktok-refresh-token",
    "tiktok-ads-app-id",
    "tiktok-ads-secret",
    "tiktok-ads-access-token",
    "tiktok-advertiser-id",
    "snapchat-client-id",
    "snapchat-client-secret",
    "snapchat-refresh-token",
    "snapchat-profile-id",
    "alibaba-dashscope-api-key",
    "gmix-api-key",
    "google-workspace-oauth-client-id",
    "google-workspace-oauth-client-secret",
  ])
}

resource "google_project_service" "apis" {
  for_each           = local.required_apis
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

resource "random_id" "bucket_suffix" {
  byte_length = 3
}

# Least-privilege service account for the Cloud Run marketing engine
resource "google_service_account" "bot" {
  account_id   = "genie-marketing-bot"
  display_name = "The Genie GMix Marketing Engine"
  depends_on   = [google_project_service.apis]
}

resource "google_project_iam_member" "bot_firestore" {
  project = var.project_id
  role    = "roles/datastore.user"
  member  = "serviceAccount:${google_service_account.bot.email}"
}

resource "google_project_iam_member" "bot_secrets" {
  project = var.project_id
  role    = "roles/secretmanager.secretAccessor"
  member  = "serviceAccount:${google_service_account.bot.email}"
}

resource "google_project_iam_member" "bot_secrets_adder" {
  # Needed so Cloud Run can store refreshed TikTok / Snapchat OAuth tokens back into Secret Manager
  project = var.project_id
  role    = "roles/secretmanager.secretVersionAdder"
  member  = "serviceAccount:${google_service_account.bot.email}"
}

# Artifact Registry for our Cloud Run container image
resource "google_artifact_registry_repository" "repo" {
  location      = var.region
  repository_id = "genie-marketing"
  description   = "Container images for The Genie GMix Studio marketing engine"
  format        = "DOCKER"
  depends_on    = [google_project_service.apis]
}

# Public-read Cloud Storage bucket for show flyers & vertical clips
# (Instagram Content Publishing API requires public HTTPS URLs)
resource "google_storage_bucket" "flyers" {
  name                        = "${var.project_id}-genie-flyers-${random_id.bucket_suffix.hex}"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = false
  depends_on                  = [google_project_service.apis]

  cors {
    origin          = ["*"]
    method          = ["GET", "HEAD"]
    response_header = ["Content-Type"]
    max_age_seconds = 3600
  }
}

resource "google_storage_bucket_iam_member" "flyers_public_read" {
  bucket = google_storage_bucket.flyers.name
  role   = "roles/storage.objectViewer"
  member = "allUsers"
}

resource "google_storage_bucket_iam_member" "flyers_bot_admin" {
  bucket = google_storage_bucket.flyers.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.bot.email}"
}

# Firestore Native database (Free Tier: 1 GiB storage, 50k reads/20k writes per day)
resource "google_firestore_database" "default" {
  count       = var.create_firestore_db ? 1 : 0
  project     = var.project_id
  name        = "(default)"
  location_id = var.firestore_location
  type        = "FIRESTORE_NATIVE"
  depends_on  = [google_project_service.apis]
}

# Secret Manager containers (populated safely out-of-band by scripts/social_oauth_setup.py)
resource "google_secret_manager_secret" "secrets" {
  for_each   = local.secret_names
  secret_id  = each.value
  depends_on = [google_project_service.apis]

  replication {
    auto {}
  }
}

# Cloud Run v2 Service — scales to 0 when idle (free tier friendly)
resource "google_cloud_run_v2_service" "engine" {
  name       = var.service_name
  location   = var.region
  ingress    = "INGRESS_TRAFFIC_ALL"
  depends_on = [google_project_service.apis, google_secret_manager_secret.secrets]

  template {
    service_account = google_service_account.bot.email

    scaling {
      min_instance_count = 0
      max_instance_count = 3
    }

    containers {
      image = var.container_image

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
        cpu_idle = true
      }

      env {
        name  = "GCP_PROJECT_ID"
        value = var.project_id
      }
      env {
        name  = "FLYERS_BUCKET"
        value = google_storage_bucket.flyers.name
      }
      env {
        name  = "BRAND_NAME"
        value = var.brand_name
      }
    }
  }
}

# Allow Meta Webhooks and fans opening /rsvp to hit Cloud Run publicly
# (Admin endpoints under /api/* and /cron/* require X-GMix-Key from Secret Manager)
resource "google_cloud_run_v2_service_iam_member" "public_invoker" {
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.engine.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# Daily Cloud Scheduler job for token refresh & scheduled show countdown checks
resource "google_cloud_scheduler_job" "daily_tick" {
  name        = "genie-marketing-daily-tick"
  description = "Refreshes OAuth tokens (TikTok/Snapchat) and checks scheduled show countdowns"
  schedule    = "0 */6 * * *"
  time_zone   = "America/Los_Angeles"
  region      = var.region
  depends_on  = [google_project_service.apis]

  http_target {
    http_method = "POST"
    uri         = "${google_cloud_run_v2_service.engine.uri}/cron/tick"

    oidc_token {
      service_account_email = google_service_account.bot.email
      audience              = google_cloud_run_v2_service.engine.uri
    }
  }
}
