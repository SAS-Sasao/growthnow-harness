"""business_overview — 業務全体図（誰が・どこで・何を・どのシステムで）の元の組み立てと配置。

業務の流れの図（process_map）が「どの順に」を見せるのに対し、この図は全体を俯瞰する: 作るシステムの枠の中に業務の箱
（担当と拠点を添える）、枠の外に社外の組織（左）と外のシステム（右）、その間と業務の間のやり取り（渡すものの札）、
範囲の破線、凡例。HTML の図（diagrams.fig_business_overview）とスライド（render_slides の business_overview）が
同じ model() と layout() を使う。

元にする原本（新しい事実は足さない。無いものは図の下に「記載が無い」と出す）:
- 業務: business-requirements.yaml の processes（`on_overview: false` の業務は描かない。理由は `on_overview_note`）
- 担当と拠点: 業務の flow の担当（社内の人）と、ステークホルダーの location。processes の `places` があればそちら
- 社外の組織: flow の担当のうち社外の人（stakeholders の side。org か部署でまとめる）
- 外のシステム: flow の担当のシステムと、機能要件の外部IF（counterpart・direction・br → 業務）
- やり取り: 外部IF と、business-requirements.yaml の `overview.links`（from・to・what・by）。業務の間は `next_process` と links
"""
from __future__ import annotations

import heapq
import itertools
import math
import re
from typing import Any, Callable

import line_breaks as LB
from naming import external_if

PLACE_KINDS = (   # 拠点の名前 → 印の種類（上から順に当てる。templates/icons/shapes.yaml の places と同じ）
    ("warehouse", r"倉庫|物流|センター|配送|デポ"),
    ("hospital", r"病院|医療|診療|薬局|クリニック"),
    ("factory", r"工場|製造|プラント"),
    ("store", r"店|営業所|支店|拠点|出張所|ショップ"),
    ("office", r"本社|本部|事務所|オフィス|社内|会社"),
)
MIN_TEXT = 10   # これより小さい字は使わない（スライドの字の下限 style.yaml の size.min と同じ）
BY_GLYPH = {"data": "data", "paper": "paper", "phone": "phone", "fax": "fax", "email": "email", "goods": "goods"}
BY_NAME = {"data": "データ", "paper": "紙の書類", "phone": "電話", "fax": "FAX", "email": "メール", "goods": "物"}
_IF_SUFFIX = re.compile(r"(の)?(連携|受信|送信|取込|取り込み|受け取り|送り)(・[^・]*)?$")   # 「入金明細取込・消込」→「入金明細」


def norm(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s if s is not None else "")).strip()


def place_kind(name: str) -> str:
    return next((k for k, pat in PLACE_KINDS if re.search(pat, name)), "place")


def bare(s: str) -> str:
    """「物流センター（2 拠点）」→「物流センター」。"""
    prev, t = None, norm(s)
    while prev != t:
        prev, t = t, re.sub(r"（[^（）]*）|\([^()]*\)", "", t).strip()
    return t or norm(s)


def _rows(d: Any, key: str = "items") -> list[dict]:
    v = d.get(key) if isinstance(d, dict) else None
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _list(v: Any) -> list:
    return [] if v is None else v if isinstance(v, list) else [v]


def _uniq(xs) -> list:
    out: list = []
    for x in xs:
        if x and x not in out:
            out.append(x)
    return out


def config(data: dict) -> dict:
    d = data.get("business-requirements")
    ov = d.get("overview") if isinstance(d, dict) else None
    return ov if isinstance(ov, dict) else {}


def processes(data: dict) -> tuple[list[dict], list[dict]]:
    """(描く業務, 描かない業務)。順は order（無ければ並び順。process_map と同じ）。"""
    bps = [b for b in _rows(data.get("business-requirements"), "processes") if norm(b.get("id"))]
    pos = {id(b): i for i, b in enumerate(bps)}

    def key(b):
        o = b.get("order")
        return (0, float(o), pos[id(b)]) if isinstance(o, (int, float)) and not isinstance(o, bool) else (1, 0.0, pos[id(b)])

    bps = sorted(bps, key=key)
    off = [b for b in bps if b.get("on_overview") is False]
    return [b for b in bps if b.get("on_overview") is not False], off


DEFAULT_SYSTEM = "この案件で作るシステム"


def system_name(data: dict) -> str:
    """作るシステムの呼び名（overview.system）。業務全体図とシステム化業務フローで同じ名前にする。"""
    return norm(config(data).get("system")) or DEFAULT_SYSTEM


def party_key(name: str) -> str:
    """外の相手の名前の照合の鍵（「倉庫管理のシステム」と「倉庫管理システム」は同じ相手）。"""
    return re.sub(r"[\sの]", "", name)


def external_names(data: dict, flow_model: Callable[[dict, str], dict | None]) -> dict[str, str]:
    """外の相手の呼び名 {party_key: 業務全体図に出す名前}。同じ相手を別の書き方で出さないために、ほかの図もここから取る。"""
    m = model(data, flow_model)
    return {party_key(x["name"]): x["name"] for x in m["systems"] + m["orgs"]} if m else {}


def excluded_note(excluded: list[tuple[str, str]]) -> str:
    """図に描かない業務と理由の 1 文（無ければ空）。"""
    if not excluded:
        return ""
    return "全体図に描かない業務: " + "、".join(
        (f"{n}: {why}" if "（" in n else f"{n}（{why}）") if why else n for n, why in excluded)


