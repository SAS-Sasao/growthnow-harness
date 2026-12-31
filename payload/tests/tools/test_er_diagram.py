"""ER 図（概念・論理・物理）を IE 記法で描き、Excel に図と表を対で入れる（tools/er_diagram.py・tools/er_sheets.py）。

どの大きさの案件でも、次の 4 つを計算で確かめる: 図の線の数 = 表の行の数 / 端の記号 = 原本から決まる値 /
線が箱を横切らない（線どうしの交わりは数を知らせる） / 印刷したときの字が 8pt 以上（入らなければ頁を分ける）。
"""
import re

import pytest

import data_model as DM
import design_books as DB
import design_figs as DF
import diagrams as dg
import er_diagram as ER
import line_breaks as LB
from test_diagrams import _check_fig


# ── 合成の原本 ─────────────────────────────────────────────
def ent(n, *attrs, name=None, concept=None):
    e = {"id": f"EN-{n:03d}", "name": name or f"台帳{n}", "table": f"ledger_{n}",
         "attributes": [{"name": f"台帳{n}番号", "column": f"ledger_{n}_no", "type": "string(20)", "pk": True}, *attrs]}
    if concept:
        e["concept"] = concept
    return e


def fk(to, name=None, column=None, **kw):
    return {"name": name or f"台帳{to}", "column": column or f"ledger_{to}_no", "type": "string(20)", "fk": f"EN-{to:03d}.ledger_{to}_no", **kw}


def plain(n, required=False):
    return {"name": f"項目{n}", "column": f"item_{n}", "type": "decimal(12,2)", "required": required}


def model(ents, areas=None, crud=None):
    """areas: {主題領域の ID: [エンティティの番号…]}。概念のエンティティは設計と 1 対 1 で作る。"""
    areas = areas or {"DA-01": [int(e["id"][3:]) for e in ents]}
    of = {n: a for a, ns in areas.items() for n in ns}
    for e in ents:
        e.setdefault("concept", "CE-" + e["id"][3:])
    m = DB.Model()
    m.entities = ents
    m.y = {"crud": crud or {}, "req:data-model": {
        "areas": [{"id": a, "name": f"領域{a[3:]}", "kind": "マスタ"} for a in areas],
        "items": [{"id": "CE-" + e["id"][3:], "name": e["name"], "area": of[int(e["id"][3:])]} for e in ents]}}
    m.index()
    return m


def many(n, per=15):
    """n 個のテーブル。領域ごとに per 個。親は決まった式で選ぶ（1 つの領域の先頭は、ほかの領域からも指される）。"""
    ents, areas = [], {}
    for i in range(1, n + 1):
        a = (i - 1) // per
        areas.setdefault(f"DA-{a + 1:02d}", []).append(i)
        base = a * per + 1
        at = [plain(k, k % 2 == 0) for k in range(1, 4 + i % 9)]
        if i > base:
            at.append(fk(base + (i * 7) % (i - base), required=i % 3 != 0))
        if i % 4 == 0 and i > per:
            at.append(fk((i * 5) % base + 1 if base > 1 else 1, name=f"相手{i}", column=f"other_{i}", required=bool(i % 2)))
        ents.append(ent(i, *at))
    return model(ents, areas)


# ── 図から独立に数える ─────────────────────────────────────
def segs(page):
    return [(k, p, q) for k, ln in enumerate(page.lines) for p, q in zip(ln["pts"], ln["pts"][1:])]


def through(page):
    bad = []
    for k, (x1, y1), (x2, y2) in segs(page):
        assert x1 == pytest.approx(x2) or y1 == pytest.approx(y2), "線は縦か横"
        for i, b in page.boxes.items():
            if min(x1, x2) < b["x"] + b["w"] - 1 and max(x1, x2) > b["x"] + 1 and min(y1, y2) < b["y"] + b["h"] - 1 and max(y1, y2) > b["y"] + 1:
                bad.append((page.lines[k]["rel"].key, i))
    return bad


def crossings(page):
    n, ss = 0, segs(page)
    for a in range(len(ss)):
        for b in range(a):
            if ss[a][0] == ss[b][0]:
                continue
            h, v = (ss[a], ss[b]) if abs(ss[a][1][1] - ss[a][2][1]) < 0.01 else (ss[b], ss[a])
            if abs(h[1][1] - h[2][1]) > 0.01 or abs(v[1][0] - v[2][0]) > 0.01:
                continue
            if min(h[1][0], h[2][0]) < v[1][0] < max(h[1][0], h[2][0]) and min(v[1][1], v[2][1]) < h[1][1] < max(v[1][1], v[2][1]):
                n += 1
    return n


def overlaps(page):
    """同じ向きの線が 3px より近く並んで重なる所。"""
    n, ss = 0, segs(page)
    for a in range(len(ss)):
        for b in range(a):
            if ss[a][0] == ss[b][0]:
                continue
            for ax in (0, 1):
                (p, q), (r, t) = ss[a][1:], ss[b][1:]
                if abs(p[ax] - q[ax]) < .01 and abs(r[ax] - t[ax]) < .01 and abs(p[ax] - r[ax]) < 3:
                    o = 1 - ax
                    if min(max(p[o], q[o]), max(r[o], t[o])) - max(min(p[o], q[o]), min(r[o], t[o])) > 1:
                        n += 1
    return n


