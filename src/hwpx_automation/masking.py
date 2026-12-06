# SPDX-License-Identifier: Apache-2.0
"""Whether the tool call being served is masked, and the one way a text is cut short for output.

The dispatch of both profiles decides once per call (:func:`hwpx_automation.configuration.masking_for_call`:
the call's ``mask`` argument, or a server that masks every call) and serves the handler inside
:func:`masking`. Every text a handler cuts to a length goes through :func:`masked_cut`, so a cut never
runs through a personal number before it is masked: cut first, ``010-1234-56`` no longer looks like a
number and passes the detector whole. ``tests/test_text_cut_ratchet.py`` keeps new cuts here.

Import-light on purpose (the light layer cuts texts too): the detector is imported only when a call is
masked.
"""
from __future__ import annotations

import contextlib
from collections.abc import Iterator
from contextvars import ContextVar

__all__ = ["masked_cut", "masking", "masking_requested"]

_MASKING: ContextVar[bool] = ContextVar("hwpx_automation_masking", default=False)


@contextlib.contextmanager
def masking(enabled: bool) -> Iterator[None]:
    """Serve one tool call masked (*enabled*) or not."""

    token = _MASKING.set(bool(enabled))
    try:
        yield
    finally:
        _MASKING.reset(token)


def masking_requested() -> bool:
    """Whether the call being served is masked."""

    return _MASKING.get()


def masked_cut(text: str, limit: int) -> str:
    """*text* cut to *limit* characters, masked first when the call is masked."""

    if _MASKING.get() and text:
        from .office.compliance.pii import DEFAULT_POLICY, mask_pii

        text = mask_pii(text, DEFAULT_POLICY)
    return text[: max(0, limit)]
