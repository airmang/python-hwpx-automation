# 양식 템플릿 (`hwpx_automation.template`)

한/글에서 만든 양식에 `{{이름}}` 같은 변수를 적어 두고, 데이터를 넘겨 문서를 만든다. 지금은 1단계다
([#342](https://github.com/airmang/python-hwpx-automation/issues/342)). 표 줄 반복, 조건, 값 서식은 아직 없다.

```python
from hwpx_automation.template import inspect_template, render_many, render_template

inspect_template("양식.hwpx")["keys"]          # ['점수', '학생.이름']

result = render_template(
    "양식.hwpx",
    {"학생": {"이름": "홍길동"}, "점수": 85},
    output="결과.hwpx",
)
result.ok          # 열기 안전 검사를 통과했고 남은 변수가 없다
result.data        # 만든 문서의 바이트 (output 을 주지 않아도 있다)

render_many("양식.hwpx", df, output_dir="out", filename_pattern="{이름}.hwpx")   # 행마다 한 개
```

## 변수

- 꼴은 메일 머지와 같다: `{{키}}`, `${키}`, `<<키>>`. 이름은 글자나 `_`로 시작하고 글자·숫자·`_`·`.`·`-`를 쓴다(한글 가능).
- 찾는 자리도 메일 머지와 같다: 본문, 표 칸(칸 안의 표 포함), 글상자, 캡션, 머리말, 꼬리말, 각주·미주, 바탕쪽, 덧말.
  메모는 보지 않는다.
- 글자 모양이 달라 여러 런으로 쪼개진 변수도 찾는다. 값은 한 모양으로 들어가고, 그 모양은 표시의 첫 글자(`{`)의 것이다.
  (메일 머지는 값의 글자마다 그 자리에 있던 표시 글자의 모양을 따른다. 이 점이 다르다.)
  줄 바꿈·탭·개체가 사이에 낀 표시는 변수로 읽지 않는다.
  `inspect_template(...)["problems"]`가 그런 표시와 닫히지 않은 `{{`를 알려 준다.
- `{{학생.이름}}`은 먼저 `data["학생.이름"]`을, 없으면 `data["학생"]["이름"]`을 읽는다. 목록은 `{{항목.0.값}}`처럼 번호로 가리킨다.

## 데이터

| 함수 | 받는 것 |
|---|---|
| `render_template` | dict, `.json` 파일 경로(맨 위가 객체), pandas `Series`, 행이 하나인 `DataFrame` |
| `render_many` | `DataFrame`, dict 목록, CSV·JSON·xlsx 파일 경로(메일 머지와 같다). 다른 모양은 `TemplateDataError` |

pandas는 import하지 않는다. 설치되어 있지 않아도 이 모듈은 돈다.

CSV·xlsx 파일은 메일 머지의 읽기를 그대로 써서 칸의 값이 이미 글이다(엑셀의 `85.0`은 `85.0`, 날짜는 `2026-03-02 00:00:00`).
아래 값 규칙은 파이썬 값과 `DataFrame`에만 든다. 엑셀의 숫자·날짜를 규칙대로 넣으려면 `pd.read_excel(...)`로 읽어 넘긴다.

`render_many`의 `filename_pattern`은 행의 맨 위 이름만 쓴다(`{이름}.hwpx`). `{학생.이름}`은 받지 않는다.

값은 글로 바꿔 넣는다.

| 값 | 들어가는 글 |
|---|---|
| `85.0` (정수인 실수) | `85` |
| `3.14` | `3.14` |
| `datetime(2026, 3, 2)`, `Timestamp("2026-03-02")` | `2026-03-02` |
| `datetime(2026, 3, 2, 9, 30)` | `2026-03-02 09:30:00` |
| 줄 바꿈·탭이 든 글 | 한/글의 줄 바꿈·탭 |
| dict·목록 | 거부(`TemplateDataError`). 값 하나를 가리켜야 한다 |

다른 모양(천 단위 쉼표, 날짜 꼴)이 필요하면 지금은 데이터 쪽에서 글로 만들어 넘긴다.

## 빠진 변수

없는 키, `None`, 빈 글, `NaN`·`NaT`·`pd.NA`는 빠진 값이다.

| `missing=` | 동작 |
|---|---|
| `"error"` (기본) | 아무것도 쓰기 전에 `TemplateMissingVariableError`. `keys`에 빠진 이름, `render_many`에서는 `row_index`에 처음 걸린 행 |
| `"blank"` | 빈칸으로 바꾼다. `render_many`는 그 행을 보고서의 `needsReview`에 적는다 |
| `"keep"` | `{{키}}`를 그대로 둔다(`render_template`만) |

## 지키는 것

- 값에 이 양식의 변수 표시가 들어 있거나, 값이 이웃한 값·양식의 글과 만나 변수 표시를 이루면(`{{a}}{{b}}`에 `{`와 `{c}}`)
  거부한다. 표시를 하나씩 차례로 바꾸기 때문에, 그대로 두면 값 안의 표시가 다른 값으로 다시 바뀐다.
- 결과 보고(`result.to_dict()`, `render_many`의 보고서)에는 변수 이름과 수만 있고 값은 없다.
- 변수가 없는 파트(`header.xml`, 그림 등)는 양식의 바이트 그대로다. 변수가 든 구역은 다시 쓴다.
- 저장은 python-hwpx의 저장 기준을 따른다: 편집기 열기 안전 검사가 거부하면 `SaveError`(`open-safety-failed`)로 끝나고
  아무것도 쓰지 않는다. 검사에 걸렸지만 한/글이 여는 것으로 확인된 드문 경우는 python-hwpx가 저장을 허용하며, 그때는
  `result.ok`가 `False`이고 `result.open_safety`에 까닭이 있다. 이미 있던 출력 파일은 `<이름>.bak`으로 남는다.
- `render_many`가 돌려주는 보고서는 메일 머지의 것이다. 맨 위의 `replacedCount`는 바꾼 변수의 수가 아니라 이미 있던 파일을
  덮어쓴 수이고, 바꾼 변수의 수는 `rows[i]["replacedCount"]`다.
- `render_many`의 쓰기는 메일 머지가 한다: 모든 문서를 만들고 검사한 뒤에 쓰고, 같은 파일 이름으로 풀리는 행이 있으면
  쓰기 전에 거부한다.
