"""doc_map — 成果物どうしの関連の図（横軸 = フェーズ、文書の箱を「内容が次の文書に引き継がれる」矢印でつなぐ）。

オーナー指摘 2026-12-20: 成果物一覧に文書の関連の図（70）。各スライドの文書に「この成果物の位置づけ」の頁（71）。
位置づけの図は全部の文書で同じ 1 枚（103）。箱は書類の形、線は左 → 右と真下だけ（104）。

- 関連は目録（docs/documents.yaml）の各文書の `feeds` に持つ: `feeds: [DOC-R02]` か `feeds: [{to: DOC-R02, what: 業務要件から機能要件を起こす}]`
  （`late: true` は図の並びを了承した後に足した線。引くが、並びを決める計算には入れない）
- フェーズは文書の `phase`。無ければ成果物 ID の工程の文字から（目録の legend.phases の `letters`）。
  横軸はフェーズの名前（提案 → プロジェクト計画 → 要件定義 → 基本設計 → 詳細設計 → 実装 → テスト → 移行 → 運用保守。オーナー 2026-12-20）。
  上の帯に全部のフェーズを矢羽根で並べ、文書の無いフェーズは列にしない。分けた版（`split_of` を持つ文書。サブシステム別の版）は、もとの版の箱に含める
  `phase: 横断` の文書（用語集・問合せ一覧・決定の記録など）は列に置かず、図の下の帯に並べる（矢印は引かない）。
  作る工程は決まっているが終わりまで直して使う一覧は、`map_phase: 横断` で図の置き場所だけを帯にする
- 案件の入力の文書（RFP など）は project.yaml の `inputs`（`{id, label, name, file, feeds}`）。「提案」の列に点線の箱で置く
- 図は 1 種類（tools/doc_map_grid.py）。横 = フェーズ、縦 = 分野の升目に置き、画面・スライド・Excel の画像のどれでも全体が 1 枚に入る。
  各文書の位置づけでも同じ絵で、違うのはその文書の強調だけ（103）
- 分野（図の縦）は、文書の `map_area` → 目録の legend.map_areas（無ければ下の DEFAULT_AREAS）の順で決まる
- 図に出さない文書: 廃止・作らない文書・`supplement: true`（補足資料。99）・含める先の指定の無い `map: false`。
  含める先（`map_with`・`each.list` の順）のある `map: false` の文書は、その箱に含めて箱の数に数える。先が図の箱でなければ先の先をたどり、
  着かなければ自分の箱で出す（作る文書は黙って消さない）
- 箱は書類の形（1 冊）か重ねた書類の形（2 冊以上を含む箱）。線を引かないつながり（後ろ向きなど）は、文と関連の一覧の表に書く
- 箱の文字は「…」で切らない（折り返して箱を高くする）
- このファイルは目録から図の中身（`model`）と文を作る所まで。配置と描画は tools/doc_map_grid.py と render_slides の `draw_doc_map`
"""
from __future__ import annotations

import functools
import pathlib
import re
import unicodedata

import line_breaks as LB
import tailor

CROSS = "横断"
INPUT = "提案"     # 案件の入力（RFP など）を置く列。提案のフェーズの成果物（見積・提案書）と同じ列
SUB_MARK = "\x02"  # 分けた版の列（もとのフェーズ ＋ この印 ＋ split_label）。見出しはもとのフェーズとまとめる
# 目録に legend.phases が無いときは、汎用版の目録の原本（フェーズの原本。tools/wbs_phases.py と同じ所）の列
CATALOG_FILE = pathlib.Path(__file__).resolve().parent.parent / "docs/documents.yaml"


def default_phases() -> list[dict]:
    import source_yaml as yaml
    if not CATALOG_FILE.exists():   # 道具だけを写した所（指紋の試験など）では目録が無い
        return []
    cat = yaml.safe_load(CATALOG_FILE.read_text(encoding="utf-8")) or {}
    return [p if isinstance(p, dict) else {"name": str(p), "letters": []} for p in ((cat.get("legend") or {}).get("phases") or [])]


