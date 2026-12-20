# fit-new-document: 새로 만든 문서의 쪽 맞춤 후보 비교

[쪽 맞춤 점검](https://github.com/airmang/python-hwpx-automation/blob/main/docs/page-fit.md)이 "두 쪽 요청인데 세 번째
쪽에 한 줄이 넘어갔다"고 알릴 때 쓰는 다음 단계입니다. 사용자가 **허용한 범위 안에서만** 줄 간격과 문단 간격을
줄인 후보를 몇 개 만들어 하나씩 다시 점검하고, 문제가 풀리고 새 문제가 없는 가장 덜 줄인 후보만 고릅니다.
그런 후보가 없으면 원본을 그대로 둡니다.

**방금 만든 문서를 위한 것입니다.** 어떤 저장 경로에도 자동으로 걸려 있지 않고, 이 명령을 직접 부를 때만
동작합니다. 외부에서 받은 기관 양식에는 쓰지 마세요. 그 양식의 줄 간격과 문단 간격은 규격일 수 있습니다.

## 실행

```bash
hwpx fit-new-document plan.hwpx --out plan.fitted.hwpx --max-pages 2 \
  --line-spacing-floor 150 --paragraph-spacing-floor 0.5 --json
```

```python
from hwpx_automation.page_fit_candidates import fit_new_document

result = fit_new_document(
    "plan.hwpx", "plan.fitted.hwpx",
    max_pages=2,
    line_spacing_floor=150,          # 줄 간격(%)을 150까지만 줄여도 된다
    paragraph_spacing_floor=0.5,     # 문단 위·아래 간격을 원래의 절반까지만 줄여도 된다
)
result.status, result.chosen, result.output
for candidate in result.candidates:
    print(candidate.to_dict())
```

종료 코드는 `0` 맞췄거나 이미 맞음, `1` 원본 유지, `2` 사용법·입력 오류, `3` 판정하지 못함입니다.

## 동작

1. 원본을 `check_page_fit`으로 점검합니다. 이미 맞으면 끝납니다(`already_fit`).
2. 줄 간격·문단 간격의 아래 한도를 하나도 주지 않았으면 후보를 만들지 않습니다(`not_attempted`).
3. 원본에서 한도까지를 `steps`(기본 4, 최대 8) 단계로 나눠 약한 것부터 후보를 만듭니다. 본문과 표 칸의 문단만
   바꾸며, 줄 간격은 "글자에 따라(%)"인 문단만 줄입니다. 글, 숫자, 일부러 넣은 쪽·단 나눔은 건드리지 않고
   후보마다 원본과 같은지 확인합니다.
4. 후보마다 다시 점검해 쪽 수, 마지막 쪽 채움과 줄 수, 남은 제목 수, 원본에 없던 문제(`newFindings`: 새 잘림
   등), 측정 방식(`basis`)을 기록합니다.
5. 쪽 수 초과와 마지막 쪽 짜투리가 사라지고 새 문제가 없는 **첫** 후보를 골라 `--out`에 씁니다(`adjusted`).
   없으면 아무것도 쓰지 않습니다(`kept_original`). 후보마다 제외한 까닭(`rejectedBecause`)이 남습니다.

원본 파일은 어떤 경우에도 바꾸지 않습니다. `--out`은 원본과 같은 경로일 수 없습니다.

| `status` | 뜻 |
|---|---|
| `adjusted` | 후보를 골라 썼음(`chosen`, `output`) |
| `already_fit` | 원본이 이미 맞음 |
| `kept_original` | 허용 범위 안에서 풀리지 않거나 줄일 간격이 없음 |
| `not_applicable` | 간격으로 풀 문제가 아님(표 잘림, 쪽 수 부족 등) |
| `not_attempted` | 허용 범위를 주지 않음 |
| `unverified` | 원본을 판정하지 못함 |

## 측정 방식

기본은 조판 추정끼리의 비교입니다(`measurement: "layout_estimate"`, `hancomMeasured: false`). 이 결과는 한/글로 잰
것이 아니며 한 쪽 이상 다를 수 있습니다. `--oracle auto|required`를 주면 `check-page-fit`과 같은 방식으로
원본과 후보의 쪽 수·마지막 쪽을 한/글로 잽니다. 원본과 후보를 서로 다른 방식으로 잰 경우에는 비교하지 않고
그 후보를 제외합니다.

## 문단 꼬리 줄

문단 마지막 줄에 한두 글자만 남는 것은 쪽 문제와 따로 알립니다(`tailLines`, 원본 기준). 판정이나 후보 선택에는
들어가지 않습니다.

```python
from hwpx_automation.page_fit_candidates import find_short_tail_lines

for tail in find_short_tail_lines("plan.hwpx", max_chars=2):
    print(tail["section"], tail["paragraph"], tail["tailText"])
```

한 줄짜리 문단(짧은 제목), 제목 문단, 글머리표·번호 목록, 일부러 줄을 바꿔 생긴 마지막 줄은 뺍니다. 표 칸 안의
문단은 보지 않습니다. 조판 추정 기준이며 자동으로 고치지 않습니다.

## 하지 않는 것

- 글을 줄이거나 고쳐 쓰지 않습니다. 글자 크기, 여백, 자간, 표 행 높이도 바꾸지 않습니다.
- 허용 범위 밖으로 줄이지 않습니다. 후보 수는 유한합니다.
- MCP 도구는 없습니다. Python과 명령줄로만 씁니다.
