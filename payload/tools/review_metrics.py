"""レビューの完了の判定と品質の指標（管理の台帳の設計 2026-12-24）。

レビュー指摘表（tools/review_sheet.py の parse）の値と、次の 2 つから出す:
  基準値       docs/01-requirements/04-plan/plan.yaml の management.quality.review_criteria（無い値は下の仮の値。「仮」と出す）
  社内の記録   docs/00-project/review-analysis.yaml（客先の台帳に出さない欄: 作り込み工程・仕組みで止められたか・
               再発防止の行き先・横展開の済み。規模もここに残す）
"""
from __future__ import annotations

import pathlib
import re

import source_yaml as yaml

import review_sheet as RS

ANALYSIS = "docs/00-project/review-analysis.yaml"
DEFAULTS = {   # 案件の PJ 計画書の品質管理で決めるまでの仮の値
    "finding_density_max": {"スライド": 1.0, "件": 0.1, "見出し": 1.0},
    "review_density_min": {"スライド": 0.1, "件": 0.02, "見出し": 0.1},
    "internal_ratio_min": 0.5,
    "cause_share_max": 0.4,
    "cause_min_count": 5,
    "answer_days": 5,
}
CRITERIA = [   # (キー, 指標, 出し方, 基準の向き, 超えた（下回った）ときに打つ手)
    ("finding_density_max", "指摘の密度", "直した指摘のうち起因が開発側の件数 ÷ 規模", "上限", "成果物の作り直しと再レビュー"),
    ("review_density_min", "レビューの密度", "レビューの工数（時間） ÷ 規模", "下限", "指摘の密度も低ければ、レビューの不足の疑いとして見直す"),
    ("internal_ratio_min", "内部で取れた割合", "内部の指摘 ÷（内部の指摘＋客先の指摘）", "下限", "内部レビューの観点と時間を見直す"),
    ("cause_share_max", "原因の偏り", "直した指摘のうち、同じ原因の割合", "上限", "再発防止を決める"),
    ("cause_min_count", "原因の偏りを見る件数", "直した指摘がこの件数以上のときに、原因の偏りを見る", "下限", "—"),
    ("answer_days", "回答の日数", "起票日から回答日まで", "目安", "超えた指摘を一覧にして、対応者と期限を決める"),
]
INTERNAL_FIELDS = [   # (キー, 見出し, 書くこと)
    ("injected_phase", "作り込み工程", "当工程 か 前工程"),
    ("caught_by", "仕組みで止められたか", "止められた（どの検査・観点で）か 止められない"),
    ("prevention", "再発防止の行き先", "backlog の番号・観点の ID"),
    ("spread_done", "横展開の直し", "横展開が「有」の指摘だけ。横展開先を直したら 済"),
]
HEADER = ("# レビューの指摘の社内の記録。客先と回す台帳には出さない（管理の台帳の設計 2026-12-24）。\n"
          "# 取込（tools/review_sheet.py import --apply）が行の枠と規模を足す。欄は人か道具が埋める。\n"
          "#   injected_phase: 当工程 / 前工程   caught_by: 止められた（検査・観点） / 止められない\n"
          "#   prevention: backlog の番号・観点の ID   spread_done: 済（横展開先を直した）\n")


def unit_word(u) -> str:
    """規模の呼び名（前の呼び名は、いまの呼び名に直す）。"""
    return RS.UNIT_WORDS.get(RS._s(u), RS._s(u))


def size_text(n: float | None, unit: str) -> str:
    """規模を、何を数えたかと一緒に書く（スライド 24・表 120 件・見出し 30）。"""
    if n is None:
        return ""
    return f"表 {n:g} 件" if unit == "件" else f"{unit} {n:g}"


def per_text(unit: str) -> str:
    """密度の分母（スライドあたり・表の 1 件あたり・見出しあたり）。"""
    return "表の 1 件あたり" if unit == "件" else f"{unit}あたり"


def _given(x) -> bool:
    """書いた基準値か。0 や空は、雛形の空の見本を写しただけと見て、書いていないのと同じにする。"""
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0