DEFAULT_PHASES = default_phases()   # 目録に横軸が無いときの既定（汎用版の目録のフェーズの原本）

# 図の縦（分野）。目録の legend.map_areas で替えられる。ids（名指し）→ letters（ID の工程の文字）→ default の順に当てる
DEFAULT_AREAS = [
    {"name": "PJ 管理", "letters": ["P"], "ids": ["RFP", "DOC-R12", "DOC-R13"]},
    {"name": "業務と機能", "letters": ["R", "D", "X"], "default": True},
    {"name": "データと移行", "ids": ["DOC-R04", "DOC-R05", "DOC-R06", "DOC-R14", "DOC-D04", "DOC-D05", "DOC-D06", "DOC-D17", "DOC-P03", "DOC-P06",
                              "DOC-T05", "DOC-T11"]},
    {"name": "テスト", "letters": ["T"]},
    {"name": "基盤", "letters": ["I"], "ids": ["DOC-R11-IPA"]},
]

FIT = 1.04         # 名前を 1 行に入れる幅のゆとり（スライドの検査 render_slides.est_lines と同じ。ちょうどの幅だと検査は 2 行と見る）
# 書類の形（PowerPoint の flowChartDocument）の寸法（幅・高さの割合）。
# text: 字を置く所（左・右・上・下）、right / left: 線を出し入れできる辺の範囲（高さの割合）、bottom: 下辺の中央（x, y）
SHAPE = {"text": (0.0, 1.0, 0.0, 0.802), "right": (0.12, 0.72), "left": (0.12, 0.84), "bottom": (0.5, 0.933)}
# 図形の輪郭（21600 四方の座標。OOXML の presetShapeDefinitions と同じ）。("M", x, y) / ("L", x, y) / ("C", x1, y1, x2, y2, x, y) / ("Z",)
OUTLINE = [("M", 0, 0), ("L", 21600, 0), ("L", 21600, 17322), ("C", 10800, 17322, 10800, 23922, 0, 20172), ("Z",)]


def _cw(ch: str) -> float:
    if unicodedata.east_asian_width(ch) in ("W", "F", "A"):
        return 1.0
    if ch.isupper():
        return 0.72
    if ch.isdigit():
        return 0.62
    return 0.32 if ch == " " else 0.55


def text_w(s: str, pt: float) -> float:
    return sum(_cw(c) for c in str(s)) * pt


def wrap(s: str, width: float, pt: float) -> list[str]:
    """箱の幅で折り返す（切らない）。日本語も英数も、語の途中では折らない。"""
    return LB.mend(str(s), by_width(s, width, pt), width, functools.partial(text_w, pt=pt), f"doc_map:{pt}") or [""]


def by_width(s: str, width: float, pt: float) -> list[str]:
    """字の幅だけで折った行。関連図の格子（doc_map_grid.py）が、箱の高さになる行の数を数えるのに使う（切れ目は格子が語の辞書で選び直す）。"""
    out, cur, w = [], "", 0.0
    toks = re.findall(r"（[^（）]{1,6}）|[A-Za-z0-9][A-Za-z0-9.\-_/]*|.", str(s))   # 短い括弧書き（「（8 種）」など）は途中で折らない
    for tok in [c for t in toks for c in ([t] if text_w(t, pt) <= width else t)]:   # 1 行に入らない語は、はみ出させずに途中で折る
        tw = text_w(tok, pt)
        if cur and w + tw > width:
            carry = ""
            if len(cur) > 1 and (tok in "）」』、。・ー" or cur[-1] in "（「『"):   # 閉じ括弧・句読点・長音を行の頭に、開き括弧を行の終わりに置かない（前の 1 字と一緒に次の行へ）
                cur, carry = cur[:-1], cur[-1]
            out.append(cur.rstrip())
            cur, w = carry, text_w(carry, pt)
            if tok == " ":
                continue
        cur += tok
        w += tw
    if cur.strip():
        out.append(cur.rstrip())
    return out or [""]


