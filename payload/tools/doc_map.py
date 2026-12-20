"""doc_map — 成果物どうしの関連の図（横軸 = フェーズ、文書の箱を「内容が次の文書に引き継がれる」矢印でつなぐ）。

オーナー指摘 2026-12-20: 成果物一覧に文書の関連の図（70）。各スライドの文書に「この成果物の位置づけ」の頁（71）。

- 関連は目録（docs/documents.yaml）の各文書の `feeds` に持つ: `feeds: [DOC-R02]` か `feeds: [{to: DOC-R02, what: 業務要件から機能要件を起こす}]`
- フェーズは文書の `phase`。無ければ成果物 ID の工程の文字から（目録の legend.phases の `letters`）。
  横軸はフェーズの名前（提案 → プロジェクト計画 → 要件定義 → 基本設計 → 詳細設計 → 実装 → テスト → 移行。オーナー 2026-12-20）。
  分けた版（`split_of` を持つ文書。サブシステム別の版）は、もとのフェーズの右隣に列を立て、見出しはもとのフェーズと 1 つにまとめる
  `phase: 横断` の文書（用語集・問合せ一覧・決定の記録など）は列に置かず、図の下の帯に並べる（矢印は引かない）
- 案件の入力の文書（RFP など）は project.yaml の `inputs`（`{id, label, name, file, feeds}`）。「提案」の列に点線の箱で置く
- 配置（`layout`）は座標の一覧を返し、HTML（`svg`。拡大縮小する SVG）・Excel（`png`）・PowerPoint（render_slides の
  `r_position`・成果物一覧には使わない）が同じ配置を描く。単位は pt
- 箱の文字は「…」で切らない（折り返して箱を高くする）。名前が主、ID は灰色の 2 行目
"""
from __future__ import annotations

import html
import pathlib
import re
import unicodedata

CROSS = "横断"
INPUT = "提案"     # 案件の入力（RFP など）を置く列。提案のフェーズの成果物（見積・提案書）と同じ列
SUB_MARK = "\x02"  # 分けた版の列（もとのフェーズ ＋ この印 ＋ split_label）。見出しはもとのフェーズとまとめる
DEFAULT_PHASES = [
    {"name": "提案", "letters": []},
    {"name": "プロジェクト計画", "letters": ["P"]},
    {"name": "要件定義", "letters": ["R"]},
    {"name": "基本設計", "letters": ["D", "I"]},
    {"name": "詳細設計", "letters": []},
    {"name": "実装", "letters": ["B"]},
    {"name": "テスト", "letters": ["T"]},
    {"name": "移行", "letters": []},
]

# 配置の寸法（pt）。PowerPoint の 10pt の字がそのまま入る大きさ
COL_W = 168.0      # 箱の幅
GAP = 72.0         # 列の間（縦の線の通り道）
SLOT = 7.0         # 通り道の縦の線の間隔
HEAD_H = 22.0      # フェーズの見出しの行
CORRIDOR = 14.0    # 見出しの下の横の通り道（列を飛ぶ矢印）
V_GAP = 10.0       # 箱の間
PAD = 6.0          # 箱の中の余白
FONT = 10.0        # 箱の字（pt）
SUB = 10.0         # 2 行目（ID）の字
LINE = 1.25        # 行の高さ（字の大きさの倍）
BAND_H = 30.0      # 横断の帯の箱の高さ
HEAD_PT = 11.0     # フェーズの見出しの字（HTML・Excel の画像。スライドは FONT）。見出しの行数はこの字で数える
MIN_GAP = 30.0     # 列の間の最小（通る線が少ないときは詰める。線の本数 × SLOT ＋ 余白）
FOLD_W = 22.0      # 畳んだ列の幅（位置づけの図で、この文書とつながらないフェーズ。名前を縦書きで出し、箱は出さない）
FOLD_GAP = 10.0    # 畳んだ列どうしの間（線が通らない）
BAND_MIN_W = 120.0  # 横断の帯の箱の幅の下限
INDENT = 18.0      # 同じ列の中で 1 つの箱から 2 つ以上へ引き継ぐとき、受ける箱を右へ下げる幅（左の空きに縦の幹を通す。幹から箱までに矢じりが入る長さを残す）
TRUNK = 5.0        # 幹の x（元の箱の左端から）
MAX_LEVEL = 2      # 下げる段の上限（それより深いつながりは列の間の通り道で結ぶ）
CHAIN_GAP = 12.0   # 同じ列の中で真下の 1 つへ引き継ぐ箱の間（下辺 → 上辺の矢印が見える長さ）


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
    for tok in re.findall(r"[A-Za-z0-9][A-Za-z0-9.\-_/]*|.", str(s)):
        tw = text_w(tok, pt)
        if cur and w + tw > width:
            out.append(cur.rstrip())
            cur, w = "", 0.0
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
    return DEFAULT_PHASES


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


