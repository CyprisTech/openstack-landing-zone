# ADR-0002: Kubernetes tenants with Cluster API

- **Status:** Accepted. Amended 2026-12-18: brought in line with the later decisions, which hold their own reasons: Kubernetes as a tenant type ([ADR-0003](0003-scope-and-boundary.md), D3), administration paths ([ADR-0005](0005-stacks-contracts-and-access.md), D5), exposure by service address ([ADR-0006](0006-exposure.md)), metrics pushed instead of federated ([ADR-0007](0007-monitoring.md)), lifecycle ([ADR-0009](0009-kubernetes-lifecycle.md)) and administration through the cluster's API after the move ([ADR-0017](0017-upgrades-between-releases.md), D3). The tenant was called `platform` until `v0.4`; the same cluster serves shared services ([ADR-0010](0010-kubernetes-shared-services.md)).
- **Date:** 2026-10-27
- **Deciders:** maintainers
- **Refines:** ADR-0001, D4 (the management cluster becomes the workload cluster itself; Terraform no longer handles the cluster credential)

## Context

ADR-0001 (D4) chose Cluster API Provider OpenStack (CAPO) for Kubernetes and left the details open. A Kubernetes tenant must fit the rules of the other tenants:

- Terraform (the module) prepares the infrastructure of the project; another tool manages the cluster lifecycle.
- What a tenant offers is a service address, a load balancer's, never an instance; metrics are pushed to the receivers of the observability plane.
- Everything the architecture claims about isolation is proven by the reachability matrix (ADR-0001, D6).
- No admin role: the cluster runs with a credential scoped to its project.

The first tests also showed two facts this design must respect: a tenant joining a plane reaches it through source NAT, so **an address of a plane's range identifies no one**; and the tenant MTU is smaller than the default, so **every overlay inside the tenant must account for it**.

## Options considered

1. **API endpoint**: a floating IP on the administration network, or access through a bastion only. The floating IP serves operators and deployment pipelines without an SSH hop; restricted to the administration sources, it exposes nothing more than a bastion does.
2. **Management cluster**: a separate, long-lived management cluster, or a self-managed workload cluster (`clusterctl move` after creation). A separate cluster is one more thing to run and back up; self-managed is the common pattern for a single cluster.
3. **Pod network**: Cilium or Calico. Both are mature; Cilium brings eBPF datapath, network policies at layers 3 to 7 and flow visibility (Hubble).
4. **Ingress**: Traefik with the Gateway API, Envoy Gateway, or ingress-nginx. ingress-nginx is retired; Traefik keeps one proxy technology across the architecture and supports PROXY protocol and the Gateway API.
5. **Monitoring**: the collector federates an in-cluster Prometheus through a load balancer on the observability plane, or the cluster pushes with `remote_write`. Federation was chosen first; push replaced it with ADR-0007, as for every other tenant: no exposure point on the observability plane, nothing connects into the cluster.
6. **Administration and internal services**: one network carrying both roles, or two networks. See D6.

## Decision

### D1 — Responsibilities

| Layer | Tool | Creates |
|---|---|---|
| Infrastructure | OpenTofu or Terraform, stack `stacks/tenants/kubernetes` (and `stacks/shared/kubernetes` for the shared cluster) | cluster network (`network_mtu`), routers to the planes it joins and to its egress, and the administration network (when it is not the internal services plane), the transit router of the cluster subnet that holds the routes to them ([ADR-0013](0013-plane-routes-on-a-transit-router.md)), server groups, bootstrap instance, the address of the ingress (D5) |
| Node image | image-builder, OpenStack builder (Packer) | private image of the project, built in the project itself |
| Cluster | Cluster API with CAPO, kubeadm | control plane and workers, API load balancer |
| Cluster add-ons | Cluster API Add-on Provider Helm (CAAPH) | OpenStack cloud controller manager, Cinder CSI, Cilium, Traefik, Prometheus pushing to the receiver, metrics-server, kubelet-csr-approver |

