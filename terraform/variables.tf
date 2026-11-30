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
  description = "Firestore location, close to app_engine_region. Permanent once created."
  type        = string
  default     = "eur3"
}

variable "bot_token_secret" {
  description = "Secret Manager secret ID. Must match BOT_TOKEN_SECRET in app.yaml."
  type        = string
  default     = "bot-token"
}

variable "budget_amount" {
  description = "Monthly budget in whole units of the billing account's currency."
  type        = number
  default     = 5

  validation {
    condition     = var.budget_amount > 0 && floor(var.budget_amount) == var.budget_amount
    error_message = "Must be a positive whole number."
  }
}
