"""req_model — 要件の原本の YAML から、文書の表・図・検査が共通に使う組み立てを作る（オーナー指摘 2026-12-20）。

- 機能要件を業務単位に並べる: 機能要件（items）→ 根拠の業務要件（br）→ 業務（業務要件の process = processes の BP）。
  複数の業務にまたがる機能は、業務を全部持つ（業務名の欄に複数書く。主の業務を 1 つに選ばない。オーナー決定 2026-12-20）。
  並びは「最初の業務（業務の順）→ 機能要件の並び」。業務の順は processes の order（無い業務は後ろ）→ 原本の順
- 想定の画面の遷移: 画面一覧（screens）の to（遷移先の SC）。to の無い画面は種類から既定の遷移を推す（推したものは inferred）
- 共通の画面の点検: templates/checklists/common-screens.yaml の項目ごとに、画面一覧に当たる画面があるかを見る
- アプリとして要る機能の点検: templates/checklists/common-functions.yaml の項目ごとに、当てはまるのに原本（機能要件・画面・
  非機能要件・インフラ方針）に無いものを出す。出した提案（問合せの from_check）と除外（functions_excluded）も読む（tools/common_check.py）
- 範囲の論点（scope.yaml の items）のうち、まだ決まっていない物（open_points）: 範囲の図とスライドの「未決」はこれだけを数える
- 状態の遷移の行: 業務の states（order・transitions）を 1 遷移 1 行にする（R02 の Excel の「状態」のシート）

人が読む面（HTML・スライド・Excel）と spec_check が同じ答えを出すよう、判定はここに 1 か所だけ置く。
"""
from __future__ import annotations

import pathlib
import re

import id_shapes
import source_yaml as yaml

HERE = pathlib.Path(__file__).resolve().parent.parent
COMMON_SCREENS = HERE / "templates/checklists/common-screens.yaml"
COMMON_FUNCTIONS = HERE / "templates/checklists/common-functions.yaml"

# 画面の種類（spec_check の V2 が見る決まった語）。「一覧」は前の呼び名（検索と一覧として読む）
SCREEN_TYPES = ("メニュー", "検索と一覧", "照会", "登録・更新", "承認", "帳票の出力", "ダッシュボード", "マスタの保守",
                "利用者と権限", "通知", "設定", "ログイン・認証", "取り込み")
OLD_TYPES = {"一覧": "検索と一覧"}


SETTLED_STATES = ("決定", "決定済", "決定済み", "削除")   # 「決定待ち」などを決まったと読まないよう、語をそのまま比べる


def settled(q) -> bool:
    """範囲の論点が、もう決まった（か消した）物か。決定済みの状態・答え・決めた日のどれかがあれば決まったと読む。
    迷うとき（TBD・空の答え・知らない状態）は未決のまま残す。"""
    if not isinstance(q, dict):
        return False
    ans = q.get("answer")
    told = (ans.get("text") if isinstance(ans, dict) else ans, q.get("decided_on"))
    return str(q.get("status") or "").strip() in SETTLED_STATES or any(
        str(v or "").strip() and not str(v).strip().startswith("TBD") for v in told)


def open_points(items) -> list:
    """範囲の論点のうち、まだ決まっていない物（原本の並びのまま）。"""
    return [q for q in items or [] if not settled(q)]


def norm(v) -> str:
    return "" if v is None else str(v).strip()


def as_list(v) -> list:
    if v in (None, "", []):
        return []
    return v if isinstance(v, list) else [v]


def rows(doc, key: str = "items") -> list[dict]:
    v = doc.get(key) if isinstance(doc, dict) else None
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def live(rs: list[dict]) -> list[dict]:
    """消した行（status: 削除。ID は使い回さないので行は残す）を除く。"""
    return [r for r in rs if norm(r.get("status")) != "削除"]


def stype(sc: dict) -> str:
    t = norm(sc.get("type") or sc.get("kind"))
    return OLD_TYPES.get(t, t)


# ---------------------------------------------------------------- 機能要件 → 業務
def process_order(br_doc) -> list[dict]:
    """業務（processes）の並び: order のある業務を order の順、無い業務（全体など）は後ろ。同じなら原本の順。"""
    bps = [b for b in rows(br_doc, "processes") if norm(b.get("id"))]
    pos = {norm(b["id"]): i for i, b in enumerate(bps)}

    def key(b):
        o = b.get("order")
        return (0, float(o), pos[norm(b["id"])]) if isinstance(o, (int, float)) and not isinstance(o, bool) else (1, 0.0, pos[norm(b["id"])])
    return sorted(bps, key=key)


