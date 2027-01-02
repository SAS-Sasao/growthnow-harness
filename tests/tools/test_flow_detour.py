"""業務フローの線が箱の文字を横切らないように引き直す処理（render_slides.detour_lines）。乱数で作った業務フローで確かめる。"""
import random

import pytest
import render_slides as rs
from pptx import Presentation

SHS = {f"SH-0{i}": {"id": f"SH-0{i}", "role": f"担当{i}", "dept": "本社", "side": "社内"} for i in range(1, 5)}
# 引き直しを入れる前は、線が箱の文字を横切る（前の 5 本）か、線が条件の札に重なる（後の 4 本）指摘が出た並び
SEEDS = [1, 9, 12, 53, 75, 45, 96, 239, 281]


def random_flow(seed: int) -> dict:
    """担当 1〜4、手順 3〜10、分岐（2〜3 本）と飛び先のある業務フローを 1 本作る。"""
    r = random.Random(seed)
    nlane, n = r.randint(1, 4), r.randint(3, 10)
    steps = []
    for i in range(1, n + 1):
        s = {"id": f"S{i}", "actor": f"SH-0{r.randint(1, nlane)}", "step": f"注文を確認する{i}"}
        if i < n and r.random() < 0.3:
            s["kind"] = "decision"
            tg = r.sample([j for j in range(1, n + 1) if j != i], min(r.randint(2, 3), n - 1))
            s["branch"] = [{"when": "有", "to": f"S{j}"} for j in tg]
        elif i < n and r.random() < 0.15:
            s["next"] = f"S{r.choice([j for j in range(1, n + 1) if j != i])}"
        steps.append(s)
    return {"id": "BP-01", "name": "受注", "flow": {"trigger": "注文", "steps": steps, "outcomes": [{"id": "OC-1", "label": "完了"}]}}


def slides(seed: int, shs=None):
    lanes, nodes, edges, _ = rs.parse_flow(random_flow(seed), shs or SHS, None)
    prs = Presentation()
    for items, _, _ in rs.flow_pages(lanes, nodes, edges, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.FIG_BOTTOM - rs.BODY_TOP):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        rs.draw_layout(s, items)
        yield s


def fatal(seed: int) -> list:
    return [x for s in slides(seed) for x in rs.line_crossings(s) + rs.line_overlaps(s) if x["fatal"]]


@pytest.mark.parametrize("seed", SEEDS)
def test_引き直した業務フローに致命の指摘が出ない(seed):
    assert fatal(seed) == []


def test_引き直さなければ横切る並びである(monkeypatch):
    monkeypatch.setattr(rs, "detour_lines", lambda routes, boxes, frame, labels=(): routes)
    assert any(x["kind"] == "線が箱の文字を横切る" for s in SEEDS[:5] for x in fatal(s))


E = 12700


def _box(x, y, w=80, h=40):
    return {"x": x * E, "y": y * E, "w": w * E, "h": h * E}


def _route(pts, frm="A", to="C", fs="right", ts="left"):
    return {"from": frm, "to": to, "from_side": fs, "to_side": ts, "pts": [(x * E, y * E) for x, y in pts]}


FRAME = (0, 0, 400 * E, 200 * E, [0, 200 * E])


def test_間の箱を横切る線は箱の間の通り道に引き直す():
    boxes = {"A": _box(10, 80), "B": _box(150, 80), "C": _box(290, 80)}
    routes = [_route([(90, 100), (290, 100)])]
    assert rs._through(routes[0], boxes) == {"B"}
    got = rs.detour_lines(routes, boxes, FRAME)
    assert got[0]["detoured"] and rs._through(got[0], boxes) == set()
    assert got[0]["pts"][0] == rs._site_d(boxes["A"], got[0]["from_side"])
    assert got[0]["pts"][-1] == rs._site_d(boxes["C"], got[0]["to_side"])
    assert all(a[0] == b[0] or a[1] == b[1] for a, b in zip(got[0]["pts"], got[0]["pts"][1:]))   # 縦と横の線だけ


def test_横切らない線は動かさない():
    boxes = {"A": _box(10, 80), "C": _box(290, 80)}
    routes = [_route([(90, 100), (290, 100)])]
    assert rs.detour_lines(routes, boxes, FRAME) == routes


