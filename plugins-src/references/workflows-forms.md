# HWPX 양식 채움 워크플로

양식 채움의 기본 경로는 `analyze_form_fill` → `apply_form_fill`이다. 분석기는 누름틀,
라벨이 붙은 표 셀, canonical path, 표 밖 본문 anchor를 한 typed mixed-form plan에 모으고,
적용기는 그 계획을 **한 트랜잭션**으로 실행한다. 필드 유무만으로 오래된 도구 세대를 먼저
고르거나 표·본문 작업을 별도 commit으로 나누지 않는다.

정확한 현재 입력 스키마, profile, deprecation/replacement 정보는 자동 생성된
[`tool-contract.generated.md`](tool-contract.generated.md)가 정본이다.

## 라우팅 우선순위

1. 출제 Markdown을 시험지 양식에 재조판하는 요청이면 `compose_exam`을 사용한다. 시험은 generic
   form-fill로 낮추지 않는다.
2. 교수학습운영 및 평가계획이면 전용 specialized facade `apply_evalplan_fill`을 사용한다.
3. 그 밖의 누름틀, 라벨 셀, 경로 셀, 표 밖 본문이 하나라도 섞인 양식은 모두
   `analyze_form_fill` → `apply_form_fill`로 처리한다.
4. legacy facade는 기존 자동화의 전환 기간에만 사용한다. 새 사용자 요청의 1차 경로로 선택하지
   않고 generated contract의 replacement guidance를 따른다.

## Canonical mixed-form plan/apply/verify

1. 원본과 다른 destination을 정하고 필요하면 `get_document_map`으로 bounded 구조와 revision을 읽는다.
2. `analyze_form_fill`에 source, destination, 채울 값/초안을 준다. 이 호출은 파일을 변경하지 않아야 한다.
3. 반환된 versioned plan에서 다음을 확인한다.
   - source/destination과 expected revision
   - `nativeField`, `canonicalPath`, `labelCell`, `bodyAnchor`별 discriminated operation
   - unresolved/ambiguous target과 사용자 결정이 필요한 항목
   - byte-preservation 범위, 예상 semantic diff, 검증 요구사항
4. target kind가 정해진 뒤에는 다른 kind로 runtime fallback하지 않는다. 자동 정찰 후보를 정렬할
   때만 `stable native field` → `explicit revision-bound canonical path` → `exact unique label cell` →
   `unique direct-body single-run anchor` 순서를 쓴다. 0건·복수건·run/paragraph 경계에 걸친 anchor는
   fail-closed다. 모호한 target은 임의로 첫 후보를 고르지 말고 한 번에 묶어 사용자에게 확인한다.
5. 모든 target이 mutation 전에 해석됐는지 확인한다. dry-run은 top-level 인자가 아니라
   `plan.dryRun=true`로 설정해 `apply_form_fill(plan=...)`의 semantic diff를 먼저 검토한다.
   commit은 동일 operations/verification requirements를 `plan.dryRun=false`, 새 idempotency key,
   최신 revision으로 다시 분석한 뒤 한 번 적용한다. `apply_table_ops`와
   `apply_body_ops`를 따로 commit해 원자성을 깨지 않는다.
6. 응답의 rollback/idempotency, package reopen, byte-preservation, `openSafety.ok`, residue/verification
   영수증을 확인한다. 별도 검증이 요구된 계약에서는 `verify_form_fill` 결과도 같은 revision과 연결한다.
7. revision mismatch면 다시 분석하고 새 plan을 만든다. 같은 commit 재시도에만 같은 idempotency key를 쓴다.

적용 중 한 operation이라도 실패하면 destination 전체가 적용 전 상태로 rollback되어야 한다. 일부
표만 바뀐 결과를 성공으로 handoff하지 않는다.

## 상의 질문 설계

분석 직후 질문은 대상별로 흩어 묻지 말고 다음 항목을 한 묶음으로 제시한다.

- source of truth: 문서 안 값, 사용자 제공 값, 외부 초안 중 무엇이 우선인지
- ambiguous target: 같은 라벨/본문이 여러 곳일 때 어느 anchor인지
- condition: 선택 블록 중 무엇을 남기고 지울지
- generation freedom: 원문 보존인지 내용 생성까지 맡기는지
- visual gate: 실제 한컴 전 페이지 검토가 필수인지

명확한 매핑은 재질문하지 않는다. 모호하거나 민감한 값은 빈칸으로 무음 채움하지 말고
`needs_review`로 남긴다.

## 평가계획 facade — `apply_evalplan_fill`

도교육청 교수학습운영 및 평가계획은 구조와 품질 게이트가 고정된 전문 facade를 유지한다.
빈 HWPX 양식과 검토용 Markdown을 입력하고 원본과 다른 destination을 지정한다.

```text
apply_evalplan_fill(
  filename=".../빈양식.hwpx",
  review_md=".../검토용.md",
  output=".../채움본.hwpx",
  phase="clean",            # 채움 + core 결정론적 정리까지 한 번에 (제출용 채움본)
  render_check="required",
  score_gold_path=".../gold.hwpx"  # 선택
)
```

