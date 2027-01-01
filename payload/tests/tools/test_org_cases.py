"""体制図を 24 通りの原本で作り、図形の座標と文字を計算で確かめる（見本の形の外: 名前がある・社外が多い・組が多い・両側にまたがる組など）。

決め: 決裁者・窓口・PM の名前はどの出し方でも 1 枚目に出る。名前のある人に「名前は未確認」と出さない。入らないときは担当の組を人数にし、
部署を次の枚の表へ送り、それでも入らなければ「ほか N 組（次の枚）」「ほか N 人（次の枚）」にまとめる。字は下げず、語の途中で折らない。"""
import re
from pathlib import Path

import pytest
from pptx import Presentation

import diagrams as dg
import line_breaks as LB
import org_layout
import render_slides as rs
from test_diagrams import _check_fig
from test_org_chart import _frames, _inside, _slide_dangling
from test_render_slides import _org_deck, _overlap, _w

SHORT = ["佐藤 一郎", "鈴木 花子", "高橋 次郎", "田中 三郎", "伊藤 四郎", "渡辺 五郎", "山本 六子", "中村 七美", "小林 八郎", "加藤 九美"]
LONG = "勘解由小路左衛門三郎太郎兵衛之丞助右衛"


def nm(i: int) -> str:
    return SHORT[i % 10] + ("" if i < 10 else str(i))


class Case:
    def __init__(self):
        self.items, self.team, self.meet = [], [], []

    def p(self, side, role, dept="", name=None, **more) -> str:
        i = f"SH-{len(self.items) + 1:02d}"
        row = {"id": i, "role": role, "dept": dept, **more}
        if side:
            row["side"] = side
        if name:
            row["name"] = name
        self.items.append(row)
        return i

    def t(self, role, who):
        self.team.append({"role": role, "who": who, "duty": "受け持つ"})

    def pt(self, side, role, dept="", name=None, **more) -> str:
        i = self.p(side, role, dept, name, **more)
        self.t(role, i)
        return i


def base(c, cu=True, dv=True, name=nm) -> dict:
    ids = {}
    if cu:
        ids["boss"] = c.pt("発注元", "決裁者", "経営企画部", name(0))
        ids["win"] = c.pt("発注元", "発注元の窓口", "情報システム部", name(1))
    if dv:
        ids["pm"] = c.pt("開発側", "開発側の PM", "開発部", name(2))
    return ids


def pair(c, a=4, b=5):
    c.pt("発注元", "営業の担当", "営業部", nm(a))
    c.pt("開発側", "設計の担当", "開発部", nm(b))


def teams(c, n, name=nm):
    base(c, name=name)
    cust = ["営業", "経理", "購買", "物流", "品質保証", "人事", "法務", "総務", "企画", "生産管理", "設備", "情報管理", "監査", "広報"]
    dev = ["要件定義", "設計", "実装", "試験", "移行", "基盤", "教育", "運用設計", "性能", "セキュリティ", "データ連携", "帳票", "画面", "品質管理"]
    for i in range(n):
        c.pt("発注元", cust[i] + "の担当", cust[i] + "部", name(3 + i))
    for i in range(n):
        c.pt("開発側", dev[i] + "の担当", "開発部", name(20 + i))


def long_name(i: int) -> str:
    return LONG + "一二三四五六七八九十"[i % 10]


def cust_only(c):
    base(c, dv=False)
    for i, r in enumerate(["営業", "経理", "購買"]):
        c.pt("発注元", r, r + "部", nm(3 + i))


def dev_only(c):
    base(c, cu=False)
    for i, r in enumerate(["設計", "実装", "試験"]):
        c.pt("開発側", r, "開発部", nm(3 + i))


def big30(c):
    base(c)
    c.t("業務の担当", [c.p("発注元", "業務の担当", "営業部", nm(10 + i)) for i in range(30)])
    c.pt("開発側", "設計の担当", "開発部", nm(5))


def blanks(c):
    ids = [c.p("発注元", "", "", nm(0)), c.p("発注元", "", ""), c.p("開発側", "", "", nm(1)), c.p("開発側", "", "")]
    for i in ids:
        c.t("", i)


def blanks_people(c):
    base(c)
    c.t("業務の担当", [c.p("発注元", "", "", nm(5)), c.p("発注元", "", "")])
    c.t("設計", [c.p("開発側", "", "")])


