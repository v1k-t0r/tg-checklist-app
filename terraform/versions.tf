terraform {
  required_version = ">= 1.9"

  # The bucket is passed with: terraform init -backend-config="bucket=..."
  backend "gcs" {
    prefix = "tg-checklist"
  }

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.12"
    }
  }
}

provider "google" {
  project = var.project_id
  # Added to every resource that takes labels; they show in the billing export.
  default_labels = var.labels
}

# The Budgets API rejects user credentials without a quota project.
provider "google" {
  alias                 = "billing"
  project               = var.project_id
  billing_project       = var.project_id
  user_project_override = true
  default_labels        = var.labels
}
