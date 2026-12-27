# SPDX-License-Identifier: Apache-2.0
"""The remote text checks of the ChatGPT directory plugin.

Two read-only tools over a short pasted text. There is no tool that takes a file, a path or a URL:
documents are handled by the plugin's skill inside ChatGPT's code environment. Nothing a caller sends is
stored or logged.

    PUBLIC_HOST=hwpx.example.org python app.py

``PUBLIC_HOST`` is the host name requests carry (the MCP endpoint is ``https://<PUBLIC_HOST>/mcp``). Behind a
proxy that rewrites it, such as Firebase Hosting in front of Cloud Run, name both, separated by commas.
``OPENAI_APPS_CHALLENGE`` the token the OpenAI portal shows for domain verification, ``PORT`` the port.
"""

from __future__ import annotations

import os
import warnings
from typing import Annotated, Any

from hwpx_automation.markdown import from_markdown
from hwpx_automation.number_check import check_numbers
from hwpx_automation.office.compliance.official_lint import (
    inspect_official_document_style,
)
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

MAX_CHARS = 2000
# 2,000 characters of Korean are 6 KB of UTF-8, or 12 KB when the client escapes them in JSON.
MAX_BODY_BYTES = 64 * 1024

READ_ONLY = ToolAnnotations(
    readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
)
Excerpt = Annotated[
    str,
    Field(min_length=1, max_length=MAX_CHARS, description="Public excerpt as plain text or Markdown, up to 2,000 characters."),
]

INSTRUCTIONS = (
    "Checks for short public Korean text. Send only the excerpt to be checked, never a file, personal data or "
    "confidential text. To read, edit or create .hwpx/.hwp files use the plugin's skill, not these tools."
)


def official_notation(text: str) -> dict[str, Any]:
    lines = [(number, line) for number, line in enumerate(text.splitlines(), 1) if line.strip()]
    report = inspect_official_document_style([line for _, line in lines])
    findings = [
        {
            "line": lines[item["paragraph_index"]][0],
            "rule": item["rule"],
            "message": item["message"],
            "suggestion": item["suggestion"],
        }
        for item in report["violations"]
        if item["rule"] != "end-marker"  # an excerpt need not hold the document's closing "끝."
    ]
    findings.sort(key=lambda item: item["line"])
    return {"linesChecked": len(lines), "findings": findings}


def number_totals(text: str) -> dict[str, Any]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # the warning text quotes what the caller sent
        report = check_numbers(from_markdown(text, style="plain")).to_dict()
    return {
        "status": report["status"],
        "agreeing": report["checked"],
        "findings": [
            {key: item[key] for key in ("code", "message", "stated", "expected")} for item in report["findings"]
        ],
        "notJudged": [item["reason"] for item in report["held"]],
    }


def build_server(*public_hosts: str, port: int = 8000) -> FastMCP:
    """The server. Requests naming a host other than *public_hosts* (or this machine) are refused."""

    hosts = ["127.0.0.1:*", "localhost:*", *public_hosts]
    server = FastMCP(
        "python-hwpx",
        instructions=INSTRUCTIONS,
        host="0.0.0.0" if public_hosts else "127.0.0.1",
        port=port,
        stateless_http=True,
        json_response=True,
        max_request_body_size=MAX_BODY_BYTES,
        log_level="WARNING",
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=hosts,
            allowed_origins=["https://chatgpt.com", "https://platform.openai.com"],
        ),
    )

    @server.tool(title="Check Korean official-document notation", annotations=READ_ONLY)
    def check_official_notation(text: Excerpt) -> dict[str, Any]:
        """Check a short public Korean excerpt against administrative writing conventions: dates (2026. 7. 18.),
        thousands separators in won amounts, item-marker order, attachment lines and spacing before colons.
        Returns the line, rule and suggestion of each finding. No findings means only that these rules found
        nothing. Does not check spelling and does not read files."""

        return official_notation(text)

    @server.tool(title="Check totals and percentages", annotations=READ_ONLY)
    def check_totals(text: Excerpt) -> dict[str, Any]:
        """Recalculate total and subtotal rows (합계, 소계, 총계) of Markdown tables, and percentages written like
        '20명 중 15명(75%)', in a short public Korean excerpt. Returns stated and expected values, and what could
        not be judged. Does not evaluate free-form formulas such as 'A × B = C' and does not read files."""

        return number_totals(text)

    @server.custom_route("/healthz", methods=["GET"])
    async def healthz(_: Request) -> Response:
        return PlainTextResponse("ok")

    @server.custom_route("/.well-known/openai-apps-challenge", methods=["GET"])
    async def challenge(_: Request) -> Response:
        token = os.environ.get("OPENAI_APPS_CHALLENGE", "").strip()
        return PlainTextResponse(token) if token else PlainTextResponse("not set", status_code=404)

    return server


def main() -> None:
    import uvicorn

    hosts = [name.strip() for name in os.environ.get("PUBLIC_HOST", "").split(",") if name.strip()]
    server = build_server(*hosts, port=int(os.environ.get("PORT", "8000")))
    uvicorn.run(
        server.streamable_http_app(),
        host=server.settings.host,
        port=server.settings.port,
        access_log=False,  # no record of who called or when
        log_level="warning",
    )


if __name__ == "__main__":
    main()
