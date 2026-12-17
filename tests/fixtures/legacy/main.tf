# A project of the organisation, kept as it is (docs/guides/existing-projects.md, "Connect"): one
# instance on its own network, with its own security group (SSH from its bastion only), its own
# egress router and its own administration bastion. Its state is its owner's: `lz` attaches the
# project to the planes (shared/planes, type "existing") and never touches what is here. The owner
# joins the planes from the project, as the planes contract says (docs/reference/planes-contract.md),
# with the module plane-attachment: this is that step, written as an owner's own configuration.

locals {
  boot = var.boot_volume_size == null ? { source = "image" } : { source = "volume", size = var.boot_volume_size }

  name = "${var.site}-legacy"

  # The project's service (var.service): HTTPS on port 443 (nginx, the snakeoil certificate of the
  # image) whose page names the project, and the data on its own volume, a marker file written once
  # with its checksum. The commands wait for the volume: a marker written before the mount would land
  # on the root disk, hidden by the mount.
  service = var.service != null
  record  = try(var.service.record, null)
  page_files = {
    "/srv/www/index.html" = { content = "legacy: the page of ${local.name}\n" }
    "/etc/nginx/conf.d/legacy.conf" = { content = <<-CONF
      server {
        listen 443 ssl default_server;
        ssl_certificate     /etc/ssl/certs/ssl-cert-snakeoil.pem;
        ssl_certificate_key /etc/ssl/private/ssl-cert-snakeoil.key;
        root /srv/www;
      }
    CONF
    }
  }
  page_commands = [
    "until mountpoint -q /srv/data; do sleep 2; done",
    "test -f /srv/data/marker || head -c 1048576 /dev/urandom > /srv/data/marker",
    "cd /srv/data && { test -f marker.sha256 || sha256sum marker > marker.sha256; }",
    "systemctl restart nginx",
  ]
  page_rules = { for i, cidr in try(var.service.sources, []) : "page-${i}" => {
    direction = "ingress", protocol = "tcp", port_min = 443, port_max = 443, remote_ip_prefix = cidr
  } }
}

module "planes" {
  source = "../../../modules/plane-attachment"

  # The planes of the attachment: none when the owner has detached the project.
  planes         = [for plane in ["observability", "internal"] : plane if contains(keys(var.plane_attachment), plane)]
  attachment     = var.plane_attachment
  instances      = [local.name]
  exposure       = {}
  default_router = "egress"
}

module "bastion" {
  source = "../../../modules/bastion"

  name          = "${local.name}-bastion"
  bastion       = var.bastion
  placement     = var.bastion_placement
  admin_network = "${local.name}-admin"
  default_cidr  = "10.26.0.0/28"
  network       = local.name
  port          = "legacy"
  egress        = { pool = "egress", network = var.egress_network.network }
  users         = var.users
  instance = {
    az     = var.zones[0]
    image  = var.image
    flavor = var.flavor
    boot   = local.boot
  }
  mtu             = var.network_mtu
  dns_nameservers = var.dns_nameservers
}

module "cloudinit" {
  source = "git::https://github.com/CyprisTech/terraform-openstack-tenant.git//modules/cloudinit?ref=v0.1.9"

  hostname     = local.name
  users        = { for login, keys in var.users : login => { ssh_authorized_keys = keys, sudo = true } }
  extra_config = { apt = { conf = "Acquire::Retries \"10\";\n" } }

  disks       = local.service ? { data = { device = "/dev/vdb", mountpoint = "/srv/data", label = "legacy-data" } } : {}
  packages    = local.service ? ["nginx", "ssl-cert"] : []
  write_files = local.service ? local.page_files : {}
  runcmd      = local.service ? local.page_commands : []
}

module "legacy" {
  source = "git::https://github.com/CyprisTech/terraform-openstack-tenant.git?ref=v0.1.9"

  tenant = {
    existing = {
      networks = merge({
        egress = { name = var.egress_network.network, subnets = { for k, s in { main = var.egress_network.subnet } : k => { name = s } if s != null } }
      }, module.planes.networks, module.bastion.existing_networks)
    }
    networks = merge({
      (local.name) = {
        mtu     = var.network_mtu
        subnets = { main = { cidr = var.cidr, dns_nameservers = var.dns_nameservers } }
        routers = merge({
          egress = { external_network = "egress", internal_subnet = "main" }
        }, module.planes.routers)
      }
    }, module.bastion.networks)
    security_groups = merge({
      (local.name) = {
        description = "The project's own rules, kept as they are: SSH from the bastion, the page from its sources"
        rules       = merge(module.bastion.ssh_rules, local.page_rules)
      }
    }, module.bastion.security_groups)
    instances = merge({
      (local.name) = {
        az        = var.zones[0], flavor = var.flavor, image = var.image
        boot      = local.boot
        user_data = module.cloudinit.rendered
        volumes   = local.service ? { data = { size = var.service.volume_size, az = var.service.volume_zone } } : {}
        ports = {
          main = {
            network     = local.name, subnet = "main", security_groups = [local.name]
            floating_ip = module.planes.ports[local.name].floating_ip
            # The page's floating IP, on the egress network: the address of the service before the move.
            extra_floating_ips = local.service ? { page = { pool = "egress", subnet = var.egress_network.subnet != null ? "main" : null } } : {}
          }
        }
      }
    }, module.bastion.instances)
  }
}

# The record of the service's name, written by the owner in a zone of the organisation: on the page
# before the move, on the entry point after (target), the last change of the move.
data "openstack_dns_zone_v2" "service" {
  count = local.record != null && try(local.record.zone_id, null) == null ? 1 : 0
  name  = "${trimsuffix(local.record.zone, ".")}."
}

resource "openstack_dns_recordset_v2" "service" {
  count   = local.record != null ? 1 : 0
  zone_id = coalesce(local.record.zone_id, try(data.openstack_dns_zone_v2.service[0].id, null))
  name    = "${local.record.name}.${trimsuffix(local.record.zone, ".")}."
  type    = "A"
  ttl     = local.record.ttl
  records = [coalesce(local.record.target, module.legacy.instances[local.name].ports["main"].floating_ips["page"])]
}
