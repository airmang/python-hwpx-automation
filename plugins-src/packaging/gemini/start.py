"""Make the python-hwpx engine that ships with this skill importable. No install, no network.

The Gemini app takes at most 100 files per skill, so the engine's source files travel as
readable text inside ``engine/*.json``. This module writes them, once, into a folder that only
this user can write to, checks each file against the recorded sha256, and puts that folder first
on ``sys.path``. Every script of a task starts with::

    import sys; sys.path.insert(0, "<skill folder>/scripts")
    from start import AUTOMATION, WORK_DIR
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((SKILL_DIR / "engine" / "manifest.json").read_text(encoding="utf-8"))


def _write_engine(target: Path) -> None:
    files = {}
    for name in MANIFEST["packs"]:
        pack = json.loads((SKILL_DIR / "engine" / name).read_text(encoding="utf-8"))
        files.update({path: text.encode("utf-8") for path, text in pack["text"].items()})
        files.update({path: base64.b64decode(data) for path, data in pack["base64"].items()})
    if set(files) != set(MANIFEST["sha256"]):
        raise SystemExit("스킬의 엔진 파일이 빠져 있다. 스킬을 다시 올려야 한다고 사용자에게 알린다.")
    staging = Path(tempfile.mkdtemp(prefix="hwpx-engine-"))  # mode 0700
    try:
        for path, data in files.items():
            if hashlib.sha256(data).hexdigest() != MANIFEST["sha256"][path]:
                raise SystemExit(f"엔진 파일이 원본과 다르다({path}). 스킬을 다시 올려야 한다고 사용자에게 알린다.")
            out = staging / path
            if not out.resolve().is_relative_to(staging.resolve()):
                raise SystemExit(f"엔진 파일 경로가 올바르지 않다: {path}")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
        try:
            staging.rename(target)
        except OSError:  # another run finished first
            if not target.is_dir():
                raise
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _engine_dir() -> Path:
    uid = os.getuid() if hasattr(os, "getuid") else 0
    target = Path(tempfile.gettempdir()) / f"hwpx-engine-{uid}-{MANIFEST['digest'][:16]}"
    if not target.is_dir():
        _write_engine(target)
    info = target.lstat()
    if hasattr(os, "getuid") and (target.is_symlink() or info.st_uid != uid or info.st_mode & 0o022):
        raise SystemExit(f"{target} 폴더를 다른 사용자가 바꿀 수 있어 쓰지 않는다. 사용자에게 알린다.")
    return target


if sys.version_info < (3, 10):
    raise SystemExit(f"Python {sys.version.split()[0]}은 너무 오래됐다. 엔진은 Python 3.10 이상이 필요하다.")
try:
    import lxml.etree  # noqa: F401
except ImportError:
    raise SystemExit("이 환경에 lxml이 없어 엔진을 쓸 수 없다. 사용자에게 그대로 알리고 멈춘다.") from None

ENGINE = _engine_dir()
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))

import hwpx  # noqa: E402

if hwpx.__version__ != MANIFEST["versions"]["python-hwpx"]:
    raise SystemExit(f"다른 python-hwpx({hwpx.__version__})가 먼저 불러와져 있다. 새 Python에서 다시 실행한다.")
try:
    from hwpx_automation import api  # noqa: E402, F401  (this import is what needs pydantic)

    AUTOMATION, AUTOMATION_NOTE = True, ""
except ImportError as exc:
    AUTOMATION, AUTOMATION_NOTE = False, str(exc)

WORK_DIR = os.getcwd()
# The automation layer only reads and writes inside these folders.
os.environ.setdefault("HWPX_AUTOMATION_WORKSPACE_ROOTS", json.dumps([WORK_DIR]))

if __name__ == "__main__":
    print("준비 완료: python-hwpx", hwpx.__version__, "/ 새 문서 만들기(W5)", "가능" if AUTOMATION else f"불가({AUTOMATION_NOTE})")
    print("작업 폴더:", WORK_DIR)
