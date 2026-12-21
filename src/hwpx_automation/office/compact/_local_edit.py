# SPDX-License-Identifier: Apache-2.0
"""Hosts bind the specific editable locations. Replies supply only values."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from ._operations import (
    _failure,
    _open,
    _resolve,
    apply_text_changes,
    validate_document,
)


def _valid_run_text(text: str) -> bool:
    # JSON can encode control characters and lone surrogates that XML cannot store.
    return all(
        ch in "\t\n\r" or " " <= ch <= "\ud7ff" or "\ue000" <= ch <= "\ufffd" or ord(ch) >= 0x10000
        for ch in text
    )


def _literal_in(value: str, request: str) -> bool:
    """Do not accept fragments of numbers or of a grouped amount."""
    import re

    start = r"(?<!\d)(?<!\d[.,])" if value[0].isdigit() else ""
    end = r"(?!\d|[.,]\d)" if value[-1].isdigit() else ""
    return bool(re.search(start + re.escape(value) + end, request))


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate key")
    return dict(pairs)


def edit_intent(request: str) -> tuple[str, dict[str, Any]]:
    """Return the prompt and JSON schema for a separate decision before editing.

    Pass only the request to this step. A model can mistake a cancelled change
    for a new value if it sees the editable fields too early.
    """
    prompt = (
        '기존 문서를 지금 수정하라는 요청인지 판단하세요. 현재 반영할 새 값이 하나라도 있으면 '
        '{"수정":true}입니다. 일부는 그대로 두고 다른 값을 고치라는 요청도 포함합니다. '
        '수정할 값이 없거나 취소·보류·조건부·예시·질문·검토만 있으면 {"수정":false}입니다. '
        '언급된 문구 자체를 수정 지시로 오해하지 마세요. JSON 하나만 답하세요.\n'
        '사용자 말\n' + request
    )
    schema = {"type": "object", "properties": {"수정": {"type": "boolean"}},
              "required": ["수정"], "additionalProperties": False}
    return prompt, schema


def edit_requested(reply: str) -> bool:
    """Allow proposing changes only after a strict affirmative model response.

    This is an optional filter, never user approval. Reject a truncated response
    at the transport layer and review the actual preview before saving.
    """
    import json

    try:
        obj = json.loads(reply, object_pairs_hook=_unique_keys)
    except (TypeError, ValueError, RecursionError):
        return False
    return isinstance(obj, dict) and set(obj) == {"수정"} and obj["수정"] is True


class LocalEdit:
    """Bind a model reply to a snapshot and a host-selected set of editable blocks.

    Lite uses short numeric keys in the order of fields. Standard keeps core IDs.
    File names, labels and the editable scope come exclusively from the host.
    Use a fresh instance after changing the input. No model or network dependency.
    """

    def __init__(self, path: str, fields: Mapping[str, str], *, profile: str = "lite") -> None:
        from hashlib import sha256

        if profile not in ("lite", "standard") or not fields:
            raise ValueError("choose lite or standard and at least one editable block")
        self.source = _resolve(path)
        self.digest = sha256(self.source.read_bytes()).digest()
        self.profile = profile
        self.fields = dict(fields)
        self.keys = {str(i) if profile == "lite" else k: k for i, k in enumerate(fields, 1)}
        with _open(self.source) as doc:
            self.before = {b.id: b.text for b in doc.text.iter_blocks()}
        if self.fields.keys() - self.before.keys():
            raise ValueError("unknown block id")

    def prompt(self, request: str) -> str:
        """Return only the selected fields and the requested output shape."""
        import json

        shape = '{"번호":"새 전체 글"}' if self.profile == "lite" else '{"changes":{"문서ID":"새 전체 글"}}'
        context = {key: [self.fields[k], self.before[k]] for key, k in self.keys.items()}
        return (f"수정할 곳만 JSON 하나로 답하세요. 형식 {shape}. 이름표는 값에 넣지 마세요. "
                "기존 접두어와 단위를 유지하세요.\n번호 또는 문서ID: [이름표, 기존 글]\n"
                + json.dumps(context, ensure_ascii=False) + "\n요청: " + request)

    def form_prompt(self, request: str) -> str:
        """For literal form edits, use unique host labels instead of opaque IDs."""
        import json

        if len(set(self.fields.values())) != len(self.fields) or not all(self.fields.values()):
            raise ValueError("unique nonempty labels required")
        form = {label: self.before[k] for k, label in self.fields.items()}
        return ("다음 JSON 양식을 수정하세요. 요청에 나온 값만 그대로 옮기세요. "
                "나머지는 그대로 두세요. 결과 JSON만 출력하세요.\n"
                + json.dumps(form, ensure_ascii=False) + "\n" + request)

    def apply_form(self, reply: str, request: str, *, output: str,
                   prefixes: Mapping[str, str] | None = None,
                   required: tuple[str, ...] = ()) -> dict[str, Any]:
        """Apply literal named values only. An optional fixed prefix belongs to the host."""
        import json

        self.form_prompt(request)  # validate the labels even when the caller built its own prompt
        by_label = {self.fields[k]: key for key, k in self.keys.items()}
        try:
            data = json.loads(reply, object_pairs_hook=_unique_keys)
        except (ValueError, RecursionError, TypeError):
            return _failure("INVALID_JSON", "return one object with unique labels")
        if not isinstance(data, dict) or data.keys() - by_label.keys():
            return _failure("INVALID_TARGET", "use only the supplied labels")
        changes = {}
        for label, text in data.items():
            key = by_label[label]
            k = self.keys[key]
            if not isinstance(text, str):
                return _failure("INVALID_TEXT", "expected text")
            prefix = (prefixes or {}).get(k, "")
            value = text.strip().removeprefix(prefix).strip()
            # A model may repeat the fixed label after the value ("Kim 담당").
            if prefix.strip() and self.before[k].startswith(prefix) and not text.startswith(prefix):
                value = value.removesuffix(" " + prefix.strip()).strip()
            if text == self.before[k] or prefix + value == self.before[k]:
                continue
            if not value or not _literal_in(value, request):
                return _failure("UNSUPPORTED_VALUE", "copy the requested value verbatim")
            changes[key] = prefix + value
        payload = changes if self.profile == "lite" else {"changes": changes}
        return self.apply(json.dumps(payload), output=output, required=required)

    def apply(self, reply: str, *, output: str, required: tuple[str, ...] = ()) -> dict[str, Any]:
        """Require all host-specified IDs, verify every block, publish without overwrite."""
        import json
        from hashlib import sha256
        from tempfile import TemporaryDirectory

        from ...errors import HwpDocumentError
        from ...workspace import (
            WorkspaceResolver,
            publish_document_bytes,
            publish_document_file,
        )

        try:
            data = json.loads(reply, object_pairs_hook=_unique_keys)
        except (ValueError, RecursionError, TypeError):
            return _failure("INVALID_JSON", "return one JSON object with unique keys")
        if self.profile == "standard":
            if not isinstance(data, dict) or set(data) != {"changes"}:
                return _failure("INVALID_SHAPE", "expected changes only")
            data = data["changes"]
        if not isinstance(data, dict) or not data or data.keys() - self.keys.keys():
            return _failure("INVALID_TARGET", "use only the supplied keys")
        changes = {}
        for key, value in data.items():
            k = self.keys[key]
            if not isinstance(value, str) or not value.strip() or not _valid_run_text(value):
                return _failure("INVALID_TEXT", "non-empty XML text required")
            if value != self.before[k]:
                changes[k] = value
        if not changes or set(required) - changes.keys():
            return _failure("INCOMPLETE", "missing required changes")
        dest = _resolve(output)
        if dest.suffix.lower() != ".hwpx" or dest.exists() or dest.is_symlink():
            return _failure("INVALID_OUTPUT", "choose a new .hwpx path")
        raw = self.source.read_bytes()
        if sha256(raw).digest() != self.digest:
            return _failure("STALE", "read the changed source again")
        with TemporaryDirectory(dir=dest.parent) as folder:
            snapshot = Path(folder) / "input.hwpx"
            resolver = WorkspaceResolver.from_environment()
            publish_document_bytes(snapshot, raw, resolver=resolver, if_exists="refuse")
            tmp = Path(folder) / "edited.hwpx"
            result = apply_text_changes(str(snapshot), changes, output=str(tmp))
            if not result["ok"] or not result.get("saved") or not validate_document(str(tmp))["ok"]:
                return _failure("INVALID_EDIT", "could not verify the saved document")
            with _open(tmp) as doc:
                actual = {b.id: b.text for b in doc.text.iter_blocks()}
            if actual != {**self.before, **changes}:
                return _failure("MISMATCH", "saved text differs from requested changes")
            try:
                publish_document_file(dest, tmp, resolver=resolver, if_exists="refuse")
            except HwpDocumentError as exc:
                if exc.code != "OUTPUT_ALREADY_EXISTS":
                    raise
                return _failure("INVALID_OUTPUT", "output already exists")
            result["output"] = str(dest)
            return result


class LocalFields:
    """Extract literal values without sending the document or its previous values to a model.

    The host supplies the allowlist and checks the proposed edits with the user.
    This is not a semantic correctness check. Use a separate instance for each
    record in a roster. It intentionally accepts neither clearing nor paraphrases.
    """

    def __init__(self, labels: tuple[str, ...]) -> None:
        self.labels = tuple(labels)
        if (
            not self.labels
            or isinstance(labels, str)
            or not all(isinstance(k, str) and k.strip() for k in self.labels)
            or len(set(self.labels)) != len(self.labels)
        ):
            raise ValueError("expected distinct non-empty field names")

    def prompt(self, request: str) -> str:
        """The response contains only changes, with no id, file, or formatting."""
        import json

        return (
            "문서에서 바꿀 값만 추출합니다. 허용된 칸 이름을 키로, 요청에서 그대로 복사한 새 값만 "
            "문자열로 넣은 JSON 객체 하나를 답하세요. 날짜·시각·공백·단위·숫자 표기를 바꾸지 마세요. "
            "조사와 따옴표는 빼세요. 고정 문구와 칸 이름은 값에 넣지 마세요. "
            "유지·취소·부정한 값과 언급하지 않은 칸은 생략하세요. 추측하지 마세요.\n"
            + "허용된 칸: " + json.dumps(self.labels, ensure_ascii=False) + "\n요청: " + request
        )

    def parse(self, reply: str, request: str, *, required: tuple[str, ...] = ()) -> dict[str, Any]:
        """Reject the entire object on an invalid field or ungrounded text."""
        import json

        try:
            data = json.loads(reply, object_pairs_hook=_unique_keys)
        except (ValueError, RecursionError, TypeError):
            return _failure("INVALID_JSON", "return one object with unique keys")
        if not isinstance(data, dict) or data.keys() - set(self.labels):
            return _failure("INVALID_TARGET", "use only supplied field names")
        if not data or set(required) - data.keys():
            return _failure("INCOMPLETE", "missing required values")
        for key, value in data.items():
            if not isinstance(value, str) or not value.strip() or value != value.strip() or not _valid_run_text(value):
                return _failure("INVALID_TEXT", "non-empty strings required", field=key)
            if not _literal_in(value, request):
                return _failure("UNSUPPORTED_VALUE", "copy the literal value", field=key)
        return {"ok": True, "values": data, "reviewRequired": True}


def _split_slots(text: str, anchors: list[str]) -> list[str] | None:
    """Split a paragraph only when fixed text determines a unique alignment."""
    start, end = len(anchors[0]), len(text) - len(anchors[-1])
    if start > end or not text.startswith(anchors[0]) or not text.endswith(anchors[-1]):
        return None
    values = []
    for anchor in anchors[1:-1]:
        # Adjacent fields and repeated separators cannot be guessed safely.
        if not anchor:
            return None
        pos = text.find(anchor, start, end)
        if pos < 0 or pos != text.rfind(anchor, start, end):
            return None
        values.append(text[start:pos])
        start = pos + len(anchor)
    values.append(text[start:end])
    return values


class LocalSlotEdit:
    """Bind named text slots using a trusted, marked copy of the same form.

    `markers` maps logical names to distinct opaque tokens. The host generates
    the marked file from a registered kit, never from model output. Text blocks
    must have the same ids. The marked copy is used only for locating slots;
    edits are applied to a snapshot of the actual source. A repeated field is
    updated everywhere represented by its token. Unknown or ambiguous positions
    fail closed. The host is responsible for providing a matching template.
    When the host retained the reviewed values, previous can resolve ambiguous
    separators. The entire reconstructed block must match the live document.
    """

    def __init__(
        self, path: str, marked_path: str, markers: Mapping[str, str], *,
        editable: tuple[str, ...] | None = None,
        previous: Mapping[str, str] | None = None,
        accept_header: Callable[[str], bool] | None = None,
    ) -> None:
        import re

        self.fields = LocalFields(tuple(markers) if editable is None else editable)
        if set(self.fields.labels) - markers.keys():
            raise ValueError("editable fields need markers")
        if accept_header is not None and not callable(accept_header):
            raise TypeError("accept_header must be callable")
        protected = set(markers) - set(self.fields.labels)

        def permitted(key: str) -> bool:
            return key not in protected and (accept_header is None or accept_header(key))

        self.accept_header = permitted
        reverse = {v: k for k, v in markers.items()}
        if len(reverse) != len(markers) or not all(isinstance(v, str) and v for v in reverse):
            raise ValueError("expected distinct non-empty markers")
        if any(a != b and a in b for a in reverse for b in reverse):
            raise ValueError("overlapping markers")
        pattern = re.compile("(" + "|".join(map(re.escape, reverse)) + ")")
        self._parts: dict[str, tuple[list[str], list[str]]] = {}
        with _open(_resolve(marked_path)) as doc:
            template = {b.id: b.text for b in doc.text.iter_blocks()}
        found = set()
        for block_id, text in template.items():
            parts = pattern.split(text)
            if len(parts) == 1:
                continue
            labels = [reverse[x] for x in parts[1::2]]
            found.update(labels)
            self._parts[block_id] = (parts[::2], labels)
        if found != set(markers):
            raise ValueError("not every slot has a marker in readable text")
        self._edit = LocalEdit(path, {k: k for k in self._parts}, profile="standard")
        if template.keys() != self._edit.before.keys():
            raise ValueError("form structure differs from source")
        self._previous: dict[str, list[str]] = {}
        if previous is not None:
            if previous.keys() != markers.keys() or not all(isinstance(v, str) for v in previous.values()):
                raise ValueError("expected one prior value per marker")
            for block_id, (anchors, labels) in self._parts.items():
                old = [previous[label] for label in labels]
                full = anchors[0] + "".join(v + a for v, a in zip(old, anchors[1:]))
                if full != self._edit.before[block_id]:
                    raise ValueError("prior values do not match the source")
                self._previous[block_id] = old
        for key, text in template.items():
            if key not in self._parts and self._edit.before[key] != text:
                raise ValueError("fixed text differs from source")

    def prompt(self, request: str) -> str:
        return self.fields.prompt(request)

    def _prepare(
        self, reply: str, request: str, required: tuple[str, ...]
    ) -> tuple[dict[str, Any], dict[str, str]]:
        import json
        from hashlib import sha256

        parsed = self.fields.parse(reply, request, required=required)
        if not parsed["ok"]:
            return parsed, {}
        if sha256(self._edit.source.read_bytes()).digest() != self._edit.digest:
            return _failure("STALE", "read the changed source again"), {}
        values = parsed["values"]
        changed: dict[str, list[str]] = {}
        changes: dict[str, str] = {}
        for block_id, (anchors, labels) in self._parts.items():
            if values.keys().isdisjoint(labels):
                continue
            old = self._previous.get(block_id)
            if old is None:
                old = _split_slots(self._edit.before[block_id], anchors)
            if old is None:
                return _failure("AMBIGUOUS_SLOT", "confirm the field boundaries", block=block_id), {}
            parts = [anchors[0]]
            for label, previous, suffix in zip(labels, old, anchors[1:]):
                replacement = values.get(label, previous)
                if replacement != previous:
                    changed.setdefault(label, []).append(previous)
                parts.extend((replacement, suffix))
            changes[block_id] = "".join(parts)
        if not changed or set(required) - changed.keys():
            return _failure("INCOMPLETE", "missing required changes"), {}
        fields = [
            {"field": name, "before": before, "after": values[name]}
            for name, before in sorted(changed.items())
        ]
        # Bind the on-screen proposal to both the source and the actual targets.
        detail = json.dumps([fields, changes], sort_keys=True).encode()
        review_id = sha256(self._edit.digest + detail).hexdigest()
        return {"ok": True, "fields": fields, "reviewId": review_id, "reviewRequired": True}, changes

    def preview(
        self, reply: str, request: str, *, required: tuple[str, ...] = ()
    ) -> dict[str, Any]:
        """Show the proposed changes without writing. Keep the previous values local.

        Give the user this preview, then pass its reviewId to apply. The identifier
        detects changed proposals. It does not prove that a human approved them.
        """
        result, _ = self._prepare(reply, request, required)
        return result

    def apply(
        self, reply: str, request: str, *, output: str, required: tuple[str, ...] = (),
        review_id: str | None = None,
    ) -> dict[str, Any]:
        """Write a new draft. Supply review_id to reject changes since preview."""
        import json

        preview, changes = self._prepare(reply, request, required)
        if not preview["ok"]:
            return preview
        if review_id is not None and review_id != preview["reviewId"]:
            return _failure("REVIEW_CHANGED", "check the changed proposal before saving")
        result = self._edit.apply(json.dumps({"changes": changes}), output=output)
        if result["ok"]:
            result["changedFields"] = [entry["field"] for entry in preview["fields"]]
            result["reviewRequired"] = True
        return result
