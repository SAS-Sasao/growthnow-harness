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
ROW_PT = 15.0                  # Excel の図の所の行の高さ
LEG_W = 100.0                  # 右の凡例
LEG_H = 26.0                   # 下の凡例（1 段）
TITLE_H, HEAD_H = 32.0, 34.0
TITLE_PARTS = (0.24, 0.3, 0.46)   # 上の見出しの 3 つの幅の割合   # 上の見出し（業務・部署・範囲）と列の見出し
MAX_W = 888.0                  # 図の幅の上限（pt。スライドの本文の幅）
SHEET_W = 1100.0               # 基本設計書のシートの図の幅（pt。A3 横の印刷の幅に、縮めずに入る）
SHEET_H = 770.0   # A3 横（余白 0.5 インチ）の印刷できる高さ
SHEET_GAP = 8.0                # 図の頁の上下の空き（合わせて）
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
        self.crud: dict[str, dict[str, str]] = {}     # 機能 → {エンティティの名前: CRUD の C・U・D}
        for c in _items(data, "crud"):
            fn, name, ops = _s(c.get("fn")), self.entity_name(c.get("entity")), _s(c.get("ops")).upper()
            if "R" in ops:
                self.reads.setdefault(fn, []).append(name)
            if set(ops) & set("CUD"):
                row = self.crud.setdefault(fn, {})
                row[name] = "".join(k for k in "CUD" if k in ops + row.get(name, ""))
        shown = set(overview_bps(data))   # 全体の図に出る業務が使わない概念（受付・送信・ジョブの記録など）の表は、図では数にする
        uses = {_s(c.get("id")): {_s(u.get("process")) for u in c["uses"] if isinstance(u, dict)} for c in _items(data, "data-model") if c.get("uses")}
        self.side = {_s(e.get("name")): used for e in entities if (used := uses.get(_s(e.get("concept")))) and not shown & used}   # 名前 → 使う業務（その業務の図では数にしない）
        self.bp_of = {_s(st.get("id")): _s(b.get("id")) for b in _bps(data) for st in _list(b.get("flow")) if isinstance(st, dict)}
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
        by_op: tuple[list, dict] = ([], {})   # 画面の操作で動く機能と、書くテーブル（別に動くバッチを除く）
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
                if not src:
                    by_op[0].append(func[-1])
                for name, ops in self.writes.get(f, {}).items():
                    if only is None or name in only:
                        for w in (writes,) if src else (writes, by_op[1]):
                            w[name] = "".join(c for c in "CUD" if c in w.get(name, "") + ops)
                read += self.reads.get(f, [])
        return {"screen": _uniq(screen), "start": _uniq(start), "func": _uniq(func), "data": [f"{self.entity_label(n)} {o}" for n, o in writes.items()],
                "shown_data": self.shown(st, writes), "by_op": {"shown_func": _uniq(by_op[0]), "shown_data": self.shown(st, by_op[1])},
                "read": [self.entity_label(n) for n in _uniq(read)]}

    def shown(self, st: dict, writes: dict[str, str]) -> list[str]:
        """図のデータの箱に書く行。物理の名前と記録用の表の名前は、下の表に全部出す。"""
        bp = self.bp_of.get(_s(st.get("id")))
        main = [f"{n} {o}" for n, o in writes.items() if n not in self.side or bp in self.side[n]]
        k = len(writes) - len(main)
        return main + ([f"{'ほか ' if main else ''}記録用 {k}"] if k else [])

    def by_crud(self, st: dict) -> dict:
        """操作を書いていない手順の、書くテーブル（C・U・D）と読むテーブル。CRUD から分ける。"""
        fns = DG._ids_in(st.get("fn"))
        writes: dict[str, str] = {}
        for f in fns:
            for name, ops in self.crud.get(f, {}).items():
                writes[name] = "".join(c for c in "CUD" if c in ops + writes.get(name, ""))
        read = _uniq(n for f in fns for n in self.reads.get(f, []))
        return {"data": [f"{self.entity_label(n)} {o}" for n, o in writes.items()], "shown_data": self.shown(st, writes), "read": [self.entity_label(n) for n in read]}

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
                start, by_op = got.pop("start"), got.pop("by_op")
                x.update(got, report=[], exact=True, op=got["screen"] + start)
                if x["lane"] == SYS:   # システムの手順の画面は、人の操作の手順に描く。ここは何の操作で動くかを機能の箱に書く
                    x.update(screen=[], opened=start + got["screen"])
                elif got["screen"]:   # 人が画面を操作する手順の箱には、その操作で動く物だけを書く（別に動くバッチは表に出す）
                    x.update(by_op, opened=[])
                else:
                    x["opened"] = start
                x["miss"] = ["func"] if not got["func"] and st.get("fn") else []
            elif refs.level == "design" and "data" not in st:   # 操作をまだ書いていない手順も、書くテーブルと読むテーブルを分ける
                if refs.crud or refs.reads:
                    x.update(refs.by_crud(st))
                elif x["data"]:   # CRUD が無い間は、どれに書くかが分からない
                    x.update(data=[], shown_data=[], miss=[*x["miss"], "data", "read"])
        nodes[n["key"]] = x
    edges = [(nodes[e["a"]]["key"], nodes[e["b"]]["key"], e["when"]) for e in model["edges"] if e["a"] in nodes and e["b"] in nodes]
    return list(nodes.values()), edges, lanes


def _starts_once(nodes: list[dict]) -> bool:
    """図の中で 1 度描いた操作・起動は、続く手順に重ねて書かない（表には全部出す）。図に残す手順を決めた後に呼ぶ。省いた物があれば True。"""
    left_out = False
    drawn = {v for x in nodes if x["lane"] != SYS for v in x["screen"]}
    for x in nodes:
        if "opened" in x:
            opened = x.pop("opened")
            new = [v for v in opened if v not in drawn]
            left_out |= len(new) < len(opened)
            drawn.update(new)
            x["shown"] = [f"起動: {v}" for v in new]
    return left_out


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
    left_out = _starts_once(nodes)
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
            "notes": (["先の手順と同じ操作は図では省き、表に全部を載せる"] if left_out else []) + _gap_notes(nodes, [(n, i) for n, i in refs.unknown_if if i in used])}


def overview_model(data: dict, refs: Refs, bp_ids: list[str] | None = None) -> dict | None:
    """全体の図の中身: 1 業務を 1 段にし、担当ごとの節（手順をまとめる）を持つ。業務の間の線は次の業務（next_process）。"""
    ids = bp_ids if bp_ids is not None else overview_bps(data)
    bps = {str(b["id"]): b for b in _bps(data)}
    nodes: list[dict] = []
    lanes: dict[str, dict] = {}
    bands: list[tuple[str, str]] = []
    linked = {x for b in ids for n in _list(bps[b].get("next_process")) if _s(n) in ids and _s(n) != b for x in (b, _s(n))}
    ids = [b for b in ids if b in linked] + [b for b in ids if b not in linked]   # 続く業務を先に、つながりの無い業務を後に
    for bp_id in ids:
        steps, _, ls = steps_of(data, refs, bp_id)
        group: dict[str, dict] = {}
        for x in steps:
            if not x["text"] or x["start"] and not (x["screen"] or x["func"] or x["report"]):   # 業務のきっかけ（注文が届くなど）は、担当の作業に数えない
                continue
            g = group.get(x["lane"])
            if g is None:
                g = group[x["lane"]] = _node(f"{bp_id}-{x['lane']}".replace(":", "-"), "sys" if x["lane"] == SYS else "work", x["lane"], "", bp_id)
                g["texts"], g["works"] = [], []
                lanes.setdefault(x["lane"], ls[x["lane"]])
            if x["lane"] == SYS or x["kind"] != "decision":   # 分かれ目（判断）の名前は、担当の作業に数えない
                g["texts"].append(x["text"])
                g["works"].append((x["text"], bool(x["screen"])))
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
    bare = [n for b, n in bands if not any(x["bp"] == b for x in nodes)]
    notes += ([BO.excluded_note(off)] if off else []) + ([f"手順の記載が無い業務: {'・'.join(bare)}"] if bare else []) + _gap_notes(nodes, refs.unknown_if)
    return {"title": title, "nodes": nodes, "edges": edges, "lanes": lanes, "bands": bands, "system": refs.system, "notes": notes, "linked": linked}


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
    return "\n".join(n[key]) if n.get("exact") or key == "shown_data" else _short(n[key], cap)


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
            if "shown" in n or "shown_data" in n:   # 円筒と同じく、Excel の印刷で行の数だけ縮む分を余らせる（操作の多い画面で、上下の行が枠にかかる）
                b["h"] = max(b["h"], len(b["lines"]) * (LH + 1.0) + 4.0 + 9.0)
            used.append(b)
            lead = ""
        funcs = "shown_func" if "shown_func" in n else "func"
        has_func = n[funcs] or n.get("shown")
        if has_func:
            if "shown" in n:   # 基本設計: 上の段に手順の名前（左の列に作業の箱がある手順・分岐は機能の名前）、下の段に起動。機能の名前は対の表に全部ある
                name = lead.rstrip("\n") if lane == SYS and n["kind"] != "decision" else lead + _names(n, funcs)
                used.append(_box(f"{key}-func", "func", mx, main_w, "\n".join(n["shown"]), extra=3, title=name))
            else:
                used.append(_box(f"{key}-func", "func", mx, main_w, lead + _names(n, "func"), extra=3))
            lead = ""
        if n["report"]:
            used.append(_box(f"{key}-report", "report", mx, main_w, lead + _names(n, "report"), extra=8))
        if lane == SYS and n["kind"] != "decision" and not has_func and not n["report"]:   # 機能が原本に無い手順は、システム作業の形（機能を図が作らない）
            used.append(_box(f"{key}-func", "syswork", mx, main_w, lead or text))
    data = None
    if n.get("shown_data", n["data"]) and (lane == SYS or used):
        data = _box(f"{key}-data", "data", mx + main_w + data_gap, data_w, _names(n, "shown_data" if "shown_data" in n else "data", NAMES_MAX), extra=12)
        if "shown_data" in n:   # Excel は印刷のときに図形の高さを字より縮めるので、行の数だけ余らせる（1 行目が上の縁の弧に重なる）
            data["h"] = max(data["h"], len(data["lines"]) * (LH + 1.0) + 22.0)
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


