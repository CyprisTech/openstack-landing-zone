variable "cloud" { type = string }

variable "site" { type = string }

variable "zones" {
  description = "Availability zones; the instance runs in the first."
  type        = list(string)
}

variable "image" { type = string }

variable "flavor" { type = string }

variable "boot_volume_size" {
  description = "Size in GB of the boot volume; null: the image's ephemeral disk."
  type        = number
  default     = null
}

variable "network_mtu" {
  description = "MTU of the project's networks (1362 when the overlay runs over WireGuard)."
  type        = number
  default     = 1442
}

variable "dns_nameservers" {
  description = "Resolvers of the project's subnet; empty: those of the cloud."
  type        = list(string)
  default     = []
}

variable "plane_attachment" {
  description = "The project's entry of the attachments output of stack shared/planes (role tenant on observability, and on internal when the attachment has it)."
  type = map(object({
    mode         = string
    nat          = bool
    cidr         = string
    network_id   = string
    network_name = string
    subnet_id    = string
    routes = optional(list(object({
      destination = string
      next_hop    = string
    })), [])
  }))
}

variable "cidr" {
  description = "Range of the project's network; on a hub plane, the attachment's cidr in shared/planes."
  type        = string
  default     = "10.25.0.0/24"
}

variable "egress_network" {
  description = "External network giving the default route (package and image download). subnet: optional, the subnet of that network to look up by name."
  type = object({
    network = string
    subnet  = optional(string)
  })
}

variable "bastion" {
  description = "Administration bastion: floating IP on external_network, SSH from ssh_cidrs."
  type = object({
    external_network = object({
      network = string
      subnet  = optional(string)
    })
    ssh_cidrs = list(string)
  })
}

variable "users" {
  description = "SSH users (login => public keys, sudo granted), on the bastion and the instance."
  type        = map(list(string))
}

variable "bastion_placement" {
  description = "Where the bastion lives: \"own-network\" (default) or \"stack-network\" (see modules/bastion)."
  type        = string
  default     = "own-network"

  validation {
    condition     = contains(["own-network", "stack-network"], var.bastion_placement)
    error_message = "bastion_placement is \"own-network\" or \"stack-network\"."
  }
}
