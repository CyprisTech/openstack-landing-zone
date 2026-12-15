"""The scene of the move of a project to a tenant built beside it (issue 94, rebuild beside): optional,
the project's service given by legacy-up, the tenant built with the name of the service, the clients of
the name during the switch. No cloud."""

import subprocess
import unittest
from unittest import mock

from test_foundation import context, inputs
from test_legacy import CLOUDS, MEMBERS, STACKS_WITH_LEGACY, answer, scene

from landing_zone import scenario
from landing_zone.report import StepReport
from landing_zone.steps import load, migrate

MOVING = {**CLOUDS, "migrated": "beside"}
STACKS_MOVING = {**STACKS_WITH_LEGACY, "migrated": "stacks/tenants/vm"}
MIGRATED = {"name": "migrated", "type": "vm", "optional": True, "cidr": "10.27.0.0/24",
            "planes": {"publication": "tenant", "observability": "tenant"},
            "values": {"exposure": "entry-point", "egress": "router", "instance_count": 1}}  # fmt: skip


def moving_scene():
    ctx = scene(MOVING)
    ctx.scenario.stacks.update(STACKS_MOVING)
    ctx.scenario.states["migrated"] = "migrated"
    ctx.scenario.members = {"tenants": [*MEMBERS["tenants"], MIGRATED], "shared-services": []}
    ctx.config["test_zone"] = "example.org"
    return ctx


class OptionalSceneTest(unittest.TestCase):
    def test_without_both_entries_the_steps_do_nothing(self):
        steps = ("migrate-build", "migrate-data", "migrate-route", "migrate-switch", "migrate-rollback")
        for clouds in (CLOUDS, {k: v for k, v in MOVING.items() if k != "legacy"}):
            for name in steps:
                with self.subTest(entries=sorted(clouds), step=name):
                    ctx = scene(clouds)
                    entry = StepReport(name)
                    load()[name](ctx, entry)
                    self.assertEqual(entry.measures["migrate"], "not configured")
                    self.assertEqual(ctx.runner.commands, [])

    def test_legacy_up_gives_the_project_its_service_only_with_the_move(self):
        for clouds, served in ((CLOUDS, False), (MOVING, True)):
            with self.subTest(moving=served):
                ctx = scene(clouds)
                ctx.config["test_zone"] = "example.org"
                load()["legacy-up"](ctx, StepReport("legacy-up"))
                written = inputs(ctx, "legacy")
                self.assertEqual("service" in written, served)
                if served:
                    # A public page, and the record of its name on the page (no target yet).
                    self.assertEqual(written["service"]["sources"], ["0.0.0.0/0"])
                    self.assertEqual(written["service"]["record"], {"zone": "example.org", "name": "legacy"})


class ShortRunTest(unittest.TestCase):
    def test_the_planes_attach_only_the_members_the_configuration_provides(self):
        """A short run without web (migrated may take its project): web is not attached, nothing fails."""
        attachments = {
            "web": {"stack": "web", "cidr": "10.21.0.0/24", "planes": {"publication": "tenant"}, "existing": False},
            "migrated": {"stack": "migrated", "cidr": "10.27.0.0/24", "planes": {"publication": "tenant"},
                         "existing": False, "optional": True},
        }  # fmt: skip
        clouds = {k: v for k, v in MOVING.items() if k != "web"}
        config = {"clouds": clouds, "site": "t1", "ssh_user": "ops", "planes": {"gateway": {"publication": {"mode": "gateway"}}}}
        ctx = context(answer, stacks=STACKS_MOVING, options={"planes": {"attachments": attachments}}, config=config)
        load()["planes"](ctx, StepReport("planes"))
        self.assertEqual(list(inputs(ctx, "planes")["attachments"]), ["migrated"])


class BuildTest(unittest.TestCase):
    def test_the_tenant_is_built_with_the_name_of_the_service_then_the_transit(self):
        ctx = moving_scene()
        with mock.patch("landing_zone.deployment.tenant_step") as tenant_step, mock.patch.object(migrate, "transit") as transit:
            load()["migrate-build"](ctx, StepReport("migrate-build"))
        tenant = tenant_step.call_args.kwargs["tenant"]
        self.assertEqual(tenant["name"], "migrated")
        self.assertEqual(tenant["values"]["domains"], ["legacy.example.org"])
        self.assertEqual(tenant["values"]["exposure"], "entry-point")
        transit.assert_called_once()  # then the routes of the planes