def fn_externals(data: dict) -> tuple[list[dict], list[tuple[str, str]]]:
    """機能要件の外部IF から (やり取り, 相手の分からない FN の (名前, ID))。
    やり取り: {system, procs, dir（書いていなければ None）, what, fn, name}。渡すものは名前から取る（業務の漢語）。"""
    brp = {norm(b.get("id")): norm(b.get("process")) for b in _rows(data.get("business-requirements"))}
    parties = tuple(norm(r.get("name")) for r in _rows(config(data), "parties"))
    out, unknown = [], []
    for fn in _rows(data.get("functional-requirements")):
        if norm(fn.get("kind")) != "外部IF" or norm(fn.get("status")) == "削除":
            continue
        name, fid = norm(fn.get("name")), norm(fn.get("id"))
        e = external_if(fn, parties)
        if not e["party"]:
            unknown.append((name, fid))
            continue
        what = _IF_SUFFIX.sub("", e["rest"]).strip() or e["rest"] or norm(fn.get("label")) or name
        procs = _uniq(brp.get(norm(b)) for b in _list(fn.get("br")))
        out.append({"system": norm(e["party"]), "procs": procs, "dir": e["dir"], "what": what, "fn": fid, "name": name})
    return out, unknown


def model(data: dict, flow_model: Callable[[dict, str], dict | None]) -> dict | None:
    """図の元。業務が無ければ None。flow_model は diagrams.flow_model（担当のレーンの決め方を業務フローと同じにする）。"""
    bps, off = processes(data)
    if not bps:
        return None
    cfg = config(data)
    shs = {norm(s.get("id")): s for s in _rows(data.get("stakeholders"))}
    ars = {norm(a.get("id")): a for a in _rows(data.get("architecture"))}
    orgs: dict[str, dict] = {}
    syss: dict[str, dict] = {}
    org_of_sh: dict[str, str] = {}

    def skey(name: str) -> str:
        return "sys:" + party_key(name)

    declared = {norm(r.get("name")): r for r in _rows(cfg, "parties") if norm(r.get("name"))}

    def is_org(name: str) -> bool:
        return name in declared and norm(declared[name].get("kind")) not in ("system", "システム")

    def system(name: str) -> str:
        if is_org(name):   # 外部の連携の相手でも、組織（銀行など）と書いてあれば左の組織にする
            k = org(name)
            orgs[k]["places"] = _uniq(orgs[k]["places"] + [norm(x) for x in _list(declared[name].get("places"))])
            return k
        k = skey(name)
        row = syss.setdefault(k, {"key": k, "name": name, "places": []})
        if len(name) < len(row["name"]):
            row["name"] = name
        return k

    def org(name: str) -> str:
        k = "org:" + name.replace(" ", "")
        orgs.setdefault(k, {"key": k, "name": name, "places": []})
        return k

    def sh_org(sid: str) -> str:
        sh = shs[sid]
        name = norm(sh.get("org")) or bare(norm(sh.get("dept"))) or norm(sh.get("label")) or norm(sh.get("role")) or sid
        k = org(name)
        orgs[k]["places"] = _uniq(orgs[k]["places"] + [norm(x) for x in _list(sh.get("location"))])
        org_of_sh[sid] = k
        return k

    procs, flow_rel = [], []
    for bp in bps:
        bid = norm(bp.get("id"))
        fm = flow_model(data, bid) or {"nodes": []}
        actors, places, uses_system, ext = [], [], False, []
        for n in fm["nodes"]:
            if n.get("synth") or n.get("kind") in ("end",):
                continue
            ln = n.get("lane") or {}
            tp, key = ln.get("type"), norm(ln.get("key"))
            if n.get("kind") == "start" and tp not in ("user_ext",):
                continue   # 開始の端子のレーンはきっかけであって担当ではない（社外の人のきっかけはやり取りの相手）
            if norm(n.get("means")) in ("screen", "auto") or tp == "system":
                uses_system = True
            if tp == "user":
                actors.append(bare(norm(ln.get("role"))))   # 括弧の補いは業務フローの表にある（全体図は役割の名前だけ）
                if key in shs:
                    places += [bare(x) for x in _list(shs[key].get("location"))]
            elif tp == "user_ext" and key in shs:
                ext.append(sh_org(key))
            elif tp == "external":
                ext.append(system(norm(ln.get("role"))))
        if bp.get("places") is not None:
            places = [norm(x) for x in _list(bp.get("places"))]
        procs.append({"id": bid, "name": norm(bp.get("label") or bp.get("name") or bid), "actors": _uniq(actors),
                      "places": _uniq(places), "uses_system": uses_system,
                      "next": [norm(x) for x in _list(bp.get("next_process"))]})
        flow_rel += [(k, bid) for k in _uniq(ext)]

    ids = {p["id"] for p in procs}
    off_ids = {norm(b.get("id")) for b in off}
    links: dict[tuple[str, str, bool], dict] = {}

    def link(a: str, b: str, what: str = "", by: str = "", stated: bool = True, directed: bool = True):
        """stated: 渡すものの記載がある。directed: 向きの記載がある（無いものは矢じりを付けない）。"""
        ln = links.setdefault((a, b, directed), {"a": a, "b": b, "what": [], "by": "", "stated": False, "directed": directed})
        if what and what not in ln["what"]:
            ln["what"].append(what)
        ln["by"] = ln["by"] or by
        ln["stated"] = ln["stated"] or stated

    def linked(a: str, b: str) -> bool:
        return any((x, y, d) in links for x, y in ((a, b), (b, a)) for d in (True, False))

    fx, unknown_if = fn_externals(data)
    no_dir: list[tuple[str, str]] = []
    for e in fx:
        k = system(e["system"])
        for p in e["procs"]:
            if p not in ids:
                continue
            if e["dir"] in ("in", "both"):
                link(k, p, e["what"], "data")
            if e["dir"] in ("out", "both"):
                link(p, k, e["what"], "data")
            if e["dir"] is None:   # 向きを推して描かない
                link(k, p, e["what"], "data", directed=False)
                no_dir.append((e["name"], e["fn"]))

    bad: list[str] = []

    def end(v: Any) -> str | None:
        s = norm(v)
        if s in ids:
            return s
        if s in off_ids:
            return None
        if s in shs:
            return org_of_sh.get(s) or sh_org(s)
        if s in ars:
            a = ars[s]
            return system(norm(a.get("label") or a.get("name") or s))
        flat = s.replace(" ", "")
        if "org:" + flat in orgs:
            return "org:" + flat
        if skey(s) in syss:
            return skey(s)
        if s in declared:
            return system(s)
        bad.append(s)
        return None

    for r in _rows(cfg, "links"):
        a, b = end(r.get("from")), end(r.get("to"))
        if a and b and a != b:
            by = norm(r.get("by")).lower()
            link(a, b, norm(r.get("what")), by if by in BY_GLYPH else "")
    for p in procs:
        for t in p["next"]:
            if t in ids and t != p["id"]:
                link(p["id"], t)
    for k, bid in flow_rel:   # 担当として出る社外の相手で、やり取りの記載が無いもの（向きも中身も作らない）
        if not linked(k, bid):
            link(k, bid, stated=False, directed=False)
    for key in [key for key, ln in links.items() if not ln["directed"]]:   # 向きの分かる線に同じ中身があれば、向きの無い線は描かない
        ln = links[key]
        known = [w for (x, y, d), o in links.items() if d and {x, y} == {ln["a"], ln["b"]} for w in o["what"]]
        if ln["stated"] and ln["what"] and set(ln["what"]) <= set(known):
            del links[key]

    used = {x for ln in links.values() for x in (ln["a"], ln["b"])}
    return {"system": system_name(data), "named": bool(norm(cfg.get("system"))), "procs": procs,
            "orgs": [o for k, o in orgs.items() if k in used], "systems": [s for k, s in syss.items() if k in used],
            "links": list(links.values()),
            "excluded": [(norm(b.get("name") or b.get("id")), norm(b.get("on_overview_note"))) for b in off],
            "unknown_if": unknown_if, "no_dir": _uniq(no_dir), "unresolved": _uniq(bad)}


