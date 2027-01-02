#!/usr/bin/env python3
"""wbs_deps — WBS の作業の前後関係（先に終わっていないと始められない作業）を確かめ、直す（オーナー指摘 110・2026-12-20）。

目的は、出来上がった WBS（plan.yaml と Excel）に前後関係の矛盾が無いこと。前後関係は全部のフェーズの行と、フェーズをまたぐ行どうしに効かせる。

前後関係の集め方:
1. 人が書いた先行: 行の `after: [先に終わる行の ID…]`。導いた先行が実務に合わないときは `not_after: [ID…]` で外す（並行で始めてよい等）
   - 詳細な WBS（plan.yaml の wbs.items）の行の ID は `key`（wbs_plan が作った行は「impl:FN-001」の形。人の行は任意の名前を書く）
   - 大日程（schedule）の行の ID は WBS 番号（"3.6" など）。wbs.items の行から大日程の行を指してもよい
   - schedule の行は前の書き方の `depends_on` も after として読む
2. 文書のつながり: 文書の目録（documents.yaml）の feeds（ある文書を元にする次の文書）で、元の文書の行が終わってから次の文書の行に入る。
   - 行 → 文書: 行の成果物（deliverable）が文書の ID か、文書の名前か、「文書の名前（…）」（章や対象を括弧で足した形）
   - 元の文書の行が前のフェーズ（同じフェーズなら wbs_plan の工程の順で前: 基本設計 → 詳細設計 → 実装 → 結合テスト → 総合テスト）のときだけ。
     同じフェーズの同じ工程の文書どうしは章ごとに並行で進めるのが普通なので、導かない（要るなら after）
   - 両方の行に作業範囲（scope）があって違う業務なら導かない（受注の要件 → 出荷の設計 は先行にしない。「共通」はどれにも当たる）
   - 待つのは元の文書の行の最後の作業（客先の承認・指摘の修正）まで（オーナー確認 2026-12-20）
3. フェーズゲート: 大日程のフェーズ（一番上の段）の after に承認の行（gate を持つ行）があれば、そのフェーズの全部の行はゲートの行の後
4. データ（実装の行だけ）: 機能 F が使う（読む・変える・消す）データ E を作る機能が G だけなら、F の実装の行は G の実装の行の後。
   データの作り手と使い手は設計の CRUD（crud.yaml）と、機能要件のデータの行（kind: データ の inputs・outputs）から引く。
   名前は「（…）」と末尾の「のマスタ」「マスタ」「のデータ」「データ」を除いて突き合わせる。作り手は設計の CRUD にあればそれだけ、
   無ければ機能要件から。作り手が 2 つ以上なら導かない。機能 → 行は wbs_plan が作った impl:FN-… の行。それが無い機能だけ、
   実装のフェーズの人の行のうち作業範囲が機能の業務と同じもの（無ければ頭が当たるもの）。両方を受け持つ行と、wbs_plan が作った
   同じ L4 の行どうしは見ない
5. テストの段（単体 → 結合 → 総合）: wbs_plan が作った結合テストの行（it:）は同じ作業範囲の実装の行（impl:。単体テストの実施まで）の後、
   総合テストの行（st:）は同じ作業範囲の結合テストの行の後（無ければ全部の結合テストの後）
6. 行の中の作業（L6）の順: 作成 → 内部レビュー → 内部指摘の修正 → 客先レビュー → 客先指摘の修正（wbs.steps と、wbs_plan の工程ごとの並び）

確かめ（spec_check の W5）:
- エラー: 先行の予定の終了 > 後続の予定の開始（同じ日はよい）・前後関係の輪・after の ID が無い・同じ key の行が 2 つ・
  L6 の作業の並びが逆・前の作業の予定の終了 > 次の作業の予定の開始（作業ごとに日付を書いた行）
- 警告: 後続の行が先行の行より上にある（WBS の Excel の並び。wbs.items は Excel と同じ組み分けで同じ領域の中だけ、schedule は書いた順）

直し（wbs_plan.py deps --write。from-design・from-requirements の --write の後にも自動で回し、作った行を最初から矛盾なく置く）:
- wbs.items の行だけを直す（大日程 schedule は人が直す。見せるだけ）
- 並び: 同じ親（フェーズ → 領域 → 作業範囲 → タスク）の中で、先行を含む組を、それを要る組の最初の行の直前へ動かす
  （違う領域どうしは並行に進む組なので、並びは見ない）
- 日付: 破れのある前後のつながり（行どうしの先行でつながる組）の中で、
  - wbs_plan が仮に置いた行（from: 設計・要件の想定・目録。実績なし。多くはフェーズ全体の期間）は、期間を保たず、フェーズの窓の中で前後関係の順に
    割り付け直す: 開始は先行の後、長さは「置く日からフェーズの終わりまでの営業日 × 行の重み ÷ そこから後ろへ続く鎖の重みの合計」
    （今の終わりより後へは伸ばさない）。重みは見積の作業日数の標準（estimate.yaml の work_days.types）。無ければ 1（等分）
  - 人が書いた行は、先行の予定の終了の次の営業日（土日と wbs.holidays を除く）へ後ろにずらす案を知らせるだけ。--move-human のときだけ書く
    （期間〔営業日の数〕は保つ。前へは動かさない）
  - それでもフェーズの終わりを越える行があれば、その行と後ろへ続く行は書かず、「計画がフェーズに入りきらない」とエラーで知らせる
  - 作業ごとに日付を書いた行は、日付を書いた作業を前の作業の後ろへずらす（期間は保つ）。行ごとは動かさない
  - 実績のある行・作業は動かさず、知らせる
"""
from __future__ import annotations

