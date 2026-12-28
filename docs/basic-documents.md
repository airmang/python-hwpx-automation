# basic-document: 기본 양식 6종으로 새 문서 만들기

내용을 JSON으로 적으면 바로 쓸 수 있는 HWPX 문서를 만듭니다. 글자, 표, 도형이 모두 한/글에서 고칠 수 있는 개체입니다.

| 양식 | 키 | 쓰임 |
|---|---|---|
| 운영 계획서 | `operating_plan` | 한 해 사업이나 프로그램의 배경, 내용, 일정, 예산 |
| 결과 보고서 | `result_report` | 행사나 사업의 실적, 만족도, 집행액, 개선할 점 |
| 회의록 | `minutes` | 회의에서 나온 의견, 결정한 것, 할 일 |
| 신청서 | `application` | 이름과 연락처, 고를 것, 개인정보 동의, 서명 |
| 행사 안내문 | `event_notice` | 행사의 때, 곳, 프로그램, 신청 방법 |
| 1쪽 요약 보고 | `one_page_brief` | 결론, 대안 비교, 예산, 일정, 결정할 것 |

모양은 두 가지입니다. 같은 내용으로 둘 다 만들 수 있습니다.

- **기본형**(`standard`): 결재와 제출에 쓰는 공공 문서의 익숙한 모양. 글꼴은 함초롬입니다.
- **디자인형**(`design`): 홍보와 발표에 쓰는 편집 디자인. 넓은 여백, 큰 숫자, 강조색 하나를 씁니다. 글꼴은 맑은 고딕입니다.

![기본형과 디자인형 여섯 가지](assets/basic-documents.png)

색은 `blue`(파랑), `green`(초록), `orange`(주황), `violet`(보라), `ink`(먹색) 가운데 고릅니다. 고르지 않으면 양식마다 정한 색을 씁니다.

## 쓰는 순서

```bash
hwpx basic-document list                                  # 고를 수 있는 양식
hwpx basic-document sample 회의록                         # 완성 예시의 내용(JSON)
hwpx basic-document frame 회의록 > content.json           # 빈 내용 틀
hwpx basic-document create 회의록 --content content.json --look 디자인형 --out 회의록.hwpx
hwpx basic-document create 회의록 --sample --out 예시.hwpx    # 완성 예시 그대로
```

내용 틀에는 칸마다 무엇을 적을지가 `<…>`로 들어 있습니다. 모두 실제 내용으로 바꾸고, 필요 없는 항목은 지우면 됩니다. `<…>`가 하나라도
남아 있거나 칸의 형식이 틀리면 문서를 만들지 않고, 고칠 곳을 모두 알려 줍니다. 칸의 정확한 규칙은 `hwpx basic-document schema 회의록`으로
볼 수 있습니다.

```python
from hwpx_automation.basic_documents import create_basic_document, document_frame, sample_content

content = sample_content("1쪽 요약 보고")
create_basic_document("1쪽 요약 보고", content, look="디자인형", color="초록").save("요약.hwpx")
```

`--json`은 `basic-document` 바로 뒤에 붙입니다. 종료 코드는 `0` 끝남, `2` 사용법·입력 오류입니다. `--out` 파일이 이미 있으면 쓰지 않습니다.

## 알아 둘 것

- 예산은 원 단위 정수로 적습니다. 합계와 집행률은 계산해서 넣고, 단위는 모든 금액이 나누어떨어지는 `만 원`, `천 원`, `원` 가운데 가장 큰 것을
  고릅니다. `programs`의 합계 줄과 `metrics`의 숫자는 적은 그대로 넣으니, 맞는지는 `hwpx check-numbers`로 확인해 주세요.
- 날짜를 `2027-01-14`처럼 적으면 `2027. 1. 14.(목)`으로 바꿔 적습니다. 다른 꼴은 그대로 둡니다.
- 신청서, 행사 안내문, 1쪽 요약 보고는 한 쪽에 맞춘 양식입니다. 내용이 많아 넘칠 것 같으면 알립니다. 이때의 쪽수는 조판 추정이고 한/글의
  쪽수가 아닙니다.
- 디자인형의 계획서와 안내문은 색 면이 넓어 종이로 뽑으면 토너를 많이 씁니다.
- 막대와 도형은 숫자를 고쳐도 길이가 따라 바뀌지 않습니다. 내용을 고쳐 다시 만드세요.
- 받은 양식에 내용을 채우는 일에는 쓰지 않습니다. 그 일은 [양식 템플릿](template.md)과 `hwpx_automation.forms`가 맡습니다.
- 예시의 기관, 행사, 수치는 모두 지어낸 것입니다.