def boxes_apart(page):
    bs = list(page.boxes.values())
    return all(a["x"] + a["w"] <= b["x"] + .1 or b["x"] + b["w"] <= a["x"] + .1 or a["y"] + a["h"] <= b["y"] + .1 or b["y"] + b["h"] <= a["y"] + .1
               for i, a in enumerate(bs) for b in bs[:i])


def sound(page):
    assert through(page) == [] and overlaps(page) == 0 and boxes_apart(page)
    got = ER.measure(page)
    assert got["through"] == 0 and got["cross"] == crossings(page)      # 残った交わりは数を知らせる
    assert ER.print_pt(page) >= 8.0
    for b in page.boxes.values():
        assert b["x"] >= 0 and b["y"] >= 0 and b["x"] + b["w"] <= page.w and b["y"] + b["h"] <= page.h
    for ln in page.lines:
        assert all(0 <= x <= page.w and 0 <= y <= page.h for x, y in ln["pts"])
        if len(ln["pts"]) == 2:                                            # 端の記号どうしが重ならない長さ
            (a, b), (c, d) = ln["pts"]
            assert abs(a - c) + abs(b - d) >= 46


def whole(m, physical):
    """全部の主題領域の頁。領域ごとに、図の線 = その領域に触れる関連（どれも 1 度だけ）。"""
    out = []
    for aid, _ in m.data_areas():
        pages = ER.area_pages(m, aid, physical=physical)
        want = sorted(r.key for r in ER.area_relations(m, aid))
        assert sorted(ln["rel"].key for p in pages for ln in p.lines) == want
        mine = {e["id"] for e in m.entities if m.area_of(e)[0] == aid}
        inner = [i for p in pages for i, b in p.boxes.items() if b["inner"]]
        assert set(inner) == mine
        for p in pages:
            sound(p)
        out += pages
    return out


# ── 端の記号 ───────────────────────────────────────────────
def one(m):
    r, = ER.relations(m)
    return r


@pytest.mark.parametrize("kw,mult,line", [
    ({"required": True}, "0 以上　対　1", "破線（参照）"),
    ({}, "0 以上　対　0 か 1", "破線（参照）"),
    ({"unique": True}, "0 か 1　対　0 か 1", "破線（参照）"),
    ({"unique": True, "required": True}, "0 か 1　対　1", "破線（参照）"),
    ({"pk": True}, "0 以上　対　1", "実線（依存）"),
    ({"required": True, "at_least_one": "明細の無い伝票は作らない"}, "1 以上　対　1", "破線（参照）"),
    ({"required": True, "at_least_one": True}, "0 以上　対　1", "破線（参照）"),       # 根拠の文が無ければ「1 以上」にしない
])
def test_端の記号は_外部キーと必須と一意から決まる(kw, mult, line):
    r = one(model([ent(1), ent(2, fk(1, **kw))]))
    assert ER.mult(r) == mult and ER.line_word(r) == line


def test_主キーがその外部キーだけなら_子は_0_か_1():
    child = {"id": "EN-002", "name": "控え", "table": "copy", "attributes": [fk(1, pk=True)]}
    r = one(model([ent(1), child]))
    assert ER.mult(r) == "0 か 1　対　1" and r.solid


def test_複合の主キーを指す組は_1_本の線():
    head = {"id": "EN-001", "name": "明細", "table": "detail", "attributes": [
        {"name": "伝票番号", "column": "slip_no", "type": "string(9)", "pk": True}, {"name": "行番号", "column": "line_no", "type": "integer", "pk": True}]}
    pair = [{"name": "元の伝票", "column": "src_no", "type": "string(9)", "fk": "EN-001.slip_no", "required": True},
            {"name": "元の行", "column": "src_line", "type": "integer", "fk": "EN-001.line_no", "required": True}]
    r = one(model([head, ent(2, *pair)]))
    assert [a["name"] for a in r.attrs] == ["元の伝票", "元の行"] and ER.mult(r) == "0 以上　対　1" and not r.solid
    r = one(model([head, {"id": "EN-002", "name": "控え", "table": "copy", "attributes": [dict(a, pk=True) for a in pair]}]))
    assert ER.mult(r) == "0 か 1　対　1" and r.solid


def test_一意の外部キーは一覧の多重度でも_多_と書かない():
    m = model([ent(1), ent(2, fk(1, unique=True, required=True))])
    assert m.multiplicity(m.entities[1], m.entities[1]["attributes"][1]) == ("0 か 1", "1")
    _, rows, note = DB.view_rows(m, "relations")
    assert rows[0][3] == "0 か 1　対　1" and rows[0][6] == "破線（参照）" and "0..1" not in note


