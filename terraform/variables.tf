variable "project_id" {
  description = "Existing project with billing enabled."
  type        = string
}

variable "billing_account" {
  description = "Billing account ID the project is linked to (XXXXXX-XXXXXX-XXXXXX)."
  type        = string

  validation {
    condition     = can(regex("^[0-9A-F]{6}-[0-9A-F]{6}-[0-9A-F]{6}$", var.billing_account))
    error_message = "Expected XXXXXX-XXXXXX-XXXXXX, without the billingAccounts/ prefix."
  }
}

variable "app_engine_region" {
  description = "App Engine location. Permanent once created."
  type        = string
  default     = "europe-west"
}

variable "firestore_location" {
  description = "Firestore location. App Engine only accepts its own region here (eur3 for europe-west, nam5 for us-central). Permanent once created."
  type        = string
  default     = "eur3"

  validation {
    condition     = var.firestore_location == lookup({ "europe-west" = "eur3", "us-central" = "nam5" }, var.app_engine_region, var.app_engine_region)
    error_message = "Must match app_engine_region: eur3 for europe-west, nam5 for us-central, otherwise the same region."
  }
}

variable "bot_token_secret" {
  description = "Secret Manager secret ID. Must match BOT_TOKEN_SECRET in app.yaml."
  type        = string
  default     = "bot-token"
}

variable "budget_amount" {
  description = "Monthly budget in whole units of the billing account's currency."
  type        = number
  default     = 1

  validation {
    condition     = var.budget_amount > 0 && floor(var.budget_amount) == var.budget_amount
    error_message = "Must be a positive whole number."
  }
}