def ext5(c):
    base(c)
    pair(c)
    for i in range(5):
        c.pt("発注元の取引先", f"取引先 {i + 1} の受注の担当", f"株式会社見本商事{i + 1} 営業本部", nm(10 + i))


def ext5_plus3(c):
    ext5(c)
    for i in range(3):
        c.pt("関係する外部", f"外部の会社 {i + 1} の保守の担当", f"見本保守{i + 1} 株式会社", nm(20 + i))


def boss2(c):
    ids = base(c)
    c.pt("発注元", "もう 1 人の決裁者", "財務部", nm(6))
    ex = c.p("開発側", "開発側の役員", "開発本部", nm(7), level="決裁")
    c.p("開発側", "開発側の別の役員", "営業本部", nm(8), level="決裁")
    pair(c)
    c.meet = [{"name": "ステアリング会議", "purpose": "判断", "frequency": "月 1 回", "attendees": [ids["boss"], ids["win"], ids["pm"], ex]}]


def boss2_noname(c):
    boss2(c)
    for it in c.items:
        it.pop("name", None)


def cross_team(c):
    base(c)
    a, b = c.p("発注元", "移行の担当", "営業部", nm(4)), c.p("開発側", "移行の担当", "開発部", nm(5))
    c.t("移行の合同の組", [a, b])
    c.pt("発注元", "経理の担当", "経理部", nm(6))
    c.pt("開発側", "設計の担当", "開発部", nm(8))


def not_in_team(c):
    base(c)
    pair(c)
    c.p("発注元", "監査の担当", "監査室", nm(6))
    c.p("開発側", "品質の担当", "品質部", nm(7))


def unknown_side(c):
    base(c)
    pair(c)
    c.pt("協力会社", "協力会社の担当", "見本協力", nm(6))


def team_ab(c):
    base(c)
    c.pt("発注元", "業務の担当", "営業部", nm(4))
    for i, x in enumerate(["開発 A チーム", "開発 B チーム", "チームリーダー", "品質チーム（社外）"]):
        c.pt("開発側", x, "開発部", nm(5 + i))


def reports(c):
    base(c)
    a = c.pt("発注元", "営業の担当", "営業部", nm(4))
    c.pt("発注元", "営業の補助", "営業部", nm(5))
    c.items[-1]["reports_to"] = a
    c.pt("開発側", "設計の担当", "開発部", nm(6))


def noteam(c):
    base(c)
    pair(c)
    c.team = None


def pm_multi(c):
    base(c)
    c.pt("発注元", "発注元の PM", "情報システム部", nm(3))
    c.pt("開発側", "開発側の窓口", "営業部", nm(6))
    c.pt("開発側", "開発側の副 PM", "開発部", nm(7))
    pair(c)


def ext3_1(c):
    base(c)
    pair(c)
    for i in range(3):
        c.pt("発注元の取引先", f"取引先 {i + 1} の担当", f"見本商事{i + 1}", nm(10 + i))
    c.pt("関係する外部", "外部 1 の担当", "見本保守1", nm(20))


def ext2_2(c):
    base(c)
    pair(c)
    for i in range(2):
        c.pt("発注元の取引先", f"取引先 {i + 1} の担当", f"見本商事{i + 1}", nm(10 + i))
    for i in range(2):
        c.pt("関係する外部", f"外部 {i + 1} の担当", f"見本保守{i + 1}", nm(20 + i))


CASES = {f.__name__: f for f in (cust_only, dev_only, big30, blanks, blanks_people, ext5, ext5_plus3, boss2, boss2_noname, cross_team,
                                 not_in_team, unknown_side, team_ab, reports, noteam, pm_multi, ext3_1, ext2_2)}
for _n in (1, 8, 11, 14):
    CASES[f"teams{_n}"] = lambda c, n=_n: teams(c, n)
for _n in (8, 14):
    CASES[f"teams{_n}_long"] = lambda c, n=_n: teams(c, n, long_name)


def make(name: str) -> Case:
    c = Case()
    CASES[name](c)
    return c


