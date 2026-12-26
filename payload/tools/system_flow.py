"""system_flow — システム化業務フロー（誰が・どのシステムを使って・何をするか）。

列が「誰（社外の人・社内の人）」と「どのシステム（作るシステム・外部のシステムや相手）」で、上から下へ流れる図。
人の列には作業（四角）・システム作業（角丸。画面や機能を使う作業）・分岐（ひし形）、システムの列には
画面（モニタの形）→ システム機能（二重の角丸）→ データ（円柱）を置く。作業の流れは実線、情報の流れは点線。

- 全体（システム要件定義書 DOC-R02）: 1 頁。1 段が 1 業務（上から順）、列は担い手（社内・作るシステム・社外と外部）。原本は要件（業務フロー・機能要件）
- 業務ごと（基本設計書 DOC-D03）: 手順の粒度。原本は設計（画面一覧・機能一覧・CRUD）

手順の流れは業務フロー（business-requirements の processes[].flow）から作る（diagrams.flow_model。業務フローの図と同じ）。
手順がどの画面・データを使うかは手順の fn から画面の functions（fn）・データの fn（CRUD）をたどって決める。
それで決まらない・違うときは手順に `screen: [SC-NN]`・`data: [CE-NN またはデータの名前]` を書く（`[]` は使わないことを表す）。

配置（layout）は 1 つで、HTML（SVG）・PowerPoint・Excel（図形）の描画が同じ座標（pt）を使う。
線は業務フローの図と同じ引き直し（render_slides の detour_lines・separate_lines）を使い、箱の文字を横切らない道を選ぶ。
"""
from __future__ import annotations

import math
import re
from xml.sax.saxutils import escape as xesc

import business_overview as BO
import diagrams as DG
import figure_lint as FL

PT = 10.0                      # 字の大きさ（pt。スライドの下限と同じ）
LH = 13.0                      # 1 行の高さ
HUMAN_W, MAIN_W, DATA_W, EXT_W = 104.0, 112.0, 80.0, 104.0   # 箱の幅
TABLE_W = 128.0                # 書くテーブル（名前・テーブル名・C・U・D）を 1 行ずつ出すときのデータの箱の幅
PAD = 6.0                      # 列の左右の余白
DATA_GAP = 22.0                # 機能とデータの間
STACK_GAP = 16.0               # 画面・機能を縦に並べる間
ROW_GAP = 26.0                 # 行の間（線の通り道）
TRUNK_ROOM = 28.0              # 分岐の幹を丸の上で分ける高さ
LEG_W = 100.0                  # 右の凡例
LEG_H = 26.0                   # 下の凡例（1 段）
TITLE_H, HEAD_H = 32.0, 34.0
TITLE_PARTS = (0.24, 0.3, 0.46)   # 上の見出しの 3 つの幅の割合   # 上の見出し（業務・部署・範囲）と列の見出し
MAX_W = 888.0                  # 図の幅の上限（pt。スライドの本文の幅）
SHEET_W = 1100.0               # 基本設計書のシートの図の幅（pt。A3 横の印刷の幅に、縮めずに入る）
SHEET_H = 755.0   # A3 横（余白 0.5 インチ）の印刷できる高さ 770pt から、行の高さの端数を引いた高さ
WIDEN = 1.5                    # 幅に余りがあるとき、列と箱を広げる上限（倍）
NEAR = 8.0                     # 流れの線と、関わりの無い箱の脇との間の下限
NAMES_MAX = 3                  # 箱に並べる名前の数（残りは「ほか N」。全部は表）
HUMAN_MIN = 64.0               # 担当の列が 1 枚に入らないときに、箱の幅を狭める下限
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


def _fn_name(f: dict) -> str:
    """要件の機能の名前。言い換え（label）でなく、設計の機能一覧と同じ name を使う（要件と設計の図で同じ機能と分かる）。末尾の括弧の中は省く。"""
    name = _s(f.get("name"))
    return re.sub(r"（[^（）]*）$", "", name) or name or DG.label_of(f, "name")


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
        self.if_names: set[str] = set()                   # 種類が外部 IF の機能の名前
        rows = _items(data, "functional-requirements")
        short = [_fn_name(f) for f in rows]
        for f, name in zip(rows, short):
            self.funcs[_s(f.get("id"))] = name = name if short.count(name) == 1 else _s(f.get("name"))   # 括弧を省くと見分けが付かない機能は省かない
            if _s(f.get("kind")) == "帳票":
                self.report_ids.add(_s(f.get("id")))
            if _s(f.get("kind")) == "外部IF":
                self.if_names.add(name)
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
        self.level = level
        if level == "design":
            self._operations(data, entities or [])

    def _operations(self, data: dict, entities: list[dict]) -> None:
        """基本設計の図の元: 手順ごとの操作（system-flows.yaml）と、機能が書く・読むエンティティ。
        書くエンティティはバックエンドの処理の段（functions.yaml の backend.steps の entity と op）から取り、二重に書かせない。"""
        self.actions = {_s(x.get("step")): [a for a in _list(x.get("actions")) if isinstance(a, dict)] for x in _items(data, "system-flows")}
        self.ents = {}
        for e in entities:
            for k in (_s(e.get("name")), _s(e.get("id"))):
                if k:
                    self.ents[k] = e
        self.writes: dict[str, dict[str, str]] = {}   # 機能 → {エンティティの名前: C・U・D}
        for f in _items(data, "functions"):
            for st in _list((f.get("backend") or {}).get("steps")):
                if isinstance(st, dict) and st.get("entity"):
                    name = self.entity_name(st.get("entity"))
                    ops = self.writes.setdefault(_s(f.get("id")), {}).get(name, "")
                    ops = "".join(c for c in "CUD" if c in ops + _s(st.get("op")).upper())
                    if ops:
                        self.writes[_s(f.get("id"))][name] = ops
        self.reads: dict[str, list[str]] = {}
        for c in _items(data, "crud"):
            if "R" in _s(c.get("ops")).upper():
                self.reads.setdefault(_s(c.get("fn")), []).append(self.entity_name(c.get("entity")))
        shown = set(overview_bps(data))   # 全体の図に出る業務が使わない概念（受付・送信・ジョブの記録など）の表は、図では数にする
        side = {_s(c.get("id")) for c in _items(data, "data-model") if c.get("uses") and not shown & {_s(u.get("process")) for u in c["uses"] if isinstance(u, dict)}}
        self.side = {_s(e.get("name")) for e in entities if _s(e.get("concept")) in side}
        self.triggers = {_s(x.get("id")): x for stem in ("batches", "interfaces") for x in _items(data, stem)}

    def entity_name(self, key) -> str:
        return _s((self.ents.get(_s(key)) or {}).get("name")) or _s(key)

    def entity_label(self, name: str) -> str:
        """図と表の名前: 論理の名前と物理のテーブル名（どの表に書くかを DB の名前で追える）。"""
        table = _s((self.ents.get(name) or {}).get("table"))
        return f"{name}（{table}）" if table else name

    def operations(self, st: dict) -> dict | None:
        """手順 st の操作。返す: screen（画面の操作）・start（バッチ・外部 IF の起動）・func（機能）・data（書くテーブルと C・U・D）・read（読むテーブル）。無ければ None。"""
        actions = self.actions.get(_s(st.get("id")))
        if not actions:
            return None
        screen, start, func, read = [], [], [], []
        writes: dict[str, str] = {}
        for a in actions:
            fns = DG._ids_in(a.get("fn"))
            src = _s(a.get("batch") or a.get("interface"))
            if src:
                row = self.triggers.get(src) or {}
                fns = fns or DG._ids_in(row.get("fn"))
                if a.get("batch"):
                    when = re.sub(r"(に?(続けて)?起動)(し|する)?$", "", re.split("[（、]", _s(row.get("trigger")))[0])
                    start.append(f"{_s(row.get('name'))}（バッチ{'・' + when if when else ''}）")
                else:
                    way, who = _s(row.get("direction")), _s(row.get("partner")).split("（")[0]
                    start.append(f"{_s(row.get('name'))}（外部 IF{'・' + who + ('へ' if way == '送る' else 'から') + way if who and way else ''}）")
            elif a.get("screen"):
                sid, op = _s(a.get("screen")), _s(a.get("operation"))
                screen.append((_s((self.screens.get(sid) or {}).get("name")) or sid) + (f"「{op}」" if op else ""))
            only = {self.entity_name(x) for x in _list(a.get("writes"))} if "writes" in a else None   # 登録と取消が混ざる機能は、この操作で書く分に絞る（[] は書かない）
            for f in fns:
                func.append(self.funcs.get(f) or f)
                for name, ops in self.writes.get(f, {}).items():
                    if only is None or name in only:
                        writes[name] = "".join(c for c in "CUD" if c in writes.get(name, "") + ops)
                read += self.reads.get(f, [])
        return {"screen": _uniq(screen), "start": _uniq(start), "func": _uniq(func), "data": [f"{self.entity_label(n)} {o}" for n, o in writes.items()],
                "shown_data": [f"{n} {o}" for n, o in writes.items() if n not in self.side]
                + ([f"ほか 記録用 {k}"] if (k := len(self.side & set(writes))) else []),   # 物理の名前と記録用の表は、下の表に全部出す
                "read": [self.entity_label(n) for n in _uniq(read)]}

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
    """相手の箱の線の向き: in（相手 → システム）・out・both（両方。両端に矢じり）・""（記載の無いものがある。矢じりを付けない）。"""
    ways = {d for _, d in ifs}
    return "" if not ways <= {"in", "out", "both"} else ways.pop() if len(ways) == 1 else "both"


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
            got = refs.operations(st) if refs.level == "design" else None
            if got:   # 基本設計は、手順の操作・起動と、書くテーブルを原本のとおり全部出す
                start = got.pop("start")
                x.update(got, report=[], exact=True, op=got["screen"] + start)
                if x["lane"] == SYS:   # システムの手順の画面は、人の操作の手順に描く。ここは何の操作で動くかを機能の箱に書く
                    x.update(screen=[], opened=start + got["screen"])
                else:
                    x["opened"] = start
                x["miss"] = ["func"] if not got["func"] and st.get("fn") else []
        nodes[n["key"]] = x
    drawn = {v for x in nodes.values() if x["lane"] != SYS for v in x["screen"]}   # 図の中で 1 度描いた操作・起動は、続く手順に重ねて書かない（表には全部出す）
    for x in nodes.values():
        if "opened" in x:
            new = [v for v in x.pop("opened") if v not in drawn]
            drawn.update(new)
            x["shown"] = [f"起動: {v}" for v in new]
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
            "nodes": nodes, "edges": edges, "lanes": lanes, "bands": [], "system": refs.system, "design": refs.level == "design",
            "notes": _gap_notes(nodes, [(n, i) for n, i in refs.unknown_if if i in used])}


