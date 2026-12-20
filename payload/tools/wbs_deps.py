#!/usr/bin/env python3
"""wbs_deps — WBS の作業の前後関係（先に終わっていないと始められない作業）を確かめ、直す（オーナー指摘 110・2026-12-20）。

前後関係は 2 つから集める:
1. 人が書いた先行: 行の `after: [先に終わる行の ID…]`
   - 詳細な WBS（plan.yaml の wbs.items）の行の ID は `key`（wbs_plan が作った行は「impl:FN-001」の形。人の行は任意の名前を書く）
   - 大日程（schedule）の行の ID は WBS 番号（"3.6" など）。wbs.items の行から大日程の行を指してもよい
   - schedule の行は前の書き方の `depends_on` も after として読む
2. 原本から導いた先行（実装の工程の行だけ）: 機能 F が使う（読む・変える・消す）データ E を作る機能が G だけなら、
   F の実装の行は G の実装の行の後。データの作り手と使い手は次から引く
   - 設計の CRUD（crud.yaml の fn・entity・ops。C が作る、R・U・D が使う）
   - 機能要件のデータの行（kind: データ の inputs = 作る機能の名前、outputs = 使う機能の名前）。
     CRUD のエンティティとは、名前から「（…）」と末尾の「のマスタ」「マスタ」「のデータ」「データ」を除いて突き合わせる
   - 作り手は設計の CRUD にあればそれだけ、無ければ機能要件から。作り手が 2 つ以上なら導かない（どれの後かを決められない。after で書く）
   機能 → 行: wbs_plan が作った行（key が impl:FN-…）と、実装のフェーズの人の行のうち作業範囲（scope）が機能の業務と同じもの
   （同じ名前が無ければ、片方がもう片方の頭に当たるもの。「マスタ」と「マスタの管理」）。F と G の両方を受け持つ行は、その組では見ない

確かめ（spec_check の W5）:
- エラー: 先行の予定の終了 > 後続の予定の開始・前後関係の輪（A → B → A）・after の ID が無い・同じ key の行が 2 つ
- 警告: 後続の行が先行の行より上にある（WBS の Excel の並び。wbs.items は Excel と同じ組み分けで、schedule は書いた順）

直し（wbs_plan.py deps --write）:
- wbs.items の行だけを直す（大日程 schedule は人が直す。見せるだけ）
- 並び: 同じ親（フェーズ → 作業範囲 → タスク）の中で、先行を上へ並べ替える。動かすのは組（作業範囲・タスク・成果物の行）ごと
- 日付: 後続の予定を、先行の予定の終了の次の営業日（土日と wbs.holidays を除く）へ後ろにずらす。期間（営業日の数）は保つ。前へは動かさない
- 実績のある行・作業ごとに予定の日付を書いた行は動かさず、知らせる。人が書いた行（from の無い行）の日付を動かすときは、その旨を出す
"""
from __future__ import annotations

import datetime as dt
import pathlib
import re
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import wbs_sheet as WS  # noqa: E402

CODE = "W5"
IMPL = "実装"
TOOL_FROM = ("設計", "要件の想定")   # wbs_plan.FROM_DESIGN・FROM_REQ と同じ


def s(v) -> str:
    return "" if v is None else str(v).strip()


def as_list(v) -> list:
    if v is None or v == "":
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


# ---------------------------------------------------------------- 行
class Node:
    __slots__ = ("id", "kind", "idx", "raw", "phase", "num", "name", "start", "end", "pos", "human", "fixed")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))

    def label(self) -> str:
        return f"{self.num} {self.name}".strip()


def phase_no(v, phases) -> str:
    key = s(v)
    for no, name, _, _ in phases:
        if key in (no, name):
            return no
    return ""


def item_dates(it: dict) -> tuple[dt.date | None, dt.date | None]:
    a, b = WS.to_date(it.get("start")), WS.to_date(it.get("end"))
    if a and b:
        return a, b
    ds = [WS.to_date(x.get(k)) for x in it.get("steps") or [] if isinstance(x, dict) for k in ("start", "end")]
    ds = [d for d in ds if d]
    return a or (min(ds) if ds else None), b or (max(ds) if ds else None)


def has_actual(it: dict) -> bool:
    if any(it.get(k) for k in ("actual_start", "actual_end")):
        return True
    return any(isinstance(x, dict) and (x.get("actual_start") or x.get("actual_end")) for x in it.get("steps") or [])


def has_step_dates(it: dict) -> bool:
    return any(isinstance(x, dict) and (x.get("start") or x.get("end")) for x in it.get("steps") or [])


def path_of(it: dict) -> tuple[str, str, str]:
    """WBS の Excel の組み分け（wbs_sheet.model と同じ）: 領域 → L2 作業範囲 → L3 タスク。"""
    return s(it.get("area")), s(it.get("scope")), s(it.get("task"))


