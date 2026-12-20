#!/usr/bin/env python3
"""名前の決まり（オーナー指摘 102。2026-12-20）: 業務・業務の区分・機能・画面・帳票・バッチ・外部 IF の名前は、
業務で使う用語の複合名詞（受注受付・受注確認・出荷指示・在庫引当・請求締め）で付ける。
文（「注文を受ける」「〜を登録する」）や「〜の〜」の言い換え（「受注の受け付け」）にしない。説明の文は今の平易な書き方のまま。

spec_check の T4（警告）がこのモジュールを使う。誤検出を少なくするため、次のどれかに当たる名前だけを示す:
  - 文になっている: 「を」を含む・「する」「します」「した」「できる」で終わる
  - 「A の B」で B が動作の名詞（受け付け・確かめ・指示・登録・引き当て・締め…）で A が 1 語（漢字・カタカナ・英数だけ）
    → 「A + B の複合名詞」を案に出す
  - 「A の B」で A も B も 1 語（名詞どうし。合わせて 10 字まで）→ 「AB」を案に出す（出荷の実績 → 出荷実績）
  - 「の」を除いた名前（か「A の B」の「AB」）が用語集の用語にある
用語集の用語（term）も同じ決まりで見る（名前に使う用語は用語集にあること）。
末尾の括弧書き（「（見本）」「（2 回目）」）は外して見て、案の後ろに戻す。

  python tools/naming.py 受注の受け付け 出荷の指示     # 案を出す（確かめ用）
"""
from __future__ import annotations

import re
import sys

# 動作の名詞 → 複合名詞での書き方（送り仮名を落とす。業務の用語として定着している形）
VERBAL = {
    "受け付け": "受付", "受付け": "受付", "受付": "受付",
    "確かめ": "確認", "確認": "確認",
    "指示": "指示", "登録": "登録", "入力": "入力", "照会": "照会", "承認": "承認", "発行": "発行", "出力": "出力",
    "引き当て": "引当", "引当て": "引当", "引当": "引当",
    "締め": "締め",
    "取り込み": "取込", "取込み": "取込", "取込": "取込",
    "取り消し": "取消", "取消し": "取消", "取消": "取消",
    "払い出し": "払出", "払出し": "払出", "払出": "払出",
    "振り分け": "振分", "振分け": "振分", "振分": "振分",
    "割り当て": "割当", "割当て": "割当", "割当": "割当",
    "消し込み": "消込", "消込み": "消込", "消込": "消込",
    "受け入れ": "受入", "受入れ": "受入", "受入": "受入",
    "問い合わせ": "問合せ", "問合せ": "問合せ",
    "計上": "計上", "更新": "更新", "管理": "管理", "集計": "集計", "作成": "作成", "送信": "送信", "受信": "受信",
    "検索": "検索", "変更": "変更", "削除": "削除", "保守": "保守", "連携": "連携", "確定": "確定", "一覧": "一覧",
    "予約": "予約", "手配": "手配", "返品": "返品", "棚卸": "棚卸", "棚卸し": "棚卸", "見積": "見積", "見積り": "見積",
}
SENTENCE_END = ("する", "します", "した", "できる", "させる", "される")
TAIL_RE = re.compile(r"\s*[（(][^（）()]*[）)]\s*$")
WORD_RE = re.compile(r"^[一-龥々ァ-ヶーA-Za-zＡ-Ｚａ-ｚ0-9]{1,10}$")   # 1 語（漢字・カタカナ・英数だけ。「止まった受注」「営業事務による受注」のような句は見ない）


def split_tail(name: str) -> tuple[str, str]:
    """末尾の括弧書きを外す（「受注の登録（見本）」→ 「受注の登録」「（見本）」）。"""
    m = TAIL_RE.search(name)
    return (name[: m.start()], name[m.start():].strip()) if m else (name, "")


