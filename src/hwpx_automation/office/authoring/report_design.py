# SPDX-License-Identifier: Apache-2.0
"""Design choices and input contract for explicitly designed document plans.

Content remains in the document plan. These choices select a layout, a colour
palette and a font pairing independently; they never install or embed fonts.
Plans without ``design`` continue through the existing authoring routes.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import Decimal
import math
import re
from typing import Annotated, Any, Literal, Mapping, Sequence, Union
import unicodedata

from pydantic import (
    BaseModel, ConfigDict, Field, StrictFloat, StrictInt, StringConstraints,
    TypeAdapter, ValidationError, model_validator,
)

DESIGN_LAYOUTS = ("standard", "brief")
DESIGN_PALETTES = ("ink_blue", "teal", "mono")
DESIGN_FONT_PACKS = ("hancom_serif", "hancom_sans")


@dataclass(frozen=True, slots=True)
class Palette:
    primary: str
    accent: str
    text: str
    muted: str
    line: str
    surface: str
    series: tuple[str, str, str]


@dataclass(frozen=True, slots=True)
class FontPack:
    title: str
    body: str
    table: str
    numbers: str
    caption: str


_PALETTES = {
    "ink_blue": Palette("#17365D", "#2F6D9C", "#263544", "#617181", "#D5DEE7", "#F0F4F8",
                        ("#2F6D9C", "#8CB1D1", "#C8D8E7")),
    "teal": Palette("#164D48", "#2D7064", "#203735", "#536460", "#CAD6D1", "#EEF5F2",
                    ("#2D7064", "#7EB3A3", "#C5E1D7")),
    "mono": Palette("#242B31", "#4E5963", "#222A31", "#68737C", "#D4DADF", "#F2F4F5",
                    ("#414B53", "#84919A", "#BCC5CB")),
}
_FONT_PACKS = {
    "hancom_serif": FontPack("함초롬돋움", "함초롬바탕", "함초롬돋움", "함초롬돋움", "함초롬돋움"),
    "hancom_sans": FontPack("함초롬돋움", "함초롬돋움", "함초롬돋움", "함초롬돋움", "함초롬돋움"),
}


class DesignOptionsError(ValueError):
    """A caller supplied an unknown design choice, before document creation."""

    def __init__(self, message: str, *, path: str = "design") -> None:
        super().__init__(message)
        self.path = path


def _choice(value: Any, choices: tuple[str, ...], *, path: str) -> str:
    if not isinstance(value, str) or value not in choices:
        raise DesignOptionsError(f"{path} must be one of {', '.join(choices)}; got {value!r}", path=path)
    return value


@dataclass(frozen=True, slots=True)
class DesignOptions:
    """Independent named choices for a designed report; all are explicit in receipts."""

    layout: Literal["standard", "brief"] = "standard"
    palette: Literal["ink_blue", "teal", "mono"] = "ink_blue"
    font_pack: Literal["hancom_serif", "hancom_sans"] = "hancom_serif"

    def __post_init__(self) -> None:
        _choice(self.layout, DESIGN_LAYOUTS, path="design.layout")
        _choice(self.palette, DESIGN_PALETTES, path="design.palette")
        _choice(self.font_pack, DESIGN_FONT_PACKS, path="design.font_pack")

    def to_dict(self) -> dict[str, str]:
        return {"layout": self.layout, "palette": self.palette, "font_pack": self.font_pack}


def resolve_design_options(value: Any) -> DesignOptions:
    if isinstance(value, DesignOptions):
        return value
    if not isinstance(value, Mapping):
        raise DesignOptionsError("design must be an object with layout, palette and font_pack choices")
    unknown = set(value) - {"layout", "palette", "font_pack"}
    if unknown:
        key = sorted(unknown, key=str)[0]
        raise DesignOptionsError(f"unknown design option {key!r}", path=f"design.{key}")
    return DesignOptions(**dict(value))


def get_palette(name: str) -> Palette:
    return _PALETTES[_choice(name, DESIGN_PALETTES, path="design.palette")]


def get_font_pack(name: str) -> FontPack:
    return _FONT_PACKS[_choice(name, DESIGN_FONT_PACKS, path="design.font_pack")]


def design_catalog() -> dict[str, Any]:
    """Return detached catalog data, including the font names a viewer will need."""
    return {
        "layouts": list(DESIGN_LAYOUTS),
        "palettes": {name: asdict(value) for name, value in _PALETTES.items()},
        "font_packs": {name: asdict(value) for name, value in _FONT_PACKS.items()},
        "defaults": DesignOptions().to_dict(),
    }


def design_options_schema() -> dict[str, Any]:
    return {
        "type": "object", "additionalProperties": False,
        "description": (
            "Opt in to native designed reports. Font packs name fonts; they do not embed them. "
            "Block text accepts the v1 computed fields such as {{ commas(3000) }}. A designed report "
            "has no 결문: gyeolmun, and a document_type that selects the 공문 or 가정통신문 form, "
            "are refused; omit design to write those documents."
        ),
        "properties": {
            "layout": {"type": "string", "enum": list(DESIGN_LAYOUTS), "default": "standard"},
            "palette": {"type": "string", "enum": list(DESIGN_PALETTES), "default": "ink_blue"},
            "font_pack": {"type": "string", "enum": list(DESIGN_FONT_PACKS), "default": "hancom_serif"},
        },
    }


# Shared input models produce both runtime validation and the exported JSON
# schema. Numeric values remain numbers; bool, NaN and infinity are not data.
Number = Union[StrictInt, Annotated[StrictFloat, Field(allow_inf_nan=False)]]
# Constraints belong on each numeric branch: wrapping a union with ge/gt
# validates at runtime but Pydantic emits non-standard "ge"/"gt" schema keys.
NonNegative = Union[Annotated[StrictInt, Field(ge=0)],
                    Annotated[StrictFloat, Field(ge=0, allow_inf_nan=False)]]
Positive = Union[Annotated[StrictInt, Field(gt=0)],
                 Annotated[StrictFloat, Field(gt=0, allow_inf_nan=False)]]
ColumnWidth = Union[Annotated[StrictInt, Field(ge=12)],
                    Annotated[StrictFloat, Field(ge=12, allow_inf_nan=False)]]
Month = Annotated[StrictInt, Field(ge=1, le=12)]
Text24 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=24)]
Text32 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
Text80 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class _DesignModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _DesignHeading(_DesignModel):
    type: Literal["heading"]
    text: Text80
    level: Annotated[StrictInt, Field(ge=1, le=2)] = 1


class _DesignParagraph(_DesignModel):
    type: Literal["paragraph"]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    role: Literal["body", "caption"] = "body"


class _DesignBullets(_DesignModel):
    type: Literal["bullets"]
    items: Annotated[list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]],
                     Field(min_length=1, max_length=20)]


class _DesignTable(_DesignModel):
    type: Literal["table"]
    header: Annotated[list[Text80], Field(min_length=1, max_length=6)]
    rows: Annotated[list[list[Union[Annotated[str, Field(max_length=300)], Number]]],
                    Field(min_length=1, max_length=20)]
    widths_mm: Annotated[list[ColumnWidth], Field(min_length=1, max_length=6)] | Literal["auto"] | None = None

    @model_validator(mode="after")
    def _rectangular(self) -> "_DesignTable":
        if any(len(row) != len(self.header) for row in self.rows):
            raise ValueError("each table row must have the same number of cells as header")
        if isinstance(self.widths_mm, list):
            if len(self.widths_mm) != len(self.header):
                raise ValueError("widths_mm must have one width per header column")
            if any(width < 12 for width in self.widths_mm) or sum(self.widths_mm) > 170.01:
                raise ValueError("widths_mm must be at least 12 mm per column and total at most 170 mm")
        return self


class _DesignPageBreak(_DesignModel):
    type: Literal["page_break"]


class _DesignSummary(_DesignModel):
    type: Literal["summary"]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]
    title: Text80 | None = None


class _DesignMetric(_DesignModel):
    label: Text24
    value: Union[Text24, Number]
    unit: Annotated[str, Field(max_length=8)] = ""
    note: Annotated[str, Field(max_length=80)] = ""


class _DesignMetrics(_DesignModel):
    type: Literal["metrics"]
    items: Annotated[list[_DesignMetric], Field(min_length=1, max_length=4)]


class _DesignStep(_DesignModel):
    label: Text32
    detail: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]


class _DesignSteps(_DesignModel):
    type: Literal["steps"]
    items: Annotated[list[_DesignStep], Field(min_length=1, max_length=4)]


class _DesignGanttRow(_DesignModel):
    label: Text32
    start: Month
    end: Month
    checkpoints: Annotated[list[Month], Field(max_length=12)] = Field(default_factory=list)
    group: Annotated[StrictInt, Field(ge=0, le=2)] = 0

    @model_validator(mode="after")
    def _period(self) -> "_DesignGanttRow":
        if self.start > self.end:
            raise ValueError("start must not be later than end")
        if any(month < self.start or month > self.end for month in self.checkpoints):
            raise ValueError("checkpoints must be within start..end")
        if len(self.checkpoints) != len(set(self.checkpoints)):
            raise ValueError("checkpoints must not repeat the same month")
        return self


class _DesignGantt(_DesignModel):
    type: Literal["gantt"]
    rows: Annotated[list[_DesignGanttRow], Field(min_length=1, max_length=10)]
    year: Annotated[StrictInt, Field(ge=1, le=9999)]
    title: Text80 | None = None


class _DesignBudgetItem(_DesignModel):
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    basis: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    planned: NonNegative
    spent: NonNegative = 0


class _DesignBudget(_DesignModel):
    type: Literal["budget"]
    items: Annotated[list[_DesignBudgetItem], Field(min_length=1, max_length=12)]
    title: Text80 | None = None

    @model_validator(mode="after")
    def _consistent_spending(self) -> "_DesignBudget":
        given = ["spent" in item.model_fields_set for item in self.items]
        if any(given) and not all(given):
            raise ValueError("spent must be provided for every budget item, or omitted for all items")
        return self


class _DesignComparisonItem(_DesignModel):
    label: Text32
    target: Positive
    actual: NonNegative


class _DesignComparison(_DesignModel):
    type: Literal["comparison"]
    items: Annotated[list[_DesignComparisonItem], Field(min_length=1, max_length=6)]
    unit: Annotated[str, Field(max_length=12)]
    title: Text80 | None = None
    target_label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12)] = "목표"
    actual_label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12)] = "실적"


_Block = Annotated[Union[
    _DesignHeading, _DesignParagraph, _DesignBullets, _DesignTable, _DesignPageBreak,
    _DesignSummary, _DesignMetrics, _DesignSteps, _DesignGantt, _DesignBudget, _DesignComparison,
], Field(discriminator="type")]
_BLOCK_ADAPTER = TypeAdapter(_Block)
_BLOCK_LIST_ADAPTER = TypeAdapter(list[_Block])
DESIGN_BLOCK_TYPES = (
    "heading", "paragraph", "bullets", "table", "page_break", "summary", "metrics", "steps",
    "gantt", "budget", "comparison",
)


@dataclass(frozen=True, slots=True)
class DesignProblem:
    code: str
    path: str
    message: str
    suggestion: str = "Use the design choices and block fields in get_document_plan_schema()."


def _field_path(base: str, location: tuple[Any, ...]) -> str:
    for item in location:
        base += f"[{item}]" if isinstance(item, int) else f".{item}"
    return base


# Size estimates shared by the validator and the renderer, so a plan that passes
# validation is never refused later for its dimensions. Lengths are millimetres.
REPORT_WIDTH_MM = 170.0
STEPS_GAP_MM = 6.0
STEPS_MAX_HEIGHT_MM = 65.0
TABLE_MAX_ROW_HEIGHT_MM = 225.0


def estimate_lines(text: str, width_mm: float, size_pt: float) -> int:
    """Conservative row-height estimate, not a claim of font-exact layout."""
    capacity = max(width_mm * 72 / 25.4 / size_pt, 1)
    count = 0
    for line in str(text).split("\n"):
        units = sum(1.05 if unicodedata.east_asian_width(c) in {"W", "F"}
                    else 0.32 if c.isspace() else 0.62 for c in line)
        count += max(1, math.ceil(units / capacity))
    return count


def steps_geometry(items: Sequence[Mapping[str, Any]]) -> tuple[float, float]:
    """Return (box width, box height) in mm for a ``steps`` block."""
    width = (REPORT_WIDTH_MM - STEPS_GAP_MM * (len(items) - 1)) / len(items)
    height = max(26.0, max(10 + estimate_lines(item["label"], width - 6, 10) * 5.4
                           + estimate_lines(item["detail"], width - 6, 9) * 4.7 for item in items))
    return width, height


TABLE_MIN_COLUMN_MM = 12.0
TABLE_HEADER_PT = 9.3
TABLE_BODY_PT = 9.5
_TABLE_CELL_PADDING_MM = 4.0
#: A text column is not squeezed below this (or below its own one-line width, when that is less).
_TABLE_TEXT_FLOOR_MM = 20.0
_MM_PER_PT = 25.4 / 72
#: Counts, amounts, percentages and dates: values a reader expects on one line.
_ONE_LINE_VALUE = re.compile(
    r"[+\-−△▲▽▼]?[\d,.]+\s*(?:%|％|원|천원|만원|억원|명|개|건|회|점|시간|일|개월|년|월|차시|학급|학년|반|쪽|권|부|대|kg|km|cm|mm|m)?"
    r"|\d{2,4}\s*[.\-/년]\s*\d{1,2}\s*(?:[.\-/월]\s*\d{1,2}\s*[.일]?)?(?:\s*\([월화수목금토일]\))?"
    r"|\d{1,2}\s*:\s*\d{2}(?:\s*[~\-]\s*\d{1,2}\s*:\s*\d{2})?"
    r"|[-–—]?"
)


def table_cell_text(value: Any) -> str:
    """The text a ``table`` body cell shows: numbers get thousands separators."""
    if isinstance(value, (float, int, Decimal)) and not isinstance(value, bool):
        number = Decimal(str(value))
        if number == number.to_integral_value():
            return f"{number:,.0f}"
        return f"{number:,f}".rstrip("0").rstrip(".")
    return str(value)


def _one_line_mm(text: str, size_pt: float) -> float:
    """Width one unwrapped cell needs, on the same character units as ``estimate_lines``."""
    units = max(sum(1.05 if unicodedata.east_asian_width(c) in {"W", "F"}
                    else 0.32 if c.isspace() else 0.62 for c in line)
                for line in str(text).split("\n"))
    return units * size_pt * _MM_PER_PT + _TABLE_CELL_PADDING_MM + 0.5  # slack for rounding


def _fit_widths(wanted: Sequence[float], floors: Sequence[float], total: float) -> list[float]:
    """Shrink ``wanted`` in proportion until it sums to ``total``, no column below its floor."""
    widths = list(wanted)
    fixed: set[int] = set()
    while True:
        free = [i for i in range(len(widths)) if i not in fixed]
        room = total - sum(widths[i] for i in fixed)
        need = sum(wanted[i] for i in free)
        if not free or need <= room:
            return widths
        hit = [i for i in free if wanted[i] * room / need < floors[i]]
        if not hit:
            for i in free:
                widths[i] = wanted[i] * room / need
            return widths
        for i in hit:
            widths[i] = floors[i]
        fixed.update(hit)


def auto_table_column_widths(header: Sequence[Any], rows: Sequence[Sequence[Any]]) -> list[float]:
    """Column widths in mm chosen from the header and body text; an estimate, not Hancom's layout.

    Columns holding only counts, amounts or dates keep the width of their widest value, so those
    stay on one line; text columns share what is left in proportion to their longest line. Every
    column is at least 12 mm and the widths total 170 mm.
    """
    count = len(header)
    minimum = TABLE_MIN_COLUMN_MM
    if count * minimum >= REPORT_WIDTH_MM:
        return [REPORT_WIDTH_MM / count] * count
    body = [[table_cell_text(row[i]) for row in rows] for i in range(count)]
    one_line = [all(_ONE_LINE_VALUE.fullmatch(cell.strip()) for cell in cells) for cells in body]
    cells_mm = [max((_one_line_mm(cell, TABLE_BODY_PT) for cell in cells), default=minimum) for cells in body]
    head_mm = [_one_line_mm(str(label), TABLE_HEADER_PT) for label in header]
    # A one-line column takes its values' width; its header may wrap, but not below one word.
    wanted = [max(minimum, cells_mm[i], min(head_mm[i], _TABLE_TEXT_FLOOR_MM)) if one_line[i]
              else max(minimum, cells_mm[i], head_mm[i]) for i in range(count)]
    floors = [wanted[i] if one_line[i] else max(minimum, min(wanted[i], _TABLE_TEXT_FLOOR_MM))
              for i in range(count)]
    if sum(floors) > REPORT_WIDTH_MM:  # too many one-line columns: they give way too
        floors = [minimum] * count
    widths = _fit_widths(wanted, floors, REPORT_WIDTH_MM)
    spare = REPORT_WIDTH_MM - sum(widths)
    short = [max(0.0, head_mm[i] - widths[i]) for i in range(count)]
    if spare > 0 and sum(short) > 0:  # room left over first unwraps the headers
        share = min(1.0, spare / sum(short))
        widths = [width + short[i] * share for i, width in enumerate(widths)]
        spare = REPORT_WIDTH_MM - sum(widths)
    if spare > 1e-9:  # then fills the body width; text columns take it
        grow = [i for i in range(count) if not one_line[i]] or list(range(count))
        base = sum(widths[i] for i in grow)
        for i in grow:
            widths[i] += spare * widths[i] / base
    widths = [math.floor(width * 100) / 100 for width in widths]
    return [max(minimum, width) for width in widths]


def table_column_widths(header: Sequence[Any], widths_mm: Sequence[Any] | str | None,
                        rows: Sequence[Sequence[Any]] | None = None) -> list[float]:
    """Explicit widths are kept; ``"auto"`` sizes by content; omitted splits 170 mm evenly."""
    if widths_mm == "auto":
        return auto_table_column_widths(header, rows or [])
    widths = widths_mm or [REPORT_WIDTH_MM / len(header)] * len(header)
    return [float(width) for width in widths]


def _table_cell_heights(header: Sequence[Any], rows: Sequence[Sequence[Any]],
                        widths: Sequence[float]) -> list[list[float]]:
    """Height in mm each cell needs, header row first."""
    inner = [width - _TABLE_CELL_PADDING_MM for width in widths]
    heights = [[max(8.0, 3.3 + estimate_lines(str(label), inner[i], TABLE_HEADER_PT) * 4.7)
                for i, label in enumerate(header)]]
    for row in rows:
        heights.append([max(8.5, 3.5 + estimate_lines(table_cell_text(value), inner[i], TABLE_BODY_PT) * 4.8)
                        for i, value in enumerate(row)])
    return heights


def table_row_heights(header: Sequence[Any], rows: Sequence[Sequence[Any]],
                      widths_mm: Sequence[Any] | str | None) -> list[float]:
    """Return the header and body row heights in mm for a ``table`` block.

    The header row is 8 mm for one line and grows with a header that wraps in its column.
    """
    widths = table_column_widths(header, widths_mm, rows)
    return [max(row) for row in _table_cell_heights(header, rows, widths)]


def table_row_too_tall(block: Mapping[str, Any]) -> str | None:
    """Name the row and column of a ``table`` block that cannot fit one page, or None."""
    header, rows = block["header"], block["rows"]
    widths = table_column_widths(header, block.get("widths_mm"), rows)
    for r, row in enumerate(_table_cell_heights(header, rows, widths)):
        tallest = max(row)
        if tallest > TABLE_MAX_ROW_HEIGHT_MM:
            c = row.index(tallest)
            where = "header" if r == 0 else f"rows[{r - 1}]"
            return (f"{TABLE_ROW_TOO_TALL} ({where}, column {c + 1} '{header[c]}', "
                    f"{widths[c]:.1f} mm wide)")
    return None


STEPS_TOO_LONG = "steps text is too long for this layout; split the block"
TABLE_ROW_TOO_TALL = "table row is taller than one page; shorten the cell text or widen its column"


def design_block_size_problem(block: Mapping[str, Any]) -> str | None:
    """The renderer's dimension refusal for a validated block, or None when it fits."""
    kind = block.get("type")
    if kind == "steps" and steps_geometry(block["items"])[1] > STEPS_MAX_HEIGHT_MM:
        return STEPS_TOO_LONG
    if kind == "table":
        return table_row_too_tall(block)
    return None


