# Module `hosted-control-plane`

The manifests of the hosted control planes ([ADR-0022](../../docs/adr/0022-hosted-control-planes.md)): the control plane of a tenant's Kubernetes cluster runs as pods in the shared cluster ([Kamaji](https://kamaji.clastix.io/)), its workers in the tenant's project. The module creates nothing on the cloud: it renders manifests, and the script that installs Kamaji and the Kamaji control plane provider of Cluster API, then applies them (`hosted-control-planes.sh`, run by `update-cluster.sh` of the shared cluster).

The stack `stacks/shared/kubernetes` calls it when `hosted_control_planes` is set, and gives it the address of each hosted cluster's entry: a `services` entry of the shared cluster, on the internal plane, admitting the tenant's sources alone (API on 6443, konnectivity on 8132).

| Output | Use in the stack |
|---|---|
| `manifests` | merged into the manifests of the shared cluster: `hosted-datastores.yaml`, then one `hosted-cluster-<name>.yaml` per cluster |
| `scripts` | `hosted-control-planes.sh`, written beside `update-cluster.sh`, which runs it: Kamaji and its Cluster API provider, the datastores, then each hosted cluster with its credential from `hosted/<name>/` |

Per hosted cluster `<name>`, in the namespace `hosted-<name>` of the shared cluster:

- the Cluster API objects: `Cluster`, `KamajiControlPlane` (advertises the entry's address), `OpenStackCluster` (no external network, no load balancer, no floating IP: the endpoint is the entry), a `MachineDeployment` per zone over the tenant's network;
- the cloud controller of the tenant's cluster (OCCM), a `Deployment` that reaches the hosted API in the shared cluster, with the credential of the tenant's project (secret `<name>-cloud-conf`);
- Cilium in the tenant's cluster, by an add-on of Cluster API (`HelmChartProxy`).
- the controller of the Cinder CSI driver, a `Deployment` next to the cloud controller, with the same credential; the node plugin of the driver in the tenant's cluster (an add-on of Cluster API), whose configuration holds no credential: it finds its instance by the metadata service;
- objects applied in the tenant's cluster by Cluster API (`ClusterResourceSet`): the default storage class (a volume is created once its pod is placed, in the pod's zone) and the admission policy of its LoadBalancer Services, the same as the other clusters'. A hosted cluster has no entry of the landing zone: it admits internal load balancers only, with sources within its subnet (`cidr`).

A datastore (`kamaji-etcd`, three replicas by default) can serve several clusters; each cluster names its datastore.

## Inputs and outputs

<!-- BEGIN_TF_DOCS -->
### Requirements

| Name | Version |
| ---- | ------- |
| terraform | >= 1.9 |

### Providers

| Name | Version |
| ---- | ------- |
| terraform | n/a |

### Resources

| Name | Type |
| ---- | ---- |
| [terraform_data.datastores](https://registry.terraform.io/providers/hashicorp/terraform/latest/docs/resources/data) | resource |

### Inputs

| Name | Description | Type | Default | Required |
| ---- | ----------- | ---- | ------- | :------: |
| addons\_label | Label of the shared cluster's Cluster object that selects its own add-ons (the datastores are installed with them). | `string` | n/a | yes |
| clusters | The hosted clusters, keyed by name: their control plane runs in the shared cluster, their<br/>workers in the tenant's project (ADR-0022).<br/>- address: the entry of the shared cluster's stack that serves the control plane (API 6443,<br/>  konnectivity 8132), advertised to the workers.<br/>- network, subnet, cidr: the tenant's network and subnet, where the workers run, and the<br/>  subnet's range (the internal load balancers of the cluster admit sources within it).<br/>- zones: compute zones of the workers, one machine deployment each.<br/>- kubernetes\_version, node\_image: version of the control plane and the workers, and the image<br/>  built for it (visible in the tenant's project).<br/>- replicas: control plane replicas (pods in the shared cluster).<br/>- datastore: a key of datastores.<br/>- workers: count (spread over the zones), flavor, root\_volume\_size (0: the flavor's disk).<br/>- pod\_cidr, service\_cidr, pod\_mtu: networks of the cluster and the MTU of its pod network. | <pre>map(object({<br/>    address            = string<br/>    network            = string<br/>    subnet             = string<br/>    cidr               = string<br/>    zones              = list(string)<br/>    kubernetes_version = string<br/>    node_image         = string<br/>    replicas           = optional(number, 2)<br/>    datastore          = optional(string, "default")<br/>    workers = object({<br/>      count            = number<br/>      flavor           = string<br/>      root_volume_size = optional(number, 0)<br/>    })<br/>    pod_cidr     = optional(string, "10.244.0.0/16")<br/>    service_cidr = optional(string, "10.97.0.0/16")<br/>    pod_mtu      = optional(number, 0)<br/>  }))</pre> | n/a | yes |
| datastores | The etcd datastores of Kamaji, keyed by name; each hosted cluster names one (ADR-0022, D6). A<br/>shared datastore isolates its tenants by an etcd user each; a dedicated one isolates their<br/>load, their failures and their restores, at the price of its own members.<br/>- replicas: etcd members (3 keeps a quorum when one is lost).<br/>- size: size of each member's volume.<br/>- dedicated: serves one cluster only (Kamaji's exclusive DataStore): that control plane compacts<br/>  etcd itself. A shared datastore leaves compaction to etcd: since Kubernetes 1.34, the<br/>  continuation tokens of paginated lists then never expire. | <pre>map(object({<br/>    replicas  = optional(number, 3)<br/>    size      = optional(string, "8Gi")<br/>    dedicated = optional(bool, false)<br/>  }))</pre> | n/a | yes |
| versions | Pinned versions, set by the calling cluster module: the Kamaji edge build (the chart is taken<br/>from the source archive of its tag, verified by its SHA-256: Kamaji publishes no chart for edge<br/>builds), its Cluster API control plane provider, the kamaji-etcd chart of the datastores, the<br/>images (tag@digest) of Kamaji, of the OpenStack cloud controller and of the Cinder CSI<br/>controller with its sidecars, and the Cilium and Cinder CSI charts of the hosted clusters. | <pre>object({<br/>    kamaji                = string<br/>    kamaji_archive_sha256 = string<br/>    kamaji_provider       = string<br/>    kamaji_etcd           = string<br/>    kamaji_image          = string<br/>    occm_image            = string<br/>    cilium                = string<br/>    cinder_csi            = string<br/>    cinder_csi_image      = string<br/>    csi_attacher          = string<br/>    csi_provisioner       = string<br/>    csi_resizer           = string<br/>    csi_livenessprobe     = string<br/>  })</pre> | n/a | yes |

### Outputs

| Name | Description |
| ---- | ----------- |
| manifests | Manifests for the shared cluster, keyed by file name: the datastores, and one file per hosted cluster. |
| scripts | The script that installs Kamaji and applies the hosted clusters, written beside update-cluster.sh, which runs it. |
<!-- END_TF_DOCS -->