def _page(m: dict, shapes: dict, lines: list[dict], heads: list, right: float, bottom: float, p: int, n: int, draw: bool = True) -> dict:
    """1 頁の座標。draw=False は、線を引かずに頁の高さだけを決める（線の道は高さを変えない）。"""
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
    labels = []
    if draw:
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
        if any("shown_data" in n for n in m["nodes"]) and "data" in kinds:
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
def overview_cells(m: dict) -> dict:
    """業務ごとの中身: {業務: {human: {節の列: 節}, funcs, sys, parties: {相手の列: [(渡すもの, 向き)]}, texts, recv}}。"""
    out: dict[str, dict] = {}
    for bp, _ in m["bands"]:
        mine = [n for n in m["nodes"] if n["bp"] == bp]
        human = {n["lane"]: n for n in mine if n["lane"] != SYS and m["lanes"][n["lane"]]["type"] != "external"}
        syst = [n for n in mine if n["lane"] == SYS]
        funcs = _uniq(f for n in mine for f in n["func"] + n["report"])
        if not funcs:
            funcs = _uniq(t for n in syst for t in n["texts"])
        parties: dict[str, list] = {}
        for n in mine:
            for e in n["ext"]:
                parties.setdefault(e, []).extend(n["if"].get(e, []))
        for n in mine:
            if m["lanes"][n["lane"]]["type"] == "external":
                parties.setdefault(n["lane"], [])
        out[bp] = {"human": human, "steps": bool(mine), "funcs": funcs, "parties": {k: _uniq(v) for k, v in parties.items()},
                   "texts": {n["lane"]: n["texts"] for n in mine},
                   "recv": {n["lane"] for n in mine if n.get("recv") and m["lanes"][n["lane"]]["type"] == "external"}}
    return out


O_PT = 9.0            # 全体の図の字（pt。これより小さくしない。入らない案件は 2 枚に分ける）
O_LH = 11.0           # 全体の図の 1 行の高さ
O_LEG = 20.5         # 図の上の凡例の 1 行（スライドでは上部の文の右）
O_IN = 5.0            # 箱と列の境の間（画面へ入る縦の線の通り道）
O_STACK = 4.0         # 同じ列に箱を縦に並べる間
O_MIN = 44.0          # 列の幅の下限
O_ROOM = 30.0         # 高さの余りを 1 段に配る上限（段が少ない案件で間が空きすぎない）
OVERVIEW_H = 417.0    # スライドの図の高さ（pt。上部の文の上端から、下の文書の名前・頁の線の手前まで。凡例の 1 行を含む）
O_SYS = ("screen", "func", "data")
O_MINOR = "minor"     # 1 つの業務だけの部署をまとめた列の鍵（列が図の幅に並ばない案件だけ）
O_LEAD_W = 376.0      # 分けた枚の上部の文の幅（pt）。どの枚も同じにし、凡例の位置をそろえる
O_LEGEND = [("biz", "業務"), ("syswork", "担当の作業"), ("screen", "画面"), ("func", "システムの機能"), ("data", "データ"), ("report", "帳票"),
            ("ext", "外部のシステム"), ("conn", "続きの記号"), ("flow", "作業の流れ"), ("info", "情報の流れ")]


def _o_w(text: str) -> float:
    """全体の図の字の幅（pt）。本物の PowerPoint の字は見積もりより少し広い。"""
    from render_slides import text_width_em
    return text_width_em(text) * O_PT * 1.04


_O_WORD = re.compile(r"[ァ-ヶー]+:?|[一-龥々]{1,4}[の:]?")   # 途中で折ると読みにくい語


def _plain(text: str) -> str:
    return re.sub(r"（[^）]*）", "", text).strip() or text


def _o_columns(m: dict) -> tuple[list[dict], dict[str, tuple[str, str]]]:
    """担当の列。返す: ([{key, name, sub}], {担当の鍵: (列の鍵, 箱の頭に書く担当の名前)})。
    社外の利用者は 1 列。社内は同じ本部の担当を 1 列にまとめ、列の名前だけで誰か分からない担当だけ、箱の頭に名前を書く。"""
    lanes = [(k, x) for k, x in m["lanes"].items() if x["type"] in ("user", "user_ext", "tbd") and any(n["lane"] == k and n["works"] for n in m["nodes"])]
    orgs = {_s(x.get("org")) for _, x in lanes if x["type"] == "user" and x.get("org")}

    def base(org: str) -> str:
        up = [o for o in orgs if org == o or org.startswith(o + "の")]
        head = re.match(r"(.+?本部)の?", org)
        return head.group(1) if head else min(up, key=len) if up else org

    groups: dict[str, list] = {}
    for k, x in sorted(lanes, key=lambda kx: kx[1]["type"] != "user_ext"):
        org = _s(x.get("org"))
        groups.setdefault("社外" if x["type"] == "user_ext" else base(org) or _s(x["role"]), []).append((k, org, _plain(_s(x["role"]))))
    cols, of = [], {}
    for g, mine in groups.items():
        names = _uniq(_plain(o) for _, o, _ in mine if o) if g == "社外" else [_plain(g).removesuffix("の部署")]
        name = "・".join(names) if 0 < len(names) <= 2 else "社外の利用者"
        roles = _uniq(r for _, _, r in mine)
        clear = lambda r, o: r in (name, _plain(o)) or r.endswith(name)   # noqa: E731  列の名前だけで誰か分かる
        many = len({o for _, o, _ in mine}) > 1 and g != "社外"
        sub = "・".join(roles) if many or len(roles) == 1 and not clear(roles[0], mine[0][1]) else ""
        cols.append({"key": g, "name": name, "sub": sub})
        for k, o, r in mine:
            say = len(names) > 1 if g == "社外" else len(roles) > 1 and not clear(r, o)
            of[k] = (g, r if say else "")
    return cols, of


def _o_cells(m: dict) -> tuple[list[dict], dict[str, dict]]:
    """列の並びと、業務ごとの中身 {列の鍵: [{id, shape, names, head, pack, uses, way}]}。名前は省かない。"""
    people, of = _o_columns(m)
    parties = overview_cells(m)
    out: dict[str, dict] = {}
    for bp, name in m["bands"]:
        mine = [n for n in m["nodes"] if n["bp"] == bp]
        row: dict[str, list] = {"biz": [{"id": f"biz-{bp}", "shape": "biz", "names": [name]}]}
        for n in mine:
            if n["lane"] not in of:
                continue
            col, who = of[n["lane"]]
            for uses in (False, True):   # 画面を使わない作業を上に置く（下の箱から、段の下を通る線へ下ろす）
                texts = _uniq(t for t, u in n["works"] if u == uses)
                if texts:
                    row.setdefault(col, []).append({"id": f"{n['key']}-{'use' if uses else 'do'}", "shape": "syswork", "names": texts, "head": who, "uses": uses})
        for v in row.values():
            v.sort(key=lambda x: x.get("uses", False))
        of_all = lambda k: _uniq(v for n in mine for v in n[k])   # noqa: E731, B023
        funcs = of_all("func")
        if not funcs and not of_all("report"):
            funcs = _uniq(t for n in mine if n["lane"] == SYS for t in n["texts"])   # 機能の記載が無い業務は、システムの手順の名前
        for key, shape, names in (("screen", "screen", of_all("screen")), ("func", "func", funcs), ("data", "data", of_all("data")), ("data", "report", of_all("report"))):
            if names:
                row.setdefault(key, []).append({"id": f"{shape}-{bp}", "shape": shape, "names": names, "pack": key in ("func", "data")})
        for j, (k, ifs) in enumerate(parties[bp]["parties"].items()):
            who = _s((m["lanes"].get(k) or {}).get("role")) or k
            way = _way(ifs) if ifs else "out" if k in parties[bp]["recv"] else "in"
            row.setdefault("ext", []).append({"id": f"ext-{bp}-{j}", "shape": "ext", "names": _uniq(t for t, _ in ifs) or parties[bp]["texts"].get(k, []), "head": who, "way": way})
        out[bp] = row
    cols = [{"key": "biz", "name": "業務", "sub": ""}, *people, {"key": "screen", "name": "画面", "sub": ""}, {"key": "func", "name": "機能", "sub": ""},
            {"key": "data", "name": "データ・帳票" if any(b["shape"] == "report" for r in out.values() for b in r.get("data", [])) else "データ", "sub": ""}]
    if any("ext" in r for r in out.values()):
        cols.append({"key": "ext", "name": "外部のシステム", "sub": ""})
    return cols, out


def _o_lines(b: dict, w: float, tight: bool) -> list[str]:
    """箱の中の行。機能とデータは名前を割らずに 1 行へ並べ、画面は 1 行に 1 つ（tight は画面も並べる）。担当の名前は頭に付ける。"""
    if b.get("pack") or tight and b["shape"] == "screen":
        out: list[str] = []
        for n in b["names"]:
            if out and _o_w(f"{out[-1]}・{n}") <= w - 4:
                out[-1] += f"・{n}"
            else:
                out += _wrap(n, w, O_PT)
        return out
    body = [x for n in b["names"] for x in _wrap(n, w, O_PT)]
    if not b.get("head"):
        return body
    if b["shape"] == "syswork" and b["names"]:   # 「営業事務: 電話の注文を登録」。続けて書いて行が減るときだけ続ける
        one = [x for i, n in enumerate(b["names"]) for x in _wrap(n if i else f"{b['head']}: {n}", w, O_PT)]
        if len(one) <= len(body):
            return one
    return _wrap(b["head"] + (":" if b["names"] else ""), w, O_PT) + body


