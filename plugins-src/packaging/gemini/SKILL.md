---
name: hwpx
description: "한/글 문서(.hwpx, .hwp)를 읽고, 고치고, 표와 누름틀을 채우고, 새로 만든다. 결과는 늘 .hwpx다(.hwp는 읽기만). .hwpx나 .hwp 파일이 있거나 한글 문서, 공문, 가정통신문, 신청서 같은 한/글 문서 작업을 부탁받으면 사용한다."
---

# hwpx (Gemini 앱용)

`.hwpx`는 ZIP 안에 OWPML XML이 든 한/글 문서이고, `.hwp`는 HWP 5.0 바이너리다. 이 스킬은 한컴 프로그램 없이
함께 든 python-hwpx 엔진으로 두 형식을 다룬다. 모든 작업은 Python 코드 실행으로 한다. 코드를 실행할 수 없는
대화라면 "태스크에서 다시 부탁해 달라"고 알리고 멈춘다. 코드를 실행하지 않고 만든 척하지 않는다.

## 1. 시작

이 `SKILL.md`가 있는 폴더를 `SKILL_DIR`이라 한다. 경로를 모르면 `find / -path "*/scripts/start.py" -not -path "/proc/*"`로
찾는다. 먼저 한 번 실행해 준비됐는지 본다.

```bash
python3 "$SKILL_DIR/scripts/start.py"
```

그다음 실행하는 **모든 Python 스크립트의 맨 앞**에 아래 두 줄을 둔다. [작업 절차](references/workflows.md)의 W1~W5 블록도 같다.

```python
import sys; sys.path.insert(0, "SKILL_DIR의 실제 경로/scripts")
from start import AUTOMATION, WORK_DIR
```

- 엔진은 설치하지 않고 스킬에 든 것만 쓴다. `pip install`로 다른 것을 받지 않는다. 인터넷에 접속하지 않는다.
- `AUTOMATION`이 거짓이면 W1·W2·W4만 쓸 수 있다. 표 라벨 칸 채우기(W3)와 새 문서(W5) 요청에는 "이 환경에서는
  그 기능을 쓸 수 없다"고 답한다.
- 준비가 실패하면 그 메시지를 사용자에게 그대로 전하고 멈춘다.

## 2. 파일 규칙

- 첨부 파일은 작업 폴더에서 찾는다. 다른 폴더에 있으면 작업 폴더로 복사해 쓴다. **원본을 덮어쓰지 않는다.**
  결과는 작업 폴더에 `<원본 이름>_수정.hwpx`처럼 새 이름으로 저장하고, 사용자가 받을 수 있게 내놓는다.
- 사용자가 `.hwpx`를 달라고 했으면 PDF, DOCX, Google 문서로 바꿔 내놓지 않는다.
- `.hwp`(HWP 5.0)도 `HwpxDocument.open`으로 연다. **`.hwp`는 읽기만 한다.** 결과는 늘 `.hwpx`로 저장하고 원본 `.hwp`는
  그대로 둔다. 사용자가 `.hwp` 파일을 원하면 결과 `.hwpx`를 한/글에서 열어 `.hwp`로 저장하도록 안내한다.
- `.hwp`를 열면 `doc.conversion_report`를 본다. `unconverted`나 `dropped`에 개수가 있으면 옮기지 못한 내용이 있다는
  뜻이므로 사용자에게 알린다. 암호·배포용·DRM 문서는 열리지 않는다(`Hwp5Error`). 그대로 알린다.

