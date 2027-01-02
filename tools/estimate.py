#!/usr/bin/env python3
"""estimate — 見積の単金・作業日数・規模を設定し、規模 × 単位あたりの日数 × 単金 で費用を算出する。

原本は docs/01-requirements/04-plan/estimate.yaml。足す節（形は req-docs の schemas.md「見積の算出」）:
  scope_basis  見積の前提。何画面・何機能分の見積か（画面一覧・機能要件から数える。手で上書きも可）と、承認後に増えたときの扱いの文
  rates        単金。役割ごとの単価（既定は 1 人月の単価）と、1 人月 = 何人日か
  work_days    作業日数の標準。作業の種類ごとに、規模の単位あたりの日数を WBS の L5（作成・内部レビュー・…）に分けて持つ
  calculated   算出の結果（calc --write が書く。手で直さない）。次の diff の「前回」になる
人が書く節（社内用の見積内訳 DOC-P90 にだけ出る）: method.internal_notes（社内だけの前提）・gap_reasons（計画値と算出の差の理由）・
  reserves（予備費・リスクの積み）。単金は開発側の内部の管理なので、PJ 計画書（客先向け）には customer_parts の金額のサマリと
  前提だけを出す（人日・単金・作業日数は出さない。オーナー指摘 2026-12-20・決定 96）。spec_check K5 が客先向けの文書の単金を探す

使い方:
  python tools/estimate.py init                          # 無い節を既定値（templates/estimate/defaults.yaml。架空の目安）で足す
  python tools/estimate.py rates                         # 単金の一覧
  python tools/estimate.py rates set SE 1300000          # 役割 SE の単金を設定（無ければ足す）
  python tools/estimate.py rates --unit 人月 --days-per-month 20
  python tools/estimate.py days                          # 作業日数の一覧
  python tools/estimate.py days set 基本設計-画面 --step 作成=3 --step 客先レビュー=0.5
  python tools/estimate.py days set 運用保守 --phase 運用保守 --size 式 --days 120 --role SE
  python tools/estimate.py sizes                         # 見積の前提の規模（持っている数と、原本から数えた数）
  python tools/estimate.py sizes --update                # 原本から数え直して前提に書く
  python tools/estimate.py sizes set 移行データ 9 --reason "移すデータ 9 種（3.8）"
  python tools/estimate.py calc                          # 算出（内訳の表と、人ごとの工数・金額を出す）
  python tools/estimate.py calc --write                  # 算出して結果を原本の calculated に書く
  python tools/estimate.py diff                          # 前回の算出（calculated）・いまの工数の積み上げ（items）との差
共通: --root 案件のリポジトリ（既定はこのファイルの 2 つ上）・--json
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import pathlib
import re
import sys
from fractions import Fraction

import money
import source_yaml as yaml

import lead_authority as LA

REQ_DIR = "docs/01-requirements"
DEFAULT_EST = f"{REQ_DIR}/04-plan/estimate.yaml"
DEFAULTS = "templates/estimate/defaults.yaml"
STEPS = ["作成", "内部レビュー", "内部指摘の修正", "客先レビュー", "客先指摘の修正"]   # WBS の L5 と同じ名前・同じ並び
FIXED = "式"                     # 規模に依らない作業の単位
SECTIONS = ("scope_basis", "calculated", "rates", "work_days")   # 原本に足す順（meta の直後）
# 規模の単位 → 原本から数える方法（functional-requirements.yaml）
COUNTERS = {
    "画面": ("screens", None, "画面一覧"),
    "機能": ("items", "機能", "機能要件（種類が機能）"),
    "帳票": ("items", "帳票", "機能要件（種類が帳票）"),
    "外部IF": ("items", "外部IF", "機能要件（種類が外部IF）"),
    "データ": ("items", "データ", "機能要件（種類がデータ）"),
}
CHANGE_NOTE = ("要件の承認の後に増える画面・機能は、会議体で認識を合わせたうえで変更管理台帳で管理する。"
               "前提の数を超える分は、追加の費用になる場合がある")


# ---------------------------------------------------------------- 読み書き
def find(root: pathlib.Path, name: str) -> pathlib.Path | None:
    base = root / REQ_DIR
    hits = sorted(base.rglob(name)) if base.exists() else []
    return hits[0] if hits else None


def est_path(root: pathlib.Path) -> pathlib.Path:
    return find(root, "estimate.yaml") or root / DEFAULT_EST


def load(path: pathlib.Path | None) -> dict:
    if path is None or not path.exists():
        return {}
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    return d if isinstance(d, dict) else {}


def _flow(v) -> str:
    s = yaml.safe_dump(v, allow_unicode=True, default_flow_style=True, sort_keys=False, width=10**6).strip()
    return s[:-4].strip() if s.endswith("\n...") else s.removesuffix("...").strip()


def emit(key: str, val, indent: int = 0, note: str = "") -> list[str]:
    """節を YAML の行にする。dict は段で、dict の並びは 1 行 1 件の {…} で、その他は 1 行で書く（人が読み直しやすい形）。"""
    pad = " " * indent
    head = f"{pad}{key}:" + (f"   # {note}" if note else "")
    if isinstance(val, dict):
        out = [head]
        for k, v in val.items():
            out += emit(str(k), v, indent + 2)
        return out
    if isinstance(val, list) and val and all(isinstance(x, dict) for x in val):
        return [head] + [f"{pad}  - {_flow(x)}" for x in val]
    return [f"{pad}{key}: {_flow(val)}" + (f"   # {note}" if note else "")]


TOP_RE = re.compile(r"^([A-Za-z_][\w-]*):")
NOTES = {
    "scope_basis": "見積の前提（何画面・何機能分の見積か）。count は estimate.py sizes --update が数える。手で決めるときは override と reason",
    "calculated": "estimate.py calc --write が書く。手で直さない",
    "rates": "単金（役割ごとの単価・円・税抜）。estimate.py rates set で直す",
    "work_days": "作業日数の標準（規模の単位あたり・人日）。estimate.py days set で直す",
}


def write_sections(path: pathlib.Path, sections: dict[str, object]) -> None:
    """原本の他の節（コメントを含む）を崩さず、指定した節だけを書き換える。無い節は meta の直後に足す。"""
    text = path.read_text(encoding="utf-8") if path.exists() else "meta: {title: 見積もり, renders_to: [{doc: DOC-P01, part: \"3\"}]}\n"
    lines = text.splitlines()
    for key in SECTIONS:
        if key not in sections:
            continue
        block = emit(key, sections[key], note=NOTES.get(key, ""))
        tops = [i for i, ln in enumerate(lines) if TOP_RE.match(ln)]
        at = next((i for i in tops if TOP_RE.match(lines[i]).group(1) == key), None)
        if at is not None:
            nxt = next((i for i in tops if i > at), len(lines))
            while nxt - 1 > at and (not lines[nxt - 1].strip() or lines[nxt - 1].startswith("#")):
                nxt -= 1   # 次の節の前のコメント・空行は次の節のもの
            lines[at:nxt] = block
            continue
        # 無い節: meta の直後（meta が無ければ先頭）。SECTIONS の順を保つため、先に足した節の後ろに置く
        prev = [k for k in SECTIONS[:SECTIONS.index(key)]] + ["meta"]
        idx = [i for i in tops if TOP_RE.match(lines[i]).group(1) in prev]
        if idx:
            last = max(idx)
            nxt = next((i for i in tops if i > last), len(lines))
            while nxt - 1 > last and (not lines[nxt - 1].strip() or lines[nxt - 1].startswith("#")):
                nxt -= 1
        else:
            nxt = next((i for i, ln in enumerate(lines) if ln.strip() and not ln.startswith("#")), len(lines))
        lines[nxt:nxt] = [""] + block if nxt > 0 and lines[nxt - 1].strip() else block + [""]
    new = "\n".join(lines).rstrip("\n") + "\n"
    yaml.safe_load(new)   # 壊していないことを、書く前に確かめる
    yaml.check_keys(text, new, path.name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(new, encoding="utf-8")


def defaults(root: pathlib.Path) -> dict:
    for base in (root, pathlib.Path(__file__).resolve().parent.parent):
        p = base / DEFAULTS
        if p.exists():
            return load(p)
    return {}


# ---------------------------------------------------------------- 規模
def count_sizes(fr: dict) -> dict[str, tuple[int, str]]:
    """原本（機能要件・画面一覧）から数えた規模。{単位: (数, 数えた元)}。"""
    out: dict[str, tuple[int, str]] = {}
    if not isinstance(fr, dict):
        return out
    for unit, (key, kind, src) in COUNTERS.items():
        rows = [r for r in (fr.get(key) or []) if isinstance(r, dict) and str(r.get("status") or "").strip() != "削除"] \
            if isinstance(fr.get(key), list) else []   # 消した行（ID を使い回さないため残す行）は数えない
        if not rows and key == "screens":
            continue
        n = len(rows) if kind is None else sum(1 for r in rows if str(r.get("kind") or "").strip() == kind)
        out[unit] = (n, src)
    return out


def num(v) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def size_rows(est: dict) -> list[dict]:
    sb = est.get("scope_basis") if isinstance(est.get("scope_basis"), dict) else {}
    return [r for r in (sb.get("sizes") or []) if isinstance(r, dict)]


def size_of(est: dict) -> dict[str, float]:
    """前提の規模（上書きがあれば上書き）。"""
    out = {}
    for r in size_rows(est):
        v = num(r.get("override")) if r.get("override") is not None else num(r.get("count"))
        if v is not None:
            out[str(r.get("unit"))] = v
    return out


# ---------------------------------------------------------------- 算出
def rate_per_day(est: dict) -> dict[str, float]:
    rt = est.get("rates") if isinstance(est.get("rates"), dict) else {}
    unit = str(rt.get("unit") or "人月")
    dpm = num(rt.get("days_per_month")) or 20.0
    out = {}
    for r in rt.get("roles") or []:
        if isinstance(r, dict) and num(r.get("rate")) is not None:
            out[str(r.get("role"))] = num(r["rate"]) / dpm if unit == "人月" else num(r["rate"])
    return out


def role_share(t: dict) -> dict[str, float]:
    rs = t.get("roles")
    if isinstance(rs, dict) and rs:
        tot = sum(num(v) or 0 for v in rs.values()) or 1.0
        return {str(k): (num(v) or 0) / tot for k, v in rs.items()}
    if t.get("role"):
        return {str(t["role"]): 1.0}
    return {}


def per_unit(t: dict) -> tuple[float | None, dict[str, float]]:
    """1 単位あたりの日数と、L6 ごとの内訳。"""
    pu = t.get("per_unit")
    if isinstance(pu, dict):
        steps = {str(k): num(v) or 0.0 for k, v in pu.items()}
        return sum(steps.values()), steps
    if num(pu) is not None:
        return num(pu), {}
    if num(t.get("days")) is not None:
        return num(t.get("days")), {}
    return None, {}


def types_of(est: dict) -> list[dict]:
    wd = est.get("work_days") if isinstance(est.get("work_days"), dict) else {}
    return [t for t in (wd.get("types") or []) if isinstance(t, dict)]


def calc(est: dict) -> dict:
    """規模 × 単位あたりの日数 × 単金。管理の作業（ratio）は他の作業の日数の合計に掛ける。"""
    sizes = size_of(est)
    rpd = rate_per_day(est)
    rows, problems = [], []
    for t in types_of(est):
        if num(t.get("ratio")) is not None:
            continue
        key = str(t.get("key") or "?")
        unit_days, steps = per_unit(t)
        size = str(t.get("size") or FIXED)
        qty = 1.0 if size == FIXED else sizes.get(size)
        if unit_days is None:
            problems.append(f"{key}: 作業日数が無い")
        if qty is None:
            problems.append(f"{key}: 規模の単位「{size}」が見積の前提に無い")
        days = (unit_days or 0.0) * (qty or 0.0)
        rows.append({"key": key, "phase": str(t.get("phase") or ""), "size": size, "qty": qty, "unit_days": unit_days,
                     "steps": {s: v * (qty or 0.0) for s, v in steps.items()}, "days": days, "share": role_share(t),
                     "wbs": t.get("wbs") or []})
    base_days = sum(r["days"] for r in rows)
    for t in types_of(est):
        if num(t.get("ratio")) is None:
            continue
        of = set(t.get("of") or [])
        src = sum(r["days"] for r in rows if not of or r["phase"] in of)
        rows.append({"key": str(t.get("key") or "?"), "phase": str(t.get("phase") or ""), "size": "比率",
                     "qty": num(t["ratio"]), "unit_days": src, "steps": {}, "days": num(t["ratio"]) * src,
                     "share": role_share(t), "wbs": t.get("wbs") or []})
    by_role: dict[str, float] = {}
    role_amounts: dict[str, int] = {}
    for r in rows:
        if not r["share"]:
            problems.append(f"{r['key']}: 役割が無い（単金を当てられない）")
        for role, sh in r["share"].items():
            by_role[role] = by_role.get(role, 0.0) + r["days"] * sh
            if role not in rpd:
                problems.append(f"{r['key']}: 役割「{role}」の単金が無い")
        cells = paid(r["days"], r["share"], rpd)   # 千円で切り上げた役割ごとの金額
        for role, a in cells.items():
            role_amounts[role] = role_amounts.get(role, 0) + a
        r["amount"] = sum(cells.values())
    by_phase: dict[str, dict] = {}
    for r in rows:
        p = by_phase.setdefault(r["phase"] or "（フェーズ無し）", {"days": 0.0, "amount": 0})
        p["days"] += r["days"]
        p["amount"] += r["amount"]
    by_step: dict[str, float] = {}
    for r in rows:
        for s, v in r["steps"].items():
            by_step[s] = by_step.get(s, 0.0) + v
    days = sum(r["days"] for r in rows)
    amount = sum(r["amount"] for r in rows)
    rt = est.get("rates") if isinstance(est.get("rates"), dict) else {}
    dpm = num(rt.get("days_per_month")) or 20.0
    return {"rows": rows, "days": days, "amount": amount, "base_days": base_days, "by_phase": by_phase, "days_per_month": dpm,
            "by_role": {k: {"days": v, "months": v / dpm, "amount": role_amounts.get(k, 0) if k in rpd else None} for k, v in by_role.items()},
            "by_step": by_step, "problems": sorted(set(problems)), "sizes": sizes}


def snapshot(res: dict, on: str) -> dict:
    """原本の calculated に書く形（次の diff の前回）。"""
    return {"calculated_on": on, "days": round(res["days"], 1), "amount": res["amount"],
            "by_phase": [{"phase": k, "days": round(v["days"], 1), "amount": v["amount"]} for k, v in res["by_phase"].items()],
            "by_type": [{"key": r["key"], "days": round(r["days"], 1), "amount": r["amount"]} for r in res["rows"]],
            "sizes": [{"unit": k, "count": v} for k, v in res["sizes"].items()]}


def current_total(est: dict) -> dict:
    """いまの見積（工数の積み上げ items × 1 人日の単価）。金額は PJ 計画書の開発の金額と同じ（工程ごとに切り上げた和）。"""
    days = sum(num(i.get("effort_days")) or 0 for i in est.get("items") or [] if isinstance(i, dict))
    return {"days": days, "amount": sum(r["amount"] for r in plan_by_phase(est)) if day_rate(est) else None}


# ---------------------------------------------------------------- 表示
def d1(v) -> str:
    if v is None:
        return "—"
    s = f"{v:,.1f}"
    return s[:-2] if s.endswith(".0") else s


def yen(v) -> str:
    return "—" if v is None else f"{int(round(v)):,} 円"


# ---------------------------------------------------------------- 費用の金額は千円で書く（553）
# 千円未満は切り捨て、消費税と税込の正確な円は注に残す。文・題・図は「9,808（千円）」、表は列名か右上に千円を 1 回書き升は数だけ。
# 単価・単金と、客先の業務の金額は円のまま。計算（千円の切り上げ。ceil_yen）は変えない。丸めるのは表示だけ。
MISMATCH_NOTE = "千円未満を切り捨てたので、合計が内訳の和と合わない所がある"
CUT_NOTE = "千円未満は切り捨て。"


def thousand(v) -> int:
    """円の額を千円の数にする（千円未満は切り捨て。0 の側に寄せる）。"""
    n = round(float(v))
    return n // 1000 if n >= 0 else -(-n // 1000)


def sen(v) -> str:
    """千円の数の字（表の升。単位は列名か右上に書く）。"""
    return "—" if v is None else f"{thousand(v):,}"


def sen_yen(v, tail: str = "") -> str:
    """文・題・図の金額。「9,808（千円）」か「9,808（千円・税抜）」。"""
    return "—" if v is None else f"{sen(v)}（千円{'・' + tail if tail else ''}）"


def cut(v) -> bool:
    """千円にすると、字に出なくなる端があるか。"""
    return v is not None and round(float(v)) % 1000 != 0


def tax_note(tax, gross) -> str | None:
    """消費税か税込の合計が千円で割り切れないとき、正確な円を残す注。"""
    if not (cut(tax) or cut(gross)):
        return None
    return f"{CUT_NOTE}税込の正確な額は {round(gross):,} 円（消費税 {round(tax):,} 円）"


def exact_note(items: list[tuple[str, object]]) -> str | None:
    """(名前, 円の額) のうち、千円で割り切れないものの正確な円を残す注。"""
    lost = [f"{name} {round(float(v)):,} 円" for name, v in items if cut(v)]
    return f"{CUT_NOTE}正確な額は " + "・".join(lost) if lost else None


def sum_note(groups: list[tuple[list, object]]) -> str | None:
    """[(内訳の円の額, 合計の円の額)] のどれかで、千円にした内訳の和が千円にした合計と合わないときの注。升の数は動かさない。"""
    off = any(sum(thousand(p) for p in parts if p is not None) != thousand(total) for parts, total in groups if total is not None)
    return MISMATCH_NOTE if off else None


# 原本の自由な文の費用（インフラ設計の月額）の読み方。全部を読めた値だけを千円の数にする（読み違えると 1,000 倍や 10 倍の字になる）。
_NUM = r"\d+(?:[,，]\d{3})*(?:[.．]\d+)?"
_TERM = _NUM + r" ?(?:億|千万|百万|万|千)?"
_AMT = rf"{_TERM}(?: ?{_TERM})*"                       # 「1 億 2,000 万」「1 万 5 千」は 1 つの額
_RANGE = r" ?[〜～~\-–—―－] ?"
_MONEY = re.compile(rf"(?:[¥￥] ?(?P<a1>{_AMT})(?:(?P<s1>{_RANGE})(?:[¥￥] ?)?(?P<b1>{_AMT}))?(?: ?円)?"
                    rf"|(?P<a2>{_AMT})(?:(?P<s2>{_RANGE})(?P<b2>{_AMT}))? ?円(?![滑安高台]))")
_SCALE = {"億": 10 ** 8, "千万": 10 ** 7, "百万": 10 ** 6, "万": 10 ** 4, "千": 10 ** 3, "": 1}
_WIDE = str.maketrans("０１２３４５６７８９．", "0123456789.", ",，")
_COUNTED = r"台|人|件|回|か月|ヶ月|カ月|ケ月|箇月|年|月|日|週|時|分|秒|%|％|本|個|枚|社|拠点|環境|ノード|段|割|倍|名|ゾーン|世代|つ|面|系|層|式|席|[A-Za-z]"


def _amount(text: str) -> tuple[Fraction, list[int]] | None:
    """1 つの額の円の値と、付いている単位の大きさの並び。単位の並びが大きい順でなければ読めない。"""
    terms = re.findall(rf"({_NUM}) ?(億|千万|百万|万|千)?", text)
    units = [_SCALE[u] for _, u in terms]
    if any(a <= b for a, b in zip(units, units[1:])):
        return None
    return sum(Fraction(n.translate(_WIDE)) * k for (n, _), k in zip(terms, units)), units


def _range(low: str, high: str | None) -> list[Fraction] | None:
    """額か、範囲の 2 つの額（円）。「3〜5 万円」の 3 は後ろの単位を借りる。大小が合わなければ読めない。"""
    a = _amount(low)
    if a is None or high is None:
        return None if a is None else [a[0]]
    b = _amount(high)
    if b is None:
        return None
    value = a[0]
    if a[1] == [1] and b[1][0] > 1:
        if value > Fraction(re.match(_NUM, high)[0].translate(_WIDE)):
            return None
        value *= b[1][0]
    return [value, b[0]] if value <= b[0] else None


def _sen_num(yen_: Fraction) -> str:
    v = yen_ / 1000
    return f"{int(v):,}" if v >= 1 or not v else f"{float(v):g}"   # 1 千円に満たない額は小数で書く（0 にしない）


def _left_over(rest: str) -> bool:
    """額として読めた所を除いた文に、金額らしい字が残っているか。台数などの数え方が付く数は金額にしない。"""
    if re.search(r"[¥￥$＄]|ドル|USD|JPY|EUR|ユーロ|[\d数十百千万億何幾] ?円(?![滑安高])|[\d数十百何幾] ?[万億](?![一全人件回名台社本個])", rest):
        return True
    for m in re.finditer(_NUM, rest):
        before, after = rest[:m.start()], rest[m.end():].lstrip(" ")
        if not (re.search(r"(?:[A-Za-z][-.]?|第 ?)$", before) or re.match(_COUNTED, after) or re.match(r"[万億][一全人件回名台社本個]", after)):
            return True
    return False


def read_monthly(value) -> tuple[str, list[int]] | None:
    """原本の月額の値を (千円の列の字, 千円未満を切った円の額) にする。読み切れなければ None。空は「—」。"""
    if value is None or str(value).strip() == "":
        return "—", []
    text = str(value)
    found: list[Fraction] = []
    bad = []

    def put(m) -> str:
        got = _range(m["a1"] or m["a2"], m["b1"] or m["b2"])
        if got is None:
            bad.append(m[0])
            return m[0]
        found.extend(got)
        out = (m["s1"] or m["s2"] or "").join(_sen_num(v) for v in got)
        after = m.string[m.end():m.end() + 1]
        return out + (" " if re.match(r"[ぁ-んァ-ヶ一-龠A-Za-z]", after) else "")
    if re.fullmatch(rf"\s*{_NUM}\s*", text):   # 数だけの値は円
        yen_ = Fraction(text.strip().translate(_WIDE))
        found.append(yen_)
        shown = _sen_num(yen_)
    else:
        shown = _MONEY.sub(put, text)
        undecided = re.match(r"\s*(TBD|未定|未確定)", text)   # 決まっていないと書いた文は、金額の値ではない（中の説明はそのまま）
        if bad or (not undecided and _left_over(_MONEY.sub("\x00", text))):
            return None
    return shown, [int(v) for v in found if v >= 1000 and v % 1000]


def as_written(value) -> str:
    """千円の列にできない表の字。原文のまま出し、数だけの値には単位を付ける。"""
    if value is None or str(value).strip() == "":
        return "—"
    text = str(value).strip()
    return f"{text} 円" if re.fullmatch(_NUM, text) and not text.translate(_WIDE).count(".") > 1 else text


def monthly_column(values: list, names: list) -> tuple[bool, list[str], str | None]:
    """月額の列: (千円の列にできるか, 升の字, 正確な円の注)。1 つでも読み切れない値があれば、列の全部を原文のままにする
    （1 つの列に 2 つの単位を混ぜない）。"""
    got = [read_monthly(v) for v in values]
    if any(g is None for g in got):
        return False, [as_written(f"{v:,}" if isinstance(v, (int, float)) else v) for v in values], None
    return True, [g[0] for g in got], exact_note([(str(n), v) for n, g in zip(names, got) for v in g[1]])


def sen_text(text) -> str:
    """原本の費用の文 1 つを、千円の数にする（「約 18 万円」→「約 180」）。読み切れないものは原文のまま。"""
    got = read_monthly(text)
    return got[0] if got else as_written(text)


def monthly_note(rows: list) -> str | None:
    """費用の一覧の月額の列の、千円未満を切った正確な円の注。"""
    hit = [c for c in rows or [] if isinstance(c, dict) and "monthly" in c]
    return monthly_column([c["monthly"] for c in hit], [c.get("item") or c.get("id") or "" for c in hit])[2] if hit else None


def yen_value(v, usd: bool = False):
    """見積の amount・unit_price の値。数のほか、文で書いた 1 つの額（"180000"・"¥180,000"・"18 万円"）も数にする。
    ドルの行は数だけの文だけを読む。「約」や幅のある文・空・TBD は None（合計に入れない）。"""
    if num(v) is not None:
        return v
    if not isinstance(v, str):
        return None
    text = v.strip()
    plain = text.translate(_WIDE)
    if re.fullmatch(_NUM, text) and plain.count(".") <= 1:
        got = Fraction(plain)
    else:
        m = None if usd else _MONEY.fullmatch(text)
        one = _amount(m["a1"] or m["a2"]) if m and not (m["b1"] or m["b2"]) else None
        if one is None:
            return None
        got = one[0]
    return int(got) if got.denominator == 1 else float(got)


def _usd(c: dict) -> bool:
    return c.get("currency") == "USD"


def price_in_sen(rows: list) -> bool:
    """費用の表の「単価」の列を千円で書くか。数の単価があり、その全部が円で 1,000 の倍数のときだけ。
    端数かドルの単価が 1 つでもあれば、列の全部を今のままにする（1 つの列に 2 つの単位を混ぜない）。"""
    priced = [(c, yen_value(c.get("unit_price"), _usd(c))) for c in rows or [] if isinstance(c, dict)]
    priced = [(c, v) for c, v in priced if v is not None]
    return bool(priced) and all(not _usd(c) and v % 1000 == 0 for c, v in priced)


def column_unit(rows: list, key: str) -> str | None:
    """費用の表の列（key: unit_price・amount）の単位。升の全部が同じ単位なら列名に書く。行でドルと円に分かれる列と、
    千円にする列に読み切れない値がある列は None（升に単位を書く）。"""
    rows = [c for c in rows or [] if isinstance(c, dict)]
    usd = {_usd(c) for c in rows if yen_value(c.get(key), _usd(c)) is not None}
    if len(usd) > 1:
        return None
    if usd == {True}:
        return "USD"
    unit = "千円" if key == "amount" or price_in_sen(rows) else "円"
    if unit == "千円" and any(not _usd(c) and isinstance(c.get(key), str) and read_monthly(c[key]) is None for c in rows):
        return None
    return unit


def cost_cell(c: dict, key: str, unit: str | None):
    """費用の表の升。unit は列名に書いた単位（column_unit）。単位の無い列（None）だけ、升に単位を書く。"""
    v = c.get(key)
    got = yen_value(v, _usd(c))
    if unit == "千円":
        if got is not None:
            return sen(got)
        return read_monthly(v)[0] if isinstance(v, str) and not _usd(c) else v
    if got is None:
        return as_written(v) if isinstance(v, str) else v
    if unit:
        return got
    if _usd(c):
        return f"{got:,} USD"
    return sen_yen(got) if key == "amount" else f"{got:,} 円"


def costs_shown(rows: list) -> list:
    """客先向けの費用の一覧（汎用の表）。数の升の全部が同じ単位の列は、単位を列名に書いて升は数だけ（column_unit。列の名前を言い換える）。
    行でドルと円に分かれる列だけ、升に単位を書く。見積の費用の行（amount・unit_price）と、インフラ設計の月額の文（monthly）の両方を受ける。"""
    units = {k: column_unit(rows, k) for k in ("unit_price", "amount")}
    names = {"千円": "sen", "円": "yen", "USD": "usd"}
    months = [c["monthly"] for c in rows or [] if isinstance(c, dict) and "monthly" in c]
    in_sen, cells, _ = monthly_column(months, [""] * len(months))
    cells = iter(cells)

    def one(c):
        if not isinstance(c, dict):
            return c
        out = {}
        for k, v in c.items():
            if k in units:
                out[f"{k}_{names[units[k]]}" if units[k] else k] = cost_cell(c, k, units[k])
            elif k == "monthly":
                out["monthly_sen" if in_sen else "monthly"] = next(cells)
            else:
                out[k] = v
        return out
    return [one(c) for c in rows]


def assumptions_shown(val):
    """客先向けの「前提」の欄。開発費（dev_total）は単位を付けて出す（原本の数のままだと、円か千円かが分からない）。"""
    v = num(val.get("dev_total")) if isinstance(val, dict) else None
    if v is None:
        return val
    return {**val, "dev_total": sen_yen(v, "税抜") + (f"。正確な額は {round(v):,} 円" if cut(v) else "")}


def table(head: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(out)


def show_calc(res: dict) -> str:
    dpm = res["days_per_month"]
    rows = []
    for r in res["rows"]:
        qty = f"比率 {r['qty'] * 100:g}%" if r["size"] == "比率" else (FIXED if r["size"] == FIXED else f"{d1(r['qty'])} {r['size']}")
        per = f"{d1(r['unit_days'])}（合計の日数）" if r["size"] == "比率" else d1(r["unit_days"])
        roles = "・".join(f"{k} {round(v * 100)}%" if len(r["share"]) > 1 else k for k, v in r["share"].items()) or "—"
        rows.append([r["key"], r["phase"], qty, per, d1(r["days"]), mm(r["days"], dpm), roles, yen(r["amount"])])
    head = mm_head(dpm)
    out = ["## 内訳（作業の種類ごと）", table(["作業の種類", "フェーズ", "規模", "1 単位あたりの日数", "日数（人日）", head, "役割", "金額"], rows)]
    out += ["", "## フェーズごと", table(["フェーズ", "日数（人日）", head, "金額"],
                                       [[k, d1(v["days"]), mm(v["days"], dpm), yen(v["amount"])] for k, v in res["by_phase"].items()])]
    out += ["", "## 役割ごと", table(["役割", "日数（人日）", head, "金額"],
                                    [[k, d1(v["days"]), mm(v["days"], dpm), yen(v["amount"])] for k, v in res["by_role"].items()])]
    if res["by_step"]:
        out += ["", "## WBS の L6 ごと（規模で数える作業の分）", table(["L6", "日数（人日）", head],
                                                           [[s, d1(res["by_step"].get(s, 0)), mm(res["by_step"].get(s, 0), dpm)]
                                                            for s in STEPS + [s for s in res["by_step"] if s not in STEPS]])]
    out += ["", f"合計: {d1(res['days'])} 人日（換算 {mm(res['days'], dpm)} 人月）・{yen(res['amount'])}"]
    if res["problems"]:
        out += ["", "算出できなかったもの:"] + [f"- {p}" for p in res["problems"]]
    return "\n".join(out)


def show_diff(est: dict, res: dict) -> str:
    prev = est.get("calculated") if isinstance(est.get("calculated"), dict) else None
    cur = current_total(est)
    dpm = res["days_per_month"]
    h = lambda p: mm_head(dpm, p)
    out = [f"| 比べる相手 | 相手の日数 | {h('相手の')} | 相手の金額 | 算出の日数 | {h('算出の')} | 算出の金額 | 日数の差 | {h('差の')} | 金額の差 |",
           "|---" * 10 + "|"]

    def row(name, d, a):
        dd = None if d is None else res["days"] - d
        da = None if a is None else res["amount"] - a
        sign = (lambda v, f: "—" if v is None else ("+" if v > 0 else "") + f(v))
        out.append(f"| {name} | {d1(d)} | {mm(d, dpm)} | {yen(a)} | {d1(res['days'])} | {mm(res['days'], dpm)} | {yen(res['amount'])} | "
                   f"{sign(dd, d1)} | {sign(dd, lambda v: mm(v, dpm))} | {sign(da, yen)} |")
    if prev:
        row(f"前回の算出（{prev.get('calculated_on', '?')}）", num(prev.get("days")), num(prev.get("amount")))
    else:
        out.append("| 前回の算出 | （無い。calc --write で残す） | | | | | | | | |")
    row("いまの工数の積み上げ（WBS ごとの見積の合計 × 1 人日の単価）", cur["days"], cur["amount"])
    if prev:
        pp = {str(p.get("phase")): p for p in prev.get("by_phase") or [] if isinstance(p, dict)}
        out += ["", f"| フェーズ | 前回の日数 | {h('前回の')} | いまの日数 | {h('いまの')} | 日数の差 | {h('差の')} |", "|---" * 7 + "|"]
        for k in list(dict.fromkeys(list(pp) + list(res["by_phase"]))):
            a = num((pp.get(k) or {}).get("days"))
            b = res["by_phase"].get(k, {}).get("days")
            d = None if a is None or b is None else b - a
            out.append(f"| {k} | {d1(a)} | {mm(a, dpm)} | {d1(b)} | {mm(b, dpm)} | {d1(d)} | {mm(d, dpm)} |")
        ps = {str(s.get("unit")): num(s.get("count")) for s in prev.get("sizes") or [] if isinstance(s, dict)}
        moved = [f"{u}: {d1(ps.get(u))} → {d1(v)}" for u, v in res["sizes"].items() if ps.get(u) != v]
        if moved:
            out += ["", "規模の変わったもの: " + "、".join(moved)]
    return "\n".join(out)


# ---------------------------------------------------------------- 人ごとの集計（指摘 141）
# 人日は WBS の行（plan.yaml の wbs.items）と作業の effort。人ごとに全体で 1 回、0.5 人月の単位で切り上げる（契約を工程で分ける案件は
# 人 × 契約）。金額 = 切り上げた人月 × その人の人月の単価を千円の単位で切り上げる
MONTH_STEP = 0.5
AMOUNT_STEP = 1000
DEFAULT_ROLE = "SE"


def round_up(v: float, step: float) -> float:
    return math.ceil(v / step - 1e-9) * step


def ceil_yen(v: float | None) -> int | None:
    """客先に出す金額は千円の単位で切り上げる（指摘 141・backlog 338）。合計は切り上げた内訳を足し、合計をもう一度は丸めない。"""
    return None if v is None else int(round_up(v, AMOUNT_STEP))


def cost_yen(c: dict, fx: dict | None = None) -> int | None:
    """費用（costs）の 1 行の金額（円・税抜。月額なら 1 か月分）を千円で切り上げる。amount が無ければ単価 × 数量、
    USD の行は為替（fx.usd_jpy）で円にしてから切り上げる。決まらなければ None。"""
    rate = (fx or {}).get("usd_jpy") if c.get("currency") == "USD" else 1
    amt, price, qty = yen_value(c.get("amount"), _usd(c)), yen_value(c.get("unit_price"), _usd(c)), c.get("quantity")
    is_num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    if not is_num(rate) or not rate:
        return None
    if not is_num(amt):
        amt = price * qty if is_num(price) and is_num(qty) else None
    return None if amt is None else ceil_yen(amt * rate)


def days_per_month(est: dict) -> float:
    return num((est.get("rates") or {}).get("days_per_month")) or 20.0


def mm(days: float | None, dpm: float) -> str:
    """換算の人月（人日 ÷ 1 人月の日数）。小数 2 位。合計は人日の合計から換算する（行の丸めた値を足さない）。
    人ごとに 0.5 で切り上げる契約の人月（by_person）とは別の数。"""
    return "—" if days is None else f"{days / dpm:,.2f}"


def mm_head(dpm: float, prefix: str = "") -> str:
    return f"{prefix}換算人月（人日÷{d1(dpm)}）"


def paid(amt: float, share: dict, rpd: dict) -> dict[str, int]:
    """作業の種類 1 行の金額を役割ごとに千円で切り上げる（工程・役割のどちらで足しても同じ合計になる）。"""
    return {role: ceil_yen(amt * sh * rpd[role]) for role, sh in share.items() if role in rpd}


def members(est: dict) -> dict[str, dict]:
    """estimate.yaml の members: [{person, role, rate?}] → {人: 行}。"""
    return {str(m.get("person")): m for m in est.get("members") or [] if isinstance(m, dict) and m.get("person")}


def month_rates(est: dict) -> dict[str, float]:
    dpm = num((est.get("rates") or {}).get("days_per_month")) or 20.0
    return {role: v * dpm for role, v in rate_per_day(est).items()}


def assignee(lf: dict, item: dict, roles: set[str], known: set[str], others: set[str]) -> str:
    """作業の担当者（開発側の個人）。作業の person、無ければ by、どちらも開発側の個人でなければ行の person・by。
    個人 = SH の ID・members の人・役割の枠「SE1」。発注元など開発側でない人（others）は数えない（客先レビューの作業は行の担当に寄せる）。"""
    import people
    for v in (lf.get("person"), lf.get("by"), item.get("person"), item.get("by")):
        v = v[0] if isinstance(v, list) and v else v
        v = "" if v is None else str(v).strip()
        if v and v not in others and (people.SH_ID.fullmatch(v) or v in known
                                      or re.fullmatch("(" + "|".join(map(re.escape, roles)) + r")\d+", v)):
            return v
    return ""


def wbs_efforts(plan: dict) -> tuple[list[dict], int, int]:
    """WBS の行の effort（人日）→ 作業ごと [{lf, step_effort, role, phase}] と、effort の無い行の数と行の数。
    作業に effort があればそれ、残りの行の値は effort の無い作業に L6 の比で割る。"""
    import wbs_sheet as WS
    wbs = plan.get("wbs") if isinstance(plan, dict) and isinstance(plan.get("wbs"), dict) else {}
    split = {**WS.DEFAULT_SPLIT, **(wbs.get("split") or {})}
    out, missing, total_rows = [], 0, 0
    for it in wbs.get("items") or []:
        if not isinstance(it, dict):
            continue
        total_rows += 1
        leaves = WS.expand(it, wbs)
        raw = it.get("steps")
        own = [num(x.get("effort")) if isinstance(x, dict) else None for x in raw] if isinstance(raw, list) and raw else [None] * len(leaves)
        total = num(it.get("effort"))
        if total is None and not any(v is not None for v in own):
            missing += 1
            continue
        rest = max(0.0, (total or 0.0) - sum(v or 0.0 for v in own))
        w = [float(split.get(x["step"], split.get(re.sub(r"[（(].*$", "", x["step"]), 1)) or 1) if own[i] is None else 0.0
             for i, x in enumerate(leaves)]
        tot = sum(w) or 1.0
        for i, lf in enumerate(leaves):
            d = own[i] if own[i] is not None else rest * w[i] / tot
            step = raw[i] if isinstance(raw, list) and i < len(raw) and isinstance(raw[i], dict) else {}
            if d:
                out.append({"lf": lf, "item": it, "days": d, "role": str(step.get("role") or it.get("role") or ""),
                            "phase": str(it.get("phase") or "")})
    return out, missing, total_rows


SOURCES = {"wbs": "WBS の effort", "calc": "規模の算出", "rest": "規模の算出の残り", "mix": "WBS の effort＋規模の算出の残り"}
GAP_WARN = 0.3   # WBS の effort と規模の算出の人日がこの割合を超えて違えば知らせる


def contract_of(est: dict, phase: str, names: dict[str, str]) -> str:
    """契約を工程で分ける案件（contracts: [{name, phases: [番号か名前]}]）なら、工程が属する契約の名前。分けないなら空。"""
    cs = [c for c in est.get("contracts") or [] if isinstance(c, dict)]
    if not cs:
        return ""
    no = _phase_key(phase, names)
    for c in cs:
        if any(_phase_key(str(p), names) == no for p in c.get("phases") or []):
            return str(c.get("name") or "")
    return "契約の外"


def by_person(est: dict, plan: dict | None = None, others: set[str] | None = None) -> dict:
    """人ごとの工数と金額。{rows: [{person, contract, role, days, months, rate, amount, source}], days, months, amount, source,
    wbs_days, rest_days, calc: {days, amount}, coverage, warnings}。others は開発側でない人（発注元など）の ID。
    effort が一部の行にしか無いときは、契約・工程・役割ごとの「規模の算出の人日 − WBS の effort」の正の残りを未割当に足す（小さい
    見積を気づかず出さないように。工程をまたいで相殺しない）。役割の分からない担当者の effort は SE として数え、SE の残りから引く。"""
    import wbs_sheet as WS
    plan = plan if isinstance(plan, dict) else {}
    names = {no: name for no, name, _, _ in WS.phases_of(plan)}   # 大日程の番号 → 名前（label か task）
    mem, mrate = members(est), month_rates(est)
    roles = set(mrate) | {DEFAULT_ROLE}
    efforts, missing, total_rows = wbs_efforts(plan)
    res = calc(est)
    calc_days, calc_amount = sum(r["days"] for r in res["rows"]), sum(v["amount"] for v in res["by_phase"].values())
    agg: dict[tuple, float] = {}
    by_wbs: dict[tuple, float] = {}   # (契約, 工程, 役割) → 残りを出すときに引く WBS の effort
    phase_of = (lambda p: _phase_key(p, names)) if names else (lambda p: "")   # 大日程が無ければ工程を分けずに比べる
    warnings = []
    source = "wbs"
    others = others or set()
    unlisted: set[str] = set()
    unknown_days = 0.0   # 役割の分からない担当者の人日（SE として数える）
    if efforts:
        for e in efforts:
            who = assignee(e["lf"], e["item"], roles, set(mem), others)
            slot = re.fullmatch("(" + "|".join(map(re.escape, roles)) + r")(\d+)", who)
            role = e["role"] or (str(mem[who].get("role") or "") if who in mem else "") or (slot[1] if slot else "") or DEFAULT_ROLE
            contract = contract_of(est, e["phase"], names)
            if who and not slot and not e["role"] and not str((mem.get(who) or {}).get("role") or ""):   # 役割不明。SE に数える
                unlisted.add(who)
                unknown_days += e["days"]
            k = (contract, phase_of(e["phase"]), role)
            by_wbs[k] = by_wbs.get(k, 0.0) + e["days"]
            key = (who or f"未割当（{role}）", contract, role)
            agg[key] = agg.get(key, 0.0) + e["days"]
        if unlisted:
            warnings.append(f"役割の分からない担当者 {d1(unknown_days)} 人日を {DEFAULT_ROLE} として数えた（{'・'.join(sorted(unlisted))}）。"
                            "役割を estimate.yaml の members に書くと正しく割り振る")
    else:   # WBS に人日が無ければ、規模からの算出の役割ごとの人日を未割当にする（見積は必ず出る）
        source = "calc"
        for r in res["rows"]:
            for role, sh in r["share"].items():
                key = (f"未割当（{role}）", contract_of(est, r["phase"], names), role)
                agg[key] = agg.get(key, 0.0) + r["days"] * sh
        warnings.append("WBS に effort（人日）が無いので、規模からの算出の役割ごとの人日を未割当にした（担当者ごとにするには plan.yaml の wbs の行に effort と担当者を書く）")
    rest: dict[tuple, float] = {}   # (担当, 契約) → 足した規模の算出の残り
    if efforts and missing:
        by_calc: dict[tuple, float] = {}
        for r in res["rows"]:
            for role, sh in r["share"].items():
                k = (contract_of(est, r["phase"], names), phase_of(r["phase"]), role)
                by_calc[k] = by_calc.get(k, 0.0) + r["days"] * sh
        over = []
        for k in sorted(set(by_calc) | set(by_wbs)):
            contract, phase, role = k
            c, w = by_calc.get(k, 0.0), by_wbs.get(k, 0.0)
            if c - w > 1e-9:
                who = f"未割当（{role}）"
                agg[(who, contract, role)] = agg.get((who, contract, role), 0.0) + c - w
                rest[(who, contract)] = rest.get((who, contract), 0.0) + c - w
            elif w - c > 1e-9:
                over.append((f"{names.get(phase, phase)}の " if phase else "") + f"{role} {d1(w)} 人日（算出 {d1(c)}）")
        if over:
            warnings.append("WBS の effort が規模の算出より多い所（残りは 0。ほかの工程とは相殺しない）: " + "・".join(over))
    dpm = num((est.get("rates") or {}).get("days_per_month")) or 20.0
    merged: dict[tuple, dict] = {}
    for (who, contract, role), days in agg.items():
        m = merged.setdefault((who, contract), {"person": who, "contract": contract, "role": role, "days": 0.0, "by_role": {}})
        m["days"] += days
        m["by_role"][role] = m["by_role"].get(role, 0.0) + days
    rows = []
    unassigned = 0.0
    for m in merged.values():
        who = m["person"]
        role = str((mem.get(who) or {}).get("role") or max(m.pop("by_role").items(), key=lambda x: x[1])[0])
        rate = num((mem.get(who) or {}).get("rate")) or mrate.get(role)
        months = round_up(m["days"] / dpm, MONTH_STEP)
        if who.startswith("未割当"):
            unassigned += m["days"] - rest.get((who, m["contract"]), 0.0)
        if rate is None:
            warnings.append(f"{who} の役割「{role}」の単金が無く、金額に入っていない")
        rows.append({**{k: v for k, v in m.items() if k != "by_role"}, "role": role, "months": months, "rate": rate,
                     "amount": int(round_up(months * rate, AMOUNT_STEP)) if rate is not None else None})
    if efforts and unassigned > 1e-9:
        warnings.append(f"担当者の無い工数が {d1(unassigned)} 人日あり、役割ごとの未割当にまとめた")
    rows.sort(key=lambda r: (r["contract"], r["person"].startswith("未割当"), r["person"]))
    for r in rows:
        got = rest.get((r["person"], r["contract"]), 0.0)
        r["source"] = source if not got else "rest" if r["days"] - got < 1e-9 else "mix"
        r["unknown_role"] = r["person"] in unlisted
    days = sum(r["days"] for r in rows)
    rest_days = sum(rest.values())
    wbs_days = days - rest_days if source == "wbs" else 0.0
    coverage = None
    if efforts and missing:
        done = total_rows - missing
        pct = done / total_rows * 100
        coverage = (f"WBS の effort が入っている行の割合: {done} / {total_rows} 行（{'1% 未満' if pct < 1 else f'{pct:.0f}%'}）。"
                    "役割ごとに、規模の算出の人日から WBS の effort を引いた残りを未割当に足した")
    if efforts and calc_days and abs(wbs_days - calc_days) / calc_days > GAP_WARN:
        warnings.append(f"WBS の effort の合計 {d1(wbs_days)} 人日は、規模の算出 {d1(calc_days)} 人日と "
                        f"{(wbs_days - calc_days) / calc_days * 100:+.0f}% 違う（±{GAP_WARN * 100:.0f}% 超）。effort の抜けか規模を確かめる")
    return {"rows": rows, "days": days, "months": sum(r["months"] for r in rows), "amount": sum(r["amount"] or 0 for r in rows),
            "days_per_month": dpm,
            "source": "mix" if rest_days else source, "wbs_days": wbs_days, "rest_days": rest_days,
            "calc": {"days": calc_days, "amount": calc_amount}, "coverage": coverage, "warnings": warnings}


def show_by_person(res: dict, names: dict[str, str] | None = None) -> str:
    names = names or {}
    split = any(r["contract"] for r in res["rows"])
    dpm = res["days_per_month"]
    head = (["担当者"] + (["契約"] if split else [])
            + ["役割", "人日の出どころ", "日数（人日）", mm_head(dpm), "契約の人月（人ごとに 0.5 で切り上げ）", "1 人月の単価", "金額（千円で切り上げ）"])
    rows = [[f"{r['person']} {names[r['person']]}" if r["person"] in names else r["person"]] + ([r["contract"]] if split else [])
            + [f"役割不明（{r['role']} の単価）" if r["unknown_role"] else r["role"], SOURCES[r["source"]], d1(r["days"]), mm(r["days"], dpm), f"{r['months']:g}", yen(r["rate"]), yen(r["amount"])] for r in res["rows"]]
    out = ["## 人ごと（" + ("規模からの算出" if res["source"] == "calc" else "WBS の担当者") + "）", table(head, rows),
           "", f"人ごとの合計（{SOURCES[res['source']]}）: {d1(res['days'])} 人日（換算 {mm(res['days'], dpm)} 人月）・"
           f"契約の人月 {res['months']:g} 人月・{yen(res['amount'])}"]
    if res["rest_days"]:
        out.append(f"うち {SOURCES['wbs']} {d1(res['wbs_days'])} 人日（換算 {mm(res['wbs_days'], dpm)} 人月）・"
                   f"{SOURCES['rest']} {d1(res['rest_days'])} 人日（換算 {mm(res['rest_days'], dpm)} 人月）")
    if res["source"] != "calc":
        out.append(f"参考（{SOURCES['calc']}。人ごとの切り上げをする前）: {d1(res['calc']['days'])} 人日"
                   f"（換算 {mm(res['calc']['days'], dpm)} 人月）・{yen(res['calc']['amount'])}")
    if res["coverage"]:
        out.append(res["coverage"])
    out += [f"- {w}" for w in res["warnings"]]
    return "\n".join(out)


# ---------------------------------------------------------------- コマンド
def cmd_init(root, a) -> int:
    path = est_path(root)
    est = load(path)
    dfl = defaults(root)
    add = {}
    if "rates" not in est and dfl.get("rates"):
        add["rates"] = dfl["rates"]
    if "work_days" not in est and dfl.get("work_days"):
        add["work_days"] = dfl["work_days"]
    if "scope_basis" not in est:
        counted = count_sizes(load(find(root, "functional-requirements.yaml")))
        units = list(dict.fromkeys(list(counted) + [str(t.get("size")) for t in (dfl.get("work_days") or {}).get("types") or []
                                                      if isinstance(t, dict) and t.get("size") not in (None, FIXED)]))
        add["scope_basis"] = {"sizes": [{"unit": u, "count": counted[u][0], "from": counted[u][1]} if u in counted
                                        else {"unit": u, "count": "TBD", "from": "原本から数えられない。sizes set で決める"} for u in units],
                              "change_note": CHANGE_NOTE}
    if not add:
        print("init: 足す節は無い（scope_basis・rates・work_days はある）")
        return 0
    write_sections(path, add)
    print(f"init: {path.relative_to(root)} に {'・'.join(add)} を足した（単金・作業日数の既定値は架空の目安。案件の値に直す）")
    return 0


def cmd_rates(root, a) -> int:
    path = est_path(root)
    est = load(path)
    rt = dict(est.get("rates") or {}) if isinstance(est.get("rates"), dict) else {"unit": "人月", "days_per_month": 20, "roles": []}
    changed = False
    if a.unit:
        rt["unit"], changed = a.unit, True
    if a.days_per_month is not None:
        rt["days_per_month"], changed = a.days_per_month, True
    if a.action == "set":
        if not a.role or a.rate is None:
            print("rates set: 役割と単金を指定する（例: rates set SE 1300000）", file=sys.stderr)
            return 2
        roles = [dict(r) for r in rt.get("roles") or [] if isinstance(r, dict)]
        hit = next((r for r in roles if str(r.get("role")) == a.role), None)
        if hit is None:
            roles.append({"role": a.role, "rate": a.rate})
        else:
            hit["rate"] = a.rate
        if a.basis:
            (hit or roles[-1])["basis"] = a.basis
        rt["roles"], changed = roles, True
    if changed:
        write_sections(path, {"rates": rt})
        est = load(path)
        rt = est["rates"]
    unit = rt.get("unit", "人月")
    dpm = num(rt.get("days_per_month")) or 20
    rows = [[str(r.get("role")), yen(num(r.get("rate"))) + f"／{unit}",
             yen(num(r.get("rate")) / dpm if unit == "人月" and num(r.get("rate")) else num(r.get("rate"))) + "／人日",
             str(r.get("basis") or "")] for r in rt.get("roles") or [] if isinstance(r, dict)]
    if a.json:
        print(json.dumps(rt, ensure_ascii=False))
    else:
        print(f"単金の単位: {unit}（1 人月 = {d1(dpm)} 人日）")
        print(table(["役割", "単金", "1 人日あたり", "根拠"], rows))
    return 0


def l6_names(plan) -> list[str]:
    """WBS の L6 の作業の名前（plan.yaml の wbs.steps と、成果物の行の steps。出た順）。2 回目のレビューなどの括弧書きは外して数え
    （WBS の割り振りの比の引き方と同じ）、「一括」は L6 に分けない行なので入れない。作業日数の内訳の名前は、これにそろえる（検査 K3）。"""
    wbs = plan.get("wbs") if isinstance(plan, dict) and isinstance(plan.get("wbs"), dict) else {}
    found = [str(x) for x in wbs.get("steps") or []]
    for it in wbs.get("items") or []:
        for st in (it.get("steps") or []) if isinstance(it, dict) and isinstance(it.get("steps"), list) else []:
            found.append(str(st.get("step") or "") if isinstance(st, dict) else str(st))
    names = (re.split(r"[（(]", s.strip(), maxsplit=1)[0].strip() for s in found)
    return [s for s in dict.fromkeys(names) if s not in ("", "一括")]


def parse_steps(vals: list[str], names: list[str] = STEPS) -> dict[str, float]:
    out = {}
    for v in vals or []:
        k, _, n = v.partition("=")
        if k not in names:
            raise SystemExit(f"--step の名前「{k}」は L6 の名前（{'・'.join(names)}）でない")
        try:
            days = float(n)
        except ValueError:
            days = -1.0
        if not 0 <= days < float("inf"):
            raise SystemExit(f"--step「{v}」の日数は 0 以上の数で書く")
        out[k] = days
    return out


def cmd_days(root, a) -> int:
    path = est_path(root)
    est = load(path)
    wd = dict(est.get("work_days") or {}) if isinstance(est.get("work_days"), dict) else {"steps": STEPS, "types": []}
    if a.action == "set":
        if not a.key:
            print("days set: 作業の種類のキーを指定する", file=sys.stderr)
            return 2
        types = [dict(t) for t in wd.get("types") or [] if isinstance(t, dict)]
        t = next((x for x in types if str(x.get("key")) == a.key), None)
        if t is None:
            t = {"key": a.key}
            types.append(t)
        for k in ("phase", "size", "role"):
            if getattr(a, k):
                t[k] = getattr(a, k)
        if a.role:
            t.pop("roles", None)
        if a.ratio is not None:
            t["ratio"] = a.ratio
            t.pop("per_unit", None)
        if a.days is not None:
            t["per_unit"] = a.days
        if a.step:
            known = list(dict.fromkeys(str(x) for x in wd.get("steps") or STEPS))
            names = list(dict.fromkeys([*known, *STEPS, *l6_names(load(find(root, "plan.yaml")))]))
            given = parse_steps(a.step, names)
            pu = dict(t.get("per_unit")) if isinstance(t.get("per_unit"), dict) else {}
            pu.update(given)
            t["per_unit"] = {s: pu[s] for s in [*names, *(k for k in pu if k not in names)] if s in pu}
            if new := [s for s in given if s not in known]:   # 内訳の名前の一覧に無い名前は、検査 K3 が突き合わせられない
                wd["steps"] = known + new
        if a.wbs:
            t["wbs"] = a.wbs
        wd["types"] = types
        wd.setdefault("steps", STEPS)
        write_sections(path, {"work_days": wd})
        est = load(path)
        wd = est["work_days"]
    rows = []
    for t in types_of(est):
        u, steps = per_unit(t)
        rows.append([str(t.get("key")), str(t.get("phase") or ""),
                     f"比率 {num(t.get('ratio')) * 100:g}%" if num(t.get("ratio")) is not None else str(t.get("size") or FIXED),
                     "—" if num(t.get("ratio")) is not None else d1(u),
                     "・".join(f"{s} {d1(steps[s])}" for s in steps) or "—",
                     "・".join(role_share(t)) or "—", "・".join(str(w) for w in t.get("wbs") or [])])
    if a.json:
        print(json.dumps(wd, ensure_ascii=False, default=str))
    else:
        print(f"根拠: {wd.get('basis') or '（無い）'}")
        print(table(["作業の種類", "フェーズ", "規模の単位", "1 単位あたりの日数", "L6 の内訳", "役割", "WBS"], rows))
    return 0


def cmd_sizes(root, a) -> int:
    path = est_path(root)
    est = load(path)
    counted = count_sizes(load(find(root, "functional-requirements.yaml")))
    sb = dict(est.get("scope_basis") or {}) if isinstance(est.get("scope_basis"), dict) else {}
    rows = [dict(r) for r in size_rows(est)]
    changed = False
    if a.update:
        for u, (n, src) in counted.items():
            hit = next((r for r in rows if str(r.get("unit")) == u), None)
            if hit is None:
                rows.append({"unit": u, "count": n, "from": src})
            elif hit.get("count") != n or hit.get("from") != src:
                hit["count"], hit["from"] = n, src
            else:
                continue
            changed = True
    if a.action == "set":
        if not a.unit or a.value is None:
            print("sizes set: 単位と数を指定する（例: sizes set 移行データ 9 --reason …）", file=sys.stderr)
            return 2
        hit = next((r for r in rows if str(r.get("unit")) == a.unit), None)
        if hit is None:
            hit = {"unit": a.unit, "count": "TBD", "from": "原本から数えられない"}
            rows.append(hit)
        if a.unit in counted:
            hit["override"] = a.value          # 数えた数は残し、上書きの理由を添える
        else:
            hit["count"] = a.value
            hit.pop("override", None)
        if a.reason:
            hit["reason"] = a.reason
        changed = True
    if changed:
        sb["sizes"] = rows
        sb.setdefault("change_note", CHANGE_NOTE)
        write_sections(path, {"scope_basis": sb})
        est = load(path)
    out = []
    for r in size_rows(est):
        u = str(r.get("unit"))
        c = counted.get(u)
        out.append([u, d1(num(r.get("count"))) if num(r.get("count")) is not None else str(r.get("count")),
                    d1(num(r.get("override"))) if r.get("override") is not None else "—",
                    d1(c[0]) if c else "数えられない", str(r.get("reason") or r.get("from") or "")])
    if a.json:
        print(json.dumps({"sizes": size_rows(est), "counted": {k: v[0] for k, v in counted.items()}}, ensure_ascii=False))
    else:
        print(table(["単位", "前提の数", "手で上書き", "原本から数えた数", "数えた元・理由"], out))
        print(f"\n前提の文: {(est.get('scope_basis') or {}).get('change_note') or '（無い）'}")
    return 0


def cmd_calc(root, a) -> int:
    path = est_path(root)
    est = load(path)
    if not types_of(est):
        print("calc: 作業日数（work_days）が無い。先に estimate.py init", file=sys.stderr)
        return 2
    res = calc(est)
    if a.write:
        write_sections(path, {"calculated": snapshot(res, a.on or dt.date.today().isoformat())})
    import org_layout
    import people
    who = people.load(root).by_id
    persons = by_person(est, load(find(root, "plan.yaml")), {k for k, v in who.items() if org_layout.side_or_guess(v) != "開発側"})
    if a.json:
        print(json.dumps({**res, "by_person": persons}, ensure_ascii=False, default=str))
    else:
        names = {k: str(v.get("abbr") or v.get("label") or v.get("name") or "") for k, v in who.items()}
        print(show_calc(res))
        print()
        print(show_by_person(persons, names))
    return 1 if res["problems"] else 0


def cmd_diff(root, a) -> int:
    est = load(est_path(root))
    if not types_of(est):
        print("diff: 作業日数（work_days）が無い", file=sys.stderr)
        return 2
    print(show_diff(est, calc(est)))
    return 0


# ---------------------------------------------------------------- 人が読む面（render.py の HTML・render_forms.py の Word から呼ぶ）
HTML_KEYS = {"scope_basis", "calculated", "rates", "work_days"}


def _held(r: dict) -> float | None:
    return num(r.get("override")) if r.get("override") is not None else num(r.get("count"))


def section_parts(key: str, val, est: dict, compact: bool = False) -> list[tuple]:
    """見積の章に出す節を、見出し・文・表の並びにする。人が読む面なので項目名（YAML の名前）を出さず、文と表で組む。
    [("h", 見出し) | ("p", 文) | ("note", 文) | ("table", 列名, 行)]。compact は Word 向け（列を 6 つ以内に寄せる）。"""
    if key == "scope_basis" and isinstance(val, dict):
        sizes = size_rows(est)
        lead = "・".join(f"{r.get('unit')} {d1(_held(r))}" for r in sizes if _held(r) is not None)
        out = [("h", "見積の前提"),
               ("p", f"この見積は、{lead} の規模を前提とする。数は画面一覧と機能要件から数えたもの（手で決めたものは理由を添える）。"
                if lead else "見積の対象の規模がまだ決まっていない。")]
        if val.get("change_note"):
            out.append(("note", str(val["change_note"])))
        out.append(("table", ["規模の単位", "数", "数えた元・理由"],
                    [[str(r.get("unit")), d1(_held(r)) if _held(r) is not None else "未定",
                      str(r.get("reason") or r.get("from") or "")] for r in sizes]))
        return out
    if key == "calculated" and isinstance(val, dict):
        return [("h", "規模からの算出"),
                ("p", f"規模 × 1 単位あたりの日数 × 単金 で算出すると {d1(num(val.get('days')))} 人日"
                      f"（換算 {mm(num(val.get('days')), days_per_month(est))} 人月）・{sen_yen(num(val.get('amount')))}"
                      f"（{val.get('calculated_on') or ''} に算出）。作業ごとの見積とは別の見方で、差は見積の見直しの手がかりにする。"),
                ("table", ["フェーズ", "日数（人日）", mm_head(days_per_month(est)), "金額（千円）"],
                 [[str(x.get("phase")), d1(num(x.get("days"))), mm(num(x.get("days")), days_per_month(est)), sen(num(x.get("amount")))]
                  for x in val.get("by_phase") or [] if isinstance(x, dict)])]
    if key == "rates" and isinstance(val, dict):
        unit = str(val.get("unit") or "人月")
        dpm = num(val.get("days_per_month")) or 20
        return [("h", "単金"),
                ("p", f"役割ごとの単価（税抜）。単位は{unit}で、1 人月 = {d1(dpm)} 人日で人日に直す。"),
                ("table", ["役割", f"単金（1 {unit}）", "1 人日あたり", "根拠"],
                 [[str(r.get("role")), yen(num(r.get("rate"))),
                   yen(num(r.get("rate")) / dpm if unit == "人月" and num(r.get("rate")) is not None else num(r.get("rate"))),
                   str(r.get("basis") or "")] for r in val.get("roles") or [] if isinstance(r, dict)])]
    if key == "work_days" and isinstance(val, dict):
        steps = [str(s) for s in val.get("steps") or STEPS]
        rows = []
        for t in types_of(est):
            u, st = per_unit(t)
            ratio = num(t.get("ratio"))
            size = f"他の作業の日数の {ratio * 100:g}%" if ratio is not None else str(t.get("size") or FIXED)
            head = [str(t.get("phase") or ""), str(t.get("name") or t.get("key")), size, "—" if ratio is not None else d1(u)]
            roles = "・".join(f"{k} {v * 100:g}%" if len(role_share(t)) > 1 else k for k, v in role_share(t).items()) or "—"
            rows.append(head + (["・".join(f"{s} {d1(st[s])}" for s in steps if s in st) or "—", roles] if compact
                                else [d1(st.get(s)) if st else "—" for s in steps] + [roles]))
        return [("h", "作業日数の標準"),
                ("p", f"作業の種類ごとの、規模の 1 単位あたりの日数（人日）。成果物ごとの作業（{'・'.join(steps)}）に分けて持つ。"
                      + (f"出どころ: {val.get('basis')}" if val.get("basis") else "")),
                ("table", ["フェーズ", "作業の種類", "規模の単位", "1 単位あたり"] + (["内訳"] if compact else steps) + ["役割"], rows)]
    return []


def section_html(key: str, val, est: dict, esc, table=None) -> str:
    """HTML の節。table は render.py の表（列の幅・スマートフォンでの組み替えをそろえる）。無ければ素の表。"""
    out = []
    for part in section_parts(key, val, est, compact=True):
        if part[0] == "h":
            out.append(f"<h4>{esc(part[1])}</h4>")
        elif part[0] == "p":
            out.append(f"<p>{esc(part[1])}</p>")
        elif part[0] == "note":
            out.append(f'<p class="note">{esc(part[1])}</p>')
        elif table is not None:
            out.append(table([dict(zip(part[1], r)) for r in part[2]]) if part[2] else "")
        else:
            th = "".join(f"<th>{esc(h)}</th>" for h in part[1])
            body = "".join("<tr>" + "".join(f'<td data-label="{esc(h)}">{esc(c)}</td>' for h, c in zip(part[1], r)) + "</tr>"
                           for r in part[2])
            out.append(f'<div class="table-wrap"><table class="rt"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>')
    return "".join(out)


# ---------------------------------------------------------------- 客先向けの要約（PJ 計画書）と社内用の内訳（見積内訳）
# オーナー指摘 2026-12-20: 単金は開発側の内部の管理。PJ 計画書には金額のサマリと前提だけを出し、単金・作業日数・役割ごとの人日は
# 社内用の見積内訳（PowerPoint）に出す。原本は 1 つのまま、生成器がどこに何を出すかを決める。
INTERNAL_KEYS = {"rates", "work_days", "calculated", "items", "reserves", "gap_reasons", "members", "contracts",
                 "pricing"}   # 客先向けの文書に出さない節（pricing は利益率・原価の割合。PJ 開始前の取り決め backlog 116）
INTERNAL_METHOD = {"day_rate", "internal_notes"}   # method の中の社内だけの項目
LABOR_UNITS = ("人月", "人日", "人時")              # 人の作業の費用（単価が単金になる）
# 客先向けの文書に出てはいけない言い方（spec_check K5）。費用の表の「単価」（クラウドの料金など）は対象にしない
RATE_WORDS = ("単金", "人日の単価", "人月の単価", "人日あたりの単価", "人月あたりの単価", "1 人日あたり", "1 人月あたり",
              "役割ごとの単価", "単価（円／人日）", "単価（円／人月）")


def day_rate(est: dict) -> float | None:
    """1 人日の単価（円）。method.day_rate、無ければ単金が 1 つの単価にそろうときだけその日割り。決まらなければ None。"""
    m = est.get("method") if isinstance(est.get("method"), dict) else {}
    v = num(m.get("day_rate"))
    if v and v > 0:
        return v
    rt = est.get("rates") if isinstance(est.get("rates"), dict) else {}
    vals = {num(r.get("rate")) for r in rt.get("roles") or [] if isinstance(r, dict) and num(r.get("rate")) is not None}
    if len(vals) != 1:
        return None
    dpm = num(rt.get("days_per_month")) or 20.0
    return vals.pop() / dpm if str(rt.get("unit") or "人月").startswith("人月") else vals.pop()


def top_phases(plan: dict | None) -> dict[str, str]:
    """WBS の一番上の段の番号 → 名前（plan.yaml の schedule）。"""
    out = {}
    for r in (plan.get("schedule") or []) if isinstance(plan, dict) else []:
        if isinstance(r, dict) and r.get("wbs") is not None and "." not in str(r["wbs"]):
            out[str(r["wbs"])] = str(r.get("task") or r["wbs"])
    return out


def plan_by_phase(est: dict, plan: dict | None = None) -> list[dict]:
    """客先に出す開発の金額の工程ごとの行。[{no, name, days, tbd, amount}]。PJ 計画書・図・スライド・社内用の見積内訳の
    どれもここを通る。基準は AMOUNT_BASIS の 1 か所で選ぶ。"""
    return AMOUNT_BASES[AMOUNT_BASIS](est, plan)


def _by_items(est: dict, plan: dict | None = None) -> list[dict]:
    """いまの見積（WBS ごとの工数の積み上げ items）を一番上の段ごとに足し、1 人日の単価を掛けて千円で切り上げる。"""
    names = top_phases(plan)
    rate = day_rate(est)
    agg: dict[str, dict] = {}
    for it in est.get("items") or []:
        if not isinstance(it, dict):
            continue
        top = str(it.get("wbs", "")).split(".")[0]
        a = agg.setdefault(top, {"no": top, "name": names.get(top, top if not top.isdigit() else f"WBS {top}"), "days": 0.0, "tbd": 0})
        d = num(it.get("effort_days"))
        if d is None:
            a["tbd"] += 1
        else:
            a["days"] += d
    rows = [agg[k] for k in sorted(agg, key=lambda x: (0, int(x)) if x.isdigit() else (1, x))]
    for r in rows:
        r["amount"] = ceil_yen(r["days"] * rate) if rate else None   # 客先に出す段。合計はこの行の和
    return rows


# 客先の金額の基準（決め 2026-12-24）: 予定の人日 × 1 人日の単価。人ごとに 0.5 人月で切り上げる基準（by_person）は、
# WBS に担当と人日が入った段で、ここに足して切り替える
AMOUNT_BASES = {"予定の人日 × 1 人日の単価": _by_items}
AMOUNT_BASIS = "予定の人日 × 1 人日の単価"


def item_amounts(est: dict, plan: dict | None = None) -> dict[int, int]:
    """見積の行（items の並びの番号）ごとの金額。千円の単位で、工程ごとの行の和が工程の金額（plan_by_phase）と同じになるように、
    切り捨てた上で端数の大きい行から千円を足す。"""
    rate = day_rate(est)
    if not rate:
        return {}
    totals = {r["no"]: r["amount"] for r in plan_by_phase(est, plan)}
    groups: dict[str, list[tuple[int, float]]] = {}
    for i, it in enumerate(est.get("items") or []):
        d = num(it.get("effort_days")) if isinstance(it, dict) else None
        if d is not None:
            groups.setdefault(str(it.get("wbs", "")).split(".")[0], []).append((i, d * rate))
    out: dict[int, int] = {}
    for top, rows in groups.items():
        base = {i: int(v // AMOUNT_STEP) * AMOUNT_STEP for i, v in rows}
        more = max(0, (totals.get(top, 0) - sum(base.values())) // AMOUNT_STEP)
        for i, _ in sorted(rows, key=lambda x: -(x[1] % AMOUNT_STEP))[:more]:
            base[i] += AMOUNT_STEP
        out.update(base)
    return out


def tax_rate(est: dict) -> float:
    cb = est.get("cost_basis") if isinstance(est.get("cost_basis"), dict) else {}
    return num(cb.get("tax_rate")) or 0.10


def labor(c: dict) -> bool:
    return any(u in str(c.get("unit") or "") for u in LABOR_UNITS)


def mask_costs(costs) -> list:
    """客先向けの費用の表: 人の作業の行（単位が人月・人日）は単価と数量を消し、金額だけにする（単価が単金になるため）。
    円の金額は千円で切り上げる（USD の行は円にする所 cost_yen で切り上げる）。原本は変えない。"""
    out = []
    for c in costs or []:
        if isinstance(c, dict):
            c = dict(c)
            if labor(c):
                price = yen_value(c.get("unit_price"), _usd(c))
                if yen_value(c.get("amount"), _usd(c)) is None and price is not None and num(c.get("quantity")) is not None:
                    c["amount"] = price * num(c["quantity"])
                for k in ("unit_price", "quantity", "unit"):
                    c.pop(k, None)
            if not _usd(c) and yen_value(c.get("amount")) is not None:
                c["amount"] = ceil_yen(yen_value(c["amount"]))
        out.append(c)
    return out


def customer_parts(key: str, val, est: dict, plan: dict | None = None) -> list[tuple] | None:
    """客先向けの見積の節（PJ 計画書の HTML・Word）。社内だけの節は []、ほかの組み立てに任せる節は None。
    開発の金額は工程ごとの合計だけを出し、人日は出さない（人日と金額が並ぶと単金が割り出せる。決定 96）。"""
    if key in INTERNAL_KEYS:
        return []
    if key == "scope_basis":
        return section_parts(key, val, est)
    if key != "method" or not isinstance(val, dict):
        return None
    rows = [r for r in plan_by_phase(est, plan) if r["days"] or r["tbd"]]
    tbd = sum(r["tbd"] for r in rows)
    tot = sum(r["amount"] or 0 for r in rows)
    tax = tax_rate(est)
    out = [("h", "開発の金額")]
    if day_rate(est) is None:
        out.append(("p", "開発の金額はまだ決まっていない。決まったら工程ごとの金額をここに示す。"))
    else:
        out.append(("p", f"開発の金額は {sen_yen(tot, '税抜')}である。工程ごとの金額を下の表に示す。"
                         + (f"金額が未定の作業が {tbd} 件あり、合計に含めていない。" if tbd else "")))
        t_rows = [[r["name"], sen(r["amount"]), str(r["tbd"]) if r["tbd"] else "—"] for r in rows]
        t_rows += [["合計（税抜）", sen(tot), str(tbd) if tbd else "—"],
                   [f"消費税（{tax * 100:g}%）", sen(tot * tax), ""],
                   ["合計（税込）", sen(tot * (1 + tax)), ""]]
        out.append(("table", ["工程", "金額（千円）", "金額が未定の作業（件）"], t_rows))   # 税込の行があるので、列名に税抜と書かない
        note = "。".join(x for x in (tax_note(tot * tax, tot * (1 + tax)),
                                    sum_note([([r["amount"] for r in rows], tot), ([tot, tot * tax], tot * (1 + tax))])) if x)
        if note:
            out.append(("note", note))
    pre = [str(x) for x in val.get("common_assumptions") or []]
    inc = [x for x in pre if not re.search(r"含めない|含まない", x)]
    exc = [x for x in pre if re.search(r"含めない|含まない", x)]
    if val.get("status"):
        out.append(("note", f"見積の状態: {val['status']}"))
    if inc:
        out.append(("h", "そのほかの前提"))
        out += [("p", x) for x in inc]
    if exc:
        out.append(("h", "見積に含めないもの"))
        out += [("p", x) for x in exc]
    return out


def parts_html(parts: list[tuple], esc, table=None) -> str:
    out = []
    for part in parts:
        if part[0] == "h":
            out.append(f"<h4>{esc(part[1])}</h4>")
        elif part[0] == "p":
            out.append(f"<p>{esc(part[1])}</p>")
        elif part[0] == "note":
            out.append(f'<p class="note">{esc(part[1])}</p>')
        elif table is not None:
            out.append(table([dict(zip(part[1], r)) for r in part[2]]) if part[2] else "")
        else:
            th = "".join(f"<th>{esc(h)}</th>" for h in part[1])
            body = "".join("<tr>" + "".join(f'<td data-label="{esc(h)}">{esc(c)}</td>' for h, c in zip(part[1], r)) + "</tr>"
                           for r in part[2])
            out.append(f'<div class="table-wrap"><table class="rt"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table></div>')
    return "".join(out)


def rate_values(est: dict) -> set[float]:
    """単金とみなす数（円）: 役割ごとの単金とその日割り・1 人日の単価・人の作業の費用の単価。spec_check K5 が客先向けの文書で探す。"""
    vals = {num(r.get("rate")) for r in ((est.get("rates") or {}).get("roles") or []) if isinstance(r, dict)}
    vals |= set(rate_per_day(est).values())
    dpm = num((est.get("rates") or {}).get("days_per_month")) or 20.0
    for m_ in members(est).values():
        if num(m_.get("rate")) is not None:
            vals |= {num(m_["rate"]), num(m_["rate"]) / dpm}
    m = est.get("method") if isinstance(est.get("method"), dict) else {}
    vals.add(num(m.get("day_rate")))
    vals |= {num(c.get("unit_price")) for c in est.get("costs") or [] if isinstance(c, dict) and labor(c)}
    return {round(v) for v in vals if v and v >= 1000}


def customer_texts(est: dict) -> list[tuple[str, str]]:
    """客先向けの文書に出る見積の文（場所, 文）。社内だけの節と method の社内の項目は除く。"""
    out = []

    def walk(where, v):
        if isinstance(v, dict):
            for k, x in v.items():
                walk(f"{where}.{k}", x)
        elif isinstance(v, list):
            for i, x in enumerate(v):
                walk(f"{where}[{i}]", x)
        elif isinstance(v, str):
            out.append((where, v))
    for k, v in est.items():
        if k in INTERNAL_KEYS or k == "meta":
            continue
        if k == "method" and isinstance(v, dict):
            v = {a: b for a, b in v.items() if a not in INTERNAL_METHOD}
        if k == "costs":
            v = mask_costs(v)
        walk(k, v)
    return out


def _shown_costs(est: dict) -> set[float]:
    """客先にも出している費用の数（円）。"""
    return {round(v) for c in mask_costs(est.get("costs") or []) if isinstance(c, dict)
            for v in c.values() if isinstance(v, (int, float)) and not isinstance(v, bool)}


def public_values(est: dict) -> set[float]:
    """客先向けの文書で単金とみなす数（spec_check の K5 と公開の関門 tailor.public_gate が同じ判定を使う）。客先にも出している
    費用の数と同じ数は見分けられないので除く。"""
    return rate_values(est) - _shown_costs(est)


def _word_re(w: str) -> re.Pattern:
    """単金の言い方。全角と半角・語の中の空白の有無の違いを同じと読む。"""
    return re.compile(r" ?".join(re.escape(x) for x in money.flat(w).split(" ")))


RATE_WORD_RES = [(w, _word_re(w)) for w in RATE_WORDS]


def rate_hits(text: str, values: set[float]) -> list[str]:
    """文の中の単金らしいもの（言い方と数）。数は書き方によらず円にして比べる（tools/money.py）。除くのは、数える物の名詞が直に
    続く数（160 万件）だけで、月・人・時間が続く数（160 万 月額）は単金と読む。"""
    t = money.flat(text)
    hits = [w for w, rx in RATE_WORD_RES if rx.search(t)]
    if not values:
        return hits
    said = money.yen_values(t)
    for v in values:
        plain = (m for form in {f"{v:,}", str(v)} for m in re.finditer(rf"(?<![\d,.]){re.escape(form)}(?![\d,])", t))
        if v in said or any(not money.counted(t, m.end()) for m in plain):
            hits.append(f"{v:,}")
    return hits


# 公開に出す案件概要に出してよい金額の元: 客先向けの文書（要件定義書・用語集・RFP 対応表・PJ 計画書の目的と目標）に出る原本の文。
# 設計の実行の記録・改版の記録・決定・リスクの文にだけある金額は、出してよいと決まっていないので通さない
PUBLIC_MONEY = (("rfp-items.yaml", ()), ("scope.yaml", ()), ("business-requirements.yaml", ()), ("glossary.yaml", ()),
                ("plan.yaml", ("purpose", "project_goals")))
SHOWN_KEYS = {"scope_basis", "method", "cost_basis", "costs"}   # 見積の原本のうち客先向けの文書に出る節。知らない鍵の中の額は出してよい額に数えない
# 公開に出す文で、同じ文か表の行に数・率があれば止める語（案件概要だけ。客先向けの要件には「値引き 10%」のような業務の決まりがある）
SECRET_WORDS = re.compile(r"単金|人[月日時] ?(?:の|あたりの?|当たりの?)? ?単価|単価.{0,4}人[月日時]|原価|粗利|(?<!不)利益|マージン|値引|"
                          r"見積(?:もり)?の?(?:総額|合計|金額|額)")

# 金額だと分かる語。同じ文か表の行にある万・億の数は、円が無くても円の付いた数と同じに扱う（消費・費やすは金額の語でない）
MONEY_WORDS = re.compile(r"[月日]額|人[月日]|単価|(?<!消)費(?!や)|予算|総額|合計|提示額|原価|[万億] ?で ?(?:受け|請け|引き受け|頼|契約|発注|委託)")


def _texts_in(v):
    if isinstance(v, dict):
        for x in v.values():
            yield from _texts_in(x)
    elif isinstance(v, list):
        for x in v:
            yield from _texts_in(x)
    elif isinstance(v, str):
        yield v


def secret_values(est: dict) -> set[int]:
    """公開に出してはいけない額（円）: 単金に加えて、原価・粗利・積み・提示額の目安と、見積の合計（計画値・算出）・算出の内訳。"""
    m = internal_model(est)
    calc_ = est.get("calculated") if isinstance(est.get("calculated"), dict) else {}
    vals = {m["plan_amount"], m["calc"]["amount"], num(calc_.get("amount"))}
    vals |= {v["amount"] for v in m["calc"]["by_phase"].values()}
    vals |= {num(r.get("amount")) for k in ("by_phase", "by_type") for r in calc_.get(k) or [] if isinstance(r, dict)}
    vals |= internal_values(est, m["plan_amount"])
    return {round(v) for v in vals if v and v >= 10000} | public_values(est)


def _estimate_for_public(root: pathlib.Path) -> tuple[dict, str]:
    """(見積の原本, 比べられない理由)。名前の違う見積（estimate.yml など）しか無いときは、「見積が無い」とみなさない。"""
    path = est_path(root)
    if path.is_file():
        est = yaml.safe_load(path.read_text(encoding="utf-8"))
        return (est if isinstance(est, dict) else {}), ""
    odd = [p.name for p in (pathlib.Path(root) / "docs").rglob("*") if re.fullmatch(r"(?i)estimate.*\.ya?ml", p.name) and "templates" not in p.parts]
    return {}, f"見積の原本（{DEFAULT_EST}）が無く、似た名前の {'・'.join(sorted(odd))} がある。名前を直さないと単金と比べられない" if odd else ""


def public_hits(root: pathlib.Path, text: str) -> list[str]:
    """公開に出す社内向けの文書（案件概要）の本文（HTML のままでよい）にある、載せてはいけない金額。決まりは 2 つ。
    (a) 単金・原価・粗利・見積の合計と同じ値の数は、書き方や続く語に依らず止める（数える物の名詞が直に続く数だけ除く）
    (b) SECRET_WORDS の語と同じ文か表の行にある数と率は止める。通貨の付いた数と、MONEY_WORDS の語と同じ文にある万・億の数は、
        客先向けの文書に出ている額でなければ止める（万・億に数え方の言葉が直に続く「6 万人」「3 万件」は除く）
    原本が読めない・見積が見つからないときは比べられないので止める。"""
    try:
        est, why = _estimate_for_public(root)
        if why:
            return [why]
        shown = [t for w, t in customer_texts(est) if re.split(r"[.\[]", w)[0] in SHOWN_KEYS]
        for name, keys in PUBLIC_MONEY:
            for p in sorted((pathlib.Path(root) / "docs/01-requirements").rglob(name)):
                doc = yaml.safe_load(p.read_text(encoding="utf-8"))
                doc = {k: doc.get(k) for k in keys} if keys and isinstance(doc, dict) else doc
                shown += list(_texts_in(doc))
        secret = secret_values(est)
    except (OSError, UnicodeDecodeError, yaml.YAMLError, TypeError, ValueError, KeyError, AttributeError) as ex:
        return [f"見積か要件の原本が読めず、金額を確かめられない（{type(ex).__name__}）"]
    ok = {("USD" if c.get("currency") == "USD" else "円", v) for c in mask_costs(est.get("costs") or []) if isinstance(c, dict)
          for v in c.values() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    ok |= {(x.currency or "円", v) for t in shown for x in money.numbers(t) if x.currency or re.search("[万億]", x.form) for v in x.values}
    hits: list[str] = []
    for s in money.sentences(text):
        hits += [w for w, rx in RATE_WORD_RES if rx.search(s)]
        near, money_said = SECRET_WORDS.search(s), MONEY_WORDS.search(s)
        for x in money.numbers(s, is_flat=True):
            same = sorted(secret.intersection(x.values)) if x.currency in ("", "円") and not x.counted else []
            if same:
                hits.append(f"{int(same[0]):,}")
            elif near and not x.counted and not x.loose:
                hits.append(f"{near[0]}…{x.form}")
            elif ((x.currency or (money_said and re.search("[万億]", x.form) and not (x.counted or x.people)))
                  and not any((x.currency or "円", v) in ok for v in x.values)):
                hits.append(x.form)
    return hits


# ---- 社内用の見積内訳（tools/render_slides.py の estimate_internal が表にする）
def _phase_key(est_phase: str, names: dict[str, str]) -> str:
    """作業の種類のフェーズ（名前か番号）→ WBS の一番上の段の番号。合わなければそのまま。"""
    p = str(est_phase)
    if p in names:
        return p
    for no, n in names.items():
        if n == p or n.startswith(p) or re.sub(r"（.*", "", n) == p:
            return no
    return p


def reserve_rows(est: dict, base: float) -> list[dict]:
    """予備費・リスクの積み（reserves）。[{name, kind, how, amount, basis, risks}]。率は開発の金額（base）に掛ける。"""
    out = []
    for r in est.get("reserves") or []:
        if not isinstance(r, dict):
            continue
        ratio, amt = num(r.get("ratio")), num(r.get("amount"))
        if amt is None and ratio is not None:
            amt = base * ratio
        how = f"開発の金額の {ratio * 100:g}%" if ratio is not None else ("金額で置く" if num(r.get("amount")) is not None else "未定")
        out.append({"name": str(r.get("name") or "—"), "kind": str(r.get("kind") or "予備費"), "how": how,
                    "amount": ceil_yen(amt), "basis": str(r.get("basis") or ""),
                    "risks": [str(x) for x in r.get("risks") or []]})
    return out


PRICE_WORDS = ("利益率", "粗利率", "粗利", "原価の割合", "マージン")   # 客先向けの文書に出てはいけない言い方（spec_check PK4。tools/kickoff.py）
RESERVE_WORDS = ("予備費", "リスク費", "リスクの積み")   # 社内の金額と同じ行にあれば PK4（語だけなら見ない。予備費は客先にも言う語のため）


def ratio(v) -> float | None:
    """率。取り決めの検査（kickoff.rate）と同じ読み方の 1 つの関数（0.2・"0.2"・"20%" は 0.2。独立レビュー F3・G1）。
    20 のような 1 以上の書き方は値の形の検査（PK1）が止め、ここでは範囲を見る呼ぶ側が外す。"""
    import kickoff
    return kickoff.rate(v)


def pricing_rows(est: dict, base: float | None) -> list[dict]:
    """社内用の見積内訳の利益の行（pricing.margin_rate があるときだけ）。[{item, amount, value, note}]。
    原価 = 開発の金額（base。客先向け）× 原価の割合（pricing.cost_ratio。無ければ 1）。提示額の目安 = (原価 + 積み) ÷ (1 − 利益率)。"""
    pr = est.get("pricing") if isinstance(est.get("pricing"), dict) else {}
    margin = ratio(pr.get("margin_rate"))
    if margin is None or base is None or not 0 <= margin < 1:
        return []
    cr = ratio(pr.get("cost_ratio"))
    cr = cr if cr is not None and 0 < cr <= 1 else None
    cost = base * (cr if cr is not None else 1.0)
    add = sum(r["amount"] or 0 for r in reserve_rows(est, base))
    target = ceil_yen((cost + add) / (1 - margin))
    profit = base - cost - add
    return [
        {"item": "原価", "amount": round(cost), "value": "", "note": f"開発の金額の {cr * 100:g}%" if cr is not None else "開発の金額を原価として見る（原価の割合が無い）"},
        {"item": "予備費・リスクの積み", "amount": round(add), "value": "", "note": "予備費・リスクの積みの合計"},
        {"item": "利益率の想定", "amount": None, "value": f"{margin * 100:g}%", "note": "利益 ÷ 提示額"},
        {"item": "提示額の目安", "amount": target, "value": "", "note": "(原価 + 積み) ÷ (1 − 利益率)。千円で切り上げ"},
        {"item": "今の開発の金額（客先向け）", "amount": round(base), "value": "", "note": "PJ 計画書に出す金額"},
        {"item": "差（目安 − 今の金額）", "amount": round(target - base), "value": "", "note": "正なら今の金額では利益率に届かない"},
        {"item": "今の金額での利益", "amount": round(profit), "value": f"{profit / base * 100:.1f}%" if base else "",
         "note": "今の金額 − 原価 − 積み（値は利益率）"},
    ]


def internal_values(est: dict, base: float | None) -> set[int]:
    """客先向けの文書に出てはいけない金額（spec_check PK4）: 予備費・リスクの積み・原価・提示額の目安・差・利益。客先に出す金額は除く。"""
    vals = {r["amount"] for r in reserve_rows(est, base or 0) if r["amount"]}
    vals |= {r["amount"] for r in pricing_rows(est, base) if r["amount"] and r["item"] != "今の開発の金額（客先向け）"}
    shown = {round(base)} if base else set()
    for c in mask_costs(est.get("costs") or []):
        if isinstance(c, dict):
            shown |= {round(v) for v in c.values() if isinstance(v, (int, float)) and not isinstance(v, bool)}
    return {abs(int(v)) for v in vals if v and abs(v) >= 10000} - shown


def internal_model(est: dict, plan: dict | None = None) -> dict:
    """社内用の見積内訳の中身。計画値（items × 1 人日の単価）と算出（規模 × 作業日数 × 単金）を工程でそろえる。"""
    names = top_phases(plan)
    res = calc(est)
    plan_rows = plan_by_phase(est, plan)
    calc_ph: dict[str, dict] = {}
    for k, v in res["by_phase"].items():
        no = _phase_key(k, names)
        c = calc_ph.setdefault(no, {"days": 0.0, "amount": 0})
        c["days"] += v["days"]
        c["amount"] += v["amount"]
    reasons: dict[str, str] = {}
    for g in est.get("gap_reasons") or []:
        if isinstance(g, dict) and g.get("reason"):
            ph = str(g.get("phase") or "全体")
            reasons[ph if ph == "全体" else _phase_key(ph, names)] = str(g["reason"])
    gap = []
    keys = list(dict.fromkeys([r["no"] for r in plan_rows] + list(calc_ph)))
    pr = {r["no"]: r for r in plan_rows}
    for k in keys:
        p, c = pr.get(k), calc_ph.get(k)
        gap.append({"no": k, "name": names.get(k, (p or {}).get("name") or k), "plan_days": (p or {}).get("days"),
                    "plan_amount": (p or {}).get("amount"), "calc_days": (c or {}).get("days"), "calc_amount": (c or {}).get("amount"),
                    "reason": reasons.get(k, "")})
    plan_amount = sum(r["amount"] or 0 for r in plan_rows)
    rt = est.get("rates") if isinstance(est.get("rates"), dict) else {}
    return {"calc": res, "plan_rows": plan_rows, "gap": gap, "gap_total_reason": reasons.get("全体", ""),
            "plan_days": sum(r["days"] for r in plan_rows), "plan_amount": plan_amount, "day_rate": day_rate(est),
            "reserves": reserve_rows(est, plan_amount), "pricing": pricing_rows(est, plan_amount), "rates": rt, "names": names,
            "internal_notes": [str(x) for x in ((est.get("method") or {}).get("internal_notes") or [])]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    ap.add_argument("--json", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="無い節を既定値で足す")
    p = sub.add_parser("rates", help="単金の一覧・設定")
    p.add_argument("action", nargs="?", choices=["set"])
    p.add_argument("role", nargs="?")
    p.add_argument("rate", nargs="?", type=float)
    p.add_argument("--unit", choices=["人月", "人日"])
    p.add_argument("--days-per-month", type=float)
    p.add_argument("--basis")
    p = sub.add_parser("days", help="作業日数の一覧・設定")
    p.add_argument("action", nargs="?", choices=["set"])
    p.add_argument("key", nargs="?")
    p.add_argument("--phase")
    p.add_argument("--size", help=f"規模の単位（画面・機能・帳票・外部IF・データ・{FIXED} など）")
    p.add_argument("--role")
    p.add_argument("--step", action="append", help="L6 ごとの 1 単位あたりの日数（例: 作成=3）")
    p.add_argument("--days", type=float, help="1 単位あたりの日数（L5 に分けないとき。式なら作業の日数）")
    p.add_argument("--ratio", type=float, help="他の作業の日数の合計に掛ける比率（管理の作業）")
    p.add_argument("--wbs", nargs="*")
    p = sub.add_parser("sizes", help="見積の前提の規模")
    p.add_argument("action", nargs="?", choices=["set"])
    p.add_argument("unit", nargs="?")
    p.add_argument("value", nargs="?", type=float)
    p.add_argument("--reason")
    p.add_argument("--update", action="store_true", help="原本から数え直して書く")
    p = sub.add_parser("calc", help="算出")
    p.add_argument("--write", action="store_true", help="結果を原本の calculated に書く")
    p.add_argument("--on", help="算出の日（既定は今日）")
    sub.add_parser("diff", help="前回の算出・いまの工数の積み上げとの差")
    a = ap.parse_args()
    root = pathlib.Path(a.root)
    for v in ("value", "rate"):
        if getattr(a, v, None) is not None and float(getattr(a, v)).is_integer():
            setattr(a, v, int(getattr(a, v)))
    if a.cmd == "rates" and a.action == "set" and LA.refuse(root, "estimate.py rates set"):
        return 1
    return {"init": cmd_init, "rates": cmd_rates, "days": cmd_days, "sizes": cmd_sizes,
            "calc": cmd_calc, "diff": cmd_diff}[a.cmd](root, a)


if __name__ == "__main__":
    sys.exit(main())
