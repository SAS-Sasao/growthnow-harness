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
      （警告。--release spec ではエラー。非機能要件は警告のまま: 運用・体制の要件は設計の部品にならないことがある）
  D20 落とし込みが粗い: 要件の入力・出力の項目が設計の機能の入力・出力・画面の項目に無い / 要件の例外の数に比べて設計のエラーと場合分けが少ない /
      設計の処理が要件の説明を写しただけ / 決定表の規則が 1 つだけ（警告）
  D21 実装できるかの点検: 入力・出力の型が無い / 入力の検査（検査の段か項目の検査の条件）が無い / 引く決定表の規則に条件と結果が無い /
      データを変える機能にエラーが無い / API の要求（requestBody）・応答（responses）が無い / 画面のある機能の画面に使う人（roles）が無い
      （警告。--release spec ではエラー）。使うテーブルと更新の順・トランザクションと排他は D18、画面の項目と検索条件は D17 が言う（表には出す）

足りないものは、作り手が推して埋めず「設計の未決」として問合せの候補（shared/candidates/）か設計の課題に起こす（.claude/skills/design-team/SKILL.md）。

使い方:
  uv run python tools/design_trace.py              # 要件 → 設計の部品の表（Markdown）
  uv run python tools/design_trace.py --gaps       # 足りない行だけ
  uv run python tools/design_trace.py --impl       # 機能ごとの実装できるかの点検の表
  uv run python tools/design_trace.py --check      # D19〜D21 の検査だけ（spec_check と同じ）
  uv run python tools/design_trace.py --conflicts  # 同じ機能を受け持つ機能・バッチ・結合テストの扱いを並べる（D22。tools/design_conflicts.py）
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

ID_IN = re.compile(r"\b(?:NF-\d{2,3})\b")
WRITE_METHODS = ("post", "put", "patch")
ERR_WORDS = re.compile(r"保留|拒否|エラー|戻す|差し戻|止め|受け付けない|登録しない|やり直")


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


# ---------------------------------------------------------------- 1. 要件 → 設計の部品
def rows(repo) -> list[dict]:
    """要件ごとの行: {kind, id, name, to: [設計の部品の ID], lack: [落ちていないもの], coarse: [粗いところ], where, quiet}。"""
    D = _design(repo)
    out: list[dict] = []
    frp = repo.dp("functions.yaml")
    for x in _items(repo.r("functional-requirements.yaml")):
        i, kind = _s(x.get("id")), _s(x.get("kind")) or "機能"
        row = {"kind": f"機能要件（{kind}）", "id": i, "name": _s(x.get("label") or x.get("name")), "to": [], "lack": [], "coarse": [],
               "where": repo.rp("functional-requirements.yaml")}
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
            errs = [e for e in _list(f.get("errors")) if isinstance(e, dict)]
            branches = len(errs) + sum(1 for r in _list(f.get("rules")) for c in (repo.rules.get(_s(r)) or {}).get("rules") or []
                                       if isinstance(c, dict) and ERR_WORDS.search(_s(c.get("then"))))
            if exc and not errs:
                row["lack"].append(f"要件の例外 {len(exc)} 件に当たるエラーが設計に無い")
            elif exc and branches < len(exc):
                row["coarse"].append(f"要件の例外 {len(exc)} 件に対し、設計のエラーと保留・拒否の場合分けが {branches} 件")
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
                    for n in set(re.findall(r"\bBR-\d{3}\b", _texts(x))):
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
              ("role", "権限（使う人）"))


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
        roles = [r for sid in scs for r in _list((D["screens"].get(sid) or {}).get("roles"))]
        it["role"] = (bool(roles) if scs else None, "・".join(dict.fromkeys(_s(r) for r in roles)) or ("画面に使う人（roles）が無い" if scs else "画面が無い"))
        out.append({"id": fid, "name": _s(f.get("name")), "items": it, "where": repo.dp("functions.yaml")})
    return out


# ---------------------------------------------------------------- 検査
def check(repo, release: str | None = None) -> list[tuple[str, str, str, str]]:
    if not _items(repo.d("functions.yaml")):
        return []
    gate = "error" if release == "spec" else "warn"
    out = []
    for r in rows(repo):
        if r.get("quiet"):
            continue
        label = f"{r['kind']} {r['id']}「{r['name']}」"
        if r["lack"]:
            out.append(("warn" if r.get("soft") else gate, "D19", r["where"], f"{label}: {'・'.join(r['lack'])}"))
        for c in r["coarse"]:
            out.append(("warn", "D20", r["where"], f"{label}: {c}"))
    names = dict(IMPL_ITEMS)
    for r in impl_rows(repo):
        for k in ("io", "check", "rule", "error", "api", "role"):   # tables・tx は D18、screen は D17 が言う
            ok, why = r["items"][k]
            if ok is False:
                out.append((gate, "D21", r["where"], f"{r['id']}（{r['name']}）の実装の点検「{names[k]}」: {why}。設計で決めるか、設計の未決（問合せの候補）に起こす"))
    return out


def markdown(rs: list[dict], gaps_only: bool = False) -> str:
    head = "| 区分 | 要件 | 名前 | 設計の部品 | 落ちていないもの | 粗いところ |\n|---|---|---|---|---|---|"
    body = [f"| {r['kind']} | {r['id']} | {r['name']} | {'・'.join(r['to']) or '—'} | {'・'.join(r['lack']) or '—'} | {'・'.join(r['coarse']) or '—'} |"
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
        res = check(repo, a.release)
        for lv, code, where, msg in res:
            print(f"{lv:5} {code} {where}: {msg}")
        return 1 if any(x[0] == "error" for x in res) else 0
    if a.conflicts:
        import design_conflicts
        print(design_conflicts.markdown(design_conflicts.rows(repo), a.gaps))
        return 0
    print(impl_markdown(impl_rows(repo), a.gaps) if a.impl else markdown(rows(repo), a.gaps))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
