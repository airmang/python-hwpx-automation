# SPDX-License-Identifier: Apache-2.0
"""Whether the tool call being served is masked, and the one way a text is cut short for output.

The dispatch of both profiles decides once per call (:func:`hwpx_automation.configuration.masking_for_call`:
the call's ``mask`` argument, or a server that masks every call) and serves the handler inside
:func:`masking`. A handler that takes ``mask`` itself is wrapped in :func:`masks_by_argument`, so its own
argument turns the same context on: called directly, or by a workflow with the argument one level down, it
masks before it cuts as it does under the dispatch (``tests/test_mask_argument_context.py``). Every text a handler cuts to a length goes through :func:`masked_cut`, so a cut never
runs through a personal number before it is masked: cut first, ``010-1234-56`` no longer looks like a
number and passes the detector whole. ``tests/test_text_cut_ratchet.py`` keeps new cuts here.

A number may also be written over several runs of a paragraph (part of it bold). Masked run by run it
stays readable in pieces, so a paragraph's runs are masked as the one string they make
(:func:`mask_texts_as_one`), and a reader that works from the package itself -- its XML, the objects in
it, the Markdown made from it -- reads :func:`masked_package_bytes` instead, where every paragraph is
already masked that way.

Import-light on purpose (the light layer cuts texts too): the detector is imported only when a call is
masked.
"""
from __future__ import annotations

import contextlib
import functools
import inspect
from collections.abc import Callable, Iterator
from contextvars import ContextVar
from typing import Any, TypeVar

__all__ = [
    "mask_paragraph_xml",
    "mask_texts_as_one",
    "masked_cut",
    "masked_package_bytes",
    "masking",
    "masks_by_argument",
    "masking_requested",
]

_MASKING: ContextVar[bool] = ContextVar("hwpx_automation_masking", default=False)

_F = TypeVar("_F", bound=Callable[..., Any])


@contextlib.contextmanager
def masking(enabled: bool) -> Iterator[None]:
    """Serve one tool call masked (*enabled*) or not."""

    token = _MASKING.set(bool(enabled))
    try:
        yield
    finally:
        _MASKING.reset(token)


def masks_by_argument(function: _F) -> _F:
    """Serve *function* masked when its own ``mask`` argument (or its default) is true.

    The context is the one the dispatch turns on; it stays on when the dispatch already turned it on."""

    signature = inspect.signature(function)
    default = signature.parameters["mask"].default

    @functools.wraps(function)
    def served(*args: Any, **kwargs: Any) -> Any:
        asked = signature.bind_partial(*args, **kwargs).arguments.get("mask", default)
        with masking(asked is True or _MASKING.get()):
            return function(*args, **kwargs)

    served.masks_by_argument = True  # type: ignore[attr-defined]
    return served  # type: ignore[return-value]


def masking_requested() -> bool:
    """Whether the call being served is masked."""

    return _MASKING.get()


def masked_cut(text: str, limit: int) -> str:
    """*text* cut to *limit* characters, masked first when the call is masked."""

    if _MASKING.get() and text:
        from .office.compliance.pii import DEFAULT_POLICY, mask_pii

        text = mask_pii(text, DEFAULT_POLICY)
    return text[: max(0, limit)]


def mask_texts_as_one(texts: list[str]) -> list[str]:
    """Mask *texts*, the runs of one paragraph in order, as the one string they make.

    A value written over several runs (part of a phone number in bold) is a value in the paragraph and no
    value in any one run. The masked value is written in the run it starts in and the runs it runs over
    lose their part of it: joined, the result is the masked paragraph text."""

    from .office.compliance.pii import DEFAULT_POLICY, detect_pii, mask_value

    joined = "".join(texts)
    spans = detect_pii(joined, DEFAULT_POLICY)
    if not spans:
        return list(texts)
    masked: list[str] = []
    offset = 0
    for text in texts:
        start, end = offset, offset + len(text)
        offset = end
        pieces: list[str] = []
        cursor = start
        for span in spans:  # in order, none overlapping
            if span["end"] <= start or span["start"] >= end:
                continue
            pieces.append(joined[cursor : max(cursor, span["start"])])
            if span["start"] >= start:
                pieces.append(mask_value(span["value"], span["type"], DEFAULT_POLICY))
            cursor = min(end, span["end"])
        pieces.append(joined[cursor:end])
        masked.append("".join(pieces))
    return masked


