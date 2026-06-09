terraform {
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "6.8.0"
    }
  }
}

provider "google" {
  project = "service-vuln-monitor"
  region  = "us-central1"
  zone    = "us-central1-c"
}

resource "google_compute_network" "vpc_network" {
  name                    = "terraform-network"
  auto_create_subnetworks = true
}

resource "google_artifact_registry_repository" "app_images" {
  location      = "us-central1"
  repository_id = "service-vuln-monitor-images"
  description   = "Container images for Service Vuln Monitor"
  format        = "DOCKER"
}

resource "google_container_cluster" "primary" {
  name     = "service-vuln-monitor-cluster"
  location = "us-central1"

  enable_autopilot = true

  network = google_compute_network.vpc_network.id
}