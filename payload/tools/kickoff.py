#!/usr/bin/env python3
"""kickoff — PJ 開始前の取り決め（docs/00-project/kickoff.yaml）の空の見本・問いの一覧・検査。

  uv run python tools/kickoff.py init        # 空の見本を置く（あれば何もしない）
  uv run python tools/kickoff.py questions   # 決めていない問いを点検表の順に出す（PJ 管理チーム /pm-team の壁打ち）
  uv run python tools/kickoff.py check [--release req] [--today YYYY-MM-DD]   # 指摘があれば 1 で終わる
  uv run python tools/kickoff.py show        # 取り決めの状態の一覧

問いと点検は templates/checklists/pj-kickoff.yaml（オーナー指摘 backlog 116・124・125）。
- 値の正は 1 か所: kickoff.yaml には PJ 管理ツール・会議ツールの既定・議事録の承認・レビューの返す期限・開発方式を書く。
  文書の置き場所（plan.yaml）・会議体と体制（stakeholders.yaml）・社内の見積（estimate.yaml）は、そちらの原本の値を読むだけ
- 合意の単位（agreements）ごとに 状態（未確認・確認中・合意・対象外）・合意した日・相手（役割）・合意の期限・問合せの番号・対象外の理由
- 検査（spec_check の PK。重さは templates/standards/check-levels.yaml）:
  PK1 必須の問いの値が無い・対象外の理由が無い・決める人に名前も部署も無い / PK2 合意の期限を過ぎた未合意 /
  PK3 値を読む原本が無い / PK4 社内だけの値（利益率・リスク費）が客先向けの文書に出る / PK5 アジャイルなのに契約前の確認の空き
"""
from __future__ import annotations

import argparse
import datetime
import pathlib
import re
import sys

import source_yaml as yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
FILE = "docs/00-project/kickoff.yaml"
CHECKLIST = "templates/checklists/pj-kickoff.yaml"
STATUSES = ("未確認", "確認中", "合意", "対象外")
DONE = ("合意", "対象外")
METHODS = ("ウォーターフォール", "アジャイル", "混在")
AGILE = ("アジャイル", "混在")
AGILE_OK = "済"   # 契約前の確認の結果で満たすとする値（NG・未は満たさない）
AGREEMENT_KEYS = ("status", "agreed_on", "agreed_with", "due", "inquiry", "reason")
ATTACH = "_kickoff"   # 原本の読み込み（render.sources）が PJ 計画の原本に添えるキー（PJ 計画書のコミュニケーションの節が読む）
MINUTES = (("author", "書く人"), ("within", "出す期限"), ("attach", "置き場所と知らせ方"), ("approver", "承認者"),
           ("approve_within", "承認の期限"), ("revise_within", "指摘があったときの再提出"), ("actions", "宿題の書き方"))


def load_checklist(root: pathlib.Path | None = None) -> dict:
    """案件の点検表（templates/checklists/pj-kickoff.yaml）、無ければ汎用版のもの。"""
    for base in ([root] if root else []) + [ROOT]:
        p = pathlib.Path(base) / CHECKLIST
        if p.exists():
            return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {}


def blank(cl: dict) -> dict:
    """空の見本。合意の単位は点検表の groups の全部。"""
    return {
        "meta": {"title": "PJ 開始前の取り決め", "renders_to": [{"doc": "DOC-P19", "part": str(i)} for i in range(1, len(CHAPTERS) + 1)]},
        "agreements": {g: {"status": "未確認", "agreed_on": "", "agreed_with": "", "due": "", "inquiry": "", "reason": ""}
                       for g in (cl.get("groups") or {})},
        "method": {"choice": "", "reason": "", "scope": "", "agile_checks": []},
        "tools": {"pm": {"name": "", "use": [], "owner": ""}, "meeting": {"name": "", "note": ""}},
        "minutes": {"author": "", "within": "", "attach": "", "approver": "", "approve_within": "", "revise_within": "",
                    "actions": ""},
        "review": {"notify": "", "within": "", "overdue": ""},
    }


HEAD = ("# PJ 開始前の取り決め（tools/kickoff.py。問いは templates/checklists/pj-kickoff.yaml）\n"
        "# 値の正は 1 か所: 文書の置き場所は plan.yaml、会議体と体制は stakeholders.yaml、社内の見積は estimate.yaml に書く（ここは状態だけ）\n"
        "# agreements の status: 未確認 / 確認中 / 合意 / 対象外（対象外は reason が要る）。due は合意の期限、inquiry は問合せの番号\n")


def init(root: pathlib.Path) -> pathlib.Path:
    p = pathlib.Path(root) / FILE
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(HEAD + yaml.safe_dump(blank(load_checklist(root)), allow_unicode=True, sort_keys=False), encoding="utf-8")
    return p


def load(root: pathlib.Path) -> dict:
    p = pathlib.Path(root) / FILE
    if not p.exists():
        return {}
    try:
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        return {"_broken": True, "_why": f"YAML の書き方の誤り: {str(e).splitlines()[0]}"}
    if d is None:
        return {}
    return d if isinstance(d, dict) else {"_broken": True, "_why": f"中身が辞書でなく{type(d).__name__}"}


def src_path(root: pathlib.Path, name: str) -> pathlib.Path | None:
    """ほかの原本の場所（docs/ の下で同じ名前の最初の 1 つ）。"""
    base = pathlib.Path(root) / "docs"
    hits = sorted(base.rglob(name)) if base.exists() else []
    return hits[0] if hits else None


def _dig(doc, path: str):
    cur = doc
    for k in [x for x in path.split(".") if x]:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def _read(root: pathlib.Path, name: str):
    p = src_path(root, name)
    if p is None:
        return None
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return {}


def value(root: pathlib.Path, doc: dict, key: str):
    """key の値。「ファイル名:節.項目」はその原本、ほかは kickoff.yaml の中。"""
    if ":" in key:
        name, _, path = key.partition(":")
        d = _read(root, name)
        return None if d is None else _dig(d, path)
    return _dig(doc, key)


# 値が無いのと同じに扱う語（独立レビュー S4。「未定」「TBD」を書いて埋めたことにしない）
PLACEHOLDERS = {"未定", "tbd", "検討中", "調整中", "未確定", "-", "－", "ー", "—", "―", "--"}
# 対象外の理由にならない語（理由の中身を見る。S4）。これに当たるか、短すぎる理由は PK1
NO_REASON = {"なし", "無し", "特になし", "特に無し", "不要", "社内", "対象外", "省略", "同上", "該当なし", "試し", "-"}
REASON_MIN = 6
MASKED = re.compile(r"^(P-\d+|\[メール\]|\[電話\])$")   # hooks H13 の伏せ字（名前の代わりに入れない）


