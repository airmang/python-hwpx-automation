# 작은 모델로 HWPX 초안 작성하기

`hwpx_automation.office.compact`의 `LocalTask`는 새 문서와 기존 문서에 같은 검토 절차를 제공합니다.
호스트 프로그램이 양식, 편집할 칸, 파일 이름을 고릅니다. 모델을 연결해도 파일을 읽거나 쓰는 도구는 제공하지 않습니다.

| 가지고 있는 자료 | 호출 | 모델로 전송되는 내용 |
|---|---|---|
| 양식의 칸 이름과 일치하는 값, CSV | `job.propose(values, tables=rows)` | 없음 |
| 원본과 양식의 열 이름이 다른 표 | `job.propose(values, tables=rows, model=chat)` | 연결할 이름과 후보 이름. 값과 행은 제외 |
| 검토해 둔 연결표 | `job.propose(values, tables=rows, mapping=approved)` | 없음 |
| 짧은 자유 메모 | `job.propose(note, model=chat)` | 메모 전체와 허용한 칸·명단의 이름 |
| 메모와 별도 명단 | `job.propose(note, tables=rows, model=chat)` | 메모 전체와 일반 칸 이름. 다른 열 이름은 개별 연결 |

명단, 식별 번호, 통화, 단위가 있는 값은 구조화된 입력으로 넘기는 것이 좋습니다.
메모에도 명단을 쓰면 그 내용은 모델로 전송됩니다. 민감한 내용을 열 이름이나 메모에 포함하지 마세요.
프로그램이 모델에 보내지 않는 원문과 기존 값도 **검토 화면에는 표시될 수 있습니다**. 로그에 남길 때 주의하세요.

## 외부 버전 조회 없이 사용하기

지금 검증한 `python-hwpx` 소스는 처음 불러올 때 최신 배포 버전을 확인할 수 있습니다. 로컬 실행 도구에서는 이 조회를 끕니다. 직접 Python으로 실행할 때에는 의존 모듈을 불러오기 전에 다음 설정을 추가하세요. 설치된 버전은 별도로 관리하세요.

```python
import os
os.environ["HWPX_NO_UPDATE_CHECK"] = "1"
```

## 기본 흐름

```python
from hwpx_automation.office.compact import LocalTask

job = LocalTask(
    ("행사명", "장소"),
    title="행사 준비표",
    tables={"진행자": ("순서", "성명", "역할")},
    required=("행사명", "장소", "진행자"),
    required_columns={"진행자": ("순서", "성명")},
)
rows = job.csv_rows("순서,성명,역할\n02,차봄,사회\n01,김별,안내")
plan = job.propose(
    {"장소": "자료실", "행사명": "책 나눔"},
    tables={"진행자": rows},
)
view = plan.preview()
print(view)
if plan.ok and input("표 전체와 순서를 확인하셨으면 승인 입력 ").strip() == "승인":
    receipt = plan.save_copy("행사-검토안.hwpx", review_id=view["reviewId"])
    print(receipt)
```

`preview()`는 복사본을 반환합니다. 확인한 값을 바꾸려면 새 제안을 만들어 다시 검토합니다.
`reviewId`는 서로 다른 초안의 승인을 뒤섞지 않게 합니다. 사용자가 직접 승인했는지 확인하는 책임은 호스트에 있습니다.
쓸 수 있는 작업 폴더는 `HWPX_AUTOMATION_WORKSPACE_ROOTS`로 제한할 수 있습니다.
`save_copy`는 임시 문서를 검증한 뒤 사용하지 않은 `.hwpx` 경로에만 씁니다.
오류가 나면 `ok`와 `error`를 확인합니다. 잘못된 호스트 설정이나 외부 콜백의 예외는 호출자에게 전파될 수 있습니다.

- 모든 칸 값은 문자열입니다. 숫자 7과 문자열 `"007"`은 다릅니다. 명단을 자동으로 정렬하지 않습니다.
- `csv_rows`는 파일 **내용**을 받습니다. 첫 행에 열 이름이 있어야 합니다. 값 없는 칸은 생략하고 빈 행, 열 개수가 다른 행, 중복 헤더는 거절합니다.
- `required`로 일반 칸과 표의 존재를 요구할 수 있습니다. `required_columns`는 제공된 각 행에서 검사합니다.
- `tables={}`를 넘기면 메모에서 명단을 추출하지 않습니다. `tables`를 생략하면 메모에서 명단도 추출할 수 있습니다.
- 값이 원문에 있어도 다른 사람 또는 잘못된 칸에 연결될 수 있습니다. 저장 전에 메모와 대조하세요. `unassigned`는 빠졌을 가능성이 있는 인용문과 숫자 일부를 보여 줍니다. 이 목록이 비어도 모든 내용이 맞는다는 보장은 없습니다.

