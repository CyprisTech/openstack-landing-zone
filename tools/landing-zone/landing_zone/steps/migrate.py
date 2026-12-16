"""The scene of the move of a project to a tenant built beside it (issue 94, "rebuild beside"): the
project of type existing of the scene legacy, with its service (a data volume, a page on a floating IP,
the DNS record of its name), moved to a vm tenant behind the entry point; the name switched last, under
requests, then back and forth again. The old project is retired by the end of the campaign: the
teardown leaves it, step legacy-down removes it.

Optional: the steps do nothing unless the campaign configuration has clouds entries named legacy and
migrated. The tenant migrated needs a project of its own, or the project of web in a configuration without
the web entry (a hub plane takes one attachment per project)."""

import collections
import shutil
import subprocess
import threading
import time

from ..checks import https_probe, record, wait_https
from ..context import StepFailed
from ..load import Requests
from . import step
from .foundation import publish, request_domain, test_zone, transit
from .legacy import moving, service

NAME = "migrated"  # the tenant built beside
DATA = "/srv/data"  # the data of the project: a marker file and its checksum (marker.sha256)
GUIDE = "docs/guides/migrate-a-vm-project.md"
PROCEDURE = "docs/maintainers/test-procedure.md#the-move-to-a-tenant-built-beside-optional-scene"
# The switch is over when this many answers in a row come from the side the record points to, within
# LIMIT seconds (the TTL of the record and the propagation of the DNS service).
STREAK = 10
LIMIT = 600


def skipped(ctx, report):
    if moving(ctx):
        return False
    ctx.runner.echo("no clouds entries named legacy and migrated in the configuration: the move is not run")
    report.measures["migrate"] = "not configured"
    return True


def domain(ctx):
    """The name of the project's service, in the test zone."""
    return f"legacy.{test_zone(ctx)}"


def entry_address(ctx):
    return ctx.value("entry-point", "load_balancer", "floating_ip")


def member(ctx):
    """The tenant in the scenario, as lz deploy reads it."""
    return next(t for t in ctx.scenario.members["tenants"] if t["name"] == NAME)


def resolve(ctx, name):
    """The address the name server gives for the name, asked each time (no cache on this side)."""
    cmd = ["dig", "+short", "+time=2", "+tries=1", f"@{ctx.setting('name_server')}", name, "A"]
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = [line for line in done.stdout.split() if line[:1].isdigit()]
    return lines[-1] if done.returncode == 0 and lines else None


# --- steps -----------------------------------------------------------------------------------------


@step("migrate-build", guide=[f"{GUIDE}#1-build-beside", PROCEDURE])
def migrate_build(ctx, report):
    """The tenant built beside, attached to the planes since step planes (its clouds entry): the vm stack
    applied with the name of the project's service in its domains, then the routes of the planes."""
    if skipped(ctx, report):
        return
    from ..deployment import tenant_step  # noqa: PLC0415 (deployment imports the steps)

    tenant = member(ctx)
    tenant_step(ctx, report, tenant=dict(tenant, values=dict(tenant.get("values", {}), domains=[domain(ctx)])))
    transit(ctx, report)


@step("migrate-data", guide=[f"{GUIDE}#2-move-the-data", PROCEDURE])
def migrate_data(ctx, report):
    """The data copied with rsync from the project's instance to the tenant's, through the machine of the
    campaign and the two bastions (the two projects do not reach each other), then the marker's checksum
    verified on the tenant's instance."""
    if skipped(ctx, report):
        return
    user = ctx.setting("ssh_user")
    source = (ctx.value("legacy", "bastion"), ctx.value("legacy", "address"))
    target = (ctx.value(NAME, "bastion"), ctx.instances(NAME)[0])
    expected = ctx.on_instance(*source, f"cat {DATA}/marker.sha256").stdout.split()
    copy = ctx.work / "migrate-data"
    if not ctx.runner.dry_run:
        copy.mkdir(exist_ok=True)

    def rsync(bastion, *paths):
        shell = f"ssh -F {ctx.ssh_config} -J {user}@{bastion}"
        ctx.runner.run(["rsync", "-a", "--rsync-path=sudo rsync", "-e", shell, *paths])

    rsync(source[0], f"{user}@{source[1]}:{DATA}/", f"{copy}/")
    ctx.on_instance(*target, f"sudo mkdir -p {DATA}")
    rsync(target[0], f"{copy}/", f"{user}@{target[1]}:{DATA}/")
    found = ctx.on_instance(*target, f"cd {DATA} && sha256sum -c --quiet marker.sha256 && sha256sum marker", check=False)
    if ctx.runner.dry_run:
        return
    if found.returncode != 0 or not expected or found.stdout.split()[:1] != expected[:1]:
        said = found.stdout.strip() or found.stderr.strip()
        raise StepFailed(f"the marker on {target[1]} does not match the project's: {said}")
    report.measures["marker"] = f"sha256 {expected[0][:12]} on both instances"
    record(ctx, [f"marker moved: sha256 {expected[0]}"])