# ---------------------------------------------------------------- 目録から
def phases(catalog: dict) -> list[dict]:
    lg = (catalog or {}).get("legend") or {}
    ph = lg.get("phases")
    if isinstance(ph, list) and ph:
        return [p if isinstance(p, dict) else {"name": str(p), "letters": []} for p in ph]
    return default_phases()


def areas(catalog: dict) -> list[dict]:
    """分野の並び（図の上から）。"""
    a = ((catalog or {}).get("legend") or {}).get("map_areas")
    got = [x for x in a if isinstance(x, dict) and x.get("name")] if isinstance(a, list) else []
    return got or DEFAULT_AREAS


def area_of(d: dict, ars: list[dict]) -> str:
    """文書の分野: 文書の map_area → ids の名指し → ID の工程の文字（letters）→ default の分野 → 先頭。"""
    names = [str(a["name"]) for a in ars]
    if d.get("map_area") in names:
        return str(d["map_area"])
    i = str(d.get("split_of") or d.get("id") or "")
    m = re.match(r"DOC-([A-Z])", i)
    for hit in (lambda a: i in (a.get("ids") or []), lambda a: m and m.group(1) in (a.get("letters") or []), lambda a: a.get("default")):
        for a in ars:
            if hit(a):
                return str(a["name"])
    return names[0]


def phase_of(d: dict, phs: list[dict]) -> str:
    """図での置き場所。map_phase は図だけに効く（phase はレビュー指摘表や承認者の欄も見る）。"""
    if d.get("map_phase") or d.get("phase"):
        return str(d.get("map_phase") or d["phase"])
    m = re.match(r"DOC-([A-Z])", str(d.get("id", "")))
    letter = m.group(1) if m else ""
    for p in phs:
        if letter in (p.get("letters") or []):
            return str(p["name"])
    return CROSS


def short_name(d: dict) -> str:
    """箱に入れる名前。目録の map_name → file_name（_ を空白に）→ name（括弧書きを外す）。"""
    if d.get("map_name"):
        return str(d["map_name"])
    if d.get("file_name"):
        return str(d["file_name"]).replace("_", " ")
    return re.sub(r"（.*?）|\(.*?\)", "", str(d.get("name", ""))).strip()


def _feeds(v) -> list[dict]:
    out = []
    for x in v or []:
        if isinstance(x, dict) and x.get("to"):
            out.append({"to": str(x["to"]), "what": str(x.get("what") or "")})
        elif isinstance(x, str):
            out.append({"to": x, "what": ""})
    return out


def _late(f) -> bool:
    """並びを了承した後に足した線（`late: true`）。並びを決める計算には入れず、図には引く。"""
    return isinstance(f, dict) and bool(f.get("late"))


def _hidden(d: dict) -> bool:
    """図に箱を出さない文書（廃止・map: false・補足資料）。"""
    return d.get("status") == "廃止" or d.get("map") is False or bool(d.get("supplement")) or tailor.excluded(d)


def _partners(d: dict) -> list[str]:
    """map: false の文書を含める先の候補（目録で決めた map_with の文書 → 個別の設計書の一覧）。一覧を先にすると、詳細設計の文書が基本設計の列の箱に入る。"""
    ea = d.get("each") if isinstance(d.get("each"), dict) else {}
    return [str(x) for x in (d.get("map_with"), ea.get("list")) if x]


def _placing(every: list[dict], boxes: set[str]) -> tuple[dict[str, str], set[str]]:
    """含める先のある map: false の文書の置き場所: ({文書: 含める箱}, 自分の箱で出す文書)。boxes: 図の箱になる文書。
    含める先が図の箱でなければ、その文書の含める先をたどる。どの候補も箱に着かなければ自分の箱で出す（黙って消さない）。"""
    by = {str(d["id"]): d for d in every}

    def reach(i, seen):
        if i in boxes:
            return i
        if i in seen or i not in by:
            return ""
        seen.add(i)
        return next((got for p in _partners(by[i]) if (got := reach(p, seen))), "")
    todo = [d for d in every if d.get("map") is False and _partners(d) and not d.get("supplement") and d.get("status") != "廃止" and not tailor.excluded(d)]
    held = {str(d["id"]): got for d in todo if (got := next((g for p in _partners(d) if (g := reach(p, {str(d["id"])}))), ""))}
    own: set[str] = set()
    for d in todo:   # 残りは自分の箱。先に自分の箱になった文書が含める先なら、そこに含める
        i = str(d["id"])
        if i not in held:
            got = next((held.get(p, p) for p in _partners(d) if p in own or p in held), "")
            if got:
                held[i] = got
            else:
                own.add(i)
    return held, own


