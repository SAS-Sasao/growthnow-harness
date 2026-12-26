"""doc_map — 成果物どうしの関連の図（横軸 = フェーズ、文書の箱を「内容が次の文書に引き継がれる」矢印でつなぐ）。

オーナー指摘 2026-12-20: 成果物一覧に文書の関連の図（70）。各スライドの文書に「この成果物の位置づけ」の頁（71）。
位置づけの図は全部の文書で同じ 1 枚（103）。箱は書類の形、線は左 → 右と真下だけ（104）。

- 関連は目録（docs/documents.yaml）の各文書の `feeds` に持つ: `feeds: [DOC-R02]` か `feeds: [{to: DOC-R02, what: 業務要件から機能要件を起こす}]`
- フェーズは文書の `phase`。無ければ成果物 ID の工程の文字から（目録の legend.phases の `letters`）。
  横軸はフェーズの名前（提案 → プロジェクト計画 → 要件定義 → 基本設計 → 詳細設計 → 実装 → テスト → 移行 → 運用保守。オーナー 2026-12-20）。
  文書の無いフェーズは見出しだけの細い列にする。
  分けた版（`split_of` を持つ文書。サブシステム別の版）は、詳しい図ではもとのフェーズの右隣に列を立て（見出しはもとのフェーズと 1 つ）、
  まとめた図ではもとの版の箱にまとめる
  `phase: 横断` の文書（用語集・問合せ一覧・決定の記録など）は列に置かず、図の下の帯に並べる（矢印は引かない）
- 案件の入力の文書（RFP など）は project.yaml の `inputs`（`{id, label, name, file, feeds}`）。「提案」の列に点線の箱で置く
- 図は 2 つ: 詳しい図（`model`。成果物一覧の HTML と Excel）と、まとめた図（`compact`。各文書の位置づけ。全部の文書で同じ絵で、
  違うのはその文書の箱の強調だけ）。まとめた図は、目録の `map_group` が同じ文書を 1 つの箱（重ねた書類の形）にまとめる
- 図に出さない文書: 廃止・`map: false`（`map_with` か `each.list` の相手の箱に含め、箱の数に数える）・`supplement: true`（補足資料。99）
- 箱は書類の形（1 冊）か重ねた書類の形（2 冊以上をまとめた箱）。線は、前のフェーズの箱の右辺 → 後のフェーズの箱の左辺と、
  同じフェーズの中の箱の下辺 → 真下の箱の上辺だけ。後ろ向き（後のフェーズ → 前のフェーズ）と、同じ列で真下でないつながりは線にしない
  （文と関連の一覧の表にはある）。行の高さをそろえ、同じ行の箱どうしは水平の直線で結ぶ
- 配置（`layout`）は座標の一覧を返し、HTML（`svg`。拡大縮小する SVG）・Excel（`png`）・PowerPoint（render_slides の
  `draw_doc_map`）が同じ配置を描く。単位は pt
- 箱の文字は「…」で切らない（折り返して箱を高くする）。名前が主、ID は灰色の 2 行目
"""
from __future__ import annotations

import html
import itertools
import pathlib
import re
import unicodedata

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

# 配置の寸法（pt）。PowerPoint の 10pt の字がそのまま入る大きさ
COL_W = 168.0      # 箱の幅の上限（名前が 1 行に入れば列を狭める）
MIN_COL = 60.0     # 箱の幅の下限
FIT = 1.04         # 名前を 1 行に入れる幅のゆとり（スライドの検査 render_slides.est_lines と同じ。ちょうどの幅だと検査は 2 行と見る）
SLOT = 7.0         # 列の間の縦の線の間隔
EDGE_M = 12.0      # 列の間の縦の線と箱の間（矢じりが入る長さ）
HEAD_H = 22.0      # フェーズの見出しの行
V_GAP = 10.0       # 行の間
PAD = 6.0          # 箱の中の余白。図が 1 枚に入らないときは、モデルの pad で詰める（render_slides.doc_map_plan。backlog 167）
FONT = 10.0        # 箱の字（pt）
SUB = 10.0         # 2 行目（ID）の字
LINE = 1.25        # 行の高さ（字の大きさの倍）
HEAD_PT = 11.0     # フェーズの見出しの字（HTML・Excel の画像。スライドは FONT）。見出しの行数はこの字で数える
MIN_GAP = 24.0     # 列の間の最小（矢じりの入る長さの 2 倍。通る縦の線が多ければ広げる）
NARROW_W = 54.0    # 文書の無いフェーズの列の幅（見出しだけ。4 字の名前〈運用保守〉が 1 行に入る幅。長い名前は折り返す）
NARROW_GAP = 10.0  # 細い列の脇の、縦の線が通らない列の間
BAND_MIN_W = 120.0  # 横断の帯の箱の幅の下限
BAND_LABEL = 15.0  # 横断の帯の名前の行
MID = 0.45         # 同じ行の箱どうしを水平に結ぶ高さ（箱の高さの割合。書類の形でも重ねた形でも辺の上）
# 書類の形（PowerPoint の flowChartDocument）と重ねた書類の形（flowChartMultidocument）の寸法（幅・高さの割合）。
# text: 字を置く所（左・右・上・下）、right / left: 線を出し入れできる辺の範囲（高さの割合）、bottom: 下辺の中央（x, y）
SHAPES = {
    "doc": {"text": (0.0, 1.0, 0.0, 0.802), "right": (0.12, 0.72), "left": (0.12, 0.84), "bottom": (0.5, 0.933)},
    "multi": {"text": (0.0, 0.861, 0.17, 0.834), "right": (0.10, 0.60), "left": (0.24, 0.84), "bottom": (0.4305, 0.946)},
}
# 図形の輪郭（21600 四方の座標。OOXML の presetShapeDefinitions と同じ）。("M", x, y) / ("L", x, y) / ("C", x1, y1, x2, y2, x, y) / ("Z",)
OUTLINE = {
    "doc": [[("M", 0, 0), ("L", 21600, 0), ("L", 21600, 17322), ("C", 10800, 17322, 10800, 23922, 0, 20172), ("Z",)]],
    "multi": [[("M", 2972, 1815), ("L", 2972, 0), ("L", 21600, 0), ("L", 21600, 14392), ("C", 20800, 14392, 20000, 14467, 20000, 14467),
               ("L", 20000, 1815), ("Z",)],
              [("M", 1532, 3675), ("L", 1532, 1815), ("L", 20000, 1815), ("L", 20000, 16252), ("C", 19298, 16252, 18595, 16352, 18595, 16352),
               ("L", 18595, 3675), ("Z",)],
              [("M", 0, 20782), ("C", 9298, 23542, 9298, 18022, 18595, 18022), ("L", 18595, 3675), ("L", 0, 3675), ("Z",)]],
}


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
    """箱の幅で折り返す（切らない）。英数の語の途中では折らない。"""
    out, cur, w = [], "", 0.0
    for tok in re.findall(r"（[^（）]{1,6}）|[A-Za-z0-9][A-Za-z0-9.\-_/]*|.", str(s)):   # 短い括弧書き（「（8 種）」など）は途中で折らない
        tw = text_w(tok, pt)
        if cur and w + tw > width:
            carry = ""
            if tok in "）」』、。・" and len(cur) > 1:   # 閉じ括弧・句読点を行の頭に置かない（前の 1 字と一緒に次の行へ）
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


