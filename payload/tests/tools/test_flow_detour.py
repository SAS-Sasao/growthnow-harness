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


def slides(seed: int):
    lanes, nodes, edges, _ = rs.parse_flow(random_flow(seed), SHS, None)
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