def filled(v) -> bool:
    """値があるか。空白・未定などの語（PLACEHOLDERS）は無いのと同じ。並びと辞書は中に 1 つでも値があれば。"""
    if v is None or isinstance(v, bool):
        return False
    if isinstance(v, str):
        return bool(v.strip()) and v.strip().lower() not in PLACEHOLDERS
    if isinstance(v, list):
        return any(filled(x) for x in v)
    if isinstance(v, dict):
        return any(filled(x) for x in v.values())
    return True


def rate(v) -> float | None:
    """率（0.2 か "20%"）。読めなければ None。"""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    t = str(v or "").strip().replace("％", "%")
    try:
        return float(t[:-1]) / 100 if t.endswith("%") else float(t)
    except ValueError:
        return None


def _positive(v) -> bool:
    return (isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0) or (isinstance(v, str) and filled(v))


# 値の形（値はあるが形が違えば PK1）。キーは点検表の key
SHAPES = {
    "method.choice": (lambda v: _join(v) in METHODS, f"{'・'.join(METHODS)} のどれか"),
    "review.within": (_positive, "正の営業日の数か、期限の文"),
    "estimate.yaml:pricing.margin_rate": (lambda v: (r := rate(v)) is not None and 0 < r < 1, "0 より大きく 1 未満の小数（20% なら 0.2 か \"20%\"）"),
    "estimate.yaml:pricing.cost_ratio": (lambda v: (r := rate(v)) is not None and 0 < r <= 1, "0 より大きく 1 以下の小数（70% なら 0.7 か \"70%\"）"),
}


def _applies(item: dict, doc: dict) -> bool:
    when = item.get("when")
    return not when or str(_dig(doc, "method.choice") or "") in when


def _agreement(doc: dict, group: str) -> dict:
    a = (doc.get("agreements") or {}).get(group) if isinstance(doc.get("agreements"), dict) else None
    return a if isinstance(a, dict) else {}


def questions(doc: dict, cl: dict, root: pathlib.Path, *, all_items: bool = False) -> list[dict]:
    """決めていない問い（値が無く、単位が対象外でない）。all_items なら必須でない問いも。点検表の順。"""
    out = []
    for it in cl.get("items") or []:
        if not (it.get("required") or all_items) or not _applies(it, doc):
            continue
        if _agreement(doc, it.get("group", "")).get("status") == "対象外":
            continue
        if filled(value(root, doc, it.get("key", ""))):
            continue
        out.append(it)
    return out


def group_name(cl: dict, g: str) -> str:
    return str(((cl.get("groups") or {}).get(g) or {}).get("name") or g)


def _date(v) -> datetime.date | None:
    if isinstance(v, datetime.date):
        return v
    try:
        return datetime.date.fromisoformat(str(v).strip())
    except ValueError:
        return None


AUTO = "auto"


def check(doc: dict, cl: dict, root: pathlib.Path, *, today: str | None = None, release: str | None = None,
          private: bool | None | str = AUTO) -> list[tuple[str, str, str]]:
    """[(level, code, msg)]。level は warn か error か info（release を付けると PK1・PK2・PK3・PK5 もエラー）。
    private はリポジトリが非公開か（True・False・None は分からない）。既定は gh で確かめる（repo_private）。"""
    level = "error" if release else "warn"
    out: list[tuple[str, str, str]] = []
    if not doc:   # 名前の検査は取り決めの有無と切り離して、参画者の表があればいつも見る（独立レビュー T1）
        return [(level, "PK1", f"{FILE} が無いか空（tools/kickoff.py init で空の見本を置き、/pm-team の壁打ちで埋める）")] + name_findings(root, private)
    if doc.get("_broken"):
        return [(level, "PK1", f"{FILE} が YAML の辞書として読めない（{doc.get('_why', '形が違う')}）")] + name_findings(root, private)
    groups = cl.get("groups") or {}
    today_ = _date(today) or datetime.date.today()
    for g in groups:
        a = _agreement(doc, g)
        name, st = group_name(cl, g), a.get("status")
        if st not in STATUSES:
            out.append((level, "PK1", f"{name}: 合意の状態（agreements.{g}.status）が {'・'.join(STATUSES)} のどれでもない"))
        elif st == "対象外":
            r = _join(a.get("reason"))
            if not filled(r):
                out.append((level, "PK1", f"{name}: 対象外にした理由（agreements.{g}.reason）が無い"))
            elif r in NO_REASON or len(r) < REASON_MIN:
                out.append((level, "PK1", f"{name}: 対象外にした理由「{r}」に中身が無い（何を、なぜ決めないかを書く。agreements.{g}.reason）"))
        elif st == "合意":
            if not filled(a.get("agreed_with")):
                out.append((level, "PK1", f"{name}: 合意にしたが、合意した相手（agreements.{g}.agreed_with。役割か名前）が無い"))
            on = _date(a.get("agreed_on"))
            if on is None:
                out.append((level, "PK1", f"{name}: 合意にしたが、合意した日（agreements.{g}.agreed_on）が日付（YYYY-MM-DD）でない"
                                          f"（{a.get('agreed_on') or '空'}）"))
            elif on > today_:
                out.append((level, "PK1", f"{name}: 合意した日 {on.isoformat()} が今日より後（合意の前に合意にしない）"))
        elif not filled(a.get("due")):
            out.append((level, "PK1", f"{name}: {st}のまま合意の期限（agreements.{g}.due）が無い（期限を決め、問合せに起こして番号を書く）"))
    for g in groups:
        a = _agreement(doc, g)
        if not filled(a.get("due")):
            continue
        due = _date(a.get("due"))
        if due is None:
            out.append((level, "PK1", f"{group_name(cl, g)}: 合意の期限（agreements.{g}.due）が日付（YYYY-MM-DD）でない（{a.get('due')}）"))
        elif a.get("status") not in DONE and due < today_:
            inq = f"。問合せ {a['inquiry']}" if filled(a.get("inquiry")) else "。問合せの番号が無い（inquiries に起こして番号を書く）"
            out.append((level, "PK2", f"{group_name(cl, g)}: 合意の期限 {due.isoformat()} を過ぎたが {a.get('status') or '未確認'}{inq}"))
    choice = _join(_dig(doc, "method.choice"))
    if choice in AGILE and _agreement(doc, "method").get("status") != "対象外":
        done = {str(x.get("no")) for x in _dig(doc, "method.agile_checks") or [] if isinstance(x, dict) and _join(x.get("result")) == AGILE_OK}
        left = [a for a in cl.get("agile_checks") or [] if str(a.get("no")) not in done]
        if left:
            out.append((level, "PK5", f"KO.1.3 開発方式が{choice}なのに、契約前の確認の 9 項目のうち {len(left)} 項目の結果が{AGILE_OK}でない（"
                                      + "・".join(f"{a['no']} {a['item']}" for a in left) + "。method.agile_checks の no と result。"
                                      "NG のまま契約しない）"))
    missing_src: set[str] = set()
    open_ids = set()
    for it in questions(doc, cl, root):
        key = it.get("key", "")
        open_ids.add(it["id"])
        if key == "method.agile_checks":   # 9 項目の空きは PK5 が数える
            continue
        if ":" in key and src_path(root, key.partition(":")[0]) is None:
            missing_src.add(key.partition(":")[0])
            continue
        out.append((level, "PK1", f"{it['id']} {group_name(cl, it.get('group', ''))}: 未記入（{key}。空・未定・TBD などは未記入と同じ）。"
                                  "問いは tools/kickoff.py questions"))
    for it in cl.get("items") or []:   # 値はあるが形が違う
        key = it.get("key", "")
        if it["id"] in open_ids or key not in SHAPES or not _applies(it, doc) or _agreement(doc, it.get("group", "")).get("status") == "対象外":
            continue
        v = value(root, doc, key)
        ok, want = SHAPES[key]
        if filled(v) and not ok(v):
            out.append((level, "PK1", f"{it['id']} {group_name(cl, it.get('group', ''))}: 値 {v!r} の形が違う（{key} は{want}）"))
    if _agreement(doc, "members").get("status") != "対象外":
        for who in member_gaps(root):
            out.append((level, "PK1", f"KO.8 体制の参画者: 決めることのある {who} に名前も部署も無い（stakeholders.yaml の items の name と dept）"))
    out += name_findings(root, private)   # 参画者の単位を対象外にしても、公開のリポジトリの名前は見る
    for name in sorted(missing_src):
        out.append((level, "PK3", f"値を読む原本 {name} が無い（その原本を作ってから取り決めを書く）"))
    return out


