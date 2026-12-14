# A project of the organisation, kept as it is (docs/guides/existing-projects.md, "Connect"): one
# instance on its own network, with its own security group (SSH from its bastion only), its own
# egress router and its own administration bastion. Its state is its owner's: `lz` attaches the
# project to the planes (shared/planes, type "existing") and never touches what is here. The owner
# joins the planes from the project, as the planes contract says (docs/reference/planes-contract.md),
# with the module plane-attachment: this is that step, written as an owner's own configuration.

locals {
  boot = var.boot_volume_size == null ? { source = "image" } : { source = "volume", size = var.boot_volume_size }

  name = "${var.site}-legacy"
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
  source = "git::https://github.com/CyprisTech/terraform-openstack-tenant.git//modules/cloudinit?ref=v0.1.6"

  hostname     = local.name
  users        = { for login, keys in var.users : login => { ssh_authorized_keys = keys, sudo = true } }
  extra_config = { apt = { conf = "Acquire::Retries \"10\";\n" } }
}

module "legacy" {
  source = "git::https://github.com/CyprisTech/terraform-openstack-tenant.git?ref=v0.1.6"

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
        description = "The project's own rule, kept as it is: SSH from the bastion"
        rules       = module.bastion.ssh_rules
      }
    }, module.bastion.security_groups)
    instances = merge({
      (local.name) = {
        az        = var.zones[0], flavor = var.flavor, image = var.image
        boot      = local.boot
        user_data = module.cloudinit.rendered
        ports = {
          main = {
            network     = local.name, subnet = "main", security_groups = [local.name]
            floating_ip = module.planes.ports[local.name].floating_ip
          }
        }
      }
    }, module.bastion.instances)
  }
}
