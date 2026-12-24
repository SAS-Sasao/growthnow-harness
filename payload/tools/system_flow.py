"""system_flow — システム化業務フロー（誰が・どのシステムを使って・何をするか）。

列が「誰（社外の人・社内の人）」と「どのシステム（作るシステム・外部のシステムや相手）」で、上から下へ流れる図。
人の列には作業（四角）・システム作業（角丸。画面や機能を使う作業）・分岐（ひし形）、システムの列には
画面（モニタの形）→ システム機能（二重の角丸）→ データ（円柱）を置く。作業の流れは実線、情報の流れは点線。

- 全体（システム要件定義書 DOC-R02）: 業務ごとに、同じ担当の手順を 1 つにまとめた粒度。原本は要件（機能要件・想定の画面・データモデル（概念））
- 業務ごと（基本設計書 DOC-D03）: 手順の粒度。原本は設計（画面一覧・機能一覧・CRUD）

手順の流れは業務フロー（business-requirements の processes[].flow）から作る（diagrams.flow_model。業務フローの図と同じ）。
手順がどの画面・データを使うかは手順の fn から画面の functions（fn）・データの fn（CRUD）をたどって決める。
それで決まらない・違うときは手順に `screen: [SC-NN]`・`data: [CE-NN またはデータの名前]` を書く（`[]` は使わないことを表す）。

配置（layout）は 1 つで、HTML（SVG）・PowerPoint・Excel（図形）の描画が同じ座標（pt）を使う。
線は業務フローの図と同じ引き直し（render_slides の detour_lines・separate_lines）を使い、箱の文字を横切らない道を選ぶ。
"""
from __future__ import annotations

import re
from xml.sax.saxutils import escape as xesc

import business_overview as BO
import diagrams as DG
import figure_lint as FL

PT = 10.0                      # 字の大きさ（pt。スライドの下限と同じ）
LH = 13.0                      # 1 行の高さ
HUMAN_W, MAIN_W, DATA_W, EXT_W = 104.0, 112.0, 80.0, 104.0   # 箱の幅
PAD = 6.0                      # 列の左右の余白
DATA_GAP = 22.0                # 機能とデータの間
STACK_GAP = 16.0               # 画面・機能を縦に並べる間
ROW_GAP = 26.0                 # 行の間（線の通り道）
LEG_W = 100.0                  # 右の凡例
TITLE_H, HEAD_H = 32.0, 34.0
TITLE_PARTS = (0.24, 0.3, 0.46)   # 上の見出しの 3 つの幅の割合   # 上の見出し（業務・部署・範囲）と列の見出し
MAX_W = 888.0                  # 図の幅の上限（pt。スライドの本文の幅）
NAMES_MAX = 3                  # 箱に並べる名前の数（残りは「ほか N」。全部は表）
HUMAN_MIN = 64.0               # 担当の列が 1 枚に入らないときに、箱の幅を狭める下限
MERGED = "merged-note"         # まとめた列に含む担当の 1 行
FIT = 0.5                      # 幅の比べの許し（pt）。スライドの幅は EMU の丸めで 888 にわずかに足りない
SYS = "SYS"


def _s(v) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def _list(v) -> list:
    if v in (None, "", []):
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def _uniq(xs) -> list:
    return list(dict.fromkeys(x for x in xs if x))


def _short(names: list[str], n: int = NAMES_MAX) -> str:
    names = _uniq(names)
    return "・".join(names[:n]) + (f" ほか {len(names) - n}" if len(names) > n else "")


def _items(data: dict, stem: str, key: str = "items") -> list[dict]:
    return [x for x in DG._items((data or {}).get(stem), key) if _s(x.get("status")) != "削除"]


# ---------------------------------------------------------------- 原本の対応（手順 → 画面・機能・データ）
class Refs:
    """手順の使う画面・機能・データを原本から引く。level: req（要件の想定）/ design（設計の一覧と CRUD）。"""

    def __init__(self, data: dict, level: str = "req", entities: list[dict] | None = None):
        self._externals(data)
        req_sc = _items(data, "functional-requirements", "screens")
        by_id = {_s(x.get("id")): x for x in req_sc}
        self.screens: dict[str, dict] = {}
        self.funcs: dict[str, str] = {}
        self.report_ids: set[str] = set()                 # 種類が帳票の機能（図では帳票の形にする）
        for f in _items(data, "functional-requirements"):
            self.funcs[_s(f.get("id"))] = DG.label_of(f, "name")
            if _s(f.get("kind")) == "帳票":
                self.report_ids.add(_s(f.get("id")))
        for sid, x in by_id.items():
            self.screens[sid] = {"name": DG.label_of(x, "name"), "fn": _list(x.get("functions")), "users": _list(x.get("users")),
                                 "bp": _list(x.get("bp"))}
        self.data: dict[str, list[tuple[str, bool]]] = {}   # 機能 → [(データの名前, 作る・変える)]
        self.names: dict[str, str] = {}                     # データの ID → 名前
        for e in _items(data, "data-model"):
            self.names[_s(e.get("id"))] = DG.label_of(e, "name")
            for f in _list(e.get("fn")):
                self.data.setdefault(_s(f), []).append((DG.label_of(e, "name"), False))
        if level == "design":
            for f in _items(data, "functions"):
                self.funcs[_s(f.get("id"))] = DG.label_of(f, "name")
            design = _items(data, "screens")
            if design:
                out = {}
                for x in design:
                    sid = _s(x.get("id"))
                    base = by_id.get(sid) or {}
                    out[sid] = {"name": DG.label_of(x, "name"), "fn": _list(x.get("fn") or x.get("functions")),
                                "users": _list(x.get("users") or base.get("users")), "bp": _list(x.get("bp") or base.get("bp"))}
                self.screens = out
            ents = {_s(e.get("name")): _s(e.get("name")) for e in entities or []}
            ents.update({_s(e.get("id")): _s(e.get("name")) for e in entities or [] if e.get("id")})
            crud: dict[str, list[tuple[str, bool]]] = {}
            for c in _items(data, "crud"):
                name = ents.get(_s(c.get("entity")), _s(c.get("entity")))
                ops = _s(c.get("ops")).upper()
                crud.setdefault(_s(c.get("fn")), []).append((name, bool(set(ops) & set("CUD"))))
            if crud:
                self.data = crud
            self.names.update(ents)

    def _externals(self, data: dict) -> None:
        """作るシステムの呼び名と外の相手。業務全体図（business_overview）と同じ鍵・同じ読み方にする。"""
        self.system = BO.system_name(data)
        found, unknown = BO.fn_externals(data)
        self.ifs: dict[str, dict] = {e["fn"]: e for e in found}       # 外部 IF の機能 → 相手・向き・渡すもの・業務
        self.unknown_if: list[tuple[str, str]] = unknown              # 相手の分からない外部 IF（名前, ID）
        self.orgs = {BO.party_key(_s(r.get("name"))) for r in _list(BO.config(data).get("parties"))
                     if isinstance(r, dict) and _s(r.get("kind")) not in ("", "system", "システム")}
        self.ext_lanes: dict[str, tuple[str, dict]] = {}              # 相手の鍵 → 業務の流れに出る外部のシステムの列
        self.called = BO.external_names(data, DG.flow_model)          # 相手の鍵 → 業務全体図の呼び名
        for b in _bps(data):
            model = DG.flow_model(data, str(b["id"])) or {"nodes": []}
            for n in model["nodes"]:
                if n["lane"]["type"] == "external":
                    lane = {**n["lane"], "role": self.call(n["lane"]["role"])}
                    self.ext_lanes.setdefault(BO.party_key(n["lane"]["role"]), (lane["key"], lane))
                for e in n["ext"]:
                    self.ext_lanes.setdefault(BO.party_key(e), (e, _ext_lane(e, self.call(e))))

    def call(self, name: str) -> str:
        """外の相手の呼び名。業務全体図と同じにする（「倉庫管理のシステム」と「倉庫管理システム」を分けない）。"""
        return self.called.get(BO.party_key(name), name)

    def party_lane(self, party: str) -> tuple[str, dict]:
        """外部 IF の相手の列。業務の流れに同じ相手がいればその列にする。"""
        k = BO.party_key(party)
        return self.ext_lanes.get(k) or (f"if:{k}", _ext_lane(f"if:{k}", self.call(party), "外部の相手" if k in self.orgs else "外部のシステム"))

    def screens_of(self, st: dict, human: bool, actor: str, bp: str) -> list[str]:
        if "screen" in st:
            return _uniq(self.screens.get(_s(x), {}).get("name") or _s(x) for x in _list(st.get("screen")))
        means = _s(st.get("means")).lower()
        fns = set(DG._ids_in(st.get("fn")))
        if not human or means not in ("", "screen") or not fns:
            return []
        cand = [v for v in self.screens.values() if fns & {_s(f) for f in v["fn"]}]
        cand = [v for v in cand if actor in v["users"]] or cand
        cand = [v for v in cand if bp in v["bp"]] or cand
        return _uniq(v["name"] for v in cand)

    def funcs_of(self, st: dict) -> list[str]:
        return _uniq(self.funcs.get(f) or f for f in DG._ids_in(st.get("fn")) if f not in self.report_ids)

    def reports_of(self, st: dict) -> list[str]:
        return _uniq(self.funcs.get(f) or f for f in DG._ids_in(st.get("fn")) if f in self.report_ids)

    def data_of(self, st: dict) -> list[str]:
        if "data" in st:
            return _uniq(self.names.get(_s(x)) or _s(x) for x in _list(st.get("data")))
        rows = [r for f in DG._ids_in(st.get("fn")) for r in self.data.get(f, [])]
        return _uniq([n for n, w in rows if w] + [n for n, _ in rows])


def _ext_lane(key: str, role: str, org: str = "外部のシステム") -> dict:
    return {"key": key, "type": "external", "org": org, "role": role, "ref": None}


def _add_if(n: dict, lanes: dict, refs: "Refs", e: dict) -> None:
    """節 n に、外部 IF e の相手の列と、渡すもの・向きを足す。"""
    key, lane = refs.party_lane(e["system"])
    lanes.setdefault(key, lane)
    n["ext"] = _uniq(n["ext"] + [key])
    n["if"][key] = _uniq(n["if"].get(key, []) + [(e["what"], e["dir"] or "")])


def _merge_if(a: dict, b: dict) -> None:
    for k, v in b["if"].items():
        a["if"][k] = _uniq(a["if"].get(k, []) + v)


def _way(ifs: list[tuple[str, str]]) -> str:
    """相手の箱の線の向き: in（相手 → システム）・out・""（双方向や記載なし。矢じりを付けない）。"""
    ways = {d for _, d in ifs}
    return ways.pop() if len(ways) == 1 and ways <= {"in", "out"} else ""


def _if_text(ifs: list[tuple[str, str]]) -> str:
    return _short([w for w, _ in ifs], 2) + ("（双方向）" if {d for _, d in ifs} == {"both"} else "")


# ---------------------------------------------------------------- 手順の並び（図と表の元）
def _missing(st: dict, human: bool, n: dict) -> list[str]:
    """原本に書いていない（未記載）欄。手順の作りから、もともと無い（該当なし）と分かる欄は入れない。
    手作業・紙・電話などの手順、人が操作しない手順の画面、data: [] や screen: [] と書いた欄は該当なし。"""
    means = _s(st.get("means")).lower()
    if not st or (n["start"] and not means):   # きっかけだけの開始は処理ではない
        return []
    by_machine = means in ("", "screen", "auto")
    out = []
    if not n["screen"] and not n["report"] and "screen" not in st and human and means in ("", "screen"):
        out.append("screen")
    if not n["func"] and not n["report"] and by_machine:
        out.append("func")
    if not n["data"] and "data" not in st and by_machine:
        out.append("data")
    return out


def _bps(data: dict) -> list[dict]:
    return [b for b in DG._items((data or {}).get("business-requirements"), "processes") if b.get("id")]


def overview_bps(data: dict) -> list[str]:
    """全体の図に並べる業務。業務全体図と同じ（`on_overview: false` は描かない。順も同じ）。"""
    return [str(b["id"]) for b in BO.processes(data)[0]]


def _node(key, kind, lane, text="", bp="", no=None) -> dict:
    return {"key": key, "kind": kind, "lane": lane, "text": text, "bp": bp, "no": no, "screen": [], "func": [], "report": [], "data": [], "ext": [], "if": {}, "miss": [],
            "mail": False, "start": False, "end": "", "full": [text] if text else []}


def _lane_key(lane: dict) -> str:
    return SYS if lane["type"] == "system" else lane["key"]