def overview_model(data: dict, refs: Refs, bp_ids: list[str] | None = None) -> dict | None:
    """全体の図の中身: 1 業務を 1 段にし、担当ごとの節（手順をまとめる）を持つ。業務の間の線は次の業務（next_process）。"""
    ids = bp_ids if bp_ids is not None else overview_bps(data)
    bps = {str(b["id"]): b for b in _bps(data)}
    nodes: list[dict] = []
    lanes: dict[str, dict] = {}
    bands: list[tuple[str, str]] = []
    core: dict[str, list[str]] = {}
    linked = {x for b in ids for n in _list(bps[b].get("next_process")) if _s(n) in ids and _s(n) != b for x in (b, _s(n))}
    ids = [b for b in ids if b in linked] + [b for b in ids if b not in linked]   # 続く業務を先に、つながりの無い業務を後に
    for bp_id in ids:
        steps, _, ls = steps_of(data, refs, bp_id)
        core[bp_id] = _core_first(DG.label_of(bps[bp_id], "name"), steps, refs.if_names)
        group: dict[str, dict] = {}
        for x in steps:
            if not x["text"] or x["start"] and not (x["screen"] or x["func"] or x["report"]):   # 業務のきっかけ（注文が届くなど）は、担当の作業に数えない
                continue
            g = group.get(x["lane"])
            if g is None:
                g = group[x["lane"]] = _node(f"{bp_id}-{x['lane']}".replace(":", "-"), "sys" if x["lane"] == SYS else "work", x["lane"], "", bp_id)
                g["texts"], g["main"] = [], []
                lanes.setdefault(x["lane"], ls[x["lane"]])
            g["texts"].append(x["text"])
            if x["screen"] or x["func"] or x["report"]:
                g["main"].append(x["text"])
            for k in ("screen", "func", "report", "data", "ext", "miss"):
                g[k] = _uniq(g[k] + x[k])
            _merge_if(g, x)
            g["mail"] = g["mail"] or x["mail"]
        for e in refs.ifs.values():   # 業務全体図と同じく、要件（BR）からたどる業務の外部 IF も出す
            if bp_id in e["procs"] and group:
                _add_if(group.get(SYS) or next(iter(group.values())), lanes, refs, e)
        if not group:   # 手順の流れがまだ無い業務も、全体の図から落とさない
            bands.append((bp_id, DG.label_of(bps[bp_id], "name")))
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
    return {"title": title, "nodes": nodes, "edges": edges, "lanes": lanes, "bands": bands, "system": refs.system, "notes": notes, "core": core, "linked": linked}


def _core_first(name: str, steps: list[dict], ifs: set[str]) -> list[str]:
    """業務のシステムがすることを、中心のものから並べる: 業務の名前を含む機能 → 人が画面で使う機能 → ほかの機能 → 外部とのやり取り。
    同じ組の中は手順の順。図の箱に全部は入らないとき、何の業務かが分かる名前が残るようにする。"""
    flat = lambda t: re.sub(r"[のとをに\s]", "", t)   # noqa: E731  「受注の登録」と「受注登録」を同じに見る
    parts = [flat(x) for x in re.split("[・（）]", name) if len(flat(x)) > 1]
    human = {f for x in steps if x["lane"] != SYS for f in x["func"] + x["report"]}
    names = _uniq([f for x in steps for f in x["func"] + x["report"]])

    def rank(f: str) -> int:
        return 3 if f in ifs else 0 if any(p in flat(f) for p in parts) else 1 if f in human else 2
    return sorted(names, key=rank)


def _count(n: int) -> str:
    from render_slides import count_of   # 題の数え方は 1 か所（10 からは「14 の業務」）
    return count_of(n, "業務")


def _gap_notes(nodes: list[dict], unknown: list[tuple[str, str]]) -> list[str]:
    """原本に記載が無くて描けない・向きを示せないもの。図の注に出す。"""
    out = []
    if unknown:
        out.append("相手の記載が無い外部 IF は描いていない: " + "・".join(n for n, _ in unknown))
    if any(d == "" for n in nodes for v in n["if"].values() for _, d in v):
        out.append("矢じりの無い点線は、向きの記載が無い外部 IF")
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


def _names(n: dict, key: str, cap: int = 2) -> str:
    """箱に並べる名前。操作を原本に書いた手順は 1 行に 1 つずつ全部（省くと、どのテーブルに書くかが分からない）。"""
    return "\n".join(n[key]) if n.get("exact") else _short(n[key], cap)


def _box(key, shape, x, w, text="", extra=0.0, text_w=None, min_h=28.0, title="") -> dict:
    """title は上の段（手順の名前など）で、太字にする（bold = 太字の行の数）。"""
    head = _wrap(title, text_w or w - 6) if title else []
    lines = head + (_wrap(text, text_w or w - 6) if text else [])
    h = max(min_h, len(lines) * LH + 9 + extra)
    return {"id": key, "shape": shape, "x": x, "y": 0.0, "w": w, "h": h, "lines": lines, "bold": len(head)}


def _order(lanes: dict, keys: set) -> list[str]:
    at = {k: i for i, k in enumerate(lanes)}

    def rank(k):
        return (DG.LANE_ORDER["system"] if k == SYS else DG.LANE_ORDER.get(lanes[k]["type"], 9), at.get(k, len(at)))
    return sorted(keys, key=rank)


def _width(lanes: dict, keys: list[str], data_w: float) -> float:
    w = 0.0
    for k in keys:
        if k == SYS:
            w += MAIN_W + 2 * PAD + (DATA_GAP + data_w if data_w else 0)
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


def _items_of(n: dict, lx: dict, lw: dict, data_w: float, k: float = 1.0) -> tuple[list[dict], list[tuple]]:
    """1 節の図形（x と高さ。y は 0 からの相対）と、節の中の線 [(元, 先, 元の辺, 先の辺, 種類)]。k は箱の幅の倍率。"""
    human_w, main_w, ext_w, data_gap = HUMAN_W * k, MAIN_W * k, EXT_W * k, DATA_GAP * k
    key = n["key"]
    lane = n["lane"]
    cx = lx[lane] + lw[lane] / 2
    shapes: list[dict] = []
    inner: list[tuple] = []
    hw = min(human_w, lw[lane] - 2 * PAD) if lane != SYS else human_w
    no = f"{n['no']}. " if n["no"] else ""   # 対の表の番号
    text = n["text"]
    y = 0.0
    if n["start"] or n["kind"] == "start":
        st = {"id": f"{key}-start", "shape": "start", "x": cx - 8, "y": y, "w": 16.0, "h": 16.0, "lines": [], "node": key}
        if lane == SYS:
            st["x"] = lx[SYS] + PAD + main_w / 2 - 8
        shapes.append(st)
        y += 16 + STACK_GAP
    if n["kind"] == "start":
        shapes[-1]["anchor"] = "both"
        return shapes, inner
    if n["kind"] == "end":
        ex = (lx[SYS] + PAD + main_w / 2 if lane == SYS else cx)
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
        lead = "" if human else no + (f"{text}\n" if n["kind"] != "decision" else "")   # 番号と手順の文は先頭の箱に（同じ機能の手順を見分ける）
        if n["screen"]:
            b = _box(f"{key}-screen", "screen", mx, main_w, lead + _names(n, "screen"), extra=9)
            used.append(b)
            lead = ""
        has_func = n["func"] or n.get("shown")
        if has_func:
            if "shown" in n:   # 基本設計: 上の段に手順の名前（左の列に作業の箱がある手順・分岐は機能の名前）、下の段に起動。機能の名前は対の表に全部ある
                name = lead.rstrip("\n") if lane == SYS and n["kind"] != "decision" else lead + _names(n, "func")
                used.append(_box(f"{key}-func", "func", mx, main_w, "\n".join(n["shown"]), extra=3, title=name))
            else:
                used.append(_box(f"{key}-func", "func", mx, main_w, lead + _names(n, "func"), extra=3))
            lead = ""
        if n["report"]:
            used.append(_box(f"{key}-report", "report", mx, main_w, lead + _names(n, "report"), extra=8))
        if lane == SYS and n["kind"] != "decision" and not has_func and not n["report"]:   # 機能が原本に無い手順は、システム作業の形（機能を図が作らない）
            used.append(_box(f"{key}-func", "syswork", mx, main_w, lead or text))
    data = None
    if n["data"] and (lane == SYS or used):
        data = _box(f"{key}-data", "data", mx + main_w + data_gap, data_w, _names(n, "shown_data" if "shown_data" in n else "data", NAMES_MAX), extra=12)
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
        box = _box(key, "ext", cx - ext_w / 2, ext_w, no + text)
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
        d = _box(key, "decision", mx, main_w, ("" if used else no) + text, text_w=main_w * 0.55, min_h=44)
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
        b = _box(f"{key}-ext-{len(shapes)}", "ext", lx[e] + lw[e] / 2 - ext_w / 2, ext_w, text_)
        b.update(y=y, node=key)
        shapes.append(b)
        src = used[-1]["id"] if used else key
        way = _way(ifs) if ifs else "out"
        if way == "in":
            inner.append((b["id"], src, "left", "right", "info"))
        else:
            inner.append((src, b["id"], "right", "left", "info", way))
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
    _keep_clear(shapes, lines, [x for x, _, _, _ in heads][1:], right, title_h + head_h + 2, bottom)
    _split_early(shapes, lines)
    labels = _labels(shapes, lines, bottom, right)
    kinds = {s["shape"] for s in shapes.values()} | {("flow" if x["kind"] == "work" else x["kind"]) for x in lines}
    if any(x["mail"] for x in lines):
        kinds.add("mail")
    legend = [(k, t) for k, t in LEGEND if k in kinds]
    below = {}
    if m.get("design"):   # 凡例は下に置く
        if any(n.get("exact") for n in m["nodes"]) and "data" in kinds:
            legend.append(("crud", "C 作る・U 直す・D 消す"))
        at, x, ly = [], 36.0, bottom + 8.0
        for k, t in legend:
            need = (0.0 if k == "crud" else 26.0) + len(t) * PT + 6.0
            if x + need > right and x > 36.0:
                x, ly = 36.0, ly + 18.0
            at.append((x, ly))
            x += need
        below = {"legend_at": {"box": (0.0, bottom + 4.0, right, ly - bottom + 14.0), "head": (6.0, bottom + 8.0), "items": at}}
    h = below["legend_at"]["box"][1] + below["legend_at"]["box"][3] + 2.0 if below else max(bottom, title_h + 4 + 18 * len(legend) + 30)
    return {**below, "w": right + (2.0 if below else LEG_W), "h": h, "foot": bottom, "right": right, "title": m["title"], "heads": heads, "head_h": head_h, "title_h": title_h,
            "shapes": list(shapes.values()), "lines": lines, "labels": labels, "legend": legend, "page": p + 1, "pages": n}