def _notes(every: list[dict], inputs: set[str], phs: list[dict], ars: list[dict]) -> list[str]:
    """目録の書き方で、図が思った所に置けなかったもの（render の警告に出す）。"""
    names, letters = {str(a["name"]) for a in ars}, {x for p in phs for x in p.get("letters") or []}
    ids = {str(d["id"]) for d in every} | inputs
    out = []
    for d in every:
        i = str(d["id"])
        if d.get("status") == "廃止" or d.get("supplement") or tailor.excluded(d):
            continue
        if d.get("map") is False:
            out += [f"関連の図: {i} の含める先 {p} は目録に無い" for p in _partners(d) if p not in ids]
            continue
        if d.get("map_area") and d["map_area"] not in names:
            out.append(f"関連の図: {i} の map_area「{d['map_area']}」は図の分野に無い（ID で決まる分野に置いた）")
        m = re.match(r"DOC-([A-Z])", i)
        if not (d.get("map_phase") or d.get("phase")) and (not m or m.group(1) not in letters):
            out.append(f"関連の図: {i} は工程が分からない（phase も ID の工程の文字の決まりも無い）。図の下の帯に置いた")
    return out


def model(catalog: dict, inputs: list[dict] | None = None) -> dict:
    """図の中身。{phases: [列], docs: {ID: {...}}, order: [ID], edges: [{from, to, what}], cross: [ID],
    members: {箱: [(ID, 名前)]}, box_of: {ID: 箱}, areas: [分野], links: [{from, to, what}], names: {ID: 名前}, phase_of: {ID: フェーズ}}。
    links は目録のつながりの全部（文と一覧の表に使う。箱に含めた文書も自分の ID）、edges は図に引く線（箱どうし。同じ相手へは 1 本）。
    廃止・map: false・補足資料（supplement）の文書は箱にしない。map: false で含める先（map_with・each.list）のある文書は、着いた箱に含める
    （箱の数に数え、2 冊以上の箱は重ねた書類の形）。列は目録のフェーズ全部。notes は警告に出す文。"""
    phs, ars = phases(catalog), areas(catalog)
    settled = set(((catalog or {}).get("legend") or {}).get("map_settled") or [])
    named = set(((catalog or {}).get("legend") or {}).get("map_keep") or [])   # 図でほかの箱に含めない主な文書
    every = [d for d in (catalog or {}).get("documents") or [] if isinstance(d, dict) and d.get("id")]
    old = [d for d in every if d.get("id") in settled]
    late = any(_late(f) for d in old for f in d.get("feeds") or [])
    settled_model = None   # 了承の並びの分だけの中身（後から足した文書と線を除く）
    if old and (len(old) < len(every) or late):
        settled_model = model(dict(catalog, documents=[dict(d, feeds=[f for f in d.get("feeds") or [] if not _late(f)]) for d in old]), inputs)
    early = None   # 後で足した線を除いた中身（スライドの列の幅は、これを組んだ形のままにする）
    if any(_late(f) for d in every for f in d.get("feeds") or []):
        early = model(dict(catalog, documents=[dict(d, feeds=[f for f in d.get("feeds") or [] if not _late(f)]) for d in every]), inputs)
    docs, order = {}, []
    after: dict[str, str] = {}   # 分けた版の列 → 右隣に置くもとのフェーズ
    for x in inputs or []:
        if isinstance(x, dict) and x.get("id"):
            i = str(x["id"])
            docs[i] = {"id": i, "name": str(x.get("name") or x.get("label") or i), "short": str(x.get("label") or x.get("name") or i),
                       "sub": str(x.get("name") or "") if x.get("label") else "", "phase": INPUT,
                       "feeds": _feeds(x.get("feeds")), "input": True, "area": area_of(x, ars)}
            order.append(i)
    inside, own = _placing(every, set(order) | {str(d["id"]) for d in every if not _hidden(d)})
    for d in every:
        i = str(d["id"])
        if _hidden(d) and i not in own:
            continue
        base = ph = phase_of(d, phs)
        if d.get("split_of") and ph != CROSS:   # 分けた版（サブシステム別の版。tools/subsystems.py）は、もとのフェーズの右隣の列に並べる
            ph = base + SUB_MARK + str(d.get("split_label") or "分けた版")
            after[ph] = base
        docs[i] = {"id": i, "name": str(d.get("name", i)), "short": short_name(d), "sub": i, "phase": ph, "base_phase": base,
                   "feeds": _feeds(d.get("feeds")), "input": False, "split_of": str(d.get("split_of") or ""),
                   "group": str(d.get("map_group") or ""), "area": area_of(d, ars), "keep": bool(d.get("map_keep")) or str(d.get("id")) in named}
        order.append(i)
    box_of = {i: i for i in order}
    members = {i: [(i, docs[i]["name"])] for i in order}
    held = {}
    for d in every:   # map: false の文書は含める箱に入れる
        i = str(d["id"])
        if i in inside:
            box_of[i] = inside[i]
            held[i] = d
            members[inside[i]].append((i, str(d.get("name", i))))
    for i in order:
        docs[i]["multi"] = len(members[i]) > 1
    feeds = {**{i: docs[i]["feeds"] for i in order}, **{i: _feeds(d.get("feeds")) for i, d in held.items()}}
    links = [{"from": a, "to": f["to"], "what": f["what"]} for a, fs in feeds.items() for f in fs if f["to"] in box_of]
    lines: dict[tuple, list[str]] = {}
    for e in links:
        a, b = box_of[e["from"]], box_of[e["to"]]
        if a != b and CROSS not in (docs[a]["phase"], docs[b]["phase"]):
            got = lines.setdefault((a, b), [])
            if e["what"] and e["what"] not in got:
                got.append(e["what"])
    edges = [{"from": a, "to": b, "what": "・".join(w)} for (a, b), w in lines.items()]
    names = [p["name"] for p in phs]
    used = {docs[i]["phase"] for i in order}
    split_cols = {n: sorted(c for c, b in after.items() if b == n and c in used) for n in names}
    cols = ([INPUT] if INPUT in used and INPUT not in names else []) + [c for n in names for c in [n] + split_cols[n]]
    cols += sorted(used - set(cols) - {INPUT, CROSS})
    return {"phases": cols, "docs": docs, "order": order, "edges": edges, "members": members, "box_of": box_of,
            "links": links, "names": {**{i: docs[i]["name"] for i in order}, **{i: str(d.get("name", i)) for i, d in held.items()}},
            "phase_of": {**{i: docs[i]["phase"] for i in order}, **{i: phase_of(d, phs) for i, d in held.items()}},
            "areas": [str(a["name"]) for a in ars], "cross": [i for i in order if docs[i]["phase"] == CROSS], "settled": settled_model, "early": early,
            "notes": _notes(every, {i for i in order if docs[i]["input"]}, phs, ars)}


