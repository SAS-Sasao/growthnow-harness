"""data_model — データモデル（概念）（DOC-R04。オーナー指示 2026-12-20「ER や DDL に入る前の、機能全体を俯瞰で見るためのモデル図」）。

要件定義の段で、業務が扱うデータのまとまり（エンティティ）と、それどうしの関連を俯瞰する。属性は持たない（主な識別子だけ任意）。
基本設計のエンティティ一覧（DOC-D17。論理）と詳細設計の DDL の前の段である。原本は docs/01-requirements/03-system/data-model.yaml
（形は .claude/skills/req-docs/references/schemas.md「データモデル（概念）」）。

- 種類（types）: リソース・イベント・リファレンス・ルール の 4 つ。出典は下の TYPES の注記（リソースとイベントの 2 分は
  T 字形 ER 手法の解説、リファレンスは参照データの定義。ルールは汎用版が足した分け方で、出典は無い）
- 主題領域（areas）: データの大きなまとまり（自社組織・取引先・品目・受注 など）。区分はマスタかトランザクションか
- 関連（relations）: エンティティの側に {to, card, what}。card は「このエンティティ 対 相手」の多重度（1対1・1対多・多対1・多対多）
- 業務 × エンティティ（uses）: [{process: BP-NN, ops: CRUD の組}]。C を持つ業務が「作る業務」（持ち主の業務）
- 根拠の要件（br・fn）: どの業務要件・機能要件から起こしたか。機能要件 → エンティティの逆引きはこのモジュールが作る

図は 2 段（エンティティが数百でも読めるように）:
- data_areas: 主題領域の関係図（領域の箱と、領域をまたぐ関連の本数の線）
- data_area: 主題領域ごとの図（IE 記法。その領域のエンティティは色の付いた箱、関連の相手のうちほかの領域のものは白い箱。線の端の記号が 1・多。
  決まっていない多重度は「?」。1 頁に入らなければ頁を分ける。描くのは tools/er_diagram.py）
線は箱と箱の間の通り道だけを通し、箱を横切らない。
どちらの図も、同じ配置から HTML の SVG（テーマの色の変数）と Excel の画像（PNG。style.yaml の色）を描く（成果物の関連の図と同じ作り）。

使い方:
  model(data) -> dict                       （data は diagrams.load_data の形。data-model・business-requirements・functional-requirements）
  view_rows(m, view) / view_html(m, view)    （HTML と Excel の表。view: dm_areas・dm_entities・dm_relations・dm_crud）
  build_xlsx(data, d, path, rel, today, ver, map_model, project_name) -> list[str]
  checks(data) -> list[(重さ, 内容)]         （spec_check の DM1〜DM3 と同じ判定）
"""
from __future__ import annotations

import html
import io
import math
import pathlib
import re
import sys
import id_shapes

TYPES = {
    "リソース": "事業で使う人・物・場所・組織（例 医療機関・商品・倉庫）。出来事が起きるときに使われる側",
    "イベント": "業務の出来事（例 受注・出荷・請求）。いつ起きたかを持ち、リソースを指す",
    "リファレンス": "他のデータを区分けするための区分・コード（例 医療機器の分類・都道府県）",
    "ルール": "業務の決まりを値で持つもの（例 契約の単価・与信の限度）",
}
TYPE_SOURCES = [
    "リソースとイベントの 2 分: T 字形 ER 手法の解説（@IT「ゼロからのデータモデリング入門」第 8 回 3 頁。"
    "イベント系は業務処理そのもの、リソース系はイベントを行う際に使われるもの）",
    "リファレンス: 参照データの定義（Wikipedia「Reference data」。他のデータを分類・区分けするためのデータで、"
    "変わることが少ない。DAMA-DMBOK 第 2 版を出典に挙げている。原典は確かめていない）",
    "ルール: 独自に足した分け方（出典は無い）。単価や限度のように業務の決まりを値で持つものを、リソースと分けて見せるため",
]
AREA_KINDS = ("マスタ", "トランザクション")
CARDS = {"1対1": ("1", "1"), "1対多": ("1", "多"), "多対1": ("多", "1"), "多対多": ("多", "多")}
OPS = (("C", "作る"), ("R", "読む"), ("U", "更新"), ("D", "消す"))
CE_RE = re.compile(rf"^{id_shapes.FORMAT['CE']}$")
DA_RE = re.compile(rf"^{id_shapes.FORMAT['DA']}$")
DOC_ID = "DOC-R04"


# ---------------------------------------------------------------- 原本
def _s(v) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def _list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _live(rows) -> list[dict]:
    return [r for r in rows or [] if isinstance(r, dict) and _s(r.get("status")) != "削除"]


def _ops(v) -> str:
    """CRUD の組を C・R・U・D の順にそろえる（知らない字は落とす）。"""
    t = _s(v).upper()
    return "".join(c for c, _ in OPS if c in t)


def columns_shaped(v) -> bool:
    """図の置き場所の欄の形（列の並び。列は ID の並び）か。書いていないのもよい。"""
    return v is None or (isinstance(v, list) and all(isinstance(c, list) and not any(isinstance(i, (list, dict)) for i in c) for c in v))


def mate_name(to: str) -> str:
    """相手のエンティティの定義が無い関連の、相手の欄の言い方。"""
    return f"{to}（定義なし）" if to else "（相手が空）"


def model(data: dict) -> dict:
    """data-model の原本を、図と表で使う形にする。業務・機能要件・業務要件の名前も引いておく。"""
    dm = data.get("data-model") if isinstance(data.get("data-model"), dict) else {}
    br = data.get("business-requirements") if isinstance(data.get("business-requirements"), dict) else {}
    fr = data.get("functional-requirements") if isinstance(data.get("functional-requirements"), dict) else {}
    areas = []
    for a in _live(dm.get("areas")):
        aid = _s(a.get("id"))
        if aid:
            areas.append({"id": aid, "name": _s(a.get("name")) or aid, "kind": _s(a.get("kind")), "summary": _s(a.get("summary")), "ents": [],
                          "er_columns": [[_s(i) for i in _list(c) if _s(i)] for c in _list(a.get("er_columns"))],
                          "er_shaped": columns_shaped(a.get("er_columns"))})
    area_of = {a["id"]: a for a in areas}
    ents: dict[str, dict] = {}
    for e in _live(dm.get("items")):
        eid = _s(e.get("id"))
        if not eid or eid in ents:
            continue
        uses = []
        for u in _list(e.get("uses")):
            if isinstance(u, dict) and _s(u.get("process")):
                uses.append((_s(u.get("process")), _ops(u.get("ops"))))
        rels = []
        for r in _list(e.get("relations")):
            if isinstance(r, dict):
                rels.append({"to": _s(r.get("to")), "card": _s(r.get("card")), "what": _s(r.get("what"))})
        ents[eid] = {"id": eid, "name": _s(e.get("name")) or eid, "label": _s(e.get("label")) or _s(e.get("name")) or eid,
                     "type": _s(e.get("type")), "area": _s(e.get("area")), "key": _s(e.get("key")), "summary": _s(e.get("summary")),
                     "br": [_s(x) for x in _list(e.get("br")) if _s(x)], "fn": [_s(x) for x in _list(e.get("fn")) if _s(x)],
                     "uses": uses, "relations": rels}
        if ents[eid]["area"] in area_of:
            area_of[ents[eid]["area"]]["ents"].append(eid)
    written = [{"a": e["id"], "b": r["to"], "card": r["card"], "what": r["what"]} for e in ents.values() for r in e["relations"]]
    rels = [r for r in written if r["b"] in ents]      # 図に描ける関連。相手の定義が無い関連は lost（関連の一覧に行を残す）
    lost = [r for r in written if r["b"] not in ents]
    procs = {}
    for p in br.get("processes") or []:
        if isinstance(p, dict) and _s(p.get("id")):
            procs[_s(p.get("id"))] = _s(p.get("label") or p.get("name")) or _s(p.get("id"))
    fn_names = {_s(f.get("id")): _s(f.get("label") or f.get("name")) for f in fr.get("items") or [] if isinstance(f, dict) and f.get("id")}
    br_names = {_s(b.get("id")): _s(b.get("label") or b.get("title") or b.get("name")) for b in br.get("items") or []
                if isinstance(b, dict) and b.get("id")}
    return {"areas": areas, "area_of": area_of, "ents": ents, "rels": rels, "lost": lost, "procs": procs,
            "fn_names": fn_names, "br_names": br_names, "fr": fr, "br": br, "dm": dm}


