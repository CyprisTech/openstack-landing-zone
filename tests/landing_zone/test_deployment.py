"""lz deploy, without a cloud: the configuration of the example, its checks, the scenario it makes."""

import tempfile
import unittest
from pathlib import Path

from landing_zone import deployment

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "deployment" / "landing-zone.toml"


class ExampleTest(unittest.TestCase):
    def test_the_example_is_a_valid_configuration(self):
        config = deployment.load(EXAMPLE)
        self.assertEqual([t["name"] for t in config["tenants"]], ["shop", "apps", "legacy"])
        self.assertEqual(deployment.provided(config)["receiver"], "https://10.34.0.5:9090/api/v1/write")

    def test_the_scenario_of_the_example(self):
        scenario = deployment.scenario(deployment.load(EXAMPLE))
        self.assertEqual(scenario.stacks["shop"], "stacks/tenants/vm")
        self.assertEqual(scenario.states, {"shop": "shop", "apps": "apps", "registry": "registry"})
        self.assertEqual(scenario.stacks["registry"], "stacks/shared/vm")  # a shared service on virtual machines
        self.assertNotIn("egress", scenario.stacks)  # no clouds.egress in the example
        self.assertNotIn("legacy", scenario.stacks)  # existing: attached, nothing deployed
        self.assertTrue(scenario.options["planes"]["attachments"]["legacy"]["existing"])
        self.assertEqual(scenario.options["planes"]["attachments"]["metrics"]["planes"], {"observability": "shared"})
        attachments = scenario.options["planes"]["attachments"]
        self.assertEqual(attachments["edge"]["planes"], {"publication": "shared", "observability": "tenant"})
        self.assertEqual(attachments["apps"]["cidr"], "10.24.0.0/22")
        self.assertEqual(scenario.options["planes"]["tenant_ranges"]["publication"], ["10.21.0.0/24", "10.24.0.0/22"])
        self.assertIn("10.25.0.0/24", scenario.options["planes"]["tenant_ranges"]["internal"])
        self.assertEqual(scenario.options["clusters"], ["apps"])
        self.assertEqual(scenario.sequences["deploy"],
                         ["prep", "planes", "deploy-entry-point", "tenant-shop", "tenant-apps", "service-registry",
                          "transit", "deploy-publish", "cluster-apps"])  # fmt: skip


class HostedTest(unittest.TestCase):
    """A Kubernetes tenant whose control plane runs in the shared cluster (ADR-0022)."""

    def config(self):
        text = EXAMPLE.read_text() + """
[[shared-services]]
name          = "platform"
type          = "kubernetes"
cloud         = "platform"
cluster_cloud = "platform-cluster"
cidr          = "10.27.0.0/24"
planes        = { internal = "shared", observability = "tenant" }

[[tenants]]
name          = "team"
type          = "kubernetes"
cloud         = "team"
cluster_cloud = "team-cluster"
cidr          = "10.28.0.0/24"
planes        = { internal = "tenant" }
control_plane = "hosted"
hosted_by     = "platform"

[tenants.hosted]
kubernetes_version = "v1.36.5"
node_image         = "ubuntu-2404-kube-v1.36.5"
workers            = { count = 2, flavor = "m1.medium" }
"""
        # Beside the example: its inputs files are relative to it.
        with tempfile.NamedTemporaryFile("w", suffix=".toml", dir=EXAMPLE.parent) as path:
            path.write(text)
            path.flush()
            return deployment.load(Path(path.name))

    def test_the_shared_cluster_creates_it_after_its_tenant_stack(self):
        scenario = deployment.scenario(self.config())
        steps = scenario.sequences["deploy"]
        self.assertNotIn("cluster-team", steps)  # no bootstrap instance: the shared cluster creates it
        self.assertLess(steps.index("tenant-team"), steps.index("service-platform"))  # its outputs first
        self.assertLess(steps.index("service-platform"), steps.index("cluster-platform"))
        self.assertNotIn("team", scenario.options["clusters"])

    def test_its_shared_cluster_hosts_it(self):
        config = self.config()
        self.assertEqual([t["name"] for t in deployment.hosted_tenants(config, "platform")], ["team"])
        self.assertEqual(deployment.hosted_tenants(config, "registry"), [])


