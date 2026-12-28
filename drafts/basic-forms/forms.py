"""기본 양식 6종 시안. 엔진의 디자인 보고서 부품 위에 종류별 구성을 얹어 본 것이다."""
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path
from hwpx_automation.office.authoring.designed_report import _Report, _lines, _mm
from hwpx_automation.office.authoring.report_design import DesignOptions, Palette, _PALETTES

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "out")
PAL = dict(_PALETTES)
PAL["brick"] = Palette("#7A2E1D", "#B5523A", "#332926", "#7B6A64", "#E6D6CF", "#FAF2EE", ("#B5523A", "#DDA08F", "#F0D5CC"))
PAL["plum"] = Palette("#43305F", "#6D549A", "#2C2834", "#6C6578", "#DAD4E4", "#F4F1F8", ("#6D549A", "#A996C8", "#D9CFE8"))

LINE = {"ink_blue": "#A9B8C7", "teal": "#A5BDB4", "mono": "#A3ABB2", "brick": "#D3B5AA", "plum": "#BDB2CE"}


def lines(text, width, size):
    """표 줄 수 어림. 엔진 어림은 넉넉해서 한 줄을 두 줄로 세는 일이 있어 조금 줄인다."""
    return _lines(text, width * 1.12, size)


def day(y, m, d):
    return f"{y}. {m}. {d}.({'월화수목금토일'[date(y, m, d).weekday()]})"