def steps_of(data: dict, refs: Refs, bp_id: str) -> tuple[list[dict], list[tuple[str, str, str]], dict]:
    """1 業務の手順（図の節）と流れの線。返す: (節, [(元, 先, 条件)], {列の鍵: 列})。
    開始・終了は節の印（start / end）にして、文のある開始の手順だけ作業の節に残す。"""
    model = DG.flow_model(data, bp_id)
    if not model:
        return [], [], {}
    lanes: dict[str, dict] = {}
    nodes: dict[str, dict] = {}
    for n in model["nodes"]:
        st = n["src"] if isinstance(n.get("src"), dict) else {}
        lane = n["lane"]
        if lane["type"] == "external":   # 同じ相手は 1 列にして、呼び名をそろえる
            lane = refs.ext_lanes[BO.party_key(lane["role"])][1]
        lk = _lane_key(lane)
        lanes.setdefault(lk, lane)
        human = lane["type"] in ("user", "user_ext", "tbd")
        key = f"{bp_id}-{n['key']}".replace(":", "-")
        if n["kind"] == "end" and not st.get("step"):
            x = _node(key, "end", lk, "", bp_id, n["no"])
            x["end"] = "" if n.get("unknown") else n["text"].removeprefix("終了: ")
        elif n["kind"] == "start" and not st.get("step"):
            x = _node(key, "start", lk, "", bp_id, n["no"])
        else:
            x = _node(key, "work" if human else "sys", lk, n["text"], bp_id, n["no"])
            x["start"] = n["kind"] == "start"
            if n["kind"] == "decision":
                x["kind"] = "decision"
            x["full"] = [n["full"] or n["text"]]
            x["screen"] = refs.screens_of(st, human, _s(st.get("actor")), bp_id)
            x["func"] = refs.funcs_of(st)
            x["report"] = refs.reports_of(st)
            x["data"] = refs.data_of(st)
            x["mail"] = _s(st.get("means")).lower() == "email"
            for e in n["ext"]:
                k, other = refs.ext_lanes[BO.party_key(e)]
                lanes.setdefault(k, other)
                x["ext"].append(k)
            for f in DG._ids_in(st.get("fn")):
                if f in refs.ifs and refs.party_lane(refs.ifs[f]["system"])[0] != lk:
                    _add_if(x, lanes, refs, refs.ifs[f])
            x["miss"] = _missing(st, human, x)
        nodes[n["key"]] = x
    edges = [(nodes[e["a"]]["key"], nodes[e["b"]]["key"], e["when"]) for e in model["edges"] if e["a"] in nodes and e["b"] in nodes]
    return list(nodes.values()), edges, lanes


def restrict(nodes: list[dict], edges: list, fns: set[str], data: dict, bp_id: str) -> tuple[list[dict], list]:
    """業務を分けた基本設計書（○○マスタ）用: fns を使う手順と開始・終了・そこへの分岐だけを残し、線は飛ばした手順をまたいでつなぐ。"""
    model = DG.flow_model(data, bp_id)
    keep = set()
    for n in model["nodes"] if model else []:
        st = n["src"] if isinstance(n.get("src"), dict) else {}
        if set(DG._ids_in(st.get("fn"))) & fns:
            keep.add(f"{bp_id}-{n['key']}".replace(":", "-"))
    if not keep:
        return [], []
    by = {n["key"]: n for n in nodes}
    preds: dict[str, list] = {}
    for a, b, w in edges:
        preds.setdefault(b, []).append((a, w))
    for k in list(keep):   # 残す手順の直前の分岐と開始、直後の終了
        for a, _ in preds.get(k, []):
            if by[a]["kind"] in ("decision", "start"):
                keep.add(a)
    for a, b, _ in edges:
        if a in keep and by[b]["kind"] == "end":
            keep.add(b)
    succ: dict[str, list] = {}
    for a, b, w in edges:
        succ.setdefault(a, []).append((b, w))
    out: list = []
    for a in (n["key"] for n in nodes if n["key"] in keep):
        stack, seen = list(succ.get(a, [])), set()
        while stack:
            b, w = stack.pop(0)
            if b in keep:
                if not any(x[0] == a and x[1] == b for x in out):
                    out.append((a, b, w))
            elif b not in seen:
                seen.add(b)
                stack += [(c, w) for c, _ in succ.get(b, [])]
    return [n for n in nodes if n["key"] in keep], out


def detail_model(data: dict, refs: Refs, bp_id: str, fns: set[str] | None = None) -> dict | None:
    """1 業務の手順の粒度の図の中身。fns を渡すと、その機能を使う手順に絞る。"""
    nodes, edges, lanes = steps_of(data, refs, bp_id)
    if fns is not None:
        nodes, edges = restrict(nodes, edges, fns, data, bp_id)
    if not any(n["text"] for n in nodes):
        return None
    bp = next((b for b in _bps(data) if str(b.get("id")) == bp_id), {})
    cnt: dict[str, int] = {}
    for n in nodes:
        if n["kind"] == "work" and lanes[n["lane"]]["type"] == "user":
            cnt[n["lane"]] = cnt.get(n["lane"], 0) + 1
    dept = "・".join(_uniq(lanes[k].get("org") or lanes[k]["role"] for k in sorted(cnt, key=lambda k: -cnt[k])[:2])) or "—"
    model = DG.flow_model(data, bp_id) or {}
    ends = [n["text"].removeprefix("終了: ") for n in model.get("nodes", []) if n["kind"] == "end" and not n.get("unknown")]
    scope = f"{model.get('trigger') or 'きっかけ不明'}〜{_short(ends, 2) or '結果不明'}"
    used = {f for st in _list(bp.get("flow")) if isinstance(st, dict) for f in DG._ids_in(st.get("fn"))}
    return {"title": [("業務", DG.label_of(bp, "name")), ("部署", dept), ("範囲", scope)],
            "nodes": nodes, "edges": edges, "lanes": lanes, "bands": [], "system": refs.system,
            "notes": _gap_notes(nodes, [(n, i) for n, i in refs.unknown_if if i in used])}


def overview_model(data: dict, refs: Refs, bp_ids: list[str] | None = None) -> dict | None:
    """全体の図の中身: 1 業務を 1 段にし、担当ごとの節（手順をまとめる）を持つ。業務の間の線は次の業務（next_process）。"""
    ids = bp_ids if bp_ids is not None else overview_bps(data)
    bps = {str(b["id"]): b for b in _bps(data)}
    nodes: list[dict] = []
    lanes: dict[str, dict] = {}
    bands: list[tuple[str, str]] = []
    for bp_id in ids:
        steps, _, ls = steps_of(data, refs, bp_id)
        group: dict[str, dict] = {}
        for x in steps:
            if not x["text"]:
                continue
            g = group.get(x["lane"])
            if g is None:
                g = group[x["lane"]] = _node(f"{bp_id}-{x['lane']}".replace(":", "-"), "sys" if x["lane"] == SYS else "work", x["lane"], "", bp_id)
                g["texts"] = []
                lanes.setdefault(x["lane"], ls[x["lane"]])
            if x["start"]:
                g["texts"].insert(0, x["text"])
            else:
                g["texts"].append(x["text"])
            for k in ("screen", "func", "report", "data", "ext", "miss"):
                g[k] = _uniq(g[k] + x[k])
            _merge_if(g, x)
            g["mail"] = g["mail"] or x["mail"]
        for e in refs.ifs.values():   # 業務全体図と同じく、要件（BR）からたどる業務の外部 IF も出す
            if bp_id in e["procs"] and group:
                _add_if(group.get(SYS) or next(iter(group.values())), lanes, refs, e)
        if not group:
            continue
        owner = {x["key"]: x["lane"] for x in steps}
        for a, b, _ in steps_of(data, refs, bp_id)[1]:   # 外部のシステムの手順へ渡すか、そこから受けるか
            if owner[b] in group and owner[a] != owner[b]:
                group[owner[b]]["recv"] = True
        for g in group.values():
            for e in g["ext"]:
                if e not in lanes:
                    lanes[e] = ls[e]
        nodes += list(group.values())
        bands.append((bp_id, DG.label_of(bps[bp_id], "name")))
    if not nodes:
        return None
    have = [b for b, _ in bands]
    edges = [(a, _s(n), "") for a in have for n in _list(bps[a].get("next_process")) if _s(n) in have and _s(n) != a]
    title = [("業務", "業務の全体"),
             ("部署", _short(_uniq(lanes[k].get("org") or lanes[k]["role"] for k in lanes if lanes[k]["type"] == "user"), 3) or "—"),
             ("範囲", f"{bands[0][1]}〜{dict(bands)[_last(have, edges)]}（{_count(len(bands))}）")]
    off = [(_s(b.get("name") or b.get("id")), _s(b.get("on_overview_note"))) for b in BO.processes(data)[1]]
    notes = ["業務全体を見渡すときは、業務要件定義書（DOC-R01）の業務全体図を見る"]
    notes += ([BO.excluded_note(off)] if off else []) + _gap_notes(nodes, refs.unknown_if)
    return {"title": title, "nodes": nodes, "edges": edges, "lanes": lanes, "bands": bands, "system": refs.system, "notes": notes}


def _count(n: int) -> str:
    from render_slides import count_of   # 題の数え方は 1 か所（10 からは「14 の業務」）
    return count_of(n, "業務")


def _gap_notes(nodes: list[dict], unknown: list[tuple[str, str]]) -> list[str]:
    """原本に記載が無くて描けない・向きを示せないもの。図の注に出す。"""
    out = []
    if unknown:
        out.append("相手の記載が無い外部 IF は描いていない: " + "・".join(n for n, _ in unknown))
    if any(d == "" for n in nodes for v in n["if"].values() for _, d in v):
        out.append("矢じりの無い点線は、向きの記載が無いか双方向の外部 IF")
    return out


def _last(ids: list[str], edges: list) -> str:
    """最初の業務から次の業務を辿った先（全体の図の終わりの印を置く業務）。"""
    cur, seen = ids[0], set()
    while cur not in seen:
        seen.add(cur)
        nx = [b for a, b, _ in edges if a == cur and b not in seen]
        if not nx:
            break
        cur = nx[0]
    return cur


# ---------------------------------------------------------------- 配置
def _wrap(text: str, width: float, pt: float = PT) -> list[str]:
    """箱の幅（pt）で折った行。スライドと同じ折り方（文節の区切り）なので、3 つの描画で行がそろう。"""
    import render_slides as S
    out: list[str] = []
    for seg in str(text).split("\n"):
        out += S.wrap_lines(seg, int((width - 4) * 12700), pt) or [""]
    return out


def _box(key, shape, x, w, text="", extra=0.0, text_w=None, min_h=28.0) -> dict:
    lines = _wrap(text, text_w or w - 6) if text else []
    h = max(min_h, len(lines) * LH + 9 + extra)
    return {"id": key, "shape": shape, "x": x, "y": 0.0, "w": w, "h": h, "lines": lines}


def _order(lanes: dict, keys: set) -> list[str]:
    at = {k: i for i, k in enumerate(lanes)}

    def rank(k):
        return (DG.LANE_ORDER["system"] if k == SYS else DG.LANE_ORDER.get(lanes[k]["type"], 9), at.get(k, len(at)))
    return sorted(keys, key=rank)


def _width(lanes: dict, keys: list[str], has_data: bool) -> float:
    w = 0.0
    for k in keys:
        if k == SYS:
            w += MAIN_W + 2 * PAD + (DATA_GAP + DATA_W if has_data else 0)
        else:
            w += (EXT_W if lanes[k]["type"] == "external" else HUMAN_W) + 2 * PAD
    return w


def _used(nodes: list[dict]) -> set[str]:
    keys = set()
    for n in nodes:
        keys.add(n["lane"])
        if n["kind"] == "sys" or n["screen"] or n["func"] or n["report"] or n["data"]:
            if n["kind"] != "sys" or n["lane"] == SYS:
                keys.add(SYS)
        keys.update(n["ext"])
    return keys


def merge_same_lanes(m: dict) -> dict:
    """担当は、関わる業務と使うシステムが同じものだけを 1 列にまとめる（社内と社外は分ける）。ほかは名前の列を残す。
    まとめた列は lanes の members に担当の名前を持ち、箱に自分の名前を添える。m の中身は書き換えず、新しい m を返す。"""
    nodes = [{**n, "if": dict(n["if"])} for n in m["nodes"]]
    lanes = dict(m["lanes"])
    same: dict[tuple, list[str]] = {}
    for k, ln in lanes.items():
        mine = [n for n in nodes if n["lane"] == k]
        if ln["type"] not in ("user", "user_ext") or not mine:
            continue
        used = {e for n in mine for e in n["ext"]} | ({SYS} if any(n["screen"] or n["func"] or n["report"] for n in mine) else set())
        same.setdefault((ln["type"], frozenset(n["bp"] for n in mine), frozenset(used)), []).append(k)
    for mem in same.values():
        if len(mem) < 2:
            continue
        names = {k: lanes[k]["role"] for k in mem}
        label = "・".join(names.values()) if len(mem) == 2 else f"{names[mem[0]]} ほか {len(mem) - 1}"
        orgs = "・".join(_uniq(lanes[k].get("org") for k in mem if lanes[k].get("org")))
        lanes[mem[0]] = {**lanes[mem[0]], "role": label, "org": orgs, "members": list(names.values())}
        for n in nodes:
            if n["lane"] in mem:
                n["notes"] = [names[n["lane"]]]
                n["lane"] = mem[0]
        for k in mem[1:]:
            lanes.pop(k)
    merged: dict[tuple, dict] = {}
    for n in nodes:
        g = merged.get((n["bp"], n["lane"]))
        if g is None:
            merged[(n["bp"], n["lane"])] = n
            continue
        for k in ("texts", "screen", "func", "report", "data", "ext", "notes", "miss"):
            g[k] = _uniq(g.get(k, []) + n.get(k, []))
        _merge_if(g, n)
        g["mail"] = g["mail"] or n["mail"]
        g["recv"] = g.get("recv") or n.get("recv")
    return {**m, "nodes": list(merged.values()), "lanes": lanes}