_O_EXTRA = {"biz": 5.0, "syswork": 4.0, "screen": 9.5, "func": 4.0, "data": 9.5, "report": 8.0, "ext": 4.0}   # 箱の字の上下（画面は台、データはふたの分を含む）


def _overview_page(m: dict, cols: list[dict], cells: dict, bps: list[str], max_w: float, max_h: float | None, lead_w: float, page_of: dict | None = None, memo: dict | None = None,
                   frame: dict | None = None) -> dict:
    """全体の図の 1 枚。1 段が 1 業務で、列は 業務｜社外の利用者｜社内の部署…｜画面｜機能｜データ・帳票｜外部のシステム。
    作業の線は段の下の道を、外部の線は段の上の道を通すので、箱と字を横切らない。列の幅は、全体の高さが低くなるように配る。
    frame: 枚を分けるときの、全部の枚で同じ列の形（幅・字の詰め方など。_layout_overview が作る）。無ければ、この枚の業務だけで列と幅を決める。"""
    at = {b: i for i, b in enumerate(bps)}
    page_of = page_of or {}
    if not frame:   # 分けた枚は、その枚で使わない担当の列も残す（どの枚も同じ列・同じ並び・同じ幅）
        cols = [c for c in cols if c["key"] in ("biz", *O_SYS) or any(c["key"] in cells[b] for b in bps)]
    keys = [c["key"] for c in cols]
    far = [(a, b) for a, b, _ in m["edges"] if a in at and b in at and at[b] != at[a] + 1]
    cross = [(a, b) for a, b, _ in m["edges"] if (a in at) != (b in at)]
    letters = {b: chr(ord("A") + i % 26) for i, b in enumerate(_uniq(b for a, b, _ in m["edges"] if page_of.get(a) != page_of.get(b)))}
    n_ext = max((len(cells[b].get("ext", [])) for b in (frame["bps"] if frame else bps)), default=0)
    side = {k: (O_IN, O_IN) if k in O_SYS else (4.0, 4.0) for k in keys}   # 列の左右の空き
    side["screen"] = (O_IN + 1.0, O_IN)
    side["biz"] = (O_IN + 5.0 * (frame["far"] if frame else len(far)), 4.0)
    side["ext"] = (O_IN + 3.0 + 3.5 * n_ext, 4.0)
    if O_MINOR in side:   # 画面を使わない作業の箱が、右の縦の線とつながって見えない余白
        side[O_MINOR] = (5.0, 16.0)
    pointed = {x for a, b, _ in m["edges"] for x in (a, b)}
    memo = {} if memo is None else memo

    def stack(k: str, bp: str, w: float, tight: bool) -> list[tuple[dict, list[str], float]]:
        at_ = (k, bp, round(w - sum(side[k]), 1), tight)
        if at_ not in memo:
            memo[at_] = [(b, ls, len(ls) * O_LH + _O_EXTRA[b["shape"]]) for b in cells[bp].get(k, []) for ls in [_o_lines(b, at_[2], tight)]]
        return memo[at_]

    def lanes(k: str, bp: str) -> tuple[float, float]:
        """箱の上と下に空ける高さ。上は外部の線（機能の列から右）、下は作業の線（担当の列）の通り道で、通らない列は空けない。"""
        n = len(cells[bp].get("ext", [])) if "func" in cells[bp] and k in ("func", "data") else 0
        bus = k not in ("biz", "ext", *O_SYS) and any(b.get("uses") for q in keys for b in cells[bp].get(q, []))
        return (4.5 + 3.5 * n if n else 2.0), (6.0 if bus else 2.0)

    def tall(k: str, bp: str, w: float, tight: bool) -> float:
        hs = [h for _, _, h in stack(k, bp, w, tight)]
        if not hs:
            return 0.0
        h = sum(hs) + O_STACK * (len(hs) - 1) + sum(lanes(k, bp))
        return h + (40.0 if k == "biz" and any(bp in e for e in cross) else 8.0 if k == "biz" and bp in pointed else 0.0)   # 業務の間の矢印の長さ

    def heights(w: dict, tight: bool) -> list[float]:
        return [max(tall(k, bp, w[k], tight) for k in keys) for bp in bps]

    def least() -> dict:
        """列ごとの、名前が語の途中で折れない一番狭い幅。"""
        low = {}
        for c in cols:
            k = c["key"]
            named = [n for b in bps for x in cells[b].get(k, []) if x["shape"] in ("biz", "screen", "func", "data", "report") for n in x["names"]]
            need = max([_o_w(n) for n in named] + [_o_w(c["name"]) - 6.0, 0.0]) + 5.0 if k in O_SYS else 0.0
            if c["sub"]:   # 見出しの担当の名前は折らない（見出しが高くなると、段の高さが減る）
                need = _o_w(c["sub"]) - 2.0
            texts = [x for b in bps for q in cells[b].get(k, []) for x in [*q["names"], q.get("head", "") + ":"]]
            word = max((_o_w(x) for q in texts for x in _O_WORD.findall(q)), default=0.0) + 4.0   # いちばん長い語が、途中で折れない幅
            low[k] = max(O_MIN, min(need, 150.0), min(word, 66.0)) + sum(side[k])
        return low

    def widths(tight: bool) -> dict:
        """列の幅。どの段もいちばん低くした所から始め、幅が max_w に入るまで、1pt 高くするごとに幅がいちばん減る段（か 2 つの段）を高くする。"""
        low = least()
        if sum(low.values()) > max_w:   # 列が多い案件: 名前を折ってでも、字の大きさは変えない
            rate = (max_w - 30.0 * len(keys)) / (sum(low.values()) - 30.0 * len(keys))
            return {k: 30.0 + (v - 30.0) * rate for k, v in low.items()}

        tab: dict = {}   # 列と段ごとの (高さ, その高さに入るいちばん狭い幅)。低い順
        for k in keys:
            for bp in bps:
                opts = [(tall(k, bp, low[k], tight), low[k])]

                def split(a: float, ha: float, b: float, hb: float, k=k, bp=bp, opts=opts) -> None:   # 高さの変わる幅だけを、二分して探す
                    if ha - hb < 0.1:
                        return
                    if b - a <= 0.6:
                        opts.insert(0, (hb, b))
                        return
                    c = (a + b) / 2
                    hc = tall(k, bp, c, tight)
                    split(a, ha, c, hc)
                    split(c, hc, b, hb)
                wide = low[k] + 160.0
                split(low[k], opts[0][0], wide, tall(k, bp, wide, tight))
                tab[k, bp] = opts
        steps = {bp: sorted({max(h, max(tab[k, bp][0][0] for k in keys)) for q in keys for h, _ in tab[q, bp]}) for bp in bps}

        def need_w(goal: dict) -> dict:
            return {k: max(next(v for h, v in reversed(tab[k, bp]) if h <= goal[bp] + 0.1) for bp in bps) for k in keys}

        goal = {bp: steps[bp][0] for bp in bps}
        if frame:
            w = need_w(_goal_of_many(keys, bps, steps, tab, goal, max_w))
            even = max_w / sum(w.values())
            return {k: v * even for k, v in w.items()}
        w = need_w(goal)
        while sum(w.values()) > max_w:
            ups = [(bp, h) for bp in bps for h in steps[bp] if h > goal[bp] + 0.1]
            moves = [{bp: h} for bp, h in ups] + [{a: x, b: y} for a, x in ups for b, y in ups if a < b]
            best = max(moves, key=lambda mv: (sum(w.values()) - sum(need_w({**goal, **mv}).values())) / sum(h - goal[bp] for bp, h in mv.items()))
            goal.update(best)
            w = need_w(goal)
        while True:   # 余った幅で、1 つを高くしてでも合計が低くなる組み合わせに替える
            tries = [{**goal, a: x, b: y} for a in bps for x in steps[a] for b in bps if b != a for y in steps[b] if x - goal[a] + y - goal[b] < -0.1]
            better = next((g for g in sorted(tries, key=lambda g: sum(g.values())) if sum(need_w(g).values()) <= max_w), None)
            if not better:
                break
            goal = better
        w = need_w(goal)
        hs = heights(w, tight)
        even = max_w / sum(w.values())
        grown = {k: v * even for k, v in w.items()}
        return grown if sum(heights(grown, tight)) <= sum(hs) + 0.1 else {**w, keys[-1]: w[keys[-1]] + max_w - sum(w.values())}

    def heads(w: dict) -> tuple[list[tuple], float]:
        got = [(c, _wrap(c["name"], w[c["key"]] - 2, O_PT) + (_wrap(c["sub"], w[c["key"]] - 2, O_PT) if c["sub"] else [])) for c in cols]
        return got, max(2 * (O_LH + 2.0), max(len(ls) for _, ls in got) * O_LH + 4.0)

    if frame and "w" not in frame:   # 枚を分ける前に、全部の業務で列の幅だけを決める
        ws = {t: widths(t) for t in (False, True)}
        return {"least": sum(least().values()), "w": ws, "slim": min(w[k] - sum(side[k]) for w in ws.values() for k in keys)}
    for tight in ((frame["tight"],) if frame else (False, True)):
        w = frame["w"] if frame else widths(tight)
        hs = heights(w, tight)
        head, head_h = heads(w)
        if max_h is None or O_LEG + head_h + sum(hs) <= max_h:
            break
    extra = 8.0 if max_h is None else max(0.0, min(O_ROOM, (max_h - O_LEG - head_h - sum(hs)) / len(hs)))
    xs = [0.0]
    for k in keys:
        xs.append(xs[-1] + w[k])
    x0 = dict(zip(keys, xs))
    ys = [O_LEG + head_h]
    for h in hs:
        ys.append(ys[-1] + h + extra)
    right = xs[-1]
    shapes: dict[str, dict] = {}
    lines: list[dict] = []

    def put(b: dict, ls: list[str], x: float, y: float, bw: float, h: float) -> dict:
        s = {"id": b["id"], "shape": b["shape"], "x": x, "y": y, "w": bw, "h": h, "lines": ls, "pt": O_PT, "lh": O_LH, "plain": True}
        shapes[s["id"]] = s
        return s

    def line(a: dict, b: dict, fs: str, ts: str, kind: str, pts: list, way: str = "out") -> None:
        pts = [p for i, p in enumerate(pts) if i == 0 or math.dist(p, pts[i - 1]) > 0.05]
        lines.append({**_line(a["id"], b["id"], fs, ts, kind, way=way), "pts": pts})

    for bp, top, bottom in zip(bps, ys, ys[1:]):
        down = max(lanes(k, bp)[1] for k in keys)
        row: dict[str, list[dict]] = {}
        for k in keys:
            boxes = stack(k, bp, w[k], tight)
            above, below = lanes(k, bp)
            mid = (top + bottom) / 2   # 段の真ん中にそろえ、線の道に掛かる箱だけずらす
            tall_ = sum(h for _, _, h in boxes) + O_STACK * max(len(boxes) - 1, 0)
            center = min(max(mid, top + above + tall_ / 2), bottom - below - tall_ / 2)
            y = center - tall_ / 2
            for b, ls, h in boxes:
                s = put(b, ls, x0[k] + side[k][0], y, w[k] - sum(side[k]), h)
                row.setdefault(k, []).append({**b, **s})
                y += h + O_STACK
        fn = (row.get("func") or [None])[0]
        scr = (row.get("screen") or [None])[0]
        if scr:
            sy = scr["y"] + (scr["h"] - 6.0) / 2
            jx = x0["screen"] - O_IN / 2   # 作業の線が集まって画面へ入る縦の線
            people = [k for k in keys[1:keys.index("screen")] if k in row]
            for k in people:
                for i, b in enumerate(row[k]):
                    if not b["uses"]:
                        continue
                    by, br, bus = b["y"] + b["h"] / 2, b["x"] + b["w"], bottom - down / 2
                    if k == people[-1]:
                        line(b, scr, "right", "left", "work", [(br, by), (jx, by), (jx, sy), (scr["x"], sy)] if abs(by - sy) > 0.5 else [(br, sy), (scr["x"], sy)])
                    elif i == len(row[k]) - 1:
                        bx = b["x"] + b["w"] / 2
                        line(b, scr, "bottom", "left", "work", [(bx, b["y"] + b["h"]), (bx, bus), (jx, bus), (jx, sy), (scr["x"], sy)])
                    else:   # 下に別の箱がある: 箱の右の空きを下りる
                        line(b, scr, "right", "left", "work", [(br, by), (br + O_IN / 2, by), (br + O_IN / 2, bus), (jx, bus), (jx, sy), (scr["x"], sy)])
            if fn:
                line(scr, fn, "right", "left", "info", [(scr["x"] + scr["w"], sy), (fn["x"], sy)])
        if fn:
            fr, turn = fn["x"] + fn["w"], x0["data"] + 0.0
            for i, b in enumerate(row.get("data", [])):
                by = b["y"] + b["h"] / 2
                fy = min(max(by, fn["y"] + 5.0 + 3.0 * i), fn["y"] + fn["h"] - 5.0 + 3.0 * (i - 1 if len(row["data"]) > 1 else 0))
                line(fn, b, "right", "left", "info", [(fr, fy), (turn, fy), (turn, by), (b["x"], by)] if abs(fy - by) > 0.5 else [(fr, by), (b["x"], by)])
            ext = row.get("ext", [])
            for i, b in enumerate(ext):   # 上の箱ほど外側の道（線どうしが交わらない）
                k_, by = len(ext) - 1 - i, b["y"] + b["h"] / 2
                fx, ly, ex = fr - 12.0 - 12.0 * k_, top + 2.5 + 3.5 * i, x0["ext"] + 3.5 + 3.5 * k_
                pts = [(fx, fn["y"]), (fx, ly), (ex, ly), (ex, by), (b["x"], by)]
                if b["way"] == "in":
                    line(b, fn, "left", "top", "info", pts[::-1])
                else:
                    line(fn, b, "top", "left", "info", pts, b["way"])
    mid_x = lambda s: s["x"] + s["w"] / 2   # noqa: E731
    unit = {b: i for i, u in enumerate(_units(m)) for b in u} if frame else {}   # 分けた枚は、左の道をまとまりごとに数える（上下に離れていて重ならない）
    down_used, up_used = {a for a, b, _ in m["edges"] if at.get(b, -9) == at.get(a, -7) + 1}, {b for a, b, _ in m["edges"] if at.get(b, -9) == at.get(a, -7) + 1}
    for a, b, _ in m["edges"]:
        if a in at and b in at:
            sa, sb = shapes[f"biz-{a}"], shapes[f"biz-{b}"]
            if (a, b) not in far:
                line(sa, sb, "bottom", "top", "work", [(mid_x(sa), sa["y"] + sa["h"]), (mid_x(sb), sb["y"])])
            else:   # 隣でない業務へは、左の道を通す
                lx = 5.0 * ([e for e in far if unit.get(e[0]) == unit.get(a)].index((a, b)) + 1) - 0.5
                ay, by = sa["y"] + sa["h"] / 2, sb["y"] + sb["h"] / 2
                line(sa, sb, "left", "left", "work", [(sa["x"], ay), (lx, ay), (lx, by), (sb["x"], by)])
    for a, b in cross:   # 別の枚へ続く業務は、同じ字の丸でつなぐ
        here, out = (a, True) if a in at else (b, False)
        s = shapes[f"biz-{here}"]
        mark = letters.get(b, "A")   # 入るかを試す間は、字がまだ決まっていない
        cid = f"{'to' if out else 'from'}-{mark}"
        if cid in shapes and not out:
            continue
        edge, far_ = s["w"] / 2 - 9.0, s["w"] / 2 - 7.0
        spots = [edge, -edge] if here in (down_used if out else up_used) else [0.0, far_, -far_]   # 隣の段への矢印がある箱は、真ん中を避ける
        k = sum(c["id"].startswith("to-") and c["id"].endswith(f"-{a}") for c in shapes.values() if c["shape"] == "conn") if out else 0
        cx = mid_x(s) + spots[min(k, len(spots) - 1)]   # 1 つの業務から別々の枚へ続くときは、丸を横にずらす
        c = put({"id": cid + (f"-{a}" if out else ""), "shape": "conn"}, [mark], cx - 7.0, s["y"] + s["h"] + 8.0 if out else s["y"] - 22.0, 14.0, 14.0)
        line(s, c, "bottom", "top", "work", [(cx, s["y"] + s["h"]), (cx, c["y"])]) if out else \
            line(c, s, "bottom", "top", "work", [(cx, c["y"] + 14.0), (cx, s["y"])])

    kinds = {s["shape"] for s in shapes.values()} | {"flow" if x["kind"] == "work" else x["kind"] for x in lines}
    legend = [(k, t) for k, t in O_LEGEND if k in kinds]
    sys_x = (x0["screen"], x0["data"] + w["data"])
    y0, half = O_LEG, head_h / 2
    cell = [{"x": x0[c["key"]], "y": y0 + (half if c["key"] in O_SYS else 0.0), "w": w[c["key"]], "h": half if c["key"] in O_SYS else head_h, "lines": ls} for c, ls in head]
    cell.insert(keys.index("screen"), {"x": sys_x[0], "y": y0, "w": sys_x[1] - sys_x[0], "h": half, "lines": [m["system"]]})
    border = [y for y, a, b in zip(ys[1:], bps, bps[1:]) if a in m["linked"] and b not in m["linked"]]
    return {"w": right, "h": ys[-1], "right": right, "title": [], "title_h": 0.0, "heads": [], "head_h": 0.0, "pt": O_PT, "lh": O_LH,
            "table": {"x": xs, "y": ys, "y0": y0, "heads": cell, "strong_x": list(sys_x), "strong_y": border},
            "shapes": list(shapes.values()), "lines": lines, "labels": [], "legend": legend, "legend_at": legend_right(legend, right, lead_w), "page": 1, "pages": 1,
            "entries": set(shapes), "lane_names": ["・".join(x for x in (c["name"], c["sub"]) if x) for c in cols] + [m["system"]]}


