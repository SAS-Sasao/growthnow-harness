"""体制図のまとめ方は 1 つの決まり: どの箱・どの段も入る分だけ出し、残りは「ほか N（人・組）（次の枚）」にする。
1 枚目に出した数と「ほか」の数を足すと原本の数になり、次の枚の表には原本の全員がいる。

人数・組の数・社外の数・側を 1〜15 で機械で回し、枠と枚の外・重なり・線が字を横切る・人の抜けが無いことを確かめる。
体制図の枚だけを描き（テンプレートは 1 度だけ読む）、表の頁は行を受け取るだけにして速くする。"""
import re

import pytest
import yaml
from pptx import Presentation

import diagrams as dg
import org_layout
import render_slides as rs
from test_org_cases import LB, Case, _html_boxes, _rects, _within, split_words
from test_org_chart import _frames, _inside
from test_render_slides import MAPS, _overlap

OTHER = {"発注元": "開発側", "開発側": "発注元"}
ROWS = "docs/01-requirements/02-business/stakeholders.yaml"
PLAN = "docs/01-requirements/04-plan/plan.yaml"


def who(i: int) -> str:
    return f"山田 {i:02d}郎"


@pytest.fixture(scope="module")
def stage():
    prs = Presentation(str(rs.TEMPLATE))
    sec = next(s for s in yaml.safe_load(MAPS["p01"].read_text(encoding="utf-8"))["slides"] if isinstance(s, dict) and s.get("type") == "org")
    return prs, sec


def draw(stage, monkeypatch, c: Case):
    """体制図の 1 枚目と、次の枚の表に送った行（表の頁が無ければ None）。"""
    prs, sec = stage
    lst = prs.slides._sldIdLst
    for sid in list(lst):
        prs.part.drop_rel(sid.rId)
        lst.remove(sid)
    data = {ROWS: {"items": c.items, "meetings": c.meet}, PLAN: {"team": c.team}}
    sent = []
    monkeypatch.setattr(rs, "load_yaml", lambda root, rel: data[rel])
    monkeypatch.setattr(rs, "_org_detail_page", lambda deck, sec_, rows: sent.append(rows))
    monkeypatch.setattr(rs, "paged_table", lambda *a, **k: None)
    deck = rs.Deck(prs, "DOC-T", "試し")
    with rs.with_lead(deck, sec.get("lead")):
        rs.r_org(deck, None, sec)
    return prs.slides[0], (sent[0] if sent else None)


def plain(shape) -> str:
    return shape.text_frame.text.replace("\v", "")


def _cross(ln, box, pad) -> bool:
    """線（縦か横の線分）が箱の中を通る。端が箱の辺に着くのは通ったことにしない。"""
    return ln.left < box.left + box.width - pad and ln.left + ln.width > box.left + pad and \
        ln.top < box.top + box.height - pad and ln.top + ln.height > box.top + pad


def slide_problems(slide) -> list[str]:
    out = []
    boxes = [x for x in slide.shapes if x.name.startswith("体制:")]
    frames = _frames(slide)
    tol = rs.Inches(0.01)
    for f in frames.values():
        if f.left < 0 or f.left + f.width > rs.W + tol or f.top + f.height > rs.FIG_BOTTOM + tol:
            out.append("枠が外")
    for i, b in enumerate(boxes):
        if not any(_inside(b, f) for f in frames.values()) or b.top + b.height > rs.FIG_BOTTOM + tol:
            out.append(f"箱が外: {plain(b)[:30]}")
        out += [f"箱の重なり: {plain(b)[:20]} / {plain(o)[:20]}" for o in boxes[i + 1:] if _overlap(b, o)]
        out += [f"語の途中: {p.text}" for p in b.text_frame.paragraphs if split_words(p)]
    texts = [x for x in slide.shapes if x.has_text_frame and x.text_frame.text and not x.name.startswith(("体制:", "枠:"))]
    for i, a in enumerate(texts):
        out += [f"字の重なり: {plain(a)[:20]} / {plain(b)[:20]}" for b in texts[i + 1:] + boxes if _overlap(a, b)]
    pad = rs.Inches(0.02)
    for ln in (x for x in slide.shapes if x.name.startswith("線:")):
        if ln.width > pad and ln.height > pad:
            out.append(f"線が折れる: {ln.name}")
        out += [f"線が字を横切る: {ln.name} / {plain(b)[:20]}" for b in boxes + texts if _cross(ln, b, pad)]
    return out