def criteria(plan: dict | None) -> tuple[dict, set[str]]:
    """基準値と、仮の値を使ったキー。"""
    m = (plan or {}).get("management") if isinstance(plan, dict) else None
    q = (m or {}).get("quality") if isinstance(m, dict) else None
    mine = (q or {}).get("review_criteria") if isinstance(q, dict) else None
    mine = mine if isinstance(mine, dict) else {}
    out, provisional = {}, set()
    for k, v in DEFAULTS.items():
        w = mine.get(k)
        if isinstance(v, dict):
            mine_ = {}
            for u, x in sorted((w if isinstance(w, dict) else {}).items(), key=lambda kv: kv[0] in v):   # 前の鍵 → いまの鍵の順。いまの鍵が勝つ
                if unit_word(u) in v and _given(x):
                    mine_[unit_word(u)] = x
            out[k] = {**v, **mine_}
            if not mine_:
                provisional.add(k)
        elif _given(w):
            out[k] = w
        else:
            out[k] = v
            provisional.add(k)
    return out, provisional


def plan_of(root: pathlib.Path | None) -> dict:
    if root is None:
        return {}
    for p in sorted((pathlib.Path(root) / "docs/01-requirements").rglob("plan.yaml")):
        try:
            return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            return {}
    return {}


# ---------------------------------------------------------------- 社内の記録
def load_analysis(root: pathlib.Path | None, text: str | None = None) -> dict:
    """社内の記録。text を渡すと、置き換える前の中身としてそれを読む。"""
    p = pathlib.Path(root) / ANALYSIS if root is not None else None
    data = {}
    if text is not None or (p is not None and p.exists()):
        try:
            data = yaml.safe_load(text if text is not None else p.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            data = {"_broken": True}
    data.setdefault("sizes", {})
    data.setdefault("items", [])
    data["sizes"] = data["sizes"] or {}
    data["items"] = data["items"] or []
    return data


def item_key(doc: str, row: dict, internal: bool = False) -> tuple[str, str, str, bool]:
    return doc, RS._s(row.get("round")), RS._s(row.get("no")), internal


def items_of(data: dict) -> dict[tuple[str, str, str], dict]:
    return {(RS._s(x.get("doc")), RS._s(x.get("round")), RS._s(x.get("no")), RS._s(x.get("rtype")) == RS.INTERNAL_TYPE): x
            for x in data.get("items") or [] if isinstance(x, dict)}


def needs_analysis(row: dict) -> bool:
    """社内の記録が要る指摘: 直すもの（原因を持つ）と、横展開があるもの。"""
    return bool(RS._s(row.get("what"))) and (RS._s(row.get("policy")) == "修正する" or RS._s(row.get("spread")) == "有")


def gaps(data: dict, infos: list[dict]) -> list[dict]:
    """社内の記録の空き: [{doc, round, no, missing: [見出し]}]。"""
    have = items_of(data)
    out = []
    for i in infos:
        for r in i.get("rows") or []:
            if not needs_analysis(r) or "policy" not in r:
                continue
            x = have.get(item_key(i["did"], r, i.get("internal", False))) or {}
            miss = [lb for k, lb, _ in INTERNAL_FIELDS
                    if not RS._s(x.get(k)) and (k != "spread_done" or RS._s(r.get("spread")) == "有")]
            if miss:
                out.append({"doc": i["did"], "round": RS._s(r.get("round")), "no": RS._s(r.get("no")), "missing": miss})
    return out


def analysis_text(root: pathlib.Path, infos: list[dict], sizes: dict[str, tuple[float, str]]) -> tuple[str | None, int]:
    """取り込んだ指摘の行の枠と、規模を足した社内の記録の中身（ある値は変えない）。返す: (書く中身。足す物が無ければ None, 足した行の数)。"""
    data = load_analysis(root)
    if data.get("_broken"):
        raise ValueError(f"{ANALYSIS} が YAML として読めない（直してから取り込む）")
    have = items_of(data)
    new = []
    for i in infos:
        for r in i.get("rows") or []:
            key = item_key(i["did"], r, i.get("internal", False))
            if needs_analysis(r) and key not in have:
                row = {"doc": key[0], **({"rtype": RS.INTERNAL_TYPE} if key[3] else {}), "round": _int(key[1]), "no": _int(key[2]),
                       **{k: None for k, _, _ in INTERNAL_FIELDS}}
                have[key] = row
                new.append(row)
    grown = {did: {"size": n, "unit": u} for did, (n, u) in sizes.items() if did not in data["sizes"]}
    if not new and not grown:
        return None, 0
    path = pathlib.Path(root) / ANALYSIS
    out = {"sizes": {**data["sizes"], **grown}, "items": [*data["items"], *new]}
    text = path.read_text(encoding="utf-8") if path.exists() else HEADER
    keep = [x for x in text.splitlines() if x.startswith("#")]   # 頭の説明は残す
    body = yaml.safe_dump(out, allow_unicode=True, sort_keys=False, width=1000)
    done = "\n".join(keep) + "\n" + body
    yaml.check_keys(text, done, ANALYSIS)
    return done, len(new)


def _int(v: str):
    return int(v) if re.fullmatch(r"\d+", v) else v


# ---------------------------------------------------------------- 規模
SKIP_SHEETS = ("表紙", "目次", "改版履歴", "出典と生成", "記入のしかた", "凡例", "リスト")


def doc_size(root: pathlib.Path, did: str) -> tuple[float, str] | None:
    """成果物の規模: PowerPoint があればスライドの数、無ければ Excel の表の件数、無ければ HTML の見出しの数。"""
    base = pathlib.Path(root) / RS.DP.OUT
    try:
        for p in RS.DP.find_files(base, did, "pptx")[:1]:
            from pptx import Presentation
            return float(len(Presentation(str(p)).slides)), "スライド"
        for p in RS.DP.find_files(base, did, "xlsx")[:1]:
            from openpyxl import load_workbook
            wb = load_workbook(p, read_only=True, data_only=True)
            n = sum(max(0, sum(1 for r in wb[s].iter_rows(values_only=True) if r and any(v not in (None, "") for v in r)) - 1)
                    for s in wb.sheetnames if s not in SKIP_SHEETS)
            return (float(n), "件") if n else None
        for p in RS.DP.find_files(base, did, "html")[:1]:
            n = len(re.findall(r"<h[23][\s>]", p.read_text(encoding="utf-8", errors="ignore")))
            return (float(n), "見出し") if n else None
    except Exception:   # noqa: BLE001  壊れた成果物は規模なし
        return None
    return None


def size_of(pr: dict, data: dict, did: str, root: pathlib.Path | None = None) -> tuple[float, str] | None:
    """規模: レビューの記録の規模（いちばん大きい値）→ 社内の記録 → 成果物から数える。"""
    logged = [(RS._num(x.get("size")), unit_word(x.get("unit"))) for x in pr.get("log") or [] if RS._num(x.get("size")) > 0]
    if logged:
        n, u = max(logged)
        if u:
            return n, u
    kept = (data.get("sizes") or {}).get(did)
    if isinstance(kept, dict) and RS._num(kept.get("size")) > 0:
        return (logged[0][0] if logged else RS._num(kept["size"])), unit_word(kept.get("unit"))
    return doc_size(root, did) if root is not None else None


# ---------------------------------------------------------------- 完了の判定
def _live(pr: dict) -> list[dict]:
    return [r for r in pr.get("rows") or [] if RS._s(r.get("what"))]


def unconfirmed_high(pr: dict) -> list[dict]:
    """重要度「高」で完了なのに、直した後に確かめた記録が無い指摘。今の形は確認日（回答日より前でない）、2026-12-24 の形は後の回の
    再レビュー（客先の指摘は客先の回）で見る。どちらも無い前の形の台帳は空。"""
    if pr.get("shape") == RS.NEW_SHAPE:
        # 前の形の台帳から続く指摘（_past）は、新しい台帳のレビューが後の回の再レビューに当たる
        return [r for r in _live(pr) if RS._s(r.get("severity")) == "高" and RS._s(r.get("status")) == "完了" and not r.get("_past")
                and ((d := RS._date(r.get("closed"))) is None or d < (RS._date(r.get("answered")) or d))]
    log = pr.get("log") or []
    if not log:
        return []
    types = RS.rtype_of(log)
    out = []
    for r in _live(pr):
        if RS._s(r.get("severity")) != "高" or RS._s(r.get("status")) != "完了":
            continue
        n = RS._round(r.get("round"))
        internal = types.get(n) == RS.INTERNAL_TYPE
        if n is None or not any((RS._round(x.get("round")) or 0) > n and (internal or RS._s(x.get("rtype")) == RS.CUSTOMER_TYPE)
                                for x in log):
            out.append(r)
    return out


def unregistered(pr: dict) -> list[dict]:
    """区分「要望」「確認の依頼」で、対応内容に CR・INQ の番号が無い指摘。"""
    out = []
    for r in _live(pr):
        cat, pol, ans = RS._s(r.get("category")), RS._s(r.get("policy")), RS._s(r.get("answer"))
        if (cat == "要望" or pol == "変更管理へ") and not RS.CR_RE.search(ans):
            out.append({**r, "_need": "CR"})
        elif (cat == "確認の依頼" or pol == "問合せへ") and not RS.INQ_RE.search(ans):
            out.append({**r, "_need": "INQ"})
    return out


def completion(pr: dict, data: dict, did: str, today=None) -> tuple[str, list[tuple[str, bool | None, str]]]:
    """成果物の客先レビューの完了の条件（設計 1.3）。返す: (判定, [(条件, 満たす・満たさない・分からない, 理由)])。"""
    live = _live(pr)
    f = pr.get("fields") or {}
    now = pr.get("shape") == RS.NEW_SHAPE
    if not live and not pr.get("log") and not (now and any(RS._s(f.get(k)) for k in ("reviewed", "completed", "verdict"))):
        return "レビュー前", []
    have = set(pr.get("keys") or [])
    done = items_of(data)
    conds: list[tuple[str, bool | None, str]] = []
    left = [r for r in live if RS._s(r.get("status")) not in RS.CLOSED]
    conds.append(("指摘の残りが 0 件", not left, f"残り {len(left)} 件" if left else "残り 0 件"))
    if "severity" in have and (now or pr.get("log")):
        high = unconfirmed_high(pr)
        open_high = [r for r in left if RS._s(r.get("severity")) == "高"]
        conds.append(("重要度「高」は再レビューで確認済み", not high and not open_high,
                      f"再レビューの前に完了 {len(high)} 件・残り {len(open_high)} 件" if high or open_high else "該当なし・確認済み"))
    else:
        conds.append(("重要度「高」は再レビューで確認済み", None, "前の形の台帳で分からない"))
    if "category" in have:
        miss = unregistered(pr)
        conds.append(("要望と確認の依頼は起票済み", not miss, f"番号の無い指摘 {len(miss)} 件" if miss else "該当なし・起票済み"))
    else:
        conds.append(("要望と確認の依頼は起票済み", None, "前の形の台帳で分からない"))
    if "spread" in have:
        sp = [r for r in live if RS._s(r.get("spread")) == "有"]
        miss = [r for r in sp if not RS._s(r.get("spread_to"))
                or RS._s((done.get(item_key(did, r)) or {}).get("spread_done")) != "済"]
        conds.append(("横展開先の直しが済", not miss, f"済でない指摘 {len(miss)} 件" if miss else "該当なし・済"))
    else:
        conds.append(("横展開先の直しが済", None, "前の形の台帳で分からない"))
    conds.append(_verdict_condition(pr, today))
    if any(ok is False for _, ok, _ in conds):
        return "満たさない", conds
    if any(ok is None for _, ok, _ in conds):
        return "分からない（前の形）", conds
    return "満たす", conds


def last_customer_round(pr: dict) -> int | None:
    if pr.get("shape") == RS.NEW_SHAPE:
        return None if pr.get("internal") else pr.get("round")
    types = RS.rtype_of(pr.get("log") or [])
    return max((n for n, t in types.items() if t == RS.CUSTOMER_TYPE), default=None)


def overdue_conditional(pr: dict, today=None) -> list[dict]:
    """客先の最後の回が条件つき合格で、閉じていない指摘が対応期限を過ぎているもの（条件を守れていないので完了にしない）。"""
    import datetime as dt
    n = last_customer_round(pr)
    if n is None or RS._s(((pr.get("verdicts") or {}).get(n) or {}).get("verdict")) != RS.VERDICTS[1]:
        return []
    today = RS._date(today) or dt.date.today()
    return [r for r in _live(pr) if RS._s(r.get("status")) not in RS.CLOSED and (due := RS._date(r.get("due"))) and due < today]


def _verdict_condition(pr: dict, today=None) -> tuple[str, bool | None, str]:
    name = "客先の最後の回の結論が合格"
    verdicts = pr.get("verdicts")
    if verdicts is None:
        return name, None, "前の形の台帳で分からない"
    n = last_customer_round(pr)
    if n is None:
        return name, False, "客先のレビューの回が無い"
    word = RS._s((verdicts.get(n) or {}).get("verdict"))
    if not word:
        return name, False, f"{n} 回目の結論が未記入"
    late = overdue_conditional(pr, today)
    if late:
        return name, False, f"{n} 回目は{word}（対応期限を過ぎた指摘 {len(late)} 件）"
    return name, word != RS.VERDICTS[2], f"{n} 回目は{word}"


# ---------------------------------------------------------------- 品質の指標
def logged_review_hours(*books: dict | None) -> float:
    """台帳の、作業が「レビュー」の工数の合計。"""
    return sum(RS._num(x.get("hours")) for b in books if b for x in b.get("log") or [] if RS._s(x.get("work")) == RS.WORK_REVIEW)


def legacy_review_hours(pr: dict) -> float:
    """前の形の台帳に書いてあるレビューの工数（ヘッダの欄。無ければ行の合計）。今の形はレビューの記録の行から出す。"""
    f = pr.get("fields") or {}
    if RS._s(f.get("review_h")):
        return RS._num(f.get("review_h"))
    return sum(RS._num(r.get("review_h")) for r in _live(pr))


def metrics(pr: dict, size: tuple[float, str] | None, crit: dict, today=None, inner: dict | None = None) -> dict:
    """品質の指標（設計 1.3）。出せない値は None。actions は打つ手。
    レビューの工数はレビューの記録の行から出す（無ければ前の形の台帳のヘッダと行の工数）。
    指摘効率（件数 ÷ レビューの工数）と 2 つの密度の式は IPA「続 定量的品質予測のススメ」のレビューの指標。
    inner は社内の台帳（内部レビューの指摘。pr は客先と回す台帳）。指標は両方の指摘を数え、inner の指摘は内部に数える。"""
    import datetime as dt
    today = RS._date(today) or dt.date.today()
    mine, theirs = _live(pr), _live(inner) if inner else []
    live = mine + theirs
    have = set(pr.get("keys") or []) | set((inner or {}).get("keys") or [])
    log = pr.get("log") or []
    n, unit = size if size else (None, "")
    fixed = [r for r in live if RS._s(r.get("policy")) == "修正する"]
    dev = [r for r in fixed if RS.ORIGIN.get(RS._s(r.get("cause"))) == "開発側"]
    out = {"size": n, "unit": unit, "fixed": len(fixed), "fixed_dev": len(dev) if {"policy", "cause"} <= have else None,
           "finding_density": None, "review_density": None, "efficiency": None, "review_h": None, "high": None, "internal_ratio": None,
           "causes": {}, "bias": [],
           "late": [], "actions": []}
    if n and out["fixed_dev"] is not None and live:
        out["finding_density"] = len(dev) / n
    hours = logged_review_hours(pr, inner) or legacy_review_hours(pr)
    if hours:
        out["review_h"] = hours
        out["efficiency"] = len(live) / hours
    if n and hours:
        out["review_density"] = hours / n
    if "severity" in have:
        out["high"] = sum(1 for r in live if RS._s(r.get("severity")) == "高")
    types = RS.rtype_of(log)   # 回は台帳ごとに 1 から振るので、社内の台帳の回と混ぜて引かない
    book = (RS.INTERNAL_TYPE if pr.get("internal") else RS.CUSTOMER_TYPE) if pr.get("shape") == RS.NEW_SHAPE else None
    kinds = [book or types.get(RS._round(r.get("round"))) for r in mine] + [RS.INTERNAL_TYPE] * len(theirs)
    n_in, n_out = kinds.count(RS.INTERNAL_TYPE), kinds.count(RS.CUSTOMER_TYPE)
    if n_in + n_out:
        out["internal_ratio"] = n_in / (n_in + n_out)
    causes: dict[str, int] = {}
    for r in fixed:
        c = RS._s(r.get("cause"))
        if c:
            causes[c] = causes.get(c, 0) + 1
    out["causes"] = causes
    total = sum(causes.values())
    if total >= crit["cause_min_count"]:
        out["bias"] = [(c, v / total) for c, v in causes.items() if v / total > crit["cause_share_max"]]
    for r in live:
        start = RS._date(r.get("raised"))
        end = RS._date(r.get("answered")) or (today if RS._s(r.get("status")) not in RS.CLOSED else None)
        if start and end and (end - start).days > crit["answer_days"]:
            out["late"].append((RS._s(r.get("no")), (end - start).days))
    hi = crit["finding_density_max"].get(unit)
    lo = crit["review_density_min"].get(unit)
    over = out["finding_density"] is not None and hi is not None and out["finding_density"] > hi
    if over:
        out["actions"].append("成果物の作り直しと再レビュー")
    if out["review_density"] is not None and lo is not None and out["review_density"] < lo and not over:
        out["actions"].append("レビューの不足の疑い")
    if out["high"]:
        out["actions"].append("再レビュー（重要度「高」あり）")
    if out["internal_ratio"] is not None and out["internal_ratio"] < crit["internal_ratio_min"]:
        out["actions"].append("内部レビューの見直し")
    if out["bias"]:
        out["actions"].append("再発防止（原因: " + "・".join(c for c, _ in out["bias"]) + "）")
    if out["late"]:
        out["actions"].append("回答の遅れの解消")
    return out
