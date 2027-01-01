#!/usr/bin/env python3
"""業務の対象（受注・請求など）の状態遷移図の組み立てと配置。スライド（render_slides）と HTML（diagrams）が同じ座標を描く。

図の形（UML 2.5.1 の状態機械の図にならう）: 状態の箱は 1 つずつ・始まりは黒丸・終わりは二重丸・矢印に「きっかけ［条件］」。
上の段に普段の流れ、下の段に脇道（保留・取り消しなど）。誰が・詳しい条件・関わる機能は図に書かず、Excel の「状態」のシートで読む。

原本（業務要件の processes の states）の任意の欄:
  main_path            普段の流れの状態の並び。無ければ order と遷移から推す（推した事を notes に入れる）
  transitions[].label  矢印の短い字（「登録時の確認［通る］」）。無ければ trigger と when から、括弧の補足を外して作る

subjects(業務要件) → 対象ごとの組（同じ対象が 2 つの業務にあれば 1 つにまとめ、食い違いを notes に入れる）
sheets(組, 幅, 高さ) → 枚ごとの配置（inch）。1 枚に入らなければ、箱を広げる → 全体の 1 枚と段階ごとの枚に分ける → 表の枚にする
（分けた枚の数が状態の数に届くときも表の枚にする）。段階の枚には、ほかの段階へ移る先と、ほかの段階から入る元を破線の箱で置く。
                       字は切らない。どの対象も必ず 1 枚以上を返す（例外にしない）
fit_notes(組, 枚)    → 段階に分けた・表の枚にした対象と、図 1 枚にするための直し方
problems(配置)       → 線が箱・字にかかる、字や箱が重なる、図の外へ出る所

配置の作り: 普段の流れを 1 段に並べ、上下の段をつなぐ矢印は 1 本ずつ自分の縦の通り道と字の場所を持つ。
通り道と箱の辺の間は、横線だけの帯（帯の中で段をずらす）でつなぐ。字の場所に線を通さないので、矢印が増えても字にかからない。
"""
from __future__ import annotations

import copy
import functools
import itertools
import json
import math
import re
import unicodedata

import line_breaks as LB

START = "（始まり）"
SIZE = (12.33, 4.15)                # 図の広さ（inch。16:9 のスライドの、冒頭の文と凡例の間）
MAX_STATES, MAX_EDGES = 12, 18      # 1 枚に入れる限り。超えたら段階に分ける
LONG_LABEL = 30                     # 矢印の字がこれ（全角の字数）を超えたら、短い字（label）を書くよう知らせる
LONG_NAME = 20                      # 状態の名前の字数の目安
PT, BOX_PT, LINE_H = 10.5, 12, 0.19
_START = re.compile(r"[（(]?(始まり|開始|start)[）)]?", re.I)
_SIDE = re.compile(r"保留|取り?消|返品|差し?戻|却下|否認|一部|中止|打ち?切|失注|無効|失敗|エラー|破棄|辞退|期限切れ|停止")
_PAREN = re.compile(r"（[^（）]*）|\([^()]*\)")


def norm(v) -> str:
    return "" if v is None else re.sub(r"\s+", " ", str(v)).strip()


def _bare(v) -> str:
    """括弧の補足を外した文。全部が括弧なら元の文のまま。"""
    t = norm(v)
    return _PAREN.sub("", t).strip() or t


# ---------------------------------------------------------------- 原本を読む
def _rows(bp) -> tuple[dict, list[str], list]:
    st = bp.get("states")
    trs = bp.get("transitions") or []
    if isinstance(st, dict):
        return st, [norm(x) for x in st.get("order") or [] if norm(x)], st.get("transitions") or trs
    return {}, [norm(x) for x in st if norm(x)] if isinstance(st, list) else [], trs


def _edge(t: dict, bid: str, say) -> dict:
    trigger, when = _bare(t.get("trigger")), _bare(t.get("when"))
    text = norm(t.get("label")) or trigger + (f"［{when}］" if when else "")
    return {"from": START if not norm(t.get("from")) or _START.fullmatch(norm(t.get("from"))) else norm(t.get("from")), "to": norm(t.get("to")),
            "text": say(text), "labeled": bool(norm(t.get("label"))), "bps": [bid], "by": norm(t.get("by")), "rows": [(bid, t)],
            "core": (trigger, when, norm(t.get("by")))}


def infer_main(order: list[str], edges: list[dict]) -> list[str]:
    """普段の流れを推す: 始まりの行き先から、order の前から後ろへ進む一番長い道。保留・取り消しなど脇道の言葉の状態は通らない。"""
    if not order:
        return []
    pos = {s: i for i, s in enumerate(order)}
    first = next((e["to"] for e in edges if e["from"] == START), order[0])
    ok = [s for s in order if s == first or (pos[s] > pos[first] and not _SIDE.search(s))]
    best: dict[str, list[str]] = {}
    for s in reversed(ok):
        nexts = [best[e["to"]] for e in edges if e["from"] == s and e["to"] in best and pos[e["to"]] > pos[s]]
        best[s] = [s] + max(nexts, key=len, default=[])
    return best[first]


def subjects(br_doc, say=None) -> list[dict]:
    """業務の対象ごとの組。say: 図に出す字を読み手の言葉に直す関数。
    返す: [{of, processes: [{id, name}], order, main, main_from, edges, finals, notes: [{kind, text}]}]"""
    say = say or (lambda x: x)
    groups: dict[str, list] = {}
    for bp in (br_doc or {}).get("processes") or [] if isinstance(br_doc, dict) else []:
        if not isinstance(bp, dict):
            continue
        st, order, trs = _rows(bp)
        if trs or order or norm(st.get("of")):      # 遷移がまだ無い対象も捨てない
            of = norm(st.get("of")) or norm(bp.get("subject")) or norm(bp.get("name")) or norm(bp.get("id"))
            groups.setdefault(of, []).append((bp, st, order, trs))
    return [_subject(of, rows, say) for of, rows in groups.items()]


def _differ(a: tuple, b: tuple, aid: str, bid: str) -> str:
    """2 つの業務の遷移の、違う項目の名前と両方の値。a・b は (きっかけ, 条件, 誰が)。"""
    return "、".join(f"{name}が違う（{aid} は「{x or '記載なし'}」、{bid} は「{y or '記載なし'}」）" for name, x, y in zip(("きっかけ", "条件", "誰が"), a, b) if x != y)


