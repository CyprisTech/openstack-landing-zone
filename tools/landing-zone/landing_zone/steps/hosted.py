"""The scene of the hosted control planes (ADR-0022): Kubernetes tenants whose control plane runs in
the shared cluster, created, checked, upgraded and deleted.

Optional: the steps do nothing unless the campaign configuration has a clouds entry for at least one
tenant of the scenario with control_plane = "hosted" (hosted-a, hosted-b). The shared cluster must
exist (step cluster-shared). The campaign host reaches a hosted API at its entry, as an
administration source (ADR-0022, D9)."""

import base64
import os
import socket
import subprocess
import threading
import time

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
    """Whether the scene does not run (no project for a hosted tenant): said once, in the report."""
    settle(ctx)
    if hosted_members(ctx):
        return False
    ctx.runner.echo("no clouds entry for the hosted tenants: the scene of the hosted control planes is not run")
    report.measures["hosted"] = "not configured"
    return True


def shared(ctx):
    """kubectl on the shared cluster, which runs the hosted control planes."""
    return Kubectl(ctx, kubeconfig(ctx, SHARED))


def deployed(ctx):
    """The hosted members whose stack holds resources (all of them in a dry run)."""
    return [m for m in hosted_members(ctx) if ctx.runner.dry_run or ctx.tofu.deployed(ctx.stack(m["name"]))]


class HostedAPI:
    """The API of a hosted cluster from the campaign host, an administration source its entry admits
    (ADR-0022, D9), with the kubeconfig Kamaji writes for it (admin.conf: the address of the entry)."""

    def __init__(self, ctx, name):
        self.ctx, self.name = ctx, name
        self.path = ctx.work / f"{name}.kubeconfig"

    def __enter__(self):
        ctx, name = self.ctx, self.name
        k = Kubectl(ctx, self.path)
        if ctx.runner.dry_run:
            return k
        encoded = shared(ctx).out("-n", f"hosted-{name}", "get", "secret", f"{name}-admin-kubeconfig",
                                  "-o", "jsonpath={.data.admin\\.conf}")  # fmt: skip
        ctx.write_private(self.path, base64.b64decode(encoded).decode())
        for _ in range(30):
            if k("get", "--raw", "/readyz", "--request-timeout=5s", check=False, quiet=True).returncode == 0:
                return k
            time.sleep(2)
        raise StepFailed(f"the API of hosted cluster {name} does not answer at its entry")

    def __exit__(self, *exc):
        return False


def api(ctx, index, member):
    """The API of a hosted member, for a with block (HostedAPI)."""
    return HostedAPI(ctx, member["name"])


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


def declared_datastores(ctx):
    """The datastores the scenario declares for the shared cluster (its member's datastores),
    keyed by name, each with dedicated (False by default)."""
    service = next(m for m in ctx.scenario.members.get("shared-services", []) if m["name"] == SHARED)
    declared = service.get("datastores", {"default": {}})
    return {name: bool(d.get("dedicated", False)) for name, d in declared.items()}


def datastore_addresses(ctx):
    """The addresses of the members of every datastore: the pods of the kamaji-etcd release of
    each DataStore object of Kamaji (the stack names it datastore-<name>, in kamaji-system), one
    per replica."""
    k = shared(ctx)
    addresses = []
    for name in k.out("get", "datastores.kamaji.clastix.io", "-o", "jsonpath={.items[*].metadata.name}").split():
        selector = f"app.kubernetes.io/instance=datastore-{name}"
        jsonpath = "jsonpath={.items[*].status.podIP}"
        found = k.out("-n", "kamaji-system", "get", "pods", "-l", selector, "-o", jsonpath).split()
        if not found and not ctx.runner.dry_run:
            raise StepFailed(f"datastore {name}: no member (pods {selector} in kamaji-system)")
        addresses += found
    return sorted(set(addresses))


def check_datastore(ctx, results, name, member):
    """The hosted cluster stores its state in the datastore its stack names, and a dedicated one
    is Kamaji's exclusive DataStore (ADR-0022, D6)."""
    ctx.runner.echo(f"# {name}: its datastore")
    k = shared(ctx)
    declared = member.get("hosted", {}).get("datastore", "default")
    dedicated = declared_datastores(ctx).get(declared, False)
    jsonpath = "jsonpath={.status.storage.dataStoreName}"
    used = k.out("-n", f"hosted-{name}", "get", "tenantcontrolplane", name, "-o", jsonpath, check=False)
    results.add(f"{name}: datastore in use", declared, used if not ctx.runner.dry_run else declared)
    exclusive = k.out("get", "datastores.kamaji.clastix.io", declared, "-o", "jsonpath={.spec.exclusive}", check=False)
    expected = "exclusive" if dedicated else "shared"
    got = "exclusive" if exclusive == "true" else "shared"
    results.add(f"{name}: datastore {declared}", expected, got if not ctx.runner.dry_run else expected)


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