def _keep_clear(shapes: dict, lines: list[dict], borders: list[float], right: float, top: float, bottom: float) -> None:
    """箱の脇に沿って走る線・ほかの線を切る線を、空いている列や箱の間の真ん中へ通し直す。良くなるときだけ換える。"""
    boxes = [s for s in shapes.values() if s["shape"] != "text"]
    segs = lambda pts: list(zip(pts, pts[1:]))   # noqa: E731

    def cost(ln: dict, pts: list) -> float:
        c = 3.0 * len(pts) + 0.05 * FL.length(pts)
        c += 5000.0 * len(FL.check_through(boxes, [{**ln, "pts": pts}]))
        for (x1, y1), (x2, y2) in segs(pts):
            up = abs(x1 - x2) < 0.5
            lo, hi, at = (min(y1, y2), max(y1, y2), x1) if up else (min(x1, x2), max(x1, x2), y1)
            if not (0.0 < min(x1, x2) and max(x1, x2) < right and top <= min(y1, y2) and max(y1, y2) <= bottom):
                return 1e9
            if up and hi - lo > 20 and any(abs(at - b) < NEAR for b in borders):   # 列の境の線と紛れる
                c += 60.0
            for s in boxes:
                if s["id"] in (ln["from"], ln["to"]):
                    continue
                a0, a1, b0, b1 = (s["y"], s["y"] + s["h"], s["x"], s["x"] + s["w"]) if up else (s["x"], s["x"] + s["w"], s["y"], s["y"] + s["h"])
                gap = min(abs(at - b0), abs(at - b1))
                if min(hi, a1) - max(lo, a0) >= 10 and gap < NEAR:
                    c += 60.0 + 10.0 * (NEAR - gap)
            for o in lines:
                if o is ln:
                    continue
                for (p1, q1), (p2, q2) in segs(o["pts"]):
                    if (abs(p1 - p2) < 0.5) == up:   # 同じ向き: 重なって走るか（同じ箱へ入る線・同じ箱から出る線の合流はよい）
                        o_at, o_lo, o_hi = (p1, min(q1, q2), max(q1, q2)) if up else (q1, min(p1, p2), max(p1, p2))
                        lap = min(hi, o_hi) - max(lo, o_lo)
                        if abs(o_at - at) < 5 and lap > 1 and not (o["to"] == ln["to"] and lap <= 12):
                            c += 5.0 + 0.2 * lap if o["from"] == ln["from"] else 300.0   # 同じ口から出て途中で分かれるのはよい（短いほどよい）
                    elif up and min(p1, p2) + 0.5 < at < max(p1, p2) - 0.5 and lo + 0.5 < q1 < hi - 0.5 or \
                            not up and min(q1, q2) + 0.5 < at < max(q1, q2) - 0.5 and lo + 0.5 < p1 < hi - 0.5:
                        c += 40.0
        return c

    for ln in lines:
        if "drop" in ln or "bus" in ln or not any(abs(p[0] - q[0]) < 0.5 and abs(p[1] - q[1]) > 30 for p, q in segs(ln["pts"])):
            continue
        a, b = shapes[ln["from"]], shapes[ln["to"]]
        now = cost(ln, ln["pts"])
        if now < 40.0 + 3.0 * len(ln["pts"]) + 0.05 * FL.length(ln["pts"]):   # 沿う箱も切る線も無い
            continue
        ay, by_, bx = a["y"] + a["h"] / 2, b["y"] + b["h"] / 2, b["x"] + b["w"] / 2
        starts = [("left", [(a["x"], ay)]), ("right", [(a["x"] + a["w"], ay)])]
        if a["shape"] != "conn":
            starts.append(("bottom", [(a["x"] + a["w"] / 2, a["y"] + a["h"]), (a["x"] + a["w"] / 2, a["y"] + a["h"] + 9.0)]))
        ends = [("top", [(bx, b["y"] - 9.0), (bx, b["y"])])]
        if b["shape"] != "decision":
            ends += [("left", [(b["x"], by_)]), ("right", [(b["x"] + b["w"], by_)])]
        lo, hi = min(ay, by_), max(ay, by_)
        busy = sorted((s["x"], s["x"] + s["w"]) for s in boxes if s["y"] < hi and s["y"] + s["h"] > lo)
        free, edge = [], 0.0
        for x0, x1 in busy + [(right, right)]:   # この線の高さの間で空いている縦の帯
            cuts = [edge, *(v for v in borders if edge < v < x0), x0]
            free += [(p + q) / 2 for p, q in zip(cuts, cuts[1:]) if q - p >= 2 * NEAR]   # 列の境で分け、それぞれの真ん中を通す
            edge = max(edge, x1)
        best = (now - 5.0, None)
        for fs, head in starts:
            for ts, tail in ends:
                for x in free:
                    pts = [*head, (x, head[-1][1]), (x, tail[0][1]), *tail]
                    pts = [p for i, p in enumerate(pts) if i == 0 or math.dist(p, pts[i - 1]) > 0.5]
                    c = cost(ln, pts)
                    if c < best[0]:
                        best = (c, (fs, ts, pts))
        if best[1]:
            ln["from_side"], ln["to_side"], ln["pts"] = best[1]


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


def _line(a, b, fs, ts, kind, when="", mail=False, way="out") -> dict:
    """way: 矢じりを付ける端（out = 先・both = 両端・"" = 付けない）。"""
    return {"from": a, "to": b, "from_side": fs, "to_side": ts, "kind": kind, "when": when, "mail": mail, "noarrow": way == "", "both": way == "both"}


# ---------------------------------------------------------------- 全体の図（1 頁。横 = 業務の順、縦 = 誰と、どのシステム）
# 全体は「システム化の範囲と業務のつながり」を 1 枚で合意する図。画面・データは載せず、詳しい流れは業務ごとの基本設計の図にする
# （IPA 機能要件の合意形成ガイド システム振舞い編 コツ 02D207「全体を俯瞰できるように図表 1 枚に記述するシステム化業務を階層化する」）
O_GAP = 32.0          # 列の間（線の通り道。矢じりと点線が線に見える長さ）
O_BOUND = 11.0        # 作るシステムの箱から、システム化の範囲の線まで（矢じりと重ねない）
O_LINK = 10.0         # 続く業務の段の間に足す空き（矢印を見せる）
O_GROUP = LH + 3.0    # 業務の組の見出しの高さ
O_PAD = (4.0, 9.0)    # 箱の中の上下の余白の計（高さに限りのあるスライド・限りの無い HTML）
O_ROW_PAD = 2.0       # 段の上下の余白
O_HEAD = LH + 5.0     # 列の見出しの高さ
O_SHARE = (0.14, 0.31, 0.30, 0.25)   # 列の幅の割合（業務・社内の担当・作るシステム・社外の利用者と外部のシステム）
OVERVIEW_H = 351.0    # スライドの本文の高さ（pt。render_slides の BODY_BOTTOM - BODY_TOP から、上部の文の 1 行を引いた残り。下端は字の無い凡例の枠なので、図の限り FIG_BOTTOM より下まで使う）。全体の図は縮めずにここへ入れる
O_LINES = 6           # 1 つの箱の行の上限（これより多い名前は数にする。全部は対の表）
O_BIZ = "業務"
O_GROUPED = "それぞれのきっかけで行う業務"   # 前後の業務とのつながり（next_process）が無い業務の見出し
O_INNER = "社内の担当"
O_OUTER = "社外の利用者・外部のシステム"
O_LEGEND = [("biz", "業務"), ("work", "人の作業"), ("func", "システムがすること"), ("ext", "外部のシステム・相手"),
            ("frame", "システム化の範囲"), ("flow", "作業の流れ"), ("info", "受け渡し")]