@step("migrate-route", guide=[f"{GUIDE}#3-publish-the-route-first", "docs/guides/publish-a-domain.md", PROCEDURE])
def migrate_route(ctx, report):
    """The name published through the entry point while its record still points to the project: the
    tenant answers through the entry point, the clients still reach the project."""
    if skipped(ctx, report):
        return
    request_domain(ctx, NAME)
    publish(ctx, report, load=False)
    name, address = domain(ctx), entry_address(ctx)
    wait_https(ctx, name, address, report=report)
    https_probe(ctx, report, name, address)
    page = ctx.value("legacy", "page")
    resolved = resolve(ctx, name)
    if ctx.runner.dry_run:
        return
    if resolved != page:
        raise StepFailed(f"{name} resolves to {resolved}, not to the page of the project ({page}): the switch came first")
    record(ctx, [f"{name} still resolves to the project's page: {page}"])


@step("migrate-switch", guide=[f"{GUIDE}#4-switch-the-name", PROCEDURE])
def migrate_switch(ctx, report):
    """The record moved to the entry point, the last change, while clients request the name."""
    if skipped(ctx, report):
        return
    switch(ctx, report, "switch", entry_address(ctx))


@step("migrate-rollback", guide=[f"{GUIDE}#5-roll-back", PROCEDURE])
def migrate_rollback(ctx, report):
    """The same switch reversed (the record back on the project's page), then forward again."""
    if skipped(ctx, report):
        return
    switch(ctx, report, "rollback", None)
    switch(ctx, report, "forward again", entry_address(ctx))


def switch(ctx, report, label, target):
    """The record of the name on target (None: the project's page), written by the owner's configuration,
    with clients requesting the name until their answers come from the new side. No request may fail."""
    side = "entry point" if target else "project"
    clients = None if ctx.runner.dry_run else Clients(ctx)
    if clients is None:
        ctx.runner.echo(f"(requests on {domain(ctx)} during the {label}, until {STREAK} answers in a row from the {side})")
    else:
        clients.start()
    changed = time.monotonic()  # the move is timed from the start of the change, the owner's apply included
    try:
        ctx.change_inputs("legacy", service=service(ctx, target))
        ctx.apply("legacy")
        reached = clients.wait_for(side, since=changed) if clients else True
    finally:
        if clients:
            clients.stop()
    if clients is None:
        return
    moved = f", moved {clients.moved} s after the change started" if reached else ""
    report.measures[label] = clients.summary() + moved
    record(ctx, [f"requests during the {label}: {clients.summary()}{moved}"])
    if clients.failed:
        raise StepFailed(f"{clients.failed} requests failed during the {label}")
    if not reached:
        raise StepFailed(f"{domain(ctx)} did not move to the {side} within {LIMIT} s")


class Clients(Requests):
    """A client of the name, every 0.2 s until stopped, as a browser without a DNS cache would be: the name
    resolved at the name server at each request, then https://<name>/ asked at that address. The project
    and the tenant serve it, each with a certificate of its own: availability is measured here, the
    tenant's certificate is checked by step migrate-route. A request fails when the name resolves to
    neither side, or the answer is not that side's page."""

    label = "the name"

    def __init__(self, ctx):
        self.ctx = ctx
        self.ok = self.failed = 0
        self.sides = collections.Counter()
        self._last = collections.deque(maxlen=STREAK)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        if not shutil.which("dig") or not shutil.which("curl"):
            raise StepFailed("the clients of the name need dig and curl on the machine of the campaign")
        self.name = domain(self.ctx)
        self.page = self.ctx.value("legacy", "page")
        self.entry = entry_address(self.ctx)
        self.started()
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._thread.join()
        self.stopped()

    def wait_for(self, side, since=None):
        """Whether the last STREAK answers came from side, within LIMIT seconds of since (the start of
        the change; now by default); the time from since to the first of those answers is kept."""
        started = time.monotonic() if since is None else since
        while time.monotonic() - started < LIMIT:
            if len(self._last) == STREAK and {s for s, _ in self._last} == {side}:
                self.moved = max(0, round(self._last[0][1] - started))
                return True
            time.sleep(1)
        return False

    def summary(self):
        sides = ", ".join(f"{n} from the {side}" for side, n in sorted(self.sides.items()))
        return super().summary() + (f"; {sides}" if sides else "")

    def ask(self):
        """The side that answered, or None."""
        address = resolve(self.ctx, self.name)
        side = {self.page: "project", self.entry: "entry point"}.get(address)
        if side is None:
            return None
        cmd = ["curl", "-sk", "--max-time", "5", "--resolve", f"{self.name}:443:{address}", f"https://{self.name}/"]
        done = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if done.returncode != 0 or ("legacy: the page" in done.stdout) != (side == "project"):
            return None
        return side

    def _run(self):
        while not self._stop.is_set():
            side = self.ask()
            if side:
                self.answered()
                self.sides[side] += 1
                self._last.append((side, time.monotonic()))
            else:
                self.failed += 1
                self._last.append((None, time.monotonic()))
            time.sleep(0.2)