class Form(_Report):
    def __init__(self, title, palette="ink_blue", font="hancom_serif", layout="standard"):
        super().__init__({"title": title, "blocks": []}, DesignOptions(layout=layout, font_pack=font))
        # 인쇄했을 때 칸이 또렷하도록 보고서보다 표 줄을 진하게 쓴다
        self.colors = replace(PAL[palette], line=LINE.get(palette, PAL[palette].line))

    def para(self, **k):
        k["words"] = True
        return super().para(**k)

    def b(self, type, **k):
        getattr(self, type)(dict(type=type, **k))

    # --- 제목 모양 ---
    def band(self, title, sub="", *, solid=False, size=20):
        """제목 띠. solid 는 색을 채운 띠, 아니면 위아래 굵은 줄."""
        c = self.colors
        height = 13 + (7 if sub else 0) + (5 if solid else 3)
        t = self.grid([self.WIDTH], [height])
        self.cell(t.cell(0, 0), title, size=size, role="title", bold=True, align="CENTER",
                  color="#FFFFFF" if solid else c.primary, fill=c.primary if solid else c.surface,
                  padding=(4, 4, 3, 3))
        if not solid:
            t.cell(0, 0).border_fill_id_ref = self.doc.styles.ensure_border_fill(
                sides={"left": None, "right": None,
                       "top": {"type": "SOLID", "width_mm": 0.7, "color": c.primary},
                       "bottom": {"type": "SOLID", "width_mm": 0.7, "color": c.primary}}, fill_color=c.surface)
        if sub:
            self.text(sub, parent=t.cell(0, 0), size=10.5, role="title", align="CENTER", leading=16, before=3,
                      color="#FFFFFF" if solid else c.muted)

    def meta(self, text, align="RIGHT"):
        self.text(text, size=9.5, role="caption", color=self.colors.muted, leading=14, before=5, after=6, align=align)

    def chip(self, number, title):
        """번호 상자와 제목. 장 구분."""
        self.text("", size=1, leading=9)
        t = self.grid([10, 2, 158], [8.5], keep=True)
        c = self.colors
        self.cell(t.cell(0, 0), number, size=12, role="title", bold=True, align="CENTER", color="#FFFFFF",
                  fill=c.primary, padding=(0, 0, 1, 1))
        self.cell(t.cell(0, 1), "", size=1, padding=(0, 0, 0, 0))
        self.cell(t.cell(0, 2), title, size=13, role="title", bold=True, color=c.primary, padding=(1, 1, 1, 1))
        t.cell(0, 2).border_fill_id_ref = self.doc.styles.ensure_border_fill(
            sides={"left": None, "right": None, "top": None,
                   "bottom": {"type": "SOLID", "width_mm": 0.4, "color": c.primary}})
        self.text("", size=1, leading=6, keep=True)

    def head(self, title, before=9):
        self.text("■ " + title, size=12, role="title", bold=True, color=self.colors.primary, leading=17,
                  before=before, after=4, keep=True)

    # --- 본문 ---
    def o(self, level, text, left_mm=None, **k):
        mark, size, left, bold = {1: ("□ ", 12, 5, True), 2: ("○ ", 11.2, 10, False), 3: ("- ", 10.6, 14, False)}[level]
        self.text(mark + text, size=size, leading=size * 1.6, after=3, before=3 if level == 1 else 0,
                  left_mm=left if left_mm is None else left_mm, hanging_mm=5 if level < 3 else 3.5, bold=bold,
                  role="title" if level == 1 else "body", keep=level == 1, **k)

    def kv(self, rows, *, label=26, size=10, height=8.8, blank=False):
        """항목·내용 표. 한 줄에 한 쌍 또는 두 쌍."""
        value = (self.WIDTH - 2 * label) / 2
        hs = [max(height, 3.6 + max(lines(v, (value if len(r) == 2 else self.WIDTH - label) - 5, size) * size * .5
                                    for _, v in r)) for r in rows]
        t = self.grid([label, value, label, value], hs)
        for i, r in enumerate(rows):
            if len(r) == 1:
                t.merge_cells(i, 1, i, 3)
            for j, (k, v) in enumerate(r):
                self.cell(t.cell(i, 2 * j), k, size=size - .3, bold=True, align="CENTER", grid=True,
                          color=self.colors.primary, fill=self.colors.surface)
                self.cell(t.cell(i, 2 * j + 1), v, size=size, grid=True, padding=(2.5, 2.5, 1.5, 1.5))
        return t

    def tbl(self, header, rows, widths, *, center=(), size=9.8, h=8.6, last_total=False, space=2):
        hs = [8.5] + [max(h, 3.6 + max(lines(str(v), widths[c] - 4.5, size) * size * .5 for c, v in enumerate(r)))
                      for r in rows]
        t = self.grid(widths, hs, repeat=True, flow=True)
        for c, v in enumerate(header):
            self.cell(t.cell(0, c), v, size=size - .2, bold=True, align="CENTER", grid=True,
                      color=self.colors.primary, fill=self.colors.surface)
        for i, r in enumerate(rows, 1):
            total = last_total and i == len(rows)
            for c, v in enumerate(r):
                self.cell(t.cell(i, c), str(v), size=size, bold=total or c == 0, grid=True,
                          align="CENTER" if c in center else "LEFT", fill=self.colors.surface if total else None)
        if last_total:  # 합계 줄의 빈칸은 이름 칸에 합친다
            end = next(c for c, v in enumerate(rows[-1]) if c and str(v))
            t.merge_cells(len(rows), 0, len(rows), end - 1)
            t.cell(len(rows), 0).paragraphs[0].para_pr_id_ref = self.para(leading=size * 1.4, align="CENTER")
        self.space(space)
        return t

    def box(self, title, lines, size=11):
        h = 5 + 5.5 + sum(_lines(x, self.WIDTH - 12, size) for x in lines) * size * .57
        t = self.grid([self.WIDTH], [h])
        self.cell(t.cell(0, 0), title, size=9.5, bold=True, color=self.colors.accent, fill=self.colors.surface,
                  left=True, padding=(5, 4, 2.5, 2.5))
        for x in lines:
            self.text(x, parent=t.cell(0, 0), size=size, role="body", leading=size * 1.6, before=2)
        self.space(2)

    def two(self, a, b, height):
        """좌우 두 칸: (제목, 항목들)."""
        t = self.grid([83, 4, 83], [8.5, height])
        for col, (title, items) in ((0, a), (2, b)):
            self.cell(t.cell(0, col), title, size=10, bold=True, align="CENTER", color=self.colors.primary,
                      fill=self.colors.surface, grid=True)
            c = t.cell(1, col)
            for i, x in enumerate(items):
                if not i:
                    self.cell(c, "· " + x, size=9.8, grid=True, padding=(3, 3, 2.5, 2.5))
                    c.paragraphs[0].para_pr_id_ref = self.para(leading=15, left_mm=3, hanging_mm=3)
                else:
                    self.text("· " + x, parent=c, size=9.8, role="table", leading=15, before=2, left_mm=3, hanging_mm=3)
            c.vertical_alignment = "TOP"
        for r in (0, 1):
            self.cell(t.cell(r, 1), "", size=1, padding=(0, 0, 0, 0))
        self.space(2)

    def save(self, name):
        self._gap = 0
        self.doc.save(OUT / name)
        print(name)