class ClientsTest(unittest.TestCase):
    """The side that answers https://legacy.<zone>/, from the address the name resolves to and the page."""

    def clients(self):
        ctx = moving_scene()
        c = migrate.Clients(ctx)
        c.name, c.page, c.entry = "legacy.example.org", "198.51.100.30", "203.0.113.80"
        return c

    def ask(self, address, body, code=0):
        c = self.clients()
        done = subprocess.CompletedProcess([], code, stdout=body, stderr="")
        with (
            mock.patch.object(migrate, "resolve", return_value=address),
            mock.patch.object(migrate.subprocess, "run", return_value=done) as run,
        ):
            side = c.ask()
        return side, run.call_args.args[0] if run.call_args else None

    def test_one_url_whichever_side_the_name_resolves_to(self):
        for address in ("198.51.100.30", "203.0.113.80"):
            with self.subTest(address=address):
                _, cmd = self.ask(address, "legacy: the page of t1-legacy\n")
                self.assertIn("https://legacy.example.org/", cmd)
                self.assertIn(f"legacy.example.org:443:{address}", cmd)

    def test_the_side_is_the_one_the_name_resolves_to_with_its_own_page(self):
        self.assertEqual(self.ask("198.51.100.30", "legacy: the page of t1-legacy\n")[0], "project")
        self.assertEqual(self.ask("203.0.113.80", "<h1>migrated</h1>\n")[0], "entry point")

    def test_a_wrong_page_an_error_or_another_address_is_a_failure(self):
        self.assertIsNone(self.ask("198.51.100.30", "<h1>migrated</h1>\n")[0])  # the project serving another page
        self.assertIsNone(self.ask("203.0.113.80", "legacy: the page of t1-legacy\n")[0])  # the entry point serving the old one
        self.assertIsNone(self.ask("203.0.113.80", "", code=7)[0])  # no answer
        self.assertIsNone(self.ask("192.0.2.99", "legacy: the page of t1-legacy\n")[0])  # resolves to neither side
        self.assertIsNone(self.ask(None, "")[0])  # does not resolve


class MoveTimeTest(unittest.TestCase):
    def test_the_move_is_timed_from_the_start_of_the_change_to_the_first_answer_of_the_streak(self):
        c = migrate.Clients(moving_scene())
        since = 1000.0
        for i in range(migrate.STREAK):  # the new side answers from 37 s after the change started
            c._last.append(("entry point", since + 37 + i * 0.3))
        with mock.patch.object(migrate.time, "monotonic", return_value=since + 45):
            self.assertTrue(c.wait_for("entry point", since=since))
        self.assertEqual(c.moved, 37)

    def test_a_streak_that_is_not_all_from_the_side_does_not_end_the_move(self):
        c = migrate.Clients(moving_scene())
        for i in range(migrate.STREAK):
            c._last.append(("project" if i == 3 else "entry point", 1000.0 + i))
        times = iter([1000.0, 1000.0 + migrate.LIMIT + 1])
        with (
            mock.patch.object(migrate.time, "monotonic", side_effect=lambda: next(times)),
            mock.patch.object(migrate.time, "sleep"),
        ):
            self.assertFalse(c.wait_for("entry point", since=1000.0))


class SequenceTest(unittest.TestCase):
    def test_the_short_run_builds_beside_after_the_project_and_retires_it_last(self):
        path = scenario.Path(__file__).resolve().parents[2] / "tools/landing-zone/scenarios/private-cloud.toml"
        steps = scenario.load(path).expand(["migrate-vm"])
        order = ["edge", "legacy-up", "migrate-build", "migrate-data", "migrate-route", "migrate-switch",
                 "migrate-rollback", "legacy-detach", "teardown", "legacy-down", "leftovers"]  # fmt: skip
        self.assertEqual([s for s in steps if s in order], order)
        self.assertNotIn("migrate-build", scenario.load(path).expand(["full"]))


if __name__ == "__main__":
    unittest.main()
