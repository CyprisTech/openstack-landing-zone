# Isolation test

`check.py` turns the [isolation matrix](../../docs/reference/isolation-matrix.md) into a test, to run after every change ([ADR-0003](../../docs/adr/0003-scope-and-boundary.md), D5). It reads the outputs of the deployed stacks, opens TCP connections from inside the tenants and the receiver (through their bastions) and from the machine running the test, asks the receiver which tenants pushed metrics, and compares each result with the expected one. It exits with status 1 if any row differs. It only opens connections and reads the receiver; nothing is changed.

The prerequisites, how to read a failure and an example output are in the guide [Check the isolation](../../docs/guides/check-isolation.md); `lz check` runs this script with the right options. This page lists the options.

## Usage

```bash
python3 tests/isolation/check.py --stacks stacks --receiver tests/fixtures/receiver \
  --user ops --key ~/.ssh/id_ed25519 --web web.json --private private.json \
  [--published-kubeconfig published.kubeconfig --internal-service internal-service.json] \
  [--acme tests/fixtures/acme] [--shared-kubeconfig shared.kubeconfig] \
  [--zone example.org [--public-name openstack.org]] [--resolver tests/fixtures/resolver] \
  [--egress stacks/shared/egress --egress-tenant egress-shared.json]
```

With `--zone`, every instance must resolve a public name through the resolvers of its subnet, and the tenants also the zone of the landing zone (its SOA), whose names they use ([ADR-0016](../../docs/adr/0016-network-services-and-edge-by-level.md), D3). With `--resolver`, the private tenant must use the [test resolver](../fixtures/resolver/README.md), behind the internal services plane. With `--egress`, the rows of the [shared egress](../../stacks/shared/egress/README.md): through the proxy, the tenant with `egress = "shared"` reaches a declared name (`--egress-allowed`) and is refused another (`--egress-refused`); it has no direct way out; the tenants not declared do not reach the proxy. There is no row for time: it is a requirement on the cloud, and a wrong clock fails the HTTPS checks, which verify certificates.

Each row prints the source, the destination, the port, the expected and the actual result. A probe that cannot run (SSH failure) is reported as an error, never as `closed`.
