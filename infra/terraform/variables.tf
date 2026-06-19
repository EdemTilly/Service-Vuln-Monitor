variable "project_id" {
  description = "GCP project ID that owns the capstone infrastructure."
  type        = string
  default     = "service-vuln-monitor"
}

variable "name" {
  description = "Capstone service slug; prefixes every resource."
  type        = string
  default     = "service-vuln-monitor"
}

variable "region" {
  description = "Cloud region (neutral). Each module maps it to the provider's region argument."
  type        = string
  default     = "us-central1"
}

variable "tags" {
  description = "Neutral key/value metadata. AWS maps to tags; GCP maps to labels (a translation seam)."
  type        = map(string)
  default = {
    app         = "service-vuln-monitor"
    environment = "lab"
    owner       = "matilda"
    week        = "04"
  }
}

variable "node_size" {
  description = "Abstract node size. Each module translates it to a provider machine type."
  type        = string
  default     = "small"

  validation {
    condition     = contains(["small", "medium", "large"], var.node_size)
    error_message = "node_size must be one of: small, medium, large."
  }
}

variable "replicas" {
  description = "Desired worker node count for the capstone's node pool."
  type        = number
  default     = 2
}

variable "data_layer_config" {
  description = "Capstone data-layer intent (versioning, retention). Each module maps it to S3/GCS/etc."
  type = object({
    versioning_enabled = bool
  })

  default = {
    versioning_enabled = true
  }
}
