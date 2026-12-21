---
name: hwpx
description: "한글 문서(.hwpx·.hwp) 편집·추출·자동화 스킬. '한글 문서 편집해줘', 가정통신문·공문·한글 양식 작성, HWPX 편집, 한글 파일/OWPML 분석, 플레이스홀더 치환, 문서 자동화 요청이면 이 스킬을 반드시 사용하세요. 줄간격·여백·쪽번호·머리글 등 서식 변경, 그림 삽입/교체, 문서 비교·신구대조표, 메일머지 대량생산(상장·수료증·가정통신문), 사진대지·조직도 생성, 표 합계/소계 계산 요청도 모두 이 스킬의 대상입니다."
---

# hwpx (HWPX / OWPML)

> **Hermes 플러그인 번들:** MCP 서버는 `server/uv.lock`에 고정한 엔진 조합을 `uv run --frozen`으로 띄우고,
> 가상환경은 플러그인 데이터 폴더에 한 번 만든다. 엔진은 스스로 갱신하지 않으며 새 엔진은 플러그인 업데이트
> (`hermes plugins update hwpx-plugin`, 다음 세션부터 적용)로만 들어온다. 아래의 Claude Code·Codex 갱신 명령과
> 관리 런처 자동 갱신 설명은 이 번들에 해당하지 않는다. 문서는 세션 작업 폴더 안에서만 열고 저장한다.
> 실한컴 렌더 검증용 패키지(pymupdf·pillow·numpy)는 이 번들에 설치하지 않는다.

> **HWPX MCP 도구가 없는 환경**(claude.ai 채팅, MCP 서버가 뜨지 않은 Claude Code): 이 스킬 폴더에
> `chat-engine.md`가 있으면 그 문서를 먼저 읽고 그 절차대로 한다. 스킬에 든 python-hwpx 엔진을
> 불러와 Python으로 작업하며, 엔진을 따로 설치하거나 인터넷에서 받지 않는다.

`.hwpx`는 ZIP 기반 OWPML 문서이고, `.hwp`는 HWP 5.0 바이너리 문서다. `.hwp`는 입력 형식이다: 읽어서 `.hwpx`로
바꿔 작업한다. `.hwp`라는 이유만으로 거절하거나 한/글에서 `.hwpx`로 바꿔 오라고 하지 않는다.

- 읽기·추출은 `.hwp`를 그대로 연다(`get_document_info`의 `format: "hwp"`, `hwpConversion`).
- 고칠 때는 먼저 `copy_document`로 `.hwpx` 사본을 만들고 그 사본을 고친다. 원본 `.hwp`는 건드리지 않고, 결과는
  `.hwpx`로 낸다. 원본 경로를 편집 도구의 대상으로 주지 않는다.
- 옮기지 못한 내용(`hwpConversion`, `doc.conversion_report`의 `unconverted`·`dropped`)과
  `Hwp5Error`(암호·배포용·DRM)는 그대로 보고한다.
- **`.hwp`는 읽기만 한다.** 결과를 `.hwp`로 쓰지 않는다(python-hwpx 7.0에서 `.hwp` 쓰기는 실험 기능이다).
  사용자가 `.hwp` 파일을 원하면 결과 `.hwpx`를 한/글에서 열어 `.hwp`로 저장하도록 안내한다.

모든 작업은
`python-hwpx-automation`의 MCP 도구를 1차 경로로 사용한다. 새 설정은 정식
host-local key `hwpx`, launcher `scripts/hwpx-automation-mcp`, 콘솔
`hwpx-automation-mcp`를 사용한다. `hwpx-mcp-server` 이름과 launcher wrapper는
6.x 호환 표면이며 host key는 MCP 프로토콜 식별자가 아니다.
MCP가 없을 때의 local Python(`python-hwpx >= 7.0`) 대안과 번들 스크립트는 references 문서에만 있다.