def html_problems(c: Case) -> tuple[list[str], str]:
    html = dg.render_figure("org", {"stakeholders": {"items": c.items, "meetings": c.meet}, "plan": {"team": c.team}}, doc_id="DOC-R01")
    out = []
    frames, boxes = _rects(html, "10"), _html_boxes(html)
    for i, (r, lines) in enumerate(boxes):
        if not any(_within(r, f) for f in frames):
            out.append(f"HTML 箱が枠の外: {lines}")
        out += [f"HTML 箱の重なり: {lines} / {o[1]}" for o in boxes[i + 1:]
                if not (r[2] <= o[0][0] + 0.6 or o[0][2] <= r[0] + 0.6 or r[3] <= o[0][1] + 0.6 or o[0][3] <= r[1] + 0.6)]
    for d in re.findall(r'<path[^>]*\sd="(M[^"]*)"', html):
        pts = [(float(x), float(y)) for x, y in re.findall(r"[ML]\s*(-?[\d.]+)[, ]\s*(-?[\d.]+)", d)]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            out += [f"HTML 線が字を横切る: {lines}" for r, lines in boxes
                    if min(x1, x2) < r[2] - 1 and max(x1, x2) > r[0] + 1 and min(y1, y2) < r[3] - 1 and max(y1, y2) > r[1] + 1]
    return out, re.sub(r"<[^>]+>", "", html)


# ---------------------------------------------------------------- 原本の型（kind, 側, 数）
def _frame_of(c: Case, side: str):
    return c.pt(side, "決裁者" if side == "発注元" else "開発側の決裁者", "本部", who(90), **({} if side == "発注元" else {"level": "決裁"}))


def _base(c: Case, skip: str = ""):
    ids = {}
    if skip != "boss":
        ids["boss"] = c.pt("発注元", "決裁者", "経営企画部", who(91))
    if skip != "win":
        c.pt("発注元", "発注元の窓口", "情報システム部", who(92))
    if skip != "pm":
        c.pt("開発側", "開発側の PM", "開発部", who(93))
    return ids


def _duty(c: Case, side: str, i: int):
    c.pt(side, f"業務 {i:02d} の担当" if side == "発注元" else f"開発 {i:02d} の担当", "担当部", who(60 + i))


def _meet(c: Case, ids: list):
    c.meet = [{"name": "ステアリング会議", "purpose": "判断", "frequency": "月 1 回", "attendees": ids}]


def _ext(c: Case, a: int, b: int = 0):
    for i in range(a):
        c.pt("発注元の取引先", f"取引先 {i + 1} の担当", f"見本商事{i + 1}", who(70 + i))
    for i in range(b):
        c.pt("関係する外部", f"外部 {i + 1} の担当", f"見本保守{i + 1}", who(80 + i))