def test_記号の部品は端の値と同じ():
    m = model([ent(1), ent(2, fk(1, required=True)), ent(3, fk(1, unique=True)), ent(4, fk(1, pk=True, at_least_one="必ず作る"))])
    page, = ER.area_pages(m, "DA-01", physical=False)
    for ln in page.lines:
        r = ln["rel"]
        assert ln["marks"] == (ER.MARKS[r.child_end], ER.MARKS[r.parent_end])
    assert ER.MARKS == {(1, "1"): "bar bar", (0, "1"): "bar circle", (1, "n"): "foot bar", (0, "n"): "foot circle",
                        (None, "1"): "bar", (None, "n"): "foot", (None, "?"): "unknown"}


# ── 描いた図形から読み戻す（道具の marks を見ない） ─────────────
SHAPE = {(1, "1"): "棒棒", (0, "1"): "棒○", (1, "n"): "足棒", (0, "n"): "足○", (None, "1"): "棒", (None, "n"): "足", (None, "?"): "?"}


def drawn_end(page, p, d):
    """箱の辺の点 p から外の向き d に描いてある記号を、箱に近い順に読む。"""
    (x, y), (dx, dy) = p, d
    at = lambda q: ((q[0] - x) * dx + (q[1] - y) * dy, (q[0] - x) * -dy + (q[1] - y) * dx)   # noqa: E731  (外への距離, 横へのずれ)
    got = []
    for o in page.ops:
        if o[0] == "circle":
            k, s = at((o[1], o[2]))
            if 0 < k < 27 and abs(s) < 1:
                got.append((k, "○"))
        elif o[0] == "text" and o[3] == "?":
            k, s = at((o[1], o[2] - 5))
            if 0 < k < 27 and abs(s) < 1:
                got.append((k, "?"))
        elif o[0] == "line" and len(o[1]) == 2:
            (k1, s1), (k2, s2) = at(o[1][0]), at(o[1][1])
            if abs(k1 - k2) < .01 and 0 < k1 < 27 and sorted((round(s1), round(s2))) == [-7, 7]:
                got.append((k1, "棒"))
            elif round(max(k1, k2)) == 14 and abs(min(k1, k2)) < .01 and sorted((round(abs(s1)), round(abs(s2)))) == [0, 7]:
                got.append((0, "足" if min(s1, s2) < -1 else ""))              # 足は 2 本の斜めの線。片方だけ数える
    return "".join(w for _, w in sorted(got))


def outward(p, q):
    n = max(abs(q[0] - p[0]), abs(q[1] - p[1]))
    return ((q[0] - p[0]) / n, (q[1] - p[1]) / n)


def assert_drawn(page):
    """どの線も、描いた記号・線種が、その関連の端と依存の値に合う。凡例の記号と字の組も合う。"""
    for ln in page.lines:
        r, pts = ln["rel"], ln["pts"]
        body = [o for o in page.ops if o[0] == "line" and o[1] == tuple(pts)]
        assert [o[3] for o in body] == [not r.solid], (r.key, "線種")
        assert drawn_end(page, pts[0], outward(pts[0], pts[1])) == SHAPE[r.child_end], (r.key, "子の端")
        assert drawn_end(page, pts[-1], outward(pts[-1], pts[-2])) == SHAPE[r.parent_end], (r.key, "親の端")
    words = {"1": "棒", "多": "足", "未定": "?"} if page.kind == "concept" else {"1（必ずある）": "棒棒", "0 か 1": "棒○", "1 以上": "足棒", "0 以上": "足○"}
    legend = {o[3]: drawn_end(page, (o[1] - 15, o[2] - 5), (-1, 0)) for o in page.ops if o[0] == "text" and o[3] in words}
    if page.kind == "concept" and not any((None, "?") in (ln["rel"].child_end, ln["rel"].parent_end) for ln in page.lines):
        words.pop("未定")
    assert legend == words
    if page.kind != "concept":
        for head, dash in (("実線:", False), ("破線:", True)):
            x, y = next((o[1], o[2]) for o in page.ops if o[0] == "text" and o[3].startswith(head))
            assert [o[3] for o in page.ops if o[0] == "line" and o[1] == ((x - 52, y - 5), (x - 8, y - 5))] == [dash], head


def test_描いた記号と線種と凡例は_どの線でも原本の値に合う():
    m = many(52)
    for k, e in enumerate(m.entities):                                      # 端の 4 種と実線・破線を全部混ぜる
        for a in e["attributes"]:
            if a.get("fk"):
                a.update({"unique": True} if k % 5 == 1 else {"at_least_one": "必ず作る"} if k % 5 == 2 else {"pk": True} if k % 5 == 3 else {})
    seen = {x for r in ER.relations(m) for x in (r.child_end, r.parent_end)} | {r.solid for r in ER.relations(m)}
    assert seen == {(0, "1"), (1, "1"), (0, "n"), (1, "n"), True, False}
    pages = [p for a, _ in m.data_areas() for ph in (True, False) for p in ER.area_pages(m, a, physical=ph)]
    for p in pages + [p for e in m.entities for p in ER.star_pages(m, e["id"])]:
        assert_drawn(p)


