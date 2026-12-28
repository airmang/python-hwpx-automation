<p align="center">
  <h1 align="center">python-hwpx-automation</h1>
  <p align="center">
    <strong>한컴오피스 없이 끝내는 한/글 문서 자동화 — Python · CLI · MCP · AI 플러그인</strong><br>
    받은 양식은 서식 그대로 채우고, 데이터로 보고서를 만들고, Claude·Codex·ChatGPT에 바로 연결합니다.
  </p>
  <p align="center">
    <a href="https://pypi.org/project/python-hwpx-automation/"><img src="https://img.shields.io/pypi/v/python-hwpx-automation?color=blue&label=PyPI" alt="PyPI"></a>
    <a href="https://pepy.tech/project/python-hwpx-automation"><img src="https://static.pepy.tech/badge/python-hwpx-automation/month" alt="Downloads"></a>
    <a href="https://pypi.org/project/python-hwpx-automation/"><img src="https://img.shields.io/pypi/pyversions/python-hwpx-automation" alt="Python"></a>
    <a href="https://github.com/airmang/python-hwpx-automation/actions/workflows/tests.yml"><img src="https://img.shields.io/github/actions/workflow/status/airmang/python-hwpx-automation/tests.yml?branch=main&label=tests" alt="Tests"></a>
    <a href="https://github.com/airmang/python-hwpx-automation/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="License"></a>
  </p>
  <p align="center">
    <a href="#1-받은-양식-서식은-건드리지-않고-값만-채우기">양식 채우기</a>
    · <a href="#2-markdown--json-스펙으로-hwpx-자동-생성">문서 자동 생성</a>
    · <a href="#3-claude-codex-chatgpt에게-한글-업무-맡기기">AI 에이전트</a>
    · <a href="#설치">설치</a>
    · <a href="https://github.com/airmang/python-hwpx-automation/blob/main/docs/use-cases.md">사용 사례</a>
    · <a href="https://github.com/airmang/python-hwpx-automation/blob/main/docs/tool-contract.md">MCP 도구 계약</a>
    · <a href="https://github.com/airmang/python-hwpx-automation/blob/main/CHANGELOG.md">변경 기록</a>
  </p>
</p>

<p align="center">
  <a href="https://github.com/airmang/python-hwpx-automation/blob/main/docs/assets/basic-documents.png"><img src="https://raw.githubusercontent.com/airmang/python-hwpx-automation/main/docs/assets/basic-documents.png" width="980" alt="기본 양식 여섯 가지(운영 계획서, 결과 보고서, 회의록, 신청서, 행사 안내문, 1쪽 요약 보고)를 기본형, 디자인형, 공공기관형 세 모습으로 만들어 한컴오피스 한글이 그린 화면"></a>
</p>
<p align="center"><sub>내용만 적으면 나오는 <b>기본 양식 6종, 세 가지 모습</b>입니다. <b>한컴오피스 한글 2024(Windows)</b>로 렌더한 결과이며, 기관·행사·수치는 가상 예시입니다. <a href="#기본-양식-6종--모습만-고르면-완성">쓰는 법</a></sub></p>

## 지금 바로 자동화할 수 있는 세 가지

### 1. 받은 양식, 서식은 건드리지 않고 값만 채우기

교육청·기관이 보낸 신청서나 계획서 양식은 레이아웃이 조금만 틀어져도 다시 손봐야 합니다.
원본 서식은 그대로 두고 비어 있는 칸에만 값을 넣습니다.

- **이름표로 칸 찾기** — 표 좌표를 셀 필요 없이 `"성명"`, `"소속"` 같은 이름표 옆 빈 칸을 찾아 채웁니다.
- **원본 구조 보존 및 사후 검증** — `.hwpx` 양식은 채운 칸 외의 서식과 본문 구조를 그대로 유지하고, 저장 뒤 허용된 변경 범위(채운 칸과 `content.hpf` 저장 일시 등)만 바뀌었는지 검증합니다(`analyze_form_fill` → `apply_form_fill` → `verify_form_fill`).
- **`.hwp` 입력과 대량 발송** — 구버전 `.hwp`도 python-hwpx로 표·서식까지 읽어 `.hwpx`로 옮길 수 있고, CSV·Excel 명단 한 줄마다 상장·수료증·안내문을 한 장씩 만드는 메일 머지도 지원합니다.