def deck(tmp_path: Path, c: Case, tag="c"):
    root = tmp_path / tag
    _w(root, "docs/01-requirements/02-business/stakeholders.yaml", {"meta": {"names": "fictional"}, "items": c.items, "meetings": c.meet})
    _w(root, "docs/01-requirements/04-plan/plan.yaml", {"team": c.team})
    out = _org_deck(tmp_path, root, f"{tag}.pptx")
    return out, Presentation(str(out))


def boxes_of(slide):
    return [x for x in slide.shapes if x.name.startswith("体制:")]


def text_of(shape) -> str:
    return shape.text_frame.text.replace("\v", "")


def page_text(slide) -> str:
    return "\n".join(text_of(x) for x in slide.shapes if x.has_text_frame)


def cells_of(prs) -> list[str]:
    return [c.text.replace("\v", "") for s in prs.slides for x in s.shapes if x.has_table for row in x.table.rows for c in row.cells]


def split_words(paragraph) -> list[str]:
    """段落の折り目をまたいだ語（文節）。空なら語の途中で折れていない。"""
    lines = paragraph.text.split("\v")
    return [u.strip() for u in LB.raw_units("".join(lines)) if not any(u.strip() in ln for ln in lines)]


def people_in_team(c: Case) -> set:
    if not c.team:
        return {x["id"] for x in c.items}
    return {i for t in c.team for i in (t["who"] if isinstance(t["who"], list) else [t["who"]])}


@pytest.mark.parametrize("case", list(CASES))
def test_スライドの体制図は枠と枚の中に収まり_箱と線が正しい(tmp_path, case):
    c = make(case)
    path, prs = deck(tmp_path, c)
    assert not rs.check_pptx(path, toc=False)
    first = prs.slides[0]
    boxes = boxes_of(first)
    assert len({b.name for b in boxes}) == len(boxes), "箱の id が重なる"
    assert len([1 for s in prs.slides if boxes_of(s)]) == 1
    frames = _frames(first)
    for f in frames.values():
        assert f.left >= 0 and f.left + f.width <= prs.slide_width and f.top + f.height <= rs.FIG_BOTTOM + rs.Inches(0.01), "枠が外へ出る"
    for i, b in enumerate(boxes):
        assert any(_inside(b, f) for f in frames.values()), f"箱が枠の外: {text_of(b)}"
        assert b.top + b.height <= rs.FIG_BOTTOM and b.height <= b.width * 1.5, text_of(b)
        for other in boxes[i + 1:]:
            assert not _overlap(b, other), (text_of(b), text_of(other))
        for p in b.text_frame.paragraphs:
            assert not split_words(p), (p.text, split_words(p))
    texts = [x for x in first.shapes if x.has_text_frame and x.text_frame.text and not x.name.startswith(("体制:", "枠:"))
             and not x.is_placeholder]
    for i, a in enumerate(texts):
        for b in texts[i + 1:]:
            assert not _overlap(a, b), (a.text_frame.text, b.text_frame.text)
    for ln in (x for x in first.shapes if x.name.startswith("線:") and "→" not in x.name):
        assert any(_inside(ln, f) for f in frames.values()), f"線が側をまたぐ: {ln.name}"
    assert not _slide_dangling(first), _slide_dangling(first)


@pytest.mark.parametrize("case", list(CASES))
def test_決裁者と_PM_の名前は_1_枚目にあり_1_枚目と表の人は一致する(tmp_path, case):
    c = make(case)
    _, prs = deck(tmp_path, c)
    first = prs.slides[0]
    shown = "\n".join(text_of(b) for b in boxes_of(first))
    used = people_in_team(c)
    for it in c.items:
        if it.get("name") and it["id"] in used and it.get("side") in org_layout.INNER_SIDES and org_layout.level_of(it) < 2:
            assert it["name"] in shown, (it["name"], shown)
    if all(it.get("name") for it in c.items):
        assert "名前は未確認" not in shown, shown
    cells = cells_of(prs)
    detail = [s for s in prs.slides if s.shapes.title.text.startswith("体制: 組ごとの名前と部署")]
    for it in c.items:
        if it.get("name") and it.get("side"):
            assert it["name"] in cells if detail else it["name"] in shown, it["name"]
    for name in (x["name"] for x in c.items if x.get("name")):
        if name in shown and detail:
            assert name in cells, name


