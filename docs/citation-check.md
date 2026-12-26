# check-citations: 본문 인용과 참고문헌 대조

본문에 적은 인용과 **참고문헌 목록**이 서로 맞는지 첫 저자와 연도로 견주어 다시 볼 곳을 알려 줍니다.
파일은 읽기만 합니다.

```bash
hwpx check-citations research.hwpx
hwpx check-citations research.hwpx --json
```

```python
from hwpx_automation.citation_check import check_citations

report = check_citations("research.hwpx")
for item in report.findings:
    print(item.code, item.text, item.listed_years, item.location)
```

| `code` | 뜻 |
|---|---|
| `missing_reference` | 본문에서 인용했으나 목록에 그 저자가 없음 |
| `year_mismatch` | 저자는 있으나 연도가 다름. `listedYears`가 목록의 연도 |
| `uncited_reference` | 목록에 있으나 본문에서 부르지 않음 |
| `unconfirmed` | `[확인]`, `[출처 확인]`, `○○` 같은 표시가 남음 |

종료 코드는 `0` 알릴 것 없음, `1` 다시 볼 것 있음, `2` 사용법·입력 오류입니다.

## 읽는 방법

- 목록은 제목이 `참고문헌`, `인용문헌`, `참고자료`, `References`인 마지막 줄 다음부터, `부록`·`붙임`·`별첨` 앞까지입니다.
- 본문에서는 `(김가람, 2025)`, `(김가람 외, 2025; 이나라, 2026)`, `(김가람, 2025, 12쪽)`, `김가람(2025)은`을 읽습니다.
- 목록은 `김가람·이나라(2025). 제목.`과 `김가람, 제목, 출판사, 2025.` 꼴을 읽습니다. 법령이나 누리집처럼 저자와
  연도를 읽지 못한 줄은 판정하지 않고 `unreadReferences`로 돌려줍니다.
- 저자가 목록에 없고 `홍길동(2025)`처럼 이름만 적힌 한글 인용은 `개정(2025)` 같은 말과 구별할 수 없어 세지 않습니다.

## 하지 않는 것

- 그 문헌이 실제로 있는지, 인용한 내용이 맞는지는 보지 않습니다.
- 첫 저자가 같고 연도도 같은 두 문헌은 구별하지 않습니다. `2025a`, `2025b`로 적으면 나눠 봅니다.
- 번호로 다는 인용(`[1]`)은 보지 않습니다.
- MCP 도구는 없습니다. Python과 명령줄로만 씁니다.
