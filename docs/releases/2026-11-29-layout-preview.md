# 7.0.3 / 8.0.2 / 8.0.2 공개 설치 관찰

2026-11-28~29에 [`python-hwpx 7.0.3`](https://github.com/airmang/python-hwpx/releases/tag/v7.0.3), [`python-hwpx-automation 8.0.2`](https://github.com/airmang/python-hwpx-automation/releases/tag/v8.0.2), 호환 배포판 `hwpx-mcp-server 8.0.2`, [`hwpx-plugin 8.0.2`](https://github.com/airmang/hwpx-plugins/releases/tag/v8.0.2)의 공개 발행을 확인했다. 릴리스 태그는 `release-approved` 스냅샷을 보존하며, `released` 승격은 이 후속 커밋에만 기록한다. 8.0.1 플러그인은 발행하지 않았고, 8.0.1 자동화의 수정은 8.0.2에 들어 있다. 시각은 UTC다.

## 발행

- **core** — `v7.0.3` 태그(main `b8e6d6f5`)의 릴리스 워크플로가 성공했고, GitHub Release는 2026-11-28T02:13:34Z에 게시되었다. [PyPI](https://pypi.org/project/python-hwpx/7.0.3/) 파일의 SHA-256:
  - `python_hwpx-7.0.3-py3-none-any.whl` `6fa1d6a603b39bf55f6b4c2a96038b617931ffb5a9de660607bc41d7e0beb42b`
  - `python_hwpx-7.0.3.tar.gz` `b89b05964c9c0c49a97823d69276d2f5eba515dfef2c885d76fa3da48a61adb0`
- **automation** — `v8.0.2` 태그(main `02ad6df6`)의 릴리스 워크플로가 성공했고, GitHub Release는 2026-11-28T02:37:56Z에 게시되었으며 플러그인 인계 영수증 `python-hwpx-automation-v8.0.2-plugin-handoff.json`이 붙어 있다. 정식·호환 배포판은 각각 [PyPI](https://pypi.org/project/python-hwpx-automation/8.0.2/)와 [PyPI](https://pypi.org/project/hwpx-mcp-server/8.0.2/)에서 확인했다. SHA-256:
  - `python_hwpx_automation-8.0.2-py3-none-any.whl` `47f60681670ac0ec02608304309032b97a6165f305519ac0677776709274bec3`
  - `python_hwpx_automation-8.0.2.tar.gz` `cb5fbcda1383ea066225775eaf7e6614c2803ee507eae22a5d091db619df502b`
  - `hwpx_mcp_server-8.0.2-py3-none-any.whl` `63b0cdbfaf761e461396192a247f21a4fce40c71c1e199b453ad453c207e9c91`
  - `hwpx_mcp_server-8.0.2.tar.gz` `851ed2c40ee11710b902015250dd335b1a01118db626ccac20039907de936a9e`
- **plugin** — Claude 번들의 잠긴 런타임을 7.0.3 / 8.0.2로 옮긴 main `577b21f4`(#262)에서 `plugins-dist` 워크플로(실행 2026-11-29T12:39:08Z)가 번들을 `plugins-dist` 가지(커밋 `62ed21a2`, 파일 667개)로 내보내고 `hwpx-plugin--v8.0.2` 태그를 달았다. marketplace 저장소 [airmang/hwpx-plugins](https://github.com/airmang/hwpx-plugins) main(`789d97b`)은 Codex 목록 항목의 판을 8.0.2로 올렸고, 두 호스트 항목은 그대로 이 저장소의 `plugins-dist` 가지를 가리키는 `git-subdir` 원천이다.

## 실제 marketplace 설치

Windows 11에서 격리한 설정 디렉터리로 공개 marketplace를 새로 추가해 설치했다.

- Claude Code 2.1.332: `claude plugin marketplace add airmang/hwpx-plugins` → `claude plugin install hwpx-plugin@hwpx` (2026-11-29T13:00:09Z)
- codex-cli 0.172.0: `codex plugin marketplace add airmang/hwpx-plugins` → `codex plugin add hwpx-plugin@hwpx` (2026-11-29T13:00:37Z)

두 호스트 모두 8.0.2를 설치했다. Claude 설치본의 잠긴 런타임(`uv sync --frozen`)에서 `.mcp.json`과 같은 명령으로 띄운 MCP 서버는 `python-hwpx-automation 8.0.2`, `python-hwpx 7.0.3`, 스킬 번들 8.0.2, 도구 **128개**를 보고했고, 도구 계약 해시는 **`c895883d5f4350ae`**다.

## 관찰하지 않은 것

Codex 설치본의 MCP 서버 시작(관리 런처), 기존 설치본의 갱신, OpenClaw·Hermes 설치, 플러그인을 거친 한컴 렌더는 이번에 관찰하지 않았다. Windows의 긴 경로(260자 넘는 설치 폴더)에서는 Claude 설치본의 런타임이 스키마 파일을 읽지 못해 서버가 뜨지 않는 것을 보았다. 사용자의 기본 설정 폴더(`%USERPROFILE%\.claude`) 길이에서는 해당하지 않는다. 저장·설치 성공만으로 시각 검토나 제출 적합성을 보증하지 않는다.
