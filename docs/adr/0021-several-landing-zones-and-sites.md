# ADR-0021: Several landing zones in a cloud, and landing zones per site

- **Status:** Proposed
- **Date:** 2026-12-10
- **Deciders:** maintainers
- **Refines:** [ADR-0003](0003-scope-and-boundary.md) (Keystone domains, sites in scope), [ADR-0011](0011-environments.md) (one landing zone per tier), [ADR-0012](0012-resilience-scope.md) (a region: one site per state, the hubs joined)

## Context

The design has assumed one landing zone per cloud, except for the environments: [ADR-0011](0011-environments.md) gives each tier its own landing zone. Two other cases bring several landing zones together:

- **Several organisations on one cloud**: the subsidiaries of a group, departments with their own governance, a hosting provider separating groups of customers. The audiences already put "projects administered by several organisations" outside one landing zone. A multi-domain cloud usually gives each organisation its Keystone domain, which [ADR-0003](0003-scope-and-boundary.md) mentions only for authentication.
- **Several sites**: a second region or datacenter to fail over to. The spec of several regions described one deployment spanning the regions, the planes extended between them by an overlay so that the shared services and tenants of one region reach those of the other. That contradicts what the sites are for: an active/passive failover, where the passive site holds the same landing zone and its services must not be reached from the active one.

## Decision

### D1 — A landing zone serves one organisation, one tier and one site

A landing zone never serves several organisations; an organisation has one landing zone per tier ([ADR-0011](0011-environments.md)) and per site (D3), each deployed and upgraded on its own. Several landing zones may therefore share a cloud: those of one organisation, and those of others. Each has its own planes on hub planes, entry point, shared services, states and deployment repository. To coexist:

- distinct names: the site and the tier are part of every name;
- ranges that do not overlap on any plane the landing zones share (operator planes);
- their own DNS zones;
- nothing of one reaches the other, unless D4 joins them.

### D2 — Keystone domains

A domain is a delegation of administration: an organisation, its users, its projects. A multi-domain cloud usually maps an organisation to a domain, hence one landing zone per domain. A landing zone may still span domains: its stacks use project-scoped credentials and work in any domain, and its hub planes are shared by RBAC with projects of other domains where the cloud's policy allows it. Creating the projects, users and groups of a domain is level 1 ([`cloud-baseline`](https://github.com/CyprisTech/terraform-openstack-cloud-baseline)).

### D3 — Landing zones per site, none across sites

A landing zone lives in one site (a region, a datacenter); a site holds one or several, one per tier and per organisation (D1), each deployed and upgraded on its own: its planes, hub, entry point, shared services, states and `lz` deployment. No landing zone spans two sites. Sites are active/passive: the passive site holds the same landing zones, the published domains fail over from one entry point to the other by DNS, which the deployer runs and rehearses. **The shared services of one site are not reached from the other**: after a failover, the tenants use those of their site.

### D4 — What joins two sites: declared replication paths only

Two sites may be joined for what must cross them: the tenants' data replication. A tenant declares a replication path to its counterpart in the other site (its addresses and ports, admitted like the other declared paths), carried by an encrypted overlay between the hubs, or by an interconnect of the provider where one exists. The planes are not extended between sites, and no shared service is reached across them.

### D5 — What is tested

Two landing zones deployed side by side in one region, with different names and ranges: both apply without conflict, the isolation test runs in each, and across them nothing is reached except a declared replication path. The failover itself, the overlay's behaviour under failure and the replication are not tested ([ADR-0012](0012-resilience-scope.md), D3).

## Consequences

- The spec of several regions is rewritten as sites joined by replication paths; `lz` deploys one site per configuration, and joins two deployments rather than spanning them.
- The architecture states the coexistence of several landing zones and the landing zones per site; the trade-off of regions and sites follows.
- ADR-0012 keeps its region row; "the hubs joined by an encrypted overlay" is read as D4: an overlay for declared replication paths.
- `cloud-baseline` creates projects, users and groups in a domain (its issue on Keystone domains).
