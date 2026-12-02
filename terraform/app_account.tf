# The app's service account (PROJECT_ID@appspot) both runs the app and runs its
# Cloud Build builds. App Engine gave it the project-wide Editor role; these
# narrower grants replace it. The runtime grants (Firestore, bot token) are in
# main.tf.

# Build: fetch the uploaded source and write the build log (logging: LEGACY
# writes it to the staging bucket).
resource "google_storage_bucket_iam_member" "app_staging" {
  bucket = google_app_engine_application.app.code_bucket
  role   = "roles/storage.objectAdmin"
  member = local.app_member
}

# Build: Cloud Build checks the bucket itself (storage.buckets.get) before it
# starts; objectAdmin only covers the objects in it.
resource "google_storage_bucket_iam_member" "app_staging_bucket" {
  bucket = google_app_engine_application.app.code_bucket
  role   = "roles/storage.legacyBucketReader"
  member = local.app_member
}

# Build: push the image, and read the dependency cache stored next to it.
resource "google_artifact_registry_repository_iam_member" "app_images" {
  location   = google_artifact_registry_repository.gae_images.location
  repository = google_artifact_registry_repository.gae_images.name
  role       = "roles/artifactregistry.writer"
  member     = local.app_member
}

# Build logs in Cloud Logging, and any logs the app writes through the API.
resource "google_project_iam_member" "app_logging" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = local.app_member
}

# Removed only after the grants above exist. To undo: delete this resource and run
#   gcloud projects add-iam-policy-binding PROJECT_ID \
#     --member=serviceAccount:PROJECT_ID@appspot.gserviceaccount.com --role=roles/editor
resource "google_project_iam_member_remove" "app_editor" {
  project = var.project_id
  role    = "roles/editor"
  member  = local.app_member

  depends_on = [
    google_storage_bucket_iam_member.app_staging,
    google_storage_bucket_iam_member.app_staging_bucket,
    google_artifact_registry_repository_iam_member.app_images,
    google_project_iam_member.app_logging,
  ]
}