def advise(name, terms: set[str] | frozenset[str] = frozenset()) -> tuple[str, str] | None:
    """名前が決まりに合わなければ (理由, 案) を返す。案が出せないときは案を空にする。合えば None。"""
    if not isinstance(name, str) or not name.strip():
        return None
    core, tail = split_tail(name.strip())
    core = core.strip()
    if not core:
        return None
    if "を" in core or core.endswith(SENTENCE_END):
        return "文（「〜を〜」「〜する」）になっている", ""
    if "の" not in core:
        return None
    flat = core.replace(" の ", "の").replace(" ", "")
    joined = flat.replace("の", "")
    if joined in terms:
        return "用語集の用語を「の」で言い換えている", joined + tail
    parts = flat.split("の")
    for i in range(len(parts) - 1):
        a, b = parts[i], parts[i + 1]
        if a + b in terms:
            return "用語集の用語を「の」で言い換えている", "の".join(parts[:i] + [a + b] + parts[i + 2:]) + tail
    if len(parts) == 2:
        a, b = parts
        if b in VERBAL and WORD_RE.match(a):
            return "「〜の〜」の言い換え", a + VERBAL[b] + tail
        if WORD_RE.match(a) and WORD_RE.match(b) and len(a + b) <= 10:   # 名詞どうし（出荷の実績・契約の単価）
            return "「〜の〜」の言い換え", a + b + tail
    return None


REQ_TARGETS = {   # 要件の原本: ファイル → [(行の並びの項目, 人が読む種類)]
    "business-requirements.yaml": [("processes", "業務")],
    "functional-requirements.yaml": [("items", "機能"), ("screens", "画面")],
}
DESIGN_TARGETS = {
    "functions.yaml": "機能", "screens.yaml": "画面", "batches.yaml": "バッチ", "reports.yaml": "帳票", "interfaces.yaml": "外部 IF",
}
KIND_OF_FN = {"帳票": "帳票", "外部IF": "外部 IF", "外部 IF": "外部 IF", "データ": "データ"}


def _rows(doc, key: str) -> list[dict]:
    rows = doc.get(key) if isinstance(doc, dict) else None
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def named(repo) -> list[tuple[str, str, str, str]]:
    """名前の決まりを当てる行: (ファイル, 種類, 何の名前か〈ID〉, 名前)。業務の区分（phases）と画面の短い名前（label）も見る。"""
    out = []
    for fname, targets in REQ_TARGETS.items():
        doc = repo.r(fname)
        for key, kind in targets:
            for r in _rows(doc, key):
                k = KIND_OF_FN.get(str(r.get("kind") or ""), kind) if key == "items" else kind
                out.append((repo.rp(fname), k, str(r.get("id") or ""), r.get("name")))
                if key == "screens" and r.get("label") and r.get("label") != r.get("name"):
                    out.append((repo.rp(fname), "画面の短い名前", str(r.get("id") or ""), r.get("label")))
                if key == "processes":
                    for ph in _rows(r, "phases"):
                        out.append((repo.rp(fname), "業務の区分", f"{r.get('id')} の {ph.get('id') or ''}".strip(), ph.get("name")))
    for t in _rows(repo.r("glossary.yaml"), "items"):   # 名前に使う用語そのもの
        out.append((repo.rp("glossary.yaml"), "用語", str(t.get("id") or ""), t.get("term")))
    for fname, kind in DESIGN_TARGETS.items():
        for r in _rows(repo.d(fname), "items"):
            out.append((repo.dp(fname), kind, str(r.get("id") or ""), r.get("name")))
    return out


def glossary_terms(repo) -> set[str]:
    return {str(t.get("term")).strip() for t in _rows(repo.r("glossary.yaml"), "items") if t.get("term")}


def check(repo, rep) -> None:
    """spec_check の T4（警告）。同じ ID の同じ名前は 1 回だけ示す（要件と設計で同じ機能の名前を持つため）。"""
    terms = glossary_terms(repo)
    seen: set[tuple[str, str]] = set()
    for where, kind, rid, name in named(repo):
        r = advise(name, terms)
        if r is None or (rid, name) in seen:
            continue
        seen.add((rid, name))
        why, idea = r
        who = f"{kind}「{name}」" + (f"（{rid}）" if rid else "")
        if idea:
            core = split_tail(idea)[0]
            note = "用語集にある" if core in terms else f"用語集に「{core}」が無い。業務の用語なら足す"
            rep.warn("T4", where, f"{who}: {why}。業務用語の複合名詞「{idea}」にする（{note}）")
        else:
            rep.warn("T4", where, f"{who}: {why}。名前は業務用語の複合名詞（「受注受付」の形）にし、文は説明の欄に書く")


def main(argv: list[str]) -> int:
    for n in argv:
        r = advise(n)
        print(f"{n}: " + ("合う" if r is None else f"{r[0]}" + (f" → {r[1]}" if r[1] else "")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