def local_probe(target, port):
    """TCP probe from the campaign host."""
    try:
        with socket.create_connection((target, port), timeout=5):
            return "open"
    except OSError:
        return "closed"


def probe(k, target, port):
    """TCP probe from the probe pod of a hosted cluster."""
    r = k("-n", "default", "exec", "isolation-probe", "--", "sh", "-c",
          f"nc -z -w 5 {target} {port} && echo open || echo closed", check=False, quiet=True)  # fmt: skip
    out = r.stdout.strip().splitlines()
    return out[-1] if out and out[-1] in ("open", "closed") else "error"


class Results:
    """The results of the checks of the hosted clusters: one line each, and the failed ones."""

    def __init__(self, ctx):
        self.dry_run = ctx.runner.dry_run
        self.lines, self.failures = [], []

    def add(self, label, expected, got):
        """One check: what was expected and what came; a dry run expects nothing."""
        self.lines.append(f"{label}: expected {expected}, got {got}")
        if got != expected and not self.dry_run:
            self.failures.append(f"{label}: {got}")


def check_credentials(ctx, results, name, k):
    """No OpenStack credential in the hosted cluster: the controllers that use it run in the
    shared cluster (ADR-0022, D4, D5)."""
    ctx.runner.echo(f"# {name}: no OpenStack credential in the cluster")
    found = credentials_in(k.json("get", "secrets", "-A"))
    results.add(f"{name}: OpenStack credential in the cluster", "none", ", ".join(found) or "none")


def check_volume(ctx, results, name, k):
    """A volume, made by the Cinder CSI controller that runs in the shared cluster, bound and
    mounted by a pod of the hosted cluster; then removed."""
    ctx.runner.echo(f"# {name}: a volume, made by the CSI controller in the shared cluster")
    k.apply(VOLUME)
    ready = k("-n", "default", "wait", "pod/hosted-check", "--for=condition=Ready", "--timeout=10m", check=False)
    results.add(f"{name}: volume bound and mounted", "yes", "yes" if ready.returncode == 0 else "no")
    k("-n", "default", "delete", "pod/hosted-check", "pvc/hosted-check", "--wait=true", "--timeout=5m", check=False)


def check_load_balancers(ctx, results, name, k):
    """An internal load balancer, made by the cloud controller that runs in the shared cluster,
    with sources within the tenant's subnet; a public one refused by the admission policy of the
    hosted cluster (load-balancer-entries)."""
    ctx.runner.echo(f"# {name}: an internal load balancer, made by the cloud controller in the shared cluster")
    cidr = str(ctx.value(name, "hosted", "cidr"))
    internal = LOAD_BALANCER.format(
        kind="internal",
        annotations='  annotations:\n    service.beta.kubernetes.io/openstack-internal-load-balancer: "true"\n',
        ranges=f'  loadBalancerSourceRanges: ["{cidr}"]\n',
    )
    k.apply(internal)
    address = wait_for_address(ctx, k, "hosted-check-internal")
    results.add(f"{name}: internal load balancer", "an address", "an address" if address else "none in 10 min")
    k("-n", "default", "delete", "svc", "hosted-check-internal", "--wait=true", "--timeout=10m", check=False)

    public = LOAD_BALANCER.format(kind="public", annotations="", ranges="")
    applied = k("apply", "-f", "-", input=public, check=False, quiet=True)
    refused = applied.returncode != 0 and "load-balancer-entries" in (applied.stderr or "")
    results.add(f"{name}: public load balancer", "refused", "refused" if refused else "admitted")
    if not refused and not ctx.runner.dry_run:
        k("-n", "default", "delete", "svc", "hosted-check-public", check=False)


def wait_for_address(ctx, k, service, minutes=10):
    """The address Octavia gives a Service of type LoadBalancer, or "" after `minutes`."""
    for _ in range(minutes * 6 if not ctx.runner.dry_run else 1):
        jsonpath = "jsonpath={.status.loadBalancer.ingress[0].ip}"
        address = k.out("-n", "default", "get", "svc", service, "-o", jsonpath, check=False)
        if address:
            return address
        ctx.sleep(10)
    return ""


