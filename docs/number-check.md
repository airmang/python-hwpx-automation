# check-numbers: 적힌 합계와 인원·비율 검산

받은 보고서나 다 만든 문서에 **이미 적혀 있는** 숫자가 서로 맞는지 봅니다. 표의 `합계`·`소계`·`총계`
행과 `계` 열을 그 범위의 값으로 다시 더해 보고, 글에 적힌 "20명 중 15명(75%)" 같은 비율을 두 수로
다시 계산합니다. 파일은 읽기만 하며 바꾸지 않습니다. 계산한 합계를 표에 넣는 것은
`table_compute`의 일이고, 그 동작은 그대로입니다.

## 실행

```bash
hwpx check-numbers report.hwpx --json
```

```python
from hwpx_automation.number_check import check_numbers

report = check_numbers("report.hwpx")      # 경로 또는 열어 둔 HwpxDocument
for finding in report.findings:
    print(finding.location, finding.stated, finding.expected, finding.basis)
for hold in report.held:
    print(hold.code, hold.reason)
```

종료 코드는 `0` 맞음 또는 검산할 것 없음, `1` 맞지 않는 값 있음, `2` 사용법·입력 오류,
`3` 판정 보류만 있음입니다.

## 결과

| 키 | 뜻 |
|---|---|
| `status` | `consistent`, `mismatch`, `unverified`(보류가 있고 틀린 값은 없음), `nothing_to_check` |
| `findings` | 맞지 않는 자리. `location`(표 번호·행·열·`cell` 또는 문단 번호), `stated`(기재값), `expected`(계산값), `basis`(더한 칸과 값, 또는 나눈 두 수) |
| `held` | 판정을 보류한 자리와 사유(`code`, `reason`) |
| `checked` | 계산과 맞은 자리 수(`totals`, `ratios`) |
| `modifiesDocument` | 늘 `false` |

표·행·열 번호는 0부터 세고, `cell`은 `B5` 같은 표기입니다. 병합된 칸은 실제 격자 자리로 읽습니다.

## 판정하는 것

- **합계 행**: 이름 칸이 `소계`, `계`, `합계`, `총계`(띄어 쓴 `합 계`, `1학년 계` 포함)인 행. 소계 뒤의 총계는
  소계를 빼고 낱줄만 더해 봅니다(소계들의 합과 같아도 맞는 것으로 봅니다). `계`가 맨 위에 있는 표는
  아래로 읽습니다. 합계 행의 빈칸은 건너뛰고 숫자가 적힌 열만 봅니다.
- **계 열**: 머리글이 `계`·`합계`·`소계`인 열. 같은 표의 다른 행 둘 이상이 "이 열들을 더한 값"임을
  확인해 줄 때만 틀린 행을 알립니다. 확인되지 않으면 보류합니다.
- **인원·비율**: `N명 중 M명(P%)` 꼴. 반올림과 버림 둘 다 맞는 것으로 봅니다(3명 중 1명은 33.3%, 33%).
  부분이 전체보다 크면 알립니다. 표 칸 안의 글도 봅니다.

## 보류하는 것

| `code` | 까닭 |
|---|---|
| `mixed_units` | 더하는 칸과 합계의 단위가 다름(원과 천원 등) |
| `non_numeric_in_range` | 범위에 숫자가 아닌 칸이 있음(`약 4,000`, `미정`) |
| `range_unknown` | 어느 줄·열을 더한 값인지 알 수 없음(합계 칸이 여러 열에 걸침, 여러 열이 하나도 맞지 않음) |
| `ratio_column` | 비율 열이 더해지는 값인지 알 수 없음 |
| `rounding` | 반올림 범위 안팎이라 가릴 수 없음 |
| `denominator_missing` | `15명(80%)`처럼 전체가 같은 문단에 없음 |
| `denominator_zero` | 전체가 0 |
| `table_unreadable` | 표의 병합 구조를 읽지 못함 |

집행률·참여율·증감 같은 독립 비율 열은 더하지 않고 건너뜁니다. `-`와 빈칸은 0으로 봅니다. 천원·억원처럼
큰 단위로 적은 금액, 비율, 평균은 반올림해 적은 값으로 보고 그만큼의 차이는 맞는 것으로 봅니다.

## 한계

- 표의 뜻은 이름과 자리로 짐작합니다. 줄 묶음이 이름 없이 들여쓰기로만 나뉜 표, 합계 이름이 없는 표는
  보지 못하거나 보류합니다.
- 곱(수량 × 단가), 평균, 증감률은 검산하지 않습니다.
- 글의 비율은 위 한 가지 꼴만 봅니다. 문장 여러 개에 걸친 수는 잇지 않습니다.