- `phase`는 `structural` | `all`(기본) | `clean`. **`clean`이 채움 + 정리(제목/교사/정의적 채움·
  지시문 스캐폴딩 prune·빨강 제거·파랑→검정·캡션 strip)를 한 번에 하는 대표 경로**다. `all`은
  채움만 하므로(옛 동작 보존) 정리가 필요하면 `clean`을 쓴다. 정리 리포트는 `contentReport.finalize`.
- facade 응답의 typed plan과 canonical apply/verify 영수증을 확인한다.
- `render_check="required"`이면 실제 한컴 전 페이지 판정이 없을 때 완료를 확언하지 않는다.
- advanced profile에서 정량 비교가 명시적으로 필요할 때만 `score_form_fill`을 별도로 호출한다.
- facade가 unavailable이면 typed reason과 요구 버전을 보고하고 설치 조합을 교정한다. 새 작업을
  수동 `apply_table_ops` 조합으로 조용히 낮추지 않는다.

검토용 Markdown은 제목/담당교사, 교수학습 운영 계획 표, 평가 목적·방침·성취기준·성취수준,
반영비율, 수행평가 세부기준, 정의적 영역, 결시자 처리, 유의사항, 결과 분석을 명시적으로 담는다.
누락되거나 서로 충돌하는 항목은 `needs_review`로 남긴다.

임의 양식에서 붙여넣기용 MD를 정확히 저작하고(§7 detailed 배점·§8 측면 포맷), 신규 지시문 판정·
정상 본문 구별·측면 매핑·변형 선택·렌더 결과 해석 같은 **두뇌 판단(J1~J6)**은
[workflows-evalplan](workflows-evalplan.md)을 본다.

## Public 저수준 프리미티브 — `apply_table_ops` · `apply_body_ops`

두 도구는 4.3.0부터 public 제품 표면이다(compatibility facade 아님). 바이트 보존
표 셀 채움/구조 편집과 표 밖 본문 편집의 저수준 프리미티브로, 양식 채움 밖의
구조 작업에 직접 사용할 수 있다. 단 **양식 채움**에서는 canonical
`analyze_form_fill` → `apply_form_fill` 한 트랜잭션이 기본 경로이며, 같은 작업을
두 프리미티브의 별도 commit으로 쪼개 원자성을 깨지 않는다.

## 누름틀 생성 (`add_form_field`) — 양식 수명주기의 시작점

6.1.0부터 누름틀(click-here) 필드를 **생성**할 수 있다. 실한컴이 만드는
CLICKHERE 형상 그대로 방출되므로, 만든 필드는 기존 `list_form_fields`·
canonical 채움 경로·실제 한컴오피스가 특수분기 없이 소비한다. 이로써
빈 양식 저작 → 배포 → 채움 → 검증 전체 수명주기가 한컴 수동 준비 없이 닫힌다.

**언제 쓰는가**
- 백지에서 양식 템플릿을 저작할 때: `add_table`로 라벨/값 표를 만들고 값 셀마다
  `add_form_field(tableIndex, row, col)`로 필드를 심는다.
- 기존 문서를 양식화할 때: 채움 위치에 필드를 추가해 이후 작업을 구조적
  채움으로 전환한다.

**판단 규칙**
1. `name`은 채움 시 선택자다 — 사람이 읽고 의미를 알 수 있는 고유 이름을 쓴다
   (예: `성명`, `연락처`). 같은 이름을 중복으로 만들지 않는다.
2. `prompt`(안내문)는 **화면 전용**이다 — 한컴이 인쇄/PDF에 표기하지 않는다.
   빈 필드의 `current_value`는 안내문 텍스트로 읽히며, `is_placeholder=true`·
   `dirty="0"`이 실값 없음의 판정 기준이다.
3. 배치 주소는 셋 중 하나만: 생략(문서 끝 새 문단) · `paragraph_index` ·
   `tableIndex`+`row`+`col`(셀). 조합이 어긋나면 typed 오류로 거부된다.
4. 생성 직후 `list_form_fields`로 왕복 확인하고, 채움은 평소처럼 canonical
   경로(`analyze_form_fill` → `apply_form_fill`의 `nativeField` op)로 잇는다.

## Compatibility facade 경계

다음 이름은 기존 호출자를 위한 전환 표면이거나 집중 검사 도구다. generated contract가
deprecated/replacement로 표시한 이름은 root router에 다시 올리지 않는다.