def _local(tag: object) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _paragraph_text_slots(paragraph: Any) -> list[tuple[Any, str]]:
    """The places a paragraph's own text is written, in order: each ``run/t`` text and the tails inside it."""

    slots: list[tuple[Any, str]] = []
    for run in paragraph:
        if _local(run.tag) != "run":
            continue
        for child in run:
            if _local(child.tag) != "t":
                continue
            if child.text:
                slots.append((child, "text"))
            slots.extend((sub, "tail") for sub in child if sub.tail)
    return slots


def _mask_paragraphs(root: Any) -> None:
    for element in root.iter():
        if _local(element.tag) != "p":
            continue
        slots = _paragraph_text_slots(element)
        if slots:
            texts = [str(getattr(node, attr) or "") for node, attr in slots]
            for (node, attr), text in zip(slots, mask_texts_as_one(texts)):
                setattr(node, attr, text)


def _parse(data: bytes) -> Any:
    from lxml import etree

    return etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False))


def mask_paragraph_xml(xml_text: str) -> str:
    """*xml_text* (a part's XML) with each paragraph's text masked as one string; unchanged if it does not
    parse."""

    if not xml_text:
        return xml_text
    from lxml import etree

    try:
        root = _parse(xml_text.encode("utf-8"))
    except etree.XMLSyntaxError:
        return xml_text
    _mask_paragraphs(root)
    return str(etree.tostring(root, encoding="unicode"))


def masked_package_bytes(source: Any) -> bytes:
    """The HWPX package *source* (a path, bytes or a binary stream) with every paragraph of its body,
    master pages and headers masked as one string: what a masked call's reader reads in its place."""

    from io import BytesIO

    from hwpx.opc.package import HwpxPackage
    from lxml import etree

    package = HwpxPackage.open(source)
    updates: dict[str, bytes] = {}
    for name in package.part_names():
        if not (name.startswith("Contents/") and name.endswith(".xml")):
            continue
        try:
            root = _parse(package.get_part(name))
        except etree.XMLSyntaxError:
            continue
        _mask_paragraphs(root)
        updates[name] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    out = BytesIO()
    package.save(out, updates)
    return out.getvalue()


# The read tools' personal-information masking: one detector, a paragraph's runs masked as one text.
# It lives here, not in ``handlers._shared``, because modules outside the MCP server layer mask too
# (``agent_document``, ``minimal_profile``) and the Claude bundle's vendored engine leaves the server
# layer out: an import of ``handlers`` from a kept module stops the bundle from being built
# (``plugins-src/scripts/vendor_claude_engine.py``, ``tests/test_engine_import_boundary.py``).


def _mask_text(value: str) -> str:
    from .office.compliance.pii import DEFAULT_POLICY, mask_pii

    return mask_pii(value, DEFAULT_POLICY)


def _mask_pii_text(value: str, mask: bool = True) -> str:
    """Mask machine-set PII (rrn/phone/email/card) in user-facing extract output.

    On by default (safe-by-default per 개인정보 보호법); contextual types stay
    label-gated low-confidence inside ``mask_pii`` so free text isn't over-masked.
    """
    if not mask or not value:
        return value
    return _mask_text(value)


#: Keys whose value is the runs of one paragraph, each a dict with its ``text``
#: (``format.runs`` of ``format_detail``, a note's ``bodySpans``).
_RUN_LIST_KEYS = frozenset({"runs", "bodySpans"})


#: The older name of :func:`mask_texts_as_one`, kept for the handlers that import it.
_mask_texts_as_one = mask_texts_as_one


def _is_run_list(value: Any) -> bool:
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(run, dict) and isinstance(run.get("text"), str) for run in value)
    )