def plan():
    f = Form("2027년 디지털 배움터 운영 계획")
    f.band("2027년 디지털 배움터 운영 계획")
    f.meta("2027. 1.  |  한빛시 평생학습관 평생학습팀")
    f.box("추진 요지", ["시민 480명을 대상으로 디지털 기초·생활·심화 과정 24개 강좌를 운영하여, 일상에서 디지털 기기를 스스로 쓰는 힘을 기른다."])
    f.chip("Ⅰ", "추진 배경 및 목적")
    f.o(1, "추진 배경")
    f.o(2, "무인 주문기, 모바일 민원 등 비대면 서비스가 늘어 디지털 교육 수요가 커짐")
    f.o(2, "2026년 강좌 대기자가 발생하여 강좌 수와 운영 장소를 넓힐 필요가 있음")
    f.o(1, "운영 목적")
    f.o(2, "수준별 과정으로 배우는 사람의 출발점에 맞춘 교육 제공")
    f.o(2, "분관 운영을 늘려 가까운 곳에서 배울 수 있는 환경 마련")
    f.chip("Ⅱ", "운영 개요")
    f.kv([[("운영 기간", "2027. 3. ~ 12. (10개월)"), ("운영 대상", "한빛시민 480명")],
          [("운영 장소", "본관 및 분관 2곳"), ("운영 규모", "24개 강좌, 강좌당 20명")],
          [("운영 방법", "강좌당 10회(회당 2시간) 대면 수업, 주강사 1명과 보조강사 1명 배치")],
          [("소요 예산", "4,800만 원"), ("담당", "평생학습팀")]])
    f.chip("Ⅲ", "세부 운영 내용")
    f.tbl(["과정", "대상", "주요 내용", "강좌", "정원"],
          [["기초", "처음 배우는 시민", "스마트폰 조작, 문자·사진, 무선 인터넷", "10", "200명"],
           ["생활", "기본 조작이 되는 시민", "무인 주문기, 모바일 민원, 교통·병원 예약", "8", "160명"],
           ["심화", "생활 과정 수료자", "문서 작성, 사진·영상 편집, 생성형 AI 활용", "6", "120명"],
           ["합계", "", "", "24", "480명"]], [20, 42, 72, 16, 20], center=(0, 3, 4), last_total=True)
    f.chip("Ⅳ", "추진 일정")
    f.b("gantt", year=2027, rows=[
        dict(label="강사 모집·교육", start=1, end=2, checkpoints=[2]),
        dict(label="수강생 모집", start=2, end=8, checkpoints=[2, 8], group=1),
        dict(label="상반기 강좌", start=3, end=7), dict(label="하반기 강좌", start=9, end=12),
        dict(label="만족도 조사·결과 정리", start=11, end=12, checkpoints=[12], group=1)])
    f.chip("Ⅴ", "추진 체계")
    f.tbl(["구분", "담당", "역할"],
          [["총괄", "평생학습관장", "운영 방향 결정, 예산 승인"],
           ["운영", "평생학습팀", "강좌 편성, 수강생 모집, 강사 관리, 결과 정리"],
           ["현장", "본관·분관 담당자", "강의실과 기기 준비, 출결 확인, 안전 관리"]], [26, 44, 100], center=(0, 1))
    f.chip("Ⅵ", "소요 예산")
    f.b("budget", items=[
        dict(label="강사료", basis="24강좌 × 10회 × 120,000원", planned=28800000),
        dict(label="보조강사 수당", basis="24강좌 × 10회 × 40,000원", planned=9600000),
        dict(label="교재비", basis="480명 × 15,000원", planned=7200000),
        dict(label="홍보비", basis="안내지·현수막 제작 1식", planned=2400000)])
    f.chip("Ⅶ", "기대 효과 및 평가")
    f.o(2, "기초부터 심화까지 이어지는 과정으로 배운 내용을 생활에서 계속 활용")
    f.tbl(["성과 지표", "목표", "확인 방법"],
          [["수료율", "80% 이상", "출석부 기준 10회 중 8회 이상 참여한 비율"],
           ["만족도", "4.3점 이상 (5점 만점)", "강좌 마지막 회 설문"]], [40, 45, 85], center=(0, 1))
    f.footer()
    f.save("1-운영계획서.hwpx")