def test_引き直した線は矢じりより長い線分で入り_端の同じ線と間をおいて並ばない(monkeypatch):
    seen = []
    orig = rs.detour_lines

    def spy(*args):
        out = orig(*args)
        seen.append(out)
        return out
    monkeypatch.setattr(rs, "detour_lines", spy)
    for s in SEEDS[:5]:
        fatal(s)
    assert any(r.get("detoured") for routes in seen for r in routes)
    for routes in seen:
        for r in routes:
            if not r.get("detoured"):
                continue
            assert rs._length(r["pts"][-2], r["pts"][-1]) >= rs.NUDGE_TIP
            for o in routes:
                if o is r or (o["from"] != r["from"] and o["to"] != r["to"]):
                    continue
                for seg in zip(r["pts"], r["pts"][1:]):
                    for other in zip(o["pts"], o["pts"][1:]):
                        sp = rs._shared_span(seg, other, rs.Pt(2))
                        if sp and sp[2] - sp[1] > rs.Pt(3):
                            assert abs(seg[0][1 - sp[0]] - other[0][1 - sp[0]]) < 100   # 並ぶなら同じ所を走る


@pytest.mark.parametrize("seed, name", [(83, "線:BP-01-S1→BP-01-S2"), (166, "線:BP-01-S6→BP-01-S7"), (280, "線:BP-01-S4→BP-01-S5")])
def test_引き直しで要らなくなったずらしでも_矢じりの線分は短くしない(seed, name):
    tips = [rs._length(p[-2], p[-1]) for s in slides(seed) for p in rs._paths(s).get(name, [])]
    assert tips and min(tips) >= rs.NUDGE_TIP


@pytest.mark.parametrize("seed", [1, 58, 131])
def test_引き直した図の条件の札は_区分の帯の上とレーン名の列にかからない(seed):
    for s in slides(seed):
        head = max(sh.left + sh.width for sh in s.shapes if sh.name.startswith("レーン名:"))
        top = min(sh.top for sh in s.shapes if sh.name.startswith("レーン:"))
        out = [(sh.left, sh.top) for sh in s.shapes if sh.name == "条件" and (sh.left + rs.Inches(0.03) < head or sh.top + rs.Inches(0.03) < top)]
        assert out == []


def test_条件の札は_社外と社内を分ける太い線に重ならない():
    shs = {**SHS, "SH-01": {"id": "SH-01", "role": "得意先の担当者", "side": "発注元の取引先"}}
    hit, n = [], 0
    for seed in range(1, 41):
        for k, s in enumerate(slides(seed, shs)):
            rules = [sh for sh in s.shapes if sh.name == "社外と社内の境"]
            for lb in (sh for sh in s.shapes if sh.name == "条件"):
                n += bool(rules)
                hit += [(seed, k, lb.text_frame.text) for r in rules if lb.top + rs.Inches(0.03) < r.top < lb.top + lb.height - rs.Inches(0.03)]
    assert n > 20 and hit == []


def test_置き直した条件の札は_ひし形の斜めの辺にもかからない():
    """出口の札が太い線に当たるとき、ひし形の脇の空いた所でなく、線を越えた先か横へ置く。"""
    a, b = rs.Inches(0.5), rs.Inches(0.5)
    box = {"x": 0, "y": 0, "w": 2 * a, "h": 2 * b, "shape": "diamond"}
    assert rs._in_diamond((a, b, a + 10, b + 10), box)
    assert rs._in_diamond((a, int(1.6 * b), 2 * a, 2 * b), box)              # 下の角の右: 斜めの辺にかかる
    assert not rs._in_diamond((int(1.8 * a), int(1.8 * b), 3 * a, 3 * b), box)   # 四角の隅は空いている
    assert not rs._in_diamond((a, b, a + 10, b + 10), dict(box, shape="rect"))


def detoured_on_page(monkeypatch, seed):
    """引き直した線の、出来上がった枚の上の道。返す: (枚, [(線の名前, 点の列)])。"""
    names = set()
    orig = rs.detour_lines

    def spy(*args):
        out = orig(*args)
        names.update(f"{r['from']}→{r['to']}" for r in out if r.get("detoured"))
        return out
    monkeypatch.setattr(rs, "detour_lines", spy)
    lanes, nodes, edges, _ = rs.parse_flow(random_flow(seed), SHS, None)
    prs = Presentation()
    for items, _, _ in rs.flow_pages(lanes, nodes, edges, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, rs.FIG_BOTTOM - rs.BODY_TOP):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        rs.draw_layout(s, items)
        yield s, [(n, p) for n, ps in rs._paths(s).items() for p in ps if len(p) > 1 and n.split(":", 1)[1] in names]
        names.clear()