### 메모에서 채울 일반 칸을 이미 알고 있을 때

`selected_fields`는 호출하는 쪽에서 지정하는 선택 사항입니다. 표와 별개로 일반 칸의 후보를 줄이고 선택한 칸을 모두 요구합니다. 전달하는 이름의 순서가 달라도 양식의 원래 순서로 모델에 보여 줍니다.

```python
from hwpx_automation.office.compact import LocalChat

local_chat = LocalChat.preset("e2b")
draft = job.propose(
    "책 나눔은 자료실에서 합니다.",
    selected_fields=["장소", "행사명"],
    tables={"진행자": rows},
    model=local_chat,
    profile="lite",
)
print(draft.preview())
```

`LocalChat`과 같은 형식의 로컬 콜백도 사용할 수 있습니다. 표는 기존 규칙을 따릅니다. 메모에서 명단을 추출하지 않으려면 별도 명단이나 `tables={}`를 넘기세요. 메모 전문은 모델에 제공됩니다. 지정한 칸으로 질문을 줄여도 민감한 내용이 삭제되지는 않습니다. 수정 의도 확인도 그대로 진행합니다.

- 일반 칸을 비우거나 중복 지정한 경우, 필수 칸을 빼거나 명단 이름 또는 미등록 이름을 넣은 경우에는 모델을 호출하기 전에 `INVALID_SELECTION`으로 중단합니다. 구조화 자료와 함께 사용할 수 없습니다.
- 선택한 칸 중 하나라도 답에 없으면 저장할 수 없습니다. 추가 칸을 제안하면 초안 전체를 거절합니다. 선택한 칸은 `preview()["selectedFields"]`에 남습니다. 값의 주인, 조사, 단위와 순서는 저장 전에 확인하세요.

### 업무상 필수 조건 확인

기본 필수 항목과 자료형 검사에 더해 호스트가 `check_values`를 지정할 수 있습니다. 일반 칸과 표의 **복사본**을 받아 통과하면 `None`, 보류하면 사용자가 이해할 수 있는 사유를 비어 있지 않은 문자열로 반환합니다. 이때 미리보기 오류 코드는 `INVALID_VALUES`입니다. 내용을 바꾸려면 원래 입력을 고친 뒤 다시 제안하세요. 기본 검사를 통과한 제안에 이 함수를 실행합니다. 기존 문서의 경우에는 변경안만 받습니다.

```python
def check(values, tables):
    if values.get("안내문", "").startswith("학부모님께, 학부모님께"):
        return "안내문의 첫 인사를 한 번만 적어 주세요."
    return None

job = LocalTask(("안내문",), check_values=check)
draft = job.propose({"안내문": "학부모님께, 학부모님께 안내드립니다."})
assert not draft.ok and draft.preview()["error"]["code"] == "INVALID_VALUES"
```

## 양식 확인과 텍스트 파일 입력

`job.schema()`는 일반 칸과 명단 이름, 열, 필수 항목의 복사본을 줍니다.
기존 문서의 파일 경로와 실제 값은 포함하지 않습니다.

```python
print(job.schema())
values = job.read_fields("행사명=우리말 대회\n장소=강당")
roster = job.csv_rows("순서,성명,역할\n001,오여름,진행\n002,나봄,안내")
draft = job.propose(values, tables={"진행자": roster})
print(draft.preview())
```

`read_fields`는 각 줄에서 처음 만난 `=` 뒤의 문구를 공백까지 유지합니다.
칸 이름은 앞뒤에 공백 없이 씁니다. 여러 줄인 값은 파이썬 사전이나 JSON으로 전달해도 됩니다.

스프레드시트에서 머리글 없이 이름과 내용 두 열을 복사한 문자열에는 `tsv_fields`를 사용합니다.
따옴표로 감싼 셀 안의 탭과 빈 줄을 보존하며 Windows 줄바꿈은 `\n`으로 통일합니다.
행마다 두 열이 필요하고, 중복된 이름이나 내용이 비어 있는 칸은 거절합니다.

```python
cells = LocalTask.tsv_fields('이름\t단풍회\n공지\t"모임은 토요일입니다.\n\n준비물을 챙겨 주세요."')
draft = LocalTask(("이름", "공지")).propose(cells)
assert draft.preview()["values"]["공지"] == "모임은 토요일입니다.\n\n준비물을 챙겨 주세요."
```