def concept(*cards):
    """1 つの主題領域に、多重度 cards の関連を 1 本ずつ。"""
    items = [{"id": "CE-001", "name": "受注", "area": "DA-01", "relations": [{"to": f"CE-{k:03d}", "card": c, "what": "相手"} for k, c in enumerate(cards, 2)]}]
    return DM.model({"data-model": {"areas": [{"id": "DA-01", "name": "受注", "kind": "マスタ"}],
                                    "items": items + [{"id": f"CE-{k:03d}", "name": f"相手{k}", "area": "DA-01"} for k, _ in enumerate(cards, 2)]}})


@pytest.mark.parametrize("cards,n", [(["1対1", "1対多", "多対1", "多対多"], 0), (["", "1対多"], 1), (["N:1", None, "1 対 多"], 2)])
def test_概念の端は_決まっていない多重度を_1_と描かず_図と表で同じ言い方にする(cards, n):
    dm = concept(*cards)
    page, = ER.concept_pages(dm, "DA-01")
    assert_drawn(page)
    flat = lambda t: t.replace("\u3000", "").replace(" ", "")   # noqa: E731
    drawn = {}
    for ln in page.lines:
        r = ln["rel"]
        drawn[r.key] = flat(ER.mult(r, turn=r.child != r.key.split(">")[0]))
    _, rows, note = DM.view_rows(dm, "dm_relations")
    assert [drawn[f"{r[5]}>{r[6]}#{k}"] for k, r in enumerate(rows)] == [flat(r[1]) for r in rows]
    assert sum("?対?" == flat(r[1]) for r in rows) == n
    said = "".join(page.texts())
    assert (f"多重度が決まっていない線が {n} 本ある" in said) == bool(n) and (f"多重度が決まっていない関連は {n} 件" in note) == bool(n)


def test_残った交わりは_数を書いて知らせ_置き場所の案内は効く図にだけ付ける():
    m = model([ent(i) for i in (1, 2, 3)] + [ent(i, fk(1), fk(2), fk(3)) for i in (4, 5, 6)])      # どう並べても交わる形（3 対 3 の全部）
    page, = ER.area_pages(m, "DA-01", physical=True)
    n = crossings(page)
    assert n and any(f"線の交わりが {n} か所" in w and "置き場所の欄" in w for w in ER.warnings_of(page, "図"))
    m = model([ent(1), ent(2, *[fk(1, name=f"相手{k}", column=f"c{k}") for k in range(20)])])
    got = [(crossings(p), ER.warnings_of(p, "図")) for p in ER.star_pages(m, "EN-001")]
    assert any(c for c, _ in got)
    for c, ws in got:
        assert any(f"線の交わりが {c} か所" in w for w in ws) == bool(c) and not any("置き場所" in w for w in ws)


def test_相手の定義が無い外部キーも_関連の一覧には残す():
    m = model([ent(1), ent(2, fk(1, required=True), fk(9, name="消えた相手", required=True)), ent(3, fk(2))])
    _, rows, note = DB.view_rows(m, "relations")
    assert [(r[0], r[1], r[2], r[4]) for r in rows] == [("1", "台帳2", "台帳1", "台帳1"), ("2", "台帳2", "EN-009（定義なし）", "消えた相手"), ("3", "台帳3", "台帳2", "台帳2")]
    assert rows[1][3] == "0 以上　対　1" and rows[1][5] == "○" and "（定義なし）" in note and "図には描いていない" in note
    assert "定義なし" not in DB.view_rows(model([ent(1), ent(2, fk(1))]), "relations")[2]


# ── 大きさ・線の型 ─────────────────────────────────────────
@pytest.mark.parametrize("n", [1, 10, 52])
@pytest.mark.parametrize("physical", [False, True])
def test_テーブルの数を変えても_線の数と箱の横切りと字の大きさが合う(n, physical):
    pages = whole(many(n), physical)
    assert pages and (n > 1 or len(pages[0].boxes) == 1)


def test_テーブル_150_個でも頁を分けて描ける():
    m = many(150)
    assert len(m.data_areas()) == 10
    pages = whole(m, True)
    assert len(pages) >= 10


def test_線が_0_本でも箱を並べ_枠の外に出さない():
    m = model([ent(i, plain(1)) for i in range(1, 8)])
    pages = whole(m, True)
    assert sum(len(p.lines) for p in pages) == 0 and sum(len(p.boxes) for p in pages) == 7


def test_自分を指す線を落とさない():
    m = model([ent(1, fk(1, name="元の台帳", column="src_no")), ent(2, fk(1, required=True))])
    for physical in (False, True):
        page, = whole(m, physical)
        ln = next(x for x in page.lines if x["rel"].child == x["rel"].parent)
        assert ln["pts"][0] != ln["pts"][-1]
        assert "元の台帳" in [t for t in page.texts()]
    star, = ER.star_pages(m, "EN-001")
    assert len(star.lines) == 2