def _subject(of: str, rows: list, say) -> dict:
    notes: list[dict] = []

    def note(kind, text):
        notes.append({"kind": kind, "text": text})
    order: list[str] = []
    edges: list[dict] = []
    seen: list[tuple[str, set, list]] = []        # 業務ごとの (ID, 状態, 遷移)
    main, main_bp = [], ""
    for bp, st, own, trs in rows:
        bid = norm(bp.get("id")) or norm(bp.get("name"))
        mine: list[dict] = []
        for t in trs:
            if not isinstance(t, dict) or not norm(t.get("to")):
                note("読めない行", f"{bid} の遷移に行き先（to）が無い: {norm(t)[:60]}")
                continue
            e = _edge(t, bid, say)
            if any((x["from"], x["to"], x["core"], x["text"]) == (e["from"], e["to"], e["core"], e["text"]) for x in mine):
                note("重複", f"{bid} に同じ遷移が 2 行ある: {e['from']} → {e['to']}（{e['text']}）")
                continue
            mine.append(e)
            own += [s for s in (e["from"], e["to"]) if s not in own and s != START]
        states = set(own)
        pair = lambda x: (x["from"], x["to"])
        rest = []
        for core in (True, False):       # 先に中身の同じ遷移を 1 本にまとめ、次に、短い字が同じ遷移をまとめる（同じ業務の中の行どうしは比べない）
            for e in mine if core else rest:
                hit = next((x for x in edges if pair(x) == pair(e) and bid not in x["bps"] and (x["core"] == e["core"] if core else x["text"] == e["text"])), None)
                if not hit:
                    (rest if core else edges).append(e)
                    continue
                if not core:
                    note("食い違い", f"{e['from']} → {e['to']} の{_differ(hit['core'], e['core'], hit['bps'][0], bid)}")
                if e["labeled"] and hit["labeled"] and e["text"] != hit["text"]:
                    note("短い字", f"{e['from']} → {e['to']} の短い字（label）が、{hit['bps'][0]}（{hit['text']}）と {bid}（{e['text']}）で違う。図には {hit['bps'][0]} の字を出す")
                elif e["labeled"]:
                    hit.update(text=e["text"], labeled=True)
                hit["bps"].append(bid)
                hit["rows"] += e["rows"]
        for oid, _, oedges in seen:
            for k in dict.fromkeys(pair(x) for x in oedges if any(pair(y) == pair(x) for y in mine)):
                one, two = ([x for x in edges if pair(x) == k and i in x["bps"] and j not in x["bps"]] for i, j in ((oid, bid), (bid, oid)))
                said = ["・".join(x["text"] for x in v) for v in (one, two)]
                if len(one) == len(two) == 1:
                    note("食い違い", f"{k[0]} → {k[1]} の{_differ(one[0]['core'], two[0]['core'], oid, bid)}")
                elif one and two:
                    note("食い違い", f"{k[0]} → {k[1]} の遷移が、{oid}（{said[0]}）と {bid}（{said[1]}）で違う")
                elif one or two:
                    has, lacks, t = (oid, bid, said[0]) if one else (bid, oid, said[1])
                    note("食い違い", f"{k[0]} → {k[1]} の遷移「{t}」は {has} にあり、{lacks} に無い")
        for oid, ostates, oedges in seen:
            for a, b, has, lacks in ((oedges, mine, oid, bid), (mine, oedges, bid, oid)):
                for f, to in dict.fromkeys((x["from"], x["to"]) for x in a):
                    if f != START and {f, to} <= ostates & states and not any((x["from"], x["to"]) == (f, to) for x in b):
                        note("食い違い", f"{f} → {to} は {has} にあり、{lacks} に無い（どちらの業務にも 2 つの状態がある）")
        seen.append((bid, states, mine))
        order += [s for s in own if s not in order]
        given = [norm(x) for x in st.get("main_path") or [] if norm(x)] if isinstance(st.get("main_path"), list) else []
        if given and main and given != main:
            note("食い違い", f"普段の流れ（main_path）が {main_bp}（{'→'.join(main)}）と {bid}（{'→'.join(given)}）で違う")
        if given and not main:
            main, main_bp = given, bid
    main_from = "記載" if main else "推定"
    if main:
        gone = [s for s in main if s not in order]
        if gone:
            note("普段の流れの誤り", f"普段の流れ（main_path）の {'・'.join(gone)} が、状態の並び（order）に無い")
            main = [s for s in main if s in order]
        main = list(dict.fromkeys(main))
        for a, b in zip(main, main[1:]):
            if not any((e["from"], e["to"]) == (a, b) for e in edges):
                note("普段の流れの誤り", f"普段の流れ（main_path）の {a} → {b} の遷移が無い")
    if not edges:
        main = order
        note("遷移無し", f"状態の遷移（transitions）が無い。{'状態だけを並べた' if order else '状態の並び（order）も無い'}。どの状態からどの状態へ、何をきっかけに移るかを書く")
    elif not main:
        main_from, main = "推定", infer_main(order, edges)
        note("推定", f"普段の流れの記載（main_path）が無く、{'→'.join(main)} と推した。合っていれば原本に書く")
    if edges and not any(e["from"] == START for e in edges):
        note("始まり", f"始まりからの遷移が無い。図では {main[0] if main else '最初の状態'} を始まりにした")
    for i, e in enumerate(edges):
        e["id"] = f"e{i}"
        if LB.zen(e["text"]) > LONG_LABEL:
            note("長い字", f"{e['from']} → {e['to']} の矢印の字が長い（{math.ceil(LB.zen(e['text']))} 字）。短い字（label）を {LONG_LABEL} 字までで書く")
        if not e["text"]:
            note("きっかけ無し", f"{e['from']} → {e['to']} にきっかけ（trigger）も条件（when）も無い")
    outs = {e["from"] for e in edges if e["to"] != e["from"]}
    if len(order) > MAX_STATES or len(edges) > MAX_EDGES:
        note("枚数", f"状態 {len(order)}・遷移 {len(edges)} は、1 枚の目安（{MAX_STATES} 状態・{MAX_EDGES} 遷移まで）を超える")
    return {"of": of, "processes": [{"id": norm(bp.get("id")), "name": norm(bp.get("name"))} for bp, *_ in rows], "order": order, "main": main,
            "main_from": main_from, "edges": edges, "finals": [s for s in order if s not in outs] if edges else [], "notes": notes, "table": _table(order, edges, say)}


def _table(order: list[str], edges: list[dict], say) -> list[tuple[str, str, str, str]]:
    """表の枚の行（元の状態, 移る先, きっかけ, 条件）。原本の文のまま。遷移の無い状態は、移る先を空にして残す。"""
    def said(e, key):
        return "／".join(dict.fromkeys(say(norm(t.get(key))) for _, t in e["rows"] if norm(t.get(key))))
    used = {s for e in edges for s in (e["from"], e["to"])}
    return [(e["from"], e["to"], said(e, "trigger") or ("" if said(e, "when") else e["text"]), said(e, "when")) for e in edges] + \
        [(s, "", "", "") for s in order if s not in used]


# ---------------------------------------------------------------- 字
def width_em(s: str) -> float:
    """字の幅（em）。英数は render_slides と同じく BIZ UDPGothic の幅に寄せる。"""
    return sum(1.0 if unicodedata.east_asian_width(c) in "WFA" else 0.72 if c.isupper() else 0.62 if c.isdigit() else 0.32 if c == " " else 0.55 for c in str(s))


@functools.lru_cache(maxsize=20000)
def _wrap(text: str, w: float, pt: float) -> tuple[str, ...]:
    per = max(1.0, w * 72 / pt / 1.05)
    i = text.find("［")
    parts = [text[:i], text[i:]] if 0 < i and width_em(text) > per else [text]      # 条件は次の行から
    return tuple(ln.strip() for p in parts for ln in LB.wrap(p, per, width_em, key="state_em", breaks=""))


@functools.lru_cache(maxsize=20000)
def _fit(text: str, limit: int, pt: float = PT, lo: float = 0.8, hi: float = 4.0) -> tuple[tuple[str, ...], float, float] | None:
    """limit 行までに入る一番細い幅の (行, 幅, 高さ)。"""
    if not text:
        return (), 0.0, 0.0
    w = lo
    while w <= hi:
        lines = _wrap(text, w, pt)
        if len(lines) <= limit:
            return lines, max(width_em(x) for x in lines) * pt * 1.05 / 72 + 0.1, len(lines) * LINE_H * pt / PT + 0.04
        w += 0.1
    return None


# ---------------------------------------------------------------- 位置を決める部品
def _solve(n: int, cons: list, lo: list, hi: list):
    """x[j] >= x[i] + d と lo <= x <= hi を満たす並び。一番左へ寄せた形と一番右へ寄せた形の真ん中（どちらも条件を満たすので、真ん中も満たす）。"""
    left, right = list(lo), list(hi)
    for vals, sign in ((left, 1), (right, -1)):
        for _ in range(n + 2):
            moved = False
            for i, j, d in cons:
                if sign > 0 and vals[i] + d > vals[j] + 1e-9:
                    vals[j], moved = vals[i] + d, True
                elif sign < 0 and vals[j] - d < vals[i] - 1e-9:
                    vals[i], moved = vals[j] - d, True
            if not moved:
                break
        else:
            return None
    if any(a > b + 1e-6 for a, b in zip(left, right)):
        return None
    return [(a + b) / 2 for a, b in zip(left, right)]


