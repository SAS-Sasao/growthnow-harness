"""体制図は 1 枚の組織図（発注元と開発側の 2 つの枠。決める人 → 窓口・PM → 担当の組を線でつなぐ）。

社外の枠（発注元の取引先・関係する外部）と開発側の役員の箱は、参画者の表にその人がいるときだけ出す。
組の細目（部署・何人もの名前）は 2 枚目からの表に出し、字は下げない。
「上下の線につながらない箱 0」の例外は 1 つ: 決める人も窓口・PM も無い側は、担当を枠の中に並べるだけ（片端だけの線は出さない）。"""
import re

import pytest
from pptx import Presentation

import diagrams as dg
import render_slides as rs
from test_diagrams import _check_fig
from test_render_slides import SHORT, _org_deck, _org_ok, _w

TEAMS_BUSINESS = [("SH-01", "営業", None, "営業本部", 80), ("SH-02", "営業事務", None, "営業本部の業務課", 25),
                  ("SH-03", "物流センターの事務", "物流の事務", "物流部", 40), ("SH-04", "経理", None, "経理", 8),
                  ("SH-05", "品質保証・薬事の部署", "品質保証・薬事", "品質保証・薬事の部署", 4)]
LINKS = [("SH-12", "倉庫管理のシステムの持ち主", "物流部（保守は外部の会社に委託）", 3), ("SH-13", "会計のシステムの持ち主", "経理", 2),
         ("SH-14", "仕入と買掛の案件の担当", "購買部", 4)]


def _people(ext: bool, execu: bool) -> list[dict]:
    def p(i, label, side, dept, count, abbr=None):
        row = {"id": i, "role": label, "label": label, "side": side, "dept": dept, "count": count}
        if abbr:
            row["abbr"] = abbr
        return row
    items = [p(i, lab, "発注元", dept, n, abbr) for i, lab, abbr, dept, n in TEAMS_BUSINESS]
    items += [p("SH-06", "発注元の情報システム部", "発注元", "情報システム部", 9), p("SH-07", "経営層の担当役員", "発注元", "経営層", 1),
              p("SH-16", "開発側の PM", "開発側", "開発部", 1), p("SH-17", "開発側の要件定義チーム", "開発側", "開発部", 6),
              p("SH-18", "開発側の設計・実装チーム", "開発側", "開発部", 14)]
    items += [p(i, lab, "発注元", dept, n) for i, lab, dept, n in LINKS]
    if ext:
        items += [p("SH-11", "病院の EDI の持ち主", "発注元の取引先", "病院（EDI で注文を出す病院）", 18),
                  p("SH-15", "いまのパッケージの保守の会社", "関係する外部", "外部の会社", 3),
                  p("SH-08", "医療機関の注文の担当者", "発注元の取引先", "医療機関（病院・診療所）", 1500)]
    if execu:
        items.append(dict(p("SH-30", "開発側の役員", "開発側", "開発本部", 1), level="決裁"))
    return items


def _team(ext: bool) -> list[dict]:
    return [{"role": "開発側の PM", "who": "SH-16"}, {"role": "開発側の要件定義チーム", "who": "SH-17"},
            {"role": "開発側の設計チーム・実装チーム", "who": "SH-18"}, {"role": "開発側の保守", "who": "SH-18"},
            {"role": "経営層・決裁者", "who": "SH-07"}, {"role": "情報システム部（発注の窓口）", "who": "SH-06"},
            {"role": "業務の担当", "who": [x[0] for x in TEAMS_BUSINESS]},
            {"role": "連携先・関係する案件の持ち主", "who": (["SH-11"] if ext else []) + [x[0] for x in LINKS] + (["SH-15"] if ext else [])}]