def fold(m: dict, to: dict[str, str]) -> dict:
    """to の文書（左）を、相手の箱（右）に含めた中身。線は相手の箱につなぐ（同じ箱どうしの線と、重なる線は 1 本にする）。"""
    if not to:
        return m
    at = lambda i: to.get(i, i)
    members = {i: list(m["members"][i]) for i in m["order"] if i not in to}
    for i in to:
        members[to[i]] += m["members"][i]
    edges, seen = [], set()
    for e in m["edges"]:
        k = (at(e["from"]), at(e["to"]))
        if k[0] != k[1] and k not in seen:
            seen.add(k)
            edges.append({"from": k[0], "to": k[1], "what": e["what"]})
    return dict(m, docs={i: dict(d, multi=len(members[i]) > 1) for i, d in m["docs"].items() if i not in to}, members=members, edges=edges,
                order=[i for i in m["order"] if i not in to], cross=[i for i in m["cross"] if i not in to],
                box_of={a: at(b) for a, b in m["box_of"].items()})


def folded(m: dict) -> dict:
    """図に描く形: 分けた版（サブシステム別の版）を、もとの版の箱に含める（分ける数だけ箱が増えて 1 枚に入らなくなるのを防ぐ）。"""
    to = {i: d["split_of"] for i, d in m["docs"].items() if d.get("split_of") in m["docs"]}
    return dict(fold(m, to), phases=[p for p in m["phases"] if SUB_MARK not in p]) if to else m


