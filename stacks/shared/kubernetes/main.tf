# The shared cluster, a Kubernetes cluster for shared services (spec: a Kubernetes cluster for
# shared services): the same cluster as the published cluster (modules/kubernetes-cluster), in a
# shared-services project, attached with the role shared on the internal services plane. It
# offers services to the tenants that consume them, through an internal ingress for HTTP and
# layer 4 Services, admitted to the consumers only; it is not published on the publication plane.
# Its Prometheus pushes to the receiver through the observability plane.

locals {
  # Closed by default: an empty list of source ranges would admit every source.
  sources = length(var.consumers) > 0 ? var.consumers : [var.cluster_cidr]
}

module "cluster" {
  source = "../../../modules/kubernetes-cluster"

  name   = "${var.site}-shared"
  planes = ["internal", "observability"]

  # HTTP services: one HTTPRoute each on the internal ingress, its own Traefik and Gateway,
  # separate from any public ingress.
  ingresses = {
    internal = {
      plane   = "internal"
      sources = local.sources
      domains = var.cluster.domains
      host    = var.service_addresses.ingress
    }
  }

  # The demonstrated layer 4 service (demo/echo.yaml): a TCP echo, selected by its label; and
  # the layer 4 services you declare, on the internal services plane too.
  services = merge({
    echo = {
      plane     = "internal"
      namespace = "echo"
      selector  = { app = "echo" }
      ports     = [7000]
      sources   = local.sources
      host      = var.service_addresses.echo
    }
    }, { for k, s in var.services : k => {
      plane     = "internal"
      namespace = s.namespace
      selector  = s.selector
      ports     = s.ports
      sources   = s.sources != null ? s.sources : local.sources
      host      = s.host
      } }, { for k, c in local.hosted_clusters : "hosted-${k}" => {
      # The endpoint of a hosted control plane (ADR-0022, D3, D9): API and konnectivity, admitted
      # to that tenant and to the administrators alone, in front of the control plane's pods.
      plane     = "internal"
      namespace = "hosted-${k}"
      selector  = { "kamaji.clastix.io/name" = k }
      ports     = [6443, 8132]
      sources   = distinct(concat(c.sources, var.admin.sources))
      host      = c.host
  } })
  reserved_hosts = var.service_addresses.reserved_hosts

  hosted = var.hosted_control_planes == null ? null : {
    manifests = module.hosted[0].manifests
    scripts   = module.hosted[0].scripts
  }

  site             = var.site
  zones            = var.zones
  volume_zones     = var.volume_zones
  image            = var.image
  flavor           = var.flavor
  boot_volume_size = var.boot_volume_size
  cluster_cidr     = var.cluster_cidr
  dns_nameservers  = var.dns_nameservers
  network_mtu      = var.network_mtu
  egress_network   = var.egress_network
  plane_attachment = var.plane_attachment
  admin_network    = var.admin_network
  admin            = var.admin
  bootstrap        = var.bootstrap
  cluster          = var.cluster
  monitoring       = var.monitoring
  certificates     = var.certificates
}

# Hosted control planes (ADR-0022): Kamaji, its datastores and the hosted clusters, rendered for the
# cluster's manifests; each control plane advertises its entry.
locals {
  hosted_clusters = var.hosted_control_planes == null ? {} : var.hosted_control_planes.clusters
}

module "hosted" {
  count  = var.hosted_control_planes == null ? 0 : 1
  source = "../../../modules/hosted-control-plane"

  versions = {
    for k in ["kamaji", "kamaji_archive_sha256", "kamaji_provider", "kamaji_etcd", "kamaji_image", "occm_image", "cilium",
    "cinder_csi", "cinder_csi_image", "csi_attacher", "csi_provisioner", "csi_resizer", "csi_livenessprobe"] : k => module.cluster.versions[k]
  }
  addons_label = "platform.example.org/addons"
  datastores   = var.hosted_control_planes.datastores
  clusters = { for k, c in local.hosted_clusters : k => {
    address            = module.cluster.entries["hosted-${k}"]
    network            = c.network
    subnet             = c.subnet
    cidr               = c.cidr
    zones              = coalesce(c.zones, var.zones)
    kubernetes_version = c.kubernetes_version
    node_image         = c.node_image
    replicas           = c.replicas
    datastore          = c.datastore
    workers            = c.workers
    pod_mtu            = var.network_mtu == null ? 0 : var.network_mtu - 50
  } }
}

# The names of the HTTP services, in the zone of the internal names, when the cloud has Designate
# and the zone is owned by or shared with this project (ADR-0010, D3): dns = "designate". With
# dns = "output", none is written; the dns_records output gives them in both cases (ADR-0016, D2).
module "names" {
  count  = var.internal_zone != null && var.dns == "designate" ? 1 : 0
  source = "git::https://github.com/CyprisTech/terraform-openstack-tenant.git//modules/dns?ref=v0.1.9"

  records = {
    for d in var.cluster.domains : d => {
      zone_id   = var.internal_zone.id
      zone_name = var.internal_zone.name
      name      = trimsuffix(d, ".${trimsuffix(var.internal_zone.name, ".")}")
      type      = "A"
      records   = [module.cluster.entries.internal]
      ttl       = var.internal_zone.ttl
    }
  }
}

# The host numbers of the entries on a plane without NAT are distinct: two load balancers cannot
# request the same address.
resource "terraform_data" "service_hosts" {
  lifecycle {
    precondition {
      condition     = length(compact([for h in concat([var.service_addresses.ingress, var.service_addresses.echo], [for s in var.services : s.host], [for c in local.hosted_clusters : c.host]) : h == null ? "" : tostring(h)])) == length(distinct(compact([for h in concat([var.service_addresses.ingress, var.service_addresses.echo], [for s in var.services : s.host], [for c in local.hosted_clusters : c.host]) : h == null ? "" : tostring(h)])))
      error_message = "The host numbers of the ingress, the echo, the services and the hosted control planes must be distinct."
    }
  }
}