def process_name(bp: dict) -> str:
    return norm(bp.get("label") or bp.get("name") or bp.get("id"))


def fn_processes(fr_doc, br_doc) -> dict[str, list[str]]:
    """機能要件の ID → 業務（BP の ID）の並び（業務の順）。機能要件の br → 業務要件の process。
    機能要件に process・bp（業務を直に指す項目）があればそれも足す。引けない機能は空の並び。"""
    order = [norm(b["id"]) for b in process_order(br_doc)]
    rank = {b: i for i, b in enumerate(order)}
    br_bp = {norm(b.get("id")): [norm(x) for x in as_list(b.get("process")) if norm(x)] for b in rows(br_doc)}
    out: dict[str, list[str]] = {}
    for fn in rows(fr_doc):
        got: list[str] = []
        for b in as_list(fn.get("br")):
            got += br_bp.get(norm(b), [])
        for k in ("process", "bp"):
            got += [norm(x) for x in as_list(fn.get(k)) if norm(x)]
        got = [g for g in dict.fromkeys(got) if g]
        out[norm(fn.get("id"))] = sorted(got, key=lambda g: (rank.get(g, len(rank)), g))
    return out


def fn_by_process(fr_doc, br_doc, kinds: tuple[str, ...] | None = None) -> list[tuple[dict, list[str]]]:
    """機能要件を業務単位の並びにする。返す: [(機能要件の行, [業務の ID…])]。
    並び: 最初の業務の順 → 原本の順。業務が引けない機能は最後。kinds（例 ("機能",)）で種類を絞る。"""
    fps = fn_processes(fr_doc, br_doc)
    rank = {norm(b["id"]): i for i, b in enumerate(process_order(br_doc))}
    items = [f for f in live(rows(fr_doc)) if kinds is None or norm(f.get("kind") or "機能") in kinds]
    pos = {id(f): i for i, f in enumerate(items)}

    def key(f):
        ps = fps.get(norm(f.get("id"))) or []
        return (rank.get(ps[0], len(rank)) if ps else len(rank) + 1, pos[id(f)])
    return [(f, fps.get(norm(f.get("id"))) or []) for f in sorted(items, key=key)]


def process_names(br_doc) -> dict[str, str]:
    return {norm(b["id"]): process_name(b) for b in process_order(br_doc)}


# ---------------------------------------------------------------- 画面の遷移
def _users(sc: dict) -> set[str]:
    return {norm(u) for u in as_list(sc.get("users")) if norm(u)}


def _bps(sc: dict) -> set[str]:
    return {norm(b) for b in as_list(sc.get("bp")) if norm(b)}


def screen_edges(screens: list[dict]) -> list[dict]:
    """画面の遷移 [{from, to, inferred}]。画面の to（遷移先の SC の並び）が書いてあればそれだけを使う（空の並びは「遷移なし」）。
    to の無い画面は種類から推す:
      ログイン・認証 → メニュー（使う人が重なるもの。メニューが無ければ推さない）
      検索と一覧・マスタの保守 → 同じ業務で使う人が重なる照会（無ければ同じ業務で使う人が重なる登録・更新・承認）
      照会 → 同じ業務で使う人が重なる登録・更新・承認
      （使う人の書いていない画面は、使う人で絞らない。社外の人の画面へ社内の一覧から推さないため）
      メニュー → 使う人が重なる画面のうち、他の画面から入らない画面（メニュー・ログインを除く）
    """
    scs = [s for s in screens if isinstance(s, dict) and norm(s.get("id"))]
    ids = {norm(s["id"]) for s in scs}
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def add(a: str, b: str, inferred: bool):
        if a != b and b in ids and (a, b) not in seen:
            seen.add((a, b))
            out.append({"from": a, "to": b, "inferred": inferred})
    explicit = {norm(s["id"]) for s in scs if "to" in s}
    for s in scs:
        if norm(s["id"]) in explicit:
            for t in as_list(s.get("to")):
                add(norm(s["id"]), norm(t), False)

    def same_bp(s, types):
        return [t for t in scs if stype(t) in types and _bps(t) & _bps(s) and t is not s
                and (not _users(s) or not _users(t) or _users(s) & _users(t))]
    for s in scs:
        sid, ty = norm(s["id"]), stype(s)
        if sid in explicit:
            continue
        if ty in ("検索と一覧", "マスタの保守"):
            for t in (same_bp(s, ("照会",)) or same_bp(s, ("登録・更新", "承認"))):
                add(sid, norm(t["id"]), True)
        elif ty == "照会":
            for t in same_bp(s, ("登録・更新", "承認")):
                add(sid, norm(t["id"]), True)
    for s in scs:
        sid = norm(s["id"])
        if sid in explicit or stype(s) != "ログイン・認証":
            continue
        for t in scs:
            if stype(t) == "メニュー" and (not _users(s) or not _users(t) or _users(s) & _users(t)):
                add(sid, norm(t["id"]), True)
    entered = {e["to"] for e in out}
    for s in scs:
        sid = norm(s["id"])
        if sid in explicit or stype(s) != "メニュー":
            continue
        for t in scs:
            tid = norm(t["id"])
            if stype(t) in ("メニュー", "ログイン・認証") or tid in entered:
                continue
            if not _users(s) or not _users(t) or _users(s) & _users(t):
                add(sid, tid, True)
    return out