def legend_right(legend: list[tuple], right: float, lead_w: float) -> dict:
    """全体の図の凡例の置き場所: 図の右の端にそろえて 1 行。間は、上部の文（lead_w）の右に入る分だけ空ける。"""
    need = [18.0 + _o_w(t) for _, t in legend]
    gap = max(3.0, min(10.0, (right - lead_w - sum(need)) / max(len(need), 1)))
    x, items = right - sum(need) - gap * (len(need) - 1), []
    for n in need:
        items.append((x, (O_LEG - 14.0) / 2))
        x += n + gap
    return {"items": items}


def _goal_of_many(keys: list[str], bps: list[str], steps: dict, tab: dict, goal: dict, max_w: float) -> dict:
    """分けた枚の列の幅を決める段の高さ。業務が多くてもすぐ終わるように、1 段ずつか、1 つの列の幅を決めている段をまとめて高くする
    （_overview_page の widths は 2 段の組を全部試すので、業務が 20 を超えると終わらない）。"""
    fit_w = {(k, bp, h): next(v for x, v in reversed(tab[k, bp]) if x <= h + 0.1) for k in keys for bp in bps for h in steps[bp]}
    total = lambda g: sum(max(fit_w[k, bp, g[bp]] for bp in bps) for k in keys)   # noqa: E731
    goal, now = dict(goal), total(goal)
    while now > max_w:
        moves = [{bp: h} for bp in bps for h in [next((x for x in steps[bp] if x > goal[bp] + 0.1), None)] if h]
        for k in keys:   # この列の幅を決めている段を、どれも幅が減る所まで高くする
            most = max(fit_w[k, bp, goal[bp]] for bp in bps)
            wide = [bp for bp in bps if fit_w[k, bp, goal[bp]] > most - 0.1]
            up = {bp: next((x for x in steps[bp] if x > goal[bp] + 0.1 and fit_w[k, bp, x] < most - 0.1), None) for bp in wide}
            if all(up.values()):
                moves.append(up)
        if not moves:
            break
        goal.update(max(moves, key=lambda mv: (now - total({**goal, **mv})) / sum(h - goal[bp] for bp, h in mv.items())))
        now = total(goal)
    for bp in bps:   # 余った幅で、高くしすぎた段を戻す
        goal[bp] = next((h for h in steps[bp] if h < goal[bp] - 0.1 and total({**goal, bp: h}) <= max_w), goal[bp])
    return goal