@pytest.mark.parametrize("seed", [53, 20])
def test_線は一番上のレーンの上の縁より上_区分の帯_に出ない(seed):
    for s in slides(seed):
        top = min(sh.top for sh in s.shapes if sh.name.startswith("レーン:"))
        above = [(n, p) for n, ps in rs._paths(s).items() for p in ps if min(y for _, y in p) < top - rs.Pt(1)]
        assert above == []


def test_引き直した線は_出来上がった枚で図の枠と箱の縁に沿わず_矢じりより長い線分で入る(monkeypatch):
    seen = 0
    for seed in [*SEEDS[:5], 20]:
        for s, lines in detoured_on_page(monkeypatch, seed):
            left = max(sh.left + sh.width for sh in s.shapes if sh.name.startswith("レーン名:"))
            top = min(sh.top for sh in s.shapes if sh.name.startswith("レーン:"))
            boxes = [{"x": sh.left, "y": sh.top, "w": sh.width, "h": sh.height}
                     for sh in s.shapes if sh.name.startswith(rs.FLOW_BOX) and sh.width]
            for name, p in lines:
                seen += 1
                assert rs._length(p[-2], p[-1]) >= rs.NUDGE_TIP - 1, (seed, name)
                for u, v in zip(p, p[1:]):
                    assert not any(rs._hug(u, v, bx) > rs.Pt(3) for bx in boxes), (seed, name, u, v)
                    across = abs(u[1] - v[1]) < 100
                    d = abs(u[1] - top) if across else abs(u[0] - left)
                    assert not (d < rs.Pt(2) and rs._length(u, v) > rs.Pt(6)), (seed, name, u, v)
    assert seen > 0


def test_矢じりの長さが取れない辺には入らず別の辺を選ぶ():
    boxes = {"A": _box(10, 80), "B": _box(150, 80), "C": _box(290, 2)}   # C の上は図の枠まで 2pt
    got = rs.detour_lines([_route([(90, 100), (290, 100), (290, 22)])], boxes, FRAME)
    assert got[0]["detoured"] and got[0]["to_side"] != "top"
    assert min(y for _, y in got[0]["pts"]) >= rs.DETOUR_INSET_Y


def test_端の同じ線との交わりは通り抜けだけを数える():
    p, q = (50, 0), (50, 100)
    assert rs._passes_same((0, 40), (100, 40), p, q, False)        # 線分の途中で通り抜ける
    assert not rs._passes_same((0, 40), (50, 40), p, q, True)      # 合流（線の上で止まる）
    assert rs._passes_same((50, 40), (100, 40), p, q, True)        # 線の上の点をまっすぐ抜ける
    assert not rs._passes_same((50, 40), (100, 40), p, q, False)   # 線から分かれる


def test_引き直した手順の条件の札は分かれ目より先に置く():
    routes = [dict(_route([(0, 0), (100, 0), (100, 50)], to="B"), detoured=True), _route([(0, 0), (100, 0), (200, 0)], to="C")]
    spots = [(20 * E, -10 * E), (105 * E, 20 * E)]   # 幹の上（手前）と、分かれた先
    lb = {"name": "条件", "_own": ("A", "B"), "_alts": list(spots), "w": 10 * E, "h": 8 * E, "x": spots[0][0], "y": spots[0][1]}
    rs._labels_past_fork([lb], routes)
    assert (lb["x"], lb["y"]) == spots[1]


def test_重なりをずらすときも図の枠の外へは出さない():
    boxes = {"A": _box(10, 140), "B": _box(120, 130), "C": _box(290, 140), "D": _box(210, 130)}
    routes = [_route([(50, 180), (50, 196), (330, 196), (330, 180)], to="C", fs="bottom", ts="bottom"),
              _route([(160, 170), (160, 196), (250, 196), (250, 170)], frm="B", to="D", fs="bottom", ts="bottom")]
    low = lambda out: max(y for r in out for _, y in r["pts"])
    assert low(rs.separate_lines(routes, boxes)) > FRAME[3] - rs.DETOUR_INSET_Y   # 枠を渡さなければ下へずらす並び
    out = rs.separate_lines(routes, boxes, FRAME)
    assert any(r.get("moved") for r in out) and low(out) <= FRAME[3] - rs.DETOUR_INSET_Y
