output "app_url" {
  description = "Web App URL for BotFather's /newapp."
  value       = "https://${google_app_engine_application.app.default_hostname}/"
}

output "add_bot_token_command" {
  description = "Stores the bot token (reads it from stdin)."
  value       = "gcloud secrets versions add ${google_secret_manager_secret.bot_token.secret_id} --project=${var.project_id} --data-file=-"
}

output "github_variables" {
  description = "Repository variables for .github/workflows/deploy.yml. None of them is secret."
  value = {
    GCP_PROJECT_ID   = var.project_id
    GCP_WIF_PROVIDER = google_iam_workload_identity_pool_provider.github.name
    GCP_DEPLOY_SA    = google_service_account.deploy.email
  }
}