def build(kind: str, side: str, n: int):
    """返す: (原本, 数える組の人の id)。"""
    c = Case()
    group = []
    lead = {"boss_names": "boss", "boss_boxes": "boss"}.get(kind) if side == "発注元" else None
    if kind == "win_names" or kind == "mid_boxes":
        lead = "win" if side == "発注元" else "pm"
    ids = _base(c, lead or "")
    boss_role = "決裁者" if side == "発注元" else "開発側の決裁者"
    mid_role = "発注元の窓口" if side == "発注元" else "開発側の PM"
    more = {"level": "決裁"} if side == "開発側" else {}
    if kind in ("boss_names", "boss_boxes"):
        if kind == "boss_names":
            group = [c.p(side, boss_role, "本部", who(i), **more) for i in range(n)]
            c.t(boss_role, group)
        else:
            group = [c.pt(side, f"{boss_role} {i:02d}", "本部", who(i), **more) for i in range(n)]
        other = ids.get("boss") if side == "開発側" else c.p("開発側", "開発側の役員", "開発本部", who(94), level="決裁")
        _meet(c, group + [other])
    elif kind == "win_names":
        group = [c.p(side, mid_role, "本部", who(i)) for i in range(n)]
        c.t(mid_role, group)
    elif kind == "mid_boxes":
        group = [c.pt(side, f"{'業務' if side == '発注元' else '開発'} {i:02d} の{'窓口' if side == '発注元' else 'PM'}", "本部", who(i)) for i in range(n)]
    elif kind == "team_names":
        group = [c.p(side, "実務の担当", "担当部", who(i)) for i in range(n)]
        c.t("実務の担当", group)
    if kind == "teams":
        for i in range(n):
            _duty(c, side, i)
            group.append(c.items[-1]["id"])
        for i in range(2):
            _duty(c, OTHER[side], 20 + i)
    else:
        _duty(c, "発注元", 30)
        _duty(c, "開発側", 31)
    if kind == "ext":
        sd = "発注元の取引先" if side == "発注元" else "関係する外部"
        group = [c.pt(sd, f"会社 {i:02d} の担当", f"見本商事{i:02d}", who(i)) for i in range(n)]
    elif n % 2 and kind != "teams":
        _ext(c, 2, 2)
    return c, group


def counted(slide, c: Case, kind: str, side: str, group: list) -> tuple[int, int]:
    """1 枚目に名前（組は箱）で出た数と、「ほか N」の N の合計。"""
    boxes = [x for x in slide.shapes if x.name.startswith("体制:")]
    frames = _frames(slide)
    fname = {"ext": "発注元の取引先" if side == "発注元" else "関係する外部"}.get(kind, side)
    mine = [plain_lines(b) for b in boxes if _inside(b, frames[fname])]
    if kind == "teams":
        roles = {t["role"] for t in c.team if t["who"] in group}
        return (sum(1 for ls in mine if any(r in " ".join(ls) or r in "".join(ls) for r in roles)),
                sum(int(m) for ls in mine for m in re.findall(r"ほか (\d+) 組", "".join(ls))))
    names = {x["name"] for x in c.items if x["id"] in group}
    shown = sum(1 for ls in mine for ln in ls if ln in names)
    rest = sum(int(m) for ls in mine for m in re.findall(r"ほか (\d+) 人", "".join(ls)))
    return shown, rest


def moved(guide: str) -> list[str]:
    """案内の文「1 枚目に出し切れない組・名前・部署は、…」が挙げた物。"""
    m = re.match(r"1 枚目に出し切れない(.+?)は、", guide)
    return m.group(1).split("・") if m else []


def plain_lines(b) -> list[str]:
    return [p.text.replace("\v", "") for p in b.text_frame.paragraphs]


KINDS = ("boss_names", "boss_boxes", "win_names", "mid_boxes", "team_names", "teams", "ext")