import datetime as dt
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import source_yaml as yaml  # noqa: E402
import wbs_sheet as WS  # noqa: E402

CODE = "W5"
IMPL = "実装"
TOOL_FROM = ("設計", "要件の想定", "目録")   # wbs_plan.FROM_DESIGN・FROM_REQ・FROM_CATALOG と同じ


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
    """WBS の Excel の組み分け（wbs_sheet.model と同じ）: L2 領域 → L3 作業範囲 → L4 タスク。"""
    return s(it.get("area")), s(it.get("scope")), s(it.get("task"))


def tree_keys(items: list[dict], phases) -> dict[int, tuple]:
    """wbs.items の添字 → (フェーズ番号, L2 領域の位置, L3 作業範囲の位置, L4 タスクの位置, L5 成果物の位置)。どれも親の中で初めて出た順
    （WBS の Excel の行の順）。"""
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
    """WBS の Excel の L5（成果物）の番号（「4-2-1-1-3」の形。wbs_sheet.number と同じ数え方）。"""
    return {i: "-".join([str(ph)] + [str(n + 1) for n in rest]) for i, (ph, *rest) in pos.items()}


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


def data_links(root: pathlib.Path, catalog: dict) -> tuple[dict[str, dict], dict[str, str], object]:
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
    return out, fname, m


def business_of(m, fid: str) -> str:
    """機能の業務の名前（wbs_plan の L2・業務ごとの基本設計書と同じ決め方: design_books の Model.business_of。
    機能要件の業務要件の業務 → 画面の業務、名前に「マスタ」を含む業務は画面ごと。どこにも入らなければ「共通」）。"""
    return business_names(m, fid)[0]


def business_names(m, fid: str) -> list[str]:
    """機能の業務の名前の候補（先のものほど細かい）: 業務ごとの基本設計書の業務（設計の機能 → 要件の機能要件の順に引く）、
    画面ごとに分けた業務なら元の要件の業務、機能要件の業務要件の業務。どれも無ければ ["共通"]。
    人の行は要件の業務の単位（「マスタ」）で書かれていることがあるので、細かい名前で当たらなければ次の名前で探す。"""
    import design_books as DB
    out: list[str] = []

    def add(name):
        if s(name) and s(name) not in out:
            out.append(s(name))
    g = m.business_of(fid, "design") if m.items("functions") else None
    g = g or m.business_of(fid, "req")
    if g:
        add(g["name"])
        add((m.bp.get(s(g.get("bp"))) or {}).get("name"))
    for b in DB.as_list((m.fr.get(fid) or {}).get("br")):
        add((m.bp.get(s((m.br.get(s(b)) or {}).get("process"))) or {}).get("name"))
    return out or ["共通"]


def WS_load(p: pathlib.Path):
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    except yaml.YAMLError:
        return None


def derived_edges(root: pathlib.Path | None, plan: dict, catalog: dict | None, all_: list[Node],
                  by_id: dict[str, Node] | None = None) -> tuple[list[Edge], list[str]]:
    """原本から導いた先行（ゲート → 文書のつながり → データの順。同じ組は先のものの理由）と、導けなかったことの知らせ。"""
    import wbs_plan as WP
    if root is not None and not catalog:
        catalog = WS_load(root / WP.CATALOG) or WS_load(WP.ROOT / WP.CATALOG) or {}
    edges = gate_edges(plan, all_) + test_edges(all_)
    de, dn = doc_edges(plan, catalog or {}, all_)
    da, notes = data_edges(root, plan, catalog or {}, all_)
    return edges + de + da, dn + notes


def phase_rank(plan: dict) -> dict[str, int]:
    return {no: i for i, (no, *_) in enumerate(WS.phases_of(plan))}


def stage_of(n: Node) -> int | None:
    """wbs_plan が作った行の工程の順（wbs_plan.KINDS の順。フェーズの原本の順）。人の行は None。"""
    import wbs_plan as WP
    k = s(n.raw.get("key"))
    vals = list(WP.PREFIX.values())
    pre = k.split(":")[0] if ":" in k else ""
    return vals.index(pre) if pre in vals and s(n.raw.get("from")) in TOOL_FROM else None


def earlier(p: Node, q: Node, rank: dict[str, int]) -> bool:
    """p の行が q の行より前の工程か（前のフェーズ。同じフェーズなら wbs_plan の工程の順で前）。"""
    a, b = rank.get(p.phase), rank.get(q.phase)
    if a is None or b is None:
        return False
    if a != b:
        return a < b
    sp, sq = stage_of(p), stage_of(q)
    return sp is not None and sq is not None and sp < sq


def same_scope(p: Node, q: Node) -> bool:
    a, b = s(p.raw.get("scope")), s(q.raw.get("scope"))
    return not a or not b or "共通" in (a, b) or a == b or a.startswith(b) or b.startswith(a)


