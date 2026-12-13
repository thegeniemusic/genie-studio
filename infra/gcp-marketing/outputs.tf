output "service_url" {
  description = "Live HTTPS base URL of your Genie Marketing Engine on Cloud Run"
  value       = google_cloud_run_v2_service.engine.uri
}

output "meta_webhook_callback_url" {
  description = "Paste this into Meta Developer App -> Webhooks (Instagram & Page)"
  value       = "${google_cloud_run_v2_service.engine.uri}/webhook/meta"
}

output "rsvp_landing_page_url" {
  description = "Share this in IG bio, Comment-to-DM replies, TikTok bio, and Snap Stories"
  value       = "${google_cloud_run_v2_service.engine.uri}/rsvp"
}

output "flyers_bucket_name" {
  description = "Cloud Storage bucket hosting public HTTPS flyer URLs for Meta/TikTok/Snap"
  value       = google_storage_bucket.flyers.name
}

output "artifact_registry_repo" {
  description = "Docker image repository path for Cloud Build"
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.repo.repository_id}"
}
