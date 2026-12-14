# Migrate a project of virtual machines

A project built outside the landing zone, moved to a tenant built beside it ([rebuild beside](existing-projects.md#three-ways-chosen-per-project)). The tenant is built and the data copied while the project keeps serving; the name of the service moves last, with one DNS change that can be reversed until the project is removed. During the switch some clients resolve the name to the project and some to the entry point: both answer, and no request fails.

The example is the one the test campaign runs ([below](#in-the-test-campaign)): a project with one instance, its data on a volume mounted on `/srv/data`, a page in HTTPS behind a floating IP, and the record `legacy.example.org` on that floating IP; it moves to a [`vm`](../../stacks/tenants/vm/README.md) tenant named `migrated`, published through the shared entry point. Your workload, its data and its tools are your own: the steps stay the same.

```mermaid
flowchart LR
    C["clients"] -->|"legacy.example.org<br/>before the switch"| P["the project<br/>page on its floating IP"]
    C -->|"after the switch"| E["shared entry point"]
    E -->|"SNI"| T["tenant migrated"]
    P -.->|"2. data, rsync<br/>through the bastions"| T

    classDef shared fill:#dbeafe,stroke:#1d4ed8,color:#1e3a8a
    classDef tenant fill:#ffedd5,stroke:#c2410c,color:#7c2d12
    classDef outside fill:#ffffff,stroke:#6b7280,color:#111827
    class E shared
    class T tenant
    class C,P outside
```

## Before you start

- **A short TTL on the record of the name**, 30 to 60 seconds, set at least one former TTL before the switch: the clients' resolvers then follow the switch, and the roll back, within a minute.
- **The tenant's project, credentials and range**, as in [add a tenant](add-a-tenant.md). The tenant serves HTTPS on 443 behind the entry point: a service on another port, or plain HTTP, changes its clients' URLs, which is a change of its own to make before or after the move, not during it.
- **Its certificate.** The tenant obtains the certificate of the name with an ACME DNS-01 challenge ([certificates](certificates.md)), which does not need the record to point to it: the certificate is there before the switch. The project keeps its own until it is removed: during the switch both serve the name with a valid certificate.
- **Who writes the record.** The record stays where it is, written by whoever writes it today (the project's owner, the DNS team); the move changes its address twice at most: forward, and back if needed.

## 1. Build beside

Add the tenant as [add a tenant](add-a-tenant.md) says, a `vm` tenant behind the entry point with the name of the service in its `domains`:

```toml
[[tenants]]
name   = "migrated"
type   = "vm"
cloud  = "migrated"                   # its clouds.yaml entry
cidr   = "10.27.0.0/24"
planes = { publication = "tenant", observability = "tenant" }
values = { exposure = "entry-point", egress = "router", instance_count = 1, domains = ["legacy.example.org"] }
```

```bash
lz deploy landing-zone.toml
```

`lz deploy` also publishes the tenant's domains (step 3): the entry point then routes the name to the tenant, which changes nothing for the clients as long as the record points to the project. Install the workload on the tenant's instances as you deploy it elsewhere (image, configuration management, the instances' user data).

| Checkpoint | How |
|---|---|
| the instances answer through the tenant's bastion, cloud-init `done` | `ssh -J <user>@<bastion of the tenant> <user>@<instance> cloud-init status` |

## 2. Move the data

The data path is your tool: a database's own replication, a backup restored, a copy. The project and the tenant do not reach each other (the isolation of the landing zone), but the administration machine reaches both through their bastions: the copy below goes through it, in two legs, with `rsync` on both instances.

```bash
rsync -a --rsync-path="sudo rsync" -e "ssh -J <user>@<bastion of the project>" <user>@<instance of the project>:/srv/data/ ./data/
ssh -J <user>@<bastion of the tenant> <user>@<instance of the tenant> sudo mkdir -p /srv/data
rsync -a --rsync-path="sudo rsync" -e "ssh -J <user>@<bastion of the tenant>" ./data/ <user>@<instance of the tenant>:/srv/data/
ssh -J <user>@<bastion of the tenant> <user>@<instance of the tenant> 'cd /srv/data && sha256sum -c marker.sha256'
```

Data that changes while the project serves is copied once ahead, then again during a short freeze of the writes just before the switch: the second copy only carries the difference.

| Checkpoint | How |
|---|---|
| the data on the tenant's instance is the project's | a checksum computed on the project, verified on the tenant (`sha256sum -c`) |

## 3. Publish the route first

The name published through the entry point while its record still points to the project, as in [publish a domain](publish-a-domain.md) (with `lz deploy`, done in step 1):

```bash
TF_DATA_DIR=.terraform/tenant-migrated scripts/request-domains.sh stacks/tenants/vm
OS_CLOUD=<entry of the entry point's project> scripts/publish-domains.sh
```

Then the tenant answers through the entry point, asked at the entry point's address directly, while the name still resolves to the project:

```bash
curl --resolve legacy.example.org:443:<public address of the entry point> https://legacy.example.org/
dig +short legacy.example.org      # still the project's floating IP
```

| Checkpoint | How |
|---|---|
| the tenant answers through the entry point | the `curl` above, the certificate checked |
| the clients still reach the project | the record unchanged |

## 4. Switch the name

The last change: the record of the name on the public address of the entry point (`tofu output load_balancer` in `stacks/shared/entry-point`). Write it with the tool that writes it today; with OpenStack's DNS service:

```bash
openstack recordset set <zone> legacy.example.org. --record <public address of the entry point>
```

During one TTL, and the time the DNS service needs to propagate it, both answers coexist. Request the name in a loop meanwhile, each request resolving it again: every answer comes from the project or from the tenant, none fails.

| Checkpoint | How |
|---|---|
| no request failed during the switch | a client loop, each request resolving the name |
| the name resolves to the entry point, the answers come from the tenant | `dig +short legacy.example.org`; the loop's last answers |

## 5. Roll back

Until the project is removed, the move is undone by the same change reversed: the record back on the project's floating IP. The project kept running, its data as it was at the copy; data written on the tenant since the switch is carried back with the tool of step 2, the other way.

```bash
openstack recordset set <zone> legacy.example.org. --record <floating IP of the project's page>
```

Check it as the switch, with the client loop: no request fails, then the answers come from the project. To move forward again, step 4 once more.

## 6. Retire the old project

Once the tenant has served long enough for you to be confident (a week, a cycle of the business), the project is removed by whoever owns it, with the tool that built it. Before that, the domain's entry in the entry point stays and the record stays on it; after it, there is nothing to roll back to.

- If the project was connected to the planes (type `existing`, [Connect](existing-projects.md#connect-step-by-step)), its owner detaches it first, then its block leaves `landing-zone.toml` and `lz deploy` removes its attachment.
- `lz teardown` never destroys what a project of type `existing` holds: the project's removal is its owner's.
- Nothing is left in the project once it is removed: servers, volumes, floating IPs, routers, networks, security groups, and the records it wrote.

## In the test campaign

The campaign runs this scene when its configuration has clouds entries named `legacy` and `migrated` ([test procedure](../maintainers/test-procedure.md#the-move-to-a-tenant-built-beside-optional-scene)): `lz campaign private-cloud migrate-vm`. The project is the one of the [Connect scene](existing-projects.md#connect-step-by-step), whose owner's configuration ([`tests/fixtures/legacy`](../../tests/fixtures/legacy/README.md)) also writes the record; the steps run the sections above:

| Step | Section |
|---|---|
| `migrate-build` | [1. Build beside](#1-build-beside) |
| `migrate-data` | [2. Move the data](#2-move-the-data) |
| `migrate-route` | [3. Publish the route first](#3-publish-the-route-first) |
| `migrate-switch` | [4. Switch the name](#4-switch-the-name) |
| `migrate-rollback` | [5. Roll back](#5-roll-back), then forward again |
| `teardown`, `legacy-down`, `leftovers` | [6. Retire the old project](#6-retire-the-old-project) |
