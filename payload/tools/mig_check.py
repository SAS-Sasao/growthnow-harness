"""mig_check — 現行の引き継ぎの対応の原本の検査。spec_check から呼ぶ。原本が無ければ何もしない。

- MG1（トレーサビリティマトリックス。docs/01-requirements/03-system/traceability.yaml）:
  現行仕様書の業務ルールの機能（業務 × 機能）に対応の行が無い / 区分が未決（空か決まった語でない。MG1.区分。要件定義の残りとして件数）/
  踏襲・変更なのに新しい要件が無い（MG1.要件）/ 廃止なのに理由か決定の記録が無い（MG1.廃止）/
  新しい要件・現行仕様・資産・非互換・決定の ID が原本に無い（エラー）/ 削除にした行の ID を指す（Y4。ほかの原本と同じ警告）。
  非互換の ID は、非互換の一覧（DOC-D05）の原本ができるまで見ない（知らせだけ）

どの行が足りないかの判定はここに置き、表（tools/mig_books.py の対応の無い行）も同じ判定を使う。
"""
from __future__ import annotations

import legacy

TRACE = "docs/01-requirements/03-system/traceability.yaml"
INCOMPAT = "docs/02-design/08-migration/incompatibilities.yaml"   # 非互換の一覧（DOC-D05）の原本
CLASSES = ("踏襲", "変更", "非互換による変更", "廃止", "新規")
NEED_REQ = ("踏襲", "変更")          # 新しい要件が要る区分
UNDECIDED = "未決"                   # 区分が空の行の呼び名
REF_KEYS = ("req", "spec", "assets", "incompat", "decided")   # 原本の ID を指す項目

s = legacy.s


def refs(row: dict, key: str) -> list[str]:
    """ID を指す項目の値の並び（1 つだけの書き方も受ける）。"""
    v = row.get(key)
    return [s(x) for x in (v if isinstance(v, list) else [v]) if s(x)]


def has_rows(trace: dict) -> bool:
    return bool(legacy.rows(trace) or legacy.rows(trace, "new"))


def function_pairs(spec: dict) -> list[tuple[str, str]]:
    """現行仕様書の業務ルールの (業務, 機能) の組。順は初めて出た順。"""
    return list(dict.fromkeys((s(x.get("business")), s(x.get("function"))) for x in legacy.rows(spec) if s(x.get("function"))))


def missing_pairs(spec: dict, trace: dict) -> list[tuple[str, str]]:
    """対応の行が無い (業務, 機能)。"""
    have = {(s(x.get("business")), s(x.get("function"))) for x in legacy.rows(trace)}
    return [p for p in function_pairs(spec) if p not in have]


def lacking(row: dict) -> list[str]:
    """対応の行に足りないもの（区分・要件）。"""
    kind = s(row.get("class"))
    if kind not in CLASSES:   # 空か、決まった語でない値は未決（案件の lists.yaml に tm_class が無くても見落とさない）
        return ["区分"]
    return ["要件"] if kind in NEED_REQ and not refs(row, "req") else []


def _label(row: dict, where: str, n: int) -> str:
    return s(row.get("id")) or f"{where} の {n} 行目"


def check(repo, rep) -> None:
    """spec_check の MG1。"""
    trace = legacy.load(repo.root, TRACE)
    if not has_rows(trace):
        return
    items, new = legacy.rows(trace), legacy.rows(trace, "new")
    for biz, fn in missing_pairs(legacy.load(repo.root, legacy.SPEC), trace):
        rep.warn("MG1", TRACE, f"現行仕様書の機能「{biz or '—'}・{fn}」に対応の行（items の business と function）が無い")
    undecided = [_label(x, "items", n) for n, x in enumerate(items, 1) if "区分" in lacking(x)]
    if undecided:
        rep.warn("MG1.区分", TRACE, f"区分が未決の行が {len(undecided)} 件ある（要件定義の残り）: {'・'.join(undecided)}")
    for n, x in enumerate(items, 1):
        label, kind = _label(x, "items", n), s(x.get("class"))
        if "要件" in lacking(x):
            rep.warn("MG1.要件", TRACE, f"{label}（{s(x.get('function'))}）は区分が{kind}なのに、新しい要件（req）が無い")
        if kind == "廃止":
            miss = [name for key, name in (("reason", "理由（reason）"), ("decided", "決定の記録（decided）")) if not refs(x, key)]
            if miss:
                rep.warn("MG1.廃止", TRACE, f"{label}（{s(x.get('function'))}）は廃止なのに、{'と'.join(miss)}が無い")
    keys = REF_KEYS
    if not (repo.root / INCOMPAT).is_file():   # ID を定義する原本がまだ無いので、直しようのないエラーを出さない
        keys = tuple(k for k in REF_KEYS if k != "incompat")
        if any(refs(x, "incompat") for x in items):
            rep.add("info", "MG1", TRACE, f"非互換の一覧（DOC-D05）の原本 {INCOMPAT} が無いので、incompat の ID は見ない")
    for where, rows in (("items", items), ("new", new)):
        for n, x in enumerate(rows, 1):
            for key in keys:
                for i in refs(x, key):
                    if i in repo.deleted:
                        to = repo.deleted[i]
                        rep.warn("Y4", TRACE, f"{_label(x, where, n)} の {key} が、削除にした {i} を指している"
                                              + (f"（置き換え先は {to}。指す先を直すか、外す）" if to else "（指す先を直すか、外す）"))
                    elif i not in repo.ids:
                        rep.err("MG1", TRACE, f"{_label(x, where, n)}: {key} の {i} が原本に無い")