def screen_layers(screens: list[dict], edges: list[dict]) -> dict[str, int]:
    """画面 → 列（左から 0）。入る遷移の無い画面が 0 列で、遷移を辿るたびに右へ（最長の道）。輪になる遷移（戻る）は数えない。"""
    ids = [norm(s.get("id")) for s in screens if isinstance(s, dict) and norm(s.get("id"))]
    succ: dict[str, list[str]] = {i: [] for i in ids}
    for e in edges:
        if e["from"] in succ and e["to"] in succ:
            succ[e["from"]].append(e["to"])
    # 戻る遷移を外す（深さ優先で、辿っている途中の画面へ戻る線）
    back: set[tuple[str, str]] = set()
    state: dict[str, int] = {}

    def dfs(u):
        state[u] = 1
        for v in succ[u]:
            if state.get(v) == 1:
                back.add((u, v))
            elif v not in state:
                dfs(v)
        state[u] = 2
    indeg = {i: 0 for i in ids}
    for u in ids:
        for v in succ[u]:
            indeg[v] += 1
    for u in [i for i in ids if indeg[i] == 0] + ids:
        if u not in state:
            dfs(u)
    layer = {i: 0 for i in ids}
    changed = True
    while changed:
        changed = False
        for u in ids:
            for v in succ[u]:
                if (u, v) not in back and layer[v] < layer[u] + 1:
                    layer[v] = layer[u] + 1
                    changed = True
    return layer


# ---------------------------------------------------------------- 共通の画面の点検
def load_common_screens(path: pathlib.Path | None = None) -> list[dict]:
    p = path or COMMON_SCREENS
    if not p.exists():
        return []
    d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return [x for x in d.get("items") or [] if isinstance(x, dict) and x.get("id")]


def _has(screens, types, name_re=None, bps=None) -> bool:
    for s in screens:
        if stype(s) not in types:
            continue
        if name_re and not re.search(name_re, " ".join(norm(s.get(k)) for k in ("name", "label", "purpose"))):
            continue
        if bps is not None and not (_bps(s) & bps):
            continue
        return True
    return False


def common_screen_gaps(fr_doc, br_doc=None, checklist: list[dict] | None = None) -> list[dict]:
    """共通の画面の点検で、当てはまるのに画面一覧に無いもの。返す: [{id, name, why, hint, where}]。
    原本の screens_excluded（[{id: CS-NN, reason}]）に理由つきで書いた項目は見ない。"""
    screens = live(rows(fr_doc, "screens"))
    items = live(rows(fr_doc))
    cl = checklist if checklist is not None else load_common_screens()
    excluded = {norm(x.get("id")) for x in rows(fr_doc, "screens_excluded") if norm(x.get("reason"))}
    names = process_names(br_doc) if br_doc else {}
    text = " ".join(norm(i.get("name")) + " " + norm(i.get("description")) + " " + " ".join(map(norm, as_list(i.get("exceptions"))))
                    + " " + " ".join(map(norm, as_list(i.get("rules")))) for i in items)
    out = []
    for c in cl:
        cid = norm(c.get("id"))
        if cid in excluded or not screens:
            continue
        types = tuple(as_list(c.get("types")))
        rule = norm(c.get("rule"))
        name_re = c.get("name_match")
        gap = None
        if rule == "always":
            if len(screens) >= int(c.get("min_screens", 1)) and not _has(screens, types, name_re):
                gap = ""
        elif rule == "per_process":   # 業務ごと: 入口の種類の画面がある業務に、この種類の画面があるか
            need = tuple(as_list(c.get("when_types")))
            lack = []
            for b in dict.fromkeys(b for s in screens if stype(s) in need for b in sorted(_bps(s))):
                if not _has(screens, types, name_re, {b}):
                    lack.append(names.get(b, b))
            if lack:
                gap = "・".join(lack)
        elif rule == "if_words":   # 機能要件・画面の名前に言葉が出てくるとき
            hit = re.search(norm(c.get("words")), text + " " + " ".join(norm(s.get("name")) for s in screens))
            if hit and not _has(screens, types, name_re):
                gap = ""
        elif rule == "if_types":   # ある種類の画面があるとき
            if _has(screens, tuple(as_list(c.get("when_types")))) and not _has(screens, types, name_re):
                gap = ""
        if gap is not None:
            out.append({"id": cid, "name": norm(c.get("name")), "why": norm(c.get("why")), "hint": norm(c.get("hint")), "where": gap})
    return out


