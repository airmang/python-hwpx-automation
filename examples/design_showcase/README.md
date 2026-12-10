# 문서 디자인 예제

> 개발 체크아웃용 예제입니다. 새 디자인 옵션은 아직 공개 배포판에 포함되지 않았습니다.
> python-hwpx 7.2.1과 python-hwpx-automation 8.2.0에 이 변경을 적용한 환경에서
> 기본 명령으로 생성하는 HWPX 9개의 저장·재열기·구조 검사와 한컴오피스 한글 12.30.0(macOS)
> 렌더를 확인했습니다.

**같은 업무 데이터를 다른 디자인으로 생성하는 예제**입니다. 제목, 본문, 표와 도표는
python-hwpx 엔진의 편집 가능한 문서 요소로 만들고, 디자인 설정은
python-hwpx-automation에서 선택합니다.

## 예제 구성

주제는 가상의 「2027 교무문서 표준화 추진계획」과 「교무문서 표준화 운영성과 및 개선과제」입니다.
기관명·사업 내용·인원·예산·실적은 기능을 보여주기 위한 예시이며 실제 운영 자료가 아닙니다.

[계획서 HWPX 받기](samples/annual_plan.hwpx)
· [결과보고서 HWPX 받기](samples/results_report.hwpx)
· [견본 생성 기록](samples/build.json)

| 문서 | 보여 줄 내용 | 기본 디자인 방향 |
|---|---|---|
| 추진계획서 | 목적과 대상, 추진 과제, 월별 일정, 예산 산출 근거 | 기본형 `standard` |
| 결과보고서 | 핵심 결과, 목표 대비 실적, 예산 집행, 후속 조치 | 브리프형 `brief` |

`layout`, `palette`, `font_pack` 옵션의 선택 기준은
[디자인 프리셋 가이드](../../docs/design-presets.md)를 참고하세요.

## 자기 자료로 바꾸는 순서

1. 예제의 입력 데이터를 복사하여 제목·부서·날짜·본문을 바꿉니다.
2. 일정, 예산, 실적 수치를 바꿉니다. 목표와 실적의 기간·단위를 맞춥니다.
   결과보고서의 예산 합계는 `budget.items`에만 적습니다. 카드와 본문의 `{budget.planned}`·`{budget.spent}`·
   `{budget.left}`(만 원)·`{budget.rate}`와 `{budget.rate_unit}`(집행률과 `%`) 표시는 생성 스크립트가 같은 항목에서
   계산해 채우므로, 집행액 한 항목만 고쳐도 카드·본문·표·집행률이 함께 바뀝니다. 계획액 합계가 0이면 표 아래와 같이
   카드도 `산정 제외`로 나옵니다. 집행액·잔액·집행률을 인용하는 글이 있으면 모든 항목에 `spent`가 있어야 하고,
   없으면 스크립트가 어떤 표시를 지워야 하는지 알려 주며 멈춥니다. `spent`가 없는 예산에는 `{budget.planned}`만 쓸 수 있습니다.
3. `layout`·`palette`·`font_pack` 옵션을 선택하여 문서를 생성합니다.
4. 생성한 HWPX와 미리보기를 확인하고, 긴 문구나 늘어난 표 행이 있으면 구성을 조정합니다.

## 실행

`main` 브랜치 개발 체크아웃을 설치한 환경에서 저장소 루트 기준으로 실행합니다.
처음 시작한다면 Python 가상 환경에서 두 저장소의 `main`을 나란히 받아 설치합니다.

```bash
git clone https://github.com/airmang/python-hwpx.git
git clone https://github.com/airmang/python-hwpx-automation.git
cd python-hwpx-automation
python -m pip install -e ../python-hwpx -e .
```

엔진도 체크아웃에서 설치하므로 다음 공개 PyPI 배포 전에도 `main`의 디자인 옵션을 사용할 수
있습니다. Python 3.12 개발 환경과 추가 검사 방법은 [기여 안내](../../CONTRIBUTING.md)를 참고하세요.

```bash
python examples/design_showcase/build.py --out out/design_showcase
```

기본 명령은 문서 9개와 `build.json`을 만듭니다. 색상·글꼴 비교 견본을 제외하고
계획서·결과보고서·레이아웃 비교 4개만 만들려면 다음과 같이 실행합니다.

```bash
python examples/design_showcase/build.py --out out/design_showcase --no-catalog
```

스크립트는 출력 문서를 저장한 뒤 다시 열어 구조 검사를 수행합니다. `build.json`에는
생성 버전, 적용한 디자인, 파일 해시, 검사 결과와 색상·글꼴 카탈로그가 기록됩니다.
이 명령에는 PNG 렌더링이 포함되지 않습니다.

## 파일 구성

| 파일 | 역할 |
|---|---|
| [build.py](build.py) | 입력 데이터를 읽어 예제 문서를 생성하는 스크립트 |
| [plan.json](plan.json) | 추진계획서의 내용·일정·예산·디자인 설정 |
| [report.json](report.json) | 결과보고서의 실적·집행·후속 조치·디자인 설정. 예산 합계 자리는 `{budget.*}` 표시 |
| [compose_gallery.py](compose_gallery.py) | 한컴 렌더 쪽 그림을 README 갤러리 이미지로 모으는 스크립트 |
| `samples/` | 바로 열어 볼 수 있는 합성 견본 2개와 해당 파일의 해시·생성 기록 |

생성 스크립트의 기본 출력 폴더는 저장소 루트의 `out/design_showcase/`입니다.