def _narrow(lanes: dict, keys: list[str], lw: dict, avail: float, pad: float) -> dict:
    """1 枚に入らないときは、担当の列を狭める（名前は隠さない）。下限より狭くはせず、残りは図の全体を縮めて入れる。"""
    human = [k for k in keys if k != SYS and lanes[k]["type"] != "external"]
    over = sum(lw.values()) - avail
    if over <= FIT or not human:
        return lw
    return {**lw, **{k: max(HUMAN_MIN + 2 * pad, lw[k] - over / len(human)) for k in human}}


def _forward(m: dict) -> tuple[list[str], list[tuple]]:
    """流れの順の節の鍵と、戻る線を除いた線（深さ優先で辿って見つかる戻りを除く）。"""
    keys = [n["key"] for n in m["nodes"]]
    succ: dict[str, list[str]] = {}
    for a, b, _ in m["edges"]:
        succ.setdefault(a, []).append(b)
    state: dict[str, int] = {}
    order: list[str] = []
    back: set = set()

    def visit(k):
        state[k] = 1
        for b in reversed(succ.get(k, [])):
            if state.get(b) == 1:
                back.add((k, b))
            elif b not in state:
                visit(b)
        state[k] = 2
        order.append(k)
    entered = {b for _, b, _ in m["edges"]}
    for k in [k for k in keys if k not in entered] + keys:
        if k not in state:
            visit(k)
    return order[::-1], [(a, b, w) for a, b, w in m["edges"] if (a, b) not in back]


def rows(m: dict) -> list[list[dict]]:
    """節を行に置く: 線の元より下で、同じ列が空いている行。戻る線は行を決めるのに使わない。"""
    order, fwd = _forward(m)
    by = {n["key"]: n for n in m["nodes"]}
    rowof: dict[str, int] = {}
    occ: set = set()
    mx = -1
    for k in order:
        n = by[k]
        r = max([0] + [rowof[a] + 1 for a, b, _ in fwd if b == k and a in rowof])
        keys = _used([n])
        while any((r, c) in occ for c in keys):
            r += 1
        occ.update((r, c) for c in keys)
        rowof[k] = r
        mx = max(mx, r)
    out: list[list[dict]] = [[] for _ in range(mx + 1)]
    for k in order:
        out[rowof[k]].append(by[k])
    return out


def _items_of(n: dict, lx: dict, lw: dict, has_data: bool) -> tuple[list[dict], list[tuple]]:
    """1 節の図形（x と高さ。y は 0 からの相対）と、節の中の線 [(元, 先, 元の辺, 先の辺, 種類)]。"""
    key = n["key"]
    lane = n["lane"]
    cx = lx[lane] + lw[lane] / 2
    shapes: list[dict] = []
    inner: list[tuple] = []
    hw = min(HUMAN_W, lw[lane] - 2 * PAD) if lane != SYS else HUMAN_W
    no = f"{n['no']}. " if n["no"] else ""   # 対の表の番号
    text = n["text"]
    y = 0.0
    if n["start"] or n["kind"] == "start":
        st = {"id": f"{key}-start", "shape": "start", "x": cx - 8, "y": y, "w": 16.0, "h": 16.0, "lines": [], "node": key}
        if lane == SYS:
            st["x"] = lx[SYS] + PAD + MAIN_W / 2 - 8
        shapes.append(st)
        y += 16 + STACK_GAP
    if n["kind"] == "start":
        shapes[-1]["anchor"] = "both"
        return shapes, inner
    if n["kind"] == "end":
        ex = (lx[SYS] + PAD + MAIN_W / 2 if lane == SYS else cx)
        e = {"id": key, "shape": "end", "x": ex - 9, "y": y, "w": 18.0, "h": 18.0, "lines": [], "node": key, "anchor": "both"}
        shapes.append(e)
        if n["end"] or no:
            c = _box(f"{key}-result", "text", ex - hw / 2, hw, no + n["end"], min_h=14)
            c["y"] = y + 18
            shapes.append(c)
        return shapes, inner
    human = lane != SYS and n["kind"] in ("work", "decision")
    mx = lx.get(SYS, 0) + PAD
    used = []   # システムの列の縦の並び
    if lane == SYS or human:
        lead = "" if human else no   # 番号は手順の先頭の箱に付ける（人の手順は人の箱）
        if n["screen"]:
            b = _box(f"{key}-screen", "screen", mx, MAIN_W, lead + _short(n["screen"], 2), extra=9)
            used.append(b)
            lead = ""
        if n["func"]:
            used.append(_box(f"{key}-func", "func", mx, MAIN_W, lead + _short(n["func"], 2), extra=3))
            lead = ""
        if n["report"]:
            used.append(_box(f"{key}-report", "report", mx, MAIN_W, lead + _short(n["report"], 2), extra=8))
        if lane == SYS and n["kind"] != "decision" and not n["func"] and not n["report"]:   # 機能が原本に無い手順は、システム作業の形（機能を図が作らない）
            used.append(_box(f"{key}-func", "syswork", mx, MAIN_W, lead + text))
    data = None
    if n["data"] and (lane == SYS or used):
        data = _box(f"{key}-data", "data", mx + MAIN_W + DATA_GAP, DATA_W, _short(n["data"]), extra=12)
    if human:
        text = no + text
        if n["kind"] == "decision":
            box = _box(key, "decision", cx - hw / 2, hw, text, text_w=hw * 0.55, min_h=44)
            box["h"] = max(44.0, len(box["lines"]) * LH * 1.7 + 14)
        else:
            box = _box(key, "syswork" if used else "work", cx - hw / 2, hw, text)
        box["node"] = key
        h0 = used[0]["h"] if used else 0
        box["y"] = y + max(0.0, h0 - box["h"]) / 2
        shapes.append(box)
        top = y + max(0.0, box["h"] - h0) / 2
    else:
        top = y
    if lane != SYS and not human:   # 外部のシステムの列の処理
        box = _box(key, "ext", cx - EXT_W / 2, EXT_W, no + text)
        box.update(node=key, y=y)
        shapes.append(box)
    yy = top
    for i, b in enumerate(used):
        b.update(y=yy, node=key)
        yy += b["h"] + STACK_GAP
        shapes.append(b)
        if i:
            inner.append((used[i - 1]["id"], b["id"], "bottom", "top", "info"))
    if lane == SYS and n["kind"] == "decision":
        d = _box(key, "decision", mx, MAIN_W, ("" if used else no) + text, text_w=MAIN_W * 0.55, min_h=44)
        d["h"] = max(44.0, len(d["lines"]) * LH * 1.7 + 14)
        d.update(y=yy, node=key)
        shapes.append(d)
        if used:
            inner.append((used[-1]["id"], d["id"], "bottom", "top", "work"))
    elif lane == SYS:
        used[-1]["role"] = "main"
    if data:
        ref = next((b for b in used if b["shape"] == "func"), used[0] if used else None)
        anchor = ref or next(s for s in shapes if s["id"] == key)
        data.update(y=anchor["y"] + (anchor["h"] - data["h"]) / 2, node=key)
        if data["y"] < 0:
            data["y"] = 0.0
        shapes.append(data)
        inner.append((anchor["id"], data["id"], "right", "left", "info"))
    if human and used:
        side = "right" if used[0]["x"] > shapes[-1]["x"] or used[0]["x"] > cx else "left"
        inner.append((key, used[0]["id"], side, "left" if side == "right" else "right", "work"))
    for e in n["ext"]:
        if e == lane or e not in lx:
            continue
        ifs = n["if"].get(e, [])
        text_ = _if_text(ifs) if ifs else _short(n["func"] or n["report"], 1) or "データの受け渡し"
        b = _box(f"{key}-ext-{len(shapes)}", "ext", lx[e] + lw[e] / 2 - EXT_W / 2, EXT_W, text_)
        b.update(y=y, node=key)
        shapes.append(b)
        src = used[-1]["id"] if used else key
        way = _way(ifs) if ifs else "out"
        if way == "in":
            inner.append((b["id"], src, "left", "right", "info"))
        else:
            inner.append((src, b["id"], "right", "left", "info", way == ""))
    if n["end"] and n["kind"] != "end":
        yb = max(s["y"] + s["h"] for s in shapes if s.get("node") == key)
        ax = next((s for s in shapes if s["id"] == key), used[-1] if used else shapes[0])
        e = {"id": f"{key}-end", "shape": "end", "x": ax["x"] + ax["w"] / 2 - 9, "y": yb + STACK_GAP, "w": 18.0, "h": 18.0, "lines": [],
             "node": key}
        shapes.append(e)
        src = used[-1]["id"] if (lane == SYS and used) else key
        inner.append((src, e["id"], "bottom", "top", "work"))
    return shapes, inner


def _anchor(n: dict, shapes: dict, out: bool) -> str:
    """業務の流れの線がつながる図形。"""
    key = n["key"]
    if not out and n["kind"] == "decision" and n["lane"] == SYS:
        for k in (f"{key}-screen", f"{key}-func", f"{key}-report"):
            if k in shapes:
                return k
    if key in shapes:
        return key
    if n["kind"] == "start":
        return f"{key}-start"
    if n["kind"] == "sys" or n["lane"] == SYS:
        order = [f"{key}-screen", f"{key}-func", f"{key}-report"]
        for k in (reversed(order) if out else order):
            if k in shapes:
                return k
    return key


def paginate(heights: list[float], max_h: float, gap: float = ROW_GAP) -> list[list[int]]:
    """段の高さの並びを max_h に入る頁に分ける。返す: 頁ごとの段の番号。"""
    pages: list[list[int]] = [[]]
    used = 0.0
    for i, h in enumerate(heights):
        if pages[-1] and used + h > max_h:
            pages.append([])
            used = 0.0
        pages[-1].append(i)
        used += h + gap
    return [p for p in pages if p]


def _heads(m: dict, keys: list[str], lx: dict, lw: dict) -> list[tuple]:
    out = []
    for k in keys:
        ln = m["lanes"].get(k) or {}
        if k == SYS:
            out.append((lx[k], lw[k], m["system"], ""))
            continue
        org, role = _s(ln.get("org")), _s(ln.get("role"))
        sub = (org if org == "外部の相手" else "外部のシステム") if ln.get("type") == "external" else (org if org != role else "")
        out.append((lx[k], lw[k], role, sub))
    return out


def _title_h(title: list, right: float) -> float:
    return 22.0 if all(len(_wrap(v, right * r - 40)) == 1 for (_, v), r in zip(title, TITLE_PARTS)) else TITLE_H


def _head_h(heads: list) -> float:
    return max([HEAD_H] + [(len(_wrap(role, w - 6)) + (len(_wrap(sub, w - 6)) if sub else 0)) * LH + 8 for _, w, role, sub in heads])


def _spread(want: dict[str, float], gap: float, right: float) -> dict[str, float]:
    """続きの丸の中心を、置きたい位置の順に gap 以上離して図の中に並べる。"""
    out: dict[str, float] = {}
    keys = sorted(want, key=lambda k: (want[k], k))
    x = -gap
    for k in keys:
        x = max(want[k], x + gap, 10.0)
        out[k] = x
    limit = right - 10.0
    for k in reversed(keys):   # 右へはみ出す分は左へ詰める
        out[k] = min(out[k], limit)
        limit = out[k] - gap
    return out


def _page(m: dict, shapes: dict, lines: list[dict], heads: list, right: float, bottom: float, p: int, n: int) -> dict:
    head_h, title_h = _head_h(heads), _title_h(m["title"], right)
    dy = head_h - HEAD_H + title_h - TITLE_H
    if dy:
        for s in shapes.values():
            s["y"] += dy
        for x in lines:
            for k in ("bus", "drop"):
                if k in x:
                    x[k] += dy
        bottom += dy
    _route(shapes, lines, 0.0, right, title_h + head_h + 2, bottom)
    _split_early(shapes, lines)
    labels = _labels(shapes, lines, bottom, right)
    kinds = {s["shape"] for s in shapes.values()} | {("flow" if x["kind"] == "work" else x["kind"]) for x in lines}
    if any(x["mail"] for x in lines):
        kinds.add("mail")
    legend = [(k, t) for k, t in LEGEND if k in kinds]
    h = max(bottom, title_h + 4 + 18 * len(legend) + 30)
    return {"w": right + LEG_W, "h": h, "right": right, "title": m["title"], "heads": heads, "head_h": head_h, "title_h": title_h,
            "shapes": list(shapes.values()), "lines": lines, "labels": labels, "legend": legend, "page": p + 1, "pages": n}


SPLIT = 5.0   # 分かれ目の下の辺から、横へ折れる線が幹を離れるまで


def _split_early(shapes: dict, lines: list[dict]) -> None:
    """分かれ目の下の辺を 2 本以上が使うとき、横へ折れる線はすぐ下で離す。

    共通の幹が長いと、真っすぐ下の線の条件の札がどちらの線のものか分からない。離した後の区間に札を置けるようにする。
    """
    downs: dict[str, list[dict]] = {}
    for ln in lines:
        a, pts = shapes[ln["from"]], ln["pts"]
        if a["shape"] == "decision" and len(pts) >= 2 and abs(pts[0][1] - a["y"] - a["h"]) < 0.5:
            downs.setdefault(ln["from"], []).append(ln)
    for group in downs.values():
        for ln in group:
            pts = [tuple(p) for p in ln["pts"]]
            if len(group) < 2 or len(pts) < 4 or abs(pts[1][1] - pts[2][1]) > 0.5 or pts[1][1] <= pts[0][1] + SPLIT:
                continue
            y = pts[0][1] + SPLIT
            moved = [pts[0], (pts[1][0], y), (pts[2][0], y), *pts[3:]]
            others = [x for x in lines if x is not ln]
            if not FL.check_through(list(shapes.values()), [{**ln, "pts": moved}]) and \
                    not any(_on_top(moved[1], moved[2], p, q) for x in others for p, q in zip(x["pts"], x["pts"][1:])):
                ln["pts"] = moved


