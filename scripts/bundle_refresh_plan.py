#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Decide whether the exported plugin bundles must be built again.

The Claude bundle pins exact engine versions (the Claude plugin directory
requires it), so it cannot follow PyPI on the user's machine.  This script
compares what the ``plugins-dist`` branch pins with what PyPI serves and names
the automation tag to export from:

* ``stale``  — ``true`` when PyPI serves a newer ``python-hwpx`` or
  ``python-hwpx-automation`` of the pinned major line than the bundle pins;
* ``tag``    — ``v<newest automation>``, the tag ``plugins-dist.yml`` builds
  from.  The export itself moves the core pin to the newest core
  (``plugins-src/scripts/refresh_claude_runtime.py``), so a core-only release
  is picked up by exporting the same automation tag again.

* ``source_ref`` — the commit the current bundle was built from, when it was
  built from the same automation tag; otherwise empty (build from the tag).
  A bundle fix that landed after the tag is exported once by hand with
  ``source_ref``; without this a later core-only release would go back to the
  tag's own ``plugins-src`` and lose the fix.

It publishes nothing.  ``.github/workflows/plugins-dist-refresh.yml`` runs it
and starts the export only when ``stale`` is ``true``.

Usage::

    python scripts/bundle_refresh_plan.py [--dist-ref origin/plugins-dist]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINS_PATH = "claude/hwpx-plugin/server/pyproject.toml"
CORE = "python-hwpx"
AUTOMATION = "python-hwpx-automation"
SOURCE_PATH = "DIST-SOURCE.json"
PYPI_JSON = "https://pypi.org/pypi/{name}/json"
_PIN = re.compile(r'"(python-hwpx(?:-automation)?)(?:\[[^\]]*\])?==([^"]+)"')
_FINAL = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


class PlanError(Exception):
    pass


def read_pins(text: str) -> dict[str, str]:
    pins: dict[str, str] = {}
    for name, version in _PIN.findall(text):
        pins.setdefault(name, version)
    for name in (CORE, AUTOMATION):
        if name not in pins:
            raise PlanError(f"the exported Claude bundle pins no {name} version")
    return pins


def newest_in_major(versions: list[str], pinned: str) -> str:
    """The newest final release of *pinned*'s major line among *versions* (never older than *pinned*)."""

    match = _FINAL.match(pinned)
    if match is None:
        raise PlanError(f"pinned version {pinned!r} is not a plain X.Y.Z version")
    own = tuple(int(part) for part in match.groups())
    candidates = [own]
    for version in versions:
        found = _FINAL.match(version)
        if found is not None and found.group(1) == match.group(1):
            candidates.append(tuple(int(part) for part in found.groups()))
    return ".".join(str(part) for part in max(candidates))


def plan(pins: dict[str, str], served: dict[str, list[str]]) -> dict[str, str]:
    newest = {name: newest_in_major(served[name], pins[name]) for name in (CORE, AUTOMATION)}
    stale = any(newest[name] != pins[name] for name in newest)
    return {
        "stale": str(stale).lower(),
        "tag": f"v{newest[AUTOMATION]}",
        "pinnedCore": pins[CORE],
        "pinnedAutomation": pins[AUTOMATION],
        "newestCore": newest[CORE],
        "newestAutomation": newest[AUTOMATION],
    }


def source_ref(dist_source: str, tag: str) -> str:
    """The commit recorded in DIST-SOURCE.json when that export was made from *tag*, else ``""``."""

    try:
        record = json.loads(dist_source)
    except ValueError:
        return ""
    if not isinstance(record, dict) or record.get("tag") != tag:
        return ""
    source = record.get("source")
    return source if isinstance(source, str) and re.fullmatch(r"[0-9a-f]{40}", source) else ""


def _show(ref: str, path: str, *, check: bool) -> str:
    return subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{ref}:{path}"],
        capture_output=True, text=True, encoding="utf-8", check=check,
    ).stdout


def pypi_releases(name: str) -> list[str]:
    with urllib.request.urlopen(PYPI_JSON.format(name=name), timeout=60) as response:
        data = json.load(response)
    return [
        version
        for version, files in data["releases"].items()
        if files and not all(file.get("yanked") for file in files)
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--dist-ref", default="origin/plugins-dist", help="git ref of the exported bundles")
    args = parser.parse_args(argv)
    text = _show(args.dist_ref, PINS_PATH, check=True)
    result = plan(read_pins(text), {name: pypi_releases(name) for name in (CORE, AUTOMATION)})
    result["source_ref"] = source_ref(_show(args.dist_ref, SOURCE_PATH, check=False), result["tag"])
    print(json.dumps(result, ensure_ascii=False))
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as handle:
            for key in ("stale", "tag", "source_ref"):
                handle.write(f"{key}={result[key]}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