def _fit(key: str, shape: str, x: float, w: float, cands: list[str], max_lines: int, pad: float = 4.0) -> dict:
    """候補を詳しい順に試し、max_lines 行に入る最初の文にする（どれも入らなければ最後の候補）。全部の名前は対の表。"""
    for text in cands:
        lines = _wrap(text, w - 6)
        if len(lines) <= max_lines:
            break
    return {"id": key, "shape": shape, "x": x, "y": 0.0, "w": w, "h": len(lines) * LH + pad, "lines": lines}


def _cands(names: list[str], unit: str) -> list[str]:
    """箱の文の候補（詳しい順）: 全部 → 入る所まで並べて残りは数 → 数だけ。"""
    more = [_short(names, k) for k in range(len(names) - 1, 0, -1)]
    return ["・".join(names), *more, f"{unit} {len(names)} 件"]


def overview_cells(m: dict) -> dict:
    """業務ごとの中身: {業務: {human: {節の列: 節}, funcs, sys, parties: {相手の列: [(渡すもの, 向き)]}, texts, recv}}。"""
    out: dict[str, dict] = {}
    for bp, _ in m["bands"]:
        mine = [n for n in m["nodes"] if n["bp"] == bp]
        human = {n["lane"]: n for n in mine if n["lane"] != SYS and m["lanes"][n["lane"]]["type"] != "external"}
        syst = [n for n in mine if n["lane"] == SYS]
        funcs = m["core"][bp]
        if not funcs:
            funcs = _uniq(t for n in syst for t in n["texts"])
        parties: dict[str, list] = {}
        for n in mine:
            for e in n["ext"]:
                parties.setdefault(e, []).extend(n["if"].get(e, []))
        for n in mine:
            if m["lanes"][n["lane"]]["type"] == "external":
                parties.setdefault(n["lane"], [])
        out[bp] = {"human": human, "steps": bool(mine), "funcs": funcs, "sys": bool(funcs), "parties": {k: _uniq(v) for k, v in parties.items()},
                   "texts": {n["lane"]: n["texts"] for n in mine},
                   "recv": {n["lane"] for n in mine if n.get("recv") and m["lanes"][n["lane"]]["type"] == "external"}}
    return out


def _pick(n: dict, k: int) -> str:
    """担当の作業を k 個まで。省くときは画面や機能を使う作業を残し、並びは手順の順のまま、残りは数にする。"""
    texts = _uniq(n["texts"])
    keep = sorted(range(len(texts)), key=lambda i: (texts[i] not in n.get("main", ()), i))[:k]
    return "・".join(texts[i] for i in sorted(keep)) + (f" ほか {len(texts) - k}" if len(texts) > k else "")


def _people(m: dict, cell: dict, keys: list[str], names_only: bool = False) -> list[str]:
    """人の箱の文の候補（詳しい順）。担当ごとに改行して、必ず「誰: 何をする」にする。names_only は、それでは 1 枚に入らないとき（全部の段を名前だけにそろえる）。"""
    roles = [_s((m["lanes"].get(k) or {}).get("role")) or k for k in keys]
    if names_only:
        return _cands(roles, "担当")
    most = max(len(_uniq(cell["human"][k]["texts"])) for k in keys)
    return ["\n".join(f"{r}: {_pick(cell['human'][k], n)}" for r, k in zip(roles, keys)) for n in range(most, 0, -1)]