def _units(m: dict) -> list[list[str]]:
    """枚を分ける単位: つながる業務のまとまり。随時の業務は 1 つずつ。並びは、まとまりの最初の業務の順。"""
    bps = [b for b, _ in m["bands"]]
    group = {b: [b] for b in bps}
    for a, b in [(a, b) for a, b, _ in m["edges"]] + [(_bp_of(b), b) for b in bps]:   # 続きの段は、もとの業務と同じまとまり
        if group[a] is not group[b]:
            both = group[a] + group[b]
            for x in both:
                group[x] = both
    out: list[list[str]] = []
    for b in bps:
        if not any(b in u for u in out):
            out.append(sorted(group[b], key=bps.index))
    return out


def _floor(cells: dict, bps: list[str], max_w: float) -> float:
    """列をどんな幅にしても、図がこれより低くはならない高さ。1 枚に入らないことが、列の幅を決める前に分かる。"""
    tall = lambda boxes: sum(len(_o_lines(b, max_w, True)) * O_LH + _O_EXTRA[b["shape"]] for b in boxes) + O_STACK * (len(boxes) - 1) + 4.0   # noqa: E731
    return O_LEG + 2 * (O_LH + 2.0) + sum(max(tall(boxes) for boxes in cells[bp].values()) for bp in bps)


def _merge_minor(cols: list[dict], cells: dict, more: int = 0) -> tuple[list[dict], dict]:
    """1 つの業務にだけ出る社内の部署を「そのほかの部署」の 1 列にまとめる。部署の名前（列の見出しにあった担当の名前も）は箱の頭に書く。
    more: それでも列が多すぎるときに、出る業務の数が少ない順に、あといくつの部署をまとめるか。"""
    times = {c["key"]: sum(c["key"] in row for row in cells.values()) for c in cols if c["key"] not in ("biz", "社外", "ext", *O_SYS)}
    once = [k for k, n in times.items() if n == 1]
    keys = (once if len(once) > 1 or more else []) + sorted((k for k in times if k not in once), key=times.get)[:more]
    minor = {c["key"]: c for c in cols if c["key"] in keys}
    if len(minor) < 2:
        return cols, cells

    def head(c: dict, b: dict) -> str:
        who = b["head"] or ("" if "・" in c["sub"] else c["sub"])
        return who if c["name"] in who else f"{c['name']}の{who}" if who else c["name"]
    out = {}
    for bp, row in cells.items():
        out[bp] = {k: v for k, v in row.items() if k not in minor}
        got = [{**b, "head": head(c, b)} for k, c in minor.items() for b in row.get(k, [])]
        if got:
            out[bp][O_MINOR] = sorted(got, key=lambda b: b.get("uses", False))   # 画面を使わない作業を上に
    left = [c for c in cols if c["key"] not in minor]
    left.insert(next(i for i, c in enumerate(left) if c["key"] == "screen"), {"key": O_MINOR, "name": "そのほかの部署", "sub": ""})
    return left, out


O_MORE = "（続き）"   # 1 枚に入らない業務を次の枚に続けるときに、業務の名前に足す文字


def _bp_of(part: str) -> str:
    """続きの段の ID（BP-05~2）から、もとの業務の ID。"""
    return part.partition("~")[0]


def _pieces(row: dict, fits) -> list[dict]:
    """1 枚に入らない業務の段を、入る高さの段に分ける。担当の箱は上から順に分けて 1 度だけ置き、システムの側の箱は、どの段にも同じ物を置く
    （それだけで 1 枚に入らない箱は、中の名前を分ける）。fits(段の中身): 1 枚に入るか。"""
    def beside(k: str) -> dict:   # ほかの列を、線の通り道だけが残る大きさにしたもの
        return {q: [{**b, "names": b["names"][:1]} for b in (v if q == "ext" else [next((x for x in v if x.get("uses")), v[0])])] for q, v in row.items() if q != k}

    def chunks(k: str) -> list[list[dict]]:
        rest = beside(k)
        ok = lambda boxes: fits({**rest, k: boxes})   # noqa: E731
        out: list[list[dict]] = [[]]
        for b in row[k]:
            if ok([*out[-1], b]):
                out[-1].append(b)
                continue
            names = list(b["names"])
            while names:
                n = next((n for n in range(len(names), 1, -1) if ok([{**b, "names": names[:n]}])), 1)
                out.append([{**b, "names": names[:n]}])
                names = names[n:]
        return [c for c in out if c]
    parts = {k: chunks(k) for k in row if k != "biz"}
    many = max(map(len, parts.values()), default=1)
    got = []
    for i in range(many):
        here = {k: v[min(i, len(v) - 1)] for k, v in parts.items() if i < len(v) or k in (*O_SYS, "ext")}
        got.append({"biz": [{**b, "names": [n + (O_MORE if i else "") for n in b["names"]]} for b in row["biz"]], **here})
    return got


def _continued(m: dict, cells: dict, tall: dict[str, list[dict]]) -> tuple[dict, dict]:
    """tall（業務の ID → 分けた段）を、続きの段として並びに入れたデータ。前の業務からの線は最初の段へ、次の業務への線は最後の段から出す。"""
    ids = {b: [b, *(f"{b}~{i}" for i in range(2, len(tall.get(b, [0])) + 1))] for b, _ in m["bands"]}
    out = dict(cells)
    for b, rows in tall.items():
        for i, row in zip(ids[b], rows):
            out[i] = {**row, "biz": [{**row["biz"][0], "id": f"biz-{i}"}]}
    return {**m, "bands": [(i, name + (O_MORE if i != b else "")) for b, name in m["bands"] for i in ids[b]],
            "edges": [(ids[a][-1], ids[b][0], x) for a, b, x in m["edges"]], "linked": {i for b in m["linked"] for i in ids[b]}}, out