def _on_top(a, b, p, q) -> bool:
    """横の区間 a-b が、別の線の横の区間 p-q と重なって走るか。"""
    return abs(p[1] - q[1]) < 0.5 and abs(a[1] - p[1]) < 2.0 and min(max(a[0], b[0]), max(p[0], q[0])) - max(min(a[0], b[0]), min(p[0], q[0])) > 2.0


def _line(a, b, fs, ts, kind, when="", mail=False, noarrow=False) -> dict:
    return {"from": a, "to": b, "from_side": fs, "to_side": ts, "kind": kind, "when": when, "mail": mail, "noarrow": noarrow}


# 全体の図の幅（システムの列は画面 → 機能 → データを横に並べて 1 業務 1 段にする）
O_BAND, O_HUMAN, O_SCREEN, O_FUNC, O_DATA, O_EXT, O_GAP, O_PAD = 76.0, 94.0, 88.0, 116.0, 76.0, 80.0, 12.0, 4.0
O_ROW_GAP = 14.0
O_BUS = 14.0                   # 段の下の、担当の線をまとめて通す道の高さ
CONN_ROOM = 22.0               # 段の上下の、続きの丸を置く高さ
TRUNK_ROOM = 28.0              # 分岐の幹を丸の上で分ける高さ
O_IN = 6.0                     # システムの列の左の、まとめた線が画面へ上る道の幅


def _o_lw(lanes: dict, keys: list[str]) -> dict:
    sysw = 2 * O_PAD + O_IN + O_SCREEN + O_FUNC + O_DATA + 2 * O_GAP
    return {k: sysw if k == SYS else (O_EXT if lanes[k]["type"] == "external" else O_HUMAN) + 2 * O_PAD for k in keys}


def _o_keys(m: dict, bps: list[str]) -> list[str]:
    """その業務の図に出る列。"""
    mine = [n for n in m["nodes"] if n["bp"] in bps]
    return _order(m["lanes"], {n["lane"] for n in mine} | {SYS} | {e for n in mine for e in n["ext"]})


def _o_split(m: dict, bps: list[str], avail: float) -> list[list[str]]:
    """担当の名前を隠さず 1 枚の幅に入るように、業務の順のまま図を分ける。"""
    out: list[list[str]] = []
    for bp in bps:
        if out and O_BAND + sum(_o_lw(m["lanes"], _o_keys(m, out[-1] + [bp])).values()) <= avail + FIT:
            out[-1].append(bp)
        else:
            out.append([bp])
    return out


def _o_band(m: dict, lx: dict, lw: dict, bp: str, name: str) -> tuple[dict, list[dict], float]:
    """1 業務の段の図形（y は 0 から）と線。"""
    shapes: dict[str, dict] = {}
    lines: list[dict] = []
    mine = [n for n in m["nodes"] if n["bp"] == bp]
    sysn = {k: _uniq(x for n in mine for x in n[k]) for k in ("screen", "func", "report", "data")}
    if SYS in lx:
        x0 = lx[SYS] + O_PAD + O_IN
        if sysn["screen"]:
            shapes[f"{bp}-screen"] = _box(f"{bp}-screen", "screen", x0, O_SCREEN, _short(sysn["screen"], 2), extra=9)
        if sysn["func"]:
            shapes[f"{bp}-func"] = _box(f"{bp}-func", "func", x0 + O_SCREEN + O_GAP, O_FUNC, _short(sysn["func"], 2), extra=3)
        if sysn["report"]:   # 帳票は機能が出す物なので、機能の列（機能の下）に置く
            shapes[f"{bp}-report"] = _box(f"{bp}-report", "report", x0 + O_SCREEN + O_GAP, O_FUNC, _short(sysn["report"], 2), extra=8)
        if sysn["data"]:
            shapes[f"{bp}-data"] = _box(f"{bp}-data", "data", x0 + O_SCREEN + O_FUNC + 2 * O_GAP, O_DATA, _short(sysn["data"], 2), extra=12)
    for a, b, fs, ts in ((f"{bp}-screen", f"{bp}-func", "right", "left"), (f"{bp}-func", f"{bp}-data", "right", "left"),
                         (f"{bp}-func", f"{bp}-report", "bottom", "top")):
        if a in shapes and b in shapes:
            lines.append(_line(a, b, fs, ts, "info"))
    for n in mine:
        if n["lane"] == SYS:
            continue
        ln = m["lanes"][n["lane"]]
        text = n["texts"][0] + (f" ほか {len(n['texts']) - 1}" if len(n["texts"]) > 1 else "")
        if n.get("notes"):
            text = f"{_short(n['notes'], 1)}: {text}"
        w = O_EXT if ln["type"] == "external" else min(O_HUMAN, lw[n["lane"]] - 2 * O_PAD)
        uses = n["screen"] or n["func"] or n["report"]
        shape = "ext" if ln["type"] == "external" else ("syswork" if uses else "work")
        b = _box(n["key"], shape, lx[n["lane"]] + lw[n["lane"]] / 2 - w / 2, w, text)
        shapes[n["key"]] = b
        target = f"{bp}-screen" if n["screen"] and f"{bp}-screen" in shapes else \
            (f"{bp}-func" if f"{bp}-func" in shapes else f"{bp}-report") if uses else None
        if target in shapes:
            # 右にほかの担当の箱がある担当は下から出す。右の辺から出すと、箱と箱が線でつながった順番の流れに見える
            behind = any(o["lane"] != SYS and lx[o["lane"]] > lx[n["lane"]] for o in mine)
            lines.append(_line(n["key"], target, "bottom" if behind else "right", "left", "work", mail=n["mail"]))
    for e in _uniq(x for n in mine for x in n["ext"]):
        if e not in lx:
            continue
        ifs = _uniq(i for n in mine for i in n["if"].get(e, []))
        key = next((n["key"] for n in mine if n["lane"] == e), None)
        way = "out"
        if key is None:
            key = f"{bp}-ext-{e}"
            shapes[key] = _box(key, "ext", lx[e] + lw[e] / 2 - O_EXT / 2, O_EXT, _if_text(ifs) if ifs else "データの受け渡し")
            way = _way(ifs) if ifs else "out"
        target = next((k for k in (f"{bp}-func", f"{bp}-report", f"{bp}-data", f"{bp}-screen") if k in shapes), None)
        if target and way == "in":
            lines.append(_line(key, target, "left", "right", "info"))
        elif target:
            lines.append(_line(target, key, "right", "left", "info", noarrow=way == ""))
    for n in mine:   # 外部のシステムが受け持つ手順の箱は、新しいシステムと情報の流れでつなぐ
        k = n["key"]
        if m["lanes"][n["lane"]]["type"] == "external" and f"{bp}-func" in shapes and not any(k in (x["from"], x["to"]) for x in lines):
            lines.append(_line(f"{bp}-func", k, "right", "left", "info") if n.get("recv") else _line(k, f"{bp}-func", "left", "right", "info"))
    shapes[f"biz-{bp}"] = _box(f"biz-{bp}", "biz", 9.0, O_BAND - 13, name)
    report, func = shapes.get(f"{bp}-report"), shapes.get(f"{bp}-func")
    under = report if func else None   # 機能の下に置く帳票は、横一列の並びの外
    h = max(s["h"] for s in shapes.values() if s is not under)
    for s in shapes.values():
        s["y"] = (h - s["h"]) / 2
    if under:
        report["y"] = func["y"] + func["h"] + O_GAP
        h = max(h, report["y"] + report["h"])
    bused = [x for x in lines if x["from_side"] == "bottom" and x["from"] != f"{bp}-func"]   # 担当の箱から下へ出る線
    for x in bused:   # 段の下の道を通して、行き先の左へ上る（行き先が違えば道の高さを変える）
        x["bus"] = h + (6.0 if x["to"].endswith("-screen") else 11.0)
    return shapes, lines, h + (O_BUS if bused else 0.0)


def _layout_overview(m: dict, max_h: float | None, max_w: float) -> list[dict]:
    m = merge_same_lanes(m)
    bps = [b for b, _ in m["bands"]]
    at = {b: i for i, b in enumerate(bps)}
    names = dict(m["bands"])
    groups = _o_split(m, bps, max_w - LEG_W)
    cols, built = [], []
    for g in groups:
        keys = _o_keys(m, g)
        lw = _narrow(m["lanes"], keys, _o_lw(m["lanes"], keys), max_w - LEG_W - O_BAND, O_PAD)
        lx, x = {}, O_BAND
        for k in keys:
            lx[k] = x
            x += lw[k]
        cols.append((keys, lx, lw, x))
        built += [_o_band(m, lx, lw, bp, names[bp]) for bp in g]
    # 隣でない業務との線がある段は、上（入る）・下（出る）に続きの丸を置く所を空ける（頁をまたがないときは使わない余白）
    above = [CONN_ROOM if any(at[b] == i and at[a] != i - 1 for a, b, _ in m["edges"]) and i else 0.0 for i in range(len(bps))]
    below = [CONN_ROOM if any(at[a] == i and at[b] != i + 1 for a, b, _ in m["edges"]) else 0.0 for i in range(len(bps))]
    top = TITLE_H + HEAD_H + 34   # 開始の印と、先頭の段に入る続きの丸を置く所
    heights = [h + above[i] + below[i] for i, (_, _, h) in enumerate(built)]
    pages, col_of = [], []
    for gi, g in enumerate(groups):
        idx = [at[b] for b in g]
        for pg in ([list(range(len(idx)))] if max_h is None else paginate([heights[i] for i in idx], max_h - top - 26, O_ROW_GAP)):
            pages.append([idx[j] for j in pg])
            col_of.append(gi)
    page_of = {bps[i]: p for p, pg in enumerate(pages) for i in pg}
    cross = [(a, b) for a, b, _ in m["edges"] if page_of[a] != page_of[b]]
    letters = {e: chr(ord("A") + i % 26) for i, e in enumerate(cross)}
    last = _last(bps, m["edges"])
    out = []
    for p, pg in enumerate(pages):
        keys, lx, lw, right = cols[col_of[p]]
        shapes: dict[str, dict] = {}
        lines: list[dict] = []
        y = top
        span: dict[str, tuple[float, float]] = {}   # 業務 → (段の上端, 下端)
        for i in pg:
            sh, ln, h = built[i]
            up = above[i] if i != pg[0] else 0.0   # 頁の先頭の段に入る丸は、見出しの下に置く
            y += up
            for k, s in sh.items():
                shapes[k] = {**s, "y": s["y"] + y}
            lines += [{**x, "bus": x["bus"] + y} if "bus" in x else dict(x) for x in ln]
            span[bps[i]] = (y, y + h)
            y += h + below[i] + O_ROW_GAP
        bottom = y - O_ROW_GAP + 10

        def circles(want: list[tuple[str, str]], cy: float, bp: str, through: bool) -> None:
            """業務の箱の上か下に、字の丸を横に並べる。同じ箱にまっすぐの線があるときは右へ寄せる。"""
            b = shapes[f"biz-{bp}"]
            x = b["x"] + b["w"] / 2 + (22.0 if through else 0.0)
            for cid, letter in want:
                shapes[cid] = {"id": cid, "shape": "conn", "x": x - 8, "y": cy, "w": 16.0, "h": 16.0, "lines": [letter]}
                x += 20.0

        first = bps[0]
        for i in pg:
            bp = bps[i]
            ins = [(f"from-{letters[(a, b)]}", letters[(a, b)]) for a, b in cross if b == bp and page_of[b] == p]
            outs = [(f"to-{letters[(a, b)]}", letters[(a, b)]) for a, b in cross if a == bp and page_of[a] == p]
            if ins:
                direct = bp == first or any(b == bp and page_of[a] == p for a, b, _ in m["edges"])
                cy = TITLE_H + HEAD_H + 8 if i == pg[0] else span[bp][0] - CONN_ROOM + 2
                circles(ins, cy, bp, direct)
                lines += [_line(cid, f"biz-{bp}", "bottom", "top", "work") for cid, _ in ins]
            if outs:
                direct = (bp == last and bp == bps[-1]) or any(a == bp and page_of[b] == p for a, b, _ in m["edges"])
                circles(outs, span[bp][1] + 4, bp, direct)
                lines += [_line(f"biz-{bp}", cid, "bottom", "top", "work") for cid, _ in outs]
                bottom = max(bottom, span[bp][1] + 26)
        for a, b, _ in m["edges"]:
            if page_of[a] == p and page_of[b] == p:
                sa, sb = shapes[f"biz-{a}"], shapes[f"biz-{b}"]
                fs, ts = _sides(sa, sb, False)
                lines.append(_line(f"biz-{a}", f"biz-{b}", fs, ts, "work"))
        if page_of[first] == p:
            b = shapes[f"biz-{first}"]
            shapes["start"] = {"id": "start", "shape": "start", "x": b["x"] + b["w"] / 2 - 8, "y": TITLE_H + HEAD_H + 8, "w": 16.0, "h": 16.0,
                               "lines": []}
            lines.append(_line("start", f"biz-{first}", "bottom", "top", "work"))
        if page_of[last] == p and last == bps[-1]:
            b = shapes[f"biz-{last}"]
            shapes["end"] = {"id": "end", "shape": "end", "x": b["x"] + b["w"] / 2 - 9, "y": b["y"] + b["h"] + 12, "w": 18.0, "h": 18.0,
                             "lines": []}
            lines.append(_line(f"biz-{last}", "end", "bottom", "top", "work"))
            bottom = max(bottom, shapes["end"]["y"] + 24)
        heads = [(0.0, O_BAND, "業務", "")] + _heads(m, keys, lx, lw)
        title = m["title"]
        if len(groups) > 1:   # 図を分けたときは、見出しの部署と範囲をその図の業務にする
            mine = groups[col_of[p]]
            orgs = _uniq(m["lanes"][k].get("org") or m["lanes"][k]["role"] for k in keys if k != SYS and m["lanes"][k]["type"] == "user")
            title = [title[0], ("部署", _short(orgs, 3) or "—"),
                     ("範囲", names[mine[0]] if len(mine) == 1 else f"{names[mine[0]]}〜{names[mine[-1]]}")]
        for k in keys:
            members = (m["lanes"].get(k) or {}).get("members")
            if members:
                note = _box(f"{MERGED}-{k}", "text", 4.0, right - 8, f"「{m['lanes'][k]['role']}」の列に含む担当: " + "・".join(members), min_h=14)
                note["y"] = bottom
                shapes[note["id"]] = note
                bottom += note["h"] + 4
        page = _page({**m, "title": title}, shapes, lines, heads, right, bottom, p, len(pages))
        # 始まりの箱（入る線が無くてよい）: 担当の箱と、前の業務が無い業務
        nexts = {b for _, b, _ in m["edges"]}
        page["entries"] = {s["id"] for s in page["shapes"] if s["shape"] == "start" or str(s["id"]).startswith("from-")
                           or any(s["id"] == n["key"] and n["lane"] != SYS
                                  and not (n.get("recv") and m["lanes"][n["lane"]]["type"] == "external") for n in m["nodes"])
                           or (str(s["id"]).startswith("biz-") and s["id"][4:] not in nexts)
                           or str(s["id"]).endswith(("-screen", "-func", "-report", "-data")) or "-ext-" in str(s["id"])}
        out.append(page)
    return out