def tree_keys(items: list[dict], phases) -> dict[int, tuple]:
    """wbs.items の添字 → (フェーズ番号, 領域の位置, 領域の中の L2 の位置, L3 の位置, L4 の位置)。どれも親の中で初めて出た順
    （WBS の Excel の行の順。領域は段ではないが、Excel は領域ごとに L2 をまとめる）。"""
    out: dict[int, tuple] = {}
    seen: dict[tuple, dict] = {}
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            continue
        ph = phase_no(it.get("phase"), phases)
        if not ph:
            continue
        p = path_of(it)
        pos = [ph]
        for lv in range(3):
            kids = seen.setdefault((ph,) + p[:lv], {})
            pos.append(kids.setdefault(p[lv], len(kids)))
        kids = seen.setdefault((ph,) + p, {})
        pos.append(kids.setdefault(i, len(kids)))
        out[i] = tuple(pos)
    return out


def nodes_of(plan: dict) -> tuple[dict[str, Node], list[Node], list[str]]:
    """(ID → 行, 全部の行, ID の重なりの知らせ)。wbs.items の key の無い行は「#添字」の ID（after からは指せない）。"""
    phases = WS.phases_of(plan)
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    items = wbs.get("items") if isinstance(wbs.get("items"), list) else []
    pos = tree_keys(items, phases)
    by_id: dict[str, Node] = {}
    all_: list[Node] = []
    dup: list[str] = []
    for i, r in enumerate(plan.get("schedule") or []):
        if not isinstance(r, dict) or not s(r.get("wbs")):
            continue
        no = s(r.get("wbs"))
        n = Node(id=no, kind="schedule", idx=i, raw=r, phase=no.split(".")[0], num=f"大日程 {no}",
                 name=s(r.get("label") or r.get("task")), start=WS.to_date(r.get("start")), end=WS.to_date(r.get("end")),
                 pos=(i,), human=True, fixed=True)
        all_.append(n)
        by_id.setdefault(no, n)
    nums = number_items(items, pos)
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            continue
        key = s(it.get("key"))
        a, b = item_dates(it)
        n = Node(id=key or f"#{i}", kind="item", idx=i, raw=it, phase=pos.get(i, ("",))[0], num=nums.get(i, ""),
                 name=" / ".join(x for x in (s(it.get("task")), s(it.get("deliverable"))) if x),
                 start=a, end=b, pos=pos.get(i), human=s(it.get("from")) not in TOOL_FROM,
                 fixed=has_actual(it) or has_step_dates(it))
        all_.append(n)
        if key:
            if key in by_id:
                dup.append(key)
            else:
                by_id[key] = n
        by_id.setdefault(f"#{i}", n)
    return by_id, all_, dup


def number_items(items: list, pos: dict[int, tuple]) -> dict[int, str]:
    """WBS の Excel の番号（「4-2-1-3」の形。wbs_sheet.number と同じ数え方: L2 は領域をまたいで通しで数える）。"""
    l2s: dict[str, set] = {}
    for p in pos.values():
        l2s.setdefault(p[0], set()).add((p[1], p[2]))
    out: dict[int, str] = {}
    for i, (ph, a, b, c, d) in pos.items():
        n2 = sorted(l2s[ph]).index((a, b)) + 1
        out[i] = f"{ph}-{n2}-{c + 1}-{d + 1}"
    return out


# ---------------------------------------------------------------- 前後関係
class Edge:
    __slots__ = ("pred", "succ", "why", "human")

    def __init__(self, pred: str, succ: str, why: str, human: bool):
        self.pred, self.succ, self.why, self.human = pred, succ, why, human


def human_edges(plan: dict, by_id: dict[str, Node], all_: list[Node]) -> tuple[list[Edge], list[str]]:
    edges, unknown = [], []
    for n in all_:
        refs = as_list(n.raw.get("after")) + (as_list(n.raw.get("depends_on")) if n.kind == "schedule" else [])
        for ref in refs:
            r = s(ref)
            if not r:
                continue
            if r not in by_id or r.startswith("#"):
                unknown.append(f"「{n.label()}」の after「{r}」が、詳細な WBS の行の key にも大日程の WBS 番号にも無い")
                continue
            if by_id[r] is n:
                unknown.append(f"「{n.label()}」の after が自分（{r}）を指す")
                continue
            edges.append(Edge(by_id[r].id, n.id, "人が書いた先行（after）", True))
    return edges, unknown


NORM = re.compile(r"[（(][^）)]*[）)]")


def norm_entity(name: str) -> str:
    t = NORM.sub("", s(name)).strip()
    for suf in ("のマスタ", "マスタ", "のデータ", "データ"):
        if t.endswith(suf) and len(t) > len(suf):
            return t[: -len(suf)]
    return t