def phase_of(d: dict, phs: list[dict]) -> str:
    if d.get("phase"):
        return str(d["phase"])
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


def _hidden(d: dict) -> bool:
    """図に箱を出さない文書（廃止・map: false・補足資料）。"""
    return d.get("status") == "廃止" or d.get("map") is False or bool(d.get("supplement")) or tailor.excluded(d)


def _partner(d: dict) -> str:
    """map: false の文書を含める相手の箱（個別の設計書は一覧、map_with はその文書）。"""
    ea = d.get("each") if isinstance(d.get("each"), dict) else {}
    return str(ea.get("list") or d.get("map_with") or "")


def model(catalog: dict, inputs: list[dict] | None = None) -> dict:
    """詳しい図の中身。{phases: [列], docs: {ID: {...}}, order: [ID], edges: [{from, to, what}], cross: [ID],
    members: {箱: [(ID, 名前)]}, box_of: {ID: 箱}}。
    廃止・map: false・補足資料（supplement）の文書は箱にしない。map: false で相手（map_with・each.list）のある文書は、相手の箱に含める
    （箱の数に数え、2 冊以上の箱は重ねた書類の形）。列は目録のフェーズ全部（文書の無いフェーズは細い列）。"""
    phs = phases(catalog)
    docs, order = {}, []
    after: dict[str, str] = {}   # 分けた版の列 → 右隣に置くもとのフェーズ
    for x in inputs or []:
        if isinstance(x, dict) and x.get("id"):
            i = str(x["id"])
            docs[i] = {"id": i, "name": str(x.get("name") or x.get("label") or i), "short": str(x.get("label") or x.get("name") or i),
                       "sub": str(x.get("name") or "") if x.get("label") else "", "phase": INPUT,
                       "feeds": _feeds(x.get("feeds")), "input": True}
            order.append(i)
    hidden = []
    for d in (catalog or {}).get("documents") or []:
        if not isinstance(d, dict) or not d.get("id"):
            continue
        if _hidden(d):
            hidden.append(d)
            continue
        i = str(d["id"])
        base = ph = phase_of(d, phs)
        if d.get("split_of") and ph != CROSS:   # 分けた版（サブシステム別の版。tools/subsystems.py）は、もとのフェーズの右隣の列に並べる
            ph = base + SUB_MARK + str(d.get("split_label") or "分けた版")
            after[ph] = base
        docs[i] = {"id": i, "name": str(d.get("name", i)), "short": short_name(d), "sub": i, "phase": ph, "base_phase": base,
                   "feeds": _feeds(d.get("feeds")), "input": False, "split_of": str(d.get("split_of") or ""),
                   "group": str(d.get("map_group") or "")}
        order.append(i)
    box_of = {i: i for i in order}
    members = {i: [(i, docs[i]["name"])] for i in order}
    for d in hidden:   # map: false の文書は相手の箱に含める（廃止・補足資料は含めない）
        p = _partner(d)
        if d.get("map") is False and not d.get("supplement") and d.get("status") != "廃止" and not tailor.excluded(d) and p in docs:
            box_of[str(d["id"])] = p
            members[p].append((str(d["id"]), str(d.get("name", d["id"]))))
    for i in order:
        docs[i]["multi"] = len(members[i]) > 1
    edges = [{"from": a, "to": f["to"], "what": f["what"]} for a in order for f in docs[a]["feeds"]
             if f["to"] in docs and docs[a]["phase"] != CROSS and docs[f["to"]]["phase"] != CROSS]
    # 箱に含めた文書（map: false）への引き継ぎ。図の線にはしないが、位置づけの文には書く（外部 IF 一覧 → 外部結合テスト仕様書）
    names_of = {x: n for ms in members.values() for x, n in ms}
    inner = [{"from": a, "to": f["to"], "name": names_of[f["to"]], "what": f["what"]} for a in order for f in docs[a]["feeds"]
             if f["to"] not in docs and box_of.get(f["to"]) == a]
    names = [p["name"] for p in phs]
    used = {docs[i]["phase"] for i in order}
    split_cols = {n: sorted(c for c, b in after.items() if b == n and c in used) for n in names}
    cols = ([INPUT] if INPUT in used and INPUT not in names else []) + [c for n in names for c in [n] + split_cols[n]]
    cols += sorted(used - set(cols) - {INPUT, CROSS})
    return {"phases": cols, "docs": docs, "order": order, "edges": edges, "members": members, "box_of": box_of, "inner": inner,
            "cross": [i for i in order if docs[i]["phase"] == CROSS]}


def _id_range(ids: list[str]) -> str:
    """箱の 2 行目に出す ID の範囲（DOC-D11〜D18）。"""
    ids = sorted(ids)
    if len(ids) == 1:
        return ids[0]
    a, b = ids[0], ids[-1]
    return f"{a}〜{b[4:] if a[:4] == b[:4] == 'DOC-' else b}"


def compact(m: dict) -> dict:
    """まとめた図（各文書の位置づけ。全部の文書で同じ絵。オーナー指摘 103）。目録の map_group が同じ文書を 1 つの箱
    （「{まとまり}（{冊数}）」、重ねた書類の形）にまとめ、分けた版（サブシステム別）はもとの版の箱にまとめる。
    box_of: 文書 ID → 箱（位置づけの図でどの箱を強調するか）。線は箱どうしにまとめる（同じ箱の中の線は消す）。"""
    box_of = {}
    for i in m["order"]:
        d = m["docs"][i]
        if d.get("split_of") in m["docs"]:
            box_of[i] = d["split_of"]
        elif d.get("group") and d["phase"] != CROSS:
            box_of[i] = "G:" + d["group"]
        else:
            box_of[i] = i
    for a, b in m["box_of"].items():
        if a not in box_of:
            box_of[a] = box_of.get(b, b)
    members: dict[str, list[tuple[str, str]]] = {}
    for i in m["order"]:
        for x in m["members"][i]:
            members.setdefault(box_of[i], []).append(x)
    docs, order = {}, []
    for i in m["order"]:
        b = box_of[i]
        if b in docs:
            continue
        d0 = m["docs"][i]
        if b == i:
            nd = dict(d0)
        else:
            g = d0["group"]
            nd = {"id": b, "name": g, "short": f"{g}（{len(members[b])} 種）", "sub": _id_range([x for x, _ in members[b]]),
                  "phase": d0["phase"], "base_phase": d0.get("base_phase") or d0["phase"], "feeds": [], "input": False, "group": g}
        nd["multi"] = len(members[b]) > 1
        nd["sub"] = ""   # 箱は名前だけ（ID と入力の長い名前は詳しい図と文にある。1 枚のスライドに入れるため）
        docs[b] = nd
        order.append(b)
    edges, seen = [], set()
    for e in m["edges"]:
        a, b = box_of[e["from"]], box_of[e["to"]]
        if a == b or (a, b) in seen:
            continue
        seen.add((a, b))
        edges.append({"from": a, "to": b, "what": e["what"]})
    return dict(m, docs=docs, order=order, edges=edges, members=members, box_of=box_of,
                phases=[p for p in m["phases"] if SUB_MARK not in p], cross=[i for i in order if docs[i]["phase"] == CROSS])


