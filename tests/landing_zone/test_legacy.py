"""The scene of the project of type existing (issue 95): optional, owned by its owner, left by the
teardown. No cloud."""

import json
import unittest
from unittest import mock

from test_foundation import OUTPUTS, STACKS, answer_outputs, context, inputs

from landing_zone import scenario
from landing_zone.context import StepFailed
from landing_zone.report import StepReport
from landing_zone.steps import load
from landing_zone.tools import Result

LEGACY = "tests/fixtures/legacy"
STACKS_WITH_LEGACY = {**STACKS, "legacy": LEGACY}
OUTPUTS_WITH_LEGACY = {
    **OUTPUTS,
    ("stacks/shared/planes", "attachments"): {
        "web": {"planes": {"publication": {"routes": []}}},
        "legacy": {"planes": {"observability": {"mode": "interface", "routes": []}}},
    },
    (LEGACY, "bastion"): "192.0.2.50",
    (LEGACY, "address"): "10.25.0.11",
}
CLOUDS = {"planes": "hub", "receiver": "shared", "entry-point": "edge", "web": "web", "legacy": "owner"}
WITHOUT_LEGACY = {k: v for k, v in CLOUDS.items() if k != "legacy"}
MEMBERS = {
    "tenants": [
        {"name": "web", "type": "vm", "cidr": "10.21.0.0/24", "planes": {"observability": "tenant"}},
        {"name": "legacy", "type": "existing", "optional": True, "cidr": "10.25.0.0/24", "planes": {"observability": "tenant"}},
    ],
    "shared-services": [],
}


def answer(cmd, extra=None, deployed=True):
    """tofu output -json from the outputs of the scene, the state of every stack holding a resource."""
    if cmd[0] == "tofu" and len(cmd) > 4 and cmd[2] == "output":
        key = (cmd[1].removeprefix("-chdir="), cmd[4])
        if key in OUTPUTS_WITH_LEGACY:
            return Result(0, json.dumps(OUTPUTS_WITH_LEGACY[key]))
    if cmd[0] == "tofu" and "state" in cmd and "list" in cmd:
        return Result(0, "openstack_compute_instance_v2.this\n" if deployed else "")
    return answer_outputs(cmd, extra)


def scene(clouds=CLOUDS, deployed=True):
    config = {"clouds": clouds, "site": "t1", "ssh_user": "ops", "ssh_key": "/dev/null",
              "planes": {"gateway": {"publication": {"mode": "gateway"}}}}  # fmt: skip
    ctx = context(lambda cmd: answer(cmd, deployed=deployed), stacks=STACKS_WITH_LEGACY, config=config)
    ctx.scenario.members = MEMBERS
    return ctx


def applied(ctx):
    return [c[1] for c, _ in ctx.runner.commands if "apply" in c]