def data_links(root: pathlib.Path, catalog: dict) -> tuple[dict[str, dict], dict[str, str]]:
    """データ（正規化した名前）→ {"name", "make": {機能: 出どころ}, "use": {機能: 出どころ}, "make_from": "設計"|"要件"}、機能 → 名前。"""
    import design_books as DB
    proj = WS_load(root / "project.yaml")
    m = DB.Model(root, catalog, ((proj or {}).get("project") or {}) if isinstance(proj, dict) else {})
    fname: dict[str, str] = {}
    by_name: dict[str, str] = {}
    for f in list(m.fr.values()) + m.items("functions"):
        fid = s(f.get("id"))
        if not fid:
            continue
        fname.setdefault(fid, s(f.get("label") or f.get("name")))
        for k in ("name", "label"):
            if s(f.get(k)):
                by_name.setdefault(s(f.get(k)), fid)
    for f in m.items("functions"):   # 設計の名前が先（文書に出る名前）
        if s(f.get("id")) and s(f.get("name")):
            fname[s(f.get("id"))] = s(f.get("name"))
    ents = {s(e.get("id")): s(e.get("name")) for e in m.entities}
    design: dict[str, dict] = {}
    for c in m.crud():
        e = ents.get(s(c.get("entity")), s(c.get("entity")))
        f, ops = s(c.get("fn")), s(c.get("ops")).upper()
        if not e or not f:
            continue
        d = design.setdefault(norm_entity(e), {"name": e, "make": {}, "use": {}})
        if "C" in ops:
            d["make"][f] = "設計の CRUD"
        if set(ops) & set("RUD"):
            d["use"][f] = f"設計の CRUD（{''.join(x for x in ops if x in 'RUD')}）"
    req: dict[str, dict] = {}
    for f in m.fr.values():
        if s(f.get("kind")) != "データ" or s(f.get("status")) == "削除":
            continue
        d = req.setdefault(norm_entity(s(f.get("name"))), {"name": s(f.get("label") or f.get("name")), "make": {}, "use": {}})
        for x in as_list(f.get("inputs")):
            if s(x) in by_name:
                d["make"][by_name[s(x)]] = f"機能要件のデータ「{d['name']}」"
        for x in as_list(f.get("outputs")):
            if s(x) in by_name:
                d["use"][by_name[s(x)]] = f"機能要件のデータ「{d['name']}」"
    out: dict[str, dict] = {}
    for k in sorted(set(design) | set(req)):   # 決まった順（同じ組に理由が 2 つあるとき、どちらを出すかを毎回同じにする）
        a, b = design.get(k), req.get(k)
        make = (a or {}).get("make") or (b or {}).get("make") or {}
        use = {**((b or {}).get("use") or {}), **((a or {}).get("use") or {})}
        out[k] = {"name": (a or b)["name"], "make": make, "use": use}
    return out, fname


def WS_load(p: pathlib.Path):
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    except yaml.YAMLError:
        return None


def derived_edges(root: pathlib.Path | None, plan: dict, catalog: dict | None, all_: list[Node]) -> tuple[list[Edge], list[str]]:
    """原本から導いた実装の行どうしの先行と、導けなかったことの知らせ。"""
    if root is None:
        return [], []
    import wbs_plan as WP
    pk = WP.phase_kinds(plan)
    if IMPL not in pk:
        return [], []
    impl = pk[IMPL]["phase"]
    catalog = catalog or WS_load(root / WP.CATALOG) or WS_load(WP.ROOT / WP.CATALOG) or {}
    links, fname = data_links(root, catalog)
    if not links:
        return [], []
    src = WP.Source(root, catalog, "design")
    items = [n for n in all_ if n.kind == "item" and n.phase == impl]
    biz: dict[str, str] = {}

    def rows_of(fid: str) -> list[Node]:
        out = [n for n in items if s(n.raw.get("key")) == f"impl:{fid}"]
        if fid not in biz:
            biz[fid] = src.business_of_fn(fid)
        b = biz[fid]
        if b and b != "共通":
            hum = [n for n in items if n.human and s(n.raw.get("scope"))]
            exact = [n for n in hum if s(n.raw.get("scope")) == b]
            out += exact or [n for n in hum if b.startswith(s(n.raw.get("scope"))) or s(n.raw.get("scope")).startswith(b)]
        return out

    edges: dict[tuple[str, str], Edge] = {}
    notes: list[str] = []
    for d in links.values():
        makers = sorted(d["make"])
        users = sorted(f for f in d["use"] if f not in d["make"])
        if not users:
            continue
        if len(makers) != 1:
            if makers:
                notes.append(f"「{d['name']}」を作る機能が {len(makers)} つ（{'・'.join(fname.get(f, f) for f in makers)}）あり、"
                             "使う機能の実装をどれの後にするかを決められない（要るなら after で書く）")
            continue
        g = makers[0]
        g_rows = rows_of(g)
        if not g_rows:
            notes.append(f"「{d['name']}」を作る「{fname.get(g, g)}」の実装の行が無い（使う機能の実装の先行を導けない）")
            continue
        for f in users:
            f_rows = rows_of(f)
            why = (f"「{fname.get(f, f)}」は「{d['name']}」を使う（{d['use'][f]}）。"
                   f"「{d['name']}」を作るのは「{fname.get(g, g)}」だけ（{d['make'][g]}）")
            for p in g_rows:
                if p in f_rows:
                    continue
                for q in f_rows:
                    if q in g_rows or q is p or same_unit(p, q):
                        continue
                    edges.setdefault((p.id, q.id), Edge(p.id, q.id, why, False))
    return list(edges.values()), notes