def model(catalog: dict, inputs: list[dict] | None = None) -> dict:
    """図の中身。{phases: [名前], docs: {ID: {...}}, order: [ID], edges: [{from, to, what}], cross: [ID]}。
    廃止の文書と、map: false の文書（成果物一覧そのもの）は入れない。"""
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
    for d in (catalog or {}).get("documents") or []:
        if not isinstance(d, dict) or not d.get("id") or d.get("status") == "廃止" or d.get("map") is False:
            continue
        i = str(d["id"])
        base = ph = phase_of(d, phs)
        if d.get("split_of") and ph != CROSS:   # 分けた版（サブシステム別の版。tools/subsystems.py）は、もとのフェーズの右隣の列に並べる
            ph = base + SUB_MARK + str(d.get("split_label") or "分けた版")
            after[ph] = base
        docs[i] = {"id": i, "name": str(d.get("name", i)), "short": short_name(d), "sub": i, "phase": ph, "base_phase": base,
                   "feeds": _feeds(d.get("feeds")), "input": False}
        order.append(i)
    edges = [{"from": a, "to": f["to"], "what": f["what"]} for a in order for f in docs[a]["feeds"]
             if f["to"] in docs and docs[a]["phase"] != CROSS and docs[f["to"]]["phase"] != CROSS]
    names = [p["name"] for p in phs]
    used = {docs[i]["phase"] for i in order}
    split_cols = {n: sorted(c for c, b in after.items() if b == n and c in used) for n in names}
    cols = ([INPUT] if INPUT in used and INPUT not in names else []) + [c for n in names for c in ([n] if n in used else []) + split_cols[n]]
    cols += sorted(used - set(cols) - {INPUT, CROSS})
    return {"phases": cols, "docs": docs, "order": order, "edges": edges,
            "cross": [i for i in order if docs[i]["phase"] == CROSS]}


def neighbors(m: dict, doc_id: str) -> tuple[list[dict], list[dict]]:
    """(この文書が受け取る元, この文書が渡す先)。各 {id, name, what}。"""
    prev = [{"id": e["from"], "name": m["docs"][e["from"]]["name"], "what": e["what"]} for e in m["edges"] if e["to"] == doc_id]
    nxt = [{"id": e["to"], "name": m["docs"][e["to"]]["name"], "what": e["what"]} for e in m["edges"] if e["from"] == doc_id]
    return prev, nxt


def position_text(m: dict, doc_id: str, what: bool = True, folded: bool = False, names: bool = True, near: bool = False) -> list[str]:
    """位置づけの頁の文（2〜5 文）。何を受けて何に渡すか。what=False は引き継ぐものを省く（スライドは図の高さを空けるため）。
    names=False は 3 つ以上の相手を名前で並べず数で言う（名前は図の箱にある。それでも図が入らないスライドのため）。
    folded: 図の列を畳んだ（fold）ときは、細い列の読み方を足す。near: 図をこの文書と直接つながる箱だけにした（fold の near）ときは、そう書く。"""
    d = m["docs"].get(doc_id)
    if not d:
        return []
    prev, nxt = neighbors(m, doc_id)

    def say(xs, verb, where=""):
        if not names and len(xs) > 2:
            return f"{len(xs)} つの成果物（図の{where}）" + verb
        parts = [f"{x['name']}" + (f"（{x['what']}）" if x["what"] and what else "") for x in xs]
        return "、".join(parts) + verb
    sub = d["phase"].split(SUB_MARK)[1] if SUB_MARK in d["phase"] else ""
    out = [f"この文書は{d.get('base_phase') or head_name(d['phase'])}のフェーズの成果物" + (f"（{sub}の版。図では同じフェーズの右の列）" if sub else "") + "である。"
           if d["phase"] != CROSS and not d.get("input") else "この文書はフェーズをまたいで使う成果物である。"]
    out.append(("この文書は、" + say(prev, "を受けて作る。", "左から入る矢印の元")) if prev else "この文書は、案件の最初に作る（前の成果物を受けない）。")
    out.append(("内容は、" + say(nxt, "へ引き継ぐ。", "右へ出る矢印の先")) if nxt else "この文書の内容を受ける次の成果物は、目録にまだ無い。")
    return out + figure_note("この文書", folded=folded, near=near)