class OptionalSceneTest(unittest.TestCase):
    def test_without_a_legacy_project_the_steps_do_nothing(self):
        for name in ("legacy-up", "legacy-check", "legacy-detach", "legacy-down"):
            with self.subTest(step=name):
                ctx = scene(WITHOUT_LEGACY)
                entry = StepReport(name)
                load()[name](ctx, entry)
                self.assertEqual(entry.measures["legacy"], "not configured")
                self.assertEqual(ctx.runner.commands, [])

    def test_detach_and_down_do_nothing_when_the_stack_holds_nothing(self):
        for name in ("legacy-detach", "legacy-down"):
            with self.subTest(step=name):
                ctx = scene(deployed=False)
                entry = StepReport(name)
                load()[name](ctx, entry)
                self.assertEqual(entry.measures["legacy"], "not deployed")
                self.assertEqual([c for c, _ in ctx.runner.commands if "apply" in c or "destroy" in c], [])

    def test_the_planes_attach_the_project_only_when_the_campaign_has_one(self):
        attachments = {"legacy": {"stack": "legacy", "cidr": "10.25.0.0/24", "planes": {"observability": "tenant"},
                                  "existing": True, "optional": True}}  # fmt: skip
        for clouds, expected in ((CLOUDS, ["legacy"]), (WITHOUT_LEGACY, [])):
            with self.subTest(configured=bool(expected)):
                config = {"clouds": clouds, "site": "t1", "ssh_user": "ops",
                          "planes": {"gateway": {"publication": {"mode": "gateway"}}}}  # fmt: skip
                options = {"planes": {"attachments": attachments}}
                ctx = context(answer, stacks=STACKS_WITH_LEGACY, options=options, config=config)
                load()["planes"](ctx, StepReport("planes"))
                self.assertEqual(list(inputs(ctx, "planes")["attachments"]), expected)

    def test_the_final_plans_skip_an_optional_project_not_configured_or_not_deployed(self):
        cases = ((CLOUDS, True, True), (WITHOUT_LEGACY, True, False), (CLOUDS, False, False))
        for clouds, deployed, planned in cases:
            with self.subTest(configured="legacy" in clouds, deployed=deployed):
                ctx = scene(clouds, deployed)
                load()["plans"](ctx, StepReport("plans"))
                plans = [c[1] for c, _ in ctx.runner.commands if "plan" in c]
                self.assertEqual(f"-chdir={LEGACY}" in plans, planned)

    def test_legacy_up_gives_the_owner_its_attachment_then_applies_the_planes_again(self):
        ctx = scene()
        load()["legacy-up"](ctx, StepReport("legacy-up"))
        written = inputs(ctx, "legacy")
        self.assertEqual(written["cloud"], "owner")
        self.assertEqual(written["plane_attachment"], {"observability": {"mode": "interface", "routes": []}})
        ssh = [c for c, _ in ctx.runner.commands if c[0] == "ssh"]
        self.assertTrue(any("ops@10.25.0.11" in c for c in ssh))
        self.assertTrue(any("ops@192.0.2.50" in " ".join(c) for c in ssh))
        # The owner's configuration first, then the planes again (the transit router finds the routers).
        self.assertEqual(applied(ctx), [f"-chdir={LEGACY}", "-chdir=stacks/shared/planes"])

    def test_legacy_up_says_what_to_do_when_the_planes_have_no_attachment_for_it(self):
        def without(cmd):
            key = (cmd[1].removeprefix("-chdir="), cmd[4]) if cmd[0] == "tofu" and len(cmd) > 4 and cmd[2] == "output" else None
            if key == ("stacks/shared/planes", "attachments"):
                return Result(0, json.dumps({"web": {"planes": {}}}))
            return answer(cmd)

        config = {"clouds": CLOUDS, "site": "t1", "ssh_user": "ops"}
        ctx = context(without, stacks=STACKS_WITH_LEGACY, config=config)
        with self.assertRaisesRegex(StepFailed, "run step planes again"):
            load()["legacy-up"](ctx, StepReport("legacy-up"))

    def test_legacy_check_probes_only_the_rows_that_name_the_project(self):
        ctx = scene()
        load()["legacy-check"](ctx, StepReport("legacy-check"))
        rows = json.loads((ctx.work / "isolation-rows.json").read_text())
        self.assertTrue(rows)
        naming = [r for r in rows if "legacy" in r["source"]["label"].split() or "legacy" in r["target"]["label"].split()]
        # The other rows are the positive controls of the members probed from: one each, reaching something.
        controls = [r for r in rows if r not in naming]
        self.assertTrue(all(r["expected"] == "open" for r in controls), controls)
        self.assertEqual(len({r["source"]["label"] for r in controls}), len(controls))
        sources = {r["source"]["label"] for r in naming}
        for label in sources:
            self.assertTrue(any(r["source"]["label"] == label and r["expected"] == "open" for r in rows), label)
        # The project is a source through its bastion, and reaches the receiver.
        opened = [r for r in rows if r["expected"] == "open" and r["source"]["label"].split()[0] == "legacy"]
        self.assertTrue(opened)
        self.assertEqual(opened[0]["source"]["jump"], "192.0.2.50")
        self.assertEqual(opened[0]["source"]["host"], "10.25.0.11")

    def test_legacy_check_fails_when_the_project_is_not_a_source_that_reaches_something(self):
        ctx = scene()
        with mock.patch("landing_zone.commands.receiver_endpoint", return_value=None):  # the receiver is not known
            with self.assertRaisesRegex(StepFailed, "did not all pass"):
                load()["legacy-check"](ctx, StepReport("legacy-check"))

    def test_the_detach_applies_the_owners_configuration_with_no_attachment(self):
        ctx = scene()
        load()["legacy-detach"](ctx, StepReport("legacy-detach"))
        self.assertEqual(inputs(ctx, "legacy")["plane_attachment"], {})
        self.assertEqual(applied(ctx), [f"-chdir={LEGACY}"])

    def test_the_teardown_leaves_the_project_and_legacy_down_removes_it(self):
        ctx = scene()
        ctx.scenario.options["teardown"] = {"keep": ["legacy"]}
        load()["teardown"](ctx, StepReport("teardown"))
        destroyed = [c[1] for c, _ in ctx.runner.commands if "destroy" in c]
        self.assertNotIn(f"-chdir={LEGACY}", destroyed)
        ctx.runner.commands.clear()
        load()["legacy-down"](ctx, StepReport("legacy-down"))
        destroyed = [c[1] for c, _ in ctx.runner.commands if "destroy" in c]
        self.assertEqual(destroyed, [f"-chdir={LEGACY}"])


class SequencesTest(unittest.TestCase):
    """The order of the scene in the campaign and in the recovery of a failed one."""

    def steps(self, items, mode=None):
        path = scenario.Path(__file__).resolve().parents[2] / "tools/landing-zone/scenarios/private-cloud.toml"
        return scenario.load(path).expand(items)

    def test_the_scene_follows_the_foundation_and_the_owner_detaches_before_the_teardown(self):
        steps = self.steps(["full"])
        self.assertLess(steps.index("receiver"), steps.index("legacy-up"))
        self.assertLess(steps.index("legacy-up"), steps.index("legacy-check"))
        self.assertLess(steps.index("legacy-check"), steps.index("shared-down") if "shared-down" in steps else len(steps))
        self.assertLess(steps.index("legacy-detach"), steps.index("teardown"))
        self.assertLess(steps.index("teardown"), steps.index("legacy-down"))
        self.assertLess(steps.index("legacy-down"), steps.index("leftovers"))


if __name__ == "__main__":
    unittest.main()
