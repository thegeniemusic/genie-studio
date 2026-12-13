variable "project_id" {
  description = "Your Google Cloud Project ID (e.g., antigravity-workspace or genie-marketing-engine)"
  type        = string
}

variable "region" {
  description = "GCP region for Cloud Run, Artifact Registry, Cloud Scheduler, and Storage"
  type        = string
  default     = "us-west1"
}

variable "firestore_location" {
  description = "Firestore Native database location (us-west1 or nam5)"
  type        = string
  default     = "us-west1"
}

variable "service_name" {
  description = "Cloud Run service name"
  type        = string
  default     = "genie-marketing-engine"
}

variable "container_image" {
  description = "Container image URI for Cloud Run. Defaults to placeholder until first Cloud Build push."
  type        = string
  default     = "us-docker.pkg.dev/cloudrun/container/hello"
}

variable "brand_name" {
  description = "Artist / brand name displayed on RSVP pages and default bot replies"
  type        = string
  default     = "The Genie"
}

variable "create_firestore_db" {
  description = "Set false if your GCP project already has a (default) Firestore database"
  type        = bool
  default     = true
}