def _spread(want: list[float], sep: list[float], lo: float, hi: float) -> list[float] | None:
    """want に近く、隣との間が sep 以上で lo〜hi に入る並び（最小二乗。隣と同じ値にまとめる方法）。"""
    off = [0.0]
    for d in sep:
        off.append(off[-1] + d)
    if lo + off[-1] > hi + 1e-6:
        return None
    blocks: list[list[float]] = []
    for w, o in zip(want, off):
        blocks.append([w - o, 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            v, k = blocks.pop()
            blocks[-1] = [(blocks[-1][0] * blocks[-1][1] + v * k) / (blocks[-1][1] + k), blocks[-1][1] + k]
    flat = [min(max(v, lo), hi - off[-1]) for v, k in blocks for _ in range(int(k))]
    return [v + o for v, o in zip(flat, off)]


def _channel(nets: list[tuple[float, float]], straight: list[float]) -> tuple[list[int], int]:
    """上の口 a から下の口 b へ、横線 1 本でつなぐ帯。返す: (線ごとの段（上から 0）, 段の数)。交わりの少ない順を選ぶ。"""
    n = len(nets)

    def run(order):
        lv = {}
        for i in order:
            a, b = sorted(nets[i])
            lv[i] = max([lv[j] + 1 for j in lv if min(nets[j]) < b + 0.1 and a - 0.1 < max(nets[j])], default=0)
        c = 0
        for i, j in itertools.permutations(range(n), 2):
            if lv[i] < lv[j]:
                (ai, bi), (aj, bj) = nets[i], nets[j]
                c += (min(aj, bj) < bi < max(aj, bj)) + (min(ai, bi) < aj < max(ai, bi))
        return c, max(lv.values(), default=-1) + 1, [lv[i] for i in range(n)]
    if n <= 5:
        orders = itertools.permutations(range(n))
    else:
        by = sorted(range(n), key=lambda i: nets[i][0])
        orders = [by, by[::-1], sorted(by, key=lambda i: nets[i][1]), sorted(by, key=lambda i: -nets[i][1]), sorted(by, key=lambda i: abs(nets[i][0] - nets[i][1])),
                  [i for i in by if nets[i][1] < nets[i][0]] + [i for i in by[::-1] if nets[i][1] >= nets[i][0]],
                  [i for i in by[::-1] if nets[i][1] >= nets[i][0]] + [i for i in by if nets[i][1] < nets[i][0]]]
    _, k, lv = min(run(list(o)) for o in orders)
    return lv, k


def _loop_ports(n_left: int, slots: list[float], n_right: int) -> tuple[list[float], float]:
    """自分へ戻る線を横に並べるときの口の位置（箱の真ん中から）と、箱に要る幅。slots: 線ごとの字の幅。"""
    x, out = 0.0, []
    for _ in range(n_left):
        out.append(x)
        x += 0.2
    for w in slots:
        out += [x + w / 2 - 0.17, x + w / 2 + 0.17]
        x += w
    for k in range(n_right):
        out.append(x + 0.2 * k)
    mid = (out[0] + out[-1]) / 2
    return [v - mid for v in out], out[-1] - out[0] + 0.3


def _port_offsets(n_left: int, n_self: int, n_right: int, w: float, center_free: bool) -> list[float] | None:
    """箱の辺の口の位置（箱の真ん中から）。左へ向かう線・自分へ戻る線・右へ向かう線の順。center_free: 真ん中を終わりの印に空ける。"""
    n = n_left + n_self + n_right
    if not n:
        return []
    half = w / 2 - 0.12
    if center_free:
        out = []
        for k, sign in ((n_left, -1), (n_self + n_right, 1)):
            step = min(0.2, (half - 0.2) / max(1, k - 1))
            if k > 1 and step < 0.1:
                return None
            xs = sorted(sign * (0.2 + i * step) for i in range(k))
            out += xs
        return out
    step = min(0.34, 2 * half / max(1, n - 1))
    if n > 1 and step < 0.1:
        return None
    return [(i - (n - 1) / 2) * step for i in range(n)]


def _arcs(arcs: list[tuple[str, float, float, str]], width: float, room: bool = False):
    """同じ段の箱どうしを、段の外側を回ってつなぐ線。返す: ({id: (外側への距離, 字の行, 字の x, 幅, 高さ)}, 全体の高さ)。
    room: 字の場所を、自分より外側を回る線だけよけて決める（内側の線は字の高さまで来ない）。"""
    lv: dict[str, int] = {}
    ext: dict[str, tuple[float, float]] = {}
    lab: dict[str, tuple] = {}
    for aid, x1, x2, text in sorted(arcs, key=lambda a: abs(a[1] - a[2])):
        a, b = min(x1, x2), max(x1, x2)
        cuts = sorted([0.0, width] + [x for o in arcs if o[0] != aid and not (room and o[0] in lv) for x in o[1:3]])
        best = None
        for limit in (1, 2, 3, 4, 6, 9):
            f = _fit(text, limit, lo=0.8 if limit > 2 else 1.0)
            if f is None:
                continue
            for p, q in zip(cuts, cuts[1:]):
                p, q = p + (0.06 if p else 0), q - (0.06 if q != width else 0)
                if q - p < f[1] or min(q, b) - max(p, a) < min(0.12, (b - a) / 2):
                    continue
                x = min(max((a + b) / 2 - f[1] / 2, p), q - f[1])
                x = min(max(x, a - f[1] + 0.1), b - 0.1)
                if x < p - 1e-6 or x + f[1] > q + 1e-6:
                    continue
                far = max(0.0, a - x) + max(0.0, x + f[1] - b)
                key = (limit > 3, far > 0.3 and limit < 3, limit, far)
                if best is None or key < best[0]:
                    best = (key, f, x)
        if best is None:
            return None
        _, f, x = best
        e = (min(a, x), max(b, x + f[1]))
        lv[aid] = max([lv[k] + 1 for k in lv if ext[k][0] < e[1] + 0.08 and e[0] - 0.08 < ext[k][1]], default=0)
        ext[aid], lab[aid] = e, (f[0], x, f[1], f[2])
    out, d = {}, 0.18
    for k in range(max(lv.values(), default=-1) + 1):
        for aid in [i for i in lv if lv[i] == k]:
            out[aid] = (d, *lab[aid])
        d += max(lab[i][3] for i in lv if lv[i] == k) + 0.16
    return out, (d - 0.08 if lv else 0.0)


# ---------------------------------------------------------------- 1 枚の配置
def _side_orders(sides: list[str], mid: list[tuple[int, str]], low: list[tuple[str, str]], n_main: int) -> list[list[str]]:
    """下の段の並びの候補。上下をつなぐ線の交わりと、下の段どうしの遠い線が少ない順に 3 つ。"""
    mean = {s: (lambda v: sum(v) / len(v) if v else None)([m for m, t in mid if t == s]) for s in sides}
    for _ in sides:       # 上の段とつながらない状態は、つながる相手の隣
        for a, b in low:
            for s, t in ((a, b), (b, a)):
                if mean[s] is None and mean[t] is not None:
                    mean[s] = mean[t] + (0.1 if s == b else -0.1)
    mean = {s: n_main / 2 if v is None else v for s, v in mean.items()}
    base = sorted(sides, key=lambda s: mean[s])

    def cost(p):
        pos = {s: i for i, s in enumerate(p)}
        c = sum(3 for (m1, s1), (m2, s2) in itertools.combinations(mid, 2) if (m1 - m2) * (pos[s1] - pos[s2]) < 0)
        c += sum(2.5 * max(0, abs(pos[a] - pos[b]) - 1) for a, b in low)
        return c + sum(0.2 * abs(mean[s] - (i + 0.5) * n_main / len(p) + 0.5) for s, i in pos.items())
    if len(sides) <= 6:
        return [list(p) for p in sorted(itertools.permutations(base), key=cost)[:3]]
    cur, c = list(base), cost(base)
    better = True
    while better:
        better = False
        for i, j in itertools.combinations(range(len(cur)), 2):
            t = list(cur)
            t[i], t[j] = t[j], t[i]
            if cost(t) < c - 1e-9:
                cur, c, better = t, cost(t), True
    return [cur] if cur == base else [cur, base]


def _free_port(want: float, x: float, w: float, used: list[float], avoid: list[float]) -> float | None:
    cands = [x - w / 2 + 0.12 + 0.04 * i for i in range(int((w - 0.24) / 0.04) + 1)]
    ok = [c for c in cands if all(abs(c - u) >= 0.15 for u in used) and all(abs(c - a) >= 0.07 for a in avoid)]
    return min(ok, key=lambda c: abs(c - want), default=None)


def _slot(text: str) -> float:
    """自分へ戻る線を横に並べるときの、線 1 本の幅。"""
    f = _fit(text, 3, lo=0.6) or _fit(text, 9, lo=0.6)
    return max(0.6, (f[1] if f else 4.0) + 0.1)


def _need(s: str, arcs: list[dict], free: bool, room: str) -> float:
    """箱の外を回る線の口を並べるのに要る、箱の幅。free: 真ん中を終わりの印に空ける。"""
    own = [e for e in arcs if e["from"] == e["to"] == s]
    n = sum((e["from"] == s) + (e["to"] == s) for e in arcs)
    if room == "横" and own and not free:
        return _loop_ports(n - 2 * len(own), [_slot(e["text"]) for e in own], 0)[1]
    return 0.0 if n < 2 else 0.64 + 0.24 * n if free else 0.24 + (0.34 if own else 0.18) * (n - 1)


def _place(g: dict, sides: list[str], W: float, H: float, o: dict, flip: bool) -> dict | None:
    """1 通りの配置。入らなければ None。g: {nodes, main, lead, edges, finals}。"""
    nodes, main, edges = g["nodes"], g["main"], g["edges"]
    mi, si = {s: i for i, s in enumerate(main)}, {s: i for i, s in enumerate(sides)}
    room = o.get("room")
    text = {e["id"]: e["text"] for e in edges + ([g["lead"]] if g["lead"] else [])}
    straight, top, mid, low = {}, [], [], []
    for e in edges:
        a, b = e["from"], e["to"]
        if a in mi and b in mi:
            if mi[b] == mi[a] + 1 and mi[a] not in straight:
                straight[mi[a]] = e
            else:
                top.append(e)
        elif a in si and b in si:
            low.append(e)
        else:
            mid.append(e)
    # 箱の大きさ
    size = {}
    down = {s: sum(s in (e["from"], e["to"]) for e in mid) for s in main + sides}
    for s in main + sides:
        n = nodes[s]
        if n["role"] == "start":
            size[s] = ((), 0.2, 0.2, BOX_PT)
            continue
        if n.get("w"):
            lines = [x for t in n["text"].split("\n") for x in _wrap(t, n["w"] - 0.16, PT)]
            size[s] = (lines, n["w"], len(lines) * LINE_H + 0.16, PT)
            continue
        ghost = n["role"] == "ghost"        # 名前と段階の 2 行。ほかの箱と同じ高さに収める
        pt = PT if ghost else BOX_PT if o["wide"] else 11
        for k in range(1, 8) if room else (1, 2, 3) if o["wide"] else (1, 2, 3, 4) if o.get("whole") else (2, 3, 4):
            f = [_fit(t, 1 if ghost and j else k, pt, lo=0.5, hi=(2.2 if o["wide"] else 1.5) if room else 1.4 if o["wide"] else 0.95)      # 「（段階 n）」は折らない
                 for j, t in enumerate(n["text"].split("\n"))]
            if all(f):
                break
        else:
            return None
        lines = [x for t in f for x in t[0]]
        w = max(max(t[1] for t in f) + 0.1, 1.15 if o["wide"] else 0.68, 0.2 * down[s] + 0.24)
        if room:       # 箱の外を回る線の口（自分へ戻る線は 2 つ）が並ぶだけの幅にする
            w = max(w, _need(s, top if s in mi else low, s in si and s in g["finals"], room))
        size[s] = (lines, w, max(0.5, sum(t[2] for t in f) + (0.04 if ghost else 0.08)), pt)
    ww = {s: size[s][1] for s in size}
    hM, hS = max(size[s][2] for s in main), max([size[s][2] for s in sides], default=0.0)
    # 上の段の上の辺の口
    ports: dict[tuple[str, str, int], float] = {}
    rng: dict[str, tuple[float, float]] = {}
    for row, idx, arcs in ((main, mi, top), (sides, si, low)):
        for s in row:
            left, own, right = [], [], []
            for k, e in enumerate(arcs):
                a, b = idx[e["from"]], idx[e["to"]]
                if a == b == idx[s]:
                    own += [(k, 0, (e["id"], s, 0)), (k, 1, (e["id"], s, 1))]
                    continue
                for me, you, end in ((a, b, 0), (b, a, 1)):
                    if me == idx[s]:
                        (left if you < me else right).append((abs(you - me) if you < me else -abs(you - me), k if you < me else -k, (e["id"], s, end)))
            free = row is sides and s in g["finals"]
            if room == "横" and own and not free:
                off = _loop_ports(len(left), [_slot(text[x[2][0]]) for x in own if not x[1]], len(right))[0]
            else:
                off = _port_offsets(len(left), len(own), len(right), ww[s], free)
                if room == "入れ子":      # 内側から順に回す
                    own = [(k if not end else 2 * len(arcs) - k, 0, key) for k, end, key in own]
            if off is None:
                return None
            keys = [x[2] for x in sorted(left) + sorted(own) + sorted(right)]
            ports.update(zip(keys, off))
            rng[s] = (min(off, default=0.0), max(off, default=0.0))
    # 上下をつなぐ矢印の並びと、字を置く側
    lanes = sorted(mid, key=lambda e: (lambda m, s, d: (mi[m], si[s], d if not flip else not d))(
        *((e["from"], e["to"], 0) if e["from"] in mi else (e["to"], e["from"], 1))))
    ends = [(e["from"], e["to"]) if e["from"] in mi else (e["to"], e["from"]) for e in lanes]
    fits = [_fit(text[e["id"]], o["lane"], lo=0.95 if o["wide"] else 0.8) for e in lanes]
    if any(f is None for f in fits):
        return None
    group: dict[str, list[int]] = {}
    for k, (m, _) in enumerate(ends):
        group.setdefault(m, []).append(k)
    left_side = [len(group[m]) > 1 and group[m][0] == k or (len(group[m]) == 1 and m == main[-1] and len(main) > 1) for k, (m, _) in enumerate(ends)]
    lw = [(f[1] + 0.05 if lf else 0.08, 0.08 if lf else f[1] + 0.05) for f, lf in zip(fits, left_side)]
    # 横の位置（変数: 上の段の箱・縦の通り道）
    nM, n = len(main), len(main) + len(lanes)
    cons = []
    gapfit = {}
    for i in range(nM - 1):
        a, b = main[i], main[i + 1]
        gap = 0.7 if a in g["finals"] else 0.4 if o["wide"] else 0.26
        d = (ww[a] + ww[b]) / 2 + gap
        if i in straight and text[straight[i]["id"]]:
            f = _fit(text[straight[i]["id"]], o["main"], lo=0.95 if o["wide"] else 0.75)
            if f is None:
                return None
            gapfit[i] = f
            d = max(d, (ww[a] + ww[b]) / 2 + f[1] + 0.12 if not o["over"] else f[1] + 0.14 + rng[a][1] - rng[b][0])
        cons.append((i, i + 1, d, 1.0))
    lead_w, lead_f = 0.0, None
    if g["lead"]:
        lead_w = 0.62
        if text["lead" if not g["lead"]["count"] else g["lead"]["id"]]:
            lead_f = _fit(text[g["lead"]["id"]], o["main"], lo=0.95 if o["wide"] else 0.75)
            if lead_f is None:
                return None
            lead_w = max(lead_w, lead_f[1] + 0.27 if not o["over"] else lead_f[1] + 0.1 - ww[main[0]] / 2 - rng[main[0]][0])
    lo = [ww[s] / 2 for s in main] + [w[0] for w in lw]
    hi = [W - ww[s] / 2 for s in main] + [W - w[1] for w in lw]
    lo[0] += lead_w
    if main[-1] in g["finals"]:
        hi[nM - 1] -= 0.55
    for k in range(len(lanes) - 1):
        cons.append((nM + k, nM + k + 1, max(0.24, lw[k][1] + lw[k + 1][0] + 0.1 if lw[k][1] > 0.08 or lw[k + 1][0] > 0.08 else 0.24), 0.35))
    for m, ks in group.items():
        near = ks if len(ks) <= 2 else ks[:2]
        for k in ks:
            if o["couple"] and k in near:
                r = ww[m] / 2 - 0.12
                cons += [(mi[m], nM + k, -r, 0), (nM + k, mi[m], -r, 0)]

    def at(t):
        return _solve(n, [(i, j, d + t * c) for i, j, d, c in cons], lo, hi)
    x = at(0.0)
    if x is None:
        return None
    a, b = 0.0, 1.6       # 余った幅を、箱と通り道の間に同じだけ配る
    for _ in range(9):
        t = (a + b) / 2
        y = at(t)
        a, b, x = (t, b, y) if y else (a, t, x)
    X = dict(zip(main, x))
    lx = x[nM:]
    for k, (m, _) in enumerate(ends):      # 箱の口の範囲をわずかに外れた通り道は、範囲の端へ寄せて、小さな折れを作らない
        r = ww[m] / 2 - 0.12
        near = min(max(lx[k], X[m] - r), X[m] + r)
        if abs(near - lx[k]) < 0.14 and all(abs(near - v) >= 0.2 for j, v in enumerate(lx) if j != k):
            lx[k] = near
    # 下の段の箱
    adj: dict[int, dict] = {}
    if sides:
        want, sep = [], []
        for s in sides:
            v = [lx[k] for k, (_, t) in enumerate(ends) if t == s]
            want.append(sum(v) / len(v) if v else None)
        for i, v in enumerate(want):
            if v is None:
                near = [want[si[t]] for e in low for t in (e["from"], e["to"]) if sides[i] in (e["from"], e["to"]) and want[si[t]] is not None]
                want[i] = near[0] if near else W / 2
        for i in range(len(sides) - 1):
            sep.append((ww[sides[i]] + ww[sides[i + 1]]) / 2 + 0.36)
            e = next((e for e in low if {si[e["from"]], si[e["to"]]} == {i, i + 1}), None)
            f = _fit(text[e["id"]], o["lane"], lo=0.8) if e else None
            if f:
                adj[i] = {"e": e, "f": f}
                sep[-1] = max(sep[-1], (ww[sides[i]] + ww[sides[i + 1]]) / 2 + f[1] + 0.12)
        lim = (ww[sides[0]] / 2, W - ww[sides[-1]] / 2)
        xs = _spread(want, sep, *lim)
        while xs is None and adj:       # 字の入る間を空けられなければ、下を回す線にする
            i = max(adj, key=lambda k: adj[k]["f"][1])
            del adj[i]
            sep[i] = (ww[sides[i]] + ww[sides[i + 1]]) / 2 + 0.36
            xs = _spread(want, sep, *lim)
        if xs is None:
            return None
        X.update(zip(sides, xs))
        for i, s in enumerate(sides):      # 通り道が 1 本だけの箱は、わずかなずれなら箱の方を寄せて、小さな折れを作らない
            v = [lx[k] for k, (_, t) in enumerate(ends) if t == s]
            r = ww[s] / 2 - 0.12
            if len(v) == 1 and 0 < abs(v[0] - X[s]) - r < 0.12:
                to = v[0] - r if v[0] > X[s] else v[0] + r
                near = [abs(to - X[t]) - (ww[s] + ww[t]) / 2 for t in sides[max(0, i - 1):i] + sides[i + 1:i + 2]]
                if ww[s] / 2 <= to <= W - ww[s] / 2 and min(near, default=1.0) >= 0.2 and not any(k in adj for k in (i - 1, i)):
                    X[s] = to
    # 上の帯・下の帯の口
    used: dict[str, list[float]] = {s: [] for s in main + sides}
    pin_m, pin_s = {}, {}
    for pins, col in ((pin_m, 0), (pin_s, 1)):
        for k, en in enumerate(ends):
            s = en[col]
            if abs(lx[k] - X[s]) <= ww[s] / 2 - (0.12 if ww[s] > 0.3 else 0.1) + 1e-6 and all(abs(lx[k] - u) >= 0.15 for u in used[s]):
                pins[k] = lx[k]
                used[s].append(lx[k])
    # 箱の横から入る（外側の通り道が、隣の箱との間に下りられるとき）
    enter: dict[int, str] = {}
    for s in sides:
        ks = [k for k, en in enumerate(ends) if en[1] == s and k not in pin_s]
        for side, k in (("left", min(ks, key=lambda k: lx[k], default=None)), ("right", max(ks, key=lambda k: lx[k], default=None))):
            if k is None or k in enter or nodes[s]["role"] == "start":
                continue
            edge = X[s] - ww[s] / 2 if side == "left" else X[s] + ww[s] / 2
            if (edge - lx[k] if side == "left" else lx[k] - edge) < 0.16:
                continue
            i = si[s] + (-1 if side == "left" else 1)
            if 0 <= i < len(sides):
                q = sides[i]
                far = X[q] + ww[q] / 2 if side == "left" else X[q] - ww[q] / 2
                if (lx[k] - far if side == "left" else far - lx[k]) < 0.12:
                    continue
                if any(v != side and ends[j][1] == q and abs(lx[j] - far) > abs(lx[k] - far) - 0.1 for j, v in enter.items()):
                    continue
            enter[k] = side
    for pins, col in ((pin_m, 0), (pin_s, 1)):
        for k in sorted(range(len(lanes)), key=lambda k: lx[k]):
            s = ends[k][col]
            if k in pins or (col and k in enter):
                continue
            p = _free_port(lx[k], X[s], ww[s], used[s], [v for j, v in enumerate(lx) if j != k])
            if p is None:
                return None
            pins[k] = p
            used[s].append(p)
    up = [k for k in range(len(lanes)) if abs(pin_m[k] - lx[k]) > 1e-6]
    dn = [k for k in range(len(lanes)) if k not in enter and abs(pin_s[k] - lx[k]) > 1e-6]
    lu, nu = _channel([(pin_m[k], lx[k]) for k in up], [])
    ld, nd = _channel([(lx[k], pin_s[k]) for k in dn], [])
    # 段の外側を回る線
    ta = _arcs([(e["id"], X[e["from"]] + ports[(e["id"], e["from"], 0)], X[e["to"]] + ports[(e["id"], e["to"], 1)], text[e["id"]]) for e in top], W, bool(room))
    loops = [e for e in low if e not in [v["e"] for v in adj.values()]]
    ba = _arcs([(e["id"], X[e["from"]] + ports[(e["id"], e["from"], 0)], X[e["to"]] + ports[(e["id"], e["to"], 1)], text[e["id"]]) for e in loops], W, bool(room))
    if ta is None or ba is None:
        return None
    # 縦の位置
    m_labs = [f[2] for f in gapfit.values()] + ([lead_f[2]] if lead_f else [])
    rise = max([h + 0.04 if o["over"] else max(0.0, h + 0.05 - hM / 2) for h in m_labs], default=0.0)
    tall = max([f[2] for f in fits], default=0.0)
    above = 0.18 + 0.13 * nu
    below = 0.2 + 0.13 * nd
    middle = above + tall + below if lanes else 0.45 if sides else 0.0
    s_labs = max([v["f"][2] + 0.05 for v in adj.values()], default=0.0)
    mark = 0.46 if any(s in g["finals"] for s in sides) else 0.0
    under = max(mark, s_labs - hS * 0.26 if s_labs else 0.0, 0.0)
    total = ta[1] + rise + hM + middle + hS + under + ba[1]
    if total > H + 1e-6:
        return None
    rest = H - total
    more = min(rest, max(0.0, 1.95 - middle)) if lanes else 0.0
    y0 = (rest - more) * (0.45 if sides else 0.5)
    yM = y0 + ta[1] + rise
    yc, yMb = yM + hM / 2, yM + hM
    yS = yMb + middle + more
    # 図形にする
    boxes, lines, labels, marks = [], [], [], []
    for s in main + sides:
        if nodes[s]["role"] == "start":
            continue
        ln, w, h, pt = size[s]
        y, h = (yM, hM) if s in mi else (yS, hS)
        boxes.append({"state": s, "x": X[s] - w / 2, "y": y, "w": w, "h": h, "role": nodes[s]["role"], "lines": list(ln), "pt": pt})

    def line(e, pts, main_=False):
        lines.append({"id": e["id"], "from": e["from"] if not e["from"].startswith("始まり#") else START, "to": e["to"], "pts": pts, "main": main_, "count": e.get("count", True),
                      **({"arrival": True} if e.get("arrival") else {})})

    def label(e, f, x_, y_, align):
        if f[0]:
            labels.append({"id": e["id"], "x": x_, "y": y_, "w": f[1], "h": f[2], "lines": list(f[0]), "align": align, "pt": PT,
                           "text": text.get(e["id"], ""), "along": align == "center"})
    for i, e in straight.items():
        p, q = X[main[i]] + ww[main[i]] / 2, X[main[i + 1]] - ww[main[i + 1]] / 2
        line(e, [(p, yc), (q, yc)], True)
        if i in gapfit:
            f = gapfit[i]
            c = (p + q) / 2
            if o["over"]:
                c = min(max(c, X[main[i]] + rng[main[i]][1] + 0.07 + f[1] / 2), X[main[i + 1]] + rng[main[i + 1]][0] - 0.07 - f[1] / 2)
            label(e, f, c - f[1] / 2, (yM - 0.04 if o["over"] else yc - 0.05) - f[2], "center")
    if g["lead"]:
        e, q = g["lead"], X[main[0]] - ww[main[0]] / 2
        dot = g["lead"].get("dot", True)
        p = max(0.0, q - max(lead_w if not o["over"] else 0.62, 0.62) - 0.25)
        line(e, [(p + (0.2 if dot else 0), yc), (q, yc)], True)
        if dot:
            marks.append({"kind": "start", "state": main[0], "x": p + 0.1, "y": yc, "r": 0.1})
        if lead_f:
            c = (p + (0.2 if dot else 0) + q) / 2
            if o["over"]:
                c = max(lead_f[1] / 2, min(c, X[main[0]] + rng[main[0]][0] - 0.07 - lead_f[1] / 2))
            label(e, lead_f, c - lead_f[1] / 2, (yM - 0.04 if o["over"] else yc - 0.05) - lead_f[2], "center")
    for e in top:
        d, ln, x_, w, h = ta[0][e["id"]]
        p, q = X[e["from"]] + ports[(e["id"], e["from"], 0)], X[e["to"]] + ports[(e["id"], e["to"], 1)]
        y = yM - rise - d
        line(e, [(p, yM), (p, y), (q, y), (q, yM)])
        label(e, (ln, w, h), x_, y - 0.03 - h, "center")
    zone0, zone1 = yMb + above, yS - below
    for k, e in enumerate(lanes):
        m, s = ends[k]
        pts = [(pin_m[k], yMb)]
        if k in up:
            y = yMb + 0.18 + 0.13 * lu[up.index(k)]
            pts += [(pin_m[k], y), (lx[k], y)]
        gapi = si[s] if enter.get(k) == "right" else si[s] - 1
        if k in enter:
            y = yS + hS * (0.24 if gapi in adj else 0.5)
            pts += [(lx[k], y), (X[s] - ww[s] / 2 if enter[k] == "left" else X[s] + ww[s] / 2, y)]
        else:
            if k in dn:
                y = zone1 + 0.05 + 0.13 * ld[dn.index(k)]
                pts += [(lx[k], y), (pin_s[k], y)]
            pts.append((pin_s[k], yS + hS / 2 - 0.1 if nodes[s]["role"] == "start" else yS))
        line(e, pts if e["from"] == m else pts[::-1])
        f = fits[k]
        y = zone0 + max(0.0, (zone1 - zone0 - f[2]) / 2)
        label(e, f, lx[k] - 0.05 - f[1] if left_side[k] else lx[k] + 0.05, y, "right" if left_side[k] else "left")
    for i, v in adj.items():
        e, f = v["e"], v["f"]
        busy = any((si[ends[k][1]] == i and d == "right") or (si[ends[k][1]] == i + 1 and d == "left") for k, d in enter.items())
        y = yS + hS * (0.74 if busy else 0.5)
        l_, r_ = sides[i], sides[i + 1]
        p, q = X[l_] + ww[l_] / 2, X[r_] - ww[r_] / 2
        v["y"] = y
        line(e, [(p, y), (q, y)] if e["from"] == l_ else [(q, y), (p, y)])
        label(e, f, (p + q) / 2 - f[1] / 2, y + 0.04, "center")
    for e in loops:
        d, ln, x_, w, h = ba[0][e["id"]]
        p, q = X[e["from"]] + ports[(e["id"], e["from"], 0)], X[e["to"]] + ports[(e["id"], e["to"], 1)]
        y = yS + hS + under + d
        base = [yS + hS / 2 + 0.1 if nodes[s]["role"] == "start" else yS + hS for s in (e["from"], e["to"])]
        line(e, [(p, base[0]), (p, y), (q, y), (q, base[1])])
        label(e, (ln, w, h), x_, y + 0.03, "center")
    for s in sides:
        if nodes[s]["role"] == "start":
            y = next((v["y"] for v in adj.values() if s in (v["e"]["from"], v["e"]["to"])), yS + hS / 2)
            marks.append({"kind": "start", "state": next(e["to"] for e in edges if e["from"] == s), "x": X[s], "y": y, "r": 0.1})
    for s in main + sides:
        if s not in g["finals"]:
            continue
        if s in mi:
            p = X[s] + ww[s] / 2
            pts, c = [(p, yc), (p + 0.28, yc)], (p + 0.39, yc)
        else:
            pts, c = [(X[s], yS + hS), (X[s], yS + hS + 0.23)], (X[s], yS + hS + 0.34)
        lines.append({"id": f"end:{s}", "from": s, "to": "終わり", "pts": pts, "main": False, "count": False})
        marks.append({"kind": "end", "state": s, "x": c[0], "y": c[1], "r": 0.11})
    sh = {"boxes": boxes, "lines": lines, "labels": labels, "marks": marks, "w": W, "h": H}
    sh["cost"] = 12 * crossings(sh) + 3 * (nu + nd) + len(dn) + 2 * len(loops) + 4 * sum(1 for a, b in [(pin_m[k], lx[k]) for k in up] + [(pin_s[k], lx[k]) for k in dn] if abs(a - b) < 0.12) + sum(1.5 * max(0, len(t["lines"]) - 3) for t in labels) + (0 if o["wide"] else 8)
    return sh


def _relax(sh: dict) -> dict:
    """位置を決めた後、空いている所の字を少ない行に直す（縦の矢印の脇は 2 行まで、横の矢印の上は 1 行まで減らす）。重なるなら元のまま。"""
    segs = _segs(sh)
    for t in sh["labels"]:
        span = max((abs(a[0] - b[0]) for ln, a, b in segs if ln["id"] == t["id"]), default=0.0)
        for limit in range(1 if t["along"] else 2, len(t["lines"])):
            f = _fit(t["text"], limit, t["pt"])
            if f is None or (f[1] > span - 0.2 if t["along"] else f[1] > 1.9):
                continue
            old = dict(t)
            t.update(lines=list(f[0]), w=f[1], h=f[2],
                     x=old["x"] if t["align"] == "left" else old["x"] + old["w"] - f[1] if t["align"] == "right" else old["x"] + (old["w"] - f[1]) / 2)
            mid = min((ln["pts"][0][1] for ln in sh["lines"] if ln["id"] == t["id"]), default=0.0)
            t["y"] = old["y"] + (old["h"] - f[2]) * (0.5 if not t["along"] else 1.0 if old["y"] < mid else 0.0)
            if not problems(sh):
                break
            t.update(old)
    return sh


def _graph(states: list[str], main: list[str], edges: list[dict], finals: list[str], ghosts: dict[str, str], lead: dict | None, text=None) -> dict:
    """配置の入力。始まりからの矢印は、最初の 1 本を普段の流れの左に、ほかは下の段の黒丸から出す。"""
    nodes = {s: {"role": "main" if s in main else "side", "text": s} for s in states}
    for s, where in ghosts.items():
        nodes[s] = {"role": "ghost", "text": f"{s}\n（{where}）"}
    for s, n in (text or {}).items():
        nodes[s].update(n)
    out, first = [], lead
    for e in edges:
        if e["from"] == START:
            if e["to"] == main[0] and first is None:
                first = dict(e, count=True)
                continue
            key = f"始まり#{e['id']}"
            nodes[key] = {"role": "start", "text": ""}
            e = dict(e, **{"from": key})
        out.append(e)
    return {"nodes": nodes, "main": main, "sides": [s for s in nodes if s not in main], "edges": out, "finals": set(finals), "lead": first}


# 箱の幅は、広い → 狭いが名前は 1 行（whole）→ 狭くて名前を折る、の順に試す
OPTS = [dict(wide=w, whole=wh, couple=c, lane=ln, main=m, over=ov) for w, wh in ((True, True), (False, True), (False, False)) for c in (True, False)
        for ln in (3, 4, 2, 6, 9) for m, ov in ((2, False), (3, False), (3, True), (5, False), (5, True), (8, True))]


# 今までの組で入らないときの 2 周目: 箱を、線の口と長い名前が入るだけ広げる
ROOMY = [dict(wide=w, couple=c, lane=ln, main=m, over=ov, room=r) for w in (True, False) for r in ("横", "入れ子") for c in (True, False) for ln in (3, 6, 9)
         for m, ov in ((3, False), (3, True), (6, True))]


def _layout(g: dict, W: float, H: float) -> dict | None:
    """入る配置のうち、線の交わりと折れ・長い字の少ないもの。字は切らない。入らなければ箱を広げてもう 1 度探し、それでも無ければ None。"""
    mi = {s: i for i, s in enumerate(g["main"])}
    mid = [(mi[e["from"]], e["to"]) if e["from"] in mi else (mi[e["to"]], e["from"]) for e in g["edges"] if (e["from"] in mi) != (e["to"] in mi)]
    low = [(e["from"], e["to"]) for e in g["edges"] if e["from"] not in mi and e["to"] not in mi and e["from"] != e["to"]]
    orders = _side_orders(g["sides"], mid, low, len(g["main"])) if g["sides"] else [[]]
    for opts, enough in ((OPTS, 24), (ROOMY, 8)):
        found: list[dict] = []
        for o in opts:
            if found and (not o["wide"] or len(found) >= enough):
                break
            for od in orders:
                for flip in (False, True):
                    sh = _place(g, od, W, H, o, flip)
                    if sh and not problems(sh):
                        found.append(sh)
        if found:
            return _relax(min(found, key=lambda s: s["cost"]))
    return None


# ---------------------------------------------------------------- 枚に分ける
def _stages(m: dict, cap: int) -> list[list[str]]:
    """状態を、普段の流れの順に cap 個までの段階に分ける。脇道の状態は、入ってくる元の普段の流れの状態と同じ段階に置く。"""
    mi = {s: i for i, s in enumerate(m["main"])}
    at = dict(mi)
    for _ in m["order"]:
        for e in m["edges"]:
            if e["from"] in at and e["to"] not in at:
                at[e["to"]] = at[e["from"]]
    for _ in m["order"]:
        for e in m["edges"]:
            if e["to"] in at and e["from"] not in at and e["from"] != START:
                at[e["from"]] = at[e["to"]]
    groups: dict[int, list[str]] = {}
    for s in m["main"] + [s for s in m["order"] if s not in mi]:
        groups.setdefault(at.get(s, len(mi) - 1), []).append(s)
    out: list[list[str]] = [[]]
    for i in sorted(groups):
        parts = [groups[i]] if _small(m, groups[i], cap) else [[s] for s in groups[i]]
        for p in parts:
            if out[-1] and not _small(m, out[-1] + p, cap):
                out.append([])
            out[-1] = out[-1] + p
    return out


def _owned(m, states):
    return [e for e in m["edges"] if (e["from"] if e["from"] != START else e["to"]) in states]


def _small(m, states, cap) -> bool:
    es = _owned(m, states)
    ghosts = {e["to"] for e in es} - set(states)
    return len(states) <= cap and len(es) <= MAX_EDGES and len(states) + len(ghosts) <= MAX_STATES + 2


def _whole(m: dict, W: float, H: float) -> dict | None:
    lead = None if any(e["from"] == START for e in m["edges"]) else {"id": "lead", "from": START, "to": m["main"][0], "text": "", "count": False}
    return _layout(_graph(m["order"], m["main"], m["edges"], m["finals"], {}, lead), W, H)


def _arrivals(m: dict, stages: list[list[str]], i: int) -> tuple[list[int], list[dict], list[dict]]:
    """段階 i の枚に、ほかの段階から入ってくる遷移。返す: (左端の「段階 n から」に書く段階の番号, その字が受け持つ遷移, 破線の箱から描く遷移)。
    左端の字は、普段の流れの最初の状態へ入る遷移を受け持つ（始まりがある枚にはその字が無いので、破線の箱から描く）。"""
    own = stages[i]
    where = {s: k for k, st in enumerate(stages) for s in st}
    first = next((s for s in m["main"] if s in own), own[0])
    into = [e for e in m["edges"] if e["from"] != START and e["to"] in own and where[e["from"]] != i]
    led = [e for e in into if e["to"] == first]
    if not led or any(e["from"] == START for e in _owned(m, own)):
        return [], [], into
    return sorted({where[e["from"]] + 1 for e in led}), led, [e for e in into if e["to"] != first]


def _with_arrivals(m: dict, stages: list[list[str]], i: int, sh: dict, W: float, H: float) -> dict:
    """段階の枚 sh に、ほかの段階から入る遷移を足して置き直す。分け方と枚の数は sh を置けた所で決まっていて、変えない。
    箱と矢印の数の目安（MAX_STATES・MAX_EDGES）は分け方にだけ使い、ここでは字と線が重ならずに置けるかで決める。
    全部が置けなければ置ける分だけを足し、足せなかった遷移は missed に控える（(元, 先, 元の段階の番号, 矢印の字)。注に書く。missed_note）。
    左端の「段階 n から」には、足せなかった遷移の元の段階も書く。"""
    src, led, come = _arrivals(m, stages, i)
    where = {s: k for k, st in enumerate(stages) for s in st}
    lead = src        # 左端の字に書く段階の番号
    while True:
        got, said, done = sh, src[:1], []
        if lead != said:
            wider = _stage(m, stages, i, W, H, (), lead)
            if wider:
                got, said = wider, lead
        if come:
            every = _stage(m, stages, i, W, H, come, said)
            if every:
                got, done = every, come
            else:
                for e in come:
                    if done + [e] == come:      # 全部の組は、いま入らないと分かった
                        break
                    one = _stage(m, stages, i, W, H, done + [e], said)
                    if one:
                        got, done = one, done + [e]
        missed = [e for e in led if where[e["from"]] + 1 not in said] + [e for e in come if e not in done]
        want = sorted(set(lead) | {where[e["from"]] + 1 for e in missed}) if src else lead
        if want == lead:
            return dict(got, missed=[(e["from"], e["to"], where[e["from"]] + 1, e["text"]) for e in missed])
        lead = want


def _stage(m: dict, stages: list[list[str]], i: int, W: float, H: float, come: list | tuple = (), lead_src: list | None = None) -> dict | None:
    """段階 i の枚の配置。come: ほかの段階から入る遷移（元の状態を破線の箱にする）。lead_src: 左端の字に書く段階の番号（無ければ最初の 1 つ）。"""
    own, es = stages[i], _owned(m, stages[i])
    where = {s: k for k, st in enumerate(stages) for s in st}
    main = [s for s in m["main"] if s in own] or [own[0]]
    ghosts = {e["to"]: f"段階 {where[e['to']] + 1}" for e in es if e["to"] not in own}
    k = m["main"].index(main[-1]) + 1 if main[-1] in m["main"] else len(m["main"])
    nxt = m["main"][k] if k < len(m["main"]) else None
    row = main + ([nxt] if nxt in ghosts and any((e["from"], e["to"]) == (main[-1], nxt) for e in es) else [])
    lead = None
    if not any(e["from"] == START for e in es):
        src = sorted({where[e["from"]] + 1 for e in m["edges"] if e["to"] == main[0] and e["from"] != START and where[e["from"]] != i})
        if src:
            lead = {"id": "lead", "from": START, "to": main[0], "text": f"段階 {'・'.join(map(str, lead_src or src[:1]))} から", "count": False, "dot": False}
        elif i == 0:
            lead = {"id": "lead", "from": START, "to": main[0], "text": "", "count": False}
    ghosts.update({e["from"]: f"段階 {where[e['from']] + 1}" for e in come})
    es = es + [dict(e, count=False, arrival=True) for e in come]     # 本数は、元の段階の枚で数える
    return _layout(_graph(own, row, es, [s for s in m["finals"] if s in own], ghosts, lead), W, H)


def _overview(m: dict, stages: list[list[str]], W: float, H: float) -> dict | None:
    where = {s: k for k, st in enumerate(stages) for s in st}
    names = [f"段階 {k + 1}" for k in range(len(stages))]
    pairs: dict[tuple[int, int], list[dict]] = {}
    for e in m["edges"]:
        if e["from"] != START and where[e["from"]] != where[e["to"]]:
            pairs.setdefault((where[e["from"]], where[e["to"]]), []).append(e)
    lead = {"id": "lead", "from": START, "to": names[0], "text": "", "count": False}
    # 字は切らない。全文が入らなければ、本数だけを書く（全文は段階の枚にある）
    for full, share in itertools.product((True, False), (0.66, 0.55, 0.75, 0.45)):
        es = [{"id": f"s{a}_{b}", "from": names[a], "to": names[b], "count": False,
               "text": v[0]["text"] + (f" ほか {len(v) - 1} 本" if len(v) > 1 else "") if full else f"移る矢印 {len(v)} 本"} for (a, b), v in pairs.items()]
        w = min(2.8, W * share / len(names))
        text = {n: {"role": "stage", "w": w, "text": f"{n}\n" + "・".join(stages[k])} for k, n in enumerate(names)}
        sh = _layout(_graph(names, names, es, [], {}, lead, text), W, H)
        if sh:
            return sh
    return None


def _figure(m: dict, W: float, H: float) -> list[dict] | None:
    """図の枚の並び。1 枚に入れば [{kind: whole}]、入らなければ [{kind: overview}, {kind: stage}, …]。どちらも入らなければ None。"""
    if not m["edges"]:       # 遷移がまだ無い: 箱だけを並べる
        sh = _layout(_graph(m["order"], m["order"], [], [], {}, None), W, H) if 0 < len(m["order"]) <= MAX_STATES else None
        return [dict(sh, kind="whole", name=m["of"], main=m["main"], boxes=[dict(b, role="side") for b in sh["boxes"]])] if sh else None
    if len(m["order"]) <= MAX_STATES and len(m["edges"]) <= MAX_EDGES:
        sh = _whole(m, W, H)
        if sh:
            return [dict(sh, kind="whole", name=m["of"], main=m["main"])]
    alone = [[s] for s in m["order"]]
    tried: list = []
    for cap in range(MAX_STATES, 0, -1):
        n = len(_stages(m, cap))
        even = next(c for c in range(1, cap + 1) if len(_stages(m, c)) == n)      # 枚の数を変えずに、1 枚の状態の数をそろえる
        stages = _stages(m, even)
        if stages in tried:
            continue
        tried.append(stages)
        if n + 1 >= len(m["order"]):      # 全体の 1 枚と段階の枚が状態の数に届く: 図を追うより表の方が読める
            return None
        body = []
        for i in range(n):
            sh = _stage(m, stages, i, W, H)
            if sh is None:
                if any(_stage(m, alone, m["order"].index(s), W, H) is None for s in stages[i]):      # 状態 1 つでも入らない: いくら分けても入らない
                    return None
                break
            own = [s for s in m["main"] if s in stages[i]] or stages[i][:1]
            body.append(dict(sh, kind="stage", name=f"段階 {i + 1}", main=own))
        top = _overview(m, stages, W, H) if len(body) == n else None
        if top:
            body = [dict(_with_arrivals(m, stages, i, b, W, H), kind=b["kind"], name=b["name"], main=b["main"]) for i, b in enumerate(body)]
            return [dict(top, kind="overview", name="全体", main=m["main"])] + body
    return None


_MEMO: dict[str, list[dict]] = {}


def sheets(m: dict, W: float, H: float) -> list[dict]:
    """対象 1 つの枚の並び（1 枚以上）。図に入り切らない対象と、配置の途中で誤りの出た対象（error に誤り）は、[{kind: table, rows}] にする。
    同じ対象の配置は 1 度だけ計算して覚えておく。"""
    key = json.dumps([W, H, m["of"], m["order"], m["main"], m["finals"], m["table"], [[e["id"], e["from"], e["to"], e["text"]] for e in m["edges"]]], ensure_ascii=False)
    if key not in _MEMO:
        error = ""
        try:
            got = _figure(m, W, H)
        except MemoryError:
            raise
        except Exception as e:  # noqa: BLE001  1 つの対象の誤りで、ほかの対象と文書を道連れにしない（検査 P3 がエラーで知らせる）
            got, error = None, f"{type(e).__name__}: {e}"
        _MEMO[key] = got or [{"kind": "table", "name": m["of"], "main": m["main"], "rows": m["table"], "error": error,
                              "boxes": [], "lines": [], "labels": [], "marks": [], "w": W, "h": H}]
    return copy.deepcopy(_MEMO[key])


def fit_notes(m: dict, shs: list[dict]) -> list[dict]:
    """段階に分けた・表の枚にしたことと、図 1 枚にするための直し方。"""
    if not m["edges"] or shs[0]["kind"] == "whole" or shs[0].get("error"):
        return []
    missed = "".join(f"{sh['name']}の枚には、ほかの段階から入る {'、'.join(f'{a} → {b}' for a, b, *_ in sh['missed'])} を描いていない（元の段階の枚にはある）。"
                     for sh in shs if sh.get("missed"))
    how = []
    if len(m["order"]) > MAX_STATES or len(m["edges"]) > MAX_EDGES:
        how.append(f"対象を 2 つに分ける（目安は {MAX_STATES} 状態・{MAX_EDGES} 遷移まで）")
    names = [s for s in m["order"] if LB.zen(s) > LONG_NAME]
    if names:
        how.append(f"状態の名前を {LONG_NAME} 字以内にする（{'・'.join(names[:3])}{'など' if len(names) > 3 else ''}）")
    long = [e for e in m["edges"] if LB.zen(e["text"]) > LONG_LABEL]
    if long:
        how.append(f"矢印の短い字（label）を {LONG_LABEL} 字までで書く（{'・'.join(f'{e_['from']} → {e_['to']}' for e_ in long[:3])}{'など' if len(long) > 3 else ''}）")
    for s in m["order"]:
        own = sum(e["from"] == e["to"] == s for e in m["edges"])
        to = {e["to"] for e in m["edges"] if e["from"] == s} - {s}
        if own > 2:
            how.append(f"同じ状態の中で直す遷移を 1 つにまとめる（{s} に {own} 本）")
        if len(to) > 7:
            how.append(f"1 つの状態から分かれる先を、間の状態で分ける（{s} から {len(to)} の状態へ）")
    if m["main_from"] == "推定":
        how.append("普段の流れ（main_path）を書く")
    fix = "／".join(how or ["矢印の短い字（label）を書く", "対象を 2 つに分ける"])
    if shs[0]["kind"] == "table":
        return [{"kind": "表の枚", "text": f"図に入り切らないか、分ける枚が状態の数に届くので、表の枚にした（状態 {len(m['order'])}・遷移 {len(m['edges'])}）。図にするには: {fix}"}]
    return [{"kind": "段階", "text": f"1 枚に入らないので、全体の 1 枚と段階 {len(shs) - 1} 枚に分けた。{missed}1 枚にするには: {fix}"}]


# ---------------------------------------------------------------- 検査
def _segs(sh):
    return [(ln, a, b) for ln in sh["lines"] for a, b in zip(ln["pts"], ln["pts"][1:])]


def crossings(sh) -> int:
    """線どうしの交わりの数。"""
    flat = [(min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1]), ln["id"]) for ln, a, b in _segs(sh)]
    return sum(1 for p, q in itertools.combinations(flat, 2) if p[4] != q[4] and p[0] < q[1] and q[0] < p[1] and p[2] < q[3] and q[2] < p[3]
               or p[4] != q[4] and (_x(p, q) or _x(q, p)))