@pytest.mark.parametrize("side", list(OTHER))
@pytest.mark.parametrize("kind", KINDS)
def test_どの数でも_入る分だけ出して残りは_ほか_N_にまとめ_人は抜けない(stage, monkeypatch, kind, side):
    bad = []
    for n in range(1, 16):
        c, group = build(kind, side, n)
        slide, rows = draw(stage, monkeypatch, c)
        found = slide_problems(slide)
        shown, rest = counted(slide, c, kind, side, group)
        if shown + rest != n:
            found.append(f"数が合わない: 出た {shown} + ほか {rest} != {n}")
        if kind.startswith(("boss", "win", "mid")) and not shown:
            found.append("名前が 1 つも出ない")
        page = "\n".join(plain(x) for x in slide.shapes if x.has_text_frame)
        cells = {v for r in (rows or []) for v in r}
        miss = [x["name"] for x in c.items if x.get("name") and x["name"] not in page and x["name"] not in cells]
        if miss:
            found.append(f"どこにも出ない: {miss}")
        if rows is not None and len(rows) < len(c.items):
            found.append(f"表の行 {len(rows)} < 原本 {len(c.items)}")
        if rows is None and "（次の枚" in page:
            found.append("次の枚と言うのに表の頁が無い")
        guide = "".join(plain(x) for x in slide.shapes if x.name == "続く枚の案内")
        hidden = any(x["name"] not in page for x in c.items if x.get("name"))
        said = moved(guide)
        if ("名前" in said) != hidden:
            found.append(f"案内の「名前」が事実と違う: {guide!r} 出ない名前 {hidden}")
        if ("組" in said) != bool(re.search(r"ほか \d+ 組", page)):
            found.append(f"案内の「組」が事実と違う: {guide!r}")
        h, text = html_problems(c)
        found += h
        found += [f"HTML に出ない: {x['name']}" for x in c.items if x.get("name") and x["name"] not in text]
        if found:
            bad.append((n, found[:4]))
    assert not bad, "\n".join(map(str, bad[:8]))


# ---------------------------------------------------------------- 場合ごとの決め
def boxes_in(slide, side) -> list[list[str]]:
    frames = _frames(slide)
    return [plain_lines(b) for b in slide.shapes if b.name.startswith("体制:") and _inside(b, frames[side])]


def test_社外のまとめは_会社でなく人の数で言う(stage, monkeypatch):
    c = Case()
    _base(c)
    for i in range(8):
        c.pt("発注元の取引先", f"取引先の担当 {i}", "見本商事", who(i), count=3)
    slide, rows = draw(stage, monkeypatch, c)
    page = "\n".join(plain(x) for x in slide.shapes if x.has_text_frame)
    assert not re.search(r"ほか \d+ 社", page), page
    shown = sum(1 for ls in boxes_in(slide, "発注元の取引先") if any(who(i) in ls for i in range(8)))
    assert f"ほか {(8 - shown) * 3} 人（次の枚）" in page and rows, page


def test_組が_7_つずつでも_名前を出したまま_入る分を並べる(stage, monkeypatch):
    c = Case()
    _base(c)
    for i in range(7):
        _duty(c, "発注元", i)
        _duty(c, "開発側", 10 + i)
    slide, _ = draw(stage, monkeypatch, c)
    for side, base in (("発注元", 60), ("開発側", 70)):
        lines = boxes_in(slide, side)
        assert sum(1 for ls in lines if any(who(base + i) in ls for i in range(7))) >= 5, lines
        assert any("ほか 2 組（次の枚）" in "".join(ls) for ls in lines), lines


def test_社外の枠は人数に合わせて分け_3_社と_1_社は全部の名前を出す(stage, monkeypatch):
    c = Case()
    _base(c)
    _duty(c, "発注元", 1)
    _duty(c, "開発側", 2)
    _ext(c, 3, 1)
    slide, _ = draw(stage, monkeypatch, c)
    page = "\n".join(plain(x) for x in slide.shapes if x.has_text_frame)
    assert all(who(i) in page for i in (70, 71, 72, 80)), page


# ---------------------------------------------------------------- 担当の箱の中（後でやること 630）
CUST = [("営業", 80), ("営業事務", 25), ("物流の事務", 40), ("経理", 8), ("品証・薬事", 4)]


def _counts(c: Case, team: str, rows: list, **more) -> list[str]:
    ids = [c.p("発注元", r, r, count=n, **more) for r, n in rows]
    c.t(team, ids)
    return ids


def _box(slide, side: str, title: str) -> list[str]:
    return next(ls for ls in boxes_in(slide, side) if title in "".join(ls))


def _html_box(c: Case, title: str) -> list[str]:
    html = dg.render_figure("org", {"stakeholders": {"items": c.items, "meetings": c.meet}, "plan": {"team": c.team}}, doc_id="DOC-R01")
    return next([ln.replace(" 人", "\u00a0人") if title not in ln and not ln.startswith("ほか ") else ln for ln in ls]   # 画面の字は、離さない空きを普通の空きで書く
                for _, ls in _html_boxes(html) if title in "".join(ls))