def doc_of(it: dict, docs: list[tuple[str, str]]) -> str:
    """行の成果物 → 文書の ID（行の doc・ID そのもの・名前・「名前（…）」。長い名前が先）。当たらなければ空。"""
    if any(s(it.get("doc")) == did for did, _ in docs):
        return s(it.get("doc"))
    d = s(it.get("deliverable"))
    if not d:
        return ""
    best = ("", "")
    for did, name in docs:
        if d == did:
            return did
        if name and (d == name or d.startswith(name + "（") or d.startswith(name + "(")) and len(name) > len(best[1]):
            best = (did, name)
    return best[0]


def doc_edges(plan: dict, catalog: dict, all_: list[Node]) -> tuple[list[Edge], list[str]]:
    """文書の目録の feeds から: 元の文書の行（前の工程）が終わってから、次の文書の行に入る。"""
    docs_raw = [d for d in (catalog.get("documents") or []) if isinstance(d, dict) and s(d.get("id"))]
    docs = [(s(d["id"]), s(d.get("name"))) for d in docs_raw]
    name = dict(docs)
    rank = phase_rank(plan)
    rows: dict[str, list[Node]] = {}
    for n in all_:
        if n.kind == "item":
            did = doc_of(n.raw, docs)
            if did:
                rows.setdefault(did, []).append(n)
    edges: dict[tuple[str, str], Edge] = {}
    for d in docs_raw:
        a = s(d["id"])
        for f in as_list(d.get("feeds")):
            b = s(f.get("to") if isinstance(f, dict) else f)
            what = s(f.get("what")) if isinstance(f, dict) else ""
            why = (f"「{name.get(b, b)}」は「{name.get(a, a)}」を元にする" + (f"（{what}）" if what else "")
                   + "。元の文書は最後の作業（客先の承認と指摘の修正）まで終えてから")
            for p in rows.get(a, []):
                for q in rows.get(b, []):
                    if p is not q and earlier(p, q, rank) and same_scope(p, q):
                        edges.setdefault((p.id, q.id), Edge(p.id, q.id, why, False))
    return list(edges.values()), []


def test_edges(all_: list[Node]) -> list[Edge]:
    """テストの段（実装と単体テスト → 内部結合 → 外部結合 → 総合 → 受入。順はフェーズの原本）: 実装の次の段の行は、同じ業務（作業範囲）の
    実装の行（単体テストの実施まで）の後。その先の段の行は、同じ業務の前の段の行の後（同じ業務の行が無ければ、前の段の全部の行の後）。
    行の無い段は飛ばす。wbs_plan が作った行で見る。"""
    import wbs_phases as WPH
    import wbs_plan as WP
    by_stage: dict[str, list[Node]] = {}
    for n in all_:
        if n.kind == "item" and s(n.raw.get("from")) in TOOL_FROM and ":" in s(n.raw.get("key")):
            by_stage.setdefault(s(n.raw["key"]).split(":")[0], []).append(n)
    impl = WP._BY["impl"]
    tests = {p["name"] for p in WPH.load_phases() if p.get("test")}
    chain = [k for k in WP.KINDS if k == impl or k in tests]

    def scope(n):
        return s(n.raw.get("scope"))

    out = []
    prev, prev_kind = [], ""
    for k in chain:
        cur = by_stage.get(WP.PREFIX[k], [])
        if not cur:
            continue
        if prev_kind == impl:
            for q in cur:
                for p in [p for p in prev if scope(p) == scope(q)]:
                    out.append(Edge(p.id, q.id, f"{k}（{scope(q)}）は、同じ業務の実装と単体テストが終わってから", False))
        elif prev:
            for q in cur:
                ps = [p for p in prev if scope(p) == scope(q)] or prev
                for p in ps:
                    out.append(Edge(p.id, q.id, f"{k}は、" + (f"同じ業務（{scope(q)}）の" if scope(p) == scope(q) else "")
                                    + f"{prev_kind}が終わってから", False))
        prev, prev_kind = cur, k
    return out


def gate_edges(plan: dict, all_: list[Node]) -> list[Edge]:
    """大日程のフェーズの after にフェーズゲート（gate を持つ行）があれば、そのフェーズの全部の行はゲートの後。"""
    gates = {n.id: n for n in all_ if n.kind == "schedule" and s(n.raw.get("gate"))}
    tops = {n.id: n for n in all_ if n.kind == "schedule" and "." not in n.id}
    out = []
    for n in all_:
        if n.kind != "item" or n.phase not in tops:
            continue
        top = tops[n.phase]
        for ref in as_list(top.raw.get("after")) + as_list(top.raw.get("depends_on")):
            g = gates.get(s(ref))
            if g:
                out.append(Edge(g.id, n.id, f"フェーズ「{top.name}」は「{g.name}」（承認のタグ {s(g.raw.get('gate'))}）の後に始める", False))
    return out