def creators(e: dict) -> list[str]:
    return [p for p, o in e["uses"] if "C" in o]


def ends(card: str) -> tuple[str, str]:
    """多重度の両端の印（このエンティティの側, 相手の側）。知らない書き方は空。"""
    return CARDS.get(card.replace(" ", ""), ("", ""))


def fn_entities(m: dict) -> dict[str, list[str]]:
    """機能要件 → それを根拠にしたエンティティ（エンティティの fn の逆引き）。"""
    out: dict[str, list[str]] = {}
    for e in m["ents"].values():
        for f in e["fn"]:
            out.setdefault(f, []).append(e["id"])
    return out


def area_links(m: dict) -> list[dict]:
    """主題領域をまたぐ関連を領域の組でまとめる（子の側 = 関連を「多」の側から持つ領域）。"""
    acc: dict[tuple[str, str], int] = {}
    for r in m["rels"]:
        a, b = m["ents"][r["a"]]["area"], m["ents"][r["b"]]["area"]
        if not a or not b or a == b or a not in m["area_of"] or b not in m["area_of"]:
            continue
        child, parent = _direction(r["a"], r["b"], r["card"])
        ca, pa = m["ents"][child]["area"], m["ents"][parent]["area"]
        key = (ca, pa) if (pa, ca) not in acc else (pa, ca)
        acc[key] = acc.get(key, 0) + 1
    return [{"a": a, "b": b, "n": n} for (a, b), n in acc.items()]


def _direction(a: str, b: str, card: str) -> tuple[str, str]:
    """(子, 親)。「多」の側を子（下の段）に置く。1対1・多対多は持っている側を子にする。"""
    if card.replace(" ", "") == "1対多":
        return b, a
    return a, b


# ---------------------------------------------------------------- 配置（段に並べ、線を通り道に通す）
BW, GX = 156.0, 56.0               # 箱の幅・列の間
PAD, LH = 7.0, 1.3
CH_PAD, STEP = 16.0, 7.0            # 段の間の通り道: 上下の余白（多重度の字を置く）・線の間
NAME_PT, SUB_PT, MARK_PT = 11.5, 9.5, 9.5
HEAD_Y = 30.0                       # 図の題の下（枠の名前の帯）


def _wrap(s: str, w: float, pt: float) -> list[str]:
    import diagrams as DG
    return DG.wrap(s, w, pt)[0] or [""]


def node_lines(parts: list[tuple[str, float, bool]], w: float = BW) -> list[tuple[str, float, bool]]:
    """(文字, 大きさ, 太字) の並びを箱の幅で折り返す。"""
    out = []
    for t, pt, bold in parts:
        if _s(t):
            out += [(ln, pt, bold) for ln in _wrap(t, (w - 2 * PAD) * 0.94, pt)]
    return out


def box_h(lines) -> float:
    return 2 * PAD + sum(pt * LH for _, pt, _ in lines)


