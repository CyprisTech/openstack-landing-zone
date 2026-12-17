# ADR-0022: Hosted control planes in the shared cluster

- **Status:** Proposed
- **Date:** 2026-12-17
- **Deciders:** maintainers
- **Refines / Supersedes:** refines 0009 (Kubernetes lifecycle), 0010 (shared cluster), 0020 (paths into tenants)

## Context

A Kubernetes tenant ([ADR-0009](0009-kubernetes-lifecycle.md)) owns its whole cluster: three control plane instances, their API load balancer and the bootstrap instance, in its own project, for each cluster. With many small clusters, the control planes cost more than the workloads.

[Kamaji](https://github.com/clastix/kamaji) runs Kubernetes control planes as pods of a management cluster, with a Cluster API control plane provider. The shared cluster ([ADR-0010](0010-kubernetes-shared-services.md)) can be that management cluster: it already runs Cluster API, cert-manager and an Octavia load balancer per declared entry.

A proof of concept ran on the test cloud (issue #85), mode interface: Kamaji in the shared cluster, the control plane of one tenant hosted there, its two workers in the tenant's project.

- The control plane was ready in 30 seconds; the workers joined it through an entry of the shared cluster's stack; logs and exec work (konnectivity, opened by the nodes).
- From another network of the same tenant, from a shared service project and from the entry point, the endpoint and the datastore were closed.
- The control plane moved from 1.35 to 1.36 in 30 seconds, the workers in 4 minutes; deleting the cluster took 30 seconds and left nothing in the tenant's project.
- The run needed: the endpoint given to Cluster API OpenStack (no API load balancer), the cloud's CA in its credential, the cloud controller of the tenant cluster outside the control plane nodes it does not have.

Not tested: two hosted clusters side by side, API availability during an upgrade, the cleanup of the datastore after a deletion.

## Options considered

1. **The tenant stack creates its hosted cluster.** The tenant's pipeline would need administrator access to the shared cluster, where the control planes of the other tenants run. Rejected.
2. **A new stack `shared/hosted-control-planes`.** Its own lifecycle, but the admission policy of the shared cluster's load balancers (`load-balancer-entries`) belongs to `shared/kubernetes`: entries added by another stack need a policy parameterised by external objects, and two stacks hold administrator access to the same cluster. Kept as a documented alternative, not built.
3. **One shared entry for every hosted endpoint** (Kamaji's Gateway mode, TLS routed by name). One load balancer instead of one per cluster, but the sources of a listener cannot be chosen per tenant: every tenant reaches every endpoint, filtered by TLS alone. Contrary to isolation at the target ([ADR-0004](0004-planes-and-isolation.md)). Documented as a cost option, not the default.
4. **The cloud controller on the tenant's workers** (Kamaji's default). The OpenStack credential of the cluster would be readable by the tenant's administrators. Rejected.
5. **The operator declares the hosted clusters in the shared cluster's stack; the tenant stack keeps its network** (chosen).
6. **Kamaji in a separate repository of integrations** (level 3, as the platform tools of [ADR-0003](0003-scope-and-boundary.md)). The landing zone would keep the contract (the tenant's network, the entry, the rules on the credential) and leave the installation of Kamaji to that repository. But the guarantees of the contract are proved by the landing zone's own test, which would then depend on code it does not test, or its campaign on a repository outside it. Not chosen; kept possible at low cost, since one module holds all of Kamaji (D2).

## Decision

**D1. Shape.** The tenant stack `kubernetes` takes `control_plane = "hosted"`: it creates the tenant's network and its attachments to the planes, and no cluster; its outputs give the network, the subnet and the address under which the shared cluster sees the tenant. The stack `shared/kubernetes` takes an optional block `hosted_control_planes` (null: nothing changes), implemented by a module `modules/hosted-control-plane`. Hosting a tenant is a change of that stack, declared and reviewed, like adding a consumer.

**D2. Kamaji, level 2, experimental.** The stack installs Kamaji and its Cluster API control plane provider in the shared cluster ([ADR-0003](0003-scope-and-boundary.md), level 2: installed and tested by the landing zone, like the ingress). Kamaji publishes edge builds only: the stack pins one build and one provider version, tested by the campaign, and disables Kamaji's telemetry. A newer build is taken with a release, never by default. One module, `modules/hosted-control-plane`, holds all of it (its manifests and the script that applies them).

Why level 2: a hosted control plane shares no cluster between tenants (each keeps its own cluster, workers and API, unlike namespaces in a shared cluster, which stay out of the landing zone); it places a tenant's control plane, and the landing zone must guarantee the isolation of that placement (D3, D5, D7). The shared cluster already runs the components the landing zone installs and tests (Cluster API, its providers, cert-manager, the ingress): Kamaji is one more, by the same criterion.

The feature is **experimental** and off by default (`hosted_control_planes = null`), until Kamaji publishes a stable release or two release campaigns have passed with it; the status of the README says so. It leaves the landing zone (option 6) if Kamaji is abandoned, changes its licence, or no stable release comes.

**D3. The endpoint is an entry of the shared stack.** Each hosted cluster gets an entry `services` of the shared stack: a load balancer on the internal services plane, ports 6443 (API) and 8132 (konnectivity), whose sources are the address of that tenant alone. The sources are required for these entries (no fallback to the declared consumers). Kamaji's own Service stays inside the shared cluster (ClusterIP); the control plane advertises the entry. No new path into tenants: the workers open every connection, konnectivity included ([ADR-0020](0020-paths-into-tenants-and-published-shared-services.md)).

**D4. Cloud controllers in the shared cluster.** For each hosted cluster, the OpenStack cloud controller and the controller of the Cinder CSI driver run in the shared cluster, in the cluster's namespace, next to its control plane. The tenant cluster runs its CNI, the node plugin of the CSI driver and the admission policy of its load balancers, installed from the shared cluster (Cluster API add-ons), as for the other clusters.

**D5. Credentials.** Each hosted cluster has its own credential, scoped to the tenant's project without administrator role, held in the shared cluster and rotated like the credentials of the other clusters. It never reaches the tenant cluster. The operator of the shared cluster can read it, as it administers the control planes and the datastores: the boundary is between tenants, not between a tenant and the operator.

**D6. Datastores, declared by the operator.** `hosted_control_planes.datastores` declares the etcd datastores of Kamaji; each hosted cluster names one (default: `default`, shared). A shared datastore isolates the tenants by an etcd user each; a dedicated one isolates their load, their failures and their restores, at the price of three etcd members per datastore. The choice is the operator's, per cluster.

**D7. Tests.** The isolation test gets the rows of hosted clusters: a tenant reaches its own endpoint on 6443 and 8132; another tenant, the shared services and the entry point do not; no datastore is reachable outside the shared cluster. The campaign gets a scene: two hosted clusters, create, upgrade, delete, leftovers.

**D8. Prerequisites.** As for the other clusters, the node image is visible in the tenant's project.

**D9. Administration path.** The administrators reach a hosted API as they reach the others ([administration paths](../concepts/architecture.md#administration-paths)): the entry of each hosted cluster also admits the administration sources (`admin.sources` of the shared stack), and its kubeconfig comes from the shared cluster (the secret Kamaji writes in the cluster's namespace). A row of the isolation test checks it. The tenant's own administrators get theirs from the operator: the landing zone gives no other path.

**D10. Backups of the datastores.** The datastores hold the state of every hosted control plane: their backup is part of the integration point for backups (`v0.8`), with a tested path, a backup then a restore of a datastore. Until then, a lost datastore loses the control planes it served (their workers and volumes remain, the clusters are created again).

## Consequences

- A hosted cluster costs one Octavia load balancer, a few pods in the shared cluster and its share of a datastore, instead of three control plane instances, an API load balancer and a bootstrap instance.
- Onboarding a hosted tenant applies the shared stack. On a plane without NAT, each entry takes a host number below `service_addresses.reserved_hosts` (32 by default): the number of hosted clusters is bounded by it there, to raise when needed.
- The shared cluster becomes critical for the hosted tenants' control planes: its capacity, its upgrades and its backups ([ADR-0012](0012-resilience-scope.md)) now carry them.
- Kamaji's edge builds: a regression found by the campaign keeps the pinned build until the next release.
- The images and charts the module uses are pinned by digest where they can be, and followed by the tool that updates the dependencies; the rendered manifests are validated against their schemas in the CI.
- The shared cluster holds the credential and the datastore of every hosted tenant: whoever controls it controls their projects' resources and their control planes. The boundary is between tenants (D5), and the shared cluster is administered as the most sensitive part of the landing zone.
- Follow-up: the implementation issue (module, stacks, `lz` keys, isolation rows, campaign scene, guide), with the questions left by the proof of concept (two hosted clusters, API availability during an upgrade, cleanup of the datastore).
