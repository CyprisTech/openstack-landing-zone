# Hosted control planes (ADR-0022), with a mocked provider: no cloud is needed. The manifests
# are rendered by OpenTofu, so the test reads them.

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
    domains              = ["services.example.org"]
  }
  certificates = {
    directory_url = "https://acme.example.org/directory"
    email         = "ops@example.org"
    dns = {
      provider = "rfc2136"
      settings = { nameserver = "192.0.2.53:53", tsig_key_name = "acme", tsig_algorithm = "hmac-sha256", tsig_secret = "c2VjcmV0" }
    }
  }
  plane_attachment = {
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
  zones = ["az1"]
  hosted_control_planes = {
    clusters = {
      web = {
        sources            = ["192.0.2.18/32"]
        host               = 12
        network            = "t1-web"
        subnet             = "t1-web-main"
        cidr               = "10.21.0.0/24"
        kubernetes_version = "v1.36.5"
        node_image         = "ubuntu-2404-kube-v1.36.5"
        workers            = { count = 2, flavor = "m1.medium" }
      }
    }
  }
}

run "an_entry_per_hosted_cluster" {
  command = plan

  assert {
    condition     = strcontains(module.cluster.manifests["services.yaml"], "name: hosted-web\n  namespace: hosted-web") && strcontains(module.cluster.manifests["services.yaml"], "loadBalancerSourceRanges: [\"192.0.2.18/32\",\"192.0.2.10/32\"]")
    error_message = "The hosted cluster's entry, in its namespace, admits its tenant and the administrators alone."
  }

  assert {
    condition     = strcontains(module.cluster.manifests["services.yaml"], "port: 6443") && strcontains(module.cluster.manifests["services.yaml"], "port: 8132")
    error_message = "The entry serves the API and konnectivity."
  }

  assert {
    condition     = keys(output.hosted_control_planes) == ["web"] && output.hosted_control_planes.web == module.cluster.entries["hosted-web"]
    error_message = "Output hosted_control_planes gives the endpoint of each hosted cluster."
  }
}

run "the_control_plane_advertises_its_entry" {
  command = plan

  assert {
    condition     = toset([for k in keys(module.cluster.manifests) : k if startswith(k, "hosted-")]) == toset(["hosted-datastores.yaml", "hosted-cluster-web.yaml"])
    error_message = "The cluster's manifests carry the datastores and one file per hosted cluster."
  }

  assert {
    condition     = strcontains(module.cluster.manifests["hosted-cluster-web.yaml"], "advertiseAddress: ${module.cluster.entries["hosted-web"]}")
    error_message = "The control plane advertises the address of its entry."
  }

  assert {
    condition     = strcontains(module.cluster.scripts["hosted-control-planes.sh"], "kubectl apply -f manifests/hosted-cluster-web.yaml") && strcontains(module.cluster.scripts["hosted-control-planes.sh"], "--set telemetry.disabled=true") && strcontains(module.cluster.scripts["update-cluster.sh"], "./hosted-control-planes.sh")
    error_message = "update-cluster.sh runs hosted-control-planes.sh, which installs Kamaji without telemetry, then each hosted cluster."
  }
}

run "nothing_without_hosted_control_planes" {
  command = plan

  variables {
    hosted_control_planes = null
  }

  assert {
    condition     = length([for k in keys(module.cluster.manifests) : k if startswith(k, "hosted-")]) == 0 && !strcontains(module.cluster.scripts["update-cluster.sh"], "./hosted-control-planes.sh") && !contains(keys(module.cluster.scripts), "hosted-control-planes.sh")
    error_message = "Without hosted control planes, nothing changes."
  }
}

run "rejects_a_hosted_cluster_without_sources" {
  command = plan

  variables {
    hosted_control_planes = {
      clusters = {
        web = {
          sources = [], network = "n", subnet = "s", cidr = "10.23.0.0/24", kubernetes_version = "v1.36.5", node_image = "i",
          workers = { count = 1, flavor = "f" }
        }
      }
    }
  }

  expect_failures = [var.hosted_control_planes]
}