# ---------------------------------------------------------------- アプリとして要る機能の点検（オーナー指摘 2026-12-20 夕）
def load_common_functions(path: pathlib.Path | None = None) -> list[dict]:
    return load_common_screens(path or COMMON_FUNCTIONS)


def _strings(v) -> list[str]:
    """行の中の文字をすべて（入れ子も）。"""
    if isinstance(v, dict):
        return [s for x in v.values() for s in _strings(x)]
    if isinstance(v, list):
        return [s for x in v for s in _strings(x)]
    return [norm(v)] if v is not None and not isinstance(v, bool) else []


def _label(r: dict) -> str:
    return norm(r.get("label") or r.get("name") or r.get("requirement") or r.get("title") or r.get("id"))


def _marks(rs: list[dict]) -> set[str]:
    return {norm(x) for r in rs for x in as_list(r.get("common"))}


def common_function_gaps(fr_doc, nf_doc=None, extra_docs=(), checklist: list[dict] | None = None) -> list[dict]:
    """アプリとして要る機能の点検で、当てはまるのに原本に無いもの。
    返す: [{id, name, area, side, why, gap, proposal, alternatives, stage, reason（当てはまった理由の文）, basis（当てはまった行の ID）}]。
    機能要件の functions_excluded（[{id: CF-NN, reason}]）に理由つきで書いた項目は見ない。
    足りているかは、side の範囲（機能 = 機能要件・画面 / 非機能 = 非機能要件・extra_docs（インフラ方針など）/ 両方）の文に
    match が出てくるか、行の common に項目の ID があるかで見る。"""
    fns = live(rows(fr_doc))
    screens = live(rows(fr_doc, "screens"))
    nfs = live(rows(nf_doc)) if nf_doc else []
    extra = [r for d in extra_docs for r in live(rows(d))]
    cl = checklist if checklist is not None else load_common_functions()
    excluded = {norm(x.get("id")) for x in rows(fr_doc, "functions_excluded") if norm(x.get("reason"))}
    fr_rows, nf_rows = fns + screens, nfs + extra
    texts = {id(r): " ".join(_strings({k: v for k, v in r.items() if k not in ("id", "status")})) for r in fr_rows + nf_rows}
    out = []
    for c in cl:
        cid = norm(c.get("id"))
        if cid in excluded or not (fns or screens):
            continue
        side = norm(c.get("side")) or "機能"
        scope = fr_rows if side == "機能" else nf_rows if side == "非機能" else fr_rows + nf_rows
        pat = norm(c.get("match"))
        if cid in _marks(scope) or (pat and any(re.search(pat, texts[id(r)]) for r in scope)):
            continue
        w = c.get("when") or {}
        reasons, basis = [], []
        st = tuple(as_list(w.get("screen_types")))
        hit = [s for s in screens if st and stype(s) in st]
        if hit:
            reasons.append(f"{'・'.join(dict.fromkeys(stype(s) for s in hit))}の画面がある（{'・'.join(_label(s) for s in hit[:3])}{' ほか' if len(hit) > 3 else ''}）")
            basis += [norm(s.get("id")) for s in hit]
        kinds = tuple(as_list(w.get("fn_kinds")))
        hit = [f for f in fns if kinds and norm(f.get("kind")) in kinds]
        if hit:
            reasons.append(f"種類が{'・'.join(dict.fromkeys(norm(f.get('kind')) for f in hit))}の機能要件がある（{'・'.join(_label(f) for f in hit[:3])}{' ほか' if len(hit) > 3 else ''}）")
            basis += [norm(f.get("id")) for f in hit]
        words = norm(w.get("words"))
        if words:
            hit = [r for r in fr_rows + nfs if re.search(words, texts[id(r)])]
            if hit:
                said = sorted({m.group(0) for r in hit for m in re.finditer(words, texts[id(r)])})
                reasons.append(f"要件に「{'」「'.join(said[:3])}」が出てくる（{'・'.join(_label(r) for r in hit[:3])}{' ほか' if len(hit) > 3 else ''}）")
                basis += [norm(r.get("id")) for r in hit]
        if w.get("min_screens") and len(screens) >= int(w["min_screens"]):
            reasons.append(f"画面が {len(screens)} 枚ある")
        if not reasons:
            continue
        out.append({"id": cid, "name": norm(c.get("name")), "area": norm(c.get("area")), "side": side, "why": norm(c.get("why")),
                    "gap": norm(c.get("gap")) or f"{norm(c.get('name'))}がありません", "proposal": norm(c.get("proposal")),
                    "alternatives": [norm(a) for a in as_list(c.get("alternatives")) if norm(a)],
                    "stage": norm(c.get("stage")) or "要件", "reason": "。".join(reasons),
                    "basis": [b for b in dict.fromkeys(basis) if b][:8]})
    return out