def layered(nodes: dict[str, dict], edges: list[dict], inner: set[str] | None = None, ncol: int = 4, bw: float = BW) -> dict:
    """nodes: id → {lines, style}。edges: {a: 子, b: 親, la: 子の端の字, lb: 親の端の字, title}。
    段は「親を上・子を下」（親をたどった深さ）。inner を渡すと、その ID だけを段に並べて枠で囲み、ほかの箱（関連の相手）は
    枠の上の帯（枠の中の箱の親）か下の帯（それ以外）に置く。返すのは配置（座標・線の点・枠）。"""
    ids = list(nodes)
    inner = set(ids) if inner is None else set(inner)
    parents = {i: [e["b"] for e in edges if e["a"] == i and e["b"] != i and e["b"] in inner] for i in ids}
    depth: dict[str, int] = {}

    def dep(i: str, stack: frozenset) -> int:
        if i in depth:
            return depth[i]
        if i in stack:
            return 0
        d = 1 + max((dep(p, stack | {i}) for p in parents[i]), default=-1)
        depth[i] = d
        return d
    for i in ids:
        if i in inner:
            dep(i, frozenset())
    outer = [i for i in ids if i not in inner]
    top = [i for i in outer if any(e["b"] == i and e["a"] in inner for e in edges)]
    low = [i for i in outer if i not in top]
    col: dict[str, int] = {}
    rows: list[list[str]] = []
    kinds: list[str] = []   # 段の種類: top・in・low

    def put(layer: list[str], kind: str) -> None:
        def bary(i):
            ps = [col[p] for p in parents[i] if p in col] + [col[e["b"]] for e in edges if e["a"] == i and e["b"] in col and e["b"] not in inner]
            return (sum(ps) / len(ps)) if ps else 0
        layer = sorted(layer, key=lambda i: (bary(i), ids.index(i)))
        for k in range(0, len(layer), ncol):
            row = layer[k:k + ncol]
            for j, i in enumerate(row):
                col[i] = j
            rows.append(row)
            kinds.append(kind)
    if top:
        put(top, "top")
    for d in range(max([depth[i] for i in inner if i in depth], default=-1) + 1):
        put([i for i in ids if i in inner and depth.get(i) == d], "in")
    if low:
        put(low, "low")
    ncols = max((len(r) for r in rows), default=1)
    x0 = GX / 2 + 14

    def colx(i: str) -> float:
        return x0 + col[i] * (bw + GX)
    # 縦の通り道（列の間）: (左, 右)。枠の線（箱の外 8）に重ならないよう、箱から 14 離す
    gaps = [(x0 - GX / 2 - 6, x0 - 14)] + [(x0 + j * (bw + GX) - GX + 14, x0 + j * (bw + GX) - 14) for j in range(1, ncols)]
    right = x0 + ncols * (bw + GX) - GX
    gaps.append((right + 8, right + GX / 2 + 6))
    row_of = {i: r for r, row in enumerate(rows) for i in row}
    hs = [max(box_h(nodes[i]["lines"]) for i in row) for row in rows]
    plan = []   # 線ごとの端（上の辺か下の辺か）と、使う通り道（段 r の上の通り道 = r）
    for e in edges:
        a, b = e["a"], e["b"]
        if a not in row_of or b not in row_of or a == b:
            continue
        ra, rb = row_of[a], row_of[b]
        if rb < ra:
            plan.append({**e, "ea": "top", "ca": ra, "eb": "bottom", "cb": rb + 1})
        elif rb > ra:   # 親が下の段（下の帯の相手・循環）: 子の下の辺から下へ
            plan.append({**e, "ea": "bottom", "ca": ra + 1, "eb": "top", "cb": rb})
        else:
            plan.append({**e, "ea": "top", "ca": ra, "eb": "top", "cb": rb})
    use = [0] * (len(rows) + 1)
    for p in plan:
        use[p["ca"]] += 1
        if p["cb"] != p["ca"]:
            use[p["cb"]] += 1
    ys, chan_top, y = [], [], HEAD_Y
    for r in range(len(rows)):
        chan_top.append(y)
        y += (2 * CH_PAD + STEP * max(use[r] - 1, 0)) if use[r] else (12 if r else 0)
        if r and kinds[r] != kinds[r - 1]:
            y += 8   # 枠の線の分
        ys.append(y)
        y += hs[r]
    chan_top.append(y)
    bottom = y
    boxes = {i: {"x": colx(i), "y": ys[row_of[i]], "w": bw, "h": hs[row_of[i]], "lines": nodes[i]["lines"],
                 "style": nodes[i].get("style", ""), "outside": i not in inner, "title": nodes[i].get("title", "")} for i in ids if i in row_of}
    ports: dict[tuple[str, str], list[dict]] = {}
    for p in plan:
        ports.setdefault((p["a"], p["ea"]), []).append(p)
        ports.setdefault((p["b"], p["eb"]), []).append(p)

    def other_x(p, me):
        o = p["b"] if p["a"] == me else p["a"]
        return boxes[o]["x"] + bw / 2

    # 箱の辺の上の口: 上の辺は左寄り、下の辺は右寄り（上下の線が箱を貫いて続いて見えないように）
    port_x: dict[tuple[int, str], float] = {}
    for (i, side), ps in ports.items():
        ps.sort(key=lambda p: other_x(p, i))
        lo, hi = (0.08, 0.52) if side == "top" else (0.48, 0.92)
        for k, p in enumerate(ps, 1):
            port_x[(id(p), i)] = boxes[i]["x"] + bw * (lo + (hi - lo) * k / (len(ps) + 1))
    level = [0] * (len(rows) + 1)
    gap_used = [0] * len(gaps)
    lines = []

    def edge_y(i, side):
        return boxes[i]["y"] + (boxes[i]["h"] if side == "bottom" else 0)
    for p in plan:
        a, b = p["a"], p["b"]
        sx, tx = port_x[(id(p), a)], port_x[(id(p), b)]
        ay, by = edge_y(a, p["ea"]), edge_y(b, p["eb"])
        ya = chan_top[p["ca"]] + CH_PAD + STEP * level[p["ca"]]
        level[p["ca"]] += 1
        if p["cb"] == p["ca"]:
            pts = [(sx, ay), (sx, ya), (tx, ya), (tx, by)]
        else:
            yb = chan_top[p["cb"]] + CH_PAD + STEP * level[p["cb"]]
            level[p["cb"]] += 1
            def cost(k):   # 近い通り道を選ぶ。埋まった通り道（線の間が 6 を切る）は避ける
                full = gap_used[k] >= int((gaps[k][1] - gaps[k][0] - 4) / 6) + 1
                mid = (gaps[k][0] + gaps[k][1]) / 2
                return (full, abs(mid - sx) + abs(mid - tx), gap_used[k])
            g = min(range(len(gaps)), key=cost)
            gx = min(gaps[g][0] + 4 + 6 * gap_used[g], gaps[g][1])
            gap_used[g] += 1
            pts = [(sx, ay), (sx, ya), (gx, ya), (gx, yb), (tx, yb), (tx, by)]
        lines.append({"a": a, "b": b, "pts": pts, "la": p.get("la", ""), "lb": p.get("lb", ""), "ea": p["ea"], "eb": p["eb"],
                      "title": p.get("title", "")})
    frame = None
    rin = [r for r, k in enumerate(kinds) if k == "in"]
    if outer and rin:
        f0 = chan_top[rin[0]] + (4 if rin[0] else 0)
        f1 = ys[rin[-1]] + hs[rin[-1]] + 10
        n_in = max(len(rows[r]) for r in rin)
        frame = {"x": x0 - 8, "y": f0, "w": n_in * (bw + GX) - GX + 16, "h": f1 - f0}
    return {"boxes": boxes, "lines": lines, "frame": frame, "w": max(right + GX / 2 + 10, 520.0), "h": bottom + 18}


# ---------------------------------------------------------------- 図の中身（主題領域の関係。主題領域ごとの図は er_diagram.concept_pages）
def overview_layout(m: dict) -> dict | None:
    if not m["areas"]:
        return None
    nodes = {}
    for a in m["areas"]:
        names = [m["ents"][i]["label"] for i in a["ents"]]
        if len(names) <= 12:
            body = "・".join(names) if names else "エンティティが無い"
        else:
            cnt: dict[str, int] = {}
            for i in a["ents"]:
                cnt[m["ents"][i]["type"] or "種類が未記入"] = cnt.get(m["ents"][i]["type"] or "種類が未記入", 0) + 1
            body = "・".join(f"{k} {v}" for k, v in cnt.items())
        nodes[a["id"]] = {"lines": node_lines([(a["name"], 12.0, True), (f"{a['kind'] or '区分が未記入'}・エンティティ {len(names)}", SUB_PT, False),
                                               (body, 10.0, False)], BW + 24),
                          "style": "area:" + (a["kind"] or ""), "title": a["summary"] or a["name"]}
    links = area_links(m)
    edges = [{"a": x["a"], "b": x["b"], "la": str(x["n"]), "lb": "",
              "title": f'{m["area_of"][x["a"]]["name"]} と {m["area_of"][x["b"]]["name"]} の間の関連 {x["n"]} 本'} for x in links]
    lay = layered(nodes, edges, bw=BW + 24)
    lay["title"] = f"主題領域の関係（主題領域 {len(m['areas'])}・エンティティ {len(m['ents'])}・領域をまたぐ関連 {sum(x['n'] for x in links)}）"
    lay["legend"] = "areas"
    return lay


