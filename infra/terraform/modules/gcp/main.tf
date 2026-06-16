 --- Chosen cloud: GCP path --------------------------------------------------
 provider "google" {
   project = "service-vuln-monitor"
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
 TODO(lab-part-a-gcp): uncomment the block above if GCP is your chosen cloud.

 output "cluster_endpoint" { value = module.cluster.cluster_endpoint }