def backward(m: dict) -> list[dict]:
    """後ろ向きのつながり（受ける文書の列が、渡す文書の列より左）。図に線を引かない。箱は作る工程の列に置く決まりなので、
    残れば目録の phase の誤りの印（親の決定 104。render が件数と一覧を出す）。"""
    ci = {p: k for k, p in enumerate(m["phases"])}
    return [e for e in m["edges"] if ci.get(m["docs"][e["to"]]["phase"], 0) < ci.get(m["docs"][e["from"]]["phase"], 0)]


def box_label(cm: dict, box: str) -> str:
    """まとめた図の箱の呼び名（文の中で「図の「…」の箱」と言う名前）。まとまりは冊数を付けない名前、ほかは箱の字。"""
    d = cm["docs"].get(box) or {}
    return str(d.get("name") if str(box).startswith("G:") else d.get("short") or box)


def neighbors(m: dict, doc_id: str) -> tuple[list[dict], list[dict]]:
    """(この文書が受け取る元, この文書が渡す先)。各 {id, name, what}。"""
    prev = [{"id": e["from"], "name": m["docs"][e["from"]]["name"], "what": e["what"]} for e in m["edges"] if e["to"] == doc_id]
    nxt = [{"id": e["to"], "name": m["docs"][e["to"]]["name"], "what": e["what"]} for e in m["edges"] if e["from"] == doc_id]
    nxt += [{"id": e["to"], "name": e["name"], "what": e["what"]} for e in m.get("inner") or [] if e["from"] == doc_id]
    return prev, nxt


def position_text(m: dict, doc_id: str, what: bool = True, names: bool = True, phase: bool = True, lines: bool = True,
                  group: bool = True) -> list[str]:
    """位置づけの頁の文（3〜6 文）。何を受けて何に渡すか（線を引かないつながりも含む）と、図の読み方。m は詳しい図のモデル。
    what=False は引き継ぐものを省く（スライドは図の高さを空けるため）。
    names=False は 3 つ以上の相手を名前で並べず数で言う（それでも図が入らないスライドのため）。
    phase=False はフェーズの文を省く（フェーズは図の見出しで分かる。それでも入らないスライドのため）。
    lines=False は図の線の引き方の文、group=False はまとまりの箱の説明の文を省く（文ごとに改行すると図が下の帯に重なるため。131）。"""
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
    cm = compact(m)
    box = cm["box_of"].get(doc_id, doc_id)
    note = figure_note("この文書", box_label(cm, box) if group and box != doc_id else "")
    return out + (note if lines else note[:-1])


def figure_note(subject: str, group: str = "") -> list[str]:
    """位置づけの図の読み方の文（どれも「図の」で始める。図の無い所〈Excel〉では呼ぶ側が外せる）。全部の文書で同じ形（103）。
    subject は図の中心の文書（「この文書」、組の一覧にまとめる設計書では一覧の名前）。group: 中心の文書を含めたまとまりの箱の名前
    （図ではその箱の字を中心の文書の名前に入れ替えるので、文でまとまりの名前を言う）。"""
    out = [f"図の太い枠が{subject}（図は成果物全体の流れで、全部の文書で同じ）。"]
    if group:
        out.append(f"図の太い枠の箱は、ほかの文書の図では「{group}」としてまとめて示す箱で、ここでは{subject}の名前を出した。")
    out.append("図の線は前から後のフェーズへと、同じフェーズの真下へだけ引いた。")
    return out


def head_name(p: str) -> str:
    """列の見出しに出すフェーズの名前（分けた版の列は、もとのフェーズの名前）。"""
    return p.split(SUB_MARK)[0]


def head_lines(name: str, w: float) -> list[str]:
    """フェーズの見出しの行（列の幅で折り返す。切らない）。"""
    return wrap(head_name(name), w - 8, HEAD_PT)



def about_sentences(d: dict, inputs=()) -> list[tuple[str, str]]:
    """冒頭の「この文書について」の段落: [(見出し, 文)]。目録の purpose（目的）・summary（概要）・readers（読む人）と、
    根拠の表し方（入力の文書の短い名前が何を指すか）。HTML・PowerPoint で同じ文。"""
    out = []
    if d.get("purpose"):
        out.append(("目的", str(d["purpose"]).strip()))
    if d.get("summary"):
        out.append(("概要", f"この文書に書いてあるのは、{str(d['summary']).strip().rstrip('。').replace('。', '、')}である。"))
    rd = [r for r in d.get("readers") or [] if isinstance(r, dict) and r.get("who")]
    if rd:
        out.append(("読む人", "".join(f"{r['who']}は、{str(r.get('why') or '内容を確かめる').rstrip('。')}ために読む。" for r in rd)))
    ins = [x for x in inputs if isinstance(x, dict) and x.get("name")]
    if ins:
        how = ("根拠は ID で示す。ID が何の番号かは「ID の読み方」にある。" if d.get("builtin") == "onboarding" else   # 案件概要は ID をそのまま出す
               "根拠は文書の名前と節・頁で示す。決定の記録・問合せ一覧などの一覧は「No.」（その一覧の ID の番号）で示す。")
        out.append(("根拠の表し方", how
                    + "".join(f"「{x['label']}」は「{x['name']}」を指す。" for x in ins)))
    return out



# ---------------------------------------------------------------- 配置（pt）
def _order(m: dict) -> list[str]:
    """列の中の並びの元: 同じ列の中で先に作る文書が上（引き継ぎの深さ）、同じ深さは目録の順。"""
    depth: dict[str, int] = {}

    def dep(i, seen=()):
        if i in depth:
            return depth[i]
        if i in seen:
            return 0
        srcs = [e["from"] for e in m["edges"] if e["to"] == i and m["docs"][e["from"]]["phase"] == m["docs"][i]["phase"]]
        depth[i] = 1 + max((dep(x, seen + (i,)) for x in srcs), default=-1)
        return depth[i]
    pos = {i: k for k, i in enumerate(m["order"])}
    return sorted(m["order"], key=lambda i: (dep(i), pos[i]))