def _x(h, v) -> bool:
    """h が横線、v が縦線で、途中で交わる。"""
    return h[2] == h[3] and v[0] == v[1] and h[0] + 0.01 < v[0] < h[1] - 0.01 and v[2] + 0.01 < h[2] < v[3] - 0.01


def problems(sh: dict) -> list[str]:
    """線が箱・字にかかる、線どうしが重なって走る、箱と字が重なる、図の外へ出る、同じ状態の箱が 2 つある所。"""
    out, eps = [], 0.002
    names = [b["state"] for b in sh["boxes"]]
    out += [f"同じ状態の箱が 2 つある: {s}" for s in sorted({s for s in names if names.count(s) > 1})]
    out += [f"箱「{b['state']}」の字が箱の高さを超える" for b in sh["boxes"] if len(b["lines"]) * LINE_H * b["pt"] / PT > b["h"] + eps]
    things = [(f"箱「{b['state']}」", b["x"], b["y"], b["w"], b["h"]) for b in sh["boxes"]] + \
             [(f"字「{''.join(t['lines'])}」", t["x"], t["y"], t["w"], t["h"]) for t in sh["labels"]] + \
             [("始まり・終わりの印", k["x"] - k["r"], k["y"] - k["r"], 2 * k["r"], 2 * k["r"]) for k in sh["marks"]]
    segs = _segs(sh)
    for ln, (x0, y0), (x1, y1) in segs:
        x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
        out += [f"線 {ln['from']} → {ln['to']} が {n} にかかる" for n, x, y, w, h in things if x0 < x + w - eps and x1 > x + eps and y0 < y + h - eps and y1 > y + eps]
    for (l1, a, b), (l2, c, d) in itertools.combinations(segs, 2):
        if l1 is l2:
            continue
        for i, j in ((0, 1), (1, 0)):
            if a[i] == b[i] and c[i] == d[i] and abs(a[i] - c[i]) < 0.045 and min(max(a[j], b[j]), max(c[j], d[j])) - max(min(a[j], b[j]), min(c[j], d[j])) > 0.01:
                out.append(f"線 {l1['from']} → {l1['to']} と {l2['from']} → {l2['to']} が重なって走る")
    for (n, x, y, w, h), (n2, x2, y2, w2, h2) in itertools.combinations(things, 2):
        if x < x2 + w2 - eps and x2 < x + w - eps and y < y2 + h2 - eps and y2 < y + h - eps:
            out.append(f"{n} と {n2} が重なる")
    out += [f"{n} が図の外へ出る" for n, x, y, w, h in things if x < -eps or y < -eps or x + w > sh["w"] + eps or y + h > sh["h"] + eps]
    return out