def result():
    f = Form("2026년 시민 독서 축제 결과 보고", "teal", "hancom_sans", "brief")
    f.plan["metadata"] = {"document_type": "결과 보고서", "date": "2026. 11.", "organization": "한빛시 평생학습관"}
    f.header()
    f.b("summary", title="한눈에 보기", text="참가자가 목표보다 240명 많았고, 만족도 조사에서 90.0%가 만족한다고 답했다. 청소년 참여는 목표에 미치지 못해 내년에 보완이 필요하다.")
    f.b("metrics", items=[dict(label="참가자", value="1,240", unit="명", note="목표 1,000명"),
                          dict(label="운영 프로그램", value="18", unit="개", note="강연 8, 체험 10"),
                          dict(label="만족 응답", value="90.0", unit="%", note="응답 300명"),
                          dict(label="예산 집행률", value="96.0", unit="%", note="1,440만 / 1,500만 원")])
    f.b("heading", text="행사 개요")
    f.kv([[("일시", day(2026, 10, 24) + " 10:00~17:00"), ("장소", "평생학습관 앞마당, 강당")],
          [("대상", "한빛시민 누구나"), ("주관", "평생학습관 독서문화팀")]])
    f.b("heading", text="추진 실적")
    f.tbl(["프로그램", "운영 내용", "횟수", "참가"],
          [["작가와의 만남", "작가 8명의 강연과 질의응답", "8회", "430명"],
           ["책 체험 마당", "책 만들기, 그림책 놀이 등 체험 10종", "종일", "610명"],
           ["책 나눔 장터", "읽은 책 교환과 기증", "종일", "200명"],
           ["합계", "", "", "1,240명"]], [38, 84, 22, 26], center=(2, 3), last_total=True)
    f.b("comparison", title="참가 인원: 목표와 실적", unit="명", items=[
        dict(label="어린이", target=400, actual=520), dict(label="청소년", target=200, actual=180),
        dict(label="성인", target=400, actual=540)])
    f.b("heading", text="만족도 조사")
    f.b("likert", scale=["매우 불만", "불만", "보통", "만족", "매우 만족"], items=[
        dict(label="행사 전반", counts=[4, 6, 20, 90, 180]), dict(label="안내와 이동 동선", counts=[8, 22, 60, 120, 90])])
    f.b("heading", text="예산 집행")
    f.b("budget", items=[dict(label="무대·부스", basis="무대 1식, 부스 10동", planned=6000000, spent=5900000),
                         dict(label="강연료", basis="8명 × 500,000원", planned=4000000, spent=4000000),
                         dict(label="운영 인력", basis="30명 × 100,000원", planned=3000000, spent=2850000),
                         dict(label="홍보물", basis="포스터·현수막 1식", planned=2000000, spent=1650000)])
    f.b("heading", text="행사 사진")
    t = f.grid([83, 4, 83], [34, 7])
    for col, cap in ((0, "작가와의 만남"), (2, "책 체험 마당")):
        f.cell(t.cell(0, col), "사진 넣는 자리", size=9.5, align="CENTER", color=f.colors.muted, fill=f.colors.surface, grid=True)
        f.cell(t.cell(1, col), cap, size=9, align="CENTER", color=f.colors.muted)
    for r in (0, 1):
        f.cell(t.cell(r, 1), "", size=1, padding=(0, 0, 0, 0))
    f.space(2)
    f.b("heading", text="평가와 개선 방향")
    f.two(("잘된 점", ["체험을 늘려 가족 단위 참여가 많았음", "강연을 두 곳에서 열어 대기를 줄임"]),
          ("보완할 점", ["청소년 참가가 목표보다 20명 적었음", "안내 표지가 부족해 길 문의가 많았음"]), 15)
    f.tbl(["개선 과제", "추진 내용", "담당", "시기"],
          [["청소년 참여 확대", "청소년 기획단을 꾸려 프로그램을 함께 기획", "독서문화팀", "2027. 3."],
           ["안내 체계 보완", "입구와 갈림길에 안내판을 두고 안내 인력 배치", "시설관리팀", "2027. 9."]],
          [36, 82, 28, 24], center=(2, 3))
    f.footer()
    f.save("2-결과보고서.hwpx")


