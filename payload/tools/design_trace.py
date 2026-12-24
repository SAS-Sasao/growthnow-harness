#!/usr/bin/env python3
"""design_trace — 要件からアプリの設計への落とし込みの表と、機能ごとの実装できるかの点検（オーナー指摘 2026-12-21）。

オーナー:「RFP とかだとシステムへ落ちていないことが多いから、そこからシステム要件にした内容は必ず設計チームで
よりアプリケーションとしての設計を行っているのか？抜け漏れないか？詳細設計→実装することが可能なのか？はよくよく考慮してほしい」。

1. 要件 → 設計の部品の表（rows）。1 行 = 要件 1 つ。
     機能要件（機能・帳票・外部 IF）・想定の画面・非機能要件・業務ルールのある業務要件 → 機能（FN）・画面（SC）・API・バッチ（BT）・
     帳票（RP）・外部 IF（IF）・決定表（RL）・エンティティ（EN）・方式（AR・DP・横断の決め）。
     データ（概念のエンティティ・業務の状態の列）の行は tools/data_std.py の data_rows を取り込む（警告はデータ設計の標準の D12 が出す。ここでは出さない）。
   テストの側の表（tools/test_trace.py。night-testmig）とは、設計の部品の ID（FN・SC・API・BT・IF・RL・EN・DP）でつながる。
2. 機能ごとの実装できるかの点検（impl_rows）。1 行 = 設計の機能 1 つ。点検の項目は templates/checklists/implementability.yaml。

検査（spec_check が呼ぶ。設計の原本 functions.yaml がある案件だけ）:
  D19 要件が設計の部品に落ちていない: 機能要件の帳票・外部 IF・想定の画面に当たる設計が無い / 非機能要件をどの方式・インフラの決めも引いていない
      （機能・画面の種類の機能要件が機能一覧に無いのは D1 が言う）/ 業務ルールのある業務要件が、どの機能の業務ルール（決定表・業務ルールの段）にも落ちていない
      （警告。非機能要件は重さが中: 運用・体制の要件は設計の部品にならないことがある）
  D20 落とし込みが粗い: 要件の入力・出力の項目が設計の機能の入力・出力・画面の項目に無い / 要件の例外が 1 件ずつ、設計のエラー・決定表の規則・
      画面のメッセージ・バッチのエラーのどれにも語で当たらない / 設計の処理が要件の説明を写しただけ / 決定表の規則が 1 つだけ（警告）
      削除にした機能要件（status: 削除）は、置き換え先（replaced_by）が設計にあるかを見る（無ければ D19）
  D21 実装できるかの点検: 入力・出力の型が無い / 入力の検査（検査の段か項目の検査の条件）が無い / 引く決定表の規則に条件と結果が無い /
      データを変える機能にエラーが無い / API の要求（requestBody）・応答（responses）が無い / 画面のある機能の画面に使う人（roles）が無い
      （警告）/ 機能の入力と API の要求の値が合わない（必須・明細の行数〔minItems・maxItems〕・上限と下限〔maximum・minimum〕・
      選べる値〔enum〕。機能が x-fn の先頭の API だけ。重さは中。汎用版 0.4.3。試しの案件の独立レビュー R2-05）。使うテーブルと更新の順・トランザクションと排他は D18、画面の項目と検索条件は D17 が言う（表には出す）

足りないものは、作り手が推して埋めず「設計の未決」として問合せの候補（shared/candidates/）か設計の課題に起こす（.claude/skills/design-team/SKILL.md）。

使い方:
  uv run python tools/design_trace.py              # 要件 → 設計の部品の表（Markdown）
  uv run python tools/design_trace.py --gaps       # 足りない行だけ
  uv run python tools/design_trace.py --impl       # 機能ごとの実装できるかの点検の表
  uv run python tools/design_trace.py --check      # D19〜D21 の検査だけ（spec_check と同じ）
  uv run python tools/design_trace.py --conflicts  # 同じ機能を受け持つ機能・バッチ・結合テストの扱いを並べる（D22。tools/design_conflicts.py）
                                                   # --gaps・--impl と一緒に渡すと、その表の後に食い違いの表も出す
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import id_shapes  # noqa: E402
import common_scan  # noqa: E402  （共通メッセージの ref の解決）

ID_IN = re.compile(rf"\b{id_shapes.of('NF')}\b")
WRITE_METHODS = ("post", "put", "patch")
TERM = re.compile(r"[一-龥々ァ-ヶーA-Za-z0-9]{2,}")   # 例外の照合に使う語（漢字・片仮名・英数の 2 文字以上の並び）
EXC_HIT = 0.5   # 例外の語（出にくい語ほど重い）のうち、設計の側の文にある割合がこれ以上なら当たったと見る


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _items(doc, key: str = "items") -> list[dict]:
    v = doc.get(key) if isinstance(doc, dict) else doc
    return [x for x in v or [] if isinstance(x, dict)] if isinstance(v, list) else []


def _norm(t: str) -> str:
    """名前の照合用: 括弧の注記・「の」・空白を落とす（「希望の納品日（…）」→「希望納品日」）。"""
    t = re.sub(r"[（(][^）)]*[）)]", "", _s(t))
    return re.sub(r"[\sのを・、。]", "", t)


def _head(t: str) -> str:
    return _norm(re.split(r"[（(：:]", _s(t))[0])


def _match(name: str, pool: set[str]) -> bool:
    n = _head(name)
    if not n:
        return True
    return any(n == p or (len(p) >= 2 and (p in n or n in p)) for p in pool)


def _texts(v) -> str:
    if isinstance(v, dict):
        return " ".join(_texts(x) for x in v.values())
    if isinstance(v, list):
        return " ".join(_texts(x) for x in v)
    return _s(v)


# ---------------------------------------------------------------- 設計の側の索引
def _design(repo) -> dict:
    fns = {_s(f.get("id")): f for f in _items(repo.d("functions.yaml"))}
    screens = {_s(x.get("id")): x for x in _items(repo.d("screens.yaml"))}
    crud: dict[str, dict[str, str]] = {}
    ent_id = {_s(e.get("name")): eid for eid, e in repo.entities.items()}
    for c in _items(repo.d("crud.yaml")):
        crud.setdefault(_s(c.get("fn")), {})[ent_id.get(_s(c.get("entity")), _s(c.get("entity")))] = _s(c.get("ops"))
    apis = {aid: op for aid, op in repo.api_ops()}
    # 非機能要件を引く方式・インフラの決め（行の ID か項目の名前 → 引く NF）
    nf_by: dict[str, set[str]] = {}
    for name in ("architecture.yaml", "infra-design.yaml", "tech-stack.yaml"):
        doc = repo.d(name)
        if not isinstance(doc, dict):
            continue
        for key, v in doc.items():
            for x in v if isinstance(v, list) else []:
                if not isinstance(x, dict):
                    continue
                label = _s(x.get("id")) or _s(x.get("topic") or x.get("item") or x.get("name") or key)
                for n in set(ID_IN.findall(_texts(x))):
                    nf_by.setdefault(n, set()).add(label)
    return {"fns": fns, "screens": screens, "crud": crud, "apis": apis, "nf_by": nf_by,
            "reports": _items(repo.d("reports.yaml")), "interfaces": _items(repo.d("interfaces.yaml")),
            "batches": {_s(b.get("id")): b for b in _items(repo.d("batches.yaml"))}}


def _backend_kinds(f: dict) -> list[str]:
    be = f.get("backend") if isinstance(f.get("backend"), dict) else {}
    return [_s(x.get("kind")) for x in be.get("steps") or [] if isinstance(x, dict)]


def _design_fields(repo, D: dict, f: dict, key: str) -> set[str]:
    """設計の機能の入力（key=input）か出力（output）の項目の名前 + 機能の画面の項目の名前（照合用に正規化）。"""
    out = {_head(x.get("name") if isinstance(x, dict) else x) for x in _list(f.get(key))}
    for sid in _list(f.get("screens")):
        for fld in (repo.screens.get(_s(sid)) or {}).get("fields") or []:
            if isinstance(fld, dict):
                out.add(_head(fld.get("name")))
    if key == "output":
        for en in D["crud"].get(_s(f.get("id")), {}):
            e = repo.entities.get(en) or {}
            out.add(_head(e.get("name")))
            out |= {_head(a.get("name")) for a in e.get("attributes") or [] if isinstance(a, dict)}
    return {x for x in out if x}


def _exc_candidates(repo, D: dict, f: dict) -> list[tuple[str, str]]:
    """要件の例外が落ちうる設計の側の文: 機能のエラー・機能の決定表の規則・機能の画面のメッセージ・機能のバッチのエラー（名前, 文）。"""
    out = [(f"エラー {_s(e.get('code'))}".strip(), _texts([e.get("when"), e.get("message"), e.get("action")]))
           for e in _list(f.get("errors")) if isinstance(e, dict)]
    for r in _list(f.get("rules")):
        out += [(f"{_s(r)} の {_s(c.get('id'))}", _texts([c.get("when"), c.get("then")]))
                for c in (repo.rules.get(_s(r)) or {}).get("rules") or [] if isinstance(c, dict)]
    ui = common_scan.UI(repo.d("ui-parts.yaml"))   # 共通メッセージの ref は文言を引いて照らす
    for sid in _list(f.get("screens")):
        out += [(f"{_s(sid)} の {m['id']}", _texts([m["when"], m["text"]]))
                for m in common_scan.resolve_messages(repo.screens.get(_s(sid)) or {}, ui)]
    for b in _list(f.get("batches")):
        out += [(f"{_s(b)} のエラー", _texts([e.get("when"), e.get("action")]))
                for e in (D["batches"].get(_s(b)) or {}).get("errors") or [] if isinstance(e, dict)]
    return out


def _exc_matcher(repo, D: dict):
    """例外 1 件 → (当たった割合, 一番近い設計の側の名前)。語の重さは、全部の機能の設計の側の文のうちその語を含む数が少ないほど重い。"""
    import math
    pool = [t for f in D["fns"].values() for _, t in _exc_candidates(repo, D, f)]
    n = len(pool)
    weight: dict[str, float] = {}

    def w(term: str) -> float:
        if term not in weight:
            weight[term] = math.log((n + 1) / (1 + sum(1 for t in pool if term in t)))
        return weight[term]

    def match(exc: str, cands: list[tuple[str, str]]) -> tuple[float, str]:
        terms = list(dict.fromkeys(TERM.findall(re.split(r"。", _s(exc))[0])))   # 最初の文（条件と扱い）
        total = sum(w(t) for t in terms)
        if not terms or not total:
            return 1.0, ""
        best = max(((sum(w(t) for t in terms if t in text) / total, name) for name, text in cands), default=(0.0, ""))
        return best if best[0] > 0 else (0.0, "")
    return match


def _deleted(repo, D: dict, x: dict, fr: dict[str, dict]) -> tuple[list[str], list[str]]:
    """削除にした機能要件の置き換え先のうち設計にあるもの・無いもの（機能要件を指せば、その機能要件の設計の機能をたどる）。"""
    have, miss = [], []
    for t in [_s(v) for v in _list(x.get("replaced_by")) if _s(v)]:
        seen, cur = set(), t
        while cur in fr and cur not in D["fns"] and _s(fr[cur].get("status")) == "削除" and cur not in seen:   # 置き換えの置き換え
            seen.add(cur)
            nxt = [_s(v) for v in _list(fr[cur].get("replaced_by")) if _s(v)]
            if not nxt:
                break
            cur = nxt[0]
        ids = set(D["fns"]) | set(D["screens"]) | set(D["apis"]) | set(D["batches"]) | {_s(r.get("id")) for r in D["reports"] + D["interfaces"]}
        (have if cur in ids else miss).append(cur if cur == t else f"{t} → {cur}")
    return have, miss


# ---------------------------------------------------------------- 1. 要件 → 設計の部品
def rows(repo) -> list[dict]:
    """要件ごとの行: {kind, id, name, to: [設計の部品の ID], lack: [落ちていないもの], coarse: [粗いところ], where, quiet}。"""
    D = _design(repo)
    out: list[dict] = []
    frp = repo.dp("functions.yaml")
    fr = {_s(x.get("id")): x for x in _items(repo.r("functional-requirements.yaml"))}
    exc_match = _exc_matcher(repo, D)
    for x in _items(repo.r("functional-requirements.yaml")):
        i, kind = _s(x.get("id")), _s(x.get("kind")) or "機能"
        row = {"kind": f"機能要件（{kind}）", "id": i, "name": _s(x.get("label") or x.get("name")), "to": [], "lack": [], "coarse": [],
               "where": repo.rp("functional-requirements.yaml")}
        if _s(x.get("status")) == "削除" and i not in D["fns"]:
            # 削除にした行は「設計の機能が無い」と言わない。置き換え先（replaced_by）が設計にあるかを見る（試しの案件の独立レビュー R1-06）
            have, miss = _deleted(repo, D, x, fr)
            row["to"] = have
            row["note"] = "削除" + (f"（置き換え先 {'・'.join(have + miss)}）" if have or miss else "（置き換え先なし）")
            row["deleted"] = True
            if miss:
                row["lack"].append(f"削除の置き換え先 {'・'.join(miss)} が設計に無い")
            out.append(row)
            continue
        if kind in ("機能", "画面"):
            f = D["fns"].get(i)
            if not f:
                row["lack"].append("設計の機能が無い")
                row["quiet"] = True   # D1 が言う
                out.append(row)
                continue
            row["where"] = frp
            row["to"] = [i] + [_s(v) for k in ("screens", "apis", "batches", "rules") for v in _list(f.get(k))] + sorted(D["crud"].get(i, {}))
            for key, rk, label in (("input", "inputs", "入力"), ("output", "outputs", "出力")):
                pool = _design_fields(repo, D, f, key)
                miss = [re.split(r"[（(：:]", _s(v))[0].strip() for v in _list(x.get(rk)) if _s(v) and not _match(_s(v), pool)]
                if miss:
                    row["coarse"].append(f"要件の{label}「{'・'.join(miss)}」が設計の{label}・画面の項目に無い")
            kinds = _backend_kinds(f)
            if [r for r in _list(x.get("rules")) if _s(r)] and not (_list(f.get("rules")) or "業務ルール" in kinds):
                row["lack"].append("要件の業務ルールが決定表（rules）にも業務ルールの段にも無い")
            exc = [e for e in _list(x.get("exceptions")) if _s(e)]
            cands = _exc_candidates(repo, D, f)
            if exc and not cands:
                row["lack"].append(f"要件の例外 {len(exc)} 件に当たるエラー・決定表・画面のメッセージが設計に無い")
            else:
                # 例外は数でなく 1 件ずつ、エラー・決定表の規則・画面のメッセージ・バッチのエラーのどれかに語で当たるかを見る（R1-06）
                for e in exc:
                    hit, near = exc_match(e, cands)
                    if hit < EXC_HIT:
                        first = re.split(r"。", _s(e))[0]
                        row["coarse"].append(f"要件の例外「{first}」に当たるエラー・決定表の規則・画面のメッセージが無い"
                                             + (f"（近いもの: {near}）" if near else ""))
            desc = _norm(x.get("description"))
            proc = [_s(p) for p in _list(f.get("process")) if _s(p)]
            if desc and (_norm(f.get("summary")) == desc or (len(proc) <= 1 and _norm("".join(proc)) in ("", desc))):
                row["coarse"].append("設計の処理が要件の説明を写しただけ（手順・判断・更新に分けていない）")
        elif kind == "帳票":
            hit = [_s(r.get("id")) for r in D["reports"] if i in [_s(v) for v in _list(r.get("fn"))] or _s(r.get("id")) == i]
            row["to"] = hit
            if not hit:
                row["lack"].append("帳票一覧に無い")
        elif kind == "外部IF":
            hit = [_s(r.get("id")) for r in D["interfaces"] if i in [_s(v) for v in _list(r.get("fn"))]]
            row["to"] = hit
            if not hit:
                row["lack"].append("外部 IF 一覧に無い")
        elif kind == "データ":
            row["to"] = sorted(D["crud"].get(i, {}))
            row["quiet"] = True   # データの網羅はデータ設計の標準（D12）が言う
            if not row["to"]:
                row["note"] = "データの行（概念のエンティティ）で見る"
        out.append(row)
    for x in _items(repo.r("functional-requirements.yaml"), "screens"):
        sid = _s(x.get("id"))
        row = {"kind": "想定の画面", "id": sid, "name": _s(x.get("label") or x.get("name")), "to": [], "lack": [], "coarse": [],
               "where": repo.rp("functional-requirements.yaml")}
        if sid in D["screens"]:
            row["to"] = [sid] + [_s(v) for v in _list(D["screens"][sid].get("fn"))]
        elif _s(x.get("status")) != "削除":
            row["lack"].append("画面一覧に無い")
        out.append(row)
    for x in _items(repo.r("nonfunctional-requirements.yaml")):
        i = _s(x.get("id"))
        hit = sorted(D["nf_by"].get(i, set()))
        row = {"kind": "非機能要件", "id": i, "name": _s(x.get("label") or x.get("requirement") or x.get("category")), "to": hit, "lack": [] if hit else ["方式・インフラのどの決めも引いていない"],
               "coarse": [], "where": repo.dp("architecture.yaml"), "soft": True}
        out.append(row)
    br_fn: dict[str, list[str]] = {}
    for x in _items(repo.r("functional-requirements.yaml")):
        for b in _list(x.get("br")):
            br_fn.setdefault(_s(b), []).append(_s(x.get("id")))
    arch_by: dict[str, set[str]] = {}   # 業務要件を引く方式・インフラの決め（機能でなく方式で受ける業務ルール: 止まる時間・個人情報の絞り込み など）
    for name in ("architecture.yaml", "infra-design.yaml"):
        doc = repo.d(name)
        for key, v in (doc.items() if isinstance(doc, dict) else []):
            for x in v if isinstance(v, list) else []:
                if isinstance(x, dict):
                    for n in set(re.findall(rf"\b{id_shapes.of('BR')}\b", _texts(x))):
                        arch_by.setdefault(n, set()).add(_s(x.get("id")) or _s(x.get("topic") or x.get("item") or key))
    for b in _items(repo.r("business-requirements.yaml")):
        if not [r for r in _list(b.get("rules")) if _s(r)]:
            continue
        i = _s(b.get("id"))
        all_f = br_fn.get(i, [])
        fids = [f for f in all_f if f in D["fns"]]
        rl = [_s(r) for f in fids for r in _list(D["fns"][f].get("rules"))]
        has = rl or any("業務ルール" in _backend_kinds(D["fns"][f]) for f in fids) or arch_by.get(i)
        row = {"kind": "業務ルール（業務要件）", "id": i, "name": _s(b.get("label") or b.get("title")),
               "to": fids + list(dict.fromkeys(rl)) + sorted(arch_by.get(i, set())), "lack": [], "coarse": [], "where": repo.rp("business-requirements.yaml")}
        if not has and all_f and not fids:
            row["lack"].append("この業務要件の機能（" + "・".join(all_f) + "）が設計に無い")
            row["quiet"] = True   # 機能の抜けは D1・機能要件の行が言う
        elif not has:
            row["lack"].append("どの機能の決定表・業務ルールの段にも、方式・インフラの決めにも落ちていない")
        for r in dict.fromkeys(rl):
            n = len([c for c in (repo.rules.get(r) or {}).get("rules") or [] if isinstance(c, dict)])
            if r in repo.rules and n < 2:
                row["coarse"].append(f"決定表 {r} の規則が {n} つ（場合分けが無い）")
        out.append(row)
    try:   # データの行（概念のエンティティ・業務の状態の列）。警告は D12 が出す
        import data_std
        for d in data_std.data_rows(repo):
            out.append({"kind": f"データ（{_s(d.get('kind'))}）", "id": _s(d.get("source")), "name": _s(d.get("need")),
                        "to": [_s(t) for t in _list(d.get("to"))], "lack": [] if d.get("ok") or d.get("excluded") else [_s(d.get("note")) or "設計のエンティティに無い"],
                        "coarse": [], "where": _s(d.get("where")), "quiet": True, "note": _s(d.get("note"))})
    except Exception:   # データ設計の標準が無い版でも表の残りは出す
        pass
    return out


# ---------------------------------------------------------------- 2. 機能ごとの実装できるかの点検
IMPL_ITEMS = (("io", "入力と出力の項目と型"), ("check", "入力の検査"), ("rule", "業務ルールの決定表"), ("tables", "使うテーブルと更新の順"),
              ("tx", "トランザクションと排他"), ("error", "エラーと戻し"), ("screen", "画面の項目と検索条件"), ("api", "API の要求と応答"),
              ("api_match", "API と機能の入力の一致"), ("role", "権限（使う人）"))
ROWS = (re.compile(r"(\d+)\s*[〜~～]\s*(\d+)\s*行"), re.compile(r"(\d+)\s*行か\s*(\d+)\s*行以上"))   # 明細の行数（1〜99 行 / 0 行か 100 行以上）
MIN_RE = re.compile(r"([\d,]+)\s*以上")
MAX_RE = re.compile(r"([\d,]+)\s*(?:以下|まで)")
COND = re.compile(r"とき|場合")   # 機能の入力が一部の操作でだけ要る（「変更・取消のときに読んだ版」「直すときに」）
RANGE_RE = re.compile(r"([\d,]+)\s*[〜~～]\s*([\d,]+)(?![\d,])(?!\s*行)")


def _num(t: str) -> float | None:
    try:
        return float(_s(t).replace(",", ""))
    except ValueError:
        return None


def _bounds(x: dict) -> tuple[float | None, float | None]:
    """機能の入力の項目の下限と上限（min・max の欄か、文の「1 以上」「9999 以下」「1〜99」）。"""
    lo, hi = x.get("min"), x.get("max")
    t = _texts([x.get("type"), x.get("from"), x.get("check"), x.get("note")])
    if lo is None and (m := MIN_RE.search(t)):
        lo = m.group(1)
    if hi is None and (m := MAX_RE.search(t)):
        hi = m.group(1)
    if (lo is None or hi is None) and (m := RANGE_RE.search(t)):
        lo, hi = lo if lo is not None else m.group(1), hi if hi is not None else m.group(2)
    return (_num(lo) if lo is not None else None), (_num(hi) if hi is not None else None)


def _enum(x: dict) -> list[str]:
    """機能の入力の選べる値（values の欄か、型の「区分（電話・FAX・メール）」）。"""
    if _list(x.get("values")):
        return [_s(v) for v in _list(x.get("values"))]
    m = re.search(r"区分[（(]([^）)]+)[）)]", _s(x.get("type")))
    vals = [re.sub(r"\s", "", v) for v in re.split(r"[・、,]", m.group(1))] if m else []
    return vals if len(vals) >= 2 else []


def _schema(repo, sch):
    """$ref（#/components/schemas/…）を開く。"""
    seen = 0
    while isinstance(sch, dict) and "$ref" in sch and seen < 10:
        cur = repo.openapi
        for k in _s(sch["$ref"]).lstrip("#/").split("/"):
            cur = cur.get(k) if isinstance(cur, dict) else None
        sch, seen = cur, seen + 1
    return sch if isinstance(sch, dict) else {}


