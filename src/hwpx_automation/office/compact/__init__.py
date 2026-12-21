# SPDX-License-Identifier: Apache-2.0
"""Compact document operations for small (local) models.

A 27B-class local model loses its way among a hundred tools, overflows its
context when it reads a document's structure, and breaks a tool call whose
argument carries a long body. These operations are shaped for it:

* reads return a short id-tagged list: the first 200 characters of each
  paragraph and table cell as written (unmasked unless ``mask`` is given), not
  the document's structure;
* edits take ``{id: new text}`` and return counts and ids, never the result;
* a long body is staged in short chunks (:class:`DraftStore`) and passed on
  by its ``draft_id``, so no single tool argument is long.

The compact functions return JSON values. LocalTask also provides a Python
review object and an optional local chat adapter. File paths resolve inside
the configured workspace. The document work itself is python-hwpx's
(``doc.text.outline`` / ``apply_changes`` / ``replace``,
``hwpx_automation.markdown``); this module adds a workspace, reviewable drafts and a
small model-facing input contract.
"""

from ._local_chat import LocalChat
from ._local_edit import (
    LocalEdit,
    LocalFields,
    LocalSlotEdit,
    edit_intent,
    edit_requested,
)
from ._local_task import LocalDraft, LocalTask
from ._operations import DRAFT_TTL_SECONDS as DRAFT_TTL_SECONDS
from ._operations import (
    DRAFTS,
    DraftStore,
    apply_text_changes,
    create_from_markdown,
    read_outline,
    replace_text,
    stage_text,
    validate_document,
)
from ._operations import MAX_DRAFT_CHARS as MAX_DRAFT_CHARS
from ._operations import MAX_DRAFTS as MAX_DRAFTS
from ._operations import MAX_LISTED_ISSUES as MAX_LISTED_ISSUES

__all__ = [
    "DRAFTS",
    "DraftStore",
    "LocalChat",
    "LocalDraft",
    "LocalEdit",
    "LocalFields",
    "LocalSlotEdit",
    "LocalTask",
    "apply_text_changes",
    "create_from_markdown",
    "edit_intent",
    "edit_requested",
    "read_outline",
    "replace_text",
    "stage_text",
    "validate_document",
]