### 2. Markdown · JSON 스펙으로 HWPX 자동 생성

초안은 Markdown으로, 일정·예산·실적은 JSON 스펙(`document_plan.v1`)으로 넘기면 python-hwpx 네이티브 표·도형으로 컴파일된 HWPX가 만들어집니다. 결과 파일을 한/글에서 열어 텍스트와 셀을 그대로 수정할 수 있습니다.

- **입력 데이터 기반 자동 계산** — 일정 기간, 예산 합계·집행률·잔액, 전후 비교 막대 길이를 데이터에서 계산해 채웁니다.
- **`design` 스펙 옵션** — 레이아웃(`standard`·`brief`), 색상(`ink_blue`·`teal`·`mono`), 본문 서체(`hancom_serif`·`hancom_sans`)를 옵션 객체 하나로 지정합니다.

<p align="center">
  <a href="https://github.com/airmang/python-hwpx-automation/blob/main/docs/assets/design-showcase.png"><img src="https://raw.githubusercontent.com/airmang/python-hwpx-automation/main/docs/assets/design-showcase.png" width="980" alt="JSON 스펙(document_plan.v1)으로 생성한 추진계획서 1·2쪽과 결과보고서 1쪽을 한컴오피스 한글이 그린 화면. 요약 박스, 지표, 업무 단계, 12개월 간트, 예산표, 전후 비교 막대가 보인다"></a>
</p>
<p align="center"><sub>JSON 스펙(<code>document_plan.v1</code>)으로 생성한 HWPX를 <b>한컴오피스 한글 12.30.0(macOS)</b>으로 렌더한 결과입니다. 문서에 지정한 함초롬바탕·함초롬돋움 그대로이며, 기관·수치는 가상 예시입니다.</sub></p>

용도에 따라 세 가지 방식을 고르세요.

| 이런 상황이라면 | 쓰는 API |
|---|---|
| 회의록·신청서·안내문처럼 자주 쓰는 문서를 내용만 적어 바로 만들고 싶다 | `create_basic_document("회의록", content)` |
| 이미 쓴 Markdown 원고를 보고서 서식의 한/글 문서로 변환하고 싶다 | `from_markdown(md, style="report")` |
| 일정·예산·실적 JSON 데이터를 간트·예산표·비교 도표가 든 HWPX로 빌드하고 싶다 | `create_document_from_plan(plan)` + `design` |

#### 기본 양식 6종 — 모습만 고르면 완성

운영 계획서, 결과 보고서, 회의록, 신청서, 행사 안내문, 1쪽 요약 보고를 만듭니다. 같은 내용으로 세 모습을 모두 만들 수 있습니다.

| 모습 | 어울리는 곳 |
|---|---|
| **기본형** `standard` | 회사, 동아리, 개인 누구나 쓰는 깔끔한 문서 |
| **디자인형** `design` | 홍보와 발표에 쓰는 세련된 편집 디자인 |
| **공공기관형** `public` | 관공서와 학교에서 결재받거나 제출하는 문서 |

AI 플러그인을 쓰면 "오늘 회의 메모로 회의록 만들어 줘"라고 부탁하면 됩니다. 모습을 말하지 않았으면 만들기 전에 한 번 묻습니다.
명령으로는 이렇게 만듭니다.

```bash
hwpx basic-document frame 회의록 > content.json    # 빈 내용 틀. <…>를 채웁니다
hwpx basic-document create 회의록 --content content.json --look design --out 회의록.hwpx
```

완성 예시, 색 고르기, Python 사용법은 [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/basic-documents.md)에 있습니다.

### 3. Claude · Codex · ChatGPT에게 한/글 업무 맡기기

