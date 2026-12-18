# What the repository contains

The layers of the repository, the stacks of the test scenario and the module every stack is built on. The README gives the overview; the [architecture](../concepts/architecture.md) details each part.

| Layer | Content | Use |
|---|---|---|
| Decisions | [ADRs](../adr/README.md), [trade-offs](../concepts/trade-offs.md), [who it is for](../concepts/audiences.md) | read, challenge, adapt |
| Building blocks | [`stacks/shared/planes`](../../stacks/shared/planes/README.md) (any planes, a role per plane, provided or built), [`modules/`](../../modules) (joining a plane, admission rules, bastion, metrics agent, ACME client, [Kubernetes cluster](../../modules/kubernetes-cluster/README.md), [hosted control planes](../../modules/hosted-control-plane/README.md)) | use as they are |
| Deployment tool | [`lz`](../../tools/landing-zone/README.md): deploys a landing zone from one configuration file, and plans, upgrades and tears it down; Terraform applies each stack ([ADR-0018](../adr/0018-deployment-tool.md)) | deploy, upgrade, check |
| Test scenario | Three planes (publication, observability, internal services); a shared entry point; a metrics receiver and an internal service, test fixtures that stand in for yours; the [shared cluster](../../stacks/shared/kubernetes/README.md) (a Kubernetes cluster for shared services), whose services are demonstrated, not operated; two tenant types: [`vm`](../../stacks/tenants/vm/README.md), as a web tenant behind the entry point and a private tenant with neither exposure nor egress, and [`kubernetes`](../../stacks/tenants/kubernetes/README.md); the [isolation test](../guides/check-isolation.md) | deploy as a working example, then adapt or extend |

`stacks/shared` holds what the landing zone provides to the tenants: the connectivity (`planes`) and the services (`entry-point`, `egress`, `kubernetes`, `vm`); `stacks/tenants`, the tenants, each in its own project.

The scenario is one instance of the design, chosen to exercise the design areas. Its three planes, by purpose and by name in the code:

| Purpose | Key in `shared/planes` |
|---|---|
| Publication: the entry point reaches the tenants' service addresses | `publication` |
| Observability: every project pushes its metrics, logs and audit events | `observability` |
| Internal services offered to some tenants | `internal` |

Another plane or shared service is declared in `shared/planes`; the stacks that join it name it in their call to [`modules/plane-attachment`](../../modules/plane-attachment/README.md). Each stack has its own state and `clouds.yaml` entry ([architecture](../concepts/architecture.md)).

| Stack | Role in the scenario |
|---|---|
| [`stacks/shared/planes`](../../stacks/shared/planes/README.md) | The planes: adopts the cloud operator's external networks, or builds shared networks in the hub project with a transit router; derives the routes of every project |
| [`stacks/shared/entry-point`](../../stacks/shared/entry-point/README.md) | A load balancer and two proxies routing by TLS server name to the tenants' service addresses, without decrypting |
| [`stacks/shared/egress`](../../stacks/shared/egress/README.md) | The shared egress: forward proxies on the internal services plane, each tenant admitted to the names it declared |
| [`stacks/shared/kubernetes`](../../stacks/shared/kubernetes/README.md) | The shared cluster, not published: an internal ingress and layer 4 services, admitted to their consumers only |
| [`stacks/shared/vm`](../../stacks/shared/vm/README.md) | A shared service on virtual machines: one address per service on the internal services plane, admitted to its consumers only; your workload |
| [`stacks/tenants/vm`](../../stacks/tenants/vm/README.md) | Virtual machines, their exposure and egress declared: behind a load balancer, published through the entry point or with their own address; or private, with neither exposure nor egress |
| [`stacks/tenants/kubernetes`](../../stacks/tenants/kubernetes/README.md) | The published cluster, a Kubernetes cluster created with Cluster API ([node image](../../images/kubernetes-node/README.md)) |

## Built on terraform-openstack-tenant

Every stack describes its project with the [terraform-openstack-tenant](https://github.com/CyprisTech/terraform-openstack-tenant) module, and inherits its properties:

- **One model for every project.** Tenants, shared services and the hub are described the same way — networks, routers, security groups, instances, load balancers, DNS — so the architecture is a composition, not a collection of scripts.
- **Composition across stacks and teams.** Objects owned by another stack are passed in as values (*adoption*), never looked up behind the caller's back; outputs follow a provider-neutral contract that upper layers (Kubernetes, configuration management, inventories) consume.
- **Safe day-to-day changes.** Every resource key comes from the input: one plan, no `-target`, and an empty plan after apply. Lifecycle behaviours are fixed and documented, and inputs are validated before anything is created.
- **Least privilege by construction.** A member role on the project is enough; the module reads no other project and creates no unnecessary secret.
- **No imposed tooling.** No backend, secret store or CI tool; OpenTofu and Terraform on equal footing; tested on a real cloud before every release.
- **The same model down to the foundation.** The [`cloud-baseline`](https://github.com/CyprisTech/terraform-openstack-cloud-baseline) module, in its own repository, describes what needs the administrator role — projects, quotas, users, shared networks — with the same model, for private clouds.