def proposed_checks(*docs) -> dict[str, list[tuple[str, str]]]:
    """問合せ一覧・候補で、点検の項目（from_check）ごとに出した提案。{CS-NN/CF-NN: [(問合せか候補の ID, 状態)]}"""
    out: dict[str, list[tuple[str, str]]] = {}
    for d in docs:
        for r in rows(d):
            if norm(r.get("status")) == "削除":
                continue
            for c in as_list(r.get("from_check")):
                out.setdefault(norm(c), []).append((norm(r.get("id")), norm(r.get("status")) or "候補"))
    return out


# ---------------------------------------------------------------- 種類「画面」の機能要件（廃止）を画面一覧へ移す案
def screen_kind_moves(fr_doc) -> list[dict]:
    """種類が「画面」の機能要件ごとに、画面一覧へ移す案。返す: [{fn, name, sc（載っている画面の ID か None）, proposal}]。"""
    screens = rows(fr_doc, "screens")
    out = []
    for f in live(rows(fr_doc)):   # 削除にした行（status: 削除。replaced_by に画面の ID）は移し終えたもの
        if norm(f.get("kind")) != "画面":
            continue
        fid = norm(f.get("id"))
        on = [s for s in screens if fid in [norm(x) for x in as_list(s.get("fn"))] + [norm(x) for x in as_list(s.get("functions"))]]
        if on:
            sc = norm(on[0].get("id"))
            prop = (f"画面一覧の {sc} に同じ画面がある。{fid} に status: 削除 と replaced_by: {sc} を書き（ID は使い回さないので行は残す）、"
                    f"{sc} の fn を外す。業務フローの手順の fn からは {fid} を外し、載る機能（{sc} の functions）を指す。"
                    "説明・入力・出力・例外で画面一覧に無いものは、載る機能の行か画面の purpose に移す")
        else:
            sc = None
            prop = (f"画面一覧に {{name: {norm(f.get('name'))}, purpose: （説明を写す）, type: 登録・更新 など, "
                    f"users: （使う人の SH）, functions: （同じ業務要件の機能）, bp: [...]}} を足し、{fid} に status: 削除 と "
                    "replaced_by: （足した画面の ID）を書く")
        out.append({"fn": fid, "name": norm(f.get("label") or f.get("name")), "sc": sc, "proposal": prop})
    return out


# ---------------------------------------------------------------- 状態の遷移の行（Excel の「状態」）
_KANA = re.compile(r"^[\u3040-\u309f]+$")


def _share_len(name: str, text: str, of: str = "") -> int:
    """name と text が分け合う一番長い語の長さ（語 = 漢字・カタカナ・英数字を 2 文字以上含み、助詞で始まり・終わらない部分の文字列）。
    対象の名前（of）は除く。分け合わなければ 0。"""
    if of:
        name, text = name.replace(of, " "), text.replace(of, " ")
    for n in range(len(name), 1, -1):
        for i in range(len(name) - n + 1):
            w = name[i:i + n]
            if " " in w or sum(1 for c in w if not _KANA.match(c)) < 2 or w[0] in _PARTICLE or w[-1] in _PARTICLE:
                continue
            if w in text:
                return n
    return 0


_PARTICLE = "のをにはがとでへもや"


def _guess_fns(t: dict, cand: list[str], fns: dict, of: str) -> list[str]:
    """遷移を起こす機能を推す。遷移先の名前 → 判断 の順に、機能の名前と分け合う語を探し、最初に見つかった所で
    一番長い語を分け合う機能を選ぶ（「出荷」より「出荷指示」を分け合う機能）。きっかけの文は使わない
    （「確定の前に取り消した」のように他の状態や業務の言葉が混じり、外れが多い）。"""
    for text in (norm(t.get("to")), norm(t.get("decision"))):
        if not text.strip():
            continue
        sc = {fid: _share_len(norm(fns[fid].get("label") or fns[fid].get("name")), text, of) for fid in cand}
        best = max(sc.values(), default=0)
        if best:
            return [fid for fid in cand if sc[fid] == best]
    return []