def same_unit(p: Node, q: Node) -> bool:
    """同じ L3（画面・帳票・バッチなどの単位。wbs_plan が作った行）の行どうし: 一緒に作るので前後を導かない。"""
    a, b = p.raw, q.raw
    return (s(a.get("from")) in TOOL_FROM and s(b.get("from")) in TOOL_FROM
            and (s(a.get("area")), s(a.get("scope")), s(a.get("task"))) == (s(b.get("area")), s(b.get("scope")), s(b.get("task"))))


def collect(plan: dict, root: pathlib.Path | None = None, catalog: dict | None = None) -> dict:
    by_id, all_, dup = nodes_of(plan)
    hum, unknown = human_edges(plan, by_id, all_)
    der, notes = derived_edges(root, plan, catalog, all_)
    seen = {(e.pred, e.succ) for e in hum}
    edges = hum + [e for e in der if (e.pred, e.succ) not in seen]
    return {"by_id": by_id, "nodes": all_, "dup": dup, "edges": edges, "unknown": unknown, "notes": notes}


def cycles(edges: list[Edge]) -> list[list[str]]:
    """輪（強く連結な成分で 2 つ以上の行）ごとに、輪の 1 周の ID の並び。"""
    g: dict[str, list[str]] = {}
    for e in edges:
        g.setdefault(e.pred, []).append(e.succ)
        g.setdefault(e.succ, [])
    idx, low, on, st, comps, c = {}, {}, set(), [], [], [0]

    def strong(v):
        stack = [(v, iter(g[v]))]
        idx[v] = low[v] = c[0]
        c[0] += 1
        st.append(v)
        on.add(v)
        while stack:
            u, it = stack[-1]
            nxt = next(it, None)
            if nxt is not None:
                if nxt not in idx:
                    idx[nxt] = low[nxt] = c[0]
                    c[0] += 1
                    st.append(nxt)
                    on.add(nxt)
                    stack.append((nxt, iter(g[nxt])))
                elif nxt in on:
                    low[u] = min(low[u], idx[nxt])
                continue
            stack.pop()
            if stack:
                low[stack[-1][0]] = min(low[stack[-1][0]], low[u])
            if low[u] == idx[u]:
                comp = []
                while True:
                    w = st.pop()
                    on.discard(w)
                    comp.append(w)
                    if w == u:
                        break
                if len(comp) > 1:
                    comps.append(comp)
    for v in list(g):
        if v not in idx:
            strong(v)
    out = []
    for comp in comps:   # 輪の 1 周を、成分の中だけを辿って作る
        cs = set(comp)
        start = sorted(comp)[0]
        path, cur, seen = [start], start, {start}
        while True:
            nxt = next((w for w in g[cur] if w in cs and (w == start or w not in seen)), None)
            if nxt is None or nxt == start:
                break
            path.append(nxt)
            seen.add(nxt)
            cur = nxt
        out.append(path)
    return out