def _props(repo, sch, path: str = "", parent: str = "", out=None) -> list[dict]:
    """要求の形の項目: {path, title, prop, required, parent（明細の配列の path）}。配列の中の項目も開く。"""
    out = [] if out is None else out
    sch = _schema(repo, sch)
    req = {_s(r) for r in _list(sch.get("required"))}
    for name, pr in (sch.get("properties") or {}).items():
        pr = _schema(repo, pr)
        here = f"{path}.{name}" if path else name
        out.append({"path": here, "title": _s(pr.get("title")) or name, "prop": pr, "required": name in req, "parent": parent})
        if _s(pr.get("type")) == "array":
            _props(repo, pr.get("items"), here + "[]", here, out)
        elif _s(pr.get("type")) == "object" or pr.get("properties"):
            _props(repo, pr, here, parent, out)
    return out


def _api_match(repo, D: dict, f: dict) -> list[str]:
    """機能の入力と、機能が x-fn の先頭の API の要求の形の値の食い違い（試しの案件の独立レビュー R2-05）。"""
    fid = _s(f.get("id"))
    inputs = [x for x in _list(f.get("input")) if isinstance(x, dict) and _s(x.get("name"))]
    rows_rule = None
    for t in [_texts(x) for x in inputs] + [_s(e.get("when")) for e in _list(f.get("errors")) if isinstance(e, dict)]:
        if m := ROWS[0].search(t):
            rows_rule = (int(m.group(1)), int(m.group(2)))
        elif m := ROWS[1].search(t):
            rows_rule = (int(m.group(1)) + 1, int(m.group(2)) - 1)
        if rows_rule:
            break
    out = []
    for a in [_s(v) for v in _list(f.get("apis"))]:
        op = D["apis"].get(a) or {}
        xfn = [_s(v) for v in _list(op.get("x-fn"))]
        if not op.get("requestBody") or (xfn and xfn[0] != fid):
            continue
        content = (_schema(repo, op["requestBody"]).get("content") or {})
        sch = next((v.get("schema") for v in content.values() if isinstance(v, dict) and v.get("schema")), None)
        props = _props(repo, sch)
        method = _s(op.get("_path")).split(" ")[0].lower()
        arrays_hit = set()
        for x in inputs:
            n = _head(x.get("name"))
            # 名前が同じか、API の項目の名前が機能の入力の名前に含まれる（「緊急受注」⊂「緊急の受注の印」）。逆（「返品」⊂「返品日」）は別の項目と見る
            hit = [p for p in props if n and (_head(p["title"]) == n or (len(_head(p["title"])) >= 2 and _head(p["title"]) in n))]
            if not hit:
                continue
            p = hit[0]
            label = f"{a} の {p['title']}（{p['path']}）"
            if x.get("required") is True and not p["required"]:
                out.append(f"{label} は必須でない（機能の入力 {_s(x.get('name'))} は必須）")
            elif x.get("required") is False and p["required"] and method == "post" and not COND.search(_texts([x.get("from"), x.get("note")])):
                # 変更の API（put・patch）や「変更・取消のとき」だけ要る項目（版など）は、API ごとに必須が違ってよいので言わない
                out.append(f"{label} は必須（機能の入力 {_s(x.get('name'))} は必須でない）")
            lo, hi = _bounds(x)
            amin, amax = _num(p["prop"].get("minimum")) if "minimum" in p["prop"] else None, _num(p["prop"].get("maximum")) if "maximum" in p["prop"] else None
            if amax is not None and hi is None:
                out.append(f"{label} の上限 {p['prop'].get('maximum')} が機能の入力に無い（出どころを書くか外す）")
            elif hi is not None and amax != hi:
                out.append(f"{label} の上限が {p['prop'].get('maximum', '無い')}（機能の入力は {hi:g}）")
            if lo is not None and amin is not None and amin != lo:
                out.append(f"{label} の下限が {p['prop'].get('minimum')}（機能の入力は {lo:g}）")
            elif lo is not None and amin is None and _s(p["prop"].get("type")) in ("integer", "number"):
                out.append(f"{label} に下限（minimum）が無い（機能の入力は {lo:g} 以上）")
            vals, enum = _enum(x), [re.sub(r"\s", "", _s(v)) for v in _list(p["prop"].get("enum"))]
            if vals and enum and set(vals) != set(enum):
                extra, lack = [v for v in enum if v not in vals], [v for v in vals if v not in enum]
                out.append(f"{label} の選べる値（enum）が機能の入力と違う"
                           + (f"（機能に無い値: {'・'.join(extra)}）" if extra else "") + (f"（API に無い値: {'・'.join(lack)}）" if lack else ""))
            if p["parent"] and rows_rule and any(t in _texts(x) for t in ("行", "明細")):
                arrays_hit.add(p["parent"])
        if rows_rule:
            arrays = [q for q in props if _s(q["prop"].get("type")) == "array"]
            target = [q for q in arrays if q["path"] in arrays_hit] or (arrays if len(arrays) == 1 else [])
            for q in target:
                mi, ma = q["prop"].get("minItems"), q["prop"].get("maxItems")
                if mi != rows_rule[0] or ma != rows_rule[1]:
                    out.append(f"{a} の {q['title']}（{q['path']}）の行数の検査が minItems {mi if mi is not None else '無し'}・maxItems {ma if ma is not None else '無し'}"
                               f"（機能は {rows_rule[0]}〜{rows_rule[1]} 行）")
    return out