def state_rows(br_doc, fr_doc=None) -> list[dict]:
    """業務の states を 1 遷移 1 行に。返す: [{process, of, unit, order, from, to, trigger, decision, when, by, fns, fn_from, inquiry}]。
    inquiry: 遷移に書いた問合せの ID（社内向けも含む。客先向けに出すかは、出す側が決める）。
    fns: 遷移の fn（この遷移を起こす機能）。無ければ、その業務の機能要件（種類 機能）から推す（fn_from = "推定"。_guess_fns）。
    推せなければ空（機能の欄を空にして、原本に fn を書くよう促す。対象の機能を全部並べると、どの行も同じになり役に立たない）。"""
    fps = fn_processes(fr_doc, br_doc) if fr_doc else {}
    fns = {norm(f.get("id")): f for f in live(rows(fr_doc))} if fr_doc else {}
    out = []
    for bp in process_order(br_doc):
        st = bp.get("states")
        trs = bp.get("transitions") or []
        order: list[str] = []
        of = norm(bp.get("subject"))
        unit = ""
        if isinstance(st, dict):
            order = [norm(x) for x in as_list(st.get("order"))]
            trs = st.get("transitions") or trs
            of = norm(st.get("of")) or of
            unit = norm(st.get("unit"))
        elif isinstance(st, list):
            order = [norm(x) for x in st]
        trs = [t for t in trs if isinstance(t, dict)]
        if not trs:
            continue
        of = of or process_name(bp)
        bid = norm(bp.get("id"))
        cand = [fid for fid, ps in fps.items() if fid in fns and bid in ps and norm(fns[fid].get("kind") or "機能") == "機能"]
        for t in trs:
            given = [norm(x) for x in as_list(t.get("fn")) if norm(x)]
            guess = _guess_fns(t, cand, fns, of)
            out.append({"process": bid, "process_name": process_name(bp), "of": of, "unit": unit, "order": order,
                        "from": norm(t.get("from")), "to": norm(t.get("to")), "trigger": norm(t.get("trigger")),
                        "decision": norm(t.get("decision")), "when": norm(t.get("when")), "by": t.get("by"),
                        "fns": given or guess, "fn_from": "記載" if given else ("推定" if guess else ""),
                        "inquiry": [i for x in as_list(t.get("inquiry")) if norm(x) for i in re.findall(id_shapes.of("INQ"), norm(x)) or [norm(x)]]})
    return out


# ---------------------------------------------------------------- 画面の遷移図の配置（HTML の SVG とスライドの図形で同じ形）
HUB_TYPES = ("ログイン・認証", "メニュー")


def flow_grid(ids: list[str], edges: list[dict], layer: dict[str, int]) -> dict[str, tuple[int, int]]:
    """画面 → (列, 段)。列は layer。段は、入ってくる線の元の段の平均（重心）で並べて、線の交わりを減らす。"""
    cols: dict[int, list[str]] = {}
    for i in ids:
        cols.setdefault(layer.get(i, 0), []).append(i)
    pred: dict[str, list[str]] = {i: [] for i in ids}
    for e in edges:
        if e["from"] in pred and e["to"] in pred and layer.get(e["to"], 0) > layer.get(e["from"], 0):
            pred[e["to"]].append(e["from"])
    pos: dict[str, float] = {}
    for k in sorted(cols):
        seq = cols[k]
        if k > 0:
            def bary(i, seq=seq):
                ps = [pos[p] for p in pred[i] if p in pos]
                return (sum(ps) / len(ps) if ps else 1e9, seq.index(i))
            seq = sorted(seq, key=bary)
            cols[k] = seq
        for r, i in enumerate(seq):
            pos[i] = r
    return {i: (k, r) for k, seq in cols.items() for r, i in enumerate(seq)}


def _orth_cross(a1, b1, a2, b2) -> bool:
    """縦と横の線分が、両方の内側で交わるか（端で触れるだけ・平行は数えない）。"""
    h1, h2 = a1[1] == b1[1], a2[1] == b2[1]
    if h1 == h2:
        return False
    (ha, hb), (va, vb) = ((a1, b1), (a2, b2)) if h1 else ((a2, b2), (a1, b1))
    x, y = va[0], ha[1]
    return min(ha[0], hb[0]) < x < max(ha[0], hb[0]) and min(va[1], vb[1]) < y < max(va[1], vb[1])