사용자가 이미 입력한 값을 다시 모델에게 쓰게 할 필요가 없습니다.
명단의 빈 칸은 생략되고 필수 열이 비어 있거나 행 전체가 빈 경우에는 거절합니다.

미리 정해 둔 다른 열 이름은 `aliases`로 등록할 수 있습니다. 같은 표 안에서 하나의 별칭이 두 대상에 해당하면 멈춥니다.
칸이나 열 이름이 정확히 일치하면 그 이름을 우선합니다. `accept_header`에 함수를 주면 구조화 입력의
원본 열을 먼저 검사합니다. 허용하지 않은 이름이 있으면 모델에 연결하기 전에 전체 입력을 거절합니다.

```python
job = LocalTask(
    ("제목", "위치"),
    aliases={"위치": ("행사장", "장소")},
    accept_header=lambda key: key != "기밀",
)
draft = job.propose({"제목": "전시", "행사장": "1층"})  # 모델 호출 없음
print(draft.preview())
```

## 로컬 모델 선택과 연결표 재사용

모델 4종으로 측정한 작업별 결과는 [local-task-results.md](local-task-results.md)에 있습니다. 표로 가진 명단과 수량은 메모에 풀어 쓰지 말고 `tables`로 따로 넘길 때 정확도가 크게 올랐습니다.

```python
from hwpx_automation.office.compact import LocalChat, LocalTask

# 서버 주소는 127.0.0.1로 제한됩니다. 실제 설치된 모델 이름을 사용하세요.
small = LocalChat.preset("e2b")
large = LocalChat("서버의 모델 이름", api="openai", require_model_id=True)  # OpenAI 호환 서버
job = LocalTask(("행사명", "장소"), title="준비표", required=("행사명", "장소"))
draft = job.propose({"행사 이름": "책 나눔", "장소": "자료실"}, model=small, profile="lite")
print(draft.preview())
```

모델 설정과 칸 선택을 분리합니다. 프리셋은 누구나 같은 이름으로 받을 수 있는 Ollama 모델만 둡니다. `e2b`와 `e4b`는 CPU에서 Ollama에 연결하고 짧은 메모에는 `lite`를 사용합니다. 다른 열 이름은 E2B에서 `lite`, E4B에서 `standard`로 확인합니다. `LocalChat.presets()`는 선택지 목록만 반환합니다. 모델 호출, 자동 탐색, 서버 기동이나 설치가 발생하지 않습니다.

`preset()`은 모델을 직접 지정하며 응답의 모델 이름이 다르거나 누락되면 멈춥니다. 그 밖의 모델은 `LocalChat("서버의 모델 이름", api="openai", require_model_id=True)`나 `api="ollama"`로 직접 지정하거나 아래의 `LocalChat.auto()`로 고릅니다. 큰 모델에서 메모를 두 번 읽어 대조하려면 `profile="compare"`를 주세요. 직접 작성한 콜백은 메모에 `lite`, 구조화 자료에 `standard`가 기본입니다. `profile`을 명시하면 지정한 방식을 우선합니다. `header_profile`로 열 이름 처리만 따로 설정할 수 있습니다.

```python
from hwpx_automation.office.compact import LocalChat, LocalTask

job = LocalTask(("행사명", "장소"), title="행사 준비표")
draft = job.propose("책 나눔 행사를 자료실에서 엽니다.", model=LocalChat.preset("e4b"))
print(draft.preview())
```

`lite`는 짧은 지시로 메모의 일반 칸과 명단을 한 번에 묻고 언급한 항목만 JSON으로 받습니다. Ollama에는 JSON 형식만 요청하고, 호스트가 칸 이름, 형태, 원문에 있는 값인지 검사합니다.
`standard`는 지정한 출력 구조에 맞춰 일반 칸과 명단을 한 번에 제안받습니다.
`compare`는 전체 메모를 두 가지 방식으로 해석합니다. 새 서식에서는 원문 값을 먼저 고른 다음 칸을 연결합니다. 두 번째 해석에서는 각 값이 실제로 들어 있는 원문 구절도 요청해 문자열을 대조합니다. 기존 문서를 수정할 때는 칸과 값의 목록, 칸 이름을 키로 둔 객체로 각각 물어봅니다. 각각 입력 가능한 칸과 원문을 확인하고, 두 유효한 답이 다르면
모델이 그중 한 개를 통째로 고르거나 보류합니다. 잘린 응답, 원문에 없는 값, 잘못된 칸이 있으면 멈춥니다.
기존 문서 수정은 모두 지금 바꿔야 할 내용이 있는지 먼저 판단합니다.

