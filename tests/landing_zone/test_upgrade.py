"""The upgrade from the previous release, without a cloud."""

import json
import sys
import unittest
from pathlib import Path

from test_core import context
from test_foundation import context as tenant_context

from landing_zone import deployment, previous
from landing_zone.context import StepFailed
from landing_zone.report import StepReport
from landing_zone.scenario import load as load_scenario
from landing_zone.steps import load
from landing_zone.tools import Result

HERE = Path(__file__).resolve().parents[2] / "tools" / "landing-zone"

PLAN = {"resource_changes": [
    {"address": "a.replaced", "change": {"actions": ["delete", "create"]}},
    {"address": "a.replaced_first", "change": {"actions": ["create", "delete"]}},
    {"address": "a.destroyed", "change": {"actions": ["delete"]}},
    {"address": "a.created", "change": {"actions": ["create"]}},
    {"address": "a.updated", "change": {"actions": ["update"]}},
    {"address": "a.kept", "change": {"actions": ["no-op"]}},
]}  # fmt: skip


class ChangesTest(unittest.TestCase):
    def test_sorts_the_actions_of_a_plan(self):
        found = previous.changes(PLAN)
        self.assertEqual(found["replaced"], ["a.replaced", "a.replaced_first"])
        self.assertEqual(found["destroyed"], ["a.destroyed"])
        self.assertEqual((found["created"], found["updated"]), (["a.created"], ["a.updated"]))


class Counter:
    def __init__(self):
        self.ok = self.failed = 0


def answering(fake):
    """A context whose commands are not run but answered by fake, outside a dry run."""
    ctx = context(dry_run=False)
    ctx.runner.run = lambda cmd, **options: fake([str(c) for c in cmd])
    return ctx


class MigrationTest(unittest.TestCase):
    def test_counts_the_failed_requests_of_each_apply(self):
        ctx = answering(lambda cmd: Result(0, json.dumps(PLAN)) if "show" in cmd else Result(0))
        load = Counter()
        migration = previous.Migration(ctx, [load])
        migration.plan("vm", ctx.stack("vm"))
        load.ok, load.failed = 10, 2
        migration.applied("vm")
        migration.plan("planes", ctx.stack("planes"))
        migration.applied("planes")
        self.assertEqual(migration.stacks["vm"]["requests_failed"], {"requests": 2})
        self.assertEqual(migration.stacks["planes"]["requests_failed"], {})
        self.assertIn("vm: 2 replaced, 1 destroyed, 2 failed (requests)", migration.summary())
        migration.write()
        self.assertTrue((ctx.work / "migration.json").exists())

    def test_a_failed_plan_stops(self):
        ctx = answering(lambda cmd: Result(1, stderr="boom"))
        with self.assertRaisesRegex(StepFailed, "plan failed on vm"):
            previous.Migration(ctx).plan("vm", ctx.stack("vm"))


class WorktreeTest(unittest.TestCase):
    def test_uncommitted_changes_stop_the_upgrade(self):
        ctx = answering(lambda cmd: Result(0, " M run.py"))
        with self.assertRaisesRegex(StepFailed, "commit the changes first"):
            previous.commit_under_test(ctx.runner, ".")

    def test_deploys_once_then_checks_out_the_commit(self):
        ctx = context()
        commands = ctx.runner.commands
        root = previous.run(ctx.runner, ctx.root, ctx.work, "private-cloud", "gateway", "v0.5.1", ["prep"], "c.toml")
        self.assertEqual(root, previous.tree(ctx.work))
        joined = [" ".join(map(str, c)) for c, _ in commands]
        self.assertTrue(any("worktree add --detach" in c and c.endswith("v0.5.1") for c in joined))
        self.assertTrue(any("tests/campaign/run.py private-cloud prep --mode gateway" in c for c in joined))
        self.assertTrue(joined[-1].startswith("git checkout --detach"))