CAPO uses the network prepared by Terraform and creates no network or router. Its security groups (control plane, workers) are managed by CAPO.

**Credentials of the cluster.** CAPO, the cloud controller manager and Cinder CSI use an application credential dedicated to the cluster, restricted, with the `member` and `load-balancer_member` roles of the project only. An administrator creates it and copies it to the bootstrap instance; OpenTofu or Terraform never handles it. Creating it with Terraform was considered and rejected:

- the secret would be stored in the Terraform state, whose backend this architecture leaves to the user, and in the instance metadata if passed through cloud-init;
- Keystone forbids a restricted application credential to create another one, so Terraform would need a password or an unrestricted application credential, which can create further credentials and outlive any revocation of the operator's access.

### D2 — Cluster definition

- A **ClusterClass** describes the cluster shape; a short `Cluster` object instantiates it. An upgrade is a new node image built for the new Kubernetes version and the new version in the `Cluster`, both inputs of the stack; Cluster API replaces the machines one at a time.
- **Three control-plane nodes** behind an Octavia load balancer created by CAPO, and one machine deployment of workers, each group spread across hosts (server groups with **soft** anti-affinity: the cluster still starts when the cloud has fewer hosts than machines).
- Versions of Cluster API, CAPO, CAAPH, Kubernetes and every add-on are pinned in the repository.
- Cluster API templates are immutable: their names carry a revision derived from their content, so that a change creates new templates and Cluster API replaces the machines one at a time.
- Machines are remediated by MachineHealthCheck (a node not Ready for 5 minutes is replaced; at most one worker at a time), and control-plane machines are replaced 21 days before their certificates expire.
- Kubelet serving certificates are signed by the cluster CA and approved by kubelet-csr-approver for this cluster's nodes only, so that metrics-server verifies the kubelets.

### D3 — Bootstrap and self-management

1. A bootstrap instance (created by the stack) runs kind and `clusterctl init` with CAPO and CAAPH.
2. The workload cluster is created from the bootstrap.
3. `clusterctl move` transfers the Cluster API objects into the workload cluster, which then manages itself.
4. The bootstrap instance may then be removed (`bootstrap = false`). It is recreated for teardown, or to repair a cluster that can no longer manage itself: Cluster API is moved back to a kind cluster on it.
5. After the move, a change of the stack reaches the cluster through its API, from an administration source (`update-cluster.sh`, [ADR-0017](0017-upgrades-between-releases.md), D3): the bootstrap instance only creates, deletes or repairs the cluster.

While it manages the cluster, the bootstrap instance reaches the API through its own floating IP: its address is admitted on the API load balancer until the move, and again during teardown (D5).

Day-two operations (upgrades, scaling, machine replacement) run against the workload cluster. Teardown deletes the `Cluster` first, waits for the servers and load balancers to disappear, then destroys the stack.

### D4 — Networking inside the cluster

- **Cilium** with VXLAN encapsulation and an **explicit MTU**: the cluster network MTU minus the encapsulation overhead (50 bytes for VXLAN). With the 1362-byte tenant MTU of the test cloud, pods use 1312.
- Cilium enforces Kubernetes and Cilium network policies. This landing zone deploys none by default: isolation between tenants is enforced by the cloud (projects, routers, security groups, D8); policies inside the cluster are left to its users.

### D5 — Exposure

| Purpose | How | Admitted sources |
|---|---|---|
| Applications | Traefik with the Gateway API, behind a `LoadBalancer` service at the **service address created by the stack**: a floating IP of the publication plane when the plane translates addresses, a fixed address of the cluster network otherwise. TCP listeners **without** PROXY on this load balancer: the entry point's PROXY v2 header passes through, so exactly one header reaches Traefik. `externalTrafficPolicy: Local` keeps the load balancer as the peer Traefik trusts; two Traefik replicas on two nodes. With `exposure = "public"`, a floating IP of the egress network instead, without PROXY protocol ([ADR-0006](0006-exposure.md), D2) | the entry point's source addresses; any source with `exposure = "public"` |
| Metrics | Prometheus in the cluster pushes to the receiver (remote write, [ADR-0007](0007-monitoring.md)): no load balancer, no listening port on a plane | none |
| Kubernetes API | the CAPO load balancer with a **floating IP of the administration network**. The admitted sources are a variable of the `Cluster`, since templates are immutable and the list changes | the administration sources; the bootstrap instance while it manages the cluster; the cluster's own addresses (added by CAPO) |

