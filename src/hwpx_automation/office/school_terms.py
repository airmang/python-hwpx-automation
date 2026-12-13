# SPDX-License-Identifier: Apache-2.0
"""학교 문서 어휘: 범용 기능의 기본값에 호환을 위해 더해지는 낱말을 한곳에 모은다.

범용 기능(양식 안내문 판정, 양식 구조 분석, 운영계획서 점검)의 기본값에는 학교 양식에서
나온 낱말이 섞여 있었다. 기본값이 내는 결과를 바꾸지 않으려고 낱말은 그대로 쓰되, 어느
것이 학교 낱말인지 보이도록 여기로 옮겼다. 범용 모듈은 자기 범용 어휘에 이 모듈의 값을
더해 기본값을 만든다. 학교 낱말을 새로 더할 때도 범용 모듈이 아니라 여기에 적는다.

이 모듈은 낱말만 담는다. 다른 모듈을 import 하지 않는다.
"""

from __future__ import annotations

__all__ = [
    "FORM_INSTRUCTION_PATTERN",
    "OPERATING_PLAN_CURRICULUM_SECTION",
    "OPERATING_PLAN_ORGANIZATION_LABELS",
    "OPERATING_PLAN_PLACEHOLDER_PATTERNS",
    "TEMPLATE_LOCK_KEYWORDS",
]

#: 평가계획 양식의 작성 안내 문구 (``form_fill.guidance.is_form_instruction`` 의 정규식 조각).
FORM_INSTRUCTION_PATTERN = r"교과별로\s*수정|교과별\s*특성이\s*드러나게|추정분할점수"

#: 학교 서식에서 고치면 안 되는 자리의 낱말 (양식 구조 분석의 잠금 낱말 기본값에 더해진다).
TEMPLATE_LOCK_KEYWORDS = ("교훈", "학교장")

#: 운영계획서 점검에서 기관 이름 줄로 보는 학교 라벨.
OPERATING_PLAN_ORGANIZATION_LABELS = ("학교명", "학 교 명")

#: 운영계획서 점검의 필수 섹션 가운데 학교 신청서에만 있는 것: (섹션 키, 찾는 낱말).
OPERATING_PLAN_CURRICULUM_SECTION = ("curriculum", ("교육과정", "편제표", "교과"))

#: 운영계획서 점검에서 채우지 않은 자리로 보는 학교 신청 양식의 표시.
OPERATING_PLAN_PLACEHOLDER_PATTERNS = (r"\(학교상황",)