@pytest.mark.parametrize("case", list(CASES))
def test_まとめた箱の_N_はまとめた組の数と社外の人の数(tmp_path, case):
    c = make(case)
    _, prs = deck(tmp_path, c)
    first = prs.slides[0]
    chart = org_layout.org_chart(c.items, c.team, c.meet)
    frames = _frames(first)
    wants = [(side, sum(len(row) for row in levels), "組") for side, levels in chart["sides"]]
    wants += [(side, len(bs), "人") for side, bs in chart["ext"]]
    for side, total, unit in wants:
        inside = [b for b in boxes_of(first) if _inside(b, frames[side])]
        more = [text_of(b) for b in inside if text_of(b).startswith("ほか ")]
        if not more:
            assert len(inside) == total, (side, total, [text_of(b) for b in inside])
            continue
        assert len(more) == 1 and more[0] == f"ほか {total - len(inside) + 1} {unit}（次の枚）", (side, total, len(inside), more)
        assert any(s.shapes.title.text.startswith("体制: 組ごとの名前と部署") for s in prs.slides)


def test_組が多いとき社外が多いときは_ほか_N_組と人にまとめる(tmp_path):
    for case, unit in (("teams14", "組"), ("ext5_plus3", "人")):
        _, prs = deck(tmp_path, make(case), case)
        assert re.search(rf"ほか \d+ {unit}（次の枚）", page_text(prs.slides[0])), (case, page_text(prs.slides[0]))


def test_両側にまたがる組は_それぞれの側で線につながる(tmp_path):
    _, prs = deck(tmp_path, make("cross_team"))
    first = prs.slides[0]
    frames = _frames(first)
    mine = [b for b in boxes_of(first) if "移行の合同の組" in text_of(b)]
    assert len(mine) == 2 and {s for s, f in frames.items() for b in mine if _inside(b, f)} == {"発注元", "開発側"}
    tol = rs.Inches(0.02)
    for b in mine:
        cx = b.left + b.width // 2
        assert any(x.name.startswith("線:") and x.width <= tol and abs(x.left - cx) <= tol and abs(x.top + x.height - b.top) <= tol
                   for x in first.shapes), text_of(b)


def test_会議の線と出るの文は_その会議体の出席者どうしだけ(tmp_path):
    for case in ("boss2", "boss2_noname"):
        c = make(case)
        _, prs = deck(tmp_path, c, case)
        first = prs.slides[0]
        by_name = {b.name.split(":", 1)[1]: text_of(b) for b in boxes_of(first)}
        frames = _frames(first)
        meet = [x.name.split(":", 1)[1].split("→") for x in first.shapes if x.name.startswith("線:") and "→" in x.name
                and any("役員" in by_name[e] for e in x.name.split(":", 1)[1].split("→"))]
        assert len(meet) == 1, meet
        ends = sorted(by_name[e] for e in meet[0])
        boss, ex = (nm(0), nm(7)) if case == "boss2" else ("決裁者", "開発側の役員")
        assert any(t.startswith(boss) for t in ends) and any(ex in t for t in ends), ends
        assert not any("もう 1 人" in t or "別の役員" in t for t in ends), ends
        other = next(b for b in boxes_of(first) if "別の役員" in text_of(b))
        assert "に出る" not in text_of(other) and _inside(other, frames["開発側"])


def test_組に入っていない発注元と開発側の人は_注記と次の枚の表に出す(tmp_path):
    c = make("not_in_team")
    _, prs = deck(tmp_path, c)
    assert "組に入っていない役割: 2 つ" in page_text(prs.slides[0])
    cells = cells_of(prs)
    assert nm(6) in cells and nm(7) in cells, cells
    html = figure(c)
    plain = re.sub(r"<[^>]+>", "", html)
    assert "組に入っていない役割: 2 つ" in plain and nm(6) in plain and nm(7) in plain