def data_edges(root: pathlib.Path | None, plan: dict, catalog: dict, all_: list[Node]) -> tuple[list[Edge], list[str]]:
    """原本のデータの作り手と使い手から導いた、実装の行どうしの先行と、導けなかったことの知らせ。"""
    if root is None:
        return [], []
    import wbs_plan as WP
    pk = WP.phase_kinds(plan)
    if IMPL not in pk:
        return [], []
    impl = pk[IMPL]["phase"]
    links, fname, model = data_links(root, catalog)
    if not links:
        return [], []
    items = [n for n in all_ if n.kind == "item" and n.phase == impl]
    biz: dict[str, list[str]] = {}

    def rows_of(fid: str) -> list[Node]:
        out = [n for n in items if s(n.raw.get("key")) == f"impl:{fid}"]
        if out:   # wbs_plan が作った機能ごとの行があれば、それで見る（同じ業務の人の大まかな行とは重なるので使わない）
            return out
        if fid not in biz:
            biz[fid] = business_names(model, fid)
        hum = [n for n in items if n.human and s(n.raw.get("scope"))]
        for b in biz[fid]:   # 業務の名前 → 画面ごとに分けた業務なら元の要件の業務の名前
            if not b or b == "共通":
                continue
            exact = [n for n in hum if s(n.raw.get("scope")) == b]
            out += exact or [n for n in hum if b.startswith(s(n.raw.get("scope"))) or s(n.raw.get("scope")).startswith(b)]
            if out:
                break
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
    off = {(by_id[s(r)].id, n.id) for n in all_ for r in as_list(n.raw.get("not_after")) if s(r) in by_id}
    for n in all_:
        for r in as_list(n.raw.get("not_after")):
            if s(r) and s(r) not in by_id:
                unknown.append(f"「{n.label()}」の not_after「{s(r)}」が、詳細な WBS の行の key にも大日程の WBS 番号にも無い")
    edges = list(hum)
    for e in der:
        if (e.pred, e.succ) not in seen and (e.pred, e.succ) not in off:
            seen.add((e.pred, e.succ))
            edges.append(e)
    return {"by_id": by_id, "nodes": all_, "dup": dup, "edges": edges, "unknown": unknown, "notes": notes,
            "steps": step_issues(plan, all_)}


# ---------------------------------------------------------------- 行の中の作業（L5）の順
ROUND = re.compile(r"[（(]\s*(\d+)\s*回目\s*[）)]\s*$")


def step_orders(plan: dict) -> list[list[str]]:
    import wbs_plan as WP
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    seqs = [list(wbs.get("steps") or WS.DEFAULT_STEPS)] + [list(v["steps"]) for v in WP.KIND_STEPS.values()]
    return [q for i, q in enumerate(seqs) if q not in seqs[:i]]


def step_key(name: str, order: list[str]) -> tuple[int, int] | None:
    m = ROUND.search(name)
    base = ROUND.sub("", name).strip()
    return (int(m.group(1)) if m else 1, order.index(base)) if base in order else None


def step_issues(plan: dict, all_: list[Node]) -> dict:
    """{"order": [(行, 文)], "dates": [(行, 前の作業の添字, 次の作業の添字, 前の作業, 次の作業)]}。
    並び: 行の作業の名前を、いちばん多く当たる既定の並び（wbs.steps と wbs_plan の工程ごとの並び）で比べる（「（2 回目）」は 2 周目）。
    日付: 前の作業の予定の終了 > 次の作業の予定の開始（どちらかに日付を書いたときだけ。割り振りだけなら重ならない）。"""
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    orders = step_orders(plan)
    out = {"order": [], "dates": []}
    for n in all_:
        steps = n.raw.get("steps") if n.kind == "item" else None
        if not isinstance(steps, list) or len(steps) < 2:
            continue
        names = [s(x.get("step")) if isinstance(x, dict) else s(x) for x in steps]
        order = max(orders, key=lambda q: sum(ROUND.sub("", x).strip() in q for x in names))
        best = None
        for nm in names:
            k = step_key(nm, order)
            if k is None:
                continue
            if best and k < best[1]:
                out["order"].append((n, f"「{n.label()}」の作業の並びで「{nm}」が「{best[0]}」の後に書かれている（{' → '.join(order)} の順）。"
                                        "作業の並びを人が直す"))
            elif not best or k >= best[1]:
                best = (nm, k)
        ex = WS.expand(n.raw, wbs)
        for i in range(1, len(ex)):
            a, b = ex[i - 1], ex[i]
            if a["end"] and b["start"] and a["end"] > b["start"] and (a["explicit"] or b["explicit"]):
                out["dates"].append((n, i - 1, i, a, b))
    return out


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
    """[(error|warn, W5 か W6, 中身)]。"""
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
        pe = p.end
        if pe and q.start and pe > q.start:
            if q.kind != "item" or q.fixed:
                how = "人が直す（大日程・実績のある行・作業ごとに日付を書いた行）"
            elif q.human:
                how = "wbs_plan.py deps --write --move-human で後ろへずらせる（人が書いた日付）"
            else:
                how = "wbs_plan.py deps --write で置き直せる"
            out.append(("error", CODE, f"「{q.label()}」の予定の開始 {q.start} が、先に終わるはずの「{p.label()}」の予定の終了 {pe} より前"
                                       f"（{e.why}）。{how}"))
        if e.pred in in_loop and e.succ in in_loop:
            continue
        if p.kind == q.kind and above(q, p):
            out.append(("warn", CODE, f"「{q.label()}」が、先に要る「{p.label()}」より上の行にある（{e.why}）。"
                                      + ("wbs_plan.py deps --write で並べ替えられる" if q.kind == "item" else "大日程の行は人が並べ替える")))
    for n, msg in c["steps"]["order"]:
        out.append(("error", CODE, msg))
    for n, i, j, a, b in c["steps"]["dates"]:
        how = "wbs_plan.py deps --write で後ろへずらせる" if b["explicit"] and not (b["actual_start"] or b["actual_end"]) else "人が直す"
        out.append(("error", CODE, f"「{n.label()}」の作業「{b['step']}」の予定の開始 {b['start']} が、前の作業「{a['step']}」の予定の終了 {a['end']} より前。{how}"))
    out += [("warn", DUP_CODE, m) for m in overlaps(plan, c["nodes"])]
    return out