def _join(v) -> str:
    if isinstance(v, list):
        return "・".join(str(x) for x in v if filled(x))
    return "" if v is None else str(v).strip()


def state(doc: dict, group: str) -> str:
    """合意の単位の状態（合意・対象外・未合意）。"""
    st = _agreement(doc, group).get("status")
    return st if st in DONE else "未合意"


def mark(doc: dict, group: str) -> str:
    """値に付ける印。合意していない単位の値は決まったことのように見せない（独立レビュー F1）。"""
    return "" if state(doc, group) == "合意" else "（未合意）"


def tool_rows(doc: dict) -> list[dict]:
    """使うツールの行（PJ 計画書のコミュニケーション・PJ 運営ガイドライン）。[{kind, name, use, owner}]。
    対象外の単位は出さず、合意していない単位はツールの名前に未合意の印を付ける。"""
    tl = doc.get("tools") if isinstance(doc.get("tools"), dict) else {}
    out = []
    for key, kind, g in (("pm", "PJ 管理ツール", "pm_tool"), ("meeting", "会議ツール", "meeting_tool")):
        x = tl.get(key) if isinstance(tl.get(key), dict) else {}
        if filled(x.get("name")) and state(doc, g) != "対象外":
            out.append({"kind": kind, "name": _join(x.get("name")) + mark(doc, g), "use": _join(x.get("use") or x.get("note")),
                        "owner": _join(x.get("owner"))})
    return out


def minutes_rows(doc: dict) -> list[dict]:
    """議事録の承認の行。[{item, rule}]。対象外なら無し、合意していなければ決めに未合意の印。"""
    m = doc.get("minutes") if isinstance(doc.get("minutes"), dict) else {}
    if state(doc, "minutes") == "対象外":
        return []
    return [{"item": lab, "rule": _join(m.get(k)) + mark(doc, "minutes")} for k, lab in MINUTES if filled(m.get(k))]


def review_rows(doc: dict) -> list[dict]:
    """成果物のレビューの期限の行（PJ 計画書のレビュー管理・PJ 運営ガイドライン）。[{item, rule}]。"""
    r = doc.get("review") if isinstance(doc.get("review"), dict) else {}
    if state(doc, "review") == "対象外":
        return []
    w = r.get("within")
    w = f"{w:g} 営業日以内" if isinstance(w, (int, float)) and not isinstance(w, bool) else _join(w)
    rows = [("提出の連絡", _join(r.get("notify"))), ("指摘を返す期限", w), ("期限を過ぎたとき", _join(r.get("overdue")))]
    return [{"item": k, "rule": v + mark(doc, "review")} for k, v in rows if filled(v)]


def meeting_tool(doc: dict) -> str:
    """会議ツールの既定（会議体の原本の tool が無い会議体に使う）。"""
    x = ((doc.get("tools") or {}).get("meeting") if isinstance(doc.get("tools"), dict) else None) or {}
    if not isinstance(x, dict) or not filled(x.get("name")) or state(doc, "meeting_tool") == "対象外":
        return ""
    return _join(x.get("name")) + mark(doc, "meeting_tool")


def approval_text(doc: dict) -> str:
    """議事録の承認の 1 文（会議体一覧の列）。承認者と期限・再提出。決めていない・対象外なら空。"""
    m = doc.get("minutes") if isinstance(doc.get("minutes"), dict) else {}
    if not filled(m.get("approver")) or state(doc, "minutes") == "対象外":
        return ""
    s = f"{_join(m.get('approver'))}が承認"
    if filled(m.get("approve_within")):
        s += f"（{_join(m.get('approve_within'))}）"
    if filled(m.get("revise_within")):
        s += f"。指摘は{_join(m.get('revise_within'))}に直して再提出"
    return s + mark(doc, "minutes")


