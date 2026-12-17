# Hosted control planes in the shared cluster (ADR-0022): renders the manifests the calling
# cluster module writes with its own and update-cluster.sh applies. No resource of its own.

locals {
  # Workers of each cluster spread over its zones, the first zones first.
  workers_per_zone = {
    for k, c in var.clusters : k => {
      for i, z in c.zones : z => floor(c.workers.count / length(c.zones)) + (i < c.workers.count % length(c.zones) ? 1 : 0)
    }
  }

  # Machine templates are immutable: their name carries a revision of what they describe, so that a
  # change (a new node image, a flavor) creates new ones and Cluster API rolls the workers.
  revision = {
    for k, c in var.clusters : k => substr(sha256(jsonencode([c.workers, c.node_image, c.network, c.subnet])), 0, 8)
  }

  manifests = merge(
    {
      "hosted-datastores.yaml" = templatefile("${path.module}/manifests/datastores.yaml.tftpl", {
        datastores   = var.datastores
        version      = var.versions.kamaji_etcd
        addons_label = var.addons_label
      })
    },
    { for k, c in var.clusters : "hosted-cluster-${k}.yaml" => templatefile("${path.module}/manifests/cluster.yaml.tftpl", {
      name             = k
      cluster          = c
      revision         = local.revision[k]
      workers_per_zone = local.workers_per_zone[k]
      versions         = var.versions
    }) },
  )
}

# Every hosted cluster names a declared datastore.
resource "terraform_data" "datastores" {
  lifecycle {
    precondition {
      condition     = alltrue([for c in var.clusters : contains(keys(var.datastores), c.datastore)])
      error_message = "Each hosted cluster's datastore must be a key of hosted_control_planes.datastores."
    }
  }
}
