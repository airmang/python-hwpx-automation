"""Backend route of hwpx-plugin's Hermes Desktop half: one HWPX file in, its layout preview HTML out.

The conversion runs in the plugin's own locked runtime (the environment the hwpx MCP server
installed from server/uv.lock), as a child process, so nothing from python-hwpx is imported
into the Hermes process. This route installs nothing and makes no network call: until the
MCP server has started once there is no runtime, and the route says so.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile

router = APIRouter()

MAX_INPUT_BYTES = 32 * 1024 * 1024
MAX_HTML_BYTES = 32 * 1024 * 1024
TIMEOUT_SECONDS = 60

# The page is shown in a sandboxed frame. This policy is the second lock: no script,
# no network, only the inline styles and embedded images the preview is made of.
_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:"

_CONVERT = r"""
import re, sys
from hwpx_automation.preview import render_layout_preview

data = open(sys.argv[1], "rb").read()
html = render_layout_preview(data, mode="pages", title=sys.argv[2]).html
html = re.sub(r"<script\b.*?</script\s*>", "", html, flags=re.S | re.I)
meta = '<meta http-equiv="Content-Security-Policy" content="%s">' % sys.argv[3]
html, found = re.subn(r"<head[^>]*>", lambda m: m.group(0) + meta, html, count=1, flags=re.I)
sys.stdout.buffer.write((html if found else meta + html).encode("utf-8"))
"""


def _hermes_home() -> Path:
    try:
        from hermes_constants import get_hermes_home
        return Path(get_hermes_home())
    except ImportError:  # <home>/plugins/hwpx-plugin/dashboard/plugin_api.py
        return Path(__file__).resolve().parents[3]


def _runtime_python() -> Path | None:
    """The interpreter of the runtime the hwpx MCP server installed (mcp.json: ${PLUGIN_DATA}/runtime)."""
    tail = ("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")
    for data in sorted((_hermes_home() / "plugin-data").glob("agent-plugin-hwpx-plugin-*")):
        python = data.joinpath("runtime", *tail)
        if python.is_file():
            return python
    return None


def _convert(data: bytes, title: str) -> str:
    python = _runtime_python()
    if python is None:
        raise HTTPException(409, "The hwpx runtime is not installed yet. It installs when the hwpx tools first start.")
    with tempfile.TemporaryDirectory(prefix="hwpx-preview-") as folder:
        source = Path(folder) / "document.hwpx"
        source.write_bytes(data)
        try:
            done = subprocess.run(
                [str(python), "-I", "-X", "utf8", "-c", _CONVERT, str(source), title, _CSP],
                capture_output=True, timeout=TIMEOUT_SECONDS, cwd=folder,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            raise HTTPException(504, "The preview took too long.") from None
    if done.returncode != 0:
        print(done.stderr.decode("utf-8", "replace")[-2000:], file=sys.stderr)
        raise HTTPException(422, "This document could not be previewed.")
    if len(done.stdout) > MAX_HTML_BYTES:
        raise HTTPException(413, "The preview is too large to show.")
    return done.stdout.decode("utf-8")


@router.post("/preview")
async def preview(file: UploadFile = File(...)) -> dict[str, str]:
    data = await file.read(MAX_INPUT_BYTES + 1)
    if len(data) > MAX_INPUT_BYTES:
        raise HTTPException(413, "The document is too large to preview.")
    title = Path(file.filename or "document.hwpx").name
    return {"html": await asyncio.to_thread(_convert, data, title)}