# ---------------------------------------------------------------- 図に添える言葉（スライドと HTML で同じ）
def heading(m: dict, sh: dict) -> str:
    a, b = (sh["main"][0], sh["main"][-1]) if sh["main"] else ("", "")
    span = f"{a}から{b}まで" if a != b else a
    head = f"{m['of']}の状態" + {"whole": "", "overview": "（全体）", "stage": f"（{sh['name']}）", "table": "（表）"}[sh["kind"]]
    return f"{head}: {span}" if span and m["edges"] and LB.zen(f"{head}: {span}") <= LB.TITLE_MAX else head


def lead(m: dict, sh: dict) -> str:
    """図の上に置く説明。2 文で、1 文は 1 行（全角 LB.LEAD_MAX 字）に入る長さにする。"""
    of = m["of"]
    if not m["edges"] and sh["kind"] != "overview":
        return f"{of}の状態の並びを示す。どの状態からどの状態へ移るかは、まだ決まっていない。" if m["order"] else f"{of}の状態と、その移り方は、まだ決まっていない。"
    if sh["kind"] == "table":
        return f"{of}の状態がどう移るかを、表で示す。1 行が 1 つの移り方で、移るきっかけと、そのときの条件を並べる。"
    a, b = sh["main"][0], sh["main"][-1]
    if sh["kind"] == "overview":
        many = len(m["order"]) > MAX_STATES or len(m["edges"]) > MAX_EDGES
        return f"{of}の状態{'は多い' if many else 'の移り方は 1 枚に入り切らない'}ので、段階に分けて示す。この図は段階どうしの移り方で、段階の中の動きは次の枚から示す。"
    side = [x["state"] for x in sh["boxes"] if x["role"] == "side"]
    go = f"{of}が、{a}から{b}までどう進" if a != b else f"{of}が、{a}からどう進"
    ways = [f"{go}み、どこで{'・'.join(side[:n])}{'など' if len(side) > n else ''}に分かれるかを示す。" for n in range(min(5, len(side)), 0, -1)]
    ways += [f"{go}むかを示す。", f"{of}の状態がどう移るかを示す。"]
    first = next((w for w in ways if LB.zen(w) <= LB.LEAD_MAX - 4), ways[-1])
    return first + ("上の段が普段の流れ、下の段が脇道で、" if side else "") + "矢印の字は移るきっかけ、［ ］の中はそのときの条件である。"