def method_row(doc: dict) -> dict | None:
    """開発の方針の表の先頭の行（開発方式）。対象外か未記入なら None。"""
    m = doc.get("method") if isinstance(doc.get("method"), dict) else {}
    if not filled(m.get("choice")) or state(doc, "method") == "対象外":
        return None
    return {"item": "開発方式", "choice": _join(m.get("choice")) + mark(doc, "method"), "reason": _join(m.get("reason")),
            "scope": _join(m.get("scope")) or "全体"}


def place_rows(place) -> list[dict]:
    """文書の置き場所（plan.yaml の management.documents.place）。schemas.md の形は辞書、文字・並びも読む（独立レビュー S1）。"""
    if isinstance(place, dict):
        return [place] if filled(place) else []
    if isinstance(place, list):
        return [x if isinstance(x, dict) else {"name": str(x)} for x in place if filled(x)]
    return [{"name": str(place).strip()}] if filled(place) else []


# ---------------------------------------------------------------- 参画者の名前
# 参画者の表は stakeholders.yaml の items の 1 か所（name・side・dept・role・decides・period・meetings・contact）。
# ステークホルダー一覧・PJ 計画書の体制・会議体一覧の出る人はここから引く。決まりの文は .claude/rules/security.md の「人の名前」
NAMES_MARK = "fictional"   # 公開のリポジトリの試しの案件は架空の名前にし、stakeholders.yaml の meta.names にこの印を付ける
KEY_ROLE = re.compile(r"窓口|PM|責任者|決裁")


def _items(root_or_st) -> list[dict]:
    st = root_or_st if isinstance(root_or_st, dict) else (_read(root_or_st, "stakeholders.yaml") or {})
    return [x for x in (st.get("items") or [] if isinstance(st, dict) else []) if isinstance(x, dict)]


def has_name(it: dict) -> bool:
    return filled(it.get("name")) and not MASKED.match(str(it.get("name")).strip())


def unmarked_names(st) -> bool:
    """参画者の表に名前のある人が 1 人でもいて、架空の印（meta.names）が無いか。印は表に 1 つで、人の行の印は数えない。
    検査 PK6 と、Pages の公開の守り（build_pages.names_gap）が同じこの関数で決める。"""
    meta = st.get("meta") if isinstance(st, dict) and isinstance(st.get("meta"), dict) else {}
    return any(has_name(it) for it in _items(st if isinstance(st, dict) else {})) and str(meta.get("names") or "").strip() != NAMES_MARK


def person_name(it: dict) -> str:
    """表に出す名前。分からない人は空にせず「部署・役割（名前は未確認）」。"""
    if has_name(it):
        return _join(it.get("name"))
    who = "・".join(x for x in (_join(it.get("dept")), _join(it.get("role")) or _join(it.get("label"))) if x)
    if is_group(it):   # 人数のある集まり（営業 30 人など）は 1 人の名前を持たない
        return f"{who or _join(it.get('id'))}（{it.get('count')} 人）"
    return f"{who or _join(it.get('id'))}（名前は未確認）"


def is_group(it: dict) -> bool:
    c = it.get("count")
    return isinstance(c, int) and not isinstance(c, bool) and c > 1


def names_by_id(st) -> dict[str, str]:
    return {str(it.get("id")): person_name(it) for it in _items(st) if it.get("id")}


def visibility(root: pathlib.Path, run=None, env=None, asked: str = "") -> tuple[bool | None, str]:
    """リポジトリが非公開か（True・False・None は分からない）と、どう確かめたか・分からなかった理由と次の手。
    1. CI の event（GITHUB_EVENT_PATH）の repository.private（pull_request などの event にある。予定の実行の event には無い）
    2. 無ければ gh（gh_rest の api で repos/{repo} の visibility。CI では GH_TOKEN が要る）。asked（owner/name）を渡せば、そのリポジトリに聞く
    分からないときは公開とみなす（実名を公開に出したら戻せないため）。"""
    import json
    import os
    import gh_rest
    env = os.environ if env is None else env
    ev = env.get("GITHUB_EVENT_PATH")
    if ev:
        try:
            repo = (json.loads(pathlib.Path(ev).read_text(encoding="utf-8")) or {}).get("repository")
        except (OSError, ValueError):
            repo = None
        if isinstance(repo, dict) and isinstance(repo.get("private"), bool):
            return repo["private"], "CI の event の repository.private"
    try:
        got = gh_rest.api(pathlib.Path(root), run or gh_rest.sh, f"repos/{asked}" if asked else "repos/{repo}")
        vis = str((got or {}).get("visibility") or "").strip().upper() if isinstance(got, dict) else ""
        if vis in ("PRIVATE", "INTERNAL", "PUBLIC"):
            return vis != "PUBLIC", "gh の visibility"
        why = f"gh の答えに visibility が無い（{vis or '空'}）"
    except Exception as e:   # gh が無い・認証が無い・通信の失敗・リポジトリが分からない
        why = f"gh で聞けない（{str(e)[:80]}）"
    if env.get("GITHUB_ACTIONS"):
        nxt = ("CI の event に repository が無く" + ("、GH_TOKEN も渡っていない。workflow のこの段の env に GH_TOKEN: ${{ github.token }} を渡す"
                                                   if not (env.get("GH_TOKEN") or env.get("GITHUB_TOKEN")) else "、GH_TOKEN で聞いても答えが無い。トークンの権限を確かめる"))
    else:
        nxt = "手元では gh auth login で gh を使えるようにする（GH_TOKEN を渡してもよい）"
    return None, f"{why}。{nxt}"


def repo_private(root: pathlib.Path, run=None, env=None) -> bool | None:
    """リポジトリが非公開か（visibility の値だけ）。"""
    return visibility(root, run, env)[0]


EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?<![\w.-])(?:\+81[- ]?\d{1,4}|0\d{1,4})[-‐－ ]\d{1,4}[-‐－ ]\d{3,4}(?![\w.-])|(?<!\d)0[5-9]0\d{8}(?!\d)|(?<!\d)0\d{9}(?!\d)")