def _chains(ids: list[str], same: list[dict]) -> list[list[str]]:
    """1 つの列の箱を、真下の線でつなぐ鎖に分ける（鎖の中の隣どうしだけ線を引く）。並びは ids の順（先に作る文書が上）。
    鎖を伸ばす先は、同じ列の元が全部置けた引き継ぎ先のうち先のもの。"""
    srcs = {i: [e["from"] for e in same if e["to"] == i] for i in ids}
    outs = {i: [t for t in ids if any(e["from"] == i and e["to"] == t for e in same)] for i in ids}
    done: set[str] = set()
    out = []
    for i in ids:
        if i in done:
            continue
        ch = [i]
        done.add(i)
        while True:
            nxt = next((t for t in outs[ch[-1]] if t not in done and all(s in done for s in srcs[t])), None)
            if nxt is None:
                break
            ch.append(nxt)
            done.add(nxt)
        out.append(ch)
    return out


def _need(m: dict, i: str, w: float, tags: bool) -> tuple[float, str, list[str], int]:
    """箱に要る高さ・形・字の行・札の行数。字は形の中の字の所（SHAPES の text）に入れる。"""
    d = m["docs"][i]
    shp = "multi" if d.get("multi") else "doc"
    x0, x1, y0, y1 = SHAPES[shp]["text"]
    pad = m.get("pad", PAD)
    tw = w * (x1 - x0) - 2 * pad
    lines = wrap(d["short"], tw, FONT)
    sub = [d["sub"]] if d["sub"] else []
    if d.get("input") and d["sub"]:
        sub = wrap(d["sub"], tw, SUB)
    nt = 0
    if tags and len(m.get("members", {}).get(i, [])) > 1:   # 中の文書が中心のときに箱の字の代わりに出す行（tag_lines）。どの文書が中心でも同じ高さにする
        nt = max(len(_tag(m, i, x, tw)) for x, _ in m["members"][i])
    # 札は箱の名前の下に足さず、箱の字と入れ替える（行を足すと、まとめた箱のある行が全部の列で高くなり、1 枚に入らなかった）
    th = max(len(lines) * FONT * LINE + len(sub) * SUB * LINE, nt * FONT * LINE)
    return (th + 1.5 * pad) / (y1 - y0), shp, lines + ["\x00" + s for s in sub], nt


def _tag(m: dict, box: str, doc_id: str, tw: float) -> list[str]:
    nm = next((n for i, n in m["members"][box] if i == doc_id), "")
    if not nm or doc_id == box:
        return []
    return wrap(nm, tw, FONT)


def tag_lines(m: dict, box: str, doc_id: str, w: float) -> list[str]:
    """まとめた箱の中の文書が中心のとき、箱の字（まとまりの名前）の代わりに出す行（その文書の名前。太い字）。
    layout が tags=True で、どの文書が中心でも入る幅と高さにしてある。まとまりそのものや 1 冊の箱では []。"""
    if len(m.get("members", {}).get(box, [])) < 2:
        return []
    shp = SHAPES["multi" if m["docs"][box].get("multi") else "doc"]["text"]
    return _tag(m, box, doc_id, w * (shp[1] - shp[0]) - 2 * m.get("pad", PAD))


def text_top(b: dict) -> float:
    """箱の字の 1 行目の上端（形の字の所の上 ＋ 余白）。"""
    return b["y"] + b["h"] * SHAPES[b["shape"]]["text"][2] + PAD


def _ncross(segs: list[tuple]) -> int:
    """線分どうしの交わりの数（[(元, 先, (x1, y1), (x2, y2))]。同じ所から出る・同じ所へ入る線どうしは数えない。PowerPoint の P5 と同じ）。"""
    n = 0
    for (a1, b1, p, q), (a2, b2, r, s) in itertools.combinations(segs, 2):
        if a1 == a2 or b1 == b2 or (a1, b1) == (a2, b2):
            continue
        if _segs_meet(p, q, r, s):
            n += 1
    return n


def _segs_meet(p, q, r, s) -> bool:
    """縦・横の線分 2 本が、端以外の所で交わるか重なって走るか。"""
    (x1, y1), (x2, y2), (x3, y3), (x4, y4) = p, q, r, s
    ax1, ax2, ay1, ay2 = min(x1, x2), max(x1, x2), min(y1, y2), max(y1, y2)
    bx1, bx2, by1, by2 = min(x3, x4), max(x3, x4), min(y3, y4), max(y3, y4)
    e = 0.01
    if ax1 == ax2 and by1 == by2:   # 縦と横
        return bx1 + e < ax1 < bx2 - e and ay1 + e < by1 < ay2 - e
    if ay1 == ay2 and bx1 == bx2:
        return ax1 + e < bx1 < ax2 - e and by1 + e < ay1 < by2 - e
    if ax1 == ax2 == bx1 == bx2:    # 同じ縦の線の上で重なる
        return min(ay2, by2) - max(ay1, by1) > e
    if ay1 == ay2 == by1 == by2:
        return min(ax2, bx2) - max(ax1, bx1) > e
    return False


def _slot_order(ents: list[dict], through: list[tuple], gl: float, gr: float) -> list[dict]:
    """列の間の縦の線の並び（左から）。交わりが一番少ない並びを選ぶ（6 本までは全部の並びを試し、それより多ければ
    下りの線・上りの線を元の高さで並べた候補から）。同じ数なら候補の順（決まった並び）。"""
    if len(ents) < 2:
        return ents

    def cost(order):
        n = max(1, len(order) - 1)
        segs = list(through)
        for k, en in enumerate(order):
            x = gl + EDGE_M + (gr - gl - 2 * EDGE_M) * k / n if len(order) > 1 else (gl + gr) / 2
            a, b = en["edge"]["from"], en["edge"]["to"]
            segs += [(a, b, (gl, en["ya"]), (x, en["ya"])), (a, b, (x, en["ya"]), (x, en["yb"])), (a, b, (x, en["yb"]), (gr, en["yb"]))]
        return _ncross(segs)
    down = sorted([x for x in ents if x["yb"] >= x["ya"]], key=lambda x: (-x["ya"], -x["yb"]))
    up = sorted([x for x in ents if x["yb"] < x["ya"]], key=lambda x: (x["ya"], x["yb"]))
    cands = [down + up, up + down, down[::-1] + up, down + up[::-1]]
    if len(ents) <= 6:
        cands += [list(p) for p in itertools.permutations(ents)]
    best, bc = cands[0], None
    for c in cands:
        v = cost(c)
        if bc is None or v < bc:
            best, bc = c, v
            if v == 0:
                break
    return best


