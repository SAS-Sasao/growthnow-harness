#!/usr/bin/env python3
"""wbs_uid — 作業の行（plan.yaml の wbs.items）・大日程のフェーズの行（master_schedule.phases）・区切りの行（milestones）に、変わらない印 uid を振る。

計画の見直し（tools/plan_review.py）は、版と版の間で同じ作業・同じフェーズ・同じ区切りかを uid だけで見分ける。名前・番号・日・並びを直しても、uid が同じなら同じ物である。

- 空の行だけに振る。人は書かず、直さない。行を写して足すときは uid を消す（重なると plan_review.py check の PV11 が止める）
- 形は、作業が w- と 16 進の 8 桁、フェーズが p- と、区切りが m- と 16 進の 8 桁。くじで決めるので、別の枝で足した行とも重ならない
- 一度使った印は、行を消しても使い回さない（今の計画のほか、計画の版の写しと見直しの記録に残る印も避ける）
- 見直しを始めていない案件（docs/00-project/plan-reviews.yaml が無い）には振らない
- 始めの計画を承認した後は、フェーズの空の行に黙って振らない（落ちた印かもしれない）。人が uid に「新しいフェーズ」と書いた行だけを、新しい印に置き換える

命令は無い。plan_review.py の init と propose が stamp を、WBS に行を足す道具が書いた後に keep を呼ぶ。
"""
from __future__ import annotations

import pathlib
import re
import secrets
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import source_yaml as yaml  # noqa: E402

PLAN = "docs/01-requirements/04-plan/plan.yaml"
FILE = "docs/00-project/plan-reviews.yaml"
COPIES = "docs/00-project/plan-baselines"
KINDS = {"w": ("wbs", "items"), "p": ("master_schedule", "phases"), "m": ("milestones",)}   # 印の頭の字 → 行の並びの場所
LISTS = {"w": "作業の一覧", "p": "大日程のフェーズ", "m": "区切り"}
NEW_PHASE = "新しいフェーズ"   # 承認した計画がある案件で、足したフェーズの uid に人が書く語
_USED = re.compile(r"\b[wpm]-[0-9a-f]{8}\b")


def started(root: pathlib.Path) -> bool:
    return (root / FILE).exists()


def settled(root: pathlib.Path) -> bool:
    """承認して基準にした計画の版があるか。"""
    doc = yaml.safe_load((root / FILE).read_text(encoding="utf-8")) if started(root) else None
    return any(isinstance(r, dict) and _s(r.get("based_on")) for r in (doc.get("reviews") if isinstance(doc, dict) else None) or [])


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def rows_of(plan: dict, kind: str) -> list:
    v = plan
    for key in KINDS[kind]:
        v = v.get(key) if isinstance(v, dict) else None
    return v if isinstance(v, list) else []


def label(kind: str, i: int, x: dict) -> str:
    """どの行かを人に言う名前。"""
    names = [_s(x.get(k)) for k in (("task", "deliverable") if kind == "w" else ("id", "name"))]
    return f"{LISTS[kind]}の {i + 1} 行目「{'・'.join(n for n in names if n) or '名前なし'}」"


def bare(plan: dict) -> list[tuple[str, int, dict]]:
    """まだ印の無い行 [(種類, 何行目か, 行)]。フェーズは「新しいフェーズ」と書いた行も入る。"""
    return [(k, i, x) for k in KINDS for i, x in enumerate(rows_of(plan, k)) if isinstance(x, dict) and (not _s(x.get("uid")) or k == "p" and _s(x["uid"]) == NEW_PHASE)]


def blanks(plan: dict) -> list[str]:
    """uid の無い行を言う文。"""
    return [f"{label(*row)}に uid が無い" for row in bare(plan)]


def doubles(plan: dict) -> list[str]:
    """同じ uid を持つ行を言う文。"""
    seen: dict[str, list[str]] = {}
    for k in KINDS:
        for i, x in enumerate(rows_of(plan, k)):
            if isinstance(x, dict) and _s(x.get("uid")) not in ("", NEW_PHASE):
                seen.setdefault(_s(x["uid"]), []).append(label(k, i, x))
    return [f"uid {u} が {'と、'.join(at)}で重なっている" for u, at in seen.items() if len(at) > 1]


def hidden(plan: dict) -> dict:
    """人が読む物を作るときの計画: 印を外した写し（原本の中身を項目の全部で出す文書があるため）。"""
    if not isinstance(plan, dict):
        return plan
    out = dict(plan)
    for kind, (top, *key) in KINDS.items():
        if rows := [{a: b for a, b in r.items() if a != "uid"} if isinstance(r, dict) else r for r in rows_of(plan, kind)]:
            out[top] = {**plan[top], key[0]: rows} if key else rows
    return out


def _draw() -> str:
    return secrets.token_hex(4)


def _node(node, *path):
    for key in path:
        node = next((v for k, v in node.value if k.value == key), None) if isinstance(node, yaml.MappingNode) else None
    return node