구조화 입력은 일치하는 이름과 지정한 별칭을 먼저 처리합니다. 나머지는 원본 이름을 정렬해 한 번에 제안받고 불분명하면 개별로 재시도합니다. `lite`는 양식 전체와 옮길 열 이름으로 다른 주제가 섞였는지 확인합니다. 첫 응답이 명시적으로 거부할 때에만 한 번 더 물어봅니다. 두 응답 모두 거부하거나 응답 자체가 잘못된 경우 보류합니다. `standard`는 연결한 두 이름을 대조하고, `compare`는 양식에 쓰이는 항목 전체를 함께 제시해 관련성을 묻습니다.

모델에게 연결을 맡긴 열이 있으면 선택을 마친 뒤 양식과 관련 없는 항목이 섞였는지도 모델에 확인합니다. 이때도 열의 실제 값은 보내지 않습니다.
불확실하면 전체 제안을 보류합니다. 이 검사도 잘못된 연결을 놓칠 수 있습니다. 사람이 확정한 이름표는 같은 양식에서 다시 사용할 수 있습니다.

`compare`의 메모 결과에서 `comparison`은 두 결과가 같은 경우 `agree`, 한쪽에 값이 없으면 `one_empty`,
서로 달라 모델이 골랐을 때는 `selected`입니다. 어느 경우에도 정확성을 보증하지 않습니다.
`reviewDifferences`에는 두 후보에서 값이 달랐던 칸이나 한쪽이 빠뜨린 위치가 있습니다.
일반 칸은 `{"field":"장소"}`, 표는 `{"table":"순서","row":2,"field":"연주자"}`처럼 첫 행을 1로 셉니다.
선택하지 않은 내용은 반환하지 않습니다. 행이 밀리거나 한 후보에만 있던 행도 처음 위치로 기록하므로 실제 명단을 다시 확인하세요.
이 목록에 없어도 두 후보가 같은 오류를 냈을 수 있습니다.
제안에 빠진 값이나 잘못된 배정이 있으면 `draft.preview()`에서 얻은 `values`, `tables` 사본을 직접 고치고
`job.propose(values, tables=tables)`로 다시 검토하세요. 이 경로는 호스트가 값을 직접 책임집니다.
이전 양식의 값이나 저장 경로는 모델로 전송하지 않습니다.

### 선택 설정으로 추가 연산 허용하기

`reasoning_effort="low"`를 받는 OpenAI 호환 서버와 모델에서는 짧은 추가 추론을 켤 수 있습니다. `thinking=True`와 함께 지정하고
문맥 한도와 추론·최종 응답의 합계 한도를 넉넉히 주세요. 아래 예는 8,192와 2,048입니다.
구조화한 자료의 열을 연결하는 예입니다. 고유 번호와 실제 값은 모델에 보내지 않습니다.
같은 이름과 미리 등록한 별칭은 추가 추론을 켜도 프로그램이 직접 처리합니다.

```python
from hwpx_automation.office.compact import LocalChat, LocalTask

chat = LocalChat("서버의 모델 이름", api="openai", thinking=True, reasoning_effort="low",
                 context=8192, max_tokens=2048)
job = LocalTask(("행사명", "장소"), required=("행사명", "장소"))
proposal = job.propose({"행사의 이름": "책 나눔", "개최 장소": "자료실"}, model=chat)
print(proposal.preview())
```

응답 전 추가 연산을 지원하는 서버와 모델에서는 `LocalChat`에 `thinking=True`를 지정할 수 있습니다. 지금까지의 설정은 그대로 쓸 수 있으며 기본값은 `False`입니다. 이 옵션은 `profile`을 바꾸지 않습니다.

```python
from hwpx_automation.office.compact import LocalChat, LocalTask

chat = LocalChat("서버의 모델 이름", api="openai", thinking=True,
                 context=8192, max_tokens=3072)
job = LocalTask(("행사명", "장소"), required=("행사명", "장소"))
draft = job.propose("새싹홀에서 봄 음악회를 엽니다.", model=chat, profile="standard")
print(draft.preview())
```