def legend(m: dict, sh: dict) -> list[tuple[str, str]]:
    """凡例の (種類, 言葉)。図に出ている物だけ。"""
    if not m["edges"] or sh["kind"] == "table":
        return []
    roles = {b["role"] for b in sh["boxes"]}
    kinds = {k["kind"] for k in sh["marks"]}
    side = [b["state"] for b in sh["boxes"] if b["role"] == "side"]
    out = [("start", "始まり")] if "start" in kinds else []
    out += [("end", "終わり（この先へ移らない）")] if "end" in kinds else []
    if sh["kind"] == "overview":
        return out + [("main", "段階と、次の段階へ進む流れ"), ("side", "ほかの段階へ移る・戻る")]
    out.append(("main", "普段の流れ"))
    if side or any(not ln["main"] and (ln["count"] or ln.get("arrival")) for ln in sh["lines"]):
        out.append(("side", f"脇道（{'・'.join(side[:4])}{'など' if len(side) > 4 else ''}）" if side else "戻る・別の道"))
    return out + ([("ghost", "ほかの段階の状態")] if "ghost" in roles else [])


TABLE_COLS, TABLE_W = ["元の状態", "移る先", "きっかけ", "条件"], [2, 2, 4, 4]      # 表の枚の見出しと、列の幅の割合