def test_体制図の枠の見出しは_側の名前だけで_人数の合計を出さない():
    """人数の行には、別の行の内数（営業 80 人の内の 24 人）がある。原本から重なりは分からないので、足した数を出さない。スライドの枠と同じ。"""
    row = lambda i, side, role, n: {"id": f"SH-{i:02}", "side": side, "role": role, "dept": f"{role}の部署", "count": n}
    items = [row(1, "発注元", "決裁者", 1), row(2, "発注元", "営業", 80), row(3, "発注元", "預託在庫の補充を決める営業", 24),
             row(4, "開発側", "開発側の PM", 1), row(5, "開発側", "設計の担当", 14), row(6, "発注元の取引先", "病院の担当者", 18),
             row(7, "関係する外部", "いまの保守の会社", 3), {"id": "SH-08", "role": "倉庫", "count": 5}]
    team = [{"role": "業務の担当", "who": ["SH-02", "SH-03"]}, {"role": "設計", "who": ["SH-05"]}]
    html = dg.render_figure("org", {"stakeholders": {"items": items}, "plan": {"team": team}}, doc_id="T")
    sides = ["発注元", "開発側", "発注元の取引先", "関係する外部", "所属が未記入"]
    texts = [re.sub(r"<[^>]+>", "", t) for t in re.findall(r"<text[^>]*>.*?</text>", html, re.S)]
    heads = [t for t in texts if any(re.fullmatch(re.escape(s) + r"(?:（.*）)?", t) for s in sides)]
    assert set(sides) <= set(heads) and not [t for t in heads if "（" in t], heads
    assert {"80 人", "24 人", "14 人"} <= set(texts), texts   # 組ごとの表の人数はそのまま


def test_役割が空でも止まらず_担当の段に役割は未確認と出す(tmp_path):
    for case in ("blanks", "blanks_people"):
        c = make(case)
        _, prs = deck(tmp_path, c, case)
        assert "役割は未確認" in page_text(prs.slides[0]) + "".join(cells_of(prs)), case
        html = figure(c)
        _check_fig(html)
        assert "役割は未確認" in re.sub(r"<[^>]+>", "", html), case
    _, prs = deck(tmp_path, make("blanks"), "b2")
    assert "役割は未確認" in "".join(text_of(b) for b in boxes_of(prs.slides[0]))


def test_チームの字は名前の結びだけ外し_語の中は残す(tmp_path):
    _, prs = deck(tmp_path, make("team_ab"))
    shown = [p.text.replace("\v", "") for b in boxes_of(prs.slides[0]) for p in b.text_frame.paragraphs]
    assert "チームリーダー" in shown and "開発 A" in shown and "品質（社外）" in shown, shown


def test_片方の側だけなら_冒頭の文はその側だけを言う(tmp_path):
    for case, side, other in (("cust_only", "発注元", "開発側"), ("dev_only", "開発側", "発注元")):
        _, prs = deck(tmp_path, make(case), case)
        lead = next(x for x in prs.slides[0].shapes if x.name == "冒頭の文").text_frame.text.replace("\v", "")
        assert f"{side}の体制" in lead and other not in lead, lead


def test_名前を出して部署を次の枚へ送ったら_案内は部署を言う(tmp_path):
    _, prs = deck(tmp_path, make("pm_multi"))
    guide = [x.text_frame.text for x in prs.slides[0].shapes if x.name == "続く枚の案内"]
    assert guide and "部署" in guide[0] and "名前" not in guide[0], guide


# ---------------------------------------------------------------- HTML
def figure(c: Case) -> str:
    return dg.render_figure("org", {"stakeholders": {"items": c.items, "meetings": c.meet}, "plan": {"team": c.team}}, doc_id="DOC-R01")


def _rects(html: str, rx: str) -> list[tuple]:
    return [(float(x), float(y), float(x) + float(w), float(y) + float(h)) for x, y, w, h in
            re.findall(rf'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)" rx="{rx}"', html)]