def impl_rows(repo) -> list[dict]:
    """設計の機能ごとの点検: {id, name, items: {key: (ok, 説明)}, where}。ok は True / False / None（当てはまらない）。"""
    D = _design(repo)
    out = []
    for fid, f in D["fns"].items():
        be = f.get("backend") if isinstance(f.get("backend"), dict) else {}
        steps = [x for x in be.get("steps") or [] if isinstance(x, dict)]
        kinds = [_s(x.get("kind")) for x in steps]
        writes = {en for en, o in D["crud"].get(fid, {}).items() if set(o) & set("CUD")}
        it: dict[str, tuple] = {}
        io = [x for x in _list(f.get("input")) + _list(f.get("output"))]
        notype = [_s(x.get("name")) for x in io if isinstance(x, dict) and not _s(x.get("type"))] + [_s(x) for x in io if not isinstance(x, dict)]
        it["io"] = (bool(io) and not notype, "入力・出力が無い" if not io else (f"型の無い項目: {'・'.join(notype)}" if notype else f"{len(io)} 項目"))
        fields = [fl for sid in _list(f.get("screens")) for fl in (repo.screens.get(_s(sid)) or {}).get("fields") or [] if isinstance(fl, dict)]
        checked = "検査" in kinds or any(x.get("check") or x.get("rule") or x.get("range") or x.get("format") for x in _list(f.get("input")) + fields if isinstance(x, dict))
        it["check"] = (checked if _list(f.get("input")) else None, "検査の段か項目の検査の条件がある" if checked else "検査の段も項目の検査の条件も無い")
        rl = [_s(r) for r in _list(f.get("rules"))]
        bad = [r for r in rl if not [c for c in (repo.rules.get(r) or {}).get("rules") or [] if isinstance(c, dict) and _s(c.get("when")) and _s(c.get("then"))]]
        it["rule"] = (not bad if rl else None, (f"条件と結果の無い決定表: {'・'.join(bad)}" if bad else "・".join(rl)) if rl else "引く決定表が無い")
        upd = [_s(x.get("entity")) for x in steps if _s(x.get("kind")) == "更新"]
        covered = {en for en in writes if en in upd or _s((repo.entities.get(en) or {}).get("name")) in upd}
        it["tables"] = (covered == writes if writes else None, " → ".join(upd) if upd else ("更新の段が無い（D18）" if writes else "データを変えない"))
        it["tx"] = ((bool(_s(be.get("transaction"))) and bool(_list(be.get("protection")))) if writes else None,
                    "・".join(v for v in (_s(be.get("transaction")), "・".join(_s(p) for p in _list(be.get("protection")))) if v) or "決めが無い（D18）")
        errs = [e for e in _list(f.get("errors")) if isinstance(e, dict)]
        it["error"] = (bool(errs) if writes or _list(f.get("input")) else None, f"エラー {len(errs)} 件" if errs else "エラー（errors）が無い")
        scs = [_s(x) for x in _list(f.get("screens"))]
        it["screen"] = (all(_s(x) in repo.screens for x in scs) if scs else None,
                        "画面の詳細（項目・検索条件）は D17" if scs else "画面が無い")
        apis = [_s(a) for a in _list(f.get("apis"))]
        lack_api = []
        for a in apis:
            op = D["apis"].get(a)
            if not op:
                lack_api.append(f"{a}（定義が無い）")
                continue
            method = _s(op.get("_path")).split(" ")[0].lower()
            if method in WRITE_METHODS and not op.get("requestBody"):
                lack_api.append(f"{a} の要求（requestBody）")
            if not op.get("responses"):
                lack_api.append(f"{a} の応答（responses）")
        it["api"] = (not lack_api if apis else None, ("無い: " + "・".join(lack_api)) if lack_api else ("・".join(apis) or "API が無い"))
        mism = _api_match(repo, D, f) if apis and _list(f.get("input")) else []
        it["api_match"] = (not mism if apis and _list(f.get("input")) else None, "・".join(mism) if mism else ("合っている" if apis else "API が無い"))
        roles = [r for sid in scs for r in _list((D["screens"].get(sid) or {}).get("roles"))]
        it["role"] = (bool(roles) if scs else None, "・".join(dict.fromkeys(_s(r) for r in roles)) or ("画面に使う人（roles）が無い" if scs else "画面が無い"))
        out.append({"id": fid, "name": _s(f.get("name")), "items": it, "where": repo.dp("functions.yaml")})
    return out