def contact_findings(root: pathlib.Path) -> list[tuple[str, str, str]]:
    """PK8 参画者の表と取り決めの原本にメールアドレス・電話番号がある（いつもエラー。指摘の文に番号を写さない）。"""
    out = []

    def walk(v, path):
        if isinstance(v, dict):
            for k, x in v.items():
                yield from walk(x, path + [str(k)])
        elif isinstance(v, list):
            for i, x in enumerate(v):
                yield from walk(x, path + [str(x.get("id")) if isinstance(x, dict) and x.get("id") else str(i)])
        elif isinstance(v, str) and (EMAIL.search(v) or PHONE.search(v)):
            yield ".".join(path)
    for name in ("stakeholders.yaml", FILE.split("/")[-1]):
        doc = _read(root, name)
        for where in walk(doc if isinstance(doc, (dict, list)) else {}, []):
            out.append(("error", "PK8", f"{name} の {where}: メールアドレスか電話番号が書いてある。連絡の手段の名前（会議ツール・課題管理簿など）だけにする"))
    return out


SH_FILE = "docs/01-requirements/02-business/stakeholders.yaml"   # 参画者の表の原本（指摘の文で書く場所を示す）


def name_findings(root: pathlib.Path, private=AUTO) -> list[tuple[str, str, str]]:
    """PK6 公開のリポジトリで架空の印の無い名前（いつもエラー）・PK7 決める人と窓口の名前が無い・伏せ字・所属（side）が無い（警告）、ほかの人は知らせ。PK8 メールアドレス・電話番号（いつもエラー）。"""
    st = _read(root, "stakeholders.yaml") or {}
    items = _items(st)
    out: list[tuple[str, str, str]] = []
    for it in items:
        who = _join(it.get("label")) or _join(it.get("role")) or _join(it.get("id"))
        key = filled(it.get("decides")) or bool(KEY_ROLE.search(_join(it.get("role"))))
        if filled(it.get("name")) and MASKED.match(str(it.get("name")).strip()):
            out.append(("warn", "PK7", f"KO.8 {who}: 名前が伏せ字（{it.get('name')}。hooks H13 が伏せた記号）。名前は PM が参画者の表に書く"))
        elif not has_name(it) and not is_group(it):
            out.append(("warn" if key else "info", "PK7",
                        f"KO.8 {who}: 名前が無い（{'決める人・窓口は名前が要る。問合せに起こし、期限を決める' if key else '部署と役割で出る'}）"))
    out += contact_findings(root)
    import org_layout
    for it in items:   # 所属は推さない（体制図・関係図の左右は side だけで決める。独立レビュー T2）
        v = str(it.get("side") or "").strip()
        if v and v not in org_layout.SIDES:   # 決まった 4 つの外の値（体制図・関係図のどの側にも置けない。backlog 466 の一部）
            who = _join(it.get("label")) or _join(it.get("role")) or _join(it.get("id"))
            out.append(("warn", "PK7", f"KO.8 {who}: 所属（side）の値「{v}」は書ける値でない。{SH_FILE} の items の {_join(it.get('id')) or who} の行の "
                                       f"side を {'・'.join(org_layout.SIDES)} のどれかにする"))
            continue
        if org_layout.side_of(it) == org_layout.UNSIDED:
            who = _join(it.get("label")) or _join(it.get("role")) or _join(it.get("id"))
            out.append(("warn", "PK7.所属", f"KO.8 {who}: 所属（side）が無い。{SH_FILE} の items の {_join(it.get('id')) or who} の行に "
                                          f"side: 発注元 か side: 開発側 を書く（案: side: {org_layout.side_or_guess(it)}。部署と役割から推した。"
                                          "無いと体制図の左右に出ず、図の下の「所属が未記入」の枠に出る）"))
    num = lambda it: n if isinstance(n := org_layout.count_of(it), int) else None   # noqa: E731
    who = lambda it: _join(it.get("label")) or _join(it.get("role")) or _join(it.get("id"))   # noqa: E731
    by = {_join(it.get("id")): it for it in items}
    for it in items:   # 内数の行（part_of）の元の行と、人数（count）
        say = lambda bad, fix, it=it: out.append(("warn", "PK7", f"KO.8 {who(it)}: {bad}。{SH_FILE} の items の {_join(it.get('id')) or who(it)} の行の {fix}"))   # noqa: E731
        if filled(it.get("count")) and num(it) is None:
            say(f"人数（count）の「{_join(it['count'])}」が数字でない（体制図には文字のまま出て、人数の合計には 1 人と数える）", "count に、数字だけを書く")
        elif has_name(it) and (num(it) or 0) > 1:
            say(f"名前のある行に人数（count）が {num(it)} 人とある（体制図には名前の 1 人だけが出る）", "count を消し、残りの人数は別の行に書く")
        if not filled(it.get("part_of")):
            continue
        of = _join(it.get("part_of"))
        up, n, most = by.get(of), num(it), num(by.get(of) or {})
        bad = ("part_of に ID を並びで書いている（元の行は 1 つだけ書ける。体制図では内数にならない）" if isinstance(it["part_of"], (list, dict)) else
               "part_of に自分の ID を書いている" if of == _join(it.get("id")) else f"part_of の「{of}」が参画者の表に無い" if up is None else
               f"part_of の「{of}」も内数の行である（内数の内数は書けない）" if filled(up.get("part_of")) else
               f"part_of の「{of}」の行に人数（数字の count）が無く、内数の {n} 人が何人のうちかが読めない" if n is not None and most is None else
               f"内数の {n} 人が、part_of の「{of}」の {most} 人より多い" if n is not None and n > most else "")
        if bad:
            say(bad, "part_of に、この人数を含む行の ID を 1 つだけ書く（元の行には人数を書く）")
    for i, up in by.items():
        mine = [num(it) if num(it) is not None else 1 for it in items if not isinstance(it.get("part_of"), (list, dict)) and _join(it.get("part_of")) == i and it is not up]
        if len(mine) > 1 and num(up) is not None and sum(mine) > num(up) >= max(mine):
            out.append(("warn", "PK7", f"KO.8 {who(up)}: part_of で「{i}」を指す {len(mine)} 行の人数の和が {sum(mine)} 人で、元の行の {num(up)} 人より多い。"
                                       f"{SH_FILE} の items の count か part_of を直す"))
    if unmarked_names(st):
        priv, how = visibility(root) if private == AUTO else (private, "呼び出しの指定")
        if priv is False:
            out.append(("error", "PK6", f"stakeholders.yaml: 公開のリポジトリ（{how}）に、架空の印の無い参画者の名前がある。"
                                        f"公開のリポジトリでは架空の名前にし、meta.names: {NAMES_MARK} を付ける（印は架空の人にだけ付ける）"))
        elif priv is not True:
            out.append(("error", "PK6", f"stakeholders.yaml: 参画者の名前があるが、リポジトリが非公開と確かめられない（{how}）。"
                                        f"確かめられるまで公開とみなして止める"))
    return out