def _proj(tmp_path, ext: bool, execu: bool, joins=True, tag="p"):
    root = tmp_path / tag
    items = _people(ext, execu)
    steering = ["SH-07", "SH-06", "SH-16"] + (["SH-30"] if execu and joins else [])
    meetings = [{"name": "ステアリング会議", "purpose": "承認と判断", "frequency": "月 1 回", "attendees": steering},
                {"name": "定例", "purpose": "進み具合の確認", "frequency": "週 1 回", "attendees": ["SH-06", "SH-16"]}]
    _w(root, "docs/01-requirements/02-business/stakeholders.yaml", {"meta": {"names": "fictional"}, "items": items, "meetings": meetings})
    _w(root, "docs/01-requirements/04-plan/plan.yaml", {"team": _team(ext)})
    return root, items


def _deck(tmp_path, root, items, name="p.pptx"):
    prs, _ = _org_ok(_org_deck(tmp_path, root, name), items)
    return prs


def _boxes(slide):
    return [x for x in slide.shapes if x.name.startswith("体制:")]


def _box(slide, first_line):
    found = [x for x in _boxes(slide) if _lines_of(x)[0] == first_line]
    assert len(found) == 1, (first_line, [_lines_of(x)[0] for x in _boxes(slide)])
    return found[0]


def _lines_of(box):
    return [p.text.replace("\v", "") for p in box.text_frame.paragraphs]   # 箱の幅で入れた行の区切りは文字に数えない


def _frames(slide):
    """枠の名前（左上の文字）→ 枠の図形。"""
    frames = [x for x in slide.shapes if x.name.startswith("枠:")]
    out = {}
    for t in (x for x in slide.shapes if x.has_text_frame and not x.name.startswith(("体制:", "枠:"))):
        for f in frames:
            if 0 <= t.left - f.left <= rs.Inches(0.2) and 0 <= t.top - f.top <= rs.Inches(0.2):
                out[t.text_frame.text] = f
    assert len(out) == len(frames), (list(out), [f.name for f in frames])
    return out


def _inside(a, f):
    return f.left <= a.left and a.left + a.width <= f.left + f.width and f.top <= a.top and a.top + a.height <= f.top + f.height


def _vertical_touch(slide, box) -> bool:
    """縦の線が、箱の上の辺か下の辺の中央に着いているか。"""
    tol = rs.Inches(0.02)
    cx = box.left + box.width // 2
    for ln in slide.shapes:
        if not ln.name.startswith("線:") or ln.width > tol or not ln.height:
            continue
        if abs(ln.left - cx) <= tol and (abs(ln.top - (box.top + box.height)) <= tol or abs(ln.top + ln.height - box.top) <= tol):
            return True
    return False


def _unconnected(slide, sides=("発注元", "開発側")):
    """2 つの側の枠の中で、上下の線につながらない箱。行を折った段は「担当のまとまり」の枠が線につながればよい。"""
    frames = _frames(slide)
    groups = [x for x in slide.shapes if x.name.startswith("担当のまとまり:") and _vertical_touch(slide, x)]
    out = []
    for b in _boxes(slide):
        if any(_inside(b, frames[s]) for s in sides if s in frames) and not _vertical_touch(slide, b) \
                and not any(_inside(b, g) for g in groups):
            out.append(b.text_frame.text)
    return out


def _link(slide, a, b):
    na, nb = a.name.split(":", 1)[1], b.name.split(":", 1)[1]
    return [x for x in slide.shapes if x.name.startswith((f"線:{na}→{nb}", f"線:{nb}→{na}"))]


def _labels(slide):
    return [x.text_frame.text for x in slide.shapes if x.name == "線の名前"]


def _cells(prs):
    return [c.text for s in list(prs.slides)[1:] for x in s.shapes if x.has_table and x.has_table
            for row in x.table.rows for c in row.cells]


def _detail_pages(prs):
    return [s for s in prs.slides if s.shapes.title.text.startswith("体制: 組ごとの名前と部署")]


SHAPES = pytest.mark.parametrize("ext,execu", [(True, True), (True, False), (False, True), (False, False)],
                                 ids=["社外あり-役員あり", "社外あり-役員なし", "社外なし-役員あり", "社外なし-役員なし"])