def _layout_overview(m: dict, max_h: float | None, max_w: float, lead_w: float = 0.0) -> list[dict]:
    """全体の図は、7 業務ほどまで 1 枚。入らない案件は字を縮めずに、つながる業務のまとまりごとに分ける。どの枚も同じ列・同じ並び・同じ幅。
    1 つのまとまりが 1 枚に入らないときだけ、途中で分けて続きの印でつなぐ。列が図の幅に並ばないときは、1 つの業務だけの部署を 1 列にまとめる
    （それでも箱の幅が下限を割るときは、出る業務の少ない部署から順に加える。1 枚に収まる案件も、箱の幅が下限を割るときだけは同じ）。1 つの業務だけで 1 枚に入らないときは、次の枚に続ける。"""
    cols, cells = _o_cells(m)
    bps = [b for b, _ in m["bands"]]
    memo: dict = {}
    if max_h is None or _floor(cells, bps, max_w) <= max_h + FIT:
        one = _overview_page(m, cols, cells, bps, max_w, max_h, lead_w, None, memo)
        if max_h is None or one["h"] <= max_h + FIT and min(s["w"] for s in one["shapes"] if s["shape"] != "conn") >= O_MIN - 0.1:
            return [one]
    at = {b: i for i, b in enumerate(b for u in _units(m) for b in u)}
    base = {"bps": list(at), "far": max(sum(a in u and at[b] != at[a] + 1 for a, b, _ in m["edges"]) for u in _units(m))}
    wide = (cols, cells)
    shape = lambda: _overview_page(m, cols, cells, list(at), max_w, max_h, lead_w, None, {}, base)   # noqa: E731
    made = shape()
    if made["least"] > max_w:
        cols, cells = _merge_minor(*wide)
        made = shape()
    more = 0
    while made["slim"] < O_MIN and more < len(wide[0]):
        more += 1
        cols, cells = _merge_minor(*wide, more)
        made = shape()

    def plan(tight: bool) -> dict:
        """この幅で、1 枚に入らない業務を分けた後のデータと、枚を作る関数。"""
        frame = {**base, "w": made["w"][tight], "tight": tight}
        alone = lambda b, row: _overview_page(m, cols, {**cells, b: row}, [b], max_w, max_h, lead_w, None, {}, frame)["h"] <= max_h + FIT   # noqa: E731
        tall = {b: _pieces(cells[b], lambda row, b=b: alone(b, row)) for b in at if not alone(b, cells[b])}
        m2, cells2 = _continued(m, cells, tall) if tall else (m, cells)
        kept: dict = {}
        cause = {b: [(c["name"], len(cells[b][c["key"]])) for c in cols if c["key"] in cells[b] and len({tuple(x["names"]) for row in rows for x in row.get(c["key"], [])}) > 0
                     and c["key"] != "biz" and not alone(b, {"biz": cells[b]["biz"], c["key"]: cells[b][c["key"]]})] for b, rows in tall.items()}
        return {"m": m2, "units": _units(m2), "cause": cause, "make": lambda part, page_of=None: _overview_page(m2, cols, cells2, part, max_w, max_h, lead_w, page_of, kept, frame)}

    def pack(p: dict, mix: bool) -> list[list[str]]:
        """まとまりを順に枚へ入れる。mix: 続く業務の下に、随時の業務を入れてよいか。"""
        fits, linked = lambda part: p["make"](part)["h"] <= max_h + FIT, p["m"]["linked"]   # noqa: E731
        parts: list[list[str]] = []
        for u in p["units"]:
            if parts and (mix or (parts[-1][-1] in linked) == (u[0] in linked)) and fits(parts[-1] + u):
                parts[-1] = parts[-1] + u
                continue
            rest = u
            while rest:
                n = next((n for n in range(len(rest), 1, -1) if fits(rest[:n])), 1)
                parts.append(rest[:n])
                rest = rest[n:]
        return parts
    # 枚の数が少ない分け方。同じなら、画面の名前を 1 行に 1 つずつ書く形、続く業務と随時の業務を分ける形を先に採る
    p, parts = min(((x, pack(x, mix)) for x in map(plan, (False, True)) for mix in (False, True)), key=lambda x: len(x[1]))
    page_of = {b: i for i, part in enumerate(parts) for b in part}
    unit_of = {b: i for i, u in enumerate(p["units"]) for b in u}
    name, linked = dict(p["m"]["bands"]), p["m"]["linked"]
    pages = [p["make"](part, page_of) for part in parts]
    for i, (page, part) in enumerate(zip(pages, parts)):
        ends = lambda way, part=part, i=i: any(unit_of[b] == unit_of[part[0 if way < 0 else -1]] and (k - i) * way > 0 for b, k in page_of.items())   # noqa: E731
        page.update(page=i + 1, pages=len(pages), bps=part, cause=p["cause"],
                    say={"flow": [name[b] for b in part if b in linked], "free": [name[b] for b in part if b not in linked],
                         "flows": _flows(p["m"], part), "before": ends(-1), "after": ends(1)})
    return pages


O_TITLE_MAX = 21.0   # 分けた枚の題に入れる業務の名前の長さの上限（全角の字の数。越えると題が 2 行になる）


def _flows(m: dict, part: list[str]) -> int:
    """この枚で実際につながる業務のまとまりの数（続く業務だけ）。並びが流れの順でなければ、1 つの流れが枚の中で切れる。"""
    group = {b: frozenset([b]) for b in part if b in m["linked"]}
    same = [(a, b) for a in group for b in group if a != b and _bp_of(a) == _bp_of(b)]   # 同じ業務の続きの段
    for a, b in [(a, b) for a, b, _ in m["edges"]] + same:
        if a in group and b in group and group[a] is not group[b]:
            both = group[a] | group[b]
            group.update(dict.fromkeys(both, both))
    return len(set(group.values()))


def page_words(m: dict, page: dict) -> tuple[str, str]:
    """分けた枚の、題に入れる業務の名前と、上部の文（この枚の段が何か）。続きの枚は、1 段目のまとまりが前の枚から、最後のまとまりが次の枚へ続く。"""
    flow, free, flows, before, after = (page["say"][k] for k in ("flow", "free", "flows", "before", "after"))
    mine = flow + free
    many = f"{mine[0]}など {len(mine)} 業務"
    span = many if flows > 1 else f"{flow[0]}〜{flow[-1]}" if len(flow) > 1 else mine[0]
    title = (many if flows > 1 else f"{span}と随時の業務") if flow and free else span if flow or len(free) == 1 else many
    if len(mine) > 1 and _o_w(title) > O_TITLE_MAX * O_PT:
        title = many
    way = "前の枚から次の枚へ続く" if before and after else "前の枚の続き" if before else "次の枚へ続く" if after else ""
    if flows > 1:
        say = f"{flows} つの流れ" + (("（1 つ目は続き）" if free else "（1 つ目は前の枚の続き）") if before else "")
    elif flow:
        say = "前の枚の続き" if before and not after else f"{way}流れ" if way else "続く流れ" if free else "1 つの続く流れ"
    if flow and free:
        return title, f"上の {len(flow)} 段は{' ' if flows > 1 else ''}{say}、下の {len(free)} 段は随時" + ("。" if before else "行う業務。")
    if flow:
        return title, f"この枚の {len(mine)} 段は、{say}。"
    if len(free) == 1 and way:   # 1 つの業務だけで、続きの枚に分けた
        return title, f"この枚の 1 段は、{way}{'の' if way.endswith('続き') else ''}業務。"
    return title, f"この枚の {len(mine)} 段は、随時行う業務{'（1 段目は前の枚の続き）' if before else ''}。"


def overview_lead(m: dict, short: bool = False) -> str:
    """スライドの上部の要点の文: 続く業務と随時の業務の段の数。short は、凡例が右に入らないときの短い文。"""
    names = [(b, n) for b, n in m["bands"]]
    linked = [n for b, n in names if b in m["linked"]]
    rest = len(names) - len(linked)
    if not linked:
        return "1 段が 1 つの業務で、それぞれのきっかけで行う。"
    flow = "続く流れ" if short else f"{linked[0]}から{linked[-1]}まで続く流れ"
    return f"上の {len(linked)} 段は{flow}、下の {rest} 段は随時行う業務。" if rest else f"{'業務は上から下へ続く' if short else flow + 'である'}。"


def overview_problems(data: dict, max_h: float = OVERVIEW_H) -> list[str]:
    """全体の図が業務全体を表していない所: 業務が抜ける・1 つの業務の段が 1 枚に入らない（字は縮めない）。"""
    m = overview_model(data, Refs(data, "req"))
    if not m:
        return []
    pages = layout(m, max_h)
    out = []
    drawn = {s["id"] for p in pages for s in p["shapes"] if s["shape"] == "biz"}
    procs = _items(data, "business-requirements", "processes")
    lack = [_s(p.get("name")) or _s(p.get("id")) for p in procs if p.get("on_overview") is not False and f"biz-{_s(p.get('id'))}" not in drawn]
    if lack:
        out.append("図に無い業務: " + "・".join(lack))
    name = dict(m["bands"])
    big = [name[b] + (f"（{'・'.join(f'「{c}」の列に箱が {n} 個' if n > 1 else f'「{c}」の列の箱の名前が多い' for c, n in why)}）" if why else "")
           for b, why in (pages[0].get("cause") or {}).items()]
    if big:
        out.append(f"1 枚に入らない業務: {'・'.join(big)}。次の枚に続けて描いた（図の高さの上限は {max_h:.0f}pt・字は {O_PT:.0f}pt）。1 枚に収めるなら、業務を分けるか、その列の部署や機能をまとめる")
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
    rows = [_s(x.get("step")) for x in _items(data, "system-flows")]
    out += [("SF3", f"{sid}: 同じ手順が {rows.count(sid)} 行ある（最後の行だけが図と表に出る。1 行の actions にまとめる）") for sid in _uniq(rows) if rows.count(sid) > 1]
    missing, lost, written, in_flow = [], [], set(), set()
    for sid, st in steps.items():
        in_flow.update(DG._ids_in(st.get("fn")))
        actions = refs.actions.get(sid) or []
        if not actions:
            if DG._ids_in(st.get("fn")) or _s(st.get("means")).lower() == "screen":
                missing.append(sid)
            continue
        done = {f for a in actions for f in DG._ids_in(a.get("fn")) or DG._ids_in((refs.triggers.get(_s(a.get("batch") or a.get("interface"))) or {}).get("fn"))}
        lost += [f"{sid} の {f}" for f in DG._ids_in(st.get("fn")) if f not in done]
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
    if lost:   # 操作のある手順は、図も表も操作の機能だけを出す
        out.append(("SF2", f"手順の機能が、その手順のどの操作にも出ない {len(lost)} 件（{'・'.join(lost[:8])}{'、ほか' if len(lost) > 8 else ''}）"))
    pairs = {(_s(c.get("fn")), refs.entity_name(c.get("entity"))) for c in _items(data, "crud") if set(_s(c.get("ops")).upper()) & set("CUD")}
    gap = sorted(p for p in pairs - written if p[0] in in_flow)
    if gap and refs.actions:
        shown = "・".join(f"{f} → {n}" for f, n in gap[:8]) + ("、ほか" if len(gap) > 8 else "")
        out.append(("SF2", f"CRUD で作る・直す・消すのに、どの手順の操作にも出ない組 {len(gap)} 件（{shown}）"))
    short = [(f, n, c) for f, n, c in op_gaps(refs) if (f, n) in written]
    if short:   # 図は処理の段の op を出すので、足りない字は図からも落ちる
        shown = "、".join(f"{f} → {n} の {'・'.join(c)}" for f, n, c in short[:8]) + ("、ほか" if len(short) > 8 else "")
        out.append(("SF2", f"CRUD にある C・U・D が処理の段の op に無い組 {len(short)} 件（{shown}）。1 つの段で作りも直しもするときは、段を C と U に分けて書く"))
    return out