def attach(srcs: dict) -> dict:
    """原本の読み込み（{相対パス: 中身}）で、PJ 計画の原本に添える（PJ 計画書の節が読む。原本は 1 つのまま）。
    取り決めがあれば ATTACH で添え、体制（team）の行には参画者の表の名前（name）を添える。"""
    k = srcs.get(FILE)
    k = k if isinstance(k, dict) and k and not k.get("_broken") else None
    st = next((d for r, d in srcs.items() if pathlib.PurePosixPath(r).name == "stakeholders.yaml" and isinstance(d, dict)), None)
    names = names_by_id(st) if st else {}
    for rel, doc in srcs.items():
        if pathlib.PurePosixPath(rel).name != "plan.yaml" or not isinstance(doc, dict) or doc.get("_broken"):
            continue
        new = dict(doc)
        if k:
            new[ATTACH] = k
        if names and isinstance(doc.get("team"), list):
            team = []
            for t in doc["team"]:
                ids = [str(x) for x in (t.get("who") if isinstance(t.get("who"), list) else [t.get("who")])] if isinstance(t, dict) else []
                got = [names[i] for i in ids if i in names]
                team.append({**t, "name": "・".join(got)} if got and not filled(t.get("name")) else t)
            new["team"] = team
        srcs[rel] = new
    return srcs


def member_gaps(root: pathlib.Path) -> list[str]:
    """決めることのある参画者で、名前（name）も部署（dept）も無い人の呼び名。"""
    out = []
    for it in _items(root):
        if filled(it.get("decides")) and not (has_name(it) or filled(it.get("dept"))):
            out.append(str(it.get("label") or it.get("role") or it.get("id") or "?"))
    return out


