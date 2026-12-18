# Check the isolation

The isolation test opens a TCP connection for every row of the [isolation matrix](../reference/isolation-matrix.md) — from the Internet, from inside each tenant, from the receiver and from the Kubernetes cluster — asks the receiver which tenants pushed metrics, and compares each result with the expected one. It changes nothing.

## With `lz`

```bash
lz check landing-zone.toml --dry-run   # the rows, without probing
lz check landing-zone.toml
```

`lz` produces the rows from the members of your configuration and the outputs of their stacks ([the rules](../reference/isolation-matrix.md#the-rules-of-every-deployment)), then probes each one from the machine running it and from an instance of each member, through its bastion. A member of type `existing` is a target at the addresses it declares (`probe_addresses`), and a source if it says how to reach it (`probe = { jump, host }`). Rows of your own, such as a database port that only one tenant may reach, go in a file named by `[check] rows`. The rows and their result are kept in `isolation-rows.json` of the work directory.

By hand, with the stacks of the test scenario: the sections below.

## When to run it

- After the first deployment.
- After every change that can open or close a flow: a new tenant, a new domain, a security group, a plane, a Kubernetes upgrade.
- Before an audit or a review of the isolation: the output lists every flow and its result.

## As audit evidence

An auditor asks to see that the teams are kept apart and that it stays true. The test gives that evidence for the flows of the matrix:

- **What to keep**, for each run: `isolation-rows.json` of the work directory (every row, expected and actual), the output, the date, and the commit of the deployment repository and the release of the landing zone that were deployed.
- **When**: after the first deployment, after each change that can open or close a flow, and on a schedule (continuous verification, `v0.8`), so that a gap between two changes shows.
- **What it proves**: at that date, from each member, the flows of the matrix are open or refused as declared. The hostile route is a step of the release campaign, not a row of this test. It does not prove the configuration of the cloud itself, the applications, or flows the matrix does not list: add rows of your own (`[check] rows`) for those that matter to you.
- **Where it fits**: the network segregation controls of a framework (ISO/IEC 27001:2022 control 8.22, segregation of networks; guardrail 8 of the Government of Canada cloud guardrails, segment and separate), next to the evidence that comes from the provider and your organisation.

## Prerequisites

- The entry point, the web tenant and the private tenant (two tenants of the `vm` stack, a state each: give the test a file of each one's outputs, `tofu output -json > web.json`) applied **with bastions**, the domains published.
- The test receiver [`tests/fixtures/receiver`](../../tests/fixtures/receiver/README.md), given to the stacks as `monitoring.receiver`: the test reads it to check that every tenant pushed.
- With the published cluster: its kubeconfig, and the internal service it consumes, a [`shared/vm`](../../stacks/shared/vm/README.md) service on port 8080 (`--internal-service`: its directory, or a file of its outputs when it has its own state).
- For the optional rows: the test ACME authority (`--acme tests/fixtures/acme`) and, with the shared cluster (a Kubernetes cluster for shared services) and its demonstrated services applied, its kubeconfig (`--shared-kubeconfig`).
- The same SSH user and key on the bastions, the instances and the receiver (`admin.users` of the stacks, `users` of the receiver).

## Run

```bash
python3 tests/isolation/check.py --stacks stacks --receiver tests/fixtures/receiver \
  --user ops --key ~/.ssh/id_ed25519 --web web.json --private private.json \
  --published-kubeconfig published.kubeconfig # with the published cluster
```

Each row prints the source, the destination, the port, the expected and the actual result; the script exits with status 1 if any row differs. A probe that cannot run (SSH failure) is reported as an error, never as `closed`.

## Example output

<details>
<summary>Output of a real run: HTTPS through the entry point, then the isolation test (interface mode, one project per stack, 2026-11-23)</summary>

```console
$ for d in site-a.example.org site-b.example.org apps.published.example.org; do
    for i in $(seq 12); do curl -s --cacert root.pem --resolve $d:443:$LB https://$d/ | grep -E "client=|X-Real-Ip"; done | sort | uniq -c; done
     12 host=site-a.example.org  client=198.51.100.100
     12 host=site-b.example.org  client=198.51.100.100
     12 X-Real-Ip: 198.51.100.100
$ python3 tests/isolation/check.py --receiver tests/fixtures/receiver --key ~/.ssh/id_ed25519 --acme tests/fixtures/acme \
    --web web.json --private private.json --published-kubeconfig published.kubeconfig
from                   to                                                    port  expected actual  
test runner            entry point (public IP)                                443  open     open     ✅
test runner            entry point (public IP)                                 80  open     open     ✅
test runner            web service address 10.21.0.6                          443  closed   closed   ✅
edge t1-edge-1         web service address 10.21.0.6                          443  open     open     ✅
edge t1-edge-1         web t1-web-1 (private 10.21.0.16)                      443  closed   closed   ✅
private t1-private-1   web service address 10.21.0.6                          443  closed   closed   ✅
web t1-web-1           edge t1-edge-1 (private 10.20.0.194)                   443  closed   closed   ✅
edge t1-edge-1         receiver 10.34.0.4                                    9090  open     open     ✅
web t1-web-1           receiver 10.34.0.4                                    9090  open     open     ✅
private t1-private-1   receiver 10.34.0.4                                    9090  open     open     ✅
receiver               t1-edge-1 metrics (private 10.20.0.194)               9100  closed   closed   ✅
receiver               t1-web-1 metrics (private 10.21.0.16)                 9100  closed   closed   ✅
receiver               t1-private-1 metrics (private 10.22.0.245)            9100  closed   closed   ✅
edge t1-edge-1         receiver 10.34.0.4 (SSH)                                22  closed   closed   ✅
web t1-web-1           receiver 10.34.0.4 (SSH)                                22  closed   closed   ✅
private t1-private-1   receiver 10.34.0.4 (SSH)                                22  closed   closed   ✅
receiver               web service address 10.21.0.6                          443  closed   closed   ✅
receiver               edge t1-edge-1 (private 10.20.0.194)                   443  closed   closed   ✅
receiver               series pushed by edge                                    -  yes      yes      ✅
receiver               series pushed by web                                     -  yes      yes      ✅
receiver               series pushed by private                                 -  yes      yes      ✅
web t1-web-1           private t1-private-1 (private 10.22.0.245)              22  closed   closed   ✅
private t1-private-1   web t1-web-1 (private 10.21.0.16)                      443  closed   closed   ✅
private t1-private-1   Internet (192.0.2.101)                                     443  closed   closed   ✅
edge t1-edge-1         routed IPv6 (global address, default route)              -  none     none     ✅
web t1-web-1           routed IPv6 (global address, default route)              -  none     none     ✅
private t1-private-1   routed IPv6 (global address, default route)              -  none     none     ✅
receiver               routed IPv6 (global address, default route)              -  none     none     ✅
published Service      ingress on the stack address                             -  yes      yes      ✅
edge t1-edge-1         published ingress 10.24.0.10                           443  open     open     ✅
test runner            published ingress 10.24.0.10                           443  closed   closed   ✅
web t1-web-1           published ingress 10.24.0.10                           443  closed   closed   ✅
private t1-private-1   published ingress 10.24.0.10                           443  closed   closed   ✅
published pod          receiver 10.34.0.4                                    9090  open     open     ✅
receiver               series pushed by published                               -  yes      yes      ✅
test runner (administrator) published Kubernetes API 192.0.2.102                  6443  open     open     ✅
published pod          edge bastion 192.0.2.103 (SSH)                          22  closed   closed   ✅
published pod          web bastion 192.0.2.104 (SSH)                           22  closed   closed   ✅
published pod          private bastion 192.0.2.105 (SSH)                       22  closed   closed   ✅
published pod          internal service 192.0.2.106                         8080  open     open     ✅
web t1-web-1           internal service 192.0.2.106                         8080  closed   closed   ✅
private t1-private-1   internal service 192.0.2.106                         8080  closed   closed   ✅
edge t1-edge-1         internal service 192.0.2.106                         8080  closed   closed   ✅
receiver               internal service 192.0.2.106                         8080  closed   closed   ✅
receiver               published ingress 10.24.0.10                           443  closed   closed   ✅
test runner            published certificate of apps.published.example.org   443  valid    valid    ✅
test runner            web certificate of site-a.example.org   443  valid    valid    ✅
test runner            web certificate of site-b.example.org   443  valid    valid    ✅
web t1-web-1           TSIG update _acme-challenge.site-a.example.org    53  accepted accepted ✅
web t1-web-1           TSIG update _acme-challenge.apps.published.example.org    53  refused  refused  ✅
web t1-web-1           TSIG update _acme-challenge.services.example.org    53  refused  refused  ✅

51/51 rows as expected
```

</details>

## Reading a failure

| Symptom | Likely cause |
|---|---|
| Every "series pushed" row is `no` | The stacks push to another address: check `monitoring.receiver` against the receiver's `receiver_url`, and on hub planes that `shared/planes` was applied again after the tenants |
| One instance's rows fail, its neighbours pass | The instance did not finish its first boot (`cloud-init status`) |
| A row expected `closed` is `open` | A security group or a route is broader than intended: this is the case the test exists for |

Results of the test campaigns: [test results](../concepts/test-results.md).
