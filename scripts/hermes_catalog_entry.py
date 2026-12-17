#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Write the Hermes plugin catalogue entry for the bundle ``plugins-dist`` carries now.

The Hermes catalogue (NousResearch/hermes-agent ``plugin-catalog/hwpx-plugin.yaml``)
pins one 40-character commit of this repository and forbids self-updating
plugins: a Hermes user gets a newer bundle only after a pull request there
moves the pin and a Hermes maintainer merges it (catalogue rules 2 to 4).  So
exporting a newer bundle to ``plugins-dist`` does not reach Hermes users by
itself.  This script closes the part of that gap this repository can close:

* it finds the newest ``plugins-dist`` commit that changed the Hermes bundle;
* it compares that commit with the ``sha`` of the published entry;
* when they differ it writes the entry to submit — the published entry with
  ``sha``, ``version`` and the two engine pins in ``description`` moved, every
  other line kept byte for byte — and a note for the pull request.

It publishes nothing and opens no pull request in another repository.
``.github/workflows/plugins-dist-refresh.yml`` runs it and files the result as
an issue here.

Usage::

    python scripts/hermes_catalog_entry.py --entry published.yaml [--dist-ref origin/plugins-dist]
        [--out entry.yaml] [--note note.md]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = "hermes-plugin/hwpx-plugin"
ENTRY_PATH = "plugin-catalog/hwpx-plugin.yaml"
ENTRY_URL = "https://raw.githubusercontent.com/NousResearch/hermes-agent/main/" + ENTRY_PATH
_SHA_LINE = re.compile(r"^sha: ([0-9a-f]{40})$", re.MULTILINE)
_VERSION_LINE = re.compile(r'^version: "([^"]+)"$', re.MULTILINE)
_PIN = re.compile(r'"(python-hwpx(?:-automation)?)(\[[^\]]*\])?==([^"]+)"')
_DESCRIBED_PIN = re.compile(r"(python-hwpx(?:-automation)?)(\[[^\]]*\])==([0-9A-Za-z.+!-]*[0-9A-Za-z])")


class EntryError(Exception):
    pass


def read_pins(pyproject: str) -> dict[str, str]:
    pins: dict[str, str] = {}
    for name, _extras, version in _PIN.findall(pyproject):
        pins.setdefault(name, version)
    for name in ("python-hwpx", "python-hwpx-automation"):
        if name not in pins:
            raise EntryError(f"the Hermes bundle pins no {name} version")
    return pins


def published_sha(entry: str) -> str:
    found = _SHA_LINE.findall(entry)
    if len(found) != 1:
        raise EntryError(f"the published entry has {len(found)} sha lines, expected 1")
    return found[0]


def updated_entry(entry: str, *, sha: str, version: str, pins: dict[str, str]) -> str:
    """*entry* with its pin, version and described engine versions moved; nothing else changes."""

    if re.fullmatch(r"[0-9a-f]{40}", sha) is None:
        raise EntryError(f"{sha!r} is not a full commit sha")
    published_sha(entry)
    if len(_VERSION_LINE.findall(entry)) != 1:
        raise EntryError("the published entry has no single version line")
    described = {name for name, _extras, _version in _DESCRIBED_PIN.findall(entry)}
    if described != set(pins):
        raise EntryError(f"the entry's description names pins for {sorted(described)}, the bundle pins {sorted(pins)}")
    text = _SHA_LINE.sub(f"sha: {sha}", entry)
    text = _VERSION_LINE.sub(f'version: "{version}"', text)
    return _DESCRIBED_PIN.sub(lambda m: f"{m.group(1)}{m.group(2)}=={pins[m.group(1)]}", text)


def note(*, old_sha: str, new_sha: str, version: str, pins: dict[str, str], entry: str) -> str:
    compare = f"https://github.com/airmang/python-hwpx-automation/compare/{old_sha}...{new_sha}"
    return "\n".join([
        "The Hermes plugin catalogue still pins an older bundle than `plugins-dist` carries.",
        "Hermes users get the newer bundle only after a pull request to NousResearch/hermes-agent",
        "moves the pin and a Hermes maintainer merges it (catalogue rules 2 to 4).",
        "",
        f"- published pin: `{old_sha}`",
        f"- bundle to pin: `{new_sha}` (hwpx-plugin {version}, python-hwpx {pins['python-hwpx']},"
        f" python-hwpx-automation {pins['python-hwpx-automation']})",
        f"- commit range for the reviewers: {compare}",
        "",
        "What to do:",
        "",
        f"1. In a fork of NousResearch/hermes-agent replace `{ENTRY_PATH}` with the file below.",
        "2. Run `hermes plugins validate` on it, and check that the tool count in `description` still"
        " matches what Hermes registers.",
        "3. Open the pull request (title `plugin-catalog: bump hwpx-plugin to " + version + "`) and"
        " paste the commit range above.",
        "4. Close this issue when it is merged.",
        "",
        "```yaml",
        entry.rstrip("\n"),
        "```",
        "",
    ])


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True,
                          encoding="utf-8", check=True).stdout


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--entry", type=Path, required=True, help=f"the published entry ({ENTRY_URL})")
    parser.add_argument("--dist-ref", default="origin/plugins-dist", help="git ref of the exported bundles")
    parser.add_argument("--out", type=Path, help="where to write the entry to submit")
    parser.add_argument("--note", type=Path, help="where to write the note for the issue")
    args = parser.parse_args(argv)

    entry = args.entry.read_text(encoding="utf-8")
    old_sha = published_sha(entry)
    new_sha = _git("log", "-1", "--format=%H", args.dist_ref, "--", BUNDLE).strip()
    if not new_sha:
        raise EntryError(f"{args.dist_ref} carries no {BUNDLE}")
    stale = new_sha != old_sha
    result = {"stale": str(stale).lower(), "publishedSha": old_sha, "bundleSha": new_sha}
    if stale:
        version = json.loads(_git("show", f"{new_sha}:{BUNDLE}/plugin.json"))["version"]
        pins = read_pins(_git("show", f"{new_sha}:{BUNDLE}/server/pyproject.toml"))
        text = updated_entry(entry, sha=new_sha, version=version, pins=pins)
        result.update(version=version, core=pins["python-hwpx"], automation=pins["python-hwpx-automation"])
        if args.out:
            args.out.write_text(text, encoding="utf-8", newline="\n")
        if args.note:
            args.note.write_text(
                note(old_sha=old_sha, new_sha=new_sha, version=version, pins=pins, entry=text),
                encoding="utf-8", newline="\n",
            )
    print(json.dumps(result, ensure_ascii=False))
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as handle:
            handle.write(f"stale={result['stale']}\n")
            handle.write(f"version={result.get('version', '')}\n")
            handle.write(f"sha={new_sha}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