def layout(m: dict, col_w: float = COL_W, band: bool = True, v_gap: float = V_GAP, tags: bool = False) -> dict:
    """座標の一覧（_layout）。前の列から受けない鎖を、列の上から置くか空いた所に置くかの 2 通りを作り、
    引かない線が少なく、低い方を採る（どちらも毎回同じ結果）。"""
    outs = [_layout(m, col_w, band, v_gap, tags, top_first) for top_first in (False, True)]
    return min(outs, key=lambda o: (len(o["hidden"]), round(o["h"], 3), outs.index(o)))


def _layout(m: dict, col_w: float, band: bool, v_gap: float, tags: bool, top_first: bool) -> dict:
    """座標の一覧。{w, h, ncol, head_h, top, heads: [(x, w, 名前)], boxes: {箱: {x, y, w, h, lines, shape, tag_n}},
    edges: [{from, to, what, pts}], hidden: [{from, to, what}]（線にしないつながり）, band: {...}}。
    箱は行（全部の列で共通の高さ）に置く。同じ列の鎖（真下の線でつなぐ箱）は続けて置き、鎖の始まりは前の列の元の行にそろえる
    （列を飛ぶ線が通る行は、間の列で空けておく）。線は (1) 同じ行で間が空いていれば水平の直線、(2) 隣の列なら列の間で 1 回折る、
    (3) 列を飛ぶなら、元の行か先の行か、間の列が空いた行を水平に通って、列の間で折る。どれもできない線と、後ろ向き・
    真下でない同じ列の線は引かない（hidden）。tags=True: まとめた箱に札の行を空ける（位置づけの図）。"""
    cols = m["phases"]
    nc = len(cols)
    ci = {p: k for k, p in enumerate(cols)}
    ids = [i for i in _order(m) if m["docs"][i]["phase"] != CROSS]
    col = {i: ci[m["docs"][i]["phase"]] for i in ids}
    used = set(col.values())
    # 列の幅: 列の箱の名前が 1 行に入る幅（MIN_COL〜col_w。入らなければ col_w で折り返す）。文書の無いフェーズは細い列
    def one_line(i):
        d = m["docs"][i]
        x0, x1, _, _ = SHAPES["multi" if d.get("multi") else "doc"]["text"]
        ws = [text_w(d["short"], FONT)] + ([text_w(d["sub"], SUB)] if d["sub"] else [])
        if tags and len(m.get("members", {}).get(i, [])) > 1:
            ws += [text_w(nm, FONT) for _, nm in m["members"][i]]
        return (max(ws) * FIT + 2 * m.get("pad", PAD)) / (x1 - x0) + 1
    # 見出しが 1 行に入る幅まで広げる（col_w まで。見出しの段が 2 行になると図全体が高くなる）
    cw = [min(col_w, max([MIN_COL, text_w(head_name(cols[k]), HEAD_PT) + 10] + [one_line(i) for i in ids if col[i] == k])) if k in used else NARROW_W
          for k in range(nc)]
    es = [e for e in m["edges"] if e["from"] in col and e["to"] in col]
    same = [e for e in es if col[e["from"]] == col[e["to"]]]
    fwd = [e for e in es if col[e["to"]] > col[e["from"]]]
    chains = {k: _chains([i for i in ids if col[i] == k], same) for k in range(nc)}
    in_chain = {(a, b) for chs in chains.values() for ch in chs for a, b in itertools.pairwise(ch)}
    pos = {i: k for k, i in enumerate(ids)}
    # 行を決める（左の列から）
    row: dict[str, int] = {}
    reserved: dict[int, set] = {k: set() for k in range(nc)}
    for k in range(nc):
        def want(ch):
            v = [row[e["from"]] - n for n, i in enumerate(ch) for e in fwd if e["to"] == i and e["from"] in row]
            return max(0, min(v)) if v else None
        occ: set[int] = set()
        for ch in sorted(chains[k], key=lambda ch: ((want(ch) is not None) if top_first else (want(ch) is None), want(ch) or 0, pos[ch[0]])):
            s = want(ch) or 0
            while any(r in occ or r in reserved[k] for r in range(s, s + len(ch))):
                s += 1
            for n, i in enumerate(ch):
                row[i] = s + n
                occ.add(s + n)
        for e in fwd:   # 列を飛ぶ線は元の行を通るので、間の列ではその行を空ける
            if col[e["from"]] == k:
                for c in range(k + 1, col[e["to"]]):
                    reserved[c].add(row[e["from"]])
    rs = sorted(set(row.values()))
    rmap = {r: n for n, r in enumerate(rs)}
    row = {i: rmap[r] for i, r in row.items()}
    nrow = len(rs)
    cell = {(col[i], row[i]): i for i in ids}
    need = {i: _need(m, i, cw[col[i]], tags) for i in ids}
    # 箱の高さは字に合わせる（行の中でそろえない）。同じ行の箱を水平に結ぶ高さ（行の上端から my[r]）は、行のどの箱でも左右の辺の
    # 線を出し入れできる範囲に入るようにし、入らない箱は高くする
    hb = {i: need[i][0] for i in ids}
    my = []
    for r in range(nrow):
        rb = [i for i in ids if row[i] == r]
        rng = {i: (max(SHAPES[need[i][1]]["left"][0], SHAPES[need[i][1]]["right"][0]),
                   min(SHAPES[need[i][1]]["left"][1], SHAPES[need[i][1]]["right"][1])) for i in rb}
        y_ = max([rng[i][0] * hb[i] for i in rb] + [MID * min([hb[i] for i in rb] or [0.0])])
        for i in rb:
            hb[i] = max(hb[i], y_ / rng[i][1])
        my.append(y_)
    rh = [max([hb[i] for i in ids if row[i] == r] or [0.0]) for r in range(nrow)]
    nl = max([len(head_lines(p, cw[k])) for k, p in enumerate(cols)] or [1])
    head_h = HEAD_H + (nl - 1) * HEAD_PT * LINE
    top = head_h + 8
    ry = [top + sum(rh[:r]) + r * v_gap for r in range(nrow)]
    boxes = {i: {"x": 0.0, "y": ry[row[i]], "w": cw[col[i]], "h": hb[i], "lines": need[i][2], "shape": need[i][1], "tag_n": need[i][3],
                 "row": row[i], "col": col[i]} for i in ids}

    def mid(i):
        return ry[row[i]] + my[row[i]]

    def free(r, c1, c2):
        return all((c, r) not in cell for c in range(c1 + 1, c2))
    # 線の通り方
    routes, hidden = [], [e for e in same if (e["from"], e["to"]) not in in_chain]
    hidden += [e for e in es if col[e["to"]] < col[e["from"]]]
    for e in fwd:
        a, b = e["from"], e["to"]
        c1, c2, r1, r2 = col[a], col[b], row[a], row[b]
        if r1 == r2 and free(r1, c1, c2):
            routes.append((e, "straight", None))
        elif c2 == c1 + 1:
            routes.append((e, "elbow", None))
        elif free(r1, c1, c2):
            routes.append((e, "src", None))
        elif free(r2, c1, c2):
            routes.append((e, "dst", None))
        else:
            cand = [r for r in range(nrow) if free(r, c1, c2)]
            if cand:
                routes.append((e, "via", min(cand, key=lambda r: (abs(r - r1) + abs(r - r2), r))))
            else:
                hidden.append(e)
    # 辺の上の出入り口: 水平に出る（入る）線は MID、ほかは相手の高さの順に辺の上へ散らす
    ports: dict[tuple, list] = {}
    for e, t, rv in routes:
        a, b = e["from"], e["to"]
        nxt = rv if t == "via" else row[b]
        prv = rv if t == "via" else row[a]
        ports.setdefault((a, "r"), []).append((e, t in ("straight", "src"), nxt))
        ports.setdefault((b, "l"), []).append((e, t in ("straight", "dst"), prv))
    py: dict[tuple, float] = {}
    for (bid, side), lst in ports.items():
        b = boxes[bid]
        lo, hi = SHAPES[b["shape"]]["right" if side == "r" else "left"]
        flat = [x for x in lst if x[1]]
        rest = sorted([x for x in lst if not x[1]], key=lambda x: (x[2], pos[x[0]["to" if side == "r" else "from"]]))
        fm = my[b["row"]] / b["h"]   # 水平に結ぶ高さ（箱の高さの割合）
        for x in flat:
            py[(id(x[0]), side)] = b["y"] + my[b["row"]]
        if flat:
            above = [x for x in rest if x[2] < b["row"]]
            below = [x for x in rest if x[2] >= b["row"]]
            for grp, (g0, g1) in ((above, (lo, fm - 0.12)), (below, (fm + 0.12, hi))):
                for n, x in enumerate(grp):
                    py[(id(x[0]), side)] = b["y"] + b["h"] * (g0 + (g1 - g0) * (n + 1) / (len(grp) + 1))
        else:
            for n, x in enumerate(rest):
                f = fm if len(rest) == 1 else lo + (hi - lo) * (n + 1) / (len(rest) + 1)
                py[(id(x[0]), side)] = b["y"] + b["h"] * f
    # 列の間の縦の線（gap 番号 = 左の列の番号）と、列の間をまたいで通る水平の線
    ents: dict[int, list] = {}
    thru: dict[int, list] = {}
    plan = []
    for e, t, rv in routes:
        a, b = e["from"], e["to"]
        c1, c2 = col[a], col[b]
        ya, yb = py[(id(e), "r")], py[(id(e), "l")]
        if t == "straight":
            for g in range(c1, c2):
                thru.setdefault(g, []).append((a, b, ya))
            plan.append((e, [("R", a, ya), ("L", b, yb)]))
            continue
        if t in ("elbow", "dst"):
            en = {"edge": e, "ya": ya, "yb": yb if t == "elbow" else mid(b)}
            ents.setdefault(c1, []).append(en)
            if t == "dst":
                for g in range(c1 + 1, c2):
                    thru.setdefault(g, []).append((a, b, mid(b)))
            plan.append((e, [("R", a, ya), ("S", en), ("L", b, en["yb"])]))
        elif t == "src":
            en = {"edge": e, "ya": mid(a), "yb": yb}
            ents.setdefault(c2 - 1, []).append(en)
            for g in range(c1, c2 - 1):
                thru.setdefault(g, []).append((a, b, mid(a)))
            plan.append((e, [("R", a, mid(a)), ("S", en), ("L", b, yb)]))
        else:   # via: 間の列が空いた行を水平に通る
            yv = ry[rv] + my[rv]
            e1 = {"edge": e, "ya": ya, "yb": yv}
            e2 = {"edge": e, "ya": yv, "yb": yb}
            ents.setdefault(c1, []).append(e1)
            ents.setdefault(c2 - 1, []).append(e2)
            for g in range(c1 + 1, c2 - 1):
                thru.setdefault(g, []).append((a, b, yv))
            plan.append((e, [("R", a, ya), ("S", e1), ("S", e2), ("L", b, yb)]))
    gaps = []
    for g in range(nc - 1):
        n = len(ents.get(g, []))
        if n:
            gaps.append(max(MIN_GAP, 2 * EDGE_M + SLOT * (n - 1)))
        elif cw[g] == NARROW_W or cw[g + 1] == NARROW_W:
            gaps.append(NARROW_GAP)
        else:
            gaps.append(MIN_GAP)
    colx, x = [], 0.0
    for k in range(nc):
        colx.append(x)
        x += cw[k] + (gaps[k] if k < nc - 1 else 0)
    width = x
    for i, b in boxes.items():
        b["x"] = colx[col[i]]
    sx: dict[int, float] = {}
    for g, lst in ents.items():
        gl, gr = colx[g] + cw[g], colx[g + 1]
        tl = [(a, b, (gl, y), (gr, y)) for a, b, y in thru.get(g, [])]
        order = _slot_order(lst, tl, gl, gr)
        n = len(order)
        for k, en in enumerate(order):
            sx[id(en)] = gl + EDGE_M + (gr - gl - 2 * EDGE_M) * k / (n - 1) if n > 1 else (gl + gr) / 2
    edges = []
    for e, steps in plan:
        pts = []
        for st in steps:
            if st[0] == "R":
                pts.append((boxes[st[1]]["x"] + boxes[st[1]]["w"], st[2]))
            elif st[0] == "L":
                pts.append((boxes[st[1]]["x"], st[2]))
            else:
                en = st[1]
                pts += [(sx[id(en)], en["ya"]), (sx[id(en)], en["yb"])]
        edges.append({"from": e["from"], "to": e["to"], "what": e["what"], "pts": _clean(pts)})
    for a, b in sorted(in_chain, key=lambda p: (pos[p[0]], pos[p[1]])):   # 同じ列の鎖: 下辺の中央 → 真下の箱の上辺
        A, B = boxes[a], boxes[b]
        bx, by = SHAPES[A["shape"]]["bottom"]
        x0 = A["x"] + A["w"] * bx
        e = next(x for x in same if x["from"] == a and x["to"] == b)
        edges.append({"from": a, "to": b, "what": e["what"], "pts": [(x0, A["y"] + A["h"] * by), (x0, B["y"])]})
    height = (ry[-1] + rh[-1]) if nrow else top
    heads: list[tuple[float, float, str]] = []
    for k, p in enumerate(cols):
        if heads and head_name(heads[-1][2]) == head_name(p) and SUB_MARK in p:   # 分けた版の列: 見出しをもとの列から右の列の端まで伸ばす
            heads[-1] = (heads[-1][0], colx[k] + cw[k] - heads[-1][0], heads[-1][2])
        else:
            heads.append((colx[k], cw[k], p))
    out = {"w": width, "h": height, "body_h": height, "ncol": nc, "head_h": head_h, "top": top, "heads": heads,
           "narrow": [cols[k] for k in range(nc) if k not in used], "boxes": boxes, "edges": edges, "hidden": hidden, "band": None,
           "pad": m.get("pad", PAD)}
    if band and m["cross"]:
        n = len(m["cross"])
        bw = max((width - (n - 1) * V_GAP) / n, BAND_MIN_W)
        out["w"] = max(width, n * bw + (n - 1) * V_GAP)
        y = height + 12
        bb = {}
        for k, i in enumerate(m["cross"]):
            hh, shp, lines, nt = _need(m, i, bw, tags)
            bb[i] = {"x": k * (bw + V_GAP), "y": y + BAND_LABEL, "w": bw, "h": hh, "lines": lines, "shape": shp, "tag_n": nt}
        bh = max(b["h"] for b in bb.values())
        for b in bb.values():
            b["h"] = bh
        out["band"] = {"y": y, "label": "フェーズをまたいで使う成果物", "boxes": bb}
        out["h"] = y + BAND_LABEL + bh
    return out


