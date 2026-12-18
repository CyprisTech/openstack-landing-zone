#!/usr/bin/env python3
"""Checks the images the hosted control planes write themselves (modules/kubernetes-cluster, local
versions): each one pinned by digest (tag@sha256:...), and the controller of the Cinder CSI driver
with its sidecars at the versions of the openstack-cinder-csi chart the module pins, so that taking
a new chart takes them too.

    tests/ci/check_pins.py

Downloads the chart from its repository. Python 3.11 or later, standard library only.
"""

import io
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
VERSIONS = ROOT / "modules" / "kubernetes-cluster" / "cluster.tf"
REPOSITORY = "https://kubernetes.github.io/cloud-provider-openstack"
DIGEST = re.compile(r"^[^@]+@sha256:[0-9a-f]{64}$")
# The pinned key of each image, and where the chart gives its tag (values.yaml), or its appVersion.
PINNED = ["kamaji_image", "occm_image", "cinder_csi_image", "csi_attacher", "csi_provisioner", "csi_resizer", "csi_livenessprobe"]
CHART = {"csi_attacher": "csi-attacher", "csi_provisioner": "csi-provisioner", "csi_resizer": "csi-resizer",
         "csi_livenessprobe": "livenessprobe", "cinder_csi_image": None}  # fmt: skip


def versions():
    text = VERSIONS.read_text()
    return dict(re.findall(r'^\s*([a-z_0-9]+)\s*=\s*"([^"]*)"', text, re.M))


def chart(version):
    """values.yaml and Chart.yaml of openstack-cinder-csi at its version."""
    with urllib.request.urlopen(f"{REPOSITORY}/index.yaml", timeout=60) as response:
        index = response.read().decode()
    found = re.search(rf"(https://\S+/openstack-cinder-csi-{re.escape(version)}\.tgz)", index)
    if not found:
        sys.exit(f"openstack-cinder-csi {version}: not in {REPOSITORY}/index.yaml")
    url = found.group(1)
    with urllib.request.urlopen(url, timeout=60) as response:
        archive = tarfile.open(fileobj=io.BytesIO(response.read()))
    read = {m.name.split("/", 1)[1]: archive.extractfile(m).read().decode() for m in archive.getmembers()
            if m.name.endswith(("/values.yaml", "/Chart.yaml")) and m.name.count("/") == 1}  # fmt: skip
    return read["values.yaml"], read["Chart.yaml"]


def chart_tag(values, image):
    """The tag of an image in the chart's values (repository .../<image>, then its tag)."""
    found = re.search(rf"repository:\s*\S+/{re.escape(image)}\s*\n(?:\s+\S.*\n)*?\s+tag:\s*(\S+)", values)
    return found.group(1).strip("\"'") if found else None


def main():
    pinned = versions()
    problems = [f"{key}: {pinned.get(key)!r} is not pinned by digest (tag@sha256:...)" for key in PINNED
                if not DIGEST.match(pinned.get(key, ""))]  # fmt: skip
    values, chart_yaml = chart(pinned["cinder_csi"])
    app = re.search(r"^appVersion:\s*(\S+)", chart_yaml, re.M).group(1).strip("\"'")
    for key, image in CHART.items():
        expected = app if image is None else chart_tag(values, image)
        tag = pinned.get(key, "").split("@")[0]
        if tag != expected:
            problems.append(f"{key}: {tag} where openstack-cinder-csi {pinned['cinder_csi']} has {expected}")
    for problem in problems:
        print(problem)
    print("pins: " + ("ok" if not problems else f"{len(problems)} problem(s)"))
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
