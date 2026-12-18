# Architecture decision records

An architecture decision record (ADR) captures one significant design decision: its context, the decision itself and its consequences. A Proposed ADR is revised in place. Until `v1.0`, an Accepted ADR is kept current, so that it never contradicts what is delivered: names, terms and links are corrected in place, and a decision that changed is amended in place, with a dated line *Amended* in its status saying what changed and why; a decision replaced as a whole is superseded by a new ADR. From `v1.0`, an Accepted ADR is no longer edited, except its links: a later decision supersedes it.

ADRs record decisions. The living specification (topology, flows, contracts, sizing) is [docs/concepts/architecture.md](../concepts/architecture.md).

| ADR | Title | Status |
|---|---|---|
| [0001](0001-reference-architecture.md) | Scope and structure of the landing zone | Accepted; amended 2026-12-18 |
| [0002](0002-platform-kubernetes.md) | Kubernetes tenants with Cluster API | Accepted; amended 2026-12-18 |
| [0003](0003-scope-and-boundary.md) | Scope, audience and boundary of the landing zone | Accepted; amended 2026-12-18 |
| [0004](0004-planes-and-isolation.md) | Shared planes and isolation between tenants | Accepted |
| [0005](0005-stacks-contracts-and-access.md) | Stacks, contracts between them, and access | Accepted; amended 2026-12-18 |
| [0006](0006-exposure.md) | Exposure of the tenants | Accepted; amended 2026-12-18 |
| [0007](0007-monitoring.md) | Observability as a push integration point | Accepted; amended 2026-12-18 |
| [0008](0008-tenant-certificates.md) | Certificates of the tenants | Accepted |
| [0009](0009-kubernetes-lifecycle.md) | Kubernetes lifecycle, what the landing zone owns | Accepted; amended 2026-12-18 |
| [0010](0010-kubernetes-shared-services.md) | A Kubernetes cluster for shared services | Accepted |
| [0011](0011-environments.md) | Environments: development, qualification, production | Accepted |
| [0012](0012-resilience-scope.md) | Resilience, what the landing zone places and what it tests | Accepted |
| [0013](0013-plane-routes-on-a-transit-router.md) | Plane routes on a transit router | Accepted |
| [0014](0014-profiles.md) | Two profiles, private cloud and public cloud | Accepted |
| [0015](0015-ipv6.md) | IPv4 until v1.0, IPv6 as one family per deployment afterwards | Accepted |
| [0016](0016-network-services-and-edge-by-level.md) | Network services and the edge, by level | Accepted |
| [0017](0017-upgrades-between-releases.md) | Upgrades between releases | Accepted |
| [0018](0018-deployment-tool.md) | The campaign becomes the deployment tool | Accepted |
| [0020](0020-paths-into-tenants-and-published-shared-services.md) | Paths into tenants and published shared services | Accepted |
| [0021](0021-several-landing-zones-and-sites.md) | Several landing zones in a cloud, and landing zones per site | Proposed |
| [0022](0022-hosted-control-planes.md) | Hosted control planes in the shared cluster | Proposed |

## Writing an ADR

1. Copy [template.md](template.md) to `NNNN-short-title.md` with the next number.
2. Open a pull request with status *Proposed*.
3. Once merged, the status becomes *Accepted*. Add it to the table above.
