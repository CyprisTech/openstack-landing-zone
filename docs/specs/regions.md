# Spec: several sites

- **Status:** Proposed — its release is given in the README's [status](../../README.md#status) (`v0.9`)
- **Related:** [ADR-0021](../adr/0021-several-landing-zones-and-sites.md) (landing zones per site), [ADR-0012](../adr/0012-resilience-scope.md) (resilience scope), [ADR-0006](../adr/0006-exposure.md) (exposure), [trade-offs](../concepts/trade-offs.md#6-regions-and-sites) (regions and sites)

## Problem

A landing zone lives in one region: its planes, routers, load balancers and their amphorae are regional in Neutron and Octavia. An organisation that wants a second region or datacenter to fail over to has no documented way to deploy it and to replicate its tenants' data between the two.

## Goal

Each site holds its own landing zones, one or several (one per tier and per organisation), and no landing zone spans two sites ([ADR-0021](../adr/0021-several-landing-zones-and-sites.md), D1 and D3); they are deployed with the same stacks and `lz`, without collision. The sites are active/passive: the published domains fail over from one entry point to the other by DNS. What must cross the sites, the tenants' data replication, goes through declared replication paths, and nothing else.

Out of scope, as for the other failures ([ADR-0012](../adr/0012-resilience-scope.md)): deciding and running the failover, the replication itself (the tenants' and the backup integration point's), and the recovery objectives of each workload.

## Design

1. **One or several landing zones per site, none across sites.** Each has its own planes, hub, entry point, shared services, states and `lz` configuration; the site is part of every name, the ranges of the two sites do not overlap.
2. **No reach across sites**, except D4 of ADR-0021: the shared services of one site serve the tenants of that site only, before and after a failover.
3. **Declared replication paths.** A tenant declares its counterpart in the other site (addresses and ports); the hubs of the two sites carry it through an encrypted overlay, or the provider's interconnect where one exists; the admission rules come from the stacks' outputs of each site, nothing written by hand.
4. **Active/passive entry points**, a short TTL on the public records; the failover is a DNS change.

```mermaid
flowchart LR
    DNS(["Public DNS<br/>short TTL"])
    subgraph RA["Site A, a landing zone (active)"]
        EPA["entry point"]
        SA["shared services"]
        TA["tenants"]
        HA["hub"]
    end
    subgraph RB["Site B, a landing zone (passive)"]
        EPB["entry point"]
        SB["shared services"]
        TB["tenants"]
        HB["hub"]
    end
    DNS --> EPA
    DNS -.->|"failover"| EPB
    TA -.->|"declared replication path"| HA
    HA <-->|"encrypted overlay"| HB
    HB -.-> TB

    classDef shared fill:#dbeafe,stroke:#1d4ed8,color:#1e3a8a
    classDef tenant fill:#ffedd5,stroke:#c2410c,color:#7c2d12
    classDef plane fill:#f3f4f6,stroke:#4b5563,color:#111827
    classDef other fill:#ffffff,stroke:#6b7280,color:#111827,stroke-dasharray:4 3
    classDef outside fill:#ffffff,stroke:#6b7280,color:#111827
    class DNS outside
    class EPA,EPB,SA,SB shared
    class HA,HB plane
    class TA,TB tenant
    class RA,RB other
```

## Dependencies and order

1. Several landing zones side by side in one cloud (ADR-0021, D1): names, ranges and DNS zones, documented and checked by `lz`.
2. The replication path: its declaration in the tenant stacks and `lz`, its admission, the overlay's attachment on the hubs.
3. The test (ADR-0021, D5): two sites side by side in one region; the isolation test in each, and across them nothing reached but the declared replication path.

## Proposed decisions

- An overlay that works on any OpenStack cloud, above Neutron, rather than a provider feature such as OVHcloud's vRack ([trade-offs](../concepts/trade-offs.md#6-regions-and-sites)).
- Active/passive entry points with a DNS failover; active-active is left to a global load balancing service outside OpenStack and to replicated data.

## Open questions

- The overlay itself: WireGuard between instances of the hubs, IPsec as a VPN service of the cloud, or a provider interconnect; who operates it.
- How `lz` joins two deployments: a file of the other site's outputs, or both configurations read together.
