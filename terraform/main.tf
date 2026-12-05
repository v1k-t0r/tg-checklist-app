resource "google_project_service" "this" {
  for_each = toset([
    "appengine.googleapis.com",
    "artifactregistry.googleapis.com",
    "billingbudgets.googleapis.com",
    "cloudbuild.googleapis.com",
    "cloudresourcemanager.googleapis.com",
    "cloudscheduler.googleapis.com", # cron.yaml
    "firestore.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "secretmanager.googleapis.com",
    "sts.googleapis.com",
  ])

  service            = each.value
  disable_on_destroy = false
}

data "google_project" "this" {
  project_id = var.project_id
  # No depends_on: the API it needs is enabled before Terraform runs (README).
  # Depending on the APIs would defer this read, and show the budget as
  # changing, whenever the API list changes.
}

# --- Firestore ---

resource "google_firestore_database" "default" {
  name                    = "(default)"
  location_id             = var.firestore_location
  type                    = "FIRESTORE_NATIVE"
  delete_protection_state = "DELETE_PROTECTION_ENABLED"

  depends_on = [google_project_service.this]

  lifecycle {
    prevent_destroy = true
  }
}

# Deleted lists get expire_at (store.py DELETED_TTL); Firestore removes them
# after it, usually within a day.
resource "google_firestore_field" "list_expiry" {
  database   = google_firestore_database.default.name
  collection = "lists"
  field      = "expire_at"

  ttl_config {}
  # A TTL field needs no index; skip the default single-field ones.
  index_config {}
}

# --- App Engine ---

# An App Engine application can never be deleted or moved. The app itself is
# deployed with `gcloud app deploy`, not by Terraform.
resource "google_app_engine_application" "app" {
  location_id = var.app_engine_region

  # App Engine creates the (default) database itself if there is none, and fails
  # if one exists in a location other than the one paired with its region.
  depends_on = [google_firestore_database.default]

  lifecycle {
    prevent_destroy = true
  }
}

locals {
  # Created together with the App Engine application; runs the app.
  app_email  = "${google_app_engine_application.app.app_id}@appspot.gserviceaccount.com"
  app_member = "serviceAccount:${local.app_email}"
}

resource "google_project_iam_member" "app_firestore" {
  project = var.project_id
  role    = "roles/datastore.user"
  member  = local.app_member
}

# --- Bot token ---

# Only the container: the token is added with gcloud so it never reaches the state.
resource "google_secret_manager_secret" "bot_token" {
  secret_id = var.bot_token_secret

  replication {
    auto {}
  }

  depends_on = [google_project_service.this]
}

resource "google_secret_manager_secret_iam_member" "app_bot_token" {
  secret_id = google_secret_manager_secret.bot_token.id
  role      = "roles/secretmanager.secretAccessor"
  member    = local.app_member
}

# --- Budget alert ---

# Emails billing account admins. It does not stop spending.
resource "google_billing_budget" "this" {
  provider = google.billing

  billing_account = var.billing_account
  display_name    = "tg-checklist"

  budget_filter {
    projects = ["projects/${data.google_project.this.number}"]
  }

  amount {
    specified_amount {
      units = tostring(var.budget_amount)
    }
  }

  dynamic "threshold_rules" {
    for_each = [0.5, 1.0]
    content {
      threshold_percent = threshold_rules.value
    }
  }
}