def names(m: dict) -> dict[str, str]:
    return {**{p["id"]: p["name"] for p in m["procs"]}, **{o["key"]: o["name"] for o in m["orgs"]},
            **{s["key"]: s["name"] for s in m["systems"]}}


def gaps(m: dict) -> list[tuple[str, str, list[tuple[str, str]]]]:
    """原本に記載が無くて、描けない・向きや中身を示せないもの: (種類, 説明, [(名前, ID)])。
    図の下の注記（diagrams.business_overview_notes）と spec_check の BO1 が同じ判定を使う。"""
    nm = names(m)
    out = []
    if not m["named"]:
        out.append(("name", "作るシステムの呼び名の記載が無い", []))
    if m["unknown_if"]:
        out.append(("party", "相手の記載が無い外部の連携は描いていない", list(m["unknown_if"])))
    if m["no_dir"]:
        out.append(("dir", "向きの記載が無い外部の連携（線に矢じりを付けていない）", list(m["no_dir"])))
    silent = [(f"{nm.get(x['a'], x['a'])}と{nm.get(x['b'], x['b'])}", "") for x in m["links"] if not x["stated"]]
    if silent:
        out.append(("what", "渡すものの記載が無いつながり（破線）", silent))
    if m["unresolved"]:
        out.append(("end", "やり取りの端が見つからないので描いていない", [(x, "") for x in m["unresolved"]]))
    return out


def table_rows(m: dict) -> list[dict]:
    """図と対になる表: 業務 → 担当・拠点・使うシステム・やり取りの相手。"""
    nm = names(m)
    syskeys = {s["key"] for s in m["systems"]}
    rows = []
    for p in m["procs"]:
        ex, used = [], []
        for ln in m["links"]:
            if ln["b"] == p["id"]:
                other, arrow = ln["a"], "←"
            elif ln["a"] == p["id"]:
                other, arrow = ln["b"], "→"
            else:
                continue
            if other in syskeys:
                used.append(nm[other])
            what = "・".join(ln["what"])
            if not ln["stated"]:
                ex.append(f"{nm[other]}（渡すものの記載が無い）")
            elif not ln["directed"]:
                ex.append(f"{nm[other]}: {what}（向きの記載が無い）")
            else:
                ex.append(f"{arrow} {nm[other]}" + (f": {what}" if what else ""))
        rows.append({"id": p["id"], "name": p["name"], "actors": p["actors"], "places": p["places"],
                     "systems": _uniq(([m["system"]] if p["uses_system"] else []) + used), "exchanges": ex})
    return rows


# ════════════════════════════════════════════════════════════
# 配置（単位は呼ぶ側の好きな長さ。HTML は SVG の px、スライドは pt）
# ════════════════════════════════════════════════════════════
def _wrap(s: str, width: float, size: float, measure) -> list[str]:
    """「・」・空白・「の」の後を先に使って折る。区切りの間が長ければ字で折る。"""
    lines, cur = [], ""
    for part in re.findall(r"[^・\sの]*[・\sの]|[^・\sの]+", s):   # 「・」空白「の」の後を先に折り目にする
        if not cur or measure(cur + part, size) <= width:
            cur += part
        else:
            lines.append(cur.rstrip())
            cur = part
        while measure(cur, size) > width and len(cur) > 1:
            i = len(cur) - 1
            while i > 1 and measure(cur[:i], size) > width:
                i -= 1
            if len(cur) - i == 1 and i > 2:   # 最後の 1 字だけを次の行に残さない
                i -= 1
            lines.append(cur[:i])
            cur = cur[i:]
    if cur.strip():
        lines.append(cur.rstrip())
    wfn = lambda t: measure(t, size)   # noqa: E731  幅を測る関数の引数の名前は呼ぶ側ごとに違う
    return LB.mend(s, lines, width, wfn, f"overview:{getattr(measure, '__name__', 'measure')}:{size}") or [""]