def test_同じ_2_つの間の線は_本ごとに外部キーの名前を書く():
    m = model([ent(1, name="利用者"), ent(2, fk(1, name="受付した人", column="a", required=True), fk(1, name="承認した人", column="b"),
                                         fk(1, name="打ち切った人", column="c"), name="伝票")])
    for physical in (False, True):
        page, = whole(m, physical)
        assert len(page.lines) == 3 and crossings(page) == 0
        assert {ln["label"] for ln in page.lines} == {"受付した人", "承認した人", "打ち切った人"}


def test_多くの表から指される表は頁を分けても線を落とさない():
    ents = [ent(1)] + [ent(i, plain(1), fk(1, required=True)) for i in range(2, 72)]
    m = model(ents, {"DA-01": [1], "DA-02": list(range(2, 72))})
    pages = [p for p in ER.area_pages(m, "DA-01", physical=True)]
    assert sum(len(p.lines) for p in pages) == 70 and len(pages) >= 2
    for p in pages:
        sound(p)
        assert crossings(p) == 0
    star = ER.star_pages(m, "EN-001")
    assert sum(len(p.lines) for p in star) == 70
    for p in star:
        sound(p)
        assert crossings(p) == 0


def test_列が_60_個の表と長い名前でも_8pt_を割らず_字を切らない():
    long = "とても長い論理名のついた請求先ごとの締めの単位の区分の台帳"
    big = ent(1, *[plain(i) for i in range(1, 58)], fk(2, name=long, column="a_very_long_physical_column_name_for_the_closing_unit_of_billing"), name=long)
    big["table"] = "a_very_long_physical_table_name_for_the_closing_unit_of_billing"
    m = model([big, ent(2, fk(1))])
    for page in whole(m, True) + ER.star_pages(m, "EN-001"):
        sound(page)
        tx = "".join(page.texts())
        assert long in tx and "a_very_long_physical_column_name" in tx and "…" not in tx and "item_57" in tx


def test_定義書の図は_相手だけを左右に分け_交わらない():
    # 参照する列が飛び飛びに並び、同じ相手が左右の両方に出る形
    ents = [ent(1), ent(2), ent(3, fk(1, name="甲", column="a"), plain(1), fk(2, name="乙", column="b"), fk(1, name="丙", column="c"), fk(3, name="元", column="d")),
            ent(4, fk(3, required=True)), ent(5, fk(3), fk(3, name="前の台帳", column="prev")), ent(6)]
    ents[0]["attributes"].append(fk(3, name="代表", column="rep"))
    m = model(ents)
    page, = ER.star_pages(m, "EN-003")
    assert len(page.lines) == len(ER.star_relations(m, "EN-003")) == 8
    sound(page)
    assert crossings(page) == 0
    assert not any("台帳6" in t for t in page.texts())
    alone, = ER.star_pages(m, "EN-006")
    assert alone.lines == [] and len(alone.boxes) == 1


# ── 置き場所の欄 ───────────────────────────────────────────
def test_置き場所の欄があればその列と段に並べ_無ければ自動で並べる():
    ents = [ent(1), ent(2, fk(1)), ent(3, fk(2)), ent(4, fk(1))]
    lay = {"er_layout": [{"area": "DA-01", "columns": [["EN-003", "EN-004"], ["EN-001", "EN-002"]]}]}
    for physical in (False, True):
        page, = ER.area_pages(model([dict(e) for e in ents], crud=lay), "DA-01", physical=physical)
        b = page.boxes
        assert b["EN-003"]["x"] == b["EN-004"]["x"] < b["EN-001"]["x"] == b["EN-002"]["x"]
        assert b["EN-003"]["y"] < b["EN-004"]["y"] and b["EN-001"]["y"] < b["EN-002"]["y"]
        sound(page)
    sound(ER.area_pages(model(ents), "DA-01", physical=True)[0])


def test_置き場所の欄に無い箱と_知らない_ID_があっても描ける():
    ents = [ent(1), ent(2, fk(1)), ent(3, fk(2))]
    m = model(ents, crud={"er_layout": [{"area": "DA-01", "columns": [["EN-003", "EN-999"]]}, {"area": "DA-77", "columns": [["EN-001"]]}]})
    whole(m, True)
    assert any("EN-999" in x for x in ER.layout_errors(m)) and any("DA-77" in x for x in ER.layout_errors(m))


def _order(page, ids):
    return sorted(ids, key=lambda i: (page.boxes[i]["x"], page.boxes[i]["y"]))


def test_3_つの段で箱の並びが同じ():
    ents = [ent(1), ent(2, fk(1, required=True)), ent(3, fk(2)), ent(4, fk(2)), ent(5, fk(4))]
    m = model(ents)
    dm = m.y["req:data-model"]
    dm["areas"][0]["er_columns"] = [["CE-001"], ["CE-003", "CE-002"], ["CE-005", "CE-004"]]
    for c, to in (("002", "001"), ("003", "002"), ("004", "002"), ("005", "004")):
        next(x for x in dm["items"] if x["id"] == "CE-" + c)["relations"] = [{"to": "CE-" + to, "card": "多対1"}]
    m.index()
    con, = ER.concept_pages(DM.model({"data-model": dm}), "DA-01")
    want = ["001", "003", "002", "005", "004"]
    assert _order(con, list(con.boxes)) == ["CE-" + x for x in want]
    for physical in (False, True):
        page, = ER.area_pages(m, "DA-01", physical=physical)
        assert _order(page, list(page.boxes)) == ["EN-" + x for x in want]