**The address of the ingress is created by the stack, not by the cloud controller manager.** The Service requests it (`loadBalancerIP`) and keeps it when it is deleted (`keep-floatingip`). It is known before the cluster exists, so it is an output of the stack like the service addresses of the other tenants: the cluster's domains reach the entry point as a reviewed input of its stack ([ADR-0016](0016-network-services-and-edge-by-level.md), D5). Recreating the Service or the cluster does not change it. Rejected: letting the cloud controller manager allocate it, which leaves a hand-written route that no stack owns. Other Services of type `LoadBalancer` are admitted only as internal load balancers within the cluster network ([load balancers of the cluster's Services](../../modules/kubernetes-cluster/README.md#load-balancers-of-the-clusters-services)).

### D6 — Administration and internal services are two roles

| Role | Carries | Who reaches it |
|---|---|---|
| Administration | SSH to bastions, Kubernetes API | operators only |
| Internal services | internal services consumed by tenants (registry, database, directory) | the tenants that need them, such as a Kubernetes tenant |

A tenant joining the internal services plane gets addresses of its range through source NAT. If administration endpoints admitted the whole range of that plane, any workload of that tenant could reach the bastions and APIs of every tenant.

- **Recommended:** two networks, administration and internal services.
- **Accepted with one network:** the administration endpoints (bastion SSH, Kubernetes API) admit **specific operator addresses**, never the range of the network.
- The stacks already take the two roles as separate inputs (`bastion` for the `vm` stacks, `admin_network` for the Kubernetes stacks, and the `internal` plane), so moving from one network to two is a change of configuration.

The landing zone test cloud has one network for both roles; the tests use restricted administration sources and prove the separation in the matrix.

### D7 — The internal services flow

A Kubernetes tenant consumes an internal service on the internal services plane. For the tests, a service is published on that plane; the matrix checks that the cluster reaches it and that the tenants that are not its consumers do not.

### D8 — Reachability matrix

The rows of the cluster (its ingress from the entry point only, its API from the administration sources only, no path from the cluster to the bastions or APIs of other tenants, the internal service from its consumers only, the cluster's push to the receiver) are in the [isolation matrix](../reference/isolation-matrix.md).

## Consequences

- One more state per stack and one more lifecycle: Terraform for the infrastructure, Cluster API objects for the cluster. The repository documents the order of operations and the teardown.
- Two images to keep current: the node image (rebuilt with image-builder) and the add-on chart versions.
- The test cloud needs, for the duration of a test: 3 control-plane nodes and 2 workers (2 vCPU, 4 GiB each), a bootstrap instance and a temporary Packer build instance, 2 Octavia load balancers (API, ingress) and their floating IPs ([sizing](../reference/sizing-and-limits.md)). Every machine boots from a root volume: the volume quota must cover the machines, one more per group during a rolling replacement, and the Packer build volume.
- If the requested floating IP is not available, the cloud controller manager silently allocates another one; the deployment checks that each Service carries the address of the stack.
- The administration role must be configured with specific sources in every stack; the [planes contract](../reference/planes-contract.md) lists them.
- The first deployment revealed nine defects, all fixed (cloud API names, private CA, MTU of kind, API sources, DNS of the cloud controller manager, timing of the move, ORC image after the move, Helm release names, double PROXY header): see the [test results](../concepts/test-results.md). They are the practical cost of this design on a private cloud.
