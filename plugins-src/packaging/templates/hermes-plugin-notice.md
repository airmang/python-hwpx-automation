> **Hermes 플러그인 번들:** MCP 서버는 `server/uv.lock`에 고정한 엔진 조합을 `uv run --frozen`으로 띄우고,
> 가상환경은 플러그인 데이터 폴더에 한 번 만든다. 엔진은 스스로 갱신하지 않으며 새 엔진은 플러그인 업데이트
> (`hermes plugins update hwpx-plugin`, 다음 세션부터 적용)로만 들어온다. 아래의 Claude Code·Codex 갱신 명령과
> 관리 런처 자동 갱신 설명은 이 번들에 해당하지 않는다. 문서는 세션 작업 폴더 안에서만 열고 저장한다.
> 실한컴 렌더 검증용 패키지(pymupdf·pillow·numpy)는 이 번들에 설치하지 않는다.
