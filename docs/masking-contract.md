# 가림(`mask`) 계약

이 문서는 글을 돌려주는 도구가 개인정보를 가리는지, 원문을 주는지 정한다.
도구 목록과 각 도구가 원문을 주는 자리는 [`masking-contract.json`](masking-contract.json)에
있고, `tests/test_read_surface_masking.py`가 그 파일과 실제 결과를 견준다. 새 도구가 이
목록 어디에도 없거나, 원문이 나오는 (도구, 자리) 쌍이 목록과 다르면 시험이 실패한다.

## 한 가지 인자

문서 글을 돌려주는 읽기 도구는 모두 같은 `mask` 인자를 받는다. `mask=true`면 결과의 글
값에서 아래 "탐지하는 표기"의 값을 가린다(`010-****-****`처럼). 가리는 함수는 하나다
(`hwpx_automation.handlers.read_export.mask_read_result`, 탐지기는 `detect_pii`).
`document_revision`·`anchor_id`·`location` 같은 식별자는 가리지 않는다.

기본값은 도구가 무엇을 하느냐로 정했다.

- **기본으로 가리는 도구** (`mask=true`가 기본): 문서 글을 통째로 주는 추출·변환 도구.
  `get_document_text`, `hwpx_to_markdown`, `hwpx_to_html`, `hwpx_extract_json`,
  `document_to_markdown`, `document_extract_json`. 원문이 꼭 필요할 때만 `mask=false`를 준다.
- **원문이 계약인 도구** (`mask=false`가 기본): 편집할 자리를 찾고 바꿀 글을 정하는 도구.
  편집에는 원문이 필요하다(가린 글로는 바꿀 글을 맞출 수 없다). `get_paragraph_text`,
  `get_paragraphs_text`, `get_location_text`, `get_table_text`, `get_table_map`,
  `find_cell_by_label`, `find_text`, `get_document_outline`, `get_document_map`,
  `get_document_node`, `query_document_nodes`, `doc_diff`, `scan_form_guidance`,
  `list_form_fields`, `inspect_fill_residue`, `inspect_official_document_style`, 고급 도구
  `package_get_text`, `package_get_xml`, `object_find_by_tag`, `object_find_by_attr`.
  가린 흐름에서는 이 도구들에도 `mask=true`를 준다. 가려도 `location`·`anchor`는 그대로라
  자리 찾기는 된다.
- **가림 인자가 없는 도구**: 양식 채움 계획·검증 도구(`analyze_form_fill`,
  `analyze_template_formfit`, `verify_form_fill`, `score_form_fill`)는 호출자가 준 값과 양식
  이름표를 싣는다. 입력을 먼저 정제한다.
- **문서 글을 싣지 않는 도구**: 개수·판정·서식만 주는 검사 도구와 문서를 읽지 않는 도구.
  목록은 JSON의 `noDocumentText`·`noDocumentInput`. `scan_personal_info`는 가린 예시만 준다.
- **minimal 프로필** `read_outline`: 문단마다 앞 200자를 원문으로 준다. `mask=true`면 가린다.

## 편집 응답

편집 도구의 응답(`semanticDiff`의 before/after, 바꾼 결과)은 바꾼 문단의 원문이다. `dry_run`도
같다. 편집 도구에는 가림 인자가 없다. 가림을 믿는 흐름에서는 편집 응답을 사용자에게 그대로
옮기지 않고, 편집 전후를 `scan_personal_info`로 확인한다. `apply_form_fill`만 응답의 값을
가린다(`responseMasked`). 시험은 `search_and_replace`·`apply_edits`의 dry_run 응답에서 원문이
나오는 자리를 JSON의 `editEcho`와 견준다.

## 탐지하는 표기

가림과 `scan_personal_info`는 같은 탐지기를 쓴다. 아래 표는 JSON의 `detectionFormats`와 같고,
시험이 표의 예마다 탐지 결과를 확인한다(모든 번호는 지어낸 값).

| 예 | 탐지 | 비고 |
|---|---|---|
| `010-5550-0001` | phone | |
| `01055500002` | phone | |
| `010 5550 0003` | phone | 8.1부터 |
| `010.5550.0004` | phone | 8.1부터 |
| `(010)5550-0005` | phone | 8.1부터 |
| `+82-10-5550-0006` | phone | 8.1부터 |
| `０１０-５５５０-０００７` | phone | 전각 숫자, 8.1부터 |
| `010–5550–0008` | phone | 줄표, 8.1부터 |
| `900101-1234567` | rrn | |
| `9001011234567` | rrn | |
| `900101 - 1234567` | rrn | 8.1부터 |
| `900101-5234567` | rrn | 외국인등록번호(뒷자리 5~8), 8.1부터 |
| `synthetic.user@example.com` | email | |
| `synthetic.user＠example.com` | email | 전각 `＠`, 8.1부터 |
| `4111-1111-1111-1111` | card | 검증 숫자(Luhn)가 맞는 16자리 |
| `4111 1111 1111 1111` | card | |
| `4111.1111.1111.1111` | card | 8.1부터 |
| `4111-1111-1111-1112` | 못 잡음 | 검증 숫자가 틀림 |
| `02-555-0123` | 못 잡음 | 유선 번호 |
| `031-555-0123` | 못 잡음 | 유선 번호 |
| `M12345678` | 못 잡음 | 여권 번호 |
| `11-22-333333-44` | 못 잡음 | 운전면허 번호 |
| `성명: 가나다` | name | 맥락형(low): 이름표와 쌍점이 같은 글 안에 있을 때만 |
| `가나다` | 못 잡음 | 이름표 없는 이름(이름표 칸과 값 칸이 나뉜 표 양식) |
| `계좌번호 110-555-012345` | account | 맥락형(low) |
| `주소: 서울 가상구 가상로 1` | address | 맥락형(low) |

표 양식처럼 이름표 칸과 값 칸이 나뉘면 이름은 잡지 못하고, 주소·계좌는 도구가 칸 글을 어떻게
이어 붙이느냐에 따라 잡히기도 놓치기도 한다. 한글 양식의 이름·주소·계좌가 가려진다고 가정하지
않는다.