# ---------------------------------------------------------------- 確かめ
def check(plan: dict, root: pathlib.Path | None = None, catalog: dict | None = None) -> list[tuple[str, str, str]]:
    """[(error|warn, W5, 中身)]。"""
    if not isinstance(plan, dict):
        return []
    c = collect(plan, root, catalog)
    out: list[tuple[str, str, str]] = []
    by_id = c["by_id"]
    for k in c["dup"]:
        out.append(("error", CODE, f"詳細な WBS に key「{k}」の行が 2 つある（after で指す行が決まらない）"))
    for msg in c["unknown"]:
        out.append(("error", CODE, msg))
    loops = cycles(c["edges"])
    in_loop = {x for lp in loops for x in lp}
    why = {(e.pred, e.succ): e.why for e in c["edges"]}
    for lp in loops:
        steps = [f"「{by_id[a].label()}」→「{by_id[b].label()}」（{why.get((a, b), '')}）" for a, b in zip(lp, lp[1:] + lp[:1])]
        out.append(("error", CODE, "前後関係が輪になっていて、どれも始められない: " + "・".join(steps)))
    for e in c["edges"]:
        p, q = by_id[e.pred], by_id[e.succ]
        if p.end and q.start and p.end > q.start:
            how = "wbs_plan.py deps --write で後ろへずらせる" if q.kind == "item" and not q.fixed else "人が直す（大日程・実績のある行・作業ごとに日付を書いた行）"
            out.append(("error", CODE, f"「{q.label()}」の予定の開始 {q.start} が、先に終わるはずの「{p.label()}」の予定の終了 {p.end} より前"
                                       f"（{e.why}）。{how}"))
        if e.pred in in_loop and e.succ in in_loop:
            continue
        if p.kind == q.kind and above(q, p):
            out.append(("warn", CODE, f"「{q.label()}」が、先に要る「{p.label()}」より上の行にある（{e.why}）。"
                                      + ("wbs_plan.py deps --write で並べ替えられる" if q.kind == "item" else "大日程の行は人が並べ替える")))
    return out


def above(q: Node, p: Node) -> bool:
    """q が p より上（Excel の並び。違うフェーズのシートどうしは比べない）。"""
    if q.kind == "item":
        return bool(q.pos and p.pos and q.pos[0] == p.pos[0] and q.pos[1:] < p.pos[1:])
    return q.pos < p.pos


# ---------------------------------------------------------------- 直し
def workdays(plan: dict) -> set[dt.date]:
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    out = set()
    for h in wbs.get("holidays") or []:
        d = WS.to_date(h.get("date") if isinstance(h, dict) else h)
        if d:
            out.add(d)
    return out


def is_work(d: dt.date, hol: set) -> bool:
    return d.weekday() < 5 and d not in hol


def next_work(d: dt.date, hol: set) -> dt.date:
    d += dt.timedelta(days=1)
    while not is_work(d, hol):
        d += dt.timedelta(days=1)
    return d


def count_work(a: dt.date, b: dt.date, hol: set) -> int:
    n, d = 0, a
    while d <= b:
        n += is_work(d, hol)
        d += dt.timedelta(days=1)
    return max(n, 1)


def add_work(a: dt.date, n: int, hol: set) -> dt.date:
    """a（営業日）を 1 日目として n 営業日目。"""
    d, k = a, 1
    while k < n:
        d = next_work(d, hol)
        k += 1
    return d


def plan_fix(plan: dict, root: pathlib.Path | None = None, catalog: dict | None = None) -> dict:
    """{"moves": [(行, 旧開始, 旧終了, 新開始, 新終了, 理由)], "kept": [(行, 理由)], "order": [items の添字の新しい並び],
    "reorders": [文], "loops": [...], "schedule": [大日程の破れの文], "notes": [...]}。"""
    c = collect(plan, root, catalog)
    by_id, edges = c["by_id"], c["edges"]
    loops = cycles(edges)
    in_loop = {x for lp in loops for x in lp}
    hol = workdays(plan)
    preds: dict[str, list[Edge]] = {}
    for e in edges:
        preds.setdefault(e.succ, []).append(e)
    # 日付: 輪の外の行を、先行から順に（トポロジカル順）
    order = topo([n.id for n in c["nodes"] if n.id not in in_loop], [e for e in edges if e.pred not in in_loop and e.succ not in in_loop])
    new = {n.id: (n.start, n.end) for n in c["nodes"]}
    moves, kept, sched = [], [], []
    for nid in order:
        n = by_id[nid]
        st, en = new[nid]
        if not st:
            continue
        need, why = None, None
        for e in preds.get(nid, []):
            pe = new[e.pred][1]
            if pe and pe > st and (need is None or next_work(pe, hol) > need):
                need, why = next_work(pe, hol), (by_id[e.pred], e.why)
        if need is None:
            continue
        if n.kind == "schedule":
            sched.append(f"大日程「{n.label()}」の開始 {st} が「{why[0].label()}」の終了より前（{why[1]}）。大日程は人が直す")
            continue
        if n.fixed:
            kept.append((n, "実績があるか作業ごとに予定の日付を書いた行なので動かさない（人が直す）"))
            continue
        span = count_work(st, en, hol) if en else 1
        ns = need
        ne = add_work(ns, span, hol) if en else None
        new[nid] = (ns, ne)
        ph = next((p for p in WS.phases_of(plan) if p[0] == n.phase), None)
        over = f"。フェーズ {ph[0]}「{ph[1]}」の終わり {ph[3]} を越える（期間か担当の割り振りを人が見直す）" if ph and ph[3] and ne and ne > ph[3] else ""
        moves.append((n, st, en, ns, ne, f"「{why[0].label()}」の後（{why[1]}）{over}"))
    # 並び
    items = (plan.get("wbs") or {}).get("items") or []
    seq, reorders, ops = reorder(items, c["nodes"], edges, in_loop)
    return {"moves": moves, "kept": kept, "order": seq, "ops": ops, "reorders": reorders, "loops": loops, "schedule": sched,
            "notes": c["notes"], "edges": edges, "by_id": by_id}