def table_cells(sh: dict) -> list[list[str]]:
    """表の枚の升の字。移る先の無い行は、遷移がまだ書かれていない状態。"""
    return [[a or "（未定）", b or "（未定）", c or "—", d or "—"] for a, b, c, d in sh["rows"] or [("", "", "", "")]]


EXCEL_NOTE = "誰が・詳しい条件・関わる機能は、システム要件定義書（Excel）の「状態」のシート"


def excel_note(has_functional: bool) -> str:
    """図に書かないことを読む所を指す注。機能要件が 1 件も無いと Excel はまだ作られない（tools/req_sheet.py と同じ条件）ので、後で作ると書く。"""
    return EXCEL_NOTE if has_functional else EXCEL_NOTE.replace("は、システム", "は、機能要件をまとめた後に作るシステム")


MISSED_LINE = 80      # 置けなかった遷移の文の上限（全角）。下の帯の 1 行（10pt で幅 12.3in に約 84 字）に収める


def missed_note(sh: dict, has_functional: bool, here: str = "枚") -> str:
    """この枚（図）に描けなかった、ほかの段階から入る遷移を書く文。無ければ空。1 行に入らない分は本数だけにして、Excel を指す。"""
    rows = [f"{a}（段階 {k}）→ {b}" + (f"（{t}）" if t else "") for a, b, k, t in sh.get("missed") or []]
    if not rows:
        return ""
    head, book = f"この{here}に描いていない遷移", excel_note(has_functional).split("は、", 1)[1]
    said = f"{head}: {'、'.join(rows)}"
    if LB.zen(said) <= MISSED_LINE:
        return said
    for n in range(len(rows) - 1, 0, -1):
        said = f"{head}: {'、'.join(rows[:n])}、ほか {len(rows) - n} 本は、{book}にある"
        if LB.zen(said) <= MISSED_LINE:
            return said
    return f"{head} {len(rows)} 本は、{book}にある"


def stay(m: dict, sh: dict) -> str:
    """普段の流れの最後が終わりの状態でないとき、そのまま残ることの説明。"""
    if not m["edges"] or sh["kind"] == "table":
        return ""
    last = m["main"][-1]
    return "" if last in m["finals"] or sh["kind"] == "overview" or last not in sh["main"] else f"脇道に進まない{m['of']}は、{last}のまま残る。"