def check_isolation(ctx, results, name, k, endpoints, datastores):
    """The administrators reach the hosted cluster's API from this host (D9). From a probe pod of
    the hosted cluster: its own control plane is open (API and konnectivity), the other hosted
    clusters' and the datastores are closed (D3, D7)."""
    ctx.runner.echo(f"# {name}: isolation")
    own = endpoints[name]
    admin = local_probe(own, 6443) if not ctx.runner.dry_run else "open"
    results.add(f"this host (administrator) -> {name} {own}:6443", "open", admin)

    k("-n", "default", "delete", "pod", "isolation-probe", "--ignore-not-found", "--wait=true", check=False)
    image = "--image=docker.io/library/busybox:1.37"
    k("run", "isolation-probe", "-n", "default", image, "--restart=Never", "--command", "--", "sleep", "600")
    k("wait", "-n", "default", "--for=condition=Ready", "pod/isolation-probe", "--timeout=120s")
    targets = [(f"its control plane {own}", own, port, "open") for port in (6443, 8132)]
    others = {other: address for other, address in endpoints.items() if other != name}
    targets += [(f"control plane of {other} {address}", address, 6443, "closed") for other, address in others.items()]
    targets += [(f"datastore {address}", address, 2379, "closed") for address in datastores]
    for label, address, port, expected in targets:
        got = probe(k, address, port) if not ctx.runner.dry_run else expected
        results.add(f"{name} pod -> {label}:{port}", expected, got)
    k("-n", "default", "delete", "pod", "isolation-probe", "--wait=false", check=False)


@step("hosted-check", guide=GUIDES)
def hosted_check(ctx, report):
    """Each hosted cluster, from this host as an administrator: no OpenStack credential in it, a
    volume and an internal load balancer made by the controllers of the shared cluster, a public
    load balancer refused, and its isolation."""
    if skipped(ctx, report):
        return
    endpoints = ctx.value(SHARED, "hosted_control_planes")
    if not isinstance(endpoints, dict):  # a placeholder in a dry run
        endpoints = {m["name"]: f"<{m['name']}.endpoint>" for m in hosted_members(ctx)}
    datastores = datastore_addresses(ctx)
    results = Results(ctx)
    for index, member in enumerate(hosted_members(ctx)):
        name = member["name"]
        with api(ctx, index, member) as k:
            check_datastore(ctx, results, name, member)
            check_credentials(ctx, results, name, k)
            check_volume(ctx, results, name, k)
            check_load_balancers(ctx, results, name, k)
            check_isolation(ctx, results, name, k, endpoints, datastores)
    record(ctx, results.lines)
    report.measures["hosted check"] = f"{len(results.lines)} checks, {len(results.failures)} failed"
    if results.failures:
        raise StepFailed("hosted control planes: " + "; ".join(results.failures))


class ApiLoad(Requests):
    """Requests to a hosted cluster's API at its entry (/readyz), from the campaign host, one every
    `interval` seconds until stopped: the path of its workers, through the entry's load balancer to
    the control plane's pods. The longest wait between two answers bounds any interruption."""

    label = "hosted API"

    def __init__(self, ctx, kubeconfig, interval):
        self.ctx, self.kubeconfig, self.interval = ctx, str(kubeconfig), interval
        self.ok = self.failed = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        if not self.ctx.runner.dry_run:
            self.started()
            self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join()
        self.stopped()

    def _run(self):
        while not self._stop.is_set():
            began = time.monotonic()
            done = subprocess.run(["kubectl", "--kubeconfig", self.kubeconfig, "get", "--raw", "/readyz", "--request-timeout=5s"],
                                  capture_output=True)  # fmt: skip
            if done.returncode == 0:
                self.answered()
            else:
                self.missed(time.monotonic() - began)
            time.sleep(self.interval)


@step("hosted-upgrade", guide=GUIDES)
def hosted_upgrade(ctx, report):
    """The first hosted cluster to the next minor version (settings upgrade.version, upgrade.image),
    as the guide says: the version and its image in the shared cluster's stack, apply, update. Its API
    is requested at its entry during it, as its workers reach it."""
    if skipped(ctx, report):
        return
    member = hosted_members(ctx)[0]
    name = member["name"]
    settings = ctx.config.get("upgrade", {})
    version = settings.get("version") or ctx.setting("upgrade.version")
    image = settings.get("image") or ctx.setting("upgrade.image")
    interval = float(settings.get("interval", 0.5))
    with api(ctx, 0, member) as k:
        load = ApiLoad(ctx, k.kubeconfig, interval)
    ctx.runner.echo(f"# Requests to the API of {name} at its entry, one every {interval:g} s, during the upgrade")
    load.start()
    began = time.monotonic()
    try:
        member["hosted"] = dict(member["hosted"], kubernetes_version=version, node_image=image)
        STEPS[f"service-{SHARED}"](ctx, report)
        STEPS[f"cluster-{SHARED}"](ctx, report)
        wait_nodes(ctx, 0, member, version=version, minutes=60)
    finally:
        load.stop()
    minutes = round((time.monotonic() - began) / 60)
    with api(ctx, 0, member) as k:
        k.show("get", "nodes")
    record(ctx, [f"{name} upgraded to {version} in {minutes} min; its API at its entry: {load.summary()}"])
    if load.failure_times():
        record(ctx, [load.failure_times()])
    report.measures["hosted upgrade"] = load.summary()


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
