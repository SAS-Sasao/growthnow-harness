"""プログラム一覧の図（全体の関連図・業務機能ごとの関連図）の試験。機械で作った構成の総当たりで、どの案件でも図が描けることを見る。

図の約束: 線が箱と字を横切らない。字が箱から出ない。表にある線は、図の中・図の外のまとめ・畳んだ物・注のどれかに 1 回だけ出る。
1 枚に入らない業務機能は、分けて全部を出す（入らないと止めない）。同じ構成なら同じ図になる。
"""
from __future__ import annotations

import collections
import random
import time
import types

import doc_map
import pytest
import program_graph
import program_overview
import program_scan

pytestmark = pytest.mark.skipif(not doc_map._font_file("BIZ UDPGothic"), reason="和文の字体が無い")
SECONDS = 60                                         # 1 つの構成の上限（混んだ PC でも終わる長さ）
LAYERS = ("画面", "外とのつなぎ", "処理の流れ", "業務の中心", "土台", "そのほかの層")


def world(files: int = 20, areas: int = 3, modules: int = 6, layers: int = 4, uses: float = 1.5, calls: float = 0.2, tables: int = 5, seed: int = 0,
          name: str = "部品", figures: list | None = None, edges: list | None = None) -> dict:
    """measure の答えと同じ形の、作り物の案件。edges を渡すと、その読み込みだけにする。"""
    r = random.Random(seed)
    names = LAYERS[:layers]
    at = sorted(r.randrange(layers) for _ in range(modules))
    mods = [{"key": f"m{i}", "name": f"{name}{i}", "layer": names[x], "column": names[x], "md": None, "role": None} for i, x in enumerate(at)]
    for m, role in zip(mods, ("entry", "wiring", "store")):
        m["role"] = role
    plan = types.SimpleNamespace(layers=list(names), columns=list(names), modules=mods, figures=figures or [], short=lambda p: p)
    area = [{"id": f"a{i}", "name": f"業務{i}", "about": "試し", **({"common": True} if i == areas - 1 else {})} for i in range(areas)]
    rows = []
    for i in range(files):
        m = r.choice(mods)
        path = f"src/f{i % 7}/{m['key']}/{name}_{i}.{r.choice(('py', 'tsx'))}"
        rows.append({"path": path, "area": r.choice(area)["id"], "module": m["key"], "layer": m["layer"], "kind": "プログラム", "counted": r.random() > .05, "code": r.randrange(1, 900),
                     "uses": [], "calls": [], "reads": r.sample([f"t{x}" for x in range(tables)], min(tables, r.randrange(4))), "writes": [], "any_table": r.random() < .1,
                     "part": r.choice((None, None, None, None, "CSS", "型")), "desc": "何かをする部品。" * r.randrange(1, 9), "ids": [], "figure": None, "route": r.random() < .2, "unresolved": []})
    order = {m["key"]: i for i, m in enumerate(mods)}
    if edges is None:
        for a in rows:
            for b in r.sample(rows, min(files, int(r.expovariate(1 / uses)) if uses else 0)):
                if a is not b and (order[a["module"]] <= order[b["module"]] or r.random() < .1):
                    a["uses"] += [b["path"]] * r.randrange(1, 3)
            a["calls"] = [b["path"] for b in r.sample(rows, min(files, int(r.random() < calls))) if b is not a]
    for a, b in edges or []:
        rows[a]["uses"].append(rows[b]["path"])
    design = types.SimpleNamespace(modules={}, table_names={}, name=lambda x: "")
    m = {"plan": plan, "design": design, "areas": area, "modules": [x for x in mods if any(f["module"] == x["key"] for f in rows)], "rows": rows, "tests": {}}
    return {**m, **program_scan.relations(rows, plan, design)}


OVERVIEWS = [*(dict(files=40, areas=1 + s % 12, modules=1 + s % 30, layers=1 + s % 6, uses=.5 + s % 5, calls=.1 * (s % 4), seed=s) for s in range(120)),
             dict(files=60, areas=30, modules=30, layers=1, uses=3, seed=1), dict(files=60, areas=30, modules=30, layers=6, uses=3, seed=2),
             dict(files=1, areas=1, modules=1, layers=1, uses=0, seed=3), dict(files=30, modules=8, name="とても長い名前の部品" * 20, seed=4),
             dict(files=20, modules=20, layers=1, edges=[(i, i + 1) for i in range(19)], seed=5), dict(files=0, seed=6)]


@pytest.mark.parametrize("case", OVERVIEWS, ids=lambda c: f"{c.get('seed')}-{c.get('modules', 6)}-{c.get('layers', 4)}")
def test_全体の図は_どの構成でも描けて_線が箱と字を横切らず_全部の組が1回ずつ出る(case):
    m = world(**case)
    begin = time.monotonic()
    got = program_overview.overview(m, {a["id"] for a in m["areas"]})
    assert time.monotonic() - begin < SECONDS
    assert got.canvas.bad() == []
    assert set(got.placed) == {(e["a"], e["b"]) for e in m["edges"]}
    assert set(got.placed.values()) <= set(program_overview.PLACES)
    assert set(got.hot) == {a["id"] for a in m["areas"]}
    assert set(got.boxes) == {x["key"] for x in m["modules"]}
    names = {x["key"]: x["name"] for x in m["modules"]}
    for (a, b), how in got.placed.items():                                    # 線を引かなかった組は、注に名前が出る
        assert how != "注" or any(names[a][:20] in t and names[b][:20] in t for t in got.notes), (a, b)
    back = [e for e in m["edges"] if e["back"]]
    assert all(got.placed[e["a"], e["b"]] in ("赤い線", "注") for e in back)
    assert got.canvas.shapes == program_overview.overview(m, {a["id"] for a in m["areas"]}).canvas.shapes