def topo(ids: list[str], edges: list[Edge]) -> list[str]:
    indeg = {i: 0 for i in ids}
    out_: dict[str, list[str]] = {i: [] for i in ids}
    for e in edges:
        if e.pred in indeg and e.succ in indeg:
            out_[e.pred].append(e.succ)
            indeg[e.succ] += 1
    rank = {i: k for k, i in enumerate(ids)}
    ready = sorted([i for i in ids if indeg[i] == 0], key=rank.get)
    res = []
    while ready:
        v = ready.pop(0)
        res.append(v)
        for w in out_[v]:
            indeg[w] -= 1
            if indeg[w] == 0:
                ready.append(w)
                ready.sort(key=rank.get)
    return res + [i for i in ids if i not in set(res)]


def reorder(items: list, nodes: list[Node], edges: list[Edge], in_loop: set) -> tuple[list[int], list[str], list]:
    """wbs.items の新しい並び（添字）・何を動かしたかの文・動かし方 [(動かす行の添字, この行の直前へ)]。
    同じ親（フェーズ → 領域 → 作業範囲 → タスク）の中で、先行を含む組を上へ。動くのは前へ出す組だけ。"""
    nid = {n.id: n for n in nodes}
    msgs: list[str] = []
    ops: list[tuple[list[int], int]] = []
    seq = list(range(len(items)))
    phase_of = {n.idx: n.pos[0] for n in nodes if n.kind == "item" and n.pos}
    key_of = {i: path_of(items[i]) + (i,) for i in phase_of}
    # 親 → 子どうしの「先に」の組
    cons: dict[tuple, list[tuple]] = {}
    for e in edges:
        if e.pred in in_loop and e.succ in in_loop:
            continue
        p, q = nid[e.pred], nid[e.succ]
        if p.kind != "item" or q.kind != "item" or p.idx not in phase_of or q.idx not in phase_of or phase_of[p.idx] != phase_of[q.idx]:
            continue
        kp, kq = key_of[p.idx], key_of[q.idx]
        lv = next(n for n in range(4) if kp[n] != kq[n])
        cons.setdefault((phase_of[p.idx],) + kp[:lv], []).append((kp[lv], kq[lv]))
    names = ("領域", "作業範囲", "タスク", "成果物")
    for parent in sorted(cons, key=len):   # 上の段の親から
        ph, pre = parent[0], parent[1:]
        lv = len(pre)

        def member(i, ph=ph, pre=pre, lv=lv):
            return phase_of.get(i) == ph and key_of[i][:lv] == pre

        keys = list(dict.fromkeys(key_of[i][lv] for i in seq if member(i)))
        want = topo_keys(keys, [(a, b) for a, b in cons[parent] if a != b])
        if want == keys:
            continue
        moved = [k for k in want if want.index(k) < keys.index(k)]
        show = [(s(items[k].get("deliverable")) or s(items[k].get("task"))) if lv == 3 else (k or "（空）") for k in moved]
        msgs.append(f"フェーズ {ph}" + "".join(f"・{x}" for x in pre if x) + f": {names[lv]}「" + "」「".join(show) + "」を上へ動かした（先に要る作業を上に）")
        seq = move_groups(seq, member, lambda i, lv=lv: key_of[i][lv], want, ops)
    return seq, msgs, ops


def move_groups(seq: list[int], member, key, want: list, ops: list) -> list[int]:
    """seq（行の添字）の中で member の行の組（key）が初めて出る順を want にそろえる。動かすのは前へ出す組の行だけで、
    それを、先に出ている組の最初の行の直前へ入れる（ほかの行の位置は変えない）。"""
    for _ in range(len(want) + 1):
        firsts = list(dict.fromkeys(key(i) for i in seq if member(i)))
        k = next((n for n, (a, b) in enumerate(zip(firsts, want)) if a != b), None)
        if k is None:
            return seq
        d, c = want[k], firsts[k]
        mv = [i for i in seq if member(i) and key(i) == d]
        rest = [i for i in seq if not (member(i) and key(i) == d)]
        at = next(n for n, i in enumerate(rest) if member(i) and key(i) == c)
        ops.append((mv, rest[at]))
        seq = rest[:at] + mv + rest[at:]
    return seq