DUP_CODE = "W6"


def overlaps(plan: dict, nodes: list[Node]) -> list[str]:
    """W6: 同じフェーズ・同じ作業範囲（業務）に、人が書いた行と wbs_plan が作った行（key が impl: など）の両方がある → 二重に数えている疑い。
    作業範囲は同じ名前か、片方がもう片方の頭に当たるもの（「マスタ」と「マスタの管理」）。「共通」は比べない。人の行を消すかまとめるのは人が決める。
    人の行と作った行の間に after を書いてあれば、役割を分けてあるので数えない。移行のリハーサルの回は、リハーサルと書いた人の行とだけ比べる。"""
    import wbs_plan as WP
    label = {no: name for no, name, _, _ in WS.phases_of(plan)}
    tool: dict[str, list[Node]] = {}
    human: dict[str, list[Node]] = {}
    for n in nodes:
        if n.kind != "item" or s(n.raw.get("scope")) in ("", "共通"):   # 「共通」は業務でなく、横断の作業の置き場なので比べない
            continue
        made = s(n.raw.get("from")) in TOOL_FROM and s(n.raw.get("key")).split(":")[0] in WP.PREFIX.values()
        (tool if made else human if not s(n.raw.get("from")) else {}).setdefault(n.phase, []).append(n)
    out = []
    for ph in sorted(set(tool) & set(human)):
        for h in human[ph]:
            a = s(h.raw.get("scope"))
            same = [x for x in tool[ph] if ((b := s(x.raw.get("scope"))) == a or a.startswith(b) or b.startswith(a))
                    # リハーサルの回は移行の仕事の一部。計画・本番の移行・突き合わせは別の作業なので、リハーサルと書いた行とだけ比べる
                    and (not WP.REHEARSAL.match(s(x.raw.get("key"))) or "リハーサル" in s(h.raw.get("task")))]
            if same and not any(_ordered(h, x) for x in same):   # after で前後を書いた行は、役割を分けてある
                out.append(f"フェーズ {ph}「{label.get(ph, ph)}」の作業範囲「{a}」に、人が書いた行「{h.label()}」と、wbs_plan が設計の原本から作った行"
                           f" {len(same)} 行（「{same[0].label()}」など）の両方がある。同じ作業を二重に数えている疑い（人の行を消すか、after で役割を分ける）")
    return out


def _ordered(a: Node, b: Node) -> bool:
    """人が書いた先行（after）で、a と b の前後が決まっている。"""
    return any(q.raw.get("key") and s(q.raw.get("key")) in [s(r) for r in as_list(p.raw.get("after"))] for p, q in ((a, b), (b, a)))


def above(q: Node, p: Node) -> bool:
    """q が p より上（Excel の並び）。違うフェーズのシートどうしと、違う領域（アプリ・インフラ・共通。並行に進む組）どうしは比べない。"""
    if q.kind == "item":
        return bool(q.pos and p.pos and q.pos[:2] == p.pos[:2] and q.pos[2:] < p.pos[2:])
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


def plan_fix(plan: dict, root: pathlib.Path | None = None, catalog: dict | None = None, move_human: bool = False) -> dict:
    """{"moves": [(行, 旧開始, 旧終了, 新開始, 新終了, 理由)]（書くもの）, "proposals": [同じ形]（人が書いた日付。--move-human で書く）,
    "over": [(行, 新終了, フェーズ)]（フェーズに入りきらず書かないつながりの行）, "steps", "kept", "order", "ops", "reorders", "loops",
    "schedule", "notes"}。"""
    c = collect(plan, root, catalog)
    by_id, edges = c["by_id"], c["edges"]
    loops = cycles(edges)
    in_loop = {x for lp in loops for x in lp}
    hol = workdays(plan)
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    phases = {p[0]: p for p in WS.phases_of(plan)}
    live = [e for e in edges if e.pred not in in_loop and e.succ not in in_loop]
    preds: dict[str, list[Edge]] = {}
    for e in live:
        preds.setdefault(e.succ, []).append(e)
    # 破れのある前後のつながり（行どうしの先行でつながる組。大日程の行ではつながない）
    comp = components([n.id for n in c["nodes"] if n.kind == "item"],
                      [e for e in live if by_id[e.pred].kind == "item" and by_id[e.succ].kind == "item"])
    broken = set()
    for e in live:
        p, q = by_id[e.pred], by_id[e.succ]
        pe = p.end
        if q.kind == "item" and pe and q.start and pe > q.start:
            broken.add(comp[q.id])
    w = weights(c["nodes"], root, plan)
    rest = ahead(c["nodes"], live, w)
    order = topo([n.id for n in c["nodes"] if n.id not in in_loop], live)
    moves, kept, sched = place(c["nodes"], by_id, order, preds, comp, broken, rest, w, phases, hol)
    over = [(n, ne, phases[n.phase]) for n, _, _, _, ne, _ in moves
            if n.kind == "item" and ne and phases.get(n.phase) and phases[n.phase][3] and ne > phases[n.phase][3]]
    # 入りきらない行と、その後ろへ続く行（入りきらない日付を元に置いたもの）は書かない。前の行や関わらない行は書く
    nxt: dict[str, list[str]] = {}
    for e in live:
        nxt.setdefault(e.pred, []).append(e.succ)
    bad, todo = set(), [n.id for n, *_ in over]
    while todo:
        v = todo.pop()
        if v not in bad:
            bad.add(v)
            todo += nxt.get(v, [])
    write_ = [m for m in moves if m[0].id not in bad]
    props = [m for m in write_ if m[0].human]
    if not move_human:
        write_ = [m for m in write_ if not m[0].human]
    step_moves, step_kept = fix_steps(plan, c["steps"]["dates"], hol)
    kept += step_kept
    items = wbs.get("items") or []
    seq, reorders, ops = reorder(items, c["nodes"], edges, in_loop)
    return {"moves": write_, "proposals": props, "over": over, "held": [m for m in moves if m[0].id in bad],
            "steps": step_moves, "kept": kept, "order": seq, "ops": ops, "reorders": reorders, "loops": loops,
            "schedule": sched, "notes": c["notes"], "edges": edges, "by_id": by_id}