def _org_place(place: str, org: str) -> str:
    """組織の箱の場所の行: 「医療機関（600 機関）」→ 組織が医療機関なら「600 機関」、違えば「病院 85 か所」の形（折れる所を作る）。
    括弧の中が数でなく長い説明のときは、図には場所の名前だけを出す（説明は原本と表にある）。"""
    m = re.match(r"^(.*?)（(.+)）$", place)
    if not m:
        return place
    if len(m.group(2)) > 12:
        return "" if m.group(1) == org else m.group(1)
    return m.group(2) if m.group(1) == org else f"{m.group(1)} {m.group(2)}"


def _box_rows(kind: str, node: dict, w: float, fs: float, measure) -> list[dict]:
    """箱の中の行: {text, size, bold, icon, lines}。icon は印の名前（行の頭に置く）。"""
    pad, icon_w = fs * 0.6, fs * 1.6
    rows = []

    def add(text, size, bold=False, icon=None):
        if not text:
            return
        rows.append({"size": size, "bold": bold, "icon": icon,
                     "lines": _wrap(text, w - 2 * pad - (icon_w if icon else 0), size, measure)})

    if kind == "proc":
        add(node["name"], fs + 0.5, True)
        if node.get("ghost"):
            add(node["ghost"], max(MIN_TEXT, fs - 1))
            return rows
        if node["actors"]:
            add("・".join(node["actors"]), max(MIN_TEXT, fs - 1), icon="user")
        elif node["uses_system"]:
            add("システム処理", max(MIN_TEXT, fs - 1), icon="app")
        if node["places"]:
            add("・".join(node["places"]), max(MIN_TEXT, fs - 1), icon=place_kind(node["places"][0]))
    else:
        rows.append({"size": fs * 1.9, "bold": False, "icon": None, "lines": [""], "big": "user_ext" if kind == "org" else "external"})
        add(node["name"], fs, True)
        if kind == "org":
            for x in [x for x in node["places"] if x != node["name"]][:2]:
                add(_org_place(x, node["name"]), max(MIN_TEXT, fs - 1.5), icon=place_kind(x))
    return rows


def _rows_height(rows: list[dict], fs: float) -> float:
    return sum(r["size"] * (1.3 if not r.get("big") else 1.0) * len(r["lines"]) for r in rows) + fs * 1.2 + max(0, len(rows) - 1) * fs * 0.2