def _html_boxes(html: str) -> list[tuple]:
    out = []
    for body in re.findall(r'<g class="org-box"[^>]*>(.*?)</g>', re.sub(r"<g><title>.*?</g>", "", html), re.S):
        r = re.search(r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"', body)
        x, y, w, h = (float(v) for v in r.groups())
        out.append(((x, y, x + w, y + h), [re.sub(r"<[^>]+>", "", t) for t in re.findall(r"<tspan[^>]*>(.*?)</tspan>", body, re.S)]))
    return out


def _within(a, f, tol=0.6) -> bool:
    return f[0] - tol <= a[0] and a[2] <= f[2] + tol and f[1] - tol <= a[1] and a[3] <= f[3] + tol


@pytest.mark.parametrize("case", list(CASES))
def test_HTML_の体制図は枠の中に収まり_名前を折らない(case):
    c = make(case)
    html = figure(c)
    _check_fig(html)
    frames, boxes = _rects(html, "10"), _html_boxes(html)
    assert boxes
    for i, (r, lines) in enumerate(boxes):
        assert any(_within(r, f) for f in frames), ("箱が枠の外", lines)
        for other, lines2 in boxes[i + 1:]:
            assert r[2] <= other[0] + 0.6 or other[2] <= r[0] + 0.6 or r[3] <= other[1] + 0.6 or other[3] <= r[1] + 0.6, (lines, lines2)
        joined = "".join(lines)
        for it in c.items:
            if it.get("name") and it["name"] in joined:
                assert any(it["name"] in ln for ln in lines), (it["name"], lines)
    for i, a in enumerate(frames):
        for b in frames[i + 1:]:
            assert a[2] <= b[0] + 0.6 or b[2] <= a[0] + 0.6 or a[3] <= b[1] + 0.6 or b[3] <= a[1] + 0.6, "枠が重なる"
    for x1, y1, x2, y2 in ([float(v) for v in m] for m in re.findall(
            r'<path class="org-line" d="M([\d.]+),([\d.]+) L([\d.]+),([\d.]+)"', html)):
        assert any(_within((min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)), f) for f in frames), "線が側をまたぐ"
    if all(it.get("name") for it in c.items):
        assert not [ln for _, ln in boxes if "名前は未確認" in "".join(ln)]


def test_HTML_も_1_つの組が多いときは入る数まで名前を出し_残りの人数を書く():
    html = figure(make("big30"))
    mine = [lines for _, lines in _html_boxes(html) if "業務の担当" in "".join(lines)]
    assert mine and mine[0] == [*(nm(10 + i) for i in range(6)), "ほか 24 人", "業務の担当"], mine


def test_reports_to_は体制図の線に使わないと決まりの文に書く():
    payload = Path(rs.__file__).resolve().parents[1]
    for rel in (".claude/skills/req-docs/references/schemas.md", "templates/blank/原本/docs/01-requirements/02-business/stakeholders.yaml",
                ".claude/agents/stakeholder-analyst.md"):
        lines = [ln for ln in (payload / rel).read_text(encoding="utf-8").splitlines() if "reports_to" in ln]
        assert lines and all("体制図の上下の線。" not in ln for ln in lines), (rel, lines)
        assert any("体制図の線には使わない" in ln for ln in lines), (rel, lines)


def test_組に入っていない役割の注記は_今ある注記の行に続けて_図を縮めない(tmp_path):
    def build(extra: bool) -> Case:
        c = Case()
        c.pt("発注元", "経営層・決裁者", "経営層", count=1)
        c.pt("発注元", "情報システム部（発注の窓口）", "情報システム部", count=9)
        c.t("業務の担当", [c.p("発注元", r, r, count=8) for r in ["営業", "営業事務", "物流の事務", "経理", "品質保証・薬事"]])
        c.t("連携先・関係する案件の持ち主", [c.p("発注元", r, r, count=3) for r in ["倉庫管理", "会計", "仕入と買掛の案件"]])
        c.pt("開発側", "開発側の PM", "開発部", count=1)
        c.pt("開発側", "開発側の要件定義チーム", "開発部", count=6)
        c.pt("開発側", "開発側の設計チーム・実装チーム", "開発部", count=14)
        c.pt("発注元の取引先", "病院の EDI の持ち主", "EDI で注文を出す病院", count=18)
        c.pt("関係する外部", "いまのパッケージの保守の会社", "外部の会社", count=3)
        c.p("発注元の取引先", "医療機関の注文の担当者", "医療機関", count=1500)
        if extra:
            c.p("発注元", "経理の課長", "経理", count=1)
        return c

    def shapes(prs) -> list:
        return [(b.name, b.left, b.top, b.width, b.height) for b in boxes_of(prs.slides[0])]

    _, plain = deck(tmp_path, build(False), "plain")
    _, noted = deck(tmp_path, build(True), "noted")
    assert "組に入っていない役割: 1 つ" in page_text(noted.slides[0])
    assert shapes(noted) == shapes(plain)