def op_gaps(refs: Refs) -> list[tuple[str, str, str]]:
    """CRUD にあって、処理の段（backend.steps の op）に無い字。（機能、エンティティ、足りない字）。段がそのエンティティにまったく書かない組は入れない。"""
    return [(f, n, lack) for f, row in sorted(refs.crud.items()) for n, ops in sorted(row.items())
            if (have := refs.writes.get(f, {}).get(n)) and (lack := "".join(c for c in ops if c not in have))]


def layout(m: dict, max_h: float | None = None, max_w: float = MAX_W, lead_w: float = 0.0, draw: bool = True) -> list[dict]:
    """図の中身を座標（pt）にする。返す: 頁の並び。頁 = {w, h, title, heads, shapes, lines, labels, legend, …}。
    draw=False は、線を引かずに頁の高さだけを決める（基本設計の図だけ）。"""
    m = {**m, "nodes": [dict(n) for n in m["nodes"]]}
    if m["bands"]:
        return _layout_overview(m, max_h, max_w, lead_w)
    rowlist = rows(m)
    data_w = (TABLE_W if any("shown_data" in n for n in m["nodes"]) else DATA_W) if any(n["data"] for n in m["nodes"]) else 0.0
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
        at_edge0 = {sa for sa in count if shapes[sa]["x"] < 10}
        at_edge = {sa for sa in at_edge0
                   if not any(x["from"] == sa and abs(mid(x["to"]) - mid(sa)) <= 4 for x in lines)}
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
                elif sa in at_edge0 and side == "left" and shapes[cid]["y"] < bottom - 20:   # 左の頂点の外に線の通り道が無い。下の頂点から出し、すぐ下で左へ折る
                    lines[-1].update(from_side="bottom", drop=shapes[sa]["y"] + shapes[sa]["h"] + SPLIT)
        for letter, x_ in _spread({k: mid(v[0]) for k, v in ins.items()}, 24.0, right).items():
            cid = f"from-{letter}"
            shapes[cid] = {"id": cid, "shape": "conn", "x": x_ - 8, "y": TITLE_H + HEAD_H + 6, "w": 16.0, "h": 16.0, "lines": [letter]}
            lines.append(_line(cid, ins[letter][0], "bottom", "top", ins[letter][1]))
        _fan_out(shapes, lines)
        page = _page(m, shapes, lines, _heads(m, keys, lx, lw), right, bottom, p, len(pages), draw)
        entered = {b for _, b, _ in m["edges"]}
        page["entries"] = {s["id"] for s in page["shapes"] if str(s["id"]).startswith("from-") or "-ext-" in str(s["id"])
                           or (s.get("node") and s["node"] not in entered and s["id"] == _anchor(by[s["node"]], shapes, False))}
        out.append(page)
    return out


def sheet_rows(h: float) -> int:
    """高さ h の図の頁が、Excel のシートで使う行の数。"""
    return math.ceil((h + SHEET_GAP) / ROW_PT)


def sheet_pages(m: dict, lead: float) -> list[dict]:
    """基本設計のシートに置く頁。どの頁も A3 横の 1 頁（SHEET_H）に収め、1 頁目は図の上の説明の行（lead）の分だけ低くする。"""
    best: tuple = ()
    for h in range(int(SHEET_H) - 40, 280, -10):   # 頁の数が少ない高い方から。線の道は時間がかかるので、高さを決めてから 1 回だけ引く
        pages = layout(m, float(h), SHEET_W, draw=False)
        over = sum(sheet_rows(p["h"]) * ROW_PT + (0 if i else lead) > SHEET_H for i, p in enumerate(pages))
        if not best or (over, len(pages)) < best[0]:   # 1 段だけで紙を超える業務は、はみ出す頁がいちばん少ない割り方にする
            best = (over, len(pages)), float(h)
        if not over:
            break
    return layout(m, best[1], SHEET_W)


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
        cell["read"] = "・".join(n.get("read") or []) or ("未記載" if "read" in n["miss"] else "該当なし")
        out.append({"bp": names.get(n["bp"], n["bp"]), "no": n["no"] or "", "who": who, "step": step, **cell,
                    "ext": "・".join(_uniq(ext)) or "該当なし"})
    return out


def missing_note(rows_: list[dict]) -> str:
    """表の「未記載」の件数（0 なら空）。図と表の注に出す。"""
    n = [(t, sum(r.get(k) == "未記載" for r in rows_)) for k, t in (("screen", "画面・帳票"), ("func", "機能"), ("data", "データ"))]
    got = "・".join(f"{t} {c} 件" for t, c in n if c)
    return f"資料に書いていない欄は「未記載」（{got}）。もともと無い欄は「該当なし」" if got else ""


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


def _screen_parts(x: float, y: float, w: float, h: float, plain: bool = False) -> tuple[tuple, list[tuple]]:
    """画面の形: (画面の枠, [支え, 台])。図の箱と凡例の小さい形で同じ作りにする（HTML・スライド・Excel が使う）。"""
    stand, neck, base = ((6.0, 12.0, 28.0) if plain else (9.0, 12.0, 36.0)) if h > 14 else (4.0, 6.0, 14.0)
    return (x, y, w, h - stand), [(x + w / 2 - neck / 2, y + h - stand, neck, stand * 5 / 9),
                                  (x + w / 2 - base / 2, y + h - stand * 4 / 9, base, stand / 3)]


# ---------------------------------------------------------------- HTML（SVG）
def _data_model(data: dict, of: str | None):
    refs = Refs(data, "req")
    if of:
        return detail_model(data, refs, of)
    return overview_model(data, refs)


def _svg_text(f, x, y, lines, *, size=PT, weight=400, fill=None, anchor="middle", bold=0, lh=LH):
    for i, t in enumerate(lines):
        f.add(f'<text x="{x:.1f}" y="{y + i * lh:.1f}" font-size="{size}" font-weight="{700 if i < bold else weight}" text-anchor="{anchor}" '
              f'fill="{fill or DG.T}">{DG.esc(DG.reader(t))}</text>')


def _svg_shape(f, s: dict) -> None:
    x, y, w, h, k = s["x"], s["y"], s["w"], s["h"], s["shape"]
    cx, cy = x + w / 2, y + h / 2
    n = len(s["lines"])
    pt, LH, plain = s.get("pt", PT), s.get("lh", globals()["LH"]), s.get("plain")   # 全体の図は字が 9pt で、二重の線を使わない
    ty = cy - n * LH / 2 + LH - 3.5

    def rc(fill, stroke, rx, sw=1.2, dx=0.0):
        f.add(DG.rect(x + dx, y + dx, w - 2 * dx, h - 2 * dx, fill=fill, stroke=stroke, sw=sw, rx=rx))

    if k == "work":
        rc(DG.BG2, DG.T, 1)
    elif k == "biz":
        rc(DG.BG3, DG.T, 3, 1.6)
    elif k == "syswork":
        rc(DG.BG2, DG.T, 6 if plain else 9)
    elif k == "func":
        rc(DG.SYSF, DG.AC, 6 if plain else 9, 2.2 if plain else 1.2)
        if not plain:
            rc("none", DG.AC, 7, 1, 3)
    elif k == "ext":
        rc(DG.EXTF, DG.INFO, 6 if plain else 9, 2.2 if plain else 1.2)
        if not plain:
            rc("none", DG.INFO, 7, 1, 3)
    elif k == "screen":
        body, parts = _screen_parts(x, y, w, h, plain)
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
        e = 3.0 if plain else 6.0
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
        _svg_text(f, cx, ty, s["lines"], weight=600 if k in ("decision", "conn") or plain and k == "biz" else 500, bold=s.get("bold", 0), size=pt, lh=LH)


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
    if page.get("table"):
        _svg_table(f, page)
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
    if page.get("table"):
        for (k, t), (lx, yy) in zip(page["legend"], at["items"]):
            _legend_svg(f, k, lx, yy, 14.0, True)
            _svg_text(f, lx + 17, yy + 10, [t], size=O_PT, anchor="start")
        return
    bx, by, bw, bh = at["box"]
    f.add(DG.rect(bx, by, bw, bh, fill=DG.BG if not page.get("legend_at") else "none", stroke=DG.BD2, sw=1, rx=4))
    _svg_text(f, at["head"][0], at["head"][1] + 10, ["凡例"], weight=700, anchor="start")
    for (k, t), (lx, yy) in zip(page["legend"], at["items"]):
        if k != "crud":
            _legend_svg(f, k, lx, yy)
        _svg_text(f, lx + (0 if k == "crud" else 26), yy + 10, [t], size=PT, anchor="start")


def _svg_table(f, page: dict) -> None:
    """全体の図の表の罫線と列の見出し（作るシステムの左右と、続く業務・随時の業務の境は太い線）。"""
    t = page["table"]
    for c in t["heads"]:
        f.add(DG.rect(c["x"], c["y"], c["w"], c["h"], fill=DG.BG3, stroke=DG.AC, sw=0.8, rx=0))
        _svg_text(f, c["x"] + c["w"] / 2, c["y"] + c["h"] / 2 - len(c["lines"]) * O_LH / 2 + O_LH - 2.5, c["lines"], weight=700, size=O_PT, lh=O_LH)
    seg = lambda d, strong: f.add(f'<path d="{d}" fill="none" stroke="{DG.AC if strong else DG.BD2}" stroke-width="{1.8 if strong else 0.8}"/>')   # noqa: E731
    for y in t["y"][1:]:
        seg(f"M{t['x'][0]:.1f},{y:.1f} H{t['x'][-1]:.1f}", y in t["strong_y"])
    for x in t["x"]:
        seg(f"M{x:.1f},{t['y'][0]:.1f} V{t['y'][-1]:.1f}", x in t["strong_x"])


