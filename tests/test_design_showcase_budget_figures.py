# SPDX-License-Identifier: Apache-2.0
"""The results-report example shows one set of budget totals wherever it quotes them (#326).

This compares the text of the generated document after reopening it. It is a content
check, not a Hancom screen or print check.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from hwpx import HwpxDocument
from hwpx_automation.office.authoring import create_document_from_plan

SHOWCASE = Path(__file__).resolve().parents[1] / "examples" / "design_showcase"


def _build_module():
    spec = importlib.util.spec_from_file_location("design_showcase_build", SHOWCASE / "build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _report_text(report, path) -> str:
    assert create_document_from_plan(report).save(path).ok
    return HwpxDocument.open(path).text.plain()


def _report():
    return json.loads((SHOWCASE / "report.json").read_text(encoding="utf-8"))


def test_default_report_quotes_the_totals_of_its_budget_items(tmp_path):
    build = _build_module()

    text = _report_text(build.fill_budget_figures(_report()), tmp_path / "report.hwpx")

    assert "{budget." not in text
    assert "1,200만 원 중 1,080만 원" in text                       # card note
    assert "총사업비 1,200만 원 중 1,080만 원을 집행하였다. 미집행액 120만 원은" in text
    assert "집행률 90.0%  ·  잔액 120만 원" in text                   # computed by the budget block


def test_changing_one_spent_amount_changes_every_place_that_quotes_the_total(tmp_path):
    build = _build_module()
    report = _report()
    budget = next(block for block in report["blocks"] if block["type"] == "budget")
    assert budget["items"][-1]["spent"] == 2400000
    budget["items"][-1]["spent"] = 2100000

    filled = build.fill_budget_figures(report)
    text = _report_text(filled, tmp_path / "report.hwpx")

    card = next(item for block in filled["blocks"] if block["type"] == "metrics"
                for item in block["items"] if item["label"] == "예산 집행")
    assert (card["value"], card["unit"], card["note"]) == ("87.5", "%", "1,200만 원 중 1,050만 원")
    assert "1,200만 원 중 1,050만 원" in text
    assert "총사업비 1,200만 원 중 1,050만 원을 집행하였다. 미집행액 150만 원은" in text
    assert "집행률 87.5%  ·  잔액 150만 원" in text
    assert text.count("1,050") == 3                                 # card, paragraph, table total
    for stale in ("1,080", "120만 원", "90.0%"):
        assert stale not in text


@pytest.mark.parametrize("spent, rate", [(0, "0"), (3000000, "100")])
def test_rate_is_printed_without_a_trailing_zero(spent, rate):
    build = _build_module()
    plan = {"blocks": [{"type": "budget", "items": [{"planned": 3000000, "spent": spent}]}]}

    assert build.budget_figures(plan)["{budget.rate}"] == rate


def test_with_no_planned_amount_the_card_says_what_the_table_says(tmp_path):
    build = _build_module()
    report = _report()
    budget = next(block for block in report["blocks"] if block["type"] == "budget")
    for item in budget["items"]:
        item["planned"] = item["spent"] = 0

    filled = build.fill_budget_figures(report)
    text = _report_text(filled, tmp_path / "report.hwpx")

    card = next(item for block in filled["blocks"] if block["type"] == "metrics"
                for item in block["items"] if item["label"] == "예산 집행")
    assert (card["value"], card["unit"], card["note"]) == ("산정 제외", "", "0만 원 중 0만 원")
    assert "집행률 산정 제외(계획액 0)  ·  잔액 0만 원" in text       # computed by the budget block
    assert text.count("산정 제외") == 2                              # card and the line under the table
    assert "{budget." not in text and "산정 제외 %" not in text


def test_a_report_that_quotes_spent_amounts_needs_them_on_the_budget_items():
    build = _build_module()
    report = _report()
    budget = next(block for block in report["blocks"] if block["type"] == "budget")
    for item in budget["items"]:
        del item["spent"]

    with pytest.raises(ValueError, match=r"no spent amounts.*\{budget\.left\}.*\{budget\.spent\}"):
        build.fill_budget_figures(report)


def test_a_plan_without_spent_amounts_fills_the_planned_total(tmp_path):
    build = _build_module()
    plan = {"schemaVersion": "hwpx.document_plan.v1", "title": "가상 계획", "design": {}, "blocks": [
        {"type": "paragraph", "text": "총사업비는 {budget.planned}만 원이다."},
        {"type": "budget", "items": [{"label": "가상 항목", "basis": "1식", "planned": 12500000}]},
    ]}

    text = _report_text(build.fill_budget_figures(plan), tmp_path / "plan.hwpx")

    assert "총사업비는 1,250만 원이다." in text
    assert "집행률" not in text


def test_spent_on_only_some_items_is_refused_as_the_budget_block_refuses_it():
    build = _build_module()
    plan = {"blocks": [{"type": "budget", "items": [
        {"planned": 1000000, "spent": 500000}, {"planned": 1000000}]}]}

    with pytest.raises(ValueError, match="every item or on none"):
        build.budget_figures(plan)
