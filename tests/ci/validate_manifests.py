#!/usr/bin/env python3
"""Validates rendered manifests against the schemas of their kinds, without a cluster.

    tests/ci/validate_manifests.py <directory of rendered manifests> [--kubeconform kubeconform]

The schemas of the custom resources come from the CRDs of the versions the cluster module pins
(Cluster API, its kubeadm providers, Cluster API OpenStack, the add-on provider Helm, the Kamaji
control plane provider, the DataStore of Kamaji), downloaded from their releases; an unknown field fails, as in the API
server. The kinds of Kubernetes itself use kubeconform's default schemas. A ConfigMap that carries
manifests (data keys ending in .yaml) has them validated too. Needs PyYAML and kubeconform.
"""

import argparse
import json
import re
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent.parent
VERSIONS = ROOT / "modules" / "kubernetes-cluster" / "cluster.tf"
COMPONENTS = {
    "cluster_api": ["https://github.com/kubernetes-sigs/cluster-api/releases/download/{v}/core-components.yaml",
                    "https://github.com/kubernetes-sigs/cluster-api/releases/download/{v}/bootstrap-components.yaml"],
    "capo": ["https://github.com/kubernetes-sigs/cluster-api-provider-openstack/releases/download/{v}/infrastructure-components.yaml"],
    "caaph": ["https://github.com/kubernetes-sigs/cluster-api-addon-provider-helm/releases/download/{v}/addon-components.yaml"],
    "kamaji_provider": [
        "https://github.com/clastix/cluster-api-control-plane-provider-kamaji/releases/download/{v}/control-plane-components.yaml"],
    "kamaji": ["https://raw.githubusercontent.com/clastix/kamaji/{v}/charts/kamaji/crds/kamaji.clastix.io_datastores.yaml"],
}  # fmt: skip


def pinned():
    """The versions of the cluster module (its local versions)."""
    text = VERSIONS.read_text()
    return {key: re.search(rf'^\s*{key}\s*=\s*"([^"]+)"', text, re.M).group(1) for key in COMPONENTS}


def strict(schema):
    """An OpenAPI schema of a CRD as a JSON schema that rejects unknown fields, like the API server
    (except where the CRD preserves them)."""
    if isinstance(schema, dict):
        if "properties" in schema and "additionalProperties" not in schema \
                and not schema.get("x-kubernetes-preserve-unknown-fields"):  # fmt: skip
            schema = dict(schema, additionalProperties=False)
        return {k: strict(v) for k, v in schema.items()}
    if isinstance(schema, list):
        return [strict(v) for v in schema]
    return schema


def schemas(directory):
    """The JSON schemas of the CRDs of the pinned components, as kubeconform finds them."""
    for key, version in pinned().items():
        for url in COMPONENTS[key]:
            with urllib.request.urlopen(url.format(v=version), timeout=60) as response:
                documents = yaml.safe_load_all(response.read())
            for crd in (d for d in documents if d and d.get("kind") == "CustomResourceDefinition"):
                group, kind = crd["spec"]["group"], crd["spec"]["names"]["kind"].lower()
                for served in crd["spec"]["versions"]:
                    schema = served.get("schema", {}).get("openAPIV3Schema")
                    if schema:
                        path = directory / group / f"{kind}_{served['name']}.json"
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_text(json.dumps(strict(schema)))


def embedded(manifests, directory):
    """The manifests carried by ConfigMaps (ClusterResourceSet), written beside the others."""
    written = []
    for path in manifests:
        for document in yaml.safe_load_all(path.read_text()):
            if not document or document.get("kind") != "ConfigMap":
                continue
            for key, value in (document.get("data") or {}).items():
                if key.endswith((".yaml", ".yml")):
                    target = directory / f"{path.stem}-{document['metadata']['name']}-{key}"
                    target.write_text(value)
                    written.append(target)
    return written


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("directory")
    parser.add_argument("--kubeconform", default="kubeconform")
    args = parser.parse_args()
    manifests = sorted(Path(args.directory).glob("*.yaml"))
    if not manifests:
        sys.exit(f"no manifest in {args.directory}")
    with tempfile.TemporaryDirectory() as work:
        work = Path(work)
        schemas(work / "schemas")
        (work / "embedded").mkdir()
        files = manifests + embedded(manifests, work / "embedded")
        location = str(work / "schemas") + "/{{ .Group }}/{{ .ResourceKind }}_{{ .ResourceAPIVersion }}.json"
        result = subprocess.run([args.kubeconform, "-strict", "-summary", "-output", "text",
                                 "-schema-location", "default", "-schema-location", location, *map(str, files)])  # fmt: skip
    sys.exit(result.returncode)


if __name__ == "__main__":
    main()
