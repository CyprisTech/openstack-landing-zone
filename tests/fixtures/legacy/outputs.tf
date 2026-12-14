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

output "page" {
  description = "Floating IP of the project's page (HTTPS, port 443), with service; null without."
  value       = local.service ? module.legacy.instances[local.name].ports["main"].floating_ips["page"] : null
}

output "record" {
  description = "The record of the service's name and the address it points to, with service.record; null without."
  value       = local.record != null ? { name = openstack_dns_recordset_v2.service[0].name, address = one(openstack_dns_recordset_v2.service[0].records) } : null
}