def _spread_entries(routes: list[dict], box: dict, bh: float) -> None:
    """同じ箱へ入る線が 2 本以上あるとき、入る高さを箱の高さの中で分ける（同じ高さだと最後の横の線が重なって 1 本に見える）。
    上から来る線ほど上に入れる（最後の縦の線の始まりの高さの順）ので、入る線どうしは交わらない。"""
    into: dict[str, list[dict]] = {}
    for r in routes:
        if not r["back"] and len(r["pts"]) >= 4:
            into.setdefault(r["to"], []).append(r)
    for t, rs in into.items():
        if len(rs) < 2:
            continue
        rs.sort(key=lambda r: (r["pts"][-3][1], -r["pts"][-2][0]))
        top = box[t][1]
        for j, r in enumerate(rs):
            y = top + bh * (j + 1) / (len(rs) + 1)
            r["pts"][-2] = (r["pts"][-2][0], y)
            r["pts"][-1] = (r["pts"][-1][0], y)


def flow_routes(grid: dict[str, tuple[int, int]], edges: list[dict], *, bw: float, bh: float, gx: float, gy: float,
                x0: float = 0, y0: float = 0) -> tuple[dict[str, tuple[float, float]], list[dict]]:
    """箱の左上と線の折れ点。箱は (列, 段) の格子に置く（列の幅 bw + 間 gx、段の高さ bh + 間 gy。上に gy の余白）。
    線は 元の右 → 列の間の通り道（縦）→（列を飛ばすなら段の間の通り道を横に）→ 行き先の手前の通り道（縦）→ 行き先の左。
    箱の中を通らない。前へ進む線だけ描き、戻る線（同じ列か左へ）は返す線の一覧の back に入れる。
    返す: (箱 {id: (x, y)}, 線 [{from, to, inferred, pts, back}])"""
    box = {i: (x0 + k * (bw + gx), y0 + gy + r * (bh + gy)) for i, (k, r) in grid.items()}
    fwd = [e for e in edges if e["from"] in grid and e["to"] in grid and grid[e["to"]][0] > grid[e["from"]][0]]
    # 列の間 g（列 g と g+1 の間）の通り道: 出ていく元ごとと、飛んで入る行き先ごとに 1 本ずつ
    lanes: dict[int, list[tuple[str, str]]] = {}
    for e in sorted(fwd, key=lambda e: (grid[e["from"]][0], grid[e["from"]][1])):
        g = grid[e["from"]][0]
        if ("s", e["from"]) not in lanes.setdefault(g, []):
            lanes[g].append(("s", e["from"]))
    for e in sorted(fwd, key=lambda e: (grid[e["to"]][0], grid[e["to"]][1])):
        if grid[e["to"]][0] - grid[e["from"]][0] > 1:
            g = grid[e["to"]][0] - 1
            if ("t", e["to"]) not in lanes.setdefault(g, []):
                lanes[g].append(("t", e["to"]))

    def lane_x(g: int, key: tuple[str, str]) -> float:
        ls = lanes.get(g) or [key]
        n = len(ls)
        i = ls.index(key) if key in ls else 0
        return x0 + g * (bw + gx) + bw + gx * (i + 1) / (n + 1)
    # 段の間の通り道（既定は行き先の段の上の間）: 飛ぶ線ごとに少しずつずらす
    nrow = max((r for _, r in grid.values()), default=0) + 1
    chan_y = lambda c: y0 + gy + c * (bh + gy) - gy / 2   # noqa: E731  段 c の上の間（c = nrow は最後の段の下）
    chan: dict[int, list[int]] = {}
    out = []
    skip: dict[int, tuple] = {}
    for n_, e in enumerate(fwd):
        (ka, ra), (kb, rb) = grid[e["from"]], grid[e["to"]]
        ax, ay = box[e["from"]][0] + bw, box[e["from"]][1] + bh / 2
        bx, by = box[e["to"]][0], box[e["to"]][1] + bh / 2
        lx = lane_x(ka, ("s", e["from"]))
        if kb - ka == 1:
            pts = [(ax, ay), (lx, ay), (lx, by), (bx, by)]
        else:
            tx = lane_x(kb - 1, ("t", e["to"]))
            skip[n_] = (ax, ay, lx, tx, by, bx, rb)
            cy = chan_y(rb)
            pts = [(ax, ay), (lx, ay), (lx, cy), (tx, cy), (tx, by), (bx, by)]
        out.append({**e, "pts": pts, "back": False})
    # 飛ぶ線の通り道の段は、ほかの線と交わる数が最も少ない段にする（同じなら行き先の段の上。2026-12-20 試しの指摘 9d）
    for n_, (ax, ay, lx, tx, by, bx, rb) in skip.items():
        e = out[n_]
        def cost(c):
            cy = chan_y(c)
            pts = [(ax, ay), (lx, ay), (lx, cy), (tx, cy), (tx, by), (bx, by)]
            n = sum(1 for o in out if o is not e and o["from"] != e["from"] and o["to"] != e["to"]
                    for a1, b1 in zip(pts, pts[1:]) for a2, b2 in zip(o["pts"], o["pts"][1:]) if _orth_cross(a1, b1, a2, b2))
            return (n, c != rb, abs(c - rb))
        c = min(range(nrow + 1), key=cost)
        cy = chan_y(c)
        e["pts"] = [(ax, ay), (lx, ay), (lx, cy), (tx, cy), (tx, by), (bx, by)]
        chan.setdefault(c, []).append(n_)
    _spread_entries(out, box, bh)
    for rb, ns in chan.items():   # 同じ段の間を通る飛ぶ線を上下に分ける
        if len(ns) > 1:
            step = gy * 0.6 / (len(ns) - 1)
            for j, n_ in enumerate(ns):
                d = -gy * 0.3 + j * step
                pts = out[n_]["pts"]
                pts[2] = (pts[2][0], pts[2][1] + d)
                pts[3] = (pts[3][0], pts[3][1] + d)
    for e in edges:
        if e["from"] in grid and e["to"] in grid and e not in fwd:
            out.append({**e, "pts": [], "back": True})
    for o in out:   # 同じ点の続き（縦・横が 0 の線分）を除く
        o["pts"] = [p for i, p in enumerate(o["pts"]) if i == 0 or p != o["pts"][i - 1]]
    return box, out


