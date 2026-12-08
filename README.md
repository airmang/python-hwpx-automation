<p align="center">
  <h1 align="center">python-hwpx-automation</h1>
  <p align="center">
    <strong>python-hwpx 엔진 위에서 한/글 문서 일을 자동화하는 응용 패키지 · MCP 서버 · 에이전트 플러그인</strong>
  </p>
  <p align="center">
    <a href="https://pypi.org/project/python-hwpx-automation/"><img src="https://img.shields.io/pypi/v/python-hwpx-automation?color=blue&label=PyPI" alt="PyPI"></a>
    <a href="https://pepy.tech/project/python-hwpx-automation"><img src="https://static.pepy.tech/badge/python-hwpx-automation/month" alt="Downloads"></a>
    <a href="https://pypi.org/project/python-hwpx-automation/"><img src="https://img.shields.io/pypi/pyversions/python-hwpx-automation" alt="Python"></a>
    <a href="https://github.com/airmang/python-hwpx-automation/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/airmang/python-hwpx-automation/tests.yml?branch=main&label=tests" alt="Tests"></a>
    <a href="https://github.com/airmang/python-hwpx-automation/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="License"></a>
  </p>
  <p align="center">
    <a href="#문서-디자인-프리셋">디자인 프리셋</a>
    · <a href="#설치">설치</a>
    · <a href="https://github.com/airmang/python-hwpx-automation/blob/main/docs/use-cases.md">사용 사례</a>
    · <a href="https://github.com/airmang/python-hwpx-automation/blob/main/docs/tool-contract.md">MCP 도구 계약</a>
    · <a href="https://github.com/airmang/python-hwpx-automation/blob/main/docs/hardening_guide_ko.md">하드닝 가이드</a>
    · <a href="https://github.com/airmang/python-hwpx-automation/blob/main/docs/compatibility-6x.md">호환 표면</a>
    · <a href="https://github.com/airmang/python-hwpx-automation/blob/main/CHANGELOG.md">변경 기록</a>
  </p>
</p>

