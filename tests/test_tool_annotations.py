# SPDX-License-Identifier: Apache-2.0
"""MCP ``tools/list`` publishes the standard read-only hint (python-hwpx#833).

The hint is derived from the same ``mutates`` flag that puts a tool behind the
process-wide write lock, so a client that skips confirmation for read-only
tools never skips it for a tool that can write a file.
"""
from __future__ import annotations

import asyncio

import hwpx_automation.server as server
from hwpx_automation.fastmcp_adapter import snapshot_runtime_tools, tool_annotations
from hwpx_automation.tool_contract import TOOL_SPECS, contract_payload


def _listed() -> dict[str, object]:
    tools = asyncio.run(server.mcp.list_tools())
    return {tool.name: tool.annotations for tool in tools}


def test_every_listed_tool_carries_read_only_hint_matching_mutates() -> None:
    specs = {spec.name: spec for spec in TOOL_SPECS}
    listed = _listed()
    assert listed, "no tools listed"
    for name, annotations in listed.items():
        assert annotations is not None, name
        assert annotations.readOnlyHint is (not specs[name].mutates), name
        # Only the read-only hint is claimed; the other hints keep MCP defaults.
        assert annotations.model_dump(exclude_none=True) == {
            "readOnlyHint": not specs[name].mutates
        }, name


def test_writers_are_never_read_only() -> None:
    listed = _listed()
    writers = [spec.name for spec in TOOL_SPECS if spec.mutates and spec.name in listed]
    assert writers
    for name in writers:
        assert listed[name].readOnlyHint is False, name


def test_live_annotations_follow_the_frozen_contract_mutates_flag() -> None:
    live = snapshot_runtime_tools(server.mcp)
    contract = {tool["name"]: tool for tool in contract_payload()["tools"]}
    for name, snapshot in live.items():
        # The frozen contract carries ``mutates``; the hint is derived from it,
        # so the contract hash does not move when the hint is published.
        assert "annotations" not in contract[name], name
        assert snapshot.annotations == {"readOnlyHint": not contract[name]["mutates"]}, name
        assert snapshot.annotations == tool_annotations(snapshot.meta), name


def test_metadata_without_mutation_flag_publishes_no_annotations() -> None:
    assert tool_annotations({}) is None
    assert tool_annotations({"hwpxMutates": True}) == {"readOnlyHint": False}
    assert tool_annotations({"hwpxMutates": False}) == {"readOnlyHint": True}