@SHAPES
def test_1_枚目は組織図_1_枚で_上下の線につながらない箱が無い(tmp_path, ext, execu):
    root, items = _proj(tmp_path, ext, execu)
    prs = _deck(tmp_path, root, items)
    first = prs.slides[0]
    assert [n for n, s in enumerate(prs.slides, 1) if _boxes(s)] == [1]
    assert set(_frames(first)) == {"発注元", "開発側"} | ({"発注元の取引先", "関係する外部"} if ext else set())
    assert not _unconnected(first), _unconnected(first)
    boss = _box(first, "経営層・決裁者")
    win, pm = _box(first, "情報システム部（発注の窓口）"), _box(first, "開発側の PM")
    qa = _link(first, win, pm)
    assert len(qa) == 1 and qa[0].height == 0, [(x.name, x.height) for x in qa]   # 折れない 1 本の横の線
    assert "問合せ・回答" in _labels(first)
    frames = _frames(first)
    for f in frames.values():   # 空の枠を作らない
        assert any(_inside(b, f) for b in _boxes(first)), f.name
    if execu:
        ex = _box(first, "開発側の役員")
        assert _inside(ex, frames["開発側"]) and ex.top == boss.top and ex.top < pm.top
        assert _lines_of(ex)[1:] == ["ステアリング会議に出る"]
        link = _link(first, boss, ex)
        assert len(link) == 1 and link[0].height == 0 and "ステアリング会議" in _labels(first)
    else:
        assert not any("役員" in b.text_frame.paragraphs[0].text for b in _boxes(first) if _inside(b, frames["開発側"]))
        assert "ステアリング会議" not in _labels(first)


def test_開発側の役員がいても同じ会議に出なければ_役員どうしを結ばない(tmp_path):
    root, items = _proj(tmp_path, ext=True, execu=True, joins=False)
    prs = _deck(tmp_path, root, items)
    first = prs.slides[0]
    ex, boss = _box(first, "開発側の役員"), _box(first, "経営層・決裁者")
    assert _lines_of(ex)[1:] == ["1 人"]
    assert not _link(first, boss, ex) and "ステアリング会議" not in _labels(first)
    assert not _unconnected(first), _unconnected(first)


def test_組は人の所属で枠に分ける(tmp_path):
    root, items = _proj(tmp_path, ext=True, execu=False)
    prs = _deck(tmp_path, root, items)
    first = prs.slides[0]
    frames = _frames(first)
    link = _box(first, "連携先・関係する案件の持ち主")
    assert _inside(link, frames["発注元"])
    assert "".join(_lines_of(link)[1:]) == "倉庫管理 3\u00a0人会計 2\u00a0人仕入と買掛の案件 4\u00a0人"
    edi, keep = _box(first, "病院の EDI の持ち主"), _box(first, "いまのパッケージの保守")
    assert _inside(edi, frames["発注元の取引先"]) and _lines_of(edi)[1:] == ["EDI で注文を出す病院", "18 人"]
    assert _inside(keep, frames["関係する外部"]) and _lines_of(keep)[1:] == ["外部の会社", "3 人"]
    assert first.shapes.title.text.startswith("体制: 役割 8 つ"), first.shapes.title.text   # 側で分けても役割は増えない


def test_箱は組の名前と人数まで_部署の細目は次の枚の表(tmp_path):
    root, items = _proj(tmp_path, ext=True, execu=False)
    prs = _deck(tmp_path, root, items)
    first = prs.slides[0]
    assert _lines_of(_box(first, "経営層・決裁者"))[1:] == ["経営層（1 人）"]
    assert _lines_of(_box(first, "情報システム部（発注の窓口）"))[1:] == ["9 人"]
    assert _lines_of(_box(first, "開発側の PM"))[1:] == ["1 人"]
    assert _lines_of(_box(first, "要件定義"))[1:] == ["6 人"]
    assert _lines_of(_box(first, "設計・実装"))[1:] == ["14 人"]
    assert _lines_of(_box(first, "保守"))[1:] == ["設計・実装の", "14 人が担当"]
    members = "".join(_lines_of(_box(first, "業務の担当"))[1:])
    assert members == "営業 80\u00a0人営業事務 25\u00a0人物流の事務 40\u00a0人経理 8\u00a0人品質保証・薬事 4\u00a0人", members   # 足した 157 人は出さない
    shown = " ".join(b.text_frame.text for b in _boxes(first))
    assert "営業本部の業務課" not in shown
    assert prs.slides[1] in _detail_pages(prs)
    cells = " / ".join(_cells(prs))
    for it in items:
        assert it["dept"] in cells, it["dept"]
    for t in _team(True):
        assert t["role"] in cells, t["role"]


