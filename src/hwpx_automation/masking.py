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