[python-hwpx](https://github.com/airmang/python-hwpx)는 파일에 적힌 대로만 읽고 쓰는 엔진입니다. 정답이 하나로 정해지지
않는 일, 곧 다른 형식으로 바꾸기, 이름표로 양식 칸 찾기, 메일 머지, 보고서 서식, 미리보기, 한컴 렌더는 이 패키지가 맡습니다.
MCP 서버와 Claude Code·Codex 플러그인도 여기 있습니다. 한컴오피스 없이 Windows·macOS·Linux에서 돌아갑니다.

## 문서 디자인 프리셋

**자료는 그대로 두고, 레이아웃·색상·글꼴을 선택하세요.** 추진계획서의 월별 일정과 예산,
결과보고서의 수치 비교와 후속 조치를 편집 가능한 HWPX로 만듭니다.

<p align="center">
  <a href="https://github.com/airmang/python-hwpx-automation/blob/83c9d1fd3c87c1c4da0efd088c6a7063b7795a7c/docs/assets/design-showcase.png"><img src="https://raw.githubusercontent.com/airmang/python-hwpx-automation/83c9d1fd3c87c1c4da0efd088c6a7063b7795a7c/docs/assets/design-showcase.png" width="980" alt="기관형 추진계획서의 개요와 월별 간트·예산, 정책형 결과보고서의 전후 수치 비교를 보여 주는 HWPX 세 쪽"></a>
</p>
<p align="center"><sub>가상 교무문서 표준화 사업의 계획서 1·2쪽과 결과보고서 1쪽. 실제 생성한 HWPX의 rhwp 미리보기이며, 함초롬 글꼴을 Noto CJK로 대체했습니다. 한컴오피스 직접 검증 결과는 아닙니다.</sub></p>

[계획서 HWPX](https://raw.githubusercontent.com/airmang/python-hwpx-automation/83c9d1fd3c87c1c4da0efd088c6a7063b7795a7c/examples/design_showcase/samples/annual_plan.hwpx)
· [결과보고서 HWPX](https://raw.githubusercontent.com/airmang/python-hwpx-automation/83c9d1fd3c87c1c4da0efd088c6a7063b7795a7c/examples/design_showcase/samples/results_report.hwpx)
· [생성 기록](https://github.com/airmang/python-hwpx-automation/blob/83c9d1fd3c87c1c4da0efd088c6a7063b7795a7c/examples/design_showcase/samples/build.json)

> **개발 브랜치 기능:** 새 `design` 옵션은 `feat/report-design-presets` 브랜치에 있으며 아직 공개
> 배포판에는 포함되지 않았습니다. 아래 예제는 이 변경이 포함된 체크아웃을 설치한 환경에서 실행합니다.

| 선택 | 제공 항목 |
|---|---|
| 레이아웃 | 기관 보고서형 `institutional` · 정책·성과 보고서형 `policy` |
| 색상 | 먹색·청색 `ink_blue` · 청록 `teal` · 무채색 `mono` |
| 글꼴 조합 | 함초롬바탕 본문 `hancom_formal` · 함초롬돋움 본문 `hancom_sans` |

<details>
<summary><strong>같은 내용으로 레이아웃·색상·글꼴 비교하기</strong></summary>

**레이아웃 2종** — 같은 내용·색상·글꼴에서 제목 배치와 요지 표현을 바꿉니다.

![같은 요약 원고를 기관 보고서형과 정책·성과 보고서형으로 만든 비교](https://raw.githubusercontent.com/airmang/python-hwpx-automation/83c9d1fd3c87c1c4da0efd088c6a7063b7795a7c/docs/assets/design-baselines.png)

**색상 3종** — 제목, 표, 구분선과 데이터 표현에 같은 색상 규칙을 적용합니다.

![같은 내용에 먹색·청색, 청록, 무채색을 적용한 비교](https://raw.githubusercontent.com/airmang/python-hwpx-automation/83c9d1fd3c87c1c4da0efd088c6a7063b7795a7c/docs/assets/design-palettes.png)

**글꼴 조합 2종** — 바탕 본문과 고딕 본문을 선택하고, 제목·표·수치의 역할을 구분합니다.

![같은 내용에서 함초롬바탕과 함초롬돋움 본문을 비교한 Noto 대체 글꼴 미리보기](https://raw.githubusercontent.com/airmang/python-hwpx-automation/83c9d1fd3c87c1c4da0efd088c6a7063b7795a7c/docs/assets/design-fonts.png)

비교 이미지도 실제 HWPX를 렌더한 결과입니다. 글꼴 파일을 설치하거나 문서에 포함하지 않으며,
여기서는 바탕·돋움 계열을 각각 Noto Serif·Sans CJK KR로 대체했습니다.

</details>

문서 내용과 `design` 선택을 함께 전달합니다. 아래 예제는 별도 입력 파일 없이 실행됩니다.

```python
from hwpx_automation.office.authoring import create_document_from_plan

plan = {
    "schemaVersion": "hwpx.document_plan.v1",
    "title": "2027 업무 추진계획",
    "design": {
        "layout": "institutional",
        "palette": "ink_blue",
        "font_pack": "hancom_formal",
    },
    "blocks": [
        {"type": "summary", "text": "공통 서식과 검토 기준을 정비하고 단계적으로 적용한다."},
        {"type": "heading", "text": "월별 추진 일정"},
        {"type": "gantt", "year": 2027, "rows": [
            {"label": "서식·기준 정비", "start": 1, "end": 4, "checkpoints": [4]},
            {"label": "시범 적용", "start": 5, "end": 6},
            {"label": "전면 적용·점검", "start": 7, "end": 12, "checkpoints": [12]},
        ]},
    ],
}
create_document_from_plan(plan).save("my_plan.hwpx")
```

갤러리의 계획서·결과보고서와 비교 견본을 한 번에 만들 수도 있습니다.

```bash
python examples/design_showcase/build.py --out out/design_showcase
```

[개발 체크아웃 설치·예제 실행](https://github.com/airmang/python-hwpx-automation/blob/83c9d1fd3c87c1c4da0efd088c6a7063b7795a7c/examples/design_showcase/README.md#실행)
· [입력 데이터와 생성 코드](https://github.com/airmang/python-hwpx-automation/blob/83c9d1fd3c87c1c4da0efd088c6a7063b7795a7c/examples/design_showcase/README.md#파일-구성)
· [프리셋·블록 입력 가이드](https://github.com/airmang/python-hwpx-automation/blob/83c9d1fd3c87c1c4da0efd088c6a7063b7795a7c/docs/design-presets.md)

입력 데이터를 바꾸면 간트의 기간, 예산 합계와 실적 막대도 다시 계산합니다. 파일에서 글자와 표를
직접 고칠 수 있으며, 표·도형으로 표현한 그래프는 수치를 고친 뒤 재생성하는 방식입니다.

| | 저장소 | 역할 |
|---|---|---|
| 📦 | [`python-hwpx`](https://github.com/airmang/python-hwpx) | 한/글 문서를 읽고·고치고·만드는 엔진 |
| 🔌 | [`python-hwpx-automation`](https://github.com/airmang/python-hwpx-automation) | 변환·양식 채움·메일 머지·미리보기·보고서 서식, `hwpx` CLI, MCP 서버, Claude Code·Codex 플러그인 (이 저장소) |
| 🏫 | [`hwpx-school`](https://github.com/airmang/hwpx-school) | 학교 문서(지필평가 원안지·학습지·수행평가 문제지·보고서)를 학교 서식 그대로 만드는 도구 |

## 설치

쓰는 방식에 따라 고르세요.

| 쓰는 방식 | 설치 |
|---|---|
| Claude Code·Codex 같은 에이전트 | 아래 [플러그인](#에이전트에서-쓰기-claude-codecodex). pip 설치는 필요 없습니다 |
| claude.ai·ChatGPT 웹 채팅, Antigravity | 아래 [웹 채팅과 Antigravity](#웹-채팅과-antigravity) |
| 파이썬 코드 | `pip install -U python-hwpx-automation` (python-hwpx 7.0도 함께 설치됩니다) |
| 그 밖의 MCP 클라이언트 | `pip install -U "python-hwpx-automation[mcp]"` 후 [MCP 서버](#mcp-서버)로 등록 |

### 에이전트에서 쓰기 (Claude Code·Codex)

이 저장소 주소 하나로 플러그인을 설치합니다. 플러그인이 python-hwpx와 이 패키지를 검증한 판으로 설치하고,
MCP 도구와 작업 안내(스킬)를 함께 붙입니다. 미리 [uv](https://docs.astral.sh/uv/getting-started/installation/)가
설치되어 있어야 합니다.

```bash
# Claude Code
claude plugin marketplace add airmang/python-hwpx-automation
claude plugin install hwpx-plugin@hwpx

# Codex
codex plugin marketplace add airmang/python-hwpx-automation
codex plugin add hwpx-plugin@hwpx
```

에이전트에게 "https://github.com/airmang/python-hwpx-automation 플러그인을 설치해 줘"라고 부탁해도 됩니다.
플러그인은 새 세션부터 쓰입니다. 예전 주소 `airmang/hwpx-plugins`로 설치한 플러그인도 같은 번들을 받으므로
그대로 업데이트됩니다.

### 웹 채팅과 Antigravity

- **claude.ai**: 플러그인 → 추가 → 마켓플레이스 추가 → 저장소에서 추가에 `airmang/python-hwpx-automation`을 넣고
  hwpx-plugin을 추가합니다. 웹 채팅에서는 MCP 서버 대신 플러그인에 함께 든 엔진으로 문서를 다룹니다.
- **ChatGPT**: [ChatGPT 플러그인 Release](https://github.com/airmang/hwpx-plugins/releases?q=chatgpt-plugin)에서
  가장 새 ZIP을 받아 Plugins → Upload plugin으로 올립니다. 압축은 풀지 않습니다.
- **Antigravity**(Gemini CLI의 후속):

  ```bash
  agy plugin install https://github.com/airmang/python-hwpx-automation/tree/plugins-dist/claude/hwpx-plugin
  ```

## 파이썬에서 쓰기

기존 `from_markdown()`으로 Markdown 원고를 보고서 서식의 한/글 문서로 만듭니다.
아래 그림은 이 API로 생성한 문서입니다.

<p align="center">
  <img src="https://raw.githubusercontent.com/airmang/python-hwpx/main/docs/assets/hancom-7.0-report.png" width="600" alt="Markdown 보고서 서식으로 만든 2026년 디지털 교육 운영 계획을 한컴오피스가 그린 쪽">
</p>
<p align="center"><sub><code>from_markdown(md, style="report")</code>로 만든 보고서. 한컴오피스 12.30.0이 그린 쪽입니다.</sub></p>

```python
from hwpx_automation.markdown import from_markdown

md = """\
# 2026년 운영 계획

## 추진 배경

- 학생 1인 1기기 보급 완료
  - 교사 연수 수요 증가

## 추진 일정

| 구분 | 기간 |
|---|---|
| 1단계 | 3월 ~ 6월 |
"""
doc = from_markdown(md, style="report", byline="2026. 3.  교육과정부")
doc.save("운영계획.hwpx")
```

python-hwpx 7.0에서 이 패키지로 옮겨 온 기능은 아래에 있습니다. 인자와 결과는 python-hwpx 6.x와 같습니다.

| 하는 일 | 모듈 |
|---|---|
| Markdown으로 문서 만들기, Markdown·HTML로 내보내기 | `hwpx_automation.markdown` |
| 이름표로 양식 칸 찾아 채우기, 글자로 적힌 선택 칸 | `hwpx_automation.forms` |
| 메일 머지 | `hwpx_automation.mail_merge` |
| 미리보기(HTML·PNG), 수식 그림 | `hwpx_automation.preview` |
| 서식 규칙 검사(명령 `hwpx-check-format`) | `hwpx_automation.format_rules` |
| 다른 형식 가져오기, LangChain·LlamaIndex | `hwpx_automation.ingest`, `hwpx_automation.integrations` |
| 표 정리·보고서 수치, 공문 표기·개인정보 검사 | `hwpx_automation.office.utilities`, `hwpx_automation.office.compliance` |

명령줄에서는 `hwpx help`(또는 `python -m hwpx_automation --help`)로 시작합니다.

## MCP 서버

```bash
pip install -U "python-hwpx-automation[mcp]"
hwpx-automation-mcp
```

MCP 클라이언트 설정 파일에 아래 블록 하나면 `hwpx` 서버를 잡습니다. Claude Desktop은 `claude_desktop_config.json`,
VS Code는 `.vscode/mcp.json`(키가 `mcpServers` 대신 `servers`), Gemini CLI는 `~/.gemini/settings.json`,
Cursor·Windsurf는 각 에디터의 MCP 설정 파일입니다.

```json
{
  "mcpServers": {
    "hwpx": {
      "command": "uvx",
      "args": [
        "--from",
        "python-hwpx-automation[mcp]==8.0.2",
        "hwpx-automation-mcp"
      ],
      "env": {
        "HWPX_AUTOMATION_WORKSPACE_ROOTS": "[\"~/Documents\"]"
      }
    }
  }
}
```

`HWPX_AUTOMATION_WORKSPACE_ROOTS`에는 문서가 있는 폴더(절대 경로나 `~`)를 적으세요. Windows는 `"[\"C:\\\\hwpx\"]"`처럼
씁니다. 비워 두면 GUI 클라이언트가 서버를 시스템 폴더에서 띄우는 바람에 모든 문서 경로가 막히므로, 처음부터 적어 두기를
권합니다. 나머지 설정은 [환경 변수](#환경-변수)에 있습니다.

> PDF·DOCX·XLSX·HTML·TXT 같은 다른 형식을 `document_to_markdown`으로 읽으려면 `pip install "python-hwpx-automation[ingest]"`로
> MarkItDown 어댑터를 함께 설치합니다. 요구 사항: Python 3.10 이상, python-hwpx 7.0 이상.

예전 `hwpx-mcp-server` 배포판·import·명령·설정 키도 그대로 동작합니다. 전체 목록과 유지 규칙은
[호환 표면](https://github.com/airmang/python-hwpx-automation/blob/main/docs/compatibility-6x.md)에 있습니다.

### 작은 로컬 모델용 프로필

Ollama·Open WebUI의 27B급 모델처럼 도구가 많으면 길을 잃는 환경에서는
`hwpx-automation-mcp --profile minimal`(또는 `HWPX_AUTOMATION_PROFILE=minimal`)로
굵은 도구 여섯 개만 띄웁니다: `read_outline`(id 붙은 짧은 목록) →
`apply_text_changes`(`{id: 새 글}`, 서식 유지 — 서식이 섞인 곳을 가로질러 첫 서식으로 다시 쓴 id는
`rewritten`, 칸 넘침은 `overflow`, 볼 것이 있으면 `reviewRequired`), `replace_text`,
`stage_text` → `create_from_markdown`, `validate_document`. 긴 본문은 도구 인수에
한 번에 싣지 않고 `stage_text`로 1,000자 안팎씩 나눠 보낸 뒤 `draft_id`로 넘깁니다.
`create_from_markdown`의 `byline`(200자까지)은 제목 아래 오른쪽에 쓰는 부서·날짜 줄입니다.
수정 도구의 결과에는 문서 본문을 싣지 않고(건수와 id만), 수정본은 기본으로 `<이름>.edited.hwpx`에
저장합니다. `read_outline`은 문단·표 칸마다 앞 200자까지 원문을 싣습니다(개인정보를 가리지 않습니다) —
문단이 짧은 문서는 본문 전체가 결과에 실립니다.

## 한컴으로 PDF 렌더하기

한컴(macOS 한컴오피스 한글 또는 Windows 한글 COM)이 있는 컴퓨터에서 문서 하나를
PDF와 쪽 PNG로 렌더합니다. 별도 환경에서 실행하므로 호출하는 쪽의 python-hwpx
고정 버전을 건드리지 않습니다.

```bash
uvx --from "python-hwpx-automation[oracle]==8.0.2" \
  hwpx render-pdf in.hwpx out.pdf --png out/page --json
```

JSON 결과·종료 코드·플랫폼 요구 사항: [render-pdf](https://github.com/airmang/python-hwpx-automation/blob/main/docs/render-pdf.md)

## MCP 도구

기본 모드에서 다수의 HWPX 도구를 제공하며, 고급 모드(`HWPX_AUTOMATION_ADVANCED=1`)에서 점검·검증용 도구가 추가됩니다.

- **읽기·탐색** — `get_document_info`, `get_document_map`(아웃라인·표 지도·앵커를 한 호출로), `find_text` (저장하지 않음)
- **검색·치환·편집** — `search_and_replace`, `apply_document_commands`(이종 편집 원자 적용·dry-run·롤백·멱등키), `add_tracked_edit`(변경 추적)
- **표·양식 채움** — `analyze_form_fill` → `apply_form_fill` → `verify_form_fill` 바이트 보존 트랜잭션, `table_compute`(합계·소계)
- **문서 생성·공문** — 선언형 `create_document_from_plan`, `inspect_official_document_style`(행정 규정 lint), `mail_merge`
- **서식·그림·생성기** — `set_paragraph_format`·`set_page_setup`, `insert_picture`, 사진대지·명패·조직도
- **프리뷰·추출·복구·진단** — `render_preview`(HTML/PNG 자기검증), `hwpx_to_markdown`, `repair_hwpx`, `mcp_server_health`

자세한 내용: [사용 사례](https://github.com/airmang/python-hwpx-automation/blob/main/docs/use-cases.md) · [스킬 우선 워크플로](https://github.com/airmang/python-hwpx-automation/blob/main/docs/skill-first-workflows.md)

## 안전하게 쓰는 법

처음부터 모든 도구를 외울 필요는 없습니다. 기존 문서 수정은 [조회·대상 확정·보존 저장·검증 안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/existing-edit-navigation.md)를,
새 문서는 document-plan을 먼저 봅니다. 보통 이렇게 흘러갑니다.

1. **읽기** — `get_document_info` → `get_document_outline`/`get_document_text` → `find_text`, `get_table_map`으로 필요한 부분만 파악합니다. (저장하지 않음)
2. **안전 수정** — `copy_document`로 사본을 만들고, 가장 작은 변경(`search_and_replace`, `set_table_cell_text`, `apply_document_commands`)을 적용한 뒤 다시 읽어 확인하고, 검토가 끝난 사본을 전달합니다.

핵심은 **copy first · smallest edit · re-read after edits**입니다. 수정 도구는
호출 즉시 저장되므로 검토용 작업은 반드시 사본에서 하세요.

모델은 operation/plan만 보내고 raw XML을 직접 편집하지 않습니다. 일반 저장
경로는 python-hwpx의 단일 `SavePipeline` 게이트를 통과해 무결성·XML·OPC/ID·
열림안전(한/글이 거부한다고 알려진 꼴을 파일에서 찾는 정적 검사이며, 한/글로 열어 보지는
않습니다)을 검사하고, 게이트가 실패하면 아무것도 쓰지 않습니다. capability
handshake는 core/automation/plugin 버전+해시 skew를 fail-closed로 차단합니다.
보안 상세: [하드닝 가이드](https://github.com/airmang/python-hwpx-automation/blob/main/docs/hardening_guide_ko.md) · 옛 이름과의 호환
식별자: [호환 표면](https://github.com/airmang/python-hwpx-automation/blob/main/docs/compatibility-6x.md)

> **위치 계약** — `paragraph_index`는 본문 직속 문단의 0-based 인덱스입니다. 표 안 문단은 여기 섞지 않고
> `{"kind":"table_cell_paragraph","table_index":0,"row":0,"col":1,"cell_paragraph_index":0}` 같은 `location`
> 객체로 지정하며, `find_text`가 반환한 값을 그대로 넘길 수 있습니다. `get_table_map`은 기본(`detail="compact"`)으로
> 실제 칸만 한 번씩 싣고(병합은 `row_span`/`col_span`) 위치는 응답의 `cell_paragraph_location` 틀에 `table_index`·`row`·`col`을
> 넣어 만듭니다. 칸마다 `location`이 든 이전 형태는 `detail="full"`로 받습니다.

## 환경 변수

| 변수 | 설명 | 기본값 |
|---|---|---|
| `HWPX_AUTOMATION_WORKSPACE_ROOTS` | 허용할 workspace 절대경로의 JSON 배열(복수 root 지원). 상대경로는 첫 root 기준 | unset → 프로세스 cwd. degenerate cwd는 `WORKSPACE_ROOT_INVALID`로 거부 |
| `HWPX_AUTOMATION_MAX_CHARS` | 텍스트 반환 도구 기본 최대 길이 | `10000` |
| `HWPX_AUTOMATION_AUTOBACKUP` | `1`이면 저장 전 `.bak` 백업 생성 | `1` |
| `HWPX_AUTOMATION_ADVANCED` | `1`이면 고급 도구 활성화 | `0` |
| `HWPX_AUTOMATION_PROFILE` | `minimal`이면 작은 로컬 모델용 도구 6개만 제공(`--profile`과 같음) | `full` |
| `HWPX_AUTOMATION_MAIL_MERGE_MAX_DATA_BYTES` / `_MAX_ROWS` / `_MAX_OUTPUT_BYTES` | 메일 머지 데이터 파일 크기, 행 수, 한 번에 만드는 결과 문서 합계 상한 | `20971520` / `10000` / `536870912` |
| `HWPX_AUTOMATION_FETCH_TIMEOUT_SECONDS` | URL 기반 HWPX fetch timeout | `20.0` |
| `HWPX_AUTOMATION_ALLOW_PRIVATE_NETWORK` | `1`이면 신뢰된 사설/루프백 HTTPS 대상 허용. 링크로컬·metadata·예약 주소는 계속 차단 | `0` |
| `HWPX_AUTOMATION_QUALITY` | 전역 기본 저장 게이트 정책(`transparent`/`strict`). 도구별 `quality`가 우선 | `transparent` |
| `HWPX_AUTOMATION_REQUIRE_CAPABILITY` | `0`이면 capability skew fail-closed를 끔(진단/전문가용) | `1` |
| `HWPX_AUTOMATION_WORKFLOW_STORE` | durable workflow SQLite 경로. 기존 `HWPX_WORKFLOW_STORE`보다 우선 | 기존 6.x 상태 경로 |
| `LOG_LEVEL` | 로그 레벨 | `INFO` |

동일 suffix의 기존 `HWPX_MCP_*` 키는 fallback으로 유지되며, 두 키가
함께 있으면 `HWPX_AUTOMATION_*`이 우선합니다. render·workflow·oracle·plugin
연동용 보존 키 전체 목록과 workflow DB 경로 규칙은
[호환 표면](https://github.com/airmang/python-hwpx-automation/blob/main/docs/compatibility-6x.md)에 있습니다.

경로는 기본적으로 workspace 밖 traversal과 symlink escape를 거부하고, URL 입력은 HTTPS·공개 IP만
허용합니다. 원자 rename을 제공하지 않는 호스트의 동시성 주의사항은 [하드닝 가이드](https://github.com/airmang/python-hwpx-automation/blob/main/docs/hardening_guide_ko.md)를 보세요.

## 릴리스 상태

<!-- release-state: release-approved -->
> [!NOTE]
> 발행이 승인된 8.2.0 후보 (release-approved; 원격 발행 대기): `python-hwpx 7.2.1 → python-hwpx-automation 8.2.0 → hwpx-plugin 8.2.0` (`4e596c1766fce332`). 이 좌표는 `src/hwpx_automation/identity.json`의 `releaseState.candidate`와 같아야 합니다(`tests/test_audit_identity_docs.py`). 도구 계약 변경은 `docs/tool-contract-delta-8.1.0.json`에 있습니다.
> 공개 트레인: `python-hwpx 7.0.3 → python-hwpx-automation 8.0.2 → hwpx-plugin 8.0.2` (`c895883d5f4350ae`). 출력 의미 변화는 `docs/tool-contract-delta-8.0.2.json`에 있습니다.
> [발행·설치 영수증](https://github.com/airmang/python-hwpx-automation/blob/main/docs/releases/2026-11-29-layout-preview.md)
> 공개 좌표는 core·automation PyPI와 plugin GitHub
> Release·marketplace·실제 marketplace 설치 관찰 후에만 승격합니다.
> [릴리스 runbook](https://github.com/airmang/python-hwpx-automation/blob/main/docs/release-runbook.md)

## 기여하기

[good first issue](https://github.com/airmang/python-hwpx-automation/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) ·
[마일스톤](https://github.com/airmang/python-hwpx-automation/milestones) ·
[Discussions](https://github.com/airmang/python-hwpx-automation/discussions) ·
[CONTRIBUTING](https://github.com/airmang/python-hwpx-automation/blob/main/CONTRIBUTING.md) ·
[CHANGELOG](https://github.com/airmang/python-hwpx-automation/blob/main/CHANGELOG.md)

```bash
python -m pip install -e ".[test]"   # 테스트 의존성
python -m pytest -q                   # 전체 테스트
python scripts/run_conformance.py run \
  --tier structural --check tests/conformance/golden/structural.json
```

## 감사의 말

코어 라이브러리 [python-hwpx](https://github.com/airmang/python-hwpx) 위에서 동작하며, 아래 공개 표준·프로젝트에 빚지고 있습니다.

- **[OWPML — 개방형 워드프로세서 마크업 언어 (KS X 6101)](https://www.kssn.net/search/stddetail.do?itemNo=K001010119985)** — HWPX가 기반하는 한국 산업 표준
- **[hancom-io/hwpx-owpml-model](https://github.com/hancom-io/hwpx-owpml-model)** — OWPML 요소 구조 참조 모델 · **[neolord0/hwpxlib](https://github.com/neolord0/hwpxlib)** — 오라클 샘플 코퍼스
- **[edwardkim/rhwp](https://github.com/edwardkim/rhwp)** — 멱등성·검증 게이트 설계 영감

## License · Maintainer

Apache-2.0 ([LICENSE](https://github.com/airmang/python-hwpx-automation/blob/main/LICENSE) · [NOTICE](https://github.com/airmang/python-hwpx-automation/blob/main/NOTICE)) — **Kohkyuhyun** [@airmang](https://github.com/airmang) · [kokyuhyun@hotmail.com](mailto:kokyuhyun@hotmail.com)