def test_名前の無い担当の箱は_足した人数を出さず_役割と人数を_1_行ずつ出す(stage, monkeypatch):
    c = Case()
    _base(c)
    _counts(c, "業務の担当", CUST)
    _duty(c, "開発側", 2)
    slide, _ = draw(stage, monkeypatch, c)
    want = ["業務の担当", *(f"{r} {n}\u00a0人" for r, n in CUST)]   # 数と「人」は離さない
    for box in (_box(slide, "発注元", "業務の担当"), _html_box(c, "業務の担当")):
        assert box == want
        assert "157" not in "".join(box)
    assert slide_problems(slide) == [] and html_problems(c)[0] == []


def test_人数の無い行は_役割だけを出す(stage, monkeypatch):
    c = Case()
    _base(c)
    c.t("業務の担当", [c.p("発注元", "営業", "営業部", count=3), c.p("発注元", "経理", "経理部")])
    slide, _ = draw(stage, monkeypatch, c)
    for box in (_box(slide, "発注元", "業務の担当"), _html_box(c, "業務の担当")):
        assert box == ["業務の担当", "営業 3\u00a0人", "経理"]


@pytest.mark.parametrize("n", [6, 7, 12, 14])
def test_名前の決まった担当の箱は_入る数まで名前を出し_残りは_ほか_N_人(stage, monkeypatch, n):
    c = Case()
    _base(c)
    c.t("実務の担当", [c.p("発注元", "実務の担当", "担当部", who(i)) for i in range(n)])
    _duty(c, "開発側", 2)
    slide, rows = draw(stage, monkeypatch, c)
    for box in (_box(slide, "発注元", "実務の担当"), _html_box(c, "実務の担当")):
        shown = [ln for ln in box if ln.startswith("山田")]
        assert shown == [who(i) for i in range(len(shown))] and shown, box   # 原本の順に、上から
        rest = n - len(shown)
        assert box[len(shown):] == ([f"ほか {rest} 人"] if rest else []) + ["実務の担当"] and rest != 1, box
    if len([ln for ln in _box(slide, "発注元", "実務の担当") if ln.startswith("山田")]) < n:   # 出ない名前は次の枚の表にある
        assert {who(i) for i in range(n)} <= {r[2] for r in rows}


def test_画面の図の箱に並べる行は_6_つまで():
    c = Case()
    c.t("実務の担当", [c.p("発注元", "実務の担当", "担当部", who(i)) for i in range(12)])
    c.t("業務の担当", [c.p("発注元", f"役割{i}", f"部署{i}", count=2) for i in range(9)])
    assert _html_box(c, "実務の担当") == [*(who(i) for i in range(6)), "ほか 6 人", "実務の担当"]
    assert _html_box(c, "業務の担当") == ["業務の担当", *(f"役割{i} 2\u00a0人" for i in range(6)), "ほか 3 役割"]


@pytest.mark.parametrize("last, want", [("仕入と買掛", "仕入と買掛 4\u00a0人"), ("仕入と買掛の新しいシステムの全体", "ほか 1 役割")])
def test_残りの役割が_1_つなら_1_行に入るときだけそのまま出す(last, want):
    """「ほか 1 役割」と同じ 1 行で中身を言えるなら、中身を出す。箱の行の数と高さは変わらない。"""
    c = Case()
    _counts(c, "連携先の持ち主", [("倉庫管理", 3), ("会計", 2), (last, 4)])
    box = org_layout.org_chart(c.items, c.team, [])["sides"][0][1][2][0]
    label = rs._org_label(org_layout.org_box_text(box, line_cap=2))
    w = rs.Inches(1.15)
    lines = rs._fit(label, w)
    assert [ln["t"] for ln in lines][-1] == want and len(lines) == 4
    assert rs.org_box_h(label, w) == rs.org_box_h([dict(ln, t="ほか 1 役割", alt="") if i == 3 else ln for i, ln in enumerate(lines)], w)


