# W4 starter — GCP implementation of the SAME shared variable contract.
# File path: infra/terraform/modules/gcp/main.tf
#
# This module creates:
# - GKE Autopilot cluster
# - Artifact Registry repository for Docker images
# - Optional GCS bucket for capstone data/versioning
# - Workload Identity Federation scaffold for GitHub Actions

variable "name" {
  description = "Capstone service slug; prefixes every resource."
  type        = string
}

variable "region" {
  description = "GCP region where resources will be created."
  type        = string
}

variable "tags" {
  description = "Neutral key/value metadata. GCP maps these to labels."
  type        = map(string)
}

variable "node_size" {
  description = "Abstract node size from the shared contract."
  type        = string
}

variable "replicas" {
  description = "Desired worker node count from the shared contract."
  type        = number
}

variable "data_layer_config" {
  description = "Capstone data-layer intent."
  type = object({
    versioning_enabled = bool
  })
}

data "google_client_config" "current" {}

locals {
  # TRANSLATION SEAM: NODE SIZE.
  # AWS EKS maps node_size to an EC2 instance type.
  # GCP Standard mode maps node_size to a GCE machine type.
  # GKE Autopilot does not use this directly because Google manages the nodes.
  machine_type = {
    small  = "e2-medium"
    medium = "e2-standard-4"
    large  = "e2-standard-8"
  }[var.node_size]

  common_labels = var.tags

  # Change this only if your GitHub repo name is different.
  github_repository = "matildaodzor/service-vuln-monitor"
}

# -------------------------------------------------------------------
# GKE AUTOPILOT CLUSTER
# -------------------------------------------------------------------

resource "google_container_cluster" "this" {
  name     = "${var.name}-gke"
  location = var.region

  enable_autopilot = true

  # TRANSLATION SEAM: TAGS VS LABELS.
  # AWS calls these tags.
  # GCP calls these labels.
  # Same metadata intent, different provider language.
  resource_labels = local.common_labels

  # COST GUARD:
  # For the lab, keep this false so Terraform can destroy the cluster.
  # In production, this would usually be true.
  deletion_protection = false

  # TRANSLATION SEAM: KUBERNETES VERSION MANAGEMENT.
  # AWS EKS usually pins a Kubernetes version directly.
  # GKE uses release channels and manages upgrades differently.
  release_channel {
    channel = "REGULAR"
  }

  # TRANSLATION SEAM: NODE POOLS.
  # AWS EKS uses managed node groups where replicas and node_size matter directly.
  # GKE Autopilot manages nodes automatically.
  # Therefore var.node_size and var.replicas are kept for the shared contract
  # but are not directly used by this Autopilot cluster.
}

# -------------------------------------------------------------------
# ARTIFACT REGISTRY FOR DOCKER IMAGES
# -------------------------------------------------------------------

resource "google_artifact_registry_repository" "images" {
  location      = var.region
  repository_id = "${var.name}-images"
  description   = "Docker image repository for ${var.name}"
  format        = "DOCKER"

  # TRANSLATION SEAM: CONTAINER REGISTRY.
  # AWS uses ECR for Docker/container images.
  # GCP uses Artifact Registry.
  # Same intent, different managed service.
  labels = local.common_labels
}

# -------------------------------------------------------------------
# DATA LAYER PLACEHOLDER: GCS BUCKET
# -------------------------------------------------------------------

resource "google_storage_bucket" "capstone_data" {
  name     = "${var.name}-${data.google_client_config.current.project}-data"
  location = var.region

  labels = local.common_labels

  uniform_bucket_level_access = true

  # COST GUARD:
  # This lets terraform destroy remove the bucket during labs.
  # In production, this should usually be false.
  force_destroy = true

  # TRANSLATION SEAM: OBJECT VERSIONING SEMANTICS.
  # AWS S3 and GCP Cloud Storage both support object versioning,
  # but old versions/lifecycle behavior are not identical.
  versioning {
    enabled = var.data_layer_config.versioning_enabled
  }

  # COST GUARD:
  # Delete older archived object versions after 30 days so versioning
  # does not keep old data forever.
  lifecycle_rule {
    action {
      type = "Delete"
    }

    condition {
      age        = 30
      with_state = "ARCHIVED"
    }
  }
}

# -------------------------------------------------------------------
# WORKLOAD IDENTITY FEDERATION FOR GITHUB ACTIONS
# -------------------------------------------------------------------

resource "google_iam_workload_identity_pool" "github" {
  workload_identity_pool_id = "${var.name}-gha-pool"
  display_name              = "GitHub Actions pool for ${var.name}"
}

resource "google_iam_workload_identity_pool_provider" "github" {
  workload_identity_pool_id          = google_iam_workload_identity_pool.github.workload_identity_pool_id
  workload_identity_pool_provider_id = "github"
  display_name                       = "GitHub provider"

  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }

  attribute_mapping = {
    "google.subject"             = "assertion.sub"
    "attribute.repository"       = "assertion.repository"
    "attribute.repository_owner" = "assertion.repository_owner"
  }

  # TRANSLATION SEAM: WORKLOAD AUTH MODEL.
  # AWS uses OIDC provider + IAM role assumption.
  # GCP uses workload identity pool + OIDC provider + service account impersonation.
  #
  # SECURITY GUARD:
  # Only allow GitHub tokens from your capstone repo.
  attribute_condition = "assertion.repository == '${local.github_repository}'"
}

resource "google_service_account" "github_actions" {
  account_id   = "${var.name}-gha"
  display_name = "GitHub Actions deployer for ${var.name}"
}

resource "google_service_account_iam_member" "github_actions_wif" {
  service_account_id = google_service_account.github_actions.name
  role               = "roles/iam.workloadIdentityUser"

  member = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.github.name}/attribute.repository/${local.github_repository}"
}

resource "google_project_iam_member" "github_actions_artifact_writer" {
  project = data.google_client_config.current.project
  role    = "roles/artifactregistry.writer"
  member  = "serviceAccount:${google_service_account.github_actions.email}"
}

resource "google_project_iam_member" "github_actions_gke_developer" {
  project = data.google_client_config.current.project
  role    = "roles/container.developer"
  member  = "serviceAccount:${google_service_account.github_actions.email}"
}

# -------------------------------------------------------------------
# OUTPUTS
# -------------------------------------------------------------------

output "cluster_name" {
  description = "Name of the GKE Autopilot cluster."
  value       = google_container_cluster.this.name
}

output "cluster_endpoint" {
  description = "Endpoint of the GKE Autopilot cluster."
  value       = google_container_cluster.this.endpoint
}

output "artifact_registry_repository" {
  description = "Artifact Registry repository name."
  value       = google_artifact_registry_repository.images.name
}

output "artifact_registry_repository_id" {
  description = "Artifact Registry repository ID."
  value       = google_artifact_registry_repository.images.repository_id
}

output "data_bucket_name" {
  description = "Name of the GCS bucket used for capstone data."
  value       = google_storage_bucket.capstone_data.name
}

output "workload_identity_pool" {
  description = "Name of the GitHub Workload Identity Pool."
  value       = google_iam_workload_identity_pool.github.name
}

output "github_actions_service_account" {
  description = "Service account used by GitHub Actions."
  value       = google_service_account.github_actions.email
}