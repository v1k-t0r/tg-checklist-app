# Dictation's speech model (TinyASR's, about 35 MB): files anyone can read, which the page's
# worker downloads once per device (static/asr/worker.js checks them against its hashes).
# .github/scripts/upload_asr_models.sh puts them here. In a US region, as Cloud Storage's
# always-free tier covers (5 GB stored, 100 GB a month of downloads from North America).

variable "asr_models_location" {
  description = "Region of the speech model bucket: us-central1, us-east1 or us-west1 stay in the free tier."
  type        = string
  default     = "us-central1"
}

resource "google_storage_bucket" "asr_models" {
  name                        = "${var.project_id}-asr-models"
  location                    = var.asr_models_location
  storage_class               = "STANDARD"
  uniform_bucket_level_access = true
  public_access_prevention    = "inherited"
  labels                      = var.labels

  # The page's worker reads it from the app's origins: the live app's and the preview's.
  cors {
    origin = [
      "https://${google_app_engine_application.app.default_hostname}",
      "https://preview-dot-${google_app_engine_application.app.default_hostname}",
    ]
    method          = ["GET", "HEAD"]
    response_header = ["Content-Type", "Content-Length"]
    max_age_seconds = 3600
  }

  depends_on = [google_project_service.this]
}

# Public on purpose: it holds only TinyASR's published model, for any device to download.
#trivy:ignore:AVD-GCP-0001
resource "google_storage_bucket_iam_member" "asr_models_public" {
  bucket = google_storage_bucket.asr_models.name
  role   = "roles/storage.objectViewer"
  member = "allUsers"
}

output "asr_models_bucket" {
  description = "The speech model bucket, for .github/scripts/upload_asr_models.sh."
  value       = google_storage_bucket.asr_models.name
}
