# SPDX-License-Identifier: Apache-2.0
"""The MCP contract resources are the ones the installed python-hwpx can give (#408)."""

from __future__ import annotations

import asyncio

import hwpx.capabilities as core
import hwpx.experimental
import pytest

from hwpx_automation import resources

API_INDEX = "hwpx://contract/api-index"
EARLIER_URIS = {
    "hwpx://contract/support-matrix",
    "hwpx://contract/recipes-traversal",
    "hwpx://contract/mutation-semantics",
    "hwpx://contract/known-traps",
    "hwpx://schemas/edit-plan-v1",
    "hwpx://schemas/plan-report-v1",
    "hwpx://schemas/mutation-report-v1",
    "hwpx://schemas/capabilities-v1",
    "hwpx://contract/tools",
}


def _server() -> object:
    fastmcp = pytest.importorskip("mcp.server.fastmcp")
    mcp = fastmcp.FastMCP("t")
    resources.register_canonical_resources(mcp)
    return mcp


def _listed(mcp: object) -> set[str]:
    return {str(item.uri) for item in asyncio.run(mcp.list_resources())}  # type: ignore[attr-defined]


def test_every_listed_resource_reads_and_the_index_is_the_installed_one() -> None:
    if "api-index" not in core.describe_capabilities()["contractDocuments"]:
        pytest.skip("installed python-hwpx has no api-index")
    mcp = _server()
    assert _listed(mcp) == EARLIER_URIS | {API_INDEX}
    for uri in _listed(mcp):
        assert list(asyncio.run(mcp.read_resource(uri)))[0].content  # type: ignore[attr-defined]
    read = list(asyncio.run(mcp.read_resource(API_INDEX)))[0]  # type: ignore[attr-defined]
    assert read.content == core.contract_document("api-index")


def test_a_core_without_the_index_is_not_advertised_as_having_it(monkeypatch: pytest.MonkeyPatch) -> None:
    told = core.describe_capabilities()
    told["contractDocuments"] = [name for name in told["contractDocuments"] if name != "api-index"]
    monkeypatch.setattr(hwpx.experimental, "describe_capabilities", lambda: told)
    assert _listed(_server()) == EARLIER_URIS


def test_no_document_is_loaded_to_list_the_resources(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(name: str) -> str:
        raise AssertionError(name)

    monkeypatch.setattr(core, "contract_document", refuse)
    assert EARLIER_URIS <= {spec.uri for spec in resources.available_resources()}