일반적인 읽기·편집·양식 채움·문서 생성처럼 여러 단계를 거치는 작업은 서버가 상태와 안전 정책을
강제하는 `start_workflow`를 1차 경로로 쓴다. `get_workflow`·`continue_workflow`로 진행하고,
`decision`에서만 `approve_workflow_decision`을 호출한다. 중단·재개는 `cancel_workflow`·`resume_workflow`를
쓴다. 큰 결과의 `resultRef`는 `get_workflow_result`로 회수한다. typed 입력과 영수증 계약은
[workflows-autonomous](references/workflows-autonomous.md)를 본다.
primitive 도구는 workflow가 지원하지 않는 전문 작업 또는 진단용 escape hatch다. 단, 처음 보는
기존 문서의 semantic 구조를 탐색하고 본문·표 셀·기존 단순 머리글 story 또는 블록 이동·복사를
포함한 이종 편집을 한 번에 적용하는 요청은
`get_document_node` → `query_document_nodes` → `apply_document_commands` 경로를 쓴다.
지원되는 문서·하위 트리를 다른 HWPX로 이식할 때는 같은 경로로 source/target canonical path를
확정한 뒤 `dump_document_blueprint` → manifest의 unsupported/fidelity 검토 →
`replay_document_blueprint`(dry-run → commit)를 쓴다.

기존 문서의 읽기/문안/적용 전환, 손편집 후 재조회, 허용 범위와 기준본 보존, Python·CLI·MCP 안전 가드는
[기존 편집 안내](references/workflows-existing-edit.md)를 따른다. 구조 검사 통과와 실제 한컴 화면 확인은 별도로 보고한다.

## 시작 체크