# ── 概念 ───────────────────────────────────────────────────
def test_概念の図は名前と_1_と多だけで_自分を指す線も描く():
    dm = {"areas": [{"id": "DA-01", "name": "取引先"}, {"id": "DA-02", "name": "受注"}],
          "items": [{"id": "CE-001", "name": "医療機関", "area": "DA-01"},
                    {"id": "CE-002", "name": "受注", "area": "DA-02", "relations": [{"to": "CE-001", "card": "多対1"}, {"to": "CE-003", "card": "1対多"}, {"to": "CE-002", "card": "1対多", "what": "元の受注"}]},
                    {"id": "CE-003", "name": "受注明細", "area": "DA-02"}]}
    page, = ER.concept_pages(DM.model({"data-model": dm}), "DA-02")
    sound(page)
    assert len(page.lines) == 3 and {x for ln in page.lines for x in ln["marks"]} == {"bar", "foot"}
    assert all(ln["rel"].solid for ln in page.lines)
    tx = page.texts()
    assert "受注明細" in tx and "取引先" in tx and "1" in tx and "多" in tx and "0 以上" not in tx


# ── HTML ───────────────────────────────────────────────────
def test_HTML_の図は主題領域ごとで_物理は論理名と物理名と型を並べ_矢じりと破線の箱が無い():
    m = model([ent(1, plain(1)), ent(2, plain(2), fk(1, required=True)), ent(3, fk(2))], {"DA-01": [1], "DA-02": [2, 3]})
    d = {"_design": m}
    assert DF.er_targets("er", d) == ["DA-01", "DA-02"] == DF.er_targets("er_physical", d)
    phy = dg.render_figure("er_physical", d, doc_id="T", of="DA-02")
    _check_fig(phy)
    assert 'id="fig-er-physical-DA-02"' in phy and "marker-end" not in phy
    assert not re.search(r"<rect[^>]*stroke-dasharray", phy)
    texts = [t for t in re.findall(r"<text[^>]*>([^<]*)</text>", phy)]
    for w in ("台帳2", "ledger_2", "PK", "FK", "項目2", "item_2", "numeric(12,2)", "varchar(20)", "台帳1（領域01）", "ledger_1", "0 か 1", "0 以上", "1（必ずある）"):
        assert w in texts, w
    logi = dg.render_figure("er", d, doc_id="T", of="DA-02")
    texts = re.findall(r"<text[^>]*>([^<]*)</text>", logi)
    assert "ほか 1 項目" in texts and "ledger_2" not in texts and "varchar(20)" not in texts and 'id="fig-er-DA-02"' in logi


def test_PNG_の大きさは字体が無くても決まる(monkeypatch):
    import doc_map
    m = model([ent(1, plain(1)), ent(2, fk(1))])
    page, = ER.area_pages(m, "DA-01", physical=True)
    size = ER.png_size(page)
    data = ER.png(page)
    if data:
        import io
        from PIL import Image
        assert Image.open(io.BytesIO(data)).size == size
    monkeypatch.setattr(doc_map, "_font_file", lambda *a, **k: None)
    assert ER.png(page) is None and ER.png_size(page) == size


def test_注の折り返しで_閉じ括弧や句読点を行の頭に置かない():
    t = "右の線は、どれも請求書番号（invoice_no）を参照する。必ず 1 件以上と決めた線だけ、○ を付けない。"
    for w in range(60, 700, 7):
        lines = ER.note_lines(t, w)
        assert "".join(lines) == t
        assert all(x[0] not in "）」、。・ー" and x[-1] not in "（「" for x in lines[1:]) and lines[0][-1] not in "（「"
        assert all(ER.tw(x.rstrip(), ER.SMALL) <= w for x in lines)   # 行の終わりの空白は見えない


def struck(page):
    """名札（外部キーの役割の名前）の字の上を、別の線の横の線が通る所。"""
    bad = []
    names = {x for ln in page.lines for x in ln["lab"]}
    for o in page.ops:
        if o[0] != "text" or o[3] not in names or o[4] != ER.SMALL:
            continue
        x, y, w = o[1], o[2], ER.tw(o[3], o[4])
        a = x - w if o[6][1] == "end" else x
        for _, (x1, y1), (x2, y2) in segs(page):                            # 自分の線は字の 5px 下にあるので当たらない
            if y1 == y2 and min(x1, x2) < a + w and max(x1, x2) > a and y - 12 < y1 < y + 2:
                bad.append((o[3], round(y1 - y)))
    return bad


