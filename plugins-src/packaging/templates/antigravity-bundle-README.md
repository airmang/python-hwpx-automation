# HWPX Documents

Work with Korean Hangul documents in Antigravity. The plugin reads `.hwpx` (OWPML) and `.hwp` (HWP 5.0) files, edits,
fills in and creates `.hwpx` documents, and checks what it wrote by opening the saved file again. Hancom Office is not
needed. `.hwp` files are read only: an edited `.hwp` comes back as a new `.hwpx` file and the original is left as it
was. The python-hwpx project builds and maintains this plugin. It is not affiliated with Hancom Inc.

한/글 문서(`.hwpx`, `.hwp`)를 읽고, 양식을 채우고, 고치고, 새로 만드는 플러그인입니다. 한/글 프로그램이 없어도 됩니다.

## Before you install

Install [`uv`](https://docs.astral.sh/uv/getting-started/installation/) and make sure it is on your `PATH`. No account,
API key or sign-in is needed.

## Try it

- `이 한글 양식의 빈 칸을 채워 줘. 표 모양과 글꼴은 그대로 두고 빠진 칸도 알려 줘.`
- `이 회의 메모를 공문 보고서 모양의 한/글 문서로 만들어 줘.`
- `Summarize this .hwp file and list the tables it contains.`

## What the plugin contains

- `skills/hwpx/` — the `hwpx` skill: instructions, references, example scripts and small helper scripts.
- `mcp_config.json` — one local MCP server named `hwpx`, over stdio.
- `scripts/hwpx_launch.py` — the launcher that starts that server.
- `server/` — a `pyproject.toml` and `uv.lock` that pin, with hashes, the engine versions this plugin was verified with.

The plugin installs no hooks and changes no Antigravity settings.

## What it runs and downloads

The server runs on your computer only, with your user's permissions, and reads and writes the files you ask it to work
on. When a tool changes an existing file it first keeps a backup copy next to it.

On the first start `uv` downloads `python-hwpx`, `python-hwpx-automation` and their dependencies from the Python
Package Index, and its managed Python 3.12 build if none is installed. The launcher uses the newest release inside the
same major versions as the pair in `server/pyproject.toml`; at most once a day a background job downloads a newer one
for the next start. Two environment variables change that:

- `HWPX_STACK_AUTO_UPDATE=0` turns the background job off.
- `HWPX_STACK_CHANNEL=verified` runs exactly the pair locked in `server/uv.lock`.

The read tools `hwpx_to_markdown`, `hwpx_to_html` and `hwpx_extract_json` accept a `url` and fetch that one `.hwpx`
file (public addresses only by default).

## What it sends

The plugin does not send your documents anywhere and has no telemetry. What the agent reads from a document becomes part
of your Antigravity conversation. The optional Hancom render check sends a document to a render queue only if you
configure one yourself.

Source, issues and full documentation: https://github.com/airmang/python-hwpx-automation