def flow_pages(ids: list[str], types: dict[str, str], edges: list[dict], layer: dict[str, int], max_rows: int,
               split_menus: bool = True) -> list[list[str]]:
    """1 枚に入る段の数（max_rows）を超えるとき、またはメニューが 2 つ以上あるとき（split_menus）、ログイン・メニューの下の枝ごとに枚を分ける。
    メニューごとにまとめ、1 枚に 2 つのメニューの束を混ぜない（束の線が交わって読めなくなるため）。
    各枚にはその枝と、枝へ入るログイン・メニュー（何度でも描く）を置く。返す: 枚ごとの画面の並び。"""
    def rows_of(sel):
        c: dict[int, int] = {}
        for i in sel:
            c[layer.get(i, 0)] = c.get(layer.get(i, 0), 0) + 1
        return max(c.values()) if c else 0
    n_menu = sum(1 for i in ids if types.get(i) == "メニュー")
    if rows_of(ids) <= max_rows and not (split_menus and n_menu > 1):
        return [list(ids)]
    succ: dict[str, list[str]] = {i: [] for i in ids}
    pred: dict[str, list[str]] = {i: [] for i in ids}
    for e in edges:
        if e["from"] in succ and e["to"] in succ and layer.get(e["to"], 0) > layer.get(e["from"], 0):
            succ[e["from"]].append(e["to"])
            pred[e["to"]].append(e["from"])
    hubs = [i for i in ids if types.get(i) in HUB_TYPES]
    heads = [i for i in ids if i not in hubs and (not pred[i] or any(p in hubs for p in pred[i]))]
    branches, taken = [], set()
    for h in heads:
        br, st = [], [h]
        while st:
            u = st.pop()
            if u in taken or u in hubs:
                continue
            taken.add(u)
            br.append(u)
            st += succ[u]
        if br:
            branches.append(br)
    rest = [i for i in ids if i not in taken and i not in hubs]
    if rest:
        branches.append(rest)

    def owner(br):   # 枝へ入るメニュー（無ければログイン等）。枝はメニューごとにまとめ、1 枚に 2 つのメニューの束を混ぜない
        hs = [p for p in pred[br[0]] if p in hubs]
        ms = [p for p in hs if types.get(p) == "メニュー"]
        return (ms or hs or [""])[0]
    order = {i: n for n, i in enumerate(ids)}
    branches.sort(key=lambda br: order.get(owner(br), -1))   # 安定な並べ替え（同じメニューの中は元の順）

    def ups(sel):
        need, st = set(), list(sel)
        while st:
            u = st.pop()
            for p in pred[u]:
                if p in hubs and p not in need:
                    need.add(p)
                    st.append(p)
        return [i for i in ids if i in need]
    pages: list[list[str]] = []
    cur: list[str] = []
    cur_first: list[str] = []
    for br in branches:
        if cur and (rows_of(cur + br + ups(cur + br)) > max_rows or owner(br) != owner(cur_first)):
            pages.append(cur)
            cur = []
        if not cur:
            cur_first = br
        cur += br
    if cur:
        pages.append(cur)
    out = []
    for pg in pages:
        sel = set(pg) | set(ups(pg))
        out.append([i for i in ids if i in sel])
    return out
