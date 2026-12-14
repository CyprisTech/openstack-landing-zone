# Test project of type `existing`

A project of the organisation, kept as it is: one instance on its own network, a security group that admits SSH from its bastion only, its own egress router and its own bastion. Its **state is its owner's**: [`lz`](../../../tools/landing-zone/README.md) attaches the project to the planes (`shared/planes`, type `existing`) and never touches what is here. The owner joins the planes from the project, as the [planes contract](../../../docs/reference/planes-contract.md) says, with the module [`plane-attachment`](../../../modules/plane-attachment): this is that step, written as an owner's own configuration ([Connect](../../../docs/guides/existing-projects.md#connect-step-by-step)).

The campaign applies it when its configuration has a clouds entry named `legacy` ([test procedure](../../../docs/maintainers/test-procedure.md#the-project-of-type-existing-optional-scene)). Its inputs are those of the [receiver fixture](../receiver/README.md); `plane_attachment` is the project's entry of the `attachments` output of `shared/planes`, and an empty map detaches the project from the planes.

```bash
cat > terraform.tfvars <<'VARS'   # git-ignored
cloud = "..."; site = "site-a"; zones = ["..."]; image = "..."; flavor = "..."; boot_volume_size = 8; network_mtu = 1362
egress_network = { network = "public", subnet = "public-subnet" }
bastion        = { external_network = { network = "intranet", subnet = "intranet" }, ssh_cidrs = ["192.0.2.10/32"] }
users          = { ops = ["ssh-ed25519 AAAA..."] }
VARS
tofu -chdir=../../../stacks/shared/planes output -json attachments | jq '{plane_attachment: .legacy.planes}' > planes.auto.tfvars.json
tofu init && tofu apply
```

<!-- BEGIN_TF_DOCS -->
### Requirements

| Name | Version |
| ---- | ------- |
| terraform | >= 1.9 |
| openstack | ~> 3.2 |

### Modules

| Name | Source | Version |
| ---- | ------ | ------- |
| bastion | ../../../modules/bastion | n/a |
| cloudinit | git::https://github.com/CyprisTech/terraform-openstack-tenant.git//modules/cloudinit | v0.1.6 |
| legacy | git::https://github.com/CyprisTech/terraform-openstack-tenant.git | v0.1.6 |
| planes | ../../../modules/plane-attachment | n/a |

### Inputs

| Name | Description | Type | Default | Required |
| ---- | ----------- | ---- | ------- | :------: |
| bastion | Administration bastion: floating IP on external\_network, SSH from ssh\_cidrs. | <pre>object({<br/>    external_network = object({<br/>      network = string<br/>      subnet  = optional(string)<br/>    })<br/>    ssh_cidrs = list(string)<br/>  })</pre> | n/a | yes |
| cloud | n/a | `string` | n/a | yes |
| egress\_network | External network giving the default route (package and image download). subnet: optional, the subnet of that network to look up by name. | <pre>object({<br/>    network = string<br/>    subnet  = optional(string)<br/>  })</pre> | n/a | yes |
| flavor | n/a | `string` | n/a | yes |
| image | n/a | `string` | n/a | yes |
| plane\_attachment | The project's entry of the attachments output of stack shared/planes (role tenant on observability, and on internal when the attachment has it). | <pre>map(object({<br/>    mode         = string<br/>    nat          = bool<br/>    cidr         = string<br/>    network_id   = string<br/>    network_name = string<br/>    subnet_id    = string<br/>    routes = optional(list(object({<br/>      destination = string<br/>      next_hop    = string<br/>    })), [])<br/>  }))</pre> | n/a | yes |
| site | n/a | `string` | n/a | yes |
| users | SSH users (login => public keys, sudo granted), on the bastion and the instance. | `map(list(string))` | n/a | yes |
| zones | Availability zones; the instance runs in the first. | `list(string)` | n/a | yes |
| bastion\_placement | Where the bastion lives: "own-network" (default) or "stack-network" (see modules/bastion). | `string` | `"own-network"` | no |
| boot\_volume\_size | Size in GB of the boot volume; null: the image's ephemeral disk. | `number` | `null` | no |
| cidr | Range of the project's network; on a hub plane, the attachment's cidr in shared/planes. | `string` | `"10.25.0.0/24"` | no |
| dns\_nameservers | Resolvers of the project's subnet; empty: those of the cloud. | `list(string)` | `[]` | no |
| network\_mtu | MTU of the project's networks (1362 when the overlay runs over WireGuard). | `number` | `1442` | no |

### Outputs

| Name | Description |
| ---- | ----------- |
| address | Address of the instance on its network, reached through the bastion (SSH). |
| bastion | Floating IP of the bastion on the administration network. |
| instances | The instance of the project: name => address on its network (the probe of lz check). |
<!-- END_TF_DOCS -->