HWPX MCP 도구가 보이지 않거나 서버 연결이 실패했으면(예: `CONNECTION_CLOSED`) 먼저 원인을 확인한다.
Claude Code 번들은 `uv`로 서버를 띄우므로 `uv`가 없으면 서버가 시작되지 않는다.
`uv --version`으로 확인하고, 없으면 사용자에게 패키지 관리자로 설치하도록 안내한 뒤(macOS: `brew install uv`,
Windows: `winget install --id=astral-sh.uv -e`, 그 밖에는 https://docs.astral.sh/uv/getting-started/installation/)
호스트 앱을 다시 시작하라고 한다. 내려받은 스크립트를 셸로 바로 실행하는 설치 명령은 안내하지 않는다. 사용자 동의 없이 설치 명령을 실행하지 않는다. `uv`가 있는데도 실패하면
첫 실행의 Python 3.12·패키지 내려받기가 시작 시간 제한 안에 끝나지 않았거나 네트워크가 막힌 경우다. 호스트를 다시 시작하면
설치를 이어서 끝내고, Claude Code에서는 `MCP_TIMEOUT`(밀리초)으로 제한을 늘릴 수 있다고 보고한다.
기다리는 동안 할 수 있는 일은 `chat-engine.md`(있으면) 또는 local Python 경로로 한다.

MCP 서버가 연결되어 있으면 작업 전에 `mcp_server_health()`를 호출해
`version`, `pythonHwpxVersion`, `toolSurface.status`, `toolSurface.missingKeyTools`를 확인한다.
`toolSurface.status != "ok"`이거나 핵심 도구가 누락되면 플러그인 번들을 갱신하고 **새 호스트 세션**을
시작하라고 안내한다 — Claude Code: `claude plugin marketplace update hwpx && claude plugin update hwpx-plugin@hwpx`,
Codex: `codex plugin marketplace upgrade && codex plugin add hwpx-plugin@hwpx`. 그래도 같으면 stale
모든 HWPX MCP 서버를 종료한 뒤 관리 런타임을 점검한다. 실행 중 환경을 삭제하지 않는다.
응답에 `stackUpdate`가 있으면 세션당 한 번만 본다.
`stackUpdate.pluginBundle.latestKnown`이 `installed`보다 높거나 `stackUpdate.bundleBehind`가 있으면
(번들의 작업 안내가 실행 중인 엔진보다 오래됨) 위 호스트별 갱신 명령을 사용자에게
**한 번** 안내하고 작업을 계속한다. `stackUpdate.lastError`는 런타임 자동 갱신이 마지막에 실패했다는
기록이지 작업 차단 사유가 아니다 — 보고만 한다. 런타임(`python-hwpx`·`python-hwpx-automation`)은
Codex 관리 런처와 Claude Code 번들 런처(`scripts/hwpx_launch.py`)가 시작 시 점검 간격(기본 24시간)이
지났으면 같은 메이저 안의 새 조합을 뒤에서 받아 두고, 다음 시작부터 쓴다. Claude Code 번들을
`HWPX_STACK_CHANNEL=verified`로 띄우면 `server/uv.lock`에 고정한 조합만 쓴다.
`runtime.restartRequired`가 참이면 새 환경은 준비됐지만 현재 서버에는 아직 적용되지 않았으므로
새 호스트 세션에서 사용된다고 안내한다. `verified` 채널은 고정이며 OpenClaw·Hermes 직접 설치(`uv tool`)는 `uv tool upgrade`로 수동 갱신한다.
단위는 인간 단위다: 글자 크기 pt, 줄간격 %, 들여쓰기 mm, 문단 간격 pt, 용지/여백 mm.

## 케이스 → 경로 라우팅 표

| 사용자 요청 패턴 | 1차 경로 (MCP 도구) | 상세 참조 |
|---|---|---|
| 낯선 기존 문서의 구조 탐색 + 본문·표 셀·기존 단순 머리글 story·블록 이종 편집·이동·복사 | `get_document_node` → `query_document_nodes` → `apply_document_commands` (dry-run → commit) | [workflows-agent-document](references/workflows-agent-document.md) |
| 지원 문서·결재/양식 블록을 다른 HWPX로 안전하게 이식 | `get_document_node`/`query_document_nodes` → `dump_document_blueprint` → `replay_document_blueprint` (dry-run → commit) | [workflows-agent-blueprint](references/workflows-agent-blueprint.md) |
| 일반 복합 HWPX 읽기·편집·생성 (아래 전문 양식·시험 경로 제외) | `start_workflow` → `continue_workflow` → 필요 시 `approve_workflow_decision` | [workflows-autonomous](references/workflows-autonomous.md) |
| 최종 산출물을 실제 한컴으로 렌더·검증 | `render_health` → `render_submit` → `render_status` | [workflows-real-hancom-render](references/workflows-real-hancom-render.md) |
| 양식 채움·기존 좌표 편집용 구조·표·필드·앵커 지도 | `get_document_map` | [workflows-editing](references/workflows-editing.md) |
| 텍스트·개요·표 내용 읽기 | `get_document_text` · `get_document_outline` · `get_table_text` | [api](references/api.md) |
| Markdown/HTML/JSON 변환·추출 | `hwpx_to_markdown` · `hwpx_to_html` · `hwpx_extract_json` · `document_to_markdown` · `document_extract_json` | [api](references/api.md) |
| 런서식(굵게·색·크기·글꼴) + 각주/미주 본문까지 충실 읽기 | `hwpx_extract_json` (`format_detail`·`doc.notes[]`) · `hwpx_to_markdown` (각주 부록) | [workflows-reading](references/workflows-reading.md) |
| 이미 canonical path가 확정된 본문·표 좌표와 기존 단순 머리글 story 편집 (2건 이상) | `apply_document_commands` (dry-run → commit) | [workflows-agent-document](references/workflows-agent-document.md) |
| 바이트-스플라이스 다단 편집(표 구조+본문+셀 채움 혼합, 실패 시 부분 적용이 허용 안 되는 작업) | `run_edit_plan` (계획 1파일, `dry_run=true` → 실행 — all-or-nothing 원자, 개별 도구 연타 금지) | [workflows-editing](references/workflows-editing.md) |
| 위치 찾기·단건 치환·문단·표 셀 편집, 직전 편집 되돌리기 | `find_text` · `search_and_replace` · `batch_replace` · `insert_paragraph` · `set_table_cell_text` · `undo_last_edit` | [workflows-editing](references/workflows-editing.md) |
| 문단 서식(줄간격·정렬·들여쓰기·간격) / 용지·방향·여백·단 / 머리글·바닥글 / 쪽번호 / 불릿·번호 목록 | `set_paragraph_format` · `set_page_setup` · `set_header_footer` · `set_page_number` · `set_list_format` | [workflows-editing](references/workflows-editing.md) |
| 그림 삽입 / 그림만 교체 | `insert_picture` · `replace_picture` | [workflows-editing](references/workflows-editing.md) |
| 굵게·색·글꼴 등 글자 서식, 사용자 스타일 | `format_text` · `create_custom_style` · `list_styles` | [workflows-editing](references/workflows-editing.md) |
| 표 병합·분할·머리행·테두리(선 종류/색/굵기)·셀 음영 | `merge_table_cells` · `split_table_cell` · `format_table` | [workflows-editing](references/workflows-editing.md) |
| 검토 메모 추가·삭제 | `add_memo` · `add_memo_by_anchor` · `remove_memo` | [workflows-editing](references/workflows-editing.md) |
| 충실도 민감·대형 문서의 문단 텍스트 패치 | `byte_preserving_patch` | [workflows-editing](references/workflows-editing.md) |
| 생성/편집 후 레이아웃 확인 | `render_preview` self-check 루프 | [workflows-editing](references/workflows-editing.md) |
| 한컴 없이 수식 포함 문서 스크롤 통독 검수 | `render_preview(viewer=true, screenshot="off")` | [workflows-preview](references/workflows-preview.md) |
| 쪽 수·"N쪽 이내" 보고(프리뷰 쪽 수는 추정) | `hwpx render-pdf` (한/글 실제 렌더) | [workflows-preview](references/workflows-preview.md) |
| 자연어 요청으로 새 문서 생성 | `validate_document_plan` → `create_document_from_plan` | [workflows-creation](references/workflows-creation.md) |
| **Markdown으로 보고서·일반 문서 만들기**(정해 둔 보고서 모양: 제목 띠·번호 상자 절 제목·□ 글머리·머리 행 색 표·쪽 번호) / 비-HWPX 원본에서 HWPX 초안 | (`document_to_markdown` →) `markdown_to_document_plan` → `create_document_from_plan` (계획의 `look`: 기본 `report`, 꾸밈 없이는 `plain`) | [workflows-creation](references/workflows-creation.md) |
| 공문·가정통신문 (유형별 한컴 양식 프로파일 + 공문 구조 hard-gate·결문 메타·맞춤법 정직보고). 보고서(`document_type=보고서`)는 정해 둔 보고서 모양. 사용자가 고른 양식은 `designProfile` | `create_document_from_plan` (`metadata.document_type` + `gyeolmun`, 양식을 고르면 `designProfile`) | [workflows-authoring](references/workflows-authoring.md) |
| 살아있는 목차(한컴이 재계산)·쪽 번호 상호참조 | `add_toc` · `add_cross_reference` · `verify_toc` | [workflows-toc](references/workflows-toc.md) |
| 변경추적 redline 저작 (삽입/삭제/치환 + 코멘트, 사람이 한컴서 수락/거부) | `add_tracked_edit` (+ `add_memo_by_anchor`) | [workflows-redline](references/workflows-redline.md) |
| 개인정보(PII) 검사, 추출·변환 도구 6개의 기본 가림(그 밖의 읽기 도구는 `mask=true`를 줄 때만), 쓰기 입력 사전 정제 | `scan_personal_info` · 읽기 도구의 `mask` | [workflows-pii](references/workflows-pii.md) |
| 정부보고서·공문형 보고서 (□/○/※ 불릿) | `parse_government_report_text` → document plan 구성·검증 → `create_document_from_plan` | [workflows-creation](references/workflows-creation.md) |
| 운영 계획서 제출 후보 | document-plan + `quality_profile="operating_plan"` | [workflows-creation](references/workflows-creation.md) |
| 운영 계획서 하우스 스타일·섹션칩 변주 | skill이 genre/profile/variable slot 판단 → 기존 document-plan MCP 경로 | [workflows-house-style](references/workflows-house-style.md) |
| 제안서·기획안 | proposal document plan → `create_document_from_plan` → `inspect_document_quality` | [workflows-creation](references/workflows-creation.md) |
| 기안문 서식 저작 (별지 제1호 일반기안문 / 제2호 간이기안문) | `compose_official_draft` · `compose_simple_draft` → `validate_document_plan` → `create_document_from_plan` (결재란 칸은 결재자 수만큼만·결문 라벨 미인쇄·선택항목은 `[ ]`+√) | [workflows-authoring](references/workflows-authoring.md) |
| 체크박스 양식개체가 실제로 쓰이는 서식(공문서 아님) | `add_check_box` 계열 core API (공문서는 `[ ]` 텍스트 관례) | [workflows-authoring](references/workflows-authoring.md) |
| 공문서 작성규정 lint·결재란 | `inspect_official_document_style` | [workflows-creation](references/workflows-creation.md), [규정](references/official-document-rules.md) |
| 직인/관인 날인 (발신명의 끝글자에 도장) · 날인 규정 pass/fail 검사 | `place_seal` · `check_seal_compliance` | [workflows-forms](references/workflows-forms.md) |
| 출제 md를 학교 시험지 양식에 재조판 (문항 keep-together, 그림은 placeholder) | `compose_exam` · `verify_question_splits` | [workflows-exam](references/workflows-exam.md) |
| LaTeX 수식을 네이티브 `<hp:equation>`으로 삽입 (커버리지 밖 typed 거부) | `add_equation` | [workflows-authoring](references/workflows-authoring.md) |
| 데이터 시리즈를 네이티브 차트로 삽입 (막대·꺾은선·원, 밖은 typed 거부) | `add_chart` | [workflows-authoring](references/workflows-authoring.md) |
| 운영계획서를 백지에서 장르-충실하게 저작(섹션칩·개조식·박스 조직도) | `get_genre_grammar` · `compose_section_chip` · `add_boxed_org_chart` | [workflows-authoring](references/workflows-authoring.md) |
| **평가계획(교수학습운영 및 평가계획) 전문 채움** (J1~J6 두뇌 판단·붙여넣기용 MD 저작) | `apply_evalplan_fill(filename=..., review_md=..., output=..., phase="clean", render_check="required", score_gold_path=...)` → 필요 시 advanced `score_form_fill` | [workflows-evalplan](references/workflows-evalplan.md) |
| 낯선 양식·누름틀·라벨 셀·경로 셀·표 밖 본문이 섞인 채움 | `analyze_form_fill(plan=...)` → plan 승인 → `apply_form_fill(plan=...)` (`plan.dryRun` dry-run → commit) → `verify_form_fill(plan=...)` | [workflows-forms](references/workflows-forms.md) |
| 메일머지 N부 대량생산 (상장·수료증·안내장·명부 CSV/XLSX) · 셀 넘침 격리(fit) | `mail_merge` (`fit_mode`) | [workflows-bulk-compare](references/workflows-bulk-compare.md) |
| 표 합계·평균·소계 / 두 문서 비교 / 신구대조표 / 사진대지 | `table_compute` / `doc_diff` / `doc_diff` → comparison document plan → `create_document_from_plan` / `build_image_grid` → `create_document_from_plan` | [workflows-bulk-compare](references/workflows-bulk-compare.md) |
| 조직도 생성(상자와 연결선) | `create_document_from_plan`(제목) → `add_boxed_org_chart(filename, hierarchy)` (노드 `label`·`sublabel`·`children`, 4단·40상자까지. `orgChart.fits=false`면 사용자에게 알린다) | [workflows-bulk-compare](references/workflows-bulk-compare.md) |
| 참조 문서 서식 이식·템플릿 등록 | `extract_style_profile` · `apply_style_profile_to_plan` · `register_template` | [workflows-bulk-compare](references/workflows-bulk-compare.md) |
| 붙임·표/그림 번호 정합성 검사 | `inspect_reference_consistency` | [workflows-bulk-compare](references/workflows-bulk-compare.md) |
| 깨졌거나 한컴에서 안 열리는 파일 | `repair_hwpx` (복구 복사본 생성) | [api](references/api.md) |
| 원본 보존용 사본 만들기 | `copy_document` | [api](references/api.md) |
| MCP 없음: 텍스트 추출·표 포함 전역 치환 | `scripts/text_extract.py` · `scripts/zip_replace_all.py` | [api](references/api.md) |

### 양식 채움 우선순위

시험은 `compose_exam`, 평가계획은 `apply_evalplan_fill`, 그 밖의 양식은
`analyze_form_fill` → `apply_form_fill` 순서다. mixed plan에는 native field, label cell,
canonical path, body anchor를 함께 넣고 **한 트랜잭션**으로 적용한다. public 저수준
프리미티브 `apply_table_ops`/`apply_body_ops`는 양식 채움 밖의 표·본문 구조 작업에 직접
쓸 수 있으나, 양식 채움에서는 canonical 한 트랜잭션을 쪼개지 않는다. `fill_form_field`,
`fill_by_path`, `find_cell_by_label`, `analyze_template_formfit`/`apply_template_formfit`은
새 요청의 1차 경로가 아니다(DEPRECATED, 5.0 경계 확정 — 동작 유지·제거는 다음 major).
전환이 필요한 기존 호출에서만 generated contract의 deprecation/replacement guidance를 따른다.

## 공통 안전 수칙

- **원본 보존**: 기존 문서를 편집할 때는 원본을 직접 덮어쓰지 말고 `copy_document` 사본 또는
  별도 destination에서 작업한다. 양식 채움은 항상 원본과 다른 destination에만 적용한다.
- **openSafety**: 생성 계약이 `openSafety`를 선언한 쓰기 도구는 `openSafety.ok == true`
  (또는 도구별 verification receipt의 대응 필드)를 확인한다. 필드가 없는 도구는 해당
  도구가 선언한 전용 영수증과 재열기 검증을 사용하며, 존재하지 않는 공통 필드를 추정하지 않는다.
- **dry_run 우선**: 생성 계약이 `dry_run`과 `semanticDiff`를 선언한 쓰기 도구는 이를 먼저
  검토한 뒤 확정 저장한다. 미지원 도구에는 인자를 임의로 추가하지 말고 도구별 안전 절차를 따른다.
- **blueprint 정직성**: `unsupported`가 비었고 strict `fidelity.ok == true`인 replayable bundle만
  이식한다. raw XML·ZIP 내부 XML·package path를 직접 편집하거나 degraded를 exact로 부르지 않는다.
- **증거 계약**: `visual_review_required=true`이면
  [`references/evidence-contract.md`](references/evidence-contract.md)의 요건
  (`current.status == "observed_pass"` + `current.screenshot_path`)을 충족하기 전에는
  최종 제출 가능 상태라고 주장하지 않는다.
- 깨졌거나 열리지 않는 파일은 편집 전에 `repair_hwpx`로 복구 복사본을 만든다.
- 치환 키에 `<`, `>` 같은 XML 조각을 넣지 않는다. 태그가 아닌 텍스트 플레이스홀더만 치환한다.

## 편집 루프

편집은 늘 같은 순서다: 읽어서 `revision`과 canonical path 확정 → `dry_run=true`로 diff 검토 → 새 idempotency key로
commit → `ok`·`rolledBack == false`·`verificationReport.openSafety.ok` 확인. 여러 후보 중 첫 항목을 임의 선택하지 않고,
commit 재시도에만 같은 key를 쓴다. 양식·시험·PII·메일머지 같은 도메인 작업은 이 경로로 낮추지 않고 전문 도구를 유지한다.
낯선 문서 구조 편집·블루프린트 이식·확정 좌표 편집의 단계별 루프는
[`references/workflows-edit-loops.md`](references/workflows-edit-loops.md)를 본다.

## 참조 인덱스

- **처음 작업을 시작할 때**: `describe_capabilities`로 실제 작업군을 확인한다. 도구 계약의 정본은 [`tool-contract.generated.md`](references/tool-contract.generated.md)다.
- [`workflows-edit-loops.md`](references/workflows-edit-loops.md) — 낯선 문서 구조 편집·블루프린트 이식·확정 좌표 편집 루프.
- [`workflows-autonomous.md`](references/workflows-autonomous.md) — 서버 강제 workflow, decision·재개·needs_review·렌더 영수증.
- [`workflows-agent-document.md`](references/workflows-agent-document.md) — semantic view/query, canonical path, 원자 batch, 실패 코드, CLI replay.
- [`workflows-agent-blueprint.md`](references/workflows-agent-blueprint.md) — `.hwpxbp` dump/inspect/repack, 의존성 매핑, replay, fidelity.
- [`workflows-real-hancom-render.md`](references/workflows-real-hancom-render.md) — 실한컴 렌더 제출·폴링·취소·degraded.
- [`workflows-editing.md`](references/workflows-editing.md) — 트랜잭션 편집, 서식, 그림, byte patch, `apply_edits`·`undo_last_edit`, render_preview.
- [`workflows-creation.md`](references/workflows-creation.md) — document-plan, builder, 정부보고서·운영계획서·제안서·공문서.
- [`workflows-redline.md`](references/workflows-redline.md) — 변경추적 저작과 코멘트(`add_tracked_edit`).
- [`workflows-pii.md`](references/workflows-pii.md) — 개인정보 검사·가림(`scan_personal_info`, 읽기 도구의 `mask`: 추출·변환 6개는 기본으로 가림), 입력 사전 정제.
- [`workflows-reading.md`](references/workflows-reading.md) — 런 서식·각주/미주까지 충실히 읽기.
- [`workflows-toc.md`](references/workflows-toc.md) — 자동 차례·상호참조(`add_toc`·`add_cross_reference`·`verify_toc`).
- [`workflows-preview.md`](references/workflows-preview.md) — 한컴 없는 문서 뷰어(`render_preview(viewer=true)`)와 충실도 라벨.
- [`workflows-forms.md`](references/workflows-forms.md) — 양식 plan/apply/verify, 평가계획 facade.
- [`workflows-evalplan.md`](references/workflows-evalplan.md) — 평가계획 실채움 판단(J1~J6). 점수≠제출 가능, 오너 검수가 권위.
- [`workflows-exam.md`](references/workflows-exam.md) — 시험지 조판, 문항 keep-together, 시각 증거 게이트.
- [`workflows-bulk-compare.md`](references/workflows-bulk-compare.md) — 메일머지, 표 계산, 신구대조, 생성기, 스타일 프로파일.
- [`evidence-contract.md`](references/evidence-contract.md) — openSafety·visual-review·hard gate·제출 증거.
- [`api.md`](references/api.md) — python-hwpx 시그니처, MCP 도구 표, repair/recover, 번들 스크립트.
- [`official-document-rules.md`](references/official-document-rules.md) — 공문서 항목 표시·끝 표시·붙임·날짜/금액.
- 옛 판에서 옮겨 올 때: [`migration-mcp-5.0.md`](references/migration-mcp-5.0.md), [`migration-core-5.0.md`](references/migration-core-5.0.md).
- 설치 직후 최소 검증: `python3 examples/01_create_and_save.py` → `python3 scripts/text_extract.py examples/out/01_created.hwpx`.