def _cost(order, cells, cols, m, idx) -> float:
    pos = {p: (i % cols, i // cols) for p, i in cells.items()}
    side: dict[str, list] = {}
    for ln in m["links"]:
        for a, b in ((ln["a"], ln["b"]), (ln["b"], ln["a"])):
            if a not in pos and b in pos:
                side.setdefault(a, []).append(pos[b][1])
    for o in m["orgs"]:
        ys = side.get(o["key"])
        pos[o["key"]] = (-1, sum(ys) / len(ys) if ys else 0)
    for s in m["systems"]:
        ys = side.get(s["key"])
        pos[s["key"]] = (cols, sum(ys) / len(ys) if ys else 0)
    c = 0.0
    for ln in m["links"]:
        (ax, ay), (bx, by) = pos.get(ln["a"], (0, 0)), pos.get(ln["b"], (0, 0))
        dx, dy = abs(ax - bx), abs(ay - by)
        c += dx + dy * 1.2
        if dx > 1 or dy > 1:
            c += (max(dx, 1) + max(dy, 1)) * 0.8   # 箱を飛び越える線は読みにくい
        if ln["a"] in idx and ln["b"] in idx and cells[ln["b"]] < cells[ln["a"]]:
            c += 1.5   # 読む順（左上から右下）に逆らう
    for p, i in cells.items():
        c += abs(i - idx[p]) * 0.7   # 業務の並び順からなるべく離さない
    return c


def place_grid(m: dict, cols: int) -> dict[str, int]:
    """業務 → 升の番号（左上から横へ）。並び順から始めて、線が短くなる入れ替えを繰り返す（結果は毎回同じ）。"""
    order = [p["id"] for p in m["procs"]]
    idx = {p: i for i, p in enumerate(order)}
    cells = dict(idx)
    n_cells = math.ceil(len(order) / cols) * cols
    best = _cost(order, cells, cols, m, idx)
    for _ in range(8):
        changed = False
        for p in order:
            for c in range(n_cells):
                if c == cells[p]:
                    continue
                other = next((q for q, v in cells.items() if v == c), None)
                old = cells[p]
                cells[p] = c
                if other:
                    cells[other] = old
                v = _cost(order, cells, cols, m, idx)
                if v < best - 1e-9:
                    best, changed = v, True
                else:
                    cells[p] = old
                    if other:
                        cells[other] = c
        if not changed:
            break
    return cells


class _Router:
    """縦横の通り道（線の溝）の上を通る線を 1 本ずつ引く。箱の中は通らない。同じ溝を重ねて走らない。交わりと折れは少なく。"""

    def __init__(self, xs, ys, obstacles, fs):
        self.xs, self.ys, self.fs = sorted(set(round(v, 2) for v in xs)), sorted(set(round(v, 2) for v in ys)), fs
        self.xi = {v: i for i, v in enumerate(self.xs)}
        self.yi = {v: i for i, v in enumerate(self.ys)}
        self.obs = obstacles
        self.hused: set = set()   # 横の辺 (i, j): (xs[i]→xs[i+1], ys[j])
        self.vused: set = set()
        self.hnode: set = set()   # 横の線が通る点
        self.vnode: set = set()
        self.turns: set = set()
        self._free: dict = {}

    def _blocked(self, a, b) -> bool:
        k = (a, b)
        if k not in self._free:
            (x1, y1), (x2, y2) = (self.xs[a[0]], self.ys[a[1]]), (self.xs[b[0]], self.ys[b[1]])
            lo_x, hi_x, lo_y, hi_y = min(x1, x2), max(x1, x2), min(y1, y2), max(y1, y2)
            self._free[k] = any(hi_x > ox and lo_x < ox + ow and hi_y > oy and lo_y < oy + oh
                                and not (lo_x == hi_x and (lo_x <= ox or lo_x >= ox + ow))
                                and not (lo_y == hi_y and (lo_y <= oy or lo_y >= oy + oh))
                                for ox, oy, ow, oh in self.obs)
        return self._free[k]

    def route(self, starts, goals):
        """starts・goals: [(x, y, 外向きの向き, 罰)]。向きは (dx, dy)。返す: (点の列, 始まりの番号, 終わりの番号) か None。"""
        goal = {}
        for gi, (x, y, d, pen) in enumerate(goals):
            goal[(self.xi[round(x, 2)], self.yi[round(y, 2)])] = (gi, (-d[0], -d[1]), pen)
        heap, seen, came = [], {}, {}
        tie = itertools.count()

        def h(node):
            return min(abs(self.xs[node[0]] - self.xs[g[0]]) + abs(self.ys[node[1]] - self.ys[g[1]]) for g in goal)

        if not goal:
            return None
        for si, (x, y, d, pen) in enumerate(starts):
            node = (self.xi[round(x, 2)], self.yi[round(y, 2)])
            st = (node, d)
            seen[st] = pen
            came[st] = (None, si)
            heapq.heappush(heap, (pen + h(node), next(tie), pen, st))
        bend, cross = self.fs * 3.0, self.fs * 4.0
        while heap:
            _, _, cost, st = heapq.heappop(heap)
            if cost > seen.get(st, 1e18):
                continue
            if st[0] == "goal":
                prev, last = came[st]
                nodes = [last]
                while True:
                    nodes.append(prev[0])
                    back, si = came[prev]
                    if back is None:
                        break
                    prev = back
                nodes.reverse()
                return [(self.xs[i], self.ys[j]) for i, j in nodes], si, st[1]
            node, d = st
            i, j = node
            for nd in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if nd == (-d[0], -d[1]):
                    continue
                ni, nj = i + nd[0], j + nd[1]
                if not (0 <= ni < len(self.xs) and 0 <= nj < len(self.ys)):
                    continue
                turning = nd != d
                if turning and (came[st][0] is None or node in self.hnode or node in self.vnode):
                    continue   # 端の点と、ほかの線が通る点では曲がらない
                edge = (min(i, ni), j) if nd[1] == 0 else (i, min(j, nj))
                if edge in (self.hused if nd[1] == 0 else self.vused):
                    continue
                nxt = (ni, nj)
                if self._blocked(node, nxt):
                    continue
                if nxt in (self.hnode if nd[1] == 0 else self.vnode) or nxt in self.turns:
                    continue
                c = cost + abs(self.xs[ni] - self.xs[i]) + abs(self.ys[nj] - self.ys[j]) + (bend if turning else 0)
                if nxt in (self.vnode if nd[1] == 0 else self.hnode):
                    c += cross
                nst = (nxt, nd)
                if c < seen.get(nst, 1e18):
                    seen[nst] = c
                    came[nst] = (st, None)
                    heapq.heappush(heap, (c + h(nxt), next(tie), c, nst))
                g = goal.get(nxt)
                if g and nd == g[1]:
                    gst = ("goal", g[0])
                    if c + g[2] < seen.get(gst, 1e18):
                        seen[gst] = c + g[2]
                        came[gst] = (st, nxt)
                        heapq.heappush(heap, (c + g[2], next(tie), c + g[2], gst))
        return None

    def _near(self, grid: list, k: int) -> list[int]:
        """grid[k] とほとんど同じ座標の溝（自分を含む）。別の溝でも近すぎると 2 本の線が 1 本に見える。"""
        return [n for n, v in enumerate(grid) if abs(v - grid[k]) < self.fs * 0.45]

    def occupy(self, pts):
        idx = [(self.xi[x], self.yi[y]) for x, y in pts]
        for (i1, j1), (i2, j2) in zip(idx, idx[1:]):
            if j1 == j2:
                for i in range(min(i1, i2), max(i1, i2)):
                    self.hused |= {(i, j) for j in self._near(self.ys, j1)}
                self.hnode |= {(i, j1) for i in range(min(i1, i2), max(i1, i2) + 1)}
            else:
                for j in range(min(j1, j2), max(j1, j2)):
                    self.vused |= {(i, j) for i in self._near(self.xs, i1)}
                self.vnode |= {(i1, j) for j in range(min(j1, j2), max(j1, j2) + 1)}
        for a, b, c in zip(idx, idx[1:], idx[2:]):
            if (a[0] == b[0]) != (b[0] == c[0]):
                self.turns.add(b)


def _simplify(pts):
    out = [pts[0]]
    for a, b in zip(pts[1:], pts[2:]):
        p = out[-1]
        if (p[0] == a[0] == b[0]) or (p[1] == a[1] == b[1]):
            continue
        out.append(a)
    out.append(pts[-1])
    return out


def _tracks(a: float, b: float, step: float) -> list[float]:
    """a〜b の隙間の中の線の溝（中央から左右へ step おき。端から step 以上あける）。"""
    mid = (a + b) / 2
    out = [mid]
    k = 1
    while mid - k * step >= a + step * 0.9 and mid + k * step <= b - step * 0.9:
        out += [mid - k * step, mid + k * step]
        k += 1
    return out


def _ports(box: dict, sides: str, step: float) -> list[tuple]:
    """箱の辺の線の口: (x, y, 外向き, 中央からの離れの罰)。"""
    x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    out = []
    for side in sides:
        length = h if side in "lr" else w
        n = max(1, int((length - step * 1.4) / step) + 1)
        if side in "lr" and box.get("kind") == "proc":
            n = min(n, 4)
        if side in "tb":
            n = min(n, 6)
        span = (n - 1) * step
        for k in range(n):
            off = -span / 2 + k * step
            pen = abs(off) * 0.3
            if side == "l":
                out.append((x, y + h / 2 + off, (-1, 0), pen))
            elif side == "r":
                out.append((x + w, y + h / 2 + off, (1, 0), pen))
            elif side == "t":
                out.append((x + w / 2 + off, y, (0, -1), pen))
            else:
                out.append((x + w / 2 + off, y + h, (0, 1), pen))
    return out


def _hit(r, rects) -> bool:
    x, y, w, h = r
    return any(x < ox + ow and x + w > ox and y < oy + oh and y + h > oy for ox, oy, ow, oh in rects)


def layout(m: dict, *, W: float, fs: float, measure, cols: int, gap_x: float | None = None, gap_y: float | None = None,
           ext_w: float | None = None, channel: float | None = None) -> dict:
    """箱・線・札の場所を決める。原点は左上。返す:
    {W, H, fs, frame, scope, title（システム名の文字の枠）, scope_label, boxes: [{key, kind, x, y, w, h, rows, node}],
     routes: [{a, b, pts, stated, by, text}], labels: [{route, x, y, w, h, lines, by, mark}], marks: [(番号, 文字)], missed: [...] }"""
    n = len(m["procs"])
    orgs, syss = m["orgs"], m["systems"]
    ext_w = ext_w or max(fs * 9, W * 0.128)
    channel = channel or max(fs * 7, W * 0.092)
    pad = fs * 1.6
    gap_x = gap_x or max(fs * 6, W * 0.066)
    gap_y = gap_y or fs * 4.4
    step = fs * 0.85
    fx = ext_w + channel if orgs else fs * 1.4
    fr = W - (ext_w + channel) if syss else W - fs * 1.4
    fw = fr - fx
    bw = (fw - 2 * pad - (cols - 1) * gap_x) / cols
    nrows = math.ceil(n / cols)
    cells = place_grid(m, cols)
    rows_of = {p["id"]: _box_rows("proc", p, bw, fs, measure) for p in m["procs"]}
    rh = [fs * 4] * nrows
    for p in m["procs"]:
        r = cells[p["id"]] // cols
        rh[r] = max(rh[r], _rows_height(rows_of[p["id"]], fs))
    scope_y = fs * 1.6                        # 上の 1 行は範囲の名札
    frame_y = scope_y + fs * 0.6
    head_h = fs * 2.1
    grid_y = frame_y + head_h + gap_y * 0.45
    ry, y = [], grid_y
    for h in rh:
        ry.append(y)
        y += h + gap_y
    frame_h = y - gap_y + gap_y * 0.45 - frame_y
    boxes: dict[str, dict] = {}
    for p in m["procs"]:
        c, r = cells[p["id"]] % cols, cells[p["id"]] // cols
        boxes[p["id"]] = {"key": p["id"], "kind": "proc", "x": fx + pad + c * (bw + gap_x), "y": ry[r], "w": bw, "h": rh[r],
                          "rows": rows_of[p["id"]], "node": p}
    bottom = frame_y + frame_h
    # 社外の組織（左）と外のシステム（右）: つながる業務の高さに合わせて縦に伸ばし、重ならないように並べる
    for side, items, x, kind in (("l", orgs, 0.0, "org"), ("r", syss, W - ext_w, "system")):
        want = []
        for e in items:
            ys = []
            for ln in m["links"]:
                other = ln["b"] if ln["a"] == e["key"] else ln["a"] if ln["b"] == e["key"] else None
                if other in boxes:
                    ys.append(boxes[other]["y"] + boxes[other]["h"] / 2)
            rows = _box_rows(kind, e, ext_w, fs, measure)
            need = _rows_height(rows, fs)
            mean = sum(ys) / len(ys) if ys else grid_y
            lo, hi = (min(ys), max(ys)) if ys else (mean, mean)
            h = max(need, min(hi - lo + fs * 4, frame_h), need + fs)
            want.append([mean, h, need, e, rows])
        want.sort(key=lambda v: v[0])
        gap = fs * 1.6
        total = sum(v[2] for v in want) + gap * max(0, len(want) - 1)
        room = max(bottom - frame_y, total)
        spare = max(0.0, room - total)
        extra = [max(0.0, v[1] - v[2]) for v in want]
        k = min(1.0, spare / sum(extra)) if sum(extra) else 0.0
        hs = [v[2] + e_ * k for v, e_ in zip(want, extra)]
        ys_ = []
        cur = frame_y
        for v, h in zip(want, hs):
            top = max(cur, v[0] - h / 2)
            ys_.append(top)
            cur = top + h + gap
        limit = frame_y + room
        for i in range(len(want) - 1, -1, -1):
            ys_[i] = min(ys_[i], limit - hs[i])
            limit = ys_[i] - gap
        for v, h, top in zip(want, hs, ys_):
            e = v[3]
            boxes[e["key"]] = {"key": e["key"], "kind": kind, "x": x, "y": top, "w": ext_w, "h": h, "rows": v[4], "node": e}
            bottom = max(bottom, top + h)
    title_w = measure(m["system"], fs + 2) + fs * 3
    title = (fx + pad * 0.5, frame_y + fs * 0.4, title_w, head_h - fs * 0.6)
    scope = (fx - fs * 0.9, scope_y, fw + fs * 1.8, frame_y + frame_h - scope_y + fs * 0.9)
    scope_label = (scope[0] + fs, 0.0, measure("この案件の範囲", fs) + fs, fs * 1.6)
    bottom = max(bottom, scope[1] + scope[3])

    # 線の溝
    xs, ys = [], []
    xs += _tracks(ext_w if orgs else 0, scope[0], step) + _tracks(scope[0], fx, step) + _tracks(fx, fx + pad, step * 0.6)
    for c in range(cols - 1):
        g0 = fx + pad + c * (bw + gap_x) + bw
        xs += _tracks(g0, g0 + gap_x, step)
    xs += _tracks(fr - pad, fr, step * 0.6) + _tracks(fr, scope[0] + scope[2], step) + _tracks(scope[0] + scope[2], W - ext_w if syss else W, step)
    ys += _tracks(frame_y + head_h, grid_y, step)
    for r in range(nrows - 1):
        ys += _tracks(ry[r] + rh[r], ry[r] + rh[r] + gap_y, step)
    ys += _tracks(ry[-1] + rh[-1], frame_y + frame_h, step) + _tracks(frame_y + frame_h, bottom + gap_y * 0.6, step)

    ports: dict[str, list] = {}
    for k, b in boxes.items():
        sides = "r" if b["kind"] == "org" else "l" if b["kind"] == "system" else "lrtb"
        # 社外の組織・外のシステムの口は、線の間に札が入る間隔にする
        ports[k] = _ports(b, sides, step if b["kind"] == "proc" else fs * 1.9)
        for x, y, _, _ in ports[k]:
            xs.append(x)
            ys.append(y)
    clear = step * 0.55
    obstacles = [(b["x"] - clear, b["y"] - clear, b["w"] + 2 * clear, b["h"] + 2 * clear) for b in boxes.values()]
    obstacles += [(title[0] - clear, title[1] - clear, title[2] + 2 * clear, title[3] + 2 * clear),
                  (scope_label[0], scope_label[1], scope_label[2], scope_label[3])]
    router = _Router(xs, ys, obstacles, fs)
    # 口から溝へ出る最初の 1 歩は、自分の箱の余白の中を通る
    own = {k: (b["x"] - clear, b["y"] - clear, b["w"] + 2 * clear, b["h"] + 2 * clear) for k, b in boxes.items()}

    def center(k):
        b = boxes[k]
        return b["x"] + b["w"] / 2, b["y"] + b["h"] / 2

    links = sorted(enumerate(m["links"]), key=lambda t: (abs(center(t[1]["a"])[0] - center(t[1]["b"])[0])
                                                          + abs(center(t[1]["a"])[1] - center(t[1]["b"])[1]), t[0]))
    used_ports: set = set()
    routes, missed = [], []
    for _, ln in links:
        a, b = ln["a"], ln["b"]
        sp = [p for p in ports[a] if (a, p[0], p[1]) not in used_ports]
        gp = [p for p in ports[b] if (b, p[0], p[1]) not in used_ports]
        saved = router.obs
        router.obs = [o for o in saved if o not in (own[a], own[b])] + [
            (boxes[k]["x"] + 0.5, boxes[k]["y"] + 0.5, boxes[k]["w"] - 1, boxes[k]["h"] - 1) for k in (a, b)]
        router._free = {}
        got = router.route(sp, gp) if sp and gp else None
        router.obs, router._free = saved, {}
        if not got:
            missed.append(ln)
            continue
        pts, si, gi = got
        router.occupy(pts)
        used_ports.add((a, sp[si][0], sp[si][1]))
        used_ports.add((b, gp[gi][0], gp[gi][1]))
        routes.append({"a": a, "b": b, "pts": _simplify(pts), "stated": ln["stated"], "directed": ln["directed"], "by": ln["by"],
                       "text": "・".join(ln["what"])})

    # 札: 自分の線のそばで、箱・ほかの札・どの線にも重ならない所
    lines = []
    for r in routes:
        for p, q in zip(r["pts"], r["pts"][1:]):
            lines.append((min(p[0], q[0]) - 0.6, min(p[1], q[1]) - 0.6, abs(p[0] - q[0]) + 1.2, abs(p[1] - q[1]) + 1.2))
    solid = [(b["x"] - 1, b["y"] - 1, b["w"] + 2, b["h"] + 2) for b in boxes.values()] + [title, scope_label]
    for x, y, w, h in (scope, (fx, frame_y, fw, frame_h)):   # 枠の線の上にも札を置かない
        solid += [(x, y - 1, w, 2), (x, y + h - 1, w, 2), (x - 1, y, 2, h), (x + w - 1, y, 2, h)]
    placed: list = []
    labels, marks = [], []
    size = max(MIN_TEXT, fs - 1)
    icon_w = fs * 1.4

    def candidates(pts, w, h):
        segs = sorted(zip(pts, pts[1:]), key=lambda s: -(abs(s[0][0] - s[1][0]) + abs(s[0][1] - s[1][1])))
        for p, q in segs:
            for t in (0.5, 0.3, 0.7, 0.15, 0.85, 0.0, 1.0):
                if p[1] == q[1]:
                    cx = p[0] + (q[0] - p[0]) * t
                    for dy in (-h - 1.5, 1.5):
                        if t == 0.5:   # 隙間が狭い所は、線の端にそろえる
                            yield (min(p[0], q[0]) + 1.5, p[1] + dy, w, h)
                            yield (max(p[0], q[0]) - w - 1.5, p[1] + dy, w, h)
                        yield (cx - w / 2, p[1] + dy, w, h)
                        if t in (0.0, 1.0):
                            yield (cx - w - 2 if q[0] < p[0] else cx + 2, p[1] + dy, w, h)
                else:
                    cy = p[1] + (q[1] - p[1]) * t
                    for dx in (2.5, -w - 2.5):
                        yield (p[0] + dx, cy - h / 2, w, h)

    def try_place(r, texts, icon):
        w = max(measure(t, size) for t in texts) + (icon_w if icon else 0) + 4
        h = size * 1.25 * len(texts) + 2
        for c in candidates(r["pts"], w, h):
            if c[0] < 0 or c[1] < 0 or c[0] + c[2] > W or c[1] + c[3] > bottom + fs:
                continue
            if not _hit(c, solid) and not _hit(c, placed) and not _hit(c, lines):
                return c
        return None

    order = sorted(range(len(routes)), key=lambda i: sum(abs(p[0] - q[0]) + abs(p[1] - q[1])
                                                          for p, q in zip(routes[i]["pts"], routes[i]["pts"][1:])))
    for i in order:
        r = routes[i]
        if not r["text"]:
            continue
        icon = BY_GLYPH.get(r["by"])
        variants = [[r["text"]]]
        for width in (max(gap_x - fs, fs * 5), fs * 5.2):
            v = _wrap(r["text"], width - (icon_w if icon else 0), size, measure)
            if v not in variants and len(v) <= 3:
                variants.append(v)
        for use_icon, texts in itertools.product((icon, None) if icon else (None,), variants):   # 印つきで入らなければ字だけ
            c = try_place(r, texts, use_icon)
            if c:
                placed.append(c)
                labels.append({"route": i, "x": c[0], "y": c[1], "w": c[2], "h": c[3], "lines": texts,
                               "by": r["by"] if use_icon else "", "mark": None})
                break
        else:   # 札が入らない所は番号にして、図の下に並べる
            no = len(marks) + 1
            mark = chr(0x2460 + no - 1) if no <= 20 else f"({no})"
            marks.append((mark, r["text"]))
            c = try_place(r, [mark], None)
            if c:
                placed.append(c)
                labels.append({"route": i, "x": c[0], "y": c[1], "w": c[2], "h": c[3], "lines": [mark], "by": "", "mark": mark})
            else:
                missed.append({"a": r["a"], "b": r["b"], "what": [r["text"]], "label_only": True})
    return {"W": W, "H": bottom + fs * 0.4, "fs": fs, "label_size": size, "frame": (fx, frame_y, fw, frame_h), "scope": scope, "title": title,
            "scope_label": scope_label, "boxes": list(boxes.values()), "routes": routes, "labels": labels, "marks": marks,
            "missed": missed}


def quality(g: dict) -> tuple:
    """配置の悪さ（小さいほど良い）: 引けない線・番号にした札・交わり・高さ。"""
    cross = 0
    segs = [(i, p, q) for i, r in enumerate(g["routes"]) for p, q in zip(r["pts"], r["pts"][1:])]
    for (i, a, b), (j, c, d) in itertools.combinations(segs, 2):
        if i == j:
            continue
        h, v = ((a, b), (c, d)) if a[1] == b[1] else ((c, d), (a, b))
        if h[0][1] == h[1][1] and v[0][0] == v[1][0] and min(h[0][0], h[1][0]) < v[0][0] < max(h[0][0], h[1][0]) \
                and min(v[0][1], v[1][1]) < h[0][1] < max(v[0][1], v[1][1]):
            cross += 1
    return (len(g["missed"]), len(g["marks"]), cross, g["H"])


def best_layout(m: dict, *, W: float, fs: float, measure, cols_list=None, max_h: float | None = None, gaps=(4.4, 3.4, 6.0),
                **kw) -> dict:
    """列の数と線の隙間を変えて一番読みやすい配置を選ぶ。max_h を渡すと、その高さに入る配置を先に選ぶ。"""
    n = len(m["procs"])
    cols_list = cols_list or ([1] if n == 1 else [2] if n <= 4 else [3, 2] if n <= 6 else [3, 4])
    best = None
    for k, cols in itertools.product(gaps, cols_list):
        g = layout(m, W=W, fs=fs, measure=measure, cols=cols, gap_y=fs * k, **kw)
        over = max(0.0, g["H"] - max_h) if max_h else 0.0
        q = quality(g)
        score = (over > 0, q[0], q[1] * 3 + q[2], over, g["H"])
        if best is None or score < best[0]:
            best = (score, g)
        if score[:3] == (False, 0, 0):   # 引けない線・番号・交わりが無く高さに入れば、ほかは試さない
            break
    return best[1]


def split_pages(m: dict, k: int) -> list[dict]:
    """業務を並び順に k 枚に分けたモデル。別の枚の業務とのつながりは、名前だけの箱（ghost）で残す。

    枚ごとの業務の数の差は 1 まで。割り切れないときにどの枚を 1 つ多くするかは、別の枚の業務の箱も足した数がそろう方にする。
    """
    ids = [p["id"] for p in m["procs"]]
    k = max(1, min(k, len(ids)))
    size, rest = divmod(len(ids), k)

    def cut(big: tuple) -> list[list[str]]:
        out, at = [], 0
        for i in range(k):
            step = size + (1 if i in big else 0)
            out.append(ids[at:at + step])
            at += step
        return out

    def unevenness(chunks: list) -> tuple[int, int]:
        drawn = []
        for c in chunks:
            far = {x for ln in m["links"] if ln["a"] in c or ln["b"] in c for x in (ln["a"], ln["b"]) if x in set(ids) - set(c)}
            drawn.append(len(c) + len(far))
        return max(drawn) - min(drawn), max(drawn)

    chunks = min((cut(big) for big in itertools.islice(itertools.combinations(range(k), rest), 2000)), key=unevenness)
    where = {p: i for i, c in enumerate(chunks) for p in c}
    nm = names(m)
    out = []
    for i, chunk in enumerate(chunks):
        links = [ln for ln in m["links"] if ln["a"] in chunk or ln["b"] in chunk]
        far = _uniq(x for ln in links for x in (ln["a"], ln["b"]) if x in where and x not in chunk)
        used = {x for ln in links for x in (ln["a"], ln["b"])}
        procs = [p for p in m["procs"] if p["id"] in chunk]
        procs += [{"id": x, "name": nm[x], "actors": [], "places": [], "uses_system": False, "next": [],
                   "ghost": f"{where[x] + 1} 枚目の業務"} for x in far]
        out.append({**m, "procs": procs, "links": links, "orgs": [o for o in m["orgs"] if o["key"] in used],
                    "systems": [s for s in m["systems"] if s["key"] in used], "page": (i + 1, len(chunks))})
    return out
