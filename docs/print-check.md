# check-print: 인쇄 가독성과 그림 품질 점검

배포할 문서가 **종이에서 읽히는지**와 **그림이 선명하게 나오는지**를 봅니다. 한/글 없이 저장된 문서에
적힌 서식만으로 계산하며, 파일은 읽기만 합니다. 쪽 그림을 보는 렌더링 검사(빈 쪽·잘림·겹침)와는 다른
검사입니다.

## 실행

```bash
hwpx check-print notice.hwpx --json
hwpx check-print notice.hwpx --min-font-pt 9 --min-image-dpi 200 --allowed-font "맑은 고딕" --allowed-font "함초롬바탕"
hwpx check-print notice.hwpx --policy policy.json --json
```

```python
from hwpx_automation.print_check import PrintPolicy, check_print

report = check_print("notice.hwpx", policy=PrintPolicy(min_font_pt=9))   # 경로 또는 열어 둔 HwpxDocument
for finding in report.findings:
    print(finding["code"], finding["message"])
for held in report.unmeasured:
    print(held["code"], held["reason"])
```

종료 코드는 `0` 알릴 것 없음, `1` 알릴 것 있음, `2` 사용법·입력·기준 오류, `3` 틀린 곳은 없으나 측정하지
못한 자리가 있음입니다.

## 알리는 것

| `code` | 뜻 |
|---|---|
| `low_contrast` | 글자색과 바탕색의 명도 대비가 기준보다 낮음. `textColor`, `backgroundColor`, `contrast` |
| `small_text` | 실제 글의 크기가 기준보다 작음. `sizePt` |
| `fills_alike_in_grayscale` | 한 표 안에서 색은 다른데 흑백으로 찍으면 밝기가 거의 같은 채우기 쌍. `fills`(색과 칸), `lightnessGap` |
| `font_not_allowed` | 허용 목록에 없는 글꼴이 실제 글에 쓰임(허용 목록을 줬을 때만). `font`, `characters`, `locations` |
| `image_low_resolution` | 놓인 크기 기준 해상도가 기준보다 낮음. `effectiveDpi`, `pixels`, `placedMm` |
| `image_aspect_changed` | 그림의 가로세로 비율이 원본과 다름. `stretch`(1보다 크면 가로로 늘어남) |

- **글자**: 실제 글이 든 런만 봅니다. 빈 문단과 공백만 든 런(간격용 1pt 문단 등)은 보지 않습니다. 메모와
  숨은 설명처럼 인쇄되지 않는 글도 보지 않습니다.
- **바탕색**: 런의 형광펜·글자 음영, 없으면 문단에서 바깥으로 나가며 처음 만나는 채워진 칸, 끝까지 없으면
  흰 쪽입니다. 중첩 표의 채우기 없는 칸은 바깥 칸을 따릅니다.
- **명도 대비**는 WCAG 대비율(1~21)입니다. 흑백 인쇄에서 남는 것이 이 밝기 차이입니다. 기본 기준 3.0은
  흰 바탕의 빨강(4.0)과 파랑은 지나가고 노랑·하늘색·옅은 회색 글자가 걸리는 값입니다.
- **글꼴**은 글자가 실제로 쓰는 것만 셉니다(한글은 한글 글꼴, 영문·숫자는 영문 글꼴). `fontsUsed`에 글꼴과
  글자 수가 늘 들어가고, 허용 목록은 띄어쓰기와 대소문자를 무시하고 비교합니다.
- **그림**: 해상도는 보이는 화소 ÷ 놓인 크기(인치)입니다. 300화소 그림을 100mm로 놓으면 약 76dpi입니다.
  자른 그림은 보이는 부분의 화소만 세고, 회전은 비율 변경으로 보지 않습니다. `images`에 그림마다 `pixels`,
  `placedMm`, `effectiveDpi`, `cropped`, `rotation`이 들어갑니다. `index`는 문서의 그림 순서입니다.

## 측정하지 못한 것 (`unmeasured`)

판정할 수 없는 자리는 통과시키지 않고 사유와 함께 돌려줍니다.

| `code` | 까닭 |
|---|---|
| `background_unknown` | 글상자·도형 안의 글(그 개체의 채우기는 읽지 않음), 그러데이션·그림·무늬 채우기 칸 |
| `text_color_unknown` | 글자색을 읽지 못함 |
| `image_size_unknown` | 그림의 화소 수를 읽지 못함(PNG, JPEG, GIF, BMP만 읽음) 또는 놓인 크기가 없음 |
| `table_unreadable` | 표의 병합 구조를 읽지 못함 |

## 기준 (`policy`)

| 키 | 기본값 | 뜻 |
|---|---|---|
| `minFontPt` | 8 | 이보다 작은 글을 알림 |
| `minContrast` | 3.0 | 명도 대비가 이보다 낮으면 알림 |
| `minImageDpi` | 150 | 해상도가 이보다 낮은 그림을 알림 |
| `aspectTolerance` | 0.03 | 비율이 이보다 더 다르면 알림(3%) |
| `grayscaleLightnessGap` | 8 | 색이 다른 두 채우기의 밝기(L*, 0~100) 차이가 이보다 작으면 알림 |
| `allowedFonts` | 없음 | 허용 글꼴 목록. 없으면 글꼴은 판정하지 않음 |

## 한계

- 서식에서 계산한 값이며 한/글로 찍어 본 결과가 아닙니다(`measurement`는 늘 `document_formatting`).
- 쪽 배경, 글상자·도형의 채우기, 그림 위에 겹친 글, 그림 안의 글자와 색은 보지 않습니다.
- 그림의 의도된 비율 변경(일부러 늘인 장식)과 실수는 구별하지 못합니다. 알린 것을 사람이 판단합니다.
- MCP 도구는 없습니다. Python과 명령줄로만 씁니다.

## 양식을 채울 때

높이를 줄이려고 1pt로 둔 빈 칸에 값을 쓰면 값도 1pt가 된다. `analyze_form_fill`과 `apply_form_fill`은 이 점검의 `small_text`(8pt 미만)로
**이번에 쓴 글만** 보고 알린다. 원래 작던 각주나 빈 간격 문단은 알리지 않으며, 글자 크기를 바꾸지도 않는다.

- `hwpx.formfill.v1`: 분석과 결과의 `smallText`에 자리와 크기가 있다. `review_required`가 참이면 `handoff_status`가 `ready`이고
  `style_preserved`가 참이어도 사람이 크기를 본 뒤에 전달한다.
- 혼합 양식 계획: 분석과 실제 저장이 `SmallTextWarning` 경고를 낸다. MCP 응답에서는 `warnings`에 실린다.
