terraform {
  required_version = ">= 1.9"

  # The bucket is passed with: terraform init -backend-config="bucket=..."
  backend "gcs" {
    prefix = "tg-checklist"
  }

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 7.0"
    }
  }
}

provider "google" {
  project = var.project_id
}

# The Budgets API rejects user credentials without a quota project.
provider "google" {
  alias                 = "billing"
  project               = var.project_id
  billing_project       = var.project_id
  user_project_override = true
}