# ---------------------------------------------------------------- 検査
def check(repo, release: str | None = None) -> list[tuple[str, str, str, str]]:
    if not _items(repo.d("functions.yaml")):
        return []
    out = []
    for r in rows(repo):
        if r.get("quiet"):
            continue
        label = f"{r['kind']} {r['id']}「{r['name']}」"
        if r["lack"]:
            out.append(("warn", "D19.非機能" if r.get("soft") else "D19", r["where"], f"{label}: {'・'.join(r['lack'])}"))
        for c in r["coarse"]:
            out.append(("warn", "D20", r["where"], f"{label}: {c}"))
    names = dict(IMPL_ITEMS)
    for r in impl_rows(repo):
        for k in ("io", "check", "rule", "error", "api", "role"):   # tables・tx は D18、screen は D17 が言う
            ok, why = r["items"][k]
            if ok is False:
                out.append(("warn", "D21", r["where"], f"{r['id']}（{r['name']}）の実装の点検「{names[k]}」: {why}。設計で決めるか、設計の未決（問合せの候補）に起こす"))
        ok, why = r["items"]["api_match"]
        if ok is False:   # 名前で突き合わせるので重さは中（汎用版 0.4.3）
            out.append(("warn", "D21.API一致", r["where"], f"{r['id']}（{r['name']}）の実装の点検「{names['api_match']}」: {why}。API か機能の入力を直す"))
    return out


