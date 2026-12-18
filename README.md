# openstack-landing-zone

[![CI](https://github.com/CyprisTech/openstack-landing-zone/actions/workflows/ci.yml/badge.svg)](https://github.com/CyprisTech/openstack-landing-zone/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/CyprisTech/openstack-landing-zone?sort=semver&label=Release)](https://github.com/CyprisTech/openstack-landing-zone/releases)
[![OpenTofu >= 1.9](https://img.shields.io/badge/OpenTofu-%3E%3D1.9-ffda18?logo=opentofu)](https://opentofu.org)
[![Terraform >= 1.9](https://img.shields.io/badge/Terraform-%3E%3D1.9-844fba?logo=terraform)](https://www.terraform.io)
[![Tested on OpenStack 2025.1](https://img.shields.io/badge/Tested%20on-OpenStack%202025.1%20%28Epoxy%29-red)](docs/concepts/test-results.md)
[![OpenSSF Scorecard](https://img.shields.io/ossf-scorecard/github.com/CyprisTech/openstack-landing-zone?label=OpenSSF%20Scorecard)](https://scorecard.dev/viewer/?uri=github.com/CyprisTech/openstack-landing-zone)
[![OpenSSF Best Practices](https://img.shields.io/cii/level/16343?label=OpenSSF%20Best%20Practices)](https://www.bestpractices.dev/projects/16343)

A landing zone for OpenStack: the structure that organises an organisation's projects on an OpenStack cloud before workloads run, deployed with OpenTofu or Terraform and its tool, `lz`. Each tenant and each shared service has its own project; they meet on shared networks by role (*planes*), and isolation is stated as a matrix and checked by a test you run on your own deployment. It works with the `member` and `load-balancer_member` roles only, so no pipeline holds administrator rights on the cloud.

- **Virtual machines** behind their own load balancer, published through a shared HTTPS entry point or on their own address, or private.
- **Kubernetes clusters** created with Cluster API, published the same way; their control plane can also run in the shared cluster (Kamaji, experimental).

![Architecture overview: shared services and tenants, each in its own project, meet on shared networks (planes); arrows show who opens each connection](docs/images/architecture-overview.png)

**Watch:** [the landing zone in three videos](https://www.youtube.com/playlist?list=PLTLXwh5C1khU), then [one video per design area](https://www.youtube.com/playlist?list=PLP2a3s87fP-k) and [a full test run](https://www.youtube.com/playlist?list=PLZKbR9zun7fM). **Read:** the [architecture](docs/concepts/architecture.md) and the [decisions](docs/adr/README.md).

## Why

Public clouds call it a *landing zone*: how resources are divided, how networks connect, how services are exposed, observed and administered, and how isolation is enforced. AWS, Azure and Google Cloud provide one. OpenStack provides the building blocks (projects, Neutron, Octavia, Designate, Keystone) and leaves their assembly to each organisation, usually as a few shared networks and hand-written rules whose isolation is rarely tested. Some providers publish a landing zone for their own cloud; for the other OpenStack clouds, first the private ones, this repository provides that layer: argued decisions, stacks with explicit contracts, a deployment tool and a tested scenario.

## Terms

| Term | Meaning |
|---|---|
| Tenant | A project running workloads, isolated from the other tenants |
| Shared service | A service run once for several tenants, in its own project; the entry point that publishes the tenants' domains is one |
| Plane | A shared network that connects tenants and shared services, each with its own purpose; on each plane a project provides (role `shared`) or consumes (role `tenant`) |
| Operator plane | A plane provided by the cloud operator as an external network |
| Hub plane, hub project | A plane you build yourself with a member role, in a hub project that holds the planes and a transit router and runs nothing |

The other terms: [glossary](docs/concepts/glossary.md).

## Design areas

| Design area | Answer of this landing zone |
|---|---|
| Resource organisation | One project per tenant and per shared service, a hub project for the planes ([ADR-0003](docs/adr/0003-scope-and-boundary.md)) |
| Network topology | Planes provided by the operator or built with a member role; a landing zone per site ([ADR-0004](docs/adr/0004-planes-and-isolation.md), [ADR-0021](docs/adr/0021-several-landing-zones-and-sites.md)) |
| Network services | Resolvers and time from the cloud, internal names, egress only through a declared path ([ADR-0016](docs/adr/0016-network-services-and-edge-by-level.md)) |
| Security and isolation | Security groups at every target, an executable test of every flow ([isolation matrix](docs/reference/isolation-matrix.md)) |
| Exposure | One address per service, a shared entry point or an address per tenant, TLS kept by the tenant ([ADR-0006](docs/adr/0006-exposure.md)) |
| Observability | Everything pushed by each project to your receivers; nothing connects in ([ADR-0007](docs/adr/0007-monitoring.md)) |
| Identity and access | One least-privilege credential per stack; administrators from named addresses ([ADR-0005](docs/adr/0005-stacks-contracts-and-access.md)) |
| Resilience and continuity | Spread over hosts and zones, rebuilt from code; failover by DNS is yours ([resilience](docs/concepts/architecture.md#resilience-and-continuity)) |
| Automation | Independent stacks, one state each, contracts as outputs, the `lz` tool ([ADR-0018](docs/adr/0018-deployment-tool.md)) |
| Workload platforms | Virtual machines, or Kubernetes with Cluster API, in the same isolation model ([ADR-0009](docs/adr/0009-kubernetes-lifecycle.md), [ADR-0022](docs/adr/0022-hosted-control-planes.md)) |
| Governance, federation, cost | Level 1, outside: [`cloud-baseline`](https://github.com/CyprisTech/terraform-openstack-cloud-baseline) or the provider's IAM ([scope](#scope)) |

What the repository contains and how the stacks fit: [repository](docs/reference/repository.md). The principles: [architecture](docs/concepts/architecture.md#principles).

## Scope

The landing zone (level 2) owns how the projects are organised, connected, exposed and kept available. The cloud foundation below, the platform services and workloads above, and what joins from outside connect to it at a stated place ([ADR-0003](docs/adr/0003-scope-and-boundary.md), [the layers](docs/concepts/audiences.md#the-layers)).

![What the landing zone owns (level 2) and what connects to it: the cloud foundation below, platform services and workloads above through integration points, on-premises networks, an inspection firewall, a WAF and other clouds or regions on the sides](docs/images/scope.png)

## Getting started

For the platform team of a private OpenStack cloud that hosts several teams ([who it is for](docs/concepts/audiences.md)):

- **See it first:** [`lz try`](tools/landing-zone/README.md#try-the-landing-zone) deploys the landing zone's own scenario on test projects.
- **Deploy it:** the [getting started guide](docs/getting-started/README.md), one path for every cloud (about 20 minutes with the entry point and a `vm` tenant), applied by [`lz deploy`](tools/landing-zone/README.md) from one configuration file ([example](examples/deployment/landing-zone.toml)); the private and public cloud [profiles](docs/getting-started/README.md#profiles); what stays yours [before production](docs/getting-started/README.md#before-production).
- **Projects already running?** [Existing projects](docs/guides/existing-projects.md) join one at a time. **Coming from VMware?** [What maps to what](docs/concepts/coming-from-vmware.md).

Day to day, most tasks are a change of `landing-zone.toml` followed by `lz deploy`; each [guide](#documentation) starts with the `lz` way.

## Documentation

| | |
|---|---|
| **Guides** | [Existing projects](docs/guides/existing-projects.md) · [Migrate a project](docs/guides/migrate-a-vm-project.md) · [Add a tenant](docs/guides/add-a-tenant.md) · [Publish a domain](docs/guides/publish-a-domain.md) · [Open a service](docs/guides/open-a-service.md) · [Certificates](docs/guides/certificates.md) · [Check the isolation](docs/guides/check-isolation.md) · [Kubernetes tour](docs/guides/kubernetes-tour.md) · [Kubernetes lifecycle](docs/guides/kubernetes-lifecycle.md) · [Upgrade](docs/guides/upgrade.md) · [Rebuild](docs/guides/rebuild.md) · [Tear down](docs/guides/teardown.md) |
| **Reference** | [Repository](docs/reference/repository.md) · [Integration points](docs/reference/integration-points.md) · [Planes contract](docs/reference/planes-contract.md) · [Isolation matrix](docs/reference/isolation-matrix.md) · [Pitfalls](docs/reference/pitfalls.md) · [Sizing and limits](docs/reference/sizing-and-limits.md) · [`lz`](tools/landing-zone/README.md) · [Where the planes come from](examples/planes/README.md) |
| **Concepts** | [Who it is for](docs/concepts/audiences.md) · [Coming from VMware](docs/concepts/coming-from-vmware.md) · [Architecture](docs/concepts/architecture.md) · [Security model](docs/concepts/security.md) · [How a tenant joins a plane](docs/concepts/plane-attachment.md) · [Connecting two tenants](docs/concepts/connecting-tenants.md) · [Trade-offs](docs/concepts/trade-offs.md) · [Landscape](docs/concepts/landscape.md) · [Test results](docs/concepts/test-results.md) · [ADRs](docs/adr/README.md) |
| **For maintainers** | [Test procedure](docs/maintainers/test-procedure.md) · [Specs](docs/specs/README.md) · [Isolation test](tests/isolation/README.md) · fixtures: [metrics receiver](tests/fixtures/receiver/README.md), [ACME authority](tests/fixtures/acme/README.md) · [node image boot check](tests/integration/node-image/README.md) |
| **Project** | [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Support](SUPPORT.md) · [Security](SECURITY.md) |

## Status

The design above is the target of `v1.0`; each release delivers part of it, tested end to end on a real cloud ([test results](docs/concepts/test-results.md)).

| Release | Delivers | |
|---|---|---|
| `v0.1` – `v0.3` | Entry point, VM and Kubernetes tenants, planes provided or built, isolation and its test, publication without interruption, metrics by push | released |
| `v0.4` | Tenant certificates, a Kubernetes cluster for shared services, direct exposure | released |
| `v0.5` | Availability zones, recovery of the architecture, environments, plane routes on a transit router | released |
| **`v0.6`** | The deployment tool `lz`, network services and egress by level, upgrades between releases, shared services on virtual machines | released |
| `v0.7` | Declared paths into tenants and out; networks of the operator; hosted control planes (experimental) | |
| `v0.8` | Operation with the teams; integration points (logs, backups, secrets, mirrors, GitOps) with tested paths | |
| `v0.9` | Several sites, active/passive | |
| `v1.0` | The whole design, tested on a private and a public OpenStack cloud and a second provider; interfaces frozen | |

Tested on a private OpenStack 2025.1 cloud (OpenStack-Ansible, OVN, Octavia amphora, Designate), from empty projects, on both kinds of planes; not yet on a public cloud.

## Requirements

| Component | Requirement |
|---|---|
| OpenTofu or Terraform | >= 1.9 |
| Provider `terraform-provider-openstack/openstack` | `~> 3.2` |
| Module | [terraform-openstack-tenant](https://github.com/CyprisTech/terraform-openstack-tenant) `v0.1.9`, pinned in every stack |
| OpenStack | Keystone v3, Nova, Glance, Octavia (amphora), Neutron with routers (and RBAC sharing for hub planes); Cinder and Designate optional |
| Credentials | One project and one `clouds.yaml` entry per stack, roles `member` (and `load-balancer_member` if your Octavia policy requires it) |

Planes: the [planes contract](docs/reference/planes-contract.md). Quotas: [sizing](docs/reference/sizing-and-limits.md).

## Contributing

Contributions and test reports from other clouds are welcome: [CONTRIBUTING.md](CONTRIBUTING.md), the [Code of Conduct](CODE_OF_CONDUCT.md), and [SUPPORT.md](SUPPORT.md) for questions.

## Security

Report vulnerabilities privately, as described in [SECURITY.md](SECURITY.md). Never attach state files, credentials or infrastructure details to issues or pull requests.

## License

Copyright © 2025-2026 Cypris Tech and contributors. Licensed under the [Apache License 2.0](LICENSE).

Maintained by [Gregory Gabrielian](https://github.com/CyprisTech) at [Cypris Tech](https://github.com/CyprisTech).
