# The manifests of the hosted control planes, rendered without a cloud (ADR-0022).

variables {
  versions = {
    kamaji                = "26.12.3-edge"
    kamaji_archive_sha256 = "0000000000000000000000000000000000000000000000000000000000000000"
    kamaji_provider       = "v0.22.0"
    kamaji_etcd           = "0.19.0"
    kamaji_image          = "26.12.3-edge@sha256:0000000000000000000000000000000000000000000000000000000000000000"
    occm_image            = "v1.36.0"
    cinder_csi            = "2.36.5"
    cinder_csi_image      = "v1.36.0"
    csi_attacher          = "v4.10.0"
    csi_provisioner       = "v5.3.0"
    csi_resizer           = "v1.14.0"
    csi_livenessprobe     = "v2.17.0"
    cilium                = "1.20.4"
  }
  addons_label = "platform.example.org/addons"
  datastores = {
    default = {}
    gold    = { replicas = 3, size = "16Gi", dedicated = true }
  }
  clusters = {
    web = {
      address            = "192.0.2.76"
      network            = "t1-web"
      subnet             = "t1-web-main"
      cidr               = "10.21.0.0/24"
      zones              = ["az1", "az2"]
      kubernetes_version = "v1.35.10"
      node_image         = "ubuntu-2404-kube-v1.35.10"
      workers            = { count = 3, flavor = "m1.medium" }
      pod_mtu            = 1312
    }
    data = {
      address            = "192.0.2.77"
      network            = "t1-data"
      subnet             = "t1-data-main"
      cidr               = "10.22.0.0/24"
      zones              = ["az1"]
      kubernetes_version = "v1.36.5"
      node_image         = "ubuntu-2404-kube-v1.36.5"
      datastore          = "gold"
      workers            = { count = 1, flavor = "m1.medium", root_volume_size = 20 }
    }
  }
}

run "one_file_per_cluster_and_the_datastores" {
  command = plan

  assert {
    condition     = toset(keys(output.manifests)) == toset(["hosted-datastores.yaml", "hosted-cluster-web.yaml", "hosted-cluster-data.yaml"])
    error_message = "One manifest per hosted cluster, plus the datastores."
  }

  assert {
    condition     = length(regexall("kind: HelmChartProxy", output.manifests["hosted-datastores.yaml"])) == 2 && strcontains(output.manifests["hosted-datastores.yaml"], "size: 16Gi")
    error_message = "One kamaji-etcd chart per datastore, with its size."
  }
}

run "workers_spread_over_the_zones" {
  command = plan

  assert {
    condition     = length(regexall("kind: MachineDeployment", output.manifests["hosted-cluster-web.yaml"])) == 2 && strcontains(output.manifests["hosted-cluster-web.yaml"], "name: web-az1\n  namespace: hosted-web\nspec:\n  clusterName: web\n  replicas: 2")
    error_message = "Three workers over two zones: two machine deployments, the first zone with two."
  }

  assert {
    condition     = strcontains(output.manifests["hosted-cluster-data.yaml"], "sizeGiB: 20") && !strcontains(output.manifests["hosted-cluster-web.yaml"], "rootVolume")
    error_message = "A root volume only when its size is set."
  }
}

run "the_entry_is_the_endpoint" {
  command = plan

  assert {
    condition = alltrue([for s in ["serviceType: ClusterIP", "advertiseAddress: 192.0.2.76", "host: 192.0.2.76", "dataStoreName: default", "MTU: 1312"] :
    strcontains(output.manifests["hosted-cluster-web.yaml"], s)])
    error_message = "Kamaji's Service stays inside; the entry is advertised and given to Cluster API OpenStack."
  }

  assert {
    condition     = strcontains(output.manifests["hosted-cluster-data.yaml"], "dataStoreName: gold") && !strcontains(output.manifests["hosted-cluster-data.yaml"], "MTU:")
    error_message = "The cluster names its datastore; no MTU when the pod MTU is not set."
  }
}

run "storage_and_load_balancers_without_the_credential_in_the_cluster" {
  command = plan

  assert {
    condition = alltrue([for s in ["name: web-csi-controller", "--provide-node-service=false", "secretName: web-cloud-conf", "csi-provisioner:v5.3.0"] :
    strcontains(output.manifests["hosted-cluster-web.yaml"], s)])
    error_message = "The CSI controller runs in the shared cluster, with the tenant's credential."
  }

  assert {
    condition     = strcontains(output.manifests["hosted-cluster-web.yaml"], "controllerPlugin:\n          replicas: 0") && !strcontains(output.manifests["hosted-cluster-web.yaml"], "[Global]")
    error_message = "The node plugin in the hosted cluster has no controller and no credential."
  }

  assert {
    condition     = strcontains(output.manifests["hosted-cluster-web.yaml"], "kind: ClusterResourceSet") && strcontains(output.manifests["hosted-cluster-web.yaml"], "cidr('10.21.0.0/24')") && strcontains(output.manifests["hosted-cluster-web.yaml"], "volumeBindingMode: WaitForFirstConsumer")
    error_message = "The cluster gets its default storage class and the admission policy of its load balancers, within its subnet."
  }
}

run "a_dedicated_datastore_is_exclusive" {
  command = plan

  assert {
    condition     = strcontains(output.manifests["hosted-datastores.yaml"], "exclusive: true") && strcontains(output.manifests["hosted-datastores.yaml"], "datastore-gold-2.datastore-gold.kamaji-system.svc.cluster.local:2379")
    error_message = "A dedicated datastore gets its own DataStore, exclusive, at the endpoints of its members."
  }

  assert {
    condition     = length(regexall("enabled: false", output.manifests["hosted-datastores.yaml"])) == 1 && length(regexall("kind: DataStore", output.manifests["hosted-datastores.yaml"])) == 1
    error_message = "The chart writes the DataStore of the shared datastore only."
  }
}

run "rejects_a_dedicated_datastore_for_two_clusters" {
  command = plan

  variables {
    clusters = {
      one = {
        address            = "192.0.2.76", network = "n", subnet = "s", cidr = "10.23.0.0/24", zones = ["az1"], datastore = "gold",
        kubernetes_version = "v1.36.5", node_image = "i", workers = { count = 1, flavor = "f" }
      }
      two = {
        address            = "192.0.2.77", network = "n", subnet = "s", cidr = "10.23.1.0/24", zones = ["az1"], datastore = "gold",
        kubernetes_version = "v1.36.5", node_image = "i", workers = { count = 1, flavor = "f" }
      }
    }
  }

  expect_failures = [terraform_data.datastores]
}

run "rejects_an_unknown_datastore" {
  command = plan

  variables {
    datastores = { default = {} }
  }

  expect_failures = [terraform_data.datastores]
}

run "rejects_a_cluster_without_a_worker_per_zone" {
  command = plan

  variables {
    clusters = {
      web = {
        address            = "192.0.2.76", network = "n", subnet = "s", cidr = "10.23.0.0/24", zones = ["az1", "az2"],
        kubernetes_version = "v1.35.10", node_image = "i", workers = { count = 1, flavor = "f" }
      }
    }
  }

  expect_failures = [var.clusters]
}