def test_組に入らない取引先の利用者は_図の下の注記と表に出す(tmp_path):
    root, items = _proj(tmp_path, ext=True, execu=False)
    prs = _deck(tmp_path, root, items)
    first = prs.slides[0]
    notes = " ".join(x.text_frame.text for x in first.shapes if x.has_text_frame and not x.name.startswith("体制:"))
    assert "医療機関の注文の担当者" in notes
    assert "医療機関の注文の担当者" not in " ".join(b.text_frame.text for b in _boxes(first))
    assert any("医療機関の注文の担当者" in c for c in _cells(prs))


def test_人が多くて入らないときは字を下げず_1_枚目は組まで_2_枚目から組ごとの名前の表(tmp_path):
    root, items = _proj(tmp_path, ext=False, execu=False)
    names = []
    for k, it in enumerate(x for x in items if x["id"] in {t[0] for t in TEAMS_BUSINESS} | {x[0] for x in LINKS}):
        base = {key: v for key, v in it.items() if key != "count"}
        rows = [dict(base, id=f"{it['id']}-{j}", name=f"{SHORT[(k * 6 + j) % len(SHORT)]} {k}{j}") for j in range(6)]
        items = [x for x in items if x["id"] != it["id"]] + rows
        names += [r["name"] for r in rows]
    team = _team(False)
    for t in team:
        if isinstance(t["who"], list):
            t["who"] = [i["id"] for i in items if i["id"].split("-", 1)[1][:2] in {w.split("-")[1] for w in t["who"]}]
    _w(root, "docs/01-requirements/02-business/stakeholders.yaml", {"meta": {"names": "fictional"}, "items": items, "meetings": []})
    _w(root, "docs/01-requirements/04-plan/plan.yaml", {"team": team})
    prs = _deck(tmp_path, root, items, "many.pptx")
    first = prs.slides[0]
    assert [n for n, s in enumerate(prs.slides, 1) if _boxes(s)] == [1]
    for team, n in (("業務の担当", 30), ("連携先・関係する案件の持ち主", 18)):   # 入る数まで名前を出し、残りは「ほか N 人」
        lines = next(ls for ls in map(_lines_of, _boxes(first)) if "".join(ls).endswith(team))
        shown = [ln for ln in lines if ln in names]
        assert shown and f"ほか {n - len(shown)} 人" in lines, lines
    for b in _boxes(first):
        assert b.text_frame.paragraphs[0].runs[0].font.size.pt == rs.SIZES["box"]
    assert not _unconnected(first), _unconnected(first)
    cells = _cells(prs)
    for nm in names:
        assert nm in cells, nm
    assert any(x.name == "続く枚の案内" for x in first.shapes)


def _svg_org(html):
    """HTML の体制図の箱（側つき）と線。"""
    boxes = [(side, float(x), float(y), float(w), float(h), label) for side, x, y, w, h, label in re.findall(
        r'<g class="org-box" data-side="([^"]+)"[^>]*>.*?<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)"'
        r'.*?<tspan[^>]*>([^<]+)</tspan>', html, re.S)]
    lines = [tuple(float(v) for v in m) for m in re.findall(
        r'<path class="org-line" d="M([\d.]+),([\d.]+) L([\d.]+),([\d.]+)"', html)]
    return boxes, lines


