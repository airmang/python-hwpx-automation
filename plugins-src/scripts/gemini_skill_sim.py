#!/usr/bin/env python3
"""Gate: run the built Gemini skill the way a Gemini task does.

A Gemini task runs plain Python scripts on a Linux machine that has lxml and pydantic, with no
python-hwpx and no internet access for skill scripts. Every W1-W5 case of the ChatGPT simulation
runs as its own script against documents saved by Hancom Office (python-hwpx ``tests/fixtures``).

    python3 scripts/gemini_skill_sim.py --fixtures ../../python-hwpx/tests/fixtures --python <venv python>

``--python`` names an interpreter with only lxml and pydantic installed.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import chatgpt_sandbox_sim as chatgpt  # noqa: E402  (shared cases and block helpers)

SKILL = ROOT / "dist" / "hwpx-gemini-skill"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fixtures", required=True, type=Path)
    parser.add_argument("--python", required=True)
    args = parser.parse_args()

    blocks = chatgpt.workflow_blocks((SKILL / "references" / "workflows.md").read_text(encoding="utf-8"))
    header = f"import sys; sys.path.insert(0, {json.dumps(str(SKILL / 'scripts'))})\nfrom start import AUTOMATION, WORK_DIR\n"
    env = {key: value for key, value in os.environ.items() if key not in ("PYTHONPATH", "VIRTUAL_ENV", "HWPX_AUTOMATION_WORKSPACE_ROOTS")}
    env.update(PYTHONNOUSERSITE="1", PIP_INDEX_URL=chatgpt.BLOCKED_INDEX)
    work = Path(tempfile.mkdtemp(prefix="hwpx-gemini-sim-"))
    env["TMPDIR"] = str(work)  # a fresh engine folder: the first case writes it, the others race for it

    def run_case(case: tuple) -> tuple[str, bool, str]:
        case_id, block, fixture, overrides, expected, reason = case
        folder = work / case_id
        folder.mkdir()
        params = {**overrides, "out": str(folder / "output.hwpx")}
        if fixture:
            params["src"] = str(folder / Path(fixture).name)
            shutil.copyfile(args.fixtures / fixture, params["src"])
        script = folder / "task.py"
        script.write_text(header + chatgpt.inject_overrides(blocks[block], params), encoding="utf-8")
        proc = subprocess.run([args.python, str(script)], cwd=folder, env=env, capture_output=True, text=True, timeout=300)
        saved = (folder / "output.hwpx").exists()
        if expected == "ok":
            passed = proc.returncode == 0 and saved == (block != "W1")
        else:
            passed = proc.returncode != 0 and not saved and "Traceback" not in proc.stderr and reason in proc.stderr
        return case_id, passed and not list(folder.glob("*.checking.*")), proc.stderr[-600:]

    try:
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(run_case, chatgpt.CASES))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    for case_id, passed, stderr in results:
        print(f"[{'PASS' if passed else 'FAIL'}] {case_id}" + ("" if passed else f"\n{stderr}"))
    failed = [case_id for case_id, passed, _ in results if not passed]
    print(f"{'FAILED' if failed or not results else 'OK'}: {len(results) - len(failed)}/{len(results)} cases")
    return 1 if failed or not results else 0


if __name__ == "__main__":
    raise SystemExit(main())