def _segments(p: pathlib.Path) -> list[tuple[str, bool]]:
    """生成物の文を、表の行・段落・行ごとに分ける（語と値が同じ所にあるかを見るため。独立レビュー S5）。
    返す: (文, その枚・シート・頁のどこかに「千円」と書いてあるか)。千円の表の升は数だけなので、単位は行の外にある。
    中を読めないときは例外（呼ぶ側が「確かめていない」と知らせる。空を返すと、値が無いのと同じに見える）。"""
    import zipfile
    if p.suffix == ".xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(p, read_only=True, data_only=True)
        out = []
        for ws in wb.worksheets:
            rows_ = [" ".join(str(c) for c in row if c is not None) for row in ws.iter_rows(values_only=True)]
            sen = any("千円" in r for r in rows_)
            out += [(r, sen) for r in rows_]
        return out
    if p.suffix == ".html":
        xml = p.read_text(encoding="utf-8", errors="ignore")
        pages = [re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", xml)]
        rows, para = r"(?is)<tr\b.*?</tr>", r"(?i)</(p|li|h\d|div|td|th|caption|dd|dt)>|<br\s*/?>|\n"
    else:
        with zipfile.ZipFile(p) as z:
            pages = [z.read(n).decode("utf-8", "ignore") for n in z.namelist()
                     if re.match(r"(ppt/slides/slide|word/document|ppt/notesSlides/)", n)]
        rows, para = r"(?s)<(?:a|w):tr\b.*?</(?:a|w):tr>", r"</(?:a|w):p>"
    out = []
    for xml in pages:
        sen = "千円" in re.sub(r"<[^>]+>", "", xml)
        found = re.findall(rows, xml)
        rest = re.sub(rows, "\n", xml)
        parts = found + re.split(para, rest)
        clean = (re.sub(r"\s+", " ", re.sub(r"&[a-z]+;|&#\d+;", " ", re.sub(r"<[^>]+>", " ", x or ""))).strip() for x in parts)
        out += [(x, sen) for x in clean if x]
    return out


def _thousand_res(v: int) -> tuple[int, re.Pattern]:
    """千円の表の升の数（単位の字が付かない）。返す: (千円の数, 式)。番号（INQ-250）や件数（250 件）の一部は数えない。"""
    ks = sorted({v // 1000, -(-v // 1000)})
    year = r"(?!/(?:0?[1-9]|1[0-2])(?!\d))"   # 「2027/01/01」の年は金額でない
    alt = "|".join(dict.fromkeys(x for k in ks for x in (re.escape(f"{k:,}"), str(k) + (year if 1900 <= k <= 2099 else ""))))
    return ks[0], re.compile(rf"(?<![\d,.A-Za-z])(?<![A-Za-z0-9]-)(?:{alt})(?![\d,.A-Za-z%％]|\s*[件名人日時分秒年月]|-[A-Za-z0-9])")


def _amount_res(v: int) -> list[re.Pattern]:
    """社内の金額 v の書き方（300,000 円・300000・300 千円・30 万円・0.3 百万円）。"""
    pats = [rf"(?<![\d,.]){re.escape(f'{v:,}')}(?![\d,])", rf"(?<![\d,.]){v}(?![\d,])"]
    for unit, div in (("千円", 1000), ("万円", 10000), ("百万円", 1000000)):
        x = v / div
        if x >= 0.1 and abs(x * 10 - round(x * 10)) < 1e-9:
            t = f"{x:,.1f}".rstrip("0").rstrip(".")
            pats.append(rf"(?<![\d,.]){re.escape(t)}\s*[（(]?{unit}")
    if v >= 1000:   # 生成物の金額は千円（estimate.sen。「2,353（千円）」）。計算で千円に切り上げた数と、切り捨てた数の両方を見る
        pats += [rf"(?<![\d,.]){re.escape(f'{k:,}')}\s*[（(]?千円" for k in sorted({v // 1000, -(-v // 1000)})]
    return [re.compile(x) for x in pats]


def _rate_res(r: float) -> re.Pattern:
    return re.compile(rf"(?<![\d.]){re.escape(f'{r * 100:g}')}\s*[%％]")


def _internal_docs(root: pathlib.Path) -> set[str]:
    """目録（docs/documents.yaml）で社内向け（audience 社内）の文書の ID。"""
    cat = pathlib.Path(root) / "docs" / "documents.yaml"
    try:
        docs = (yaml.safe_load(cat.read_text(encoding="utf-8")) or {}).get("documents") or [] if cat.exists() else []
    except yaml.YAMLError:
        return set()
    return {str(d.get("id")) for d in docs if isinstance(d, dict) and str(d.get("audience") or "") == "社内"}


DOC_ID = re.compile(r"DOC-[A-Z]+\d+(?:-[A-Z]+)?")


def exposure(root: pathlib.Path) -> list[tuple[str, str, str]]:
    """PK4 社内だけの値（利益率の言い方・予備費・リスクの積み・原価・提示額の目安・利益の金額と率）が、客先向けの生成物
    （deliverables/ の、名前が _ で始まるファイルとフォルダと、目録で社内向けの文書を除くもの）に出ている。見積の原本がある案件だけ。
    語と社内の値が同じ行（表の同じ行・同じ段落）にあればエラー（PK4。率はその率の語と並ぶときだけ）。語だけ（PK4.語）・社内の金額と率だけ（PK4.値）は警告
    （販売管理の案件では粗利が業務の語で、金額は偶然同じになりうる。独立レビュー S5）。"""
    import estimate
    est = _read(root, "estimate.yaml")
    if not isinstance(est, dict) or not est:
        return []
    base = sum(r["amount"] or 0 for r in estimate.plan_by_phase(est, _read(root, "plan.yaml") or {})) or None
    values = sorted(estimate.internal_values(est, base))
    pr = est.get("pricing") if isinstance(est.get("pricing"), dict) else {}
    # 率はその率の語と組で見る（予備費の率と同じ数が「粗利率 5% 未満は承認」のような業務の規則に出ても止めない。独立レビュー G2）
    rate_words: dict[float, set[str]] = {}
    for r, ws_ in ((rate(pr.get("margin_rate")), ("利益率", "粗利率", "粗利", "マージン")), (rate(pr.get("cost_ratio")), ("原価の割合", "原価"))):
        if r and 0 < r < 1:
            rate_words.setdefault(r, set()).update(ws_)
    for x in est.get("reserves") or []:
        if isinstance(x, dict) and (r := rate(x.get("ratio"))) and 0 < r < 1:
            rate_words.setdefault(r, set()).update(list(estimate.RESERVE_WORDS) + [str(x.get("name") or "").strip()])
    words = list(estimate.PRICE_WORDS) + list(estimate.RESERVE_WORDS)
    words += [str(x.get("name")).strip() for x in est.get("reserves") or [] if isinstance(x, dict) and filled(x.get("name"))]
    words = list(dict.fromkeys(w for w in words if w))
    amount_res = [(v, _amount_res(v), _thousand_res(v)) for v in values]
    rate_res = [(r, _rate_res(r), {w for w in ws_ if w}) for r, ws_ in rate_words.items()]
    internal = _internal_docs(root)
    out_dir = pathlib.Path(root) / "deliverables"
    res = []
    for p in sorted(out_dir.rglob("*")) if out_dir.is_dir() else []:
        if not p.is_file() or p.suffix not in (".html", ".pptx", ".docx", ".xlsx") or p.name.startswith(("_", "~$")):
            continue
        rel = p.relative_to(out_dir)
        if any(x.startswith("_") for x in rel.parts[:-1]) or set(DOC_ID.findall(rel.as_posix())) & internal:
            continue
        both, only_w, only_v = [], [], []
        try:
            segments = _segments(p)
        except MemoryError:
            raise
        except Exception as e:   # noqa: BLE001  壊れた文書・別の形式
            res.append(("error", "PK4", f"deliverables/{rel.as_posix()}: 中を読めないので、社内だけの値が出ていないかを確かめていない"
                                        f"（{type(e).__name__}）。作り直すか、要らないファイルなら移す"))
            continue
        for seg, sen in segments:
            ws = [w for w in words if w in seg]
            # 千円の表の升の数は、値付けの語と同じ行なら小さくても数え、語が無ければ 4 桁以上だけ知らせる（小さい数は偶然が多い）
            vs = [f"{v:,}" for v, rs, (k, bare) in amount_res
                  if any(r.search(seg) for r in rs) or (sen and (ws or k >= 1000) and bare.search(seg))]
            rs_hit = [(r, own) for r, rr, own in rate_res if rr.search(seg)]
            paired = [f"{r * 100:g}%" for r, own in rs_hit if any(w in seg for w in own)]   # 率とその率の語が同じ行
            if (ws and vs) or paired:
                both.append(f"「{seg[:40]}」（{'・'.join(dict.fromkeys(ws + vs + paired))}）")
            else:
                only_w += [w for w in ws if w in estimate.PRICE_WORDS]
                only_v += vs + [f"{r * 100:g}%" for r, _ in rs_hit]
        where = f"deliverables/{rel.as_posix()}"
        if both:
            res.append(("error", "PK4", f"{where}: 客先向けの文書に社内だけの値が出ている（{'・'.join(dict.fromkeys(both))}）。"
                                        "利益率・原価・予備費とリスクの積みは社内用の見積内訳（DOC-P90）にだけ出す"))
            continue
        if only_w:
            res.append(("warn", "PK4.語", f"{where}: 社内の値付けの語（{'・'.join(dict.fromkeys(only_w))}）が出ている。業務の語なら"
                                          "フェーズゲートの前に残す理由を書く（社内の値は同じ行に無い）"))
        if only_v:
            res.append(("warn", "PK4.値", f"{where}: 社内だけの金額・率と同じ数（{'・'.join(dict.fromkeys(only_v))}）が出ている。偶然なら"
                                          "フェーズゲートの前に残す理由を書く（社内の値付けの語は同じ行に無い）"))
    return res


# ---------------------------------------------------------------- PJ 運営ガイドライン（社内向けの HTML。目録の章ごとに 1 つずつ）
# 章立ては、実務の PJ 運営ガイド（体制・進め方・文書管理・コミュニケーション・レビュー・ツール）の章のうち、開始前の取り決めで決まるもの。
# 値は原本から引くだけ（取り決め・PJ 計画の文書の置き場所・会議体の原本）。ほかの運営の決め事は PJ 計画書の第 4 部を参照する
CHAPTERS = (("method", "開発方式と進め方"), ("tools", "使うツール"), ("documents", "文書の置き場所"), ("meetings", "会議体と議事録"),
            ("review", "成果物のレビュー"), ("agreements", "取り決めの合意の状態"))
NOT_YET = "まだ決めていない（PJ 開始前の取り決めの原本 {f} の {k}。PJ 管理チームの壁打ちで決める）"
SOURCE_RULE = ("文書の原本（要件・設計・計画の YAML）は Git のリポジトリが正で、共有の場に置く Excel・PowerPoint・PDF は原本から作った生成物である。"
               "共有の場の文書に入った指摘や直しは原本に戻して作り直す。WBS も原本（PJ 計画の wbs）が正で、"
               "共有の場の WBS の Excel を直したときは開発側の PM が原本に戻す")


def _empty(esc, s: str) -> str:
    return f'<p class="empty">{esc(s)}</p>'


def guide_html(keys: list[str], doc: dict, data: dict, esc, table) -> str:
    """PJ 運営ガイドラインの章の本文（見出しは目録の章の名前）。keys は章のキー（CHAPTERS）。data は原本（stem → 中身）。"""
    out = []
    data = data if isinstance(data, dict) else {}
    plan = data.get("plan") if isinstance(data.get("plan"), dict) else {}
    st = data.get("stakeholders") if isinstance(data.get("stakeholders"), dict) else {}
    for k in keys:
        if k == "method":
            m = doc.get("method") if isinstance(doc.get("method"), dict) else {}
            if not filled(m.get("choice")):
                out.append(_empty(esc, NOT_YET.format(f=FILE, k="method")))
                continue
            s = f"開発方式は{_join(m.get('choice'))}とする{mark(doc, 'method')}。理由: {_join(m.get('reason')) or '—'}"
            if filled(m.get("scope")):
                s += f"。アジャイルで進める範囲: {_join(m.get('scope'))}"
            out.append(f"<p>{esc(s)}</p>")
            checks = {str(x.get("no")): x for x in m.get("agile_checks") or [] if isinstance(x, dict)}
            if _join(m.get("choice")) in AGILE:
                out.append(table([{"番号": a["no"], "契約前の確認": a["item"], "結果": _join((checks.get(str(a["no"])) or {}).get("result")) or "—",
                                   "記録": _join((checks.get(str(a["no"])) or {}).get("note"))} for a in load_checklist().get("agile_checks") or []]))
            out.append(f"<p>{esc('工程・入口と出口・環境は PJ 計画書の第 5 部（開発計画）に従う')}</p>")
        elif k == "tools":
            rows = tool_rows(doc)
            out.append(table([{"区分": r["kind"], "ツール": r["name"], "使い方": r["use"], "環境": r["owner"]} for r in rows]) if rows
                       else _empty(esc, NOT_YET.format(f=FILE, k="tools")))
        elif k == "documents":
            mg = plan.get("management") if isinstance(plan.get("management"), dict) else {}
            place = (mg.get("documents") or {}).get("place") if isinstance(mg.get("documents"), dict) else None
            rows = place_rows(place)
            out.append(table([{"共有の場": r.get("name"), "置き場所": r.get("where"), "置き方": r.get("how"), "知らせ方": r.get("notify")}
                              for r in rows]) if rows else _empty(esc, "まだ決めていない（PJ 計画の management.documents.place）"))
            out.append(f"<p>{esc(SOURCE_RULE)}</p>")
        elif k == "meetings":
            ms = [m for m in st.get("meetings") or [] if isinstance(m, dict)]
            tool = meeting_tool(doc)
            out.append(table([{"会議体": m.get("name"), "頻度": m.get("frequency") or m.get("cadence"), "会議ツール": m.get("tool") or tool,
                               "議事録の置き場所": m.get("minutes")} for m in ms]) if ms
                       else _empty(esc, "まだ決めていない（会議体の原本 stakeholders.yaml の meetings）"))
            mr = minutes_rows(doc)
            out.append(table([{"議事録": r["item"], "決め": r["rule"]} for r in mr]) if mr
                       else _empty(esc, NOT_YET.format(f=FILE, k="minutes")))
        elif k == "review":
            rows = review_rows(doc)
            if not rows:
                out.append(_empty(esc, NOT_YET.format(f=FILE, k="review")))
                continue
            out.append(table([{"項目": r["item"], "決め": r["rule"]} for r in rows]))
            out.append(f"<p>{esc('指摘の記録と直し方は PJ 計画書の第 4 部（客先レビューの指摘）に従う')}</p>")
        elif k == "agreements":
            ag = doc.get("agreements") if isinstance(doc.get("agreements"), dict) else {}
            names = {g: (v or {}).get("name", g) for g, v in (load_checklist().get("groups") or {}).items()}
            out.append(table([{"取り決め": names.get(g, g), "状態": a.get("status"), "合意した日": a.get("agreed_on"),
                               "相手": a.get("agreed_with"), "合意の期限": a.get("due"), "問合せ": a.get("inquiry"),
                               "対象外の理由": a.get("reason")} for g, a in ag.items() if isinstance(a, dict)]))
    return "".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["init", "questions", "check", "show"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--release")
    ap.add_argument("--today")
    ap.add_argument("--all", action="store_true", help="questions: 必須でない問いも出す")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    cl = load_checklist(root)
    if a.cmd == "init":
        p = init(root)
        print(f"取り決めの原本: {p.relative_to(root).as_posix()}")
        return 0
    doc = load(root)
    if a.cmd == "questions":
        qs = questions(doc, cl, root, all_items=a.all)
        for q in qs:
            print(f"{q['id']}\t{group_name(cl, q.get('group', ''))}\t{q.get('question', '')}")
        print(f"決めていない問い: {len(qs)} 件")
        return 0
    if a.cmd == "show":
        for g in cl.get("groups") or {}:
            ag = _agreement(doc, g)
            print(f"{group_name(cl, g)}\t{ag.get('status', '')}\t{ag.get('agreed_on', '')}\t{ag.get('due', '')}\t{ag.get('inquiry', '')}")
        return 0
    res = check(doc, cl, root, today=a.today or datetime.date.today().isoformat(), release=a.release) + exposure(root)
    for lv, code, msg in res:
        print(f"{ {'error': 'エラー', 'warn': '警告'}.get(lv, '知らせ')}\t{code}\t{msg}")
    stop = [x for x in res if x[0] != "info"]
    print(f"取り決めの検査: {len(stop)} 件（知らせ {len(res) - len(stop)} 件）")
    return 1 if stop else 0   # 原本が無い・空・読めないときも PK1 で 1（独立レビュー F2）


if __name__ == "__main__":
    sys.exit(main())