class UpgradeTest(unittest.TestCase):
    def test_lz_upgrade_applies_the_steps_of_deploy(self):
        scenario = deployment.scenario(deployment.load(EXAMPLE))
        self.assertEqual(scenario.options["from"]["apply"], scenario.expand(["deploy"]))


class ChecksTest(unittest.TestCase):
    def problems(self, text):
        with tempfile.TemporaryDirectory() as base:
            path = Path(base) / "landing-zone.toml"
            path.write_text(text)
            with self.assertRaises(deployment.ConfigError) as caught:
                deployment.load(path)
        return "\n".join(caught.exception.problems)

    def test_each_problem_says_what_to_fix(self):
        found = self.problems('profile = "x"\n[[tenants]]\nname = "planes"\ntype = "vm"\ncidr = "10.0.0.0/33"\n')
        self.assertIn("profile: one of private-cloud, public-cloud", found)
        self.assertIn("external.receiver", found)
        self.assertIn("tenants[0] (planes).name", found)  # a reserved name
        self.assertIn("tenants[0] (planes).cidr", found)

    def test_an_existing_project_takes_no_inputs(self):
        found = self.problems('[[tenants]]\nname = "old"\ntype = "existing"\nvalues = { a = 1 }\n')
        self.assertIn("tenants[0] (old): an existing project takes no inputs", found)

    def test_a_shared_service_names_tenants_as_consumers(self):
        found = self.problems('[[tenants]]\nname = "shop"\n[[shared-services]]\nname = "platform"\ntype = "kubernetes"\n'
                              'consumers = ["nobody"]\nprovides = { colour = "blue" }\n')
        self.assertIn("shared-services[0] (platform).consumers: nobody is not a tenant", found)
        self.assertIn("shared-services[0] (platform).provides", found)
        self.assertIn("shared-services[0] (platform).cluster_cloud", found)

    def test_a_kubernetes_tenant_needs_its_cluster_credential(self):
        found = self.problems('[[tenants]]\nname = "apps"\ntype = "kubernetes"\n')
        self.assertIn("tenants[0] (apps).cluster_cloud", found)

    def test_a_hosted_control_plane_names_its_shared_cluster(self):
        found = self.problems('[[tenants]]\nname = "team"\ntype = "kubernetes"\ncontrol_plane = "hosted"\n'
                              'hosted_by = "nowhere"\nplanes = { publication = "tenant" }\n')
        self.assertIn("tenants[0] (team).hosted_by", found)
        self.assertIn("tenants[0] (team).hosted: kubernetes_version, node_image and workers", found)
        self.assertIn("tenants[0] (team).planes: internal", found)
        self.assertIn("tenants[0] (team).planes: a hosted cluster is private", found)

    def test_a_backend_key_names_the_stack(self):
        found = self.problems('[state]\nbackend = "s3"\nkey = "key=states.tfstate"\n')
        self.assertIn("state.key", found)


class BackendTest(unittest.TestCase):
    def test_one_key_per_stack(self):
        config = {"state": {"backend": "s3", "config": {"bucket": "b"}, "key": "key=par1/{stack}.tfstate"}}
        self.assertEqual(deployment.backend(config, "shop"),
                         {"type": "s3", "config": {"bucket": "b"}, "key": "key=par1/shop.tfstate"})  # fmt: skip
        self.assertIsNone(deployment.backend({}, "shop"))


if __name__ == "__main__":
    unittest.main()


class InitTest(unittest.TestCase):
    def test_a_deployment_repository_outside_the_landing_zone(self):
        target = Path(tempfile.mkdtemp()) / "my-landing-zone"
        written = deployment.init(target)
        self.assertIn("shop.tfvars", written)
        config = deployment.load(target / "landing-zone.toml")  # every inputs file is beside it
        self.assertEqual(config["tenants"][0]["inputs"], "shop.tfvars")
        with self.assertRaises(deployment.ConfigError):
            deployment.init(target)  # never over an existing configuration