def layout(m: dict, max_h: float | None = None, max_w: float = MAX_W) -> list[dict]:
    """図の中身を座標（pt）にする。返す: 頁の並び。頁 = {w, h, title, heads, shapes, lines, labels, legend, …}。"""
    m = {**m, "nodes": [dict(n) for n in m["nodes"]]}
    if m["bands"]:
        return _layout_overview(m, max_h, max_w)
    rowlist = rows(m)
    has_data = any(n["data"] for n in m["nodes"])
    keys = _order(m["lanes"], {k for k in _used(m["nodes"]) if k in m["lanes"] or k == SYS})
    lw = {k: _width(m["lanes"], [k], has_data) for k in keys}
    lw = _narrow(m["lanes"], keys, lw, max_w - LEG_W, PAD)
    natural = sum(lw.values())
    if natural < 420:   # 列が少ないときは広げる（見出しが入る幅）
        lw = {k: v * 420 / natural for k, v in lw.items()}
    lx, x = {}, 0.0
    for k in keys:
        lx[k] = x
        x += lw[k]
    right = x
    built = []
    for r in rowlist:
        parts = [_items_of(n, lx, lw, has_data) for n in r]
        built.append((parts, max(s["y"] + s["h"] for sh, _ in parts for s in sh)))
    top = TITLE_H + HEAD_H + 30
    pages = [list(range(len(built)))] if max_h is None else paginate([h for _, h in built], max_h - top - 30)
    page_of = {n["key"]: p for p, pg in enumerate(pages) for i in pg for n in rowlist[i]}
    cross = [(a, b, w) for a, b, w in m["edges"] if page_of.get(a) != page_of.get(b)]
    letters = {b: chr(ord("A") + i % 26) for i, b in enumerate(_uniq(b for _, b, _ in cross))}   # 行き先が同じなら同じ字
    by = {n["key"]: n for n in m["nodes"]}
    out = []
    for p, pg in enumerate(pages):
        shapes: dict[str, dict] = {}
        lines: list[dict] = []
        y = top
        for i in pg:
            parts, h = built[i]
            for sh, inner in parts:
                for s in sh:
                    shapes[s["id"]] = {**s, "y": s["y"] + y}
                lines += [_line(a, b, fs, ts, k, noarrow=bool(rest and rest[0])) for a, b, fs, ts, k, *rest in inner]
            y += h + ROW_GAP
        bottom = max([s["y"] + s["h"] for s in shapes.values()] + [top]) + 12
        outgoing = [e for e in cross if page_of[e[0]] == p]
        if outgoing:
            bottom += 22

        outs: dict[str, list] = {}   # 字 → [(元の図形, 条件, 線の種類)]
        ins: dict[str, tuple] = {}   # 字 → (行き先の図形, 線の種類)
        for a, b, w in m["edges"]:
            pa, pb = page_of.get(a), page_of.get(b)
            if pa != p and pb != p:
                continue
            na, nb = by[a], by[b]
            sa = _anchor(na, shapes, True) if pa == p else None
            after = next((k for k in (f"{a}-func", f"{a}-report") if k in shapes), None)
            if pa == p and nb["lane"] == SYS and na["lane"] != SYS and after:
                sa = after   # 人が画面で行った後の続きは、システムの機能から
            sb = _anchor(nb, shapes, False) if pb == p else None
            outside = [m["lanes"].get(x["lane"], {}).get("type") == "external" for x in (na, nb)]
            kind = "info" if outside[0] != outside[1] else "work"   # 境目を越える線は情報の流れ（BPMN のメッセージの流れ）。頁をまたいでも同じ
            if sa is not None and sb is not None and sa in shapes and sb in shapes:
                taken = na["kind"] == "decision" and any(x_["from"] == sa for x_ in lines)
                fs, ts = _sides(shapes[sa], shapes[sb], taken)
                lines.append(_line(sa, sb, fs, ts, kind, w, nb["mail"]))
            elif pa == p and sa in shapes:
                outs.setdefault(letters[b], []).append((sa, w, kind))
            elif pb == p and sb in shapes:
                ins[letters[b]] = (sb, "info" if kind == "info" else ins.get(letters[b], (sb, "work"))[1])

        def mid(sid):
            return shapes[sid]["x"] + shapes[sid]["w"] / 2

        # 出口の全部が次の頁へ行く分岐は、真下の 1 本の幹から丸ごとに分ける（菱形の中を線が横切らず、札が丸の手前に並ぶ）
        direct = {x["from"] for x in lines}
        count: dict[str, int] = {}
        for v in outs.values():
            for sa, _, _ in v:
                count[sa] = count.get(sa, 0) + 1
        trunk = {sa for sa, n in count.items() if n >= 2 and sa not in direct and shapes[sa]["shape"] == "decision"}
        if trunk:
            bottom += TRUNK_ROOM
        wide = max([_label_w(w) for v in outs.values() for _, w, _ in v if w], default=8.0)   # 丸の間に条件の札が入るだけ離す
        want = {k: mid(v[0][0]) for k, v in outs.items()}
        turn: dict[str, int] = {}   # 1 つの分岐から出る丸は、真下・右・左の順に置く（菱形の 3 つの頂点から出す）
        for k, v in sorted(outs.items()):
            sa = v[0][0]
            if shapes[sa]["shape"] == "decision":
                i = turn[sa] = turn.get(sa, -1) + 1
                want[k] += (0.0, 1.0, -1.0)[i % 3] * (wide + 16.0)
        for letter, x_ in _spread(want, wide + 16.0, right).items():
            cid = f"to-{letter}"
            shapes[cid] = {"id": cid, "shape": "conn", "x": x_ - 8, "y": bottom - 20, "w": 16.0, "h": 16.0, "lines": [letter]}
            for sa, w, kind in outs[letter]:
                side = "bottom"
                if shapes[sa]["shape"] == "decision" and abs(x_ - mid(sa)) > 8:
                    side = "left" if x_ < mid(sa) else "right"
                lines.append(_line(sa, cid, side, "top", kind, w))
                if sa in trunk:
                    lines[-1].update(from_side="bottom", drop=bottom - 46.0, trunk=True)
        for letter, x_ in _spread({k: mid(v[0]) for k, v in ins.items()}, 24.0, right).items():
            cid = f"from-{letter}"
            shapes[cid] = {"id": cid, "shape": "conn", "x": x_ - 8, "y": TITLE_H + HEAD_H + 6, "w": 16.0, "h": 16.0, "lines": [letter]}
            lines.append(_line(cid, ins[letter][0], "bottom", "top", ins[letter][1]))
        _fan_out(shapes, lines)
        page = _page(m, shapes, lines, _heads(m, keys, lx, lw), right, bottom, p, len(pages))
        entered = {b for _, b, _ in m["edges"]}
        page["entries"] = {s["id"] for s in page["shapes"] if str(s["id"]).startswith("from-") or "-ext-" in str(s["id"])
                           or (s.get("node") and s["node"] not in entered and s["id"] == _anchor(by[s["node"]], shapes, False))}
        out.append(page)
    return out


LEGEND = [("start", "開始"), ("end", "終了"), ("biz", "業務"), ("work", "作業"), ("syswork", "システム作業"), ("func", "システム機能"),
          ("screen", "画面"), ("report", "帳票"), ("data", "データ"), ("ext", "外部システム"), ("decision", "分岐・合流"),
          ("flow", "作業の流れ"), ("info", "情報の流れ"), ("mail", "メール送信"), ("conn", "続きの記号")]


def _sides(a: dict, b: dict, taken: bool) -> tuple[str, str]:
    ax, bx = a["x"] + a["w"] / 2, b["x"] + b["w"] / 2
    if b["y"] >= a["y"] + a["h"] - 1:
        if taken and abs(bx - ax) > 4:
            return ("right" if bx > ax else "left"), "top"
        return "bottom", "top"
    if a["y"] >= b["y"] + b["h"] - 1:
        return ("left", "left") if bx <= ax else ("right", "right")
    return ("right", "left") if bx > ax else ("left", "right")


def _fan_out(shapes: dict, lines: list[dict]) -> None:
    """分岐から出る線は、菱形の別の頂点から出す。同じ頂点と区間を共有すると、条件の札がどちらの線の物か読めない。"""
    by: dict[str, list[dict]] = {}
    for ln in lines:
        if shapes[ln["from"]]["shape"] == "decision" and "drop" not in ln:
            by.setdefault(ln["from"], []).append(ln)
    for sid, out in by.items():
        if len(out) < 2:
            continue
        d = shapes[sid]

        def off(ln):
            t = shapes[ln["to"]]
            return t["x"] + t["w"] / 2 - d["x"] - d["w"] / 2

        order = sorted(out, key=lambda ln: (shapes[ln["to"]]["y"] < d["y"], abs(off(ln)) > 4, shapes[ln["to"]]["y"]))
        order[0]["from_side"], order[0]["to_side"] = _sides(d, shapes[order[0]["to"]], False)
        free = [s for s in ("left", "right") if s != order[0]["from_side"]]
        for ln in order[1:]:
            want = "left" if off(ln) < -4 else "right" if off(ln) > 4 else None
            side = want if want in free else (free[0] if free else "bottom")
            if side in free:
                free.remove(side)
            below = shapes[ln["to"]]["y"] >= d["y"] + d["h"] - 1
            ln["from_side"] = side
            ln["to_side"] = side if abs(off(ln)) <= 4 or not below else "top"


def _route(shapes: dict, lines: list[dict], left: float, right: float, top: float, bottom: float) -> None:
    """線の道（pt の点の列）を決める。業務フローの図と同じ引き直し（箱の文字を横切らない・重ねない）。"""
    import render_slides as S
    u = 12700
    boxes = {k: {"x": int(s["x"] * u), "y": int(s["y"] * u), "w": int(s["w"] * u), "h": int(s["h"] * u),
                 "shape": "diamond" if s["shape"] == "decision" else "rect"} for k, s in shapes.items() if s["shape"] != "text"}
    routes = []
    fixed = [x for x in lines if "drop" in x]
    for ln in fixed:   # 分岐の幹: 下りて、横へ、丸の上から入る
        a, b = shapes[ln["from"]], shapes[ln["to"]]
        xa, xb = a["x"] + a["w"] / 2, b["x"] + b["w"] / 2
        ln["pts"] = [(xa, a["y"] + a["h"]), (xa, ln["drop"]), (xb, ln["drop"]), (xb, b["y"])] if abs(xa - xb) > 0.5 else \
            [(xa, a["y"] + a["h"]), (xb, b["y"])]
    bused = [x for x in lines if "bus" in x]
    lines = [x for x in lines if "bus" not in x and "drop" not in x]
    for ln in bused:
        a, b = shapes[ln["from"]], shapes[ln["to"]]
        xa, xb, yb = a["x"] + a["w"] / 2, b["x"] - 6.0, b["y"] + b["h"] / 2
        ln["pts"] = [(xa, a["y"] + a["h"]), (xa, ln["bus"]), (xb, ln["bus"]), (xb, yb), (b["x"], yb)]
    for ln in lines:
        a, b = boxes[ln["from"]], boxes[ln["to"]]
        routes.append({"from": ln["from"], "to": ln["to"], "from_side": ln["from_side"], "to_side": ln["to_side"],
                       "pts": S._collapse(S.route_points(a, b, ln["from_side"], ln["to_side"]))})
    frame = (int(left * u), int(top * u), int(right * u), int(bottom * u), [int(top * u), int(bottom * u)])
    drawn = S.separate_lines(S.detour_lines(routes, boxes, frame), boxes)
    for ln, r in zip(lines, drawn):
        ln.update(from_side=r["from_side"], to_side=r["to_side"], pts=[(px / u, py / u) for px, py in r["pts"]])