def weights(nodes: list[Node], root: pathlib.Path | None, plan: dict) -> dict[str, float]:
    """仮の行の重み = 見積の作業日数の標準（estimate.yaml の work_days.types。工程と規模の単位の 1 単位あたりの日数の合計）。
    見積が無いか当たらなければ 1（等分）。"""
    import wbs_plan as WP
    est = WS_load(root / "docs/01-requirements/04-plan/estimate.yaml") if root else None
    types = ((est or {}).get("work_days") or {}).get("types") or [] if isinstance(est, dict) else []
    per: dict[tuple[str, str], float] = {}
    for x in types:
        if not isinstance(x, dict):
            continue
        u = x.get("per_unit")
        v = sum(float(y) for y in u.values() if isinstance(y, (int, float))) if isinstance(u, dict) else (float(u) if isinstance(u, (int, float)) else 0)
        if v > 0:
            per[(s(x.get("phase")), s(x.get("size")))] = v
    import wbs_phases as WPH
    phs = WPH.load_phases()
    tnames = list(dict.fromkeys(x for x, _ in per))
    hits = {x: WPH.match(x, phs) for x in tnames}

    def kind_of_type(kind: str) -> str:
        """行の工程 → 見積の工程の種類の名前（「設計」「テスト」のように束ねた名前でもよい。フェーズの原本で引く。同じ名前が先）。"""
        return kind if kind in hits else next((x for x in tnames if kind in hits[x]), "")
    size = {"FN": "機能", "SC": "画面", "RP": "帳票", "IF": "外部IF", "BT": "機能", "EN": "データ"}
    rev = {v: k for k, v in WP.PREFIX.items()}
    out = {}
    for n in nodes:
        if n.kind != "item":
            continue
        parts = s(n.raw.get("key")).split(":")
        kind = kind_of_type(rev.get(parts[0], ""))
        unit = next((size[x.split("-")[0]] for x in parts[1:] if x.split("-")[0] in size), "")
        out[n.id] = per.get((kind, unit), 1.0) if per else 1.0
    return out


def ahead(nodes: list[Node], edges: list[Edge], w: dict[str, float]) -> dict[str, float]:
    """行 → 同じフェーズの中で、その行から後ろへ続く先行の鎖の重みの合計のいちばん大きいもの（自分を含む）。"""
    by = {n.id: n for n in nodes}
    nxt: dict[str, list[str]] = {}
    for e in edges:
        p, q = by[e.pred], by[e.succ]
        if p.kind == q.kind == "item" and p.phase == q.phase:
            nxt.setdefault(p.id, []).append(q.id)
    depth: dict[str, float] = {}

    def longest(v, seen=()):
        if v in depth:
            return depth[v]
        if v in seen:
            return w.get(v, 1.0)
        d = w.get(v, 1.0) + max((longest(x, seen + (v,)) for x in nxt.get(v, [])), default=0)
        depth[v] = d
        return d

    return {n.id: longest(n.id) for n in nodes if n.kind == "item"}


