"""The scene of the hosted control planes (ADR-0022): Kubernetes tenants whose control plane runs in
the shared cluster, created, checked, upgraded and deleted.

Optional: the steps do nothing unless the campaign configuration has a clouds entry for at least one
tenant of the scenario with control_plane = "hosted" (hosted-a, hosted-b). The shared cluster must
exist (step cluster-shared). The campaign host reaches a hosted API through a port-forward of its
Service in the shared cluster: its entry admits its tenant alone."""

import base64
import os
import subprocess
import time
from urllib.parse import urlparse

from ..checks import kubeconfig, record
from ..context import StepFailed
from ..kube import Kubectl
from ..load import Requests
from . import STEPS, step

SHARED = "shared"
GUIDES = [
    "docs/guides/kubernetes-lifecycle.md#hosted-clusters",
    "docs/maintainers/test-procedure.md#hosted-control-planes-optional-scene",
]

VOLUME = """\
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: hosted-check
  namespace: default
spec:
  accessModes: [ReadWriteOnce]
  resources:
    requests: {storage: 1Gi}
---
apiVersion: v1
kind: Pod
metadata:
  name: hosted-check
  namespace: default
spec:
  containers:
  - name: check
    image: busybox:1.37
    command: [sh, -c, "date > /data/written; sleep infinity"]
    volumeMounts:
    - {name: data, mountPath: /data}
  volumes:
  - name: data
    persistentVolumeClaim: {claimName: hosted-check}
"""

LOAD_BALANCER = """\
apiVersion: v1
kind: Service
metadata:
  name: hosted-check-{kind}
  namespace: default
{annotations}spec:
  type: LoadBalancer
  selector: {{app: none}}
  ports:
  - port: 80
{ranges}"""

# Requests to the API from inside the hosted cluster, through its entry (the path of its workers):
# one line per request, its time and HTTP code.
POLLER = """\
apiVersion: v1
kind: Pod
metadata:
  name: api-poller
  namespace: default
spec:
  containers:
  - name: poll
    image: curlimages/curl:8.11.1
    command:
    - sh
    - -c
    - >-
      while true; do echo $(date +%s) $(curl -sk -o /dev/null -w '%{{http_code}}' --max-time 5
      https://kubernetes.default.svc/readyz); sleep {interval}; done
"""


def hosted_members(ctx):
    """The tenants of the scenario whose control plane is hosted, with a project in the configuration."""
    clouds = ctx.config.get("clouds", {})
    return [m for m in ctx.scenario.members.get("tenants", []) if m.get("control_plane") == "hosted" and clouds.get(m["name"])]


def settle(ctx):
    """The campaign's settings [hosted] (version, image, flavor of the test cloud) on the hosted
    members of the scenario, as a deployment's configuration declares them (hosted): lz deploys
    them with the same code. Done once; step hosted-upgrade changes the version there."""
    settings = ctx.config.get("hosted", {})
    for member in hosted_members(ctx):
        if member.get("_settled"):
            continue
        cluster = dict(member.get("hosted", {}))
        cluster.update({k: settings[k] for k in ("kubernetes_version", "node_image") if k in settings})
        if "flavor" in settings:
            cluster["workers"] = dict(cluster.get("workers", {}), flavor=settings["flavor"])
        member["hosted"], member["_settled"] = cluster, True


def skipped(ctx, report):
    settle(ctx)
    if hosted_members(ctx):
        return False
    ctx.runner.echo("no clouds entry for the hosted tenants: the scene of the hosted control planes is not run")
    report.measures["hosted"] = "not configured"
    return True


def shared(ctx):
    return Kubectl(ctx, kubeconfig(ctx, SHARED))


def deployed(ctx):
    return [m for m in hosted_members(ctx) if ctx.runner.dry_run or ctx.tofu.deployed(ctx.stack(m["name"]))]