def _label_w(text: str) -> float:
    """条件の札の幅。テキストの枠の余白（左右で約 6pt）を引いてもゆとりを残す。"""
    return sum(1.0 if ord(c) > 255 else 0.7 for c in text) * PT + 12


def _halves(text: str) -> list[str]:
    """札を 2 行に分ける。真ん中に近い区切り（「・」と助詞の後）で切り、無ければ真ん中で切る。"""
    if len(text) < 4:
        return [text]
    mid = len(text) / 2
    cuts = [i + 1 for i, c in enumerate(text[:-2]) if c in "・がをにはので、 " and i >= 1]
    at = min(cuts, key=lambda i: abs(i - mid)) if cuts else round(mid)
    return [text[:at].strip(), text[at:].strip()]


def _labels(shapes: dict, lines: list[dict], bottom: float, right: float) -> list[dict]:
    """線の条件の札と、メール送信の印の置き場所。箱と線に重ねず、自分の線に一番近く、始点の側（figure_lint の決まり）。"""
    taken = [(s["x"], s["y"], s["x"] + s["w"], s["y"] + s["h"]) for s in shapes.values()]
    for ln in lines:   # 札は線にも重ねない
        for (x1, y1), (x2, y2) in zip(ln["pts"], ln["pts"][1:]):
            taken.append((min(x1, x2) - 1.5, min(y1, y2) - 1.5, max(x1, x2) + 1.5, max(y1, y2) + 1.5))
    out = []

    def hit(x, y, w, h) -> float:
        return sum(max(0.0, min(x + w, c) - max(x, a)) * max(0.0, min(y + h, d) - max(y, b)) for a, b, c, d in taken)

    for ln in lines:
        text = ln["when"] or ("メール送信" if ln["mail"] else "")
        if not text:
            continue
        pts = ln["pts"]

        def cost(c, ln=ln):
            x, y, w, h, rows_ = c
            lb = {"x": x, "y": y, "w": w, "h": h, "text": "", "from": ln["from"], "to": ln["to"]}
            return (len(FL.check_label_clear(list(shapes.values()), [lb])), len(FL.check_labels(lines, [lb])),
                    round(hit(x, y, w, h)), len(rows_), FL.arc_position(lb, ln["pts"]))

        best = None
        for rows_ in ([text], _halves(text)):   # 1 行で形や線を避けられないときだけ 2 行にする
            w = max(_label_w(r) for r in rows_)
            h = 14.0 + LH * (len(rows_) - 1)
            cands = []
            if ln.get("trunk"):   # 幹から分けた線の札は、分かれた後の丸への縦の区間の脇に置く
                x, y = pts[-1][0], pts[-1][1] - h - 2   # 丸のすぐ上（横の道から離す）
                cands = [(x + 3, y), (x - w - 3, y)]
            for (x1, y1), (x2, y2) in zip(pts, pts[1:]) if not cands else []:
                for f in (i / 20 for i in range(1, 21)):   # 形の間の狭い空きにも置けるように細かく試す
                    x, y = x1 + (x2 - x1) * f, y1 + (y2 - y1) * f
                    if abs(x1 - x2) < 0.5:
                        cands += [(x + 3, y - h / 2), (x - w - 3, y - h / 2)]
                    else:
                        cands += [(x - w / 2, y - h - 2), (x - w / 2, y + 2), (x + 2, y - h - 2), (x - w - 2, y - h - 2)]
            cands = [c for c in cands if c[0] >= 0 and c[0] + w <= right and c[1] + h <= bottom] or [(pts[0][0], pts[0][1])]   # 図の枠の中
            got = min(((x, y, w, h, rows_) for x, y in cands), key=cost)
            if best is None or cost(got) < cost(best):
                best = got
            if not any(cost(best)[:2]):
                break
        x, y, w, h, rows_ = best
        taken.append((x, y, x + w, y + h))
        out.append({"x": x, "y": y, "w": w, "h": h, "text": text, "rows": rows_, "mail": ln["mail"], "from": ln["from"], "to": ln["to"]})
    return out


# ---------------------------------------------------------------- 表（図と対）
TABLE_COLS = [("bp", "業務"), ("no", "No"), ("who", "誰が"), ("step", "作業"), ("screen", "使う画面・帳票"), ("func", "機能"), ("data", "データ"),
              ("ext", "外部のシステム")]


def table_rows(data: dict, m: dict) -> list[dict]:
    """図の節 1 つが 1 行（全体の図は業務 × 担当、業務の図は手順と終了。番号の順）。画面・機能・データは省かず全部。"""
    names = {str(b["id"]): DG.label_of(b, "name") for b in _bps(data)}
    out = []
    nodes = m["nodes"] if m["bands"] else sorted(m["nodes"], key=lambda n: int(n["no"] or 0))
    for n in nodes:
        end = n["kind"] == "end" and not m["bands"] and n["no"]   # 図で番号を付けた終了は、表にも行を持つ
        if not n["text"] and not n.get("texts") and not end:
            continue
        ln = m["lanes"].get(n["lane"]) or {}
        who = m["system"] if n["lane"] == SYS else _s(ln.get("role"))
        step = "／".join(_uniq(n["texts"])) if n.get("texts") else (n["full"][0] if n["full"] else n["text"])
        if end:
            who, step = "—", f"終了: {n['end']}" if n["end"] else "終了"
        ext = [(m["lanes"].get(e) or {}).get("role") or e for e in n["ext"]] + ([who] if ln.get("type") == "external" else [])
        cell = {k: "・".join(v) or ("未記載" if k in n["miss"] else "該当なし")   # 未記載＝原本に書いていない。該当なし＝もともと無い
                for k, v in (("screen", n["screen"] + n["report"]), ("func", n["func"]), ("data", n["data"]))}
        out.append({"bp": names.get(n["bp"], n["bp"]), "no": n["no"] or "", "who": who, "step": step, **cell,
                    "ext": "・".join(_uniq(ext)) or "該当なし"})
    return out


def missing_note(rows_: list[dict]) -> str:
    """表の「未記載」の件数（0 なら空）。図と表の注に出す。"""
    n = [(t, sum(r[k] == "未記載" for r in rows_)) for k, t in (("screen", "画面・帳票"), ("func", "機能"), ("data", "データ"))]
    got = "・".join(f"{t} {c} 件" for t, c in n if c)
    return f"原本に書いていない欄は「未記載」（{got}）。もともと無い欄は「該当なし」" if got else ""


def cols_for(m: dict) -> list[tuple[str, str]]:
    return [(k, t) for k, t in TABLE_COLS if not (k == "bp" and not m["bands"]) and not (k == "no" and m["bands"])]


def _value(val: str, width: float) -> list[str]:
    """上の見出しの値を 2 行までに。入らなければ括弧書きを除き、それでも入らなければ「…」で切る。"""
    lines = _wrap(val, width)
    if len(lines) > 2:
        val = re.sub(r"[（(][^（）()]*[）)]", "", val)
        lines = _wrap(val, width)
    if len(lines) > 2:
        lines = lines[:2]
        lines[1] = lines[1][:-1] + "…"
    return lines


def _screen_parts(x: float, y: float, w: float, h: float) -> tuple[tuple, list[tuple]]:
    """画面の形: (画面の枠, [支え, 台])。図の箱と凡例の小さい形で同じ作りにする（HTML・スライド・Excel が使う）。"""
    stand, neck, base = (9.0, 12.0, 36.0) if h > 20 else (4.0, 6.0, 14.0)
    return (x, y, w, h - stand), [(x + w / 2 - neck / 2, y + h - stand, neck, stand * 5 / 9),
                                  (x + w / 2 - base / 2, y + h - stand * 4 / 9, base, stand / 3)]


# ---------------------------------------------------------------- HTML（SVG）
def _data_model(data: dict, of: str | None):
    refs = Refs(data, "req")
    if of:
        return detail_model(data, refs, of)
    return overview_model(data, refs)


def _svg_text(f, x, y, lines, *, size=PT, weight=400, fill=None, anchor="middle"):
    for i, t in enumerate(lines):
        f.add(f'<text x="{x:.1f}" y="{y + i * LH:.1f}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" '
              f'fill="{fill or DG.T}">{DG.esc(DG.reader(t))}</text>')


def _svg_shape(f, s: dict) -> None:
    x, y, w, h, k = s["x"], s["y"], s["w"], s["h"], s["shape"]
    cx, cy = x + w / 2, y + h / 2
    n = len(s["lines"])
    ty = cy - n * LH / 2 + LH - 3.5

    def rc(fill, stroke, rx, sw=1.2, dx=0.0):
        f.add(DG.rect(x + dx, y + dx, w - 2 * dx, h - 2 * dx, fill=fill, stroke=stroke, sw=sw, rx=rx))

    if k == "work":
        rc(DG.BG2, DG.T, 1)
    elif k == "biz":
        rc(DG.BG3, DG.T, 3, 1.6)
    elif k == "syswork":
        rc(DG.BG2, DG.T, 9)
    elif k == "func":
        rc(DG.SYSF, DG.AC, 9)
        rc("none", DG.AC, 7, 1, 3)
    elif k == "ext":
        rc(DG.EXTF, DG.INFO, 9)
        rc("none", DG.INFO, 7, 1, 3)
    elif k == "screen":
        body, parts = _screen_parts(x, y, w, h)
        f.add(DG.rect(*body, fill=DG.SYSF, stroke=DG.AC, sw=2.2, rx=2))
        for part in parts:
            f.add(DG.rect(*part, fill=DG.AC, stroke=DG.AC, sw=1, rx=0))
        ty = y + body[3] / 2 - n * LH / 2 + LH - 3.5
    elif k == "report":   # 帳票（下が波形の紙の形）
        d = min(6.0, h * 0.25)
        f.add(f'<path d="M{x},{y} H{x + w} V{y + h - d} C{x + w * 0.7},{y + h - 2 * d} {x + w * 0.3},{y + h + d * 0.8} {x},{y + h - d * 0.4} Z" '
              f'fill="{DG.BG2}" stroke="{DG.AC}" stroke-width="1.6"/>')
        ty = y + (h - d) / 2 - n * LH / 2 + LH - 3.5
    elif k == "data":
        e = 6.0
        f.add(f'<path d="M{x},{y + e} V{y + h - e} C{x},{y + h + e / 3} {x + w},{y + h + e / 3} {x + w},{y + h - e} V{y + e}" '
              f'fill="{DG.BG2}" stroke="{DG.AC}" stroke-width="1.2"/>'
              f'<ellipse cx="{cx}" cy="{y + e}" rx="{w / 2}" ry="{e}" fill="{DG.BG2}" stroke="{DG.AC}" stroke-width="1.2"/>')
        ty = y + e + (h - e) / 2 - n * LH / 2 + LH - 2
    elif k == "decision":
        f.add(f'<path d="M{cx},{y} L{x + w},{cy} L{cx},{y + h} L{x},{cy} Z" fill="color-mix(in srgb,{DG.INFO} 9%,{DG.BG2})" '
              f'stroke="{DG.T}" stroke-width="1.3"/>')
    elif k == "start":
        f.add(f'<circle cx="{cx}" cy="{cy}" r="{w / 2}" fill="{DG.T}"/>')
    elif k == "end":
        f.add(f'<circle cx="{cx}" cy="{cy}" r="{w / 2 - 1}" fill="{DG.BG}" stroke="{DG.T}" stroke-width="2"/>'
              f'<circle cx="{cx}" cy="{cy}" r="{w / 2 - 5}" fill="{DG.T}"/>')
    elif k == "conn":
        f.add(f'<circle cx="{cx}" cy="{cy}" r="{w / 2}" fill="{DG.BG}" stroke="{DG.T}" stroke-width="1.3"/>')
        ty = cy + 3.5
    if k not in ("start", "end"):
        _svg_text(f, cx, ty, s["lines"], weight=600 if k in ("decision", "conn") else 500)


def _svg_line(f, ln: dict) -> None:
    pts = ln["pts"]
    info = ln["kind"] == "info"
    if ln.get("noarrow"):   # 向きの記載が無い外部 IF（矢じりを付けない。向きを推して描かない）
        d = "M" + " L".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        f.add(f'<path d="{d}" fill="none" stroke="{DG.T}" stroke-width="1.3" stroke-dasharray="2 3"/>')
        return
    f.arrow(pts, color=DG.T, marker="aT", dash="2 3" if info else False, sw=1.3)


def _mail_svg(f, x, y) -> None:
    f.add(f'<rect x="{x:.1f}" y="{y + 2:.1f}" width="14" height="10" fill="{DG.BG}" stroke="{DG.T}" stroke-width="1"/>'
          f'<path d="M{x:.1f},{y + 2:.1f} l7,6 l7,-6" fill="none" stroke="{DG.T}" stroke-width="1"/>')