def backward(m: dict) -> list[dict]:
    """後ろ向きのつながり（受ける文書の列が、渡す文書の列より左）。図に線を引かない。箱は作る工程の列に置く決まりなので、
    残れば目録の phase の誤りの印（親の決定 104。render が件数と一覧を出す）。"""
    ci = {p: k for k, p in enumerate(m["phases"])}
    return [e for e in m["edges"] if ci.get(m["docs"][e["to"]]["phase"], 0) < ci.get(m["docs"][e["from"]]["phase"], 0)]


def neighbors(m: dict, doc_id: str) -> tuple[list[dict], list[dict]]:
    """(この文書が受け取る元, この文書が渡す先)。各 {id, name, what}。"""
    prev = [{"id": e["from"], "name": m["names"][e["from"]], "what": e["what"]} for e in m["links"] if e["to"] == doc_id]
    nxt = [{"id": e["to"], "name": m["names"][e["to"]], "what": e["what"]} for e in m["links"] if e["from"] == doc_id]
    return prev, nxt


def position_text(m: dict, doc_id: str, what: bool = True, names: bool = True, phase: bool = True, note: bool = True) -> list[str]:
    """位置づけの頁の文（2〜5 文）。何を受けて何に渡すか（線を引かないつながりも含む）と、図の読み方。
    what=False は引き継ぐものを、phase=False はフェーズの文を、note=False は図の読み方の文を省く（スライドは図の高さを空けるため）。
    names=False は 3 つ以上の相手を名前で並べず数で言う（それでも図が入らないスライドのため）。"""
    d = m["docs"].get(doc_id)
    if not d:
        return []
    prev, nxt = neighbors(m, doc_id)

    def say(xs, verb):
        if not names and len(xs) > 2:
            return f"{len(xs)} つの成果物" + verb
        parts = [f"{x['name']}" + (f"（{x['what']}）" if x["what"] and what else "") for x in xs]
        return "、".join(parts) + verb
    sub = d["phase"].split(SUB_MARK)[1] if SUB_MARK in d["phase"] else ""
    out = [f"この文書は{d.get('base_phase') or head_name(d['phase'])}のフェーズの成果物" + (f"（{sub}の版）" if sub else "") + "である。"
           if d["phase"] != CROSS and not d.get("input") else "この文書はフェーズをまたいで使う成果物である。"] if phase else []
    out.append(("この文書は、" + say(prev, "を受けて作る。")) if prev else "この文書は、案件の最初に作る（前の成果物を受けない）。")
    out.append(("内容は、" + say(nxt, "へ引き継ぐ。")) if nxt else "この文書の内容を受ける次の成果物は、目録にまだ無い。")
    split = d.get("split_of") if d.get("split_of") in m["docs"] else ""
    return out + (figure_note("この文書", m["docs"][split]["name"] if split else "") if note else [])


def figure_note(subject: str, box: str = "") -> list[str]:
    """位置づけの図の読み方の文（どれも「図の」で始める。図の無い所〈Excel〉では呼ぶ側が外せる）。全部の文書で同じ形（103）。
    subject は図の中心の文書（「この文書」）。box: 中心の文書が自分の箱を持たないときの、含める箱の名前。"""
    head = f"図の太い枠が{subject}" + (f"を含める箱「{box}」" if box else "") + "（図は成果物全体の流れで、全部の文書で同じ）。"
    return [head]   # 線の意味は図の下に書く（画面は図の説明、スライドは下の帯）


