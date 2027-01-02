# Changelog

## [Unreleased]

### Added

- `scripts/agent_choice_eval.py`(개발용, 배포 파일에 들지 않음): 실제 에이전트에게 HWPX 편집을 맡겨 스스로 고른 도구와 결과의 정확성을
  따로 잰다(#409). 첫 실측과 한계는 `docs/agent-choice-eval.md`에 있다.
- 기본 양식 6종: `hwpx_automation.basic_documents`와 `hwpx basic-document`. 운영 계획서, 결과 보고서, 회의록, 신청서, 행사 안내문,
  1쪽 요약 보고를 JSON 내용으로 만든다. 같은 내용으로 누구나 쓰는 기본형(`standard`), 홍보·발표용 디자인형(`design`), 관공서 결재·제출용
  공공기관형(`public`)을 고르고,
  색은 다섯 가지다. 양식마다 빈 내용 틀, 완성 예시, JSON Schema가 있고, 채우지 않은 칸이 남으면 문서를 만들지 않는다.
  모양을 고르지 않으면 `create`는 문서를 만들지 않고 사용자에게 물어볼 말과 추천을 알려 준다. `--look auto`는 추천하는 쪽으로 만든다.
- `scripts/preview_regression.py`(개발용, 배포 파일에 들지 않음): 이전 배포판을 따로 설치해 같은 Chromium으로 두 판의 미리보기를 쪽 그림으로
  찍고, 달라진 쪽을 찾는다(#384). 줄이 시작하는 자리가 같아도 형광펜·글꼴·그림이 달라지면 잡는다. 한/글 PDF가 옆에 있으면 한/글에
  가까워졌는지(`better`) 멀어졌는지(`worse`) 가리고, 없으면 `unjudged`로 남긴다. `--check`는 나빠진 쪽이 있으면 1, 확인하지 못한 것이
  있으면 2로 끝난다. 기존 `preview_fidelity.py`는 그대로다.
- 문장 점검: `hwpx_automation.style_check`와 `hwpx check-style`. 번역투, 이중 피동, 빈 꾸밈말, 상투적 끝맺음, 긴 문장, 한 목록 안에
  섞인 끝맺음을 위치와 바꿀 말과 함께 알린다. 갈래(`report`, `letter`, `official`)마다 규칙이 다르고, 사용자 규칙 파일을 더할 수 있다.
  고칠 것(`fix`)과 살펴볼 것(`review`)을 나누며 `review`만 있으면 종료 코드는 0이다. 문서는 고치지 않는다.
- 인용 점검: `hwpx_automation.citation_check`와 `hwpx check-citations`. 본문의 `(저자, 2025)`·`저자(2025)`를 참고문헌 목록과 견주어
  목록에 없는 인용, 연도가 다른 인용, 부르지 않은 문헌, 남아 있는 `[확인]` 표시를 알린다.
- 사진 위치 정보 지우기: `hwpx_automation.image_location_removal`과 `hwpx remove-photo-location`. 문서 속 사진의 GPS 정보만 지운
  사본을 새 파일로 쓴다. 화질, 회전 정보, 원본 파일은 그대로다(#363의 남은 일).
- 디자인 보고서에 블록 다섯 가지를 더했다: `callout`(참고·근거·유의 상자), `timeline`(추진 경과), `bars`(항목별 막대),
  `likert`(설문 응답 비율), `prepost`(사전·사후 값과 차이). 모두 한/글에서 고칠 수 있는 표와 도형이다.
- 줄 끝 다듬기: `hwpx_automation.line_tidy`와 `hwpx tidy-lines`. 줄 끝에서 갈라지는 날짜(`2026. 10. 1.`, `11월 3일`)와 숫자·단위(`30 명`)를
  묶고, 마지막 줄에 한두 글자만 남은 문단은 자간을 최대 5% 조여 윗줄로 올린다. 줄이 바뀌는 자리는 조판 추정으로 본다.
  계획(plan)이나 마크다운으로 문서를 새로 만들 때도 적용한다. 받은 문서를 고치는 경로에는 적용하지 않는다.

- 양식 채움이 빈 칸의 아주 작은 글자 크기(8pt 미만)를 물려받으면 알린다. `hwpx.formfill.v1`은 분석과 결과의 `smallText`, 결과의
  `review_required`로, 혼합 양식 계획은 `SmallTextWarning` 경고로 알린다. 크기를 바꾸지는 않는다(#406).

### Changed

- 새 문서의 쪽 경계: 제목, 표 제목, 단위 표시, 범례가 쪽 끝에 홀로 남지 않고 뒤따르는 표나 글과 같은 쪽에 놓인다. 긴 표는 통째로
  다음 쪽에 밀려 앞쪽을 비우지 않고 쪽을 넘어 이어지며 머리행을 되풀이한다. 쪽 끝에 제목이나 머리행만 남게 되면 그 표는 통째로 넘긴다. 상자 뒤 간격 문단만 남은 빈 마지막 쪽이 생기지 않는다.
- 마크다운과 계획으로 만드는 여섯 열 이상의 표는 내용이 다 들어가지 않을 때 가장 긴 낱말이 안 갈라지게 열 너비를 먼저 정하고, 그래도
  모자라면 글자를 9pt까지 줄인다. 다섯 열 이하는 전과 같다.
- 디자인 보고서의 본문은 글자 단위가 아니라 낱말 단위로 줄을 바꾼다. 표 칸은 전과 같다.

### Fixed

- 양식 채움과 표 칸 쓰기: 위에서 내려온 세로 병합이 지나는 행의 칸을 격자 좌표로 찾는다. 전에는 그 행에 든 칸의 순서로 찾아, 분석이 찾은 칸을
  적용하다 `IndexError`로 멈추거나 채우기 전 값과 서식을 옆 칸 것으로 보고했다. `set_table_cell_text`와 병합 칸 나누기도 같다(#421).
- `apply_document_commands`: 표 칸 문단(중첩 표의 칸도)에 `set`으로 `alignment`, `lineSpacingPercent`, `keepWithNext`,
  `breakBefore`를 주면 `not_found`(`paragraph is detached`)로 거부되던 것을 고쳤다(#401, yimsemin 님 제보). 본문 문단 번호로
  바꿔 넘기던 것을 문단 객체 그대로 python-hwpx에 넘긴다. 지정한 문단만 바뀐다.
- `hwpx.formfill.v1` 양식 채움: 문단의 `text`를 `CanonicalFormFillInput` 모델로 주면 빈 값이 적히던 것을 고쳤다. dict, JSON 문자열, 모델이
  같은 값과 서식 정책이 된다. `null`은 값이 없는 것으로 보며 `None`이라는 글자를 적지 않는다(#410).
- `hwpx.formfill.v1` 양식 채움: 자리표시자가 본문에 없거나 서식이 다른 조각에 걸쳐 다 바꾸지 못하면 `ready`로 끝내지 않고 `blocked`와
  사유(`reason_code`), 건수를 돌려준다. 이때 결과 파일을 만들거나 덮어쓰지 않는다(#411).
- `hwpx.formfill.v1` 양식 채움: 분석한 뒤 내용이 달라진 원본에는 이전 매핑을 쓰지 않고 `source_changed_since_analysis`로 멈춘다. 내용이
  같으면 경로가 달라도 된다. `canonical_input`을 다시 주면 지금 원본으로 매핑을 새로 만든다. 해시가 없는 계획은 전처럼 적용하고
  `source.matches_analysis`를 `null`로 알린다(#412).
- 저장 거부 안내: 문서 구조 때문에 저장을 거부했을 때 디스크와 권한을 확인하라고 하지 않고 원인마다 할 일을 알린다(#407).
- 사진 위치 정보 점검: PNG의 압축된 XMP(`zTXt`, 압축 `iTXt`)도 풀어서 본다. 풀 수 없거나 한도를 넘으면 정상이 아니라 미확인으로 알린다.
  압축된 글 속 위치는 지우지 않고 `notCleaned`에 남긴다(#405).
- MCP 리소스에 `hwpx://contract/api-index`를 더했다. 설치된 python-hwpx에 이 문서가 없으면 목록에 올리지 않는다(#408).

## [8.3.4] - 2026-12-27

### Fixed

- 미리보기: 시험지처럼 수식과 떠 있는 도형이 많은 문서가 제자리에 그려진다. 줄 속 수식은 글과 같은 밑선에 서고 뒤 글이 그 폭만큼
  비켜난다(표 칸 안도 같다). 문단을 기준으로 놓은 글 앞·글 뒤 개체는 `hp:pos`의 오프셋 자리에 놓인다. 곡선은 점을 지나는 곡선으로,
  점선과 파선은 그대로 그린다. 수식은 문서에 적힌 크기로 그리고, 극한·합·곱의 범위는 기호의 위아래에 둔다.
  쪽마다 되풀이되는 머리행의 수식과 도형도 쪽마다 그리고, 너비가 다른 단에서도 제 단에 놓는다.
- 미리보기: 글자처럼 놓인 표 안의 도형을 바깥 줄의 폭에도 세어 쪽이 넓어지던 것을 고쳤다. 쪽을 넘어 이어지는 칸에서도 도형 뒤 글이
  비켜난다. 문서에 터무니없이 큰 수가 적혀 있어도 멈추지 않는다.

## [8.3.3] - 2026-12-22

### Fixed

- 미리보기: 크기를 늘린 묶음의 구성원(제목 상자의 그림과 글)이 제 크기와 자리를 못 얻어 본문을 덮던 것을 고쳤다. 엔진이 구성원의
  자리를 주지 않으면 파일의 행렬을 차례로 곱해 묶음 상자 안의 자리에 놓는다. 줄보다 넓어 엔진이 가로 자리를 주지 않는 묶음도 같다.
  돌리거나 뒤집은 구성원은 전처럼 근사로 그리고 한계에 센다.
- 미리보기: 그림의 형식을 확장자가 아니라 앞 바이트로 정한다. 이름은 `.png`인데 내용이 JPEG인 그림이 `⟦그림 N⟧`으로 나오지 않는다.
- 미리보기: 세로 배치가 근사인 쪽에서 묶음이 종이 좌표만큼 더 밀려 본문을 덮지 않는다. 세로는 흐름대로, 가로는 단에서 떨어진 만큼 놓인다.
- 미리보기: 양쪽 정렬 문단에서 강제 줄바꿈으로 끝난 줄을 벌리지 않는다. 한/글 2024에서 쟀다(배분·나눔 정렬은 벌어진다).

### Documentation

- README 맨 위 소개에 8.3.2에서 새로 생긴 기능(양식 템플릿, 쪽 맞춤·숫자·문구·인쇄 점검, 사진 위치 정보, 디자인 보고서 블록, 로컬 모델 초안, 새 버전 안내)을 묶은 절을 더했다.

## [8.3.2] - 2026-12-21

### Added

- `hwpx_automation.office.compact`에 로컬 모델용 파이썬 API `LocalTask`·`LocalDraft`·`LocalChat`과 `LocalEdit`·`LocalFields`·
  `LocalSlotEdit`·`edit_intent`·`edit_requested`를 더했다. 호스트가 정한 칸과 표에만 값을 넣고, 메모에서 뽑은 값은 메모에 글자
  그대로 있는 것만 받는다. 초안은 `preview()`로 검토한 뒤 `save_copy(새경로, review_id=...)`로 새 사본에만 저장하고 기존 파일은
  덮어쓰지 않는다. 이름이 같은 칸과 CSV는 모델을 부르지 않는다. `LocalChat`은 127.0.0.1의 Ollama(`api="ollama"`)와 OpenAI 호환 서버(`api="openai"`, 기본 포트 8080)에만 연결하며
  모델이나 서버를 설치하지 않는다. MCP 도구 목록은 그대로다. 검토 번호는 같은 초안인지 확인할 뿐이고 사람의 승인은 호출하는
  쪽이 받아야 한다. 프리셋은 Ollama의 `e2b`·`e4b`뿐이다. `LocalChat.discover()`는 그 두 서버에 설치된 모델 목록만 읽고, `LocalChat.auto()`는 고른 모델 하나를 합성
  자료로 시험해 메모용·열 연결용 설정을 정한 뒤 설정 이름만 `~/.cache/hwpx-automation`에 7일까지 둔다. 둘 다 부를 때만
  동작한다. 쓰는 법과 한계는 `docs/local-task.md`.
- 문서: 로컬 모델 초안 기능을 모델 4종으로 잰 결과와 사례별 기록을 더했다. 표의 행을 메모에 섞지 않고 따로 주면 Gemma 4 E4B의
  복합 문서 일치가 34건 가운데 5건에서 30건으로 오른다는 것과 권하는 입력 방식을 적었다. [docs/local-task-results.md](https://github.com/airmang/python-hwpx-automation/blob/main/docs/local-task-results.md).
- 디자인 보고서 표(`design`이 있는 v1의 `table` 블록)에 `"widths_mm": "auto"`를 줄 수 있다(#361). 머리글과 본문 글에 맞춰 열
  너비를 정한다. 숫자·금액·날짜만 든 열은 값이 한 줄에 들어가는 너비를 받고, 글이 든 열이 남은 너비를 나눠 가진다. 열마다
  12mm 이상, 합계 170mm다. `widths_mm`를 생략하면 전처럼 균등하게 나누고, 직접 준 너비는 그대로 쓴다. 너비는 글자 폭 추정이며
  한/글에서 잰 값이 아니다.

- 디자인 보고서에 사진과 캡션을 넣을 수 있다(#366). `design`이 있는 v1에 `image`(한 장)와 `image_grid`(1~12장, 한 줄에 1~3장)
  블록이 더해진다. 요약 → 사진과 캡션 → 예산표를 한 요청에 담을 수 있다. 작업 폴더 정책·20MiB 한도·그림 검사는 다른 생성 경로의
  것을 그대로 쓰고, 없는 파일이나 그림이 아닌 파일은 검증에서 자리(`blocks[2].images[1].path`)와 함께 알린다. 사진은 비율을
  지키고, 사진과 캡션은 쪽에서 나뉘지 않는 표의 한 칸에 함께 들어간다. `build_image_grid`의 결과를 그대로 넣을 수 있다. v2의
  `image_grid`는 그대로다.
- 디자인 보고서에 2×2 행렬과 SWOT 블록이 더해진다(#370). `matrix`(영역 네 개의 제목·항목, 선택 축 이름)와 그 구성을 다시 쓰는
  `swot`. 모든 글은 표 칸의 문단이라 한/글에서 바로 고칠 수 있고, 영역은 테두리 선으로 나뉜다. 한 쪽에 들어가지 않는 영역은
  검증에서 이름과 함께 알린다.
- 숫자 대조(#362): 저장된 문서에 이미 적힌 합계와 인원·비율을 읽기만 하고 검산한다. `hwpx_automation.number_check.check_numbers(문서)`와
  명령 `hwpx check-numbers report.hwpx --json`(종료 코드 0 맞음, 1 맞지 않음, 2 입력 오류, 3 판정 보류). 표의 `합계`·`소계`·`총계`
  행과 `계` 열을 병합을 반영한 실제 칸 자리로 다시 더하고, 글의 "20명 중 15명(75%)"을 다시 계산해 표·칸 또는 문단 위치, 기재값,
  계산값, 더한 칸을 돌려준다. 소계는 총계에 두 번 더하지 않고, 집행률 같은 독립 비율은 더하지 않는다. 단위가 섞였거나 범위를 알 수
  없거나 분모가 없으면 틀렸다고 하지 않고 사유와 함께 보류한다. 파일은 바꾸지 않으며 `table_compute`의 동작은 그대로다. MCP 도구
  계약은 그대로다(도구 추가 없음). 공개 모듈 220 → 221. [docs/number-check.md](docs/number-check.md).

- 문구 점검(#369): 확정 문구가 그대로인지와 같은 말을 섞어 썼는지를 위치와 함께 알린다.
  `hwpx_automation.wording_check.check_wording(문서, locked=…, term_groups=…)`와 명령
  `hwpx check-wording plan.hwpx --rules rules.json --json`(종료 코드 0 알릴 것 없음, 1 바뀜·없음·혼용, 2 입력 오류). 확정
  문구는 `preserved`·`changed_suspected`·`missing`으로 나누고, 공백·줄바꿈만 다른 경우(`whitespaceOnly`)와 숫자가 달라진
  경우(`numbersChanged`)를 구별해 찾은 글과 달라진 조각(`150` → `100`)을 돌려준다. 용어는 사용자가 지정한 묶음만 보며 따옴표
  안의 인용과 `exclude`로 준 구절은 세지 않는다. 심사 항목별 필수어는 나온 위치만 돌려주고 충족 여부를 판정하지 않는다. 파일은
  바꾸지 않는다. MCP 도구 추가 없음. [docs/wording-check.md](docs/wording-check.md).

- 인쇄 점검(#368): 저장된 문서가 종이에서 읽히는지와 그림이 선명하게 나오는지를 한/글 없이 서식만으로 본다.
  `hwpx_automation.print_check.check_print(문서, policy=…)`와 명령 `hwpx check-print notice.hwpx --json`(종료 코드 0 알릴 것
  없음, 1 있음, 2 입력 오류, 3 측정하지 못한 자리만 있음). 실제 글이 든 런의 글자색·바탕색·크기로 명도 대비가 낮은 글과 작은
  글을, 한 표 안에서 흑백으로 구별하기 어려운 채우기 쌍을, 허용 목록 밖의 글꼴(목록을 줬을 때)을, 놓인 크기 기준 해상도가 낮은
  그림과 가로세로 비율이 달라진 그림을 따로 알린다. 빈 문단은 보지 않고, 자른 그림은 보이는 화소만 세며 회전은 비율 변경으로
  보지 않는다. 바탕을 확정할 수 없는 글(글상자 안, 그러데이션 칸)과 화소 수를 읽지 못한 그림은 통과시키지 않고 `unmeasured`로
  돌려준다. 기준은 `PrintPolicy`(글자 8pt, 명도 대비 3.0, 그림 150dpi)로 바꾼다. 파일은 바꾸지 않는다. MCP 도구 추가 없음.
  [docs/print-check.md](docs/print-check.md).

- 새로 만든 문서의 쪽 맞춤 후보 비교(#367). `hwpx_automation.page_fit_candidates.fit_new_document(원본, 출력, max_pages=…,
  line_spacing_floor=…, paragraph_spacing_floor=…)`와 명령 `hwpx fit-new-document plan.hwpx --out fitted.hwpx --max-pages 2
  --line-spacing-floor 150 --json`(종료 코드 0 맞춤·이미 맞음, 1 원본 유지, 2 입력 오류, 3 판정 불가). 사용자가 허용한 줄
  간격·문단 간격의 아래 한도까지를 유한한 단계(기본 4, 최대 8)로 줄인 후보를 만들어 다시 점검하고, 쪽 수 초과와 마지막 쪽
  짜투리가 사라지고 새 문제가 없는 가장 덜 줄인 후보만 따로 쓴다. 원본 파일, 글·숫자, 일부러 넣은 쪽 나눔은 바꾸지 않는다.
  후보마다 쪽 수, 마지막 쪽 채움, 남은 제목, 새로 생긴 문제, 측정 방식을 돌려주며, 추정끼리 비교한 결과에는 한/글 실측 표시를
  하지 않는다(`hancomMeasured: false`). 풀리지 않거나 판정할 수 없으면 원본을 그대로 둔다. 어떤 저장 경로에도 자동으로 걸지
  않았다(받은 양식·패치 저장은 그대로). 문단 꼬리 줄은 `find_short_tail_lines`가 따로 알린다(짧은 제목·목록·일부러 바꾼 줄
  제외). MCP 도구 추가 없음. 공개 모듈 222 → 225(문구 점검, 인쇄 점검 포함).
  [docs/page-fit-candidates.md](docs/page-fit-candidates.md).

- 개인정보 검사가 넣은 사진의 위치(GPS) 메타데이터를 확인한다(#363). `scan_personal_info(filename)` 결과에 `imageMetadata`가
  더해진다: 위치 태그가 남은 사진 수(`withLocation`, 문서에 쓰인 것 `withLocationInUse`와 패키지에만 남은 것
  `withLocationUnused`), 그 사진의 식별자(`imagesWithLocation`), 확인하지 못한 사진(`imagesNotChecked`). 태그가 있는지만 알리고
  위치 값은 읽지도, 결과·로그·오류문에 넣지도 않는다. JPEG(EXIF·XMP), PNG, WebP, TIFF, GIF를 디코더 없이 읽고, 지원하지 않는
  형식·깨진 파일·크기 한도(64MB) 초과·암호화된 사진은 깨끗하다고 하지 않고 `notScanned`에 사유와 함께 싣는다. 원본은 바꾸지
  않는다. `total`과 기존 키는 그대로이고 도구 계약(인자·설명)도 그대로다. Python에서는
  `hwpx_automation.image_metadata.scan_image_location_metadata(path)`. 사진 속 얼굴·글자 인식과 메타데이터 제거는 하지
  않는다. 공개 모듈 221 → 222.

- `mcp_server_health`의 `stackUpdate`에 `bundleBehind`(`bundle`·`engine`·`update`)가 더해진다. 플러그인 번들의 버전
  (`HWPX_SKILL_VERSION`)이 실행 중인 python-hwpx-automation보다 마이너 줄 이상 뒤처졌을 때만 나오고, 호스트별 갱신 명령을
  담는다. 엔진은 런처가 올리지만 번들(작업 안내)은 호스트가 갱신해야 하기 때문이다. 뒤처지지 않았으면 결과는 전과 같다.
- 새 버전 안내: `hwpx-automation-mcp`가 시작할 때 설치된 python-hwpx-automation이 PyPI 최신 버전보다 뒤처졌는지 확인한다.
  뒤처졌으면 표준 오류에 한 줄을 쓰고, `mcp_server_health`의 `stackUpdate`(런처가 관리하지 않는 런타임, `NOT_MANAGED`)에
  `updateAvailable`(`installed`·`latest`·`upgrade`)을 더한다. 뒤처지지 않았으면 결과는 전과 같다. 서버 시작을 늦추지 않고,
  PyPI 공개 JSON을 하루에 한 번만 읽으며, 오프라인이면 조용하다. `HWPX_NO_UPDATE_CHECK=1`로 끄고, `CI`·개발 설치·플러그인
  런처가 관리하는 런타임에서는 스스로 꺼진다. MCP 도구 계약은 그대로다.
- README와 use-cases의 MCP 설정 예시가 `python-hwpx-automation[mcp]==8.0.2` 고정 대신 `python-hwpx-automation[mcp]@latest`를
  쓴다. 예시를 그대로 쓴 사람이 서버를 띄울 때마다 최신 버전을 받는다(오프라인이면 받아 둔 버전).
- 쪽 맞춤 점검(#339, 1단계): 만든 문서가 의도한 쪽 수 안에 들어오는지, 마지막 쪽에 짜투리 줄만 넘어갔는지, 표·그림이 쪽 경계에서
  어색하게 잘리거나 본문 폭을 넘는지를 한/글 없이 조판 추정으로 판정한다. `hwpx_automation.page_fit.check_page_fit(문서,
  max_pages=N)`과 명령 `hwpx check-page-fit out.hwpx --max-pages N --json`(종료 코드 0 맞음, 1 안 맞음, 2 입력 오류, 3 확인 못 함).
  결과는 `status`(`fit`·`overflow`·`clipped`·`split_risk`·`orphan_tail`·`underflow`·`unverified`)와 발견 항목 목록(쪽, 문단·표·행 위치,
  조정 힌트)이다. 추정이 따라가지 못하는 문서는 통과가 아니라 `unverified`로, 일부만 근사한 요소는 `approximate`로 사유와 함께
  알린다. 판정은 추정이므로(`basis: layout_estimate`) 쪽 수를 확언하기 전에는 `hwpx render-pdf`로 확인한다. 공개 모듈 217 → 218.
  [docs/page-fit.md](docs/page-fit.md).
- 쪽 맞춤 점검(#339, 2단계): `--oracle auto|required`(`check_page_fit(path, oracle=...)`)로 닿는 한/글에서 렌더해 쪽 수와 마지막 쪽
  채움을 실측한다(`basis: hancom_oracle`, `pageCountAuthority: hancom`, 추정 쪽 수는 `estimatedPageCount`). 쪽 수 초과와 짜투리는
  실측으로 판정하고, 표·개체 경계는 계속 추정에서 오며 발견 항목마다 `basis`로 구분한다. `auto`는 한/글이 없으면 추정 결과에
  까닭(`oracle.reason`)을 붙이고, `required`는 재지 못하면 `unverified`(종료 코드 3)다. 기본값 `off`의 판정은 1단계와 같고,
  결과에 `estimatedPageCount`·`oracle` 키와 발견 항목의 `basis`가 더해진다.
- 쪽 맞춤 점검(#339): 쪽이나 단 끝에 제목만 남고 뒤따르는 내용이 다음 쪽·단에서 시작하면 `stranded_heading`
  경고(`status: split_risk`)를 낸다. 제목은 개요 수준이 있거나 제목 스타일인 문단이고(`keepWithNext`만으로는 제목으로 보지
  않는다), 빈 간격 문단은 건너뛰며, 일부러 쪽·단을 나눈 자리와 구역이 바뀌는 자리는 보지 않는다. 발견 항목에 제목의 쪽·문단과
  `detail.nextParagraph`·`nextPage`가 실린다. 판정은 조판 추정에서 온다(`basis: layout_estimate`). 결과의 모양과 다른 판정은
  그대로다. 문단 모양을 읽지 못한 문서는 이 항목만 건너뛰고 `approximate`에 까닭을 적는다.
- 양식 템플릿 엔진(#342, 1단계): 양식에 적어 둔 `{{변수}}`를 dict·JSON·pandas 데이터로 채워 문서를 만든다.
  `hwpx_automation.template.render_template(양식, 데이터, output=...)`은 문서 한 개를, `render_many(양식, 행들, output_dir=...)`는
  행마다 한 개를 만들고, `inspect_template(양식)`은 변수 목록과 변수로 읽히지 않는 `{{` 표시를 알려 준다. 중첩 키(`{{학생.이름}}`,
  `{{항목.0.값}}`)를 읽고, `Series`·`DataFrame`을 그대로 받으며(`NaN`·`NaT`·`None`은 빠진 값), 빠진 변수는 기본이 오류다(아무것도
  쓰지 않는다. `missing="blank"`·`"keep"`으로 바꾼다). 변수를 찾는 자리와 쪼개진 런 처리는 메일 머지와 같고, 메일 머지의 이름과
  동작은 그대로다. 공개 모듈 218 → 219. [docs/template.md](docs/template.md).
- 양식 템플릿 엔진(#342, 2단계): 표 줄 반복. 값이 목록(dict의 목록이나 `DataFrame`)인 이름을 지나는 변수(`{{학생.이름}}`)가 든 표의
  줄이 항목마다 한 줄씩 되풀이된다. 양식에 따로 적는 표시는 없고, 되풀이된 줄은 양식 줄의 서식과 변수 아닌 글을 그대로 받는다. 빈
  목록이면 그 줄을 지운다. 목록 변수가 표 칸 밖에 있거나, 한 줄에 두 목록이 있거나, 여러 줄에 걸친 병합 칸에 있으면 아무것도 쓰기
  전에 `TemplateDataError`로 거부한다. `render_template`의 결과에 `repeated_rows`가 더해졌고 `render_many`도 문서마다 되풀이한다.
  줄이 늘어 쪽보다 길어진 본문 표가 한/글에서 잘릴 설정(글자처럼 취급, 쪽 경계에서 나누지 않음)이면 쪽을 넘어 나뉘게 바꾸고
  그 수를 `tables_set_to_split`으로 알린다.
- 양식 템플릿 엔진(#342, 3단계 가운데 값 서식): `{{금액|comma}}`(천 단위 쉼표), `{{평균|fixed:1}}`(소수 자릿수), `{{날짜|date:YYYY년 M월
  D일(ddd)}}`(날짜 무늬, 요일은 한글), `{{비고|default:-}}`(빠진 값 대신 넣을 글)를 `|`로 이어 쓴다. 표 줄 반복의 변수와
  `render_many`에서도 같다. 모르는 서식과 서식이 받을 수 없는 값은 아무것도 쓰기 전에 `TemplateDataError`로 거부하고,
  `inspect_template`은 서식을 `filters`로, 양식의 잘못된 서식을 `template-format-unknown`으로 알린다. 코드를 실행하는 서식은 없다.
- 양식 템플릿 엔진(#342, 3단계 가운데 조건과 문단 구간 반복): `{{?키}}…{{/키}}`는 값이 있을 때만, `{{^키}}…{{/키}}`는 없을 때만
  사이의 글을 남긴다(한 문단 안이면 그 글만, 표시가 각각 혼자 한 문단이면 사이의 문단과 표 전체). `{{#목록}}…{{/목록}}`은 사이의
  문단들을 항목마다 되풀이하고, 그 안의 변수·조건·안쪽 구간·표 줄 반복은 그 항목의 값으로 읽는다. 맞지 않는 조건 아래의 변수는
  빠진 변수로 세지 않는다. 비교식은 없다. 결과에 `repeated_blocks`(`repeatedBlocks`)가, `inspect_template`에 `blocks`와
  `template-block-unmatched`가 더해졌다. `render_many`는 이제 문서마다 `render_template`과 같은 길로 채운다(보고서 모양은 그대로).
- 양식 템플릿 엔진(#342, 4단계 가운데 명령줄): `hwpx render-template 양식.hwpx 데이터.json -o 결과.hwpx`(문서 한 개),
  `hwpx render-template 양식.hwpx 명단.csv --output-dir out`(행마다 한 개), `--inspect`(양식의 변수·조건·구간·문제). 종료 코드는
  0 다 됨, 1 만들지 않았거나 살펴볼 것이 있음, 2 사용법·입력 오류다.

### Changed

- 플러그인 번들이 PyPI를 따라간다. `plugins-dist-refresh` 워크플로가 발행 직후와 매일, `plugins-dist`가 고정한 python-hwpx·
  python-hwpx-automation을 PyPI의 같은 메이저 최신 판과 견주고(`scripts/bundle_refresh_plan.py`), 뒤처졌을 때만 번들을 다시
  내보낸다. 코어만 새로 나와도 같은 automation 태그로 다시 내보내 코어 고정을 올린다. 내보내기(`plugins-dist.yml`)는 이제 다른
  워크플로가 부를 수 있고, 올리기 전에 Claude 번들의 MCP 서버를 잠금 파일대로 띄워 본다. 검증이나 시동이 실패하면 아무것도 올리지
  않는다. 플러그인 소스를 이 저장소로 옮길 때(2026-11-21) 없어진 매일 갱신 봇을 대신한다.
- Hermes 플러그인 카탈로그 항목을 올릴 때를 알린다. 그 카탈로그는 커밋 SHA 하나를 고정하고 사람이 검토한 PR로만 바뀌므로
  `plugins-dist`에 새 번들을 올려도 Hermes 사용자에게는 닿지 않는다. `plugins-dist-refresh`가 공개된 항목의 SHA를 Hermes 번들의
  최신 커밋과 견주고, 다르면 제출할 항목 전체와 검토자에게 줄 커밋 범위를 이 저장소의 이슈 하나로 올린다
  (`scripts/hermes_catalog_entry.py`). 다른 저장소에는 아무것도 열지 않는다.
- 발행 뒤 점검이 Claude 번들이 고정한 python-hwpx·python-hwpx-automation 판을 PyPI의 같은 메이저 최신 판과 견준다(`bundleCurrent`).
  번들이 뒤처져 있으면 주간·수동 점검이 실패하고 두 판 번호를 알린다. 지금까지는 같은 마이너 줄의 패치만 봐서, 번들이 7.1.0에
  머문 채 코어가 7.3.2까지 나가도 통과했다. 발행 직후의 점검은 번들을 올리기 전이라 이 단계를 건너뛴다(`--allow-stale-bundle`).
  README와 사용 사례 문서의 "공개 트레인" 옆에, 그 조합이 실제 설치까지 확인한 마지막 조합이며 최신 판은 PyPI에서 확인하라는
  안내를 더했다.
- 학교 양식에서 나온 낱말을 범용 기능의 기본값에서 `hwpx_automation.office.school_terms` 한곳으로 모았다. 양식 안내문
  판정(`is_form_instruction`), 양식 구조 분석의 잠금 낱말, 운영계획서 점검(`inspect_operating_plan_quality`)의 기본값이 대상이고,
  기본값이 내는 결과는 전과 같다. 공개 모듈 219 → 220.
- 배포되는 `application_form` 디자인 프로필의 `source_basename`에 적혀 있던 실제 학교 문서 파일명을 중립 이름으로 바꿨다. 이 값은
  읽는 코드가 없다.
- `hwpx_automation.tool_bindings`와 `handlers.quality_render`를 MCP SDK 없이 import할 수 있다(공개 모듈 목록에서 MCP 어댑터 6개 →
  4개, 기본 공개 모듈 215 → 217). 브라우저(Pyodide)처럼 mcp가 없는 곳에서도 도구 목록(`TOOL_SPECS`)과 도구 실행 바인딩을 읽는다.
  `render_preview` 도구만은 MCP 콘텐츠 블록을 돌려주므로 mcp가 없으면 설치 안내와 함께 거절한다.

### Removed

- `hwpx_automation.quality_generation`의 양식+브리프 생성 흐름(`analyze_quality_generation_workflow`,
  `apply_quality_generation_workflow`와 그 내부 함수). MCP 도구는 5.0에서 이미 빠졌고 부르는 코드가 없었다. 모듈과, 제안서 도구가
  쓰는 `create_quality_document_fallback`·`inspect_quality_fallback`은 그대로다.

### Fixed

- 디자인 보고서 표의 머리행이 머리글 길이와 상관없이 8mm였다(#361). 이제 머리글이 그 열에서 여러 줄로 넘어가면 줄 수만큼
  높아지고, 사전 검증(`validate_document_plan`)과 출력이 같은 치수를 쓴다. 한 줄 머리글의 표는 전과 같다. 한 쪽에 들어가지
  않는 행은 오류 문구가 행과 열(`rows[1], column 2 '설명'`)을 짚는다.

- 읽기 결과 가림(`mask_read_result`와 그 도우미)을 `hwpx_automation.masking`으로 옮겼다. 8.2.0부터 `agent_document`와
  `minimal_profile`이 이 함수들을 MCP 서버 층(`handlers._shared`)에서 가져왔는데, Claude 번들에 싣는 엔진은 서버 층을 빼고
  만들기 때문에 8.2.0~8.3.1로는 번들을 만들 수 없었고 번들이 8.1.0에 머물렀다. 동작과 `handlers._shared`에서 가져오는 이름은
  그대로다. `tests/test_engine_import_boundary.py`가 같은 경계를 소스에서 검사한다(지금까지는 잠금 파일이 가리키는 옛 wheel만
  검사했다).
- 평가계획 정리 시 제목 표의 위치·구조·기존 문구와 교수학습 운영 계획·평가 세부 계획 구역을 확인합니다(구역 번호는 Ⅰ·Ⅱ, I·II,
  1.·2. 모두 받습니다). 엉뚱한 표이거나 누름틀이 맞지 않거나 학년이 양식과 다르면 쓰기 전에 ValueError로 중단합니다. 학년과 과목을
  원래 누름틀에 넣어 한/글 편집 화면에 빈칸 안내가 나타나지 않게 합니다. 후처리 뒤 제목과 누름틀별 값을 다시 읽어 성공 여부를 확인합니다.
  학년·과목 누름틀이 있는 양식에 한 학년과 과목을 가려낼 수 없는 제목(학년이나 학기가 없는 과목 단위 계획, 여러 학년 공통)을 주면
  제목만 그대로 두고 나머지를 완성하며, 결과의 `title`이 거짓이고 `evalplan-title-not-written` 경고가 나옵니다.
- MCP 도구 응답에서 선택 항목이 생략되어도 텍스트와 구조화된 결과에 같은 경고를 전달합니다.
- `analyze_form_fill`이 `fill_by_path`의 순번 경로(`이름[1] > right`)를 받는다. 전에는 같은 라벨이 여러 칸일 때 순번을 붙여도
  `label not found`였다. 순번은 `fill_by_path`와 같게 세고, 범위를 넘거나 옆 칸이 없으면 같은 사유(`label occurrence out of range`,
  `navigation out of bounds`)로 unresolved에 남긴다. 순번 없는 중복 라벨은 전처럼 `ambiguous label`이다. 이를 위해
  `hwpx_automation.forms.find_cell_by_label_occurrence`를 더했다(#352).
- Windows 렌더: 다른 프로그램이 자동화로 띄워 둔 한/글이 있으면 COM이 그 프로세스의 객체를 내주어, 렌더가 그 프로그램의
  저장하지 않은 문서를 덮어쓰고 한/글을 종료했다(#335). 이제 객체가 속한 프로세스를 확인해, 이미 있던 한/글이면 건드리지 않고
  놓은 뒤 전용 한/글을 따로 띄워 렌더하고 그것만 닫는다. 전용 한/글을 띄우지 못하면 렌더를 실패로 끝낸다
  (`_render_hwpx.ps1`, `_hancom_open_rate.ps1`, 한/글 2024 13.0.0.653에서 확인).
- Windows `open_check_many`: 경로를 2개 이상 주면 둘째 경로가 스크립트의 `-MaxPages`로 묶여 전부 unverified가 되었다(#336).
  경로 목록을 파일로 넘긴다. 없는 파일이 섞여도 나머지 파일은 판정을 받는다.
- Windows 렌더: 한/글이 뜨는 도중에 타임아웃이 걸리면 기록되지 않은 숨은 `Hwp.exe -Automation`이 남았다(#334). 스크립트가
  한/글을 직접 띄우고 그 프로세스를 곧바로 기록하며, 실행마다 만든 이름을 명령줄 끝에 달아 한/글을 띄워, 그 사이에 끊긴 실행도 자기 한/글만 정리한다.
- Windows MCP 서버: 긴 경로 지원이 꺼진 PC에서 설치 폴더가 깊으면(플러그인 루트 152자 이상) Python import 단계에서 안내 없이
  죽었다(#266). 259자를 넘는 파일이 있는 import 폴더를 확장 경로(`\\?\`)로 읽어 플러그인 루트 200자까지 시작하고(전에는 151자까지), 그래도
  import가 실패하면 경로 제한과 해결 방법을 알려 준다.
- 레이아웃 미리보기: 빈칸 밑줄(`_`)을 그 글자의 영문 글꼴에서 한/글이 쓰는 폭(python-hwpx 글자 폭 표, 장평·자간 반영)으로 그린다.
  한컴 글꼴이 없는 맥·크롬북에서도 빈칸 길이가 한/글과 같다(학습지 견본을 한컴오피스 한글 macOS PDF와 대조: 줄 27/27, 1mm 안 85%).
- 디자인 예제(`examples/design_showcase`): 결과보고서의 예산 카드·본문이 합계를 따로 적지 않고 `budget.items`에서 계산한 값을
  쓴다(#326). 집행액 한 항목만 고쳐도 카드·본문·표·집행률·잔액이 같은 숫자를 보인다. 기본 견본의 내용은 그대로다.

## [8.3.1] - 2026-12-09

### Fixed

- 레이아웃 미리보기: 공백(과 줄바꿈 없는 공백)을 한/글처럼 글자 크기의 절반 폭으로, 학교 양식이 빈칸에 쓰는 도형 기호
  (○●◎□■△▲▽▼◇◆)를 온 글자 폭으로 그린다. 브라우저 글꼴의 좁은 공백·작은 기호 대신 미리보기에 넣은 작은 글꼴
  (`scripts/build_preview_metrics_font.py`가 만든 2.6KB TrueType, 공백과 기호만 담음)이 그 글자들만 맡아 글줄의 기준선은
  그대로다. 글자 모양이 "글꼴에 어울리는 빈칸"(`useFontSpace`)을 쓰면 공백은 글꼴의 것을 쓴다. 자간도 반영한다.
  가정통신문 머리 표의 "가 정 통 신 문"·"○○중학교장"이 한/글처럼 벌어지고, 한컴오피스 한글 macOS PDF와 대조해
  1mm 안에 서는 줄이 가정통신문 30%→67%, 편지 본문 줄의 가로 어긋남이 +4~14mm에서 약 0mm로 줄었다.
- 레이아웃 미리보기: 양쪽 정렬 문단에서 줄이 넘어가는 줄을 줄 폭 끝까지 펼친다(마지막 줄은 그대로).
- 레이아웃 미리보기: "글자처럼 취급"한 도형·그림이 선 줄에서 글자를 그 개체 폭만큼 밀어, 학습지 소제목의 원 번호가
  첫 글자를 덮지 않는다. 엔진이 줄을 놓지 않는 타원 등 도형의 글은 글 여백 안에 문단 정렬·세로 정렬·글자 모양대로
  선다(원 번호의 흰 숫자가 원 가운데).
- 레이아웃 미리보기: 형광펜(`hp:markpenBegin`/`hp:markpenEnd`)이 칠한 글자를 그 색 바탕으로 그린다(런을 넘어도).
- `scripts/preview_fidelity.py`: 미리보기 PDF에서 따로 쓰인 공백 조각을 줄의 일부로 읽는다.

## [8.3.0] - 2026-12-09

### Added

- 문서 plan의 `design`으로 `layout`(`standard`·`brief`), `palette`(`ink_blue`·`teal`·`mono`),
  `font_pack`(`hancom_serif`·`hancom_sans`)을 각각 선택한다. 요약·지표·업무 단계·월별 간트·예산·수치 비교를
  python-hwpx의 편집 가능한 표와 도형으로 만든다. 예산 합계·집행률·잔액과 막대 길이는
  입력 데이터로 계산하며, 저장한 문서에서 수치를 고쳤을 때 자동 갱신하는 연결 차트는 아니다.
- 계획서·결과보고서 합성 견본과 생성 코드, 같은 내용의 디자인 비교 갤러리를 추가했다.
  `design`을 생략한 호출은 기존 작성 경로를 사용한다. 새 옵션은 v1 plan에서만 받으며,
  기존 look/profile/사용자 지정 preset과 섞거나 미지원 필드를 주면 생성 전에 거부한다.
  갤러리 이미지는 한컴오피스 한글 12.30.0(macOS) 렌더로 만든다. 표·도형을 담은 문단은
  고정 줄 간격 대신 100% 줄 간격을 써서 한컴에서 뒤 문단이 개체 위에 겹치지 않는다.

### Fixed

- 레이아웃 미리보기: 단(열) 폭보다 조금 넓어 엔진이 원점을 재지 않던 "글자처럼 취급" 표(학교 시험지 머리 표·유의 사항
  상자)를 엔진이 그 표에 준 줄의 위치·높이·정렬로 세운다. 그 쪽이 더 이상 근사 흐름(flow)으로 그려지지 않아, 2단
  시험지의 문항이 한/글처럼 엔진이 정한 단·쪽에 서고 쪽 아래로 넘치지 않는다(한컴오피스 한글 macOS PDF와 대조:
  6문항은 왼쪽 단, 10문항은 1~4번 왼쪽·5~8번 오른쪽·9~10번 2쪽). 세운 표는 `limitations`에 따로 센다.
- 레이아웃 미리보기: 머리말·꼬리말을 통째로 그리는 근사 경로에서도 그림을 `[그림 N]` 표시 대신 문서의 그림 파일로
  그린다(글자처럼 취급이면 글 안에, 글 앞·뒤면 그 오프셋에). 그림 파일이 없을 때만 표시를 남긴다.
- 레이아웃 미리보기: 글자 모양(`hh:charPr/hh:fontRef`)의 한글·영문 글꼴을 각 글자 조각의 `font-family`로 쓰고,
  뒤에 같은 갈래(바탕/명조 → serif, 그 밖 → sans-serif)의 함초롬·시스템·웹 글꼴을 잇는다. 글꼴 이름에서 CSS를
  끝낼 수 있는 문자는 지운다.
- 레이아웃 미리보기: 표 테두리의 선 종류(`DOUBLE_SLIM` 등 이중선, 점선, 파선)를 CSS 선 종류로 그린다. 이중선은 브라우저가
  두 줄로 그리도록 0.8mm 이상으로 그린다.
- `scripts/preview_fidelity.py`: hwpx와 한/글이 저장한 PDF 쌍을 받아, 미리보기를 Chromium으로 PDF로 찍어 쪽 수·줄 나눔
  일치율·줄 위치 오차를 잰다.
- 레이아웃 미리보기: 글 없이 표와 컨트롤만 든 문단(학교 회의록의 첫 문단)은 엔진이 줄의 글 범위를 주지 않아도 그 쪽을 근사
  흐름으로 보내지 않고, 표를 행이 시작하는 엔진 줄에 세운다. 회의록에 붙던 "세로 배치 근사" 표시가 사라진다.
- python-hwpx 하한을 `>=7.3.1,<8`로 올린다. 7.3.1은 학교 서식의 첫 문단 컨트롤 빈 줄, 가정통신문을 감싸는 글 뒤 틀 표의 행
  배치와 쪽 나눔, 쪽에 걸친 가운데 정렬 셀의 줄 위치를 한/글처럼 놓아, 미리보기가 한/글과 같은 쪽 수·줄 위치로 그려진다
  (한/글로 다시 저장한 서식 22종의 줄 위치 237개 일치, 넘친 가정통신문 2쪽).

## [8.2.0] - 2026-12-08

### Added

- Windows 렌더가 형광펜을 그릴지 정할 수 있다: `WindowsComOracle(markpen=True|False)`·`resolve_oracle(markpen=...)`·
  `render-pdf --markpen on|off`. 지금까지의 PDF 저장(`SaveAs`)은 그 PC의 한/글 인쇄 설정에서 [형광펜]이 켜져 있을 때만 형광펜을
  그려, 같은 문서도 PC마다 PDF가 달랐다(Windows 한/글 2024 13.0.0.653에서 관찰). `markpen`을 주면 "Hancom PDF" 프린터로
  형광펜 인쇄를 정해 인쇄한다. 주지 않으면 전과 같다. 형광펜을 끄고 인쇄한 PDF는 `SaveAs` PDF와 글자 자리까지 같다.
  Windows 렌더는 PDF 머리(`%PDF-`)와 끝 표식(`%%EOF`)이 있는 파일만 결과 자리로 옮긴다. 쓰다 멈춘 PDF는 기존 결과를
  덮어쓰지 않는다.

### Changed

- python-hwpx 하한을 7.2.1로 올립니다(`python-hwpx>=7.2.1,<8`). 7.2.1은 거부된 쓰기를 모두 되돌리고 줄 배치 캐시를 저장 때
  한 곳에서 판정합니다. 도구 계약의 `minPythonHwpx`(7.0.0)와 계약 해시(`4e596c1766fce332`)는 그대로입니다. 발행 승인 상태
  (`release-approved`)로 두며 공개 좌표 7.0.3 / 8.0.2 / 8.0.2는 원격 발행·설치를 관찰한 뒤에 옮깁니다. 이 판의 주된 고침은
  아래 평가계획 채움의 모양 정리(#320)입니다.
- 평가계획 채움(`fill_evalplan` "all"/"clean", `finalize_evalplan`)이 교사가 손으로 고치던 모양을 맞춘다. 표 칸의 MD 항목은
  한 줄에 하나(` / `, 붙은 성취기준 코드 `[a][b]`, `35점(35%)`), `**`는 지운다. 운영 계획 표는 MD 행 수만큼만 남기고(빈 견본 행 삭제,
  모자라면 복제), 채운 표의 칸에 남던 빈 견본 단락을 지우며, 행은 그 표의 보통 높이로 내린다(병합을 푼 칸이 병합 높이를
  그대로 갖던 것, 열 줄짜리 견본 높이에 한 줄이 들어가던 것). 1·2·3의 가./나. 항목은 항목마다 단락을 하나씩 갖는다(넘치는
  항목을 마지막 칸에 이어 붙이던 것, 이어지는 견본 줄이 남던 것, '평가'로 시작하는 항목이 빠지던 것). 4-가의 평가준거 열을
  지우면 그 너비는 성취기준 열로 간다. 2015 개정 양식의 영역별 성취수준은 영역마다 표 하나와 '(1) 영역명' 줄을 갖는다(첫 영역만
  채우던 것). 정리 단계는 남긴 성취율 표의 '성취수준별 고정분할점수' 줄을 남기고, 7의 세부기준 표 위 '가. 영역명' 줄을 MD
  영역명으로 채우며(지우던 것), 정기시험이 없는 계획에서는 10의 '가. 정기시험' 묶음과 11의 정기시험 줄을 지우고 번호를
  당긴다. 정의적 측면 칸은 '인성적 측면' 아래 '(괄호)' 두 줄, 제목은 한 줄로 맞춘다.
- 바깥에서 온 ZIP(문서·.docx·청사진 묶음·렌더 결과)은 python-hwpx의 `ArchiveReader` 하나로 읽는다. 열 때 가드를 한 번 하고,
  모든 멤버의 실제로 풀린 바이트를 한 누적 상한에 센다. 전에는 서식 맞추기·혼합 양식 비교·글 범위 검증·평가계획 정리·
  미리보기·검증 스냅숏·렌더 확인이 저마다 상한 루프를 따로 가져서(또는 없어서) 한 곳을 고쳐도 다른 곳이 남았다. 평가계획
  정리는 멤버를 상한 없이 풀었고, 렌더 확인(`testzip`)은 모든 멤버를 상한 없이 풀었다. `.hwp`의 글을 읽을 때 넘기던 열린
  `ZipFile`은 닫히지 않았는데, 이제 바이트를 넘겨 읽는 쪽이 열고 닫는다. 새로 ZIP을 직접 읽는 자리는
  `tests/test_zip_reads_through_archive_reader.py`가 막는다. python-hwpx 7.2.0이 필요하다.
- 가림(`mask`)은 호출의 성질이고 디스패치가 지킨다(두 프로필 모두). 길이로 자르는 글은 모두 `masking.masked_cut`을
  거쳐 가린 뒤 자르고, 결과 전체를 나가기 전에 한 번 더 가린다. `HWPX_AUTOMATION_FORCE_MASK=1`이면 서버가 모든 호출을
  가린다(편집 결과의 되풀이 글 포함). 오류·거부·경고 문구는 `errors.public_text` 하나로 절대 경로와 개인 번호를 지운다.
  전에는 번호 가운데에서 잘린 미리보기(`010-2468-13`)가 탐지기를 빠져나갔고, 최소 프로필의 오류가 서버 경로를 실었다.
  새로 자르는 자리는 `tests/test_text_cut_ratchet.py`가 막는다.
- 여러 런에 걸쳐 적힌 번호(일부만 굵게)도 가린다. 패키지 XML·개체 찾기·Markdown 변환처럼 패키지를 직접 읽는 도구는 가린
  호출에서 문단마다 런을 이어 가린 사본(`masking.masked_package_bytes`)을 읽는다. 전에는 `package_get_text`,
  `object_find_by_tag`, `document_to_markdown`, `document_extract_json`이 번호를 조각으로 돌려주었다.
- 경로 인자는 디스패치가 도구보다 먼저 검사한다(두 프로필 모두). 어떤 인자가 경로인지는 `tool_paths`가 이름으로 정하고,
  경로처럼 이름 붙은 인자가 분류되지 않으면 `tests/test_tool_paths.py`가 실패한다. 작업공간 밖 경로는 파일이 있든 없든
  같은 `WORKSPACE_OUTSIDE_ROOT`로 거부한다(`WorkspaceResolver.resolve`가 존재보다 루트를 먼저 본다). 전에는 도구마다
  인자 검사·무관한 코드(`verification_failed`, 이름 없는 실행 실패)가 먼저 나왔고, `render_preview`는 밖 경로에 결과를
  돌려주었으며, 최소 프로필은 `TOOL_FAILED`로 답하고 `create_from_markdown`의 `markdown_path`를 보지 않았다.
- 메일머지가 행 값으로 만든 파일 이름은 늘 `output_dir` 바로 안의 파일이다. 점·빈칸뿐인 이름(`.`, `..`)은 행 번호로
  대신한다. 전에는 `.`이 폴더 자신이 되어 `out.hwpx`가 폴더 옆에 쓰였다.

- 렌더 워커가 가진 것은 모든 끝나는 길에서 주인이 놓는다(`tests/test_render_lifetimes.py`가 종류로 시험한다).
  - 재시도할 수 있는 실패(바쁜 데스크톱, 감시 시간 초과 등)는 곧바로 다시 잡히지 않고 5초, 10초, 20초…(최대 300초) 뒤에 잡힌다
    (`available_at`, 기존 큐는 열 때 열을 더한다). 전에는 바쁜 데스크톱 앞에서 세 번의 시도가 몇 밀리초 안에 다 쓰여 작업이 실패했다.
  - 보존 정리가 입력은 `inputDeleteBy`에, 출력은 `outputDeleteBy`에 놓는다. 전에는 원본만 지우고 출력 PDF·PNG 덩어리와 워커의
    산출물 사본은 남았다. 같은 바이트를 이름 대는 남은 작업이 있으면 그 덩어리는 남긴다. 워커는 산출물을 큐에 넘긴 뒤(성공 기록과
    한 트랜잭션) 자기 사본을 지우고, 데몬은 5분마다 정리를 돌린다. 보존이 끝난 산출물을 받으면 `ARTIFACT_EXPIRED`(HTTP 410).
  - 감시기의 취소 확인이 예외를 내면(DB 잠김 등) 렌더를 취소처럼 멈춘다(`CANCEL_CHECK_FAILED`, 재시도 가능). 전에는 예외가 대기
    밖으로 나가 렌더 스레드가 감독 없이 남은 채 다음 렌더를 받았다. 대기를 나가는 모든 길에서 렌더를 끝내거나 독으로 둔다.
  - macOS 한/글 데스크톱 잠금 파일은 `$TMPDIR`가 아니라 시스템이 정한 사용자 임시 폴더에 둔다. `TMPDIR`가 다른 두 프로세스가 같은
    데스크톱을 동시에 잡던 것을 막는다.
  - Windows 열림 검사(`open_check_many`)도 자기가 띄운 한/글을 기록하고, 시간 초과 때 그것만 끝낸다. 모든 COM 실행이 한 실행기
    (`_run_com_script`)를 거친다.
- 쓰기 도구가 저장한 바이트를 다시 검사하지 않는다. python-hwpx의 저장 관문이 그 바이트에 낸 열림 안전 판정
  (`MutationReport.editor_open_safety`, 바이트의 해시에 묶임)을 그대로 쓴다. 판정이 실패이거나, `.hwp` 저장이거나, 검사 함수가
  바뀌어 있으면 전처럼 다시 검사한다. `add_paragraph`가 131 KB 양식에서 1.0 s → 0.75 s(감사 EFF-08·EFF-15).

### Fixed

- 정규식 안전 검사(`compile_safe_regex`)가 반복 안에서 갈래가 같은 글자로 시작할 수 있거나 빈 문자열과 맞는 패턴도
  거부한다(#309). 전에는 중첩 수량자만 막아서 `(a|a)*$`·`(a|ab)*c`가 통과했고, 글자 하나마다 검사 시간이 두 배로 늘었다.
  판정은 정규식 구조에서 각 갈래의 첫 글자 집합을 구해 겹치는지 보는 한 규칙이고, 모르는 경우는 겹친다고 본다.
- 나가는 연결의 주소 판정이 IPv6 안에 든 IPv4(IPv4-mapped, NAT64 `64:ff9b::/96`, IPv4-compatible, 6to4, Teredo)를 그
  IPv4로 판정한다(#310). Python 3.10~3.13의 `ipaddress`는 `64:ff9b::10.0.0.1`을 공인 주소로 보았다. 정책 opener는 이제
  `HTTP_PROXY`/`HTTPS_PROXY`를 읽지 않는다. 프록시를 거치면 연결 시점 검사가 프록시 주소만 보았기 때문이다.
- 메일 머지에 상한이 생겼다(#311). 데이터 파일 20 MiB, 행 10,000개, 한 번에 만드는 결과 문서 합계 512 MiB이고,
  `HWPX_AUTOMATION_MAIL_MERGE_MAX_DATA_BYTES`·`_MAX_ROWS`·`_MAX_OUTPUT_BYTES`로 바꾼다. 상한을 넘으면 아무 파일도 쓰지 않고
  멈춘다. 바탕쪽 덧말의 자리표시도 바꾼다. 전에는 찾기만 하고 바꾸지 않아 그 행이 남은 자리표시로 실패했다. 찾는 쪽과 바꾸는
  쪽이 같은 덧말 목록 하나(`_ruby_places`)를 읽는다.
- 렌더 전송(#312): 요청마다 nonce(`X-HWPX-Nonce`)를 서명에 넣고, 서버는 시계 허용 창 동안 본 nonce를 다시 받지 않는다.
  서버는 nonce가 없는 요청을 거부하므로 클라이언트와 서버를 같은 버전으로 올려야 한다. `RemoteRenderClientV2.submit`은
  원본을 읽기 전에 크기를 본다(`max_upload_bytes`, 기본 100 MiB). 서버는 요청 읽기에 시간 제한(기본 30초)을 두고, TLS
  악수를 연결 스레드에서 해 느린 클라이언트가 접수 스레드를 붙잡지 못한다. `WorkflowStore._connect`의 아무 일도 하지 않던
  `with connection:`을 걷어냈다(자동 커밋 연결이라 트랜잭션이 아니었다).
- 핸들러의 `mask` 인자가 가림 문맥을 켠다(#314). 지금까지는 MCP 호출의 최상위 `mask`만 문맥을 켜서, 핸들러를 직접 부르거나
  `start_workflow`의 read 작업(`parameters.arguments.mask=true`)으로 부르면 미리보기를 먼저 자르고 나중에 가렸다. 자르는 경계에
  걸친 번호는 `010-1234-`처럼 남았다. 이제 `mask`를 받는 모든 핸들러가 `masking.masks_by_argument`로 돌고, 기본값이 `mask=True`인
  도구는 인자를 주지 않아도 자르기 전에 가린다. `tests/test_mask_argument_context.py`가 새 핸들러도 감싸였는지 본다.
  가린 `document_to_markdown`·`document_extract_json`이 HWPX가 아닌 문서(.docx 등)를 HWPX 패키지로 열려다 실패하던 것도 고친다.
- 신뢰성 보강 3차.
  - 런처는 INT·TERM을 받으면 정리하고 끝나며, pid 없는 오래된 설치 잠금을 되찾고, 자기가 잡은 잠금만 지운다.
  - 워크플로 저장소의 표 만들기가 한 트랜잭션 안에서 돈다.
  - 한/글 렌더 작업자는 데스크톱 잠금 경합을 다시 시도할 수 있는 실패로 보고 세션을 재시작하지 않는다. 취소된 작업은 PowerShell
    세션에서도 멈추고, 결과 묶음은 옆에서 만든 뒤 한 번에 옮긴다.
  - 이미 실패한 워크플로를 다시 시작해도 오류가 나지 않는다.
  - 채움 품질 점수와 평가계획 마무리가 임시 PDF·ZIP을 닫는다.
- 보안 보강 3차.
  - `mail_merge`의 JSON·mapping 데이터는 안에서 다시 파일 경로를 열지 않고, 파일 경로는 작업 폴더 안으로 제한한다.
  - 에이전트 일괄 작업·청사진 재생의 오류 응답은 검사하지 않은 경로를 읽지 않는다.
  - base64 입력은 풀기 전에 길이를 본다.
  - 개인정보 가림은 512자로 자르기 전에 가리고, `find_text(mask=True)`·XML 읽기에도 적용하며, 전각 숫자 계좌번호도 찾는다.
  - `compose_exam`은 고침 횟수(1~5) 상한을 두고 `.hwp`를 덮어쓰지 않으며 원자적으로 게시한다.
  - `render_submit`·`inspect_hwpx`는 읽는 크기와 ZIP 항목 수를 먼저 본다.
  - 정규식 인자는 길이와 중첩 반복을 검사한다.
  - 네트워크 요청은 DNS가 준 주소를 모두 검사한 뒤 연결한다.
- 리치 Markdown·ingest의 HTML 표가 파일에 제목 칸(`hp:tc/@header`)으로 표시된 칸을 첫 행이 아니어도 `<th>`로 쓴다. 제목 행이
  두 줄인 표에서 둘째 제목 행이 `<td>`로 나와 값처럼 읽혔다. 첫 행을 `<th>`로 쓰던 동작은 그대로다(#287).

- MCP 서버와 내장 런타임의 저장도 `HWPX_AUTOMATION_AUTOBACKUP`(기본 `1`)을 따른다. 전에는 두 곳의 저장소가
  설정과 상관없이 `auto_backup=False`로 만들어져, README와 달리 바뀐 파일의 `.bak`을 남기지 않는 저장이 있었다.
  `0`이면 전처럼 남기지 않는다(#293).
- `get_table_map`(`detail="compact"`)이 core 표 지도의 `parent`(칸 안의 표가 든 칸)와 `caption`(표 캡션의 글)을 값이
  있을 때 싣는다. 전에는 간추린 지도가 이 두 필드를 걸러 내서 칸 안의 표가 어느 칸에 들었는지 알 수 없었다. 두 필드는
  python-hwpx#896이 실린 core 판부터 나온다. `caption_text`는 전처럼 같은 문단에서 표 앞에 있는 글이다(#289).
- 구역 설정(`hp:secPr`)이 뒤 문단에 있는 문서를 쓰기 도구로 저장하면, 저장 결과의 경고가 core가 한 일을 그대로 말한다.
  python-hwpx#912가 실린 core는 설정을 옮기지 않는다. 한/글이 그 문단에서 새 구역을 시작하기 때문이다. 이 경우 경고는
  "그대로 두었다"고 말하고, 7.1.x처럼 옮긴 경우에만 "옮겼다"고 말한다. 열기 관문은 두 core 모두에서 이 문서를 받는다.
  설명 문구에서 "한/글은 첫 문단에서만 읽는다"를 고쳤다.

## [8.1.0] - 2026-12-03

### Changed

- python-hwpx 하한을 7.1.0으로 올립니다(`python-hwpx>=7.1.0,<8`). 8.1의 도구 결과가 core 7.1의 영수증·경고·
  `conversion_report.damaged`를 씁니다. 도구 계약의 `minPythonHwpx`(7.0.0)와 계약 해시(`4e596c1766fce332`)는 그대로이고,
  도구 계약 변경은 `docs/tool-contract-delta-8.1.0.json`에 있습니다. 발행 승인 상태(`release-approved`)로 두며 공개 좌표
  7.0.3 / 8.0.2 / 8.0.2는 원격 발행·설치를 관찰한 뒤에 옮깁니다.

### Added

- 에이전트 문서 인터페이스 v2의 table 노드가 한/글 표 속성의 쪽 경계 배치를 읽고 바꾼다: `treatAsChar`(글자처럼 취급),
  `pageSplit`(쪽 경계에서: `CELL` 셀 단위로 나눔·`TABLE` 나눔·`NONE` 나누지 않음), `repeatHeader`(제목 줄 자동 반복),
  `headerRows`(맨 위 제목 행 수). `apply_document_commands`의 `set`과 `add`가 받는다. 글자처럼 취급한 표는 `pageSplit`과
  관계없이 쪽에서 나뉘지 않으므로, 쪽 너머로 흘리려면 `treatAsChar: false`와 `pageSplit: "CELL"`을 함께 준다.
  agent-command v1 목록과 블루프린트 내용은 그대로다(옛 블루프린트도 전처럼 다시 놓이고 비교된다).
- **한/글이 쪽 끝에서 잘라 그릴 표를 저장할 때마다 흐르게 고친다.** 글자처럼 취급하거나 나누지 않는 표가 쪽 본문보다 높을 때,
  행 사이에서만 나누는 표의 한 행이 쪽보다 높을 때다. MCP의 모든 쓰기(저장 관문 `save_through_pipeline`: 표 추가·칸 채우기·
  양식 채우기·생성 등)와 `apply_document_commands`가 저장 직전에 python-hwpx의 `doc.tables.fix_page_overflow()`로
  `treatAsChar=false`, `pageSplit="CELL"`을 준다. 고친 표는 MCP 결과 `warnings`(`table-page-overflow-fixed`)와
  `verificationReport.tablePageFlow.fixed`(경로, 고치기 전 값)에 남고, 그 표를 고친 명령 결과 `warnings`에도 한 줄이 붙는다.
  글 편집만 한 일괄도 이 표 두 속성의 변경만은 허용한다. 그 함수가 없는 python-hwpx에서는 고치지 않고
  `tablePageFlow.findings`에 표 경로, 하한·쪽 본문 높이(mm), 그대로 보낼 `set` 명령(`suggestedCommand`)을 싣는다.
- 스킬 안내(`references/api.md`, `workflows-forms.md`): 엔진을 직접 쓰면 칸을 채운 뒤 저장 전에 `fix_page_overflow()`를 부르고,
  잘린 표를 그대로 넘기지 않는다.
- `tests/test_verdict_tools_without_oracle.py`: 오라클 없이 모든 `verify_*`·`inspect_*`·`check_*`를 MCP 관문으로 돌려 통과로
  읽히는 미측정이 없음을 본다. `tests/test_tool_result_warnings.py`: python-hwpx의 `warnings.warn` 자리를 모두 세어 그 길을
  타는 도구(또는 닿지 않는 까닭)와 맞춘다. `tests/test_dry_run_matches_real.py`: dry_run 있는 쓰기 도구 41개와 분석·적용 쌍
  3개에 같은 입력을 주어 같은 판정, 원본 바이트 동일, 폴더 목록 동일을 본다(남은 어긋남 0).
- **엔진이 말하는 것과 한/글이 그리는 것을 맞춘다(#276).**
  - `render_preview`의 쪽 수는 엔진 추정이다. 결과에 `pageCountAuthority: "estimate"`와 경고 `page-count-is-estimate`를 싣고,
    한/글 실제 쪽 수는 `hwpx render-pdf`로 재라고 알린다. 렌더 큐가 없는 `render_health`도 같은 안내(`hint`)를 준다.
  - 양식 범례 「예시안(청색) 지우고 작성」처럼 색과 '지우다'를 함께 적은 문장을 읽는다. 그 색 그대로 남은 예시 글은
    `inspect_fill_residue`의 오류(`delete_color_residue`)이고, 다른 색으로 바꿔 남긴 글은 검토 대상이다. 범례가 없는 양식에서
    색 글이 그 색 그대로 남으면 검토 대상(`colored_example_residue`)이다.
  - 개요·번호·글머리 문단 모양이 걸린 표 칸을 채우면, 한/글은 텍스트에 없는 번호(「가)」「1)」)를 그 앞에 그린다. 모든 MCP 쓰기와
    `apply_document_commands`가 이런 칸을 `fill-target-numbered` 경고로 알리고, 일괄 결과의
    `verificationReport.numberedFillTargets`에 그 칸과 번호를 떼는 `set` 명령(`suggestedCommand`)을 싣는다.
  - 에이전트 문서 인터페이스 v2의 paragraph 노드가 `listHead`(`none`·`outline`·`number`·`bullet`)를 읽고, `set`으로
    `"none"`만 받아 번호·글머리를 뗀다.
  - 스킬 안내: 쪽 수는 `hwpx render-pdf`로 재고, 번호 칸·색 예시·둥근따옴표를 확인한다.

### Changed

- 읽기·찾기·검사 도구가 본 자리(`scanned`)와 글이 있는데 보지 않은 자리(`notScanned`, 자리마다 문단 수·글자 수)를 결과에
  싣는다(#245). `find_text`·`search_and_replace`·`batch_replace`는 본문 문단과 본문 표의 칸을 보고, 머리말·꼬리말·각주·미주·
  메모·글상자·캡션·숨은 설명·본문 밖 표·문서 정보·미리 보기 글에 남은 같은 글의 수를 `notScanned[].matches`와
  `outOfScopeMatches`로 알린다(바꾼 수 + 범위 밖 수 = 파일에 든 수). `get_document_text`(설명의 "문서 전체"를 "본문 문단과
  본문 표의 칸"으로 고침)·`get_document_map`·`get_document_outline`·`get_paragraphs_text`도 같은 두 필드를 싣는다.
- `hwpx_to_markdown`·`hwpx_to_html`·`hwpx_extract_json`의 `meta`에 `document_*` 계열과 같은 `left_out`(빠진 자리 종류별 수)·
  `left_out_chars`·`lossiness`·`left_out_warnings`와 실제 구역 수 `document_section_count`를 싣는다(#245).
- `get_table_text`가 병합 표를 논리 격자(rows × cols)로 준다. 병합 칸의 글은 시작 자리에만 있고 덮인 자리는 빈 글이며
  `merged[{row, col, row_span, col_span}]`에 범위를 적는다. 예전에는 행마다 실제 칸 수가 달라 열이 밀렸다(#245).
  변환·추출 도구의 표 `data`도 같은 격자다.
- `doc_diff`에 두 문서를 주면 표 칸·글상자·머리말·꼬리말·각주·미주·메모·캡션·숨은 설명의 문단도 비교해 `placeChanges`에 싣고
  `summary.identical`·`scanned`·`notScanned`를 더한다. 표 칸만 바뀐 문서가 더는 "같다"로 읽히지 않는다(#245).
- `inspect_fill_residue`가 머리말·꼬리말·각주·미주·메모·바탕쪽·숨은 설명의 자리표시 잔존도 본다(그런 문서는 이제 `ok: false`).
  결과에 `scanned`·`notScanned`를 싣는다(#245).
- 문서 글을 돌려주는 읽기 도구가 모두 같은 `mask` 인자를 받는다(#248). 추출·변환 도구 6개는 기본으로 가리고, 편집 자리를
  찾는 도구 20개(`find_text`·`get_document_map`·`get_table_text`·`get_paragraph_text` 등)는 기본이 원문이며 `mask=true`면
  가린다. `hwpx_to_html`은 짝인 `hwpx_to_markdown`처럼 **기본으로 가린다**(원문은 `mask=false`). minimal 프로필
  `read_outline`도 `mask`를 받는다. 기준은 `docs/masking-contract.md`(목록 `docs/masking-contract.json`).
- 개인정보 탐지기가 점·공백으로 나눈 휴대폰 번호, `(010)`·`+82-10` 표기, 전각 숫자·줄표, 공백을 낀 주민등록번호,
  외국인등록번호(뒷자리 5~8), 점으로 나눈 카드 번호, 전각 `＠` 이메일도 잡는다(#248). 탐지 형식 표는
  `docs/masking-contract.md`에 있고 시험이 표와 결과를 견준다.
- 도구 결과의 `ok`는 모든 도구에서 "호출이 요청받은 일을 끝냈다" 하나의 뜻이다(#244, `docs/tool-result-semantics.md`).
  검사 도구(`verify_*`·`inspect_*`·`check_*`)는 판정을 `status`(`verified`·`failed`·`unverified`)로 답하고 `ok`는 늘 true다.
  렌더하지 못한 `verify_form_fill`(옛 두 파일 경로)·`verify_toc`·`verify_question_splits`·`check_seal_compliance`는
  `unverified`이고 잴 수 없던 판정 필드(`overflowDetected` 등)는 null이다(전에는 앞의 셋이 `ok: true`, 직인 검사는 `ok: false`).
  찾은 문제(직인 어긋남, 낡은 차례, 채움 잔존)는 MCP 오류가 아니라 `status: failed` 결과다. 품질 보고의 원래 `status`
  낱말(`ready`·`needs_revision`)은 `qualityStatus`로 옮겼다.
- 편집 결과의 `verificationReport.ok`는 열기 안전 검사와 필수 부분만 본다. 문서에 있던 자리표시 꼴 글(`{{이름}}`, `○○○`)이나
  의심 글 모양은 `warnings`에만 적는다(전에는 그런 글이 있는 문서의 모든 편집이 `ok: false`였다). `status`가 더해졌다.
- `dry_run`이 실제 실행과 같은 판정을 낸다(#246): 읽기 전용 대상은 둘 다 `PERMISSION_DENIED`, 저장 관문 거부는 둘 다 같은
  오류(전에는 dry_run이 `wouldSave: false` 결과), 아직 없는 폴더 안의 새 출력은 둘 다 성공, 이미 있는 출력(overwrite=false)은
  `apply_document_commands`·`replay_document_blueprint`·`hwpx --dry-run`에서도 거부. 미리보기 임시 파일은 대상 폴더가 아니라
  개인 임시 폴더에 둔다. 읽기 전용 표시가 된 대상은 실제 쓰기도 모든 플랫폼에서 쓰기 전에 거부한다.
- 거부가 성공 모양으로 오지 않는다: `create_document_from_plan`·`create_government_report_document`·
  `create_comparison_table_document`의 거부(비 .hwpx 출력, 계획 검증 실패)는 `INVALID_ARGUMENT` MCP 오류다.
  `expected_revision`이 다른 거부는 `stale_revision`, TOC 도구의 비 HWPX 거부는 `HWPX_PACKAGE_REQUIRED`,
  `verify_question_splits`의 잘못된 정규식은 `INVALID_ARGUMENT`이다(전에는 모두 `TOOL_EXECUTION_FAILED`).
- 도구 계약(설명·출력 스키마)이 바뀐다. 바뀐 도구와 내용은 8.1 delta에 있다.

### Fixed

- ingest(`document_to_markdown`·`document_extract_json`)의 `left_out`·`lossiness`가 숨은 설명과, python-hwpx 7이 메모
  필드에만 쓰는 메모를 센다. 그런 글이 빠지면 `lossiness: "low"`로 보고하지 않는다(#245).
- `scan_personal_info`의 설명과 `note`가 탐지 형식과 가림 인자를 사실대로 적는다(#248).
- 문서(.hwpx/.hwp) 바이트를 디스크에 쓰는 곳이 게시 모듈(`hwpx_automation.workspace`의 `publish_document_bytes`·`publish_document_file`)
  하나로 모였다(#241). 이미 있는 `.hwp` 거부, 이미 있는 출력의 `.bak`(지금 규칙 그대로), 원자적 쓰기, 쓴 뒤 검사가 실패하면 되돌리기가
  그 안에 있다. 생성 도구 넷·`add_tracked_edit`·`copy_document`·`mail_merge`·`compose_exam`·`apply_form_fill`(옛 인자)·
  `apply_template_formfit`·`replay_document_blueprint`·`repair_hwpx`·`verify_toc(refresh=True)`·라이브러리 API(`fill_evalplan(output=)`,
  디자인 조판·수확, 빌더 `save_to_path`)가 이 길로 쓴다. 편집 도구와 `HwpxOps`의 저장은 `save_document_with_backup` 하나로 합쳤다.
  `tests/test_document_write_sites.py`가 게시 모듈 밖의 쓰기 자리를 모두 세며 문서 쓰기는 0이다.
- `create_proposal_document`·`create_document_from_plan`의 쓴 뒤 품질 검사가 실패하면 문서를 원래대로 되돌리고 오류를 낸다(감사 발견 14).
- 백업은 새 바이트가 관문을 통과해 제자리에 들어간 뒤에만 만든다(#242). 거부되거나 실패한 저장은 `.bak`도 다른 파일도 남기지 않는다.
  제자리 쓰기(일반 편집, `apply_table_ops`·`apply_body_ops`·`apply_evalplan_fill`, `byte_preserving_patch`, 출력이 원본인
  `run_edit_plan`·`apply_document_commands`)가 모두 같은 `.bak`을 남긴다.
- `undo_last_edit`이 지금 문서 바로 앞의 판이 아닌 `.bak`(기록 없음, `.bak`이 바뀜, 문서가 백업 없이 바뀜)을 `UNDO_BACKUP_STALE`로
  거부하고 아무것도 바꾸지 않는다. 결과에 되돌린 판(`restoredRevision`)과 물린 판(`undoneRevision`)을 싣는다.
  `.bak` 옆의 되돌리기 기록 `<이름>.bak.json`이 근거이고, 저장 결과의 `backup.recordPath`가 그 경로를 알린다.
- `mail_merge`는 모든 문서를 만들고 검사한 뒤 쓴다. 만드는 도중 실패한 행은 파일도 폴더도 남기지 않고, 쓰는 도중 멈추면
  `MAIL_MERGE_PARTIAL_WRITE`가 쓴 파일(`details.written`)을 알린다. `createdCount`는 쓴 파일 수, 새 `replacedCount`는 그중 이미 있던 파일을 바꾼 수다.
- 플러그인 스크립트 `zip_replace_all.py`·`fix_namespaces.py`가 python-hwpx 공개 API(`replace_package_text`,
  `normalize_package_namespaces`)의 얇은 래퍼가 되어 ZIP·XML을 직접 다시 쓰지 않는다(#243). `--inplace`·`--backup`·열기 안전 검사는
  그대로이고 `.bak`은 결과가 검사를 통과한 뒤에 만든다. `check_product_boundary.py`와 `tests/test_document_write_sites.py`가
  승인 스크립트의 ZIP 쓰기를 막는다.
- python-hwpx가 파이썬 경고로만 알리던 것이 도구 결과에 실린다(#244): MCP 호출 관문이 호출 동안의 `UserWarning`·
  `RuntimeWarning`을 결과 `warnings`(오류면 `data.warnings`)에 더한다. 예: 구역이 둘인 문서의 `set_page_setup`이 마지막 구역만
  바꿈, 꼬리말을 새로 써서 쪽 번호가 지워짐, `.hwp`를 열 때 옮기지 못한 내용·읽으며 건너뛴 손상 흔적.
- 편집·생성 도구 결과의 `verificationReport.mutationReport`(생성은 `verification.mutationReport`)에 python-hwpx 저장 영수증
  (`actualMode`·`changedParts`·`preservation`·`verification`·`unverified`·`notices`)을 싣는다(#244).
- `.hwp` 읽기가 python-hwpx 변환 보고(`unconverted`·`dropped`·`damaged`)를 버리지 않는다(#244). `.hwp`→`.hwpx` 변환 결과의
  경고에 손상 흔적(`damaged`)도 적는다.
- 도구의 `ok: false` 보고가 MCP 오류가 될 때 `error.details`에 거부 코드(`refusalCode`)·사유(`reason`)·실패한 단계
  (`failedStepId`, `stepError`)·오류 목록·계획 검증·다음 단계 안내를 싣는다(#246). 절대 경로는 `<path>`로 바꾼다.
- `analyze_form_fill`(옛 경로)이 `apply_form_fill`이 거부할 대상(이미 있는 `.hwp`, 원본 제자리)을 분석에서 거부한다(#246).
  `apply_document_commands`의 없는 입력 문서는 `not_found`로 답한다.
- 평가계획 채우기가 python-hwpx 바이트 패치를 부를 때, 엔진이 `partial=`를 받으면 부분 적용을 이름으로 요구하고(python-hwpx 7.1 대비),
  열기 안전 관문에 떨어진 결과는 입력 바이트를 이어 쓴다.

### Contract

- 도구 설명 가운데 지금 코드와 어긋나거나 조건이 빠진 문장 16개를 고쳤다(python-hwpx#833). 표 칸 배치 인자 이름
  (`table_index`), `create_document_from_plan`의 보고서 모양과 `visual_complete`, `verify_toc` refresh의 Windows COM 오라클,
  `render_preview` PNG·인라인 이미지의 조건, `hwpx_to_html`이 각주·미주를 싣지 않는 것, `verify_form_fill` plan 경로의 판정 값,
  `delete_paragraph`·`create_custom_style`의 경계 동작 들이다. 설명 문장 장부(`docs/tool-description-claims.json`)가 문장마다
  확인 시험을 적고, 시험 없는 문장 수(지금 306개 중 47개)는 줄어들기만 한다(`scripts/description_claims.py --check`).
- MCP `tools/list`가 도구마다 표준 `annotations.readOnlyHint`를 싣는다. 값은 계약의 `mutates`를 뒤집은 것이라,
  파일을 쓰거나 저장 상태를 바꿀 수 있는 도구는 읽기 전용으로 표시되지 않는다. 다른 힌트(`destructiveHint` 등)는 MCP
  기본값 그대로 두었다. 계약 파일에는 새 필드를 넣지 않는다(python-hwpx#833).
- 도구 계약을 `c895883d5f4350ae`에서 `4e596c1766fce332`로 다시 얼렸다(`docs/tool-contract-delta-8.1.0.json`). 도구 이름·수
  (기본 128, 고급 136, skill-required 29)와 하한(core 7.0.0)은 그대로다. 입력 스키마가 바뀐 도구 21개(`mask` 추가),
  출력 스키마가 바뀐 도구 7개, 설명이 바뀐 도구 39개이고, delta의 `changes`에 도구마다 무엇이 바뀌었는지(스키마는 같고 결과의
  뜻만 바뀐 도구 포함) 적었다. table 노드 목록이 바뀌어 `get_document_node`·`query_document_nodes`·`apply_document_commands`
  설명의 공유 catalog 해시도 바뀌었다(#264). paragraph 노드에 `listHead`가 들어가 같은 해시가 한 번 더 바뀌었고,
  `render_preview` 출력에 `pageCountAuthority`가 생겼다(#276).
- `identity.json`은 8.1.0 후보(감사 중에는 `unreleased-candidate`, core 7.0.3 위였고 발행 커밋에서 `release-approved`, core 7.1.0 위)다. 공개 좌표 7.0.3 / 8.0.2 / 8.0.2는
  그대로다. 플러그인 원본(`plugins-src`)도 같은 후보로 옮겼다: 제품 정체성과 틀은 identity에서 다시 쓰고(`previousPublic`은
  공개 좌표, `publicationEvidence`는 없음), 참조 계약 사본·README·API 문서·재생 프로필 `current-8.1.0`을 맞췄다.
- 태그 발행 게이트의 dry run(`scripts/check_tag_release_gate.py --dry-run`)은 아직 발행 승인 전인 후보에서 CHANGELOG
  판·날짜 규칙을 알림으로만 보고한다. 날짜 붙은 판 제목은 승인 상태로 옮기는 발행 커밋이 쓴다. 태그 실행은 그대로 막는다.

## [8.0.2] - 2026-11-28

### Changed

- python-hwpx 하한을 7.0.3으로 올립니다(`python-hwpx>=7.0.3,<8`). HTML 미리보기가 7.0.3의 배치 추정
  (`hwpx.experimental.estimate_layout`)으로 쪽과 줄을 나눕니다. 도구 계약의 `minPythonHwpx`(7.0.0)와 계약 해시
  (`c895883d5f4350ae`)는 그대로이고, `render_preview`의 출력 의미 변화는 `docs/tool-contract-delta-8.0.2.json`에 있습니다.

### Added

- HTML 미리보기는 지원되는 문서의 쪽과 줄을 python-hwpx의 배치 추정으로 나눈다.
  근사로 표시한 요소는 경고에 사유와 건수를 넣고, 추정을 거절한 문서는 사유와 함께 기존 방식으로 보여 준다.
  `render_preview`의 기존 결과 스키마와 도구 계약 해시는 그대로다.
- 배치값이 있는 표는 엔진의 쪽별 행을 보여 주며 반복 머리 행과 병합 칸의 이어지는 줄을 표시한다.
  본문과 표의 줄에 원래 문자 모양을 적용하고, 좌표를 얻은 개체와 주석을 해당 쪽에 배치한다.
- 세로 배치가 근사인 쪽의 줄은 글자 높이가 아니라 엔진의 줄 간격(다음 줄까지의 거리)만큼 자리를 차지한다.
  글자처럼 놓인 표·개체는 제 줄 안에 그려, 표 위에 표 높이만큼 비던 자리가 없다. 행 배치가 없는 표의 행은 문서에 적힌 칸 높이를
  최소 높이로 삼고, 칸의 무늬·그러데이션 채우기는 한 색으로, 종이 전체에 깐 쪽 배경(색, 늘여 넣은 그림)은 쪽 뒤에 그린다.
  이렇게 줄여 그린 것과 그리지 못한 채우기는 `limitations`에 사유와 건수로 싣는다.
- 엔진이 행을 놓은 표의 칸은 엔진의 줄을 그대로 쓰되, 문단 정렬과 칸의 세로 정렬을 따르고 줄이 서로 겹치지 않게 놓는다.
  엔진이 칸 줄의 자리를 주면 그 간격을, 주지 않으면 문서에 적힌 줄 간격을 쓰고 후자는 `limitations`에 센다.
  칸 안의 표는 엔진이 놓은 줄 자리와 쪽에 한 번만 그리고, 칸 안의 그림·도형·수식·양식 개체는 개체나 자리 표시로 남긴다.
  첫 행이 합쳐진 표도 열 너비가 문서대로이고, 행 높이는 테두리 두께만큼 늘지 않는다. 칸보다 넓게 그려지는 줄은 브라우저에서 칸 폭에 맞춰 좁힌다.
- 엔진의 줄이 문서의 글을 다 담지 못해도 미리보기에서 글이 사라지지 않는다. 칸·본문 문단·머리말·꼬리말·주석에서 엔진 줄이
  담지 못한 글(줄이 없는 문단, 글이 빠진 줄, 표와 같은 줄의 글, 엔진이 어느 행에도 놓지 않은 칸)은 제자리의 쪽에 근사로 한 번
  그리고 `limitations`에 센다. 그림·도형의 캡션을 개체 옆에 그린다. 메모(쪽에 나오지 않는 글)는 전처럼 그리지 않는다.
- 미리보기는 꾸러미를 따로 다시 열지 않고 python-hwpx가 연 문서에서 부품을 읽는다. python-hwpx가 변환해 여는 `.hwp`도
  변환된 모습으로 보여 주며 변환에서 빠진 것을 알린다. python-hwpx가 거절한 원본의 동작과 오류는 그대로다.
- 엔진이 행의 위치·높이와 표의 왼쪽 끝(`TableRowPlacement.x`), 칸의 사각형, 칸 줄의 위치(세로 정렬 반영)를 모두 준 표는
  그 좌표에 그린다. 칸 테두리는 칸 가장자리에 걸쳐 그어 이웃 칸과 한 줄이 되고, 줄은 엔진의 자리와 너비에 놓는다.
  쪽의 모든 요소가 좌표를 가지면 그 쪽은 흐름에서 벗어난다. 캡션·개체·주석·칸 안의 표를 가진 표, 흐름으로 그리는 쪽의 표는
  전처럼 행이 흐르며, 그렇게 그린 표만 `limitations`(`table content uses approximate flow within engine row pages`)에 센다.
- 메모가 있는 문서는 `limitations`에 메모 수를 싣는다(kind `memo`, reason `memo text is not part of the page`). 메모 글은 전처럼 그리지 않는다.
- 엔진이 사각형을 준 개체는 좌표 쪽의 그 자리에 그 크기로 그린다. 그림은 문서의 그림 파일, 도형은 파일의 선 색·굵기와 단색 채우기의
  윤곽(무늬·그러데이션·그림 채우기와 점선 등은 줄여 그리고 센다), 글상자는 엔진이 준 줄을 상자 안 그 자리에, 수식은 MathML,
  차트·OLE·양식 개체는 상자와 자리 표시로 그린다. 묶음은 그 사각형 안에 구성원을 제자리에 그린다. 글 앞 개체는 글 위에, 글 뒤 개체는 글 아래에 겹친다.
- 자리가 없는 개체가 다른 것을 밀지 않으면(글 앞·뒤 개체, 크기를 알고 그 쪽에 문단 줄이 있는 글자처럼 놓인 개체) 쪽은 좌표로 그리고
  그 개체만 근사 자리에 그려 `limitations`에 센다. 엔진이 사각형을 준 개체만 칸에 가진 표도 좌표로 그린다.
- 머리말·꼬리말·주석은 본문 흐름 밖, 종이의 제자리에 그린다(흐름 쪽에서도 본문 자리를 차지하지 않는다). 엔진 줄이 내용을 다 담지 못하면
  엔진이 준 영역 안에 통째로, 쪽을 받지 못한 것(홀·짝 쪽 전용 등)은 문단이 있는 쪽의 머리말·꼬리말 여백(주석은 본문 아래 끝)에 근사로 그리고 센다.
- 흐름으로 그리는 쪽도 단을 지킨다. 단이 둘 이상인 쪽은 단 구성 구역(`ColumnArea`)마다 한 줄, 단마다 엔진의 너비·간격의 상자를 두고
  엔진이 그 단에 놓은 줄·표·개체만 문서 순서대로 넣는다. 단의 첫 줄이 엔진에서 아래에 놓였으면(여러 단에 걸친 표 아래) 그 단은 그 줄 높이에서 시작한다.
  간격을 모르는 단은 고르게 벌리고 센다. 한 단 쪽은 전과 같다.
- 흐름 쪽의 상자는 종이 높이를 지킨다. 근사 흐름이 본문 아래 끝을 넘으면 넘친 줄·표 행을 쪽 아래 "넘침" 띠로 옮겨 보이고(쪽 배경도 띠 뒤에 깐다),
  꼬리말과 아래쪽 쪽 번호는 쪽 상자의 맨 아래 꼬리말 자리에 붙는다. 엔진이 놓지 않은 본문 문단의 머리말·꼬리말도 본문 흐름이 아니라 여백에 그린다.
- 쪽 번호를 그 쪽의 번호로 보인다. 머리말·꼬리말 안의 `hp:autoNum`(쪽 번호·전체 쪽 수)과 본문의 `hp:pageNum`(쪽 번호 자리, 양옆 글자 포함)은
  엔진의 쪽 순서로 센 번호(구역의 `hp:startNum`, `hp:newNum`으로 다시 시작)를 파일의 번호 모양으로 쓴다. 모르는 모양은 아라비아 숫자로 쓰고 센다.
  `hp:pageNum`은 머리말·꼬리말 여백의 근사 자리에 그리고 쪽마다 센다. `hp:pageHiding`으로 감춘 쪽에는 그리지 않는다.
- 쪽 번호는 엔진이 센 번호(`PagePlacement.number`)를 쓴다. 엔진이 번호를 주지 않는 쪽만 미리보기가 앞 쪽에 이어 세고, 그 번호를 그릴 때 센다.
- 칸의 한 줄에 홀로 글자처럼 놓인 표(칸 안 표)를 엔진이 준 행의 자리에 그린다. 칸이 담은 표가 모두 좌표를 받으면 바깥 표도 좌표로 남고
  (그 쪽은 흐름에서 벗어난다), 칸 안 표를 담은 줄은 비워 두고 칸 안 표를 그 쪽의 엔진 자리에 그린다. 칸에 머리말·꼬리말 조판 부호가 있어도
  표는 좌표로 남고 머리말·꼬리말은 엔진이 준 쪽의 제자리에 그린다(홀·짝 쪽 머리말·꼬리말도 엔진이 준 쪽에).
- 엔진이 행을 주지 않는 글 앞·뒤 표는 쪽을 흐름으로 만들지 않고, 파일의 `hp:pos` 기준(종이·본문·단·문단의 첫 줄)과 정렬·거리로
  근사 자리에 겹쳐 그린 뒤 센다. 브라우저에서 종이 아래로 넘치면 쪽 상자를 늘려 보이고 점선으로 표시한다.
- 칸 안 그림이 제자리에 그려질 때 그림 번호를 한 번 더 세던 문제를 고쳤다.
- 문단 번호·개요 번호·글머리표("1.", "가.", "●" 등)가 미리보기에서 빠지지 않는다. python-hwpx가 문서 순서로 센 번호
  (`hwpx.tools.exporter.ListLabels`, 엔진이 번호 자리를 잴 때 쓰는 셈)를 문단 첫 줄 앞에 문단 끝 글자 모양과 번호 뒤 간격으로 그린다
  (본문, 칸, 글상자, 캡션). 엔진이 번호 자리를 주지 않으므로 번호를 그린 문단 수를 `limitations`에 세고, 쓰지 못하는 번호 모양은 따로 센다.
  엔진의 줄이 번호(`line.label`)를 주면 그것을 쓴다. 추정을 거절한 문서의 근사 미리보기는 그대로다.
- 머리말·꼬리말을 영역 안에 통째로 그릴 때 엔진이 준 줄의 높이에 각 문단을 놓고, 표만 담은 빈 문단은 빈 줄 없이 표만 그린다
  (머리말 상자가 본문 첫 줄과 겹치던 것). 흐름 쪽의 여러 단에서는 단 구성 구역 맨 앞의 단보다 넓은 표를 단들 위에 가로질러 두고
  단은 그 아래에서 시작한다(넓은 표가 옆 단의 줄을 덮던 것). 엔진이 문단 첫 줄보다 위에 놓은 표는 그 줄 앞에 둔다.
  흐름 쪽에서 아무것도 보이지 않는 빈 줄만 본문 아래 끝을 넘으면 넘침 띠를 띄우지 않는다.
- 칸 테두리 정의의 대각선(`hh:slash`·`hh:backSlash`, `centerLine`)을 `hh:diagonal`의 굵기·색으로 칸 상자를 가로질러 그린다
  (좌표로 그린 칸, 흐름으로 그린 칸, 머리말·꼬리말에 통째로 그린 표). `hh:diagonal`이 없거나 `NONE`이면 긋지 않는다.
  중심선 옆의 사선, 꺾인·반대 방향 대각선, 실선이 아닌 선 모양, 가운데 선은 줄여 그리고 `limitations`에 센다.
  추정을 거절한 문서의 근사 미리보기는 그대로다.
- 단 사이 선(`hp:colLine`, python-hwpx의 `ColumnArea.separator`)을 그린다. 엔진이 선의 x를 주지 않으므로 단 간격(`gaps`,
  같은 너비의 단은 `gap`)의 가운데에, 단 구성 구역의 top부터 다음 구역 top 또는 본문 아래 끝까지 종이 위 자리에 긋는다(흐름 쪽도 같은 자리).
  엔진이 그 쪽에 놓은 표 행이 간격을 가로지르면 그 높이에서는 선을 끊는다. 실선이 아닌 선, 굵기를 모르는 선, 간격을 모르는
  구역(긋지 않음)은 `limitations`(kind `column-line`)에 센다.
- 머리말·꼬리말이 줄에 담은 표(python-hwpx의 `AreaPlacement.tables`)를 그 영역이 그려지는 쪽마다 엔진 자리(행 top, 영역 왼쪽 끝
  기준 x, 칸·칸 줄)에 본문의 좌표 표와 같은 방식으로 그린다. 칸의 쪽 번호(`hp:autoNum`)는 그 쪽의 번호로 넣는다. 표만 담은 줄은
  따로 그리지 않고, 영역의 글이 엔진 줄로 다 나오면 영역을 통째로 근사하지 않는다. 엔진이 행 top을 주지 않는 표는 x는 엔진 값,
  세로는 영역의 세로 정렬(`hp:subList@vertAlign`)에 맞춰 근사로 두고 센다. 엔진이 행을 주지 않는 표는 전처럼 영역 안에 근사로 그린다.
  칸이 개체(그림·도형·글상자·수식 등)나 표·캡션을 담아 그것이 영역과 함께 자리를 받지 못하는 표는 좌표로 그리지 않고 영역을
  통째로 근사로 그려 그 개체와 그 안의 글이 사라지지 않게 하고 `limitations`에 센다.
- 탭이 있는 줄은 엔진이 잰 탭 자리(python-hwpx의 `LinePlacement.tabs`·`TableCellLinePlacement.tabs`)에서 글을 나눠, 탭 뒤
  조각마다 엔진이 말한 x에서 시작하게 그린다(본문·칸·글상자·머리말·꼬리말, 좌표 쪽·흐름 쪽). 앞 조각을 브라우저 글꼴이 넓게
  그려도 뒤 조각의 시작은 엔진 값이라 줄마다 탭 자리가 세로로 맞는다. 가운데·오른쪽 정렬 줄은 첫 조각을 엔진이 탭을 시작하는
  자리에서 끝나게 둔다. 채움 글자(`hh:tabItem@leader`)가 있는 탭은 엔진의 탭 시작부터 끝까지 그 종류의 선(점선·실선·파선·
  이중선, 다른 종류는 점선으로 세어)으로 채운다. 엔진이 자리를 주지 않는 탭은 전처럼 브라우저 탭 폭으로 두고 엔진의 사유로
  `limitations`(kind `tab`)에 센다. 칸 줄이 칸보다 넓으면 조각마다 제 자리 안에서 좁힌다.

### Fixed

- 표나 개체의 좌표를 얻지 못한 쪽은 본문과 함께 문서 순서대로 보여 줍니다.
  쪽 수와 엔진이 제공한 줄바꿈을 유지하고, 세로 배치가 근사인 쪽과 본문 높이를 넘긴 쪽을 표시합니다.
- 배치 추정이 거절한 문서의 근사 미리보기가 구역에 바로 놓인 표(문단 밖의 `hp:tbl`)와 그 글을 빠뜨리던 것을 고칩니다.
  이제 문단 사이 제자리에 그립니다. 근사 미리보기의 다른 부분은 그대로입니다.
- `set_header_footer`·`set_page_number`의 `pageNumberCount`가 한/글이 쓰는 모양의 쪽 번호도 셉니다. 한/글은 머리말·꼬리말의
  쪽 번호를 자동 번호(`hp:autoNum numType="PAGE"`) 하나로만 쓰는데, 지금까지는 쪽 번호 컨트롤(`hp:pageNum`)만 세어 한/글에서
  넣은 쪽 번호를 0개로 알렸습니다. 이제 문단마다 자동 쪽 번호와 쪽 번호 컨트롤 중 많은 쪽을 셉니다. python-hwpx 7.x가 쓰는
  모양(둘 다)이나 컨트롤만 있는 옛 문서는 전과 같은 수가 나오고, 전체 쪽 수(`TOTAL_PAGE`)는 세지 않습니다. 엔진이 뒤 판에서
  한/글처럼 자동 번호만 쓰게 되어도 이 수는 바뀌지 않습니다.

## [8.0.1] - 2026-11-26

### Changed

- python-hwpx 하한을 7.0.2로 올립니다(`python-hwpx>=7.0.2,<8`). 7.0.2가 이미 있는 `.hwp`를 엔진의 모든 쓰기 길에서 지키고,
  구역 설정이 뒤 문단에 있는 문서(6.x가 만든 모양)를 저장할 때 첫 문단으로 옮깁니다. 아래 수정 가운데 여럿이 그 동작에 기댑니다.
  도구 계약의 `minPythonHwpx`(7.0.0)와 계약 해시(`c895883d5f4350ae`)는 그대로입니다.

### Fixed

- `apply_table_ops`·`apply_body_ops`·`apply_evalplan_fill`·`apply_form_fill(plan=)`이 거부되거나 실패할 때마다 문서 폴더에
  문서 전체 사본(`.hwpx-mixed-form-recovery-…`, 숨은 이름)을 하나씩 남기던 것을 고칩니다. 없는 표 번호나 없는 문단처럼 아무것도
  바꾸지 않은 거부도 사본을 남겨, 세 번 거부하면 세 개가 쌓였습니다(8.0.0은 `dry_run`일 때만 막았습니다). 이 사본은 쓰는 도중
  실패했을 때 호출 전 바이트를 되살리려고 두는 것이므로, 이제 호출이 끝나면 지웁니다. 성공했을 때, 아무것도 바꾸지 않고 거부했을 때,
  쓰다 실패해 문서를 호출 전 바이트로 되돌렸을 때가 모두 그렇습니다. 사본이 남는 경우는 둘입니다. 문서가 호출 전 바이트로 돌아오지
  않았을 때(그 사이 다른 프로그램이 문서를 바꾼 경우 등, 사본이 유일한 복구 수단)와 사본을 지우지 못했을 때(다른 프로그램이 열어 둔
  경우)입니다. 그때는 결과의 `verificationReceipt.rollbackPreservation.recoveryCopy`(`filename`, `reason`:
  `output-changed`·`not-removed`)와 MCP 오류의 글·`details.recoveryCopy`가 그 파일 이름을 알립니다. 사본을 지우지 못한 것만으로는
  성공한 쓰기를 되돌리지 않습니다(지금까지는 문서를 되돌리고 실패로 알렸습니다). 전 판이 남긴 `.hwpx-mixed-form-recovery-*` 파일은
  이 판이 지우지 않습니다. 어떤 도구도 그 파일을 다시 읽지 않으므로 손으로 지워도 됩니다(각 파일은 그것을 남긴 호출 직전의 문서
  바이트 그대로이니, 문서가 멀쩡한지 먼저 확인하세요).
- `mail_merge`가 같은 파일 이름으로 풀리는 행이 있는 실행을 쓰기 전에 거부합니다. `filename_pattern="{name}.hwpx"`에 이름이 같은
  행이 둘이면 뒤 행의 문서가 앞 행의 문서를 덮어썼는데, 보고는 모든 행을 만들었다고 했습니다(`createdCount`가 행 수, 파일은
  하나 적음). 이제 아무것도 쓰기 전에 이번 실행의 출력 이름을 모두 풀어 보고, 같은 파일로 가는 이름이 둘 이상이면
  `MAIL_MERGE_FILENAME_COLLISION`으로 거부합니다. 대소문자만 다른 이름(`Kim.hwpx`·`kim.hwpx`), `.hwpx`를 붙이거나 경로·금지
  문자를 정리한 뒤 같아지는 이름, `zip_filename`이 행 문서와 같은 파일인 경우도 충돌입니다(Windows에서 같은 파일이면 충돌).
  오류의 `details.collisions`에 파일 이름과 행 번호(`rowIndexes`)가 실리고, 이름 패턴에 행마다 다른 값(예: `{index:03d}_{name}.hwpx`)을
  넣으라는 안내가 붙습니다. 거부한 호출은 출력 폴더를 만들지도, 그 안의 파일을 바꾸지도, ZIP을 쓰지도 않습니다.
  `strict=True`로 건너뛰는 행은 쓰지 않으므로 충돌로 세지 않습니다. 출력 폴더에 이미 있던 같은 이름 파일은 전처럼 `.bak`으로
  남기고 덮어씁니다. 파이썬에서 `hwpx_automation.mail_merge.merge_template_rows`를 직접 부르면
  `MailMergeFilenameCollisionError`(`ValueError`)입니다.
- `remove_memo`가 메모가 없는 문단에 불렸을 때 `memo_removed: false`를 돌려주고 파일을 쓰지 않습니다. 지금까지는 지운 메모가
  없어도 `memo_removed: true`를 돌려주고 문서를 다시 써서 백업을 한 칸 밀었습니다(그 뒤의 `undo_last_edit`는 직전 편집이 아니라
  같은 내용의 판으로 돌아갔습니다). 이제 지운 메모가 없으면 문서의 바이트도, `.bak`도, 폴더의 다른 파일도 호출 전과 같고,
  결과에는 `verificationReport`·`backup` 없이 `document_revision`만 실립니다. `dry_run=True`도 같은 값을 돌려줍니다.
  지운 메모의 수를 `removed_count`로 함께 돌려줍니다. 메모를 지운 호출은 전과 같습니다.
- Codex·OpenClaw·Hermes 플러그인도 `python-hwpx-automation`의 `preview` extra를 설치합니다. Claude 번들의 잠긴 런타임만
  `[mcp,preview]`로 고쳤고, 번들 런처(Codex)와 OpenClaw·Hermes 설치 안내는 `[mcp,oracle]`만 설치해 `latex2mathml`이 없었으며
  `render_preview`의 수식이 LaTeX 코드 블록으로 보였습니다. 플러그인의 설치 좌표를
  `python-hwpx-automation[mcp,oracle,preview]`로 고치고(`plugins-src/packaging/product-identity.json`, 런처 틀, 두 설치 안내),
  번들 검사가 설치 extra에 `preview`가 있는지 확인합니다. 판 번호와 Claude `uv.lock`은 그대로입니다.
- `apply_form_fill(plan=…)`의 실제 적용이, 문서가 작업 폴더 루트 바로 아래가 아니라 **하위 폴더**에 있으면 늘
  `verification_failed`로 끝나고 되돌려지던 것을 고칩니다(8.0.0도 같습니다). 계획의 게시자는 환경 작업 폴더를 기준으로 쓰는데,
  쓴 파일을 다시 읽어 확인하는 쪽은 문서가 든 폴더를 기준으로 삼아 "출력의 부모 폴더가 바뀌었다"로 읽었습니다. 게시 영수증은
  그것이 허가된 기준 폴더로 읽고, 실패 뒤 되돌리기도 같은 기준으로 합니다(같은 신원 확인: 기준·부모 폴더의 장치·inode, 대상의
  해시). 루트 바로 아래의 문서는 전과 같습니다.
- 구역 설정(`hp:secPr`)이 구역 첫 문단이 아닌 뒤 문단에 있는 문서(python-hwpx 6.x의 `insert_paragraphs(0, …)`가 만든 모양)를
  열기부터 거부하던 것을 고칩니다(#247). 지금까지는 읽기 도구도 편집 도구도 코드 없는 `package validation failed`로 끝났습니다.
  열기 관문이 이 한 가지 모양(`section-properties-not-first`)만 통과시켜 읽기 도구가 그대로 읽고, 편집 도구가 저장하면
  python-hwpx 7.0.2가 구역 설정을 첫 문단으로 옮깁니다(용지·여백 값 유지). 옮긴 사실은 저장 결과의
  `verificationReport.visualComplete.warnings`에 구역 번호와 함께 실립니다. 원본은 `.bak`으로 남고 `undo_last_edit`이 그대로
  되돌립니다. 그 밖의 열기 안전 오류는 전처럼 거부하되, 이제 `DOCUMENT_OPEN_FAILED` 코드와 `repair_hwpx` 안내, 실패한 검사 이름
  (`details.failedChecks`)이 함께 갑니다. python-hwpx 7.0.0·7.0.1은 이 모양의 저장을 거부하는데, 그 거부도 "도구 인자 오류"가 아니라
  `DOCUMENT_SAVE_FAILED`(`coreCode: section-properties-not-first`)로 알립니다. 바이트를 직접 고치는 도구(`apply_table_ops`,
  `apply_body_ops`, `byte_preserving_patch`)는 이 모양을 전처럼 거부합니다. `copy_document`의 `.hwpx`→`.hwpx` 복사는 열기와 같은
  관문을 써서 이 모양을 그대로(같은 바이트로) 복사하고, 그 밖의 열기 안전 오류는 `DOCUMENT_OPEN_FAILED`로 거부합니다
  (지금까지는 코드 없는 `INVALID_ARGUMENT`였습니다).
- python-hwpx 7.0.2가 이미 있는 `.hwp`를 덮어쓰지 않겠다고 거부할 때 내는 코드(`hwp5-overwrite-existing`)를
  `HWP_OVERWRITE_EXISTING`으로 알립니다. 지금까지는 "HWP 문서를 읽을 수 없습니다"(`HWP_DOCUMENT_UNREADABLE`)로 잘못 옮겨졌습니다.
- `docs/use-cases.md`의 MCP 설정 예시가 옛 판(`python-hwpx-automation[mcp]==6.1.3`, 공개 보안 권고문의 영향 범위)을 고정하던 것을
  지금 공개 판으로 고칩니다. 공개 문서(`README.md`, `docs/*.md`, `plugins-src/**/*.md`; 발행 기록 제외)의
  `python-hwpx(-automation)[…]==X.Y.Z`가 `identity.json`의 공개 좌표와 같은지 시험이 지킵니다.
- Claude 번들의 잠긴 런타임이 `python-hwpx-automation[mcp,preview]`를 설치합니다. 7.0에서 미리보기가 automation으로 옮겨져 core의
  `preview` extra가 비었는데 번들은 그것만 고정해 `latex2mathml`이 없었고, `render_preview`의 수식이 늘 LaTeX 코드 블록으로
  보였습니다. `uv.lock`에 `latex2mathml`을 해시와 함께 잠그고, 번들 검사가 그 extra와 잠금을 확인합니다. 플러그인 README·
  `references/api.md`의 "최소 호환 버전" 줄이 성립하지 않는 조합(core 7.x + automation 7.2)처럼 읽히던 것도 구성요소별
  하한이라고 고쳐 적습니다.
- `.hwp`에서 연 문서를 편집 도구가 원본 `.hwp` 경로에 다시 만든 `.hwp`로 덮어쓰던 것을 고칩니다(8.0.0에서 `search_and_replace` 등이
  원본을 바꾸고 `.bak`을 남겼습니다). 이제 이미 있는 `.hwp` 파일은 어떤 문서로도 덮어쓰지 않습니다. 제자리 편집,
  `copy_document(고친.hwpx, 원본.hwp)`, `.hwp`→이미 있는 `.hwp` 복사를 모두 `HWP_OVERWRITE_EXISTING`으로 거부하고, 새 `.hwp`
  이름으로 쓰거나 `.hwpx`로 저장하라고(원본을 고치려면 `copy_document`로 `.hwpx` 사본을 만들라고) 안내합니다. 미리 실행(`dry_run`)도
  같게 거부하며, 거부하면 `.bak`도 남기지 않습니다. 새 `.hwp` 파일로 쓰는 것(실험 기능)은 그대로입니다. python-hwpx가 거부한
  `.hwp` 쓰기(`hwp5-write-lossy-source`, `hwp5-overwrite-source`)는 "읽을 수 없습니다"가 아니라 `HWP_WRITE_LOSSY_SOURCE`·
  `HWP_OVERWRITE_EXISTING`으로 알립니다. `HWPX_PACKAGE_REQUIRED`·`READ_ONLY_HWP_DOCUMENT` 안내에서 `.hwp`를 그대로 편집한다는
  문장을 빼고 ".hwp는 읽기만"에 맞췄습니다.
- 이미 있는 `.hwp`를 덮어쓰던 남은 길을 막습니다(#241). `create_comparison_table_document`·`create_proposal_document`
  (제안서 도구는 오류를 돌려주면서 이미 바꿔 놓았습니다), `run_edit_plan`의 `plan.output`, `repair_hwpx(overwrite=true)`,
  `compose_exam`의 `output`, `mail_merge`의 `zip_filename`, 명령줄 `hwpx set|add|remove|move|copy|batch|replay … old.hwp --overwrite`가
  이미 있는 `.hwp`를 다시 만든 HWP나 HWPX(ZIP) 바이트로 바꿨습니다. 이제 모두 쓰기 전에 거부하고(`HWP_OVERWRITE_EXISTING`,
  명령줄은 `invariant_violation`), 그 파일의 바이트는 그대로이며 옆에 아무것도 남기지 않습니다. 새 `.hwp` 이름으로 쓰는 것은
  그대로입니다. `run_edit_plan`은 `dry_run`에서도 같게 거부합니다.
- 출력 이름에 이미 다른 `.hwpx` 문서가 있으면 그 문서를 `.bak`으로 남기고 덮어씁니다(#241). 지금까지 `copy_document`
  (대상을 생략했을 때의 `<이름>_copy.hwpx` 포함), `create_document_from_plan`·`create_government_report_document`·
  `create_comparison_table_document`·`create_proposal_document`, `add_tracked_edit`, `apply_table_ops`·`apply_body_ops`·
  `apply_evalplan_fill`의 `output=`, `run_edit_plan`의 `plan.output`, `apply_form_fill`(옛 인자), `compose_exam`, `mail_merge`
  (문서와 `zip_filename`)는 백업 없이 바꿔, 출력 이름을 잘못 주면 다른 문서가 사라졌습니다. 이제 편집 도구와 같은 규칙으로
  `<이름>.bak`에 직전 바이트를 두고 그 앞의 것은 `.bak.1`…`.bak.5`로 밉니다. 결과가 dict인 도구(`copy_document`, `create_*`,
  `add_tracked_edit`)는 `backup`(`created`·`path`·`rotatedPaths`)을 싣습니다. 원본 자체를 출력으로 주는 제자리 편집과
  `overwrite=true`를 직접 준 호출은 그대로입니다. 배포 스크립트 `zip_replace_all.py`·`fix_namespaces.py`도 이미 있는 `.hwp`
  출력을 거부합니다(종료 코드 2).
- `hwpx_automation.markdown.to_markdown`·`to_html`이 열린 문서 말고 파일 경로(`str`·`Path`)와 HWPX 바이트도 받는다.
  6.x `hwpx.tools.exporter.export_markdown(bytes)`·`markdown_export.export_markdown(path)`가 받던 입력인데 8.0.0은
  문서만 받아, 같은 인자로 옮긴 코드가 `AttributeError: 'str' object has no attribute 'oxml'`을 만나고 표 없는 대체 경로로
  넘어갔다(python-hwpx#821). 경로·바이트는 여기서 열고 다 쓴 뒤 닫는다. 그 밖의 값은 무엇을 받는지 알려 주는
  `HwpxTypeError`다.
- 공개 `hwpx_automation.office.rendering.hancom_desktop_lock(wait=)`이 Windows에서도 실제로 잠근다(지금까지는 일부러
  아무것도 하지 않았다). Windows COM 클라이언트는 다른 클라이언트가 띄운 자동화 한/글에 붙을 수 있고 렌더는 끝에 `Quit()`로
  한/글을 닫아, 동시에 돈 두 렌더가 서로를 깨뜨릴 수 있었다(airmang/hwpx-school#19). 잠금 파일은
  `%LOCALAPPDATA%\hwpx-automation\hwpx-hancom-gui-<사용자 이름>.lock`(없으면 사용자 임시 폴더)의 첫 바이트 `msvcrt`
  잠금이고, macOS와 같은 뜻(같은 스레드 중첩, 다른 스레드·프로세스는 `wait`초까지 기다림, 넘기면 `HancomBusy`)이다.
  Windows의 `HancomBusy`는 메시지와 `worker_reason`이 `HANCOM_DESKTOP_BUSY`이고, macOS는 경로·`MAC_GUI_BUSY` 모두 그대로다.
  `render-pdf --backend windows`, 렌더 워커의 Windows 세션, `WindowsComOracle`의 렌더·`refresh_document`·`open_check_many`
  (MCP 도구가 부르는 길)가 PowerShell을 띄우는 동안 이 잠금을 쥔다. 차례가 끝내 안 오면 PowerShell을 띄우지 않고
  `render-pdf`는 `hancom-busy`, 워커는 `HANCOM_DESKTOP_BUSY`, 오라클은 렌더 실패(`open_check_many`는 `unverified`)로 끝난다.
  Windows에서 `_gui_lock_path()`가 `os.getuid()` 때문에 실패하던 것도 함께 고쳤다. 잠금 구현은 COM 백엔드 옆
  `office.rendering.oracle`로 옮겼고(`mac_session`이 오라클을 가져오므로 거기 두면 import 순환), `mac_session`은
  `HancomBusy`·`hancom_desktop_lock`·`_gui_lock_path`를 같은 객체로 다시 내보낸다.
- PyPI 패키지 설명(README)의 저장소 문서 링크가 PyPI 아래 상대 경로로 풀려 404가 나던 것을 GitHub 절대 주소로 바꿨다
  (#232). 시험이 상대 링크가 다시 들어오지 않게 지킨다.
- `search_and_replace`·`batch_replace`(와 `apply_edits`의 `replace_text`·`batch_replace`)가 `find_text`와 같은 범위를
  돈다. 지금까지는 본문 표의 칸까지만 바꿔서 칸 안에 놓인 표(2단·3단 중첩 포함)의 글은 `find_text`가 찾아도 0건
  바뀌었다(#212). 이제 본문 문단과 모든 표 칸(칸 안의 표 포함)의 문단을 한 번씩 돌아, 찾은 수와 바꾼 수가 같다.
  `dry_run`도 같은 수를 보고한다.
- minimal 프로필의 `apply_text_changes` 결과가 python-hwpx가 알려 준 것을 버리지 않는다(#209). 서식이 섞인 run을
  가로지르거나 탭·줄바꿈을 넣어 첫 run 서식으로 다시 쓴 id(`rewritten`), 칸 넘침을 재지 못한 경고(`warnings`),
  넘침 항목의 `linesBefore`·`confidence`를 싣는다. 저장 여부(`saved`)와 사람이 볼 것이 있는지(`reviewRequired`)를
  따로 알려, 알 수 없는 id가 섞여 `ok`가 false여도 아는 id는 이미 저장됐음을 구분한다. `ok`의 뜻(모든 id를 알고
  저장본이 열기 안전)은 그대로다. 도구 설명의 "formatting kept"는 "rewritten에 든 id 말고는 서식 유지"로 고쳤다.
- 문서 계획(document plan)의 목록과 표를 바로잡습니다(#215, #214). bullets 항목 `{"text": ..., "children": [...]}`가
  `{'text': ...}` 꼴의 글로 찍히던 것을, 깊이마다 제 글머리표와 들여쓰기를 가진 목록 수준으로 씁니다(v1·v2·보고서 모양.
  양식 프로필은 읽는 차례대로 본문 문단). 글로 쓸 수 없는 항목(글 없는 객체, 목록, null)과 번호 목록의 객체 항목은
  검증이 `unsupported_bullet_item`·`unsupported_list_item`으로 거부합니다. `get_document_plan_schema()`가 그리는 꼴대로
  v2 계획이 최상위 `blocks`를 주면 한 구역 문서로 받습니다(`sections`와 함께 주면 `conflicting_plan_body`). v2 표가
  `headerShading`·`columnWidths`·`merges`를 주어도 머리 행은 새 문서 표의 머리 행 규칙(굵게·가운데·음영·쪽마다 반복)을
  따르고, 준 값은 그 위에 얹으며, 열 너비를 주지 않았으면 글 길이대로 나눕니다. v1 표도 열 너비를 주면 머리 행을 쪽마다
  반복합니다. `tableProfile="government"`는 기본 표와 같은 표를 그린다고 적고, v2에서도 모르는 이름을 경고합니다.
- 평가계획 채우기(`fill_evalplan`)가 정기시험이 있는 과목의 반영비율 표를 망가뜨리지 않고, `phase="clean"`이 AI 활용 상자의
  양식 안내를 남기지 않는다. 검토 MD §6에 정기시험 열이 있으면 양식의 정기시험 열을 모두 지우던 것을, 시기/영역 이름(2차·선택형)이
  맞는 열은 남기고 MD에 없는 열만 지운 뒤 정기시험 비율·시기·성취기준을 채운다(반영 비율이 100%/100%로 나오던 것, #202). 수행평가만
  있는 과목은 전처럼 정기시험 열을 모두 지운다. 채점기의 "정기시험 열 부재" 규칙도 MD에 정기시험이 있으면 "열 유지"로 본다.
  clean 단계는 `(**) : …` 안내 줄과 파란 `ex) …` 예시 줄(이어지는 줄 포함)을 지우고, §10에 "AI를 활용하여 … 하는 행위" 문장이
  있으면 그 구절로 `(**)` 자리를 채운다. 문장이 없으면 자리를 그대로 두고 `content_report["finalize"]["placeholders_left"]`에
  알린다(#205).
- 개인정보 검사의 범위와, 가림을 준 경로에서 새던 두 곳을 고칩니다(#245, #248, python-hwpx#834).
  `scan_personal_info(filename)`는 본문과 표 칸만 보고 `total: 0`을 범위 없이 돌려주었습니다. 이제 python-hwpx의 모든 자리
  순회(`doc.text.iter_paragraphs()`)로 표 칸 안의 표·글상자·캡션·머리말·꼬리말·각주·미주·메모·바탕쪽·숨은 설명까지 보고,
  덧말을 단 글·겹쳐 쓴 글자, 누름틀 안내문·도움말, 양식 개체(입력 상자 등)의 글, 수식, 문서 정보(제목·만든 사람 등),
  미리 보기 글(`Preview/PrvText.txt`)도 검사합니다. 결과에 검사한 자리(`scanned`), 자리별 건수(`byPlace`), 검사하지 않은
  자리와 까닭(`notScanned`: 그림 속 글자, 글맵시·차트·OLE, 하이퍼링크 주소, 작성자 이름·문서 이력, 읽지 못한 자리)을
  싣습니다. `total`·`byType`은 이 모든 자리를 센 값이라, 같은
  번호가 본문과 미리 보기 글에 있으면 2건입니다. 원본값을 돌려주지 않는 것은 그대로입니다.
  `hwpx_automation.markdown.to_markdown`·`to_html`은 `masking_policy`를 주어도 `notes=True`(각주·미주 글을 끝에 싣는 기본 꼴)의
  각주·미주 글을 가리지 않았는데, 이제 본문처럼 가립니다. `hwpx_extract_json(format_detail=True)`는 기본 가림에서 문단
  `text`만 가리고 `format.runs[].text`와 각주의 `bodySpans[].text`는 런마다 따로 보아, 서식이 달라 런이 나뉜 번호가 조각으로
  나왔습니다. 이제 런 글을 문단 글 기준으로 가립니다(가린 값은 그 값이 시작한 런에 실리고, 이어 붙이면 가린 문단 글과
  같습니다. `mask=False`는 그대로 원문). 문서도 지금 동작에 맞췄습니다: 가리는 도구는 `get_document_text`·`hwpx_to_markdown`·
  `hwpx_extract_json`·`document_to_markdown`·`document_extract_json` 다섯이고 그 밖의 읽기 도구는 원문을 준다는 것, 탐지하는
  표기와 못 잡는 표기, minimal 프로필의 `read_outline`은 문단마다 앞 200자까지 원문을 싣는다는 것(`plugins-src`의
  `SKILL.md`·`references/workflows-pii.md`·`workflows-reading.md`, README). 도구 설명과 인자는 바꾸지 않았습니다.

### Docs

- 호환 배포 `hwpx-mcp-server`의 README가 8.x 실제 모습(같은 판 번호로 `python-hwpx-automation[mcp]`를 정확히 요구,
  남은 것은 옛 콘솔 명령과 `import hwpx_mcp_server` 두 가지)을 적고, 정하지 않은 제거 시점을 약속하지 않는다(#234).
- `plugins-src/README.md`가 없어진 매일 갱신 봇 대신 실제 경로(배포 뒤 손으로 돌리는 `plugins-dist` 작업)를 적는다
  (airmang/hwpx-plugins#66).

## [8.0.0] - 2026-11-21

python-hwpx 7.0이 "파일에 적힌 대로 읽고 쓰는" 엔진만 남기면서 내보낸 기능(Markdown·HTML 변환, 색인용 변환, 이름표로
칸 찾기와 선택 칸, 메일 머지, 미리보기, 서식 규칙 검사, 표 정리·보고서 수치 도우미, 참조 일관성 검사)을 이 패키지가
받습니다. 인자와 결과는 python-hwpx 6.x와 같습니다(본체 시험 문서와 공개 견본 1,298개로 옛 경로와 새 경로를 견줬습니다).
MCP 도구의 이름은 그대로입니다. 도구 계약 해시는 `c895883d5f4350ae`입니다. python-hwpx 하한을 7.0.0으로 올린 것
(`docs/tool-contract-delta-source-core-floor-7.json`, 그때 해시 `1b572e4ed5e410e6`)에 문서 에이전트·블루프린트 도구 여섯과
양식 채우기 계획의 일괄 판이 v2로 바뀐 것(`docs/tool-contract-delta-8.0.0.json`, 아래 Breaking)이 더해졌습니다.

### Breaking

- 문서 에이전트 명령이 `hwpx.agent-command/v2`(일괄 `hwpx.agent-batch/v2`)로 오릅니다. 글은 런의 차례가 아니라
  문단의 글자 범위(`kind "text"`, `<문단>/text[시작:끝]`)로 넣고 지우고 옮기고 복사합니다. 표·그림·도형·각주·미주는
  글자 자리(`position.mode "offset"`)에 놓고, 결과에 `place`(문단·글자 자리·길이)가 실립니다. 각주·미주는 더하고
  옮길 수 있습니다. 행 옮기기·복사는 python-hwpx의 `move_rows`·`copy_rows`로 하며, 다른 표로 옮기면 그 행의 칸
  id가 새 값이 됩니다. 뜻이 바뀐 v1 꼴(런 add·remove·copy, 문단 안 `index`, 런 기준 before·after, v1과 v2가 섞인
  명령, 옛 자리와 새 자리가 다른 v1 append·prepend)은 새 오류 코드 `contract_changed`로 거부하고 `suggestion`에 새
  꼴을 싣습니다. 뜻이 같은 v1 명령은 그대로 받습니다(`docs/agent-command-v2.md`).
- 블루프린트가 `hwpx.agent-blueprint/v2`로 오릅니다(개체·각주는 `offset`, 누름틀은 `start`·`end`). v1 블루프린트는
  읽어 올려 재생합니다(`verificationReport.upgradedFrom`).
- 도구 계약 해시가 `c895883d5f4350ae`가 됩니다(`docs/tool-contract-delta-8.0.0.json`). 도구 이름·프로필·하한은
  그대로이고, 바뀐 것은 문서 에이전트·블루프린트 도구 여섯과 양식 채우기 계획의 일괄 판(셋)입니다.
- 같은 파일에 같은 요청이면 같은 바이트가 납니다. 파일을 고쳐 쓰는 길은 입력 바이트의 sha256로, 새 문서를 짓는 길은
  요청 내용으로 새 id의 씨앗을 정합니다(저장 시각은 시계를 따릅니다).
- python-hwpx 7.0 이상이 필요합니다(`python-hwpx>=7.0,<8`). 6.x 엔진과는 설치되지 않고, 그보다 낮은 엔진이 깔려 있으면
  쓰기 도구가 버전 불일치(`CAPABILITY_SKEW`)로 거부합니다.
- 옮겨 온 기능의 옛 경로(`hwpx.tools.markdown_import`, `doc.text.markdown()`·`html()`·`append_markdown()`,
  `hwpx.ingest`·`hwpx.HwpxMarkdownConverter`, `hwpx.integrations.*`, `doc.tables.find_cell_by_label`·`fill_by_path`·
  `form_slots`, `doc.fields.choices()`·`choose()`, `hwpx.tools.mail_merge`, `hwpx.experimental`의 미리보기 이름,
  `hwpx.tools.format_rules`·`table_cleanup`·`report_utils`, `inspect_reference_consistency`)는 python-hwpx 7.0에 없습니다.
  아래 새 경로를 씁니다. 문서의 메서드였던 것은 문서를 첫 인자로 받는 함수가 됐습니다.
- 기본 설치가 `cryptography`와 `anyio`를 끌어오지 않습니다. 파이썬에서 워크플로 저장소(`WorkflowStore`)를 직접 쓰려면
  `[workflow]` extra를 함께 설치합니다(`[mcp]`에는 들어 있습니다). 없을 때 저장소를 만들면 디스크를 건드리기 전에
  `WorkflowStoreDependencyError`가 설치 명령을 알려 줍니다.
- `hwpx_automation.office.bind_document_rendering`(문서의 비공개 `_save_pipeline`을 잠시 바꿔 끼우던 문맥 관리자)을
  지웠습니다. python-hwpx 7.0에는 그 속성이 없어 끼워도 렌더링되지 않습니다. 한/글로 렌더링하는 저장 관문은
  `doc.save(path, quality=policy, pipeline=hancom_save_pipeline())`(`hwpx_automation.office.hancom_save_pipeline`)로 줍니다.
  한/글은 정책이 렌더링할 때만 찾습니다.
- `HwpxOps.add_memo`·`attach_memo_field`를 지웠습니다. python-hwpx 7.0은 메모를 한/글 2024처럼 문단의 메모 누름틀
  안에만 두고, 문단에 걸지 않은 새 메모가 든 문서는 저장하지 않습니다. 그래서 "메모만 만들고 나중에 건다"는 두 단계는
  늘 저장이 거부됩니다. 문단에 거는 `HwpxOps.add_memo_with_anchor`를 씁니다. 옛 이름을 부르면 그렇게 알려 주는
  `AttributeError`가 납니다. MCP 도구 `add_memo`·`add_memo_by_anchor`는 원래 문단에 걸므로 그대로입니다.
- `HwpxOps.add_memo_with_anchor`가 `memo_shape_id_ref=`를 받지 않습니다. python-hwpx 7.0은 한/글처럼 메모 모양을
  메모가 아니라 구역에 둡니다. 구역의 메모 모양은 새 `HwpxOps.set_memo_shape(path, memo_shape_id_ref,
  section_index=...)`로 따로 정합니다.
- 디자인 프로필 형식이 `hwpx.design.profile.v2`가 됩니다. 조각(제목·본문·표 등)을 XML 파일 대신 작은 한/글 문서
  `fragments.hwpx`에 담고, 문서를 지을 때 python-hwpx의 문단 복사(`paragraph.copy_to`)로 끼웁니다. 조각이 쓰는 글자·문단
  모양이 그 정의째 옮겨 가므로, 정의 번호와 `header.xml`은 전과 다를 수 있습니다. 글·구조·서식의 내용은 같습니다.
  패키지에 든 프로필 4개는 v2로 다시 만들었습니다. 사용자가 이미 뽑아 둔 v1 프로필은 8.x 동안 그대로 읽어 씁니다(파일은
  고치지 않습니다). 파이썬의 `Profile.fragment(role)`은 남고 `Profile.fragment_paragraphs`·`fragment_place`·`schema`가
  더해집니다. 같은 계획은 같은 문서로 지어집니다(조각의 새 id는 고정 시드에서 나옵니다).
- `HwpxOps.add_shape`·`add_control`을 지웠습니다. python-hwpx 7.0에서 계약 밖 탈출구가 된 `doc.shapes.add_raw`·
  `add_control`을 불러 크기·내용이 없는 빈 요소를 만들었고, 그런 문서는 열기 안전성 검사로 저장이 거부됩니다.
  python-hwpx의 `doc.shapes.add_rectangle`·`add_ellipse`·`add_line`·`add_container` 등을 씁니다(옛 이름은 안내 오류).

### Added

- `hwpx_automation.markdown`: `from_markdown(md)`, `append_markdown(doc, md)`, `to_markdown(doc)`(`rich=True`면 서식·각주·
  그림·수식까지), `to_html(doc)`, `equation_markdown`, `MarkdownStyle`. 6.x의 `hwpx.tools.markdown_import`,
  `doc.text.markdown()`·`html()`·`append_markdown()`와 같은 결과를 냅니다.
- `hwpx_automation.ingest`: `DocumentIngestor.default().convert("계획.hwpx")`가 `.hwpx`·`.hwp`를 Markdown·메타데이터·경고·
  손실 정도로 바꿉니다(`HwpxMarkdownConverter`, `MarkItDownAdapter` 포함). LangChain 로더
  `hwpx_automation.integrations.langchain.HwpxLoader`와 LlamaIndex 리더 `hwpx_automation.integrations.llama_index.HwpxReader`.
- `hwpx_automation.forms`: `find_cell_by_label(doc, …)`, `form_slots(doc, …)`, `fill_by_path(doc, …)`, `form_choices(doc)`,
  `choose(doc, …)`.
- `hwpx_automation.save_dates`: 이 패키지가 쓰는 문서의 날짜(`stamp_save_dates`, `date_new_document`)와 그 시각
  (`save_time`), 재현 시험·견줌에서만 쓰는 시각 고정(`fixed_save_time`), 저장 날짜만 다른지 보는
  `same_but_save_dates`. `hwpx_automation.upstream`도 같은 이름을 내보냅니다.
- `hwpx_automation.mail_merge`: `merge_template_rows`, `load_mail_merge_rows`, `inspect_mail_merge_placeholders`,
  `MAIL_MERGE_REPORT_VERSION`.
- `hwpx_automation.preview`: `render_layout_preview`, `render_document_viewer`, 수식 그리기(`render_equation`,
  `latex_to_mathml`).
- `hwpx_automation.format_rules`(`check_format`)와 명령 `hwpx-check-format`. 표 정리·보고서 수치 도우미는
  `hwpx_automation.office.utilities`(`table_cleanup`, `report_utils`)에, 참조 일관성 검사는
  `hwpx_automation.office.compliance.inspect_reference_consistency`에 있습니다.
- extra `preview`(latex2mathml), `xlsx`(openpyxl), `langchain`(langchain-core), `llamaindex`(llama-index-core). 옮겨 온
  미리보기 수식, 메일 머지 엑셀 명부, LangChain·LlamaIndex 어댑터가 이 패키지의 extra로 깔립니다.
- 최소 프로필(`--profile minimal`)의 `create_from_markdown`이 `byline`(200자까지)을 받습니다. 제목 아래에 오른쪽 정렬로 쓰는
  부서·날짜 줄이고, `"\n"`은 줄바꿈입니다. `byline`을 주지 않으면 이전과 똑같이 동작합니다. 파이썬의
  `hwpx_automation.office.compact.create_from_markdown`도 같은 `byline` 인수를 받습니다.

### Changed

- 새로 짓는 표의 본문 정렬 두 가지(`draw_table`: `from_markdown`과 새 문서 길): 두 열 표의 첫 열은 칸 글이 모두
  띄어쓰기 없는 6자 이하일 때만 고루 펴고(아니면 가운데), 머리 행을 뺀 칸이 모두 수(자릿수 쉼표·소수점·부호·%·
  원·명·개 같은 단위, 빈 칸은 무시)인 열은 오른쪽에 맞춥니다. 머리 칸과 원고가 정렬을 준 열은 그대로입니다.
- 새로 짓는 표(`from_markdown`, `draw_table`)의 칸이 표 글자 모양의 런 하나로 시작합니다. 전에는 문서 첫 글자 모양의
  빈 런이 앞에 있어, 나중에 그 칸에 쓴 글이 작은 기본 모양을 이었습니다.
- python-hwpx 7.0의 이름과 저장 API를 씁니다(`doc.save`, `alignment=`, `paragraph(s)=`, `section=`, `*_mm` 굵기 등).
  도구 이름·인자·출력은 그대로입니다.
- `document_to_markdown`·`document_extract_json`, `create_from_markdown`, 양식·메일 머지·미리보기·점검 도구가 이 패키지로
  옮겨 온 구현을 씁니다. 출력 모양은 그대로입니다. `hwpx_automation.ingest_adapters`는 8.x 동안
  `hwpx_automation.ingest`의 MarkItDown 어댑터를 다시 내보냅니다.
- python-hwpx 7.0이 저장을 거부한 경우(문단에 걸지 않은 메모 `note-memo-unanchored`, 어느 구역에도 잇지 않은 새
  바탕쪽 `master-page-unlinked`, 열기 안전성 검사 실패 `open-safety-failed`) MCP 도구는 `INVALID_ARGUMENT`·
  `TOOL_EXECUTION_FAILED` 대신 `DOCUMENT_SAVE_FAILED`와 그 사유를 돌려주고 `details.coreCode`에 엔진의 code를 싣습니다.
  `HwpxOps`의 저장 실패(`DOCUMENT_SAVE_FAILED`)에도 같은 `details.coreCode`가 붙습니다.
- 선택 의존성이 없을 때의 안내가 `pip install "python-hwpx-automation[preview]"`·`[xlsx]`를 가리킵니다.
- `apply_document_commands`로 누름틀의 `readOnly`를 바꾸면 한/글처럼 `editable="0"`/`"1"`을 씁니다(전에는
  `"false"`/`"true"`). 예전 표기로 쓴 문서도 같은 뜻으로 읽습니다.
- `.hwp`를 `.hwpx`로 바꾸는 `convert_hwp_to_hwpx`와 `.hwp` 글 읽기가 python-hwpx의 HWP 5.0 읽기를 씁니다. 외부 명령
  `hwp5proc`가 없어도 변환되고 서식이 남으며, 글 읽기는 미리보기 글(1KB 남짓에서 잘림) 대신 문서 전체 글을 돌려줍니다.
  `[hwp]` extra는 아무것도 깔지 않고 이름만 남습니다.
- 양식 채움(`apply_form_fill`)과 메일 머지(`mail_merge`)가 문서에 값을 준 그대로 씁니다. 이전에는 전화번호·이메일·
  주민등록번호를 가린 값(`010-****-****`)이 문서에 들어갔습니다. 양식 채움의 `mask`(기본 켬)는 이제 응답에 되돌려 주는
  `applied`·`touched`만 가리고, 응답의 `responseMasked`로 가렸는지 알립니다. 메일 머지 보고에는 값이 실리지 않으므로
  가릴 것이 없고, `maskedFields`는 빈 목록입니다.
- 도구가 쓰는 문서의 날짜(`content.hpf`의 `CreatedDate`·`ModifiedDate`)를 한/글이 저장할 때처럼 실제 시각으로
  적습니다. 새 문서는 만든 날짜와 고친 날짜가 모두 지금이고, 고쳐 쓰는 문서(편집 도구, 문서 에이전트 명령, 블루프린트
  재생, 메일 머지 틀, 시험지 조판, 양식 채움)는 만든 날짜를 받은 그대로 두고 고친 날짜만 지금으로 씁니다. 비어 있거나
  없던 날짜는 지금으로 채웁니다(한/글도 저장할 때 둘 다 씁니다). 사람이 읽는 날짜(`date`)는 만든 날짜와 같은 순간을
  한/글의 꼴(한국 시각 `2026년 11월 18일 수요일 오후 6:27:55`)로 씁니다(있던 것은 그대로). 꼴은 한/글과 같은 UTC
  `…Z`이고, `content.hpf`의 나머지 바이트는 그대로입니다(python-hwpx `set_document_metadata`). 이 패키지가 지닌 파일에서
  짓는 새 문서(빈 문서 `create_document`, 디자인 프로필, 보고서·계획 문서)는 그 파일에서 따라온 사람 이름(`creator`·
  `lastsaveby`)을 비웁니다. 빈 문서는 전에 python-hwpx 뼈대의 만든 사람과 2025년 날짜를 그대로 지녔습니다. 받은 문서를
  고쳐 쓰는 길은 사람 이름을 건드리지 않습니다. 디자인 프로필로 지은 문서의 XML 선언도 한/글 꼴이 됩니다(전에는
  프로필 파일의 `<?xml version='1.0' encoding='utf-8'?>`가 남았습니다). 그래서 문서 에이전트·양식 채움의 결과 보고 `changedMembers`에 `Contents/content.hpf`가 함께
  나옵니다(바이트 보존 검사는 저장 날짜만 바뀐 것을 받아들입니다). 전에는 고쳐 쓴 문서가 받은 고친 날짜를 그대로
  지녔고, 디자인 프로필로 지은 문서는 두 날짜가 비어 있었습니다. 재현 시험과 출력 견줌에서만
  `hwpx_automation.upstream.fixed_save_time`으로 시각을 고정합니다(`SOURCE_DATE_EPOCH`도 따릅니다).
- `create_document_from_plan`이 계획 최상위의 `designProfile`(`report`·`official_notice`·`home_notice`·
  `application_form`)로 디자인 프로필을 바로 고릅니다. 주면 `document_type`·`look`보다 먼저이고, 없는 이름은
  `INVALID_ARGUMENT`입니다. `document_type`이 보고서(`report`)인 계획은 report 프로필 대신 정해 둔 보고서
  모양(`from_markdown`)으로 짓고, report 프로필은 `designProfile`로 고를 때만 씁니다. `government_report`는 일반 꼴에
  정부보고서 스타일 프리셋입니다. 공문·가정통신문은 전처럼 유형으로 제 프로필을 고릅니다. `markdown_to_document_plan`은
  계획에 `"look": "report"`를 적어, 그 계획도 보고서 모양으로 지어집니다.
- 새 문서를 짓는 길의 일반 표(계획의 표, "문서 정보" 표, builder 표, 프로필 대체 표)가 보고서 모양의 표 규칙을 같이
  씁니다: 위·아래 굵은 선, 양옆 열림, 머리 행 아래 이중선, 굵고 음영 든 가운데 머리 행(쪽마다 반복), 글 길이대로의 열 폭.
  계획이 `cellStyles`·`headerShading`·1이 아닌 `widthWeight`를 주면 준 대로 짓습니다.
- 디자인 프로필에 맞는 표 조각이 없거나 칸이 모자라면(가정통신문 프로필의 표, 공문 프로필의 결재란) `PROFILE_REQUIRED`·
  `TABLE_COLUMN_MISMATCH`로 멈추지 않고 프로필 본문 문단 안에 기본 표로 짓고, 결과의 `warnings`에
  `PROFILE_TABLE_FALLBACK`으로 알립니다.
- 공문 계획의 `metadata` 수신·경유는 두문 줄로, 발신명의·생산등록번호·시행·공개구분은 결문 줄로 씁니다(블록에 이미
  있으면 그것이 먼저). 블록이 이미 제목을 담고 있으면 계획 제목을 위에 한 번 더 찍지 않습니다.
- 일반 꼴의 글머리표 항목은 글 앞에 `• `를 글자로 붙이지 않고 한/글 글머리표 정의(`hh:bullet`)를 겁니다. 원고에 제
  번호가 있는 제목(`1. 개요`)은 개요 번호를 더 붙이지 않습니다.
- 프로필로 지은 문서의 첫 문단에서 쪽 설정(`hp:secPr`)만 든 런이 뒤따르는 글 런의 글자 모양을 씁니다(한/글 저장본과
  같은 꼴).
- 표·문단 편집 몇 가지가 python-hwpx 7.0의 한/글식 동작을 그대로 씁니다. 결과 문서가 이렇게 달라질 수 있습니다:
  - 문단을 지워 `settings.xml`의 캐럿이 가리키던 문단이 없어지면, 저장할 때 캐럿이 본문 첫 문단의 글 앞(한/글이
    문서를 여는 자리)으로 옮겨 갑니다. 전에는 지운 문단의 번호가 남았습니다.
  - `add_table(auto_fit=True)`의 열 폭은 `table.set_column_width`로 씁니다. 칸 좌우 여백 + 283보다 좁은 열은 거부되고,
    병합 칸은 걸친 열 폭의 합이 됩니다(자동 맞춤의 최소 폭은 이보다 넓어 지금 쓰임에서는 같은 결과입니다).
  - `apply_document_commands`의 행 추가는 한/글의 "줄 추가"처럼 이웃 행의 칸 서식(테두리·여백·크기·`dirty` 등)을
    이어받은 빈 행을 넣습니다(전에는 기본 서식의 새 행). 행 수·칸 주소·병합 칸도 python-hwpx가 맞춥니다.
  - `apply_document_commands`·`replay_document_blueprint`의 문단 추가를 구역 맨 앞에 두면 구역 설정이 새 첫 문단으로
    옮겨 갑니다(`paragraph.move_before`).
  - `compose_exam`의 쪽·단 나누기는 `paragraph.page_break`·`column_break`로 켜며, 그 문단의 줄 배치 캐시를 지웁니다.
  - "선 없음" 표 테두리(`border_style="none"`)는 정의되지 않은 id `"0"` 대신 문서의 선 없는 테두리 정의(한/글 문서의
    1번)를 가리킵니다. 없으면 하나 만듭니다.
  - 디자인 프로필 뼈대를 만들 때(`harvest`) 원본 구역을 python-hwpx의 `section.clear_body(keep_headers=False)`로
    비웁니다. 뼈대의 빈 첫 문단이 원본 첫 문단의 문단 모양·스타일과 단 정의(`hp:colPr`)를 그대로 지닙니다(전에는 속성
    없는 빈 문단). 구역 설정(`hp:secPr`)은 같아, 프로필로 짓는 문서는 달라지지 않습니다.
- `apply_document_commands`의 지우기·정렬 일곱 가지가 python-hwpx 7.0의 한/글식 동작을 그대로 씁니다(한/글로 다시 저장해
  견줘 확인했습니다). 결과 문서가 이렇게 달라집니다:
  - 행을 지우면 표 높이(`hp:sz`)가 남은 행에 맞게 줄어듭니다. 전에는 지운 행만큼 높이가 남았습니다.
  - 표 캡션을 고치면 캡션과 함께 그 표를 담은 문단의 줄 배치 캐시도 지웁니다.
  - 각주·미주를 지우면 뒤에 남은 각주·미주의 번호를 다시 매깁니다. 전에는 지운 번호가 비어 있었습니다.
  - 표의 가로 정렬을 바꾸면 표를 담은 문단의 줄 배치 캐시를 지웁니다.
  - 칸의 세로 정렬을 바꾸면 그 칸과 표를 담은 문단의 줄 배치 캐시를 지웁니다.
- 블루프린트 재생(`replay_document_blueprint`)이 표 가로 정렬(`LEFT`·`CENTER`·`RIGHT`·`INSIDE`·`OUTSIDE`)·칸 세로 정렬
  (`TOP`·`CENTER`·`BOTTOM`) 밖의 값을 만나면 재생을 `invalid_syntax` 오류로 멈추고, 오류의 대상(`target`)에 그 노드의
  `blueprintId`를, 메시지에 받는 값을 싣습니다(`apply_document_commands`와 같은 값).
  - 도형을 지우면 그 도형에 걸려 있던 연결선이 더는 그 도형을 가리키지 않습니다(`subjectIDRef="0"`). 전에는 없는 도형을
    가리켰습니다.
  - 표만 든 문단에서 표를 지우면 빈 글 조각(run)을 남깁니다. 전에는 글 조각 없는 문단이 남아, 한/글이 열 때 글자 모양을
    새로 만들었습니다.

### Fixed

- 누름틀에 든 글에 탭이나 줄 바꿈이 있으면 블루프린트 재생(`replay_document_blueprint`)이 `invariant_violation`으로
  실패하던 것. 재생은 그 글을 안내문으로도 적는데, python-hwpx 7.0은 안내문의 탭·줄 바꿈을 거부한다(한/글 저장본에
  그런 안내문이 없다). 이제 안내문에는 그 자리를 빈칸으로 적고, 누름틀의 글은 그대로 둔다.
- 파일(ZIP)에 이름이 같은 항목이 둘 이상 있어 python-hwpx가 저장·바이트 패치를 거부할 때 MCP 도구가
  `TOOL_EXECUTION_FAILED`(내부 오류)나 `INVALID_ARGUMENT`로 알리던 것. 이제 `DOCUMENT_SAVE_FAILED`와
  `details.coreCode: "save-duplicate-entry-names"`로 알린다(`apply_table_ops`·`apply_body_ops`·`search_and_replace`·
  `set_table_cell_text`·`byte_preserving_patch` 등). `run_edit_plan`은 실패한 단계 id(`failedStepId`)도 함께 준다.
  저장 서비스를 거친 거부(`add_form_field` 등)의 MCP 오류 글에 대상 파일의 절대 경로와 항목 이름이 실리던 것도 뺐다.
- `apply_table_ops`·`apply_body_ops`의 `dry_run`이 실패하면 문서 폴더에 복구 사본(`.hwpx-mixed-form-recovery-…`)을
  남기던 것. dry run은 아무것도 쓰지 않으므로 복구할 것이 없다. 쓸 수 없는 폴더에서는 그 사본을 쓰려다 진짜 거부
  사유 대신 `PERMISSION_DENIED`가 나왔다. 복구할 것이 있는지는 출력 파일만 보고 정한다(원본을 다시 읽지 못해도).
- 문서 에이전트 결과의 `as_mutation_report()`가 모든 항목의 내용이 같기만 하면 `wholePackageIdentical: true`라고 하던
  것. 내용이 같아도 파일 바이트는 다를 수 있다(ZIP 앞에 붙은 바이트가 빠지거나 기록이 다시 놓인 경우). 이제 입력과
  결과의 sha256(`inputRevision`·`documentRevision`)이 같을 때만 참이다. 되돌린 배치는 잰 후보(`candidateRevision`)와도
  같아야 한다.
- 겹쳐 찍히는 자간(-40 이하)을 고칠 때 가져오는 문단 자간을 50에서 자르던 것. 자간은 -50~100이다
  (python-hwpx 7.0, 한/글은 51~100을 다시 저장해도 그대로 둔다). +85인 문단의 글이 +50이 되지 않는다.
- python-hwpx `SavePipeline._publish`를 바꿔 끼운 발행기(`GuardedSavePipeline`)가 7.0이 바꾼 반환 모양(경로 →
  경로와 스트림을 다시 읽었는지)을 따르지 않던 것. 엔진이 그 발행기로 직접 발행하는 길이 없어 드러나지 않았다.
  모양을 맞추고, 엔진이 그 모양을 바꾸면 실패하는 시험(`tests/test_engine_publish_seam.py`)을 두었다.
- 여러 런에 걸친 찾아 바꾸기(`search_and_replace`, `batch_replace`, `count` 없는 `replace_in_paragraph`, 표 칸 포함)가
  문단 글 전체를 첫 런에 몰아 쓰고 나머지 런을 비우던 것. 이제 python-hwpx `paragraph.replace_range`로 바꿔 새 글자가
  그 자리 옛 글자의 런(글자 모양)을 잇고 런은 그대로 남는다. 찾은 글 안에 탭·줄 바꿈·누름틀·개체가 끼면 한 덩이 글이
  아니므로 바꾸지 않고 바꾼 수에서 뺀다(전에는 그 탭의 너비·채움 속성, 전각 빈칸, 누름틀 경계를 잃으며 바꿨다).
- `add_table`·`set_table_border_fill`(`HwpxOps`)이 테두리 정의를 직접 지으며 채우기를 한/글이 쓰지 않는
  `hh:fillBrush/hh:solidBrush`로, 선 없는 면을 `0 mm`로, 한/글 굵기 목록 밖의 굵기(예 0.45 mm)를 그대로 적던 것.
  이제 python-hwpx `doc.styles.ensure_border_fill`이 한/글 꼴(`hc:fillBrush/hc:winBrush faceColor`, 선 없는 면 0.1 mm)로
  짓고, 목록 밖 굵기는 `set_table_border`처럼 가장 가까운 것(가운데면 굵은 쪽)으로 그린다.
- 글자 색·크기·글꼴을 바꿀 때(`format_text` 등) 색·크기·글꼴과 진하게·기울임·밑줄만 같은 기존 글자 모양을 다시 써서
  원래 글자의 장평·자간·글자 테두리가 바뀌던 것. 이제 python-hwpx `doc.styles.ensure_run`으로 원래 글자 모양에서
  요청한 값만 바꾼다. 새 글자 모양의 자식 차례는 한/글 꼴(밑줄이 취소선 앞)이다.
- MCP 도구 `apply_document_commands`에 판(`schemaVersion`)을 적지 않은 명령이 v1과 v2에서 자리가 다른 꼴(문단 안 개체의
  `prepend`)이면, 8.0에서는 조용히 문단 맨 앞에 넣고 성공을 돌려주었다(7.x는 같은 종류의 첫 개체 앞, 없으면 글 끝).
  이제 `contract_changed`로 거부하고 판과 자리를 적으라고 안내한다. 뜻이 같은 꼴은 그대로 받는다.
- v1 명령의 문단 안 `append`를 "같은 종류의 마지막 개체 뒤"로 잘못 보고 거부하던 것. 7.5.0도 글 끝에 놓았으므로
  받는다. `prepend`의 `suggestion`은 옛 자리를 그대로 만드는 꼴(`before` 그 개체, 또는 글 끝 `offset`)을 먼저 주고,
  그 안의 `position`이 JSON으로 읽히게 경로의 따옴표를 이스케이프한다.
- 같은 글자 자리에 개체가 여럿일 때 `after` 개체가 그 개체 바로 뒤가 아니라 그 자리의 모든 개체 뒤에 넣던 것, 글을
  넣거나 옮길 때 `before`·`after` 개체가 같은 결과를 내던 것. 이제 그 개체 바로 앞·뒤다(python-hwpx
  `move_to(offset, keep_order=True)`로 뒤따르는 개체를 다시 세운다).
- 런 `remove`·`copy`의 `contract_changed` 안내가 글 추가 예만 보여 주던 것, 런 앞·뒤 안내가 둘 다 런 시작을
  가리키던 것. 이제 글 범위 `text[s:e]`로 지우고 복사하는 꼴과, 뒤는 `place.offset + place.length`를 안내한다.
- `office.form_fill.fill_section_bytes`가 자리표시자를 채운 문단의 줄 배치 캐시만이 아니라 그 문단 안 표 칸 문단들의
  캐시까지 지우던 것. 이제 고친 문단 자신의 캐시만 지운다.
- 디자인 프로필로 문서를 지을 때 뼈대의 모든 ZIP 항목 첫 바이트를 보고 XML 선언처럼 보이는 글을 바꾸던 것(첨부한
  텍스트 항목까지 바뀌었다). 이제 뼈대를 읽은 그대로 연다. 패키지에 든 프로필 넷은 XML 파트에 한/글 꼴 선언을
  지니게 한 번 고쳐 두었다(`scripts/normalize_profile_declarations.py`, 시험이 `--check`로 지킨다).
- `document_to_markdown`·`document_extract_json`: python-hwpx가 열지 못한 `.hwp`·`.hwpx`(HWP 3.x, 암호, 깨진 파일)를
  MarkItDown이 받아 파일 바이트를 Markdown으로 돌려주며 성공으로 끝나던 것을, 그 사유를 담은 실패로 끝냅니다.
- 경로 없이 넘긴 문서를 MarkItDown으로 바꿀 때 만든 임시 파일을 지웁니다(실패할 때도).
- 문서 설계도(`dump_document_blueprint`): 번호 문단 의존성에서 번호 정의(`definition`)가 오류 없이 빠지던 것.
- 문서 설계도: 구역에 XML 주석이나 처리 지시가 있는 문서의 `unsupported[].kind`에 메모리 주소가 든 이름이 적혀
  `blueprintHash`가 실행마다 달라지던 것. 이제 `#comment`·`#processing-instruction`으로 적습니다.
- `format_table` 등에 한/글 굵기 목록에 없는 선 굵기를 주면 python-hwpx 7.0이 거부하던 것을, 6.x처럼 가장 가까운 목록
  값으로 그립니다.
- `apply_document_commands`의 메모 `copy`가 구역의 `hp:memogroup`에 누름틀 시작 요소(`hp:fieldBegin`)를 그대로 넣어,
  한/글이 읽지 못하는 구역을 쓰던 것. 이제 원본 메모가 걸린 문단에 같은 글·작성자의 메모를 하나 더 겁니다(다른 구역을
  부모로 주면 `incompatible_parent`, 문단에 걸리지 않은 메모는 `unsupported_content`).
- 문서 설계도 재생(`replay_document_blueprint`)이 그림·도형의 대체 글을 OWPML에 없는 `altText` 속성으로 쓰던 것. 이제
  `apply_document_commands`의 `set`처럼 한/글의 대체 글 자리인 `hp:shapeComment`에 씁니다.
- `insert_paragraph`(과 `apply_edits`의 문단 넣기)로 구역의 맨 앞에 문단을 넣으면 구역 설정(`hp:secPr`: 용지·여백·단)이
  둘째 문단에 남던 것. 한/글 저장본처럼 새 첫 문단의 첫 런으로 옮깁니다(python-hwpx의 `paragraph.move_before`).
- Markdown 내보내기(`to_markdown(rich=True)`, `document_to_markdown`): 표 칸 안 그림의 캡션(그림을 꺼낼 때는 그림 줄도)이
  표 앞에 한 번, 칸 안에 또 한 번 나오던 것. 이제 칸 안 제자리에만 나옵니다.
- 디자인 프로필 뼈대의 빈 첫 문단이 구역 이름공간(`hs:p`)으로 쓰이던 것. 이제 `hp:p`입니다.
- `apply_document_commands`의 `move`로 문단을 구역 맨 앞에 옮기거나 첫 문단을 옮기면 구역 설정(`hp:secPr`)이 첫
  문단이 아닌 곳에 남아, python-hwpx 7.0(#765)이 저장을 거절하던 것. 이제 python-hwpx의
  `paragraph.move_before`·`move_after`로 옮겨 구역 설정이 늘 첫 문단에 있습니다.
- `apply_document_commands`의 문단 `copy`가 구역의 첫 문단을 복사하면 구역 설정(`hp:secPr`)과 단 정의(`hp:colPr`)까지
  사본에 옮겨, 한 구역에 쪽 설정이 둘 생기던 것. 이제 사본에는 글과 그 모양만 갑니다(python-hwpx `paragraph.copy_to`).
- 문서에 없는 글꼴을 등록할 때(`format_text`의 `font_name` 등) 언어 블록이 하나뿐인 문서에 나머지 언어 블록을 더하고도
  `hh:fontfaces`의 `itemCnt`를 그대로 두던 것. 이제 실제 블록 수를 적습니다(python-hwpx `header.ensure_font`).
- 디자인 프로필로 지은 문서(공문·가정통신문·보고서·신청서)의 첫 문단에 단 정의(`hp:colPr`)가 없어, 한/글이 쪽 여백을
  기본값으로 바꿔 열던 것. 첫 문단에 한/글 새 문서와 같은 1단 정의를 넣습니다(앞으로 뽑는 프로필 뼈대에도).
- 공문 프로필의 내어쓰기 있는 본문 문단에 기본 표(결재란·결문)를 넣어 한/글에서 기안문이 제대로 그려지지 않던 것. 표를
  담는 문단은 왼쪽·오른쪽 여백과 내어쓰기를 0으로 둡니다.

## [7.5.0] - 2026-11-11

2026-11 전체 점검에서 나온 수정을 모은 릴리스입니다. 기본 동작이 바뀌는 것이 넷 있습니다.

- `get_table_map`은 실제 칸만 싣는 압축 형태가 기본입니다. 이전 형태는 `detail="full"`로 받습니다. 도구 계약 해시가
  `71622c28a07913d1`로 바뀝니다.
- 기본 서식 레지스트리가 `~/.hwpx`에서 작업공간 루트의 `.hwpx`로 옮겨집니다. 홈에 등록해 둔 서식은 옮겨 주지 않습니다.
- 루프백이 아닌 주소의 HTTP 전송은 `HWPX_AUTOMATION_HTTP_TOKEN`(32자 이상)이나 `--allow-unauthenticated-http` 없이는
  시작하지 않습니다. 알 수 없는 프로필·전송 방식도 시작 때 거부합니다. Dockerfile의 기본값은 프로필 `full`,
  바인드 `127.0.0.1`입니다.
- python-hwpx 6.12.0과 함께 쓰면 평가계획 정리 단계가 안내 글 조각이 품은 표의 첫 칸 글을 지우지 않습니다.

python-hwpx 최소 버전은 6.10.0 그대로입니다. 저장 성공만으로 시각 품질을 보증하지 않습니다.

- 2026-11 audit, boundaries. Helper programs (the preview browser, Windows PowerShell) are found only on absolute `PATH` entries and never in the working directory, which is commonly the document workspace. `apply_template_formfit` re-validates the paths carried inside a caller-supplied `analysis`; the path form of `input_json`, workflow source and output paths, and image files named by a document plan are checked against the workspace before any file is touched. Plan images must be complete PNG, JPEG or GIF files of at most 20 MiB.
- The default template registry lives under the primary workspace root (`.hwpx/template_registry.json`) instead of the user's home folder.
- Server start refuses an unknown `--profile`/`HWPX_AUTOMATION_PROFILE` or transport instead of falling through to the full tool surface, and refuses to serve HTTP on a non-loopback address without `HWPX_AUTOMATION_HTTP_TOKEN` (clients send `Authorization: Bearer <token>`) or the explicit `--allow-unauthenticated-http`. The Docker image binds `127.0.0.1` and uses the `full` profile by default.
- Template form-fit no longer loses or misplaces inserted text (ENG-16). Form-fill analysis plans and mixed-form replay results are kept in bounded, expiring stores, and workflow tools reuse the tool-surface check for 30 seconds instead of recomputing it on every call.
- 2026-11 audit, correctness. `format_text` and memo styling no longer copy a whole run to restyle part of it: only text moves to the new run, so `hp:secPr`, `hp:ctrl` (column definitions, form-field begin/end) and the `hp:tab`/`hp:lineBreak` inside `hp:t` stay single. Formatting the first two characters of a new document's first paragraph used to leave three section definitions (ENG-15).
- `apply_document_commands`: setting a table caption goes through python-hwpx's caption and run text setters, so the caption paragraph's line layout cache is dropped and `"
"` is written as `hp:lineBreak`; a copied or moved paragraph no longer carries its source's cache (ENG-08). Paragraph text with a tab or a line break is written as `hp:tab`/`hp:lineBreak` and now passes verification; before, a tab made every such edit roll back with `verification_failed` (ENG-19).
- `create_document_from_plan` with `metadata.document_type` (공문·보고서·가정통신문) carries `page_break` and `memo` blocks instead of dropping them, writes `"
"` as `hp:lineBreak`, and refuses a block type the profile cannot place. `quality.gaps` reports `plan blocks not carried: …` when a plan's page breaks or memos are missing from the document (ENG-18).
- `set_table_cell_text` keeps a tab (as `hp:tab`) instead of deleting it; `{{placeholder}}` fills and profile text drop control characters XML cannot carry instead of failing with `All strings must be XML compatible` (ENG-19).
- `get_table_map` returns each real cell once (`detail="compact"`, the new default): merged cells as `row_span`/`col_span` at their anchor, text previews of `text_preview_chars` (80) characters with `text_length` when cut, and at most about `max_chars` (60,000) characters with `cells_omitted`/`truncated` when more remain; `table_index` selects one table. Cell locations are built from the response's `cell_location`/`cell_paragraph_location` templates. `detail="full"` returns the previous shape. A 131 KB form's response went from 3.1 MB to 38 KB (EFF-16).
- Tool flags: `build_image_grid`, `build_meeting_nameplates`, `build_organization_chart`, `table_compute` and `apply_style_profile_to_plan` are no longer marked `mutates` (they write nothing and no longer wait for the write lock); `dump_document_blueprint` and `verify_toc` are (ARC-06). With the `get_table_map` change the source contract hash is `71622c28a07913d1`; `docs/tool-contract-delta-source-audit-2026-11.json` records the delta.
- Speed. Server start registers each active tool once and reads the MCP SDK version once (tool registration 3.5 s → 0.6 s on the measuring PC, EFF-03). A write validates each distinct document content once and copies the `.bak` once (`add_paragraph` on a 131 KB form 2.7 s → 1.5 s, EFF-15). A text-only `apply_document_commands` batch projects the document once instead of once per command, and a projection looks each style up once (20 commands 27 s → 1.5 s, EFF-17).
- On Windows with Hancom installed, `WindowsComOracle.available()` now honours `HWPX_ORACLE_STRUCTURAL_ONLY`, and the live COM smoke test runs only with `HWPX_WINDOWS_ORACLE_SMOKE=1`; a plain `pytest` no longer starts Hancom (ARC-03). The Tests workflow enforces a line-coverage floor of 77% and the repository has a `.gitattributes` keeping text files LF (ARC-12). Owner ledgers, README and the hardening guide state the current contract coordinates (ARC-13).

- `hwpx-automation-mcp --profile minimal` (or `HWPX_AUTOMATION_PROFILE=minimal`) serves six coarse tools for small local models instead of the canonical contract: `read_outline` (an id-tagged short list within a character budget, paged with `after`), `apply_text_changes` (`{id: new text}`, formatting kept, cells the new text may not fit reported as `overflow`), `replace_text`, `stage_text`, `create_from_markdown` and `validate_document`. Descriptions are short, results are compact JSON without the document body, and edits are saved to `<name>.edited.hwpx` unless an output is given. The canonical tool contract and its hash are unchanged; the profile has its own frozen tool list (#198).
- A long Markdown body no longer has to travel in one tool argument, which made Ollama's qwen tool-call parser fail with `EOF`: `stage_text` stores text in chunks (pass the returned `draftId` back to append) and `create_from_markdown` takes that `draft_id`, a workspace `markdown_path`, or at most 2,000 inline characters. Drafts live in the server process, at most 64 of 200,000 characters each, and expire after six hours unused (#199).
- The minimal profile needs python-hwpx with `doc.text.outline`/`apply_changes` and `hwpx.tools.markdown_import`; with an older core the tools that need them answer `DEPENDENCY_MISSING` instead of failing.
- The `read_extract` workflow's `markdown` and `json` operations work on a local source document. They were routed to `hwpx_to_markdown`/`hwpx_extract_json`, which take a base64 payload or a URL, and failed with `unexpected keyword argument 'filename'`; they now call `document_to_markdown`/`document_extract_json`. The other read operations are unchanged (#197).

- Mac `refresh_document` now shares the render path's owned-alert guard. A unique refusal absent before its open is dismissed and reported through `last_refusal`; existing or ambiguous alerts remain untouched. An error containing the letters `OK` no longer counts as refresh success (#145).

- `hwpx_automation.office.rendering.hancom_desktop_lock(wait=...)` exposes the same per-user desktop lock as the Mac worker and CLI. It supports same-thread reentrancy, bounds thread/process contention and raises public `HancomBusy` on timeout. Windows COM renders use isolated processes, so the public context manager is explicitly a no-op there (#153).

- The agent runtime and form-fill readers no longer reach into python-hwpx privates. Blueprint replay creates a paragraph style through `doc.styles.ensure_style` and `doc.styles.ensure_paragraph_format` instead of appending an `hh:style` through `header._styles_element()`, `_allocate_ref_id()` and `_update_item_count()`; blueprint dump reads numbering definitions from `doc.styles.numberings`; `set_run`'s font check reads `doc.styles.fonts()`; form guidance and fill residue read `doc.styles.char_properties`; picture resources are read through `doc.package`. A blueprint style whose suffixed name is also taken gets a further `_2`, `_3`… instead of a second style with the same name, and `lockForm` on a new style is written as `true` (the OWPML literal core writes) instead of `1`. This needs python-hwpx with `doc.styles.ensure_style` (python-hwpx PR #566). The product-boundary gate now also counts private-member access on objects automation does not define: each remaining use is a listed exception with its reason, the core contract that would remove it and its removal condition, and a new one fails (#178).
- `create_custom_style` and `list_styles` no longer read the raw `hh:styles` element through python-hwpx's private `header._styles_element()`. A new style is created through `doc.styles.ensure_style` with the base style's type, `paraPrIDRef`, `langID` and `lockForm`, then pointed at itself with `nextStyleIDRef`; styles are listed from the primary header's public `styles` mapping. An unchanged default `lockForm` is no longer copied from the base style, matching the attributes core writes. The product-boundary exception for `_styles_element` is removed, so a new use fails the gate.
- `hwpx_automation.office.quality` and `.quality.page_guard` no longer keep a second implementation of the structural layout-drift metrics. They re-export python-hwpx's `hwpx.tools.page_guard`: the same `DocumentMetrics` fields, `collect_metrics`/`compare_metrics` signatures and defaults, comparison messages and CLI. Results are unchanged; a section part that is not well-formed XML now raises `xml.etree.ElementTree.ParseError` instead of `lxml.etree.XMLSyntaxError` (both are `SyntaxError`). The product-boundary gate allows quality exactly this core seam, and the policy owner ledger records the delegation (#177).

- The source dependency and capability contract now require python-hwpx 6.10.0, which is publicly available and provides the delegated analyzer semantics and public style APIs. This changes no package versions, public release receipt, or publication state.

- `hwpx_automation.office.authoring.template_analyzer` no longer keeps its own copy of the template analyzer. It re-exports python-hwpx's `hwpx.tools.template_analyzer` (same names, same dataclasses, `hwpx.template-analysis.v2`) and adds only the agent schema and the `--schema-json`/`--output-schema-json` CLI options, whose output order is unchanged. `table_summaries[].cells[].margin` is now the cell's effective inner margin, as Hancom lays the cell out: its own `hp:cellMargin` when `hasMargin` is on, otherwise the table's `hp:inMargin` (a missing `hasMargin` is off; each falls back to the other when absent). Before, automation reported `hp:cellMargin` whatever `hasMargin` said, so a cell with `hasMargin="0"`, a table margin of 100 and a cell margin of 900 read 900 here and 100 in core. The agent schema's field guide says so; its version is unchanged. The source dependency floor is python-hwpx 6.10.0, including effective margins and the public style seams used by the dependent boundary refactors (#176).
- The `mcp` extra pins the MCP SDK at `mcp==1.30.0` (was `1.28.1`), the first 1.x release with the fix for GHSA-84m7-p3x7-pcfv. Before it, a server started with `--transport streamable-http` (stateful, the default) never released a session: a client that could reach the endpoint could grow the server's memory until a restart. stdio was not affected. From 1.30.0 a session with no request for 30 minutes is closed and its id answers `404`, and a request that would open more than 10,000 sessions at once is answered `503`. 1.30.0 was re-audited by the procedure in `docs/mcp-sdk-reaudit.md`, and the runtime admits only that patch.

- `compose` also renumbers click-here fields and drawing-object instance ids in each clone, and keeps their local references inside that clone: a `fieldEnd@beginIDRef` points at its own clone's `fieldBegin`, a connector's `subjectIDRef` at its shape's new `instid`. A marked role with a click-here field placed twice gave both fields one `fieldBegin` id, with both `fieldEnd`s pointing at it (#172).
- A marked role refuses, in production, a value it has no placeholder for (`MARKED_VALUE_UNKNOWN`), including `text` for a role with several named slots; before, the value was dropped without a warning. A value's line breaks and tabs become `hp:lineBreak`/`hp:tab` instead of control characters in `hp:t`. A placeholder Hancom split across runs is replaced where it starts and loses only its own characters from the later runs; before, the whole paragraph's text moved into the first run, and fixed text after the placeholder took that run's style (#172).

## [7.4.1] - 2026-10-26

`v7.4.0`은 보존된 실패 태그입니다. 정본 `python-hwpx-automation` 7.4.0은 PyPI에
올라갔지만, 바로 다음 단계에서 호환 패키지가 정본 7.4.0을 PyPI 색인에서 찾지 못해
(색인 전파 지연) 호환 `hwpx-mcp-server` 7.4.0과 GitHub Release는 만들어지지 않았습니다.
부분 발행 규칙대로 정본 7.4.0을 그대로 두고, 정본과 호환 버전이 같아야 한다는 묶음을
지키려고 같은 내용을 7.4.1로 다시 냅니다. 삭제·이동·재사용하지 않습니다.

- 릴리스 워크플로의 호환 패키지 확인 단계가 정본 확인 단계처럼 10초 간격으로 여섯 번까지
  다시 시도하고, pip 캐시를 쓰지 않습니다.

## [7.4.0] - 2026-10-25 (preserved failed tag — canonical only)

- `office.authoring.design.marked.harvest_marked_profile(source, profile_id, out_root)` builds a profile from a Hancom-saved template in which the author typed placeholders: `□ {{1단계}}` makes a paragraph role `1단계`, and `{{띠.번호}}`/`{{띠.제목}}` in the cells of a table make a role `띠` with the slots `번호` and `제목`. Each top-level paragraph carrying placeholders becomes one role, together with the blank paragraphs directly above it (the spacer lines between items). `compose` clones the role a block names and swaps only the placeholder text, taking slot values from the block's new `values` field (plain `text` fills an unnamed or only slot); fills, borders, fonts and indents stay as Hancom saved them. A coloured chapter-band table, a title box or each bullet level can now be repeated with its own formatting; `harvest_profile` guesses roles by font size and keeps one info table, so it could not tell these apart. A paragraph holding two roles, a role typed twice, a role containing an image, and a template without placeholders are refused with `MarkedTemplateError`; a slot with no value is left blank with a `MARKED_SLOT_EMPTY` warning, except in a block that gives neither `text` nor `values`, which asks for the role as is (a page-break line) (#172).
- `compose` gives every table and drawing object in the composed body a fresh id, numbered from a fixed base so the same plan gives the same ids. A fragment cloned twice (two info tables in one plan) produced two `<hp:tbl>` with the same id.
- The profile skeleton keeps only the template's first section; later sections, with their text, rode into every composed document. Images referenced from `header.xml` (image fills of a border/fill definition) are kept in the skeleton; removing them with the body's images left the header pointing at missing binaries, and every compose failed the reference-integrity check.
- On macOS, a Hancom that hangs (no windows, one core at 100%, stuck inside the open-document request) is told apart from an ordinary render failure. When a render ends with neither a PDF nor a refusal, Hancom's CPU is read with `ps` a few times over a few seconds; if it stays at 80% or more, `render-pdf` exits 1 with `hancom-hung` and the render worker reports `HANCOM_HUNG` (not retryable), both asking to restart Hancom first. Before, the render waited out its timeout as `render-failed` ("Hancom did not produce a PDF."), and so did every later render. Hancom is only read, never stopped. Other failures stay `render-failed` (#147).
- On macOS, the prompt Hancom raises while exporting a document with a broken table ("손상된 표를 복원할까요?", buttons `취소`/`복원`) and the "PDF 파일을 저장하는데 오류가 있습니다." alert that follows it are no longer left on screen, where they blocked every later render. A prompt that appeared after the render's own open is answered `취소` only (never `복원`) and the render ends as a refusal: `render-pdf` exits 1 with `hancom-refused` and the render worker reports `HANCOM_REFUSED`. The follow-up alert is dismissed for a few seconds after. Windows that were up before the render, or that do not match uniquely, are never touched (#148).
- `apply_document_commands` drops the line layout cache (`hp:linesegarray`) of each paragraph a command changes inside: moving a picture, table, shape or note out of a paragraph or into another, reordering one within its paragraph, removing a picture or a run, and adding or copying inline content. The cache records where each line starts in the paragraph; moving two of three pictures out of a paragraph left its `textpos` 0, 8 and 16 behind for one picture, and Hancom reported the saved file as damaged or altered while the open-safety check passed. Without the cache Hancom lays the paragraph out again; every paragraph no command changed keeps the cache Hancom wrote (#167).
- The form-fit render checks find table cells again with PyMuPDF 2.0. PyMuPDF 2.0 runs its layout analyzer before line-based table detection by default and returns no tables when the analyzer sees none, so plain bordered grids gave no cell rectangles: overflow checks had nothing to check against and the layout signature counted no tables. Cell and table detection now asks for drawn borders only (`use_layout=False`) wherever the installed PyMuPDF accepts it; older PyMuPDF is called as before (#175).
- `compose_section_chip(..., accent_color=...)` colours the number cell. Before, the colour was accepted and dropped: the block came out the same as without it, and the result only carried a `styling` hint asking for a `format_table` call after the document was made. A document-plan v1 `table` block now takes `cellStyles`, a list of `{"row", "column", "fillColor", "textColor"}` (body rows counted from 0, the header row not counted; `column` is a column key; colours are `#RRGGBB`, the `#` optional, at least one of the two), and `create_document_from_plan` paints those cells. A box chip with an accent puts one entry on its number cell: the accent as fill, and white or black text, whichever contrasts more. The `styling` hint is gone; an accent that is not a six-digit hex colour is refused. `validate_document_plan` refuses a `cellStyles` entry it cannot place (`invalid_cell_style_row`, `invalid_cell_style_column`, `invalid_cell_style_color`, `missing_cell_style_color`) and returns the colours upper-case with `#` in `normalizedPlan`. No tool name, input schema or description changed, so the tool contract hash stays `5e5c23651f92785a` (#173).

## [7.3.4] - 2026-10-06

- `search_and_replace`, `batch_replace`, `replace_in_paragraph` and the table-cell paths replace each occurrence once when the replacement contains the text being replaced ("홍길동" → "홍길동(인)"). Before, the run-level pass replaced it, and a second pass meant for matches that span runs found the text again inside the replacement and replaced it a second time: two occurrences came back as `replaced_count: 4` and "홍길동(인)(인)" (#164).

## [7.3.3] - 2026-10-06

- MCP tools open, read, edit and save HWP 5.0 (`.hwp`) documents through python-hwpx's own reader and writer (python-hwpx 6.6.0 or later). Before, every `.hwp` request failed: editing refused with a message naming a `convert_hwp_to_hwpx` tool the server does not expose, and reading failed the HWPX open-safety check. An edited `.hwp` is saved as `.hwp` again, and an output path picks the format by its extension; `copy_document` now converts between `.hwp` and `.hwpx` instead of copying the bytes under the other extension. `get_document_info` reports `format: "hwp"` and `hwpConversion`, the content by kind that the conversion left out and that a save therefore does not contain; save receipts carry the same block when it is not empty. Password, distribution and DRM documents are refused as `HWP_ENCRYPTED_DOCUMENT`, and content the HWP 5.0 writer cannot hold as `HWP_WRITE_UNSUPPORTED` before anything is written. Tools that patch HWPX package bytes (`apply_table_ops`, `apply_body_ops`, `byte_preserving_patch`, `apply_evalplan_fill`, `apply_document_commands`, and `analyze_form_fill`/`apply_form_fill` with a mixed-form plan) refuse `.hwp` input or output as `HWPX_PACKAGE_REQUIRED` and point to the `copy_document` route; other files that are not HWPX packages get the same code instead of `TOOL_EXECUTION_FAILED`. With python-hwpx 6.5.0 the refusal is `READ_ONLY_HWP_DOCUMENT` and names the core version needed.
- `WindowsComOracle.refresh_document(path)` no longer overwrites a document that changed while Hancom ran. It copies the document, lets Hancom lay the copy out and save it, and replaces the original only when the original's size and modification time are still what they were when it was copied; otherwise it returns `False` and the change stays.

## [7.3.2] - 2026-10-01

- `WindowsComOracle.refresh_document(path)` re-saves a document through Hancom on Windows, like the macOS backend already does: Hancom opens a copy in a private temporary folder, lays it out, and saves it as HWPX there, and the original is replaced only by a complete package, so the saved file carries Hancom's own line layout cache (`hp:linesegarray`). A hidden automation window lays nothing out until asked, so the backend asks for the page count before a non-PDF save; saved unlaid, the HWPX had no line layout cache at all. Returns `False` and leaves the file as it was when Hancom is unreachable or the save fails, and for a file that is not `.hwpx` (the copy is always saved as HWPX); a link is followed to the file it names. `verify_toc(..., refresh=True)` now reaches this method on Windows too; whether Hancom there regenerates a dirty table of contents on open has not been checked (#152).
- On Windows, a render or refresh that outlives its timeout no longer leaves its Hancom running. Hancom runs as a COM server, not as a child of the PowerShell backend, so ending the backend left `Hwp.exe -Automation` running, often with a dialog open, and each later timed-out render added one more. The backend now records its own Hancom (PID and start time) right after it creates the COM object, and `WindowsComOracle` ends that process at the timeout, only while both still match; without such a record nothing is ended, and a Hancom the user opened is never touched (#151).
- On Windows, a render no longer stops at Hancom's file-access approval prompt ("…위 파일에 접근하려는 시도…가 있습니다", 접근 허용/모두 허용/허용 안 함/모두 안 함), which nobody answers in an automated run: `render_pdf`/`render_many` waited out their timeout and returned `None`. Hancom asks before every automated open or save outside the user's temporary folder, so `WindowsComOracle` now copies each document into a private folder there, writes the PDF next to the copy, and moves only a finished PDF to the requested path; a failed render leaves an existing output as it was. A file-path check module registered under `HKCU\SOFTWARE\HNC\HwpAutomation\Modules` is now registered with its module type `FilePathCheckDLL` — the render and open-rate scripts passed `FilePathCheckerModule`, which Hancom rejects — trying `HWPX_HANCOM_SECURITY_MODULE`, then `FilePathCheckerModuleExample`, then every other registered name; each render result records whether one was accepted (`registered`) (#150).
- On macOS, a document Hancom refuses to open no longer leaves its alert ("파일이 손상되었습니다", "파일을 읽거나 저장하는데 오류가 있습니다") on screen, where it blocked every later render. The render compares Hancom's alert windows just before and after opening the document, dismisses only an alert that appeared after its own open, and ends at once: `render-pdf` exits 1 with `hancom-refused`, and the render worker reports `HANCOM_REFUSED` (not retryable) instead of timing out. Alerts that were already up are never touched.
- `parse_government_report_text(text, title=...)` puts the title at the top of the body as a centred bold paragraph. Since 7.3.1 the plan title and builder metadata go to the document properties, so a report created from parsed text (including `create_government_report_document`) showed no title (#137). A first line that already is the title becomes that paragraph instead of a copy; without a title nothing is added.

## [7.3.1] - 2026-09-28

`v7.3.0`은 보존된 실패 태그입니다 — 아무것도 게시되지 않았습니다. 발행 전
테스트가 지원 하한 core(`python-hwpx 6.5.0`)로 도는데, 빌더 schema lint 테스트 셋이
6.6.0에만 있는 전체 스키마 검사기(`validate_document(full_schema=...)`)를 전제해
업로드 전에 중단했습니다. 코드는 6.5.0에서 `not_checked`로 정직하게 보고하므로
그대로 두고, 테스트가 설치된 core에 전체 스키마 검사기가 있을 때만 그 경로를 보게
고친 동일 내용이 7.3.1입니다. 삭제·이동·재사용하지 않습니다.

- 빌더 schema lint 테스트가 core 6.5.0(전체 스키마 검사기 없음)과 6.6.0 양쪽에서 통과한다.

## [7.3.0] - 2026-09-28 (preserved failed tag — nothing published)

다른 환경에서 한컴 렌더를 부르는 `hwpx render-pdf` 명령과, 한/글이 여는 대로 쓰도록 고친
빌더·누름틀·쪽 방향을 담은 릴리스입니다. core 하한(`python-hwpx>=6.5.0,<7`)과 MCP 도구 계약
(`5e5c23651f92785a`)은 그대로라 hwpx-plugin 2.3.0과 함께 쓸 수 있습니다. 빌더 `Metadata`가
본문 대신 문서 정보에 들어가는 동작 변경이 있습니다. 한컴 렌더 성공은 검토 완료를 뜻하지
않습니다.

- Builder `Metadata` now goes to the document properties (`content.hpf`: title, creator, and created/modified stamped at build time), which Hancom shows under File > Document Info. **Behavior change:** the builder no longer writes visible `제목:`/`작성자:`/`기관:` paragraphs at the top of the body; put a title block in the body explicitly if one should be seen. OPF has no organization field, so `organization` is kept in the save report's `metadata` only.
- The builder save report's `hard_gates["schema_lint"]` now comes from python-hwpx's full OWPML schema check: `pass` only when that check ran clean, `warning` for schema violations (for example an out-of-schema enum value), `fail` on validation errors, and `not_checked` with a python-hwpx that has no full-schema check (before 6.6, sections were only checked against a lax stub, yet the gate said `pass`).
- Builder `Paragraph` and `Table` take an optional `key`; `save_to_path()` reports `anchors` (`{key: {"section": i, "paragraph": j}}`, the paragraph holding a table), so later edits can address the saved paragraph instead of matching its text. Keys must be unique. Python API only; the MCP tool contract is unchanged.
- Write page orientation the way Hancom does when a document plan sets the page: portrait as `landscape="WIDELY"` and landscape as `NARROWLY`, both with the paper's portrait size. With python-hwpx 6.5 the builder stored `PORTRAIT`/`LANDSCAPE`, which Hancom reads as `NARROWLY` and turns, so a planned page opened in the other orientation.
- Read page size and orientation as Hancom draws the page (a page is turned unless `landscape="WIDELY"`): style profiles, template analysis, agent section summaries, and the table-flow page body height. Landscape documents saved by Hancom were reported as portrait.
- Accept Hancom's `WIDELY`/`NARROWLY` in a plan's page `orientation` as portrait/landscape.
- Let python-hwpx's validation warnings pass: `validate_structure` and the form-fill hand-off now fail only on python-hwpx's errors, report each issue's `severity`, and the form-fill `validate_document` issues carry the real level instead of `error` for all.
- Add `hwpx render-pdf IN OUT [--png PREFIX] [--json]` (also `python -m hwpx_automation.office.rendering render-pdf`) to render one document through Hancom and optionally rasterize its pages. A project that pins its own python-hwpx can run it in an isolated environment with `uvx --from "python-hwpx-automation[oracle]==<version>"`; with `--json` the last stdout line is one result object, and exit codes separate render failure (1), usage or input errors (2) and no reachable Hancom (3). Mac renders take the same desktop lock as the render worker. See [render-pdf](docs/render-pdf.md). The MCP tool contract is unchanged.
- `render-pdf` on a shared Mac desktop: a file that is not an HWPX package now exits 2 (`input-invalid`) before Hancom opens it (a damaged-file dialog blocked later renders); SIGTERM unwinds the render, ending osascript, closing the document it opened, removing the staging folder and releasing the desktop lock (`terminated`, exit 1); and a non-finite `--timeout` is a usage error instead of waiting forever.
- Write a blueprint's click-here field as Hancom's `CLICK_HERE` whatever the blueprint calls it (`FORM`, `ClickHere`, `NURUMTUL`, `누름틀`). A field called `누름틀` or `NURUMTUL` was written with that name as its type, which Hancom does not open, and one called `FORM` was written as `CLICK_HERE` and then failed the replay's semantic check.
- Keep a footnote or endnote inside its `hp:ctrl` when an agent command removes or copies it. Removing one left an empty `hp:ctrl`, which Hancom crashes on; a copied note was put in its run without one, and Hancom dropped it.

## [7.2.0] - 2026-09-21

기존 문서 편집의 저장 안전성·실제 출력·검증 결과를 보강했습니다. 오래된
셀 채움 페이지 흐름 사례 두 건의 글자 가림은 남아 있으며, 한컴 렌더 성공은
검토 완료를 뜻하지 않습니다.

- Require `python-hwpx>=6.5.0,<7` for the new table flow and preservation primitives.
- Report render and visual-review outcomes separately, preserve typed agent errors, and bind render evidence to exact document and artifact hashes.
- Add bounded local image-file replacement and restore grouped image asset export; keep partial output explicit.
- Add optional `image_filename` to `replace_picture`; tool contract `5e5c23651f92785a` (128 default / 136 advanced / 29 skill-required).

## [7.1.0] - 2026-09-09

- Bound summary-map output and report omitted targets explicitly; support revision-bound detail navigation.
- Route mixed form plans and compiled plans through the same Python/CLI/MCP domain, including invocation-scoped JSONL idempotency.
- Bound the owned macOS Hancom observer, preserve exact input/output receipts, and recover its queue after malformed input and timeout. Security dialogs remain an explicit unverified outcome for unattended runs.
- Require core >=6.4.0,<7; preserve 128 default / 136 advanced / 29 skill-required tools. Contract floors change to ba0211fc854a0a97; minimum skill remains 2.0.0.


## [7.0.4] - 2026-09-07

- Report prepared and running managed-runtime versions separately in MCP health.
- Use the canonical PyMuPDF import so dependency deprecation messages do not corrupt MCP stdout.
- Exercise the automation-owned render worker in queue integration tests.

## [7.0.3] - 2026-08-22

core `python-hwpx 6.3.0`(왕복 충실도 트레인)을 따르는 패치 릴리스입니다.
계약 해시는 `34a91560759dc47a` → `8c278ebd5becba08`로 바뀌지만 델타는
**floor-only**입니다(도구 136 불변 — `minPythonHwpx` 6.0.2 → 6.3.0).

### 고쳐짐

- **각주/미주 copy 시 실한컴 정본 `instid`(소문자) 재발급 누락 (#101).**
  `_identity_attribute_names`의 footNote/endNote 분기가 과거 코어 산출물의
  카멜케이스 `instId`만 봐서, 실한컴이 저장한 문서의 각주를 copy 하면
  인스턴스 ID가 재발급되지 않고 그대로 복제됐습니다. `("instid", "instId",
  "id")`로 확장하고, 한 요소에 정본과 과거 별칭이 공존하면 하나의 새 값을
  페어로 재발급합니다. 각주 record identity가 코어의 `inst_id` 리더(6.3.0
  수리)에 의존하므로 core 의존 창을 `>=6.3.0,<7`로 올렸습니다
  (`_project_note` — `office/agent/document.py`).

### 추가됨

- **왕복 산출물 실한컴(Mac) 재개봉 판정 배치** (`scripts/roundtrip_reopen_mac.py`,
  dev 도구). core 왕복 충실도 하니스의 나머지 절반 — 음성 대조 없이는 실행을
  거부하는 fail-closed 판정 채널. 첫 전건: 판정 가능 73/73 무손상, 음성 2/2
  정확 거부 (Mac 12.30.0 build 6446).

## [7.0.2] - 2026-08-16

Windows 사용자 전원에게 영향을 주던 저장 차단 결함의 패치 트레인입니다.
도구 표면·계약 해시(`34a91560759dc47a`)·플로어는 불변이고, core 의존 창
(`python-hwpx>=6.0.2,<7`)도 그대로입니다. 첫 외부 기여가 포함된
릴리스입니다 — [CONTRIBUTORS.md](CONTRIBUTORS.md).

### 추가됨

- **클라이언트 업로드 경로 안내 에러 (#75, #84).** 대화창에 업로드된 파일의
  내부 경로(`/mnt/user-data/...`)가 도구에 전달되면, 일반 workspace 해석보다
  먼저 감지해 typed·redacted `CLIENT_UPLOAD_PATH_UNAVAILABLE` validation
  에러와 "파일을 PC에 저장한 뒤 실제 로컬 경로를 전달하세요" 안내를
  돌려줍니다. 기여: @adity982.

### 고쳐짐

- **Windows에서 모든 저장·삭제 경로가 `WORKSPACE_PATH_CHANGED`
  (`output_target_changed` / `output_candidate_changed`)로 실패하던 결함을
  수정했습니다 (#98).** Windows `os.open`은 CRT 텍스트 모드가 기본이라
  workspace 스냅샷 digest가 CRLF 변환과 0x1A 조기 EOF를 거친 바이트를
  해시했고, 바이너리로 읽은 실제 파일 바이트와 절대 일치할 수 없었습니다.
  ZIP 컨테이너인 HWPX에는 두 바이트 패턴이 항상 존재하므로 Windows의
  portable 폴백 공표는 전부 차단됐습니다. `_snapshot_target`과
  `_relative_file_snapshot`이 `O_BINARY`로 열도록 고치고, 실제 Windows
  러너에서 공표 폴백을 실행하는 CI 게이트
  (`tests/test_workspace_windows_gate.py`, `windows-publish-gate` 잡)를
  추가했습니다. 정밀 재현·진단 리포트: @rainforest80.
- core 6.1.0에서 제거된 private 헬퍼(`_update_border_fills_item_count`)
  참조를 정리해 core main 기준 타입 게이트를 복원했습니다 (#100). 함께
  적발된 stale `PYTHON_HWPX_CANDIDATE_REF` 저장소 변수(코어 6.0.2 핀)도
  제거했습니다 — 코어 릴리스가 main에 안착하면 main이 정본입니다.

## [7.0.1] - 2026-08-04

`v7.0.0`은 보존된 실패 태그입니다 — 아무것도 게시되지 않았습니다.
`error::DeprecationWarning` 게이트(이 트레인 자신의 산물)가 CI Python 3.12의
stdlib tar filter 예고 경고를 적발해 업로드 전에 중단했습니다.
`extractall(filter="data")` 명시로 고친 동일 내용이 7.0.1입니다.
삭제·이동·재사용하지 않습니다.

## [7.0.0] - 2026-08-04 (preserved failed tag — nothing published)

엔진 완전성 major입니다. 도구 표면은 그대로입니다(128/136/29 — 추가·제거·
승격·프로파일 이동 0). 계약 해시는 플로어 전진만으로 `34a91560759dc47a`로
이동합니다: `minPythonHwpx 6.0.2` · `minAutomationVersion 7.0.1` ·
`minSkillVersion 2.0.0`.

[6.8.1]은 발행되지 않았습니다 — release-approved 후보 상태에서 이 트레인에
흡수되었습니다. 마지막 공개 트레인은 6.7.1입니다.

### 바뀜

- **python-hwpx 6.0 표면으로 전면 이주.** 모든 콜사이트가 이동한 5.x 루트
  이름 대신 6.0 도메인 네임스페이스(`doc.notes`/`fields`/`shapes`/
  `styles`/`page`)를 직접 호출합니다. 회귀는 구조적으로 봉쇄됩니다 —
  테스트 스위트가 `error::DeprecationWarning`으로 돌므로 살아남은 shim
  호출은 곧 스위트 실패입니다.
- 의존 창이 `python-hwpx>=6.0.0,<7`로 이동하고, capability handshake
  플로어(`MIN_PYTHON_HWPX`)가 6.0.0으로 core 버전과 원자적으로
  전진합니다 — 플로어 선상향은 스큐 가드가 실설치 core를 거부하는 것을
  실측으로 확인하고 릴리스 커밋에 묶었습니다.
- compat 배포 `hwpx-mcp-server`는 `==7.0.0` 정확 위임으로 전진하며 7.x
  시리즈 전체에서 유지됩니다.

### 고쳐짐 (릴리스 게이트 정직성)

- README 설치-휠 게이트가 후보 휠의 core 의존을 PyPI에서 해석하던 결합을
  제거했습니다 — 핀 좌표가 마침 발행돼 있을 때만 통과하던 게이트가, 이제
  방금 빌드한 wheelhouse에서 해석하고 휠 파일명에서 ==핀을 파생합니다.
- compat 위임 테스트의 `==6.8.1` 리터럴 기대를 canonical pyproject 파생으로
  바꿨습니다 — 셸이 한 트레인 뒤처지는 스큐가 이 테스트의 적발 대상인데
  리터럴이 그 스큐를 만들고 있었습니다.

## [6.8.1] - 2026-08-03 (unpublished — absorbed into 7.0.0)

`v6.8.0`은 보존된 실패 태그입니다 — 아무것도 게시되지 않았습니다.
prepublish의 pyright 게이트가 정렬 수리의 dict-스플랫 타입 부정밀을 적발해
업로드 전에 트레인을 중단했습니다(로컬 태그-전 게이트에서 pyright를 생략한
것이 원인 — runbook 체크리스트에 pyright를 명문화). 호출을 정밀 타입으로
고친 동일 내용이 6.8.1입니다. 삭제·이동·재사용하지 않습니다.


정직성 트레인입니다 — 도구를 추가·제거·이동하지 않습니다. 계약 해시는
플로어 전진(core 5.8.0·skill 1.8.0)만으로 `6ba7bc0ca7226f2f`로 이동합니다.

### 고쳐짐 (영수증 무결성)

- `apply_evalplan_fill`이 내용 채움 26건을 보고하면서 파일을 한 바이트도
  쓰지 않을 수 있던 무음 no-op을 수리했습니다. 도메인 payload가 구조 단계
  결과를 최종 판정으로 재사용하던 것이 원인 — 이제 산출 바이트에서
  `byteIdentical`·`changedParts`를 재산출하고, 발행 판정은 payload 필드가
  아니라 산출 바이트를 원본과 직접 비교합니다.
- 저장 seam이 보존 영수증의 모순 조합(`byteIdentical=true` + 변경 part
  목록)을 전달하는 대신 `MUTATION_REPORT_INCOHERENT`로 거부합니다.
- document plan의 문단 `align`이 검증을 통과한 뒤 무음 폐기되던 결함을
  수리했습니다(v2 계획에서 실반영, v1 계획은 역할 기반 스키마임을 검증
  경고로 안내). 완결-진실 불변식 테스트가 신설되어, 결함을 되살리면
  "영수증은 True, 바이트는 False"로 실패함을 양방향 실행으로 증명했습니다.

### 고쳐짐 (릴리스 기계)

- 릴리스 경로의 모든 버전 좌표가 `identity.json` 단일 원천에서 유도됩니다.
  4일간 실패 태그 13건 중 11건의 원인이던 손편집 리터럴(동결 currentPublic
  사전·compat 매트릭스 임베디드 핀 9곳·워크플로 core 핀)을 제거했습니다.
- `currentPublic` 검증을 동결 사전 대신 **PyPI·GitHub 실관찰**로 교체했습니다
  (`scripts/check_current_public_remote.py`). 태그 없이 전체 게이트를 도는
  dry-run job이 매 푸시마다 돕니다.
- 태그 게이트를 워크플로 heredoc에서 `scripts/check_tag_release_gate.py`로
  추출해 로컬에서 실행 가능하게 했습니다.

### 추가됨

- core 퍼즈 하니스가 이 레포 CI에서 고정 시드 회귀 자산으로 돌아갑니다
  (5.0 분리 이후 어느 CI에서도 돌지 않던 자산의 부활 — 배선 자체를 가드하는
  테스트 동반).
- 릴리스 runbook에 태그-전 체크리스트(신선 체크아웃 확인·로컬 게이트·트레인
  후 워크트리 정리)를 정본화했습니다.

### 바닥(floors)

- `python-hwpx >= 5.8.0` (영수증 무결성·자기서술 검증기·코퍼스 v3를 포함한
  core 정직성 트레인), `minSkillVersion 1.8.0`.

## [6.7.1] - 2026-08-03

`v6.7.0`은 보존된 실패 태그입니다 — 아무것도 게시되지 않았습니다.
릴리스 잡의 동결 currentPublic 게이트에서 버전 리터럴 4개 중 3개만 전진해
`pythonHwpx`가 지지난 트레인 값으로 남아 있었습니다. 게이트가 이를 저지했고,
6.7.1이 같은 내용의 복구 릴리스입니다.

양식개체·기안문 장르 트레인입니다. core 바닥이 5.7.0(체크박스 저작
프리미티브)으로 올라갑니다.

### 추가
- **`compose_official_draft`**(별지 제1호서식 일반기안문)·**`compose_simple_draft`**
  (별지 제2호서식 간이기안문): 「행정업무의 운영 및 혁신에 관한 규정 시행규칙」의
  **공개 서식 구조**를 범용 document-plan 블록으로 낮춥니다(클린룸 — 상용 템플릿
  파일을 복제하지 않습니다). 파일을 쓰지 않으며 반환 blocks를
  `create_document_from_plan`에 넣어 생성합니다.

  규정에서 곧바로 오는 계약 3가지를 합성이 강제합니다:
  ①**결재란 칸 수 = 결재자 목록 길이**(제7조제4항 — 서명·전결 표시를 하지 않는
  사람의 서명란은 만들지 않습니다). ②**결문 라벨 미인쇄**(별지 제1호서식 비고 —
  행정기관명·발신명·기안자/검토자/결재권자·직위(직급) 서명·주소·공개 구분 등의
  용어는 표시하지 않고 값만 적습니다). ③**체크박스 개체를 쓰지 않습니다** —
  별표 4 제10호가 `[  ]`+√ 텍스트를 규정합니다.
- **하우스 스타일 장르 2종 추가**: `official_draft`·`simple_draft`
  (`get_genre_grammar`로 조회). 문법·라벨 정책·체크박스 정책·용지 여백을
  규정 근거(prov)와 함께 싣고, 법령이 정하지 않는 본문 글꼴·행 높이는
  **미확인으로 정직 표기**합니다.

### 변경
- 계약 128 default / 136 advanced / 29 skill-required @ `98510af22d13899c`
  (`docs/tool-contract-delta-6.7.0.json`, additive).
- 버전 바닥: `MIN_PYTHON_HWPX` 5.7.0 · `MIN_SKILL_VERSION` 1.7.0.

## [6.6.4] - 2026-08-03

`v6.6.0`~`v6.6.3`은 보존된 실패 태그입니다 — 아무것도 게시되지 않았습니다.
v6.6.3은 minimum-Python clean-wheel 게이트가 core wheel 파일명
`python_hwpx-5.5.0-`을 핀하고 있었습니다. scripts/ 전체 트레인 리터럴을 한
번에 감사했고, 두 게이트 스크립트 로컬 실행을 태그 전 절차로 못박았습니다.

(이전 실패 상세) `v6.6.0`·`v6.6.1`·`v6.6.2`는 보존된 실패 태그입니다 — 아무것도 게시되지
않았습니다. v6.6.2는 compat 매트릭스의 임베디드 정확버전 프로브가 6.5.1에
머물러 있었습니다(전진 완료, 태그 전 로컬 전체 매트릭스 실행을 절차화).

(이전 실패 상세) `v6.6.0`·`v6.6.1`은 보존된 실패 태그입니다 — 아무것도 게시되지 않았습니다.
v6.6.0은 릴리스 워크플로의 동결 공개-core 관찰 스텝이 5.5.0에 머물러 있었고,
v6.6.1은 로컬 생성 `.compat-core-wheel/python_hwpx-5.5.0` 부산물이 실수로
커밋되어 CI 체크아웃의 wheel 디렉터리를 오염시켰습니다(제거·ignore 처리).
6.6.2가 같은 내용의 복구 릴리스입니다.

(v6.6.0 상세) `v6.6.0`은 보존된 실패 태그입니다 — 아무것도 게시되지 않았습니다. 릴리스
워크플로의 동결 공개-core 관찰 스텝이 5.5.0을 단언한 채 남아 있었고, 이번
트레인의 관찰 대상 공개 core는 5.6.0입니다. 6.6.1이 같은 내용의 복구
릴리스입니다.

에이전트 계약 표면 트레인입니다. core 바닥이 5.6.0(`hwpx.plan`/`hwpx.capabilities`)
으로 올라갑니다.

### 추가
- **`run_edit_plan`** (public·mutating·skill-required): 선언적 편집 계획
  (`hwpx.edit-plan/v1`)을 core `hwpx.plan` 실행기로 위임합니다 — 정적 선검증 →
  전 체인 인메모리 실행 → 최종 open-safety 검증 → 단 1회 원자 쓰기. 중간 step
  실패 시 output·source가 바이트 불변이고 `ok=false` `hwpx.plan-report/v1`
  (failedStepId·step error·step별+원본→최종 실측 mutation-report 사영)이
  돌아옵니다. `dry_run=true`는 동일 체인을 전부 실행하되 쓰기만 생략합니다.
- **첫 MCP resources 표면 9종**: core 동봉 계약 문서 4종(support-matrix·
  recipes-traversal·mutation-semantics·known-traps)·라이브 빌드 JSON Schema
  4종(edit-plan·plan-report·mutation-report·capabilities)·automation 도구 계약
  payload. 등록은 `fastmcp_adapter.register_canonical_resource` seam으로만
  합니다(어댑터 유일 SDK 접점 규율 유지).
- **`describe_capabilities` additive 확장**: core 자기서술 블록
  (`hwpx.capabilities/v1`)·무실행(render 발사 없음) 오라클 가용성 프로브·리소스
  카탈로그를 기존 도구에 합성합니다 — 자기서술 도구를 둘로 쪼개지 않습니다.

### 변경
- 계약 126 default / 134 advanced / 29 skill-required @ `19898dba41495c47`
  (`docs/tool-contract-delta-6.6.0.json`, additive — removed/promoted/
  profileMoves 전부 없음). `run_edit_plan`은 `apply_table_ops`/`apply_body_ops`
  와 같은 skill-required 등급입니다.
- 버전 바닥: `MIN_PYTHON_HWPX` 5.6.0 · `MIN_SKILL_VERSION` 1.6.0.

## [6.5.1] - 2026-08-02

`v6.5.0`은 보존된 실패 태그입니다 — 아무것도 게시되지 않았습니다. 호환
설치 매트릭스의 임베디드 정확버전 프로브가 6.4.2에 머물러 있었고, 이번
트레인에서 매트릭스 로컬 전체 실행을 생략한 것이 원인입니다(6.3.0 실패와
동류). 핀을 갱신하고 매트릭스·py3.10 스모크를 로컬 전체 실행한 동일
내용이 6.5.1로 복구되었습니다. 삭제·이동·재사용하지 않습니다.

## [6.5.0] - 2026-08-02 (미게시 후보)

운영계획 장르 저작(zero-base 하우스 스타일) 트레인 1차 — 새 public 기본
도구 3종, 계약 기본 125/고급 133/스킬 필수 28 @ `f61d2c60c0aa0413`.

### 추가
- **`add_boxed_org_chart`**: 실물 운영계획 관례 그대로의 박스 조직도 —
  테두리 없는 표 캔버스 + 병합 라벨 박스 + 셀 테두리 커넥터(스텁·레일).
  깊이 ≤4·박스 ≤40 밖은 typed 거부, 루트 accent 배경 지원, 실한컴 렌더
  픽셀 검증.
- **`compose_section_chip`**: 운영계획 섹션 구분자(1×3 accent 칩 또는
  inline 헤딩)를 범용 document_plan block으로 합성(파일 미작성).
- **`get_genre_grammar`**: 하우스 스타일 장르 문법·타이포 역할·상속
  프로파일 read-only 조회 — 스킬이 per-문서 인스턴스화 판단에 사용.

### 변경
- 코어 플로어 `python-hwpx>=5.5.0`(각주 수리 트레인) 동반 이동. 에이전트
  런타임(시맨틱 프로젝터·블루프린트 replay·복사 identity)이 5.5.0의
  ctrl-래핑 각주 계약을 읽고 재생하도록 수리 — 복사 identity 리프레셔는
  lxml 프록시에서도 안전한 단일 재귀로 재작성(각주 내부 id=0은 계약상
  보존).

## [6.4.2] - 2026-08-01

`v6.4.1`도 보존된 실패 태그입니다 — 아무것도 게시되지 않았습니다. release
잡의 태그 게이트가 currentPublic 기대를 6.2 트레인 시점의 옛 공개
스택(5.2.0/6.2.1/1.2.0)으로 동결하고 있어, 현 공개 스택(5.3.0/6.3.1/1.3.0)을
정확히 기록한 identity가 오히려 거부됐습니다. 게이트 동결값을 현 공개
스택으로 갱신한 동일 내용이 6.4.2로 복구되었습니다. 삭제·이동·재사용하지
않습니다.

## [6.4.1] - 2026-08-01 (미게시 후보)

`v6.4.0`은 보존된 실패 태그입니다 — 아무것도 게시되지 않았습니다. identity
상태 머신이 unreleased-candidate인 채로 태그를 밀어 태그 게이트가 올바르게
중단했습니다(tag publish는 release-approved 필요). 상태를 전진시킨 동일
내용이 6.4.1로 복구되었습니다. 삭제·이동·재사용하지 않습니다.

## [6.4.0] - 2026-08-01 (미게시 후보)

### 추가
- **`format_table` 테두리·음영 확장(additive)**: `border_type`(OWPML 선
  종류 어휘 — SOLID/DASH/DOT/DOUBLE_SLIM/WAVE 등, 어휘 밖은 typed 거부),
  `border_color`, `border_width`, `fill_color`(셀 음영)와 선택 `row`/`col`
  (함께 지정 시 그 셀에만 적용 — 홀로 지정은 typed 거부). 수리된 core
  5.4.0의 `ensure_border_fill(border_type=…)`·`set_cell_border_fill` 표면
  위에 구현. 도구 수 불변(122/130), 계약 해시 `dbdbdfaac26148b7`.

### 변경
- **core 바닥 5.4.0**: 저작 충실도 감사 수리 트레인 편입 — 표
  기본값(셀 안여백 510/141·본문폭·중첩=부모 셀 폭), 목록 paraPr 비상속,
  하이퍼링크 파랑/밑줄 관례(표시 런 한정), 첨자 offset 부호 정정,
  `ensure_run_style` 확장 7종. mail-merge fit 판정은 이제 실한컴 셀
  안여백을 반영해 가용폭을 계산합니다.

## [6.3.1] - 2026-07-31

`v6.3.0`은 보존된 실패 태그입니다 — 아무것도 게시되지 않았습니다. 호환
설치 매트릭스가 공개 모듈 인벤토리 카운트를 스크립트에 내장하는데, 신규
`office.charting` 모듈이 172→173으로 옮긴 것을 로컬 게이트 재현이 커버하지
못했습니다. 내장 핀을 갱신한 동일 내용이 6.3.1로 복구되었습니다. 삭제·이동·
재사용하지 않습니다.

## [6.3.0] - 2026-07-31 (미게시 후보)

차트 생성 트레인. 새 public 기본 도구 `add_chart`(edit 도메인) 1종 —
데이터 시리즈를 ECMA-376 chartML로 컴파일해(렌더 검증 MVP: bar·line·pie,
밖은 `CHART_UNSUPPORTED` typed 거부) `Chart/chartN.xml` 파트로 저장하고
`<hp:chart chartIDRef>` 앵커를 방출합니다. 실한컴은 chartML만으로 차트를
그립니다(OLE 폴백·사전렌더 이미지 미생성 — 실측 계약).

- 계약: 기본 122 / 고급 130 / 스킬 필수 28 @ `236f8ea855c875fe`
  (델타 영수증 `docs/tool-contract-delta-6.3.0.json`, additive-tool 증명).
- 플로어 동반 이동: `python-hwpx>=5.3.0` · automation `6.3.0` · skill `1.3.0`.
- 배치: 새 문단(float)·기존 문단·표 셀·인라인(treat_as_char).

## [6.2.1] - 2026-07-31

`v6.2.0`은 보존된 실패 태그입니다 — 아무것도 게시되지 않았습니다. prepublish
아키텍처 래칫이 content_layout.py의 1줄 드리프트(타입 내로잉 픽스 후 래칫
로컬 재실행 누락)를 적발해 중단했고, 래칫 핀을 갱신한 동일 내용이 6.2.1로
복구되었습니다. 관례에 어긋난 bare 태그 `6.2.0`도 게시물 0으로 보존됩니다.
둘 다 삭제·이동·재사용하지 않습니다.

## [6.2.0] - 2026-07-31 (미게시 후보)

수식 저작 트레인. 새 public 기본 도구 `add_equation`(edit 도메인) 1종 —
LaTeX(렌더 검증 토큰셋, 밖은 `EQUATION_LATEX_UNSUPPORTED` typed 거부) 또는
EqEdit script를 받아 네이티브 `<hp:equation>`을 삽입하고, 응답에 리더 왕복
`readerLatex`를 담습니다. 배치는 새 문단·기존 문단·표 셀 3형.

- 계약: 기본 121 / 고급 129 / 스킬 필수 28 @ `342cf672f29cd183`
  (델타 영수증 `docs/tool-contract-delta-6.2.0.json`, additive-tool 증명).
- 플로어 동반 이동: `python-hwpx>=5.2.0` · automation `6.2.0` · skill `1.2.0`.
- 저작 어휘는 실한컴 렌더 오라클 픽셀 실측으로 확정 — 실한컴이 거부하는
  철자는 대체(`->`·`FORALL`·`dint`/`tint`·`dmatrix`) 또는 typed 거부.

## [6.1.3] - 2026-07-31

`v6.1.2`도 보존된 실패 태그입니다 — 아무것도 게시되지 않았습니다. release
잡의 태그 게이트가 currentPublic 기대를 6.0 트레인 시점의 옛 공개
스택(4.2.0/5.1.0/0.8.0)으로 동결하고 있어, 현 공개 스택
(5.0.2/6.0.4/1.0.1)을 정확히 기록한 identity가 오히려 거부됐습니다. 게이트
동결값을 현 공개 스택으로 갱신한 동일 내용이 6.1.3으로 복구되었습니다.
`v6.1.2`는 삭제·이동·재사용하지 않습니다.

## [6.1.2] - 2026-07-31 (미게시 후보)

`v6.1.1`도 보존된 실패 태그입니다 — 아무것도 게시되지 않았습니다. 신규
도구 테스트 파일의 미사용 import 하나가 prepublish Ruff 게이트에서
적발됐습니다. 이번에는 release 정적 게이트 전부를 로컬에서 선실행한 뒤
6.1.2로 복구합니다. `v6.1.1`은 삭제·이동·재사용하지 않습니다.

## [6.1.1] - 2026-07-31 (미게시 후보)

`v6.1.0`은 보존된 실패 태그입니다 — 아무것도 게시되지 않았습니다. 태그
워크플로의 public core dependency 관측 스텝이 5.0.1로 동결돼 있어(5.0.2
패치 트레인·5.1.1 코어 복구를 반영하지 못함) prepublish에서 중단했습니다.
관측 좌표를 5.1.1로 갱신한 동일 내용이 6.1.1로 복구되었습니다. `v6.1.0`은
삭제·이동·재사용하지 않습니다.

## [6.1.0] - 2026-07-31 (미게시 후보)

### Added
- **`add_form_field` — 누름틀(click-here) 필드 저작 도구.** 실한컴이 만드는
  CLICKHERE 형상 그대로 필드를 생성해 양식 수명주기(create→list→fill→verify)가
  한컴 수동 준비 없이 자급됩니다. 배치는 문서 끝 새 문단(기본)·`paragraph_index`·
  `tableIndex`+`row`+`col`(표 셀, 중첩 포함)을 지원하고, 안내문(`prompt`)은
  화면 전용(미인쇄)입니다. 잘못된 타깃 조합은 typed 오류
  (`FORM_FIELD_TARGET_INVALID`/`TABLE_INDEX_OUT_OF_RANGE`/
  `PARAGRAPH_INDEX_OUT_OF_RANGE`)로 거부됩니다. 설치 계약은 기본 120 /
  고급 128 / 스킬 필수 28, 계약 해시 `ac1a422376b5ac84`
  (델타 영수증 `docs/tool-contract-delta-6.1.3.json`).
- Official Python 3.13/3.14 support: the CI matrix now runs the full suite on
  CPython 3.10–3.14 (1,390 passed verified on both new versions before
  widening), and the canonical/compat classifiers follow. The canonical
  distribution also declares `Typing :: Typed` — it has shipped `py.typed`
  all along. The compat README now states that the legacy import shell is a
  runtime redirect: type-checked code should import `hwpx_automation`
  directly.

### Changed
- Version floors move with the train: `python-hwpx>=5.1.0,<6`
  (`add_form_field` 프리미티브·리더 `dirty`/`is_placeholder` 노출·fill의
  dirty=1/안내문 스타일 스왑을 포함하는 첫 공개 코어), automation floor
  `6.1.0`, skill floor `1.1.0`.

## [6.0.4] - 2026-07-28

`v6.0.3` published the canonical `python-hwpx-automation` 6.0.3 but the
compatibility upload was rejected (the `hwpx-mcp-server` project's
trusted publisher did not yet accept the renamed repository). Per the
partial-publish rule the canonical 6.0.3 release is preserved and the
train recovers as 6.0.4 so the exact canonical==compat version lock
holds. Never delete, move, or reuse `v6.0.3`.

## [6.0.3] - 2026-07-28

`v6.0.1` and `v6.0.2` are preserved failed tags; neither published
anything. 6.0.1 stopped in prepublish (missing uv and the core fixtures
checkout), 6.0.2 stopped at the tag gate because this changelog heading
was not date-finalized. 6.0.3 is the same train content with the
coordinates audited repository-wide and the release job's static gates
simulated locally before tagging. Never delete, move, or reuse either
tag.

## [6.0.1]

`v6.0.0` is a preserved failed tag: its release run stopped in prepublish
(the parity suites need a `python-hwpx` repository checkout for fixtures,
and the clean installed-wheel gates need `uv`; the workflow provided
neither) and nothing was published. 6.0.1 is the same train content plus
those workflow fixes and the core-5.0.1 observation pins. Never delete,
move, or reuse `v6.0.0`.

## [6.0.0] - unreleased

The core-5.0/automation-6.0 train. `python-hwpx` 5.0 removes the application
workflows it had been carrying as compatibility copies. The existing
`hwpx-mcp-server` repository and history are renamed in place to
`python-hwpx-automation`; this is the one canonical implementation, not a fork.

### Added

- The canonical distribution/import pair is now
  `python-hwpx-automation` / `hwpx_automation`.
- The base install exposes a curated task API and `python -m hwpx_automation`
  without importing the optional MCP SDK.
- `hwpx-automation-mcp` is the canonical MCP console. The existing
  `hwpx-mcp-server` distribution, import namespace, and console remain bounded
  6.x compatibility surfaces.
- `hwpx_automation/identity.json` records canonical, compatibility, and
  host-local identifiers. Compatibility removal is not before 7.0 and requires
  at least 90 days of public notice/observation plus separate owner approval.
- Native macOS and Windows jobs build clean core/canonical `[oracle]` wheels on
  the minimum Python 3.10, then execute PyMuPDF extraction, Pillow
  rasterization, and NumPy pixel access before verifying labelled
  structural-only oracle degradation and the fail-closed MCP-without-`[mcp]`
  path. No GUI application is launched.

### Changed — BREAKING

- Version floors are now `python-hwpx>=5.0.0`,
  `python-hwpx-automation>=6.0.0`, skill
  `>=1.0.0`. A mixed install is exactly what these floors exist to prevent: core
  5.0 no longer has the modules a 5.x server would reach for.
- This package now declares the `hwpx` console command, which `python-hwpx` 5.0
  stops declaring. Same command, same subcommands. Because declaring it requires
  core `>=5.0.0`, no valid install ends up with two packages claiming the name.
- MCP `serverInfo.name`, health identity, and argparse program name now use the
  canonical automation identity. Host configuration keys such as `hwpx` remain
  host-local aliases.
- `HWPX_AUTOMATION_*` is the canonical environment prefix. Existing
  `HWPX_MCP_*` keys and the existing workflow-state path remain supported
  fallbacks through 6.x to avoid silent configuration or state loss.
- Frozen wire/receipt names that contain `mcp` remain exact in 6.x and are
  classified explicitly in the identity manifest: `hwpx.mcp-error/v1`,
  `versions.mcp`, `minMcpVersion`, `MIN_MCP_VERSION`, the `hwpx-mcp.*`
  architecture receipts, and `mcpRuntimeMembers`. They are compatibility
  identifiers, not product-ownership claims.
- Contract `429cb6706323e762` → `0ce938371f0b55a6` at an unchanged 119 default /
  127 advanced / 28 skill-required. Names, order, schemas, classifications and
  error contracts are all identical — nothing a caller binds against moved. The
  hash covers the version floors and identity/description/availability guidance:
  `minAutomationVersion` is canonical while `minMcpVersion` remains an additive
  6.x compatibility alias,
  `compose_exam` and `verify_question_splits` dropped an internal stage codename,
  and advanced-profile guidance names `HWPX_AUTOMATION_ADVANCED` first while
  retaining `HWPX_MCP_ADVANCED` as a 6.x fallback. See
  `docs/tool-contract-delta-6.0.0.json`.
- `office.document_ops.verify_redline` delegates to core rather than carrying a
  parallel implementation. The owner's job is to *supply* a render backend, and
  a behavioural test now enforces that it does: core degrades honestly when
  nothing is injected, which is right for a library and wrong for the canonical
  owner, since a caller reaching this surface asked for a Hancom-backed verdict.
- `office.form_fill.fit.*` re-exports the neutral `hwpx.form_fit.*` contract
  instead of duplicating it, which removed roughly 1,300 lines of second copy.
- `office.authoring.report_parser` moved here from core.

### Documentation

- The 2026-07-24 compatibility/deprecation observation was published for a
  window running to 2026-10-31, with every surface decided `extend` and removal
  count zero. This release supersedes it ahead of that date on an explicit owner
  decision. The window's purpose is downstream notice and notice begins at
  publication, so this shortens the notice period rather than satisfying it —
  stated plainly here because the observation issues promised otherwise.
- `docs/tool-contract-delta-6.0.0.json` records the contract delta and the
  superseded intermediate hash.
- Release state now advances at the coherent three-stack boundary. The
  automation tag keeps `release-approved` and the old `currentPublic`, attaches
  a plugin handoff receipt after observing canonical/compatibility publication,
  and permits `released` only after the plugin GitHub Release, marketplace
  entry, and a real marketplace install are also observed.

### Fixed

- Five parity test files compared this package against core surfaces that 5.0
  deletes. They now compare against fingerprints and goldens frozen from the
  commit before removal, and each was checked for discrimination by tampering
  with the frozen value — a parity test whose subject is gone can otherwise pass
  by comparing nothing to nothing.
- Canonical office owners and architecture ledgers now consistently say
  automation owner/application layer. MCP wording remains only where it names
  the optional protocol adapter or a classified frozen compatibility identifier.
- Retained core document-operation and form-fit primitives now have exact
  module/symbol and installed-source-origin gates. A full transitive import of
  all 172 base-public automation modules must make zero attempts to load the
  removed `hwpx.form_fit.seal` or `hwpx.form_fit.wordbox` modules.
- The guidance tool tests no longer skip on the deliberately removed
  `hwpx.guidance_scan` compatibility module; all seven now exercise the
  canonical automation owner. The release suite also installs `[oracle]`, so
  imaging-path tests cannot disappear behind missing-extra skips.

## [5.1.0] - 2026-07-22

### Added
- `apply_evalplan_fill`에 `phase` 파라미터를 추가했습니다 —
  `"structural"|"all"(기본, 기존 동작)|"clean"`. `"clean"`은 채움 뒤 core의
  결정론적 양식 정리(제목·교사·정의적 채움, 양식 지시문·외래 샘플 prune, 빨강 제거,
  파랑→검정, 표 꼬리 캡션 strip)까지 한 호출로 수행해, 별도 정리 스크립트 없이
  실제 도교육청 평가계획 양식을 잔존물 없이 채웁니다. 기본값 `"all"`은 비파괴입니다.
  (core `python-hwpx>=4.2.0`의 `fill_evalplan(phase="clean")` 필요.)
- 계약 델타: docs/tool-contract-delta-5.1.0.json. 계약 해시 c2cd81fdb3089bae → 429cb6706323e762.

## [5.0.0] - 2026-07-21

### Removed (breaking, 5.0.0 major boundary)
- The five one-transition stubs `plan_edit`, `preview_edit`, `apply_edit`,
  `analyze_quality_generation`, and `apply_quality_generation` are removed from
  the tool registry, the explicit bindings, the FastMCP server aliases, and the
  workflow `TRANSACTIONAL_EDIT` allowlist. No alias and no ghost wrapper stands
  in for them (S-078 policy). Migrate per `docs/deprecation-5.0.0.md`:
  `apply_document_commands` (dry-run for the old plan/preview semantics) for the
  edit trio, and `create_document_from_plan` + `inspect_document_quality` for
  quality generation.

### Changed (breaking, 5.0.0 major boundary)
- The three template-formfit facades `analyze_template_formfit`,
  `apply_template_formfit`, and `fill_form_field` demote from
  `COMPATIBILITY` to `DEPRECATED`. Their handlers and behaviour are unchanged;
  they now carry the one-transition deprecation guidance toward the canonical
  `analyze_form_fill`/`apply_form_fill`/`verify_form_fill` trio and are slated
  for removal at the next major boundary.
- Baseline classification drops 136 → 131 (compatibility 9 → 6, deprecated
  5 → 3); the installed advanced surface is 132 → 127, the default surface
  121 → 119, and skill-required stays 28. The contract hash moves
  `c89cbc5f98eb5367` → `c9a451a7c003752a`; the delta is recorded in
  `docs/tool-contract-delta-5.0.0.json` and cross-checked against the live
  registry by `scripts/render_contract_delta.py`.

### Internal
- `handlers/form_fill.py` now imports the template-formfit callables from the
  `hwpx.template_formfit` submodule instead of the `hwpx` top level. At the core
  4.0.0 boundary the top-level re-exports become deprecated shims that warn on
  access; the demoted-but-functional MCP tools must not emit a runtime warning.
  The submodule path is stable across core 3.3.1 and 4.0.0.

## [4.4.1] - 2026-07-21

### Notes
- `v4.4.0`은 릴리스 게이트 실패로 미발행 보존 태그입니다(prepublish가 core를
  `[preview]` extra 없이 설치해 MathML 성공경로 테스트가 정직 실패 — 워크플로
  설치 라인 수정으로 복구). PyPI 산출물은 존재하지 않습니다.

## [4.4.0] - 2026-07-21 (미발행)

### Added
- `render_preview` gains an additive optional `viewer` parameter (default
  `false`). When `true`, the manifest carries a self-contained scrollable
  document viewer under `structuredContent.viewer` — a sticky top bar, live
  page indicator, continuous scroll, and equations rendered as native MathML
  (with `python-hwpx[preview]`; the core chain fails closed to a LaTeX/script
  code block otherwise, never a silent drop). The viewer HTML is written to a
  workspace-guarded `viewer.html` and returned inline under a byte cap that
  degrades to path-only. `viewer.equationRendering` reports honest
  MathML/latex/script fallback counts. The parameter is orthogonal to
  rasterization; pair with `screenshot="off"` for the lightweight text path.
  Non-HWPX inputs and out-of-workspace writes are rejected by the existing
  guards. The contract hash moves to `c89cbc5f98eb5367`; the delta is proven
  additive-only (one tool, one optional input parameter plus one optional
  output field) in `docs/tool-contract-delta-4.4.0.json`.

### Internal
- Brings the five former `[dynamic-seam]` files (`ops_services/{form_fields,
  save_policy,tables,transactions}.py` and `workflow/service.py`) into the
  Pyright gate, typing-first: `DocumentStorage.save_document` gains
  the universal `quality` kwarg; the Local-only guarded exact-sidecar publication
  is narrowed to `LocalDocumentStorage` at the consumers; the table addressing
  kwargs use a `TypedDict`. Behavior is preserved. Only the 9 `[schema-frozen]`
  handlers remain excluded from Pyright.

## [4.3.2] - 2026-07-21

### Notes
- `v4.3.1`은 릴리스 게이트 실패로 미발행 보존 태그입니다(버전 고정 테스트 미갱신
  + CI 한정 스냅샷 정리 테스트 실패 — 조사 기록은 저장소 이슈/영수증 참조).
  PyPI/GitHub Release 산출물은 존재하지 않습니다.

## [4.3.1] - 2026-07-20 (미발행)

### Fixed
- workspace 루트가 설정되지 않았을 때의 cwd 폴백이 GUI MCP 클라이언트의
  퇴화 cwd(Windows Claude Desktop의 `C:\Windows\System32`, macOS의 `/`)를
  workspace로 삼아 — Windows에서는 모든 실제 경로가 거부되고 macOS에서는
  전체 파일시스템이 열리는 — 두 오동작을 모두 막습니다. 이제 퇴화 cwd가
  감지되면 `HWPX_MCP_WORKSPACE_ROOTS` 설정 예시를 담은 명확한
  `WORKSPACE_ROOT_INVALID` 오류를 반환하고, 서버는 기동을 유지해
  `mcp_server_health`로 원인을 확인할 수 있습니다. (#73, #77)


### Fixed
- The implicit cwd workspace fallback no longer silently adopts a degenerate
  current directory. GUI MCP clients launch the server from the filesystem root
  (`/` on macOS) or the Windows system directory (`C:\Windows\System32`), which
  made every real document path rejected as "outside the authorized workspace
  roots" (unusable for unconfigured Windows users) or — at the filesystem root —
  unbounded, defeating the fail-closed design. When neither
  `HWPX_MCP_WORKSPACE_ROOTS` nor the legacy `HWPX_MCP_SANDBOX_ROOT` is configured
  and the cwd is degenerate, `WorkspaceResolver.from_environment` now raises
  `WORKSPACE_ROOT_INVALID` with an actionable message naming
  `HWPX_MCP_WORKSPACE_ROOTS` and a short example. Explicit configuration
  behaviour is unchanged. (#73, refs #56)

### Changed
- An unconfigured degenerate cwd no longer crashes import or startup:
  `LocalDocumentStorage` defers the error so the server still boots,
  `mcp_server_health` reports the misconfiguration, and each document tool call
  returns the clean `WORKSPACE_ROOT_INVALID`. Explicit configuration errors
  still fail fast at startup.
- The README Claude Desktop / MCP client quickstart now sets
  `HWPX_MCP_WORKSPACE_ROOTS` from the start so new users avoid the cwd fallback.

## [4.3.0] - 2026-07-18

### Changed
- Promotes `apply_table_ops` and `apply_body_ops` from `compatibility` to
  `public`. Both are directly consumed as core primitives of the universal
  form-fill workflow, so the public classification states the truth; their
  `replacementTools` guidance is cleared. The installed surface stays exactly
  121 default / 132 advanced / 28 skill-required; baseline classification
  moves to 110 public / 9 compatibility. The contract hash moves to
  `f82caecbcfc742e9`; the delta is proven classification-only by payload
  substitution in `docs/tool-contract-delta-4.3.0.json`.
- Starts the tier-1 facade observation release: shipped skill guides now
  route `analyze_template_formfit` / `apply_template_formfit` /
  `fill_form_field` traffic to the canonical
  `analyze_form_fill`/`apply_form_fill`/`verify_form_fill` trio. The three
  tools stay registered and functional; demotion to `deprecated` is deferred
  to the next major after observing consumption.
- Raises the core floor to `python-hwpx>=3.3.1` (release-train alignment).

### Fixed
- `get_tables_by_handle` crashed with `AttributeError` on any document that
  contains a table, because it read the non-existent `table.columns`
  attribute; it now reads `column_count` and carries a regression test. Found
  by the Pyright ramp below.

### Internal
- Decomposes the worst-complexity handlers behaviour-preservingly:
  `_ensure_table_border_fill` (C901 57→≤10, via the private leaf
  `ops_services/_border_fill.py`), `apply_style_to_text_ranges` (48→≤10), and
  `matches` (29→split). The complexity ratchet baselines are lowered to match.
- Extends Pyright to the full mypy surface (8→22 of 36 files) with itemized
  exclusions: 9 `[schema-frozen]` handlers (implicit-Optional is the FastMCP
  schema source; explicit-Optional conversion belongs to a contract-changing
  release) and 5 `[dynamic-seam]` files pending a typed core seam.

## [4.2.1] - 2026-07-18

### Fixed
- Repoints the hermetic CI core checkout pin from the python-hwpx 3.2.0 release
  commit to the 3.3.0 release commit. The `v4.2.0` prepublish failed on this
  stale pin before publication, so no 4.2.0 PyPI artifact or GitHub Release
  exists; the tag is preserved as failure history and 4.2.1 is the actual
  public release. The contract hash moves to `fff2c9093ca4677b` because
  `MIN_MCP_VERSION` is part of the canonical payload; the tool surface stays
  exactly 121 default / 132 advanced / 28 skill-required.

### Note
- The feature content of 4.2.1 is identical to the unpublished 4.2.0 entry
  below.

## [4.2.0] - 2026-07-18 (tag preserved; not published)

### Changed
- Pins the MCP SDK exactly (`mcp==1.28.1`) so the package resolver admits the
  same set the runtime allowlist (`AUDITED_MCP_PATCHES`) admits: anything pip
  can install now also starts. Admitting a new SDK patch is an explicit
  re-audit documented in `docs/mcp-sdk-reaudit.md`.
- Removes the last package import cycle: the shared v2 render contracts
  (`RenderStatus`, `RenderJobV2`, `RenderReceiptV2`, `sign_submission`) moved
  to the leaf module `workflow/render_contracts.py`; `workflow/rendering` and
  `workflow/render_queue` re-export them unchanged. The architecture ratchet
  cycle baseline is now exactly zero, and a new SDK-import allowlist ratchet
  fails when any module outside the audited seams imports the `mcp` SDK.
- Optional real-Hancom verification now honors the core oracle controls:
  `HWPX_ORACLE_STRUCTURAL_ONLY=1` never enters GUI automation, and
  `HWPX_ORACLE_BUDGET_SECONDS` propagates one external deadline into every
  oracle subprocess timeout (python-hwpx >= 3.3.0 reachability probe applies).

### Fixed
- Workflow abstention receipts now carry the injected `tool_spec_hash` instead
  of the frozen released constant, keeping both receipt paths consistent when a
  divergent contract is injected.

## [4.1.0] - 2026-07-17

### Added
- Extends the existing `apply_document_commands` transaction to edit body text,
  table-cell text, and simple text in an existing section `BOTH` header in one
  revision-bound serialization. Dry-run, rollback, idempotency, byte preservation,
  reopen, and open-safety receipts remain part of the same installed tool.
- Adds architecture ratchets for handler ownership, service boundaries, import cycles,
  FastMCP private-access isolation, complexity, and the supported `mcp==1.28.1`
  registration/error/protocol contract.

### Changed
- Requires `python-hwpx>=3.2.0` for the multi-story transaction and correct
  renderable multi-section package construction. The `oracle` and `vision` extras
  require the matching `python-hwpx[visual]>=3.2.0` floor.
- Decomposes all 132 canonical callables into ten handler owners behind one immutable
  binding map, and places the exact `HwpxOps` compatibility facade over twelve bounded
  services. All unavoidable FastMCP private access is confined to one audited adapter.
- Preserves the exact 121 default / 132 advanced tool names, order, schemas, and 28
  skill-required tools. The approved minimum coordinates are MCP `4.1.0`, core `3.2.0`,
  and skill `0.4.0`; because those coordinates are part of the canonical payload, the
  release contract hash is `c127914cc3f4480e`.

### Fixed
- Routes durable workflow dispatch and direct FastMCP registration through the same
  immutable callable owners, preventing the two runtime paths from drifting.
- Fails the non-body story command closed for unsupported rich/control headers instead
  of partially editing or flattening their structure.

## [4.0.0] - 2026-07-16

### Added
- Adds one closed `hwpx.mixed-form-plan/v1` surface for native fields, label-adjacent
  cells, canonical paths, and exact-one body anchors. Analysis is non-mutating and
  apply reuses the core revision-bound transaction for dry-run, rollback, replay,
  byte-preservation, reopen, and open-safety receipts.
- Adds generated machine-readable input/output schemas, typed availability reasons,
  lifecycle/replacement metadata, and a narrow FastMCP adapter boundary.

### Changed
- Requires `python-hwpx>=3.1.0`, `mcp>=1.28.1,<1.29`, and `pydantic>=2.11,<3`.
  One ordered `ToolSpec` registry now validates
  registration, callables, signatures, schemas, profiles, health/capabilities,
  generated documentation, and the plugin contract.
- The transition surface is 121 default / 132 advanced tools with contract hash
  `f46ec677231b3a20`. Existing `hwpx.formfill.v1`, evalplan, native-field, and exam
  behavior remains explicit; five older planner tools are deprecated for one transition.

### Fixed
- Publishes and validates the source-owned `render_preview` manifest schema as
  `CallToolResult.structuredContent` while preserving inline image content blocks,
  instead of incorrectly advertising the outer MCP response envelope.
- Resolves postponed annotations without Python 3.10's implicit-`Optional`
  rewrite, keeping advertised input schemas and live argument validation identical
  across supported Python versions.
- Pre-reserves exact, randomly named recovery sidecars before transactional form and
  byte-preserving writes. Successful writes remove them after final identity checks;
  failed or raced writes retain the immutable preimages without overwriting an external
  winner, including publish-then-claim-loss and sparse backup-rotation cases.

### Removed
- Retires the pre-FastMCP 70-tool shadow registry and its unused legacy server,
  prompt handlers, schema sanitizer/builder, and logging bootstrap. Installed
  tools, schemas, health, capabilities, and documentation now come exclusively
  from the canonical `ToolSpec` registry and FastMCP entrypoint.

## [3.0.0] - 2026-07-16

### Removed
- Removes seven non-product QA tools and their bundled runtime from the public wheel. Supported
  exam, evaluation-plan, form-fill, authoring, editing, verification, workflow, and real-Hancom
  render surfaces remain public.

### Changed
- Requires `python-hwpx>=3.0.0` and exposes 126 default / 136 advanced product tools.
- Raises the matching skill floor to `0.2.0`; the intentional breaking delta, replacements,
  and zero-alias policy are recorded in [`docs/tool-contract-delta-3.0.0.json`](docs/tool-contract-delta-3.0.0.json)
  and [`docs/product-boundary-migration-3.0.0.md`](docs/product-boundary-migration-3.0.0.md).

## [2.23.1] - 2026-07-15

### Security
- Adds one fail-closed multi-root workspace resolver for relative, absolute, missing-output-parent,
  traversal, and symlink-escape cases. Hosts may provide `HWPX_MCP_WORKSPACE_ROOTS` as a JSON array;
  otherwise the intentional process working directory is the bounded single-root fallback.
- Promotes tool failures to redacted `hwpx.mcp-error/v1` JSON-RPC errors instead of successful results
  containing error text. Validation, permission, not-found, capability, document, network, and internal
  categories have stable MCP codes and retry guidance.
- Blocks outbound loopback, private, link-local, reserved, metadata, and redirect destinations by default.
  Intentional private render/storage networks require an explicit opt-in and link-local metadata stays denied.

### Changed
- Removes the unused `modelcontextprotocol` dependency and narrows ingest to
  `markitdown[pdf,docx,xlsx]>=0.1.6,<0.2`, matching the advertised input formats.
- Adds clean base/all-extra installation checks, public text/HWPX/wheel hygiene, Ruff `E9,F`, CodeQL,
  dependency review, Dependabot, immutable Action pins, and CycloneDX release SBOM generation.
- Makes source CI install the checked-out core explicitly and lets the public-wheel job wait for the newly
  released core to become visible on PyPI, avoiding a false failure during dependency-ordered releases.
- Requires `python-hwpx>=2.29.2` while preserving the exact 133 default / 143 advanced tool names.

## [2.23.0] - 2026-07-15

### Added
- **Typed agent document and blueprint surfaces**: compact semantic node/query/atomic-command tools plus typed
  `.hwpxbp` dump and strict atomic replay facades, sharing the core catalog, revision, fidelity, dependency,
  idempotency, rollback, lossless, and open-safety contracts.
- **Durable document workflows and rendering**: server-enforced workflow policy, authenticated durable Hancom
  render queue/transport, fixture visual-QA and guarded repair, blind benchmark receipts, and hardened
  non-product QA infrastructure.
- The exact release-facing ToolSpec expands to 133 default / 143 advanced tools.

### Fixed
- Retains the public 2.18.2 pathological-spacing repair for every touched replacement, paragraph insertion,
  addition, form fill, and table path while preserving legitimate compressed spacing and untouched source styles.
- Retains the public 2.18.3 SQUEEZE-cell safety through `python-hwpx>=2.29.1`; changed non-empty cells wrap with
  `BREAK`, while no-op, clear, and untouched cells preserve their original mode.
- Makes the release-facing `test` extra self-contained for visual fixture tests by installing Pillow and NumPy.
- Resolves the render-worker integration fixture from `PYTHON_HWPX_REPO` or the standard sibling checkout instead
  of a retired Stage-specific `python-hwpx-s067` worktree name, so GitHub CI exercises the current public core.

### Note
- Binds to the corrected public core release `2.29.1`; core `v2.29.0` was an immutable failed prepublish tag
  and did not produce a PyPI package or GitHub Release.
- 2.19.0–2.22.0 were staged local candidates rather than public releases; their accumulated changes are
  consolidated into this 2.23.0 public entry.

## [2.18.3] - 2026-07-14

### Fixed
- Prevent long values written into `lineWrap="SQUEEZE"` template cells from being compressed into unreadable overlapping glyphs. `apply_table_ops(fill_cell)` and regular table-cell edits now require `python-hwpx>=2.24.1`, which changes only touched non-empty cells to `lineWrap="BREAK"`; untouched/no-op/cleared cells retain their original wrap mode.

## [2.18.2] - 2026-07-13

### Fixed
- Prevent unreadable glyph over-print after text replacement, paragraph insertion, and table-cell fills when a template placeholder carries pathological character spacing (`hh:spacing <= -40`). Only touched runs are remapped to a deduplicated safe clone; the source character style and legitimate compressed spacing (for example `-37`) remain unchanged. Paragraph insertion now inherits the target neighbor instead of the unrelated section tail.

## [2.18.1] - 2026-07-10
### Fixed
- Restored the seven universal form-fill tools on the release-facing FastMCP entrypoint.
- Replaced legacy-union/count-based health with an exact ToolSpec contract shared by registration,
  capability reporting, generated skill API documentation, and installed-surface tests.
- Tightened core/MCP/plugin compatibility reporting and added protocol-level plugin smoke coverage.

## [2.18.0] - 2026-07-08
### Added
- **`describe_capabilities`**: task-oriented capability map for agents. Groups the ~150 flat tools into 16 domains (read·form-fill·author·edit·tables·styles·layout·toc-xref·pii·redline·exam·seal·generators·memo·verify·package) with intent + when-to-use + entry-point tools; `domain=` filters one group. A coverage drift-guard test asserts every registered tool is mapped (adding a tool without mapping it fails CI). Lets an external agent orient itself with one call instead of reading ~150 tool descriptions.


## [2.17.0] - 2026-07-08
### Added
- **Stage 3 universal form-fill tool surface**: `scan_form_guidance` (non-mutating form recon), `apply_body_ops` (byte-preserving body-paragraph ops incl. set_paragraph_text/strip/recolor, dryRun), `inspect_fill_residue` (fill residue zero-check gate). `apply_table_ops` gains `split_cell_vertical`·`clone_table`·`set_row_heights`·`set_cell_line_spacing` ops and `dryRun` transcript. Requires python-hwpx>=2.24.0.
### 비고
- Validated by producing a full 3학년 평가계획 from the blank form end-to-end (delete·reshape·fill·cleanup·recolor) with generic primitives only; real-Hancom render + owner review PASS.


## [2.16.0] - 2026-07-06
### Added
- **Document ingest gateway + Markdown-plan bridge (Spec 013)**: MCP surface to ingest external documents and bridge Markdown → `hwpx.document_plan` (`ingest_adapters`, `markdown_plan`).
### Fixed
- **Styled paragraph/table font size (양식 채우기 글자 크기)**: `add_paragraph` / `insert_paragraph` (and therefore `create_document_from_plan`) now apply the paragraph *style's* char property (`charPrIDRef`) to the text run instead of letting python-hwpx default it to `charPrIDRef="0"`. On templates whose char property #0 is a large title font — e.g. the KACE 투고양식, where #0 = 17pt (국문_제목) — styled body text no longer renders at that title size; it uses the style's real size (`j-본문` = 9pt). `add_table` cells get the document body (바탕글/Normal) char property for the same reason. A guard (`_enforce_run_char_pr`) re-asserts the style char property on freshly created runs and warns on an unexpected mismatch (regression detection). `add_heading` already passed `char_pr_id_ref`; this restores the same behaviour for body paragraphs and table cells.

## [2.15.0] - 2026-07-03
### Added
- **Font shrink-to-fit (M10 follow-on)**: `apply_table_ops` `fill_cell` op now accepts `max_lines` — the cell font is shrunk (down to a floor) so its text fits within that many lines, backed by `hwpx.table_patch` font materialisation (python-hwpx ≥ 2.23.0). Complements `autofit_columns` (width) for the "long text" case.
### Changed
- `python-hwpx>=2.23.0`.
- README trimmed 599→184 lines (the exhaustive tool catalog moved to themed highlights + links to `docs/use-cases.md` / `docs/skill-first-workflows.md`).

## [2.14.0] - 2026-07-03
### Added
- **Column-width fit (M10 follow-on)**: `apply_table_ops` gains two ops — `set_column_widths` (explicit logical column widths, merge-aware) and `autofit_columns` (rebalance widths to content: widen content-heavy columns, narrow light ones, table total preserved) so long text is not cramped in a narrow column. Both are byte-preserving (cellSz only). Backed by `hwpx.table_patch` (python-hwpx ≥ 2.22.0).
### Changed
- `python-hwpx>=2.22.0` (column-width fit).

## [2.13.0] - 2026-07-03
### Added
- **Byte-preserving structural form-fill (M10/S-064)**: `apply_table_ops` — fill cells + edit table structure (`fill_cell`, `delete_column`, `delete_row`, `delete_table`, `insert_row_by_clone`) in one transactional tool that PRESERVES the original table formatting and every untouched byte (never rebuild — the 2026-07-03 failure mode). `delete_column` redistributes freed width and cascades a delete of any row it empties; `insert_row_by_clone` clones a `rowSpan==1` reference row (formatting kept); every structure edit is grid-validated and refuses on an invalid result (fail-closed). `renderCheck='required'|'auto'` gates on / attaches a real-Hancom render verdict. `verify_form_fill` — render before/after in real Hancom → `renderChecked` + overflow/overlap(글자겹침)/pageCount, honest degrade, `require=true` fail-closed. Backed by `hwpx.table_patch` (python-hwpx ≥ 2.21.0); tools return `TABLE_OPS_UNAVAILABLE` on version skew.
### Changed
- `python-hwpx>=2.21.0` (M10 `hwpx.table_patch`).
- **네이티브 자동 차례·상호참조 (M7/S-062)**: `add_toc` — 개요 스타일 제목들로 한컴 네이티브 `TABLEOFCONTENTS` 필드 삽입(`dirty=1` 기본 = 한컴이 처음 여는 순간 항목·스타일·쪽번호 재계산; 방출 쪽번호는 추정치로 정직 표기). `add_cross_reference` — 제목 텍스트로 타깃을 지정하는 쪽 번호 `CROSSREF`(한컴이 자동 재계산). `verify_toc` — 캐시 쪽번호 검증: 구조 verdict + **오라클-free stale 신호**(상호참조↔차례 캐시 모순), `verify_render=True`면 실제 한컴 렌더 대조(`toc_correctness_ratio`), `refresh=True`면 macOS 새로고침 세션 구동, 오라클 없으면 정직 `unverified`, 비-HWPX fail-closed.
### Changed
- python-hwpx 의존 핀 `>=2.19.0` → `>=2.20.0` (`hwpx.tools.toc_author`/`toc_fidelity` + Mac 오라클 refresh 레그).

## [2.11.0] - 2026-07-02
### Added
- **런서식 충실 읽기 표면 (M6/S-060)**: `hwpx_extract_json` 이 `doc.notes[]`(각주/미주 kind·instId·anchorParaIndex·bodyText·bodySpans, PII 마스킹) 를 방출하고, `format_detail=True` 런 상세에 명명 필드 `fontSize`·`fontName`·`superscript`·`subscript` 추가. `hwpx_to_markdown` 은 각주/미주 정의 부록(`[^fn1]: 본문`) 을 덧붙인다 — 이전엔 모든 읽기 표면이 각주 본문을 드롭했다. 정본 `hwpx.tools.read_fidelity` 재사용으로 표면=하니스 일치.
### Fixed
- **strikeout 상시-true 버그**: `_run_format_detail` 이 항상 존재하는 `<hh:strikeout shape="NONE"/>` 의 멤버십만 검사해 모든 런에 취소선을 보고하던 문제 — shape 속성으로 정규화. `underline` type `NONE`→`null` 정규화.
- 기본 테스트 스위트가 라이브 한컴 렌더를 간헐 유발하던 flake(`test_add_tracked_edit_writes_structural_redline_receipt`) — 해당 테스트를 no-oracle degrade 경로로 고정(라이브 렌더는 `HWPX_MAC_ORACLE_SMOKE` opt-in).
### Changed
- python-hwpx 의존 핀 `>=2.18.0` → `>=2.19.0` (read-fidelity 하니스).

## [2.10.0] - 2026-07-01
### Added
- **개인정보(PII) 마스킹 표면 (M5/S-059)**: `scan_personal_info(filename|text)` — read-only PII 감사(유형별 건수 + 마스킹 예시만, 원본값 미노출). `get_document_text`·`hwpx_to_markdown`·`hwpx_extract_json` 에 `mask` 파라미터(기본 ON) — 추출 텍스트의 기계검증 PII(주민등록번호·휴대폰·이메일·카드) 자동 마스킹. `apply_form_fill` 은 채워지는 값 + `applied[]` echo 를 마스킹. `mail_merge` 는 엔진 기본-on 마스킹을 상속. 기계세트=항상-on high-confidence, 맥락형(계좌·주소·이름)=라벨게이트 low-confidence(과마스킹 방지).
### Changed
- python-hwpx 의존 핀 `>=2.17.0` → `>=2.18.0` (PII 마스킹 엔진 `hwpx.tools.pii`).

## [2.9.0] - 2026-06-30
### Added
- `add_tracked_edit(source_filename, destination_filename, edits, author="AI Agent", date=None, dry_run=False)` — redline 저작 MCP 표면 (M4/S-058). `edits[]` 의 `insert`/`delete`/`replace` 를 python-hwpx `add_tracked_*` 프리미티브로 `paragraph_index` 에 적용하고, `verify_redline` 영수증(changeCount/marksLinked/displayEnabled/opensClean/render_checked, 오라클 없으면 정직 강등)을 응답에 fold합니다. in-place·비-.hwpx 거부(fail-closed), `dry_run` 지원. 사람은 한컴 검토 리본에서 수락/거부합니다.
### Changed
- python-hwpx 의존 핀 `>=2.16.0` → `>=2.17.0` (redline 저작 API + 메모 본문 픽스).

## [2.8.0] - 2026-06-29
### Added
- `create_document_from_plan` — M3 document authoring (S-057). When `document_plan.metadata.document_type` is 공문/보고서/가정통신문 the document is composed from a real Hancom-harvested profile (opens-clean), not the from-scratch builder. 공문 supports a 결문 block `document_plan.gyeolmun = {issuer, productionNumber, enforcementDate, disclosure}`. The response `quality` now carries: `gongmun_structure` (공문서 작성규정 구조 hard-gate — 수신·발신명의·시행·공개구분·끝., anchored by a real 시행문; `structure_pass`), `korean_proofing_status` (honest `unverified` / `llm_proofed_not_oracle_verified`, never a silent pass), and `render_checked`/`visual_complete`.
- `create_document_from_plan` `verify_render` param — opt into a real Mac Hancom render receipt (`render_checked`/`visual_complete=true`); absent an oracle it degrades to `unverified` (Constitution V).
### Changed
- `create_document_from_plan` output is **HWPX-only** — a non-`.hwpx` filename (ODT 기안문, docx, pdf) returns `created=false`, `handoff_status="unsupported_format"` with no silent attempt (FR-011; ODT 기안문 is a separate track).
- Require `python-hwpx >= 2.16.0` (M3 document_type routing, 결문 IR, 공문 structure hard-gate, render_checked). Co-located editable resolution for local dev.
### Note
- 각주(footnote) authoring is honest-deferred (`unverified`): `add_footnote` emits valid round-tripping XML but the footnote does not render in Hancom, so it is **not** exposed as a working tool until a real-footnote XML diff fix lands.

## [2.7.0] - 2026-06-26
### Added
- `compose_exam` — 시험지 조판(re-typeset) leap tool (S-056 Plan 3). Pours authored exam Markdown into a school form `.hwpx` using the form's existing named styles, attaches keep-together so no 문항 splits across a column/page, preserves 관리박스 + 머리글/꼬리글 losslessly, and leaves `[그림N]`/`[표N]`/`[식N]` as text placeholders (a human inserts images later). `exam_md` (inline) XOR `exam_md_filename` (path). `verify=True` renders via the Hancom oracle and degrades to `renderChecked=false` when absent; `verify=False` composes without a render. Forms that Hancom exports as vector curves report `splits=null` + `needsReview=true` (no silent 0). Malformed md / unprofilable form → `ok=false`, nothing written (fail-loud). Attaches `openSafety` for the output.
- `verify_question_splits` — standalone honest 문항-split gate (spec 3b): renders via the oracle and runs `measure_question_splits`. No oracle → `renderChecked=false`; curve-export form (0 composed 문항 in the extractable text) → `splits=null` + `needsReview`. `valid_question_numbers` scopes grouping so form chrome (e.g. a "2026." year) can't open a spurious block.
- `set_paragraph_format` keep-together params `keep_with_next` / `keep_lines` / `page_break_before` (spec 3a) — forwarded to the python-hwpx engine's `<hh:breakSetting>` via a freshly minted paraPr (lossless).
### Changed
- Tool surface 88 → 90 (`compose_exam`, `verify_question_splits`); `mcp_server_health` expected count updated and `compose_exam` registered as a key tool.
- Requires `python-hwpx >= 2.15.0` (the `hwpx.exam` 시험지 조판 composer). Imported under a guarded fallback, so an older python-hwpx without `hwpx.exam` leaves the server importable and the exam tools degrade to `ok=false` ("module unavailable").

## [2.6.0] - 2026-06-25
### Added
- `place_seal` / `check_seal_compliance` — oracle-bound 직인/관인 tools (M2 P3 / FR-003). `place_seal` renders the form via the Hancom oracle to locate the 발신명의 anchor, stamps a floating seal on it (`textWrap=IN_FRONT_OF_TEXT` — no text reflow), saves through the openSafety gate, and (verify=True) re-renders to attach the compliance verdict. Falls back to an explicit `anchor_x`/`anchor_y`; with no oracle and no anchor it degrades to `renderChecked=false` rather than guessing. `check_seal_compliance` is the standalone pass/fail check (centered seal passes, mis-placed fails).
- `mail_merge` `fit_mode` (keep/wrap/shrink/wrap_then_shrink/…) + `max_lines` — fit-aware batch (M2 P4 / FR-004): measures each placeholder slot once, isolates slot-overflow / missing-field rows into `needsReview[]` / `skipped[]` (`fitAware` in the report). Excel/CSV/XLSX 명부 reachable via python-hwpx ingestion.
- `[oracle]` extra (`python-hwpx[visual]` → PyMuPDF) for the seal/form-fill render-oracle path; absent it degrades honestly (`renderChecked=false`), never crashes.
### Changed
- Require `python-hwpx >= 2.14.0` (seal placement, `extract_image_boxes`, `mail_merge` fit_policy + xlsx, `isEmbeded` image-render fix).
- Tool surface 86 → 88 (`place_seal`, `check_seal_compliance`); `mcp_server_health` expected count updated.

## [2.5.0] - 2026-06-24
### Added
- VisualComplete quality contract for general document saves: these writes use python-hwpx's `SavePipeline` and capability handshake, and their responses carry a `visualComplete` block (`ok`/`status`/`errorCodes`/`warnings`/`suggestedRetry`). (`byte_preserving_patch` is an explicit byte-preserving fast path: open-safety + capability gated, render gate N/A by design.)
- `quality` block on writes (default `transparent`; `strict` or per-field overrides like `overflowPolicy`/`layoutLint`). On a gate failure the save is withheld (`ok=false`) and the model gets a structured, retry-able error (`FIELD_OVERFLOW`, `STALE_LINESEG_DETECTED`, `VISUAL_COMPLETE_FAILED`, …) with `suggestedRetry`. New `HWPX_MCP_QUALITY` global default.
- Capability handshake in `mcp_server_health` (core/mcp/plugin versions + fingerprint hash) that **fails closed** on skew — writes are blocked when the installed python-hwpx can't honour the gate. Bypass with `HWPX_MCP_REQUIRE_CAPABILITY=0`.
- README "no raw XML" quality-contract section.

### Changed
- Require `python-hwpx >= 2.12.0` (the VisualComplete quality stack: `hwpx.quality` SavePipeline, `form_fit`, `layout`, `design`).

## [2.4.1] - 2026-06-12
### Changed
- Require `python-hwpx >= 2.11.1` so document-plan generated headings receive real `개요 N`/`Outline N` paragraph styles and visible title/heading hierarchy.

### Fixed
- `create_document_from_plan` outputs now round-trip through `get_document_outline` as structured headings instead of plain emphasized paragraphs.
- `get_document_outline` no longer promotes plain short or numbered paragraphs when a document has outline styles; legacy markdown `#` heading fallback remains available for older generated files.

## [2.4.0] - 2026-06-12
### Added
- Transactional editing: `apply_edits` (atomic multi-op with rollback, `dry_run`, `expected_revision`, `idempotency_key`), `undo_last_edit`, automatic `.bak` rotation, and semantic diff summaries on write responses.
- `render_preview` layout preview tool (page-approximate HTML/PNG for agent self-checks).
- Document revision concurrency guard: reads return `document_revision`; writes reject on `expected_revision` mismatch; Hancom file-lock warnings.
- Native form field (누름틀) workflows: `list_form_fields`, `fill_form_field`, plus match-confidence grades in `analyze_form_fill`.
- Existing-document format editing tools: `set_paragraph_format`, `set_page_setup`, header/footer/page-number and list/bullet tools (human units).
- Official document style lint `inspect_official_document_style` and approval-box (결재란) preset support.
- Advanced generator tools: photo sheet (`image_grid`), meeting nameplates, table-based org chart.
- `doc_diff` paragraph diff and reference-consistency lint tools.
- `mail_merge` bulk generation and `table_compute` (sum/avg) tools.
- Style profile transfer (`extract_style_profile`) and template registry tools.
- Picture asset workflows (safe insert/replace with manifest validation).
- Byte-preserving patch tool `byte_preserving_patch` backed by `hwpx.patch`.
- `get_document_map` single-call document map; compact write responses (`verbosity` compact/full); plugin health diagnostics in `mcp_server_health`; actionable `suggestion` fields on common errors.

### Changed
- Require `python-hwpx >= 2.11.0` for the fuzz-hardened, parser-hardened authoring surface backing the new tools.

### Fixed
- `add_heading` no longer stores a literal markdown `#` prefix in document text (it leaked into the Hancom editor view). Headings now use the template's built-in `개요 N` paragraph styles with emphasized run styling; outline readers (`get_document_outline`, structure extraction, form-fill analysis) detect style-based headings first while still recognizing legacy `#` headings, and a paragraph added right after a heading no longer inherits the outline style.

## [2.3.5] - 2026-06-09
### Changed
- Require `python-hwpx >= 2.10.3` so MCP saves inherit the upstream editor-open safety guard for stale `lineSegArray` layout caches.

### Fixed
- Add an open-safety save gate for local and HTTP storage. Saves are written to a temporary target, checked for blocking package validation failures and reopenability, and only then replace or upload the document.
- Add open-safety verification evidence to direct generated-document and repair paths, including document-plan, proposal, quality-generation, form-fill, and `repair_hwpx` outputs.
- Return `verification.openSafety` evidence from stateless `create_document` so blank-document creation has the same handoff signal as other generated outputs.
- Block `copy_document` from creating a new HWPX from an unsafe source and preserve an existing destination when validation fails.
- Return `openSafety` evidence from successful `copy_document` calls so copied HWPX handoffs expose the same editor-open signal as generated outputs.
- Save generated document-plan/proposal and quality-generation outputs to sibling temporary files first, then replace the requested destination only after open-safety verification passes.
- Return `verification` and `openSafety` evidence from HWP-to-HWPX conversion outputs.
- Return `verificationReport.openSafety` evidence from `make_blank` and `fill_template` outputs.
- Return `verificationReport` plus top-level `openSafety` evidence from stateless edit tools such as text replacement, paragraph/table edits, formatting, and memo operations.
- Block unsafe HTTP downloads from being promoted into the local cache; remote payloads are first written to a temporary file and open-safety checked.
- Apply form-fill changes to a sibling temporary HWPX and replace the destination only after structure, package, document, and open-safety validation pass.
- Include `repair.openSafety` in successful `apply_form_fill` responses so the repair/repack step exposes its own editor-open evidence.
- Fail closed when an older `python-hwpx` installation lacks the editor-open safety classifier or repair helper, instead of importing the MCP server with weak save validation.
- Fail closed in quality-generation validation when package validation support is unavailable, so generated HWPX cannot be handed off without package/document/open-safety evidence.
- Preserve the HTTP storage cache when remote upload fails by replacing the cache only after temporary save, open-safety verification, and upload all succeed.
- Inherit upstream repair/recover cleanup for stale `lineSegArray` layout caches so `repair_hwpx` can fix that editor-open failure class instead of only rejecting it.
- Inherit upstream save-time normalization for named paragraph `styleIDRef` values so existing malformed documents can be edited and saved with numeric style references.
- Preserve the previous target when a save fails open-safety verification.
- Surface the stricter upstream `openSafety.ok` signal, including hard document-validation failures in addition to package and reopen failures.

## [2.3.4] - 2026-06-06
### Added
- Add a shared paragraph location contract covering body paragraphs and table-cell paragraphs, plus anchors that can be passed between search, lookup, memo, and edit tools.
- Add `get_location_text`, `add_memo_by_anchor`, `replace_in_paragraph`, `replace_by_anchor`, and `mcp_server_health`.

### Changed
- Search now returns reusable `location` and `anchor` values for body and table-cell matches.
- `set_table_cell_text` supports `preserve_format` and `split_paragraphs`, preserving existing run `charPrIDRef` while replacing text.
- `get_table_map` separates `caption_text` from `preceding_paragraph_text` and keeps cell paragraph boundaries in previews.
- Require `python-hwpx >= 2.10.2` for the table location and table-cell formatting behavior.

### Fixed
- Clarify sandbox path errors so users know to use a relative path under the sandbox root or an absolute path inside that root.

## [2.3.3] - 2026-06-04
### Added
- Expose document-plan validation, analysis, creation, authoring-quality, operating-plan quality, template form-fit, proposal quality, and repair workflows through MCP.
- Add `create_government_report_document`, `compute_report_value`, and `parse_government_report_text` MCP tools backed by `python-hwpx` government-report/report utility APIs.

### Changed
- Require `python-hwpx >= 2.10.1` so installed MCP servers have document-plan v2, government-report preset, report calculators/parser, table cleanup, and id-integrity support.

## [2.3.2] - 2026-06-04
### Fixed
- Clear stale `lineSegArray` layout caches when placeholder form-fill inserts text into an existing paragraph.
- Clear layout caches when the single remaining paragraph is emptied by `delete_paragraph`, so Hancom recalculates rendered text instead of reusing stale line layout.

## [2.3.1] - 2026-06-04
### Fixed
- Prevent Hancom glyph overlap after replacing text in existing HWPX paragraphs by collapsing cross-run replacements into the first run instead of redistributing text across stale run boundaries.
- Clear stale `lineSegArray` layout caches in XML fallback table-cell replacement paths so Hancom recalculates line layout after edits.

## [2.3.0] - 2026-06-02
### Added
- Add stack smoke-test workflow and benchmark follow-up docs under `python-hwpx/shared/hwpx` so the shared HWPX stack baseline lives with the upstream engine repo.

### Changed
- Require `python-hwpx >= 2.10.0` so `uvx hwpx-mcp-server` and plugin fallback launchers resolve the S-013 builder core, authoring-quality, validation-severity, and template/form-fill surface shipped by the upstream engine.
- Refresh README requirements to the `python-hwpx 2.10.0` public stack baseline.

## [2.2.6] - 2026-04-27
### Changed
- Require `python-hwpx >= 2.9.1` so downstream consumers pick up the upstream interop fixes for `ET.SubElement` on lxml elements (airmang/python-hwpx#30) and the signed int32 ID generators (airmang/python-hwpx#34, #35).
- License relicensed to Apache-2.0 (sole author, full consent); previous license terms no longer apply to future releases.

### Removed
- Drop the `_patch_upstream_id_generators_to_signed_int32` compat shim and its regression tests. The shim existed only to bridge users still pinned to `python-hwpx 2.9.0`; it is superseded by the upstream fix in `python-hwpx 2.9.1`. The `_patch_sub_element_for_lxml_parent` shim is retained because `hwpx/oxml/document.py` still carries stdlib `ET.SubElement` call sites outside the cell-text and run-style paths that 2.9.1 fixed. Thanks to [@seonghoony](https://github.com/seonghoony) for the original shim in #64.

### Fixed
- Drop the legacy `License :: OSI Approved :: Apache Software License` classifier that coexisted with the PEP 639 `license` expression in `pyproject.toml`, which broke `pip install -e .` and `python -m build` under `setuptools>=77`.

## [2.2.5]
- Add filename-based MCP tools `get_table_map`, `find_cell_by_label`, and `fill_by_path` on top of the upstream `python-hwpx` table navigation helpers.
- Keep the downstream layer thin by limiting this integration to validation, document open/save handling, and LLM-friendly structured JSON responses.
- Add regression coverage for table discovery shape, Korean label normalization, ambiguous/out-of-bounds path reporting, persisted fills, and filename-only MCP schemas.
- Refresh README and workflow docs for the new table/form helpers and remove stale claims about public `save` / `save_as` tools.

## [2.2.4]
- README를 기존 레이아웃 스타일에 맞춰 정리하고 문서를 한글 중심으로 재정비했습니다.
- 패키지 소개와 설치, MCP 설정, 주요 도구, 환경 변수 중심으로 문서 구조를 다듬었습니다.
- HTTP 전송 관련 설명과 과도한 내부 구현 설명을 제거해 PyPI 설명을 간결하게 정리했습니다.

## [2.2.3]
- Clarify the post-pivot product boundary so release-facing docs consistently treat `python-hwpx` as the upstream engine, `hwpx-mcp-server` as the active FastMCP product surface, and skills/workflows as orchestration only.
- Add skill-first workflow guidance and thin example skills for reference-preserving edit, public-form filling, template-based generation, and cautious copy-first review flows without adding new public MCP tools.
- Add release-readiness documentation and final scope-alignment notes, and explicitly defer non-surface items such as public `fill_template`, public `save_as`, structure diff, and layout-drift reporting.

## [2.2.2]
- Isolate `python-hwpx` integration behind a dedicated downstream adapter and reduce duplicated upstream-facing logic across the MCP server, core helpers, and `HwpxOps`.
- Fix advanced MCP wrappers so `object_find_by_attr` works with attribute-only queries and `plan_edit` / `preview_edit` / `apply_edit` reflect the currently implemented hardened verification flow instead of sending invalid payloads.
- Remove memo anchor remnants when `remove_memo` runs so memo IDs no longer leak into paragraph text after deletion.
- Add real-output regression coverage for advanced tool wrappers, memo cleanup, and memo-polluted paragraph planning behavior.

## [2.2.1]
- Require `python-hwpx >= 2.6` for the documented MCP feature set and verify downstream compatibility against released `python-hwpx 2.7.1` in a clean environment.
- Make `format_text` persist real run-level `charPrIDRef` changes instead of returning success after a no-op style rewrite.
- Make `create_custom_style` return a reusable `style_id` backed by a distinct upstream `charPr` when formatting overrides are requested, and resolve style names to real style IDs in `add_paragraph` / `insert_paragraph`.
- Route local write paths through the shared atomic save flow (`temp -> validate -> replace`) instead of mixing direct `save_to_path()` writes with storage-backed writes.

## [2.2.0]
- Stabilize tests when an inherited `HWPX_MCP_SANDBOX_ROOT` would otherwise block pytest temp paths.