Claude Code·Codex는 명령 두 줄, claude.ai·ChatGPT는 플러그인 추가 한 번이면 끝납니다.
에이전트는 원본 대신 사본에서 작업하고, raw XML을 직접 만지는 대신 검증된 MCP 도구만 호출하며, 저장할 때마다 python-hwpx의 안전 게이트를 통과합니다.
설치 방법과 바로 시켜 볼 요청 예시는 [아래](#설치)에 있습니다.

### 8.3.2에서 새로 생긴 기능

- **양식 템플릿** — 한/글 양식에 `{{이름}}`, `{{학생.점수}}`처럼 적어 두면 dict·JSON·pandas 데이터로 채웁니다. 표 줄 반복, 값 서식, 조건, 문단 구간 반복까지 됩니다. 명령은 `hwpx render-template` ([안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/template.md)).
- **다 만든 문서 점검** — 파일은 바꾸지 않고 읽기만 합니다.
  - 쪽 맞춤: 정한 쪽 수를 넘는지, 마지막 쪽에 몇 줄만 넘어갔는지, 표·그림이 쪽 경계에서 잘리는지, 쪽 끝에 제목만 남는지 알립니다. 한/글이 닿으면 실제 렌더로 쪽 수를 잽니다(`hwpx check-page-fit`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/page-fit.md)). 넘친 문서는 허용한 줄 간격 한도 안에서 줄인 후보를 비교해 새 사본으로 씁니다(`hwpx fit-new-document`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/page-fit-candidates.md)).
  - 숫자 검산: 표의 합계·소계·`계`와 "20명 중 15명(75%)" 같은 비율을 다시 계산합니다(`hwpx check-numbers`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/number-check.md)).
  - 문구 점검: 확정 문구가 그대로인지, 같은 말을 섞어 썼는지 위치와 함께 알립니다(`hwpx check-wording`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/wording-check.md)).
  - 인쇄 점검: 흐리거나 작은 글, 흑백에서 구별 안 되는 채우기, 해상도가 낮거나 비율이 틀어진 그림을 찾습니다(`hwpx check-print`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/print-check.md)).
  - 사진 위치 정보: 개인정보 검사(`scan_personal_info`)가 문서에 넣은 사진에 GPS 위치 태그가 남았는지도 알립니다.