Ollama의 Gemma에서 시험하려면 `LocalChat("gemma4:e4b", cpu_only=True, thinking=True, context=4096, max_tokens=1536)`처럼 지정합니다. 출력 상한은 답을 검토하는 연산에도 쓰일 수 있으므로 충분히 크게 지정하세요. 이 설정에서는 수정 의도를 물을 때도 짧은 출력 제한을 두지 않습니다. 시간 초과나 응답 중단 시 일부 출력으로 초안을 만들지 않습니다.

서버에서 요청 설정을 무시할 수 있습니다. 출력에 걸리는 시간은 모델과 장비에 따라 다릅니다. 추가 연산을 켜고 같은 메모를 보내도 다른 값이 나올 수 있으므로 출력과 근거를 확인하세요.

## 열 이름을 직접 연결하거나 재사용하기

처음 받은 표는 담당자가 원본과 양식의 이름을 모두 확인하세요. 예를 들어 ‘학생 이름’과 ‘보호자 이름’, ‘정원’과 ‘신청 인원’은 같은 문서에서 함께 쓰이지만 그대로 옮길 수 없습니다. 모호한 이름은 담당자가 확인할 때까지 멈추세요. 원본 자료에 새 열을 추가하거나 이름을 바꿀 때는 기존 연결을 다시 확인해야 합니다. 열 이름은 그대로인데 업무상 뜻이나 단위만 바뀌면 연결표 검사로는 발견할 수 없습니다.

이미 검토한 헤더 연결을 **동일한 양식과 열 구성**에 재사용하려면 아래처럼 합니다.

```python
if draft.ok and input("연결이 맞으면 승인 입력 ").strip() == "승인":
    approved = draft.preview()["mapping"]
    other = job.propose({"행사 이름": "낭독회", "장소": "대강당"}, mapping=approved)
    print(other.preview())  # 새 문서는 별도로 검토
```

Ollama의 기본 포트는 11434입니다. `api="openai"`는 포트 8080의 OpenAI 호환 채팅 API(`/v1/chat/completions`)에
기본값으로 `enable_thinking=False`와 JSON Schema를 사용합니다. 포트와 문맥 한도를 직접 바꿀 수 있습니다.
로컬 서버가 실제로 온디바이스 모델을 쓰는지 먼저 확인하세요. 이 어댑터는 모델이나 서버를 설치하거나 시작하지 않습니다.
직접 연결할 때는 `model(prompt, schema) -> str` 형태의 함수를 전달합니다. 중간에 잘린 응답이나
서버 오류일 때는 예외를 내고, 정상 종료한 JSON 텍스트만 넘겨 주세요.

사람이 두 이름의 관계를 알고 있다면 값이나 모델 없이 `bind_headers`로 직접 지정할 수 있습니다.
대응표에는 같은 이름도 포함합니다. 등록하지 않은 대상, 중복, 허용하지 않은 원본 이름은 거절됩니다.
입력 이름이 바뀌었는데 새 대응표가 없으면 다시 검토하세요. 대응표를 보관할 때는 신뢰할 수 있는 장소에 둡니다.
양식 해시는 구성 차이를 찾는 용도입니다. 누가 승인했는지를 증명하지 않습니다.

```python
from hwpx_automation.office.compact import LocalTask

job = LocalTask(("행사명",), tables={"순서": ("번호", "곡명")})
known = job.bind_headers(
    {"공연 제목": "행사명"},
    tables={"순서": {"번호": "번호", "곡 제목": "곡명"}},
)
draft = job.propose(
    {"공연 제목": "바람과 현"},
    tables={"순서": [{"번호": "01", "곡 제목": "저녁 산책"}]},
    mapping=known,
)
print(draft.preview())
```

## 기존 문서와 전용 양식

```python
from hwpx_automation.office.compact import LocalTask, read_outline

print(read_outline("안내.hwpx"))
# 호스트가 확인한 문단 ID와 보존할 접두어를 지정합니다.
job = LocalTask.edit("안내.hwpx", {"s0p1": "장소"}, prefixes={"s0p1": "장소  "})
draft = job.propose({"장소": "솔마루"})
print(draft.preview())
```

실제 문서의 ID와 접두어를 써야 합니다. `LocalTask.edit`는 문단이나 셀의 전체 텍스트를 바꿉니다.
한 문단에 여러 값이 있거나 같은 이름이 반복되면 신뢰하는 표시본으로 만든
`LocalSlotEdit`를 `LocalTask.slots(editor)`에 연결하세요. 원본의 경계가 모호하면
기록해 둔 기존 값을 검증하거나 사람이 위치를 확인해야 합니다.
자유 메모로 기존 문서를 고칠 때는 변경 의도를 한 번 더 확인합니다. 취소를 잘못 해석할 위험은 남아 있습니다.

