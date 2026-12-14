"""The scene of a project of type existing (issue 95): a project built by its owner outside the landing
zone, attached to the planes by lz, probed by lz check, left alone by the teardown.

Optional: the steps do nothing unless the campaign configuration has a clouds entry named legacy
(the project of its owner). tests/fixtures/legacy is the owner's own configuration, with a state of its
own: the campaign applies it as the owner would, and removes it itself."""

from ..context import StepFailed
from . import step
from .foundation import attachment

GUIDES = [
    "docs/guides/existing-projects.md#connect-step-by-step",
    "docs/maintainers/test-procedure.md#the-project-of-type-existing-optional-scene",
]


def configured(ctx):
    """Whether the campaign has a project for the scene."""
    return bool(ctx.config.get("clouds", {}).get("legacy"))


def skipped(ctx, report):
    if configured(ctx):
        return False
    ctx.runner.echo("no clouds entry named legacy in the configuration: the scene of the existing project is not run")
    report.measures["legacy"] = "not configured"
    return True


def absent(ctx, report):
    """The project's stack holds nothing (a campaign that never ran the scene, a failed first apply, a
    teardown started again): nothing to detach or remove."""
    if ctx.tofu.deployed(ctx.stack("legacy")):
        return False
    ctx.runner.echo("the stack of the project of type existing holds nothing: nothing to do")
    report.measures["legacy"] = "not deployed"
    return True


@step("legacy-up", guide=GUIDES)
def legacy_up(ctx, report):
    """The owner's side: its project built with its own configuration, then joined to the planes with
    the attachment lz declared in shared/planes (step planes)."""
    if skipped(ctx, report):
        return
    try:
        planes = attachment(ctx, "legacy")
    except Exception as error:  # the planes stack was applied before the project was in the configuration
        raise StepFailed(
            "the planes stack has no attachment for legacy: run step planes again, with the legacy entry in the configuration"
        ) from error
    ctx.set_inputs("legacy", cloud=ctx.cloud("legacy"), plane_attachment=planes)
    ctx.apply("legacy")
    ctx.wait_for_instances(ctx.value("legacy", "bastion"), [ctx.value("legacy", "address")])
    # On a hub plane the transit router learns the routers of the project only once they exist:
    # the planes stack applied again gives it the route back to the project's range.
    ctx.apply("planes")


@step("legacy-check", guide=GUIDES)
def legacy_check(ctx, report):
    """The isolation test, for the rows that name the project: it is a target at its address, and a
    source through its bastion (a member of type existing that says how to probe it)."""
    if skipped(ctx, report):
        return
    from .. import commands  # noqa: PLC0415

    found = ctx.scenario.members
    probe = {"jump": ctx.value("legacy", "bastion"), "host": ctx.value("legacy", "address")}
    tenants = [dict(t, probe=probe) if t["name"] == "legacy" else t for t in found["tenants"]]
    config = {"tenants": tenants, "shared-services": found["shared-services"], "base": str(ctx.root)}
    code = commands.check(ctx, config, only="legacy")
    if code:
        raise StepFailed("the isolation rows of the project of type existing did not all pass")


@step("legacy-detach", guide=GUIDES)
def legacy_detach(ctx, report):
    """The owner's side again: the project leaves the planes (its own configuration, with no attachment),
    which a hub plane needs before the planes can be removed. The project and its instance stay."""
    if skipped(ctx, report) or absent(ctx, report):
        return
    ctx.set_inputs("legacy", cloud=ctx.cloud("legacy"), plane_attachment={})
    ctx.apply("legacy")


@step("legacy-down", guide=GUIDES)
def legacy_down(ctx, report):
    """After the teardown: the project is still there (lz teardown never destroys what a project of
    type existing holds), then its owner's configuration removes it."""
    if skipped(ctx, report) or absent(ctx, report):
        return
    ctx.wait_for_instances(ctx.value("legacy", "bastion"), [ctx.value("legacy", "address")])
    report.measures["left by the teardown"] = "present"
    ctx.destroy("legacy")