GRAPHS = [*(dict(files=5 + s * 2, areas=1 + s % 4, modules=2 + s % 9, layers=1 + s % 5, uses=.5 + s % 4, calls=.1 * (s % 5), tables=s % 12, seed=s) for s in range(24)),
          dict(files=201, areas=1, modules=5, uses=0, edges=[(0, i) for i in range(1, 201)], tables=0, seed=90),          # 1 本が 200 本を呼ぶ
          dict(files=30, areas=1, modules=3, edges=[(i, (i + 1) % 30) for i in range(30)], seed=91),                          # 大きな輪
          dict(files=40, areas=2, modules=4, uses=0, calls=0, seed=92),                                                        # どこからも呼ばれない
          dict(files=2, areas=1, modules=1, tables=200, uses=1, seed=93), dict(files=12, areas=1, name="長い名前" * 50, seed=94),
          dict(files=50, areas=2, seed=95, figures=[{"id": "g", "area": "a0", "name": "業務0（全部）", "glob": "**"}])]


@pytest.mark.parametrize("case", GRAPHS, ids=lambda c: f"{c['seed']}-{c['files']}")
def test_業務機能ごとの図は_どの構成でも描けて_表の線が1回ずつ出る(case):
    m = world(**case)
    if case["seed"] == 93:
        m["rows"][0]["reads"] = [f"t{i}" for i in range(200)]
    for f in m["plan"].figures:
        for r in m["rows"]:
            r["figure"] = f["id"] if r["area"] == f["area"] and r["counted"] else None
    by = {r["path"]: r for r in m["rows"]}
    begin, seen = time.monotonic(), collections.Counter()
    for area in m["areas"]:
        figs = program_graph.figures(m, area["id"])
        mine = {r["path"] for r in m["rows"] if r["area"] == area["id"] and r["counted"]}
        cores = [p for g in figs for p in g.core]
        assert sorted(cores) == sorted(mine), "どのファイルも、図のどれか 1 枚の物になる"
        assert len({g.id for g in figs}) == len({g.name for g in figs}) == len(figs)
        for g in figs:
            assert g.canvas.bad() == [], g.name
            assert len(g.box) <= program_graph.MOST and g.canvas.h <= program_graph.HIGH
            want = collections.Counter((a, b, k) for a in g.core for k, to in (("読み込む", set(by[a]["uses"])), ("API を呼ぶ", set(by[a]["calls"]))) for b in to)
            inside = collections.Counter((a, b, k) for a, b, k, _ in g.lines)
            out = collections.Counter({x: n for x, n in inside.items() if x[0] not in g.core})
            assert inside - out + collections.Counter(g.outside) + collections.Counter(g.folded) == want, g.name
            boxes = set(g.box)
            every = {(a, b, k) for a in boxes for k, to in (("読み込む", by[a]["uses"]), ("API を呼ぶ", by[a]["calls"])) for b in to if b in boxes}
            assert set(inside) == every, "出ている箱どうしの線は、全部を描く"
            assert g.joined == {(a, b, k) for a, b, k, _ in g.lines} | {(p, None, "テーブル") for p in g.tables}, "決めた線が、本当に箱から出ている"
            seen["箱"] += len(g.box)
    assert time.monotonic() - begin < SECONDS * 2
    first = [g.canvas.shapes for g in program_graph.figures(m, "a0")]
    assert first == [g.canvas.shapes for g in program_graph.figures(m, "a0")]


def test_線が箱か字を横切る所と_箱から出た字を_見つける():
    """図の検査そのものの確かめ。"""
    c = program_graph.Canvas(300)
    c.rect(100, 10, 50, 40, key="箱")
    c.text(10, 30, "字", 10)
    c.line("線", (0, 30), (90, 30))
    assert [x[0] for x in c.bad()] == ["字"]
    c.line("線", (120, 0), (120, 60))
    c.text(105, 20, "箱より長い字" * 5, 10, room=40)
    assert sorted({x[0] for x in c.bad()}) == ["字", "字のはみ出し", "箱"]
    c = program_graph.Canvas(300)
    c.line("あ", (0, 10), (90, 10))
    c.line("い", (50, 10), (200, 10))
    assert [x[0] for x in c.bad()] == ["重なり"]


def test_図を絵にして_同じ絵になる(tmp_path):
    m = world(files=12, areas=1, seed=3)
    for n in ("a.png", "b.png"):
        program_graph.figures(m, "a0")[0].canvas.png(tmp_path / n)
    assert (tmp_path / "a.png").read_bytes() == (tmp_path / "b.png").read_bytes()