_SIZE_SUGGESTIONS = {
    "steps": "Shorten each step's detail or split the steps into two blocks with fewer items.",
    "table": "Shorten the text of the named cell, widen that column with widths_mm, or split the row.",
}


def validate_design_plan(plan: Mapping[str, Any]) -> tuple[DesignProblem, ...]:
    """Validate opt-in designed v1 plans without opening or changing a document.

    A document_type that routes to the 공문/가정통신문 form is refused by the
    package's plan validator, which owns that routing table.
    """
    problems: list[DesignProblem] = []
    if "gyeolmun" in plan:
        problems.append(DesignProblem(
            "conflicting_design_options", "gyeolmun",
            "gyeolmun (발신명의·생산등록번호·시행일·공개구분) cannot be combined with design; "
            "a designed report has no 결문 and would drop it",
            suggestion="Omit design to write an official document with its 결문, or remove gyeolmun.",
        ))
    if plan.get("schemaVersion") != "hwpx.document_plan.v1":
        problems.append(DesignProblem("design_schema_version", "schemaVersion",
                                      "design currently supports hwpx.document_plan.v1 only"))
    try:
        resolve_design_options(plan.get("design"))
    except DesignOptionsError as exc:
        problems.append(DesignProblem("invalid_design_options", exc.path, str(exc)))
    for key in ("look", "designProfile", "preset", "sections"):
        if key in plan:
            problems.append(DesignProblem("conflicting_design_options", key,
                                          f"{key} cannot be combined with design; choose one authoring route"))
    if plan.get("stylePreset", "standard_korean_business") != "standard_korean_business":
        problems.append(DesignProblem("conflicting_design_options", "stylePreset",
                                      "a custom stylePreset cannot be combined with design"))
    for key, limit in (("title", 80), ("subtitle", 160)):
        if key in plan and (not isinstance(plan[key], str) or len(plan[key]) > limit):
            problems.append(DesignProblem("invalid_design_text", key,
                                          f"{key} must be a string with at most {limit} characters"))
    return (*problems, *_validate_design_blocks(plan.get("blocks")))