| 출력 파일 | 내용 |
|---|---|
| `annual_plan.hwpx` | 기관형 추진계획서 |
| `results_report.hwpx` | 브리프형(`brief`) 결과보고서 |
| `baseline_standard.hwpx` | 같은 요약 원고를 기관형으로 만든 비교 견본 |
| `baseline_brief.hwpx` | 같은 요약 원고를 정책형으로 만든 비교 견본 |
| `palette_ink_blue.hwpx`, `palette_teal.hwpx`, `palette_mono.hwpx` | 같은 요약 원고의 색상 비교 |
| `fonts_hancom_serif.hwpx`, `fonts_hancom_sans.hwpx` | 같은 요약 원고의 글꼴 비교 |
| `build.json` | 생성 버전·디자인·해시·구조 검사 기록 |

추진계획서와 결과보고서는 현재 입력으로 한컴오피스 한글 12.30.0(macOS)에서 각각 2쪽입니다.
각 레이아웃 비교에서는 다른 설정을 고정하고 레이아웃만 바꾸며, 색상·글꼴 비교도
해당 선택만 바꿉니다. 12가지 전체 조합을 모두 렌더링했다는 의미는 아닙니다.

다른 파일을 입력으로 사용하려면 기존 Python API로 생성할 수 있습니다.

```python
import json
from pathlib import Path

from hwpx_automation.office.authoring import create_document_from_plan

plan = json.loads(Path("my_plan.json").read_text(encoding="utf-8"))
plan["design"] = {
    "layout": "standard",
    "palette": "mono",
    "font_pack": "hancom_serif",
}
create_document_from_plan(plan).save("my_plan.hwpx")
```

`{budget.*}` 표시는 문서 계획 형식이 아니라 이 예제의 `build.py`가 채우는 것입니다. `report.json`을 직접 넘길 때는
`build.py`의 `fill_budget_figures(plan)`을 거치거나 표시 자리에 숫자를 적으세요. 그대로 넘기면 표시가 채워지지 않아
계획 검증에서 거절됩니다(단위 칸이 8자를 넘음).

블록별 입력 필드와 제한은 [디자인 프리셋 가이드](../../docs/design-presets.md#문서-정보와-블록)에
있습니다. 예산 금액은 원 단위로 입력하고, 지표의 대상 기간과 단위를 함께 확인하세요.

## 편집과 재생성

HWPX에서 글자와 표를 직접 고칠 수 있습니다. 표·도형으로 그린 간트와 그래프는 숫자만
고쳐도 자동으로 다시 계산되는 차트가 아닙니다. 기간·예산·실적이 달라지면 입력 데이터를
고치고 재생성하여 수치와 시각 표현을 함께 갱신하세요.

## 갤러리 이미지 만들기

README의 갤러리는 위 명령이 만드는 HWPX 9개와 본문·서식이 같은 문서를 한컴오피스 한글
12.30.0(macOS)으로 렌더한 쪽입니다. 문서에 지정한 함초롬바탕·함초롬돋움이 PDF에 그대로 들어갔고 대체 글꼴은 쓰지
않았습니다. 한컴이 있는 Mac에서 같은 이미지를 다시 만들려면 문서마다 렌더한 뒤 모읍니다.

```bash
for f in out/design_showcase/*.hwpx; do
  n=$(basename "$f" .hwpx)
  hwpx render-pdf "$f" "out/render/$n.pdf" --png "out/render/$n/page" --dpi 200 --backend mac --json
done
python examples/design_showcase/compose_gallery.py out/render --out docs/assets
```

`compose_gallery.py`는 쪽 그림의 크기만 맞춰 배경 위에 놓으며 문서 내용은 고치지 않습니다.
Pillow와 한글 UI 글꼴(Noto Sans KR 또는 Apple SD Gothic Neo)이 필요합니다.

파일별 해시·쪽 수와 렌더 환경은 [갤러리 생성 기록](../../docs/assets/design-provenance.json)에
기록했습니다. 쪽 그림은 옵션 이름을 `standard`·`brief`·`hancom_serif`로 바꾸기 전에 만든
파일을 렌더한 것이고, 갤러리 이미지는 그 그림을 새 옵션 이름으로 다시 모은 것입니다.
기록의 HWPX 해시는 현재 소스로 다시 만든 파일과 일치합니다(원래 저장 시각을
`SOURCE_DATE_EPOCH`로 지정할 때). 글꼴 비교 이미지는 본문 일부를 잘라 나란히 배치하며, 문서의 내용은 수정하지 않습니다.

한컴 환경에서 확인하는 방법은 [PDF 렌더 안내](../../docs/render-pdf.md)에 있습니다.
새로 만든 자료는 실제 제출 환경에서 쪽 수, 글꼴, 표 줄바꿈을 다시 확인하세요.

## 출처

예제의 문구·데이터·페이지 구성은 이 프로젝트를 위해 작성합니다. 다른 프로젝트의 견본
문서나 완성된 페이지 이미지를 입력 템플릿으로 사용하지 않습니다.

`samples/`의 두 HWPX는 기능을 설치하기 전에 결과를 열어 보고, README의 이미지와 입력
데이터를 대조하기 위해 포함한 작은 합성 견본입니다. 기관에서 수집한 실제 문서가 아니며,
계획서·결과보고서의 서로 다른 블록 구성을 보여 주는 용도로만 포함합니다. 색상·글꼴을
포함한 나머지 비교 견본은 위 명령으로 로컬에서 생성합니다.
