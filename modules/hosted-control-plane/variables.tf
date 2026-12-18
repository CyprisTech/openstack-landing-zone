variable "versions" {
  description = <<-EOT
    Pinned versions, set by the calling cluster module: the Kamaji edge build (the chart is taken
    from the source archive of its tag, verified by its SHA-256: Kamaji publishes no chart for edge
    builds), its Cluster API control plane provider, the kamaji-etcd chart of the datastores, the
    images (tag@digest) of Kamaji, of the OpenStack cloud controller and of the Cinder CSI
    controller with its sidecars, and the Cilium and Cinder CSI charts of the hosted clusters.
  EOT
  type = object({
    kamaji                = string
    kamaji_archive_sha256 = string
    kamaji_provider       = string
    kamaji_etcd           = string
    kamaji_image          = string
    occm_image            = string
    cilium                = string
    cinder_csi            = string
    cinder_csi_image      = string
    csi_attacher          = string
    csi_provisioner       = string
    csi_resizer           = string
    csi_livenessprobe     = string
  })
}

variable "addons_label" {
  description = "Label of the shared cluster's Cluster object that selects its own add-ons (the datastores are installed with them)."
  type        = string
}

variable "datastores" {
  description = <<-EOT
    The etcd datastores of Kamaji, keyed by name; each hosted cluster names one (ADR-0022, D6). A
    shared datastore isolates its tenants by an etcd user each; a dedicated one isolates their
    load, their failures and their restores, at the price of its own members.
    - replicas: etcd members (3 keeps a quorum when one is lost).
    - size: size of each member's volume.
    - dedicated: serves one cluster only (Kamaji's exclusive DataStore): that control plane compacts
      etcd itself. A shared datastore leaves compaction to etcd: since Kubernetes 1.34, the
      continuation tokens of paginated lists then never expire.
  EOT
  type = map(object({
    replicas  = optional(number, 3)
    size      = optional(string, "8Gi")
    dedicated = optional(bool, false)
  }))
}

variable "clusters" {
  description = <<-EOT
    The hosted clusters, keyed by name: their control plane runs in the shared cluster, their
    workers in the tenant's project (ADR-0022).
    - address: the entry of the shared cluster's stack that serves the control plane (API 6443,
      konnectivity 8132), advertised to the workers.
    - network, subnet, cidr: the tenant's network and subnet, where the workers run, and the
      subnet's range (the internal load balancers of the cluster admit sources within it).
    - zones: compute zones of the workers, one machine deployment each.
    - kubernetes_version, node_image: version of the control plane and the workers, and the image
      built for it (visible in the tenant's project).
    - replicas: control plane replicas (pods in the shared cluster).
    - datastore: a key of datastores.
    - workers: count (spread over the zones), flavor, root_volume_size (0: the flavor's disk).
    - pod_cidr, service_cidr, pod_mtu: networks of the cluster and the MTU of its pod network.
  EOT
  type = map(object({
    address            = string
    network            = string
    subnet             = string
    cidr               = string
    zones              = list(string)
    kubernetes_version = string
    node_image         = string
    replicas           = optional(number, 2)
    datastore          = optional(string, "default")
    workers = object({
      count            = number
      flavor           = string
      root_volume_size = optional(number, 0)
    })
    pod_cidr     = optional(string, "10.244.0.0/16")
    service_cidr = optional(string, "10.97.0.0/16")
    pod_mtu      = optional(number, 0)
  }))

  validation {
    condition     = alltrue([for k, c in var.clusters : can(regex("^[a-z0-9][a-z0-9-]{0,30}$", k))])
    error_message = "Hosted cluster names are 1 to 31 lowercase letters, digits or dashes: they name a namespace and OpenStack objects."
  }
  validation {
    condition     = alltrue([for c in var.clusters : length(c.zones) > 0 && c.workers.count >= length(c.zones)])
    error_message = "Each hosted cluster needs at least one zone and one worker per zone."
  }
  validation {
    condition     = alltrue([for c in var.clusters : can(cidrhost(c.cidr, 0))])
    error_message = "Each hosted cluster's cidr is the range of its subnet, a CIDR."
  }
}