def test_残りの役割が_2_つ以上なら_ほか_N_役割():
    c = Case()
    _counts(c, "業務の担当", CUST)
    box = org_layout.org_chart(c.items, c.team, [])["sides"][0][1][2][0]
    lines = rs._fit(rs._org_label(org_layout.org_box_text(box, line_cap=3)), rs.Inches(1.5))
    assert [ln["t"] for ln in lines] == ["業務の担当", "営業 80\u00a0人", "営業事務 25\u00a0人", "物流の事務 40\u00a0人", "ほか 2 役割"]


def test_内数の行は_元の行のすぐ下に_うち_を付けて出し_人数の合計に足さない(stage, monkeypatch):
    c = Case()
    _base(c)
    ids = _counts(c, "業務の担当", CUST[:2])
    ids += [c.p("発注元", "補充営業", "営業", count=24, part_of=ids[0]), c.p("発注元", "商品部", "商品部", count=3)]
    slide, _ = draw(stage, monkeypatch, c)
    for box in (_box(slide, "発注元", "業務の担当"), _html_box(c, "業務の担当")):
        assert box == ["業務の担当", "営業 80\u00a0人", "うち補充営業 24\u00a0人", "営業事務 25\u00a0人", "商品部 3\u00a0人"]
    assert org_layout.heads([x for x in c.items if x["id"] in ids]) == 80 + 25 + 3
    assert org_layout.heads([x for x in c.items if x["id"] == ids[2]]) == 24   # 元の行がいない集まりでは、その人数


def test_名前の決まった人と人数だけの行が混ざる箱は_行ごとに_役割と名前か_役割と人数を出す(stage, monkeypatch):
    """1 人だけ名前が決まっても、足した人数に戻さず、ほかの役割も消さない。"""
    c = Case()
    _base(c)
    ids = _counts(c, "業務の担当", CUST[:3])
    ids.append(c.p("発注元", "経理", "経理部", "山田 太郎"))
    _duty(c, "開発側", 2)
    slide, _ = draw(stage, monkeypatch, c)
    want = ["業務の担当", "営業 80\u00a0人", "営業事務 25\u00a0人", "物流の事務 40\u00a0人", "経理 山田\u00a0太郎"]
    for box in (_box(slide, "発注元", "業務の担当"), _html_box(c, "業務の担当")):
        assert [ln.replace("山田 太郎", "山田\u00a0太郎") for ln in box] == want
        assert "145" not in "".join(box) and "ほか" not in "".join(box)
    assert "名前" not in moved("".join(plain(x) for x in slide.shapes if x.name == "続く枚の案内"))   # 名前は 1 枚目に出ている
    assert slide_problems(slide) == [] and html_problems(c)[0] == []


def test_混ざる箱に入らない分は_ほか_N_役割_で_同じ役割の人は_1_つに数える():
    c = Case()
    ids = _counts(c, "業務の担当", [(f"役割{i}", 2) for i in range(5)])
    ids += [c.p("発注元", "経理", "経理部", who(i)) for i in range(3)] + [c.p("発注元", "法務", "法務部", who(9))]
    assert _html_box(c, "業務の担当") == ["業務の担当", *(f"役割{i} 2\u00a0人" for i in range(5)), f"経理 {who(0)}", "ほか 2 役割"]   # 残りは経理 2 人と法務 1 人
    c.t("業務の担当", ids[:8])
    box = org_layout.org_chart(c.items, [{"role": "業務の担当", "who": ids[:8]}], [])["sides"][0][1][2][0]
    assert org_layout.org_box_text(box)[-1] == ("sub", "ほか 2 人")   # 残りが、出した役割の人だけなら、役割の数でなく人の数


def test_混ざる箱でも_内数の行は_元の行の下に_うち_を付けて出す():
    c = Case()
    ids = _counts(c, "業務の担当", CUST[:2])
    ids.append(c.p("発注元", "営業の課長", "営業部", who(1), part_of=ids[0]))
    assert _html_box(c, "業務の担当") == ["業務の担当", "営業 80\u00a0人", f"うち営業の課長 {who(1)}", "営業事務 25\u00a0人"]


