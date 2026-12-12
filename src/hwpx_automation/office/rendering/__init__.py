# SPDX-License-Identifier: Apache-2.0
"""Canonical Hancom rendering owner for the automation application layer.

The package owns runtime discovery, renderer execution, serialized worker
policy, fixture orchestration, and visual-QA measurement.  ``python-hwpx``
supplies only renderer-neutral contracts and deterministic geometry helpers.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from hwpx.quality import SavePipeline
from hwpx.quality.rendering import EditMask, VisualReport

if TYPE_CHECKING:
    from .mac_session import HancomBusy, hancom_desktop_lock
    from .oracle import (
        MacHancomOracle,
        NullOracle,
        RenderBackend,
        RenderOracle,
        WindowsComOracle,
        resolve_oracle,
        visual_check,
    )

_ORACLE_EXPORTS = (
    "MacHancomOracle",
    "NullOracle",
    "RenderBackend",
    "RenderOracle",
    "WindowsComOracle",
    "resolve_oracle",
    "visual_check",
)


def __getattr__(name: str) -> Any:
    """Load the Hancom side only when someone asks for it.

    Importing this package eagerly would drag the oracle in behind any import of
    a neutral contract — ``block_splits``, ``detectors``, ``diff`` — because a
    submodule import initialises its package first. Those contracts exist so
    exam typesetting can compute question splits with no renderer present, and
    that promise is worth nothing if reaching them starts one.

    Core's ``hwpx.visual`` used the same lazy hook for the same reason. The move
    to this owner dropped it, and the boundary test caught it.
    """
    if name in _ORACLE_EXPORTS or name in {"HancomBusy", "hancom_desktop_lock"}:
        import importlib

        owner = "oracle" if name in _ORACLE_EXPORTS else "mac_session"
        return getattr(importlib.import_module(f"{__name__}.{owner}"), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted({*globals(), *_ORACLE_EXPORTS, "HancomBusy", "hancom_desktop_lock"})


def _runtime_export(name: str) -> Any:
    """Resolve a lazy export while preserving an explicit runtime patch."""

    value = globals().get(name)
    return value if value is not None else __getattr__(name)


class HancomRenderBackend:
    """Adapt a discovered Hancom render transport to the core check protocol."""

    def __init__(self, oracle: Any) -> None:
        self._oracle = oracle

    def available(self) -> bool:
        return bool(self._oracle is not None and self._oracle.available())

    def check(
        self,
        before_hwpx: str | None,
        after_hwpx: str,
        *,
        edit_mask: EditMask | None = None,
        diff_eps: float = 0.005,
        dpi: int = 150,
        work_dir: str | None = None,
        keep_artifacts: bool = False,
    ) -> VisualReport:
        # Module-dict lookup, not a direct submodule import: a test that
        # patches ``rendering.visual_check`` must still win, and __getattr__
        # only runs when the name is absent from the module dict.
        return _runtime_export("visual_check")(
            before_hwpx,
            after_hwpx,
            oracle=self._oracle,
            edit_mask=edit_mask,
            diff_eps=diff_eps,
            dpi=dpi,
            work_dir=work_dir,
            keep_artifacts=keep_artifacts,
        )


def resolve_hancom_backend(*, dpi: int = 150, **_options: Any) -> HancomRenderBackend:
    """Discover Hancom at the application boundary and return a core backend."""

    return HancomRenderBackend(resolve_hancom_oracle(dpi=dpi))


def resolve_hancom_oracle(*, dpi: int = 150, **_options: Any) -> Any:
    """Return the canonical Hancom transport at the automation boundary."""

    return _runtime_export("resolve_oracle")(dpi=dpi)


def hancom_save_pipeline() -> SavePipeline:
    """A core ``SavePipeline`` whose renderer is Hancom, found only when a policy renders.

    Pass it to ``doc.save(..., pipeline=)`` (python-hwpx 7.0) or to
    :func:`save_gate_report`. The backend factory is called lazily by core, once,
    and only when the quality policy renders (``render_check != "off"``).
    """

    return SavePipeline(oracle_factory=resolve_hancom_backend)


def save_gate_report(
    document: Any,
    target: Any,
    *,
    quality: Any = None,
    pipeline: SavePipeline | None = None,
) -> Any:
    """Save *document* to *target* (a path or a binary stream) through its SavePipeline
    gate and return the gate's ``VisualCompleteReport``, written or refused.

    python-hwpx 7.0 folded ``save_report`` into ``doc.save(target, quality=...)``,
    which returns the receipt (``MutationReport``, the gate's report in ``.quality``)
    and raises ``SaveError`` (``quality-gate-failed``, the report in ``.report``)
    when the gate refuses the archive -- nothing is written then. This returns the
    report either way, as ``save_report`` did, so callers keep reading ``report.ok``.
    *quality* ``None`` is the transparent policy ``save_report`` defaulted to. The
    name of the target picks the format as before (``.hwp`` is HWP 5.0); the
    warning 7.0 adds for HWPX written to another name is not repeated, since the
    callers stage under names of their own. *pipeline* is the gate core runs
    (``doc.save(..., pipeline=)``); ``None`` is core's own, which does not render
    (:func:`hancom_save_pipeline` renders with Hancom). A written save's receipt
    (``MutationReport``) goes to an open ``quality.collect_save_receipts``.
    """

    import warnings

    from hwpx.quality import QualityPolicy

    from ...upstream import stamp_save_dates

    policy = QualityPolicy.transparent() if quality is None else quality
    stamp_save_dates(document)  # dated as Hangul dates a save: ModifiedDate now, CreatedDate kept
    try:
        with warnings.catch_warnings():
            warnings.filterwarnings(
                "ignore", message="Saving HWPX data to a file named", category=UserWarning
            )
            receipt = document.save(target, quality=policy, pipeline=pipeline)
    except Exception as error:  # SaveError("quality-gate-failed") carries the refused report
        refused = getattr(error, "report", None)
        if getattr(error, "code", None) == "quality-gate-failed" and refused is not None:
            return refused
        raise
    from ...upstream import record_save_receipt

    record_save_receipt(receipt)
    for notice in getattr(receipt, "notices", ()):
        if "table-taller-than-page" in notice:
            receipt.quality.warnings.append(notice)
    return receipt.quality


def save_gate_and_publish(
    document: Any,
    target: Any,
    *,
    quality: Any = None,
    pipeline: SavePipeline | None = None,
    backup: bool = True,
) -> Any:
    """:func:`save_gate_report` for a final path: stage privately, then publish.

    The gate saves into a private temporary folder under *target*'s name (so the name
    still picks the format); only bytes the gate let through reach *target*, through the
    publish module (an ``.hwp`` already there refused, a file already there kept as
    ``.bak`` when *backup*). A refused gate writes nothing. Returns the gate's report.
    """

    import tempfile
    from pathlib import Path

    from ...workspace import publish_document_file

    destination = Path(target)
    with tempfile.TemporaryDirectory(prefix="hwpx-gate-") as folder:
        staged = Path(folder) / (destination.name or "document.hwpx")
        report = save_gate_report(document, staged, quality=quality, pipeline=pipeline)
        if staged.is_file():
            publish_document_file(destination, staged, backup=backup)
    return report


__all__ = [
    "HancomBusy",
    "HancomRenderBackend",
    "MacHancomOracle",
    "NullOracle",
    "RenderBackend",
    "RenderOracle",
    "WindowsComOracle",
    "hancom_desktop_lock",
    "hancom_save_pipeline",
    "resolve_hancom_backend",
    "resolve_hancom_oracle",
    "resolve_oracle",
    "visual_check",
]
