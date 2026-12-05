# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Iterator


@dataclass(frozen=True, slots=True)
class ResolvedParagraph:
    paragraph: Any
    location: dict[str, Any]


def body_paragraph_location(paragraph_index: int) -> dict[str, Any]:
    return {"kind": "body_paragraph", "paragraph_index": paragraph_index}


def table_cell_paragraph_location(
    table_index: int,
    row: int,
    col: int,
    cell_paragraph_index: int,
) -> dict[str, Any]:
    return {
        "kind": "table_cell_paragraph",
        "table_index": table_index,
        "row": row,
        "col": col,
        "cell_paragraph_index": cell_paragraph_index,
    }


def location_anchor(location: dict[str, Any], position: int | None = None) -> dict[str, Any]:
    anchor_id = _anchor_id(location, position)
    payload: dict[str, Any] = {"anchor_id": anchor_id, "location": dict(location)}
    if position is not None:
        payload["position"] = position
    return payload


def location_from_anchor(anchor: dict[str, Any] | str) -> dict[str, Any]:
    if isinstance(anchor, dict):
        if isinstance(anchor.get("location"), dict):
            return dict(anchor["location"])
        if "kind" in anchor:
            return dict(anchor)
    if not isinstance(anchor, str):
        raise ValueError("anchor must be an object with location or an anchor_id string")

    head = anchor.split("@", 1)[0]
    parts = head.split(":")
    if parts[0] == "body" and len(parts) == 2:
        return body_paragraph_location(_int(parts[1], "paragraph_index"))
    if parts[0] == "table" and len(parts) == 5:
        return table_cell_paragraph_location(
            _int(parts[1], "table_index"),
            _int(parts[2], "row"),
            _int(parts[3], "col"),
            _int(parts[4], "cell_paragraph_index"),
        )
    raise ValueError(f"unsupported anchor_id: {anchor}")


def iter_indexed_tables(doc: Any) -> Iterator[tuple[int, Any]]:
    table_index = 0
    for paragraph in getattr(doc, "paragraphs", []):
        for table in _iter_tables_from_paragraph(paragraph):
            yield table_index, table
            table_index += 1


def iter_paragraph_locations(doc: Any) -> Iterator[ResolvedParagraph]:
    for paragraph_index, paragraph in enumerate(getattr(doc, "paragraphs", [])):
        yield ResolvedParagraph(paragraph, body_paragraph_location(paragraph_index))

    for table_index, table in iter_indexed_tables(doc):
        for row, col, cell in _iter_anchor_cells(table):
            for cell_paragraph_index, paragraph in enumerate(getattr(cell, "paragraphs", []) or []):
                yield ResolvedParagraph(
                    paragraph,
                    table_cell_paragraph_location(table_index, row, col, cell_paragraph_index),
                )


def resolve_paragraph_reference(
    doc: Any,
    *,
    paragraph_index: int | None = None,
    location: dict[str, Any] | None = None,
    create: bool = False,
) -> ResolvedParagraph:
    if location is None:
        if paragraph_index is None:
            raise ValueError("paragraph_index 또는 location 중 하나를 제공해야 합니다.")
        return _resolve_body_paragraph(doc, paragraph_index)

    kind = str(location.get("kind") or "").strip()
    if kind in {"body", "paragraph", "body_paragraph"}:
        index_value = location.get("paragraph_index", paragraph_index)
        if index_value is None:
            raise ValueError("body_paragraph location에는 paragraph_index가 필요합니다.")
        return _resolve_body_paragraph(doc, int(index_value))

    if kind in {"table_cell_paragraph", "cell_paragraph"}:
        return _resolve_table_cell_paragraph(doc, location, create=create)

    raise ValueError(f"지원하지 않는 location kind: {kind or '<missing>'}")


def _resolve_body_paragraph(doc: Any, paragraph_index: int) -> ResolvedParagraph:
    paragraphs = list(getattr(doc, "paragraphs", []))
    if paragraph_index < 0 or paragraph_index >= len(paragraphs):
        raise ValueError(f"유효하지 않은 paragraph_index: {paragraph_index}")
    return ResolvedParagraph(paragraphs[paragraph_index], body_paragraph_location(paragraph_index))


