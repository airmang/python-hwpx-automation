# check-page-fit: 쪽 맞춤 점검

만든 문서를 한/글에서 열어 "의도한 쪽 수 안에 들어왔는지, 짜투리 줄이 다음 쪽으로
넘어가지 않았는지, 표·그림이 쪽 경계에서 어색하게 잘리지 않았는지"를 눈으로 확인하던
마지막 단계를 자동으로 점검합니다. 한/글이 없어도 돌아갑니다(CI, 서버, 로컬 공통).

기본 판정은 **추정**입니다. python-hwpx의 조판 추정(`hwpx.experimental.estimate_layout`)을
읽어 판정하며, 추정 쪽 수는 한/글과 한 쪽 이상 다를 수 있습니다. 쪽 수나 "N쪽 이내"를
확언하려면 `--oracle auto`(또는 `required`)로 한/글이 있는 곳에서 돌리세요. 그러면 쪽 수와
마지막 쪽 채움을 한/글 렌더로 잽니다([한/글로 확정하기](#한글로-확정하기)).

## 실행

```bash
hwpx check-page-fit out.hwpx --max-pages 2 --json
```

```python
from hwpx_automation.page_fit import check_page_fit

report = check_page_fit("out.hwpx", max_pages=2)   # 경로, 바이트, HwpxDocument
if not report.ok:
    for finding in report.findings:
        print(finding.code, finding.page, finding.message, finding.hint)
```

| 인자 | 뜻 |
|---|---|
| `FILE` | 점검할 `.hwpx` |
| `--max-pages N` (`max_pages`) | 최대 N쪽. 넘으면 `overflow` |
| `--expected-pages N` (`expected_pages`) | 정확히 N쪽. 넘으면 `overflow`, 모자라면 `underflow` |
| `--tail-lines N` (`tail_lines`) | 마지막 쪽에 글이 N줄 이하만 있으면 짜투리. 기본값 3 |
| `--tail-ratio R` (`tail_ratio`) | 마지막 쪽이 본문 높이의 R 이하만 차 있으면 짜투리. 기본값 0.1 |
| `--oracle off\|auto\|required` (`oracle`) | `off`(기본값)는 추정만. `auto`는 닿는 한/글이 있으면 실측, 없으면 추정. `required`는 한/글로 재지 못하면 `unverified` |
| `--json` | 결과를 JSON 한 줄로 출력합니다 |

쪽 수 한도를 주지 않으면 쪽 수는 보고만 하고, 짜투리와 표·개체 경계는 그대로 점검합니다.

## 종료 코드

| 코드 | 뜻 |
|---|---|
| 0 | 맞음(`fit`) |
| 1 | 안 맞음(`overflow`, `clipped`, `split_risk`, `orphan_tail`, `underflow`) |
| 2 | 사용법 오류, 파일이 없거나 HWPX로 읽을 수 없음 |
| 3 | 확인 못 함(`unverified`): 추정이 문서를 따라가지 못함, 또는 `--oracle required`인데 한/글로 재지 못함 |

## 결과

```json
{
  "schemaVersion": "hwpx.page-fit.v1",
  "ok": false,
  "status": "overflow",
  "basis": "layout_estimate",
  "pageCount": 2,
  "pageCountAuthority": "estimate",
  "estimatedPageCount": 2,
  "maxPages": 1,
  "expectedPages": null,
  "lastPageFillRatio": 0.015,
  "lastPageLines": 1,
  "findings": [
    {"code": "page_count_over", "severity": "error", "basis": "layout_estimate", "page": 2, "section": 0, "paragraph": 41,
     "message": "추정 쪽 수가 2쪽으로, 목표 1쪽을 1쪽 넘습니다.", "hint": "...",
     "detail": {"pageCount": 2, "limit": 1, "excessPages": 1}},
    {"code": "orphan_tail", "severity": "warning", "basis": "layout_estimate", "page": 2, "section": 0, "paragraph": 41,
     "message": "마지막 쪽(2쪽)에 글 1줄만 넘어갑니다.",
     "hint": "앞쪽에서 약 3.5 mm 분량(줄 간격·문단 간격·여백·표 행 높이)을 줄이면 1쪽에 들어옵니다.",
     "detail": {"lines": 1, "fillRatio": 0.015, "blank": false, "spillMm": 3.5}}
  ],
  "unverified": [],
  "approximate": [],
  "oracle": {"mode": "off", "used": false, "backend": null, "reason": null},
  "warnings": ["쪽 수와 쪽 나눔은 한/글의 조판이 아니라 엔진의 추정입니다. ..."]
}
```

`status`는 가장 무거운 것 하나이고(아래 표의 위에서 아래 순), 하나하나는 `findings`에 다
있습니다. `page`는 1부터 세는 쪽, `section`·`paragraph`·`table`·`object`는 0부터 세는 원본
위치(구역, 구역 본문의 문단, 그 문단 안의 표·개체 순번), `row`는 0부터 세는 표의 행입니다.
결과에는 문서의 글이 들어가지 않습니다.

| `status` | 발견 코드 | 뜻 |
|---|---|---|
| `unverified` | — | 추정이 문서를 따라가지 못함. `unverified`에 사유, `pageCount`는 `null` |
| `overflow` | `page_count_over` | 쪽 수가 한도를 넘음. 넘친 첫 쪽에서 시작하는 문단을 가리킴 |
| `clipped` | `table_past_page_bottom` | 표가 쪽 본문 아래로 넘어감(글자처럼 취급한 표가 쪽보다 긴 경우 등) |
| | `table_wider_than_column` | 표가 본문 폭을 2 mm 넘게 벗어남 |
| | `object_off_paper` | 그림·도형이 용지 밖으로 나감 |
| | `object_past_page_bottom` | 자리를 차지하는 그림·도형이 쪽 본문 아래로 넘어감 |
| | `object_wider_than_body` | 글자처럼 취급한 그림·도형이 본문 폭을 넘음 |
| `split_risk` | `table_row_split` | 행이 쪽 경계에서 중간에 잘렸는데, 한쪽에 10 mm 이하만 남았거나 한 쪽에 다 들어갈 낮은 행임 |
| | `table_stranded_row` | 세 행 이상인 표의 첫 행만 쪽 끝에 남거나 마지막 행만 다음 쪽으로 넘어감 |
| | `stranded_heading` | 쪽(단) 끝에 제목만 남고, 뒤따르는 내용(빈 문단은 건너뛴 다음 문단·표·개체)이 다음 쪽(단)에서 시작함. 제목은 개요 수준이 있거나 제목 스타일(`개요 N`·`제목`·`Outline`·`Heading`·`Title`)인 문단이다. 그 사이에서 일부러 쪽·단을 나눴거나 구역이 바뀌면 보지 않는다 |
| `orphan_tail` | `orphan_tail` | 여러 쪽 문서의 마지막 쪽에 짜투리(또는 빈 문단)만 넘어감 |
| `underflow` | `page_count_under` | `expected_pages`보다 쪽 수가 적음 |
| `fit` | — | 추정으로 본 문제가 없음 |

`last_page_nearly_full`(info)은 `status`를 바꾸지 않습니다. 쪽 수가 한도와 같고 마지막 쪽이
97% 이상 차 있어, 한/글의 조판이 조금만 길어도 한 쪽 넘어갈 수 있다는 알림입니다.

## 한/글로 확정하기

```bash
hwpx check-page-fit out.hwpx --max-pages 2 --oracle required --json
```

`python-hwpx-automation[oracle]`과 닿는 한/글(Windows의 한/글 COM, 또는 macOS의 한컴오피스
한글)이 필요합니다. [`render-pdf`](render-pdf.md)와 같은 백엔드와 같은 데스크톱 잠금을 씁니다.

- 한/글이 낸 PDF에서 **쪽 수**와 **마지막 쪽 본문이 얼마나 찼는지**(채움 비율, 글 줄 수)를 잽니다.
  그러면 `basis`가 `hancom_oracle`, `pageCountAuthority`가 `hancom`이 되고, 쪽 수 초과와
  짜투리 판정은 이 실측으로 합니다. 추정이 본 쪽 수는 `estimatedPageCount`에 남습니다.
- 머리말·꼬리말(쪽 번호), 쪽 테두리, 좌우 여백에만 놓인 장식·글은 마지막 쪽의 내용으로 세지
  않습니다. 본문보다 넓어 여백으로 삐져나온 표·그림은 셉니다.
- 실측의 `lastPageLines`는 PDF 본문 안에서 글이 선 서로 다른 높이의 수입니다. 표 셀 안의 글도
  세고(추정은 표 밖 본문 줄만 셉니다), 여러 단에서 같은 높이에 선 줄은 한 줄로 셉니다. 그림 안의
  글자는 세지 않습니다. 채움 비율에는 본문 안 도형·표의 아래 끝도 들어갑니다.
- **표·개체 경계 판정은 실측이 아닙니다.** PDF만으로는 표의 행이 어디서 잘렸는지 확정하기
  어려워, 이 항목들은 계속 추정에서 옵니다. 발견 항목마다 `basis`가 붙으니
  `layout_estimate`인 항목은 추정으로 읽으세요. 추정 쪽 수가 한/글과 다르면 그 사실을
  `approximate`에 적습니다(그때 표·개체 항목의 쪽 번호는 어긋날 수 있습니다).
- `oracle` 블록이 실측 여부를 말합니다: `used`, `backend`(`windows`·`mac`), 재지 못했으면
  `reason`. `auto`에서 한/글에 닿지 못하면 추정 결과 그대로이고 `oracle.used`가 `false`입니다.
- 파이썬에서는 `check_page_fit(path, oracle="auto")`. 한/글로 재려면 문서를 경로로
  주어야 합니다(`HwpxDocument`나 바이트는 먼저 저장하세요). 렌더 백엔드 객체를 직접 줄 수도 있습니다.
- 추정이 따라가지 못하는 문서도 한/글로 쪽 수는 잽니다. 다만 본문 자리를 추정에서 읽으므로
  그런 문서의 마지막 쪽 채움은 재지 못하고(`null`), 표·개체는 보지 않았다고 `approximate`에 적습니다.

한/글 2024(13.0.0.653, Windows COM)에서 대조한 결과(2026-12-10): 한 줄 문단으로 쪽 경계를
넘나드는 합성 문서 12건과 표 문서 3건, 저장소의 실제 양식 17건(1~30쪽) 모두 추정 쪽 수와 한/글
쪽 수가 같았고, 마지막 쪽 글 줄 수는 PDF를 따로 센 값과 같았습니다. 렌더는 1쪽 문서 약 3초,
30쪽 문서 약 12초가 걸렸습니다. 이 표본이 일치했다는 뜻이지 추정이 늘 맞는다는 뜻은 아닙니다.

## 문제로 보지 않는 것

- 긴 표가 행과 행 사이에서 다음 쪽으로 넘어가는 것.
- 쪽보다 긴 셀이 쪽을 넘어 이어지는 것(양식 문서의 보통 모습).
- 글 앞·글 뒤로 배치한 개체(직인, 로고, 바탕)가 여백에 놓인 것. 용지 밖으로 나간 것만 알립니다.
- 여러 단으로 짠 쪽에서 단보다 넓은 표.

## 추정의 한계

- `unverified`: 추정이 따라가지 못하는 문서입니다(예: MS Word 호환으로 조판하는 문서, 본문과
  어울리는 개체 옆의 쪽 나눔). 통과로 보고하지 않습니다.
- `approximate`: 추정은 됐지만 보지 못한 요소의 목록입니다(글상자 안의 글, 폭 표에 없는 글꼴,
  자리를 재지 못한 표·개체). `status`는 나머지로 판정한 값이므로, 이 목록이 비어 있지 않은
  `fit`은 그 요소를 뺀 판정입니다.
- 셀 안의 표와 머리말·꼬리말의 표는 쪽 경계 판정에서 빠집니다(바깥 표의 행으로 판정합니다).
- 마지막 쪽만 짜투리를 봅니다. 구역이 끝나는 중간 쪽의 짧은 쪽은 보지 않습니다.
