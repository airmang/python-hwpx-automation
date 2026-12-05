# SPDX-License-Identifier: Apache-2.0
"""The read tools' personal-information masking: one detector, a paragraph's runs masked as one text."""

from __future__ import annotations

from typing import Any

from ..office.compliance import DEFAULT_POLICY, detect_pii, mask_pii, mask_value


def _mask_pii_text(value: str, mask: bool = True) -> str:
    """Mask machine-set PII (rrn/phone/email/card) in user-facing extract output.

    On by default (safe-by-default per 개인정보 보호법); contextual types stay
    label-gated low-confidence inside ``mask_pii`` so free text isn't over-masked.
    """
    if not mask or not value:
        return value
    return mask_pii(value, DEFAULT_POLICY)


#: Keys whose value is the runs of one paragraph, each a dict with its ``text``
#: (``format.runs`` of ``format_detail``, a note's ``bodySpans``).
_RUN_LIST_KEYS = frozenset({"runs", "bodySpans"})


def _mask_texts_as_one(texts: list[str]) -> list[str]:
    """Mask *texts*, the runs of one paragraph in order, as the one string they make.

    A value written over several runs (part of a phone number in bold) is a value in
    the paragraph and no value in any one run, so masking run by run leaves it readable
    in pieces. The masked value is written in the run it starts in and the runs it runs
    over lose their part of it: joined, the result is the masked paragraph text.
    """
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
        return mask_pii(obj, DEFAULT_POLICY)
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
