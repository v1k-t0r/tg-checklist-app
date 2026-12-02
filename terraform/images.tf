# App Engine stores one build image per deploy here, and keeps them all unless
# told otherwise. The repository is created by the first deploy; Terraform only
# adopts it to add a cleanup policy.

locals {
  # Artifact Registry names the two original App Engine regions differently.
  images_location = lookup({ "europe-west" = "europe-west1", "us-central" = "us-central1" }, var.app_engine_region, var.app_engine_region)
}

import {
  to = google_artifact_registry_repository.gae_images
  id = "projects/${var.project_id}/locations/${local.images_location}/repositories/gae-standard"
}

resource "google_artifact_registry_repository" "gae_images" {
  repository_id = "gae-standard"
  location      = local.images_location
  format        = "DOCKER"
  description   = "AppEngine-created repository to store images"

  cleanup_policy_dry_run = false

  # Policies run about once a day. An image is deleted when it matches a DELETE
  # policy and no KEEP policy.
  cleanup_policies {
    id     = "delete-old"
    action = "DELETE"
    condition {
      tag_state  = "ANY"
      older_than = "1d"
    }
  }

  # The serving version runs from one of the newest images; old versions are
  # deleted by the deploy workflow, so their images aren't needed. Three also
  # covers a couple of failed deploys in a row.
  cleanup_policies {
    id     = "keep-newest"
    action = "KEEP"
    most_recent_versions {
      keep_count = 3
    }
  }

  depends_on = [google_project_service.this]

  lifecycle {
    # Destroying it would delete the image of the serving version.
    prevent_destroy = true
  }
}
