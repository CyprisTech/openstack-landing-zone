# Hosted control plane (ADR-0022, D1), with a mocked provider: no cloud is needed.
# The stack creates the network and its routers, no cluster.

mock_provider "openstack" {
  mock_resource "openstack_networking_port_v2" {
    defaults = { all_fixed_ips = ["192.0.2.10"] }
  }
  mock_resource "openstack_networking_floatingip_v2" {
    defaults = { address = "203.0.113.10" }
  }
  mock_resource "openstack_lb_loadbalancer_v2" {
    defaults = { vip_address = "192.0.2.20", vip_port_id = "00000000-0000-0000-0000-000000000020" }
  }
  mock_data "openstack_networking_network_v2" {
    defaults = { id = "00000000-0000-0000-0000-000000000030" }
  }
  mock_data "openstack_networking_subnet_v2" {
    defaults = { id = "00000000-0000-0000-0000-000000000031", cidr = "203.0.113.0/24" }
  }
}

variables {
  egress         = "router"
  cloud          = "example"
  exposure       = "entry-point"
  site           = "site-a"
  image          = "ubuntu-24.04"
  flavor         = "m1.medium"
  egress_network = { network = "public", subnet = "public" }
  network_mtu    = 1362
  admin_network  = { network = "intranet", subnet = "intranet", cidr = "203.0.113.0/24" }
  admin          = { users = { ops = ["ssh-ed25519 AAAA ops@example.org"] }, sources = ["192.0.2.10/32"] }
  cluster = {
    node_image           = "ubuntu-2404-kube-v1.36.5"
    control_plane_flavor = "m1.medium"
    worker_flavor        = "m1.medium"
    worker_count         = 4
    domains              = ["apps.example.org"]
  }
  certificates = {
    directory_url = "https://acme.example.org/directory"
    email         = "ops@example.org"
    dns = {
      provider = "rfc2136"
      settings = { nameserver = "192.0.2.53:53", tsig_key_name = "acme", tsig_algorithm = "hmac-sha256", tsig_secret = "c2VjcmV0" }
    }
  }
  zones = ["az-1"]
  plane_attachment = {
    publication = {
      mode         = "gateway"
      nat          = false
      cidr         = "198.18.0.0/24" # a test range, apart from the other planes
      network_id   = "00000000-0000-0000-0000-000000000005"
      network_name = "publication"
      subnet_id    = "00000000-0000-0000-0000-000000000006"
    }
    internal = {
      mode         = "gateway"
      nat          = false
      cidr         = "192.0.2.0/24"
      network_id   = "00000000-0000-0000-0000-000000000001"
      network_name = "internal"
      subnet_id    = "00000000-0000-0000-0000-000000000002"
    }
    observability = {
      mode         = "gateway"
      nat          = false
      cidr         = "198.51.100.0/24"
      network_id   = "00000000-0000-0000-0000-000000000003"
      network_name = "observability"
      subnet_id    = "00000000-0000-0000-0000-000000000004"
    }
  }
}

run "hosted_creates_the_network_only" {
  command = plan

  variables {
    control_plane = "hosted"
    exposure      = "none"
    image         = null
    flavor        = null
    cluster       = null
  }

  assert {
    condition     = length(module.cluster) == 0 && output.manifests == {} && output.scripts == {} && output.bootstrap == null
    error_message = "A hosted cluster has no cluster in this stack: no bootstrap instance, no manifests."
  }

  assert {
    condition     = output.hosted.network == "site-a-hosted" && output.hosted.subnet == "site-a-hosted-main" && output.hosted.cidr == "10.24.0.0/24" && one(output.hosted.sources) == "10.24.0.0/24"
    error_message = "Output hosted gives the shared cluster's stack the network, the subnet, the range and the sources on a plane without NAT."
  }

  assert {
    condition     = one(output.internal_sources) == "10.24.0.0/24" && toset(keys(module.hosted_planes[0].routers)) == toset(["internal", "transit"])
    error_message = "The workers join the internal services plane, and only it, beside their egress (the transit router holds the routes)."
  }
}

run "hosted_is_private" {
  command = plan

  variables {
    control_plane = "hosted"
    exposure      = "entry-point"
  }

  expect_failures = [terraform_data.exposure]
}

run "instances_need_the_bootstrap_inputs" {
  command = plan

  variables {
    exposure = "none"
    cluster  = null
  }

  expect_failures = [terraform_data.exposure]
}