@SHAPES
def test_HTML_の体制図も同じ形(ext, execu):
    items = _people(ext, execu)
    meetings = [{"name": "ステアリング会議", "attendees": ["SH-07", "SH-16"] + (["SH-30"] if execu else [])}]
    data = {"stakeholders": {"items": items, "meetings": meetings}, "plan": {"team": _team(ext)}}
    html = dg.render_figure("org", data, doc_id="DOC-R01")
    _check_fig(html)
    boxes, lines = _svg_org(html)
    sides = {b[0] for b in boxes}
    assert sides == {"発注元", "開発側"} | ({"発注元の取引先", "関係する外部"} if ext else set()), sides
    for side, x, y, w, h, label in boxes:
        if side not in ("発注元", "開発側"):
            continue
        cx = x + w / 2
        assert any(abs(x1 - cx) < 0.6 and abs(x2 - cx) < 0.6 and (abs(min(y1, y2) - (y + h)) < 0.6 or abs(max(y1, y2) - y) < 0.6)
                   for x1, y1, x2, y2 in lines), (label, side)
    labels = [b[5] for b in boxes]
    assert ("開発側の役員" in labels) == execu
    assert (">ステアリング会議</tspan>" in html.split("会議体（")[0]) == execu   # 図の線の名前（下の会議体の一覧とは別）
    assert "問合せ・回答" in html
    for want in ("要件定義", "設計・実装", "保守", "業務の担当"):
        assert want in labels, want
    for it in items:   # 部署の細目は図の下の表に出す
        assert it["dept"] in re.sub(r"<[^>]+>", "", html), it["dept"]


def test_表は部署と役割を別の列にし_役割が部署と同じ文字なら線にする(tmp_path):
    root, items = _proj(tmp_path, ext=True, execu=False)
    prs = _deck(tmp_path, root, items)
    tables = [x.table for s in _detail_pages(prs) for x in s.shapes if x.has_table]
    assert tables
    for t in tables:
        assert [c.text for c in t.rows[0].cells] == ["側", "組", "名前か人数", "部署", "役割"]
    pairs = [(r.cells[3].text, r.cells[4].text) for t in tables for r in list(t.rows)[1:]]
    for want in (("経理", "—"), ("品質保証・薬事の部署", "—"), ("経営層", "経営層の担当役員"), ("営業本部の業務課", "営業事務")):
        assert want in pairs, (want, pairs)
    html = dg.render_figure("org", {"stakeholders": {"items": items, "meetings": []}, "plan": {"team": _team(True)}}, doc_id="DOC-R01")
    _check_fig(html)
    words = re.findall(r">([^<>]+)</tspan>", html.split("組ごとの名前と部署（", 1)[1])
    for want in ("部署", "役割", "—"):
        assert want in words, (want, words)
    assert not [w for w in words if "経理・経理" in w or "薬事の部署・品質保証" in w], words


TOL = 0.02


def _on_edge(p, r, tol) -> bool:
    x, y = p
    x0, y0, x1, y1 = r
    inside = x0 - tol <= x <= x1 + tol and y0 - tol <= y <= y1 + tol
    return inside and min(abs(x - x0), abs(x - x1), abs(y - y0), abs(y - y1)) <= tol


def _on_line(p, seg, tol) -> bool:
    (ax, ay), (bx, by) = seg
    return min(ax, bx) - tol <= p[0] <= max(ax, bx) + tol and min(ay, by) - tol <= p[1] <= max(ay, by) + tol


def _dangling(rects, segs, tol) -> list:
    """片端だけの線: どの箱にもほかの線にも着かない端と、着く箱が 1 つ以下の線のつながり。線は縦か横。"""
    bad = [("端", p) for i, s in enumerate(segs) for p in s
           if not any(_on_edge(p, r, tol) for r in rects) and not any(_on_line(p, o, tol) for j, o in enumerate(segs) if j != i)]
    group = list(range(len(segs)))
    for i, s in enumerate(segs):
        for j, o in enumerate(segs):
            if i != j and any(_on_line(p, o, tol) for p in s):
                old, new = group[i], group[j]
                group = [new if g == old else g for g in group]
    for g in set(group):
        ends = [p for s, h in zip(segs, group) if h == g for p in s]
        if len({n for n, r in enumerate(rects) for p in ends if _on_edge(p, r, tol)}) < 2:
            bad.append(("つながり", ends))
    return bad