def figure_note(subject: str, folded: bool = False, near: bool = False) -> list[str]:
    """位置づけの図の読み方の文（どれも「図の」で始める。図の無い所〈Excel〉では呼ぶ側が外せる）。subject は図の中心の文書
    （「この文書」、組の一覧にまとめる設計書では一覧の名前）。図の線は中心に出入りするものだけ（fold）。"""
    out = [f"図の太い枠が{subject}で、矢印は{subject}に出入りするつながりだけを示す（ほかの成果物どうしのつながりは成果物一覧の図にある）。"]
    if near:
        out.append(f"図の箱も、{subject}と直接つながる成果物だけにしている。")
    if folded:
        out.append(f"図の縦書きの名前だけの細い列は、{subject}と直接つながらないフェーズ。")
    return out


def fold(m: dict, focus: str, near: bool = False) -> dict:
    """位置づけの図のモデル: 線はこの文書に出入りするものだけにする（ほかの成果物どうしの線は成果物一覧の図にある。線が交わらない）。
    列はこの文書の列と、この文書が受け取る元・渡す先の列だけを開き、ほかの列は畳む（folded。箱を出さず、列の名前だけを縦書きで出す）。
    開いた列の箱は全部残す（その列にほかに何があるかが分かる）。列が増えても、開く列はこの文書の前後だけなので図の幅が足りる。
    near=True: さらに、箱をこの文書と直接つながるものだけにする（near。それでもスライドに入らないとき）。
    この文書が横断の帯にあるときは、列を全部畳む（横断の文書はフェーズの列の矢印を持たない）。"""
    if focus not in m["docs"]:
        return m
    edges = [e for e in m["edges"] if focus in (e["from"], e["to"])]
    keep_ids = ({focus} | {x for e in edges for x in (e["from"], e["to"])}) if near else set(m["docs"])
    keep = {m["docs"][focus]["phase"]} | {m["docs"][x]["phase"] for e in edges for x in (e["from"], e["to"])}
    keep |= {head_name(p) for p in keep if SUB_MARK in p}   # 分けた版の列を開くときは、見出しをまとめるもとの列も開く
    folded = [p for p in m["phases"] if p not in keep]
    docs = {i: d for i, d in m["docs"].items() if (d["phase"] not in folded and i in keep_ids) or d["phase"] == CROSS}
    # 畳んだ列は、左隣の列と同じフェーズ（分けた版の列）なら出さない（同じ名前の細い列が並ばないよう）
    phs = [p for k, p in enumerate(m["phases"]) if not (p in folded and k and head_name(m["phases"][k - 1]) == head_name(p))]
    folded = [p for p in folded if p in phs]
    out = dict(m, docs=docs, phases=phs, order=[i for i in m["order"] if i in docs],
               edges=[e for e in edges if e["from"] in docs and e["to"] in docs],
               cross=[i for i in m["cross"] if i in docs], folded=folded,
               all_edges=[e for e in m.get("all_edges", m["edges"]) if e["from"] in docs and e["to"] in docs])   # 列の中の並びは全部の線で決める（成果物一覧の図と同じ並び）
    if near:
        out["near"] = True
    return out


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
        out.append(("根拠の表し方", "根拠は文書の名前と節・頁で示す。決定の記録・問合せ一覧などの一覧は「No.」（その一覧の ID の番号）で示す。"
                    + "".join(f"「{x['label']}」は「{x['name']}」を指す。" for x in ins)))
    return out


# ---------------------------------------------------------------- 配置（pt）
def _box_h(d: dict, w: float) -> tuple[float, list[str]]:
    lines = wrap(d["short"], w - 2 * PAD, FONT)
    sub = [d["sub"]] if d["sub"] else []
    if d.get("input") and d["sub"]:
        sub = wrap(d["sub"], w - 2 * PAD, SUB)
    h = 2 * PAD + len(lines) * FONT * LINE + len(sub) * SUB * LINE
    return h, lines + ["\x00" + s for s in sub]   # \x00 で始まる行は灰色の 2 行目


SPLIT = "\x01"   # 2 列に分けた列（split_column）の名前の後ろの印。見出しは元の列と 1 つにまとめる


