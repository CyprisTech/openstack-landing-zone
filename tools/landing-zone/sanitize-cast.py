#!/usr/bin/env python3
"""Make an asciinema recording of a campaign publishable.

Replaces addresses outside the cluster networks (10.0.0.0/8) with documentation addresses
(RFC 5737), consistently within a file, or across every file of a run with --out-dir, and applies
the --replace pairs. Terminal chunks are merged
up to the end of a line first, so that an address cut between two chunks is still found. The result
is checked: the script fails if an address or a --forbid word remains.

    tools/landing-zone/sanitize-cast.py input.cast output.cast [--replace real=example ...] [--forbid word ...]
    tools/landing-zone/sanitize-cast.py --out-dir clean/ casts/*.cast [--replace ...] [--forbid ...]
"""

import argparse
import ipaddress
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tests" / "tour"))
from capture import DOC_RANGES, Sanitizer  # noqa: E402

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")
ADDRESS = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")


def merged(events):
    current = None
    for time, kind, data in events:
        if current and kind == current[1] and not current[2].endswith("\n"):
            current[2] += data
            continue
        if current:
            yield current
        current = [time, kind, data]
    if current:
        yield current


def leaks(text, forbidden):
    found = {w for w in forbidden if w.lower() in text.lower()}
    for match in ADDRESS.findall(text):
        try:
            ip = ipaddress.ip_address(match)
        except ValueError:
            continue
        kept = ip in ipaddress.ip_network("10.0.0.0/8") or ip.is_loopback or ip.is_unspecified
        if not (kept or any(ip in n for n in DOC_RANGES)):
            found.add(match)
    return found


def sanitize(path, output, clean, forbidden):
    """One recording through the given sanitizer; nothing written if an address or a word remains."""
    lines = pathlib.Path(path).read_text().splitlines()
    header = json.loads(lines[0])
    header.pop("env", None)
    events = [[e[0], e[1], clean(e[2])] for e in merged(json.loads(line) for line in lines[1:])]
    remaining = leaks(ANSI.sub("", "".join(e[2] for e in events)), forbidden)
    if remaining:
        sys.exit(f"{path}: not written, still present: {', '.join(sorted(remaining))}")
    with open(output, "w") as f:
        f.write(json.dumps(header) + "\n")
        for event in events:
            f.write(json.dumps(event) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+", help="input output, or the inputs with --out-dir")
    ap.add_argument("--out-dir", help="one sanitizer for every input: the same address, the same replacement")
    ap.add_argument("--replace", action="append", default=[], help="real=example, applied before addresses")
    ap.add_argument("--forbid", action="append", default=[], help="word that must not remain")
    args = ap.parse_args()
    clean = Sanitizer([tuple(r.split("=", 1)) for r in args.replace])
    if args.out_dir:
        out = pathlib.Path(args.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        for path in sorted(args.files):
            sanitize(path, out / pathlib.Path(path).name, clean, args.forbid)
        return
    if len(args.files) != 2:
        ap.error("give an input and an output, or --out-dir and the inputs")
    sanitize(args.files[0], args.files[1], clean, args.forbid)


if __name__ == "__main__":
    main()
