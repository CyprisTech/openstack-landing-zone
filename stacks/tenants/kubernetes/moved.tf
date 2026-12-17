# Up to v0.3, the cluster was declared in this stack; it lives in modules/kubernetes-cluster since.
moved {
  from = module.planes
  to   = module.cluster[0].module.planes
}

moved {
  from = module.admission
  to   = module.cluster[0].module.admission
}

moved {
  from = terraform_data.checks
  to   = module.cluster[0].terraform_data.checks
}

moved {
  from = openstack_networking_floatingip_v2.ingress[0]
  to   = module.cluster[0].openstack_networking_floatingip_v2.entry["public"]
}

# Up to v0.3 state: chained with the moved block of the module (module.platform to module.tenant).
# Targeting module.cluster.module.tenant directly is rejected at plan: "Ambiguous move statements".
moved {
  from = module.platform
  to   = module.cluster[0].module.platform
}

moved {
  from = module.cloudinit
  to   = module.cluster[0].module.cloudinit
}

# Since ADR-0022, the cluster has a count (none when its control plane is hosted).
moved {
  from = module.cluster
  to   = module.cluster[0]
}
