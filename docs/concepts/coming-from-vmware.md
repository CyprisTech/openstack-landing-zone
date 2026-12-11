# Coming from VMware

For a platform team that ran its teams on vSphere and NSX and now runs OpenStack ([profile A](audiences.md#a-platform-team-of-a-private-openstack-cloud)): what the landing zone gives in place of what you had, and what it leaves to other tools. The landing zone answers the organisation of the cloud after the migration, not the migration itself.

## What maps to what

| On VMware | In the landing zone |
|---|---|
| A tenant: an organisation and its virtual datacenter in vCloud Director, or a folder and resource pool in vCenter | A project per tenant and per shared service, with its own quotas, credentials and networks ([ADR-0003](../adr/0003-scope-and-boundary.md)) |
| NSX segments of a tenant | The tenant's own networks in its project |
| Segments shared between tenants (management, backup, monitoring) | Planes: shared networks by purpose (publication, internal services, observability), each project joining only the planes it needs, with a role on each ([ADR-0004](../adr/0004-planes-and-isolation.md)) |
| Tier-1 gateway per tenant, Tier-0 gateway at the edge | A router of the tenant on each plane it joins; the operator's external networks as planes, or a hub project with a transit router |
| Distributed firewall rules on each VM (micro-segmentation) | Security groups at every target, generated from the declared roles and consumers rather than written by hand, and checked by the [isolation test](../guides/check-isolation.md) |
| NSX or Avi load balancers, a virtual IP per application | Octavia; one shared entry point for many domains (SNI, TLS kept by the tenant), or a public address per tenant ([ADR-0006](../adr/0006-exposure.md)) |
| SNAT at the edge for outbound traffic | Egress declared per tenant: through its router, through a shared egress with an allow-list, or none ([ADR-0016](../adr/0016-network-services-and-edge-by-level.md)) |
| Blueprints and workflows (Aria Automation) | Stacks with explicit contracts, deployed and upgraded by `lz`, every change reviewed in a merge request ([ADR-0018](../adr/0018-deployment-tool.md)) |
| vSphere HA and DRS rules (anti-affinity) | Instances spread over hosts and availability zones by server groups; restarting instances after a host failure is the cloud's (for example Masakari) ([ADR-0012](../adr/0012-resilience-scope.md)) |
| Monitoring that reaches into each VM | Metrics, logs and audit events pushed by each project to your receivers, by default ([ADR-0007](../adr/0007-monitoring.md)). A pull model, if you choose it, goes through an access path that the tenant declares from a monitoring shared service ([ADR-0020](../adr/0020-paths-into-tenants-and-published-shared-services.md), `v0.7`); nothing else connects into a project |

## Bringing the migrated workloads in

Migrated virtual machines land in projects; the landing zone takes those projects in one at a time, connected to the planes as they are, taken over into a stack, or rebuilt beside ([existing projects](../guides/existing-projects.md)). New teams start directly as tenants.

## What stays outside

| You need… | Where it comes from |
|---|---|
| Moving the virtual machines and their disks (V2V), Windows workloads and their drivers | A migration tool (virt-v2v, or a vendor's migration service) and the cloud's images |
| Backup and recovery of the workloads | Your backup product, connected at the backup [integration point](../reference/integration-points.md) (`v0.8`) |
| A self-service portal for the teams | The cloud's dashboard or a portal above the landing zone; the landing zone gives each team its project, declared by the platform team |
| Enterprise single sign-on, quotas, chargeback | The cloud's foundation (Keystone federation, [`cloud-baseline`](https://github.com/CyprisTech/terraform-openstack-cloud-baseline) for projects and quotas, your billing) |
| A central firewall inspecting the traffic between tenants | A firewall isolates only what cannot go around it; see [who it is for](audiences.md#outside-the-landing-zone-compatible-with-it) |