class ScenarioTest(unittest.TestCase):
    def test_the_upgrade_names_steps_of_this_release(self):
        scenario = load_scenario(HERE / "scenarios" / "private-cloud.toml")
        deployment.register(scenario.members)  # the steps of its tenants and shared services
        steps = load()
        for name in scenario.options["from"]["apply"] + scenario.expand(["from-previous"]):
            self.assertIn(name, steps)

    def test_migrate_needs_its_steps(self):
        ctx = context()
        with self.assertRaisesRegex(StepFailed, "options.from.apply"):
            load()["migrate"](ctx, StepReport("migrate"))


class FollowTest(unittest.TestCase):
    def test_tells_each_step_of_the_previous_release(self):
        script = "print('== [00:00:01 gateway] prep'); print('apply'); print('== [00:00:02 gateway] planes')"
        told, printed = [], []
        status = previous.follow([sys.executable, "-c", script], ".", printed.append, told.append)
        self.assertEqual(status, 0)
        self.assertEqual(len(printed), 3)
        self.assertEqual(told[0], "previous release: step prep started")
        self.assertTrue(told[1].startswith("previous release: step prep ok in"))
        self.assertEqual(told[2], "previous release: step planes started")


class AttemptsTest(unittest.TestCase):
    def test_a_second_attempt_adds_to_the_first(self):
        ctx = answering(lambda cmd: Result(0, json.dumps(PLAN)) if "show" in cmd else Result(0))
        (ctx.work / "migration.json").write_text(json.dumps(
            {"vm": {"replaced": [], "destroyed": ["a.gone"], "created": [], "updated": [], "requests_failed": 3}}))
        migration = previous.Migration(ctx)
        migration.plan("vm", ctx.stack("vm"))
        self.assertEqual(migration.stacks["vm"]["destroyed"], ["a.destroyed", "a.gone"])
        self.assertEqual(migration.stacks["vm"]["requests_failed"], 3)


class RequestsTest(unittest.TestCase):
    def test_the_summary_gives_the_duration_and_the_failure_rate(self):
        from landing_zone.load import Requests

        load = Requests()
        load.started()
        load.ok, load.failed = 349, 10
        load.stopped()
        self.assertEqual(load.summary(), "359 requests in 0 min, 10 failed (2.8 %)")
        self.assertEqual(Requests().summary(), "0 requests, 0 failed")

    def test_the_longest_wait_between_two_answers_is_measured(self):
        from landing_zone import load as module

        clock = iter([100.0, 101.0, 105.0, 106.0, 107.0])
        real = module.time.monotonic
        module.time.monotonic = lambda: next(clock)
        try:
            load = module.Requests()
            load.started()  # 100
            load.answered()  # 101: 1 s
            load.failed += 1
            load.answered()  # 105: 4 s, the failure included
            load.answered()  # 106
            load.stopped()  # 107
        finally:
            module.time.monotonic = real
        self.assertEqual(load.longest_wait, 4.0)
        self.assertIn("longest wait for an answer 4.0 s", load.summary())


class FailureTimesTest(unittest.TestCase):
    def test_each_failure_is_kept_with_its_time_and_duration(self):
        from landing_zone.load import Requests

        load = Requests()
        load.missed(10.02)
        load.missed(0.4)
        self.assertEqual(load.failed, 2)
        line = load.failure_times()
        self.assertTrue(line.startswith("failed requests (UTC end, duration): "))
        self.assertIn("(10.0 s)", line)
        self.assertIn("(0.4 s)", line)
        self.assertEqual(Requests().failure_times(), "")


class InputChangesTest(unittest.TestCase):
    def test_one_line_per_changed_value_nested_maps_descended_secrets_hidden(self):
        from landing_zone.context import input_changes

        before = {"cluster": {"kubernetes_version": "v1.35.10", "workers": 2}, "consumers": [], "api_key": "a"}
        after = {"cluster": {"kubernetes_version": "v1.36.5", "workers": 2}, "consumers": ["10.0.0.0/24"], "api_key": "b"}
        self.assertEqual(input_changes(before, after), [
            'cluster.kubernetes_version: "v1.35.10" -> "v1.36.5"',
            'consumers: [] -> ["10.0.0.0/24"]',
            "api_key: (changed)",
        ])  # fmt: skip


