#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Generate editable report examples and the same-content style catalog.

Run from the repository root:
    python examples/design_showcase/build.py --out out/design_showcase
The institution, dates, outcomes and money are fictional examples.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from dataclasses import asdict
from decimal import Decimal
import hashlib
from importlib.metadata import version
import json
from pathlib import Path

from hwpx import HwpxDocument
from hwpx_automation.office.authoring import create_document_from_plan
from hwpx_automation.office.authoring.report_design import design_catalog

HERE = Path(__file__).resolve().parent


def _load(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def _amount(value):
    """A figure as the budget table prints it: 1,080 or 87.5."""
    return f"{value:,f}".rstrip("0").rstrip(".") if value % 1 else f"{value:,.0f}"


NEEDS_SPENT = ("{budget.spent}", "{budget.left}", "{budget.rate}", "{budget.rate_unit}")


def budget_figures(plan):
    """The totals of the plan's budget block, in 만 원 and %, as the strings the table shows.

    The marks in NEEDS_SPENT are present only when the items carry ``spent``; a budget block
    without it has no spent column and no rate line. With a planned total of 0 the table prints
    "산정 제외" for the rate, so ``{budget.rate}`` is that and ``{budget.rate_unit}`` is empty.
    """
    items = next(block for block in plan["blocks"] if block["type"] == "budget")["items"]
    given = ["spent" in item for item in items]
    if any(given) and not all(given):
        raise ValueError("budget.spent must be present on every item or on none")
    planned = sum(Decimal(str(item["planned"])) for item in items)
    figures = {"{budget.planned}": _amount(planned / 10000)}
    if all(given):
        spent = sum(Decimal(str(item["spent"])) for item in items)
        rate = _amount((spent / planned * 100).quantize(Decimal("0.1"))) if planned else "산정 제외"
        figures.update({"{budget.spent}": _amount(spent / 10000),
                        "{budget.left}": _amount((planned - spent) / 10000),
                        "{budget.rate}": rate, "{budget.rate_unit}": "%" if planned else ""})
    return figures


def fill_budget_figures(plan):
    """Replace the {budget.*} marks in the plan's text with the totals of its budget items.

    The budget table and the line under it are computed from budget.items. The card and the
    paragraph that quote the same totals are plain text, so they carry marks and are filled
    from the same items here: changing one item changes every place that shows the total.
    Text that quotes the spent amount, the balance or the rate needs ``spent`` on the items;
    without it this raises ValueError and names the marks to remove.
    """
    figures = budget_figures(plan)
    missing = set()

    def fill(value):
        if isinstance(value, str):
            missing.update(mark for mark in NEEDS_SPENT if mark not in figures and mark in value)
            for mark, figure in figures.items():
                value = value.replace(mark, figure)
            return value
        if isinstance(value, list):
            return [fill(item) for item in value]
        if isinstance(value, dict):
            return {key: fill(item) for key, item in value.items()}
        return value

    filled = fill(plan)
    if missing:
        raise ValueError(
            "budget.items has no spent amounts, but the text quotes "
            f"{', '.join(sorted(missing))}. Give every budget item a spent amount, "
            "or remove the card and sentences that quote it.")
    return filled


def _save(plan, path):
    doc = create_document_from_plan(plan)
    result = doc.save(path)
    check = HwpxDocument.open(path).validate()
    if not result.ok or not check.ok:
        raise RuntimeError(f"Failed to save/validate {path.name}: {check.issues}")
    return {
        "file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "design": plan["design"], "save_ok": result.ok,
        "reopened": True, "validation_errors": len(check.errors),
        "validation_warnings": len(check.warnings),
        "issues": [asdict(issue) for issue in check.issues],
    }


def build(out, *, catalog=True):
    out.mkdir(parents=True, exist_ok=True)
    plan, report = _load("plan.json"), fill_budget_figures(_load("report.json"))
    records = [_save(plan, out / "annual_plan.hwpx"),
               _save(report, out / "results_report.hwpx")]
    # Identical content makes the two layouts, palettes and font packs comparable.
    baseline = deepcopy(plan)
    baseline["title"] = "교무문서 표준화 추진계획"
    baseline["subtitle"] = "공통 서식 정비와 작성·검토·보관 기준 수립"
    baseline["blocks"] = []
    for block in plan["blocks"]:
        if block["type"] == "page_break":
            break
        baseline["blocks"].append(deepcopy(block))
    for layout in ("standard", "brief"):
        variant = deepcopy(baseline)
        variant["design"]["layout"] = layout
        records.append(_save(variant, out / f"baseline_{layout}.hwpx"))
    if catalog:
        for palette in ("ink_blue", "teal", "mono"):
            variant = deepcopy(baseline)
            variant["design"]["palette"] = palette
            records.append(_save(variant, out / f"palette_{palette}.hwpx"))
        for fonts in ("hancom_serif", "hancom_sans"):
            variant = deepcopy(baseline)
            variant["design"]["font_pack"] = fonts
            records.append(_save(variant, out / f"fonts_{fonts}.hwpx"))
    receipt = {
        "python_hwpx": version("python-hwpx"),
        "automation": version("python-hwpx-automation"),
        "automation_status": "working tree with design preset changes; not a published release",
        "fictional_data": True, "hancom_verified": False,
        "verification": "Save, reopen, structural validation. Visual rendering is separate.",
        "catalog": design_catalog(), "documents": records,
    }
    (out / "build.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("out/design_showcase"))
    parser.add_argument("--no-catalog", action="store_true")
    args = parser.parse_args()
    receipt = build(args.out, catalog=not args.no_catalog)
    print(json.dumps({"output": str(args.out), "documents": len(receipt["documents"]),
                      "core": receipt["python_hwpx"], "automation": receipt["automation"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