def test_名前の並ぶ箱の残りの人数から_名前を出した内数の人を引く():
    c = Case()
    first = c.p("発注元", "課長", "営業部", who(0))
    ids = [first] + [c.p("発注元", "担当", "営業部", who(i), **({"part_of": first} if i == 1 else {})) for i in range(1, 9)]
    c.t("実務の担当", ids)
    box = _html_box(c, "実務の担当")
    assert box[:6] == [who(i) for i in range(6)] and box[6] == "ほか 3 人"
    up = c.p("発注元", "班長", "営業部", who(20))   # 元の行が残りの側にいて、内数の人の名前は出た: 残りは 1 人少ない
    c2 = [dict(x) for x in c.items]
    next(x for x in c2 if x["id"] == ids[0])["part_of"] = up
    chart = org_layout.org_chart(c2, [{"role": "実務の担当", "who": [*ids, up]}], [])
    assert ("sub", "ほか 3 人") in org_layout.org_box_text(chart["sides"][0][1][2][0])


def test_所属が未記入の枠の人数も_内数を二重に数えない(stage, monkeypatch):
    c = Case()
    _base(c)
    _duty(c, "発注元", 1)
    _duty(c, "開発側", 2)
    a = c.p("", "営業", "営業部", count=10)
    c.t("営業の担当", [a, c.p("", "補充営業", "営業部", count=4, part_of=a)])
    slide, _ = draw(stage, monkeypatch, c)
    assert "所属が未記入（10 人）" in "".join(plain(x) for x in slide.shapes if x.has_text_frame)


def test_内数どうしが指し合っていても_行は落とさない():
    c = Case()
    a, b = c.p("発注元", "営業", "営業部", count=8), c.p("発注元", "補充", "営業部", count=5)
    for i, of in ((a, b), (b, a)):
        next(x for x in c.items if x["id"] == i)["part_of"] = of
    c.t("業務の担当", [a, b, c.p("発注元", "経理", "経理部", count=3)])
    text = "".join(_html_box(c, "業務の担当"))
    assert all(x in text for x in ("営業 8", "補充 5", "経理 3"))


def test_人数が数字でないときも_書いてある文字を出し_数字の文字は数に読む():
    c = Case()
    c.t("業務の担当", [c.p("発注元", "営業", "営業部", count="約 80"), c.p("発注元", "経理", "経理部", count="8"), c.p("発注元", "薬事", "薬事部", count=4)])
    assert _html_box(c, "業務の担当") == ["業務の担当", "営業 約 80\u00a0人", "経理 8\u00a0人", "薬事 4\u00a0人"]
    rows = org_layout.org_detail_rows(org_layout.org_chart(c.items, c.team, []))
    assert [r[2] for r in rows] == ["約 80 人", "8 人", "4 人"]   # 続く枚の表も同じ読み方


def test_画面の図も_数と人_名字と名前を行で分けない():
    for v, tail in (("仕入と買掛の案件 4\u00a0人", "4 人"), ("経理の課長 山田\u00a0太郎", "山田 太郎")):
        for w in range(60, 170, 2):
            lines = [x for _, part in dg._org_svg_parts("role", v, w) for x in dg.wrap(part, w - 12, 9.5)[0]]
            assert any(ln.endswith(tail) for ln in lines) and "".join(lines).replace(" ", "") == v.replace(" ", "").replace("\u00a0", ""), (w, lines)


def test_別の組にいる内数の行には_うち_を付けない(stage, monkeypatch):
    c = Case()
    _base(c)
    ids = _counts(c, "業務の担当", CUST[:2])
    c.t("分科会の担当", [c.p("発注元", "補充営業", "営業", count=24, part_of=ids[0]), c.p("発注元", "商品部", "商品部", count=3)])
    slide, _ = draw(stage, monkeypatch, c)
    assert _box(slide, "発注元", "分科会の担当") == ["分科会の担当", "補充営業 24\u00a0人", "商品部 3\u00a0人"]