class IntoStateTest(unittest.TestCase):
    """The web tenant of the previous release, in the default state of the vm directory."""

    def test_the_default_state_becomes_the_tenants_and_is_initialised(self):
        from landing_zone.steps.upgrade import into_state

        ctx = tenant_context(states={"web": "web"})
        (ctx.root / "stacks/tenants/vm/terraform.tfstate").write_text("{}")
        into_state(ctx, "web")
        self.assertTrue((ctx.root / "stacks/tenants/vm/web.tfstate").exists())
        init = [(c, e) for c, e in ctx.runner.commands if "init" in c]
        self.assertTrue(init, "the tenant's data directory is initialised before its outputs are read")
        self.assertIn("-backend-config=path=web.tfstate", init[0][0])
        self.assertEqual(init[0][1]["TF_DATA_DIR"], ".terraform/tenant-web")

    def test_started_again_the_tenant_is_initialised_once_more(self):
        from landing_zone.steps.upgrade import into_state

        ctx = tenant_context(states={"web": "web"})
        (ctx.root / "stacks/tenants/vm/web.tfstate").write_text("{}")  # moved by the first attempt
        into_state(ctx, "web")
        self.assertTrue([c for c, _ in ctx.runner.commands if "init" in c])


class ModuleScriptTest(unittest.TestCase):
    """The migration script of terraform-openstack-tenant, found in the copy a stack downloaded."""

    def setUp(self):
        import tempfile

        self.root = Path(tempfile.mkdtemp())

    def write(self, data_dir, modules):
        path = self.root / "stacks/shared/egress" / data_dir / "modules"
        path.mkdir(parents=True)
        (path / "modules.json").write_text(json.dumps({"Modules": modules}))
        for module in modules:
            script = self.root / "stacks/shared/egress" / module["Dir"] / previous.GATEWAY_MIGRATION
            script.parent.mkdir(parents=True, exist_ok=True)
            script.write_text("")

    def test_found_in_the_root_of_the_tenant_module(self):
        from landing_zone.tools import Stack

        self.write(".terraform", [
            {"Key": "egress.cloudinit", "Source": "git::https://github.com/CyprisTech/terraform-openstack-tenant.git//modules/cloudinit?ref=v0.1.7",
             "Dir": ".terraform/modules/egress.cloudinit/modules/cloudinit"},
            {"Key": "egress", "Source": "git::https://github.com/CyprisTech/terraform-openstack-tenant.git?ref=v0.1.7",
             "Dir": ".terraform/modules/egress"},
        ])  # fmt: skip
        found = previous.module_script(self.root, Stack("stacks/shared/egress"), previous.GATEWAY_MIGRATION)
        self.assertEqual(found, self.root / "stacks/shared/egress/.terraform/modules/egress" / previous.GATEWAY_MIGRATION)

    def test_in_the_data_directory_of_a_tenant(self):
        from landing_zone.tools import Stack

        self.write(".terraform/tenant-web", [
            {"Key": "web", "Source": "git::https://github.com/CyprisTech/terraform-openstack-tenant.git?ref=v0.1.7",
             "Dir": ".terraform/tenant-web/modules/web"},
        ])  # fmt: skip
        found = previous.module_script(self.root, Stack("stacks/shared/egress", state="web"), previous.GATEWAY_MIGRATION)
        self.assertIsNotNone(found)

    def test_none_before_init(self):
        from landing_zone.tools import Stack

        self.assertIsNone(previous.module_script(self.root, Stack("stacks/shared/egress"), previous.GATEWAY_MIGRATION))