def head_name(p: str) -> str:
    """列の見出しに出すフェーズの名前（分けた版の列は、もとのフェーズの名前）。"""
    return p.split(SUB_MARK)[0]


def about_sentences(d: dict, inputs=()) -> list[tuple[str, str]]:
    """冒頭の「この文書について」の段落: [(見出し, 文)]。目録の purpose（目的）・summary（概要）・readers（読む人）、作成者・レビュー者・承認者と、
    根拠の表し方（入力の文書の短い名前が何を指すか）。HTML・PowerPoint で同じ文。"""
    out = []
    if d.get("purpose"):
        out.append(("目的", str(d["purpose"]).strip()))
    if d.get("summary"):
        out.append(("概要", f"この文書に書いてあるのは、{str(d['summary']).strip().rstrip('。').replace('。', '、')}である。"))
    rd = [r for r in d.get("readers") or [] if isinstance(r, dict) and r.get("who")]
    if rd:
        out.append(("読む人", "".join(f"{r['who']}は、{str(r.get('why') or '内容を確かめる').rstrip('。')}ために読む。" for r in rd)))
    out += [(str(h), str(t)) for h, t in d.get("byline") or []]   # 作成者・レビュー者・承認者（revisions.byline。生成器が入れる）
    ins = [x for x in inputs if isinstance(x, dict) and x.get("name")]
    if ins:
        how = ("根拠は ID で示す。ID が何の番号かは「ID の読み方」にある。" if d.get("builtin") == "onboarding" else   # 案件概要は ID をそのまま出す
               "根拠は文書の名前と節・頁で示す。決定の記録・問合せ一覧などの一覧は「No.」（その一覧の ID の番号）で示す。")
        out.append(("根拠の表し方", how
                    + "".join(f"「{x['label']}」は「{x['name']}」を指す。" for x in ins)))
    return out



# ---------------------------------------------------------------- 書類の形
def outline(x: float, y: float, w: float, h: float, steps: int = 12) -> list[tuple[float, float]]:
    """書類の形の輪郭を折れ線（点の並び）にする（PNG 用）。曲線は steps 本の線分に分ける。"""
    pts: list[tuple[float, float]] = []
    for op in OUTLINE:
        if op[0] in ("M", "L"):
            pts.append((op[1], op[2]))
        elif op[0] == "C":
            p0, (x1, y1, x2, y2, x3, y3) = pts[-1], op[1:]
            for k in range(1, steps + 1):
                t = k / steps
                u = 1 - t
                pts.append((u ** 3 * p0[0] + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3 * x3,
                            u ** 3 * p0[1] + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3 * y3))
    return [(x + w * px / 21600, y + h * py_ / 21600) for px, py_ in pts]


def svg_path(x: float, y: float, w: float, h: float) -> str:
    """書類の形の SVG の path の d。"""
    def P(px, py_):
        return f"{x + w * px / 21600:.1f},{y + h * py_ / 21600:.1f}"
    return " ".join("Z" if op[0] == "Z" else op[0] + " ".join(P(op[k], op[k + 1]) for k in range(1, len(op), 2)) for op in OUTLINE)


def _font_file(family: str) -> tuple[str, int] | None:
    """字体のファイル（fc-match）。見つからなければ None（そのときは画像を作らない）。"""
    import shutil
    import subprocess
    if not shutil.which("fc-match"):
        return None
    for fam in (family, "BIZ UDPGothic", "Noto Sans CJK JP", "IPAexGothic", "sans-serif:lang=ja"):
        r = subprocess.run(["fc-match", "-f", "%{file}\t%{index}\t%{lang}", f"{fam}:lang=ja"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            f, idx, lang = (r.stdout.split("\t") + ["", "", ""])[:3]
            if "ja" in lang and pathlib.Path(f).exists():
                return f, int(idx or 0)
    return None
