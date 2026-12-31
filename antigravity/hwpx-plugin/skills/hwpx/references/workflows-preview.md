# 한컴 없는 스크롤 통독 프리뷰 — workflows-preview

> 수식 MathML 렌더에는 core의 `preview` extra가 필요하다 (`python-hwpx[preview]`).

## 렌더 소유권과 호환성

- 실제 한컴 discovery·실행·worker·페이지 QA의 정본은
  `hwpx_automation.office.rendering`이다. `python-hwpx`에는
  report/protocol/mask·detector/diff 같은 renderer-neutral 계약만 정본으로
  남는다.
- `python-hwpx` 4.x의 `hwpx.visual.oracle`·`hancom_worker`·fixture/page-QA
  export는 기존 소비자를 위한 호환 표면이다. 새 기능과 MCP 실행 경로는 그
  호환 복사본을 직접 호출하지 않는다.
- 이 소유권 이동은 도구 이름·입력·출력·분류를 바꾸지 않는다.
  `render_preview`는 코어가 답한 쪽과 줄을 사용한다. 거절된 경우 텍스트 근사 경로를 사용한다.
- `render_preview`의 `pageCount`는 엔진이 추정한 쪽 수다(`pageCountAuthority: "estimate"`, `warnings`의
  `page-count-is-estimate`). 채운 신청서 하나가 프리뷰 10쪽, 한/글 8쪽으로 나온 적이 있다(2026-12-01).
  쪽 수나 "N쪽 이내"를 보고할 때는 한/글이 그린 결과를 쓴다:
  `uvx --from "python-hwpx-automation[oracle]" hwpx render-pdf in.hwpx out.pdf --png out/page --json`
  (마지막 줄 JSON의 `pages`). 렌더 큐가 없으면 `render_health`의 `hint`도 같은 명령을 알려 준다.
- 오라클이 없거나 시간 예산이 끝나면 결과는 `renderChecked=false` /
  `unverified`다. 이를 성공한 실제 렌더로 표현하지 않는다.
- 4.x 호환 표면의 물리적 제거는 python-hwpx 5.0에서 완료됐다.

**언제:** 저작·편집을 마친 뒤 **한컴을 열지 않고** 문서를 처음부터 끝까지 스크롤로 통독 검수할 때.
특히 수식(`<hp:equation>`)이 포함된 문서에서는 프리뷰가 수식을 빈칸으로 떨구지 않고 실제로
조판해 보여줘야 검수가 의미 있다. 페이지 수가 많은 문서에서 진행 위치(현재 페이지)를 확인하고
싶을 때도 쓴다. (`viewer`는 `render_preview`의 추가 옵션.)

**도구:** `render_preview(filename, viewer=true, screenshot="off")`. `viewer`는 래스터화와
독립이므로, 페이지 PNG가 필요 없는 가벼운 텍스트 통독 경로에서는 `screenshot="off"`로 무거운
headless 캡처를 끈다. `mode="pages"`(기본, 페이지별 박스 + 인디케이터 추적) 또는 `"long"`
(연속 스크롤). 엔진이 답한 문서는 두 모드에서 엔진 쪽 수를 쓴다.

`viewer.fidelityTier`의 첫 값은 전체 근사(`text-approx-pagination`), 엔진 쪽·줄 추정
(`engine-estimated-pagination`), 일부 근사(`partial-engine-estimated-pagination`)를 가리킨다.
`warnings`에는 엔진 거절 사유와 근사로 남긴 항목의 종류·사유·건수가 들어간다.
표의 행이나 개체 위치가 없으면 해당 쪽 상자 안에서 본문과 표·개체를 문서 순서대로 보여 준다.
엔진이 제공한 줄바꿈은 그대로 쓰고 세로 배치는 근사로 표시한다. 흐름 쪽도 단을 지켜 단마다 엔진의 너비·간격의
상자에 그 단의 줄·표·개체를 넣는다. 흐름 쪽 상자는 종이 높이이고, 근사 흐름이 본문 높이를 넘으면 넘친 부분을
쪽 아래 "넘침" 띠에 계속 보여 주고 해당 쪽에 넘침 표시를 붙인다. 꼬리말은 늘 쪽 상자 아래의 꼬리말 자리에 있다.
행 배치를 얻은 표는 해당 쪽의 행과 반복 머리 행을 보여 준다. 엔진이 제공한 본문과 칸의 줄은
원래 런의 글자 크기와 색, 굵게, 기울임, 밑줄을 사용한다. 엔진이 개체의 사각형을 주면 그 자리에 그 크기로
그린다: 그림은 내장 그림, 도형은 윤곽(선 색·굵기, 단색 채우기)과 글상자의 줄, 묶음은 구성원, 수식은 MathML,
차트·OLE·양식 개체는 상자와 자리 표시. 모양은 근사이고 자리와 크기만 엔진 값이다. 자리가 없는 개체 중 글 앞·뒤
개체와 크기를 아는 글자처럼 놓인 개체는 근사 자리에 그리고(쪽은 좌표로 남는다) 건수를 센다.
머리말·꼬리말·주석은 본문 밖 종이의 제자리에 그리며, 쪽을 받지 못한 것은 첫 쪽 여백에 근사로 그린다.
쪽 번호는 엔진이 센 그 쪽의 번호를 파일의 번호 모양으로 보인다(엔진이 번호를 주지 않는 쪽은 앞 쪽에 이어 센 근사, 쪽 번호 자리는
여백의 근사 자리, 둘 다 건수를 센다). 칸의 한 줄에 홀로 놓인 칸 안 표는 엔진이 준 행 자리에 그린다. 엔진이 행을 주지 않는
글 앞·뒤 표는 파일의 위치 값으로 근사 자리에 겹쳐 그리고 건수를 센다. 문단 번호·글머리표는 python-hwpx가 문서 순서로 센 번호를
문단 첫 줄 앞에 그린다(자리는 근사, 번호를 그린 문단 수를 센다).