def column_counts(m: dict) -> dict[str, int]:
    """列（フェーズ）ごとの箱の数（横断の帯は数えない）。"""
    cnt: dict[str, int] = {}
    for i in m["order"]:
        p = m["docs"][i]["phase"]
        if p != CROSS:
            cnt[p] = cnt.get(p, 0) + 1
    return cnt


def split_column(m: dict, k: int = 2, phase: str | None = None) -> dict | None:
    """箱の一番多い列（phase を渡せばその列）を k 列に分けたモデル（スライドで縦に入らないとき）。列の中の並び（_order）を上から k 等分し、左の列から順に置く。
    分けた列の見出しは layout が元の列とまとめて 1 つにする。箱が k より少なければ None。"""
    cnt = column_counts(m)
    if not cnt or max(cnt.values()) < k or (phase is not None and cnt.get(phase, 0) < k):
        return None
    ph = phase if phase is not None else max(m["phases"], key=lambda p: cnt.get(p, 0))
    ids = [i for i in _order(m) if m["docs"][i]["phase"] == ph]
    per = -(-len(ids) // k)
    names = [ph] + [ph + SPLIT * j for j in range(1, k)]
    docs = {i: dict(v) for i, v in m["docs"].items()}
    for n_, i in enumerate(ids):
        docs[i]["phase"] = names[n_ // per]
    at = m["phases"].index(ph)
    return dict(m, docs=docs, phases=m["phases"][:at] + names + m["phases"][at + 1:])


def head_name(p: str) -> str:
    """列の見出しに出すフェーズの名前（分けた列・分けた版の列は、もとのフェーズの名前）。"""
    return p.split(SUB_MARK)[0].rstrip(SPLIT)


def head_lines(name: str, w: float) -> list[str]:
    """フェーズの見出しの行（列の幅で折り返す。切らない）。"""
    return wrap(head_name(name), w - 8, HEAD_PT)


def layout(m: dict, col_w: float = COL_W, band: bool = True, v_gap: float = V_GAP) -> dict:
    """座標の一覧。{w, h, ncol, head_h, heads: [(x, w, 名前)], folds: [(x, w, 名前)], boxes: {ID: {x, y, w, h, lines}},
    edges: [{from, to, pts}], band: {...}}。
    v_gap: 列の中の箱の間（スライドで縦に入らないときに詰める）。列の間は通る線の本数で決める（MIN_GAP〜GAP）。
    畳んだ列（m["folded"]。fold）は幅 FOLD_W で、箱を置かない。見出しは列の幅で折り返し、行が増えれば見出しの段を高くする。"""
    cols = m["phases"]
    folded = set(m.get("folded") or ())
    cw = {p: (FOLD_W if p in folded else col_w) for p in cols}
    nl = max([len(head_lines(p, col_w)) for p in cols if p not in folded] or [1])
    head_h = HEAD_H + (nl - 1) * HEAD_PT * LINE
    top = head_h + CORRIDOR * (1 + sum(1 for e in m["edges"] if _span(m, e) > 1)) + 6
    boxes, ys = {}, {p: top for p in cols}
    tree: dict[tuple[str, str], str] = {}   # 同じ列の中のつながりの引き方（chain: 下辺 → 上辺 / bus: 幹から右へ）
    per: dict[str, list[str]] = {}
    for i in _order(m):
        p = m["docs"][i]["phase"]
        if p != CROSS and p not in folded:
            per.setdefault(p, []).append(i)
    for p, ids in per.items():
        order, level, kinds = _tree(m, ids)
        tree.update(kinds)
        for k, i in enumerate(order):
            ind = level[i] * INDENT
            h, lines = _box_h(m["docs"][i], col_w - ind)
            if k and any(kinds.get((j, i)) == "chain" for j in ids):
                ys[p] += max(CHAIN_GAP, v_gap) - v_gap
            boxes[i] = {"x": 0.0, "ind": ind, "y": ys[p], "w": col_w - ind, "h": h, "lines": lines}
            ys[p] += h + v_gap

    def place(gaps):
        colx, x = {}, 0.0
        for k, p in enumerate(cols):
            colx[p] = x
            x += cw[p] + (gaps[k] if k < len(gaps) else 0)
        for i, b in boxes.items():
            b["x"] = colx[m["docs"][i]["phase"]] + b["ind"]
        return colx, x
    # 1 回目: 列の間を GAP にして線を引き、列の間ごとの線の本数を数える。2 回目: 本数に合わせて列の間を詰めて引き直す
    colx, _ = place([GAP] * (len(cols) - 1))
    _, used = _route(m, boxes, cols, colx, cw, [GAP] * (len(cols) - 1), head_h, tree)
    gaps = []
    for k in range(len(cols) - 1):
        n = used.get(k, 0)
        if n == 0 and (cols[k] in folded or cols[k + 1] in folded):
            gaps.append(FOLD_GAP)
        else:
            gaps.append(min(GAP, max(MIN_GAP, 16 + SLOT * max(n - 1, 0) + 10)))
    colx, width = place(gaps)
    edges, _ = _route(m, boxes, cols, colx, cw, gaps, head_h, tree)
    height = max(ys.values()) if ys else top
    heads: list[tuple[float, float, str]] = []
    folds: list[tuple[float, float, str]] = []
    for p in cols:
        base = head_name(p)
        if p in folded:
            folds.append((colx[p], cw[p], base))
        elif p != base and heads and heads[-1][2] == base:   # 分けた列: 見出しを元の列から右の列の端まで伸ばす
            heads[-1] = (heads[-1][0], colx[p] + cw[p] - heads[-1][0], base)
        else:
            heads.append((colx[p], cw[p], p))
    if folds:   # 畳んだ列の名前（縦書き）が入る高さ
        height = max(height, top + max(len(p) for _, _, p in folds) * FONT * LINE + 14)
    out = {"w": width, "h": height, "body_h": height, "ncol": len(cols), "head_h": head_h, "heads": heads, "folds": folds, "top": top,
           "boxes": boxes, "edges": edges, "band": None}
    if band and m["cross"]:
        n = len(m["cross"])
        bw = max((width - (n - 1) * V_GAP) / n, BAND_MIN_W)   # 列を畳んで図が細いとき（横断の文書の位置づけ）も箱の幅は保つ
        out["w"] = max(width, n * bw + (n - 1) * V_GAP)
        y = height + 20
        bb = {}
        for k, i in enumerate(m["cross"]):
            d = m["docs"][i]
            lines = wrap(d["short"], bw - 2 * PAD, FONT)
            hh = 2 * PAD + len(lines) * FONT * LINE + SUB * LINE
            bb[i] = {"x": k * (bw + V_GAP), "y": y + 16, "w": bw, "h": hh, "lines": lines + ["\x00" + d["sub"]]}
        bh = max(b["h"] for b in bb.values())
        for b in bb.values():
            b["h"] = bh
        out["band"] = {"y": y, "label": "フェーズをまたいで使う成果物", "boxes": bb}
        out["h"] = y + 16 + bh
    return out


def _tree(m: dict, ids: list[str]) -> tuple[list[str], dict[str, int], dict[tuple[str, str], str]]:
    """1 つの列の中の並びと段（下げる数）と、同じ列の中のつながりの引き方。
    同じ列の引き継ぎ元が全部置けた箱を、最後に置いた元（親）の真下に並べる（深さ優先。複数の元から受ける箱は元を全部置いてから）。
    子が 1 つなら下げずに真下へ置き、親の下辺 → 子の上辺の矢印（chain）。子が 2 つ以上なら子を 1 段下げ、
    親の下辺の左寄りから縦の幹を下ろして各子の左辺へ入れる（bus）。下げる段が MAX_LEVEL を超える子と、親でない元からの線は、
    列の間の通り道で結ぶ（_route）。"""
    pos = {i: k for k, i in enumerate(ids)}
    es = m.get("all_edges", m["edges"])   # 位置づけの図（fold）でも並びは全部の線で決める
    srcs = {i: [e["from"] for e in es if e["to"] == i and e["from"] in pos and e["from"] != i] for i in ids}
    outs = {i: sorted({e["to"] for e in es if e["from"] == i and e["to"] in pos and e["to"] != i}, key=lambda x: pos[x]) for i in ids}
    parent: dict[str, str] = {}
    seen: list[str] = []

    def walk(i):
        seen.append(i)
        for k in outs[i]:
            if k not in seen and all(x in seen for x in srcs[k]):
                parent[k] = i
                walk(k)
    for i in ids:   # 元の無い箱から。循環などで残った箱は目録の順で
        if i not in seen and not srcs[i]:
            walk(i)
    for i in ids:
        if i not in seen:
            walk(i)
    kids = {i: [k for k in seen if parent.get(k) == i] for i in ids}
    order: list[str] = []
    level: dict[str, int] = {}
    kinds: dict[tuple[str, str], str] = {}

    def visit(i, lv):
        order.append(i)
        level[i] = lv
        ks = kids[i]
        for k in ks:
            if len(ks) == 1:
                kinds[(i, k)] = "chain"
                visit(k, lv)
            elif lv < MAX_LEVEL:
                kinds[(i, k)] = "bus"
                visit(k, lv + 1)
            else:
                visit(k, lv)
    for i in seen:
        if i not in parent:
            visit(i, 0)
    return order, level, kinds


def _span(m: dict, e: dict) -> int:
    ph = m["phases"]
    return abs(ph.index(m["docs"][e["to"]]["phase"]) - ph.index(m["docs"][e["from"]]["phase"]))


def _order(m: dict) -> list[str]:
    """列の中の並び: 引き継ぎの深さ（元の無い文書を 0 とした最長の段数）の浅い順、同じなら目録の順。
    元 → 先が上から下に並ぶので、同じ列の中の矢印が下向きにそろう。"""
    rank = {i: k for k, i in enumerate(m["order"])}
    depth: dict[str, int] = {}

    def dep(i, seen=()):
        if i in depth:
            return depth[i]
        if i in seen:
            return 0
        srcs = [e["from"] for e in m.get("all_edges", m["edges"]) if e["to"] == i]
        depth[i] = 1 + max((dep(x, seen + (i,)) for x in srcs), default=-1)
        return depth[i]
    return sorted((i for i in m["order"] if m["docs"][i]["phase"] != CROSS),
                  key=lambda i: (m["phases"].index(m["docs"][i]["phase"]), dep(i), rank[i]))


def _route(m: dict, boxes: dict, cols: list[str], colx: dict, cw: dict, gaps: list[float], head_h: float = HEAD_H,
           tree: dict | None = None) -> tuple[list[dict], dict]:
    """矢印の道（縦横の折れ線）。列の間の通り道に縦の線を 1 本ずつずらして置き、列を飛ぶ矢印は見出しの下の通り道を通る。
    箱の上は通らない（線が箱の字を横切らない）。返す: (線の一覧, {列の間の番号: 通る縦の線の本数})。"""
    es = [e for e in m["edges"] if e["from"] in boxes and e["to"] in boxes]
    ci = {p: i for i, p in enumerate(cols)}
    # 辺ごとの出入り口（右・左）の数
    ports: dict[tuple[str, str], list[dict]] = {}
    tree = tree or {}
    for e in es:
        a, b = m["docs"][e["from"]], m["docs"][e["to"]]
        fa, fb = ci[a["phase"]], ci[b["phase"]]
        kind = tree.get((e["from"], e["to"]))
        if kind == "chain":   # 真下の子: 下辺 → 上辺（左右の出入り口を使わない）
            e["_out"], e["_in"] = "b", "t"
            continue
        if kind == "bus":     # 下げた子: 親の下辺から幹を下ろし、子の左辺の一番上の口へ
            e["_out"], e["_in"] = "b", "l"
            ports.setdefault((e["to"], "l"), []).append(e)
            continue
        if fb == fa:   # 同じ列の中: 左の通り道（一番左の列だけ右）。右の通り道は次の列へ行く矢印に空けておく
            e["_out"] = e["_in"] = "l" if fa > 0 else "r"
        else:
            e["_out"] = "r" if fb > fa else "l"
            e["_in"] = "l" if fb > fa else "r"
        ports.setdefault((e["from"], e["_out"]), []).append(e)
        ports.setdefault((e["to"], e["_in"]), []).append(e)
    for (bid, _side), lst in ports.items():
        lst.sort(key=lambda e: boxes[e["to"] if e["from"] == bid else e["from"]]["y"])
    slot: dict[int, int] = {}
    corridor = 0

    def next_slot(gap: int, right: bool = False) -> float:
        """列 gap の右の通り道の x。左から詰める（right=True は右の列に寄せて右から詰める。同じ列の中の矢印）。"""
        key = (gap, right)
        k = slot.get(key, 0)
        slot[key] = k + 1
        base = colx[cols[gap]] + cw[cols[gap]]      # 列 gap の右端
        g = gaps[gap]
        n = max(1, int((g - 16) // SLOT))
        return (base + g - 8 - (k % n) * SLOT) if right else (base + 8 + (k % n) * SLOT)

    def port_y(bid, side, e):
        lst = ports[(bid, side)]
        b = boxes[bid]
        return b["y"] + b["h"] * (lst.index(e) + 1) / (len(lst) + 1)
    out = []
    for e in es:
        A, B = boxes[e["from"]], boxes[e["to"]]
        fa, fb = ci[m["docs"][e["from"]]["phase"]], ci[m["docs"][e["to"]]["phase"]]
        if e["_out"] == "b":
            if e["_in"] == "t":
                x = A["x"] + min(A["w"], B["w"]) / 2
                pts = [(x, A["y"] + A["h"]), (x, B["y"])]
            else:
                tx, y2 = A["x"] + TRUNK, port_y(e["to"], "l", e)
                pts = [(tx, A["y"] + A["h"]), (tx, y2), (B["x"], y2)]
            out.append({"from": e["from"], "to": e["to"], "what": e["what"], "pts": pts})
            continue
        y1, y2 = port_y(e["from"], e["_out"], e), port_y(e["to"], e["_in"], e)
        if fb == fa + 1:
            x = next_slot(fa)
            pts = [(A["x"] + A["w"], y1), (x, y1), (x, y2), (B["x"], y2)]
        elif fb == fa and e["_out"] == "l":
            x = next_slot(fa - 1, right=True)
            pts = [(A["x"], y1), (x, y1), (x, y2), (B["x"], y2)]
        elif fb == fa:
            x = next_slot(fa)
            pts = [(A["x"] + A["w"], y1), (x, y1), (x, y2), (B["x"] + B["w"], y2)]
        elif fb > fa:
            corridor += 1
            cy = head_h + CORRIDOR * corridor
            x1, x2 = next_slot(fa), next_slot(fb - 1)
            pts = [(A["x"] + A["w"], y1), (x1, y1), (x1, cy), (x2, cy), (x2, y2), (B["x"], y2)]
        elif fb == fa - 1:   # 隣の左の列へ戻る: 間の通り道を 1 本で（見出しの下の通り道まで上がらない）
            x = next_slot(fb)
            pts = [(A["x"], y1), (x, y1), (x, y2), (B["x"] + B["w"], y2)]
        else:
            corridor += 1
            cy = head_h + CORRIDOR * corridor
            x1, x2 = next_slot(fa - 1), next_slot(fb)
            pts = [(A["x"], y1), (x1, y1), (x1, cy), (x2, cy), (x2, y2), (B["x"] + B["w"], y2)]
        out.append({"from": e["from"], "to": e["to"], "what": e["what"], "pts": pts})
    used: dict[int, int] = {}
    for (g, _r), k in slot.items():
        used[g] = used.get(g, 0) + k
    return out, used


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


def svg(lay: dict, m: dict, focus: str | None = None, pal: dict | None = None, font: str = "", link=None, uid: str = "dm") -> str:
    """図の SVG（文字列）。focus の文書を太い枠と薄い藍の地で強調し、出入りする矢印を藍にする（ほかは灰）。
    link: 文書 ID → href（HTML の成果物一覧では、箱を押すとその文書へ）。"""
    c = pal or PALETTE["css"]
    pad = 8.0
    W, H = lay["w"] + 2 * pad, lay["h"] + 2 * pad
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H:.0f}" width="{W:.0f}" height="{H:.0f}" role="img" '
         f'aria-label="成果物の関連の図" style="{font}">',
         f'<defs><marker id="ar{uid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
         f'<path d="M0 0 L10 5 L0 10 z" fill="{c["muted"]}"/></marker>'
         f'<marker id="af{uid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
         f'<path d="M0 0 L10 5 L0 10 z" fill="{c["accent"]}"/></marker></defs>',
         f'<g transform="translate({pad},{pad})">']
    hh = lay.get("head_h", HEAD_H)
    for x, w, name in lay["heads"]:
        o.append(f'<rect x="{x:.1f}" y="0" width="{w:.1f}" height="{hh - 4:.1f}" fill="{c["focus"]}" stroke="none"/>')
        for k, ln in enumerate(head_lines(name, w)):
            o.append(f'<text x="{x + w / 2:.1f}" y="{HEAD_H - 9 + k * HEAD_PT * LINE:.1f}" font-size="{HEAD_PT:g}" font-weight="700" '
                     f'text-anchor="middle" fill="{c["ink"]}">{_e(ln)}</text>')
    for x, w, name in lay.get("folds", []):   # 畳んだ列: 細い帯に縦書きの名前
        o.append(f'<rect x="{x:.1f}" y="0" width="{w:.1f}" height="{lay["body_h"]:.1f}" fill="{c["bg"]}" stroke="{c["line"]}" stroke-dasharray="4 3"/>')
        o.append(f'<text x="{x + w / 2:.1f}" y="{lay["top"]:.1f}" font-size="{FONT:g}" fill="{c["muted"]}" '
                 f'style="writing-mode:vertical-rl">{_e(name)}</text>')
    for e in lay["edges"]:
        hot = focus and focus in (e["from"], e["to"])
        col = c["accent"] if hot else c["muted"]
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in e["pts"])
        title = f'<title>{_e(m["docs"][e["from"]]["name"])} → {_e(m["docs"][e["to"]]["name"])}{("：" + _e(e["what"])) if e["what"] else ""}</title>'
        o.append(f'<path d="{d}" fill="none" stroke="{col}" stroke-width="{2.0 if hot else 1.2}" '
                 f'opacity="{1 if (hot or not focus) else 0.55}" marker-end="url(#{"af" if hot else "ar"}{uid})">{title}</path>')
    def box(i, b):
        hot = focus == i
        near = focus and any(focus in (e["from"], e["to"]) and i in (e["from"], e["to"]) for e in lay["edges"])
        dim = focus and not hot and not near
        fill = c["focus"] if hot else c["bg"]
        sw = 2.6 if hot else 1.1
        stroke = c["accent"] if (hot or near) else c["line"]
        g = [f'<rect x="{b["x"]:.1f}" y="{b["y"]:.1f}" width="{b["w"]:.1f}" height="{b["h"]:.1f}" rx="3" fill="{fill}" '
             f'stroke="{stroke}" stroke-width="{sw}" stroke-dasharray="{"4 3" if m["docs"][i].get("input") else "none"}"/>']
        y = b["y"] + PAD
        for ln in b["lines"]:
            sub = ln.startswith("\x00")
            t = ln[1:] if sub else ln
            size = SUB if sub else FONT
            y += size * LINE
            g.append(f'<text x="{b["x"] + PAD:.1f}" y="{y - size * 0.3:.1f}" font-size="{size}" '
                     f'font-weight="{700 if (hot and not sub) else 400}" fill="{c["muted"] if sub else c["ink"]}">{_e(t)}</text>')
        inner = "".join(g)
        if link and link(i):
            inner = f'<a href="{_e(link(i))}">{inner}</a>'
        return f'<g opacity="{0.55 if dim else 1}"><title>{_e(m["docs"][i]["name"])}</title>{inner}</g>'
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


def png(lay: dict, m: dict, colors: dict, focus: str | None = None, family: str = "BIZ UDPGothic", scale: float = 2.0) -> bytes | None:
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

    def font(pt, bold=False):
        key = (pt, bold)
        if key not in fonts:
            fonts[key] = ImageFont.truetype(ff[0], int(pt * scale), index=ff[1])
        return fonts[key]

    def P(x, y):
        return ((x + pad) * scale, (y + pad) * scale)

    for x, w, name in lay["heads"]:
        dr.rectangle([P(x, 0), P(x + w, lay.get("head_h", HEAD_H) - 4)], fill=c["focus"])
        f = font(HEAD_PT)
        for k, ln in enumerate(head_lines(name, w)):
            tw = dr.textlength(ln, font=f)
            dr.text((P(x + w / 2, 0)[0] - tw / 2, P(0, 3 + k * HEAD_PT * LINE)[1]), ln, font=f, fill=c["ink"])
    for x, w, name in lay.get("folds", []):   # 畳んだ列: 縦書き（1 字ずつ下へ）
        dr.rectangle([P(x, 0), P(x + w, lay["body_h"])], fill=c["bg"], outline=c["line"], width=max(1, int(scale)))
        f = font(FONT)
        for k, ch in enumerate(name):
            tw = dr.textlength(ch, font=f)
            dr.text((P(x + w / 2, 0)[0] - tw / 2, P(0, lay["top"] + k * FONT * 1.1)[1]), ch, font=f, fill=c["muted"])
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
        dr.rectangle([P(b["x"], b["y"]), P(b["x"] + b["w"], b["y"] + b["h"])], fill=c["focus"] if hot else c["bg"],
                     outline=stroke, width=max(1, int((2.6 if hot else 1.1) * scale)))
        y = b["y"] + PAD
        for ln in b["lines"]:
            sub = ln.startswith("\x00")
            t = ln[1:] if sub else ln
            size = SUB if sub else FONT
            dr.text(P(b["x"] + PAD, y + size * 0.1), t, font=font(size), fill=c["muted"] if sub else c["ink"])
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