@pytest.mark.parametrize("head,detail", [(a, b) for a in range(2, 16, 3) for b in range(1, 16, 3)])
def test_名札の字を_隣の線が消さない(head, detail):
    """同じ相手へ役割の違う線が 3 本出るとき、口の高さをずらしても、名札の高さの分は空ける。"""
    m = model([ent(1, *[plain(k, True) for k in range(head)], fk(3, "受付者", "a_by", required=True), fk(3, "与信承認者", "b_by"), name="受注ヘッダ"),
               ent(2, *[plain(k, True) for k in range(detail)], fk(1, required=True), fk(3, "打ち切り者", "c_by"), name="受注明細"),
               ent(3, name="利用者"), ent(4, fk(1), name="出荷指示")],
              crud={"er_layout": [{"area": "DA-01", "columns": [["EN-001", "EN-002"], ["EN-004", "EN-003"]]}]})
    for physical in (True, False):
        for p in ER.area_pages(m, "DA-01", physical=physical):
            assert struck(p) == []


def test_大きな案件でも_名札の字を隣の線が消さない():
    m = many(150)
    assert [(a, p.no, struck(p)) for a, _ in m.data_areas() for p in ER.area_pages(m, a, physical=True) if struck(p)] == []


def test_テーブル一覧の注は_図の枚数を_1_枚と言い切らない():
    note = DB.view_rows(many(10), "tables")[2]
    assert "1 枚" not in note and "物理 ER 図も主題領域ごと（1 頁に入りきらないときは頁を分ける）" in note


def test_画像の色は体裁の色と字の縁の中間色だけで_体裁の色はそのまま出る():
    """色は決まった表から引く（画像ごとに色を選び直さない。速く、同じ図なら同じ画像になる）。"""
    import io

    from PIL import Image

    import doc_style as ST
    page = ER.area_pages(many(10), "DA-01", physical=True)[0]
    data = ER.png(page)
    if data is None:
        pytest.skip("日本語の字体が無い")
    im = Image.open(io.BytesIO(data))
    assert im.mode == "P" and im.size == ER.png_size(page)
    used = {c for _, c in im.convert("RGB").getcolors(1 << 20)}
    table = [tuple(c) for c in ER.colors()]
    assert used <= set(table) and len(table) <= 64
    rgb = lambda k: tuple(int(ST.hex(k).lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))   # noqa: E731
    assert {rgb(k) for k in ("ink", "indigo", "indigo_light", "gray", "white")} <= used


# ── 画像（Excel）と SVG（HTML）に出た印。描く物の一覧（page.ops）の先を見る ──
@pytest.fixture
def any_font(monkeypatch):
    """線と記号の画素は字体に依らない。日本語の字体の無い環境（CI）でも png() を描けるように、Pillow が持つ字体に差し替える。"""
    from PIL import ImageFont

    import doc_map
    monkeypatch.setattr(doc_map, "_font_file", lambda *a, **k: ("builtin", 0))
    monkeypatch.setattr(ER, "_font", lambda path, index, px: ImageFont.load_default(px))
    monkeypatch.setattr(ER, "_bold", lambda fam: None)


def mixed_pages():
    """端の 4 種・実線と破線・概念の「?」を全部含む図（論理・物理・定義書・概念）。"""
    m = model([ent(1), ent(2, fk(1, required=True)), ent(3, fk(1, unique=True)), ent(4, fk(1, pk=True, at_least_one="必ず作る")),
               ent(5, fk(2), fk(3, required=True, at_least_one="必ず作る"))])
    pages = [p for physical in (False, True) for p in ER.area_pages(m, "DA-01", physical=physical)]
    return pages + ER.star_pages(m, "EN-001") + ER.concept_pages(concept("1対多", ""), "DA-01")


def circle_ends(page):
    """原本の値から数えた ○ の数（下限 0 の端の数 + 凡例の「0 か 1」「0 以上」）。"""
    n = sum((ln["rel"].child_end[0] == 0) + (ln["rel"].parent_end[0] == 0) for ln in page.lines)
    return n + (0 if page.kind == "concept" else 2)


