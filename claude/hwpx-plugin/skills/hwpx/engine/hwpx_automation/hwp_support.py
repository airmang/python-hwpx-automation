# SPDX-License-Identifier: Apache-2.0
"""HWP(바이너리) 파일의 읽기 전용 텍스트 추출 유틸리티.

python-hwpx 6.6.0부터 본체가 HWP 5.0 문서를 직접 연다(이 패키지의 최소 지원
본체는 그보다 높다). 그래서 여기서는 OLE2 미리보기 글(PrvText)을 긁지 않고
본체가 읽은 문서 모델의 글을 그대로 쓴다. 표 안의 글도 들어오고 1KB 남짓에서
잘리는 미리보기의 한계도 없다. ``olefile``은 더 필요 없다.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass(slots=True)
class HwpTextSnapshot:
    """HWP 파일에서 추출한 텍스트 스냅샷.

    ``conversion``은 python-hwpx의 변환 보고(``conversion_report``)다: 옮기지 못한 내용
    (``unconverted``), HWPX에 자리가 없어 버린 데이터(``dropped``), 읽으며 건너뛴 손상
    흔적(``damaged``). 모두 비었으면 ``None``."""

    paragraphs: List[str]
    source: str
    conversion: Optional[Dict[str, Dict[str, int]]] = None


def hwp_conversion_payload(report: Any) -> Optional[Dict[str, Dict[str, int]]]:
    """python-hwpx's ``conversion_report`` as a result field, or ``None`` when nothing was lost."""

    if report is None:
        return None
    payload = {
        key: {str(kind): int(count) for kind, count in sorted((getattr(report, key, None) or {}).items())}
        for key in ("unconverted", "dropped", "damaged")
    }
    return payload if any(payload.values()) else None


class HwpBinaryError(RuntimeError):
    """HWP 바이너리 처리 과정에서 발생한 오류."""


#: ``HwpTextSnapshot.source`` for text read through python-hwpx's own HWP 5.0 reader.
CORE_TEXT_SOURCE = "python-hwpx"


def extract_hwp_text(path: Path) -> HwpTextSnapshot:
    """Read the text of an ``.hwp`` document through python-hwpx.

    Each non-blank line of the document's plain text becomes one entry; table
    cells on one row are separated by tabs. Raises :class:`HwpBinaryError` when
    the file is not an ``.hwp`` or python-hwpx cannot open it (distribution or
    password-protected documents, damaged files, HWP 3.0).
    """

    path = Path(path)
    if path.suffix.lower() != ".hwp":
        raise HwpBinaryError(".hwp 파일만 처리할 수 있습니다")

    from hwpx.document import HwpxDocument

    from hwpx.errors import Hwp5ConversionWarning

    try:
        with warnings.catch_warnings():
            # Other warnings stay quiet; what the open could not convert (or read past) is told:
            # the warning reaches the MCP call gate's ``warnings`` and the report is kept (#244).
            warnings.simplefilter("ignore")
            warnings.simplefilter("always", Hwp5ConversionWarning)
            document = HwpxDocument.open(str(path))
            try:
                text = document.text.plain()
                conversion = hwp_conversion_payload(getattr(document, "conversion_report", None))
            finally:
                document.close()
    except Exception as exc:
        raise HwpBinaryError(f"HWP 문서를 읽지 못했습니다: {exc}") from exc

    paragraphs = [line.strip() for line in text.splitlines() if line.strip()]
    if not paragraphs:
        return HwpTextSnapshot(paragraphs=[], source="empty", conversion=conversion)
    return HwpTextSnapshot(paragraphs=paragraphs, source=CORE_TEXT_SOURCE, conversion=conversion)
