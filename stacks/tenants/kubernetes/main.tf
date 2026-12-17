# Kubernetes tenant: a Kubernetes cluster created by Cluster API with the OpenStack provider
# (ADR-0002), in a tenant project, published through the shared entry point, exposed directly with
# its own public floating IP (ADR-0006, D2), or private, with no ingress (ADR-0016, D1). The
# cluster itself is built by modules/kubernetes-cluster.

locals {
  public  = var.exposure == "public"
  exposed = var.exposure != "none"
  hosted  = var.control_plane == "hosted"
  # The cluster of this project, when its inputs are given (a precondition below requires them).
  instances = !local.hosted && var.image != null && var.flavor != null && var.cluster != null
}

module "cluster" {
  count  = local.instances ? 1 : 0
  source = "../../../modules/kubernetes-cluster"

  name = "${var.site}-published"
  # The publication plane only through the entry point; the internal services plane when the
  # stack's attachment has it.
  planes = concat(var.exposure == "entry-point" ? ["publication"] : [], ["observability"], contains(keys(var.plane_attachment), "internal") ? ["internal"] : [])

  # The tenant's service address (ADR-0006, D1): its public ingress, reached by the entry point
  # only, which sends a PROXY protocol header; or, exposed directly, a floating IP of
  # egress_network reached from anywhere. A private cluster has no ingress.
  ingresses = { for k, v in {
    public = {
      plane          = local.public ? "egress" : "publication"
      sources        = local.public ? ["0.0.0.0/0"] : var.edge_sources
      proxy_protocol = !local.public
      domains        = var.cluster.domains
      namespace      = "traefik"
      tls_secret     = "published-tls"
      host           = var.service_addresses.ingress
    }
  } : k => v if local.exposed }
  # The layer 4 services you declare: each one at a public floating IP of egress_network.
  services = { for k, s in var.services : k => {
    plane     = "egress"
    namespace = s.namespace
    selector  = s.selector
    ports     = s.ports
    sources   = s.sources
  } }
  reserved_hosts = var.service_addresses.reserved_hosts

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

resource "terraform_data" "exposure" {
  lifecycle {
    precondition {
      condition     = var.exposure != "none" || length(var.services) == 0
      error_message = "A private cluster (exposure = \"none\") has no entry: services must be empty."
    }
    precondition {
      condition     = var.exposure != "entry-point" || length(var.edge_sources) > 0
      error_message = "exposure = \"entry-point\" needs edge_sources: output publication_sources of stack shared/entry-point."
    }
    precondition {
      condition     = local.hosted || (var.image != null && var.flavor != null && var.cluster != null)
      error_message = "control_plane = \"instances\" needs image, flavor (the bootstrap instance) and cluster."
    }
    precondition {
      condition     = !local.hosted || (var.exposure == "none" && length(var.services) == 0)
      error_message = "A hosted cluster is private: exposure = \"none\", no services."
    }
    precondition {
      condition     = !local.hosted || contains(keys(var.plane_attachment), "internal")
      error_message = "A hosted cluster joins the internal services plane, where the entry of its control plane is: plane_attachment needs internal."
    }
  }
}

# Hosted control plane (ADR-0022, D1): the cluster's network and its routers, no cluster. The
# workers join the internal services plane, where the entry of their control plane is; their
# default route is their own router to egress_network (images, packages). Nothing else: no
# bootstrap instance, no floating IP, no server group, no load balancer.
module "hosted_planes" {
  count  = local.hosted ? 1 : 0
  source = "../../../modules/plane-attachment"

  planes         = ["internal"]
  attachment     = var.plane_attachment
  default_router = "egress"
}

module "hosted_network" {
  count  = local.hosted ? 1 : 0
  source = "git::https://github.com/CyprisTech/terraform-openstack-tenant.git?ref=v0.1.9"

  tenant = {
    existing = {
      networks = merge({
        egress = { name = var.egress_network.network, subnets = { for k, s in { main = var.egress_network.subnet } : k => { name = s } if s != null } }
      }, module.hosted_planes[0].networks)
    }
    networks = {
      (local.hosted_network) = {
        mtu = var.network_mtu
        subnets = {
          main = { cidr = var.cluster_cidr, dns_nameservers = var.dns_nameservers }
        }
        routers = merge({
          egress = { external_network = "egress", internal_subnet = "main" }
        }, module.hosted_planes[0].routers)
      }
    }
  }
}

locals {
  hosted_network = "${var.site}-hosted"
}

data "openstack_networking_router_v2" "hosted_internal" {
  count     = local.hosted && try(var.plane_attachment.internal.nat, false) ? 1 : 0
  router_id = module.hosted_network[0].networks[local.hosted_network].routers["internal"].id
}