def _legend_svg(f, k: str, x: float, y: float, w: float = 22.0, plain: bool = False) -> None:
    if k in ("flow", "info"):
        f.arrow([(x, y + 7), (x + w, y + 7)], color=DG.T, marker="aT", dash="2 3" if k == "info" else False, sw=1.3)
    elif k == "mail":
        _mail_svg(f, x + 4, y)
    elif k == "start":
        _svg_shape(f, {"x": x + 5, "y": y + 1, "w": 12, "h": 12, "shape": "start", "lines": []})
    elif k == "end":
        _svg_shape(f, {"x": x + 4, "y": y, "w": 14, "h": 14, "shape": "end", "lines": []})
    else:
        _svg_shape(f, {"x": x + (1 if k == "conn" and plain else 0), "y": y + (1 if plain else 0), "w": 12 if k == "conn" and plain else w, "h": 12 if plain else 14, "shape": k, "lines": [], "plain": plain})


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
            label = (f"システム化業務フロー（業務の全体）。1 段が 1 つの業務で、横は " + "・".join(page["lane_names"][:-1])
                     + " を並べる。作業の流れは実線、情報の流れは点線。")
        notes = ["画面・機能・データは原本の機能の番号からたどった。全部の名前は下の表" if of
                 else f"1 段が 1 つの業務。{overview_lead(m)}画面を使わない作業には線を引いていない。字が小さいときは、図の右上の「拡大」のボタンで広げる",
                 *(n.replace("DOC-R01", DG.keep_ids("DOC-R01")) for n in m["notes"])]   # HTML は文書の番号を残してリンクにする
        if not of:
            notes.append("画面の操作と登録するデータは、業務ごとの基本設計書のシステム化業務フローで示す")
        out.append(f.wrap(round(page["w"]) + 1, page["h"] + 1.0, label, purpose=purpose if not i else None, detail=detail,
                          notes=notes if i == len(pages) - 1 else None,   # 分けた図の説明は最初と最後に 1 回ずつ
                          fig_id=f"fig-sysflow{'-' + of if of else ''}{f'-{i + 1}' if i else ''}", **({"min_w": 10_000, "max_w": page["w"] * 1.4} if page.get("table") else {"min_w": int(min(page["w"], 720))})))   # 全体の図は、狭い頁でも縮めない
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
    """スライドに 1 枚の図を描く。線には影（テーマの飾り）を付けない（表の罫線が二重に見える）。"""
    old = len(slide.shapes)
    _draw_pptx(S, slide, page, x0, y0, scale)
    for c in list(slide.shapes)[old:]:
        if c._element.tag.endswith("}cxnSp"):
            S._flat(c)


def _draw_pptx(S, slide, page: dict, x0: int, y0: int, scale: float = 1.0) -> None:
    """図の 1 段を PowerPoint の図形で描く。S は render_slides。線は #49 の引き直しの結果の点を通る。"""
    def X(v):
        return int(x0 + S.Pt(v) * scale)

    def Y(v):
        return int(y0 + S.Pt(v) * scale)

    def L(v):
        return int(S.Pt(v) * scale)

    plain = bool(page.get("table"))   # 全体の図: 二重の線を使わず、角の丸みをそろえる

    def rect_(x, y, w, h, text="", *, shape=S.MSO_SHAPE.RECTANGLE, name, fill=S.PAPER, line=S.AI, bold=False, line_w=1.0, dash=False,
              compound=None, pt=page.get("pt", PT), align=S.PP_ALIGN.CENTER, adj=None):
        if plain and bold:   # 折った 2 行目も太字にする
            text = [{"t": t, "bold": True} for t in text.split("\n")]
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


    def round_(w, h):
        return [min(0.5, 5.0 / min(w, h))] if plain else None

    def draw(k, x, y, w, h, text, name, part):
        """1 つの形。図の箱と凡例の形の両方がこれで描く（凡例と図の形が食い違わないように）。part は飾りの図形の名前の頭。"""
        if k in ("work", "syswork", "biz"):
            return rect_(x, y, w, h, text, name=name, shape=S.MSO_SHAPE.ROUNDED_RECTANGLE if k == "syswork" else S.MSO_SHAPE.RECTANGLE,
                         fill=S.AI_TINT if k == "biz" else S.PAPER, bold=k == "biz", line=S.INK if k == "biz" or plain else S.AI,
                         adj=round_(w, h) if k == "syswork" else None)
        if k in ("func", "ext"):
            return rect_(x, y, w, h, text, name=name, shape=S.MSO_SHAPE.ROUNDED_RECTANGLE, line=S.AI if k == "func" else S.MUTED,
                         fill=S.AI_TINT if k == "func" else S.PAPER, line_w=2.0 if plain else 3.0 if h > 20 else 2.5,
                         compound=None if plain else "dbl", adj=round_(w, h))
        if k == "screen":
            body, parts = _screen_parts(x, y, w, h, plain)
            sh = rect_(*body, text, name=name, fill=S.AI_TINT, line_w=2.0 if h > 20 else 1.5)
            for label, p in zip(("画面の支え", "画面の台"), parts):
                rect_(*p, name=f"{part}:{label}", fill=S.AI)
            return sh
        if k == "data":
            can = rect_(x, y, w, h, text, name=name, shape=S.MSO_SHAPE.CAN, line=S.INK if plain else S.AI)
            can.adjustments[0] = _lid(w, h, 6.0 if plain else 12.0)
            return can
        if k == "report":
            return rect_(x, y, w, h, text, name=name, shape=S.MSO_SHAPE.FLOWCHART_DOCUMENT, line_w=1.0 if plain else 1.5, line=S.INK if plain else S.AI)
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

    if plain:
        tb = page["table"]
        for c in tb["heads"]:
            rect_(c["x"], c["y"], c["w"], c["h"], "\n".join(c["lines"]), name=f"システム化業務フロー:{c['lines'][0]}", fill=S.AI_TINT, bold=True, line_w=0.75)
        for axis, p, strong in [("段", y, y in tb["strong_y"]) for y in tb["y"][1:]] + [("列", x, x in tb["strong_x"]) for x in tb["x"]]:
            a, b = ((tb["x"][0], p), (tb["x"][-1], p)) if axis == "段" else ((p, tb["y"][0]), (p, tb["y"][-1]))
            c = S._seg(slide, (X(a[0]), Y(a[1])), (X(b[0]), Y(b[1])), color=S.INK if strong and axis == "段" else S.AI if strong else S.RULE, name=f"{axis}の境")
            c.line.width = S.Pt((1.25 if axis == "段" else 1.75) if strong else 0.75)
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
    if plain:
        for (k, t), (lx, yy) in zip(page["legend"], at["items"]):
            if k in ("flow", "info"):
                S._seg(slide, (X(lx), Y(yy + 7)), (X(lx + 15), Y(yy + 7)), dash=k == "info", arrow=True, name=f"凡例:{t}の線")
            else:
                draw(k, lx + (1 if k == "conn" else 0), yy + 1, 12 if k == "conn" else 14, 12, "", f"凡例:{t}の形", "凡例")
            rect_(lx + 16, yy, _o_w(t) + 3, 14, t, name=f"凡例:{t}", fill=None, line=None, align=S.PP_ALIGN.LEFT)
        return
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
def _lid(w: float, h: float, top: float = 12.0) -> float:
    """円柱のふたの調整値（短い辺に対する割合）。ふたは 12pt までにする（既定の 25% のままだと、背の高い円柱でふたが 1 行目の文字に重なる）。"""
    return min(0.25, top / max(min(w, h), 1.0))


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

    def tie(self, start: int, row: int, rows: int, cols: int, box: tuple[float, float, float, float], gap: float) -> None:
        """start 番目からの図形を 1 つのグループにまとめ、その枠を row 行目（1 始まり）からの rows 行と、左から cols 列に結び付ける。

        本物の Excel は、印刷のときに行を図形より約 4% 余計に縮める。絶対の位置に置くと頁が進むほどずれ、図の終わりが次の頁へこぼれる。
        列の幅は PC の字の幅で変わるので、図形を 1 つずつ列に結び付けると幅が不ぞろいになる。枠だけを結び付ければ、図の全体が同じ割合で伸び縮みする。
        box は枠の x・y・w・h（中の図形と同じ座標）。gap は、頁の境に罫線がかからないよう上下に空ける高さ。"""
        x, y, w, h = (int(v * EMU) for v in box)
        self.shape(*box, fill=None, name="図の枠")   # 中の図形の広がりが枠より狭くても、枠の大きさを保つ（線も塗りも無い）
        kids = "".join(re.sub(r"^<xdr:absoluteAnchor>.*?/><xdr:ext [^>]*/>|<xdr:clientData/></xdr:absoluteAnchor>$", "", i) for i in self.items[start:])
        self.n += 1
        xf = f'<a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/><a:chOff x="{x}" y="{y}"/><a:chExt cx="{w}" cy="{h}"/></a:xfrm>'
        end = int((ROW_PT - gap) * EMU)
        self.items[start:] = [
            f"<xdr:twoCellAnchor><xdr:from><xdr:col>0</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{row - 1}</xdr:row><xdr:rowOff>{int(gap * EMU)}</xdr:rowOff></xdr:from>"
            f"<xdr:to><xdr:col>{cols}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{row + rows - 2}</xdr:row><xdr:rowOff>{end}</xdr:rowOff></xdr:to>"
            f'<xdr:grpSp><xdr:nvGrpSpPr><xdr:cNvPr id="{self.n}" name="システム化業務フロー"/><xdr:cNvGrpSpPr/></xdr:nvGrpSpPr><xdr:grpSpPr>{xf}</xdr:grpSpPr>'
            f"{kids}</xdr:grpSp><xdr:clientData/></xdr:twoCellAnchor>"]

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
                'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">' 
+ "".join(self.items) + "</xdr:wsDr>")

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
        if not page.get("foot"):   # 凡例を下に置く図は、凡例の枠が下の端になる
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
