output "manifests" {
  description = "Manifests for the shared cluster, keyed by file name: the datastores, and one file per hosted cluster."
  value       = local.manifests
}

output "scripts" {
  description = "The script that installs Kamaji and applies the hosted clusters, written beside update-cluster.sh, which runs it."
  value       = local.scripts
}