def _validate_design_blocks(blocks: Any) -> tuple[DesignProblem, ...]:
    problems: list[DesignProblem] = []
    if not isinstance(blocks, list) or not blocks:
        problems.append(DesignProblem("missing_blocks", "blocks", "blocks must be a non-empty list"))
    else:
        for index, block in enumerate(blocks):
            try:
                checked = _BLOCK_ADAPTER.validate_python(block).model_dump(exclude_none=True)
                too_large = design_block_size_problem(checked)
                if too_large is not None:
                    problems.append(DesignProblem(
                        "design_block_too_large", f"blocks[{index}]", f"blocks[{index}]: {too_large}",
                        suggestion=_SIZE_SUGGESTIONS[checked["type"]],
                    ))
            except ValidationError as exc:
                kind = block.get("type") if isinstance(block, Mapping) else None
                for error in exc.errors(include_url=False):
                    location = tuple(error["loc"])
                    if location and location[0] == kind:
                        location = location[1:]
                    path = _field_path(f"blocks[{index}]", location)
                    problems.append(DesignProblem("invalid_design_block", path, f"{path}: {error['msg']}"))
    return tuple(problems)


def normalize_design_blocks(blocks: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Return validated detached content, preserving optional fields only when provided."""
    return [_BLOCK_ADAPTER.validate_python(block).model_dump(exclude_unset=True, exclude_none=True) for block in blocks]


def designed_blocks_schema() -> dict[str, Any]:
    """The array schema and its definitions, for the document-plan schema's design branch."""
    schema = _BLOCK_LIST_ADAPTER.json_schema()
    schema["minItems"] = 1
    return schema


__all__ = [
    "DesignOptions", "DesignOptionsError", "Palette", "FontPack", "resolve_design_options",
    "get_palette", "get_font_pack", "design_catalog",
]
