# 편집 루프 3종

SKILL.md의 라우팅 표가 고른 경로를 실제로 돌리는 순서다. 문서 구조를 모르면 첫째, 다른 문서의 블록을 옮기면 둘째,
좌표·앵커가 이미 정해졌으면 셋째 루프를 쓴다.

## 낯선 문서 구조 편집 루프

1. `get_document_node(filename, path="/", depth=2)`로 bounded 구조와 `revision`을 얻는다.
2. `query_document_nodes(..., limit=<bounded>)`로 후보를 좁히고 한 canonical path를 확정한다.
   여러 후보 중 첫 항목을 임의 선택하거나 `volatilePath`를 다른 revision에서 재사용하지 않는다.
3. 관련 변경을 한 `apply_document_commands(..., dry_run=true)` batch로 검토한다.
4. diff가 맞으면 **새 idempotency key**로 commit한다. commit 재시도에만 같은 key를 쓴다.
5. `ok`, `rolledBack == false`, `verificationReport.openSafety.ok`, 선언한 검증 영수증을 확인한다.
   머리글 story를 포함했다면 `verificationReport.storyPreservation.ok == true`와 대상 `stableId`도 확인한다.

스키마·오류 복구·CLI replay는
[`references/workflows-agent-document.md`](workflows-agent-document.md)를 본다. 양식·시험·PII·
메일머지·lint 같은 도메인 작업은 이 generic 경로로 낮추지 않고 전문 도구를 유지한다.

## 블루프린트 이식 루프

1. source와 target을 각각 `get_document_node`/`query_document_nodes`로 읽어 revision-bound canonical
   path를 확정한다. 여러 후보 중 첫 항목을 임의 선택하지 않는다.
2. 교차 문서 이식은 `mode="portable"`로 `dump_document_blueprint`를 호출한다. 같은 source fingerprint에만
   재생할 때만 `source-bound`를 쓴다.
3. 반환 manifest의 `unsupported`, `fidelity`, dependency/resource 수, `blueprintHash`를 검토한다.
   inspect/edit가 필요하면 `hwpx dump --inspect`로 typed JSON만 꺼내고 `hwpx dump --repack`으로 안전하게
   재포장한다. ZIP/XML을 직접 고치지 않는다.
4. `replay_document_blueprint`에 bundle hash, target input/output, targetParent, position, mode,
   `expectedRevision`, strict mapping, idempotency key, 검증 요구사항을 모두 넣고 먼저 `dryRun=true`로 실행한다.
5. dry-run의 node/dependency map, `exact|mapped|degraded|unsupported` fidelity와 semantic diff를 확인한다.
   commit에는 새 idempotency key를 쓰고, 동일 요청 재시도에만 같은 key를 쓴다.
6. commit에서 `rolledBack == false`, package/reopen/reference/resource/byte preservation,
   `verificationReport.openSafety.ok`, domain 영수증을 확인한다. 실패하면 output이 보존됐는지 확인하고 성공으로 간주하지 않는다.
7. 실제 한컴 검증이 요구되면 `render_health` → `render_submit` → `render_status`의 matching full-page
   영수증까지 받아야 한다. oracle unavailable/mismatch는 `unverified`다.

전체 envelope·CLI·실패 처리와 전문 workflow 경계는
[`references/workflows-agent-blueprint.md`](workflows-agent-blueprint.md)를 본다.

## 확정 좌표 편집 표준 루프

1. `get_document_map(filename)` — 개요·표·양식 필드·앵커와 `document_revision`을 확보한다.
2. 확정된 좌표·앵커를 command 목록으로 만들어 `apply_document_commands(filename, output,
   commands=[...], dry_run=true)`를 호출한다 — `semanticDiff`와
   `verificationReport.openSafety.ok`를 확인한다.
3. diff가 의도와 일치하면 같은 commands를 `dry_run=false`, 새 idempotency key,
   `expected_revision=<1의 document_revision>`으로 재실행해 확정한다.
4. 응답의 `ok`, `rolledBack == false`, `verificationReport.openSafety.ok`, `semanticDiff`를
   확인한다. `stale_revision`이면 문서를 다시 읽고 새 revision으로 재시도한다.
5. dry-run과 commit은 request hash가 달라 idempotency key를 공유하지 않는다 — commit
   재시도에만 같은 key를 쓴다.

연산 스키마·selector·실패 코드 상세는
[`references/workflows-agent-document.md`](workflows-agent-document.md)를 본다.
기존 호출자를 위한 compatibility facade `apply_edits`(operation-list 스키마,
`undo_last_edit` 1단계 되돌리기)는 [`references/workflows-editing.md`](workflows-editing.md)를 본다.