def _clean(pts: list[tuple]) -> list[tuple]:
    """続けて同じ点・同じ向きの点を省く。"""
    out = []
    for p in pts:
        if out and abs(out[-1][0] - p[0]) < 0.01 and abs(out[-1][1] - p[1]) < 0.01:
            continue
        if len(out) >= 2 and ((abs(out[-2][0] - out[-1][0]) < 0.01 and abs(out[-1][0] - p[0]) < 0.01)
                              or (abs(out[-2][1] - out[-1][1]) < 0.01 and abs(out[-1][1] - p[1]) < 0.01)):
            out[-1] = p
            continue
        out.append(p)
    return out


def all_boxes(lay: dict) -> dict:
    """列の箱と帯の箱。"""
    return {**lay["boxes"], **((lay.get("band") or {}).get("boxes") or {})}


def outline(shape: str, x: float, y: float, w: float, h: float, steps: int = 12) -> list[list[tuple[float, float]]]:
    """図形の輪郭を折れ線（点の並び）にする（PNG と検査用）。曲線は steps 本の線分に分ける。重ねた形は奥の紙から。"""
    out = []
    for path in OUTLINE[shape]:
        pts, cur = [], (0.0, 0.0)
        for op in path:
            if op[0] in ("M", "L"):
                cur = (op[1], op[2])
                pts.append(cur)
            elif op[0] == "C":
                p0, (x1, y1, x2, y2, x3, y3) = cur, op[1:]
                for k in range(1, steps + 1):
                    t = k / steps
                    u = 1 - t
                    pts.append((u ** 3 * p0[0] + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3 * x3,
                                u ** 3 * p0[1] + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3 * y3))
                cur = (x3, y3)
        out.append([(x + w * px / 21600, y + h * py_ / 21600) for px, py_ in pts])
    return out