def minutes():
    f = Form("회의록", "mono", "hancom_sans")
    # 제목과 확인란을 한 줄에 둔다
    t = f.grid([104, 10, 28, 28], [7, 15])
    t.merge_cells(0, 0, 1, 0); t.merge_cells(0, 1, 1, 1)
    f.cell(t.cell(0, 0), "회 의 록", size=24, role="title", bold=True, color=f.colors.primary, padding=(1, 1, 1, 1))
    for c, v in ((1, "확인"), (2, "작성"), (3, "검토")):
        if c == 1:
            f.cell(t.cell(0, c), "확\n인".replace("\n", " "), size=9, bold=True, align="CENTER", fill=f.colors.surface, grid=True, padding=(1, 1, 1, 1))
        else:
            f.cell(t.cell(0, c), v, size=9, align="CENTER", fill=f.colors.surface, grid=True, padding=(1, 1, 1, 1))
            f.cell(t.cell(1, c), "", grid=True)
    f.space(4)
    f.kv([[("회의명", "디지털 배움터 운영 준비 회의 (1차)")],
          [("일시", day(2027, 1, 14) + " 14:00~15:30"), ("장소", "평생학습관 2층 회의실")],
          [("참석", "평생학습팀장, 강좌 담당, 홍보 담당, 분관 담당 2명 (5명)")],
          [("불참", "시설 담당 (출장)"), ("작성자", "강좌 담당")]])
    f.head("회의 안건", 10)
    f.o(3, "안건 1. 상반기 강좌 편성과 장소 배정", left_mm=7)
    f.o(3, "안건 2. 수강생 모집 방법", left_mm=7)
    f.head("논의 내용과 결정 사항")
    c = f.colors
    rows = [("안건 1\n강좌 편성", ["상반기에 기초 과정을 먼저 열고, 생활 과정은 5월부터 시작하자는 의견", "분관은 강의실이 한 곳뿐이라 같은 시간에 두 강좌를 열기 어려움"],
             "기초 6개, 생활 4개 강좌를 상반기에 연다. 분관은 오전과 오후로 나누어 운영한다."),
            ("안건 2\n수강생 모집", ["온라인 신청이 어려운 시민을 위해 전화와 방문 신청이 필요함", "지난해 대기자에게 먼저 안내하자는 의견"],
             "온라인·전화·방문 신청을 함께 받는다. 지난해 대기자에게는 모집 3일 전에 문자로 안내한다.")]
    t = f.grid([28, 80, 62], [8.5, 28, 28], repeat=True)
    for i, v in enumerate(("안건", "논의 내용", "결정 사항")):
        f.cell(t.cell(0, i), v, size=9.6, bold=True, align="CENTER", fill=c.surface, grid=True, color=c.primary)
    for r, (a, talk, dec) in enumerate(rows, 1):
        x, y = a.split("\n")
        f.cell(t.cell(r, 0), x, size=9.8, bold=True, align="CENTER", grid=True)
        f.text(y, parent=t.cell(r, 0), size=9.8, role="table", align="CENTER", leading=14.5, before=2)
        f.cell(t.cell(r, 1), "· " + talk[0], size=9.8, grid=True, padding=(3, 3, 2, 2))
        t.cell(r, 1).paragraphs[0].para_pr_id_ref = f.para(leading=15.5, left_mm=3, hanging_mm=3)
        for z in talk[1:]:
            f.text("· " + z, parent=t.cell(r, 1), size=9.8, role="table", leading=15.5, before=3, left_mm=3, hanging_mm=3)
        f.cell(t.cell(r, 2), dec, size=9.8, bold=True, grid=True, padding=(3, 3, 2, 2))
        t.cell(r, 2).paragraphs[0].para_pr_id_ref = f.para(leading=15.5)
    f.space(2)
    f.head("후속 조치")
    f.tbl(["할 일", "담당", "기한", "확인"],
          [["상반기 강좌 시간표 확정", "강좌 담당", day(2027, 1, 22), ""],
           ["분관 강의실 사용 시간 조정", "분관 담당", day(2027, 1, 22), ""],
           ["모집 안내문과 신청 양식 준비", "홍보 담당", day(2027, 1, 29), ""]], [82, 30, 38, 20], center=(1, 2, 3))
    f.head("다음 회의")
    f.o(3, day(2027, 2, 4) + " 14:00, 평생학습관 2층 회의실 / 모집 준비 상황 점검", left_mm=7)
    f.save("3-회의록.hwpx")


