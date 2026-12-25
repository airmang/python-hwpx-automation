# remove-photo-location: 사진의 위치 정보 지우기

휴대전화로 찍은 사진에는 찍은 곳의 좌표가 남아 있을 수 있고, 문서에 넣어도 그대로 따라갑니다. 이 명령은
문서 속 사진에서 **위치 정보만** 지운 사본을 새 파일로 씁니다. 원본은 바꾸지 않습니다.

```bash
hwpx remove-photo-location activity.hwpx --out activity-share.hwpx
```

```python
from hwpx_automation.image_location_removal import remove_image_locations

result = remove_image_locations("activity.hwpx", "activity-share.hwpx")
print(result["status"], result["output"], result["notCleaned"])
```

| `status` | 뜻 | 종료 코드 |
|---|---|---|
| `removed` | 모든 사진에서 지웠음 | 0 |
| `nothing_to_remove` | 위치 정보가 든 사진이 없음. **새 파일을 만들지 않음** | 0 |
| `partial` | 읽거나 지우지 못한 사진이 있음. `notCleaned`에 까닭이 있음 | 1 |

- 화질, 회전 정보, 촬영 날짜, 사진 파일의 크기는 그대로입니다. 사진을 다시 압축하지 않습니다.
- 문서에 보이지 않고 파일 안에만 남은 사진도 지웁니다.
- `--out` 자리에 파일이 이미 있으면 덮어쓰지 않고 멈춥니다.
- 좌표 값은 결과나 오류 글에 나오지 않습니다.

JPEG, PNG, WebP, TIFF, GIF를 다룹니다. HEIC, 깨진 사진, 암호화된 사진은 손대지 않고 `notCleaned`로 알립니다.
카메라 제조사 메모(MakerNote)에만 든 위치는 찾지 못합니다. 사진에 찍힌 얼굴, 이름표, 간판도 보지 않습니다.

위치 정보가 있는지만 알고 싶으면 `scan_personal_info`를 쓰세요.
