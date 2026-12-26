# check-style: 번역투와 어색한 문장 점검

다 쓴 보고서, 가정통신문, 공문에서 **다시 볼 만한 표현**을 위치와 바꿀 말과 함께 알려 줍니다. 사람이 쓴
글이든 AI가 쓴 초안이든 같은 규칙으로 보며, 누가 썼는지는 판정하지 않습니다. 파일은 읽기만 합니다.

## 실행

```bash
hwpx check-style plan.hwpx
hwpx check-style notice.hwpx --kind letter --json
hwpx check-style plan.hwpx --rules rules.json --disable dash
```

```python
from hwpx_automation.style_check import check_style

report = check_style("plan.hwpx", kind="report")   # 경로 또는 열어 둔 HwpxDocument
for item in report.findings:
    print(item.severity, item.category, item.count, item.suggestion, item.locations)
```

`kind`는 `report`(보고서·계획서, 기본), `letter`(가정통신문·안내문), `official`(공문)입니다.

## 결과

- `fix`는 이중 피동이나 공문서 표기처럼 고치면 되는 것, `review`는 문맥에 따라 맞을 수도 있는 것입니다.
- `status`는 `clean`, `review`(살펴볼 것만 있음, `ok`는 `true`), `findings`(고칠 것이 있음)입니다.
- 종료 코드는 `0` 고칠 것 없음, `1` 고칠 것 있음, `2` 사용법·입력·규칙 오류입니다.

## 보는 것

| 갈래 | 규칙 이름 | 예 |
|---|---|---|
| 이중 피동 | `double-passive` | 보여진다, 되어진다 |
| 번역투 | `in-doing`, `in-regard`, `in-need-of`, `possible-to`, `have`, `caused-by`, `through`(한 문단 2번), `about`(한 문단 3번) | ~함에 있어, ~을 필요로 한다 |
| 상투적 표현 | `hedged-ending`, `significance`, `announcing`, `not-just`, `connector`(문서 5번) | ~라고 할 수 있다, 핵심은 |
| 빈 꾸밈말 | `empty-modifier`(문서 6번), `doubled-comparative`, `ornament` | 다양한, 체계적으로, 보다 더 |
| 홍보 말투 | `promotion` | 놓치지 마세요 |
| 문장 부호 | `emoji`, `dash`, `exclamation`(뒤의 둘은 보고서·공문만) | 이모지, 줄표, 느낌표 |
| 표기(공문만) | `time-12h`, `time-one-digit`, `range-tilde` | 오후 2시, 9:00, 3. 2. ~ 3. 6. |
| 긴 문장 | `long-sentence` | 120자를 넘는 문장 |
| 끝맺음 | `mixed-endings`(보고서·공문만) | 한 목록이나 표의 한 열에 '~한다.'와 '~함' |

따옴표(“ ”, ‘ ’, 「 」, 『 』, " ") 안의 인용과 웹 주소는 세지 않습니다. 날짜, 금액, 항목 기호, 붙임, 쌍점
띄어쓰기는 공문 표기 검사(`lint_official_text`)가 봅니다.

## 규칙 더하기

```json
{
  "rules": [{"id": "our-term", "pattern": "학생들", "why": "우리 기관은 '학생'으로 씁니다.",
             "suggestion": "'학생'", "severity": "fix", "kinds": ["report"]}],
  "disable": ["exclamation"],
  "exclude": ["다양한 가족 지원 사업"],
  "sentenceMax": 100
}
```

`pattern`은 정규식입니다. `atLeast`(몇 번부터 알릴지)와 `scope`(`paragraph`, `document`)도 쓸 수 있습니다.
기본 규칙과 같은 `id`를 주면 그 규칙을 대신합니다. `exclude`에는 사업 이름처럼 바꿀 수 없는 말을 적습니다.

## 하지 않는 것

- 문장을 고치지 않습니다. 정해진 표현을 찾을 뿐 문맥을 이해하지 못하므로, `review`는 사람이 정합니다.
- 맞춤법 전체를 보지 않습니다.
- MCP 도구는 없습니다. Python과 명령줄로만 씁니다.