def test_役割だけを送ったときも_続く枚の表を案内する(stage, monkeypatch):
    c = Case()
    _base(c)
    for k in range(3):
        _counts(c, f"業務 {k} の担当", [(f"役割{k}{i}", 2) for i in range(12)])
    slide, rows = draw(stage, monkeypatch, c)
    page = "\n".join(plain(x) for x in slide.shapes if x.has_text_frame)
    assert re.search(r"ほか \d+ 役割", page) and "役割" in moved("".join(plain(x) for x in slide.shapes if x.name == "続く枚の案内"))
    assert rows and {f"役割{k}{i}" for k in range(3) for i in range(12)} <= {r[3] for r in rows}


def test_社外の名前だけを送ったら_案内は担当の組と言わない(stage, monkeypatch):
    c = Case()
    _base(c)
    _duty(c, "発注元", 1)
    _duty(c, "開発側", 2)
    _ext(c, 9)
    slide, _ = draw(stage, monkeypatch, c)
    guide = "".join(plain(x) for x in slide.shapes if x.name == "続く枚の案内")
    assert "名前" in moved(guide) and "組" not in moved(guide), guide


def test_組に入らない知らない側と所属の無い人も_注記と表に出す(stage, monkeypatch):
    c = Case()
    _base(c)
    _duty(c, "発注元", 1)
    _duty(c, "開発側", 2)
    c.p("協力会社", "協力会社の担当", "見本協力", who(1))
    c.p("", "所属の無い担当", "見本部", who(2))
    slide, rows = draw(stage, monkeypatch, c)
    page = "\n".join(plain(x) for x in slide.shapes if x.has_text_frame)
    assert "組に入っていない役割: 2 つ" in page, page
    cells = {v for r in rows or [] for v in r}
    assert who(1) in cells and who(2) in cells, cells
    _, text = html_problems(c)
    assert who(1) in text and who(2) in text


def test_組に入っていない決裁者と_PM_も_箱にして名前を出し_会議の線を引く(stage, monkeypatch):
    c = Case()
    boss = c.p("発注元", "決裁者", "経営企画部", who(1))
    c.pt("発注元", "発注元の窓口", "情報システム部", who(2))
    c.p("開発側", "開発側の PM", "開発部", who(3))
    _duty(c, "発注元", 1)
    _duty(c, "開発側", 2)
    ex = c.p("開発側", "開発側の役員", "本部", who(4), level="決裁")
    _meet(c, [boss, ex])
    slide, _ = draw(stage, monkeypatch, c)
    page = "\n".join(plain(x) for x in slide.shapes if x.has_text_frame)
    assert who(1) in page and who(3) in page and "ステアリング会議" in page, page
    assert "組に入っていない" not in page, page
    assert not slide_problems(slide), slide_problems(slide)


@pytest.mark.parametrize("name", ["ステアリング会議", "プロジェクト全体の定例の進捗会議"])
@pytest.mark.parametrize("a, b", [(2, 2), (4, 12)])
def test_両側の決める人の箱が並んでも_会議の名前は箱にかからない(stage, monkeypatch, name, a, b):
    c = Case()
    _base(c, "boss")
    ids = [c.pt("発注元", f"決裁者 {i:02d}", "本部", who(i)) for i in range(a)]
    ids += [c.pt("開発側", f"開発側の決裁者 {i:02d}", "本部", who(20 + i), level="決裁") for i in range(b)]
    _duty(c, "発注元", 1)
    _duty(c, "開発側", 2)
    _ext(c, 2)   # 社外の枠があると、側の間が狭くなる
    _meet(c, ids)
    c.meet[0]["name"] = name
    slide, _ = draw(stage, monkeypatch, c)
    assert not slide_problems(slide), slide_problems(slide)
    assert any(plain(x).replace("\n", "") == name for x in slide.shapes if x.name == "線の名前")