- **디자인 보고서 블록 추가** — `design` 스펙에 사진 한 장(`image`)과 사진 묶음(`image_grid`, 캡션 포함), 2×2 행렬(`matrix`)·SWOT(`swot`)이 더해졌고, 표 열 너비를 내용에 맞추는 `"widths_mm": "auto"`가 생겼습니다([블록 입력 가이드](https://github.com/airmang/python-hwpx-automation/blob/main/docs/design-presets.md)).
- **로컬 모델로 초안 쓰기** — 내 컴퓨터의 Ollama·OpenAI 호환 서버에 있는 작은 모델로 메모에서 값을 뽑아 양식을 채우고, 검토한 뒤 새 사본으로만 저장합니다(`LocalTask`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/local-task.md)).
- **새 버전 안내** — MCP 서버가 시작할 때 설치된 버전이 뒤처졌으면 알려 줍니다. 설정 예시는 `@latest`를 씁니다([새 버전 안내](#새-버전-안내)).

### 표준 엔진 위에 서 있습니다

[python-hwpx](https://github.com/airmang/python-hwpx)가 HWPX 공개 표준(OWPML, KS X 6101)에 맞춰 문서를 읽고 쓰는 엔진이라면,
이 패키지는 그 위에서 실무 자동화(양식 채우기·메일 머지·보고서 생성·미리보기·한컴 렌더)와 AI 에이전트 연동을 맡습니다.
한컴오피스 없이 Windows·macOS·Linux에서 돌아갑니다.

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
| claude.ai·ChatGPT·Gemini Canvas 웹 채팅, Antigravity | 아래 [웹 채팅과 Antigravity](#웹-채팅과-antigravity) |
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

**엔진은 늘 최신입니다.** 플러그인은 시작할 때 python-hwpx와 이 패키지를 같은 메이저 안의 최신으로 쓰고, 하루에 한 번
뒤에서 새 버전을 받아 둡니다. 따로 올릴 필요가 없습니다. 작업 안내(스킬)는 플러그인을 갱신해야 새로 받습니다.
`claude plugin marketplace update hwpx && claude plugin update hwpx-plugin@hwpx`(Claude Code. `/plugin` → Marketplaces →
`hwpx`에서 자동 업데이트를 켜 두면 이것도 필요 없습니다) 또는 `codex plugin marketplace upgrade`(Codex)입니다.
8.3.2 이전에 설치한 Claude Code 플러그인은 엔진이 설치한 날의 버전에 잠겨 있으므로 이 명령을 한 번 실행해야 합니다.

### 웹 채팅과 Antigravity

- **claude.ai**: 플러그인 → 추가 → 마켓플레이스 추가 → 저장소에서 추가에 `airmang/python-hwpx-automation`을 넣고
  hwpx-plugin을 추가합니다. 웹 채팅에서는 MCP 서버 대신 플러그인에 함께 든 엔진으로 문서를 다룹니다.
- **ChatGPT**: [ChatGPT 플러그인 Release](https://github.com/airmang/hwpx-plugins/releases?q=chatgpt-plugin)에서
  가장 새 ZIP을 받아 Plugins → Upload plugin으로 올립니다. 압축은 풀지 않습니다.
- **Gemini Canvas · 브라우저([hwpx-web](https://github.com/airmang/hwpx-web))**: 학교 PC나 교육청 Google 계정처럼 프로그램을 설치할 수 없는 환경에서 브라우저 안(Pyodide)으로 이 패키지를 바로 실행합니다. [학교 문서 도우미 사용 안내](https://airmang.github.io/hwpx-web/landing/)에서 시작 문구만 복사해 Gemini Canvas에 붙여 넣거나, [브라우저 놀이터](https://hwpx-playground.pages.dev/)에서 로그인 없이 체험할 수 있습니다.
- **Antigravity**(Gemini CLI의 후속):

  ```bash
  agy plugin install https://github.com/airmang/python-hwpx-automation/tree/plugins-dist/claude/hwpx-plugin
  ```

  Antigravity CLI에는 플러그인 갱신 명령이 없습니다. 엔진은 플러그인이 스스로 최신으로 받지만, 작업 안내(스킬)를
  새로 받으려면 같은 명령으로 다시 설치합니다.

### 설치하고 바로 시켜 보기

새 세션을 열고 파일을 올리거나 경로를 알려 준 뒤, 아래처럼 평소 말로 부탁하면 됩니다. 수정 작업은 사본에서 진행해 원본은 그대로 남습니다.

- **양식 채우기** — `"신청서양식.hwpx에 아래 내용을 채워 줘. 표 모양과 글꼴은 그대로 두고, 빈 칸이 남았는지도 확인해 줘. (성명 김하늘 / 소속 교육연구부 / 연락처 010-0000-0000 / 신청일 2027. 3. 4.)"`
- **회의록 → 공문 보고서** — `"회의메모.md를 공문 보고서 모양의 한/글 문서로 만들어 줘. 제목 아래 오른쪽에 '2027. 3. 교육연구부'를 넣어 줘."`
- **추진계획서 + 예산 합계** — `"아래 내용으로 2027 업무 추진계획서를 만들어 줘. 추진 일정 표와 예산 표를 넣고, 예산 표 맨 아래 합계 행을 계산해 줘. (1~4월 서식 정비, 5~6월 시범 적용, 7~12월 전면 적용 / 설계 300만, 도구 360만, 회의 240만 원)"`
- **발송 전 개인정보·공문 점검** — `"가정통신문.hwpx에서 주민등록번호·전화번호 같은 개인정보와 공문 표기(항목 기호, '끝.' 표시)에 문제가 있는 곳만 짚어 줘. 파일은 고치지 마."`
- **명단으로 상장 대량 생성** — `"수상자명단.xlsx 한 줄마다 상장양식.hwpx로 상장을 한 장씩 만들어 줘. 먼저 세 사람만 만들어서 보여 줘."`
- **전년도 문서와 비교** — `"작년_계획서.hwpx와 올해_계획서.hwpx에서 바뀐 곳을 표로 정리해 줘."`

## 파이썬에서 쓰기

**데이터로 계획서 만들기.** 내용과 `design` 선택을 함께 넘깁니다. 별도 입력 파일 없이 실행됩니다.

```python
from hwpx_automation.office.authoring import create_document_from_plan

plan = {
    "schemaVersion": "hwpx.document_plan.v1",
    "title": "2027 업무 추진계획",
    "design": {
        "layout": "standard",
        "palette": "ink_blue",
        "font_pack": "hancom_serif",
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

맨 위 그림의 계획서·결과보고서는 [입력 데이터](https://github.com/airmang/python-hwpx-automation/tree/main/examples/design_showcase)로
직접 만들어 볼 수 있습니다([계획서 HWPX](https://raw.githubusercontent.com/airmang/python-hwpx-automation/main/examples/design_showcase/samples/annual_plan.hwpx)
· [결과보고서 HWPX](https://raw.githubusercontent.com/airmang/python-hwpx-automation/main/examples/design_showcase/samples/results_report.hwpx)
· [블록 입력 가이드](https://github.com/airmang/python-hwpx-automation/blob/main/docs/design-presets.md)).

```bash
python examples/design_showcase/build.py --out out/design_showcase
```

<details>
<summary><strong><code>design</code> 옵션별 렌더 출력 비교 (<code>layout</code> · <code>palette</code> · <code>font_pack</code>)</strong></summary>

<br>

같은 JSON 입력에서 `layout`만 바꾸면 제목 정렬과 요약 영역 배치가 달라집니다(`standard`: 중앙 제목·박스 요약 · `brief`: 좌측 제목·열린 요약).

![같은 입력에서 layout 옵션을 standard와 brief로 바꾸어 한컴오피스 한글로 렌더한 비교](https://raw.githubusercontent.com/airmang/python-hwpx-automation/main/docs/assets/design-baselines.png)

`palette`는 제목, 표, 구분선, 일정과 도형 색상을 한 번에 전환합니다(`ink_blue` · `teal` · `mono`).

![같은 입력에 palette 옵션 ink_blue, teal, mono를 적용해 한컴오피스 한글로 렌더한 비교](https://raw.githubusercontent.com/airmang/python-hwpx-automation/main/docs/assets/design-palettes.png)

`font_pack`은 본문 서체를 고릅니다(`hancom_serif`: 함초롬바탕 본문 · `hancom_sans`: 함초롬돋움 본문).

![같은 입력에서 font_pack 옵션 hancom_serif와 hancom_sans를 한컴오피스 한글로 렌더한 비교](https://raw.githubusercontent.com/airmang/python-hwpx-automation/main/docs/assets/design-fonts.png)

알아 둘 점:

- 표·도형으로 그린 간트와 막대는 입력 데이터로 계산합니다. 문서에서 숫자만 고치면 그림은 따라 바뀌지 않으니, 입력을 고쳐 다시 생성하세요.
- `font_pack`은 문서에 글꼴 이름을 기록할 뿐 글꼴 파일을 포함하지 않습니다. 함초롬 글꼴이 없는 환경에서는 줄바꿈과 쪽 나눔이 달라질 수 있습니다.
- 갤러리의 렌더 환경과 파일별 해시는 [갤러리 생성 기록](https://github.com/airmang/python-hwpx-automation/blob/main/docs/assets/design-provenance.json)에 있습니다.

</details>

**Markdown으로 보고서 만들기.** 이미 쓴 원고를 보고서 서식의 한/글 문서로 옮깁니다.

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
| 양식 템플릿: `{{변수}}`를 dict·JSON·pandas 데이터로 채우기(명령 `hwpx render-template`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/template.md)) | `hwpx_automation.template` |
| 미리보기(HTML·PNG), 수식 그림 | `hwpx_automation.preview` |
| 서식 규칙 검사(명령 `hwpx-check-format`) | `hwpx_automation.format_rules` |
| 쪽 맞춤 점검(명령 `hwpx check-page-fit`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/page-fit.md)) | `hwpx_automation.page_fit` |
| 새로 만든 문서의 쪽 맞춤 후보 비교(명령 `hwpx fit-new-document`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/page-fit-candidates.md)) | `hwpx_automation.page_fit_candidates` |
| 새로 만든 문서의 줄 끝 다듬기(명령 `hwpx tidy-lines`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/line-tidy.md)) | `hwpx_automation.line_tidy` |
| 기본 양식 6종으로 새 문서 만들기: 운영 계획서, 결과 보고서, 회의록, 신청서, 행사 안내문, 1쪽 요약 보고(명령 `hwpx basic-document`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/basic-documents.md)) | `hwpx_automation.basic_documents` |
| 적힌 합계와 인원·비율 검산(명령 `hwpx check-numbers`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/number-check.md)) | `hwpx_automation.number_check` |
| 확정 문구 보존과 용어 혼용 점검(명령 `hwpx check-wording`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/wording-check.md)) | `hwpx_automation.wording_check` |
| 번역투·이중 피동·긴 문장·섞인 끝맺음 점검(명령 `hwpx check-style`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/style-check.md)) | `hwpx_automation.style_check` |
| 본문 인용과 참고문헌 목록 대조(명령 `hwpx check-citations`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/citation-check.md)) | `hwpx_automation.citation_check` |
| 사진의 위치 정보를 지운 사본(명령 `hwpx remove-photo-location`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/photo-location.md)) | `hwpx_automation.image_location_removal` |
| 인쇄 가독성과 그림 품질 점검(명령 `hwpx check-print`, [안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/print-check.md)) | `hwpx_automation.print_check` |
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
        "python-hwpx-automation[mcp]@latest",
        "hwpx-automation-mcp"
      ],
      "env": {
        "HWPX_AUTOMATION_WORKSPACE_ROOTS": "[\"~/Documents\"]"
      }
    }
  }
}
```

`@latest`는 서버를 띄울 때마다 PyPI의 최신 버전을 쓰게 합니다(오프라인이면 받아 둔 버전으로 뜹니다). 그래서 새 버전이
나와도 설정을 고칠 필요가 없습니다. 버전을 고정해야 하면 `python-hwpx-automation[mcp]==X.Y.Z`로 적으세요. `pip`나
`uv tool`로 설치한 서버는 스스로 올라가지 않으므로, 뒤처지면 서버가 시작할 때 표준 오류에 한 줄로 알리고
`mcp_server_health`의 `stackUpdate.updateAvailable`에도 싣습니다([새 버전 안내](#새-버전-안내)).

`HWPX_AUTOMATION_WORKSPACE_ROOTS`에는 문서가 있는 폴더(절대 경로나 `~`)를 적으세요. Windows는 `"[\"C:\\\\hwpx\"]"`처럼
씁니다. 비워 두면 GUI 클라이언트가 서버를 시스템 폴더에서 띄우는 바람에 모든 문서 경로가 막히므로, 처음부터 적어 두기를
권합니다. 나머지 설정은 [환경 변수](#환경-변수)에 있습니다.

> PDF·DOCX·XLSX·HTML·TXT 같은 다른 형식을 `document_to_markdown`으로 읽으려면 `pip install "python-hwpx-automation[ingest]"`로
> MarkItDown 어댑터를 함께 설치합니다. 요구 사항: Python 3.10 이상, python-hwpx 7.0 이상.

예전 `hwpx-mcp-server` 배포판·import·명령·설정 키도 그대로 동작합니다. 전체 목록과 유지 규칙은
[호환 표면](https://github.com/airmang/python-hwpx-automation/blob/main/docs/compatibility-6x.md)에 있습니다.

### 작은 로컬 모델용 프로필

새 문서와 기존 문서 모두 `LocalTask` 공통 API에서 입력하고 검토한 뒤 새 사본으로 저장할 수 있습니다.
소스에 포함된 `docs/local-task.md`에서 입력과 승인 예제를 확인하세요.
`LocalChat.preset("e2b")`, `LocalChat.preset("e4b")`는 Ollama의 Gemma를 고릅니다. 다른 모델은 `LocalChat("서버의 모델 이름", api="openai")`처럼 직접 지정합니다.
설치된 후보는 `LocalChat.discover()`로 확인합니다. `LocalChat.auto()`는 모델 하나를 선택하고 합성 문서로 메모와 열 연결 설정을 따로 시험합니다. [선택 순서와 캐시 안내](https://github.com/airmang/python-hwpx-automation/blob/main/docs/local-task.md#설치한-모델-찾기와-자동-설정)를 확인하세요.

이름이 일치하는 칸과 CSV는 모델을 부르지 않습니다. 이름이 다르면 열 이름만 모델에 보내 연결할 수 있습니다.
자유 메모는 메모 전체가 모델에 전달됩니다. 저장 전에 값, 빠진 칸과 명단 순서를 확인하세요.

개발 중 Gemma 4 E4B로 같은 복합 문서 34건을 만들었습니다. 메모만 주면 5건, 표를 따로 주고 메모를 줄이면 30건이 저장 후 정답과 일치했습니다. 표를 분리해도 4건은 오답 초안이 나왔습니다.
[모델 4종의 작업별 결과와 측정 조건](https://github.com/airmang/python-hwpx-automation/blob/main/docs/local-task-results.md)을 확인하세요.

```python
from hwpx_automation.office.compact import LocalTask

job = LocalTask(("행사명", "장소"), title="행사 준비표", required=("장소",))
draft = job.propose({"행사명": "도서 교환", "장소": "자료실"})
print(draft.preview())
```

애플리케이션에서 문서 칸을 고정하고 모델이 바뀔 값만 고르게 할 때는
`hwpx_automation.office.compact`의 파이썬 API를 쓸 수 있습니다. 모델이나 서버를 설치하는 기능은 없으며
이 API를 사용해도 MCP 도구 목록은 그대로입니다.

- `LocalEdit`는 호스트가 선택한 문단·표 칸만 수정합니다. `lite`는 짧은 번호를, `standard`는 문서 ID를 씁니다.
- `LocalFields`는 허용한 이름과 메모에 실제로 있는 문자열만 받습니다. 쓸 값이 들어갈 칸까지 맞는지는 사람이 검토합니다.
- `LocalSlotEdit`는 신뢰하는 같은 양식의 표시본을 받아 여러 칸이 한 문단에 있는 경우와 반복 칸을 다룹니다.
  구분이 어려우면 멈춥니다. 호스트가 전에 확인한 값을 `previous`로 제공하면 문단 전체를 대조해 경계를 확인합니다.

```python
from hwpx_automation.office.compact import LocalFields

fields = LocalFields(("담당자", "장소"))
memo = "장소만 북관으로 옮겨 주세요."
prompt = fields.prompt(memo)  # 로컬 모델에는 이 문자열만 전달합니다.
proposal = fields.parse('{"장소":"북관"}', memo)
assert proposal["ok"] and proposal["values"] == {"장소": "북관"}
```

수정을 취소하거나 질문만 한 경우에도 모델이 메모에서 값을 뽑을 수 있습니다.
먼저 `edit_intent(메모)`가 반환하는 프롬프트와 JSON 스키마로 수정 의도만 물을 수 있습니다.
응답이 도중에 끊겼거나 `edit_requested(응답)`이 거짓이면 수정안 작성을 멈추세요.
참이어도 아래 미리보기를 직접 확인하고 승인하는 단계가 필요합니다.

기존 서식을 수정할 때는 표시본의 칸 이름과 서로 겹치지 않는 고유 표식을
`LocalSlotEdit(원본경로, 표시본경로, 표식사전)`에 전달합니다.
`preview(응답, 메모)`는 이전 값과 새 값, 검토 식별자 `reviewId`를 반환합니다.
이전 값은 로컬 검토 화면에서만 보여 주세요. 검토를 마친 후 같은 객체의
`apply(응답, 메모, output=새경로, review_id=검토식별자)`를 호출하면
검토한 제안과 파일이 그대로인지 확인하고 새 이름에만 저장합니다.
검토 식별자는 같은 제안인지 확인하는 용도입니다. 승인 절차는 호스트가 맡습니다.
서식과 줄 넘침은 한/글에서 별도로 확인해 주세요.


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
| `HWPX_NO_UPDATE_CHECK` | `1`이면 새 버전 안내와 하루 한 번의 PyPI 조회를 끔. python-hwpx와 같은 변수 | unset |
| `LOG_LEVEL` | 로그 레벨 | `INFO` |

동일 suffix의 기존 `HWPX_MCP_*` 키는 fallback으로 유지되며, 두 키가
함께 있으면 `HWPX_AUTOMATION_*`이 우선합니다. render·workflow·oracle·plugin
연동용 보존 키 전체 목록과 workflow DB 경로 규칙은
[호환 표면](https://github.com/airmang/python-hwpx-automation/blob/main/docs/compatibility-6x.md)에 있습니다.

경로는 기본적으로 workspace 밖 traversal과 symlink escape를 거부하고, URL 입력은 HTTPS·공개 IP만
허용합니다. 원자 rename을 제공하지 않는 호스트의 동시성 주의사항은 [하드닝 가이드](https://github.com/airmang/python-hwpx-automation/blob/main/docs/hardening_guide_ko.md)를 보세요.

## 새 버전 안내

이미 깔린 서버는 스스로 올라가지 않아서, AI 에이전트가 옛 버전으로 계속 일하기 쉽습니다. 그래서 `hwpx-automation-mcp`는
시작할 때 설치된 버전이 PyPI 최신 버전보다 뒤처졌는지 확인합니다.

- 뒤처졌으면 표준 오류에 `[python-hwpx-automation] 새 버전이 있습니다: X (설치된 버전 Y). 올리기: ...` 한 줄을 씁니다.
  에이전트는 서버의 표준 오류를 보지 못하므로 `mcp_server_health`의 `stackUpdate.updateAvailable`에도 설치된 버전, 최신
  버전, 올리는 방법을 싣습니다. 뒤처지지 않았으면 이 키는 없습니다.
- 서버 시작을 늦추지 않습니다. PyPI 공개 JSON을 하루에 한 번만 읽고, 그 밖에는 아무것도 보내지 않습니다. 오프라인이면
  조용히 넘어갑니다. 결과는 python-hwpx와 같은 캐시 파일(`~/.cache/python-hwpx/update-check.json`, Windows는
  `%LOCALAPPDATA%\python-hwpx`)에 둡니다.
- `HWPX_NO_UPDATE_CHECK=1`로 끕니다. `CI`가 설정된 곳, 개발 설치, 플러그인 런처가 런타임을 직접 올리는 곳
  (`HWPX_STACK_UPDATE_STATE`)에서는 스스로 꺼집니다.
- 올리는 방법: `uvx` 설정은 위처럼 `python-hwpx-automation[mcp]@latest`로, `pip`는
  `pip install -U "python-hwpx-automation[mcp]"`, `uv tool`은 `uv tool upgrade python-hwpx-automation`.

## 릴리스 상태

<!-- release-state: release-approved -->
> [!NOTE]
> 발행이 승인된 8.3.4 후보 (release-approved; 원격 발행 대기): `python-hwpx 7.3.1 → python-hwpx-automation 8.3.4 → hwpx-plugin 8.3.4` (`4e596c1766fce332`). 이 좌표는 `src/hwpx_automation/identity.json`의 `releaseState.candidate`와 같아야 합니다(`tests/test_audit_identity_docs.py`). 도구 계약 변경은 `docs/tool-contract-delta-8.1.0.json`에 있습니다.
> 공개 트레인: `python-hwpx 7.0.3 → python-hwpx-automation 8.0.2 → hwpx-plugin 8.0.2` (`c895883d5f4350ae`). 출력 의미 변화는 `docs/tool-contract-delta-8.0.2.json`에 있습니다.
> 이 조합은 실제 설치까지 확인한 마지막 조합이며 최신 판이 아닐 수 있습니다. 최신 판은 PyPI의 [python-hwpx](https://pypi.org/project/python-hwpx/)와 [python-hwpx-automation](https://pypi.org/project/python-hwpx-automation/)에서 확인하세요.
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