def _overview_page(m: dict, max_w: float, limits: dict[str, int], join_ext: bool, names_only: bool = False, pad: float = O_PAD[0]) -> dict:
    """1 段が 1 業務（上から順）、列は 業務｜社内の担当｜作るシステム（範囲の枠）｜社外の利用者・外部のシステム。
    人と外部はシステムの左右に置くので、線はどの箱も横切らない。limits は業務ごとの、1 つの箱の行の上限。join_ext は外部のシステム・相手を業務ごとに 1 箱にする。"""
    cells = overview_cells(m)
    bps = [b for b, _ in m["bands"]]
    names = dict(m["bands"])
    far = [(a, b) for a, b, _ in m["edges"] if bps.index(b) != bps.index(a) + 1]   # 隣でない業務の線は左の道を通す
    left = 4.0 + 8.0 * len(far)
    usable = max_w - left - 3 * O_GAP - 2.0   # 右端の箱の線が切れない余白
    xs, x = [], left
    for share in O_SHARE:
        xs.append((x, usable * share))
        x += usable * share + O_GAP
    right = x - O_GAP
    (bx, bw), (ix, iw), (sx, sw), (ox, ow) = xs
    shapes: dict[str, dict] = {}
    lines: list[dict] = []
    y = O_HEAD + 2.0
    top = y
    rows: list[dict] = []
    blanks: list[dict] = []
    groups: list[tuple[float, str]] = []
    split = 0 < sum(b in m["linked"] for b in bps) < len(bps)   # 続く業務と、つながりの無い業務の両方があるときだけ分ける
    ties = {(a, b) for a, b, _ in m["edges"]}
    for i, bp in enumerate(bps):
        if split and i and bp not in m["linked"] and bps[i - 1] in m["linked"]:
            y += 2.0
            groups.append((y, O_GROUPED))
            y += O_GROUP
        elif i and (bps[i - 1], bp) in ties:
            y += O_LINK
        cell, max_lines = cells[bp], limits[bp]
        inner = [k for k in cell["human"] if m["lanes"][k]["type"] == "user"]
        outer = [k for k in cell["human"] if m["lanes"][k]["type"] != "user"]
        wants: dict[str, list[str]] = {}
        made = {"biz": _fit(f"biz-{bp}", "biz", bx, bw, [names[bp]], max_lines, pad)}
        for key, keys, x0, w0 in (("in", inner, ix, iw), ("out", outer, ox, ow)):
            if keys:
                uses = any(cell["human"][k]["func"] or cell["human"][k]["screen"] or cell["human"][k]["report"] for k in keys)
                wants[key] = _people(m, cell, keys, names_only)
                made[key] = _fit(f"{key}-{bp}", "syswork" if uses else "work", x0, w0, wants[key], max_lines, pad)
                made[key]["uses"] = uses
        if cell["sys"]:
            wants["sys"] = _cands(cell["funcs"], "機能")
            made["sys"] = _fit(f"sys-{bp}", "func", sx, sw, wants["sys"], max_lines, pad)
        parties = []   # [(相手の鍵の列, 名前, 渡すもの)]
        for k, ifs in cell["parties"].items():
            if k in outer:
                continue
            who = _s((m["lanes"].get(k) or {}).get("role")) or k
            parties.append(([k], who, [t for t, _ in ifs] or cell["texts"].get(k, [])))
        if join_ext and len(parties) > 1:
            ways = {ks[0]: _way(cell["parties"][ks[0]]) for ks, _, _ in parties}
            mark = {"in": "から", "out": "へ"} if len(set(ways.values())) > 1 else {}   # 1 本の線にまとめるので、向きの違う相手は名前の後で言う
            parties = [([k for ks, _, _ in parties for k in ks], "・".join(n + mark.get(ways[ks[0]], "") for ks, n, _ in parties), [])]
        ext = []
        for j, (ks, who, what) in enumerate(parties):
            cands = [f"{who}: {_short(what, n)}" for n in range(len(_uniq(what)), 0, -1)] + [who]
            ext.append((ks, _fit(f"ext-{bp}-{j}", "ext", ox, ow, cands, max_lines, pad)))
        stack = ([made["out"]] if "out" in made else []) + [e for _, e in ext]
        h = max([b["h"] for b in made.values()] + [sum(b["h"] for b in stack) + 2.0 * max(len(stack) - 1, 0)])
        room = int((h - pad) // LH)   # 段の高さは、いちばん高い箱で決まる。ほかの箱は、空いた行まで詳しく書く
        for key in ("in", "sys"):
            if key in made and room > max_lines:
                made[key]["lines"] = _fit("", "", 0.0, made[key]["w"], wants[key], room)["lines"]
        for key in ("biz", "in", "sys"):
            if key in made:
                made[key].update(y=y + O_ROW_PAD, h=h)
                shapes[made[key]["id"]] = made[key]
        if "in" not in made:   # 空の欄を書き漏れに見せない
            blanks.append({"x": ix, "y": y + O_ROW_PAD, "w": iw, "h": h, "text": "（人の作業なし）" if cell["steps"] else "（手順の記載なし）"})
        yy = y + O_ROW_PAD + (h - sum(b["h"] for b in stack) - 2.0 * max(len(stack) - 1, 0)) / 2
        for box in stack:
            box["y"] = yy
            shapes[box["id"]] = box
            yy += box["h"] + 2.0
        rows.append({"made": made, "ext": ext})
        y += h + 2 * O_ROW_PAD

    def poly(a: str, b: str, fs: str, ts: str, kind: str, pts: list, way: str = "out") -> None:
        lines.append({**_line(a, b, fs, ts, kind, way=way), "pts": pts})

    for bp, row in zip(bps, rows):
        made, s_ = row["made"], row["made"].get("sys")
        if not s_:
            continue
        if made.get("in", {}).get("uses"):
            h_ = made["in"]
            yy = h_["y"] + h_["h"] / 2
            poly(h_["id"], s_["id"], "right", "left", "work", [(h_["x"] + h_["w"], yy), (s_["x"], yy)])
        if made.get("out", {}).get("uses"):
            h_ = made["out"]
            yy = h_["y"] + h_["h"] / 2
            poly(h_["id"], s_["id"], "left", "right", "work", [(h_["x"], yy), (s_["x"] + s_["w"], yy)])
        for ks, e in row["ext"]:
            ifs = [i for k in ks for i in cells[bp]["parties"][k]]
            way = _way(ifs) if ifs else ("out" if set(ks) & cells[bp]["recv"] else "in")
            yy = e["y"] + e["h"] / 2
            pts = [(s_["x"] + s_["w"], yy), (e["x"], yy)]
            if way == "in":
                poly(e["id"], s_["id"], "left", "right", "info", pts[::-1])
            else:
                poly(s_["id"], e["id"], "right", "left", "info", pts, way)
    for a, b, _ in m["edges"]:
        sa, sb = shapes[f"biz-{a}"], shapes[f"biz-{b}"]
        cx = sa["x"] + sa["w"] / 2
        if (a, b) not in far:
            poly(sa["id"], sb["id"], "bottom", "top", "work", [(cx, sa["y"] + sa["h"]), (cx, sb["y"])])
        else:
            lx = left - 8.0 * (far.index((a, b)) + 1)
            ay, by = sa["y"] + sa["h"] / 2 + 3.0, sb["y"] + sb["h"] / 2 - 3.0
            poly(sa["id"], sb["id"], "left", "left", "work", [(sa["x"], ay), (lx, ay), (lx, by), (sb["x"], by)])

    heads = [(x0, w0, name) for (x0, w0), name in zip(xs, (O_BIZ, O_INNER, m["system"], O_OUTER))]
    bound = (sx - O_BOUND, 0.0, sw + 2 * O_BOUND, y)   # システム化の範囲（作るシステムの列の左右の太い線。箱ではない）
    kinds = {s["shape"] for s in shapes.values()} | {("flow" if x["kind"] == "work" else x["kind"]) for x in lines} | {"frame"}
    legend = [(k, t) for k, t in O_LEGEND if k in kinds or (k == "work" and "syswork" in kinds)]
    if "syswork" in kinds:
        i = legend.index(("work", "人の作業"))
        legend[i:i + 1] = ([legend[i]] if "work" in kinds else []) + [("syswork", "画面や機能を使う作業")]
    at, x, ly = [], 36.0, y + 5.0
    for _, t in legend:
        need = 26.0 + len(t) * PT + 10.0
        if x + need > right and x > 36.0:
            x, ly = 36.0, ly + 18.0
        at.append((x, ly))
        x += need
    for s_ in shapes.values():
        s_.pop("uses", None)
    return {"w": right + 2.0, "h": ly + 18.0, "right": right + 2.0, "title": [], "title_h": 0.0, "heads": [], "head_h": 0.0,
            "shapes": list(shapes.values()), "blanks": blanks, "groups": groups, "col_heads": heads, "bound": bound,
            "lines": lines, "labels": [], "legend": legend, "legend_at": {"box": (0.0, y + 2.0, right, ly - y + 15.0),
            "head": (6.0, y + 5.0), "items": at}, "page": 1, "pages": 1, "entries": set(shapes),
            "lane_names": [n for _, _, n in heads]}


def _layout_overview(m: dict, max_h: float | None, max_w: float) -> list[dict]:
    """全体の図は必ず 1 頁。全部の箱を 1 行で置き、余った高さを、行の少ない業務から 1 行ずつ配る（いちばん詳しく書ける形にする）。
    入らないときは、業務ごとの外部を 1 箱に → 担当を名前だけに（全部の段で）、の順に詰める。"""
    bps = [b for b, _ in m["bands"]]
    if max_h is None:
        return [_overview_page(m, max_w, dict.fromkeys(bps, O_LINES), False, pad=O_PAD[1])]
    limits = dict.fromkeys(bps, 1)
    page = _overview_page(m, max_w, limits, False)
    if page["h"] > max_h + FIT:
        page = _overview_page(m, max_w, limits, True)
        return [page if page["h"] <= max_h + FIT else _overview_page(m, max_w, limits, True, names_only=True)]
    grow = list(bps)
    while grow:
        bp = min(grow, key=lambda b: limits[b])
        wider = _overview_page(m, max_w, {**limits, bp: limits[bp] + 1}, False)
        if wider["h"] <= max_h + FIT:
            limits[bp] += 1
            page = wider
        if wider is not page or limits[bp] >= O_LINES:
            grow.remove(bp)
    return [page]


def overview_problems(data: dict, max_h: float = OVERVIEW_H) -> list[str]:
    """全体の図が「業務全体を 1 枚で表す」になっていない所: 2 枚以上になる・業務が抜ける・スライドの本文の高さと幅に入らない（縮める）。"""
    m = overview_model(data, Refs(data, "req"))
    if not m:
        return []
    pages = layout(m, max_h)
    out = []
    if len(pages) != 1:
        out.append(f"図が {len(pages)} 枚になる（1 枚で業務全体を表す）")
    drawn = {s["id"] for p in pages for s in p["shapes"] if s["shape"] == "biz"}
    procs = _items(data, "business-requirements", "processes")
    lack = [_s(p.get("name")) or _s(p.get("id")) for p in procs if p.get("on_overview") is not False and f"biz-{_s(p.get('id'))}" not in drawn]
    if lack:
        out.append("図に無い業務: " + "・".join(lack))
    h, w = max(p["h"] for p in pages), max(p["w"] for p in pages)
    if h > max_h + FIT or w > MAX_W + FIT:
        out.append(f"1 枚に入らない（高さ {h:.0f}pt・幅 {w:.0f}pt。上限は {max_h:.0f}pt・{MAX_W:.0f}pt）。縮めると字が {PT}pt を下回る")
    return out


def _texts(x) -> list[str]:
    if isinstance(x, dict):
        return [t for v in x.values() for t in _texts(v)]
    if isinstance(x, list):
        return [t for v in x for t in _texts(v)]
    return [_s(x)]


def operation_problems(data: dict, entities: list[dict], details: dict[str, dict]) -> list[tuple[str, str]]:
    """基本設計のシステム化業務フローの、手順の操作（system-flows.yaml）の欠け（SF2）と食い違い（SF3）。
    どの画面の操作でどのテーブルに書くかを、原本どうし（業務フロー・画面の詳細・機能の処理の段・CRUD）で突き合わせる。"""
    refs = Refs(data, "design", entities)
    steps = {_s(st.get("id")): st for b in _bps(data) for st in _list(b.get("flow")) if isinstance(st, dict) and st.get("id")}
    out = [("SF3", f"{sid}: 業務フローに無い手順") for sid in refs.actions if sid not in steps]
    missing, written, in_flow = [], set(), set()
    for sid, st in steps.items():
        in_flow.update(DG._ids_in(st.get("fn")))
        actions = refs.actions.get(sid) or []
        if not actions:
            if DG._ids_in(st.get("fn")) or _s(st.get("means")).lower() == "screen":
                missing.append(sid)
            continue
        for a in actions:
            screen, src = _s(a.get("screen")), _s(a.get("batch") or a.get("interface"))
            op = _s(a.get("operation"))
            if screen:
                if screen not in refs.screens:
                    out.append(("SF3", f"{sid}: 画面一覧に無い画面 {screen}"))
                elif not op:
                    out.append(("SF2", f"{sid}: {screen} のどの操作（ボタンなど）かが無い"))
                elif screen in details:
                    d = details[screen]
                    shown = [_s(e.get("trigger")) for e in _list(d.get("events")) if isinstance(e, dict)] + _texts(d.get("layout"))
                    if not any(op in t for t in shown):
                        out.append(("SF3", f"{sid}: 画面の詳細 {screen} に操作「{op}」が無い（動きの trigger か、レイアウトの操作の名前で書く）"))
            elif src:
                if src not in refs.triggers:
                    out.append(("SF3", f"{sid}: バッチ一覧・外部 IF 一覧に無い {src}"))
            else:
                out.append(("SF3", f"{sid}: 操作に screen・batch・interface のどれも無い"))
            fns = DG._ids_in(a.get("fn")) or DG._ids_in((refs.triggers.get(src) or {}).get("fn"))
            in_flow.update(fns)
            out += [("SF3", f"{sid}: 機能一覧に無い機能 {f}") for f in fns if f not in refs.funcs]
            only = {refs.entity_name(x) for x in _list(a.get("writes"))} if "writes" in a else None
            for name in sorted(only or ()):
                if not any(name in refs.writes.get(f, {}) for f in fns):
                    out.append(("SF3", f"{sid}: writes の {name} は、この操作の機能の処理の段（backend.steps）で書いていない"))
            written.update((f, name) for f in fns for name in refs.writes.get(f, {}) if only is None or name in only)
    if missing:
        out.append(("SF2", f"システムに触れる手順 {len(missing)} 件に操作が無い（{'・'.join(missing[:8])}{'、ほか' if len(missing) > 8 else ''}）"))
    pairs = {(_s(c.get("fn")), refs.entity_name(c.get("entity"))) for c in _items(data, "crud") if set(_s(c.get("ops")).upper()) & set("CUD")}
    gap = sorted(p for p in pairs - written if p[0] in in_flow)
    if gap and refs.actions:
        shown = "・".join(f"{f} → {n}" for f, n in gap[:8]) + ("、ほか" if len(gap) > 8 else "")
        out.append(("SF2", f"CRUD で作る・直す・消すのに、どの手順の操作にも出ない組 {len(gap)} 件（{shown}）"))
    return out


def layout(m: dict, max_h: float | None = None, max_w: float = MAX_W) -> list[dict]:
    """図の中身を座標（pt）にする。返す: 頁の並び。頁 = {w, h, title, heads, shapes, lines, labels, legend, …}。"""
    m = {**m, "nodes": [dict(n) for n in m["nodes"]]}
    if m["bands"]:
        return _layout_overview(m, max_h, max_w)
    rowlist = rows(m)
    data_w = (TABLE_W if any(n.get("exact") for n in m["nodes"]) else DATA_W) if any(n["data"] for n in m["nodes"]) else 0.0
    keys = _order(m["lanes"], {k for k in _used(m["nodes"]) if k in m["lanes"] or k == SYS})
    lw = {k: _width(m["lanes"], [k], data_w) for k in keys}
    below = bool(m.get("design"))   # 基本設計の図は凡例を下に置き、幅を列に使う
    avail = max_w - (0.0 if below else LEG_W)
    lw = _narrow(m["lanes"], keys, lw, avail, PAD)
    natural = sum(lw.values())
    if natural < 420:   # 列が少ないときは広げる（見出しが入る幅）
        lw = {k: v * 420 / natural for k, v in lw.items()}
    grow = max(1.0, min(WIDEN, avail / sum(lw.values()))) if max_w > MAX_W else 1.0   # 広い紙では、列と箱を紙の幅まで広げる（折り返しが減る）
    lw, data_w = {k: v * grow for k, v in lw.items()}, data_w * grow
    lx, x = {}, 0.0
    for k in keys:
        lx[k] = x
        x += lw[k]
    right = x
    built = []
    for r in rowlist:
        parts = [_items_of(n, lx, lw, data_w, grow) for n in r]
        built.append((parts, max(s["y"] + s["h"] for sh, _ in parts for s in sh)))
    top = TITLE_H + HEAD_H + 30
    pages = [list(range(len(built)))] if max_h is None else paginate([h for _, h in built], max_h - top - 30 - (LEG_H if below else 0.0))
    if len(pages) > 1 and len(pages[-2]) > 1 and all(n["kind"] == "end" for i in pages[-1] for n in rowlist[i]):
        pages[-1].insert(0, pages[-2].pop())   # 終了の印だけの頁を作らない（1 つ前の手順と一緒に送る）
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
                lines += [_line(a, b, fs, ts, k, way=rest[0] if rest else "out") for a, b, fs, ts, k, *rest in inner]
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
        # 左端の菱形は左の頂点の外に丸を置けない。下の頂点が空いていれば、丸へ行く枝は幹にまとめる
        at_edge = {sa for sa in count if shapes[sa]["x"] < 10
                   and not any(x["from"] == sa and abs(mid(x["to"]) - mid(sa)) <= 4 for x in lines)}
        trunk = {sa for sa, n in count.items() if n >= 2 and (sa not in direct or sa in at_edge) and shapes[sa]["shape"] == "decision"}
        if trunk:
            bottom += TRUNK_ROOM
        wide = max([_label_w(w) for v in outs.values() for _, w, _ in v if w], default=8.0)   # 丸の間に条件の札が入るだけ離す
        want = {k: mid(v[0][0]) for k, v in outs.items()}
        turn: dict[str, int] = {}   # 1 つの分岐から出る丸は、真下・右・左の順に置く（菱形の 3 つの頂点から出す）
        for k, v in sorted(outs.items()):
            sa = v[0][0]
            if shapes[sa]["shape"] == "decision":
                i = turn[sa] = turn.get(sa, -1) + 1
                # 同じ頁の枝が右（左）の頂点を使うなら、丸はその向きに置かない（反対の頂点から出た線が菱形を横切る）
                used = {1.0 if (d := mid(x["to"]) - mid(sa)) > 4 else -1.0 if d < -4 else 0.0 for x in lines if x["from"] == sa and x["to"] in shapes
                        and shapes[x["to"]]["shape"] != "conn"}
                free = [o for o in (0.0, 1.0, -1.0) if o not in used] or [0.0, 1.0, -1.0]
                want[k] += free[i % len(free)] * (wide + 16.0)
        for letter, x_ in _spread(want, wide + 16.0, right).items():
            cid = f"to-{letter}"
            shapes[cid] = {"id": cid, "shape": "conn", "x": x_ - 8, "y": bottom - 20, "w": 16.0, "h": 16.0, "lines": [letter]}
            src = shapes[outs[letter][0][0]]
            if len(outs[letter]) == 1 and src["shape"] == "decision" and src["id"] not in trunk and abs(x_ - mid(src["id"])) > 8:
                # 頁の下までの間に箱があると、線が箱の脇に沿って走る。分岐のすぐ下に丸を置いて、線を短く切る
                under = [s["y"] for s in shapes.values() if s["shape"] not in ("conn", "text") and s["y"] > src["y"] + src["h"]
                         and s["x"] - NEAR < x_ < s["x"] + s["w"] + NEAR]
                room = [y for y in (src["y"] + src["h"] + 20.0, src["y"] + src["h"] / 2 + 16.0) if under and y + 20.0 <= min(under)]
                if room:
                    shapes[cid]["y"] = room[0]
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


def sheet_pages(m: dict, lead: float) -> list[dict]:
    """基本設計のシートに置く頁。どの頁も A3 横の 1 頁（SHEET_H）に収め、1 頁目は図の上の説明の行（lead）の分だけ低くする。"""
    pages: list[dict] = []
    for h in range(int(SHEET_H) - 40, 280, -10):   # 頁の数が少ない高い方から
        pages = layout(m, float(h), SHEET_W)
        if pages[0]["h"] + lead + 16 <= SHEET_H and all(p["h"] + 16 <= SHEET_H for p in pages):
            break
    return pages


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


def _overview_rows(data: dict, m: dict) -> list[dict]:
    """全体の図の対の表: 業務 1 つが 1 行（担当と作業・システムがすること・外部の相手は省かず全部）。"""
    names = {str(b["id"]): DG.label_of(b, "name") for b in _bps(data)}
    cells, out = overview_cells(m), []
    for bp, _ in m["bands"]:
        c = cells[bp]
        who = "／".join(f"{_s(m['lanes'][k].get('role'))}: " + "・".join(_uniq(n["texts"])) for k, n in c["human"].items())
        ext = []
        for k, ifs in c["parties"].items():
            what = _uniq([t for t, _ in ifs] or c["texts"].get(k, []))
            ext.append(_s((m["lanes"].get(k) or {}).get("role") or k) + (f"（{'・'.join(what)}）" if what else ""))
        out.append({"bp": names.get(bp, bp), "who": who or "該当なし", "func": "・".join(c["funcs"]) or "該当なし",
                    "ext": "・".join(ext) or "該当なし", "detail": f"基本設計書（{names.get(bp, bp)}）"})
    return out


def table_rows(data: dict, m: dict) -> list[dict]:
    """業務の図は節 1 つが 1 行（手順と終了。番号の順）で、画面・機能・データは省かず全部。全体の図は業務 1 つが 1 行。"""
    if m["bands"]:
        return _overview_rows(data, m)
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
                for k, v in (("screen", n.get("op", n["screen"] + n["report"])), ("func", n["func"]), ("data", n["data"]))}
        cell["read"] = "・".join(n.get("read") or []) or "該当なし"
        out.append({"bp": names.get(n["bp"], n["bp"]), "no": n["no"] or "", "who": who, "step": step, **cell,
                    "ext": "・".join(_uniq(ext)) or "該当なし"})
    return out


