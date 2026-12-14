output "address" {
  description = "Address of the instance on its network, reached through the bastion (SSH)."
  value       = module.legacy.instances[local.name].ports["main"].ip
}

output "instances" {
  description = "The instance of the project: name => address on its network (the probe of lz check)."
  value       = { (local.name) = module.legacy.instances[local.name].ports["main"].ip }
}

output "bastion" {
  description = "Floating IP of the bastion on the administration network."
  value       = module.legacy.instances["${local.name}-bastion"].ports[module.bastion.floating_ip_port].floating_ip
}
