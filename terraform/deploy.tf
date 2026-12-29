# GitHub Actions deploys through Workload Identity Federation: GitHub's short-lived
# OIDC token is exchanged for Google credentials, so no key is stored anywhere.

locals {
  deploy_ref      = "refs/heads/${var.github_branch}"
  deploy_workflow = "${var.github_repository}/.github/workflows/deploy.yml@${local.deploy_ref}"
  # Deletes the preview; on master only, like deploy_workflow.
  preview_stop_workflow = "${var.github_repository}/.github/workflows/preview-stop.yml@${local.deploy_ref}"
}

resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "github"
  display_name              = "GitHub Actions"

  depends_on = [google_project_service.this]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "deploy"
  display_name                       = "Deploy workflow"

  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.repository" = "assertion.repository"
  }

  # Only this workflow file, in this repository, on this branch. The numeric owner
  # ID can't be taken over by someone who later registers the same account name.
  attribute_condition = join(" && ", [
    "assertion.repository_owner_id == '${var.github_owner_id}'",
    "assertion.repository == '${var.github_repository}'",
    "assertion.ref == '${local.deploy_ref}'",
    "assertion.workflow_ref == '${local.deploy_workflow}'",
  ])

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account" "deploy" {
  account_id   = "github-deploy"
  display_name = "GitHub Actions deploy"

  depends_on = [google_project_service.this]
}

# Lets the workflow act as the deploy account.
resource "google_service_account_iam_member" "github_deploy" {
  service_account_id = google_service_account.deploy.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${var.github_repository}"
}

resource "google_project_iam_member" "deploy" {
  for_each = toset([
    "roles/appengine.deployer",       # create versions, delete ones without traffic
    "roles/appengine.serviceAdmin",   # move traffic to the new version
    "roles/cloudbuild.builds.editor", # start the build
    "roles/cloudscheduler.admin",     # deploy cron.yaml (App Engine cron runs on Cloud Scheduler)
  ])

  project = var.project_id
  role    = each.value
  member  = google_service_account.deploy.member
}

# Source upload. Only App Engine's staging bucket: a project-wide grant would
# include the Terraform state.
resource "google_storage_bucket_iam_member" "deploy_staging" {
  bucket = google_app_engine_application.app.code_bucket
  role   = "roles/storage.objectAdmin"
  member = google_service_account.deploy.member
}

# Deploying a version that runs as the app's account requires acting as it.
resource "google_service_account_iam_member" "deploy_acts_as_app" {
  service_account_id = "projects/${var.project_id}/serviceAccounts/${local.app_email}"
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.deploy.member
}

# Previews: deploy.yml run by hand on any other branch deploys the version "preview",
# which never gets traffic, and preview-stop.yml run by hand on master deletes it. A
# pool and account of their own, so a branch's workflow (which its author controls) can
# neither sign in as github-deploy nor move traffic: github-preview has no
# appengine.serviceAdmin. Only the repository's owner can start either, so Dependabot's
# and anyone else's branches can't.
resource "google_iam_workload_identity_pool" "github_preview" {
  workload_identity_pool_id = "github-preview"
  display_name              = "GitHub Actions previews"

  depends_on = [google_project_service.this]
}

resource "google_iam_workload_identity_pool_provider" "github_preview" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github_preview.workload_identity_pool_id
  workload_identity_pool_provider_id = "preview"
  display_name                       = "Preview deploys"

  attribute_mapping = {
    "google.subject"       = "assertion.sub"
    "attribute.repository" = "assertion.repository"
  }

  attribute_condition = join(" && ", [
    "assertion.repository_owner_id == '${var.github_owner_id}'",
    "assertion.repository == '${var.github_repository}'",
    "assertion.actor_id == '${var.github_owner_id}'",
    "assertion.event_name == 'workflow_dispatch'",
    # deploy.yml on a branch other than master, or preview-stop.yml on master.
    "(${join(" || ", [
      "(assertion.ref.startsWith('refs/heads/') && assertion.ref != '${local.deploy_ref}' && assertion.workflow_ref == '${var.github_repository}/.github/workflows/deploy.yml@' + assertion.ref)",
      "assertion.workflow_ref == '${local.preview_stop_workflow}'",
    ])})",
  ])

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account" "preview" {
  account_id   = "github-preview"
  display_name = "GitHub Actions preview deploy"

  depends_on = [google_project_service.this]
}

resource "google_service_account_iam_member" "github_preview" {
  service_account_id = google_service_account.preview.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github_preview.name}/attribute.repository/${var.github_repository}"
}

resource "google_project_iam_member" "preview" {
  for_each = toset([
    "roles/appengine.deployer",       # create versions, delete ones without traffic
    "roles/cloudbuild.builds.editor", # start the build
  ])

  project = var.project_id
  role    = each.value
  member  = google_service_account.preview.member
}

resource "google_storage_bucket_iam_member" "preview_staging" {
  bucket = google_app_engine_application.app.code_bucket
  role   = "roles/storage.objectAdmin"
  member = google_service_account.preview.member
}

resource "google_service_account_iam_member" "preview_acts_as_app" {
  service_account_id = "projects/${var.project_id}/serviceAccounts/${local.app_email}"
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.preview.member
}