def topo_keys(keys: list, pairs: list[tuple]) -> list:
    """元の並びをなるべく保つ順: 前から並べ、先に要るものがまだなら、その直前に先に要るものを持ってくる（動くのは先行だけ）。
    輪になる組は、輪のところで止めて元の並びのまま。"""
    rank = {k: i for i, k in enumerate(keys)}
    pre: dict = {k: [] for k in keys}
    for a, b in set(pairs):
        pre[b].append(a)
    res, done, busy = [], set(), set()

    def place(k):
        if k in done or k in busy:
            return
        busy.add(k)
        for p in sorted(pre[k], key=rank.get):
            place(p)
        busy.discard(k)
        done.add(k)
        res.append(k)

    for k in keys:
        place(k)
    return res


# ---------------------------------------------------------------- 書き込み（コメントと書き方を崩さない）
DATE_RE = r"(['\"]?)(\d{4}-\d{2}-\d{2})\1"


def items_region(lines: list[str]) -> tuple[int, int, str] | None:
    """wbs: の下の items: の行の範囲（items の次の行, 終わりの次の行, 行の字下げ）。"""
    top = re.compile(r"^([A-Za-z_][\w-]*):")
    at = next((i for i, ln in enumerate(lines) if ln.startswith("wbs:")), None)
    if at is None:
        return None
    end = next((i for i in range(at + 1, len(lines)) if top.match(lines[i])), len(lines))
    it = next((i for i in range(at + 1, end) if re.match(r"^\s+items:\s*(#.*)?$", lines[i])), None)
    if it is None:
        return None
    base = len(lines[it]) - len(lines[it].lstrip())
    stop = next((i for i in range(it + 1, end) if lines[i].strip() and not lines[i].lstrip().startswith(("#", "-"))
                 and len(lines[i]) - len(lines[i].lstrip()) <= base), end)
    first = next((i for i in range(it + 1, stop) if lines[i].lstrip().startswith("- ")), None)
    if first is None:
        return None
    return it + 1, stop, lines[first][: len(lines[first]) - len(lines[first].lstrip())]


def chunks(lines: list[str], a: int, b: int, ind: str) -> list[tuple[str, list[str]]]:
    """[("item"|"fixed", 行)]。行の続き（字下げが深い行）は行に含める。浅いコメントと空行は動かさない。"""
    out: list[tuple[str, list[str]]] = []
    pend: list[str] = []
    for ln in lines[a:b]:
        if ln.startswith(ind + "- "):
            if pend:
                out.append(("fixed", pend))
                pend = []
            out.append(("item", [ln]))
        elif ln.strip() and len(ln) - len(ln.lstrip()) > len(ind) and out and out[-1][0] == "item":
            out[-1][1].extend(pend + [ln])
            pend = []
        else:
            pend.append(ln)
    if pend:
        out.append(("fixed", pend))
    return out


def set_date(text: str, key: str, old: dt.date, new: dt.date, ind: str) -> tuple[str, bool]:
    """行の文字の中で、行の直下の key（start・end）の日付だけを替える（作業の steps の中の日付は替えない）。"""
    flow = text.lstrip().startswith("- {")
    pat = re.compile(r"(?<![\w])" + key + r":\s*" + DATE_RE)
    for m in pat.finditer(text):
        if m.group(2) != old.isoformat() or not top_level(text, m.start(), ind, flow):
            continue
        q = m.group(1)
        return text[: m.start(2) - len(q)] + f"{q}{new.isoformat()}{q}" + text[m.end(2) + len(q):], True
    return text, False


def top_level(text: str, at: int, ind: str, flow: bool) -> bool:
    """at の位置が行の直下の鍵か。流れの形（- {...}）は括弧の深さが 1、ブロックの形は括弧の外で字下げが行の鍵の位置。"""
    d, q = 0, None
    for ch in text[:at]:
        if q:
            if ch == q:
                q = None
            continue
        if ch in "'\"":
            q = ch
        elif ch in "{[":
            d += 1
        elif ch in "}]":
            d -= 1
    if flow:
        return d == 1
    if d:
        return False
    line = text[text.rfind("\n", 0, at) + 1:at]
    return line == ind + "- " or line == " " * (len(ind) + 2)


