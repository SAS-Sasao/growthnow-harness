#!/usr/bin/env python3
"""estimate — 見積の単金・作業日数・規模を設定し、規模 × 単位あたりの日数 × 単金 で費用を算出する。

原本は docs/01-requirements/04-plan/estimate.yaml。足す節（形は req-docs の schemas.md「見積の算出」）:
  scope_basis  見積の前提。何画面・何機能分の見積か（画面一覧・機能要件から数える。手で上書きも可）と、承認後に増えたときの扱いの文
  rates        単金。役割ごとの単価（既定は 1 人月の単価）と、1 人月 = 何人日か
  work_days    作業日数の標準。作業の種類ごとに、規模の単位あたりの日数を WBS の L5（作成・内部レビュー・…）に分けて持つ
  calculated   算出の結果（calc --write が書く。手で直さない）。次の diff の「前回」になる

使い方:
  python tools/estimate.py init                          # 無い節を既定値（templates/estimate/defaults.yaml。架空の目安）で足す
  python tools/estimate.py rates                         # 単金の一覧
  python tools/estimate.py rates set SE 1300000          # 役割 SE の単金を設定（無ければ足す）
  python tools/estimate.py rates --unit 人月 --days-per-month 20
  python tools/estimate.py days                          # 作業日数の一覧
  python tools/estimate.py days set 設計-画面 --step 作成=3 --step 客先レビュー=0.5
  python tools/estimate.py days set 稼働後の支え --phase 稼働後の支え --size 式 --days 120 --role SE
  python tools/estimate.py sizes                         # 見積の前提の規模（持っている数と、原本から数えた数）
  python tools/estimate.py sizes --update                # 原本から数え直して前提に書く
  python tools/estimate.py sizes set 移行データ 9 --reason "移すデータ 9 種（3.8）"
  python tools/estimate.py calc                          # 算出（内訳の表を出す）
  python tools/estimate.py calc --write                  # 算出して結果を原本の calculated に書く
  python tools/estimate.py diff                          # 前回の算出（calculated）・いまの工数の積み上げ（items）との差
共通: --root 案件のリポジトリ（既定はこのファイルの 2 つ上）・--json
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import re
import sys

import yaml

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
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
    yaml.safe_load(path.read_text(encoding="utf-8"))   # 壊していないことを確かめる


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
    """1 単位あたりの日数と、L5 ごとの内訳。"""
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
    for r in rows:
        if not r["share"]:
            problems.append(f"{r['key']}: 役割が無い（単金を当てられない）")
        amt = 0.0
        for role, sh in r["share"].items():
            d = r["days"] * sh
            by_role[role] = by_role.get(role, 0.0) + d
            if role not in rpd:
                problems.append(f"{r['key']}: 役割「{role}」の単金が無い")
                continue
            amt += d * rpd[role]
        r["amount"] = round(amt)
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
    return {"rows": rows, "days": days, "amount": amount, "base_days": base_days, "by_phase": by_phase,
            "by_role": {k: {"days": v, "months": v / dpm, "amount": round(v * rpd[k]) if k in rpd else None} for k, v in by_role.items()},
            "by_step": by_step, "problems": sorted(set(problems)), "sizes": sizes}


def snapshot(res: dict, on: str) -> dict:
    """原本の calculated に書く形（次の diff の前回）。"""
    return {"calculated_on": on, "days": round(res["days"], 1), "amount": res["amount"],
            "by_phase": [{"phase": k, "days": round(v["days"], 1), "amount": v["amount"]} for k, v in res["by_phase"].items()],
            "by_type": [{"key": r["key"], "days": round(r["days"], 1), "amount": r["amount"]} for r in res["rows"]],
            "sizes": [{"unit": k, "count": v} for k, v in res["sizes"].items()]}


def current_total(est: dict) -> dict:
    """いまの見積（工数の積み上げ items と method.day_rate）。"""
    days = sum(num(i.get("effort_days")) or 0 for i in est.get("items") or [] if isinstance(i, dict))
    rate = num((est.get("method") or {}).get("day_rate")) if isinstance(est.get("method"), dict) else None
    return {"days": days, "amount": round(days * rate) if rate else None}


# ---------------------------------------------------------------- 表示
def d1(v) -> str:
    if v is None:
        return "—"
    s = f"{v:,.1f}"
    return s[:-2] if s.endswith(".0") else s


def yen(v) -> str:
    return "—" if v is None else f"{int(round(v)):,} 円"


def table(head: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(out)


def show_calc(res: dict) -> str:
    rows = []
    for r in res["rows"]:
        qty = f"比率 {r['qty'] * 100:g}%" if r["size"] == "比率" else (FIXED if r["size"] == FIXED else f"{d1(r['qty'])} {r['size']}")
        per = f"{d1(r['unit_days'])}（合計の日数）" if r["size"] == "比率" else d1(r["unit_days"])
        roles = "・".join(f"{k} {round(v * 100)}%" if len(r["share"]) > 1 else k for k, v in r["share"].items()) or "—"
        rows.append([r["key"], r["phase"], qty, per, d1(r["days"]), roles, yen(r["amount"])])
    out = ["## 内訳（作業の種類ごと）", table(["作業の種類", "フェーズ", "規模", "1 単位あたりの日数", "日数（人日）", "役割", "金額"], rows)]
    out += ["", "## フェーズごと", table(["フェーズ", "日数（人日）", "金額"],
                                       [[k, d1(v["days"]), yen(v["amount"])] for k, v in res["by_phase"].items()])]
    out += ["", "## 役割ごと", table(["役割", "日数（人日）", "人月", "金額"],
                                    [[k, d1(v["days"]), d1(v["months"]), yen(v["amount"])] for k, v in res["by_role"].items()])]
    if res["by_step"]:
        out += ["", "## WBS の L5 ごと（規模で数える作業の分）", table(["L5", "日数（人日）"],
                                                           [[s, d1(res["by_step"].get(s, 0))] for s in STEPS + [s for s in res["by_step"] if s not in STEPS]])]
    out += ["", f"合計: {d1(res['days'])} 人日・{yen(res['amount'])}"]
    if res["problems"]:
        out += ["", "算出できなかったもの:"] + [f"- {p}" for p in res["problems"]]
    return "\n".join(out)


def show_diff(est: dict, res: dict) -> str:
    prev = est.get("calculated") if isinstance(est.get("calculated"), dict) else None
    cur = current_total(est)
    out = ["| 比べる相手 | 相手の日数 | 相手の金額 | 算出の日数 | 算出の金額 | 日数の差 | 金額の差 |", "|---|---|---|---|---|---|---|"]

    def row(name, d, a):
        dd = None if d is None else res["days"] - d
        da = None if a is None else res["amount"] - a
        sign = (lambda v, f: "—" if v is None else ("+" if v > 0 else "") + f(v))
        out.append(f"| {name} | {d1(d)} | {yen(a)} | {d1(res['days'])} | {yen(res['amount'])} | {sign(dd, d1)} | {sign(da, yen)} |")
    if prev:
        row(f"前回の算出（{prev.get('calculated_on', '?')}）", num(prev.get("days")), num(prev.get("amount")))
    else:
        out.append("| 前回の算出 | （無い。calc --write で残す） | | | | | |")
    row("いまの工数の積み上げ（WBS ごとの見積の合計 × 1 人日の単価）", cur["days"], cur["amount"])
    if prev:
        pp = {str(p.get("phase")): p for p in prev.get("by_phase") or [] if isinstance(p, dict)}
        out += ["", "| フェーズ | 前回の日数 | いまの日数 | 差 |", "|---|---|---|---|"]
        for k in list(dict.fromkeys(list(pp) + list(res["by_phase"]))):
            a = num((pp.get(k) or {}).get("days"))
            b = res["by_phase"].get(k, {}).get("days")
            out.append(f"| {k} | {d1(a)} | {d1(b)} | {d1(None if a is None or b is None else b - a)} |")
        ps = {str(s.get("unit")): num(s.get("count")) for s in prev.get("sizes") or [] if isinstance(s, dict)}
        moved = [f"{u}: {d1(ps.get(u))} → {d1(v)}" for u, v in res["sizes"].items() if ps.get(u) != v]
        if moved:
            out += ["", "規模の変わったもの: " + "、".join(moved)]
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


def parse_steps(vals: list[str]) -> dict[str, float]:
    out = {}
    for v in vals or []:
        k, _, n = v.partition("=")
        if k not in STEPS:
            raise SystemExit(f"--step の名前「{k}」は L5 の名前（{'・'.join(STEPS)}）でない")
        out[k] = float(n)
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
            pu = dict(t.get("per_unit")) if isinstance(t.get("per_unit"), dict) else {}
            pu.update(parse_steps(a.step))
            t["per_unit"] = {s: pu[s] for s in STEPS if s in pu}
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
        print(table(["作業の種類", "フェーズ", "規模の単位", "1 単位あたりの日数", "L5 の内訳", "役割", "WBS"], rows))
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
    if a.json:
        print(json.dumps({k: v for k, v in res.items()}, ensure_ascii=False, default=str))
    else:
        print(show_calc(res))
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
                ("p", f"規模 × 1 単位あたりの日数 × 単金 で算出すると {d1(num(val.get('days')))} 人日・{yen(num(val.get('amount')))}"
                      f"（{val.get('calculated_on') or ''} に算出）。作業ごとの見積とは別の見方で、差は見積の見直しの手がかりにする。"),
                ("table", ["フェーズ", "日数（人日）", "金額"],
                 [[str(x.get("phase")), d1(num(x.get("days"))), yen(num(x.get("amount")))]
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
    p.add_argument("--step", action="append", help="L5 ごとの 1 単位あたりの日数（例: 作成=3）")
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
    return {"init": cmd_init, "rates": cmd_rates, "days": cmd_days, "sizes": cmd_sizes,
            "calc": cmd_calc, "diff": cmd_diff}[a.cmd](root, a)


if __name__ == "__main__":
    sys.exit(main())
