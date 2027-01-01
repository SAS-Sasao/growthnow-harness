#!/usr/bin/env python3
"""wbs_uid — 作業の行（plan.yaml の wbs.items）と大日程のフェーズの行（master_schedule.phases）に、変わらない印 uid を振る。

計画の見直し（tools/plan_review.py）は、版と版の間で同じ作業・同じフェーズかを uid だけで見分ける。名前・番号・日・並びを直しても、uid が同じなら同じ物である。

- 空の行だけに振る。人は書かず、直さない。行を写して足すときは uid を消す（重なると plan_review.py check の PV11 が止める）
- 形は、作業が w- と 16 進の 8 桁、フェーズが p- と 16 進の 8 桁。くじで決めるので、別の枝で足した行とも重ならない
- 一度使った印は、行を消しても使い回さない（今の計画のほか、計画の版の写しと見直しの記録に残る印も避ける）
- 見直しを始めていない案件（docs/00-project/plan-reviews.yaml が無い）には振らない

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
KINDS = {"w": ("wbs", "items"), "p": ("master_schedule", "phases")}   # 印の頭の字 → 行の並びの場所
_USED = re.compile(r"\b[wp]-[0-9a-f]{8}\b")


def started(root: pathlib.Path) -> bool:
    return (root / FILE).exists()


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def rows_of(plan: dict, kind: str) -> list:
    top, key = KINDS[kind]
    v = plan.get(top) if isinstance(plan, dict) else None
    v = v.get(key) if isinstance(v, dict) else None
    return v if isinstance(v, list) else []


def label(kind: str, i: int, x: dict) -> str:
    """どの行かを人に言う名前。"""
    names = [_s(x.get(k)) for k in (("task", "deliverable") if kind == "w" else ("id", "name"))]
    return f"{'作業の一覧' if kind == 'w' else '大日程のフェーズ'}の {i + 1} 行目「{'・'.join(n for n in names if n) or '名前なし'}」"


def blanks(plan: dict) -> list[str]:
    """uid の無い行を言う文。"""
    return [f"{label(k, i, x)}に uid が無い" for k in KINDS for i, x in enumerate(rows_of(plan, k)) if isinstance(x, dict) and not _s(x.get("uid"))]


def doubles(plan: dict) -> list[str]:
    """同じ uid を持つ行を言う文。"""
    seen: dict[str, list[str]] = {}
    for k in KINDS:
        for i, x in enumerate(rows_of(plan, k)):
            if isinstance(x, dict) and _s(x.get("uid")):
                seen.setdefault(_s(x["uid"]), []).append(label(k, i, x))
    return [f"uid {u} が {'と、'.join(at)}で重なっている" for u, at in seen.items() if len(at) > 1]


def hidden(plan: dict) -> dict:
    """人が読む物を作るときの計画: 印を外した写し（原本の中身を項目の全部で出す文書があるため）。"""
    if not isinstance(plan, dict):
        return plan
    return {k: ({**v, KINDS[x][1]: [{a: b for a, b in r.items() if a != "uid"} if isinstance(r, dict) else r for r in rows_of(plan, x)]}
                if (x := next((c for c, (top, _) in KINDS.items() if top == k), "")) and rows_of(plan, x) else v) for k, v in plan.items()}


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


def stamp(root: pathlib.Path) -> list[str]:
    """空の行に uid を振って plan.yaml に書き、振った印を返す。空の行が無ければ何も書かない。読み直して、uid のほかが変わっていれば書かずに ValueError。"""
    path = root / PLAN
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        text = f.read()
    plan = yaml.safe_load(text)
    todo = [(k, i) for k in KINDS for i, x in enumerate(rows_of(plan, k)) if isinstance(x, dict) and x and not _s(x.get("uid"))]
    if not todo:
        return []
    others = [root / FILE, *sorted((root / COPIES).glob("*.yaml"))]
    used = set(_USED.findall("\n".join([text, *(p.read_text(encoding="utf-8") for p in others if p.exists())])))
    tree, nl, made, edits = yaml.compose(text), "\r\n" if "\r\n" in text else "\n", [], []
    for k, i in todo:
        uid = next(u for u in iter(lambda: f"{k}-{_draw()}", None) if u not in used)
        used.add(uid)
        made.append(uid)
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
    """計画の見直しを始めた案件なら、足した行に uid を振る（WBS に行を足す道具が、書いた後に呼ぶ）。"""
    if not started(root):
        return []
    try:
        return stamp(root)
    except ValueError as e:
        print(f"  {e}")
        return []