def _resolve_table_cell_paragraph(
    doc: Any,
    location: dict[str, Any],
    *,
    create: bool,
) -> ResolvedParagraph:
    table_index = _int(location.get("table_index"), "table_index")
    row = _int(location.get("row"), "row")
    col = _int(location.get("col"), "col")
    cell_paragraph_index = _int(
        location.get("cell_paragraph_index", location.get("p", 0)),
        "cell_paragraph_index",
    )

    tables = [table for _, table in iter_indexed_tables(doc)]
    if table_index < 0 or table_index >= len(tables):
        raise ValueError(f"유효하지 않은 table_index: {table_index}")

    try:
        cell = tables[table_index].cell(row, col)
    except (IndexError, ValueError) as exc:
        raise ValueError(f"유효하지 않은 table cell 좌표: table={table_index}, row={row}, col={col}") from exc

    paragraphs = list(getattr(cell, "paragraphs", []) or [])
    if create and not paragraphs and hasattr(cell, "add_paragraph"):
        paragraphs = [cell.add_paragraph("")]

    if cell_paragraph_index < 0 or cell_paragraph_index >= len(paragraphs):
        raise ValueError(
            "유효하지 않은 cell_paragraph_index: "
            f"{cell_paragraph_index} (table={table_index}, row={row}, col={col})"
        )

    normalized = table_cell_paragraph_location(table_index, row, col, cell_paragraph_index)
    return ResolvedParagraph(paragraphs[cell_paragraph_index], normalized)


def _iter_tables_from_paragraph(paragraph: Any) -> Iterator[Any]:
    for table in getattr(paragraph, "tables", []) or []:
        yield table
        yield from _iter_nested_tables(table)


def _iter_nested_tables(table: Any) -> Iterator[Any]:
    for row in getattr(table, "rows", []) or []:
        for cell in getattr(row, "cells", []) or []:
            for paragraph in getattr(cell, "paragraphs", []) or []:
                yield from _iter_tables_from_paragraph(paragraph)


def _iter_anchor_cells(table: Any) -> Iterator[tuple[int, int, Any]]:
    if hasattr(table, "iter_grid"):
        seen: set[Any] = set()  # 칸 객체는 같은 요소면 같고 해시도 같다(python-hwpx)
        for position in table.iter_grid():
            if not getattr(position, "is_anchor", False):
                continue
            cell = position.cell
            if cell in seen:
                continue
            seen.add(cell)
            row, col = getattr(position, "anchor", (position.row, position.column))
            yield int(row), int(col), cell
        return

    for row_index, row in enumerate(getattr(table, "rows", []) or []):
        for col_index, cell in enumerate(getattr(row, "cells", []) or []):
            yield row_index, col_index, cell


# ── 읽은 자리와 읽지 않은 자리 (#245) ───────────────────────────────

#: core ``doc.text.iter_paragraphs()`` 가 문단에 다는 자리 이름(``where``), 문서 차례대로 흔한 것부터.
PARAGRAPH_PLACES = (
    "body",
    "cell",
    "text_box",
    "caption",
    "header",
    "footer",
    "footnote",
    "endnote",
    "memo",
    "master_page",
    "hidden_comment",
)

#: 본문 표에 닿지 않는 표의 칸(글상자·머리말·각주 안의 표). core 는 이것도 ``"cell"`` 이라 부르지만
#: 본문·표 칸 주소(``location``)로 가리킬 수 없어 따로 센다.
OTHER_CELL_PLACE = "other_cell"

#: 문서 정보에서 글이 드는 칸(``doc.parts.metadata``).
DOCUMENT_INFO_FIELDS = ("title", "creator", "subject", "description", "keyword", "lastsaveby")

#: 한/글이 저장할 때 쓰는 미리 보기 글. 본문의 옛 사본이라 편집 뒤에는 낡은 글이 남는다.
PREVIEW_TEXT_PART = "Preview/PrvText.txt"

#: 사람이 읽을 자리 이름.
PLACE_LABELS = {
    "body": "본문",
    "cell": "표 칸",
    OTHER_CELL_PLACE: "본문 밖 표의 칸(글상자·머리말·각주 안의 표)",
    "text_box": "글상자",
    "caption": "캡션",
    "header": "머리말",
    "footer": "꼬리말",
    "footnote": "각주",
    "endnote": "미주",
    "memo": "메모",
    "master_page": "바탕쪽",
    "hidden_comment": "숨은 설명",
    "document_info": "문서 정보",
    "preview_text": f"미리 보기 글({PREVIEW_TEXT_PART})",
}


def document_info_texts(doc: Any) -> list[str]:
    """The text of the document information fields (title, creator, ...)."""

    metadata = doc.parts.metadata
    return [str(getattr(metadata, name, None) or "") for name in DOCUMENT_INFO_FIELDS]