def apply():
    f = Form("참가 신청서", "ink_blue", "hancom_sans")
    f.band("프로그램 참가 신청서", size=21)
    f.meta("※ 해당하는 곳의 [  ] 안에 √ 표시를 해 주세요.", "LEFT")
    c = f.colors
    t = f.grid([26, 28, 45, 28, 43], [11, 11, 11, 11])
    t.merge_cells(0, 0, 3, 0)

    def lab(r, k, v):
        f.cell(t.cell(r, k), v, size=10, bold=True, align="CENTER", fill=c.surface, grid=True, color=c.primary)

    def val(r, k, v=""):
        f.cell(t.cell(r, k), v, size=10, grid=True, padding=(2.5, 2.5, 1.5, 1.5))
    lab(0, 0, "신청인")
    lab(0, 1, "성명"); val(0, 2); lab(0, 3, "생년월일"); val(0, 4, "        .    .    .")
    lab(1, 1, "연락처"); val(1, 2); lab(1, 3, "전자우편"); val(1, 4)
    lab(2, 1, "주소"); t.merge_cells(2, 2, 2, 4); val(2, 2)
    lab(3, 1, "비상 연락처"); t.merge_cells(3, 2, 3, 4)
    val(3, 2, "성명:                  관계:             전화:")
    f.space(3)
    t = f.grid([26, 48, 48, 48], [11, 11, 11, 34, 11])
    for r, (name, choices) in enumerate((("신청 과정", ("기초 과정", "생활 과정", "심화 과정")),
                                         ("희망 장소", ("본관", "동부 분관", "서부 분관")),
                                         ("희망 시간", ("평일 오전", "평일 오후", "토요일 오전")))):
        lab(r, 0, name)
        for k, choice in enumerate(choices, 1):
            val(r, k, "[  ] " + choice)
    for r, name, text in ((3, "신청 이유", ""), (4, "알게 된 경로", "[  ] 누리집    [  ] 문자 안내    [  ] 이웃 소개    [  ] 그 밖 (              )")):
        t.merge_cells(r, 1, r, 3)
        lab(r, 0, name); val(r, 1, text)
    f.space(3)
    f.head("개인정보 수집·이용 동의", 6)
    f.tbl(["수집 항목", "이용 목적", "보유 기간"],
          [["성명, 생년월일, 연락처, 전자우편, 주소, 비상 연락처", "참가자 선정과 안내, 비상시 연락", "과정이 끝난 뒤 1년"]],
          [70, 60, 40], center=(2,), size=9.5, h=13, space=1)
    f.text("동의하지 않을 수 있으며, 이 경우 프로그램 참가가 제한될 수 있습니다.", size=9.3, role="caption", color=c.muted, leading=14, before=2, after=3)
    f.text("위와 같이 개인정보를 수집·이용하는 데 동의합니까?      [  ] 동의함      [  ] 동의하지 않음", size=10.3, role="title", bold=True, leading=16, after=14)
    f.text("위와 같이 프로그램 참가를 신청합니다.", size=11.5, leading=18, align="CENTER", after=12)
    f.text("년          월          일", size=11.5, leading=18, align="CENTER", after=12)
    f.text("신청인:                                   (서명 또는 인)", size=11.5, leading=18, align="RIGHT", after=16)
    f.text("한빛시 평생학습관장 귀하", size=15, role="title", bold=True, leading=22, color=c.primary)
    f.save("4-신청서.hwpx")


