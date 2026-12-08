# Pitfalls on a real cloud

What the test campaigns met on a real OpenStack cloud, and the mocked tests could not show: for each, the cause, and what the landing zone does or what to check on yours. The current results are in [test results](../concepts/test-results.md).

## Networks

| Seen | Cause | What to do |
|---|---|---|
| Small packets cross a plane, large ones are dropped | A path MTU black hole: the tenant networks use a larger MTU than the planes (the tenant overlay may itself run over a tunnel), and OVN sends no "fragmentation needed" | Set `network_mtu` to the smallest MTU of the planes and of the cloud's tenant networks ([planes contract](planes-contract.md)) |
| A tenant network routes nothing (ARP answers, no packet crosses a router) | Its range is used elsewhere by the cloud | Ask the operator for the ranges tenants must not use; the planes contract lists them |
| Neutron refuses to remove a router interface (`RouterInterfaceInUseByFloatingIP`) | A floating IP of the subnet routes through it | Remove the floating IP first; the stacks order it so |
| After an exposure change, the load balancers stop answering | The router of the plane came back with a new address, the load balancers kept the old route | The transit router holds the gateway and the plane routes ([ADR-0013](../adr/0013-plane-routes-on-a-transit-router.md)) |
| A floating IP or a router gateway answers for another device | The external network's allocation pool overlaps addresses given out elsewhere on the same segment (a DHCP server, a box) | Keep the allocation pools of external networks out of any other range on the segment |
| A project reaches its router quota | Each stack has a router per plane, a transit router and an egress router | Raise the router quota (10 by default), or place the bastion on the stack's network ([sizing](sizing-and-limits.md)) |

## Compute and load balancers

| Seen | Cause | What to do |
|---|---|---|
| Two instances in hard anti-affinity both fail with "no valid host" | Created at the same time, the scheduler's attempts (`max_attempts`, 3 by default) run out | Raise `max_attempts`, or apply again |
| "No valid host" on a small cloud | The amphorae of the load balancers (two each in active/standby) take capacity in the operator's project | Count them in the cloud's capacity ([sizing](sizing-and-limits.md)) |
| A load balancer goes to `ERROR` at creation | An Octavia failure on the cloud (amphora, network) | Delete it, remove it from the state, apply again |
| Nova refuses an instance | Its user data exceeds 65535 bytes once encoded | The cluster stacks write their files compressed, and a precondition says so at plan |
| An instance misses its packages, cloud-init reports `error` | It booted before its egress or its resolvers worked | Replace it once its egress works; on hub planes, apply the planes again after the tenants |

## Metrics and certificates

| Seen | Cause | What to do |
|---|---|---|
| The metrics agent fails its restart at first boot | On hub planes, the receiver is not reachable before the transit routes | The agent stops after 5 seconds and keeps its samples; the pushes resume once the planes are applied again |
| A certificate never becomes ready | The DNS server lost the challenge record: it kept dynamic updates only in a journal, and restarted | Use a DNS server that writes its updates to the zone, or check it survives a restart |
| Instances cannot install packages at first boot | Their resolvers are only reachable through a plane they do not join | Give each network resolvers it can reach (`dns_nameservers`, or Neutron's) |

## Kubernetes with Cluster API

| Seen | Cause | What to do |
|---|---|---|
| The ClusterClass is rejected after `clusterctl init` | `--wait-providers` returns before the webhooks accept connections | `create-cluster.sh` waits for the webhooks |
| An add-on is installed twice after `clusterctl move` | CAAPH before v0.6.6 duplicated the Helm release proxies | CAAPH v0.6.6; `create-cluster.sh` stops if a duplicate appears |
| Load balancers of the cluster get the wrong VIP | The cloud controller with `internal-lb = true` ignores the `openstack-internal-load-balancer: "false"` annotation | Leave `internal-lb` unset |
| A cluster deletion waits forever | A machine never joined the cluster (no node), and blocks its deletion | See [Kubernetes lifecycle](../guides/kubernetes-lifecycle.md) |
| Cinder volumes stay in the project after a cluster is deleted | The persistent volume claims outlive the cluster | `delete-cluster.sh` deletes the claims and waits for their volumes |
| A bootstrap instance kept from an earlier release runs old scripts | Its scripts are written at its creation | Copy the current scripts to it before deleting a cluster from it ([teardown](../guides/teardown.md)) |