def svg(page: dict, f) -> None:
    w, right = page["w"], page["right"]
    # 見出し（業務・部署・範囲）
    x = 0.0
    tw = [right * r for r in TITLE_PARTS]
    th = page["title_h"]
    for (label, val), cw in zip(page["title"], tw):
        f.add(DG.rect(x, 0, 36, th - 4, fill=DG.SYSF, stroke=DG.T, sw=1, rx=0))
        f.add(DG.rect(x + 36, 0, cw - 36, th - 4, fill=DG.BG, stroke=DG.T, sw=1, rx=0))
        _svg_text(f, x + 18, th / 2 + 1, [label], weight=700)
        lines = _value(val, cw - 40)
        _svg_text(f, x + 36 + (cw - 36) / 2, th / 2 - len(lines) * LH / 2 + 7.5, lines)
        x += cw
    bottom = page["h"]
    for hx, hw, role, org in page["heads"]:
        f.add(DG.rect(hx, th, hw, page["head_h"], fill=DG.BG3, stroke=DG.T, sw=1, rx=0))
        f.add(DG.rect(hx, th + page["head_h"], hw, bottom - th - page["head_h"], fill="none", stroke=DG.BD2, sw=1, rx=0))
        rl = _wrap(role, hw - 6)
        ol = _wrap(org, hw - 6) if org else []
        yy = th + page["head_h"] / 2 - (len(rl) + len(ol)) * LH / 2 + LH - 3.5
        _svg_text(f, hx + hw / 2, yy, rl, weight=700)
        _svg_text(f, hx + hw / 2, yy + len(rl) * LH, ol, size=9, fill=DG.M)
    for s in page["shapes"]:
        _svg_shape(f, s)
    for ln in page["lines"]:
        _svg_line(f, ln)
    for lb in page["labels"]:
        f.add(DG.rect(lb["x"], lb["y"], lb["w"], lb["h"], fill=DG.BG, stroke="none", sw=0, rx=2))
        _svg_text(f, lb["x"] + lb["w"] / 2, lb["y"] + 10.5, lb["rows"], weight=700)
        if lb["mail"]:
            _mail_svg(f, lb["x"] + lb["w"], lb["y"])
    # 凡例（右）
    lx = right + 8
    ly = page["title_h"] + 4
    f.add(DG.rect(right + 4, ly - 4, LEG_W - 6, 18 * len(page["legend"]) + 26, fill=DG.BG, stroke=DG.BD2, sw=1, rx=4))
    _svg_text(f, lx + 2, ly + 10, ["凡例"], weight=700, anchor="start")
    for i, (k, t) in enumerate(page["legend"]):
        yy = ly + 18 + i * 18
        _legend_svg(f, k, lx, yy)
        _svg_text(f, lx + 26, yy + 10, [t], size=9, anchor="start")


def _legend_svg(f, k: str, x: float, y: float) -> None:
    if k in ("flow", "info"):
        f.arrow([(x, y + 7), (x + 22, y + 7)], color=DG.T, marker="aT", dash="2 3" if k == "info" else False, sw=1.3)
    elif k == "mail":
        _mail_svg(f, x + 4, y)
    elif k == "start":
        _svg_shape(f, {"x": x + 5, "y": y + 1, "w": 12, "h": 12, "shape": "start", "lines": []})
    elif k == "end":
        _svg_shape(f, {"x": x + 4, "y": y, "w": 14, "h": 14, "shape": "end", "lines": []})
    else:
        _svg_shape(f, {"x": x, "y": y, "w": 22, "h": 14, "shape": k, "lines": []})


def figure(data: dict, *, doc_id: str, of: str | None = None, purpose=None, detail=None) -> str:
    """HTML の図。of が無ければ全体（業務の単位の粒度）、業務の ID ならその業務（手順の粒度）。"""
    bps = _bps(data)
    if not bps:
        return DG.missing("システム化業務フロー", "業務要件に業務の一覧が無い")
    m = _data_model(data, of)
    if not m:
        return DG.missing("システム化業務フロー", "業務の手順の流れが無い")
    out = []
    pages = layout(m)
    for i, page in enumerate(pages):
        f = DG.Fig("sysflow", doc_id)
        svg(page, f)
        name = "業務の全体" if not of else page["title"][0][1]
        label = (f"システム化業務フロー（{name}）。列は " + "・".join(h[2] for h in page["heads"])
                 + "。上から下へ流れる。作業の流れは実線、情報の流れは点線。")
        notes = ["画面・機能・データは原本の機能の番号からたどった。全部の名前は下の表",
                 *(n.replace("DOC-R01", DG.keep_ids("DOC-R01")) for n in m["notes"])]   # HTML は文書の番号を残してリンクにする
        if not of:
            notes.append("業務ごとに同じ担当の手順を 1 つにまとめた（分岐は業務ごとの図）。業務の間の矢印は次の業務のつながり")
            if len(pages) > 1:
                notes.append(f"担当の名前の列が 1 枚の幅に入らないので、業務の順に {len(pages)} 枚に分けた（同じ文字の丸が図どうしのつながり）")
        out.append(f.wrap(page["w"], page["h"], label, purpose=purpose if not i else None, detail=detail,
                          notes=notes if i == len(pages) - 1 else None,   # 分けた図の説明は最初と最後に 1 回ずつ
                          fig_id=f"fig-sysflow{'-' + of if of else ''}{f'-{i + 1}' if i else ''}", min_w=int(min(page["w"], 720))))
    return "".join(out)


def table_html(data: dict, of: str | None = None) -> str:
    DG.set_people(data)
    m = _data_model(data, of) if _bps(data) else None
    if not m:
        return ""
    cols = cols_for(m)
    kind = {"no": ' class="ft-seq"', "step": ' class="ft-step"'}
    head = "".join(f"<th{kind.get(k, '')}>{DG.esc(t)}</th>" for k, t in cols)
    rows_ = table_rows(data, m)
    body = "".join("<tr>" + "".join(f"<td>{DG.esc(DG.reader(str(r[k])))}</td>" for k, _ in cols) + "</tr>" for r in rows_)
    note = missing_note(rows_)
    cap = ("図の対の表（業務 × 担当）" if not of else "図の対の表（番号は図の手順）") + (f"。{note}" if note else "")
    return (f'<div class="ft-wrap"><table class="flow-table"><caption>{cap}</caption><thead><tr>{head}</tr></thead>'
            f"<tbody>{body}</tbody></table></div>")


# ---------------------------------------------------------------- PowerPoint
# 円柱と丸は接続点の番号が四角と違う（render_slides の SIDE_IDX のままだと、別の辺に貼られて線が斜めになる）
_SITE_IDX = {"data": {"top": 1, "left": 2, "bottom": 3, "right": 4}, **{k: {"top": 0, "left": 2, "bottom": 4, "right": 6}
                                                                    for k in ("start", "end", "conn")}}


def _fix_sites(connectors, a: str, a_side: str, b: str, b_side: str) -> None:
    for c in connectors:
        for tag, kind, side in (("a:stCxn", a, a_side), ("a:endCxn", b, b_side)):
            if kind not in _SITE_IDX:
                continue
            for el in c._element.iter():
                if el.tag.endswith("}" + tag[2:]):
                    el.set("idx", str(_SITE_IDX[kind][side]))


def draw_pptx(S, slide, page: dict, x0: int, y0: int, scale: float = 1.0) -> None:
    """図の 1 段を PowerPoint の図形で描く。S は render_slides。線は #49 の引き直しの結果の点を通る。"""
    def X(v):
        return int(x0 + S.Pt(v) * scale)

    def Y(v):
        return int(y0 + S.Pt(v) * scale)

    def L(v):
        return int(S.Pt(v) * scale)

    def rect_(x, y, w, h, text="", *, shape=S.MSO_SHAPE.RECTANGLE, name, fill=S.PAPER, line=S.AI, bold=False, line_w=1.0, dash=False,
              compound=None, pt=PT, align=S.PP_ALIGN.CENTER, adj=None):
        return S.box(slide, X(x), Y(y), L(w), L(h), text, pt=pt, shape=shape, name=name, fill=fill, line=line, bold=bold, line_w=line_w,
                     dash=dash, compound=compound, inset=(S.Pt(1), 0, S.Pt(1), 0), align=align, adj=adj)

    right = page["right"]
    cx_ = 0.0
    th = page["title_h"]
    for (label, val), r in zip(page["title"], TITLE_PARTS):
        cw = right * r
        rect_(cx_, 0, 36, th - 4, label, name=f"見出し:{label}", fill=S.AI_TINT, bold=True)
        rect_(cx_ + 36, 0, cw - 36, th - 4, "\n".join(_value(val, cw - 40)), name=f"見出し値:{label}")
        cx_ += cw
    for hx, hw, role, org in page["heads"]:
        rect_(hx, th, hw, page["head_h"], "\n".join(_wrap(role, hw - 6) + (_wrap(org, hw - 6) if org else [])), name=f"列:{role}",
              fill=S.AI_TINT, bold=True)
        S._seg(slide, (X(hx), Y(th + page["head_h"])), (X(hx), Y(page["h"])), color=S.RULE, name="列の境")
    S._seg(slide, (X(right), Y(th + page["head_h"])), (X(right), Y(page["h"])), color=S.RULE, name="列の境")
    S._seg(slide, (X(0), Y(page["h"])), (X(right), Y(page["h"])), color=S.RULE, name="列の境")
    def draw(k, x, y, w, h, text, name, part):
        """1 つの形。図の箱と凡例の形の両方がこれで描く（凡例と図の形が食い違わないように）。part は飾りの図形の名前の頭。"""
        if k in ("work", "syswork", "biz"):
            return rect_(x, y, w, h, text, name=name, shape=S.MSO_SHAPE.ROUNDED_RECTANGLE if k == "syswork" else S.MSO_SHAPE.RECTANGLE,
                         fill=S.AI_TINT if k == "biz" else S.PAPER, bold=k == "biz", line=S.INK if k == "biz" else S.AI)
        if k in ("func", "ext"):
            return rect_(x, y, w, h, text, name=name, shape=S.MSO_SHAPE.ROUNDED_RECTANGLE, line=S.AI if k == "func" else S.MUTED,
                         fill=S.AI_TINT if k == "func" else S.PAPER, line_w=3.0 if h > 20 else 2.5, compound="dbl")
        if k == "screen":
            body, parts = _screen_parts(x, y, w, h)
            sh = rect_(*body, text, name=name, fill=S.AI_TINT, line_w=2.0 if h > 20 else 1.5)
            for label, p in zip(("画面の支え", "画面の台"), parts):
                rect_(*p, name=f"{part}:{label}", fill=S.AI)
            return sh
        if k == "data":
            return rect_(x, y, w, h, text, name=name, shape=S.MSO_SHAPE.CAN)
        if k == "report":
            return rect_(x, y, w, h, text, name=name, shape=S.MSO_SHAPE.FLOWCHART_DOCUMENT, line_w=1.5)
        if k == "decision":
            return rect_(x, y, w, h, text, name=name, shape=S.MSO_SHAPE.DIAMOND, bold=True)
        if k == "start":
            return rect_(x, y, w, h, name=name, shape=S.MSO_SHAPE.OVAL, fill=S.INK, line=S.INK)
        if k == "end":
            sh = rect_(x, y, w, h, name=name, shape=S.MSO_SHAPE.OVAL, line=S.INK, line_w=1.75)
            in_ = max(w * 0.25, 3.0)
            rect_(x + in_, y + in_, w - 2 * in_, h - 2 * in_, name=f"{part}:終了の中", shape=S.MSO_SHAPE.OVAL, fill=S.INK, line=S.INK)
            return sh
        return rect_(x, y, w, h, text, name=name, shape=S.MSO_SHAPE.OVAL, line=S.INK, bold=True)   # conn（続きの丸）

    shapes: dict[str, object] = {}
    prefix = {"decision": "分岐", "start": "開始", "end": "終了", "conn": "開始"}
    for s in page["shapes"]:
        sid, k, x, y, w, h = s["id"], s["shape"], s["x"], s["y"], s["w"], s["h"]
        text = "\n".join(s["lines"])
        if k == "text":   # 終了の結果
            S.textbox(slide, X(x), Y(y), L(w), L(h), text, pt=PT, align=S.PP_ALIGN.CENTER, name="列の担当" if sid.startswith(MERGED) else "終了の結果")
            continue
        shapes[sid] = draw(k, x, y, w, h, text, f"{prefix.get(k, '手順')}:{sid}", "アイコン")
    kinds = {s["id"]: s["shape"] for s in page["shapes"]}
    for ln in page["lines"]:
        pts = [(X(px), Y(py)) for px, py in ln["pts"]]
        drawn = S.route(slide, shapes[ln["from"]], shapes[ln["to"]], ln["from_side"], ln["to_side"], arrow=not ln["noarrow"],
                        dash=ln["kind"] == "info", name=f"線:{ln['from']}→{ln['to']}", pts=pts)
        _fix_sites(drawn, kinds[ln["from"]], ln["from_side"], kinds[ln["to"]], ln["to_side"])
    for lb in page["labels"]:
        S.textbox(slide, X(lb["x"]), Y(lb["y"]), L(lb["w"]), L(lb["h"]), "\n".join(lb["rows"]), pt=PT, bold=True, align=S.PP_ALIGN.CENTER, name="条件")
        if lb["mail"]:
            rect_(lb["x"] + lb["w"], lb["y"] + 2, 14, 10, name="アイコン:メール")
            S._seg(slide, (X(lb["x"] + lb["w"]), Y(lb["y"] + 2)), (X(lb["x"] + lb["w"] + 7), Y(lb["y"] + 8)), name="メールの封")
            S._seg(slide, (X(lb["x"] + lb["w"] + 7), Y(lb["y"] + 8)), (X(lb["x"] + lb["w"] + 14), Y(lb["y"] + 2)), name="メールの封")
    # 凡例（右）
    lx, ly = right + 8, th + 4
    rect_(right + 4, ly - 4, LEG_W - 6, 18 * len(page["legend"]) + 26, name="凡例の枠", line=S.RULE, fill=None)
    S.textbox(slide, X(lx), Y(ly - 2), L(LEG_W - 14), L(16), "凡例", pt=PT, bold=True, name="凡例:見出し")
    for i, (k, t) in enumerate(page["legend"]):
        yy = ly + 18 + i * 18
        if k in ("flow", "info"):
            S._seg(slide, (X(lx), Y(yy + 7)), (X(lx + 22), Y(yy + 7)), color=S.INK, dash=k == "info", arrow=True, name="凡例の線")
        elif k == "mail":
            rect_(lx + 4, yy + 2, 14, 10, name="凡例:メール")
        else:
            sm = k in ("start", "end", "conn")
            draw(k, lx + (5 if sm else 0), yy, 13 if sm else 22, 14 if k == "screen" else 13, "", f"凡例:{t}の形", "凡例")
        rect_(lx + 24, yy - 1, LEG_W - 26, 16, t, name=f"凡例:{t}", fill=None, line=None, align=S.PP_ALIGN.LEFT)


