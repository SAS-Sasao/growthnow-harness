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
                        (None, "1"): "bar", (None, "n"): "foot"}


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
        lines = ER.wrap(t, w, names=False)
        assert "".join(lines) == t
        assert all(x[0] not in "）」、。・ー" and x[-1] not in "（「" for x in lines[1:]) and lines[0][-1] not in "（「"
        assert all(ER.tw(x) <= w for x in lines)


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