# ---------------------------------------------------------------- 描く（SVG: テーマの変数 / PNG: style.yaml の色）
CSS = {
    "paper": "var(--bg,#fbfbf8)", "ink": "var(--text,#1d2420)", "muted": "var(--muted,#5d6862)", "line": "var(--border,#d5d9d3)",
    "イベント": ("color-mix(in srgb,var(--info,#4f6fa8) 18%,var(--bg2,#f1f2ee))", "var(--info,#4f6fa8)", 1.8),
    "リソース": ("var(--bg2,#f1f2ee)", "var(--text,#1d2420)", 1.3),
    "リファレンス": ("var(--bg,#fbfbf8)", "var(--border2,var(--muted,#5d6862))", 1.0),
    "ルール": ("var(--bg2,#f1f2ee)", "var(--muted,#5d6862)", 1.1),
    "area:マスタ": ("var(--bg2,#f1f2ee)", "var(--text,#1d2420)", 1.3),
    "area:トランザクション": ("color-mix(in srgb,var(--info,#4f6fa8) 18%,var(--bg2,#f1f2ee))", "var(--info,#4f6fa8)", 1.8),
    "": ("var(--bg2,#f1f2ee)", "var(--muted,#5d6862)", 1.1),
    "frame": "color-mix(in srgb,var(--accent,#2f6b4f) 6%,var(--bg,#fbfbf8))",
}


def print_palette() -> dict:
    """Excel の画像の色（templates/style.yaml の 5 色だけ）。"""
    import doc_style as ST

    def c(k):
        return "#" + ST.color(k)
    return {"paper": c("white"), "ink": c("ink"), "muted": c("gray"), "line": c("rule"),
            "イベント": (c("indigo_light"), c("indigo"), 1.8), "リソース": (c("white"), c("ink"), 1.3),
            "リファレンス": (c("white"), c("rule"), 1.0), "ルール": (c("white"), c("gray"), 1.1),
            "area:マスタ": (c("white"), c("ink"), 1.3), "area:トランザクション": (c("indigo_light"), c("indigo"), 1.8),
            "": (c("white"), c("gray"), 1.1), "frame": c("white"), "frame_line": c("gray")}


def legend_items(lay: dict) -> list[tuple[str, str]]:
    return [("area:マスタ", "マスタの主題領域"), ("area:トランザクション", "トランザクションの主題領域"),
            ("line", "主題領域をまたぐ関連（線の端の数字は関連の本数）")]


LEG_H = 24.0


def _legend_rows(items, width: float) -> list[list[tuple[str, str, float]]]:
    import diagrams as DG
    rows, cur, x = [], [], 0.0
    for k, t in items:
        need = 30 + DG._tw(t, 10.0) + 20
        if cur and x + need > width:
            rows.append(cur)
            cur, x = [], 0.0
        cur.append((k, t, x))
        x += need
    if cur:
        rows.append(cur)
    return rows


def svg_body(lay: dict, pal: dict | None = None) -> tuple[str, float, float]:
    """配置を SVG の中身にする（diagrams.svg_wrap に渡す）。返すのは (中身, 幅, 高さ)。"""
    c = pal or CSS
    e = html.escape
    o = [f'<text x="0" y="16" font-size="14" font-weight="700" fill="{c["ink"]}">{e(lay["title"])}</text>']
    fr = lay.get("frame")
    if fr:
        o.append(f'<rect x="{fr["x"]:.1f}" y="{fr["y"]:.1f}" width="{fr["w"]:.1f}" height="{fr["h"]:.1f}" rx="8" fill="{c["frame"]}" '
                 f'stroke="{c["line"]}" stroke-width="1.2"/>')
    for ln in lay["lines"]:
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in ln["pts"])
        o.append(f'<path d="{d}" fill="none" stroke="{c["muted"]}" stroke-width="1.3"><title>{e(ln["title"])}</title></path>')
    for ln in lay["lines"]:   # 多重度の字は線の後（線に隠れないように）
        (x1, y1), (x2, y2) = ln["pts"][0], ln["pts"][-1]
        if ln["la"]:
            o.append(f'<text x="{x1 + 3:.1f}" y="{y1 + 11 if ln["ea"] == "bottom" else y1 - 4:.1f}" font-size="{MARK_PT}" font-weight="700" fill="{c["ink"]}">{e(ln["la"])}</text>')
        if ln["lb"]:
            yy = y2 + 11 if ln["eb"] == "bottom" else y2 - 4
            o.append(f'<text x="{x2 + 3:.1f}" y="{yy:.1f}" font-size="{MARK_PT}" font-weight="700" fill="{c["ink"]}">{e(ln["lb"])}</text>')
    for i, b in lay["boxes"].items():
        fill, stroke, sw = c.get(b["style"]) or c[""]
        dash = ' stroke-dasharray="5 4"' if b["outside"] else ""
        g = [f'<g><title>{e(b["title"] or i)}</title>',
             f'<rect x="{b["x"]:.1f}" y="{b["y"]:.1f}" width="{b["w"]:.1f}" height="{b["h"]:.1f}" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{dash}/>']
        if b["style"] == "ルール":   # ルールは二重の枠
            g.append(f'<rect x="{b["x"] + 3:.1f}" y="{b["y"] + 3:.1f}" width="{b["w"] - 6:.1f}" height="{b["h"] - 6:.1f}" rx="2" fill="none" '
                     f'stroke="{stroke}" stroke-width="0.9"{dash}/>')
        y = b["y"] + PAD
        for t, pt, bold in b["lines"]:
            y += pt * LH
            g.append(f'<text x="{b["x"] + b["w"] / 2:.1f}" y="{y - pt * 0.3:.1f}" font-size="{pt}" font-weight="{700 if bold else 400}" '
                     f'text-anchor="middle" fill="{c["ink"] if bold else c["muted"]}">{e(t)}</text>')
        g.append("</g>")
        o.append("".join(g))
    y0 = lay["h"] + 6
    rows = _legend_rows(legend_items(lay), lay["w"] - 10)
    for r, row in enumerate(rows):
        yy = y0 + r * LEG_H
        for k, t, x in row:
            if k == "line":
                o.append(f'<line x1="{x:.1f}" y1="{yy + 7:.1f}" x2="{x + 24:.1f}" y2="{yy + 7:.1f}" stroke="{c["muted"]}" stroke-width="1.3"/>')
            elif k == "ext":
                o.append(f'<rect x="{x:.1f}" y="{yy:.1f}" width="24" height="14" rx="3" fill="{c["paper"]}" stroke="{c["muted"]}" stroke-dasharray="4 3"/>')
            elif k == "frame":
                o.append(f'<rect x="{x:.1f}" y="{yy:.1f}" width="24" height="14" rx="4" fill="{c["frame"]}" stroke="{c["line"]}" stroke-width="1.2"/>')
            else:
                fill, stroke, sw = c.get(k) or c[""]
                o.append(f'<rect x="{x:.1f}" y="{yy:.1f}" width="24" height="14" rx="3" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')
                if k == "ルール":
                    o.append(f'<rect x="{x + 2.5:.1f}" y="{yy + 2.5:.1f}" width="19" height="9" rx="1.5" fill="none" stroke="{stroke}" stroke-width="0.8"/>')
            o.append(f'<text x="{x + 30:.1f}" y="{yy + 11:.1f}" font-size="10" fill="{c["muted"]}">{e(t)}</text>')
    return "".join(o), lay["w"], y0 + len(rows) * LEG_H + 2