def write(path: pathlib.Path, fx: dict) -> tuple[int, int, list[str]]:
    """(日付を動かした行の数, 並びを替えた行の数, 書けなかったことの文)。"""
    lines = path.read_text(encoding="utf-8").splitlines()
    reg = items_region(lines)
    if reg is None:
        return 0, 0, ["wbs.items の行が見つからない（書かなかった）"]
    a, b, ind = reg
    ch = chunks(lines, a, b, ind)
    item_chunks = [i for i, (k, _) in enumerate(ch) if k == "item"]
    plan = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    n_items = len((plan.get("wbs") or {}).get("items") or [])
    if len(item_chunks) != n_items:
        return 0, 0, [f"wbs.items の行の数（{n_items}）と書き方の上の行の数（{len(item_chunks)}）が合わない（書かなかった）"]
    fail, moved = [], 0
    for n, os_, oe, ns, ne, _ in fx["moves"]:
        k = item_chunks[n.idx]
        text = "\n".join(ch[k][1])
        text, ok1 = set_date(text, "start", os_, ns, ind)
        ok2 = True
        if oe and ne:
            text, ok2 = set_date(text, "end", oe, ne, ind)
        if ok1 and ok2:
            ch[k] = ("item", text.split("\n"))
            moved += 1
        else:
            fail.append(f"「{n.label()}」の日付の書き方が読めず、直さなかった")
    # 並び: 「この行たちを、あの行の直前へ」を順に当てる（浅いコメントと空行は動かさない）
    tokens: list = [("fixed", body) if k == "fixed" else ("item", item_chunks.index(n)) for n, (k, body) in enumerate(ch)]
    bodies = {i: ch[k][1] for i, k in enumerate(item_chunks)}
    for mv, before in fx["ops"]:
        tokens = [x for x in tokens if not (x[0] == "item" and x[1] in mv)]
        at = next(n for n, x in enumerate(tokens) if x == ("item", before))
        tokens[at:at] = [("item", i) for i in mv]
    reordered = len({i for mv, _ in fx["ops"] for i in mv})
    ch = [(k, v if k == "fixed" else bodies[v]) for k, v in tokens]
    lines[a:b] = [ln for _, body in ch for ln in body]
    path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
    after = yaml.safe_load(path.read_text(encoding="utf-8"))   # 壊していないことを確かめる
    assert isinstance(after, dict) and len((after.get("wbs") or {}).get("items") or []) == n_items
    return moved, reordered, fail


# ---------------------------------------------------------------- 表示
def run(root: pathlib.Path, do_write: bool, plan_rel: str) -> int:
    path = root / plan_rel
    plan = WS_load(path)
    if not isinstance(plan, dict):
        print(f"wbs_plan deps: PJ 計画の原本が無い（{plan_rel}）", file=sys.stderr)
        return 1
    fx = plan_fix(plan, root)
    found = check(plan, root)
    errs = [m for lv, _, m in found if lv == "error"]
    warns = [m for lv, _, m in found if lv == "warn"]
    hum = sum(e.human for e in fx["edges"])
    print(f"wbs_plan deps: 前後関係 {len(fx['edges'])} 組（人が書いた after {hum}・原本から導いた {len(fx['edges']) - hum}）。"
          f"破れ: エラー {len(errs)}・並びの警告 {len(warns)}")
    for m in errs[:40]:
        print(f"  エラー: {m}")
    if len(errs) > 40:
        print(f"  ほか {len(errs) - 40} 件")
    for m in warns[:20]:
        print(f"  警告: {m}")
    if len(warns) > 20:
        print(f"  ほか {len(warns) - 20} 件")
    for m in fx["notes"]:
        print(f"  導けなかった: {m}")
    print(f"  直す案: 日付を後ろへずらす行 {len(fx['moves'])}・並べ替え {len(fx['reorders'])} か所")
    for n, os_, oe, ns, ne, why in fx["moves"]:
        tag = "【人が書いた日付】" if n.human else ""
        print(f"  ずらす{tag}: 「{n.label()}」 {os_}〜{oe} → {ns}〜{ne}（{why}）")
    for n, why in fx["kept"]:
        print(f"  動かさない: 「{n.label()}」 {why}")
    for m in fx["reorders"]:
        print(f"  並べ替え: {m}")
    for m in fx["schedule"]:
        print(f"  大日程（直さない）: {m}")
    if fx["loops"]:
        print(f"  輪になっている組が {len(fx['loops'])} つあり、その行は直さない（after を直す）")
    if not do_write:
        if fx["moves"] or fx["reorders"]:
            print("  （--write で plan.yaml に書く）")
        return 1 if errs else 0
    n_mv, n_ro, fail = write(path, fx)
    for m in fail:
        print(f"  書けなかった: {m}")
    human = [n for n, *_ in fx["moves"] if n.human]
    print(f"  書いた: {plan_rel} の {n_mv} 行の日付を後ろへずらし、{n_ro} 行を上へ動かした"
          + (f"。人が書いた日付を {len(human)} 行動かした（確かめる）" if human else ""))
    rest = [m for lv, _, m in check(WS_load(path), root) if lv == "error"]
    print(f"  直した後の破れ: エラー {len(rest)} 件" + ("（実績のある行・大日程・輪は人が直す）" if rest else ""))
    return 0
