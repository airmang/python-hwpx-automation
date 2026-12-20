# check-wording: 확정 문구와 용어 혼용 점검

기안문이나 계획서를 고친 뒤, **손대면 안 되는 문장**이 그대로 남았는지와 **같은 것을 다른 말로 섞어
썼는지**를 위치와 함께 알려 줍니다. 무엇이 확정 문구이고 어떤 용어들이 같은 말인지는 사용자가
정해 줍니다. 파일은 읽기만 하며 바꾸지 않습니다.

## 실행

```bash
hwpx check-wording plan.hwpx --rules rules.json --json
hwpx check-wording plan.hwpx --locked "사업비는 150만 원 이내로 지급한다." --same-terms "디지털 도우미,디지털 지원단"
```

```python
from hwpx_automation.wording_check import check_wording

report = check_wording(
    "plan.hwpx",                                   # 경로 또는 열어 둔 HwpxDocument
    locked=["사업비는 150만 원 이내로 지급한다."],
    term_groups=[["디지털 도우미", "디지털 지원단"]],
    exclude=["디지털 지원단 운영 규정"],
)
for item in report.locked:
    print(item.status, item.locations, item.differences)
```

규칙 파일은 다음 꼴입니다. 모든 키는 생략할 수 있습니다.

```json
{
  "locked": ["사업비는 150만 원 이내로 지급한다.", {"id": "deadline", "text": "신청은 3월 14일까지 받는다."}],
  "termGroups": [["디지털 도우미", "디지털 지원단"], {"name": "기관 이름", "terms": ["본교", "우리 학교"]}],
  "exclude": ["디지털 지원단 운영 규정"],
  "ignoreQuoted": true,
  "requiredTerms": [{"criterion": "사업 타당성", "terms": ["목적", "필요성"]}]
}
```

종료 코드는 `0` 알릴 것 없음, `1` 문구가 바뀌었거나 없거나 용어가 섞임, `2` 사용법·입력·규칙 오류입니다.

## 확정 문구

| `status` | 뜻 |
|---|---|
| `preserved` | 그대로 있음. 공백·줄바꿈만 다르면 `whitespaceOnly`가 `true` |
| `changed_suspected` | 닮은 문장은 있으나 다름. `found`(찾은 글), `differences`(달라진 조각), `numbersChanged`(숫자가 달라짐), `similarity` |
| `missing` | 닮은 문장도 없음 |

- 비교는 공백과 줄바꿈을 빼고 합니다. 한 문구가 두 문단에 나뉘어 있어도 찾습니다.
- `differences`는 숫자를 통째로 한 조각으로 봅니다: `150` → `100`.
- 닮음이 0.6 미만이면 `missing`입니다. "변경 의심"은 가장 닮은 한 곳을 가리키는 것이며, 그 문장이 정말
  같은 문장을 고친 것인지는 사람이 확인해야 합니다.
- `locations`에는 `where`(`body`, `cell`, `header`, `footnote` 등), 본문이면 `paragraph`, 표 안이면
  `table`·`row`·`column`(0부터), 앞뒤 글 `excerpt`가 들어갑니다.

## 용어 혼용

사용자가 지정한 묶음만 봅니다. 묶음에서 둘 이상이 쓰였으면 `mixed`가 `true`이고, 용어마다 횟수와
위치를 돌려줍니다. 어느 쪽으로 맞출지는 정해 주지 않습니다.

- 띄어쓰기가 달라도 같은 용어로 셉니다(`디지털 도우미` = `디지털도우미`).
- 긴 용어가 먼저입니다. `방과후학교`는 `방과후`로 또 세지 않습니다.
- 따옴표(“ ”, ‘ ’, 「 」, 『 』, " ", ' ') 안의 인용은 세지 않습니다. `ignoreQuoted`를 `false`로 주면 셉니다.
- `exclude`에 적은 구절(규정 이름, 고유 명칭 등) 안에 든 용어는 세지 않습니다. 세지 않은 횟수는 `excluded`입니다.

## 심사 항목별 필수어

`requiredTerms`는 항목마다 필수어가 **어디에 나오는지만** 돌려줍니다(`count`, `locations`). 단어가 있다고
그 항목을 충족했다고 판정하지 않으며, `status`와 종료 코드에도 들어가지 않습니다.

## 하지 않는 것

- 같은 말인지 스스로 짐작하지 않습니다. 묶음을 주지 않으면 용어는 보지 않습니다.
- 문서를 고치지 않습니다.
- MCP 도구는 없습니다. Python과 명령줄로만 씁니다.