# ---------------------------------------------------------------- Excel（DrawingML の図形）
EMU = 12700
_PRST = {"work": "rect", "biz": "rect", "syswork": "roundRect", "func": "roundRect", "ext": "roundRect", "screen": "rect", "report": "flowChartDocument", "data": "can",
         "decision": "diamond", "start": "ellipse", "end": "ellipse", "conn": "ellipse", "text": "rect"}


class Drawing:
    """1 シートの図形（xl/drawings の 1 ファイル）。座標は pt、シートの左上が原点。"""

    def __init__(self, ink: str, ai: str, tint: str, rule: str, font: str):
        self.ink, self.ai, self.tint, self.rule, self.font = ink, ai, tint, rule, font
        self.items: list[str] = []
        self.n = 1

    def _anchor(self, x, y, w, h, body: str) -> None:
        self.items.append(f'<xdr:absoluteAnchor><xdr:pos x="{int(x * EMU)}" y="{int(y * EMU)}"/>'
                          f'<xdr:ext cx="{max(int(w * EMU), 0)}" cy="{max(int(h * EMU), 0)}"/>{body}<xdr:clientData/></xdr:absoluteAnchor>')

    def shape(self, x, y, w, h, prst="rect", text=(), *, fill="FFFFFF", line=None, lw=1.0, dbl=False, bold=False, size=PT,
              align="ctr", name="図形") -> None:
        self.n += 1
        ln = (f'<a:ln w="{int(lw * EMU)}"' + (' cmpd="dbl"' if dbl else "") + f'><a:solidFill><a:srgbClr val="{line}"/></a:solidFill></a:ln>'
              if line else "<a:ln><a:noFill/></a:ln>")
        fl = f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>' if fill else "<a:noFill/>"
        paras = "".join(
            f'<a:p><a:pPr algn="{align}"/><a:r><a:rPr lang="ja-JP" sz="{int(size * 100)}" b="{int(bold)}"><a:solidFill>'
            f'<a:srgbClr val="{self.ink}"/></a:solidFill><a:latin typeface="{xesc(self.font)}"/><a:ea typeface="{xesc(self.font)}"/>'
            f"</a:rPr><a:t>{xesc(t)}</a:t></a:r></a:p>" for t in text) or '<a:p><a:endParaRPr lang="ja-JP" sz="800"/></a:p>'
        body = (f'<xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="{self.n}" name="{xesc(name)}"/><xdr:cNvSpPr/></xdr:nvSpPr>'
                f'<xdr:spPr><a:xfrm><a:off x="{int(x * EMU)}" y="{int(y * EMU)}"/><a:ext cx="{int(w * EMU)}" cy="{int(h * EMU)}"/></a:xfrm>'
                f'<a:prstGeom prst="{prst}"><a:avLst/></a:prstGeom>{fl}{ln}</xdr:spPr>'
                f'<xdr:txBody><a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="ctr" anchorCtr="0"/><a:lstStyle/>{paras}</xdr:txBody></xdr:sp>')
        self._anchor(x, y, w, h, body)

    def line(self, p, q, *, dash=False, arrow=False, color=None, lw=1.0, name="線") -> None:
        self.n += 1
        x, y = min(p[0], q[0]), min(p[1], q[1])
        w, h = abs(p[0] - q[0]), abs(p[1] - q[1])
        flip = (' flipH="1"' if q[0] < p[0] else "") + (' flipV="1"' if q[1] < p[1] else "")
        body = (f'<xdr:cxnSp macro=""><xdr:nvCxnSpPr><xdr:cNvPr id="{self.n}" name="{xesc(name)}"/><xdr:cNvCxnSpPr/></xdr:nvCxnSpPr>'
                f'<xdr:spPr><a:xfrm{flip}><a:off x="{int(x * EMU)}" y="{int(y * EMU)}"/><a:ext cx="{int(w * EMU)}" cy="{int(h * EMU)}"/></a:xfrm>'
                f'<a:prstGeom prst="line"><a:avLst/></a:prstGeom><a:ln w="{int(lw * EMU)}"><a:solidFill><a:srgbClr val="{color or self.ink}"/></a:solidFill>'
                + ('<a:prstDash val="sysDot"/>' if dash else "") + ('<a:tailEnd type="triangle" w="med" len="sm"/>' if arrow else "")
                + "</a:ln></xdr:spPr></xdr:cxnSp>")
        self._anchor(x, y, w, h, body)

    def xml(self) -> str:
        return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
                'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">' + "".join(self.items) + "</xdr:wsDr>")

    def page(self, page: dict, x0: float, y0: float) -> None:
        right = page["right"]

        def R(x, y, w, h, prst="rect", text=(), **kw):
            self.shape(x0 + x, y0 + y, w, h, prst, text, **kw)

        def Ln(p, q, **kw):
            self.line((x0 + p[0], y0 + p[1]), (x0 + q[0], y0 + q[1]), **kw)

        x = 0.0
        th = page["title_h"]
        for (label, val), r in zip(page["title"], TITLE_PARTS):
            cw = right * r
            R(x, 0, 36, th - 4, text=[label], fill=self.tint, line=self.ai, bold=True)
            R(x + 36, 0, cw - 36, th - 4, text=_value(val, cw - 40), line=self.ai)
            x += cw
        for hx, hw, role, org in page["heads"]:
            R(hx, th, hw, page["head_h"], text=_wrap(role, hw - 6) + (_wrap(org, hw - 6) if org else []), fill=self.tint, line=self.ai,
              bold=True)
            Ln((hx, th + page["head_h"]), (hx, page["h"]), color=self.rule)
        Ln((right, th + page["head_h"]), (right, page["h"]), color=self.rule)
        Ln((0, page["h"]), (right, page["h"]), color=self.rule)
        def draw(k, sx, sy, w, h, text, name):
            """1 つの形。図の箱と凡例の形の両方がこれで描く。"""
            if k in ("func", "ext"):
                R(sx, sy, w, h, _PRST[k], text, fill=self.tint if k == "func" else "FFFFFF", line=self.ai, lw=3 if h > 20 else 2.5,
                  dbl=True, name=name)
            elif k == "screen":
                body, parts = _screen_parts(sx, sy, w, h)
                R(*body, "rect", text, fill=self.tint, line=self.ai, lw=2 if h > 20 else 1.5, name=name)
                for part in parts:
                    R(*part, fill=self.ai)
            elif k == "start":
                R(sx, sy, w, h, "ellipse", fill=self.ink, line=self.ink, name=name)
            elif k == "end":
                R(sx, sy, w, h, "ellipse", line=self.ink, lw=1.75, name=name)
                in_ = max(w * 0.25, 3.0)
                R(sx + in_, sy + in_, w - 2 * in_, h - 2 * in_, "ellipse", fill=self.ink, line=self.ink)
            elif k == "text":
                R(sx, sy, w, h, "rect", text, fill=None)
            else:
                R(sx, sy, w, h, _PRST[k], text, line=self.ai, fill=self.tint if k == "biz" else "FFFFFF", bold=k in ("decision", "conn", "biz"),
                  name=name)

        for s in page["shapes"]:
            draw(s["shape"], s["x"], s["y"], s["w"], s["h"], s["lines"], f"{'開始' if s['shape'] == 'start' else '終了' if s['shape'] == 'end' else '手順'}:{s['id']}")
        for ln in page["lines"]:
            pts = ln["pts"]
            for i, (a, b) in enumerate(zip(pts, pts[1:])):
                Ln(a, b, dash=ln["kind"] == "info", arrow=i == len(pts) - 2 and not ln["noarrow"], name=f"線:{ln['from']}→{ln['to']}")
        for lb in page["labels"]:
            R(lb["x"], lb["y"], lb["w"], lb["h"], text=lb["rows"], fill="FFFFFF", bold=True, name="条件")
            if lb["mail"]:
                mx, my = lb["x"] + lb["w"], lb["y"] + 2
                R(mx, my, 14, 10, line=self.ink)
                Ln((mx, my), (mx + 7, my + 6))
                Ln((mx + 7, my + 6), (mx + 14, my))
        lx, ly = right + 8, th + 4
        R(right + 4, ly - 4, LEG_W - 6, 18 * len(page["legend"]) + 26, fill=None, line=self.rule)
        R(lx, ly - 2, LEG_W - 14, 16, text=["凡例"], fill=None, bold=True, align="l")
        for i, (k, t) in enumerate(page["legend"]):
            yy = ly + 18 + i * 18
            if k in ("flow", "info"):
                Ln((lx, yy + 7), (lx + 22, yy + 7), dash=k == "info", arrow=True)
            elif k == "mail":
                R(lx + 4, yy + 2, 14, 10, line=self.ink)
            else:
                sm = k in ("start", "end", "conn")
                draw(k, lx + (5 if sm else 0), yy, 13 if sm else 22, 14 if k == "screen" else 13, (), f"凡例:{t}の形")
            R(lx + 26, yy - 1, LEG_W - 32, 16, text=[t], fill=None, align="l", size=9)


def add_drawings(path, drawings: dict[str, Drawing]) -> None:
    """保存した xlsx に、シート名ごとの図形を足す（openpyxl は図形を書けないので、部品を直に足す）。"""
    import io
    import zipfile
    src = zipfile.ZipFile(path)
    files = {n: src.read(n) for n in src.namelist()}
    src.close()
    wb = files["xl/workbook.xml"].decode("utf-8")
    rels = files["xl/_rels/workbook.xml.rels"].decode("utf-8")
    target = {m.group(1): m.group(2) for m in re.finditer(r'<Relationship[^>]*?Id="([^"]+)"[^>]*?Target="([^"]+)"', rels)}
    target.update({m.group(2): m.group(1) for m in re.finditer(r'<Relationship[^>]*?Target="([^"]+)"[^>]*?Id="([^"]+)"', rels)})
    types = files["[Content_Types].xml"].decode("utf-8")
    used = [int(m.group(1)) for n in files for m in [re.match(r"xl/drawings/drawing(\d+)\.xml$", n)] if m]
    num = max(used + [0])
    for m in re.finditer(r"<sheet\b[^>]*?/>", wb):
        tag = m.group(0)
        name = re.search(r'name="([^"]*)"', tag).group(1).replace("&amp;", "&")
        if name not in drawings:
            continue
        rid = re.search(r'r:id="([^"]+)"', tag).group(1)
        part = target[rid].lstrip("/")
        part = part if part.startswith("xl/") else f"xl/{part}"
        num += 1
        files[f"xl/drawings/drawing{num}.xml"] = drawings[name].xml().encode("utf-8")
        srels = f"{part.rsplit('/', 1)[0]}/_rels/{part.rsplit('/', 1)[1]}.rels"
        rel = (f'<Relationship Id="rIdSf{num}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing" '
               f'Target="/xl/drawings/drawing{num}.xml"/>')
        old = files.get(srels, b"").decode("utf-8") or ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                                                        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"></Relationships>')
        files[srels] = old.replace("</Relationships>", rel + "</Relationships>").encode("utf-8")
        xml = files[part].decode("utf-8")
        tagx = f'<drawing xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:id="rIdSf{num}"/>'
        after = re.search(r"<(legacyDrawing|picture|oleObjects|controls|webPublishItems|tableParts|extLst)\b", xml)
        xml = xml[:after.start()] + tagx + xml[after.start():] if after else xml.replace("</worksheet>", tagx + "</worksheet>")
        files[part] = xml.encode("utf-8")
        types = types.replace("</Types>", f'<Override PartName="/xl/drawings/drawing{num}.xml" '
                                          'ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/></Types>')
    files["[Content_Types].xml"] = types.encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in files.items():
            z.writestr(n, b)
    path.write_bytes(buf.getvalue())