등록 양식을 쓰는 애플리케이션은 `LocalTask(..., writer=writer)`로 자체 작성기를 연결합니다.
신뢰할 수 있는 `writer(values, tables, staged_path)`는 임시 경로에만 쓰고 **실제 대상 위치의 값과 표 순서를 확인한 뒤**
`{"ok": True}`를 반환해야 합니다. 공통 저장 단계에서 열기 안전성을 다시 검사합니다.
완성한 문서는 한글에서 머리말, 줄바꿈, 긴 표와 쪽 나눔을 최종 확인하세요.

## 설치한 모델 찾기와 자동 설정

패키지를 설치하거나 가져오는 것만으로는 서버를 검색하지 않습니다. 사용자가 자동 설정을 선택했을 때 다음 코드를 실행하세요.

```python
from hwpx_automation.office.compact import LocalChat, LocalTask

for candidate in LocalChat.discover():
    print(candidate.api, candidate.model)

chat = LocalChat.auto()
print(chat.model, chat.profiles, chat.memo_matches, chat.calibration)
job = LocalTask(("제목", "장소"), title="연습", required=("제목", "장소"))
print(job.propose("제목은 ‘가을 독서회’, 장소는 ‘푸른홀’입니다.", model=chat).preview())
```

- 검색은 127.0.0.1의 OpenAI 호환 서버 8080과 Ollama 11434에서 목록과 모델 정보만 읽습니다. 다른 포트의 서버는 `LocalChat.discover(api="openai", port=1234)`, `LocalChat.auto(api="openai", port=1234)`처럼 서버 종류와 포트를 함께 줍니다. 서버에 접속할 수 없거나 확인할 수 없는 항목은 생략합니다. 신뢰할 수 있는 로컬 백엔드를 사용하세요. 프록시 뒤에서 모델이 어디에서 실행되는지까지 확인하지 않습니다.
- 모델을 지정하지 않으면 OpenAI 호환 서버에 올라와 있는 모델을 먼저 보고, 그다음 Ollama의 로컬 생성 모델을 크기가 작은 순서로 고릅니다. 같은 순위에서는 이름순입니다. Ollama에서는 CPU를 사용합니다. 선택한 모델을 처음 호출할 때 서버가 가중치를 메모리에 올릴 수 있습니다. 모델은 다운로드하지 않습니다.
- `LocalChat.auto("gemma4:e4b", api="ollama")`처럼 목록에 표시된 정확한 이름을 지정할 수 있습니다. 같은 이름이 두 서버에 있으면 서버도 지정하세요. 지정한 모델을 찾지 못하거나 시험에 실패하면 예외를 반환합니다. 다른 모델로 바꾸지 않습니다.
- 선택한 모델 하나에서 `lite`, `standard`, `compare`를 비교합니다. 메모 2건, 바꾼 열 이름 1건, 무관한 열 1건으로 합성 자료만 사용합니다. 맞는 초안은 임시 HWPX 사본을 만들어 다시 검사한 뒤 삭제합니다. 기본 작업 폴더에 쓸 수 없다면 허용된 폴더를 `workdir`로 지정하세요.
- 메모와 열의 설정은 따로 선택합니다. 메모는 정확한 결과가 많은 순, 오답이 적은 순, 소요 시간이 짧은 순입니다. 열은 올바른 이름을 연결하고 무관한 이름을 거절해야 합니다. 둘 중 하나라도 사용할 설정이 없으면 중단합니다. 메모를 한 건만 맞히면 `memo_matches == 1`이고 메모 초안에 `autoWarning`이 표시됩니다. 이 시험은 복합 표나 실제 문서의 정확도를 보증하지 않습니다.
- 처음에는 수십 초 이상 걸릴 수 있습니다. `~/.cache/hwpx-automation`에 모델과 서버의 식별 정보로 구분한 두 설정 이름과 성공 건수만 최대 7일간 재사용합니다. 식별 정보는 Ollama digest 또는 OpenAI 호환 서버의 created 값입니다. 같은 식별자로 가중치나 서버 설정이 바뀌었다면 `refresh=True`로 다시 시험하세요. `cache=False`면 읽고 쓰지 않습니다.
- 자동 설정 후에도 사용자 문서의 저장은 별도 승인 단계입니다. 기존처럼 직접 설정하려면 `LocalChat.preset(...)`을 사용하세요.
