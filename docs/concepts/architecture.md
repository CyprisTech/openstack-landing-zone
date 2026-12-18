# Architecture

The living specification of the landing zone architecture, for the `v1.0` design: topology, data paths, network services, resilience and lifecycle; each part links to the page that details it. The terms are defined in the [README](../../README.md#terms). The decisions behind it are recorded in the [ADRs](../adr/README.md); when the two disagree, the ADR states the intent and this document must be fixed.

All names are fictional: the organisation is `example.org`, and address ranges are documentation ranges or examples.

In the diagrams, blue: shared services; orange: tenants; the planes in their colour (publication blue, internal services dark yellow, observability green); rose: administration; dashed: provided by another stack or outside the landing zone ([palette](../../CONTRIBUTING.md#diagrams)).

Each section starts with its status: **delivered** (the release that brought it, tested by the maintainers) or **planned** (the release that will bring it, from the [status](../../README.md#status) of the README). The design of a planned part is the target; nothing of it exists in the code yet.

**Contents**

- Organisation: [Principles](#principles) · [Topology](#topology) · [Network topology of a tenant](#network-topology-of-a-tenant) · [Several landing zones, regions and sites](#several-landing-zones-regions-and-sites)
- Data paths: [Public entry point](#public-entry-point) · [Ingress data path](#ingress-data-path) · [Certificates](#certificates) · [Observability data path](#observability-data-path) · [Network services](#network-services)
- Security: [Administration paths](#administration-paths) · [Security model](#security-model) · [Planes contract](#planes-contract)
- Operations: [Resilience and continuity](#resilience-and-continuity) · [Lifecycle](#lifecycle) · [Kubernetes clusters](#kubernetes-clusters) · [Sizing and limits](#sizing-and-limits)

## Principles

- **The project is the unit of isolation.** Each tenant has its own project, credentials and networks; shared services run in projects of their own.
- **Everything that crosses projects goes through a declared shared network.** Nothing is reached through an undeclared path. Tenants never reach each other's private addresses; a tenant published on the Internet is reached as anyone reaches it.
- **What a tenant exposes and reaches is declared.** Its published domains are a reviewed change of the entry point, its egress is a list of names, and a service opens to the consumers listed in its inputs.
- **Isolation is enforced at each target and verified.** Routes and address translation are not a security boundary; security groups are. An executable test probes the [isolation matrix](../reference/isolation-matrix.md), allowed and refused flows: run it after each change. The release campaign also adds a hostile route.
- **Connections go one way.** The entry point connects to a tenant's service address; tenants connect to the shared services they use (egress, resolvers, internal services) and push their metrics. Nothing else connects into a tenant, except the administration sources, to its bastion and its Kubernetes API.
- **The landing zone deploys what it needs, not the platform.** The entry point, the shared egress and the agents that push metrics are part of it. Platform services (metrics and log receivers, secrets, backups, GitOps) plug into documented [integration points](../reference/integration-points.md), with the tools you choose.
- **Least privilege: the `member` and `load-balancer_member` roles are enough.** Every stack works inside its project with these roles, so no pipeline holds administrator rights. The projects, and the operator planes of the gateway mode, come from the cloud operator or from [`cloud-baseline`](https://github.com/CyprisTech/terraform-openstack-cloud-baseline). Tested on a private OpenStack cloud; a public cloud before `v1.0` ([Status](../../README.md#status)).

## Topology

**Status:** delivered: operator planes in `v0.1`, hub planes in `v0.3`.

Your projects on an OpenStack cloud, **one project per role** ([ADR-0003](../adr/0003-scope-and-boundary.md)): one per tenant, one per shared service (or a project of shared services), and, in each region, a hub project holding the network only when you build the planes yourself, with a member role. Tenants and shared services meet on **planes**: networks shared by several projects for one purpose, which each project joins through its own router ([ADR-0004](../adr/0004-planes-and-isolation.md)). There can be any number of them. The test scenario has three:

| Plane | Purpose | Shared services on it (role `shared`) |
|---|---|---|
| publication | the entry point reaches the tenants' service addresses | the entry point |
| observability | every project pushes its metrics, logs and audit events | your receivers |
| internal services | services offered to some tenants | your internal services (registry, directory…) |

![Architecture: the optional entry point, the receivers and the internal services each in their own project, the tenants in theirs, the hub project owning the planes; every project joins the publication, internal services and observability planes through its own router, with the role shared or tenant; arrows show who opens each connection; no route between two tenants](../images/architecture-topology.png)

The source of this picture is the SVG next to the PNG in [`docs/images`](../images/). The entry point is optional: a tenant may expose its own load balancer with a public address ([ADR-0006](../adr/0006-exposure.md), D2). Who admits what on each target: the [isolation matrix](../reference/isolation-matrix.md).

| Project | Planes | Content |
|---|---|---|
| entry point | publication (shared), observability | Octavia load balancer with a public floating IP, two Traefik instances in anti-affinity |
| `vm` tenant | publication, observability, internal services (optional) | instances behind a load balancer, the tenant's service address |
| `kubernetes` tenant | publication (through the entry point), observability, internal services (optional) | a cluster created with Cluster API; its ingress load balancer is the service address; private (`exposure = "none"`): no ingress, reached through the administration path only |
| `vm` tenant, private | observability; internal services when it consumes them | one workload from its image, no exposure, no egress ([ADR-0016](../adr/0016-network-services-and-edge-by-level.md), D1) |
| shared services | the planes they serve (`shared`) | the receiver, internal services: on virtual machines ([`shared/vm`](../../stacks/shared/vm/README.md)) or a Kubernetes cluster ([`shared/kubernetes`](../../stacks/shared/kubernetes/README.md)), behind one address per service; in the tests, [fixtures](../../tests/fixtures/receiver/README.md) for the receiver and the ACME authority |

The planes are provided by the cloud operator (external networks) or built in the hub project (shared networks and a transit router); in `v0.7`, they can also be ranges routed by the operator to a segment it gives each project ([spec](../specs/operator-segments.md)). The stacks are the same in every case, only [`stacks/shared/planes`](../../stacks/shared/planes/README.md) changes ([How a tenant joins a plane](plane-attachment.md)).

Who opens each connection is the whole rule of the design: the entry point opens to the tenants' service addresses, consumers open to the internal services, every project pushes to the receivers, and nothing opens from a tenant to another. The target's security group admits the declared sources only.

With hub planes, every attached router routes through the transit router: tenants to the shared services, shared services to the tenants (through aggregates of their ranges), never a tenant to another. The hub discovers the address of each attached router and routes back to it.

## Network topology of a tenant

**Status:** delivered; the transit router in `v0.5`.

Each tenant network has **one router per network it joins**, and a **transit router** with no external gateway, which holds the subnet's gateway address ([ADR-0013](../adr/0013-plane-routes-on-a-transit-router.md)). The instances have one route, the default route to the transit router; the transit router routes each plane's range to that plane's router, and the default route to the egress router. The subnet pushes no host routes: Octavia load balancers copy them once, when their VIP is plugged, and would miss any later change, while a route of the transit router applies at once. The example below is a `vm` tenant, whose egress router reaches the Internet through a declared egress network: an external network named in the stack's `egress_network` input, not a plane; a private tenant (`egress = "none"`) has no egress router, and its transit router has no default route: unknown destinations are dropped.

```mermaid
---
config:
  themeVariables:
    fontSize: 14px
  flowchart:
    nodeSpacing: 30
    rankSpacing: 40
---
flowchart LR
    subgraph T["tenant network 10.21.0.0/24, MTU 1362"]
        VM["instances"]
        LB["load balancer<br/>service address"]
    end
    VM & LB --> RT["transit router<br/>gateway of the subnet"]
    RT -->|"default route"| RE["egress router"] --> PUB["egress network"]
    RT -->|"plane range"| RS["publication router"] --> SVC["publication plane"]
    RT -->|"plane range"| RM["observability router"] --> MON["observability plane"]

    classDef tenant fill:#ffedd5,stroke:#c2410c,color:#7c2d12
    classDef pub fill:#eff6ff,stroke:#2563eb,color:#1e3a8a
    classDef obs fill:#ecfdf5,stroke:#059669,color:#064e3b
    classDef outside fill:#ffffff,stroke:#6b7280,color:#111827
    class VM,LB,RT,RE,RS,RM tenant
    class PUB outside
    class SVC pub
    class MON obs
    class T tenant
```

How the router joins a plane, and how the tenant is seen there, depends on the kind of plane: [How a tenant joins a plane](plane-attachment.md#which-mode-where) ([ADR-0004](../adr/0004-planes-and-isolation.md), D1).

For each stack of the scenario:

| Tenant | Default route of the transit router | Other routers | Exposed |
|---|---|---|---|
| entry point | public router | publication, observability | public floating IP of its load balancer |
| `vm` | egress | publication (through the entry point only), observability, internal services (optional) | its service address on the publication plane, or a public floating IP with `exposure = "public"` (then no router on the publication plane) |
| `kubernetes` | egress | publication (through the entry point only), observability, internal services (optional) | ingress: its service address on the publication plane, or a floating IP of `egress_network` with `exposure = "public"` (then no router on the publication plane), or none with `exposure = "none"`; API: floating IP of the administration network |
| `vm`, private (`exposure = "none"`, `egress = "none"`) | none: unknown destinations are dropped | observability, internal services (optional) | nothing |
| bastions | on its own network: its router on the administration network, which is the gateway; on the stack's network (`bastion_placement = "stack-network"`, [ADR-0014](../adr/0014-profiles.md), D2, when the administration network is the egress): the stack's transit router | — (second port on the tenant network), or none | floating IP of the administration network |

No instance carries floating IPs of several networks ([ADR-0006](../adr/0006-exposure.md), D4): every flow on a plane is initiated from the side that holds the route back.

Four rules follow from this design, each learned from a test failure ([test results](test-results.md)):

- **MTU.** Tenant networks use the smallest MTU of the planes they join: OVN routers do not send "fragmentation needed", so a larger MTU drops large packets silently.
- **Sources.** An administration source is the address *as seen on the plane*, often a router's: read it on the target (`$SSH_CLIENT`), do not guess it.
- **Routes back.** Return traffic follows the routes of the transit router: a plane's range, and every range routed through it, must be a route of the transit router, through that plane's router.
- **Routes on a router, not on the subnet.** Octavia load balancers keep the host routes they found when their VIP was plugged; a route on the transit router reaches them at once ([ADR-0013](../adr/0013-plane-routes-on-a-transit-router.md)). Each tenant has one router more for it: plan the router quotas.

## Public entry point

**Status:** delivered in `v0.1`; routes through instance metadata in `v0.3`; routes as a reviewed input of the stack in `v0.6`.

One public address for every domain published through it: an Octavia load balancer in TCP with the PROXY protocol, and two Traefik instances in anti-affinity that route by SNI with TLS passthrough. The routes are an input of the stack, kept in the deployment repository: a tenant asks for a route with a change that is reviewed and merged ([ADR-0016](../adr/0016-network-services-and-edge-by-level.md), D5). They reach the instances as metadata, one item per domain, updated in place, so that a change of routes replaces no instance ([ADR-0006](../adr/0006-exposure.md), D3). It does not terminate TLS, route at layer 7 or filter requests: each tenant owns its certificates, and what needs decryption is level 3 ([trade-offs](trade-offs.md#1-tls-passthrough-at-the-public-entry-point)). Its settings are in the [stack's README](../../stacks/shared/entry-point/README.md#settings); publishing a domain is a [guide](../guides/publish-a-domain.md).

## Ingress data path

**Status:** delivered: through the entry point in `v0.1`, direct exposure of both tenant types in `v0.4`.

On both paths, the client address reaches the application, and TLS is terminated by the tenant. A tenant is published through the shared entry point (`exposure = "entry-point"`) or exposes its own public address (`exposure = "public"`, [ADR-0006](../adr/0006-exposure.md), D2).

### Through the shared entry point

Many domains of many tenants share one public address. The entry point does not decrypt; exactly **one PROXY v2 header** travels end to end, written by the entry point.

```mermaid
sequenceDiagram
    box rgb(255,255,255) Internet
    participant C as Client
    end
    box rgb(219,234,254) Entry point, a shared service
    participant E as Octavia (entry point)<br/>TCP, PROXY pool
    participant T as Traefik (entry point)
    end
    box rgb(255,237,213) Tenant
    participant L as Tenant load balancer<br/>TCP listener, sources = entry point
    participant B as Tenant instance or ingress<br/>terminates TLS
    end
    C->>E: TLS ClientHello (SNI site-a.example.org)
    E->>T: PROXY (client) + TLS
    Note over T: reads PROXY and SNI, does not decrypt
    T->>L: PROXY v2 (client address) + TLS, to the service address
    L->>B: same bytes (TCP pool)
    Note over B: reads PROXY v2 from the load balancer's addresses: client address<br/>terminates TLS with its own certificate
```

What each hop sees and who admits it:

| Hop | Source seen | Admitted by |
|---|---|---|
| Client → entry point load balancer | client | listener, public |
| Traefik → tenant service address | the entry point's address on the publication plane (output `publication_sources`) | the tenant load balancer's `allowed_cidrs` (`edge_sources`) |
| Tenant load balancer → instances | amphora address, on the tenant network | security group of the instances; trusted as PROXY sender |

On the published cluster the same path ends at the ingress: no `proxy-protocol` annotation on the Traefik Service (a second header breaks the handshake), and `externalTrafficPolicy: Local` (otherwise kube-proxy replaces the amphora address and Traefik drops the client address).

### Direct exposure

The tenant owns one public address and one load balancer for its domains alone; the shared entry point is not involved. A `vm` tenant's load balancer has its own public floating IP and adds the PROXY header itself (pool `PROXYV2`):

```mermaid
---
config:
  sequence:
    useMaxWidth: false
    actorFontSize: 13
    messageFontSize: 13
    noteFontSize: 12
    actorMargin: 30
    width: 130
    boxMargin: 6
---
sequenceDiagram
    box rgb(255,255,255) Internet
    participant C as Client
    end
    box rgb(255,237,213) Tenant
    participant L as Load balancer<br/>public floating IP
    participant B as Instance<br/>terminates TLS
    end
    C->>L: TLS ClientHello (SNI)
    L->>B: PROXY v2 + TLS
    Note over B: client address from PROXY v2,<br/>its own certificate
```

On [`stacks/tenants/kubernetes`](../../stacks/tenants/kubernetes/README.md), the ingress of the published cluster gets a floating IP of `egress_network`, open to any source; the cluster does not join the publication plane. No PROXY protocol on this path: Traefik trusts no PROXY sender and the load balancer adds no header; `externalTrafficPolicy: Local` keeps the client address.

## Certificates

**Status:** delivered in `v0.4`, tested with an internal ACME authority; Let's Encrypt takes the same path and is not tested by the maintainers.

TLS ends in the tenant ([ADR-0006](../adr/0006-exposure.md)); each tenant obtains and renews its certificates with the standard tool of its platform (lego on the instances, cert-manager in a cluster), from an ACME directory, through the DNS-01 challenge ([ADR-0008](../adr/0008-tenant-certificates.md)). Without `certificates`, a tenant runs in demonstration mode, with a self-signed certificate. The tools, the authorities and the credentials: [certificates guide](../guides/certificates.md).

**A reverse-proxy tier** in front of the application instances (load balancer, two proxies, then the instances) is not shipped. Use it when one domain serves several applications or routes by path, when a web application firewall is needed, or when the application instances must not hold keys: the proxies then terminate TLS and hold the certificate. For one application, the instances terminate TLS themselves, which avoids a tier.

## Observability data path

**Status:** metrics delivered in `v0.3`; logs and audit events planned in `v0.8` (integration points).

Observability is an integration point ([ADR-0007](../adr/0007-monitoring.md)): the landing zone states the contract, the receivers are yours. Metrics, logs and audit events follow the same pattern: an agent next to the source pushes through the observability plane; nothing connects into a project.

```mermaid
flowchart LR
    subgraph T["Each project"]
        X["exporters, logs, audit events"] --> A["agent<br/>(Prometheus agent, the cluster's Prometheus…)"]
    end
    A -->|"push, through the observability plane"| R["Receivers<br/>(Prometheus, Mimir, VictoriaMetrics, a log store…)"]
    I["private tenant workload"] -->|"OTLP"| R

    classDef shared fill:#dbeafe,stroke:#1d4ed8,color:#1e3a8a
    classDef tenant fill:#ffedd5,stroke:#c2410c,color:#7c2d12
    classDef group fill:#ffffff,stroke:#d1d5db,color:#374151
    class X,A,I tenant
    class R shared
    class T group
```

The contract between the sources and the receivers:

| | Contract |
|---|---|
| Receivers | accept Prometheus remote write and OTLP for metrics, and a push protocol for logs and audit events; run in a project of shared services, role `shared` on the observability plane |
| Flow | from the projects to the receivers' addresses and ports; nothing on the plane connects into a project |
| Identification | labels `site`, `tenant`, `instance` on every series and every log line, not addresses |
| Silent source | detected by the receiver, alert on missing series |

## Network services

**Status:** delivered in `v0.6`, except the shared egress for Kubernetes clusters, planned in `v0.7`, and the integration point of package mirrors and registry caches, planned in `v0.8` with the other integration points. The shared egress is [`stacks/shared/egress`](../../stacks/shared/egress/README.md), for `vm` tenants. A Kubernetes cluster declares its egress too, `egress = "router"` only until then: it reaches the Internet through its own router, without filtering or logging.

What every tenant needs from the network, split by level ([ADR-0016](../adr/0016-network-services-and-edge-by-level.md)):

| Service | Design |
|---|---|
| Name resolution | Not run by the landing zone. The resolvers come from Neutron's DHCP (the operator's), through the tenant's egress, or from a resolver behind a plane the tenant joins (the operator's, the organisation's DNS, a platform team's), given as `dns_nameservers` ([planes contract](../reference/planes-contract.md)) |
| Internal names | The stacks that publish names, the entry point (`public_dns`) and the shared cluster (`internal_zone`), write their records in Designate with `dns = "designate"`, the default, or none with `dns = "output"`; both give them as the `dns_records` output, keyed `"<name> <type>"`, each `{ zone, name, type, ttl, records }`, to publish in another DNS with a `for_each` of its record resource |
| Name resolution in the clusters | CoreDNS forwards to the resolvers of the nodes, those of the subnet; no stub zone by default. A private zone that the cloud's resolvers do not resolve is a setting of the platform team's CoreDNS (level 3), not delivered |
| Time | From the cloud: instances on KVM follow the hypervisor's clock (kvm-clock). A workload that needs NTP-grade accuracy brings its own time servers |
| Packages and images | An [integration point](../reference/integration-points.md#name-resolution-time-and-package-mirrors): mirrors and registry caches of the platform teams, reachable on a plane by tenants without Internet access, such as a private tenant |
| Egress to the Internet | Declared per tenant: `none`, `router` (a router to an egress network in the tenant's own project) or `shared` (a shared egress of the landing zone that restricts and logs); never by default |
| IPv6 | IPv4 until `v1.0`: the landing zone creates no IPv6 subnet, and the isolation test checks that tenants have no routed IPv6. Afterwards, one family per deployment, IPv4 or IPv6 ([ADR-0015](../adr/0015-ipv6.md)) |

## Resilience and continuity

**Status:** placement over hosts and zones delivered in `v0.5`, with the rebuild guide; several sites planned in `v0.9`.

The landing zone places what it deploys; the cloud and the workloads provide the behaviour on a failure, as in the landing zones of the large providers ([ADR-0012](../adr/0012-resilience-scope.md)).

| Failure | Design | Tested by the maintainers |
|---|---|---|
| A host | Instances of a role in anti-affinity (hard for the entry point, soft or hard per tenant); load balancers in active/standby where the cloud offers it | the placement |
| An availability zone | Instances, Kubernetes nodes and volumes spread over the zones given to each stack; planes and routers are regional in Neutron | the placement, with mocked providers |
| A region | Landing zones per site, none across sites, active/passive, ready for a failover by DNS; the tenants' replication through declared paths ([ADR-0021](../adr/0021-several-landing-zones-and-sites.md)) | planned with `v0.9`: two sites deployed side by side; not the failover |
| A stack or its state | The architecture is rebuilt from code in a documented order ([rebuild](../guides/rebuild.md)); the states are kept in a backend that is itself backed up | every campaign rebuilds it from empty projects |
| Tenant data | Backed up by the tenants through the backup integration point; restored the same way | no: yours |

**What the cloud must provide** for the zones to protect anything:

- every plane and every router gateway present in each zone;
- storage zones aligned with the compute zones, or storage shared between them;
- load balancers whose amphorae are spread over zones (an Octavia setting of the operator);
- three zones for a Kubernetes control plane to keep its quorum when one zone is lost: with two zones, losing the zone that holds two of three control plane nodes stops the cluster.

**What stays yours:** deciding and running a failover, rehearsing it, replicating the tenants' data, and setting the recovery objectives (RTO, RPO) of each workload.

What each shared component takes down when it fails is listed with the [single points of failure](../reference/sizing-and-limits.md#single-points-of-failure).

## Administration paths

**Status:** delivered.

```mermaid
---
config:
  themeVariables:
    fontSize: 14px
  flowchart:
    useMaxWidth: false
    nodeSpacing: 30
    rankSpacing: 40
---
flowchart LR
    OPS(["Administrators<br/>named addresses"])
    subgraph ADM["Administration network"]
        B1["bastion<br/>entry point"]
        B2["bastion<br/>of each tenant"]
        API["Kubernetes API"]
        BS["bootstrap instance<br/>temporary"]
    end
    OPS -->|"SSH"| B1 & B2 & BS
    OPS -->|"6443"| API
    B1 -->|"second port"| E["entry point instances"]
    B2 -->|"second port"| W["tenant instances"]
    BS -->|"until clusterctl move"| API

    classDef shared fill:#dbeafe,stroke:#1d4ed8,color:#1e3a8a
    classDef tenant fill:#ffedd5,stroke:#c2410c,color:#7c2d12
    classDef adm fill:#fff1f2,stroke:#9f1239,color:#881337
    classDef outside fill:#ffffff,stroke:#6b7280,color:#111827
    class OPS outside
    class ADM adm
    class B1,E shared
    class B2,API,BS,W tenant
```

Who is admitted on each endpoint:

| Endpoint | Admitted | Not admitted |
|---|---|---|
| Bastions (SSH) | the administrator addresses | every tenant, including the Kubernetes tenant (tested) |
| Kubernetes API | the administrator addresses; the cluster's own addresses (added by CAPO); the bootstrap instance while it manages the cluster | anything else |
| Instances (SSH) | their stack's bastion; named administrator addresses, none by default | anything else |

With one network for the administration and internal services roles, administrator addresses must be single addresses, never the network range: tenants joining that plane appear inside its range ([ADR-0005](../adr/0005-stacks-contracts-and-access.md), D5).

## Lifecycle

**Status:** delivered; the routes of the entry point as a reviewed input in `v0.6`.

```mermaid
---
config:
  themeVariables:
    fontSize: 14px
  flowchart:
    nodeSpacing: 25
    rankSpacing: 30
---
flowchart LR
    P["1. planes"] --> S["2. receivers"] --> E["3. entry point"] --> T["4. tenants"] --> S2["5. internal services"] --> P2["6. planes again<br/>(hub)"] --> D["7. domains"]

    classDef shared fill:#dbeafe,stroke:#1d4ed8,color:#1e3a8a
    classDef tenant fill:#ffedd5,stroke:#c2410c,color:#7c2d12
    classDef plane fill:#f3f4f6,stroke:#4b5563,color:#111827
    classDef outside fill:#ffffff,stroke:#6b7280,color:#111827
    class P,P2 plane
    class S,E,S2 shared
    class T tenant
    class D outside
```

The operations and their order:

| Operation | Order |
|---|---|
| Deploy | planes → shared services the tenants push to → entry point → tenants (Kubernetes: node image first) → shared services that admit named consumers (they need the tenants' sources) → planes again on hub planes → publish the domains |
| Publish or withdraw a domain | a reviewed change of the entry point's routes in the deployment repository, applied by `scripts/publish-domains.sh`: the metadata is updated in place |
| Add a tenant | [add a tenant](../guides/add-a-tenant.md) |
| Upgrade Kubernetes | new node image, then `spec.topology.version` of the Cluster |
| Rebuild after a loss | [rebuild](../guides/rebuild.md): the same order, from the first lost step |
| Tear down | [teardown](../guides/teardown.md): Kubernetes clusters first, then the internal services, the tenants, the entry point, the receivers, the planes |

**Who runs them.** [`lz`](../../tools/landing-zone/README.md), the deployment tool of the landing zone ([ADR-0018](../adr/0018-deployment-tool.md)), runs these operations in this order from one configuration file: `deploy`, `plan`, `upgrade`, `update-clusters`, `teardown`. It is an orchestrator, not a control plane: Terraform applies each stack, the states are the only record, and nothing of `lz` runs in the cloud, so it appears in no diagram of this page. Each operation can also be run by hand, stack by stack, as the guides say.

## Kubernetes clusters

**Status:** delivered: published cluster in `v0.2`, shared cluster and lifecycle in `v0.4`, repair of duplicated add-ons in `v0.5.1`, no longer needed with CAAPH v0.6.6.

A cluster is created by Cluster API with the OpenStack provider, from a temporary bootstrap instance, then manages itself ([ADR-0002](../adr/0002-platform-kubernetes.md)); its add-ons are declared with Cluster API, and its lifecycle beyond the landing zone is Cluster API's ([ADR-0009](../adr/0009-kubernetes-lifecycle.md)). A published cluster is a tenant ([`stacks/tenants/kubernetes`](../../stacks/tenants/kubernetes/README.md#how-the-cluster-is-created), where the creation and the settings are described); a cluster of shared services is a [shared service](../../stacks/shared/kubernetes/README.md) ([ADR-0010](../adr/0010-kubernetes-shared-services.md)).

**Hosted control planes** (`v0.7`, experimental, [ADR-0022](../adr/0022-hosted-control-planes.md)): a Kubernetes tenant may instead have its control plane run as pods of the shared cluster, by Kamaji, from an etcd datastore of that cluster. Its stack creates its network only ([`control_plane = "hosted"`](../../stacks/tenants/kubernetes/README.md#hosted-control-plane)); the shared cluster's stack declares the cluster, creates its workers in the tenant's project with the tenant's credential, and runs its cloud controller and the controller of its Cinder CSI driver, so the credential never reaches the tenant's cluster. The workers reach their control plane at an entry of the shared cluster on the internal services plane, admitted to that tenant alone; they open every connection, konnectivity included, so no path leads into the tenant.

## Security model

**Status:** delivered.

Who holds which credential, how far a compromised component reaches, and what inspects the traffic between projects: the [security model](security.md). The expected flows, row by row, are the [isolation matrix](../reference/isolation-matrix.md); the [isolation test](../guides/check-isolation.md) checks them on a deployment.

## Planes contract

What the stacks expect from planes provided by the cloud operator (names, ranges, MTUs, reserved ranges) is the [planes contract](../reference/planes-contract.md).

## Several landing zones, regions and sites

**Status:** the site and the tier as part of every name, delivered; several sites, planned in `v0.9` ([ADR-0021](../adr/0021-several-landing-zones-and-sites.md)).

A landing zone serves one organisation, one tier and one site: an organisation has one per tier ([ADR-0011](../adr/0011-environments.md)) and per site, and several organisations may share a cloud (in a multi-domain cloud, usually one per Keystone domain). Each has its own planes on hub planes, entry point, shared services, states and deployment repository; their names differ by site and tier, their ranges do not overlap on the operator planes they share, and nothing of one reaches the other.

A site (a region, a datacenter) holds its own landing zones, one per tier and per organisation; none spans two sites. Sites are active/passive: the published domains fail over from one entry point to the other by DNS, which you run and rehearse; the shared services of one site serve the tenants of that site only. What must cross the sites, the tenants' data replication, goes through declared replication paths, carried by an encrypted overlay between the hubs ([spec](../specs/regions.md)).

## Sizing and limits

What the test campaigns ran, project by project, what load balancers cost in amphorae, the single points of failure and the scale limits: [sizing and limits](../reference/sizing-and-limits.md).
