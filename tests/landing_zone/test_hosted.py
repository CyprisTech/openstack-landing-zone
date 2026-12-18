"""The scene of the hosted control planes, without a cloud: what it checks in a cluster's secrets,
and the campaign's settings on the hosted members."""

import base64
import unittest
from types import SimpleNamespace

from landing_zone.steps import hosted


def secret(name, **data):
    encoded = {k: base64.b64encode(v.encode()).decode() for k, v in data.items()}
    return {"metadata": {"namespace": "kube-system", "name": name}, "data": encoded}


class CredentialsTest(unittest.TestCase):
    def test_the_node_plugin_configuration_holds_no_credential(self):
        node = secret("cinder-csi-node-config", **{"cloud.conf": "[Metadata]\nsearch-order = configDrive,metadataService\n"})
        self.assertEqual(hosted.credentials_in({"items": [node]}), [])

    def test_a_cloud_conf_with_a_credential_is_found(self):
        conf = secret("cloud-config", **{"cloud.conf": "[Global]\nauth-url=https://k\napplication-credential-secret=s\n"})
        self.assertEqual(hosted.credentials_in({"items": [conf]}), ["kube-system/cloud-config (cloud.conf)"])

    def test_a_clouds_yaml_with_a_credential_is_found(self):
        clouds = secret("capo", **{"clouds.yaml": "clouds:\n  openstack:\n    auth:\n      application_credential_secret: s\n"})
        self.assertEqual(hosted.credentials_in({"items": [clouds]}), ["kube-system/capo (clouds.yaml)"])

    def test_other_secrets_are_ignored(self):
        other = secret("token", **{"ca.crt": "-----BEGIN CERTIFICATE-----", "token": "abc"})
        self.assertEqual(hosted.credentials_in({"items": [other]}), [])


class SettleTest(unittest.TestCase):
    def test_the_campaign_settings_go_on_the_members_once(self):
        member = {"name": "hosted-a", "control_plane": "hosted", "hosted": {"workers": {"count": 2}}}
        ctx = SimpleNamespace(
            config={"clouds": {"hosted-a": "a"}, "hosted": {"kubernetes_version": "v1.35.10", "node_image": "i", "flavor": "f"}},
            scenario=SimpleNamespace(members={"tenants": [member]}),
        )
        hosted.settle(ctx)
        expected = {"workers": {"count": 2, "flavor": "f"}, "kubernetes_version": "v1.35.10", "node_image": "i"}
        self.assertEqual(member["hosted"], expected)
        member["hosted"]["kubernetes_version"] = "v1.36.5"  # step hosted-upgrade
        hosted.settle(ctx)
        self.assertEqual(member["hosted"]["kubernetes_version"], "v1.36.5")


if __name__ == "__main__":
    unittest.main()
