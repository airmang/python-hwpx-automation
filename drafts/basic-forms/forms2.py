"""기본 양식 6종 시안 2차. 넓은 여백, 큰 숫자, 왼쪽 이름 단, 가는 가로줄, 강조색 하나."""
import sys
from datetime import date
from pathlib import Path
from hwpx_automation.office.authoring.designed_report import _Report, _mm
from hwpx_automation.office.authoring.report_design import DesignOptions, Palette

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "out2")
HEAD = sys.argv[2] if len(sys.argv) > 2 else "맑은 고딕"
BODY = sys.argv[3] if len(sys.argv) > 3 else "맑은 고딕"
INK, SUB, HAIR, PALE, WHITE = "#14171C", "#667080", "#D5D9DF", "#F4F5F7", "#FFFFFF"
SIDE, MAIN = 40.0, 130.0


def day(y, m, d, week=True):
    return f"{y}. {m}. {d}." + (f"({'월화수목금토일'[date(y, m, d).weekday()]})" if week else "")


class Doc(_Report):
    def __init__(self, title, accent, *, top=18, bottom=16, tint=PALE):
        super().__init__({"title": title, "blocks": []}, DesignOptions())
        self.a, self.tint = accent, tint
        self.colors = Palette(INK, accent, INK, SUB, HAIR, tint, (accent, HAIR, tint))
        self.doc.page.setup(paper_size="A4", margin_left_mm=20, margin_right_mm=20, margin_top_mm=top,
                            margin_bottom_mm=bottom, header_margin_mm=0, footer_margin_mm=8)

    # 글자: 큰 글자일수록 자간을 조인다
    def char(self, *, size=10.0, role="body", color=None, bold=False):
        track = -8 if size >= 24 else -6 if size >= 14 else -4
        key = (role in ("title", "numbers"), size, color or INK, bold, track)
        if key not in self._char_cache:
            self._char_cache[key] = self.doc.styles.ensure_run(
                font=HEAD if key[0] else BODY, size=size, color=color or INK, bold=bold, letter_spacing=track)
        return self._char_cache[key]

    def para(self, **k):
        k["words"] = True
        return super().para(**k)

    # 칸 하나: 선은 그린 쪽만, 글은 (글, 크기, 색, 굵게[, 줄 높이, 앞 간격, 정렬]) 목록
    def put(self, cell, lines, *, fill=None, top=None, bottom=None, left=None, pad=(0, 0, 0, 0), v="TOP", align="LEFT", seal=True):
        for p in tuple(cell.paragraphs)[1:]:
            p.remove()
        own = (0.12, fill) if seal and fill and fill != WHITE else None  # 색 칸끼리 맞닿은 곳에 흰 실금이 비치지 않게
        top, bottom, left = top or own, bottom or own, left or own
        side = lambda s: None if s is None else {"type": "SOLID", "width_mm": s[0], "color": s[1]}
        cell.border_fill_id_ref = self.doc.styles.ensure_border_fill(
            sides={"left": side(left), "right": side(own), "top": side(top), "bottom": side(bottom)}, fill_color=fill)
        cell.set_margins(left=_mm(pad[0]), right=_mm(pad[1]), top=_mm(pad[2]), bottom=_mm(pad[3]))
        for i, line in enumerate(lines or [("", 1, INK, False)]):
            text, size, color, bold, lead, before, al = (*line, *(None, 0, align)[len(line) - 4:])
            if 1 < size <= 11:  # 읽는 글은 실제 공공 문서에 가깝게 키운다
                size, lead = size + 1, (lead or size * 1.5) + 1.5
            self.text(text, parent=cell, first=i == 0, size=size, color=color, bold=bold, leading=lead or size * 1.5,
                      before=before or 0, align=al, role="title" if bold else "body")
        cell.vertical_alignment = v
        return cell

    def bleed(self, x, y, w, h, color, host, *, shape="rect"):
        """종이 끝까지 닿는 색면. 글 뒤에 놓는다."""
        make = self.doc.shapes.add_rectangle if shape == "rect" else self.doc.shapes.add_ellipse
        s = make(width=_mm(w), height=_mm(h), paragraph=host, line_color=color, line_width_mm=0.12, fill_color=color,
                 treat_as_char=False)
        s.set_position(text_wrap="BEHIND_TEXT", horizontal_relative_to="PAPER", vertical_relative_to="PAPER",
                       horizontal_alignment="LEFT", vertical_alignment="TOP", horizontal_offset=_mm(x),
                       vertical_offset=_mm(y), flow_with_text=False, allow_overlap=True)
        s.numbering_type = "NONE"
        return s

    def gap(self, mm):
        self.text("", size=1, leading=mm * 72 / 25.4)

    def side(self, no, title, note=""):
        out = [(no, 9, self.a, True, 13), (title, 12.5, INK, True, 18, 1)]
        return out + ([(note, 8.5, SUB, False, 13, 3)] if note else [])

    def section(self, no, title, widths, rows, *, header=None, right=(), heights=9.0, note="", size=9.8, total=False,
                gap=8):
        """왼쪽 이름 단 + 오른쪽 표. 세로줄은 없고 가로 머리카락 줄만 쓴다."""
        data = ([header] if header else []) + rows
        hs = [7.5] if header else []
        hs += list(heights) if isinstance(heights, (list, tuple)) else [heights] * len(rows)
        least = 17 + (5 * (1 + len(note) // 16) if note else 0)
        if sum(hs) < least:
            hs[-1] += least - sum(hs)
        t = self.grid([SIDE] + widths, hs)
        if len(hs) > 1:
            t.merge_cells(0, 0, len(hs) - 1, 0)
        self.put(t.cell(0, 0), self.side(no, title, note), top=(0.4, INK), pad=(0, 4, 2.2, 0))
        for r, row in enumerate(data):
            head = bool(header) and r == 0
            last = total and r == len(data) - 1
            for c, value in enumerate(row):
                lines = value if isinstance(value, list) else [
                    (str(value), 8.5 if head else size, SUB if head else INK, (last or c == 0) and not head)]
                self.put(t.cell(r, c + 1), lines, v="CENTER", align="RIGHT" if c in right else "LEFT",
                         top=(0.4, INK) if r == 0 else (0.4, INK) if last else (0.12, HAIR),
                         pad=(0 if c == 0 else 2, 0 if c == len(row) - 1 else 2, 1.2, 1.2))
        self.gap(gap)
        return t

    def save(self, name):
        self._gap = 0
        self.doc.save(OUT / name)
        print(name)

    def number(self):
        foot = self.doc.page.set_page_number(target="footer", alignment="RIGHT", control=False)
        for p in foot.paragraphs:
            p.para_pr_id_ref = self.para(leading=11, align="RIGHT")
            for run in p.runs:
                run.char_pr_id_ref = self.char(size=8.5, color=SUB)


def plan():
    f = Doc("디지털 배움터 운영 계획", "#1F45FF", tint="#EEF1FF")
    t = f.grid([120, 50], [84])
    f.bleed(0, 0, 210, 110, f.a, t.paragraph)
    f.bleed(126, 14, 96, 96, "#4666FF", t.paragraph, shape="ellipse")
    f.bleed(112, 74, 30, 30, "#D8FF45", t.paragraph, shape="ellipse")
    f.put(t.cell(0, 0), [("운영 계획 2027", 10, "#C9D3FF", True, 15), ("디지털 배움터", 36, WHITE, True, 46, 16),
                         ("운영 계획", 36, WHITE, True, 46), ("누구나 디지털 기기를 스스로 쓰는 도시", 12.5, WHITE, False, 19, 12)])
    f.put(t.cell(0, 1), [("한빛시 평생학습관", 9.5, WHITE, True, 15), ("평생학습팀", 9.5, WHITE, False, 15), ("2027. 1.", 9.5, WHITE, False, 15)], align="RIGHT")
    f.gap(14)
    t = f.grid([56, 56, 58], [25])
    for i, (n, u, d) in enumerate((("480", "명", "모집하는 시민"), ("24", "강좌", "기초·생활·심화 세 과정"), ("4,800", "만 원", "한 해 예산"))):
        c = f.put(t.cell(0, i), [(d, 9, SUB, False, 14), (n, 34, INK, True, 42, 2)])
        c.paragraphs[1].add_run(" " + u, char_pr_id_ref=f.char(size=12, bold=True, role="title"))
    f.gap(7)
    f.section("01", "왜 하는가", [18, 112], [
        ["배경", [("비대면 민원과 무인 주문기가 늘어 디지털 교육 수요가 커졌습니다. 2026년에는 강좌 대기자도 생겼습니다.", 10, INK, False, 16)]],
        ["목적", [("배우는 사람의 출발점에 맞춘 과정을 가까운 곳에서 엽니다.", 10, INK, False, 16)]]], heights=[15, 10])
    f.section("02", "운영 개요", [26, 104], [["기간", "2027. 3. ~ 12. (10개월)"], ["장소", "본관과 분관 2곳"],
              ["방법", "강좌당 10회, 회당 2시간 대면 수업"], ["인력", "강좌마다 주강사 1명, 보조강사 1명"]], heights=9.2)
    f.section("03", "맡은 일", [34, 96], [["평생학습관장", "운영 방향 결정, 예산 승인"], ["평생학습팀", "강좌 편성, 수강생 모집, 강사 관리"],
              ["본관·분관 담당", "강의실과 기기 준비, 출결과 안전 관리"]], heights=9.2)
    f.text("", size=1, leading=1).page_break = True
    f.section("04", "세 가지 과정", [20, 74, 18, 18], [
        ["기초", "스마트폰 조작, 문자와 사진, 무선 인터넷", "10", "200명"], ["생활", "무인 주문기, 모바일 민원, 병원 예약", "8", "160명"],
        ["심화", "문서 작성, 사진·영상 편집, 생성형 AI", "6", "120명"], ["합계", "", "24", "480명"]],
        header=["과정", "배우는 내용", "강좌", "정원"], right=(2, 3), total=True)
    # 일정: 이름 단 + 열두 달
    tasks = [("강사 모집·교육", 1, 2, 0), ("수강생 모집", 2, 8, 1), ("상반기 강좌", 3, 7, 0), ("하반기 강좌", 9, 12, 0), ("만족도 조사·정리", 11, 12, 1)]
    t = f.grid([SIDE, 34] + [8] * 12, [7.5] + [8.5] * 5)
    t.merge_cells(0, 0, 5, 0)
    f.put(t.cell(0, 0), f.side("05", "추진 일정"), top=(0.4, INK), pad=(0, 4, 2.2, 0))
    f.put(t.cell(0, 1), [("월", 8.5, SUB, False)], top=(0.4, INK), v="CENTER")
    for m in range(1, 13):
        f.put(t.cell(0, m + 1), [(str(m), 8.5, SUB, False)], top=(0.4, INK), v="CENTER", align="CENTER")
    for r, (name, s, e, light) in enumerate(tasks, 1):
        f.put(t.cell(r, 1), [(name, 9.5, INK, True)], top=(0.12, HAIR), v="CENTER")
        t.merge_cells(r, s + 1, r, e + 1)
        for m in [m for m in range(1, 13) if not s < m <= e]:
            f.put(t.cell(r, m + 1), None, top=(1, WHITE) if s <= m <= e else (0.12, HAIR), bottom=(1, WHITE) if s <= m <= e else None,
                  fill=("#A9B8FF" if light else f.a) if s <= m <= e else None, seal=False)
    f.gap(8)
    f.section("06", "예산", [34, 66, 30], [
        ["강사료", "24강좌 × 10회 × 120,000원", "2,880"], ["보조강사 수당", "24강좌 × 10회 × 40,000원", "960"],
        ["교재비", "480명 × 15,000원", "720"], ["홍보비", "안내지와 현수막 제작", "240"], ["합계", "", "4,800"]],
        header=["항목", "산출 근거", "만 원"], right=(2,), total=True, heights=9.2)
    f.gap(3)
    t = f.grid([83, 4, 83], [38])
    for c, (n, d, k) in ((0, ("80%", "10회 중 8회 이상 참여한 비율", "성과 목표 1  수료율")), (2, ("4.3점", "마지막 회 설문, 5점 만점", "성과 목표 2  만족도"))):
        f.put(t.cell(0, c), [(k, 9.5, INK, True, 15), (n, 34, f.a, True, 44), (d, 9.5, INK, False, 15, 2)], fill=f.tint, pad=(5, 4, 4, 3), v="CENTER")
    f.put(t.cell(0, 1), None)
    f.number()
    f.save("plan.hwpx")


def result():
    f = Doc("시민 독서 축제 결과 보고", "#00785A", tint="#E8F4EF")
    t = f.grid([120, 50], [43])
    f.put(t.cell(0, 0), [("결과 보고 2026", 10, f.a, True, 15), ("시민 독서 축제", 32, INK, True, 41, 5), ("목표보다 240명 더 왔습니다", 15, INK, True, 23, 5)])
    f.put(t.cell(0, 1), [("한빛시 평생학습관", 9.5, INK, True, 15), ("독서문화팀", 9.5, SUB, False, 15), ("2026. 11.", 9.5, SUB, False, 15)], align="RIGHT")
    f.gap(3)
    # 크기가 다른 타일
    t = f.grid([82, 4, 40, 4, 40], [34, 4, 34])
    t.merge_cells(0, 0, 2, 0); t.merge_cells(2, 2, 2, 4)
    c = f.put(t.cell(0, 0), [("참가자", 10.5, WHITE, True, 16), ("1,240", 56, WHITE, True, 68, 34), ("목표 1,000명의 124%", 10.5, "#BFE3D6", False, 16, 4)], fill=f.a, pad=(6, 4, 6, 4))
    c.paragraphs[1].add_run(" 명", char_pr_id_ref=f.char(size=16, color=WHITE, bold=True, role="title"))
    f.put(t.cell(0, 2), [("만족 응답", 9, SUB, False, 14), ("90.0%", 25, INK, True, 33, 8), ("응답 300명", 8.5, SUB, False, 13, 1)], fill=f.tint, pad=(4, 2, 4, 2))
    f.put(t.cell(0, 4), [("예산 집행률", 9, SUB, False, 14), ("96.0%", 25, INK, True, 33, 8), ("60만 원 남음", 8.5, SUB, False, 13, 1)], fill=f.tint, pad=(4, 2, 4, 2))
    f.put(t.cell(2, 2), [("프로그램", 9, "#A9B0BB", False, 14), ("18개", 25, WHITE, True, 33, 8), ("강연 8개, 체험 10개", 8.5, "#A9B0BB", False, 13, 1)], fill=INK, pad=(4, 2, 4, 2))
    for r, k in ((0, 1), (0, 3), (1, 1), (1, 2), (1, 3), (1, 4), (2, 1)):
        f.put(t.cell(r, k), None)
    f.gap(8)
    f.section("01", "행사 개요", [26, 104], [["일시", day(2026, 10, 24) + " 10:00~17:00"], ["장소", "평생학습관 앞마당, 강당"], ["대상", "한빛시민 누구나"]], heights=9.2)
    f.section("02", "프로그램", [38, 68, 24], [["작가와의 만남", "작가 8명의 강연과 질의응답", "430"], ["책 체험 마당", "책 만들기, 그림책 놀이 등 10종", "610"],
              ["책 나눔 장터", "읽은 책 교환과 기증", "200"]], header=["이름", "내용", "참가(명)"], right=(2,))
    # 목표와 실적
    groups = [("어린이", 400, 520), ("청소년", 200, 180), ("성인", 400, 540)]
    t = f.grid([SIDE, 22, 80, 28], [13] * 3)
    t.merge_cells(0, 0, 2, 0)
    f.put(t.cell(0, 0), f.side("03", "누가 왔나", "진한 막대는 실적, 옅은 막대는 목표. 검은 막대는 목표 미달"), top=(0.4, INK), pad=(0, 4, 2.2, 0))
    for r, (name, goal, real) in enumerate(groups):
        line = (0.4, INK) if not r else (0.12, HAIR)
        f.put(t.cell(r, 1), [(name, 10, INK, True)], top=line, v="CENTER")
        c = f.put(t.cell(r, 2), None, top=line, v="CENTER")
        for i, (v, col, h) in enumerate(((real, f.a if real >= goal else INK, 4.2), (goal, "#BFDCD1", 2))):
            p = f.text("", parent=c, first=i == 0, size=1, host=True)
            f.bar(p, 76 * v / 540, col, height=h)
        f.put(t.cell(r, 3), [(f"{real}명", 13, INK if real >= goal else INK, True, 18), (f"목표 {goal}명", 8.5, SUB, False, 12)], top=line, v="CENTER", align="RIGHT")
    f.text("", size=1, leading=1).page_break = True
    # 만족도
    t = f.grid([SIDE, 130], [23, 23])
    t.merge_cells(0, 0, 1, 0)
    f.put(t.cell(0, 0), f.side("04", "만족도", "300명 응답"), top=(0.4, INK), pad=(0, 6, 2.2, 0))
    shades = ["#D5D9DF", "#B9C0C9", "#BFDCD1", "#5FAE95", f.a]
    for r, (q, big, sh) in enumerate((("행사 전반", "90.0%", (1.3, 2, 6.7, 30, 60)), ("안내와 이동 동선", "70.0%", (2.7, 7.3, 20, 40, 30)))):
        c = f.put(t.cell(r, 1), [(q, 10, INK, True, 15)], top=(0.4, INK) if not r else (0.12, HAIR), pad=(0, 0, 2, 1))
        c.paragraphs[0].add_run("    만족 " + big, char_pr_id_ref=f.char(size=10, color=f.a, bold=True, role="title"))
        p = f.text("", parent=c, size=1, host=True, before=3)
        for s, col in zip(sh, shades):
            f.bar(p, 128 * s / 100, col, height=5)
        f.text("   ".join(f"{n} {s}%" for n, s in zip(("매우 불만", "불만", "보통", "만족", "매우 만족"), sh)), parent=c, size=8.5, color=SUB, leading=13, before=3)
    f.gap(8)
    f.section("05", "예산", [34, 52, 22, 22], [["무대·부스", "무대 1식, 부스 10동", "600", "590"], ["강연료", "8명 × 500,000원", "400", "400"],
              ["운영 인력", "30명 × 100,000원", "300", "285"], ["홍보물", "포스터와 현수막", "200", "165"], ["합계", "", "1,500", "1,440"]],
              header=["항목", "산출 근거", "계획", "집행"], right=(2, 3), total=True, heights=9.2, note="단위: 만 원")
    t = f.grid([82, 4, 40, 4, 40], [48, 8])
    for c, cap in ((0, "대표 사진"), (2, "사진"), (4, "사진")):
        f.put(t.cell(0, c), [(cap + " 넣는 자리", 9, SUB, False)], fill=PALE, v="CENTER", align="CENTER")
    for c, cap in enumerate(("작가와의 만남", "", "책 체험 마당", "", "책 나눔 장터")):
        f.put(t.cell(1, c), [(cap, 8.5, SUB, False)] if cap else None, v="CENTER")
    f.put(t.cell(0, 1), None); f.put(t.cell(0, 3), None)
    f.gap(8)
    f.section("06", "다음에는", [62, 6, 62], [[
        [("잘된 점", 9, f.a, True, 14), ("가족 단위 참여가 많았습니다.", 10, INK, False, 16, 3), ("강연장을 나눠 대기를 줄였습니다.", 10, INK, False, 16, 2)],
        "", [("보완할 점", 9, f.a, True, 14), ("청소년 참가가 적었습니다.", 10, INK, False, 16, 3), ("안내 표지가 부족했습니다.", 10, INK, False, 16, 2)]]], heights=24, gap=8)
    f.section("07", "할 일", [80, 28, 22], [["청소년 기획단을 꾸려 프로그램을 함께 기획", "독서문화팀", "2027. 3."], ["입구와 갈림길에 안내판과 안내 인력 배치", "시설관리팀", "2027. 9."]], right=(2,), gap=1)
    f.number()
    f.save("result.hwpx")


def minutes():
    f = Doc("회의록", "#D63A12", tint="#FFF0EB")
    f.text("회의록  1차", size=10, color=f.a, bold=True, role="title", leading=15)
    f.text("디지털 배움터 운영 준비", size=30, bold=True, role="title", leading=40, before=4, after=12)
    t = f.grid([48, 44, 46, 32], [20])
    for i, (k, a, b) in enumerate((("일시", day(2027, 1, 14), "14:00~15:30"), ("장소", "평생학습관", "2층 회의실"), ("참석 5명", "팀장, 강좌, 홍보", "분관 담당 2명"), ("작성", "강좌 담당", "불참: 시설 담당"))):
        f.put(t.cell(0, i), [(k, 8.5, SUB, False, 13), (a, 10.5, INK, True, 16, 2), (b, 9.5, INK, False, 15)], top=(0.4, INK), pad=(0, 2, 2.5, 0))
    f.gap(5)
    # 결정은 몇 개든 줄로 늘린다
    decided = [("상반기에 10개 강좌를 연다", "기초 6개, 생활 4개. 분관은 오전과 오후로 나누어 운영한다."),
               ("신청 길을 세 가지로 넓힌다", "온라인, 전화, 방문. 지난해 대기자에게는 모집 3일 전에 문자로 알린다.")]
    t = f.grid([26, 144], [14] + [21] * len(decided) + [3])
    t.merge_cells(0, 0, 0, 1)
    f.put(t.cell(0, 0), [("결정한 것", 10, "#FF9A7A", True, 15)], fill=INK, v="CENTER", pad=(7, 0, 2, 0))
    for r, (a, b) in enumerate(decided, 1):
        f.put(t.cell(r, 0), [(str(r), 26, "#FF9A7A", True, 32)], fill=INK, v="CENTER", pad=(7, 0, 0, 0))
        f.put(t.cell(r, 1), [(a, 15, WHITE, True, 22), (b, 10, "#D5D9DF", False, 16, 2)], fill=INK, v="CENTER", pad=(2, 5, 0, 0))
    t.merge_cells(len(decided) + 1, 0, len(decided) + 1, 1)
    f.put(t.cell(len(decided) + 1, 0), None, fill=INK)
    f.gap(9)
    talk = lambda *xs: [[(x, 10, INK, False, 16.5, 3 if i else 0) for i, x in enumerate(xs)]]
    f.section("안건 1", "강좌 편성과 장소", [130], [talk("기초 과정을 먼저 열고 생활 과정은 5월에 시작하자는 의견이 나왔다.", "분관은 강의실이 한 곳뿐이라 같은 시간에 두 강좌를 열기 어렵다.")], heights=25, gap=9)
    f.section("안건 2", "수강생 모집", [130], [talk("온라인 신청이 어려운 시민을 위해 전화와 방문 신청이 필요하다.", "지난해 대기자에게 먼저 안내하자는 의견이 나왔다.")], heights=25, gap=9)
    box = lambda s: [("[  ]  " + s, 10, INK, True)]
    f.section("할 일", "누가 언제까지", [76, 26, 28], [[box("상반기 강좌 시간표 확정"), "강좌 담당", "1. 22.(금)"], [box("분관 강의실 시간 조정"), "분관 담당", "1. 22.(금)"], [box("모집 안내문과 신청서 준비"), "홍보 담당", "1. 29.(금)"]], right=(2,), heights=10, gap=9)
    t = f.grid([SIDE, 74, 28, 28], [24])
    f.put(t.cell(0, 0), f.side("다음 회의", "2. 4.(목) 14:00"), top=(0.4, INK), pad=(0, 0, 2.2, 0))
    f.put(t.cell(0, 1), [("평생학습관 2층 회의실", 10, INK, False, 16), ("모집 준비 상황 점검", 10, INK, False, 16, 2)], top=(0.4, INK), pad=(0, 0, 2.5, 0))
    for c, k in ((2, "작성"), (3, "확인")):
        f.put(t.cell(0, c), [(k, 8.5, SUB, False)], top=(0.4, INK), left=(0.12, HAIR), bottom=(0.12, HAIR), pad=(2.5, 2, 2.2, 0))
    f.save("minutes.hwpx")


def apply():
    f = Doc("참가 신청서", "#1F45FF", tint="#EEF1FF", bottom=10)
    t = f.grid([110, 60], [24])
    f.put(t.cell(0, 0), [("디지털 배움터 2027", 10, f.a, True, 15), ("참가 신청서", 32, INK, True, 42, 4)])
    f.put(t.cell(0, 1), [("파란 바탕의 흰 칸을 채워 주세요.", 9, INK, False, 14), ("고르는 곳은 [  ] 안에 √ 표시", 9, SUB, False, 14)], align="RIGHT", v="BOTTOM", pad=(0, 0, 0, 3))

    def panel(no, title, fields):
        """fields: 줄마다 [(이름, 너비, 높이 배수, 칸 안 글)] 너비 합 + 사이 4mm = 162"""
        for i, row in enumerate(fields):
            widths = [4.0]
            for k, x in enumerate(row):
                widths += [x[1], 4.0]
            hs = ([10.0] if i == 0 else []) + [6, 8.8 * row[0][2], 2.5 if i < len(fields) - 1 else 4]
            t = f.grid(widths, hs)
            n = len(widths)
            for r in range(len(hs)):
                for c in range(n):
                    f.put(t.cell(r, c), None, fill=f.tint)
            base = 0
            if i == 0:
                base = 1
                t.merge_cells(0, 1, 0, n - 2) if n > 3 else None
                f.put(t.cell(0, 1), [(f"{no}  {title}", 11.5, f.a, True, 16)], fill=f.tint, v="CENTER", pad=(0, 0, 1.5, 0))
            for k, (name, _, _, inner) in enumerate(row):
                c = 1 + 2 * k
                f.put(t.cell(base, c), [(name, 9, INK, True, 12)], fill=f.tint, v="CENTER")
                f.put(t.cell(base + 1, c), [(inner, 10, INK, False, 15)] if inner else None, fill=WHITE, v="CENTER", pad=(3, 2, 0, 0))
        f.gap(2.5)
    panel("1", "신청하는 분", [[("성명", 79, 1, ""), ("생년월일", 79, 1, "            년          월          일")],
                         [("전화번호", 79, 1, ""), ("전자우편", 79, 1, "")], [("주소", 162, 1, "")],
                         [("비상 연락처 성명", 51.3, 1, ""), ("관계", 51.3, 1, ""), ("전화번호", 51.4, 1, "")]])
    three = lambda name, *xs: [((name if i == 0 else ""), w, 1, "[  ]  " + x) for i, (x, w) in enumerate(zip(xs, (51.3, 51.3, 51.4)))]
    panel("2", "듣고 싶은 강좌", [three("과정", "기초", "생활", "심화"), three("장소", "본관", "동부 분관", "서부 분관"),
                            three("시간", "평일 오전", "평일 오후", "토요일 오전"), [("신청 이유", 162, 1.6, "")]])
    t = f.grid([SIDE, 130], [25])
    f.put(t.cell(0, 0), [("3  개인정보 동의", 11.5, f.a, True, 16)], top=(0.4, INK), pad=(0, 2, 2.2, 0))
    f.put(t.cell(0, 1), [("성명, 생년월일, 전화번호, 전자우편, 주소, 비상 연락처를 참가자 선정과 안내에 쓰고 과정이 끝난 뒤 1년간 보관합니다. 동의하지 않을 수 있으며, 이 경우 참가가 제한될 수 있습니다.", 9, INK, False, 14),
                         ("[  ]  동의합니다          [  ]  동의하지 않습니다", 10.5, INK, True, 16, 4)], top=(0.4, INK), pad=(0, 0, 2.2, 0))
    f.gap(3)
    t = f.grid([80, 22, 50, 18], [10, 11, 11])
    t.merge_cells(0, 1, 0, 3)
    line = (0.7, INK)
    f.put(t.cell(0, 0), [("위와 같이 참가를 신청합니다.", 10.5, INK, False, 16)], top=line, v="CENTER")
    f.put(t.cell(0, 1), [("년          월          일", 10, INK, False, 15)], top=line, v="CENTER", align="RIGHT")
    f.put(t.cell(1, 0), None); f.put(t.cell(1, 1), [("신청인", 10, INK, True, 15)], v="CENTER")
    f.put(t.cell(1, 2), None); f.put(t.cell(1, 3), [("(서명)", 9, SUB, False, 14)], v="CENTER", align="RIGHT")
    t.merge_cells(2, 0, 2, 3)
    f.put(t.cell(2, 0), [("한빛시 평생학습관장 귀하", 14, INK, True, 20)], v="CENTER")
    f.save("apply.hwpx")


def notice():
    f = Doc("가족 책 축제", "#FF4F1F", tint="#FFF1EA", bottom=6)
    t = f.grid([118, 52], [118])
    f.bleed(0, 0, 210, 146, f.a, t.paragraph)
    f.bleed(110, 34, 108, 108, "#FFC53D", t.paragraph, shape="ellipse")
    f.bleed(0, 262, 210, 35, INK, t.paragraph)
    f.put(t.cell(0, 0), [("한빛시 평생학습관", 14, WHITE, True, 20), ("가족", 50, WHITE, True, 62, 16), ("책 축제", 50, WHITE, True, 62),
                         ("책과 함께 걷는 토요일,", 14, WHITE, True, 22, 26), ("온 가족을 초대합니다", 14, WHITE, True, 22), ("한빛시민 누구나, 참가비 없음", 14, INK, True, 22, 8)])
    c = f.put(t.cell(0, 1), [("2027년 토요일", 13, INK, True, 19), ("4.17", 46, INK, True, 58), ("10:00~16:00", 13, INK, True, 19, 2), ("평생학습관 앞마당", 10.5, INK, False, 17, 5), ("비가 오면 1층 강당", 10.5, INK, False, 16)],
              v="CENTER", align="CENTER", pad=(0, 0, 22, 0))
    f.gap(15)
    rows = [("10:00", "여는 마당", "어린이 합창", "누구나"), ("10:30", "그림책 작가와의 만남", "1층 강당", "신청 80명"), ("13:00", "나만의 책 만들기", "체험 천막", "신청 60명"), ("종일", "책 나눔 장터와 야외 책방", "앞마당", "누구나")]
    t = f.grid([32, 74, 36, 28], [13] * 4)
    for r, row in enumerate(rows):
        line = (0.4, INK) if not r else (0.12, HAIR)
        for c, v in enumerate(row):
            f.put(t.cell(r, c), [(v, (17, 13, 10, 10)[c], f.a if c == 0 else INK if c == 1 else SUB, c < 2 or v.startswith("신청"))], top=line, v="CENTER", align="RIGHT" if c == 3 else "LEFT")
    f.gap(7)
    t = f.grid([54, 4, 54, 4, 54], [39])
    for i, (k, a, b) in enumerate((("신청", "3. 22. ~ 4. 9.", "누리집이나 전화로 받고 결과는 문자로 알립니다."), ("준비물", "나눌 책 10권까지", "한 가족이 책 10권까지 가져와 바꿀 수 있습니다."), ("오는 길", "대중교통으로", "주차 공간이 넉넉하지 않습니다. 참가비는 없습니다."))):
        f.put(t.cell(0, 2 * i), [(k, 9, "#C43A10", True, 14), (a, 13, INK, True, 19, 2), (b, 9.3, INK, False, 14.5, 3)], fill=f.tint, pad=(4, 3, 4, 3))
        if i:
            f.put(t.cell(0, 2 * i - 1), None)
    f.gap(14)
    t = f.grid([110, 60], [16])
    f.put(t.cell(0, 0), [("문의  독서문화팀", 9.5, "#A9B0BB", False, 15), ("000-000-0000", 17, WHITE, True, 24)], v="CENTER")
    f.put(t.cell(0, 1), [("www.example.kr", 11, WHITE, True, 17)], v="CENTER", align="RIGHT")
    f.save("notice.hwpx")


def onepage():
    f = Doc("분관 야간 운영 검토", "#5B34E6", tint="#F1EDFF")
    t = f.grid([120, 50], [51])
    f.put(t.cell(0, 0), [("검토 보고", 10, f.a, True, 15), ("동부 분관을 석 달간", 27, INK, True, 37, 6), ("밤 9시까지 엽니다", 27, INK, True, 37),
                         ("화·목 주 2회 시범 운영하고, 7월에 계속할지 정합니다.", 11, SUB, False, 17, 6)])
    f.put(t.cell(0, 1), [("평생학습팀", 9.5, INK, True, 15), ("2027. 1. 18.", 9.5, SUB, False, 15)], align="RIGHT")
    f.section("01", "왜 필요한가", [130], [[[("평일 낮에 오기 어려운 직장인의 이용 요청이 이어지고 있습니다.", 10.5, INK, False, 17), ("모든 분관이 18시에 닫아 퇴근 뒤 갈 수 있는 곳이 없습니다.", 10.5, INK, False, 17, 2)]]], heights=17, gap=4)
    t = f.grid([58, 4, 52, 4, 52], [60])
    cards = [("제안", "주 2회 시범 운영", "624만 원", "화·목 21시까지", "적은 비용|요일 제한", f.a, WHITE, "#D9CEFF"),
             ("2안", "매일 야간 운영", "1,560만 원", "평일 21시까지", "넓은 이용 기회|큰 비용", f.tint, INK, SUB),
             ("3안", "현행 유지", "0원", "18시 종료", "비용 없음|남는 이용 요청", f.tint, INK, SUB)]
    for i, (k, a, won, h, d, fill, fg, soft) in enumerate(cards):
        f.put(t.cell(0, 2 * i), [(k, 9.5, soft, True, 14), (a, 13.5, fg, True, 20, 2), (won, 22, fg, True, 30, 12), (h, 9.5, soft, False, 15, 1), ("좋은 점   " + d.split("|")[0], 8.5, fg, False, 14, 8), ("아쉬운 점   " + d.split("|")[1], 8.5, fg, False, 14, 2)], fill=fill, pad=(5, 4, 5, 3))
        if i:
            f.put(t.cell(0, 2 * i - 1), None)
    f.gap(8)
    f.section("02", "예산", [34, 66, 30], [["운영 인력", "2명 × 26일 × 3시간 × 30,000원", "468"], ["냉난방·전기", "26일 × 60,000원", "156"], ["합계", "", "624"]],
              header=["항목", "산출 근거", "만 원"], right=(2,), total=True, heights=9.2, gap=7)
    t = f.grid([SIDE] + [32.5] * 4, [3, 22])
    t.merge_cells(0, 0, 1, 0)
    f.put(t.cell(0, 0), f.side("03", "일정"), top=(0.4, INK), pad=(0, 4, 2.2, 0))
    for i, (m, d) in enumerate((("2월", "운영안, 인력 모집"), ("3월", "안내, 시설 점검"), ("4~6월", "시범 운영, 집계"), ("7월", "보고, 지속 결정"))):
        f.put(t.cell(0, i + 1), None, fill=f.a if i == 2 else "#CFC3FA")
        f.put(t.cell(1, i + 1), [(m, 14, f.a if i == 2 else INK, True, 20), (d, 9.2, INK, False, 14, 2)], pad=(0, 3, 3, 0))
    f.gap(5)
    t = f.grid([170], [27])
    f.put(t.cell(0, 0), [("결정해 주세요", 9.5, "#A9B0BB", True, 14), ("1  시범 운영 실시          2  예산 624만 원          3  동부 분관 확정", 12.5, WHITE, True, 19, 4)], fill=INK, v="CENTER", pad=(6, 4, 0, 0))
    f.save("onepage.hwpx")


OUT.mkdir(exist_ok=True)
for make in (plan, result, minutes, apply, notice, onepage):
    make()