def _mask_run_list(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    texts = _mask_texts_as_one([run["text"] for run in runs])
    return [
        {
            key: text if key == "text" else _deep_mask_pii(val, True)
            for key, val in run.items()
        }
        for run, text in zip(runs, texts)
    ]


def _deep_mask_pii(obj: Any, mask: bool = True) -> Any:
    """Recursively mask PII in string VALUES of a nested JSON-able structure.

    Dict keys are left untouched; only string values are masked (``mask_pii`` only
    rewrites machine-set PII + label-gated contextual, so normal text is unchanged).
    The runs of a paragraph (``_RUN_LIST_KEYS``) are masked as the paragraph's text,
    not one by one: see :func:`_mask_texts_as_one`.
    """
    if not mask:
        return obj
    if isinstance(obj, str):
        return _mask_text(obj)
    if isinstance(obj, list):
        return [_deep_mask_pii(item, True) for item in obj]
    if isinstance(obj, dict):
        return {
            key: _mask_run_list(val)
            if key in _RUN_LIST_KEYS and _is_run_list(val)
            else _deep_mask_pii(val, True)
            for key, val in obj.items()
        }
    return obj


#: Result keys that hold identifiers, not document text: never masked (a masked revision would
#: no longer match ``expected_revision``).
_UNMASKED_KEYS = frozenset(
    {
        "document_revision",
        "documentRevision",
        "revision",
        "expected_revision",
        "anchor_id",
        "anchorId",
        "filename",
        "filePath",
        "file_path",
        "backup",
        "path",
        "nodeId",
        "node_id",
    }
)


def _is_run_node(value: Any) -> bool:
    return (
        isinstance(value, dict)
        and value.get("kind") == "run"
        and isinstance(value.get("summary"), dict)
        and isinstance(value["summary"].get("text"), str)
    )


def _mask_keyed(item: dict[str, Any], replaced: dict[str, Any]) -> dict[str, Any]:
    """*item* masked key by key: identifier keys kept, *replaced* keys given, the rest masked."""

    return {
        key: val if key in _UNMASKED_KEYS else replaced[key] if key in replaced else mask_read_result(val, True)
        for key, val in item.items()
    }


def _mask_run_list_for_read(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    texts = _mask_texts_as_one([run["text"] for run in runs])
    return [_mask_keyed(run, {"text": text}) for run, text in zip(runs, texts)]


def _run_parent_key(item: dict[str, Any]) -> str | None:
    path = item.get("path")
    if isinstance(path, str) and "/run[" in path:
        return path.rsplit("/run[", 1)[0]
    summary = item.get("summary")
    if isinstance(summary, dict):
        place = summary.get("place")
        if isinstance(place, dict) and isinstance(place.get("paragraph"), str):
            return place["paragraph"]
    return None


def _mask_children_nodes(children: list[Any]) -> list[Any]:
    """Mask a node list; each stretch of sibling run nodes is masked as one paragraph text (split-run PII)."""

    out: list[Any] = []
    index = 0
    while index < len(children):
        if not _is_run_node(children[index]):
            out.append(mask_read_result(children[index], True))
            index += 1
            continue
        parent_key = _run_parent_key(children[index])
        end = index + 1
        while (
            end < len(children)
            and _is_run_node(children[end])
            and _run_parent_key(children[end]) == parent_key
        ):
            end += 1
        group = children[index:end]
        texts = _mask_texts_as_one([item["summary"]["text"] for item in group])
        out.extend(
            _mask_keyed(item, {"summary": _mask_keyed(item["summary"], {"text": text})})
            for item, text in zip(group, texts)
        )
        index = end
    return out


def mask_read_result(result: Any, mask: bool) -> Any:
    """The one masking step of the read tools' ``mask`` argument (#248).

    With *mask* every string value of *result* goes through the same detector as the extract
    tools (:func:`_deep_mask_pii`: a paragraph's runs are masked as one text), except the
    identifier keys in :data:`_UNMASKED_KEYS`. Without it *result* is returned as it is.
    """

    if not mask:
        return result
    if isinstance(result, dict):
        masked_dict: dict[Any, Any] = {}
        for key, value in result.items():
            if key in _UNMASKED_KEYS:
                masked_dict[key] = value
            elif key in _RUN_LIST_KEYS and _is_run_list(value):
                masked_dict[key] = _mask_run_list_for_read(value)
            elif (
                key in {"children", "nodes"}
                and isinstance(value, list)
                and any(_is_run_node(item) for item in value)
            ):
                masked_dict[key] = _mask_children_nodes(value)
            else:
                masked_dict[key] = mask_read_result(value, True)
        return masked_dict
    if isinstance(result, list):
        return [mask_read_result(item, True) for item in result]
    return _deep_mask_pii(result, True)
