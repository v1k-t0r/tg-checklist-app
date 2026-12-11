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

variable "github_repository" {
  description = "Repository allowed to deploy, as owner/name."
  type        = string
  default     = "v1k-t0r/tg-checklist-app"
}

variable "github_owner_id" {
  description = "Numeric ID of the repository owner (https://api.github.com/users/OWNER)."
  type        = string
  default     = "12952853"

  validation {
    condition     = can(regex("^[0-9]+$", var.github_owner_id))
    error_message = "Must be the numeric ID, not the account name."
  }
}

variable "github_branch" {
  description = "Branch allowed to deploy."
  type        = string
  default     = "master"
}

variable "labels" {
  description = "Cost allocation labels, also created as project tags (tags.tf). Lowercase letters, digits, - and _."
  type        = map(string)
  default = {
    app         = "tg-checklist"
    environment = "production"
  }

  validation {
    condition     = alltrue([for k, v in var.labels : can(regex("^[a-z][a-z0-9_-]{0,62}$", k)) && can(regex("^[a-z0-9_-]{0,63}$", v))])
    error_message = "Keys and values: lowercase letters, digits, - and _; keys start with a letter."
  }
}