def place(nodes, by_id, order, preds, comp, broken, rest, w, phases, hol):
    """日付を先行から順に置く。(moves, kept, sched)。
    破れのあるつながりの仮の行（wbs_plan が置いた日付）は、期間を保たず、置く日からフェーズの終わりまでの営業日を、
    その行から後ろへ続く鎖の重み（見積の日数の比。無ければ行の数）で割り付け直す。元の終わりより後へは伸ばさない。
    人が書いた行は期間を保って後ろへずらす（書くのは --move-human のとき）。"""
    new = {n.id: (n.start, n.end) for n in nodes}
    moves, kept, sched = [], [], []
    for nid in order:
        n = by_id[nid]
        st, en = new[nid]
        if not st:
            continue
        need, why = None, None
        for e in preds.get(nid, []):
            p = by_id[e.pred]
            pe = new[e.pred][1]
            if pe and pe > st and (need is None or next_work(pe, hol) > need):
                need, why = next_work(pe, hol), (p, e.why)
        tool = n.kind == "item" and not n.human and not n.fixed and en
        if tool and comp.get(nid) in broken:
            ns = need or st
            ph = phases.get(n.phase)
            cap = count_work(ns, en, hol) if en >= ns else count_work(st, en, hol)
            if ph and ph[3]:   # フェーズの窓の残りを、後ろへ続く鎖の重みの比で割る（残りが無くても 1 日は置き、越えたことを知らせる）
                left = count_work(ns, ph[3], hol) if ph[3] >= ns else 0
                span = max(1, min(cap, int(left * w.get(nid, 1.0) / rest.get(nid, 1.0))))
            else:
                span = cap
            ne = add_work(ns, span, hol)
            if (ns, ne) != (st, en):
                new[nid] = (ns, ne)
                why_t = f"「{why[0].label()}」の後（{why[1]}）" if need else "前後のつながりの順にフェーズの中で割り付け直した"
                moves.append((n, st, en, ns, ne, why_t + overflow(n, ne, phases)))
            continue
        if need is None:
            continue
        if n.kind == "schedule":
            sched.append(f"大日程「{n.label()}」の開始 {st} が「{why[0].label()}」の終了より前（{why[1]}）。大日程は人が直す")
            continue
        if n.fixed:
            kept.append((n, "実績があるか作業ごとに予定の日付を書いた行なので、行ごとは動かさない（人が直す）"))
            continue
        span = count_work(st, en, hol) if en else 1
        ns, ne = need, (add_work(need, span, hol) if en else None)
        new[nid] = (ns, ne)
        moves.append((n, st, en, ns, ne, f"「{why[0].label()}」の後（{why[1]}）{overflow(n, ne, phases)}"))
    return moves, kept, sched


def overflow(n: Node, ne: dt.date | None, phases: dict) -> str:
    ph = phases.get(n.phase)
    if ph and ph[3] and ne and ne > ph[3]:
        return f"。フェーズ {ph[0]}「{ph[1]}」の終わり {ph[3]} を越える（期間か担当の割り振りを人が見直す）"
    return ""


