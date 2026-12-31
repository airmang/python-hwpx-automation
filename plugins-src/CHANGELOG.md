# Changelog

## [Unreleased]

- Antigravity 전용 번들(`antigravity/hwpx-plugin`)을 더합니다. Antigravity Marketplace가 요구하는 표시 이름, 설명, 로고, README를 갖추고
  `server/uv.lock`에 고정한 엔진만 씁니다. 스스로 새 엔진을 받지 않으며, 새 엔진은 플러그인 새 판으로만 들어옵니다.
- 운영 계획서, 결과 보고서, 회의록, 신청서, 행사 안내문, 1쪽 요약 보고를 새로 만들 때 스킬이 모습을 한 번 묻습니다(기본형, 디자인형, 공공기관형,
  추천 표시). 이미 말했거나 형식이 정해진 공문, 받은 양식 채우기에는 묻지 않습니다. python-hwpx-automation의 `hwpx basic-document`를
  쓰며, 그 명령이 없는 판에서는 묻지 않고 전처럼 만듭니다.
- ChatGPT 디렉터리 제출용 판을 1.2.4로 올립니다. 엔진을 휠 대신 소스(`engine/`)로 싣고, 공개 API가 닿지 않는 파일은 뺍니다. 휠이 든 판은
  OpenAI 스킬 검사가 도중에 실패했습니다. 설치하지 않고 바로 쓰므로 인터넷이 막힌 ChatGPT 데스크톱 앱에서도 돌아갑니다. 사용자 Python에
  `lxml`이나 `pydantic`이 없으면 앱이 제공하는 Python으로 바꿔 실행하도록 알려 줍니다.
- ChatGPT 플러그인을 1.2.0으로 올립니다. 묶인 엔진이 python-hwpx 7.4.0·python-hwpx-automation 8.3.3이 됩니다(1.1.1은
  7.0.3·8.0.2). 하는 일과 필요한 패키지는 그대로입니다. 샌드박스 모의 실행(`lxml`·`pydantic`만 깐 Python 3.12, 인덱스 차단)
  15/15와 core 단독 환경, 제출 전 검사를 통과했습니다.
- `scripts/build_chatgpt_skill.py --refresh-lock`이 PyPI의 최신 엔진을 고정합니다. 전에는 제품 정체성 파일의
  `currentPublic`을 따라서, 승격하지 않은 동안 새 엔진이 나와도 7.0.3·8.0.2에 머물렀습니다. `--check`는 고정값이 공개 조합보다
  낮거나 메이저가 다르면 실패합니다.
- ChatGPT 플러그인 디렉터리 제출용 판을 만듭니다(`build_chatgpt_skill.py --directory-url <MCP 주소>`). 기존 스킬에 읽기 전용
  원격 도구 둘을 더합니다: `check_official_notation`(공문 표기)과 `check_totals`(표 합계·비율). 서버
  (`packaging/chatgpt/directory/server`)는 2,000자 이하의 글만 받고 저장하거나 기록하지 않으며, 파일·경로·주소를 받는 도구가
  없습니다. 문서 파일은 전처럼 ChatGPT의 코드 실행 환경에서 다룹니다. 서버는 아직 띄우지 않았습니다.
- Hermes 번들이 서버의 새 버전 확인을 끕니다(`HWPX_NO_UPDATE_CHECK=1`). Hermes 카탈로그는 설치 뒤 네트워크를 쓰지 않는다고 밝히고
  판을 커밋으로 고정하므로, 하루 한 번 PyPI를 읽거나 카탈로그 밖에서 올리라고 안내하지 않습니다.

## [8.3.4] - 2026-12-27

- 플러그인 판이 8.3.4가 됩니다. 같은 판의 python-hwpx-automation(8.3.4)과 python-hwpx 7.3.1을 검증 좌표로 삼고, 도구 계약과
  계약 해시(`4e596c1766fce332`)는 그대로입니다. 재생 프로필 `current-8.3.4`를 더합니다.
- 시험지처럼 수식과 떠 있는 도형이 많은 문서의 미리보기가 제자리에 그려집니다(자세한 것은 python-hwpx-automation 8.3.4 변경 기록).

## [8.3.3] - 2026-12-22

- 플러그인 판이 8.3.3이 됩니다. 같은 판의 python-hwpx-automation(8.3.3)과 python-hwpx 7.3.1을 검증 좌표로 삼고, 도구 계약과
  계약 해시(`4e596c1766fce332`)는 그대로입니다. 재생 프로필 `current-8.3.3`을 더합니다.
- 긴 문서의 미리보기에서 묶음과 그림이 본문을 덮거나 빠지던 것을 고칩니다(자세한 것은 python-hwpx-automation 8.3.3 변경 기록).
- Claude 번들의 동봉 엔진에서 채팅이 쓰지 않는 모듈을 더 뺐습니다: MCP 서버 전용 모델·계획 처리, `minimal` 프로필과 로컬
  모델용 `office.compact`, 내부 시각 QA·벤치마크, PyInstaller 훅. 엔진 7.3.2/8.3.2로 만든 번들이 497개 파일이 되어 여유
  검사(512개 한도에서 32개)에 걸렸고, 배포된 번들이 7.1.0/8.1.0에 머물러 있었습니다. MCP 서버는 PyPI의 패키지를 쓰므로 도구는
  그대로입니다.

## [8.3.2] - 2026-12-21