def markdown(rs: list[dict], gaps_only: bool = False) -> str:
    head = "| 区分 | 要件 | 名前 | 設計の部品 | 落ちていないもの | 粗いところ |\n|---|---|---|---|---|---|"
    body = [f"| {r['kind']} | {r['id']} | {r['name']}{'（' + r['note'] + '）' if r.get('deleted') else ''} | {'・'.join(r['to']) or '—'} | {'・'.join(r['lack']) or '—'} | {'・'.join(r['coarse']) or '—'} |"
            for r in rs if not gaps_only or r["lack"] or r["coarse"]]
    return "\n".join([head] + body)


def impl_markdown(rs: list[dict], gaps_only: bool = False) -> str:
    mark = {True: "済", False: "要る", None: "—"}
    head = "| 機能 | 名前 | " + " | ".join(n for _, n in IMPL_ITEMS) + " |\n|" + "---|" * (2 + len(IMPL_ITEMS))
    body = []
    for r in rs:
        if gaps_only and all(v[0] is not False for v in r["items"].values()):
            continue
        cells = [f"{mark[r['items'][k][0]]}: {r['items'][k][1]}" for k, _ in IMPL_ITEMS]
        body.append(f"| {r['id']} | {r['name']} | " + " | ".join(cells) + " |")
    return "\n".join([head] + body)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".")
    ap.add_argument("--gaps", action="store_true")
    ap.add_argument("--impl", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--conflicts", action="store_true", help="同じ機能のエラーの扱い・トランザクションの単位・排他を並べる（D22）")
    ap.add_argument("--release")
    a = ap.parse_args(argv)
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import spec_check
    rep = spec_check.Report()
    repo = spec_check.Repo(pathlib.Path(a.root).resolve(), rep)
    if a.check:
        import check_levels
        res = check_levels.grade_results(check(repo, a.release), a.release, repo.root)
        for lv, code, where, msg in res:
            print(f"{lv:5} {code} {where}: {msg}")
        return 1 if any(x[0] == "error" for x in res) else 0
    tables = []
    if a.impl:
        tables.append(impl_markdown(impl_rows(repo), a.gaps))
    elif a.gaps or not a.conflicts:
        tables.append(markdown(rows(repo), a.gaps))
    if a.conflicts:
        import design_conflicts
        tables.append(design_conflicts.markdown(design_conflicts.rows(repo), a.gaps))
    print("\n\n".join(tables))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