def components(ids: list[str], edges: list[Edge]) -> dict[str, int]:
    parent = {i: i for i in ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for e in edges:
        if e.pred in parent and e.succ in parent:
            parent[find(e.pred)] = find(e.succ)
    roots: dict[str, int] = {}
    return {i: roots.setdefault(find(i), len(roots)) for i in ids}


def fix_steps(plan: dict, issues: list, hol: set) -> tuple[list, list]:
    """日付を書いた作業を、前の作業の予定の終了の次の営業日へずらす（期間は保つ。後の作業も順に）。"""
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    moves, kept, done = [], [], set()
    for n, *_ in issues:
        if n.id in done:
            continue
        done.add(n.id)
        ex = WS.expand(n.raw, wbs)
        prev_end = None
        for i, x in enumerate(ex):
            st, en = x["start"], x["end"]
            if not (en or st):
                continue
            if prev_end and st and prev_end > st:
                if not x["explicit"] or x["actual_start"] or x["actual_end"]:
                    kept.append((n, f"作業「{x['step']}」は日付を書いていないか実績があるので動かさない（人が直す）"))
                    prev_end = max(prev_end, en or st)
                    continue
                ns = next_work(prev_end, hol)
                ne = add_work(ns, count_work(st, en, hol), hol) if en else None
                moves.append((n, i, x["step"], st, en, ns, ne))
                st, en = ns, ne
            prev_end = max(prev_end, en or st) if prev_end else (en or st)
    return moves, kept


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
        if lv == 0:   # 違う領域どうしは並べ替えない（並行に進む組。Excel の並びは領域ごと）
            continue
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


def set_step_date(text: str, name: str, os_, oe, ns, ne) -> tuple[str, bool]:
    """行の文字の中の steps の「step: name」の作業（流れの形 {…} かブロックの形）の start・end を替える。"""
    m = re.search(r"step:\s*(['\"]?)" + re.escape(name) + r"\1\s*(?:[,}\n#]|$)", text)
    if not m:
        return text, False
    o = text.rfind("{", 0, m.start())
    if o != -1 and "\n" not in text[o:m.start()].replace(" ", "") and text[o:m.start()].strip("{ ") == "":
        close = text.index("}", m.end() - 1)
        a, b = o, close
    else:   # ブロックの形: 「- step: name」の行から、同じか浅い字下げの行まで
        ls = text.rfind("\n", 0, m.start()) + 1
        lead = len(text[ls:m.start()]) - len(text[ls:m.start()].lstrip(" "))   # 「-」の位置
        b = len(text)
        pos = text.find("\n", m.start())
        while pos != -1:
            nxt = text.find("\n", pos + 1)
            line = text[pos + 1: nxt if nxt != -1 else len(text)]
            if line.strip() and len(line) - len(line.lstrip(" ")) <= lead:
                b = pos
                break
            pos = nxt
        a = ls
    seg = text[a:b]
    for key, old, new in (("start", os_, ns), ("end", oe, ne)):
        if old and new and old != new:
            seg2 = re.sub(r"(?<![\w])" + key + r":\s*" + DATE_RE, lambda mm, old=old, new=new: mm.group(0).replace(old.isoformat(), new.isoformat())
                          if mm.group(2) == old.isoformat() else mm.group(0), seg, count=1)
            if seg2 == seg:
                return text, False
            seg = seg2
    return text[:a] + seg + text[b:], True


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
    for n, i, name, os_, oe, ns, ne in fx.get("steps", []):
        k = item_chunks[n.idx]
        text = "\n".join(ch[k][1])
        text, ok = set_step_date(text, name, os_, oe, ns, ne)
        if ok:
            ch[k] = ("item", text.split("\n"))
        else:
            fail.append(f"「{n.label()}」の作業「{name}」の日付の書き方が読めず、直さなかった")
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
def run(root: pathlib.Path, do_write: bool, plan_rel: str, move_human: bool = False) -> int:
    path = root / plan_rel
    plan = WS_load(path)
    if not isinstance(plan, dict):
        print(f"wbs_plan deps: PJ 計画の原本が無い（{plan_rel}）", file=sys.stderr)
        return 1
    fx = plan_fix(plan, root, move_human=move_human)
    found = check(plan, root)
    errs = [m for lv, _, m in found if lv == "error"]
    warns = [m for lv, code, m in found if lv == "warn" and code == CODE]
    dups = [m for lv, code, m in found if code == DUP_CODE]
    hum = sum(e.human for e in fx["edges"])
    print(f"wbs_plan deps: 前後関係 {len(fx['edges'])} 組（人が書いた after {hum}・原本から導いた {len(fx['edges']) - hum}）。"
          f"破れ: エラー {len(errs)}・並びの警告 {len(warns)}" + (f"・二重に数えている疑い {len(dups)}" if dups else ""))
    for m in errs[:40]:
        print(f"  エラー: {m}")
    if len(errs) > 40:
        print(f"  ほか {len(errs) - 40} 件")
    for m in warns[:20]:
        print(f"  警告: {m}")
    if len(warns) > 20:
        print(f"  ほか {len(warns) - 20} 件")
    for m in dups:
        print(f"  二重の疑い: {m}")
    for m in fx["notes"]:
        print(f"  導けなかった: {m}")
    print(f"  直す案: 日付を動かす行 {len(fx['moves'])}・ずらす作業 {len(fx['steps'])}・並べ替え {len(fx['reorders'])} か所")
    for n, os_, oe, ns, ne, why in fx["moves"]:
        tag = "【人が書いた日付】" if n.human else "【仮の日付】"
        print(f"  動かす{tag}: 「{n.label()}」 {os_}〜{oe} → {ns}〜{ne}（{why}）")
    if not move_human:
        for n, os_, oe, ns, ne, why in fx["proposals"]:
            print(f"  知らせる【人が書いた日付・動かしていない】: 「{n.label()}」 {os_}〜{oe} → {ns}〜{ne} にすれば破れが消える（{why}）。"
                  "動かしてよければ --move-human を付けて回す")
    if fx["over"]:
        print(f"  エラー: 計画がフェーズに入りきらない。次の {len(fx['over'])} 行は前後関係の順に置くとフェーズの終わりを越えるので、"
              "その行と後ろへ続く行は書かない（フェーズの期間・作業の量・前後関係を人が見直す）")
        for n, ne, ph in fx["over"]:
            print(f"    「{n.label()}」の終わりが {ne}（フェーズ {ph[0]}「{ph[1]}」の終わりは {ph[3]}）")
    for n, i, name, os_, oe, ns, ne in fx["steps"]:
        print(f"  作業をずらす: 「{n.label()}」の「{name}」 {os_}〜{oe} → {ns}〜{ne}（前の作業の後）")
    for n, why in fx["kept"]:
        print(f"  動かさない: 「{n.label()}」 {why}")
    for m in fx["reorders"]:
        print(f"  並べ替え: {m}")
    for m in fx["schedule"]:
        print(f"  大日程（直さない）: {m}")
    if fx["loops"]:
        print(f"  輪になっている組が {len(fx['loops'])} つあり、その行は直さない（after を直す）")
    if not do_write:
        if fx["moves"] or fx["reorders"] or fx["steps"]:
            print("  （--write で plan.yaml に書く）")
        return 1 if errs or fx["over"] else 0
    if not (fx["moves"] or fx["reorders"] or fx["steps"]):
        print(f"  書いた: {plan_rel} は直すところが無い")
        return 1 if errs or fx["over"] else 0
    n_mv, n_ro, fail = write(path, fx)
    for m in fail:
        print(f"  書けなかった: {m}")
    human = [n for n, *_ in fx["moves"] if n.human]
    print(f"  書いた: {plan_rel} の {n_mv} 行の日付を動かし（wbs_plan が仮に置いた日付 {n_mv - len(human)}・人が書いた日付 {len(human)}）、"
          f"作業の日付を {len(fx['steps'])} つ後ろへずらし、{n_ro} 行を上へ動かした" + ("。人が書いた日付を動かした行を確かめる" if human else ""))
    rest = [m for lv, _, m in check(WS_load(path), root) if lv == "error"]
    print(f"  直した後の破れ: エラー {len(rest)} 件" + ("（入りきらない行・人が書いた日付・実績のある行・大日程・輪は人が直す）" if rest else ""))
    return 1 if fx["over"] else 0