def figure_html(lay: dict, doc_id: str, kind: str, purpose: str | None, detail: str | None, note: str = "") -> str:
    import diagrams as DG
    body, w, h = svg_body(lay)
    uid = re.sub(r"[^A-Za-z0-9]", "", f"{doc_id}{kind}")[:14] + str(next(DG._seq))
    notes = [note] if note else []
    if detail:
        notes.append(f"詳細は{detail}")
    return DG.svg_wrap(w, h, lay["title"], body, uid, purpose=purpose, notes=notes, min_w=640)


def fig_data_areas(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    import diagrams as DG
    m = model(data)
    lay = overview_layout(m)
    if not lay:
        return DG.missing("主題領域の関係", "データモデル（概念）に主題領域が無い")
    return figure_html(lay, doc_id, "dmareas", purpose, detail)


def fig_data_area(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """主題領域ごとの図（IE 記法。名前と 1・多 だけ。tools/er_diagram.py）。of で 1 つ、無ければ全部の領域を順に。"""
    import diagrams as DG
    import er_diagram as ER
    m = model(data)
    out = []
    for a in m["areas"]:
        if of and a["id"] != of:
            continue
        for p in ER.concept_pages(m, a["id"]):
            no = f"（{p.no}/{p.of}）" if p.of > 1 else ""
            body, w, h = ER.svg(p, f"データモデル（概念）　{a['name']}{no}")
            n = sum(1 for b in p.boxes.values() if b["inner"])
            out.append(DG.svg_wrap(w, h, f"主題領域「{a['name']}」のデータモデル（概念）{no}。エンティティ {n}、関連 {len(p.lines)}。線の端の記号が 1 と多。", body,
                                   f"{doc_id}dmarea{next(DG._seq)}", purpose=purpose, notes=[f"詳細は{detail}"] if detail else [], min_w=int(w * 0.75)))
    return "".join(out) or DG.missing("主題領域ごとのデータモデル", "主題領域にエンティティが無い")


KINDS = {
    "data_areas": ("主題領域の関係", fig_data_areas, ("data-model",)),
    "data_area": ("主題領域ごとのデータモデル", fig_data_area, ("data-model",)),
}


def _bold_file(family: str) -> tuple[str, int] | None:
    """太字の字体のファイル（fc-match）。無ければ None（そのときは普通の字で描く。縁取りで太らせると潰れる）。"""
    import shutil
    import subprocess
    if not shutil.which("fc-match"):
        return None
    r = subprocess.run(["fc-match", "-f", "%{file}\t%{index}\t%{weight}", f"{family}:lang=ja:weight=bold"], capture_output=True, text=True)
    f, idx, wt = (r.stdout.split("\t") + ["", "", ""])[:3]
    try:
        return (f, int(idx or 0)) if r.returncode == 0 and f and pathlib.Path(f).exists() and float(wt or 0) >= 150 else None
    except ValueError:
        return None


PNG_PAD = 10.0


def png_size(lay: dict, scale: float = 1.6) -> tuple[int, int]:
    """png() が描く画像の大きさ（px）。字体と Pillow が無くても同じ値になる（Excel のセルの並びをこれで決め、
    生成物の中身が環境の字体の有無で変わらないようにする。render --check を字体の無い CI でも合わせるため）。"""
    H = lay["h"] + 6 + len(_legend_rows(legend_items(lay), lay["w"] - 10)) * LEG_H
    return int((lay["w"] + 2 * PNG_PAD) * scale), int((H + 2 * PNG_PAD) * scale)


def png(lay: dict, scale: float = 1.6) -> bytes | None:
    """配置を PNG に描く（Excel に貼る画像）。Pillow と日本語の字体が無ければ None。大きさは png_size と同じ。"""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None
    import doc_map
    import doc_style as ST
    fam = str((ST.load().get("font") or {}).get("family_en") or "BIZ UDPGothic")
    ff = doc_map._font_file(fam)
    if ff is None:
        return None
    fb = _bold_file(fam) or ff
    c = print_palette()
    legend = _legend_rows(legend_items(lay), lay["w"] - 10)
    pad = PNG_PAD
    im = Image.new("RGB", png_size(lay, scale), c["paper"])
    dr = ImageDraw.Draw(im)
    fonts: dict = {}

    def font(pt, bold=False):
        if (pt, bold) not in fonts:
            f_ = fb if bold else ff
            fonts[(pt, bold)] = ImageFont.truetype(f_[0], max(1, int(pt * scale)), index=f_[1])
        return fonts[(pt, bold)]

    def P(x, y):
        return ((x + pad) * scale, (y + pad) * scale)

    def W(v):
        return max(1, int(round(v * scale)))

    def dashed(pts, col, width, on=5.0, off=4.0):
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            L = math.hypot(x2 - x1, y2 - y1)
            t = 0.0
            while t < L:
                t2 = min(L, t + on)
                dr.line([P(x1 + (x2 - x1) * t / L, y1 + (y2 - y1) * t / L), P(x1 + (x2 - x1) * t2 / L, y1 + (y2 - y1) * t2 / L)],
                        fill=col, width=width)
                t = t2 + off

    def rect(x, y, w, h, fill, stroke, sw, dash=False):
        dr.rectangle([P(x, y), P(x + w, y + h)], fill=fill)
        pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
        if dash:
            dashed(pts, stroke, W(sw))
        else:
            dr.line([P(*q) for q in pts], fill=stroke, width=W(sw), joint="curve")

    def text(x, y, s, pt, col, anchor="la", bold=False):
        dr.text(P(x, y), s, font=font(pt, bold), fill=col, anchor=anchor)

    text(0, 16, lay["title"], 14, c["ink"], "ls", bold=True)
    fr = lay.get("frame")
    if fr:
        rect(fr["x"], fr["y"], fr["w"], fr["h"], c["frame"], c.get("frame_line", c["line"]), 1.0)
    for ln in lay["lines"]:
        dr.line([P(*q) for q in ln["pts"]], fill=c["muted"], width=W(1.3), joint="curve")
    for ln in lay["lines"]:
        (x1, y1), (x2, y2) = ln["pts"][0], ln["pts"][-1]
        if ln["la"]:
            text(x1 + 3, y1 + 11 if ln["ea"] == "bottom" else y1 - 4, ln["la"], MARK_PT, c["ink"], "ls", bold=True)
        if ln["lb"]:
            text(x2 + 3, y2 + 11 if ln["eb"] == "bottom" else y2 - 4, ln["lb"], MARK_PT, c["ink"], "ls", bold=True)
    for _i, b in lay["boxes"].items():
        fill, stroke, sw = c.get(b["style"]) or c[""]
        rect(b["x"], b["y"], b["w"], b["h"], fill, stroke, sw, dash=b["outside"])
        if b["style"] == "ルール":
            rect(b["x"] + 3, b["y"] + 3, b["w"] - 6, b["h"] - 6, fill, stroke, 0.9, dash=b["outside"])
        y = b["y"] + PAD
        for t, pt, bold in b["lines"]:
            y += pt * LH
            text(b["x"] + b["w"] / 2, y - pt * 0.3, t, pt, c["ink"] if bold else c["muted"], "ms", bold=bold)
    y0 = lay["h"] + 6
    for r, row in enumerate(legend):
        yy = y0 + r * LEG_H
        for k, t, x in row:
            if k == "line":
                dr.line([P(x, yy + 7), P(x + 24, yy + 7)], fill=c["muted"], width=W(1.3))
            elif k == "ext":
                rect(x, yy, 24, 14, c["paper"], c["muted"], 1.0, dash=True)
            elif k == "frame":
                rect(x, yy, 24, 14, c["frame"], c.get("frame_line", c["line"]), 1.0)
            else:
                fill, stroke, sw = c.get(k) or c[""]
                rect(x, yy, 24, 14, fill, stroke, sw)
                if k == "ルール":
                    rect(x + 2.5, yy + 2.5, 19, 9, fill, stroke, 0.8)
            text(x + 30, yy + 11, t, 10, c["muted"], "ls")
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


# ---------------------------------------------------------------- 表（HTML と Excel で同じ行）
def _ref(name: str, i: str) -> str:
    return f"{name}（{i}）" if name and name != i else i


def _names(m: dict, ids, kind: str) -> str:
    idx = {"proc": m["procs"], "fn": m["fn_names"], "br": m["br_names"], "ent": {k: v["name"] for k, v in m["ents"].items()},
           "area": {a["id"]: a["name"] for a in m["areas"]}}[kind]
    return "\n".join(idx.get(i, i) for i in ids if i)


def view_rows(m: dict, view: str) -> tuple[list[tuple[str, float, str]], list[list], str]:
    """(列, 行, 表の下の注記)。列は (見出し, Excel の幅, 種類 text・short・mark・id)。名前が主で ID は右端。"""
    ents = m["ents"]
    if view == "dm_areas":
        links = area_links(m)
        cols = [("主題領域", 18, "text"), ("区分", 14, "short"), ("エンティティ", 44, "text"), ("関連のある主題領域", 30, "text"),
                ("説明", 44, "text"), ("ID", 8, "id")]
        rows = []
        for a in m["areas"]:
            near = [(x["b"] if x["a"] == a["id"] else x["a"], x["n"]) for x in links if a["id"] in (x["a"], x["b"])]
            rows.append([a["name"], a["kind"] or "—", "・".join(ents[i]["name"] for i in a["ents"]) or "—",
                         "\n".join(f"{m['area_of'][o]['name']}（関連 {n}）" for o, n in near) or "—", a["summary"] or "—", a["id"]])
        return cols, rows, f"主題領域 {len(rows)}。区分のマスタは事業の基本の情報（人・物・組織・区分・決まり）、トランザクションは業務の出来事の記録。"
    if view == "dm_entities":
        cols = [("エンティティ", 22, "text"), ("種類", 10, "short"), ("主題領域", 14, "text"), ("作る業務", 18, "text"), ("使う業務", 22, "text"),
                ("主な識別子", 16, "text"), ("関連の相手", 26, "text"), ("根拠の要件", 34, "text"), ("説明", 40, "text"), ("ID", 8, "id")]
        rows = []
        for a in m["areas"] + [{"id": "", "ents": [i for i, e in ents.items() if e["area"] not in m["area_of"]]}]:
            for i in a["ents"]:
                e = ents[i]
                mates = [(r["b"], ends(r["card"])[1]) if r["a"] == i else (r["a"], ends(r["card"])[0]) for r in m["rels"] if i in (r["a"], r["b"])]
                basis = [_ref(m["br_names"].get(x, ""), x) for x in e["br"]] + [_ref(m["fn_names"].get(x, ""), x) for x in e["fn"]]
                rows.append([e["name"], e["type"] or "—", m["area_of"].get(e["area"], {}).get("name") or "—",
                             _names(m, creators(e), "proc") or "—",
                             _names(m, [p for p, o in e["uses"] if "C" not in o], "proc") or "—", e["key"] or "—",
                             "\n".join([f"{ents[o]['name']}（{mk or '?'}）" for o, mk in mates]
                                       + [f"{mate_name(r['b'])}（{ends(r['card'])[1] or '?'}）" for r in m["lost"] if r["a"] == i]) or "—",
                             "\n".join(basis) or "—", e["summary"] or "—", i])
        return cols, rows, (f"エンティティ {len(rows)}。関連の相手の（1）（多）は、このエンティティ 1 件に対する相手の件数。"
                            "根拠の要件は、このエンティティを起こした業務要件と機能要件。")
    if view == "dm_relations":
        cols = [("エンティティ", 22, "text"), ("多重度", 12, "short"), ("相手", 22, "text"), ("関連の意味", 36, "text"),
                ("主題領域", 26, "text"), ("エンティティの ID", 10, "id"), ("相手の ID", 10, "id")]
        rows = []
        order = {i: k for k, i in enumerate(ents)}
        written = sorted(m["rels"] + m["lost"], key=lambda r: order[r["a"]])
        for r in written:
            ea, eb = ends(r["card"])
            a, b = ents[r["a"]], ents.get(r["b"])
            aa, ab = a["area"], b["area"] if b else a["area"]
            an = lambda x: m["area_of"].get(x, {}).get("name") or "—"   # noqa: E731
            rows.append([a["name"], f"{ea or '?'} 対 {eb or '?'}", b["name"] if b else mate_name(r["b"]), r["what"] or "—",
                         an(aa) if aa == ab else f"{an(aa)} → {an(ab)}", r["a"], r["b"] or "—"])
        lack = sum(1 for r in written if ends(r["card"]) == ("", ""))
        undefined, blank = sum(1 for r in m["lost"] if r["b"]), sum(1 for r in m["lost"] if not r["b"])
        return cols, rows, (f"関連 {len(rows)}。多重度は「エンティティ 対 相手」の件数（例 多 対 1 は、相手の 1 件にこのエンティティが多数つく）。"
                            + (f"多重度が決まっていない関連は {lack} 件で、「?」と書いた。" if lack else "")
                            + (f"「（定義なし）」の {undefined} 件は、相手のエンティティの定義が無い関連で、図には描いていない。" if undefined else "")
                            + (f"「（相手が空）」の {blank} 件は、相手を書いていない関連で、図には描いていない。" if blank else ""))
    if view == "dm_crud":
        used = [p for p in m["procs"] if any(p == q for e in ents.values() for q, _ in e["uses"])]
        cols = [("主題領域", 14, "text"), ("エンティティ", 22, "text")] + [(m["procs"][p], min(16, max(8, 2 * len(m["procs"][p]))), "mark") for p in used] \
            + [("ID", 8, "id")]
        rows = []
        for a in m["areas"] + [{"id": "", "name": "—", "ents": [i for i, e in ents.items() if e["area"] not in m["area_of"]]}]:
            for i in a["ents"]:
                ops = dict(ents[i]["uses"])
                rows.append([a.get("name") or "—", ents[i]["name"]] + [ops.get(p, "") for p in used] + [i])
        return cols, rows, ("業務 × エンティティ。C は作る、R は読む、U は更新、D は消す。業務の粒度で書く（機能ごとの CRUD は基本設計の CRUD マトリックス）。"
                            + (f" どのエンティティも使わない業務: {'・'.join(m['procs'][p] for p in m['procs'] if p not in used)}。"
                               if any(p not in used for p in m["procs"]) else ""))
    if view == "dm_types":
        cnt: dict[str, int] = {}
        for e in ents.values():
            cnt[e["type"]] = cnt.get(e["type"], 0) + 1
        cols = [("種類", 12, "short"), ("意味", 60, "text"), ("この案件の数", 12, "short")]
        rows = [[k, v, str(cnt.get(k, 0))] for k, v in TYPES.items()]
        return cols, rows, "分け方の出典: " + " / ".join(TYPE_SOURCES)
    return [], [], ""


def view_html(m: dict, view: str, title: str = "") -> str:
    """表の HTML（設計の一覧と同じ作り。絞り込みの欄・ID のセルに id="id-…"）。"""
    import diagrams as DG
    cols, rows, note = view_rows(m, view)
    e = html.escape
    if not rows:
        return '<p class="empty">この章はまだ書いていない</p>'
    kinds = {"text": "c-text", "id": "c-id", "short": "c-short", "mark": "c-short"}
    head = "".join(f'<th class="{kinds.get(k, "c-text")}" scope="col">{e(h)}</th>' for h, _, k in cols)
    body = []
    first_id = next((j for j, c in enumerate(cols) if c[2] == "id"), None)
    for r in rows:
        tds = []
        for j, ((h, _, k), v) in enumerate(zip(cols, r)):
            t = DG.reader(v) if k == "text" else str(v)
            inner = e(t).replace("\n", "<br>") if t else '<span class="nil">—</span>'
            ida = f' id="id-{e(t)}"' if j == first_id and id_shapes.NUMBERED_RE.fullmatch(t) else ""
            tds.append(f'<td class="{kinds.get(k, "c-text")}"{ida} data-label="{e(h)}">{inner}</td>')
        body.append('<tbody class="rec"><tr>' + "".join(tds) + "</tr></tbody>")
    n = len(rows)
    filt = ""
    if n > 12:
        filt = (f'<div class="tbar"><label>表の中を絞り込む <input type="search" data-filter="v-{e(view)}" placeholder="名前・ID"></label>'
                f'<span class="count" id="v-{e(view)}-n" aria-live="polite">{n} 件</span></div>')
    out = (f'{filt}<div class="table-wrap{" tall" if n > 12 else ""}" tabindex="0" role="region" aria-label="{e(title or view)}（{n} 件）">'
           f'<table class="rt" id="v-{e(view)}"><thead><tr>{head}</tr></thead>{"".join(body)}</table></div>')
    if note:
        out += f'<p class="fig-note">{e(note)}</p>'
    return out


# ---------------------------------------------------------------- Excel（表紙・図のシート・表のシート）
TABLE_NAMES = {"dm_areas": "主題領域の一覧", "dm_entities": "エンティティ一覧", "dm_relations": "関連の一覧", "dm_crud": "業務 × エンティティ",
               "dm_types": "種類の分け方"}
TABLE_LEADS = {"dm_areas": "主題領域ごとに、区分・入るエンティティ・関連のある主題領域を示す。図は前のシートにある。",
               "dm_relations": "関連を 1 本 1 行で示す。多重度は「エンティティ 対 相手」の件数。図は前のシートにある。"}


def build_xlsx(data: dict, d: dict, path: pathlib.Path, rel: str, today: str, ver: str, map_model: dict | None = None,
               project_name: str = "") -> list[str]:
    import design_books as DB
    import diagrams as DG
    import doc_layout as DL
    import doc_style as ST
    import er_sheets
    DG.set_people(data)
    m = model(data)
    if not m["ents"]:
        return [f"{d['name']}の Excel: エンティティが無い（作らなかった）"]
    pos = ""
    if map_model and d["id"] in (map_model.get("docs") or {}):
        import doc_map
        pos = "".join(t for t in doc_map.position_text(map_model, d["id"]) if not t.startswith("図の"))
    bk = DB.Book(d["name"], [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"), ("版", ver), ("更新日", today)],
                 DB.about_pairs(d), pos)
    warns: list[str] = []

    def image_sheet(name: str, lead: str, lay: dict, note: str) -> None:
        from openpyxl.drawing.image import Image as XLImage
        ws, lead = bk._new(name, lead)
        for col in "ABCDEFGH":
            ws.column_dimensions[col].width = 16
        bk._lead(ws, lead, 8)
        # セルの中身と並びは画像の有無で変えない（字体の無い CI の render --check でも、手元で作ったものと合わせる）。
        # 画像を作れないときは貼らずに標準エラーへ知らせるだけ（セルにも _trace の警告にも書かない。どちらも生成物の中身になるため）
        pw, ph = png_size(lay)
        k = min(1.0, 1000 / pw)
        iw, ih = int(pw * k), int(ph * k)
        data_ = png(lay)
        if data_:
            img = XLImage(io.BytesIO(data_))
            img.width, img.height = iw, ih
            ws.add_image(img, "A4")
        else:
            print(f"data_model: {d['id']} のシート「{name}」に図の画像を貼れなかった（日本語の字体か Pillow が無い）。"
                  "この環境で作った Excel はコミットしない（--check の照合には響かない）", file=sys.stderr)
        DL.print_setup(ws, None, {"orientation": "landscape", "fit_width": True})
        # 図の下に注記を置き、印刷の範囲を図の右下まで広げる（画像だけではセルの範囲に入らず、図が頁で切れる）。
        # print_area は使わない（シートを隠して 1 枚ずつ PDF にすると、隠したシートの印刷範囲まで出るため）
        ncol = max(8, math.ceil(iw / 117) + 1)   # 列の幅 16 字 ≒ 117 px
        nrow = DL.hold_rows(ws, 4, ih)   # 画像がかかる行の高さを指定する（指定しないと注記が画像の下に隠れる）
        nc = ws.cell(row=nrow, column=1, value=note)
        ST.excel_note(nc)
        ws.merge_cells(start_row=nrow, end_row=nrow, start_column=1, end_column=ncol)
        ws.page_setup.fitToHeight = 1   # 図は 1 枚に収める

    for p in d.get("parts") or []:   # HTML の章と同じ順に: 章の図（画像のシート）→ 章の表
        if not isinstance(p, dict):
            continue
        kinds_ = [str(f.get("kind")) for f in p.get("figures") or [] if isinstance(f, dict)]
        if "data_areas" in kinds_:
            ov = overview_layout(m)
            if ov:
                image_sheet("主題領域の関係", str(p.get("lead") or ""), ov,
                            "図の詳細は次のシートの主題領域の一覧と、主題領域ごとの図のシートにある。線の端の数字は、主題領域をまたぐ関連の本数。")
        if "data_area" in kinds_:
            for a in m["areas"]:
                er_sheets.concept_sheet(bk, m, a)
        view = str(p.get("dm_view") or "")
        if view:
            cols, rows, note = view_rows(m, view)
            rows = [[DG.reader(v) if k == "text" else v for (_, _, k), v in zip(cols, r)] for r in rows]
            name = TABLE_NAMES.get(view, str(p.get("name")))
            bk.table(name, str(p.get("lead") or "") if "data_area" not in kinds_ and "data_areas" not in kinds_ else TABLE_LEADS.get(view, ""),
                     cols, rows, note=note, base=rel)
            DL.fit_rows(bk.wb[bk.toc[-1][1]], 4, 4)   # 見出しの行（業務の名前の列）が折り返しても切れないように
    bk.finish(path, today, f"本表は要件定義の{d['name']}の記載と、業務要件・機能要件の名前から作った。")
    return warns


# ---------------------------------------------------------------- 検査（spec_check の DM1〜DM3）
def checks(data: dict, release: str | None = None) -> list[tuple[str, str, str]]:
    """(重さ error・warn, 検査の番号, 中身)。
    DM1 原本の形（ID の形・重複・名前・種類・主題領域・区分・多重度・業務）/ DM2 業務とのつながり（どの業務・機能要件にも使われない
    エンティティ・どのエンティティも使わない業務）/ DM3 関連（ほかのエンティティとの関連が 1 本も無いエンティティ）。"""
    dm = data.get("data-model") if isinstance(data.get("data-model"), dict) else None
    out: list[tuple[str, str, str]] = []
    rel_err = "warn"   # 重さは優先度の表（check_levels）
    if dm is None:
        if release == "req":
            out.append(("error", "DM1", "データモデル（概念）が無い（業務が扱うデータの全体が見えない）"))
        return out
    m = model(data)
    seen: set[str] = set()
    for a in dm.get("areas") or []:
        if not isinstance(a, dict):
            continue
        aid = _s(a.get("id"))
        if not DA_RE.match(aid):
            out.append(("error", "DM1", f"主題領域の ID「{aid}」が DA-NN の形でない"))
        if aid in seen:
            out.append(("error", "DM1", f"主題領域 {aid} が 2 つある"))
        seen.add(aid)
        if not _s(a.get("name")):
            out.append(("error", "DM1", f"主題領域 {aid} に名前（name）が無い"))
        if _s(a.get("kind")) not in AREA_KINDS:
            out.append((rel_err, "DM1", f"主題領域 {aid} の区分「{_s(a.get('kind'))}」が決まった語（{'・'.join(AREA_KINDS)}）でない"))
    if not m["areas"]:
        out.append((rel_err, "DM1", "主題領域（areas）が無い（全体の図が描けない）"))
    seen = set()
    for e in dm.get("items") or []:
        if not isinstance(e, dict):
            continue
        eid = _s(e.get("id"))
        if not CE_RE.match(eid):
            out.append(("error", "DM1", f"エンティティの ID「{eid}」が CE-NNN の形でない"))
        if eid in seen:
            out.append(("error", "DM1", f"エンティティ {eid} が 2 つある"))
        seen.add(eid)
        if _s(e.get("status")) == "削除":
            continue
        if not _s(e.get("name")):
            out.append(("error", "DM1", f"エンティティ {eid} に名前（name）が無い"))
        if _s(e.get("type")) not in TYPES:
            out.append((rel_err, "DM1", f"エンティティ {eid} の種類「{_s(e.get('type'))}」が決まった語（{'・'.join(TYPES)}）でない"))
        if _s(e.get("area")) not in m["area_of"]:
            out.append(("error", "DM1", f"エンティティ {eid} の主題領域「{_s(e.get('area'))}」が主題領域の一覧に無い"))
        for r in _list(e.get("relations")):
            if not isinstance(r, dict):
                out.append((rel_err, "DM1", f"エンティティ {eid} の関連の行が {{to, card, what}} の形でない（図にも表にも出ない）: {_s(r)}"))
                continue
            if not _s(r.get("to")):
                out.append((rel_err, "DM1", f"エンティティ {eid} の関連（{_s(r.get('what')) or '意味が未記入'}）の相手（to）が空（図に描けない）"))
            if ends(_s(r.get("card"))) == ("", ""):
                out.append((rel_err, "DM1", f"エンティティ {eid} の関連（相手 {_s(r.get('to')) or '（空）'}）の多重度「{_s(r.get('card'))}」が決まった語（{'・'.join(CARDS)}）でない"))
        for u in _list(e.get("uses")):
            if isinstance(u, dict):
                p = _s(u.get("process"))
                if m["procs"] and p and p not in m["procs"]:
                    out.append(("error", "DM1", f"エンティティ {eid} の業務 {p} が業務要件の業務に無い"))
                if not _ops(u.get("ops")):
                    out.append(("warn", "DM1", f"エンティティ {eid} の業務 {p} に CRUD（ops）が無い"))
    for a in m["areas"]:
        if not a["er_shaped"]:
            out.append(("warn", "DM1", f"主題領域 {a['id']} の図の置き場所（er_columns）が、列の並び（[[CE-001], [CE-002, CE-003]]）の形でない"))
        got = [i for c in a["er_columns"] for i in c]
        near = set(a["ents"]) | {x for r in m["rels"] if r["a"] in a["ents"] or r["b"] in a["ents"] for x in (r["a"], r["b"])}
        for i in dict.fromkeys(got):
            if i not in m["ents"]:
                out.append(("warn", "DM1", f"主題領域 {a['id']} の図の置き場所（er_columns）の {i} がエンティティに無い"))
            elif got.count(i) > 1:
                out.append(("warn", "DM1", f"主題領域 {a['id']} の図の置き場所（er_columns）に {i} が {got.count(i)} 回ある"))
            if i in m["ents"] and i not in near:
                out.append(("warn", "DM1", f"主題領域 {a['id']} の図の置き場所（er_columns）の {i} は、この主題領域のエンティティでも関連の相手でもないので、図に出ない"))
    for i, e in m["ents"].items():
        if not e["uses"] and not e["fn"] and not e["br"]:
            out.append((rel_err, "DM2", f"エンティティ {i}「{e['name']}」をどの業務も使わず、根拠の要件も無い（要らないか、業務の書き漏れ）"))
        elif not e["uses"]:
            out.append(("warn", "DM2", f"エンティティ {i}「{e['name']}」を使う業務（uses）が無い（業務 × エンティティの表に出ない）"))
        elif not creators(e) and e["type"] in ("イベント", "リソース"):
            out.append(("warn", "DM2", f"エンティティ {i}「{e['name']}」を作る業務（C）が無い（移行か外部から受けるなら、その業務に C を付ける）"))
    used = {p for e in m["ents"].values() for p, _ in e["uses"]}
    for p, name in m["procs"].items():
        if m["ents"] and p not in used:
            out.append(("warn", "DM2", f"業務 {p}「{name}」がどのエンティティも使わない（業務 × エンティティの書き漏れか、データを扱わない業務か）"))
    deg: dict[str, int] = {}
    for r in m["rels"]:
        if r["a"] == r["b"]:   # 自分を指す関連は、ほかとのつながりに数えない
            continue
        deg[r["a"]] = deg.get(r["a"], 0) + 1
        deg[r["b"]] = deg.get(r["b"], 0) + 1
    for i, e in m["ents"].items():
        if not deg.get(i) and len(m["ents"]) > 1:
            out.append(("warn", "DM3", f"エンティティ {i}「{e['name']}」に、ほかのエンティティとの関連が 1 本も無い（どのデータとつながるかを relations に書く）"))
    return out