def preview_texts(doc: Any) -> list[str]:
    """The preview text part: UTF-8, or UTF-16 as an ``.hwp`` keeps it."""

    if not doc.package.has_part(PREVIEW_TEXT_PART):
        return []
    data = doc.package.read(PREVIEW_TEXT_PART)
    try:
        return [data.decode("utf-8-sig")]
    except UnicodeDecodeError:
        has_bom = data[:2] in (b"\xff\xfe", b"\xfe\xff")
        return [data.decode("utf-16" if has_bom else "utf-16-le")]


def located_paragraph_elements(doc: Any) -> list[Any]:
    """The paragraph elements :func:`iter_paragraph_locations` visits: body paragraphs and the cells of
    the tables reached from them. Kept as a list so the lxml proxies stay alive while compared."""

    return [resolved.paragraph.element for resolved in iter_paragraph_locations(doc)]


def _count(haystack: str, needle: str, match_case: bool) -> int:
    if not needle:
        return 0
    if not match_case:
        haystack, needle = haystack.lower(), needle.lower()
    return haystack.count(needle)


def text_scope(
    doc: Any,
    *,
    read: Iterable[str] = ("body", "cell"),
    read_elements: Iterable[Any] | None = None,
    needle: str | None = None,
    match_case: bool = True,
    include_file_copies: bool = True,
    text_transform: Any = None,
) -> dict[str, Any]:
    """Say which places of *doc* a whole-document read looked at, and which places holding text it did not.

    *read* names the places (``PARAGRAPH_PLACES`` values) the tool reads. With *read_elements* the
    paragraphs it read are given exactly (as from :func:`located_paragraph_elements`); a ``"cell"``
    paragraph outside them is then counted as :data:`OTHER_CELL_PLACE`. ``notScanned`` lists only the
    places that hold text in this document, each with its paragraph count and character count; with
    *needle* each also carries ``matches``, the occurrences of *needle* there, and the result carries
    ``outOfScopeMatches``, their sum. *include_file_copies* adds the document information and the
    preview text, copies of the document's text kept outside its sections.
    """

    read_set = set(read)
    visited: set[Any] | None = None
    keep_alive: list[Any] = []
    if read_elements is not None:
        keep_alive = list(read_elements)
        visited = set(keep_alive)
    left: dict[str, dict[str, Any]] = {}

    def entry_for(name: str) -> dict[str, Any]:
        return left.setdefault(name, {"paragraphs": 0, "chars": 0, "matches": 0})

    def add(name: str, texts: Iterable[str]) -> None:
        for text in texts:
            if not text:
                continue
            transformed = text_transform(text) if text_transform is not None else text
            entry = entry_for(name)
            entry["paragraphs"] += 1
            entry["chars"] += len(transformed)
            if needle:
                entry["matches"] += _count(transformed, needle, match_case)

    for paragraph_place in doc.text.iter_paragraphs():
        where = paragraph_place.where
        if visited is not None:
            if paragraph_place.paragraph.element in visited:
                continue
            if where == "cell" and "cell" in read_set:
                where = OTHER_CELL_PLACE
        elif where in read_set:
            continue
        add(where, [paragraph_place.paragraph.text or ""])
    if include_file_copies:
        for copy_name, reader in (("document_info", document_info_texts), ("preview_text", preview_texts)):
            try:
                add(copy_name, reader(doc))
            except Exception as exc:  # named, not swallowed: the copy could not be read
                entry_for(copy_name)["unreadable"] = type(exc).__name__
    del keep_alive
    order = {
        name: index
        for index, name in enumerate((*PARAGRAPH_PLACES, OTHER_CELL_PLACE, "document_info", "preview_text"))
    }
    not_scanned: list[dict[str, Any]] = []
    for name in sorted(left, key=lambda key: order.get(key, len(order))):
        listed: dict[str, Any] = {"place": name, "label": PLACE_LABELS.get(name, name), **left[name]}
        if not needle:
            listed.pop("matches")
        not_scanned.append(listed)
    payload: dict[str, Any] = {
        "scanned": [place for place in PARAGRAPH_PLACES if place in read_set],
        "notScanned": not_scanned,
    }
    if needle:
        payload["outOfScopeMatches"] = sum(int(entry.get("matches", 0)) for entry in not_scanned)
    return payload


def _int(value: Any, name: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be an integer") from exc


def _anchor_id(location: dict[str, Any], position: int | None) -> str:
    suffix = "" if position is None else f"@{position}"
    kind = location.get("kind")
    if kind == "body_paragraph":
        return f"body:{location['paragraph_index']}{suffix}"
    if kind == "table_cell_paragraph":
        return (
            "table:"
            f"{location['table_index']}:{location['row']}:{location['col']}:"
            f"{location['cell_paragraph_index']}{suffix}"
        )
    return f"{kind or 'unknown'}{suffix}"