def svg_path(shape: str, x: float, y: float, w: float, h: float) -> list[str]:
    """SVG の path の d（重ねた形は奥の紙から）。"""
    out = []

    def P(px, py_):
        return f"{x + w * px / 21600:.1f},{y + h * py_ / 21600:.1f}"
    for path in OUTLINE[shape]:
        d = []
        for op in path:
            if op[0] == "M":
                d.append("M" + P(op[1], op[2]))
            elif op[0] == "L":
                d.append("L" + P(op[1], op[2]))
            elif op[0] == "C":
                d.append("C" + " ".join(P(op[k], op[k + 1]) for k in (1, 3, 5)))
            else:
                d.append("Z")
        out.append(" ".join(d))
    return out


# ---------------------------------------------------------------- SVG（HTML: テーマの変数で描く / Excel の画像: 色を直に）
PALETTE = {
    "css": {"bg": "var(--bg2,#f1f2ee)", "ink": "var(--text,#1d2420)", "muted": "var(--muted,#5d6862)", "line": "var(--border,#d5d9d3)",
            "accent": "var(--accent,#2f6b4f)", "focus": "color-mix(in srgb,var(--accent,#2f6b4f) 16%,var(--bg2,#f1f2ee))", "paper": "var(--bg,#fbfbf8)"},
}


def print_palette(colors: dict) -> dict:
    """Excel の画像（PNG）用の色。colors は style.yaml の 5 色（doc_style.color）。"""
    return {"bg": "#" + colors["white"], "ink": "#" + colors["ink"], "muted": "#" + colors["gray"], "line": "#" + colors["rule"],
            "accent": "#" + colors["indigo"], "focus": "#" + colors["indigo_light"], "paper": "#" + colors["white"]}


def _e(s) -> str:
    return html.escape(str(s), quote=True)


