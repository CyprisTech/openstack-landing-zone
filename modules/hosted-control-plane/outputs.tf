output "manifests" {
  description = "Manifests for the shared cluster, keyed by file name: the datastores, and one file per hosted cluster."
  value       = local.manifests
}

output "clusters" {
  description = "Names of the hosted clusters, for update-cluster.sh (their credentials and the namespace of each, hosted-<name>)."
  value       = keys(var.clusters)
}