| 이름 | 전환 원칙 |
|---|---|
| `list_form_fields` | native field 존재 여부를 읽는 집중 검사. 새 채움 계획은 `analyze_form_fill`로 만든다. |
| `find_cell_by_label` | 정확한 표 라벨 후보를 찾는 public locator. mutation은 canonical plan에 합친다. |
| `fill_form_field` | **DEPRECATED(5.0 경계 확정)**: 새 사용 금지. 누름틀 채움도 canonical plan의 `nativeField` op로 표현한다. 동작은 유지하되 제거는 다음 major다. |
| `fill_by_path` | 단일 legacy target 호환. 새 mixed 양식 작업은 canonical plan에 합치고, 양식 밖의 일반 좌표 편집은 `get_document_map` → `apply_document_commands`를 쓴다. |
| `scan_form_guidance` · `inspect_fill_residue` · `verify_form_fill` | bounded 정찰/검증에 사용할 수 있으나 별도 mutation 세대를 만들지 않는다. |
| `analyze_template_formfit` · `apply_template_formfit` | **DEPRECATED(5.0 경계 확정)**: 가이드·예제는 canonical 3종으로 이주 완료. 동작은 유지하되 제거는 다음 major다. |

## 직인/관인 날인 (`place_seal` · `check_seal_compliance`)

공문의 직인은 **발신명의(예: "행정안전부장관 홍길동") 줄의 끝글자**에 도장 중심이 오도록
규칙대로 찍는다. 위치는 한컴이 실제로 글자를 그린 자리를 기준으로 하므로 **한컴 렌더 오라클이
진실원천**이다.

1. `place_seal(filename, sender_text, image_base64, seal_width_mm=25, verify=true)`를 호출한다.
   한컴으로 양식을 렌더해 발신명의 끝글자 anchor를 찾고 직인을 floating으로 찍는다.
2. 결과의 `placement.placed == true`, `openSafety.ok == true`, `sealVerdict.ok == true`를 확인한다.
3. 이미 날인된 문서를 검사만 하려면 `check_seal_compliance(filename, sender_text)`를 사용한다.

- 한컴 오라클이 없으면 `renderChecked=false`로 정직하게 degrade하며 임의 좌표로 완료를 주장하지 않는다.
- 발신명의가 발신·결재 표 안에 있어도 셀까지 탐색한다.

## 공통 주의

- 어떤 경로든 결과 파일의 `openSafety.ok == true`를 확인하기 전에는 handoff하지 않는다.
- 원본을 직접 덮어쓰지 않는다.
- 채움 값에 `<`, `>` 같은 XML 조각을 넣지 않는다.
- 채운 표가 한 쪽보다 길어지면 한/글이 아래를 자른다(글자처럼 취급하거나 "나누지 않음" 표). MCP 저장과
  `apply_document_commands`는 새로 넘친 표만 고치고 알린다(`warnings`의 `table-page-overflow-fixed`,
  `verificationReport.tablePageFlow.fixed`). 엔진을 직접 쓰면 저장 전에 `doc.tables.fix_page_overflow(scope="edited")`를 부른다
  ([api](api.md)). 원래 넘치던 표는 배치를 유지하고 알린다. 구버전에서는 전체 보정을 대신 호출하지 않는다.
- 채운 칸의 문단 모양에 개요·번호·글머리표가 걸려 있으면 한/글은 값 앞에 `가)`·`1)` 같은 번호를 그린다(텍스트
  추출에는 안 보인다). 저장 결과 `warnings`의 `fill-target-numbered`와 `verificationReport.numberedFillTargets`가
  알려 준다. 인적사항·주소·연락처처럼 번호가 필요 없는 칸이면 그 문단에 `set listHead "none"`(제안 명령
  `suggestedCommand` 그대로)으로 번호를 뗀다. 엔진을 직접 쓰면 `paragraph.set_numbering(None)`. 양식이 번호를
  의도한 칸(항목 나열)은 그대로 둔다.
- 양식이 "예시(청색)·빨간 글씨는 지우고 작성"처럼 색으로 예시를 표시하면 채운 뒤
  `inspect_fill_residue(produced, blank)`로 그 색 글자가 남았는지 본다. `error`는 예시가 그 색 그대로 남은 것,
  `needs_review`는 예시와 같은 글이 다른 색으로 남았거나(그대로 옮겼는지) 범례 없는 색 글자가 남은 것이다.
- 분량 제한("2쪽 이내")이 있는 제출물은 `render_preview` 쪽 수로 판단하지 않는다. 그 쪽 수는 엔진 추정이다
  (`pageCountAuthority: "estimate"`). 한/글이 있는 컴퓨터에서
  `uvx --from "python-hwpx-automation[oracle]" hwpx render-pdf in.hwpx out.pdf --png out/page --json`으로
  한/글이 그린 PDF의 쪽 수(`pages`)를 보고한다. Mac에서 한/글이 새로 뜨면 「한컴 자동 업데이트」 대화상자를
  먼저 닫는다.
- 한국어 본문에는 둥근따옴표(“ ” ‘ ’)를 쓴다. 곧은따옴표(")는 여는 쪽이 줄 끝에 홀로 남을 수 있고, 한/글은
  여는 둥근따옴표를 줄 끝에 두지 않는다. 양식이 곧은따옴표를 쓴 곳은 그대로 둔다.
- 생성된 contract와 실제 health/availability가 다르면 도구를 추측 호출하지 않고 설치 skew를 보고한다.
