# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html). Before `v1.0.0`, minor versions may contain breaking changes; each one comes with migration notes.

## [Unreleased]

### Added

- Hosted control planes for Kubernetes tenants ([ADR-0022](docs/adr/0022-hosted-control-planes.md)): with `hosted_control_planes`, the shared cluster runs the control planes of tenants' clusters as pods, with Kamaji and its Cluster API provider (an edge build, pinned, its chart checked by digest, telemetry off), from etcd datastores it declares, shared or dedicated. Each hosted cluster gets an entry of the shared cluster on the internal services plane (API, konnectivity) admitted to its tenant alone; its cloud controller and Cinder CSI controller run beside its control plane, with the tenant's credential, which never reaches the tenant's cluster. The tenant's stack takes `control_plane = "hosted"` and creates the network only (output `hosted`); `lz` deploys such tenants (`control_plane`, `hosted_by`, `hosted`), gives their credentials at each run, and the isolation test gets their rows (`check.py --hosted`). New module `modules/hosted-control-plane`.
- Guide [migrate a project of virtual machines](docs/guides/migrate-a-vm-project.md) (rebuild beside): the tenant built beside, the data moved, the route published first, the name switched last under requests, the roll back, the old project retired. The campaign runs it as an optional scene (`lz campaign private-cloud migrate-vm`, steps `migrate-build`, `migrate-data`, `migrate-route`, `migrate-switch`, `migrate-rollback`) with clouds entries `legacy` and `migrated`; the test project of type `existing` gets an optional service (a data volume, a page on a floating IP, the DNS record of its name).

### Fixed