- `references/workflows-pii.md`: `scan_personal_info`가 넣은 사진에 남은 위치(GPS) 태그의 유무를 `imageMetadata`로 알리는
  것을 적었습니다(python-hwpx-automation #363). 도구 계약은 그대로입니다.
- Claude Code 번들이 잠긴 런타임 대신 번들 런처 `scripts/hwpx_launch.py`로 서버를 띄웁니다. 런처는 `server/pyproject.toml`에
  적힌 조합 이상, 같은 메이저 안의 최신 python-hwpx·python-hwpx-automation을 `uv tool run`으로 실행하고, 하루에 한 번
  (`HWPX_STACK_UPDATE_INTERVAL_HOURS`) 뒤에서 새 판을 받아 둡니다. 시작은 네트워크를 기다리지 않습니다. 전에는 엔진이
  `server/uv.lock`에 잠겨 있어서, 자동 업데이트가 기본으로 꺼진 Claude Code와 갱신 명령이 없는 Antigravity CLI에서는 설치한
  날의 엔진이 그대로 남았습니다. `HWPX_STACK_CHANNEL=verified`는 전처럼 잠긴 조합을 `uv run --frozen`으로 실행하고,
  `HWPX_STACK_AUTO_UPDATE=0`은 뒤에서 받는 일을 끕니다. Windows·macOS·Linux에서 같은 파이썬 런처가 돕니다(`bash` 불필요).
- Claude 플러그인 디렉터리용 잠긴 시작 설정은 `packaging/templates/claude-directory.mcp.json`에 남깁니다. 디렉터리 심사는
  받는 패키지를 모두 고정하도록 요구하므로, 디렉터리용 빌드는 `.mcp.json`을 이 파일로 바꿉니다. Hermes 카탈로그용 번들도
  카탈로그 규칙 때문에 잠긴 런타임을 그대로 씁니다.
- 스킬 안내: `mcp_server_health`의 `stackUpdate.bundleBehind`가 있으면 번들 갱신 명령을 한 번 안내합니다.
- 플러그인 판이 8.3.2가 됩니다. 같은 판의 python-hwpx-automation(8.3.2)과 python-hwpx 7.3.1을 검증 좌표로 삼고, 도구 계약과
  계약 해시(`4e596c1766fce332`)는 그대로입니다. 재생 프로필 `current-8.3.2`를 더합니다.
- 미리보기의 빈칸 밑줄 폭을 한/글에 맞추고, 도구 바인딩을 MCP SDK 없이 읽을 수 있습니다(자세한 것은 python-hwpx-automation 8.3.2
  변경 기록).
- Claude 번들을 다시 만들 수 있습니다. 8.2.0~8.3.1 엔진으로는 번들을 만들 수 없어 번들이 8.1.0에 머물렀습니다. 번들은 이제 발행
  직후와 매일 PyPI의 최신 python-hwpx·python-hwpx-automation을 따라갑니다.

## [8.3.1] - 2026-12-09

- 플러그인 판이 8.3.1이 됩니다. 같은 판의 python-hwpx-automation(8.3.1)과 python-hwpx 7.3.1을 검증 좌표로 삼고, 도구 계약과
  계약 해시(`4e596c1766fce332`)는 그대로입니다. 재생 프로필 `current-8.3.1`을 더합니다.
- 레이아웃 미리보기가 공백·도형 기호를 한/글의 폭으로 그리고 자간·형광펜·글자처럼 취급한 개체의 자리를 반영합니다(자세한 것은
  python-hwpx-automation 8.3.1 변경 기록).

## [8.3.0] - 2026-12-09

- 플러그인 판이 8.3.0이 됩니다. 같은 판의 python-hwpx-automation(8.3.0)과 python-hwpx 7.3.1을 검증 좌표로 삼고, 도구 계약과
  계약 해시(`4e596c1766fce332`)는 그대로입니다. 재생 프로필 `current-8.3.0`을 더합니다.
- 번들 런처의 잠금(설치·갱신)과 빌드 폴더가 한 소유 규칙을 따른다: 주인은 기록한 pid의 프로세스가 기록한 시각에 시작한 채로
  살아 있는 동안만 쥔다. 시스템이 그 pid를 다른 프로세스에 다시 준 잠금은 곧바로 되찾고(전에는 2분 기다리다 실패), 살아 있는 주인은
  설치가 얼마나 걸리든 기다린다. 강제 종료된 프로세스가 남긴 빌드 폴더는 다음 시작이 지우고, 갱신 작업이 TERM·INT로 멈춰도 자기 빌드
  폴더를 남기지 않는다. `HWPX_STACK_UPDATE_INTERVAL_HOURS=08`도 8시간으로 읽는다. 종류 시험은 `tests/test_launcher_ownership.py`.

## [8.2.0] - 2026-12-08

- 플러그인 판이 8.2.0이 됩니다. 같은 판의 python-hwpx-automation(8.2.0)과 python-hwpx 7.2.1을 검증 좌표로 삼고, 도구 계약과
  계약 해시(`4e596c1766fce332`)는 그대로입니다. 재생 프로필 `current-8.2.0`을 더합니다.

## [8.1.0] - 2026-12-03

- 플러그인 판이 8.1.0이 됩니다. 같은 판의 python-hwpx-automation(8.1.0)과 python-hwpx 7.1.0을 검증 좌표로 삼고, 도구 계약
  `4e596c1766fce332`의 참조 사본을 싣습니다. 번들 런처의 설치 제약은 `python-hwpx[preview]>=7.1.0,<8`입니다.
  Claude Code 번들의 잠긴 런타임(`server/pyproject.toml`·`uv.lock`)과 ChatGPT 고정값은 PyPI 발행 뒤 따로 옮깁니다.
  공개 트레인은 원격 발행·설치를 관찰할 때까지 7.0.3 / 8.0.2 / 8.0.2 그대로입니다.
- Claude Code 번들의 잠긴 런타임을 `python-hwpx 7.1.0` · `python-hwpx-automation 8.1.0`으로 올립니다(`server/pyproject.toml`,
  `uv.lock`; 전이 의존성도 허용 범위 안의 최신으로).
- Hermes Agent 플러그인 번들(`plugins/hermes-plugin/hwpx-plugin`)을 새로 만듭니다. Hermes 플러그인 카탈로그가 받는
  휴대용 형식(Agent Plugins v1: `plugin.json`·`mcp.json`·`skills/`)입니다. MCP 서버는 Claude 번들과 같은
  `server/pyproject.toml`·`uv.lock`을 `uv run --frozen`으로 띄우고, 가상환경은 플러그인 데이터 폴더(`${PLUGIN_DATA}/runtime`)에
  한 번 만듭니다. Hermes는 휴대용 서버를 플러그인 폴더에서 시작하므로 세션 작업 폴더를 `--workspace-root ${workspaceFolder}`로
  넘깁니다. 자기 갱신 런처는 싣지 않으며, 새 엔진은 플러그인 업데이트로만 들어옵니다. 기존 Hermes 스킬 번들
  (`plugins/hermes/hwpx`, `uv tool` 직접 설치 안내)은 그대로입니다. `scripts/validate_hwpx_plugin.py`가 실행 명령·작업 폴더·
  런타임 위치와 Claude 잠금 파일과의 동일성을 검사합니다.
- ChatGPT 플러그인을 1.1.1로 올립니다. 묶인 엔진이 python-hwpx 7.0.3·python-hwpx-automation 8.0.2가 됩니다
  (1.1.0은 7.0.0·8.0.0). 고정값(`packaging/chatgpt/lock.json`)은 8.0.2 승격 때 이미 바뀌었고, 같은 번호로 다른 ZIP이
  나오지 않도록 판 번호만 올립니다. 샌드박스 모의 실행(`lxml`·`pydantic`만 깐 Python 3.12, 인덱스 차단) 15/15와
  core 단독 환경을 통과했습니다.
- Claude 번들의 MCP 없는 경로(`skills/hwpx/chat-engine.md`, claude.ai 채팅 등)가 더 이상 `cryptography`를 요구하지 않습니다.
  python-hwpx-automation 8.0은 `cryptography` 없이 설치되고 돌아가는데, 시작 블록이 없는 패키지로 세어 사용자에게 설치를
  권할 수 있었습니다. 필요한 패키지는 `lxml`(필수)과 `pydantic` 2.11 이상(표 라벨 칸 채우기·새 문서 만들기)입니다.
  채팅 모의 실행(`lxml`·`pydantic`만 깐 Python 3.12, 인덱스 차단) 15/15와 탐색·가림·`lxml`만·`lxml` 없음 검사를 통과했습니다.
- 스킬 본문(`SKILL.md`)을 24,000바이트 안으로 줄입니다. Antigravity(`agy plugin install`이 Claude 번들을 그대로 변환해 설치)는
  스킬 본문의 앞 24,000바이트만 읽어서, 지금 본문(빌드 후 약 29,000바이트)의 끝인 참조 인덱스가 잘렸습니다.
  편집 루프 세 절(낯선 문서 구조 편집·블루프린트 이식·확정 좌표 편집)을 새 참조 문서
  `references/workflows-edit-loops.md`로 옮기고 본문에는 요약과 링크를 남깁니다. 같은 참조로 가는 라우팅 표 행을 합치고
  참조 인덱스 설명을 줄였습니다. 도구 이름과 참조 링크는 하나도 빠지지 않습니다.
  `scripts/check_bundle_limits.py`가 호스트 번들마다 본문 24,000바이트 한도를 검사합니다.
- `scripts/zip_replace_all.py`와 `scripts/fix_namespaces.py`가 python-hwpx 공개 API(`hwpx.patch.replace_package_text`,
  `hwpx.tools.repair.normalize_package_namespaces`)의 얇은 래퍼가 됩니다(airmang/python-hwpx-automation#243, #62를 이음).
  스크립트가 ZIP·XML을 직접 다시 쓰지 않으므로, 자체 줄 배치 캐시 정규식이 주석 안의 글까지 지우던 일이 없어집니다.
  `--inplace`·`--backup`·`--auto-fix-ns`·열기 안전 검사·이미 있는 `.hwp` 거부는 그대로이고, `.bak`은 결과가 검사를 통과한 뒤에 만듭니다.
  `fix_namespaces.py`는 파싱하지 못한 XML 부품이 있으면 쓰지 않고 종료 코드 1로 끝나며, 바뀐 부품 이름을 출력합니다.
  python-hwpx 6.10.0 이상이 필요합니다(번들은 7.0.3을 싣습니다). 값의 줄바꿈은 python-hwpx가 `hp:lineBreak`로 쓰는 판부터 그렇게 들어갑니다.
  `scripts/check_product_boundary.py`가 승인 스크립트(원본과 번들 사본)의 ZIP 쓰기를 위반으로 셉니다.

## [8.0.2] - 2026-11-28

- 플러그인 판이 8.0.2가 됩니다. 같은 판의 python-hwpx-automation(8.0.2)과 python-hwpx 7.0.3을 검증 좌표로 삼습니다.
  `render_preview`의 HTML 미리보기가 엔진의 배치 추정으로 쪽·줄·표·개체를 그립니다. 도구 계약(`c895883d5f4350ae`)은 그대로입니다.
- Claude Code 번들의 잠긴 런타임을 `python-hwpx 7.0.3` · `python-hwpx-automation 8.0.2`로 올립니다(`server/pyproject.toml`,
  `uv.lock`; 전이 의존성도 허용 범위 안의 최신으로).

## [8.0.1] - 2026-11-26

- 플러그인 판이 8.0.1이 됩니다. 같은 판의 python-hwpx-automation(8.0.1)과 python-hwpx 7.0.2를 검증 좌표로 삼습니다.
  도구 계약(`c895883d5f4350ae`)은 그대로입니다.

- Claude Code 번들의 잠긴 런타임을 `python-hwpx 7.0.2` · `python-hwpx-automation 8.0.1`로 올립니다(`server/pyproject.toml`,
  `uv.lock`; 전이 의존성도 허용 범위 안의 최신으로). 7.0.1 뒤의 엔진 수정이 Claude Code 사용자에게 닿습니다.

- Codex·OpenClaw·Hermes도 `python-hwpx-automation`의 `preview` extra를 설치합니다. 앞서 Claude Code 번들의 잠긴 런타임만
  `[mcp,preview]`로 고쳤고, 번들 런처(Codex)와 OpenClaw·Hermes 설치 안내는 `[mcp,oracle]`만 설치해 `latex2mathml`이 없었으며
  `render_preview`의 수식이 LaTeX 코드 블록으로 보였습니다. 설치 좌표를 `python-hwpx-automation[mcp,oracle,preview]`로 고칩니다
  (`product-identity.json`의 `pluginInstallExtras`·`installConstraint`, 런처의 검증 좌표·설치 창·editable 경로, 두 설치 안내).
  번들 검사(`validate_hwpx_plugin.py`)가 설치 extra에 `preview`가 있는지 확인하고, Claude 런타임은 같은 목록에서 `oracle`만 뺀
  것이어야 합니다. 판 번호와 Claude `uv.lock`은 그대로입니다. 이미 설치한 OpenClaw·Hermes 환경은 안내의 `uv tool install`
  줄을 다시 실행하면 `latex2mathml`이 들어옵니다.
- `references/workflows-bulk-compare.md`에 `mail_merge`가 같은 파일 이름으로 풀리는 행을 `MAIL_MERGE_FILENAME_COLLISION`으로
  거부한다는 것과 고치는 법(패턴에 `{index}`)을 적습니다.

- 개인정보 안내를 지금 도구가 하는 것에 맞춥니다(`SKILL.md`, `references/workflows-pii.md`, `workflows-reading.md`).
  "읽기·추출 도구의 `mask`는 기본 ON", "기계세트=항상 마스킹"은 사실이 아니었습니다. 가리는 도구는 `get_document_text`·
  `hwpx_to_markdown`·`hwpx_extract_json`·`document_to_markdown`·`document_extract_json` 다섯이고, 그 밖의 읽기 도구
  (`find_text`·`get_document_map`·`get_table_map`·`hwpx_to_html` 등)와 `search_and_replace`·`apply_edits`의 `semanticDiff`는
  원문을 줍니다. `scan_personal_info`가 검사하는 자리와 검사하지 않는 자리(`scanned`·`notScanned`), 탐지하는 표기와 못 잡는
  표기(공백·점으로 나눈 번호, 유선 번호, 외국인등록번호, 이름표와 값이 다른 칸에 있는 표 양식), 서버에 로그 가림 장치가
  걸려 있지 않다는 것을 적습니다.

- Claude Code 번들의 잠긴 런타임이 `python-hwpx-automation[mcp,preview]`를 설치합니다. python-hwpx 7.0에서 미리보기가
  python-hwpx-automation으로 옮겨져 core의 `preview` extra는 비었는데 번들은 그것만 고정해 `latex2mathml`이 없었고,
  `render_preview`의 수식이 늘 LaTeX 코드 블록으로 보였습니다. `server/uv.lock`에 `latex2mathml`을 해시와 함께 잠그고
  번들 검사(`validate_hwpx_plugin.py`)가 extra와 잠금을 확인합니다. README·`references/api.md`의 "최소 호환 버전" 줄은
  구성요소별 하한이며 함께 설치되는 조합이 아니라고 고쳐 적습니다(automation 7.2~7.5는 core 6.x를 요구합니다).
- `scripts/zip_replace_all.py`와 `scripts/fix_namespaces.py`가 이미 있는 `.hwp` 파일을 출력으로 받으면 쓰지 않고 끝납니다
  (종료 코드 2, 함수는 `FileExistsError`). 두 스크립트는 HWPX(ZIP) 바이트를 쓰므로, 지금까지는 `in.hwpx old.hwp`나
  `--out old.hwp`가 한/글이 저장한 `old.hwp`를 ZIP 바이트로 바꾸고 종료 코드 0을 냈습니다.

- ChatGPT 플러그인을 1.1.0으로 올립니다. 묶인 엔진이 python-hwpx 7.0.0·python-hwpx-automation 8.0.0이 됩니다
  (1.0.2는 6.6.0·7.3.1). python-hwpx-automation 8.0은 `cryptography`·`anyio`가 없어도 설치되고 돌아가므로, 묶음에서
  `anyio`·`idna`·`typing_extensions` wheel을 빼고 표 라벨 칸 채우기·새 문서 만들기의 전제를 `pydantic`(2.11 이상)
  하나로 고칩니다(`SKILL.md`, 시작 스크립트, 목록 설명, README). 샌드박스 모의 실행도 `lxml`·`pydantic`만 깐 환경에서
  돕니다.

## [8.0.0] - 2026-11-21

- 플러그인 판이 2.4.0에서 8.0.0으로 뜁니다(소유자 결정). 플러그인은 같은 판의 python-hwpx-automation을 묶어 내고,
  이번 판은 도구 계약이 바뀐 큰 판(`c895883d5f4350ae`)이라 자동화 판과 같은 번호를 씁니다.

- 채팅 경로 안내의 python-hwpx 이름을 7.0에 맞춥니다. ChatGPT 스킬(`web-workflows.md`)의 `doc.text.markdown()`은
  `hwpx_automation.markdown.to_markdown(doc)`, `doc.tables.find_cell_by_label`·`fill_by_path`는
  `hwpx_automation.forms`의 함수, `doc.save_to_path(…, return_report=True)`는 `doc.save(…)`가 됩니다. 같은 표 한 칸이
  `SKILL.md`·`claude-chat-engine.md`에, 7.0에서 지운 문서 facade 이름이 `references/workflows-editing.md`에 있었습니다.
  python-hwpx-automation이 없는 환경(`AUTOMATION`이 거짓)에서 W1은 `doc.text.plain()`으로 일반 글을 읽고,
  W3(표 라벨 칸 채우기)은 저장하지 않고 쓸 수 없다고 멈춥니다. W2·W5의 확인 단계도 `doc.text.plain()`·`doc.save(…)`를 씁니다.

- README에 ChatGPT 설치(플러그인 디렉터리, 스킬 zip 올리기), 이미 설치한 사용자의 갱신 명령(Claude Code·Codex·ChatGPT,
  Claude Code 사용자 마켓플레이스는 자동 갱신이 기본으로 꺼져 있다는 것), 8.0에서 달라지는 것(글자 자리 기준 도구
  요청과 `contract_changed`, `.hwp` 읽기 전용)을 더합니다. 렌더(페이지 PNG·한컴 확인)는 렌더 구성을 더했을 때만 된다고
  고칩니다. Claude 번들에 실을 README의 원본(`packaging/templates/claude-bundle-README.md`)을 둡니다: 플러그인이 실행하고,
  내려받고, 보내는 것을 모두 적습니다.

- 목록·매니페스트 문구를 실제 동작에 맞춥니다. ChatGPT 플러그인의 설명(영어 기본·ko-KR)은 `.hwp`를 `.hwp`로 다시
  저장한다고 하던 것을 "읽기만 하고 결과는 `.hwpx`"로, "인터넷 없이 설치"에 코드 실행 환경에 `lxml`이 있어야 한다는
  전제와 `pydantic`·`cryptography`가 없을 때 되는 일을 더합니다. `release_notes`를 이번 판 내용으로 바꿉니다
  (판은 `{{WEB_VERSION}}` 자리표시). Claude·Codex·OpenClaw 매니페스트와 Claude 마켓플레이스의 설명은 "최종 시각
  검증은 필요 시 한컴 오라클"을 "한컴 렌더는 렌더 환경을 따로 설정했을 때만"으로 고칩니다(기본 설치에는 렌더가 없습니다).
  Claude 채팅 안내도 실려 있지 않은 `lxml`이 환경에 있어야 한다고 적습니다.

- `.hwp`는 읽기만 합니다. 채팅 안내의 W2~W5는 결과를 늘 `.hwpx`로 저장합니다(`out`을 `.hwp`로 주어도 `.hwpx`로
  바꿉니다). 원본 `.hwp`는 그대로 둡니다. 전에는 W 블록이 결과 확장자로 저장 형식을 골라 `.hwp` 입력을 `.hwp`로 다시
  썼습니다. 스킬(`SKILL.md`, ChatGPT·Claude 채팅 안내)도 `.hwp` 결과를 만들지 않고, `.hwp`가 필요하면 결과를
  한/글에서 `.hwp`로 저장하도록 안내합니다(python-hwpx 7.0에서 `.hwp` 쓰기는 실험 기능입니다).

- 채팅 안내의 W2~W5가 저장에 실패하거나 멈출 때 원본을 그대로 두고 아무 파일도 남기지 않습니다. 원본과 결과가
  같은 파일인지는 이름이 아니라 실제 파일로 견주고(다른 표기·링크 포함), 중간 파일은 늘 새로 만든 이름이라 입력과
  겹치지 않습니다. 전에는 입력이 중간 파일 이름(`…checking.hwpx`)이면 원본 위에 편집본을 쓰고 원본 경로를
  없앴습니다. W2는 글을 지우는(`""`로 바꾸는) 요청을 확인하고 저장하며 빈 원문은 거절합니다. W3은 누름틀의 자리를
  본체의 누름틀·표 API로 가립니다: 값 칸이 누름틀 하나뿐이면 그 누름틀에 넣고, 같은 줄에 다른 누름틀이 있으면 W4로
  보냅니다. 표 밖 누름틀의 글은 더 이상 판정에 쓰지 않습니다. W4는 목록 번호를 0부터 마지막까지만 받고, 이름과
  번호가 같은 누름틀을 두 번 가리키면 쓰기 전에 거절하며, 이름이 같은 누름틀 여럿 가운데 하나를 번호로 채울 수
  있습니다.

- 함께 배포되는 예제·데모·참고 문서의 코드를 python-hwpx 7.0·python-hwpx-automation 8.0에서 그대로 돌게 맞춥니다.
  `examples/*.py`의 `save_to_path`는 `save`로, `hwpx.tools.report_utils`는 `hwpx_automation.office.utilities`로,
  `hwpx.inspect_mail_merge_placeholders`는 `hwpx_automation.mail_merge`로, `export_text()`는 `doc.text.plain()`으로
  바꿉니다. 그림 예제 둘의 1×1 PNG가 깨져 있어(CRC 불일치) 8.0의 그림 검사에 걸리던 것을 바로잡고, 양식 맞춤 예제(08)는
  다시 돌릴 때 자기 이전 결과를 지웁니다. `demo/024-mixed-form`은 7.0 이름(`doc.fields.all`, `find_cell_by_label(doc, …)`)과
  8.0의 저장 날짜(`content.hpf`)에 맞춰 시각·id를 고정해 다시 지었습니다. 참고 문서의 `hwpx.builder`는
  `hwpx_automation.office.authoring.builder`입니다.

- 도구 계약 사본을 automation 8.0 후보(`c895883d5f4350ae`)로 맞춥니다. python-hwpx 하한이 7.0.0으로 함께 맞춰집니다
  (사본이 6.5.0을 적고 있었습니다). 문서 에이전트 명령이 v2로 오르며, 문단 안 글은 글자 범위로, 개체·각주는 글자 자리로
  다룹니다. 뜻이 바뀐 옛 명령은 `contract_changed`로 새 꼴을 안내합니다. `references/workflows-agent-document.md`·
  `workflows-agent-blueprint.md`에 그 꼴을 적고, `references/migration-mcp-8.0.md`를 더합니다.

- `.hwp`를 입력 형식으로 안내합니다. 스킬과 참고 문서가 "결과는 원본과 같은 형식으로 저장"하라고 하던 것을, `.hwpx`
  사본을 만들어 고치고 결과를 `.hwpx`로 내도록 바꿨습니다. `.hwp`로 다시 쓰는 기능은 실험 단계로 적고, 원본 `.hwp`를
  덮어쓰지 않게 했습니다. 한/글이 저장한 `.hwp`를 같은 경로에 다시 저장하면 경고 없이 내용이 빠질 수 있었습니다.

- Claude 번들의 MCP 서버 기본 설치에서 이미징 패키지(pymupdf·pillow·numpy와 딸린 패키지)를 뺍니다. 한/글이 만든 PDF를
  읽는 실한컴 렌더 검증에만 쓰는 패키지입니다. 설치 크기는 이 저장소의 잠금 파일로 Windows에서 잰 값으로 272 MB에서
  62 MB가 됩니다. 필요한 사용자는 `uv sync --frozen --inexact --group render --project <plugin>/server`로 더합니다.
  잠금 파일에는 `render` 그룹으로 sha256과 함께 남습니다.

- Claude 번들의 엔진을 python-hwpx 6.12.0과 python-hwpx-automation 7.5.0으로 올립니다(6.8.0·7.3.4에서). 6.9.0부터 엔진
  배포판에 256 KiB를 넘는 파일이 있어 올리지 못하던 것이 6.12.0에서 풀렸습니다. 표 안에 표가 있는 문서의 칸 채움이
  고쳐졌으므로 Claude SKILL.md의 임시 안내문(`packaging/templates/claude-skill-notice.md`)을 뺍니다. 엔진을 실을 때
  실행 중에 읽지 않는 타입 검사 표식(`py.typed`, `.pyi`, `top_level.txt`)을 빼 번들 파일 수는 502입니다(한도 512).
  여유 한도 검사는 500에서 505로 옮겼습니다.

- CI: 채팅 경로 시뮬레이션 행렬에서 `plugin-contract` 잡과 겹치는 ubuntu×3.12를 빼고, PR에 `concurrency`를 걸어 새 푸시가
  앞선 실행을 대체합니다.

- MCP 없는 채팅 경로(`chat-engine.md`)의 시작 블록이 바이트코드를 끄지 않고 `sys.pycache_prefix`를 사용자 전용 임시 폴더로
  잡습니다. 스킬 폴더에는 쓰지 않으면서 둘째 실행부터 엔진을 다시 컴파일하지 않습니다. 임시 폴더를 만들 수 없거나 다른
  사용자가 쓸 수 있으면 전처럼 바이트코드를 끕니다.

- Codex·OpenClaw·Hermes 번들에서도 런타임과 스킬이 읽지 않는 개발용 파일을 뺍니다: `references/tool-contract.generated.json`
  (694 KB), `scripts/task_eval_harness.py`, `examples/eval_tasks/`, `examples/12_task_eval_replay.md`. 참조 문서는 그 JSON 대신
  `tool-contract.generated.md`와 MCP 서버의 도구 스키마를 가리킵니다. 이 파일들은 저장소에는 그대로 있습니다.
  Claude 번들에서는 어디서도 가리키지 않는 지난 릴리스 영수증 넷(`references/release-2026-*.md`)도 빼 파일 수가 499에서 495가 됩니다(한도 512).

- Claude 런타임 갱신 봇이 테스트 통과만으로 `main`에 밀어 넣지 않고 PR을 열어 유지보수자 승인을 기다립니다.
  갱신 때 `uv lock --upgrade`로 전이 의존성(pillow, certifi 등)도 올리고, Dependabot이 Claude 런타임 잠금 파일을 봅니다.
  잠금 파일 자체는 이번에 다시 만들지 않았습니다.

- README와 Claude 런타임 `pyproject.toml` 주석이 "Claude는 검증 좌표를 고정한다"고 적던 것을 사실에 맞춥니다. 잠긴 값은
  설치 제약 창 안에서 갱신 절차가 올린 조합이며 검증 좌표와 다를 수 있습니다(좌표는 바꾸지 않았습니다).

- OpenClaw·Hermes 설치 안내(`INSTALL-mcp.md`)의 좌표와 릴리스 문구를 `packaging/product-identity.json`에서 채웁니다.
  전에는 손으로 적은 "unpublished candidate"와 세 트레인 전 공개 좌표(4.2.0/5.1.0/0.8.0)가 그대로 실려 나갔습니다.
  검증기가 템플릿의 손으로 적은 버전과 낡은 문구를 거부합니다.
- 문서 오류를 고칩니다: README의 없는 Cursor 규칙 파일(`.cursor/rules/hwpx.mdc`) 안내, `references/api.md` 메일머지 예제의
  없는 함수 호출(`mail_merge` → `build_mail_merge`), 없는 `demo/` 디렉터리 참조 넷, 코어 분류 문구(6.10.0부터 Beta).

- Claude 번들의 `SKILL.md`에 중첩 표 안내를 넣습니다. 이 번들의 엔진(python-hwpx 6.8.0)은 표 안에 표가 있는 문서에서 요청한
  칸이 아닌 칸을 채울 수 있어, 칸 채움 결과를 다시 읽어 확인하고 다르면 쓰지 않도록 안내합니다. 안내문은
  `packaging/templates/claude-skill-notice.md` 한 곳에 있고, 엔진이 6.11.0 이상으로 올라가면 뺍니다.

- `scripts/zip_replace_all.py`가 XML 원문 전체가 아니라 글(텍스트 노드)만 바꿉니다. 전에는 `100=999` 같은 키가 글자 크기
  `height="1000"`을, `바탕=기반`이 글꼴 이름 `함초롬바탕`을 바꿨습니다. 값의 `&`·`<`·`>`는 이스케이프하고, 값의 줄바꿈은
  문단 글(`hp:t`) 안에서 `hp:lineBreak`가 됩니다. 설치된 python-hwpx에 `hwpx.patch.replace_package_text`(6.10.0 이상)가
  있으면 그것에 맡기고, 없으면(Claude 번들의 6.8.0) 스크립트 안의 같은 방식 구현을 씁니다. 맞는 글이 없으면 경고합니다.

- 저장소에 `.gitattributes`(`* text=auto eol=lf`)를 두고 빌드 스크립트가 생성 파일을 LF로 씁니다. Windows 체크아웃에서도
  번들 해시(`plugin-sync.json`, `engine/VENDOR.json`)가 맞습니다. README에 Codex 번들이 Windows에서 `bash`를 요구한다는
  조건을 적었습니다.

- 스킬의 `.hwp` 안내를 automation 7.3.3에 맞춥니다. MCP 도구가 `.hwp`를 직접 열고 같은 형식으로 저장하며, 표·본문 바이트를 고치는
  도구가 `HWPX_PACKAGE_REQUIRED`를 돌려주면 `copy_document`로 `.hwpx` 사본을 거칩니다. 그 이전 서버에서는 Python 경로를 씁니다.

- MCP 없이 쓰는 경로(`chat-engine.md`)를 더 많은 환경에서 쓸 수 있습니다.
  - Python 3.10: python-hwpx-automation이 3.11 미만에서 쓰는 `tomli`를 엔진에 함께 싣습니다. `server/uv.lock`의 `chat-engine`
    그룹에 해시로 고정하며, MCP 서버 환경에는 설치되지 않습니다.
  - 시작 블록이 Python 버전과 빠진 패키지(`lxml`·`pydantic`·`cryptography`)를 정확히 보고하고, Windows 경로도 비교합니다.
    로컬 PC에서는 사용자 동의를 받은 뒤 같은 Python에 그 패키지만 설치하고, 네트워크가 막힌 환경에서는 알리고 멈춥니다.
  - CI가 이 경로를 Ubuntu·Windows·macOS와 Python 3.10·3.12에서 시뮬레이션합니다(로컬 확인은 3.10~3.14).
- Claude 번들에서 개발용 평가 재생 키트(`scripts/task_eval_harness.py`, `examples/eval_tasks/`, `examples/12_task_eval_replay.md`)를 뺍니다.
  디렉터리 한도(플러그인당 512개 파일) 안에 엔진 갱신 여유를 두기 위해서입니다. 다른 호스트 번들에는 그대로 있습니다.
  번들 안 상대 경로는 Windows 경로 길이 한도를 위해 140자 이하로 검사합니다.

- 스킬의 `uv` 설치 안내에서 내려받은 설치 스크립트를 셸에 바로 넘기는 명령을 뺐습니다. Claude 플러그인 디렉터리 검사가
  이를 설치 시점 위험(`RUNTIME_FETCH_EXEC`)으로 표시했습니다. 이제 패키지 관리자(`brew`, `winget`)와 공식 설치 문서만 안내합니다.

- claude.ai 채팅에서 스킬을 쓸 수 있습니다. 채팅은 로컬 MCP 서버를 띄울 수 없고 PyPI에도 닿지 않으므로, Claude 번들
  스킬에 `server/uv.lock`과 같은 버전의 `python-hwpx`·`python-hwpx-automation`을 원본 그대로 `skills/hwpx/engine/`에
  넣었습니다. MCP 도구가 없으면 스킬이 `chat-engine.md`의 시작 블록으로 이 엔진을 `sys.path`에서 불러오고, ChatGPT 웹판과
  같은 W1~W5 절차(읽기, 문구 바꾸기, 표 칸 채우기, 누름틀 채우기, 새 문서)를 씁니다. `scripts/vendor_claude_engine.py`가
  lock의 wheel을 해시로 대조해 풀고 파일별 해시를 `engine/VENDOR.json`에 남기며, 검증기는 엔진이 lock과 같은지와
  디렉터리 한도(파일당 256 KiB, 플러그인당 512개)를 확인합니다. 런타임 갱신 봇은 lock을 올릴 때 엔진도 다시 풉니다.
  `scripts/claude_chat_sim.py`는 이 경로를 채팅과 같은 조건(엔진 미설치, 인덱스 차단, 읽기 전용 스킬)에서 실행합니다.
- Claude 번들에서 `references/tool-contract.generated.json`(656 KiB)을 뺍니다. 디렉터리 검사기가 256 KiB를 넘는 파일을
  읽지 않아 검토 보류 사유가 됐습니다. 같은 계약의 Markdown판은 그대로 들어 있습니다.

- 스킬이 `.hwp`(HWP 5.0)를 "지원하지 않는 형식"으로 돌려보내지 않습니다. python-hwpx 6.6.0부터 `.hwp`를 같은 문서 모델로
  열고 HWP 5.0으로 다시 쓰므로, SKILL.md·README·`references/api.md`의 낡은 "`.hwpx`만 지원" 문장을 바로잡았습니다.
  automation 7.3.x MCP 도구가 `.hwp` 편집을 거부하면 Python 경로로 같은 작업을 합니다.
- MCP 서버 연결이 실패하면 스킬이 먼저 `uv` 설치 여부를 확인하고 설치 방법을 안내합니다. Claude Code 번들은 `uv`가 없으면
  서버를 시작할 수 없습니다. README 설치 절에도 이 요구 사항을 드러냈습니다.
- Claude 런타임 갱신 봇의 기동 점검이 서버 버전을 `server/pyproject.toml`의 고정값과 비교합니다. 전에는 검증 좌표와
  비교해서, 같은 메이저 안의 새 엔진(core 6.7.0·automation 7.3.2)으로 올리는 첫 갱신이 실패했습니다.

- ChatGPT 플러그인 1.0.2: 스킬 이름을 `hwpx-web`에서 `hwpx`로 바꿉니다(플러그인 안에서는 `python-hwpx:hwpx`로 구분됩니다).
  스킬 설명과 플러그인 설명을 핵심만 남겨 줄이고, 단독 스킬 ZIP 이름을 `python-hwpx-skill-<버전>.zip`으로 바꿉니다.
- ChatGPT 플러그인 1.0.1: 공식 패키징 문서(Package your plugin, Submit plugins) 현행에 맞춰 다시 묶습니다.
  기본 목록 필드(짧은·긴 설명, 시작 프롬프트)는 영어로 두고, 한국어는 `extensions.com.openai.publication.translations.ko-KR`로
  옮깁니다. 이식형 매니페스트에서 `skills` 필드를 뺍니다(`skills/`는 자동 인식). 릴리스 노트를 매니페스트에 넣어 업로드 때
  자동으로 채워지게 합니다. skills-only 플러그인은 심사 테스트 사례와 데모 영상이 필요 없습니다. 포털 사전 검사기는
  기본 목록 필드의 한글, 번역문 길이, 훅·앱 참조, 패키지 안의 심사 자격 증명 필드를 확인합니다.
- Claude Code 번들이 관리 런처 대신 잠긴 런타임을 씁니다. `.mcp.json`은
  `uv run --frozen --project ${CLAUDE_PLUGIN_ROOT}/server hwpx-automation-mcp`를 실행하고,
  `server/pyproject.toml`·`server/uv.lock`은 검증 좌표(core 6.6.0·automation 7.3.1)를 전이 의존까지
  해시로 고정합니다. 가상환경은 플러그인 폴더의 `server/.venv`에 생깁니다(서버 env에 `UV_*` 설정을 두지
  않습니다 — 디렉터리 규칙상 패키지 저장소 우회로 봅니다). Claude 플러그인 디렉터리의 버전 고정 규칙을
  맞추기 위한 변경이며, Codex·OpenClaw·Hermes는 그대로입니다. `.claude-plugin/icon.svg`와 마켓플레이스
  설명을 추가했습니다.
- 사용자 컴퓨터가 하던 창 안 자동 갱신은 CI 봇이 맡습니다. `claude-runtime-refresh` 워크플로가 매일
  (`scripts/refresh_claude_runtime.py`) PyPI에서 설치 창(현재 버전 이상, 다음 메이저 미만) 안의 최신
  core·automation을 찾아 고정값과 `uv.lock`, Claude 플러그인 버전 문자열을 바꿉니다. 후보 브랜치에서 전체
  Tests 워크플로가 통과할 때만 main에 fast-forward합니다. 검증 좌표와 같은 조합이면 플러그인 버전은 트레인
  버전 그대로이고, 더 새 조합이면 `2.4.0+core.X.automation.Y` 형태가 되어 Claude Code가 업데이트로 받습니다.
  검증기는 고정값이 창 안인지, lock이 고정값과 같은지, 버전 문자열이 규칙대로인지 확인합니다.
- ChatGPT용 skills-only 플러그인을 빌드합니다(#42). `scripts/build_chatgpt_skill.py`가 `packaging/chatgpt/`에서
  `dist/python-hwpx-plugin-<버전>.zip`(루트 `plugin.json` + `skills/hwpx/`)과 같은 스킬의 단독 ZIP을 만듭니다.
  스킬은 `.hwpx`와 `.hwp`(HWP 5.0) 문서를 같은 절차로 다루고(`.hwp`는 `.hwp`로 저장), python-hwpx·python-hwpx-automation과 의존 패키지 wheel을 PyPI 원본 그대로(sha256 고정) 담아
  `--no-index`로만 설치하고, automation 의존이 없는 환경에서는 core만 설치해 알립니다. 웹 스킬 버전은
  `packaging/chatgpt/sources.json`에 따로 둡니다(1.0.0).
- `scripts/check_openai_plugin_zip.py`는 OpenAI 플러그인 포털의 제출 규칙(필드 길이, 아이콘, HTTPS URL,
  skills-only의 MCP 설정 금지, `policy.products`)을 제출 전에 확인합니다. `scripts/chatgpt_sandbox_sim.py`는
  Python 3.12·인덱스 차단·읽기 전용 스킬 폴더에서 작업 절차의 코드 블록 전부를 한/글이 저장한 공개 문서에 실행합니다.
- 플러그인 목록에 필요한 개인정보처리방침(`PRIVACY.md`)과 이용약관(`TERMS.md`)을 추가합니다.

- Hermes·OpenClaw 설치 안내의 서버 등록 예시가 `HWPX_SKILL_VERSION`을 1.0 트레인 때 값인 `1.0.0`으로 남겨 두던 것을
  현재 플러그인 버전으로 고칩니다. 검증기는 이제 두 안내의 이 값이 플러그인 버전과 다르면 실패합니다.

## [2.4.0] - 2026-09-28

automation 7.3.1과 core 6.6.0 위에서 검증한 조합입니다. automation은 다른 환경에서 한컴 렌더를 부르는
`hwpx render-pdf` 명령을 더하고, 빌더·누름틀·쪽 방향을 한/글이 여는 대로 씁니다. 빌더 메타데이터는
이제 본문이 아닌 문서 정보에 들어갑니다. core는 HWP 5.0(`.hwp`) 읽기·쓰기와 템플릿·양식을 공개
API로 다루는 기능을 더했습니다. MCP 도구 계약(`5e5c23651f92785a`)은 그대로입니다.

- Verify against the `python-hwpx 6.6.0` / `python-hwpx-automation 7.3.1` pair; the launcher's verified channel pins it and the install window starts there (`>=6.6.0,<7`, `>=7.3.1,<8`).
- Keep the skill contract floor at core `>=6.5.0` / automation `>=7.2.0`; the tool contract `5e5c23651f92785a` (128/136/29) is unchanged.
- Regenerate the four host bundles; the published 6.5.0 / 7.2.0 / 2.3.0 stack remains currentPublic.
- automation 7.3.1부터 빌더 메타데이터가 본문 대신 문서 정보에 들어갑니다. 정부보고서 예제 두 개와 빌더 예제는
  보일 제목을 본문 첫 블록으로 직접 두고, 빌더 quickcheck는 제목을 문서 정보(7.2.0은 본문 `제목:` 문단)에서
  확인합니다. 생성 안내에도 이 차이를 적었습니다.
- OpenClaw·Hermes 배선을 `uvx` 임시 환경에서 `uv tool install` 고정 환경으로 바꿉니다. 버전 조합이 바뀔
  때마다 uv 캐시에 고아 가상환경이 쌓이던 문제를 막고, `uv tool upgrade` 갱신·`uv cache prune` 정리와
  예전 `--refresh` 계열 인자 제거 안내를 추가했습니다. 검증기는 두 템플릿이 다시 `uvx`로 기동하면 실패합니다.
- 검증기 보강: Codex `env_vars` 필수 목록을 한곳에 고정하고 누락 이름을 보고합니다. 동기화 기록의
  `transformed` 플래그는 빌드 설정과 일치해야 하며, 변환되지 않은 파일은 템플릿과 번들이 바이트 단위로
  같아야 합니다.
- CI: 포크 PR에는 저장소 변수가 전달되지 않으므로, 포크 PR에 한해 이 트리가 선언한 후보 스택의 공개 릴리스
  태그 커밋으로 테스트합니다. 태그가 아직 없으면 유지보수자 디스패치를 안내하며 실패합니다. 같은 저장소의
  실행은 기존처럼 명시 후보 ref가 없으면 실패합니다.

## [2.3.0] - 2026-09-21

검증한 기존 문서 편집 범위와 시각 검토의 한계를 명시합니다. 과거 셀 채움
페이지 흐름 사례 두 건의 글자 가림은 아직 남아 있습니다.

- Require the local `python-hwpx 6.5.0` / `python-hwpx-automation 7.2.0` candidate pair for the new preservation and table-flow behavior.
- Document revision-bound editing, local picture replacement, and truthful render-review handoff.
- Regenerate the four host bundles at contract `5e5c23651f92785a`; the published 6.4.0 / 7.1.0 / 2.2.0 stack remains currentPublic.

## [2.2.0] - 2026-09-09

- Integrate core 6.4.0 and automation 7.1.0 with an explicit unpublished candidate state and unchanged public coordinates.
- Document bounded existing-document navigation and preservation/visual verification separately; regenerate all four host bundles.


## [2.1.0] - 2026-09-07

- Codex 런처 보강: Codex도 공통 관리 런처를 실행하고 verified·후보 검증·상태 파일을 공유합니다. advanced/렌더 설정 전달, 릴리스 상태 기록, 실행 중 버전과 준비된 세대 구분을 보강했습니다.

automation 7.0.4를 검증 좌표·설치 하한으로 지정합니다.

3스택 자동 갱신 트레인(검증된 플로어 핀). 스킬 계약·도구 표면·계약 해시 `8c278ebd5becba08`은 그대로입니다.

- **핀 정책 변경**: `exact-candidate` → `verified-floor`. 번들 런처는 검증 좌표
  이상, 같은 메이저 안의 최신 조합(`python-hwpx[preview]>=6.3.0,<7` ·
  `python-hwpx-automation[mcp,oracle]>=7.0.4,<8`)을 설치하고, 기동 시 점검 간격(기본 24시간)이 지나면 백그라운드에서
  새 세대를 빌드·자기검증한 뒤 원자적으로 교체합니다. 이미 준비된 런타임의 기동은 네트워크를 기다리지
  않고, 검증에 실패한 후보는 절대 활성화되지 않으며, 기존 세대는 실행 중 프로세스를 보호하기 위해 자동 삭제하지 않습니다.
  `HWPX_STACK_AUTO_UPDATE=0`(끄기), `HWPX_STACK_UPDATE_INTERVAL_HOURS`(기본 24),
  `HWPX_STACK_CHANNEL=verified`(검증 좌표 고정).
- 런타임 상태 `update-state.json`을 `HWPX_STACK_UPDATE_STATE`로 서버에 전달합니다.
  automation 7.0.4는 `mcp_server_health().stackUpdate`로 보고하고, SKILL.md는 새
  플러그인 번들이 있으면 호스트별 갱신 명령을 한 번 안내합니다.
- 런처 런타임 레이아웃이 `envs/<fingerprint>/gen-<core>-<automation>/` + `current`
  포인터로 바뀝니다. 기존 `envs/<fingerprint>/` 단일 venv는 그대로 두어도 무해하며
  첫 기동에서 새 레이아웃이 빌드됩니다(`.hwpx-mcp-runtime`를 지우면 공간이 회수됨).
- OpenClaw·Hermes 배선은 설치 창으로 이동했고, `uvx`가 스스로 갱신하지 않는다는 점과
  수동 갱신 명령을 문서화했습니다.

## [2.0.3] - 2026-09-03

Claude Code 번들 런처 수리 패치입니다. 코어·automation 핀(`python-hwpx[preview]==6.3.0` ·
`python-hwpx-automation[mcp,oracle]==7.0.3`), 스킬 내용, 도구 표면, 계약 해시
`8c278ebd5becba08`은 그대로입니다.

- **수리**: Claude Code 번들 런처(`scripts/hwpx-automation-mcp`)가 런타임 venv를
  새로 만들 때마다 `installed HWPX stack version mismatch … 'python-hwpx': '6.3.0' !=
  … '6.0.2'`로 종료해 MCP 서버가 뜨지 않던 결함을 고쳤습니다 (#26). 2.0.1·2.0.2의
  모든 신규 설치와 플러그인 업데이트가 이 지점에서 실패했습니다. 기대 버전을
  손으로 전진시키는 리터럴 대신 설치 핀(`==X` 또는 로컬 휠 파일명)에서 파생하고,
  릴리스 게이트 `clean_install_smoke.py`가 기대 버전을 env로 주입해 결함을 가리던
  경로를 제거했습니다. 리터럴이 다시 들어오면 validator와 테스트가 실패합니다.
- Codex 번들 `.mcp.json`과 OpenClaw·Hermes 배선, 런처의 `uvx` 폴백에서 기동마다
  붙던 `--refresh-package` 두 개를 제거했습니다 (#23). 핀이 정확 고정이라 동작은
  같고, 세션 시작마다의 PyPI 왕복과 오프라인 하드 실패만 사라집니다. 최초 venv
  빌드의 1회성 refresh는 유지합니다.
- Codex 번들 `.mcp.json`에 `env_vars` 전달 목록을 추가했습니다. Codex는
  화이트리스트에 없는 환경 변수를 MCP 서버 자식 프로세스에 전달하지 않으므로,
  사용자가 셸에 export한 `HWPX_AUTOMATION_CHROME_PATH`(6.x 레거시 별칭
  `HWPX_MCP_CHROME_PATH` 포함)가 이제 서버까지 전달되어 `render_preview`
  스크린샷 백엔드 차단이 해소됩니다 (#19, 기여 @Jaempark).

## [2.0.2] - 2026-08-22

core 6.3.0(왕복 충실도 트레인)·automation 7.0.3을 따라가는 핀 범프
릴리스입니다. 스킬 내용·도구 표면은 그대로이고 계약 해시는
`8c278ebd5becba08`로 이동합니다(floor-only 델타 — `minPythonHwpx`
6.0.2 → 6.3.0, 도구 136 불변).

- 번들 설치 핀이 `python-hwpx[preview]==6.3.0` ·
  `python-hwpx-automation[mcp,oracle]==7.0.3`으로 전진합니다 — instid
  속성명 수리(core #88·automation #101: 각주/미주 복제 시 인스턴스 ID
  재발급, 실한컴 파일의 각주 식별)·hp:audio 분류 정직화(core #89)·표
  정렬 프리미티브 `reorder_rows`가 플러그인 설치 경로에 전달됩니다.
- 공개 왕복 충실도 지표 신설: 실한컴 저장본 76건 무편집 왕복 실질 변화
  0 · 재개봉 판정 가능 73/73 무손상 (corpus-metrics 페이지).

## [2.0.1] - 2026-08-16

automation 7.0.2 패치를 따라가는 핀 범프 릴리스입니다. 스킬 내용·도구
표면·계약 해시(`34a91560759dc47a`)·플로어는 그대로입니다.

- 번들 설치 핀이 `python-hwpx-automation[mcp,oracle]==7.0.2`로
  전진합니다 — Windows에서 모든 저장이 `WORKSPACE_PATH_CHANGED`로
  실패하던 결함 수정(automation #98)과 클라이언트 업로드 경로
  (`/mnt/user-data/...`) 안내 에러(automation #75, 기여 @adity982)가
  플러그인 설치 경로에도 전달됩니다.
- 코어 핀은 `python-hwpx[preview]==6.1.0` 그대로입니다.

## [2.0.0] - 2026-08-04

엔진 완전성 트레인입니다. 스킬 계약의 도구 어휘는 그대로이고(128/136/29
불변), 스택이 major로 이동합니다 — 핀 `python-hwpx 6.0.0 ·
python-hwpx-automation 7.0.1`, 계약 해시 `34a91560759dc47a`(플로어 전진만으로
이동: minPythonHwpx 6.0.0 · minAutomationVersion 7.0.0 · minSkillVersion
2.0.0).

### 상류 반영

- python-hwpx 6.0.0: 루트 표면 102→34, 도메인 네임스페이스
  (`doc.notes`/`fields`/`shapes`/`styles`/`page`), 스타일 이름 해석,
  `add_heading`, 단일 반환 규약, 공개 경로 typed error 100%. 5.x 루트
  이름 79개는 deprecation shim으로 7.0까지 유지됩니다.
- python-hwpx-automation 7.0.1: 전 콜사이트가 6.0 네임스페이스 표면으로
  이동(`DeprecationWarning`=테스트 실패 게이트), compat 셸은 ==7.0.1 위임.
- 동봉 tool-contract 참조를 7.0.0 계약으로 재생성했습니다.

### 주의

- [1.8.0]은 발행되지 않았습니다 — release-approved 후보 상태에서 이
  트레인에 흡수되었고, 그 정직성 수리 내용은 아래 항목과 상류 CHANGELOG에
  그대로 남아 있습니다. 마지막 공개 스택은 `5.7.0 / 6.7.1 / 1.7.0`입니다.

## [1.8.0] - 2026-08-03 (unpublished — absorbed into 2.0.0)

정직성 트레인입니다 — 스킬 계약(도구 어휘·라우팅)은 그대로이고, 스택 핀이
`python-hwpx 5.8.0 · python-hwpx-automation 6.8.0`(계약 `6ba7bc0ca7226f2f`)으로
전진합니다.

### 고쳐짐

- `hwpx.builder` import를 안내하던 참조 3곳(라우팅 표·API 레퍼런스·결재란
  규칙)을 실재 경로(`hwpx_automation.office.authoring.builder`)로 정정했습니다
  — 문서를 따라 하면 `ImportError`가 나던 상태였습니다.
- "각주는 한컴 렌더 미지원" 지시를 삭제했습니다 — core 5.5.0 트레인에서
  수리·실한컴 검증된 기능을 문서가 억누르고 있었습니다.

### 상류 반영

- 동봉 tool-contract 참조를 6.8.0 계약으로 재생성했습니다(도구 수 불변
  128/136/29, 해시는 플로어 전진만으로 이동).
- 상류 정직성 수리(영수증 무결성·자기서술 검증기·코퍼스 v3 재측정)는 core
  5.8.0/automation 6.8.0 CHANGELOG를 참조하십시오.

## Unreleased

## [1.7.0] - 2026-08-03

양식개체·기안문 장르 트레인 — 핀은 `python-hwpx[preview]==5.7.0` ·
`python-hwpx-automation[mcp,oracle]==6.7.1`(계약 128/136/29 @
`98510af22d13899c`)입니다.

### 추가
- **기안문 서식 저작 라우팅**: 별지 제1호서식(일반기안문)·제2호서식
  (간이기안문)을 `compose_official_draft`/`compose_simple_draft` →
  `validate_document_plan` → `create_document_from_plan`으로 안내합니다.
  `references/workflows-authoring.md`에 두뇌가 판정할 항목(수신 형태·내부결재·
  결재자 목록·전결/대결·공개구분)과 규정 불변식 3종(결재란 가변 N·결문 라벨
  미인쇄·`[ ]`+√ 관례)을 정리했습니다.
- **체크박스 경계 안내**: 한컴 체크박스 양식개체는 **공문서가 아닌** 서식에
  쓰며, 공문서 선택 항목은 `[  ]`+√ 텍스트를 씁니다(시행규칙 별표 4 제10호).

### 정직 경계
- 기안문 본문 글꼴·글자 크기와 행 높이 mm는 법령이 정하지 않습니다 — 프리셋
  기본값이며 규정 근거로 주장하지 않습니다.
- document_plan 문단 `align`이 산출물에 반영되지 않는 알려진 결함이 있어,
  가운데 정렬은 생성 후 `set_paragraph_format`으로 맞추도록 안내합니다.

## [1.6.0] - 2026-08-03

에이전트 계약 표면 트레인 — 핀은 `python-hwpx[preview]==5.6.0` ·
`python-hwpx-automation[mcp,oracle]==6.6.1`(계약 126/134/29 @
`19898dba41495c47`)입니다.

### 추가
- **`run_edit_plan` 라우팅**: SKILL.md 케이스 표에 "부분 적용이 허용 안 되는
  바이트-스플라이스 다단 편집 → 계획 1파일(dry_run 승인 루프)" 행을
  추가했습니다. `references/workflows-editing.md` §5-b가 판단 규칙(두뇌=스킬·
  손=계획)·원자성 계약·`hwpx://schemas/edit-plan-v1` 리소스 구독을 안내합니다.
- **MCP resources 구독**: 계약 문서 4종(support-matrix·recipes-traversal·
  mutation-semantics·known-traps)과 스키마 4종을 도구 호출 없이 리소스로
  읽을 수 있습니다.

### 변경
- `run_edit_plan`은 `apply_table_ops`/`apply_body_ops`와 같은 skill-required
  등급입니다(28→29).

## [1.5.0] - 2026-08-02

운영계획 zero-base 저작 트레인(automation 6.5.0, 계약
`f61d2c60c0aa0413`, 기본 125/고급 133/스킬 필수 28). 브리프만으로
장르-충실 운영계획서를 백지 합성 — 섹션칩(`compose_section_chip`)·표-기반
박스 조직도(`add_boxed_org_chart`)·장르 문법 조회(`get_genre_grammar`)와
`style_preset="genre:operating_plan"`(뱅크-구동 타이포).

- 라우팅: SKILL.md 운영계획 행 + `references/workflows-authoring.md`
  zero-base 판단 블록(변주 슬롯·inline 칩 번호 위임·accent 후처리).
- 번들 핀 갱신: `python-hwpx[preview]==5.5.0` ·
  `python-hwpx-automation[mcp,oracle]==6.5.0`.

## [1.4.1] - 2026-08-02

각주/미주 렌더 계약 수리 트레인(core-only — automation 6.4.2·계약
`dbdbdfaac26148b7` 불변). core 5.5.0은 실한컴 gold 리버스로 각주 방출을
수리해 **실한컴에서 각주가 실제로 그려지고**, 리더가 실한컴산 문서의
ctrl-래핑 각주를 읽습니다.

- 번들 핀 갱신: `python-hwpx[preview]==5.5.0` ·
  `python-hwpx-automation[mcp,oracle]==6.4.2`.

## [1.4.0] - 2026-08-01

표 서식·저작 기본값 수리 트레인. `format_table` 테두리·음영 확장
(automation 6.4.0, 계약 `dbdbdfaac26148b7`, 기본 122/고급 130/스킬 필수
28) — `border_type`(OWPML 선 종류 어휘, 밖은 typed 거부)·`border_color`·
`border_width`·`fill_color`·`row`/`col` 셀 단위 적용. core 5.4.0은 표
기본값(셀 안여백 510/141·본문폭·중첩=부모 셀 폭), 목록 paraPr 비상속,
하이퍼링크 파랑/밑줄 관례, 첨자 offset 부호 정정, `ensure_run_style`
확장 7종을 담는다.

- 라우팅: SKILL.md 표 행 확장 + `references/workflows-editing.md` 테두리·
  음영 판단 규칙(표 단위 vs 셀 단위·DASH 렌더 패턴 주의).
- 번들 핀 갱신: `python-hwpx[preview]==5.4.0` ·
  `python-hwpx-automation[mcp,oracle]==6.4.0`.

## [1.3.0] - 2026-07-31

차트 생성 트레인. `add_chart` 도구(automation 6.3.1, 계약
`236f8ea855c875fe`, 기본 122/고급 130/스킬 필수 28)로 데이터 시리즈를
네이티브 차트(막대·꺾은선·원)로 삽입한다 — ECMA-376 chartML만 저장하고
실한컴이 그대로 그리며(OLE 폴백 없음), 밖의 유형은 typed 거부.

- 라우팅: SKILL.md 차트 행 + `references/workflows-authoring.md` 차트 삽입
  판단 규칙(유형 제한·시리즈 정합·배치 주소·시각 확인).
- 번들 핀 갱신: `python-hwpx[preview]==5.3.0` ·
  `python-hwpx-automation[mcp,oracle]==6.3.1`.

## [1.2.0] - 2026-07-31

수식 저작 트레인. `add_equation` 도구(automation 6.2.1, 계약
`342cf672f29cd183`, 기본 121/고급 129/스킬 필수 28)로 LaTeX 수식을 네이티브
`<hp:equation>`으로 삽입한다 — 렌더 검증된 토큰셋 밖은 typed 거부(무음 근사
없음), 응답의 `readerLatex`가 자기 왕복 증거.

- 라우팅: SKILL.md 수식 행 + `references/workflows-authoring.md` 수식 삽입
  판단 규칙(커버리지 밖 대응·왕복 확인·표 셀 배치·줄높이 주의).
- 번들 핀 갱신: `python-hwpx[preview]==5.2.0` ·
  `python-hwpx-automation[mcp,oracle]==6.2.1`.

## [1.1.0] - 2026-07-31

누름틀 필드 저작 트레인. `add_form_field` 도구(automation 6.1.0, 계약
`ac1a422376b5ac84`, 기본 120/고급 128/스킬 필수 28)로 양식 수명주기
(create→list→fill→verify)가 한컴 수동 준비 없이 자급된다.

- 번들 핀 갱신: `python-hwpx[preview]==5.1.0` ·
  `python-hwpx-automation[mcp,oracle]==6.1.0`.
- `references/workflows-forms.md`: 누름틀 생성 판단 규칙(이름=선택자·안내문
  미인쇄·배치 주소 3형·생성 직후 왕복 확인) 추가.
- generated tool-contract 참조 재생성(128 도구), task-eval 프로파일
  `current-1.1.0` 회전.

## [1.0.1] - 2026-07-31

core `python-hwpx 5.0.2` repin 트레인. automation은 `6.0.4` 그대로이고 MCP
계약 해시도 `0ce938371f0b55a6`으로 불변이다(core-only 패치 + 핀 추종).

### Changed
- 번들 핀 갱신: `python-hwpx[preview]==5.0.2` (5.0.2 = 조용한 첫 실행
  경고 픽스 + Python 3.13/3.14 공식 지원 + 릴리스 검증기 수정).
- `references/api.md` 시그니처 기준을 5.0.1 실측으로 현대화(드리프트 2건
  교정: `add_table`의 `inherit_style`, `set_cell_text`의 fit 계약).
- 검증기의 트레인 락 상수(previous public train)를 2026-07-28 발행 트레인
  (5.0.1/6.0.4/1.0.0)으로 전진, task-eval 프로파일 `current-1.0.1` 추가.

## [1.0.0] - 2026-07-28

5.0 스택 트레인. 발행 당시 직전 공개 스택은
`python-hwpx 4.2.0` / `hwpx-mcp-server 5.1.0` / `hwpx-plugin 0.8.0`이었다.
후보에서는 `python-hwpx` 5.0이 응용 워크플로를 내려놓고
`python-hwpx-automation` 6.0이 그 유일한 소유자가 된다. 스킬의 라우팅 정책 자체는 바뀌지 않았다 —
바뀐 것은 core 직접 import 대안이 더 이상 존재하지 않는다는 사실이다.

### Changed — BREAKING
- 후보 스택 핀 갱신: `python-hwpx[preview]==5.0.0` ·
  `python-hwpx-automation[mcp,oracle]==6.0.0`. 정식 MCP 콘솔은
  `hwpx-automation-mcp`이고, `hwpx-mcp-server` 배포/import/콘솔은 6.x
  호환 표면이다. 계약 `429cb6706323e762` → `0ce938371f0b55a6`
  (119/127/28 불변 — 이름·순서·스키마·분류·오류계약 전부 동일).
  검토 중이던 `e592ede5b0eb1a35`는 advanced 환경변수 안내가 옛 이름만
  가리킨 후보였고, `9abec41b740f3e0e`는 `minAutomationVersion`을 정식
  이름으로 싣기 전 후보였으므로 둘 다 발행하지 않고 supersede했다.
- 새 4-host 설정의 local key를 `hwpx`, bundle launcher를
  `scripts/hwpx-automation-mcp`로 통일했다. 기존 `hwpx-mcp-server` key와
  `scripts/hwpx-mcp-server`는 각각 명시적 기존 설정 override와 canonical
  launcher 위임 wrapper로만 6.x에서 유지한다. FastMCP 이름은 별개인
  `python-hwpx-automation`이다.
- 4.x 호환 창 안내 문서 7종을 완료된 이행 하나
  (`references/migration-core-5.0.md`)로 대체했다. 이미 끝난 이행을 아직
  진행 중인 것처럼 설명하는 문서를 남기는 것이 코드네임을 지우는 것보다 나쁘다.
- 워크플로별 최소 버전 표기(`hwpx-mcp-server>=4.3.0` 등)를 제거했다. 스킬 계약의
  바닥이 6.0.0인 이상 지원되는 어떤 설치에도 4.3.0은 없으므로, 그 문장은
  안내가 아니라 오해만 만든다. 도구 존재 확인은 `mcp_server_health()`로 한다.

### Fixed
- **README·`references/api.md`의 버전 표가 낡아 있었다.** "최소 호환 버전"은
  core `>=4.2.0` / MCP `>=5.1.0`을, api.md의 "플러그인 설치 핀"은
  `==4.2.0`/`==5.1.0`을 가리켰다 — 두 파일 사이에서도 서로 어긋났고, api.md를
  따라 설치하면 이 스킬이 지원하지 않는 조합이 된다. `product-identity.json`은
  줄곧 옳은 값을 담고 있었지만 아무도 대조하지 않았기 때문에 통과했다.
  이제 대조하는 테스트가 있다.
- SKILL.md에서 마이그레이션 참조 항목이 라우팅 표 한가운데에 들어가 표를
  깨뜨리던 것을 참조 목록으로 옮겼다.
- `hwpx.presets`·`hwpx.builder`를 import하던 예제 2개를 MCP 소유자 경로로
  바꿨다. 자기 예제가 돌지 않는 스킬은 예제가 없는 것만 못하다.

## [0.8.0] - 2026-07-22

### Added
- 평가계획 실채움 워크플로(`references/workflows-evalplan.md`) — 빈 양식 + 검토용 MD를
  `apply_evalplan_fill(phase="clean")` 한 경로로 잔존물 없이 채우는 두뇌 판단(J1~J6).
### Changed
- 스택 핀 갱신: `python-hwpx[visual,preview]==4.2.0` · `hwpx-mcp-server==5.1.0`. 계약 429cb6706323e762.

## [0.7.1] - 2026-07-21

### Changed
- 스택 핀 갱신: `python-hwpx[visual,preview]==4.1.1` (form-fill 차등 판정기
  테두리 기반 교정 — `verify_form_fill` 계열 게이트의 허위 shape/overflow 실패
  제거, 산출물 불변). `hwpx-mcp-server==5.0.0` 유지.

## [0.7.0] - 2026-07-21

### Changed
- 5.0 경계 가이드 이주: `hwpx-mcp-server` 5.0.0에서 제거되는 stub 5종
  (`plan_edit`/`preview_edit`/`apply_edit`/`analyze_quality_generation`/
  `apply_quality_generation`)에 대한 스킬 가이드 참조를 canonical
  `apply_document_commands`·`create_document_from_plan`·`inspect_document_quality`
  경로로 전량 이주했다. 1군(`fill_form_field`,
  `analyze_template_formfit`/`apply_template_formfit`) 문구를 "관찰 릴리스"에서
  "DEPRECATED — 5.0 경계 확정(동작 유지, 제거는 다음 major)"로 갱신했다. 2군
  (`apply_edits`/`fill_by_path`/`create_comparison_table_document`)은 분류 불변,
  교육 경로만 canonical로 이주했다.
- 신설 [`references/migration-mcp-5.0.md`](references/migration-mcp-5.0.md) — 제거 5종
  대체표 + 1군 DEPRECATED 공지 + 2군 권장 경로.

## [0.6.8] - 2026-07-21

### Notes
- `v0.6.7`은 보존 태그입니다 — 당시 핀 `hwpx-mcp-server==4.4.0`이 릴리스 게이트
  실패로 PyPI에 발행되지 않아 설치가 해석 단계에서 실패합니다(잘못된 비트가
  설치되지는 않음). 본 0.6.8이 `==4.4.1`로 복구한 대표 릴리스입니다.

## [0.6.7] - 2026-07-21 (보존 태그)

### Added
- `references/workflows-preview.md`: 한컴 없이 스크롤 통독하는 문서 프리뷰
  워크플로 — `render_preview(viewer=true)` 계약(`hwpx-mcp-server>=4.4.0`),
  3단 수식 fail-closed 의미, 환경별 전달(Artifact/로컬 open), 정직 티어 보고.

### Changed
- Repins the bundle to `python-hwpx[visual,preview]==3.8.0`(수식 MathML 렌더
  포함) and `hwpx-mcp-server==4.4.0`. Contract hash `c89cbc5f98eb5367`
  (additive-only delta: render_preview optional `viewer` param — proof in the
  server repo's `docs/tool-contract-delta-4.4.0.json`).

## [0.6.7] - 2026-07-21

### Notes
- `v0.6.5`는 버전락 테스트 미갱신(red 스위트)으로 보존된 태그입니다 — 번들
  내용의 기능 결함은 없으며 마켓플레이스 산출물은 본 0.6.7이 대표합니다.

## [0.6.5] - 2026-07-21 (보존 태그)

### Changed
- Repins the bundle core to `python-hwpx[visual,preview]==3.8.0` — the Safe Write
  Contract release: explicit write mode(patch|rebuild|auto), mutation-report/v1
  receipts, no-silent-fallback(PreservationDowngradeError), 공개 지원 매트릭스.
  `hwpx-mcp-server` stays `==4.3.2`; contract hash unchanged.

## [0.6.5] - 2026-07-21

### Changed
- Repins the bundle MCP server to `hwpx-mcp-server==4.4.0`, which ships the
  degenerate-cwd workspace fallback fix: GUI MCP clients (Windows Claude
  Desktop 등) that launch the server from a system directory now get an
  actionable `HWPX_MCP_WORKSPACE_ROOTS` configuration error instead of every
  path being rejected. Core stays `python-hwpx[visual,preview]==3.8.0`; contract hash
  unchanged.

## [0.6.5] - 2026-07-20

### Changed
- Repins the bundle core to `python-hwpx[visual,preview]==3.8.0` (structural
  form-fill fix: inline-control width modeled, impossible fills are typed
  refusals; silent breakage 47%->16.7% on the wild differential).
  `hwpx-mcp-server` stays `==4.3.0`, contract hash unchanged.
- `references/workflows-bulk-compare.md`: the honest-limit guidance now says
  control-sharing cells are refused by design (pick the intended value cell)
  and multi-page form fills should go through a render gate.

## [0.6.5] - 2026-07-20

### Changed
- Repins the bundle core to `python-hwpx[visual,preview]==3.8.0` so the installed
  surface reaches the height-budget fit engine (form-fill shrink and
  typed overflow refusal are now real, reachable via `mail_merge`'s
  `fit_mode`). `hwpx-mcp-server` stays `==4.3.0` and the contract hash is
  unchanged (`f82caecbcfc742e9`) — no MCP change. Replay profile renamed to
  `current-0.6.8`.

## [0.6.5] - 2026-07-19

### Changed
- Repins the bundle core to `python-hwpx[visual,preview]==3.8.0` — the exact stack the
  M9 published-corpus measurement ran on (open 476/476 all-pass, per-axis
  reports; see the core repo's `docs/corpus-metrics.md`). `hwpx-mcp-server`
  stays `==4.3.0` (contract `f82caecbcfc742e9` unchanged, floor `>=3.3.1`
  admits 3.6.0). The deterministic replay profile moves to `current-0.6.8`.
- Core `v3.4.0` is a preserved failed tag (prepublish hygiene gate); 3.6.0 is
  the recovery release this bundle pins.

## [0.6.0] - 2026-07-18

### Changed
- Migrates the tier-1 facade guides to the canonical form-fill trio
  (`analyze_form_fill` → `apply_form_fill` → `verify_form_fill`): the
  `analyze_template_formfit`/`apply_template_formfit` tutorial in
  `references/api.md` shrinks to a compatibility note, `fill_form_field` is
  documented as observation-only (native-field fills are expressed as
  canonical-plan `nativeField` operations), and the legacy MCP form-fit
  example is replaced by `examples/08_mcp_canonical_form_fill.md`. The three
  tools stay installed and functional; demotion is deferred to the next major
  after observing consumption. `examples/08_template_formfit.py` remains as
  the labelled compatibility regression gate (`quickcheck --template-formfit`).
- Documents `apply_table_ops`/`apply_body_ops` as public low-level primitives
  (promoted out of the compatibility-facade table in MCP 4.3.0); form filling
  still routes through the single canonical transaction.
- Repins the bundle stack to `python-hwpx[visual]==3.3.1` ·
  `hwpx-mcp-server==4.4.0` (contract hash `f82caecbcfc742e9`, surface
  unchanged at 121 default / 132 advanced / 28 skill-required) and renames the
  deterministic replay profile to `current-0.6.0`.

## [0.5.1] - 2026-07-18

### Note
- Recovery release. The `v0.5.0` tag was cut before the MCP `v4.2.0`
  prepublish failure surfaced, so its bundles carried a stale generated
  contract document and its CI pinned the previous stack. `v0.5.0` is
  preserved as failure history and was never announced to the marketplace as
  current; 0.5.1 is the actual public release, pinned to the recovered
  `hwpx-mcp-server 4.2.1` at contract `fff2c9093ca4677b`.

### Changed
- The task-eval harness now hard-fails when `hwpx_mcp_server.server` fails to
  import for any reason other than a missing FastMCP SDK. A broken or
  mismatched sibling stack previously degraded to the fallback adapter and
  reported a plausible-looking 0/44 score; it now raises an explicit
  environment error instead.
- Replaced stale internal-stage `hwpx-mcp-server>=4.0.0` contract labels in SKILL.md
  and the toc/reading/exam workflow references with the current declared floor
  (stage labels age; version floors stay true).
- Publishes the 0.5.1 triplet pins: `python-hwpx==3.3.0`,
  `hwpx-mcp-server==4.2.1`, plugin `0.5.1`. The tool surface stays exactly
  121 default / 132 advanced / 28 skill-required; the contract hash moves to
  `fff2c9093ca4677b` purely through the version coordinates embedded in the
  canonical payload.
- The MCP floor gains an exact SDK pin (`mcp==1.28.1`), a zero-import-cycle
  architecture baseline, and bounded optional-oracle waits
  (`HWPX_ORACLE_STRUCTURAL_ONLY`, `HWPX_ORACLE_BUDGET_SECONDS`, TCC
  reachability probe in core 3.3.0).

## [0.4.0] - 2026-07-17

### Added
- Documents the command-only existing-header story path for
  `apply_document_commands`, allowing body, table-cell, and one simple existing section
  header to commit in the same revision-bound, idempotent transaction without adding an
  MCP tool or changing the public node catalog.
- Adds the release-final `demo/025-runtime-modularization` reference package for the synthetic
  two-section Korean office document, including frozen exact source/output bytes, a replayable
  public MCP request, public-index replay support, and bundled warning-free Hancom evidence.

### Changed
- Publishes the approved triplet as `python-hwpx 3.2.0`,
  `hwpx-mcp-server 4.1.0`, and `hwpx-plugin 0.4.0`; the four generated host bundles pin
  the exact released core and MCP packages after regeneration.
- Requires the same `3.2.0 / 4.1.0 / 0.4.0` minimum stack. Public core 3.1.0 rejects the
  new header path, so retaining the old floor would advertise a capability the declared
  minimum cannot execute.
- Keeps the 121 default / 132 advanced tool-name surface and 28 skill-required tools while
  moving core OXML ownership, MCP handlers, and `HwpxOps` domains behind bounded facades.

### Fixed
- Records the core section-creation contract that copies renderable page layout, keeps
  section stories independent, synchronizes `hh:head/@secCnt`, and fails before mutation
  when a renderable adjacent layout is unavailable.
- Preserves unrelated section bytes, existing header identities, rollback, reopen,
  openSafety, and one-serialization semantics in the installed multi-story transaction.

## [0.3.0] - 2026-07-16

### Removed
- Removes the four repository-QA fixture tools from the public skill routing and generated host bundles:
  `visual_review_fixture`, `visual_repair_fixture`, `run_fixture_benchmark`, and
  `export_fixture_benchmark`. Their synthetic fixtures and runners remain repository-internal regression assets.

### Changed
- Routes ordinary and mixed-anchor forms through one typed `analyze_form_fill` → `apply_form_fill` →
  `verify_form_fill` transaction, while keeping exam and evalplan requests on their explicit specialized paths.
- Adds a machine-readable first-party product identity for released/minimum/pinned versions and maturity vocabulary,
  and publishes the core `3.1.0`, MCP `4.0.0`, and plugin `0.3.0` triplet.
- Renames task-eval output as deterministic direct-call replay and explicitly excludes live-agent routing,
  recovery, and unnecessary-call claims.

### Fixed
- Bundles the previously missing TOC reference, changelog, and product identity in every host artifact and validates
  safe, existing relative Markdown links so broken or traversal links fail closed.
- Refreshes the API reference from obsolete 2.x baseline language to the public
  `3.1.0 / 4.0.0 / 0.3.0` stack.

## [0.2.0] - 2026-07-16

### Removed
- Removes the seven private-practice scenario/campaign tools from the public plugin without compatibility
  aliases. Internal campaign work now belongs to the workspace-private QA harness.

### Changed
- Binds the plugin to `python-hwpx==3.0.0` and `hwpx-mcp-server==3.0.0`. Public document work should use
  `apply_document_commands`, `apply_evalplan_fill`, `scan_form_guidance`, `apply_table_ops`, `apply_body_ops`,
  or `verify_form_fill`; exam, evalplan, form-fill, authoring, editing, verification, workflow, and render routes
  remain public.

## [0.1.31] - 2026-07-15

### Security
- Codex no longer fixes MCP `cwd` to the plugin cache. Its root-independent `uvx` command preserves the
  active thread workspace; Claude keeps its absolute plugin-root launcher while preserving project CWD.
- The bundled launcher builds an exact `python-hwpx==2.29.2` / `hwpx-mcp-server==2.23.1` runtime behind a
  stale-aware concurrency lock, verifies both installed versions, and atomically promotes a full
  plugin/MCP/core/Python-ABI/platform fingerprint. Parallel cold starts cannot observe a partial venv.
- Public bundles drop private/generated benchmark state, generated evidence, and workstation metadata;
  GitHub Actions use immutable commits with CodeQL, dependency review, Dependabot, and runtime SBOM gates.

### Changed
- Raises the bundle contract to `python-hwpx==2.29.2`, `hwpx-mcp-server==2.23.1`, and skill `0.1.31`
  without changing the 133 default / 143 advanced tool names.
- Synthetic benchmark outputs are generated in disposable workspaces. Installed host bundles no longer carry
  duplicate blind packets, routing, scored passes, or result projections.

## [0.1.30] - 2026-07-15

### Added
- typed `.hwpxbp` dump/inspect/repack와 portable/source-bound atomic replay를 안내하는
  `workflows-agent-blueprint` 라우팅. strict fidelity, rollback, lossless/openSafety, 실제 한컴 영수증을
  요구하고 raw XML·resident/watch·OfficeCLI fallback을 금지한다.
- 문서 투영·조회·원자 명령을 하나의 경로로 묶는 agent document workflow와
  `get_document_node`, `query_document_nodes`, `apply_document_commands` 3도구 라우팅.
- 페이지 PNG fixture의 전 페이지 결함 검수, append-only evidence ledger, 최대 3회 안전수정과
  unsafe/unmapped escalation을 안내하는 스킬 라우팅 및 설치 MCP leap-demo 하네스.
- fixture 영수증은 절대 `renderChecked=true` 또는 실한컴 검증으로 승격하지 않는 hard rule.
- 비동기 실한컴 `render_health` → `render_submit` → `render_status`/`render_cancel` 라우팅과
  입력·출력 hash, Hancom build, worker provenance, PDF/페이지 PNG 검증 절차.
- 설치 플러그인 MCP E2E에 4개 render 도구와 honest unavailable/선택적 real-render 게이트 추가.
- 합성 블라인드 qualification fixture: 6개 family의 work order 72개, must-abstain 12개,
  versioned fixture profile 3개와 익명 artifact 216개. 독립 `agent_judge` 2회용 템플릿과 단일 result
  manifest 기반 report/gallery/scorecard projection 및 drift gate를 포함한다.

### Changed
- 공개 결속을 `python-hwpx==2.29.1`, `hwpx-mcp-server==2.23.0`, 스킬 `0.1.30`으로 올리고
  default/advanced ToolSpec을 133/143개로 갱신했다. 이보다 낮은 구성은 capability handshake에서
  fail closed 한다.
- Claude, Codex, Hermes, OpenClaw 번들을 같은 정본 계약과 핀에서 재생성한다.

### Fixed
- 공개 0.1.26/0.1.27이 고정했던 병적인 음수 자간 복구와 SQUEEZE 셀 wrap 안전성을 새 3-stack
  결속에서도 유지한다.

### Note
- core `v2.29.0`은 prepublish 실패 태그로만 보존되고 PyPI/GitHub Release가 없으므로, 실제 공개
  결속은 수정 릴리스 `python-hwpx==2.29.1`을 사용한다.
- 0.1.28/0.1.29는 단계별 로컬 후보였으며 공개 배포 이력이 아니다. 해당 누적 변경은 이 0.1.30
  공개 항목으로 통합한다.

## [0.1.27] - 2026-07-14
### Fixed
- 표 양식의 `SQUEEZE` 셀에 긴 텍스트를 채울 때 한컴이 글자 폭을 겹칠 정도로 압축하던 문제를
  고친 `hwpx-mcp-server==2.18.3`(`python-hwpx>=2.24.1`)을 모든 호스트 런처와 설치 문서에 고정.

## [0.1.26] - 2026-07-13
### Fixed
- 텍스트 교체·문단 추가·표 셀 채움에서 병적인 음수 자간이 새 내용에 전파되어 글자가 겹치던
  문제를 고친 `hwpx-mcp-server==2.18.2`를 번들 런처와 설치 문서에 고정.
- PyPI 릴리스 직후 `uv` 메타데이터 캐시 때문에 스택 릴리스가 전파 대기에서 멈추지 않도록
  패키지 메타데이터를 강제 새로고침.
- 릴리스 계약 검증이 최소 호환 버전과 현재 번들 버전을 동일값으로 오인하지 않고, 현재 버전이
  최소값 이상인지 비교하도록 수정.

## [0.1.25] - 2026-07-10
### Fixed
- FastMCP 2.18.1 핫픽스를 고정해 universal form-fill 7도구가 설치 플러그인 표면에서 실제 호출되도록 복구.
- 런처가 실제 스킬 버전 0.1.25를 capability handshake에 전달하고, clean-install smoke용
  local-editable 비활성화/패키지 override를 지원.
- ToolSpec에서 생성한 default/advanced/필수 도구 API 인덱스를 4호스트 번들에 포함.

## [0.1.24] - 2026-07-09
### Changed
- 번들 런처/MCP 설치 핀을 `hwpx-mcp-server==2.18.0`으로 갱신.


## [0.1.21] - 2026-07-06
### Fixed
- 번들 런처/MCP 설치 핀을 `hwpx-mcp-server==2.16.0`(`python-hwpx>=2.23.0`)으로 갱신. **styled-run 글자속성 픽스**를 배포: `add_paragraph`/`insert_paragraph`/`add_table`가 새 run에 문단 스타일의 글자속성을 실어 준다(기존엔 `charPrIDRef="0"` 기본값 → 0번이 제목용 큰 글자인 양식에서 본문이 통째로 커지는 버그; 예: KACE 투고양식은 charPr 0 = 17pt라 `j-본문` 본문이 17pt로 샜음 → 이제 9pt). 회귀 가드(`_enforce_run_char_pr`)로 재확인. 부수적으로 `hwpx-mcp-server` 2.16.0의 Spec 013 document ingest + Markdown-plan bridge 포함.

## [0.1.20] - 2026-07-03
### Added
- `references/workflows-forms.md` ④ 경로에 **폰트 shrink-to-fit** 안내: `fill_cell`의 `max_lines`로 셀을 N줄 안에 맞게 폰트 축소(열 너비 부족 시 세로 축소). 폼 기본 폰트가 작으면 autofit(가로)이 주력임을 명시.
### Changed
- 번들 런처/MCP 설치 핀을 `hwpx-mcp-server==2.15.0`(폰트 축소맞춤)으로 갱신, `python-hwpx>=2.23.0` 필요.
- README 정비 471→178줄(5개 설치 섹션을 호스트별 1개로 통합, 긴 예제·중복 제거, 버전 최신화).

## [0.1.19] - 2026-07-03
### Added
- `references/workflows-forms.md` ④ 경로에 **열 너비 조정**: `apply_table_ops`의 `autofit_columns`(내용에 맞춰 열너비 재균형, 긴 텍스트의 세로 cramping 완화)·`set_column_widths`(명시적 지정) 안내. 한컴이 행 높이는 자동으로 늘리므로 autofit은 가로 재분배 미용 단계임을 명시.
### Changed
- 번들 런처/MCP 설치 핀을 `hwpx-mcp-server==2.14.0`(열너비 op)으로 갱신, `python-hwpx>=2.22.0` 필요.

## [0.1.18] - 2026-07-03
### Added
- `references/workflows-forms.md` **④ 구조 변경 보존 채움** 경로 (M10): 채우며 표 구조를 바꿔야 하는 양식(안 쓰는 표·열 삭제, 내용에 맞춰 행 증설)을 `apply_table_ops`(fill_cell + delete_column/delete_row/delete_table + insert_row_by_clone)로 **원본 서식 보존한 채** 수술하고 `verify_form_fill`(실한컴 렌더 게이트)로 검증. "표 재생성 금지" 철칙 배너 + 매 학기 재사용 레시피(빈 양식 + 콘텐츠 md + 규칙). SKILL.md 라우팅 추가.
### Changed
- 번들 런처/MCP 설치 핀을 `hwpx-mcp-server==2.13.0`(M10 form-fill 도구)으로 갱신, `python-hwpx>=2.21.0`(`hwpx.table_patch`) 필요.

## [0.1.15] - 2026-07-01
### Added
- `references/workflows-pii.md` — 개인정보(PII) 마스킹 워크플로 (M5). 양식채움·메일머지·추출이 기계검증 PII(주민등록번호·휴대폰·이메일·카드)를 **기본 마스킹**하고, `scan_personal_info` 로 감사. 기계세트=항상-on, 맥락형=라벨게이트 low-confidence(과마스킹 방지). SKILL.md 라우터 + 참조 목록 연결.
### Changed
- 번들 런처/MCP 설치 핀을 `hwpx-mcp-server==2.10.0`(PII 마스킹 표면)으로 갱신, `python-hwpx>=2.18.0`(`hwpx.tools.pii`) 필요.

## [0.1.14] - 2026-06-30
### Added
- `references/workflows-redline.md` — 변경추적(redline) 저작 워크플로 (M4). `add_tracked_edit`(insert/delete/replace + 코멘트)로 에이전트가 redline을 저작하고 사람이 한컴 검토 리본에서 수락/거부. verify 영수증(render_checked 정직 강등)·byte-identity/수락방식의 정직 한계 명시. SKILL.md 라우터 + 참조 목록에 연결.
### Changed
- 번들 런처/MCP 설치 핀을 `hwpx-mcp-server==2.9.0`(`add_tracked_edit` redline 표면)으로 갱신, `python-hwpx>=2.17.0`(redline 저작 API + 메모 본문 픽스) 필요.

## [0.1.13] - 2026-06-29
### Added
- `references/workflows-authoring.md` + SKILL.md routing row — M3 document authoring: 공문/보고서/가정통신문 작성 루프(`create_document_from_plan` with `metadata.document_type` + `gyeolmun`), 공문 구조 hard-gate 해석, 맞춤법/각주 정직 라벨, HWPX-only. Added to `packaging/hosts.json` sharedAssets; 4 host bundles rebuilt.
### Changed
- Launcher pins `hwpx-mcp-server==2.8.0` (M3 surface: document_type routing, 결문 IR, 공문 hard-gate, `render_checked`; pulls `python-hwpx>=2.16.0`).

## [0.1.12] - 2026-06-27
### Added
- Route 시험지 조판(출제 md를 학교 양식에 재조판) → `compose_exam` · `verify_question_splits` and a new `references/workflows-exam.md`: 문항 keep-together(단/쪽 경계 미분리), 관리박스·머리글/꼬리글 무손실 보존, `[그림N]`/`[표N]`은 텍스트 placeholder, 한컴 커브-export 양식의 정직 게이트(`splits=null`+`needsReview` → `render_preview` 시각 증거, 텍스트 0 사칭 금지). 4개 호스트 번들에 reference 동봉. leap 데모: `demo/exam-typesetting/`.
### Changed
- 번들 Codex/Claude/OpenClaw/Hermes 런처 + MCP 설치 문서 핀을 `hwpx-mcp-server==2.7.0`(시험지 조판 `compose_exam`/`verify_question_splits` + keep-together)으로 갱신, `python-hwpx>=2.15.0`(`hwpx.exam`) 필요 (다운스트림 릴리스).

## [0.1.11] - 2026-06-25
### Added
- Route 직인/관인 날인 → `place_seal` · `check_seal_compliance` (발신명의 끝글자에 도장, 한컴 오라클로 0.12pt 검증; 오라클 없으면 `renderChecked=false` 정직 degrade) and a new `references/workflows-forms.md` ④ 날인 경로.
- Route fit-aware 메일머지 + 명부(CSV/XLSX) + 표 셀 placeholder → `mail_merge` `fit_mode` (셀 넘침/결측 행을 `needsReview[]`/`skipped[]`로 격리, `fitAware`).
### Fixed
- Pin bundled Codex/Claude/OpenClaw/Hermes launchers + MCP install docs to `hwpx-mcp-server==2.6.0` (place_seal/check_seal_compliance/mail_merge fit_mode + `[oracle]` extra), which requires `python-hwpx>=2.14.0`.

## [0.1.10] - 2026-06-25
### Fixed
- Pin bundled Codex/Claude launchers and MCP install docs to `hwpx-mcp-server==2.5.0` (Phase F VisualComplete quality contract — fail-closed `visualComplete` gate + capability handshake), which requires `python-hwpx>=2.12.0`.

## [0.1.9] - 2026-06-12
### Fixed
- Pin bundled Codex/Claude launchers and MCP install docs to `hwpx-mcp-server==2.4.1`, which pulls `python-hwpx>=2.11.1`.
- Generated document-plan reports now use real `개요 N`/`Outline N` paragraph styles and visible title/heading hierarchy by default, so one-shot report creation produces structured headings without follow-up prompting.
- Refresh skill/reference compatibility notes and task-eval current profile for the `0.1.9` bundle.

## [0.1.8] - 2026-06-12
### Changed
- SKILL.md를 390줄 매뉴얼 합본에서 99줄 케이스→경로 라우터(단일 라우팅 표 39행)로 재구성 — 발화당 컨텍스트 비용 약 67% 절감. 상세 워크플로는 `references/workflows-{editing,creation,forms,bulk-compare}.md`와 `references/evidence-contract.md`로 분리(증거 계약 4회 중복 → 1곳).
- 2.4.0 도구 표면 중 미안내였던 19종(트랜잭션 편집 `apply_edits`·`undo_last_edit`·revision 가드, 서식 편집 5종, 그림 2종, 신구대조 2종, 고급 생성기 3종, `get_document_map`, `byte_preserving_patch`)의 교육을 추가하고 편집 표준 루프를 1급 케이스로 승격.
- 평가 하니스 guidance 채점을 프로파일 태그 자기신고에서 스킬 번들 본문 검증으로 전환(태그만으로 통과 불가, 단위 테스트 보증). 평가 태스크 32→42개. 신 번들 42/42 vs 0.1.6 33/42 vs 0.1.5 25/42.

## [0.1.7] - 2026-06-12
### Changed
- 플러그인 런처를 `hwpx-mcp-server==2.4.0`(+ `python-hwpx>=2.11.0`)으로 핀 갱신 — 신뢰 루프(트랜잭션 편집·렌더 프리뷰·revision 가드)·서식 편집·누름틀·공문서 lint·고급 생성기·메일머지·서식 이식 도구 전체가 설치 플러그인에 노출된다 (배포 스큐 해소).
- SKILL.md·README·api.md의 호환 기준을 `python-hwpx >= 2.11.0`으로 갱신.

## [0.1.6] - 2026-06-09
### Fixed
- Pin bundled MCP fallback launchers and MCP install docs to `hwpx-mcp-server==2.3.5`, which includes the editor-open safety gate backed by `python-hwpx>=2.10.3`.
- Validate ZIP-level script outputs before replacing targets so `zip_replace_all.py` and `fix_namespaces.py` do not leave editor-unsafe HWPX files behind.
- Make direct `zip_replace_all()` and `fix_namespaces()` helper-function calls use temporary output plus open-safety validation by default before replacing the requested target.
- Remove the public `verify_open_safety=False` bypass from ZIP-level helper functions; unchecked writes are now private implementation details used only before a later validation gate.
- Fail closed when ZIP-level helpers cannot import `validate_editor_open_safety`, instead of falling back to weaker legacy package/open checks.
- Normalize section/header root namespaces and `standalone="yes"` declarations in ZIP-level script outputs, matching the hardened `python-hwpx` save surface.
- Add explicit editor-open safety checks to `quickcheck.py` for the base output and optional proposal, document-plan, builder, operating-plan, and template form-fit outputs.

### Changed
- Bump packaged plugin manifests and Codex marketplace entry to `0.1.6`.

## [0.1.3] - 2026-06-04
### Changed
- Pin bundled MCP fallback launchers and MCP install docs to `hwpx-mcp-server==2.3.3`, which exposes document-plan v2 and government-report MCP tools backed by `python-hwpx>=2.10.1`.
- Bump packaged plugin manifests and Codex marketplace entry to `0.1.3`.

## [0.1.2] - 2026-06-04
### Fixed
- Pin bundled MCP fallback launchers and MCP install docs to `hwpx-mcp-server==2.3.2`, which clears layout caches for placeholder form-fill text insertion paths.

### Changed
- Bump packaged plugin manifests and Codex marketplace entry to `0.1.2`.

## [0.1.1] - 2026-06-04
### Fixed
- Remove stale HWPX `lineSegArray` layout caches from XML parts changed by `zip_replace_all.py` so Hancom recalculates text layout after replacements.
- Pin bundled MCP fallback launchers and MCP install docs to `hwpx-mcp-server==2.3.1`, which includes cross-run replacement fixes for overlapping glyphs.

### Changed
- Bump packaged plugin manifests and Codex marketplace entry to `0.1.1`.

## [0.1.0]
### Added
- Added `hwpx.builder` onboarding docs, API reference, example, and quickcheck coverage for the builder core.

### Changed
- Updated bundled MCP fallback launchers to `hwpx-mcp-server==2.3.0`, which requires `python-hwpx>=2.10.0`.
- License relicensed to Apache-2.0 (sole author, full consent).
- Previous license terms no longer apply to future releases.