def svg(lay: dict, m: dict, focus: str | None = None, pal: dict | None = None, font: str = "", link=None, uid: str = "dm",
        tag: list[str] | None = None) -> str:
    """図の SVG（文字列）。focus の箱を太い枠と薄い藍の地で強調し、出入りする矢印を藍にする（ほかは灰）。線の有無と位置は focus で変えない。
    link: 箱 → href（HTML の成果物一覧では、箱を押すとその文書へ）。tag: focus の箱に添える札の行（tag_lines）。"""
    c = pal or PALETTE["css"]
    pad = 8.0
    W, H = lay["w"] + 2 * pad, lay["h"] + 2 * pad
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H:.0f}" width="{W:.0f}" height="{H:.0f}" role="img" '
         f'aria-label="成果物の関連の図" style="{font}">',
         f'<defs><marker id="ar{uid}" viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="8" markerHeight="8" orient="auto-start-reverse">'
         f'<path d="M0 0 L10 5 L0 10 z" fill="{c["muted"]}"/></marker>'
         f'<marker id="af{uid}" viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="9" markerHeight="9" orient="auto-start-reverse">'
         f'<path d="M0 0 L10 5 L0 10 z" fill="{c["accent"]}"/></marker></defs>',
         f'<g transform="translate({pad},{pad})">']
    hh = lay.get("head_h", HEAD_H)
    narrow = set(lay.get("narrow") or ())
    for x, w, name in lay["heads"]:
        o.append(f'<rect x="{x:.1f}" y="0" width="{w:.1f}" height="{hh - 4:.1f}" fill="{c["focus"]}" stroke="none"/>')
        for k, ln in enumerate(head_lines(name, w)):
            o.append(f'<text x="{x + w / 2:.1f}" y="{HEAD_H - 9 + k * HEAD_PT * LINE:.1f}" font-size="{HEAD_PT:g}" font-weight="700" '
                     f'text-anchor="middle" fill="{c["muted"] if name in narrow else c["ink"]}">{_e(ln)}</text>')
    for e in lay["edges"]:
        hot = focus and focus in (e["from"], e["to"])
        col = c["accent"] if hot else c["muted"]
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in e["pts"])
        title = f'<title>{_e(m["docs"][e["from"]]["name"])} → {_e(m["docs"][e["to"]]["name"])}{("：" + _e(e["what"])) if e["what"] else ""}</title>'
        o.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="{2.0 if hot else 1.2}" '
                 f'marker-end="url(#{"af" if hot else "ar"}{uid})">{title}</path>')

    def box(i, b):
        hot = focus == i
        near = focus and any(focus in (e["from"], e["to"]) and i in (e["from"], e["to"]) for e in lay["edges"])
        fill = c["focus"] if hot else c["bg"]
        sw = 2.6 if hot else 1.1
        stroke = c["accent"] if (hot or near) else c["line"]
        dash = "4 3" if m["docs"][i].get("input") else "none"
        g = [f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}" stroke-dasharray="{dash}" stroke-linejoin="round"/>'
             for d in svg_path(b["shape"], b["x"], b["y"], b["w"], b["h"])]
        tx = b["x"] + b["w"] * SHAPES[b["shape"]]["text"][0] + PAD
        y = text_top(b)
        rows = [(ln[1:], SUB, c["muted"], 400) if ln.startswith("\x00") else (ln, FONT, c["ink"], 700 if hot else 400) for ln in b["lines"]]
        if hot and tag:   # まとめた箱の中の文書が中心: 箱の字をその文書の名前（太い字）に入れ替える
            rows = [(t, FONT, c["ink"], 700) for t in tag]
        for t, size, colr, wt in rows:
            y += size * LINE
            g.append(f'<text x="{tx:.1f}" y="{y - size * 0.3:.1f}" font-size="{size}" font-weight="{wt}" fill="{colr}">{_e(t)}</text>')
        inner = "".join(g)
        if link and link(i):
            inner = f'<a href="{_e(link(i))}">{inner}</a>'
        return f'<g><title>{_e(m["docs"][i]["name"])}</title>{inner}</g>'
    for i, b in lay["boxes"].items():
        o.append(box(i, b))
    if lay.get("band"):
        bd = lay["band"]
        o.append(f'<line x1="0" y1="{bd["y"]:.1f}" x2="{lay["w"]:.1f}" y2="{bd["y"]:.1f}" stroke="{c["line"]}" stroke-dasharray="4 3"/>')
        o.append(f'<text x="0" y="{bd["y"] + 12:.1f}" font-size="10" fill="{c["muted"]}">{_e(bd["label"])}</text>')
        for i, b in bd["boxes"].items():
            o.append(box(i, b))
    o.append("</g></svg>")
    return "".join(o)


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


def png(lay: dict, m: dict, colors: dict, focus: str | None = None, family: str = "BIZ UDPGothic", scale: float = 2.0,
        tag: list[str] | None = None) -> bytes | None:
    """配置を PNG に描く（Excel に貼る画像）。Pillow と日本語の字体（fc-match）が無ければ None。
    SVG を画像にする道具（pymupdf）は矢じりと長音の字が出なかったので、配置から直に描く。"""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None
    ff = _font_file(family)
    if ff is None:
        return None
    import io
    c = print_palette(colors)
    pad = 8.0
    W, H = int((lay["w"] + 2 * pad) * scale), int((lay["h"] + 2 * pad) * scale)
    im = Image.new("RGB", (W, H), c["paper"])
    dr = ImageDraw.Draw(im)
    fonts: dict = {}

    def font(pt):
        if pt not in fonts:
            fonts[pt] = ImageFont.truetype(ff[0], int(pt * scale), index=ff[1])
        return fonts[pt]

    def P(x, y):
        return ((x + pad) * scale, (y + pad) * scale)

    narrow = set(lay.get("narrow") or ())
    for x, w, name in lay["heads"]:
        dr.rectangle([P(x, 0), P(x + w, lay.get("head_h", HEAD_H) - 4)], fill=c["focus"])
        f = font(HEAD_PT)
        for k, ln in enumerate(head_lines(name, w)):
            tw = dr.textlength(ln, font=f)
            dr.text((P(x + w / 2, 0)[0] - tw / 2, P(0, 3 + k * HEAD_PT * LINE)[1]), ln, font=f, fill=c["muted"] if name in narrow else c["ink"])
    for e in lay["edges"]:
        hot = focus and focus in (e["from"], e["to"])
        col = c["accent"] if hot else c["muted"]
        pts = [P(*q) for q in e["pts"]]
        dr.line(pts, fill=col, width=max(1, int((2.0 if hot else 1.2) * scale)))
        (x1, y1), (x2, y2) = pts[-2], pts[-1]
        a = 5 * scale
        if abs(x2 - x1) >= abs(y2 - y1):   # 横向きの矢じり
            d = 1 if x2 >= x1 else -1
            dr.polygon([(x2, y2), (x2 - d * a * 1.4, y2 - a * 0.7), (x2 - d * a * 1.4, y2 + a * 0.7)], fill=col)
        else:                              # 縦向き（同じ列の中の下辺 → 上辺）
            d = 1 if y2 >= y1 else -1
            dr.polygon([(x2, y2), (x2 - a * 0.7, y2 - d * a * 1.4), (x2 + a * 0.7, y2 - d * a * 1.4)], fill=col)

    def box(i, b):
        hot = focus == i
        near = focus and any(focus in (e["from"], e["to"]) and i in (e["from"], e["to"]) for e in lay["edges"])
        stroke = c["accent"] if (hot or near) else c["line"]
        for poly in outline(b["shape"], b["x"], b["y"], b["w"], b["h"]):
            dr.polygon([P(*q) for q in poly], fill=c["focus"] if hot else c["bg"], outline=stroke,
                       width=max(1, int((2.6 if hot else 1.1) * scale)))
        tx = b["x"] + b["w"] * SHAPES[b["shape"]]["text"][0] + PAD
        y = text_top(b)
        rows = [(ln[1:], SUB, c["muted"]) if ln.startswith("\x00") else (ln, FONT, c["ink"]) for ln in b["lines"]]
        if hot and tag:   # まとめた箱の中の文書が中心: 箱の字をその文書の名前に入れ替える
            rows = [(t, FONT, c["ink"]) for t in tag]
        for t, size, colr in rows:
            dr.text(P(tx, y + size * 0.1), t, font=font(size), fill=colr)
            y += size * LINE
    for i, b in lay["boxes"].items():
        box(i, b)
    if lay.get("band"):
        bd = lay["band"]
        dr.line([P(0, bd["y"]), P(lay["w"], bd["y"])], fill=c["line"], width=max(1, int(scale)))
        dr.text(P(0, bd["y"] + 2), bd["label"], font=font(10), fill=c["muted"])
        for i, b in bd["boxes"].items():
            box(i, b)
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=False)
    return buf.getvalue()