def missing_note(rows_: list[dict]) -> str:
    """表の「未記載」の件数（0 なら空）。図と表の注に出す。"""
    n = [(t, sum(r.get(k) == "未記載" for r in rows_)) for k, t in (("screen", "画面・帳票"), ("func", "機能"), ("data", "データ"))]
    got = "・".join(f"{t} {c} 件" for t, c in n if c)
    return f"原本に書いていない欄は「未記載」（{got}）。もともと無い欄は「該当なし」" if got else ""


DESIGN_COLS = [("no", "No"), ("who", "担当"), ("step", "作業"), ("screen", "操作・起動"), ("func", "機能"), ("data", "書くテーブル（C・U・D）"),
               ("read", "読むテーブル"), ("ext", "外部")]
OVERVIEW_COLS = [("bp", "業務"), ("who", "担当と作業"), ("func", "システムがすること"), ("ext", "外部の相手と受け渡し"), ("detail", "詳しい流れ")]


def cols_for(m: dict) -> list[tuple[str, str]]:
    if m["bands"]:
        return OVERVIEW_COLS
    return DESIGN_COLS if m.get("design") else [(k, t) for k, t in TABLE_COLS if k != "bp"]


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


def _svg_text(f, x, y, lines, *, size=PT, weight=400, fill=None, anchor="middle", bold=0):
    for i, t in enumerate(lines):
        f.add(f'<text x="{x:.1f}" y="{y + i * LH:.1f}" font-size="{size}" font-weight="{700 if i < bold else weight}" text-anchor="{anchor}" '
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
    elif k == "frame":
        rc("none", DG.AC, 4, 2.2)
    elif k == "start":
        f.add(f'<circle cx="{cx}" cy="{cy}" r="{w / 2}" fill="{DG.T}"/>')
    elif k == "end":
        f.add(f'<circle cx="{cx}" cy="{cy}" r="{w / 2 - 1}" fill="{DG.BG}" stroke="{DG.T}" stroke-width="2"/>'
              f'<circle cx="{cx}" cy="{cy}" r="{w / 2 - 5}" fill="{DG.T}"/>')
    elif k == "conn":
        f.add(f'<circle cx="{cx}" cy="{cy}" r="{w / 2}" fill="{DG.BG}" stroke="{DG.T}" stroke-width="1.3"/>')
        ty = cy + 3.5
    if k not in ("start", "end", "frame"):
        _svg_text(f, cx, ty, s["lines"], weight=600 if k in ("decision", "conn") else 500, bold=s.get("bold", 0))


def _svg_line(f, ln: dict) -> None:
    pts = ln["pts"]
    info = ln["kind"] == "info"
    if ln.get("noarrow"):   # 向きの記載が無い外部 IF（矢じりを付けない。向きを推して描かない）
        d = "M" + " L".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        f.add(f'<path d="{d}" fill="none" stroke="{DG.T}" stroke-width="1.3" stroke-dasharray="2 3"/>')
        return
    f.arrow(pts, color=DG.T, marker="aT", dash="2 3" if info else False, sw=1.3, both=ln.get("both", False))


def _mail_svg(f, x, y) -> None:
    f.add(f'<rect x="{x:.1f}" y="{y + 2:.1f}" width="14" height="10" fill="{DG.BG}" stroke="{DG.T}" stroke-width="1"/>'
          f'<path d="M{x:.1f},{y + 2:.1f} l7,6 l7,-6" fill="none" stroke="{DG.T}" stroke-width="1"/>')


def legend_at(page: dict) -> dict:
    """凡例の枠・見出し・項目の位置。全体の図は下に横並び（page["legend_at"]）、ほかは右に縦並び。"""
    if page.get("legend_at"):
        return page["legend_at"]
    right, ly = page["right"], page["title_h"] + 4
    n = len(page["legend"])
    return {"box": (right + 4, ly - 4, LEG_W - 6, 18 * n + 26), "head": (right + 10, ly),
            "items": [(right + 8, ly + 18 + i * 18) for i in range(n)]}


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
    bottom = page.get("foot") or page["h"]
    for hx, hw, role, org in page["heads"]:
        f.add(DG.rect(hx, th, hw, page["head_h"], fill=DG.BG3, stroke=DG.T, sw=1, rx=0))
        f.add(DG.rect(hx, th + page["head_h"], hw, bottom - th - page["head_h"], fill="none", stroke=DG.BD2, sw=1, rx=0))
        rl = _wrap(role, hw - 6)
        ol = _wrap(org, hw - 6) if org else []
        yy = th + page["head_h"] / 2 - (len(rl) + len(ol)) * LH / 2 + LH - 3.5
        _svg_text(f, hx + hw / 2, yy, rl, weight=700)
        _svg_text(f, hx + hw / 2, yy + len(rl) * LH, ol, fill=DG.M)
    for hx, hw, name in page.get("col_heads") or []:
        f.add(DG.rect(hx, 0, hw, O_HEAD - 1, fill=DG.BG3, stroke=DG.T, sw=1, rx=0))
        _svg_text(f, hx + hw / 2, LH, [name], weight=700)
    if page.get("bound"):
        bx, by, bw, bh = page["bound"]
        for xx in (bx, bx + bw):
            f.add(f'<path d="M{xx:.1f},{by:.1f} V{by + bh:.1f}" fill="none" stroke="{DG.AC}" stroke-width="2.2"/>')
    for y, text in page.get("groups") or []:
        _svg_text(f, page["col_heads"][0][0], y + LH, [text], weight=700, anchor="start")
        f.add(f'<path d="M{page["col_heads"][0][0]:.1f},{y:.1f} H{right:.1f}" fill="none" stroke="{DG.BD2}" stroke-width="1"/>')
    for b in page.get("blanks") or []:
        _svg_text(f, b["x"] + b["w"] / 2, b["y"] + b["h"] / 2 + 3.5, [b["text"]], fill=DG.M)
    for s in page["shapes"]:
        _svg_shape(f, s)
    for ln in page["lines"]:
        _svg_line(f, ln)
    for lb in page["labels"]:
        f.add(DG.rect(lb["x"], lb["y"], lb["w"], lb["h"], fill=DG.BG, stroke="none", sw=0, rx=2))
        _svg_text(f, lb["x"] + lb["w"] / 2, lb["y"] + 10.5, lb["rows"], weight=700)
        if lb["mail"]:
            _mail_svg(f, lb["x"] + lb["w"], lb["y"])
    at = legend_at(page)
    bx, by, bw, bh = at["box"]
    f.add(DG.rect(bx, by, bw, bh, fill=DG.BG if not page.get("legend_at") else "none", stroke=DG.BD2, sw=1, rx=4))
    _svg_text(f, at["head"][0], at["head"][1] + 10, ["凡例"], weight=700, anchor="start")
    for (k, t), (lx, yy) in zip(page["legend"], at["items"]):
        if k != "crud":
            _legend_svg(f, k, lx, yy)
        _svg_text(f, lx + (0 if k == "crud" else 26), yy + 10, [t], size=PT, anchor="start")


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
        if of:
            label = (f"システム化業務フロー（{page['title'][0][1]}）。列は " + "・".join(h[2] for h in page["heads"])
                     + "。上から下へ流れる。作業の流れは実線、情報の流れは点線。")
        else:
            label = (f"システム化業務フロー（業務の全体）。業務を上から順に並べ、横は " + "・".join(page["lane_names"])
                     + " を並べる。作業の流れは実線、受け渡しは点線。")
        notes = ["画面・機能・データは原本の機能の番号からたどった。全部の名前は下の表" if of
                 else "1 段が 1 業務。システムがすることは、業務の中心のものから並べた。箱に入らない名前は数にした（全部の名前は下の表）",
                 *(n.replace("DOC-R01", DG.keep_ids("DOC-R01")) for n in m["notes"])]   # HTML は文書の番号を残してリンクにする
        if not of:
            notes.append("画面の操作と登録するデータは、業務ごとの基本設計書のシステム化業務フローで示す")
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
    cap = ("図の対の表（業務ごと）" if not of else "図の対の表（番号は図の手順）") + (f"。{note}" if note else "")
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
    if page["heads"]:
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
            can = rect_(x, y, w, h, text, name=name, shape=S.MSO_SHAPE.CAN)
            can.adjustments[0] = _lid(w, h)
            return can
        if k == "report":
            return rect_(x, y, w, h, text, name=name, shape=S.MSO_SHAPE.FLOWCHART_DOCUMENT, line_w=1.5)
        if k == "decision":
            return rect_(x, y, w, h, text, name=name, shape=S.MSO_SHAPE.DIAMOND, bold=True)
        if k == "frame":
            return rect_(x, y, w, h, name=name, fill=None, line=S.AI, line_w=2.0)
        if k == "start":
            return rect_(x, y, w, h, name=name, shape=S.MSO_SHAPE.OVAL, fill=S.INK, line=S.INK)
        if k == "end":
            sh = rect_(x, y, w, h, name=name, shape=S.MSO_SHAPE.OVAL, line=S.INK, line_w=1.75)
            in_ = max(w * 0.25, 3.0)
            rect_(x + in_, y + in_, w - 2 * in_, h - 2 * in_, name=f"{part}:終了の中", shape=S.MSO_SHAPE.OVAL, fill=S.INK, line=S.INK)
            return sh
        return rect_(x, y, w, h, text, name=name, shape=S.MSO_SHAPE.OVAL, line=S.INK, bold=True)   # conn（続きの丸）

    for hx, hw, name in page.get("col_heads") or []:
        rect_(hx, 0, hw, O_HEAD - 1, name, name=f"列:{name}", fill=S.AI_TINT, bold=True)
    if page.get("bound"):
        bx, by, bw, bh = page["bound"]
        for i, xx in enumerate((bx, bx + bw)):
            c = S._seg(slide, (X(xx), Y(by)), (X(xx), Y(by + bh)), color=S.AI, name=f"システム化の範囲:{i}")
            c.line.width = S.Pt(2.2 * scale)
    for y, text in page.get("groups") or []:
        x = page["col_heads"][0][0]
        S._seg(slide, (X(x), Y(y)), (X(right), Y(y)), color=S.RULE, name="業務の組の境")
        S.textbox(slide, X(x), Y(y), L(len(text) * PT * 1.2 + 20), L(O_GROUP), text, pt=PT, bold=True, name="業務の組")
    for b in page.get("blanks") or []:
        S.textbox(slide, X(b["x"]), Y(b["y"] + (b["h"] - LH - 3) / 2), L(b["w"]), L(LH + 3), b["text"], pt=PT, color=S.MUTED, align=S.PP_ALIGN.CENTER,
                  name="空の欄の説明")
    shapes: dict[str, object] = {}
    prefix = {"decision": "分岐", "start": "開始", "end": "終了", "conn": "開始"}
    for s in page["shapes"]:
        sid, k, x, y, w, h = s["id"], s["shape"], s["x"], s["y"], s["w"], s["h"]
        text = "\n".join(s["lines"])
        if k == "text":   # 終了の結果
            S.textbox(slide, X(x), Y(y), L(w), L(h), text, pt=PT, align=S.PP_ALIGN.CENTER, name="終了の結果")
            continue
        shapes[sid] = draw(k, x, y, w, h, text, f"{prefix.get(k, '手順')}:{sid}", "アイコン")
        for para in shapes[sid].text_frame.paragraphs[:s.get("bold", 0)]:
            for run in para.runs:
                run.font.bold = True
    kinds = {s["id"]: s["shape"] for s in page["shapes"]}
    for ln in page["lines"]:
        pts = [(X(px), Y(py)) for px, py in ln["pts"]]
        drawn = S.route(slide, shapes[ln["from"]], shapes[ln["to"]], ln["from_side"], ln["to_side"], arrow="both" if ln["both"] else not ln["noarrow"],
                        dash=ln["kind"] == "info", name=f"線:{ln['from']}→{ln['to']}", pts=pts)
        _fix_sites(drawn, kinds[ln["from"]], ln["from_side"], kinds[ln["to"]], ln["to_side"])
    for lb in page["labels"]:
        S.textbox(slide, X(lb["x"]), Y(lb["y"]), L(lb["w"]), L(lb["h"]), "\n".join(lb["rows"]), pt=PT, bold=True, align=S.PP_ALIGN.CENTER, name="条件")
        if lb["mail"]:
            rect_(lb["x"] + lb["w"], lb["y"] + 2, 14, 10, name="アイコン:メール")
            S._seg(slide, (X(lb["x"] + lb["w"]), Y(lb["y"] + 2)), (X(lb["x"] + lb["w"] + 7), Y(lb["y"] + 8)), name="メールの封")
            S._seg(slide, (X(lb["x"] + lb["w"] + 7), Y(lb["y"] + 8)), (X(lb["x"] + lb["w"] + 14), Y(lb["y"] + 2)), name="メールの封")
    at = legend_at(page)
    rect_(*at["box"], name="凡例の枠", line=S.RULE, fill=None)
    S.textbox(slide, X(at["head"][0]), Y(at["head"][1] - 2), L(40), L(16), "凡例", pt=PT, bold=True, name="凡例:見出し")
    for (k, t), (lx, yy) in zip(page["legend"], at["items"]):
        if k in ("flow", "info"):
            S._seg(slide, (X(lx), Y(yy + 7)), (X(lx + 22), Y(yy + 7)), color=S.INK, dash=k == "info", arrow=True, name="凡例の線")
        elif k == "mail":
            rect_(lx + 4, yy + 2, 14, 10, name="凡例:メール")
        elif k != "crud":
            sm = k in ("start", "end", "conn")
            draw(k, lx + (5 if sm else 0), yy, 13 if sm else 22, 14 if k == "screen" else 13, "", f"凡例:{t}の形", "凡例")
        rect_(lx + (0 if k == "crud" else 24), yy - 1, len(t) * PT + 8 if page.get("legend_at") else LEG_W - 26, 16, t, name=f"凡例:{t}", fill=None, line=None,
              align=S.PP_ALIGN.LEFT)


# ---------------------------------------------------------------- Excel（DrawingML の図形）
EMU = 12700
def _lid(w: float, h: float) -> float:
    """円柱のふたの調整値（短い辺に対する割合）。ふたは 12pt までにする（既定の 25% のままだと、背の高い円柱でふたが 1 行目の文字に重なる）。"""
    return min(0.25, 12.0 / max(min(w, h), 1.0))


_PRST = {"frame": "rect", "work": "rect", "biz": "rect", "syswork": "roundRect", "func": "roundRect", "ext": "roundRect", "screen": "rect", "report": "flowChartDocument", "data": "can",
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
              align="ctr", name="図形", bold_lines=0) -> None:
        self.n += 1
        ln = (f'<a:ln w="{int(lw * EMU)}"' + (' cmpd="dbl"' if dbl else "") + f'><a:solidFill><a:srgbClr val="{line}"/></a:solidFill></a:ln>'
              if line else "<a:ln><a:noFill/></a:ln>")
        fl = f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>' if fill else "<a:noFill/>"
        av = f'<a:avLst><a:gd name="adj" fmla="val {int(_lid(w, h) * 100000)}"/></a:avLst>' if prst == "can" else "<a:avLst/>"
        paras = "".join(
            f'<a:p><a:pPr algn="{align}"/><a:r><a:rPr lang="ja-JP" sz="{int(size * 100)}" b="{int(bold or i < bold_lines)}"><a:solidFill>'
            f'<a:srgbClr val="{self.ink}"/></a:solidFill><a:latin typeface="{xesc(self.font)}"/><a:ea typeface="{xesc(self.font)}"/>'
            f"</a:rPr><a:t>{xesc(t)}</a:t></a:r></a:p>" for i, t in enumerate(text)) or '<a:p><a:endParaRPr lang="ja-JP" sz="800"/></a:p>'
        body = (f'<xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="{self.n}" name="{xesc(name)}"/><xdr:cNvSpPr/></xdr:nvSpPr>'
                f'<xdr:spPr><a:xfrm><a:off x="{int(x * EMU)}" y="{int(y * EMU)}"/><a:ext cx="{int(w * EMU)}" cy="{int(h * EMU)}"/></a:xfrm>'
                f'<a:prstGeom prst="{prst}">{av}</a:prstGeom>{fl}{ln}</xdr:spPr>'
                f'<xdr:txBody><a:bodyPr wrap="square" lIns="0" tIns="0" rIns="0" bIns="0" anchor="ctr" anchorCtr="0"/><a:lstStyle/>{paras}</xdr:txBody></xdr:sp>')
        self._anchor(x, y, w, h, body)

    def line(self, p, q, *, dash=False, arrow=False, head=False, color=None, lw=1.0, name="線") -> None:
        self.n += 1
        x, y = min(p[0], q[0]), min(p[1], q[1])
        w, h = abs(p[0] - q[0]), abs(p[1] - q[1])
        flip = (' flipH="1"' if q[0] < p[0] else "") + (' flipV="1"' if q[1] < p[1] else "")
        body = (f'<xdr:cxnSp macro=""><xdr:nvCxnSpPr><xdr:cNvPr id="{self.n}" name="{xesc(name)}"/><xdr:cNvCxnSpPr/></xdr:nvCxnSpPr>'
                f'<xdr:spPr><a:xfrm{flip}><a:off x="{int(x * EMU)}" y="{int(y * EMU)}"/><a:ext cx="{int(w * EMU)}" cy="{int(h * EMU)}"/></a:xfrm>'
                f'<a:prstGeom prst="line"><a:avLst/></a:prstGeom><a:ln w="{int(lw * EMU)}"><a:solidFill><a:srgbClr val="{color or self.ink}"/></a:solidFill>'
                + ('<a:prstDash val="sysDot"/>' if dash else "") + ('<a:headEnd type="triangle" w="med" len="sm"/>' if head else "")
                + ('<a:tailEnd type="triangle" w="med" len="sm"/>' if arrow else "")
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

        foot = page.get("foot") or page["h"]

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
            Ln((hx, th + page["head_h"]), (hx, foot), color=self.rule)
        Ln((right, th + page["head_h"]), (right, foot), color=self.rule)
        Ln((0, page["h"]), (right, page["h"]), color=self.rule)
        def draw(k, sx, sy, w, h, text, name, bold_lines=0):
            """1 つの形。図の箱と凡例の形の両方がこれで描く。"""
            if k in ("func", "ext"):
                R(sx, sy, w, h, _PRST[k], text, fill=self.tint if k == "func" else "FFFFFF", line=self.ai, lw=3 if h > 20 else 2.5,
                  dbl=True, name=name, bold_lines=bold_lines)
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
            draw(s["shape"], s["x"], s["y"], s["w"], s["h"], s["lines"], f"{'開始' if s['shape'] == 'start' else '終了' if s['shape'] == 'end' else '手順'}:{s['id']}", s.get("bold", 0))
        for ln in page["lines"]:
            pts = ln["pts"]
            for i, (a, b) in enumerate(zip(pts, pts[1:])):
                Ln(a, b, dash=ln["kind"] == "info", arrow=i == len(pts) - 2 and not ln["noarrow"], head=i == 0 and ln["both"], name=f"線:{ln['from']}→{ln['to']}")
        for lb in page["labels"]:
            R(lb["x"], lb["y"], lb["w"], lb["h"], text=lb["rows"], fill="FFFFFF", bold=True, name="条件")
            if lb["mail"]:
                mx, my = lb["x"] + lb["w"], lb["y"] + 2
                R(mx, my, 14, 10, line=self.ink)
                Ln((mx, my), (mx + 7, my + 6))
                Ln((mx + 7, my + 6), (mx + 14, my))
        at = legend_at(page)
        R(*at["box"], fill=None, line=self.rule)
        R(at["head"][0], at["head"][1] - 2, 30, 16, text=["凡例"], fill=None, bold=True, align="l")
        for (k, t), (lx, yy) in zip(page["legend"], at["items"]):
            if k in ("flow", "info"):
                Ln((lx, yy + 7), (lx + 22, yy + 7), dash=k == "info", arrow=True)
            elif k == "mail":
                R(lx + 4, yy + 2, 14, 10, line=self.ink)
            elif k != "crud":
                sm = k in ("start", "end", "conn")
                draw(k, lx + (5 if sm else 0), yy, 13 if sm else 22, 14 if k == "screen" else 13, (), f"凡例:{t}の形")
            pad = 0 if k == "crud" else 26   # 字の略号の説明には形が無い
            R(lx + pad, yy - 1, len(t) * PT + 10 if page.get("legend_at") else LEG_W - 32, 16, text=[t], fill=None, align="l", size=PT)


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