def _edit(text: str, row, uid: str, nl: str) -> tuple[int, int, str]:
    """1 行に印を書く直し: (始め, 終わり, 入れる字)。ほかの字は変えない。"""
    held = next(((k, v) for k, v in row.value if k.value == "uid"), None)
    if held:   # 欄だけがある
        a, b = held[1].start_mark.index, held[1].end_mark.index
        if b > a:
            return a, b, uid
        at = text.index(":", held[0].end_mark.index) + 1
        return at, at + bool(re.match(r" [,}]", text[at:at + 2])), f" {uid}"
    if row.flow_style:
        at = row.value[-1][1].end_mark.index
        return at, at, f", uid: {uid}"
    for k, v in row.value:   # 1 行で終わる欄の、次の行
        if isinstance(v, yaml.ScalarNode) and v.style not in ("|", ">") and k.start_mark.line == v.end_mark.line:
            end = text.find("\n", v.end_mark.index)
            if end < 0:
                return len(text), len(text), f"{nl}{' ' * k.start_mark.column}uid: {uid}"
            return end + 1, end + 1, f"{' ' * k.start_mark.column}uid: {uid}{nl}"
    k = row.value[0][0]
    return k.start_mark.index, k.start_mark.index, f"uid: {uid}{nl}{' ' * k.start_mark.column}"


def _insert(text: str, edits: list[tuple[int, int, str]]) -> str:
    out, at = [], 0
    for a, b, new in sorted(edits):
        out += [text[at:a], new]
        at = b
    return "".join([*out, text[at:]])


def draw(root: pathlib.Path, kind: str, n: int) -> list[str]:
    """まだどこにも使っていない印を n 個。"""
    files = [root / PLAN, root / FILE, *sorted((root / COPIES).glob("*.yaml"))]
    used, out = set(_USED.findall("\n".join(p.read_text(encoding="utf-8") for p in files if p.exists()))), []
    while len(out) < n:
        if (u := f"{kind}-{_draw()}") not in used:
            used.add(u)
            out.append(u)
    return out


def _unfit(text: str, plan: dict, todo: list[tuple[str, int]]) -> str:
    """印を振れない書き方の行を言う文。1 行に uid が 2 つある（後ろだけが読まれる）・YAML の別名で書いた行（1 か所を直すと、ほかも変わる）。"""
    rows = [(k, i, x) for k in KINDS for i, x in enumerate(rows_of(plan, k)) if isinstance(x, dict)]
    tree = yaml.compose(text) if todo or len(re.findall(r"\buid *:", text)) > sum("uid" in x for *_, x in rows) else None
    nodes = [(k, i, x, _node(tree, *KINDS[k]).value[i]) for k, i, x in rows] if tree else []
    for k, i, x, node in nodes:
        if isinstance(node, yaml.MappingNode) and sum(a.value == "uid" for a, _ in node.value) > 1:
            return f"{label(k, i, x)}に uid が 2 つある。正しい方だけを残す"
    at: dict[int, int] = {}
    for k, i, x, node in nodes:
        at[id(node)] = at.get(id(node), 0) + 1
        if at[id(node)] > 1 and (k, i) in todo:
            return f"YAML の別名（*）で書いた行があり、uid を振れない: {label(k, i, x)}。別名をやめ、行の中身を書く"
    return ""


def stamp(root: pathlib.Path, phases: bool = True) -> list[str]:
    """空の行に uid を振って plan.yaml に書き、振った印を返す。空の行が無ければ何も書かない。読み直して、uid のほかが変わっていれば書かずに ValueError。phases が False なら、フェーズは「新しいフェーズ」と書いた行だけに振る。"""
    path = root / PLAN
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        text = f.read()
    plan = yaml.safe_load(text)
    todo = [(k, i) for k, i, x in bare(plan) if x and (phases or k == "w" or _s(x.get("uid")))]
    if why := _unfit(text, plan, todo):
        raise ValueError(f"{why}（{PLAN}。何も書いていない）")
    if not todo:
        return []
    tree, nl, edits = yaml.compose(text), "\r\n" if "\r\n" in text else "\n", []
    made = [u for kind in KINDS for u in draw(root, kind, sum(k == kind for k, _ in todo))]
    for (k, i), uid in zip(todo, made):
        rows_of(plan, k)[i]["uid"] = uid
        edits.append(_edit(text, _node(tree, *KINDS[k]).value[i], uid, nl))
    new = _insert(text, edits)
    try:
        same = yaml.safe_load(new) == plan
    except yaml.YAMLError:
        same = False
    if not same:
        raise ValueError(f"uid を振れない行がある（{PLAN} の書き方を確かめる。何も書いていない）")
    with path.open("w", encoding="utf-8", newline="") as f:
        f.write(new)
    return made


def keep(root: pathlib.Path) -> list[str]:
    """計画の見直しを始めた案件なら、足した行に uid を振る（WBS に行を足す道具が、書いた後に呼ぶ）。承認した計画があれば、空のフェーズはそのままにする（plan_review.py check が聞く）。"""
    if not started(root):
        return []
    try:
        return stamp(root, phases=not settled(root))
    except ValueError as e:
        print(f"  {e}")
        return []