**`structuredContent.viewer` 필드:**
- `viewerPath` — 워크스페이스 안에 쓰인 `viewer.html`의 상대 경로. HTML 크기와 무관하게 항상
  디스크에 쓰인다.
- `html` — 인라인 HTML 본문. `byteSize`가 cap(`max_viewer_bytes`, 기본 2MB)을 넘으면 빠지고
  `htmlOmitted: "exceeds_max_viewer_bytes"`만 남는다 — 이때도 `viewerPath`의 파일은 온전하니
  그걸 연다.
- `pageCount`, `warnings` — 미리보기 쪽 수와 근사·거절 사유.
- `fidelityTier` — 예: `"engine-estimated-pagination; equations=mathml"`. **에이전트는 이 값을
  사용자에게 있는 그대로 보고한다** — "픽셀 정확"이나 "한컴과 동일"로 번역하지 않는다. 텍스트
  레이아웃·페이지네이션은 항상 근사이고, 한컴 렌더만이 truth다(헌법 IV).
- `equationLibrary` — `"latex2mathml"`(설치됨) 또는 `"absent"`.
- `equationRendering` — `{mathml, latexFallback, scriptFallback}` 개수. 문서 내 각 수식이
  어느 단계에서 멈췄는지의 정직한 집계.

**수식 fail-closed 3단계(빈칸 금지, 헌법 VI):**
1. **mathml** — EqEdit→LaTeX→MathML 전부 성공, 브라우저 네이티브 `<math>` 렌더. 최고 충실도.
2. **latex-fallback** — LaTeX 변환은 성공했으나 MathML로 못 감(라이브러리 `python-hwpx[preview]`
   미설치 또는 MathML 변환 자체 실패). LaTeX 원문이 코드블록으로 보인다 — 라이브러리 부재가
   사유면 `pip install python-hwpx[preview]` 설치를 안내한다.
3. **script-fallback** — LaTeX 변환조차 실패. 원본 `<hp:script>`(EqEdit 소스)를 코드블록으로
   그대로 노출 — 설치로 해결되지 않으니, 수식 원문을 한컴에서 직접 확인하라고 안내한다.

fallback이 보이면 `equationRendering`에서 어느 단계 카운트가 올랐는지 확인해 위 안내를 하되,
**빈 문단이 아니라 항상 무언가 보이는** fail-closed 설계이므로 "수식이 사라졌다"고 오해하지 않는다.

## 루프

1. 저작/편집 완료 후 `render_preview(filename, viewer=true, screenshot="off")` 실행.
2. `structuredContent.viewer.fidelityTier`와 `equationRendering`을 확인하고, 그대로(정직하게)
   사용자에게 보고한다.
3. **환경별 전달:**
   - **Claude Code**: `viewerPath`가 가리키는 파일을 읽어 Artifact로 발행 — 사용자가 브라우저에서
     스크롤 통독한다.
   - **Codex/기타 로컬 환경**: `open <viewerPath>`(macOS) 또는 대응 명령으로 로컬에서 연다.
     Artifact 발행 경로가 없다.
4. 뷰어 상단의 추정 배지를 사용자에게 전달한다.
5. **제출 전 최종 검수**처럼 픽셀 단위 truth가 필요하면 이 뷰어로 대체하지 말고
   [`workflows-real-hancom-render.md`](workflows-real-hancom-render.md)(`render_health` →
   `render_submit` → `render_status`) 경로로 실제 한컴 렌더를 받는다.

## 정직 라벨

- 뷰어는 엔진이 생성한 쪽·줄 추정과 배치가 없는 요소의 근사를 보여 준다. 글자 폭과 화면 모양은 사용 중인 브라우저와 글꼴에 따라 다를 수 있다.
- **수식만 렌더 검증**됐다(P0에서 한컴 대조로 구조 일치 확인,
  `specs/012-document-preview-viewer/evidence/p2v-receipt.md`). 나머지 레이아웃(페이지 수 등)은
  근사이지 truth가 아니다.
- 화면에서 열 수 없는 그림과 OLE 등은 자리 표시로 나타난다. 엔진이 일부 좌표를 얻지 못한 경우에는
  근사 사유와 건수를 함께 볼 수 있다.
- `viewer=true`는 `render_preview`의 애디티브 옵션이다 — 기본 호출(`viewer` 생략)의 출력 스키마는
  그대로다.