class HostedAPI:
    """The API of a hosted cluster from the campaign host, for the time of a block: a port-forward of
    its Service in the shared cluster, and the kubeconfig Kamaji writes for the shared cluster
    (admin.svc) pointed at it, the name of the Service kept for TLS."""

    def __init__(self, ctx, name, port):
        self.ctx, self.name, self.port = ctx, name, port
        self.path = ctx.work / f"{name}.kubeconfig"
        self.proc = None

    def __enter__(self):
        ctx, name = self.ctx, self.name
        if ctx.runner.dry_run:
            return Kubectl(ctx, self.path)
        import yaml  # noqa: PLC0415 (installed with the openstack client)

        encoded = shared(ctx).out("-n", f"hosted-{name}", "get", "secret", f"{name}-admin-kubeconfig",
                                  "-o", "jsonpath={.data.admin\\.svc}")  # fmt: skip
        config = yaml.safe_load(base64.b64decode(encoded))
        cluster = config["clusters"][0]["cluster"]
        cluster["tls-server-name"] = urlparse(cluster["server"]).hostname
        cluster["server"] = f"https://127.0.0.1:{self.port}"
        ctx.write_private(self.path, yaml.safe_dump(config))
        self.proc = subprocess.Popen(
            ["kubectl", "--kubeconfig", str(kubeconfig(ctx, SHARED)), "-n", f"hosted-{name}", "port-forward", f"svc/{name}",
             f"{self.port}:6443"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
        k = Kubectl(ctx, self.path)
        for _ in range(30):
            if k("get", "--raw", "/readyz", "--request-timeout=5s", check=False, quiet=True).returncode == 0:
                return k
            time.sleep(2)
        self.__exit__(None, None, None)
        raise StepFailed(f"the API of hosted cluster {name} does not answer through the shared cluster")

    def __exit__(self, *exc):
        if self.proc:
            self.proc.terminate()
            self.proc.wait()
            self.proc = None


def api(ctx, index, member):
    return HostedAPI(ctx, member["name"], 16443 + index)


def workers(ctx, member):
    """The workers expected of a hosted cluster: those its stack's input declares."""
    return int(dict(member.get("hosted", {})).get("workers", {}).get("count", 1))


def wait_nodes(ctx, index, member, version=None, minutes=40):
    """Until the cluster has its workers Ready (at version, when given)."""
    expected = workers(ctx, member)
    for _ in range(minutes * 3 if not ctx.runner.dry_run else 1):
        try:
            with api(ctx, index, member) as k:
                listing = k("get", "nodes", "--no-headers", "--request-timeout=15s", check=False, quiet=True)
        except StepFailed:
            listing = None  # the control plane is being replaced: next round
        if listing is not None and listing.returncode == 0 and not ctx.runner.dry_run:
            nodes = [line.split() for line in listing.stdout.splitlines() if line.strip()]
            ready = [n for n in nodes if n[1] == "Ready" and (version is None or n[-1] == version)]
            ctx.runner.echo(f"{time.strftime('%H:%M:%S', time.gmtime())} {member['name']}: nodes {len(nodes)}, ready"
                            f"{' at ' + version if version else ''}: {len(ready)} of {expected}")  # fmt: skip
            if len(ready) == expected == len(nodes):
                return
        ctx.sleep(20)
    if not ctx.runner.dry_run:
        raise StepFailed(f"hosted cluster {member['name']}: {expected} workers not Ready in {minutes} minutes")


@step("hosted-up", guide=GUIDES)
def hosted_up(ctx, report):
    """The tenants' stacks (their networks), the shared cluster's stack with their clusters declared,
    its update with their credentials, then each cluster until its workers are Ready."""
    if skipped(ctx, report):
        return
    started = time.monotonic()
    for member in hosted_members(ctx):
        STEPS[f"tenant-{member['name']}"](ctx, report)
    STEPS[f"service-{SHARED}"](ctx, report)
    STEPS[f"cluster-{SHARED}"](ctx, report)
    k = shared(ctx)
    for index, member in enumerate(hosted_members(ctx)):
        name = member["name"]
        k("-n", f"hosted-{name}", "wait", f"cluster/{name}", "--for=condition=Available", "--timeout=30m")
        wait_nodes(ctx, index, member)
        k.show("-n", f"hosted-{name}", "get", "kamajicontrolplane,machines")
    minutes = round((time.monotonic() - started) / 60)
    record(ctx, [f"hosted clusters {', '.join(m['name'] for m in hosted_members(ctx))}: created in {minutes} min"])
    report.measures["hosted create"] = f"{minutes} min"


def datastore_addresses(ctx):
    """The addresses of the members of every datastore: the endpoints of the Service of each
    DataStore object of Kamaji (the stack names it datastore-<name>, in kamaji-system)."""
    k = shared(ctx)
    addresses = []
    for name in k.out("get", "datastores.kamaji.clastix.io", "-o", "jsonpath={.items[*].metadata.name}").split():
        found = k.out("-n", "kamaji-system", "get", "endpointslices", "-l", f"kubernetes.io/service-name=datastore-{name}",
                      "-o", "jsonpath={.items[*].endpoints[*].addresses[*]}").split()  # fmt: skip
        if not found and not ctx.runner.dry_run:
            raise StepFailed(f"datastore {name}: no endpoint (Service datastore-{name} in kamaji-system)")
        addresses += found
    return sorted(set(addresses))


CREDENTIAL_KEYS = {"password", "application_credential_secret", "application-credential-secret", "token"}


def credentials_in(secrets):
    """The secrets of a cluster (kubectl get secrets -A -o json) that hold an OpenStack credential: a
    cloud.conf with one in its [Global] section, or a clouds.yaml with one under clouds.<name>.auth."""
    import configparser  # noqa: PLC0415

    import yaml  # noqa: PLC0415 (installed with the openstack client)

    found = []
    for item in secrets.get("items", []):
        where = f"{item['metadata']['namespace']}/{item['metadata']['name']}"
        for key, value in (item.get("data") or {}).items():
            text = base64.b64decode(value).decode(errors="replace")
            if key.endswith(".conf") or text.lstrip().startswith("[Global]"):
                parser = configparser.ConfigParser(strict=False, interpolation=None)
                try:
                    parser.read_string(text)
                except configparser.Error:
                    continue
                if parser.has_section("Global") and CREDENTIAL_KEYS & set(parser["Global"]):
                    found.append(f"{where} ({key})")
            elif key.endswith((".yaml", ".yml")):
                try:
                    clouds = (yaml.safe_load(text) or {}).get("clouds", {})
                except (yaml.YAMLError, AttributeError):
                    continue
                if any(CREDENTIAL_KEYS & set((cloud or {}).get("auth", {})) for cloud in clouds.values()):
                    found.append(f"{where} ({key})")
    return found


def probe(k, target, port):
    """TCP probe from the probe pod of a hosted cluster."""
    r = k("-n", "default", "exec", "isolation-probe", "--", "sh", "-c",
          f"nc -z -w 5 {target} {port} && echo open || echo closed", check=False, quiet=True)  # fmt: skip
    out = r.stdout.strip().splitlines()
    return out[-1] if out and out[-1] in ("open", "closed") else "error"


@step("hosted-check", guide=GUIDES)
def hosted_check(ctx, report):
    """Each hosted cluster: no OpenStack credential in it, a volume and an internal load balancer made
    by the controllers that run in the shared cluster, a public load balancer refused, and its
    isolation: its own control plane reached, the other's and the datastores not."""
    if skipped(ctx, report):
        return
    endpoints = ctx.value(SHARED, "hosted_control_planes")
    if not isinstance(endpoints, dict):  # a placeholder in a dry run
        endpoints = {m["name"]: f"<{m['name']}.endpoint>" for m in hosted_members(ctx)}
    datastores = datastore_addresses(ctx)
    failures, lines = [], []
    for index, member in enumerate(hosted_members(ctx)):
        name = member["name"]
        with api(ctx, index, member) as k:
            ctx.runner.echo(f"# {name}: no OpenStack credential in the cluster")
            found = credentials_in(k.json("get", "secrets", "-A"))
            lines.append(f"{name}: OpenStack credential in the cluster: {', '.join(found) if found else 'none'}")
            if found:
                failures.append(f"{name}: an OpenStack credential is in the cluster")

            ctx.runner.echo(f"# {name}: a volume, made by the CSI controller in the shared cluster")
            k.apply(VOLUME)
            ready = k("-n", "default", "wait", "pod/hosted-check", "--for=condition=Ready", "--timeout=10m", check=False)
            lines.append(f"{name}: volume bound and mounted: {'yes' if ready.returncode == 0 else 'no'}")
            if ready.returncode != 0:
                failures.append(f"{name}: no volume")
            k("-n", "default", "delete", "pod/hosted-check", "pvc/hosted-check", "--wait=true", "--timeout=5m", check=False)

            ctx.runner.echo(f"# {name}: an internal load balancer, made by the cloud controller in the shared cluster")
            cidr = str(ctx.value(name, "hosted", "cidr"))
            internal = LOAD_BALANCER.format(
                kind="internal",
                annotations='  annotations:\n    service.beta.kubernetes.io/openstack-internal-load-balancer: "true"\n',
                ranges=f"  loadBalancerSourceRanges: [\"{cidr}\"]\n")  # fmt: skip
            k.apply(internal)
            address = ""
            for _ in range(60 if not ctx.runner.dry_run else 1):
                address = k.out("-n", "default", "get", "svc", "hosted-check-internal", "-o",
                                "jsonpath={.status.loadBalancer.ingress[0].ip}", check=False)  # fmt: skip
                if address:
                    break
                ctx.sleep(10)
            lines.append(f"{name}: internal load balancer: {address or 'no address in 10 min'}")
            if not address and not ctx.runner.dry_run:
                failures.append(f"{name}: no internal load balancer")
            k("-n", "default", "delete", "svc", "hosted-check-internal", "--wait=true", "--timeout=10m", check=False)
            public = LOAD_BALANCER.format(kind="public", annotations="", ranges="")
            refused = k("apply", "-f", "-", input=public, check=False, quiet=True)
            denied = refused.returncode != 0 and "load-balancer-entries" in (refused.stderr or "")
            lines.append(f"{name}: public load balancer: {'refused' if denied else 'admitted'}")
            if not denied and not ctx.runner.dry_run:
                failures.append(f"{name}: a public load balancer was admitted")
                k("-n", "default", "delete", "svc", "hosted-check-public", check=False)

            ctx.runner.echo(f"# {name}: isolation")
            k("-n", "default", "delete", "pod", "isolation-probe", "--ignore-not-found", "--wait=true", check=False)
            k("run", "isolation-probe", "-n", "default", "--image=docker.io/library/busybox:1.37", "--restart=Never",
              "--command", "--", "sleep", "600")  # fmt: skip
            k("wait", "-n", "default", "--for=condition=Ready", "pod/isolation-probe", "--timeout=120s")
            rows = [(f"its control plane {endpoints[name]}", endpoints[name], port, "open") for port in (6443, 8132)]
            rows += [(f"control plane of {other} {addr}", addr, 6443, "closed") for other, addr in dict(endpoints).items()
                     if other != name]  # fmt: skip
            rows += [(f"datastore {ip}", ip, 2379, "closed") for ip in datastores]
            for label, target, port, expected in rows:
                result = probe(k, target, port) if not ctx.runner.dry_run else expected
                lines.append(f"{name} pod -> {label}:{port} expected {expected}, got {result}")
                if result != expected:
                    failures.append(f"{name} -> {label}:{port}: {result}")
            k("-n", "default", "delete", "pod", "isolation-probe", "--wait=false", check=False)
    record(ctx, lines)
    report.measures["hosted check"] = f"{len(lines)} checks, {len(failures)} failed"
    if failures:
        raise StepFailed("hosted control planes: " + "; ".join(failures))


class Poller(Requests):
    """The requests of the api-poller pod of a hosted cluster, read back from its log."""

    label = "hosted API"

    def read(self, log, began, ended):
        self._started, self._stopped = began, ended
        last = None
        for line in log.splitlines():
            parts = line.split()
            if len(parts) != 2 or not parts[0].isdigit():
                continue
            at = int(parts[0])
            if parts[1] == "200":
                if last is not None:
                    self.longest_wait = max(self.longest_wait or 0.0, at - last)
                last = at
                self.ok += 1
            else:
                self.failed += 1
                self.failures = (*self.failures, (time.strftime("%H:%M:%S", time.gmtime(at)), 5.0))


@step("hosted-upgrade", guide=GUIDES)
def hosted_upgrade(ctx, report):
    """The first hosted cluster to the next minor version (settings upgrade.version, upgrade.image),
    as the guide says: the version and its image in the shared cluster's stack, apply, update. The API
    answers its workers during it (requests from a pod, through the entry)."""
    if skipped(ctx, report):
        return
    member = hosted_members(ctx)[0]
    name = member["name"]
    settings = ctx.config.get("upgrade", {})
    version = settings.get("version") or ctx.setting("upgrade.version")
    image = settings.get("image") or ctx.setting("upgrade.image")
    interval = float(settings.get("interval", 0.5))
    with api(ctx, 0, member) as k:
        k("-n", "default", "delete", "pod", "api-poller", "--ignore-not-found", "--wait=true", check=False)
        k.apply(POLLER.format(interval=interval))
        k("wait", "-n", "default", "--for=condition=Ready", "pod/api-poller", "--timeout=120s")
    began = time.monotonic()
    member["hosted"] = dict(member["hosted"], kubernetes_version=version, node_image=image)
    STEPS[f"service-{SHARED}"](ctx, report)
    STEPS[f"cluster-{SHARED}"](ctx, report)
    wait_nodes(ctx, 0, member, version=version, minutes=60)
    ended = time.monotonic()
    poller = Poller()
    with api(ctx, 0, member) as k:
        log = k.out("-n", "default", "logs", "api-poller", check=False)
        k("-n", "default", "delete", "pod", "api-poller", "--wait=false", check=False)
        k.show("get", "nodes")
    poller.read(log, began, ended)
    record(ctx, [f"{name} upgraded to {version} in {round((ended - began) / 60)} min; API from its workers: {poller.summary()}"])
    if poller.failure_times():
        record(ctx, [poller.failure_times()])
    report.measures["hosted upgrade"] = poller.summary()


@step("hosted-down", guide=GUIDES)
def hosted_down(ctx, report):
    """Each hosted cluster deleted from the shared cluster, then the tenants' stacks; the shared
    cluster's stack applied again without them."""
    if skipped(ctx, report):
        return
    k = shared(ctx)
    for member in deployed(ctx):
        name = member["name"]
        k("-n", f"hosted-{name}", "delete", "cluster", name, "--wait=true", "--timeout=30m", check=False)
        k("delete", "namespace", f"hosted-{name}", "--wait=true", "--timeout=10m", check=False)
    for member in deployed(ctx):
        ctx.destroy(member["name"])
        path = ctx.work / f"{member['name']}.kubeconfig"
        if path.exists():
            os.remove(path)
    STEPS[f"service-{SHARED}"](ctx, report)  # no hosted tenant deployed: none declared