def notice():
    f = Form("봄맞이 가족 책 축제", "brick", "hancom_sans")
    f.band("봄맞이 가족 책 축제", "책과 함께 걷는 토요일, 온 가족을 초대합니다", solid=True, size=26)
    f.text("", size=1, leading=10)
    c = f.colors
    t = f.grid([54, 4, 54, 4, 54], [30])
    for i, (k, v, n) in enumerate((("언제", day(2027, 4, 17), "10:00 ~ 16:00"), ("어디서", "평생학습관 앞마당", "비가 오면 1층 강당"), ("누가", "한빛시민 누구나", "참가비 없음"))):
        x = t.cell(0, 2 * i)
        f.cell(x, k, size=10, bold=True, align="CENTER", color=c.accent, fill=c.surface, padding=(2, 2, 3, 3))
        f.text(v, parent=x, size=13, role="title", bold=True, align="CENTER", color=c.primary, leading=20, before=3)
        f.text(n, parent=x, size=10, role="table", align="CENTER", color=c.text, leading=15, before=2)
        if i:
            f.cell(t.cell(0, 2 * i - 1), "", size=1, padding=(0, 0, 0, 0))
    f.space(3)
    f.text("새봄을 맞아 가족이 함께 책을 읽고 즐기는 자리를 마련했습니다. 작가를 만나고, 나만의 책을 만들고, 다 읽은 책을 이웃과 나누어 보세요.",
           size=11.5, leading=19, after=4)
    f.head("프로그램")
    f.tbl(["시간", "프로그램", "장소", "참여 방법"],
          [["10:00~10:30", "여는 마당: 어린이 합창", "앞마당 무대", "자유 관람"],
           ["10:30~12:00", "그림책 작가와의 만남", "1층 강당", "사전 신청 80명"],
           ["13:00~15:00", "나만의 책 만들기", "체험 천막", "사전 신청 60명"],
           ["10:00~16:00", "책 나눔 장터, 야외 책방", "앞마당", "현장 참여"]], [32, 64, 36, 38], center=(0, 2, 3), size=10.2, h=9.5)
    f.head("신청 방법")
    f.b("steps", items=[dict(label="신청하기", detail="3월 22일부터 4월 9일까지 누리집 또는 전화로 신청"),
                        dict(label="확인 문자 받기", detail="4월 13일까지 신청 결과를 문자로 안내"),
                        dict(label="행사 날 참여", detail="시작 10분 전까지 안내소에서 이름 확인")])
    f.head("알려 드립니다")
    for x in ("주차 공간이 넉넉하지 않으니 대중교통을 이용해 주세요.", "나눔 장터에는 한 가족이 책 10권까지 가져올 수 있습니다.",
              "행사 사진이 소식지에 실릴 수 있습니다. 원하지 않으면 안내소에 말씀해 주세요."):
        f.text("· " + x, size=10.8, leading=17.5, after=2, left_mm=5, hanging_mm=3)
    f.text("", size=1, leading=9)
    t = f.grid([f.WIDTH], [17])
    f.cell(t.cell(0, 0), "문의  독서문화팀  ☎ 000-000-0000  |  누리집 www.example.kr", size=11, bold=True, align="CENTER", color=c.primary, fill=c.surface, top=True)
    f.text("한빛시 평생학습관", parent=t.cell(0, 0), size=12, role="title", bold=True, align="CENTER", color=c.primary, leading=18, before=3)
    f.save("5-행사안내문.hwpx")