def test_画像は_丸の輪と_破線の切れ目と_切れ目の無い実線と_未定の字を描く(any_font):
    import io

    from PIL import Image
    z, seen = ER.ZOOM, {"circle": 0, "dash": 0, "solid": 0, "?": 0}
    for page in mixed_pages():
        im = Image.open(io.BytesIO(ER.png(page))).convert("RGB")
        px = lambda x, y: sum(im.getpixel((min(int(x), im.width - 1), min(int(y), im.height - 1))))   # noqa: E731
        circles = [o for o in page.ops if o[0] == "circle"]
        assert len(circles) == circle_ends(page)
        for _, x, y, r, _sw in circles:
            ring = [px(x * z + dx * (r * z - 1), y * z + dy * (r * z - 1)) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))]
            assert max(ring) < 300 and px(x * z, y * z) > 700, (page.kind, x, y, ring)        # 輪は墨、中は白
            seen["circle"] += 1
        lines = [o for o in page.ops if o[0] == "line" and o[4] == ER.INK]
        for o in lines:
            _, pts, _sw, dash, _ = o
            got = []
            for a, b in zip(pts, pts[1:]):
                n = abs(b[0] - a[0]) + abs(b[1] - a[1])
                if not (abs(a[0] - b[0]) < .01 or abs(a[1] - b[1]) < .01):
                    continue                                                                  # 足の斜めの線は見ない
                for k in range(1, int(n)):
                    x, y = a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n
                    if any(abs(x - c[1]) <= c[3] + 1 and abs(y - c[2]) <= c[3] + 1 for c in circles):
                        continue
                    if any(t[0] == "text" and t[3] == "?" and abs(x - t[1]) <= 8 and abs(y - t[2] + 5) <= 11 for t in page.ops):
                        continue                                                              # 「?」は線を切って置く
                    if dash and any(not q[3] and _on(q[1], x, y) for q in lines):
                        continue                                                              # 端の記号の所は実線を重ねる
                    got.append(px(x * z, y * z) > 600)                                        # True = 切れ目（白い）
            if len(got) < 20:
                continue
            gaps = sum(got) / len(got)
            assert (gaps > .25) if dash else (gaps < .05), (page.kind, pts, dash, gaps)
            seen["dash" if dash else "solid"] += 1
        for o in page.ops:
            if o[0] == "text" and o[3] == "?":
                box = im.crop((int((o[1] - 6) * z), int((o[2] - 14) * z), int((o[1] + 6) * z), int((o[2] + 2) * z)))
                assert min(sum(c) for _, c in box.getcolors(1 << 16)) < 300, (page.kind, "?")
                seen["?"] += 1
    assert all(seen.values()), seen


def _on(pts, x, y):
    return any(min(a[0], b[0]) - 1 <= x <= max(a[0], b[0]) + 1 and min(a[1], b[1]) - 1 <= y <= max(a[1], b[1]) + 1 for a, b in zip(pts, pts[1:]))


def test_SVG_は_丸と線と箱と字を_描く物の一覧の数だけ出す():
    for page in mixed_pages():
        body = ER.svg(page)[0]
        for tag, kind in (("<circle ", "circle"), ("<polyline ", "line"), ("<rect ", "rect"), ("<text ", "text")):
            assert body.count(tag) == sum(o[0] == kind for o in page.ops), (page.kind, kind)
        assert body.count("<circle ") == circle_ends(page)
        dashed = sum(o[0] == "line" and o[3] for o in page.ops)
        assert body.count("stroke-dasharray") == dashed and (dashed > 0) == (page.kind != "concept")
        at = sorted((float(a), float(b)) for a, b in re.findall(r'<circle cx="([\d.]+)" cy="([\d.]+)"', body))
        assert at == sorted((round(o[1], 1), round(o[2], 1)) for o in page.ops if o[0] == "circle")


@pytest.mark.parametrize("columns", [["EN-001", "EN-002"], "EN-001", [["EN-001"], "EN-002"], [[["EN-001"]]]])
def test_形の違う置き場所の欄は_黙って読み替えず知らせる(columns):
    m = model([ent(1), ent(2, fk(1))], crud={"er_layout": [{"area": "DA-01", "columns": columns}]})
    assert [w for w in ER.layout_errors(m) if "DA-01" in w and "の形でない" in w]


def test_置き場所の欄に_図に出ないほかの主題領域のエンティティを書いたら知らせる():
    m = model([ent(1), ent(2, fk(1)), ent(3), ent(4)], areas={"DA-01": [1], "DA-02": [2, 3, 4]},
              crud={"er_layout": [{"area": "DA-01", "columns": [["EN-001", "EN-002"], ["EN-003"]]}]})
    got = ER.layout_errors(m)
    assert len(got) == 1 and "EN-003" in got[0] and "図に出ない" in got[0]                 # EN-002 は線の相手なので言わない


@pytest.mark.parametrize("kind", ["concept", "logical", "physical"])
def test_凡例の注は語の途中で折らず_字も落とさない(kind):
    """注は幅に合わせて折る。「決め／る」のように語の途中で折らない。HTML にも同じ文が出るので、シートとは言わない。"""
    folded = 0
    for w in range(420, 1500, 35):
        pen = ER._Pen()
        ER._legend(pen, 0.0, float(w), kind, "", "", ER.NOTES[kind])
        rows = [o[3] for o in pen.ops if o[0] == "text"]
        for note in ER.NOTES[kind]:
            i = next(k for k, t in enumerate(rows) if note.startswith(t) and t)
            got = []
            while "".join(got).replace(" ", "") != note.replace(" ", ""):
                got.append(rows[i + len(got)])
            assert all(ER.tw(t, ER.SMALL) <= w - 14 - 60 for t in got), (w, got)
            assert not [x for x in LB.judge(got, "note", text=note) if x[0] in ("P6", "P7", "P8")], (w, got)
            folded += len(got) > 1
    assert folded
    assert not [n for n in ER.NOTES[kind] if "シート" in n]

