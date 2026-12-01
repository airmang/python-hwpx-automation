# 도구 결과의 뜻 — `ok`, `status`, `warnings` (8.1)

MCP 도구 결과를 읽는 규칙이다. 신뢰성 계약 약속 2("결과는 세 상태로만 말한다. 확인 못 함을
성공으로 접지 않는다")와 약속 3("거부는 코드와 고치는 법이 달린 오류다")을 도구 결과로 옮긴 것이다.

## `ok` — 하나의 뜻

결과 맨 위의 `ok`는 모든 도구에서 같은 뜻이다: **이 호출이 요청받은 일을 끝냈다.**

- 쓰기 도구: 쓰기(또는 `dry_run`이면 쓰기 판정)를 끝냈다.
- 읽기 도구: 읽었다.
- 검사 도구(`verify_*`·`inspect_*`·`check_*`): 검사를 시도해 답을 냈다. 검사가 통과했는지는 `ok`가 아니라
  `status`가 말한다. 그래서 검사 도구의 결과는 늘 `ok: true`다.

요청한 일을 못 한 호출은 결과로 오지 않는다. 도구가 `ok: false`를 내면 MCP 서버가 그것을 **MCP 오류**로
바꾼다. 오류의 `error.code`(=`errorCode`)는 도구가 준 코드이고, `error.details`에 다음이 실린다.

| `details` 키 | 뜻 |
|---|---|
| `refusalCode` | 도구가 준 거부 코드 |
| `reason` | 도구가 적은 사유(절대 경로는 파일 이름만 남긴다) |
| `failedStepId`, `stepError` | `run_edit_plan` 같은 단계 실행에서 실패한 단계와 그 단계의 코드·메시지·고치는 법 |
| `errors` | 도구가 낸 오류 목록의 앞 다섯 개(코드·메시지) |
| `planValidation` | 문서 계획 검증 결과(고칠 곳) |
| `nextAction`, `nextTool`, `handoffStatus` | 도구가 권한 다음 단계 |
| `warnings` | 실패 전까지 python-hwpx가 낸 경고(아래) — 오류 `data.warnings` |

중첩된 보고(`verificationReport`, `verificationReport.mutationReport`, `sealVerdict` 등)의 `ok`는
python-hwpx `MutationReport.ok`와 같이 **"실패한 검사가 없다"**는 뜻이다. 돌지 않은 검사는 그 보고의
`unverified` 목록에 이름이 있다. `verificationReport.ok`는 저장한 파일이 열기 안전 검사를 통과하고 필수
부분을 갖췄다는 뜻이며, 자리표시 꼴 글(`{{이름}}`, `○○○`)이나 의심스러운 글 모양은 문서 내용이므로
`ok`를 바꾸지 않고 그 보고의 `warnings`에 적는다.

## `status` — 검사의 세 상태

검사 도구의 결과에는 `status`가 있다.

| `status` | 뜻 |
|---|---|
| `verified` | 검사가 돌았고 통과했다 |
| `failed` | 검사가 돌았고 문제를 찾았다 |
| `unverified` | 검사를 돌리지 못했다(한/글 렌더 없음, 렌더가 PDF를 못 냄, 측정할 글이 없음 등) |

`unverified`일 때 그 검사로만 알 수 있는 판정 필드는 `null`이다. 예를 들어 렌더 없는
`verify_form_fill`은 `overflowDetected`·`overlapDetected`·`pageCountChanged`가 `null`이고,
`check_seal_compliance`는 `anchorFound`·`centered`·`offsetPt`·`occludedGlyphs`가 `null`이다.
`false`는 "재 봤더니 없었다"이고 `null`은 "재지 못했다"이다.

도구별 판정:

- `verify_form_fill`(파일 둘을 주는 옛 경로): 렌더가 돌았으면 넘침·겹침·쪽 수 변화가 없을 때 `verified`.
  `plan`을 주는 경로는 양식 영수증(`hwpx.form-verification-receipt/v1`)의 `status` 어휘를 그대로 쓴다
  (`verified`는 한/글 렌더와 출력 판이 맞을 때만, 렌더가 없으면 `structurally-verified`).
- `verify_toc`: core 판정 `verified`→`verified`, `stale`·`stale_detected_structurally`→`failed`,
  `unverified`→`unverified`.
- `verify_question_splits`: 잘린 문항이 없으면 `verified`, 있으면 `failed`. 렌더가 없거나 텍스트 층에서
  문항을 못 찾으면 `unverified`(`splits: null`).
- `check_seal_compliance`: 렌더에서 직인이 규칙대로 찍혔으면 `verified`, 직인이 없거나 어긋나면 `failed`,
  렌더가 없으면 `unverified`. 다른 검사 도구와 같은 규칙이다(전에는 못 재면 `ok: false`였다).
- `inspect_fill_residue`: 잔존이 없으면 `verified`, 있으면 `failed`(전에는 `ok: false`라 MCP 오류가 됐다).
- `inspect_document_quality`·`inspect_document_authoring_quality`·`inspect_operating_plan_quality`·
  `inspect_official_document_style`·`inspect_reference_consistency`: `pass: false`면 `failed`. `pass: true`라도
  보고가 육안 검토를 요구하는데(`visual_review_required`) 렌더하지 않았으면 `unverified`. 보고가 원래 갖던
  `status` 낱말(예: `ready`·`needs_revision`)은 `qualityStatus`로 옮겼다.
- `inspect_mail_merge_placeholders`: 통과·실패가 있는 검사가 아니라 목록이다. 읽기를 마쳤으면 `verified`.

## `warnings` — python-hwpx 경고

python-hwpx는 어떤 일을 파이썬 경고로만 알린다. 예: 구역이 둘인 문서에서 구역을 주지 않은
쪽 설정은 마지막 구역만 바꾼다. 꼬리말을 새로 쓰면 있던 쪽 번호가 지워진다. `.hwp`를 열 때 옮기지 못한
내용이나 읽으며 건너뛴 손상 흔적이 있다.

MCP 서버는 모든 도구 호출을 한 관문(`runtime._strict_call_tool_handler`)에서 받는다. 그 관문이 호출 동안
python-hwpx와 이 패키지가 낸 `UserWarning`·`RuntimeWarning`을 모아 결과의 `warnings`(문자열 목록)에
`"<경고 종류>: <메시지>"` 꼴로 더한다. 결과의 `warnings`가 문자열 목록이 아니면 `coreWarnings`에 싣는다.
오류로 끝난 호출은 오류 `data.warnings`에 싣는다. 메시지의 절대 경로는 파일 이름만 남긴다.
`DeprecationWarning`은 개발자용이라 싣지 않는다.

## python-hwpx 저장 영수증과 `.hwp` 변환 보고

- 일반 편집 도구와 문서 생성 도구의 `verificationReport.mutationReport`는 python-hwpx 저장 영수증
  (`hwpx.mutation-report/v1`)이다: `actualMode`(`patch`·`rebuild`), `changedParts`, `preservation`,
  `verification`, 돌지 않은 검사 `unverified`, 저장이 스스로 한 일 `notices`. 임시 저장 경로(`path`)와
  `quality`(이미 `visualComplete`로 준다)는 뺀다.
- `.hwp`를 읽는 도구는 python-hwpx 변환 보고(`conversion_report`의 `unconverted`·`dropped`·`damaged`)를
  경고로 싣는다. `.hwp`를 `.hwpx`로 옮기는 변환(`hwp_converter.convert_hwp_to_hwpx`, 미리보기의 `.hwp` 입력)의
  `warnings`에는 손상 흔적(`damaged`)도 적는다.
