# ADR-0001: Scope and structure of the landing zone

- **Status:** Accepted (implemented in v0.1.0). Amended 2026-12-18: brought in line with the later decisions, which hold their own reasons: scope ([ADR-0003](0003-scope-and-boundary.md)), planes ([ADR-0004](0004-planes-and-isolation.md), [ADR-0013](0013-plane-routes-on-a-transit-router.md)), layout and contracts ([ADR-0005](0005-stacks-contracts-and-access.md)), exposure ([ADR-0006](0006-exposure.md), [ADR-0016](0016-network-services-and-edge-by-level.md)), monitoring by push ([ADR-0007](0007-monitoring.md)), resilience ([ADR-0012](0012-resilience-scope.md)). Floating IPs on the planes, monitoring discovered by DNS and routes rendered by cloud-init are no longer part of the design.
- **Date:** 2026-10-27
- **Deciders:** maintainers

## Context

[terraform-openstack-tenant](https://github.com/CyprisTech/terraform-openstack-tenant) describes one OpenStack tenant. It shows engineering quality, not how several tenants fit together in one cloud. This repository fills that gap: a complete multi-tenant architecture, with its design choices argued and its trade-offs stated.

Two audiences read it ([ADR-0003](0003-scope-and-boundary.md) names them precisely):

- **cloud consumers without admin rights**, who receive projects on a cloud they do not run;
- **operators** who run their own cloud and decide what is shared between tenants.

Constraints:

- Every stack is built on the released module; the repository adds only small building blocks of its own, under `modules/` ([ADR-0005](0005-stacks-contracts-and-access.md), D4).
- No real identifiers: domains are `example.org`, addresses are documentation ranges, names are generic.
- What needs administrator rights (projects, quotas, external networks) is the cloud foundation, outside the landing zone: [`cloud-baseline`](https://github.com/CyprisTech/terraform-openstack-cloud-baseline) or the provider.

The specification that goes with this ADR (diagrams, flows, sizing) is [the architecture](../concepts/architecture.md).

## Options considered

1. **Wait for an administrator-level module before writing any code.** The repository would be complete from the start, but it would be blocked by a whole release cycle, and the code would assume admin rights that the primary audience does not have.
2. **Start with the shared services and the tenants, the planes provided by the operator or built with a member role.** The planes are described by a contract; a foundation can provide them later without changing the other stacks.
3. **Kubernetes with a homemade kubeadm or cloud-init bootstrap.** Simple to show, but no lifecycle (upgrades, node replacement, certificate rotation); this is what operators move away from.
4. **Kubernetes with Cluster API Provider OpenStack (CAPO).** The community standard on OpenStack (kubernetes-sigs, also the base of the current Magnum drivers); declarative lifecycle; works with a project-scoped application credential, without admin rights.
5. **Central security group catalogue shared by RBAC as the default.** Central governance, but useless to a consumer with a single project and dependent on owning the shared objects.

Options 2 and 4 are chosen; options 3 and 5 are rejected as defaults (5 survives as an operator option, see D7).

## Decision

### D1 — Shared services and tenants, one state per stack

- The stacks are the planes (`stacks/shared/planes`), the shared services (`stacks/shared/*`: the entry point, a shared Kubernetes cluster, services on virtual machines, the shared egress) and the tenants (`stacks/tenants/vm`, `stacks/tenants/kubernetes`). Layout and order of application: [ADR-0005](0005-stacks-contracts-and-access.md).
- **Each stack keeps its own state and takes its own cloud connection** (a `clouds.yaml` entry), and stays independent of the state backend, as in the module.
- **Stacks exchange contracts, never states**: what a stack needs from another is an output passed as an input ([ADR-0005](0005-stacks-contracts-and-access.md), D3). Deploying several stacks in one project or in one project each is a change of configuration, not of code.

### D2 — Shared network planes

Tenants and shared services meet on shared networks, one per purpose (*planes*): publication, internal services, observability. A project joins only the planes it needs, each through a router of its own; the instances have one route only, the default route to the subnet's transit router, which holds the routes to the planes ([ADR-0013](0013-plane-routes-on-a-transit-router.md)).

- How a plane is provided (by the operator, joined with a router gateway; or built in a hub project with a member role, joined with an interface) and what isolates tenants on it: [ADR-0004](0004-planes-and-isolation.md), with the routes of hub planes on a transit router ([ADR-0013](0013-plane-routes-on-a-transit-router.md)).
- What a tenant offers on a plane is a **service address**, a load balancer's, never an instance ([ADR-0006](0006-exposure.md), D1).
- Metrics are **pushed** by each project to the receivers of the observability plane; no collector connects into a tenant ([ADR-0007](0007-monitoring.md)).

### D3 — Single public entry point

- Octavia listens in **TCP on port 443** and forwards to a pool in **`PROXY`** protocol: two Traefik replicas on different hosts (anti-affinity).
- Traefik routes by **SNI with TLS passthrough**. TLS ends in the tenants, which own their certificates ([ADR-0006](0006-exposure.md), D5).
- Port 80 only redirects to HTTPS.
- Health monitors are **TCP checks on port 443**, not PING: a PING proves the VM is up, not that Traefik answers.
- Traefik forwards the client address to the backends with **PROXY protocol v2**, only to backends configured to accept it.
- Traefik images are pinned to a version.

Consequences: no WAF, no L7 routing and no TLS termination at the load balancer. Whether a tenant goes through the entry point or has its own public address is chosen per tenant ([ADR-0006](0006-exposure.md), D2).

### D4 — Kubernetes with Cluster API Provider OpenStack

- The stack prepares the cluster's project (network, plane attachments, security groups); the cluster's application credential is created by an administrator, never by OpenTofu or Terraform ([ADR-0002](0002-platform-kubernetes.md), D1).
- CAPO creates the cluster on that network: **three control-plane nodes behind an Octavia load balancer** by default, plus workers; CAPO manages the cluster's security groups.
- The node image is built with image-builder and uploaded as a private image of the project.
- The cluster is created from a **disposable management cluster (kind)** on a bootstrap instance, then manages itself (`clusterctl move`). What the landing zone owns of its lifecycle: [ADR-0009](0009-kubernetes-lifecycle.md) and [ADR-0017](0017-upgrades-between-releases.md).
- The repository ships no Kubernetes distribution of its own and no alternative bootstrap.

### D5 — Test scenario

A fictional organisation, `example.org`, with the entry point, a `vm` tenant serving two domains from instances spread across hosts, a Kubernetes tenant whose ingress is published through the entry point, a private tenant with no exposure and no egress, and the shared services they consume. The scenario of each profile is in [`tools/landing-zone/scenarios`](../../tools/landing-zone/scenarios), with its results in the [test results](../concepts/test-results.md).

### D6 — Executable reachability matrix

The expected flows between the Internet, the planes and the tenants are written as a matrix ([isolation matrix](../reference/isolation-matrix.md)) and checked by a test after each deployment (`lz check`). The matrix is both the isolation documentation and the acceptance test.

### D7 — Security groups and DNS

- **Each project declares its own security groups** with the module. This works on any cloud, including with a single project.
- Rules that refer to another project use **CIDRs** (for example the entry point's source addresses), never `remote_group_id`, which only works inside one project.
- A **central security group catalogue shared by RBAC is an operator option** of the cloud foundation. The choice between central governance and tenant autonomy is discussed in the [trade-offs](../concepts/trade-offs.md).
- The stacks that publish names write their records in Designate, or give them as an output for another DNS ([ADR-0016](0016-network-services-and-edge-by-level.md), D2).

### D8 — Traefik on plain VMs

- The two Traefik instances run on **plain VMs, without an orchestrator**: Traefik is a container started by systemd, with a pinned image, installed by cloud-init.
- The routes (each domain and the service address it goes to) are a **reviewed input** of the entry point stack ([ADR-0016](0016-network-services-and-edge-by-level.md), D5), delivered **in place through instance metadata** and rendered by a timer on each instance: a route change replaces no instance ([ADR-0006](0006-exposure.md), D3).
- The Traefik dashboard is not exposed.
- Rejected: Docker Swarm (an orchestrator for two containers), Traefik inside a tenant's cluster (every tenant would depend on one tenant), configuration pushed by Ansible (another tool, and drift from the code).

### D9 — One site per landing zone, site-ready code

A landing zone runs in **one site**; several sites are several landing zones ([ADR-0021](0021-several-landing-zones-and-sites.md)). The code follows these rules so that a site can be added or rebuilt without restructuring ([ADR-0012](0012-resilience-scope.md)):

1. Every stack takes its **cloud connection and its zones as inputs**.
2. **No address is written by hand**: routes and DNS records come from the outputs of the stacks of the same site.
3. The **planes contract is written per site**.
4. Public DNS records of the domains carry a short TTL, so that a failover is a DNS change.

## Consequences

- Failover between sites (a landing zone per site, active/passive, DNS switch) is planned for `v0.9`; data replication stays the workloads' and is stated as such.
- The stacks must not depend on anything outside the [planes contract](../reference/planes-contract.md) and the contracts of the other stacks.
- Testing needs test projects large enough for the whole scenario ([sizing](../reference/sizing-and-limits.md)) and write access for the CAPO controllers in the projects of the clusters.
- A bootstrap instance with Docker is needed to create a cluster.
- The compromises (Octavia topology, SNI passthrough, isolation on shared planes, central catalogue against tenant-owned security groups) are in the [trade-offs](../concepts/trade-offs.md).
