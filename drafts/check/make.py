"""기본 양식 확인용 문서: 완성 예시 12개와 길거나 짧은 내용, 사진, 다른 색."""
from copy import deepcopy
from pathlib import Path
import struct, sys, zlib
from hwpx_automation.basic_documents import create_basic_document, list_basic_documents, sample_content
out = Path(__file__).parent / "out"; out.mkdir(exist_ok=True)
def png(name, w, h, c):
    raw = b"".join(b"\0" + bytes(v for x in range(w) for v in (c[0], (c[1] + x // 4) % 256, (c[2] + y // 4) % 256)) for y in range(h))
    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    p = Path(name); p.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")); return name
def make(name, kind, content, **o):
    create_basic_document(kind, content, **o).save(out / f"{name}.hwpx"); print(name)
looks = ("standard", "design")
for n, k in enumerate(list_basic_documents(), 1):
    for look in looks: make(f"{n}-{look}", k["kind"], sample_content(k["kind"]), look=look)
S = {k["kind"]: sample_content(k["kind"]) for k in list_basic_documents()}
long = deepcopy(S["operating_plan"]); long["title"] = "2027년 한빛시 시민 디지털 역량 강화를 위한 평생학습 운영 계획"
long["programs"]["rows"] = [[f"과정 {i}", "스마트폰 조작과 문자, 사진, 무선 인터넷 연결을 차례로 배우고 생활에서 써 보는 과정", i, f"{i*20}명"] for i in range(1, 16)]
long["programs"]["total"] = None; long["effects"] = ["배운 내용을 생활에서 계속 활용"]; long["budget"][0]["amount"] = 28800500
long["roles"] = [{"name": f"담당 {i}", "duty": "강좌 편성과 수강생 모집, 강사 관리, 결과 정리와 다음 해 계획 준비까지 이어서 맡음"} for i in range(1, 9)]
res = deepcopy(S["result_report"]); res["metrics"] = res["metrics"][:3]; res["title"] = "한빛시 시민 독서 축제와 책 나눔 한마당"
res["photos"] = [{"path": png("p1.png", 400, 300, (40, 90, 60)), "caption": "가로 사진"}, {"path": png("p2.png", 300, 500, (200, 90, 60)), "caption": "세로 사진"}]
mi = deepcopy(S["minutes"]); mi["title"] = "디지털 배움터 상반기 운영과 분관 확대를 위한 관계 부서 준비 회의"; mi["topics"] = mi["topics"] * 4
ap = deepcopy(S["application"]); ap["groups"][1]["fields"][0]["options"] = ["기초 과정", "생활 과정", "심화 과정", "강사 양성 과정", "특별 강좌"]; ap["groups"][1]["fields"][1]["options"] = ["참가", "불참"]
no = {k: S["event_notice"][k] for k in ("title", "organization", "date", "time", "place", "audience", "fee", "contact")}; no["title"] = "한빛시 청소년 과학 체험 한마당"
no2 = deepcopy(S["event_notice"]); no2["programs"] = no2["programs"] * 2
br = deepcopy(S["one_page_brief"]); br["headline"] = ""; br["options"] = br["options"][:2]; br["decisions"] = ["시범 운영 실시", "예산 624만 원", "동부 분관 확정", "안내 시작 시기"]
for look in looks:
    make(f"7-long-plan-{look}", "operating_plan", long, look=look); make(f"8-photo-result-{look}", "result_report", res, look=look, color="orange")
    make(f"9-long-minutes-{look}", "minutes", mi, look=look, color="green"); make(f"10-choices-{look}", "application", ap, look=look, color="ink")
    make(f"11-short-notice-{look}", "event_notice", no, look=look, color="blue"); make(f"12-full-notice-{look}", "event_notice", no2, look=look, color="violet")
    make(f"13-brief-{look}", "one_page_brief", br, look=look, color="green")