def onepage():
    f = Form("분관 야간 운영 시범 실시 검토", "plum", "hancom_sans", "brief")
    f.plan["metadata"] = {"document_type": "1쪽 요약 보고", "date": "2027. 1. 18.", "organization": "평생학습팀"}
    f.header()
    f.box("결론", ["동부 분관을 4월부터 6월까지 주 2회 21시까지 여는 시범 운영을 제안합니다. 필요한 예산은 624만 원입니다."], 12)
    f.head("왜 필요한가", 7)
    f.o(3, "평일 낮에 오기 어려운 직장인의 이용 요청이 이어지고 있음", left_mm=7)
    f.o(3, "지금은 모든 분관이 18시에 닫아, 퇴근 뒤 이용할 수 있는 곳이 없음", left_mm=7)
    f.head("대안 비교", 7)
    f.tbl(["구분", "1안. 주 2회 시범 운영 (제안)", "2안. 매일 야간 운영", "3안. 현행 유지"],
          [["운영", "화·목 21시까지, 1개 분관", "평일 21시까지, 1개 분관", "18시 종료"],
           ["예산(3개월)", "624만 원", "1,560만 원", "없음"],
           ["장점", "적은 비용으로 수요를 확인", "이용 기회가 가장 넓음", "추가 부담 없음"],
           ["단점", "이용 요일이 제한됨", "수요가 적으면 부담 큼", "이용 요청 미해결"]],
          [26, 52, 48, 44], center=(0,), size=9.6)
    f.head("소요 예산", 7)
    f.tbl(["항목", "산출 근거", "금액"],
          [["운영 인력", "2명 × 26일 × 3시간 × 30,000원", "468만 원"],
           ["냉난방·전기", "26일 × 60,000원", "156만 원"], ["합계", "", "624만 원"]], [40, 95, 35], center=(2,), last_total=True, size=9.6, h=8)
    f.head("추진 일정", 7)
    f.b("steps", items=[dict(label="2월", detail="운영안 확정, 인력 모집"), dict(label="3월", detail="시민 안내, 시설 점검"),
                        dict(label="4~6월", detail="시범 운영, 이용자 집계"), dict(label="7월", detail="결과 보고, 계속 여부 결정")])
    f.box("결정이 필요한 사항", ["① 시범 운영 실시 여부    ② 예산 624만 원 배정    ③ 운영 분관(동부) 확정"], 11)
    f.save("6-1쪽요약보고.hwpx")


OUT.mkdir(exist_ok=True)
for make in (plan, result, minutes, apply, notice, onepage):
    make()
