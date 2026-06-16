provider "google" {
  project = var.project_id
  region  = var.region
}

module "cluster" {
  source            = "./modules/gcp"
  name              = var.name
  region            = var.region
  tags              = var.tags
  node_size         = var.node_size
  replicas          = var.replicas
  data_layer_config = var.data_layer_config
}