def _rect(x):
    return (x.left, x.top, x.left + x.width, x.top + x.height)


def _slide_lines(slide):
    return [((x.left, x.top), (x.left + x.width, x.top + x.height)) for x in slide.shapes if x.name.startswith("線:")]


def _slide_dangling(slide):
    nodes = _boxes(slide) + [x for x in slide.shapes if x.name.startswith("担当のまとまり:")]
    return _dangling([_rect(x) for x in nodes], _slide_lines(slide), rs.Inches(TOL))


NO_UPPER = {"開発側": ({"SH-16"}, {"開発側の PM"}),
            "発注元": ({"SH-06", "SH-07"}, {"経営層・決裁者", "情報システム部（発注の窓口）"})}


def _no_upper(side):
    ids, roles = NO_UPPER[side]
    return [x for x in _people(False, False) if x["id"] not in ids], [t for t in _team(False) if t["role"] not in roles]


@pytest.mark.parametrize("lacking", list(NO_UPPER))
def test_決める人も窓口_PM_も無い側は_担当を並べるだけで_片端だけの線が出ない(tmp_path, lacking):
    items, team = _no_upper(lacking)
    root = tmp_path / "p"
    _w(root, "docs/01-requirements/02-business/stakeholders.yaml", {"meta": {"names": "fictional"}, "items": items, "meetings": []})
    _w(root, "docs/01-requirements/04-plan/plan.yaml", {"team": team})
    first = _deck(tmp_path, root, items).slides[0]
    other = next(s for s in NO_UPPER if s != lacking)
    assert not _unconnected(first, sides=(other,)), _unconnected(first, sides=(other,))
    frame = _frames(first)[lacking]
    assert [b for b in _boxes(first) if _inside(b, frame)]
    lines = [x for x in first.shapes if x.name.startswith("線:")]
    assert lines and not [x for x in lines if x.left < frame.left + frame.width and frame.left < x.left + max(x.width, 1)]
    assert "問合せ・回答" not in _labels(first)
    assert not _slide_dangling(first), _slide_dangling(first)
    boss_or_pm = next(b for b in _boxes(first) if _inside(b, _frames(first)[other]) and _vertical_touch(first, b))
    boss_or_pm._element.getparent().remove(boss_or_pm._element)
    assert _slide_dangling(first)   # 箱を 1 つ抜けば片端だけの線を数える（数え方の確かめ）


@pytest.mark.parametrize("lacking", list(NO_UPPER))
def test_HTML_も決める人も窓口_PM_も無い側に片端だけの線を出さない(lacking):
    items, team = _no_upper(lacking)
    html = dg.render_figure("org", {"stakeholders": {"items": items, "meetings": []}, "plan": {"team": team}}, doc_id="DOC-R01")
    _check_fig(html)
    boxes, lines = _svg_org(html)
    groups = [tuple(float(v) for v in m) for m in re.findall(
        r'<rect x="([\d.]+)" y="([\d.]+)" width="([\d.]+)" height="([\d.]+)" rx="8" fill="none"', html)]
    rects = [(x, y, x + w, y + h) for _, x, y, w, h, _ in boxes] + [(x, y, x + w, y + h) for x, y, w, h in groups]
    segs = [((x1, y1), (x2, y2)) for x1, y1, x2, y2 in lines]
    assert segs and not _dangling(rects, segs, 0.6), _dangling(rects, segs, 0.6)
    mine = [(x, y, x + w, y + h) for side, x, y, w, h, _ in boxes if side == lacking]
    assert mine and not [p for s in segs for p in s if any(_on_edge(p, r, 0.6) for r in mine)]
    assert "問合せ・回答" not in html