- `lz campaign --from v0.6.0`: the steps of the previous release (`options.from.previous`) still named those of v0.5.1; the deployment of v0.6.0 stopped at `publish` (#103).
- The teardown skips the stacks never applied (a campaign stopped early, or one that runs a few steps) instead of failing on them and leaving the applied ones up.
- `lz check` on a deployment without a private tenant: `check.py --rows` no longer requires `--private`, and `lz check` shows the output of the test, its table and its errors.

### Changed

- Every stack pins terraform-openstack-tenant `v0.1.9` (was `v0.1.6`; its `v0.1.7` and `v0.1.8` are yanked): the router that holds the gateway address of a subnet is attached by subnet, a replaced router takes its interfaces with it, server groups are never replaced in place, warnings for ignored instance changes and implicit default gateways. **Migration:** the state of each stack moves before its first apply with the new module; `lz upgrade` (and the campaign step `migrate`) runs the module's `scripts/migrate-gateway-attachment.py` on the plan of each stack, then plans again: nothing changes on the cloud. By hand, see [upgrade](docs/guides/upgrade.md). Tested from v0.6.0 (mode interface): ten stacks, nothing replaced or destroyed, no request lost under load.
- `lz` output easier to read: its own lines coloured on a terminal (`NO_COLOR`, `FORCE_COLOR`), the summary's columns as wide as their content and its guides one per line, the steps' start and end lines printed only for a notification hook; `lz status` counts the resources of each stack by family (`--resources` lists them); the columns of the isolation test as wide as their labels, its results in green or red; a deployment's run no longer named twice (`lz deploy`, not `lz deploy deploy`).
- ADR-0015 to ADR-0018 accepted.
- `lz` prints the paths under the reference's root relative to it, where the commands run, and the home directory as `~`; the summary lists the guides of the steps below its table.

## [0.6.0] - 2026-11-27

Network services and the edge by level ([ADR-0016](docs/adr/0016-network-services-and-edge-by-level.md)), upgrades between releases ([ADR-0017](docs/adr/0017-upgrades-between-releases.md)) and `lz`, the deployment tool of the reference ([ADR-0018](docs/adr/0018-deployment-tool.md)). Tested by the release campaign of 2026-11-27 in both plane modes, the hub planes upgraded from v0.5.1 ([test results](docs/concepts/test-results.md)).

**Breaking changes**, each with its migration below:

- `exposure` and `egress` are required in the `vm` stack; `exposure` and `egress` in the `kubernetes` tenant stack, `egress` in `shared/kubernetes`.
- The `isolated` stack is removed: a private tenant is a `vm` stack with `exposure = "none"` and `egress = "none"`.
- The domains of the entry point are a reviewed input, `domains.auto.tfvars.json`: `publish-domains.sh` no longer gathers them from the tenants.
- A Kubernetes cluster is updated with `update-cluster.sh` after each apply of its stack; an apply alone changes nothing in the cluster.
- The Kubernetes clusters admit as Services of type `LoadBalancer` only the entries of their stack.
- The test campaign moves from `tests/campaign` to `tools/landing-zone` (`lz campaign`).

### Added

- `lz`, the deployment tool of the reference ([ADR-0018](docs/adr/0018-deployment-tool.md), [README](tools/landing-zone/README.md)): `lz init` writes a deployment repository outside the reference; `lz deploy` deploys your landing zone from `landing-zone.toml` ([example](examples/deployment/landing-zone.toml)): its planes, entry point, tenants and shared services, in projects it creates nothing in, each stack with its own state in your backend; `lz try` deploys the reference scenario with its test fixtures; `apply`, `plan`, `status`, `update-clusters`, `upgrade`, `teardown`; `lz campaign` runs the maintainers' tests. Its unit tests are in `tests/landing_zone`.
- `lz check` ([guide](docs/guides/check-isolation.md)): the isolation rows of your deployment, produced from its members by rules that hold for any deployment, and rows of your own; `tests/isolation/check.py` runs them standalone (`--rows`). The table of the rules in the [isolation matrix](docs/reference/isolation-matrix.md) is generated from them; a unit test keeps it current.
- Stack `shared/vm`: a shared service on virtual machines on the internal services plane, with the contract of the shared cluster: one address per service (an internal load balancer above the instances), the consumers admitted on its ports only, names in the internal zone or as `dns_records`, ACME certificates terminated by the service, the metrics agent, the instances spread over the zones; your workload as cloud-init parts, a demonstration without it. The test scenario's internal service is one; the fixture `tests/fixtures/internal-service` is removed.
- Stack `shared/egress`: the shared egress of the landing zone ([ADR-0016](docs/adr/0016-network-services-and-edge-by-level.md), D1), Squid forward proxies behind an Octavia load balancer on the internal services plane; each tenant reaches the names it declares, every request is logged; the tenants delivered as instance metadata, a change replaces no instance.
- `vm`: `egress = "shared"` (input `shared_egress`): no egress router, no default route, the proxy for apt, the shells and the system services; the instance waits for its admission at first boot.
- `vm`: `exposure = "none"` and `egress` (`router` or `none`), declared per tenant ([ADR-0016](docs/adr/0016-network-services-and-edge-by-level.md), D1); `name` names the tenant's resources (`<site>-<name>`). With neither exposure nor egress, a private tenant: no service address, no default route, no package, a stand-in workload from the image that pushes `workload_up`.
- `kubernetes`: `exposure = "none"`, a private cluster: no ingress, no service address, no route to the publication plane; it keeps its egress. Chosen at creation.
- Kubernetes stacks: a `services` input for your own layer 4 services: on the internal services plane in `shared/kubernetes` (admitted to the consumers by default, outputs `services`), at a public floating IP of `egress_network` in `tenants/kubernetes` (sources required, not on a private cluster).
- Kubernetes clusters (published and shared): an admission policy (`load-balancer-entries`, ValidatingAdmissionPolicy) admits as Services of type `LoadBalancer` only the entries of the stack and internal load balancers whose sources are within the cluster network.
- Kubernetes: `update-cluster.sh` ([ADR-0017](docs/adr/0017-upgrades-between-releases.md), D3), run from the administration sources with the cluster's kubeconfig after each apply of the stack: the providers of Cluster API when the release changes their versions, the credential, the ClusterClass, the add-ons, the certificates and the cluster. `create-cluster.sh` runs it too; `scripts/cluster-files.sh` writes the stack's scripts and manifests into the directory it runs from.
- Kubernetes: the revision of a cluster, the digest of its stack's manifests and scripts, recorded in the cluster by `update-cluster.sh` (ConfigMap `platform/landing-zone`): `update-cluster.sh --check`, `lz status` and a row of the isolation test show a cluster behind its stack.
- Entry point and shared cluster: `dns` (`designate`, the default, or `output`) and the `dns_records` output, keyed `"<name> <type>"` ([ADR-0016](docs/adr/0016-network-services-and-edge-by-level.md), D2): the records written in Designate, or published with another DNS provider on a cloud without it. `internal_zone.id` is optional with `dns = "output"`.
- Resolvers and time as requirements on the cloud ([planes contract](docs/reference/planes-contract.md)); test fixture `tests/fixtures/resolver`, Unbound behind the internal services plane, for a tenant without egress (D3).
- Isolation test: name resolution, the resolver in use, the shared egress, the load balancers outside the entries, no routed IPv6 ([ADR-0015](docs/adr/0015-ipv6.md), D2) on the instances and the pods.
- Guides: [upgrade to a new release](docs/guides/upgrade.md), [check the isolation](docs/guides/check-isolation.md); the Kubernetes lifecycle with `update-cluster.sh`. Specs of the segments provided by the operator and of shared services on virtual machines.
- Campaign: the upgrade from the previous release (`--from <tag>`): the release deployed in a worktree with its own campaign, then this commit applied over its states under load, `migration.json` listing per stack what was replaced or destroyed and the requests that failed. The steps run the guides' commands and name the sections they run, which the CI checks; a preflight checks every credential and refuses projects that hold objects (`--allow-existing`); the teardown runs in three parallel waves; a repair hook for the known failures of your cloud.
- CI: ruff lints the Python, shellcheck checks the rendered scripts of the clusters.

### Changed

- **`exposure` and `egress` are required** in the `vm` stack and the `kubernetes` tenant stack, and `egress` in `shared/kubernetes`: what a tenant exposes and reaches is written in its configuration. A cluster accepts `egress = "router"` only, its own router to `egress_network` without filtering or logging; the shared egress for clusters comes in `v0.7`, `none` with the registry caches of `v0.8`. **Migration:** a configuration that left them out sets the values of the earlier defaults, `exposure = "entry-point"` and `egress = "router"`: the plan is then empty.
- **The `isolated` stack is removed** ([ADR-0016](docs/adr/0016-network-services-and-edge-by-level.md), D1). Its transit router no longer sends a default route to the observability plane; the isolation test names it `private`. **Migration:** redeploy it with `vm` (`name`, `web_cidr`, `exposure = "none"`, `egress = "none"`, `instance_count = 1`); its state does not move from one stack to the other. The share of its attachment, renamed in the same project, fails once with `DuplicateRbacPolicy` (the new share created before the old one is destroyed): apply `shared/planes` again.
- **The domains of the entry point are a reviewed input** ([ADR-0016](docs/adr/0016-network-services-and-edge-by-level.md), D5). `scripts/publish-domains.sh` plans the entry point from `domains.auto.tfvars.json`, prints the domains the plan adds, changes or withdraws, and applies the plan when it is not empty; `scripts/request-domains.sh` writes a tenant's `published_domains` into that file, the change to review. **Migration:** keep the `domains.auto.tfvars.json` your last publication wrote, in your deployment repository: the next publication changes nothing.
- **A Kubernetes cluster follows its stack through `update-cluster.sh`** ([ADR-0017](docs/adr/0017-upgrades-between-releases.md)), no longer through its bootstrap instance, which is only used to create, delete or repair a cluster. **Migration:** after applying each Kubernetes stack, run `update-cluster.sh` with the cluster's kubeconfig ([upgrade guide](docs/guides/upgrade.md)). A Service of type `LoadBalancer` you created outside the entries keeps running, but is refused at its next change: declare it in `services`. A bootstrap instance kept since v0.5.1 still has that release's scripts: copy the current ones to its `/opt/platform` before deleting a cluster from it ([teardown](docs/guides/teardown.md)).
- **Upgrade from v0.5.1**, tested on 2026-11-27 under load on hub planes: apply the stacks in the deployment order, then run `update-cluster.sh` for each cluster, as the [upgrade guide](docs/guides/upgrade.md) says; no request failed during the applies.
- **The test campaign is `lz campaign`**, in `tools/landing-zone` (it was `tests/campaign/run.py`); each tenant has its own state (`<name>.tfstate`, its own data directory).
- Kubernetes: CAAPH v0.6.6, which no longer duplicates the Helm release proxies after `clusterctl move` ([kubernetes-sigs/cluster-api-addon-provider-helm#606](https://github.com/kubernetes-sigs/cluster-api-addon-provider-helm/pull/606)); the repair in `create-cluster.sh` is removed, the script stops if a duplicate still appears. `create-cluster.sh` without inline programs (296 lines, 147 now).
- Kubernetes: the files of the bootstrap instance are written compressed, and a precondition says at plan when its user data would exceed what Nova accepts.
- Kubernetes: deleting a cluster whose bootstrap instance was removed brings it back first (`bootstrap = true`, an apply), then deletes the cluster from it.
- Campaign sizing: the Kubernetes machines boot from volumes, as the stacks do by default.
- Documentation: what OpenStack leaves to each organisation and what the reference deploys; the ways a cloud gives networks and what a firewall isolates; one network and one router per plane, the security groups as the boundary, NAT not relied on ([trade-offs](docs/concepts/trade-offs.md)); `lz` as the way to deploy, the stacks by hand as the other; a reference you deploy and run yourself.

### Fixed

- `delete-cluster.sh` deletes the persistent volume claims of the cluster, and waits for their Cinder volumes, before deleting it: they stayed in the project, at a cost.
- The metrics agent stops after 5 seconds when the receiver cannot be reached yet: its restart waited a minute and failed, and cloud-init ended in error.
- Campaign: the wait for a bootstrap instance retries SSH until it answers; a run started again keeps the published domains; the isolation test reads the outputs of the clusters from their own state.

## [0.5.1] - 2026-11-20

### Added

- Campaign tooling in Python (`tests/campaign/run.py`, standard library only), replacing the Bash `run.sh`: a scenario per profile (`private-cloud`, `public-cloud`) that also sets the inputs of the profile, a dry run, a JSON report with the duration of every step, apply and destroy, the time until the entry point answers steadily, one asciinema recording per step (`--record`), the output of the cluster scripts streamed as they run, unit tests run by CI. Validated by full campaigns in both plane modes (2026-11-19). The public cloud scenario has not run on a public cloud yet.
- Profiles in the README ([ADR-0014](docs/adr/0014-profiles.md)): the inputs that differ between `private-cloud` and `public-cloud`; each campaign scenario sets them.
- Bastion placement ([ADR-0014](docs/adr/0014-profiles.md), D2): `bastion_placement = "stack-network"` puts the bastion on the stack's network, its floating IP on the egress router (the public router for the entry point), when the administration network is the stack's egress network. It saves a network and a router per project: the stacks of the public cloud profile fit in 4 routers. The default stays `"own-network"`; the isolated tenant, with no egress, has no such input. A variable of its own, not an attribute of `bastion`: the profile's choice can be set without repeating the cloud's values of `bastion`. Mocked tests in `stacks/tenants/vm`.

### Changed

- IPv6 ([ADR-0015](docs/adr/0015-ipv6.md)): IPv4 until `v1.0`, then one address family per deployment; dual stack only once the OpenStack provider and the cloud controller support it. The Status lists IPv6 after `v1.0`; `v1.0` is tested on a private cloud (all of it) and on a public one (what differs).
- ADR-0011 to ADR-0014 accepted.
- Planes contract: two planes must not route the same destination; security group quotas; DNS is optional. Isolation matrix: what the isolated tenant reaches is what its plane routes.
- The `subnet` of an external network (`egress_network`, `public_network`, `bastion.external_network`, `admin_network`) is optional: without it, Neutron chooses. A public network with several subnets of the same name (OVHcloud's `Ext-Net`) could not be looked up by name.
- Documentation: a README introduction that covers the whole reference, both exposures included, and a [glossary](docs/concepts/glossary.md); the [architecture](docs/concepts/architecture.md) states for each part whether it is delivered or planned, and links to its detail, moved to the guides, the stacks' READMEs, a [security model](docs/concepts/security.md), [sizing and limits](docs/reference/sizing-and-limits.md) and a [spec of several regions](docs/specs/regions.md); two more [trade-offs](docs/concepts/trade-offs.md) (hub planes as shared segments, a bastion per stack).

### Fixed

- Kubernetes, repair of the duplicated CAAPH release proxies after `clusterctl move` (shipped in v0.5.0, run on a cloud for the first time on 2026-11-19): the repair ran after the bootstrap instance's address had left the API sources and could wait for hours; it now runs first, with a request timeout. Each repaired chart is installed once more from its single proxy, after the Services of its release are deleted: the uninstall of the deleted proxies removed the Service of the new release (an ingress without its load balancer). The script then waits for the load balancers of the repaired release: the cluster used to be handed over while an ingress was still without an address. Duplicates occur at the creation of a cluster, not at its upgrades.
- Kubernetes, `create-cluster.sh` run again after `clusterctl move` (an earlier run stopped later, on a certificate for example): it created the cluster a second time in an empty kind cluster, which adopted the API load balancer and waited for machines. It now continues on the cluster itself, and stops if the cluster cannot be reached. The script reaches the bootstrap instance at its creation: an apply does not update it on an existing instance.
- Kubernetes, the namespace of an ingress created by CAAPH while `create-cluster.sh` created it: the script stopped on `AlreadyExists`.
- Test ACME authority: a restart of Knot (unattended upgrades restart it in the first hour of the instance) dropped the challenge records kept in its journal only, and a certificate never became ready. Each update is now written to the zone file.

### Known issues

- No in-place upgrade from v0.4: the apply fails on every tenant with an egress, the gateway address staying on the egress router's port (tested on 2026-11-20; the v0.5.0 note above that the apply replaces that port is wrong). Redeploy the tenant stacks: destroy with v0.4, apply with v0.5. The planes stack upgrades in place.

## [0.5.0] - 2026-11-18

### Added

- [ADR-0011](docs/adr/0011-environments.md): environments, two tiers with a landing zone each, the same code with declared differences, promotion by artifact, a deployment repository with one directory per tier; a non-production tier kept off the Internet by its entry point.

- Guide [existing projects](docs/guides/existing-projects.md): why move, three ways chosen per project (connect, take over, rebuild beside), and how to proceed with thousands of objects (one stack per project, an inventory generated from the API, `import` with `for_each`).
- Availability zones ([ADR-0012](docs/adr/0012-resilience-scope.md)): input `zones` (a list, at least one) on the `vm`, `isolated`, `entry-point`, `kubernetes` and shared `kubernetes` stacks. The instances of a role are spread over the zones in order, the single ones (bastion, isolated workload, bootstrap instance) go to the first. Kubernetes: the control plane is spread by Cluster API, the workers get one machine deployment per zone; a warning when the quorum of the control plane does not survive the loss of a zone.
- Input `volume_zones`: the block storage zone of the root volumes for each compute zone; a compute zone missing from the map gets the cloud's default storage zone. The root volumes of the Kubernetes machines take the zone of their machine.
- Tests with a mocked OpenStack provider (`tofu test`), run by CI: placement over zones in each stack, quorum warning of the Kubernetes module.
- [ADR-0012](docs/adr/0012-resilience-scope.md): what the reference places, what the cloud and the workloads provide, what is tested; the documentation says which resilience claims are tested.
- README: the member role up front, the layers in *Scope*, the reference next to a provider's landing zone; audiences: OpenShift in a tenant project, outside the reference.
- Guide [rebuild](docs/guides/rebuild.md): what to keep outside the cloud, the order of the stacks, what to rebuild for each loss.
- `tests/campaign`: a step `volume` on the shared cluster; the credential rotation also provisions a volume and moves an existing one, checked again after the upgrade.
- `tests/campaign`: `NOTIFY_STEPS=1` tells the operator the start and end of each step; a `leftovers` step checks that nothing is left in the projects after the teardown; the sizes the maintainers use, documented.
- Isolation test: a positive control per source, and a row from the shared cluster to the receiver; a source whose closed results come with no reachable target fails the test.
- `tests/campaign`: after a return from direct exposure (`direct`, `direct-k8s`), the domains are probed again through the entry point, once it answers steadily; `direct-k8s` deploys the demo application itself.

### Changed

- **Breaking:** plane routes on a transit router ([ADR-0013](docs/adr/0013-plane-routes-on-a-transit-router.md)). Every tenant subnet gets a transit router with no external gateway, which holds the gateway address and a route to each plane through that plane's router; the subnet pushes no host routes any more. Octavia load balancers copy host routes once, when their VIP is plugged: after an exposure change or a plane joined later, they kept a dead next hop and answered no client of the plane. `plane-attachment`: input `default_gateway` replaced by `default_router` (`isolated`: `"observability"`), new input `routes`; one router more per stack, to plan in the router quotas. Migration of a running tenant: the apply replaces the egress router's port on the subnet (the gateway address moves to the transit router), which stops outbound Internet traffic while it runs; not tested on a running tenant.
- Every stack uses `terraform-openstack-tenant` `v0.1.6` (routes with a next hop named by router).
- Kubernetes: `create-cluster.sh` repairs the duplicate Helm release proxies of CAAPH after the move (kubernetes-sigs/cluster-api-addon-provider-helm#606) instead of ending in error: both proxies of each duplicated chart are deleted and CAAPH installs the chart again. Every cluster creation of the 2026-11-18 campaigns had duplicates.
- Test fixture `internal-service`: `allowed_sources` defaults to empty, the service closed; the campaign and the test procedure create it before its consumers and open it after them, in place.
- Test fixtures take `zones` instead of `az`, as the stacks.
- `tests/campaign`: no load during the first publication of a campaign, nor during the return from direct exposure (the domains were not served); the teardown resets the first-publication marker.
- `tests/campaign`: an instance whose cloud-init ends in error stops the campaign; scenes that change a stack and restore it can be run again after a failure.
- Kubernetes: the default storage class is `csi-cinder`, created by `create-cluster.sh`: a volume is created once its pod is placed (`WaitForFirstConsumer`). With `volume_zones` mapping every zone to one storage zone (shared storage, such as one Ceph behind all zones), volumes are created in that storage zone and may follow their pod to any zone (`ignore-volume-az` for Cinder CSI); otherwise in the zone of their node, which Cinder must have under the same name. Storage zones of other names per zone are not supported (a check warns). The chart's classes stay, no longer default; existing clusters: apply the class from `create-cluster.sh` once, existing claims are not affected.
- **Breaking:** input `az` (a string) replaced by `zones` (a list). Migration: `az = "nova"` becomes `zones = ["nova"]`; with one zone, the VM stacks plan no change. The Kubernetes templates get a new revision: Cluster API replaces the machines once, one by one, at the next apply, as for a template change.

### Fixed

- `delete-cluster.sh`: a cluster whose creation stopped before `clusterctl move` is still managed by the bootstrap instance; it is now deleted from there, instead of failing on the workload API. Without a cluster and without its kubeconfig, the script has nothing to delete and says so.
- `tests/campaign`: the teardown no longer takes a cluster that was never moved for an absent one, which left its servers and load balancers behind the destroyed stack.

## [0.4.0] - 2026-11-12

Summary; the full notes are in the [changelog of v0.4.0](https://github.com/CyprisTech/openstack-landing-zone/blob/v0.4.0/CHANGELOG.md).

- Certificates of the tenants by ACME DNS-01 ([ADR-0008](docs/adr/0008-tenant-certificates.md)), with a test ACME authority.
- A Kubernetes cluster for shared services, `stacks/shared/kubernetes` ([ADR-0010](docs/adr/0010-kubernetes-shared-services.md)); module `kubernetes-cluster` shared by the two Kubernetes stacks.
- Kubernetes lifecycle ([ADR-0009](docs/adr/0009-kubernetes-lifecycle.md)): upgrade, credential rotation; direct exposure (`exposure = "public"`).
- Plane keys named by role (`publication`, `observability`, `internal`); the test campaign as a script, with recordings.
- OpenSSF Best Practices badge, Scorecard and CodeQL workflows, `CODEOWNERS`.

## [0.3.0] - 2026-11-04

Summary; the full notes, with the migration from 0.2.x, are in the [changelog of v0.3.0](https://github.com/CyprisTech/openstack-landing-zone/blob/v0.3.0/CHANGELOG.md).

- The design by area, a landing zone for OpenStack ([ADR-0003](docs/adr/0003-scope-and-boundary.md) to [ADR-0007](docs/adr/0007-monitoring.md)).
- `stacks/shared/planes`, the single description of the planes, adopted from the operator or built in a hub project; local modules `plane-attachment`, `bastion`, `admission`.
- Exposure by service address: one load balancer per tenant, routes of the entry point delivered as instance metadata, no instance replaced to publish a domain.
- Monitoring by push to a receiver ([ADR-0007](docs/adr/0007-monitoring.md)).
- Inputs and outputs tables generated by terraform-docs and checked by the CI.

## [0.2.1] - 2026-10-29

Fixes of the first apply on empty projects and of the documentation; the [changelog of v0.2.1](https://github.com/CyprisTech/openstack-landing-zone/blob/v0.2.1/CHANGELOG.md) lists them.

## [0.2.0] - 2026-10-28

Summary; the [changelog of v0.2.0](https://github.com/CyprisTech/openstack-landing-zone/blob/v0.2.0/CHANGELOG.md) has the full notes.

- A Kubernetes tenant with Cluster API, self-managed after `clusterctl move` ([ADR-0002](docs/adr/0002-platform-kubernetes.md)), and its node image built with image-builder.
- Its rows in the reachability matrix; a tour of the cluster regenerated from a test.

## [0.1.0] - 2026-10-27

First release ([ADR-0001](docs/adr/0001-reference-architecture.md)): the shared planes, the public entry point (SNI passthrough, PROXY protocol), the `web` and `isolated` tenants of virtual machines, and the reachability matrix as an executable test. Full notes: [changelog of v0.1.0](https://github.com/CyprisTech/openstack-landing-zone/blob/v0.1.0/CHANGELOG.md).

[Unreleased]: https://github.com/CyprisTech/openstack-landing-zone/compare/v0.6.0...HEAD
[0.6.0]: https://github.com/CyprisTech/openstack-landing-zone/compare/v0.5.1...v0.6.0
[0.5.1]: https://github.com/CyprisTech/openstack-landing-zone/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/CyprisTech/openstack-landing-zone/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/CyprisTech/openstack-landing-zone/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/CyprisTech/openstack-landing-zone/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/CyprisTech/openstack-landing-zone/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/CyprisTech/openstack-landing-zone/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/CyprisTech/openstack-landing-zone/releases/tag/v0.1.0
