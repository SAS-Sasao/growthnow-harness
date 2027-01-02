#!/usr/bin/env python3
"""common_check — アプリとして要る機能・共通の画面の抜けを横断で見つけ、問合せの候補（種類「提案」）にする（オーナー指摘 2026-12-20 夕）。

  uv run python tools/common_check.py list              # 抜けの一覧と、提案の状態（未提案・候補・問合せの番号と状態・除外）
  uv run python tools/common_check.py propose           # 未提案の抜けを shared/candidates/common-check.yaml に C-CC-NN で書く
  uv run python tools/common_check.py propose --dry-run

点検表は 2 つ: templates/checklists/common-functions.yaml（機能。CF-NN）と common-screens.yaml（画面。CS-NN）。
判定は tools/req_model.py（common_function_gaps・common_screen_gaps）。spec_check の V3・V4 と同じ答えになる。

二重に出さない: 問合せ一覧と候補のファイルの from_check に同じ項目があれば、提案済みとして飛ばす。
回答の後: 採用なら機能要件・画面一覧（非機能の項目は非機能要件）に足す（名前・説明が点検表の match に合わなければ、その行に common: [CF-NN]）。
不採用なら機能要件の YAML の functions_excluded（画面は screens_excluded）に {id, reason, inquiry: [INQ-NNN]} を書く。
番号（INQ-NNN）はいつもどおりリードが tools/inquiries.py merge で振る。
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import req_model as RM  # noqa: E402
import source_yaml as yaml  # noqa: E402

REQ = "docs/01-requirements"
FILES = {"fr": "03-system/functional-requirements.yaml", "nf": "03-system/nonfunctional-requirements.yaml",
         "br": "02-business/business-requirements.yaml", "infra": "04-plan/infra-policy.yaml",
         "inq": "shared/inquiries.yaml"}
CAND_DIR = "shared/candidates"
CAND_FILE = "shared/candidates/common-check.yaml"
PREFIX = "C-CC-"
HEADER = """# 共通の機能・画面の点検（tools/common_check.py propose）が書いた問合せの候補。種類は「提案」
# リードが tools/inquiries.py merge で INQ-NNN を振って問合せ一覧に足す（このファイルは消える）。
# 要らない候補はこの行を消し、機能要件の functions_excluded（画面は screens_excluded）に理由を書く（次から提案しない）
"""


def _load(p: pathlib.Path):
    if not p.exists():
        return None
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        return None


def load(root: pathlib.Path) -> dict:
    d = {k: _load(root / REQ / v) for k, v in FILES.items()}
    d["cands"] = [x for p in sorted((root / REQ / CAND_DIR).glob("*.yaml")) if (x := _load(p))]
    return d


def _checklist(path: pathlib.Path) -> dict[str, dict]:
    return {RM.norm(c.get("id")): c for c in RM.load_common_screens(path)}


def _screen_reason(fr: dict, c: dict, g: dict) -> tuple[str, list[str]]:
    """共通の画面の抜けが当てはまった理由の文と、当てはまった行の ID。"""
    screens = RM.live(RM.rows(fr, "screens"))
    rule = RM.norm(c.get("rule"))
    if g["where"]:
        return f"当てはまる業務: {g['where']}", []
    if rule == "if_words":
        words = RM.norm(c.get("words"))
        hit = [r for r in RM.live(RM.rows(fr)) + screens if re.search(words, " ".join(RM._strings(r)))]
        said = sorted({m.group(0) for r in hit for m in re.finditer(words, " ".join(RM._strings(r)))})
        return (f"要件に「{'」「'.join(said[:3])}」が出てくる（{'・'.join(RM._label(r) for r in hit[:3])}{' ほか' if len(hit) > 3 else ''}）",
                [RM.norm(r.get("id")) for r in hit][:8])
    if rule == "if_types":
        st = tuple(RM.as_list(c.get("when_types")))
        hit = [s for s in screens if RM.stype(s) in st]
        return f"{'・'.join(st)}の画面がある（{'・'.join(RM._label(s) for s in hit[:3])}）", [RM.norm(s.get("id")) for s in hit][:8]
    return f"画面が {len(screens)} 枚ある", []


def gaps(d: dict) -> list[dict]:
    """抜け（画面 CS と機能 CF）。提案の状態つき。返す: [{id, kind（画面/機能）, name, gap, ask, proposal, alternatives, reason, why, basis, stage, proposed}]"""
    fr = d.get("fr") or {}
    proposed = RM.proposed_checks(d.get("inq"), *d.get("cands", []))
    cs = _checklist(RM.COMMON_SCREENS)
    out = []
    for g in RM.common_screen_gaps(fr, d.get("br")):
        c = cs.get(g["id"], {})
        reason, basis = _screen_reason(fr, c, g)
        out.append({"id": g["id"], "kind": "画面", "name": g["name"], "gap": RM.norm(c.get("gap")) or f"{g['name']}の画面がありません",
                    "ask": RM.norm(c.get("ask")), "proposal": RM.norm(c.get("proposal")), "alternatives": [],
                    "reason": reason, "why": g["why"], "basis": basis, "stage": "要件", "proposed": proposed.get(g["id"], [])})
    for g in RM.common_function_gaps(fr, d.get("nf"), [x for x in (d.get("infra"),) if x]):
        c = _checklist(RM.COMMON_FUNCTIONS).get(g["id"], {})
        kind = {"非機能": "非機能", "両方": "機能と非機能"}.get(g["side"], "機能")
        out.append(g | {"kind": kind, "ask": RM.norm(c.get("ask")), "proposed": proposed.get(g["id"], [])})
    return out


def state(g: dict) -> str:
    return "・".join(f"{i}（{s}）" for i, s in g["proposed"]) if g["proposed"] else "未提案"


def cmd_list(root: pathlib.Path) -> int:
    gs = gaps(load(root))
    print("| 点検 | 種類 | 名前 | 当てはまった理由 | 提案 |\n|---|---|---|---|---|")
    for g in gs:
        print(f"| {g['id']} | {g['kind']} | {g['name']} | {g['reason']} | {state(g)} |")
    new = sum(1 for g in gs if not g["proposed"])
    print(f"common-check: 抜け {len(gs)} 件（未提案 {new} 件）。未提案は `uv run python tools/common_check.py propose` で問合せの候補にする")
    return 0


def candidate(g: dict, cid: str) -> dict:
    q = g["gap"] + "。" + (g["ask"] or "推す案でよいですか？")
    row = {"id": cid, "kind": "提案", "question": q, "proposal": g["proposal"]}
    if g["alternatives"]:
        row["alternatives"] = g["alternatives"]
    row["reason"] = f"{g['reason']}。{g['why']}" if g["why"] else g["reason"]
    row["blocks"] = g["basis"]
    row["stage"] = g["stage"]
    row["due"] = "TBD"
    row["from_check"] = [g["id"]]
    return row


def cmd_propose(root: pathlib.Path, dry: bool) -> int:
    d = load(root)
    new = [g for g in gaps(d) if not g["proposed"]]
    if not new:
        print("propose: 新しく提案する抜けは 0 件（抜けは提案済みか、除外に書いてある）")
        return 0
    p = root / REQ / CAND_FILE
    cur = _load(p) or {}
    items = [x for x in RM.rows(cur)]
    nxt = max((int(m.group(1)) for x in items if (m := re.fullmatch(rf"{PREFIX}(\d{{2,3}})", RM.norm(x.get("id"))))), default=0) + 1
    rows = []
    for g in new:
        rows.append(candidate(g, f"{PREFIX}{nxt:02d}"))
        nxt += 1
    print("| 候補 | 点検 | 問い |\n|---|---|---|")
    for r in rows:
        print(f"| {r['id']} | {r['from_check'][0]} | {r['question']} |")
    if dry:
        print(f"propose（dry-run）: {len(rows)} 件。書いていない")
        return 0
    body = yaml.safe_dump({"items": items + rows}, allow_unicode=True, sort_keys=False, width=1000)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(HEADER + body, encoding="utf-8")
    print(f"propose: {len(rows)} 件を {CAND_FILE} に書いた。リードが `uv run python tools/inquiries.py merge` で INQ を振る")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["list", "propose"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    root = pathlib.Path(a.root).resolve()
    return cmd_list(root) if a.cmd == "list" else cmd_propose(root, a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
