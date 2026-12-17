output "bootstrap" {
  description = "Floating IP of the bootstrap instance on the administration network, or null once it is removed."
  value       = local.instances ? module.cluster[0].bootstrap : null
}

output "service_address" {
  description = "The tenant's service address, \"address:443\" (ADR-0006, D1): its ingress. On publication through the entry point (a floating IP of the plane when it translates addresses, the load balancer address otherwise), or a public floating IP with exposure = \"public\". null with exposure = \"none\"."
  value       = local.exposed && local.instances ? "${module.cluster[0].entries.public}:443" : null
}

output "services" {
  description = "The public addresses of the layer 4 services of the services input, \"address:port\" for each port."
  value       = { for k, s in var.services : k => [for p in s.ports : "${module.cluster[0].entries[k]}:${p}"] if local.instances }
}

output "edge_sources" {
  description = "Addresses of the entry point admitted by the ingress load balancer. Empty with exposure = \"public\" or \"none\"."
  value       = var.exposure == "entry-point" ? var.edge_sources : []
}

output "internal_sources" {
  description = "Addresses the cluster reaches the internal services plane from, for the services of that plane (allowed_sources): its router's gateway address on a plane with NAT, the cluster range on a plane without NAT. Empty when the cluster does not join the plane."
  value       = local.hosted ? local.hosted_sources : local.instances ? lookup(module.cluster[0].sources, "internal", []) : []
}

output "revision" {
  description = "Digest of the manifests and scripts of the cluster: a cluster whose ConfigMap platform/landing-zone holds another one is behind its stack (update-cluster.sh --check, lz status)."
  value       = local.instances ? module.cluster[0].revision : null
}

output "manifests" {
  description = "Rendered Cluster API manifests, as written on the bootstrap instance. Sensitive with certificates (the DNS provider's key)."
  sensitive   = true
  value       = local.instances ? module.cluster[0].manifests : {}
}

output "scripts" {
  description = "Rendered scripts: create-cluster.sh and delete-cluster.sh, written on the bootstrap instance at its creation; update-cluster.sh, run from the administration sources after each apply (scripts/cluster-files.sh writes them in a directory)."
  sensitive   = true
  value       = local.instances ? module.cluster[0].scripts : {}
}

output "published_domains" {
  description = "Domains to publish through the entry point and the tenant's service address, its ingress (ADR-0006, D1): a floating IP of publication when the plane translates addresses, the load balancer address otherwise. For the domains input of the entry point (scripts/request-domains.sh). Empty with exposure = \"public\" or \"none\"."
  value       = var.exposure == "entry-point" && local.instances ? { for d in var.cluster.domains : d => { backends = ["${module.cluster[0].entries.public}:443"] } } : {}
}

locals {
  # The tenant as the shared cluster sees it on the internal services plane: its router's gateway
  # address with NAT, its range without.
  hosted_sources = !local.hosted ? [] : try(var.plane_attachment.internal.nat, false) ? [
    for ip in data.openstack_networking_router_v2.hosted_internal[0].external_fixed_ip : "${ip.ip_address}/32"
  ] : [var.cluster_cidr]
}

output "hosted" {
  description = "With control_plane = \"hosted\", the cluster's entry of hosted_control_planes.clusters in the shared cluster's stack: its network, subnet and range, and its sources on the internal services plane. Add its version, node image and workers there. null otherwise."
  value = local.hosted ? {
    network = local.hosted_network
    subnet  = "${local.hosted_network}-main"
    cidr    = var.cluster_cidr
    sources = local.hosted_sources
  } : null
}
