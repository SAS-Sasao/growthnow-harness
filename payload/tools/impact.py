#!/usr/bin/env python3
"""impact — 2 つの版の原本の YAML を ID ごとに比べ、変わった ID と、それを参照している下流を出す（改訂の入口が使う）。

  python tools/impact.py                          # 前回の設計チームが読んだ要件の版（実行の記録の read_versions.req）と作業ツリーを比べる。
                                                  # 記録が無ければ最新のフェーズゲートのタグ（req/* か spec/*）
  python tools/impact.py --from 1a2b3c4           # コミットの SHA（前回の read_versions.req）でもタグでも比べられる
  python tools/impact.py --from req/v1 --to req/v2
  python tools/impact.py --json
  python tools/impact.py --from req/v1 --to req/v2 --ids FN-012,BR-003   # 指定した ID だけ下流をたどる

- 比べるもの: docs/00-project/decisions.yaml・docs/01-requirements/・docs/02-design/・specs/design/・specs/unit/ の YAML
- 下流: 外部キー（spec_check の REF_KEYS）・同じ ID を引き継いで広げる設計のファイル・Gherkin のタグ・単体テスト仕様の from
- 段: 決定 → 要件 → 設計 → 受け入れ（Gherkin）→ 単体テスト仕様。下流は段をまたいでたどる（推移的）
- 要件のタグは任意（2026-12-21 オーナー決定）。設計チームはタグを待たずに要件の原本を読み、読んだコミットの SHA を
  実行の記録（docs/00-project/runs/*-design.yaml）の read_versions.req に残す。改訂の差はその SHA から取る
終了コード: 比べる版が無いとき 2。それ以外は 0（変わったものがあっても 0）。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import subprocess
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from spec_check import ID_RE, REF_KEYS, items_of  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
PREFIXES = ("docs/00-project/decisions.yaml", "docs/01-requirements/", "docs/02-design/", "specs/design/", "specs/unit/")
STAGES = [("docs/00-project/", "決定"), ("docs/01-requirements/", "要件"), ("docs/02-design/", "設計"),
          ("specs/design/", "設計"), ("specs/features/", "受け入れ"), ("specs/unit/", "単体テスト仕様")]
TAG_RE = re.compile(r"@([A-Z]{2,3}-\d{2,3})\b")
UI_RE = re.compile(r"\b(?:PT-\d{2}|PA-\d{2}|MSG-C\d{2})\b")   # 画面の型・共通部品・共通メッセージ（tools/ui_parts.py）
UI_KEYS = {"pattern", "parts", "ref", "confirm"}


def stage_of(path: str) -> str:
    for pf, name in STAGES:
        if path.startswith(pf):
            return name
    return "その他"


# ---------------------------------------------------------------- 版を読む
def git(root: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)


def latest_gate_tag(root: pathlib.Path) -> str | None:
    r = git(root, "tag", "-l", "req/*", "spec/*", "--sort=-creatordate")
    tags = r.stdout.split() if r.returncode == 0 else []
    return tags[0] if tags else None


def last_read(root: pathlib.Path) -> tuple[str, str] | None:
    """(前回の設計チームが読んだ要件の版, 実行の記録のファイル名)。新しい記録から見て、read_versions.req のある最初のもの。"""
    runs = root / "docs/00-project/runs"
    for p in sorted(runs.glob("*-design.yaml"), reverse=True) if runs.exists() else []:
        try:
            doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            continue
        rv = (doc.get("read_versions") or {}) if isinstance(doc, dict) else {}
        ref = str(rv.get("req") or "").strip() if isinstance(rv, dict) else ""
        if ref:
            return ref, p.name
    return None


def snapshot(root: pathlib.Path, ref: str | None) -> dict[str, str]:
    """{相対パス: 中身}。ref が None なら作業ツリー。"""
    out: dict[str, str] = {}
    if ref is None:
        for p in sorted(root.rglob("*")):
            rel = str(p.relative_to(root))
            if p.is_file() and (rel.endswith(".yaml") and rel.startswith(PREFIXES) or rel.startswith("specs/features/") and rel.endswith(".feature")):
                out[rel] = p.read_text(encoding="utf-8")
        return out
    r = git(root, "ls-tree", "-r", "--name-only", ref, "--", "docs", "specs")
    if r.returncode != 0:
        raise SystemExit(f"impact: 版 {ref} を読めない: {r.stderr.strip()}")
    for rel in r.stdout.split():
        if rel.endswith(".yaml") and rel.startswith(PREFIXES) or rel.startswith("specs/features/") and rel.endswith(".feature"):
            out[rel] = git(root, "show", f"{ref}:{rel}").stdout
    return out


def records(snap: dict[str, str]) -> dict[str, dict[str, object]]:
    """{ID: {ファイル: 中身}}。items の行・processes・1 ファイル 1 件（エンティティ・決定表・画面）・API。"""
    out: dict[str, dict[str, object]] = {}
    for rel, text in snap.items():
        if not rel.endswith(".yaml"):
            continue
        try:
            doc = yaml.safe_load(text) or {}
        except yaml.YAMLError:
            continue
        if not isinstance(doc, dict):
            continue
        rows = items_of(doc) + [i for i in doc.get("processes") or [] if isinstance(i, dict)]
        if rel.endswith("/ui-parts.yaml"):   # 画面の型・共通部品・共通メッセージ（PT・PA・MSG-C）
            rows += [i for k in ("patterns", "parts", "messages") for i in doc.get(k) or [] if isinstance(i, dict)]
        if doc.get("id") and not rows:
            rows = [doc]
        for path, ops in (doc.get("paths") or {}).items() if isinstance(doc.get("paths"), dict) else []:
            for method, op in (ops or {}).items():
                if isinstance(op, dict) and op.get("x-id"):
                    rows.append(op | {"id": op["x-id"], "_op": f"{method.upper()} {path}"})
        for row in rows:
            if row.get("id"):
                out.setdefault(str(row["id"]), {})[rel] = row
    return out


def refs_of(obj, key=None):
    """(キー, 参照している ID)。spec_check の walk と同じたどり方で、REF_KEYS と単体テスト仕様の from を見る。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from refs_of(v, k)
    elif isinstance(obj, list):
        for v in obj:
            yield from refs_of(v, key)
    elif isinstance(obj, str) and (key in REF_KEYS or key == "from"):
        for i in ID_RE.findall(obj):
            yield key, i
    elif isinstance(obj, str) and key in UI_KEYS:   # 画面 → 型・共通メッセージ、型 → 部品
        for i in UI_RE.findall(obj):
            yield key, i


# ---------------------------------------------------------------- 比べる
def diff(old: dict, new: dict) -> list[dict]:
    out = []
    canon = lambda v: json.dumps(v, ensure_ascii=False, sort_keys=True, default=str)  # noqa: E731
    for i in sorted(set(old) | set(new)):
        if i not in old:
            out.append({"id": i, "change": "足した", "files": sorted(new[i])})
        elif i not in new:
            out.append({"id": i, "change": "消した", "files": sorted(old[i])})
        elif {f: canon(v) for f, v in old[i].items()} != {f: canon(v) for f, v in new[i].items()}:
            out.append({"id": i, "change": "変えた", "files": sorted(set(old[i]) | set(new[i]))})
    return out


def downstream(changed: list[dict], snap: dict[str, str], recs: dict[str, dict[str, object]]) -> list[dict]:
    """変わった ID を参照している下流を、推移的にたどる。"""
    graph: dict[str, list[tuple[str, str, str]]] = {}   # 参照される ID → [(参照する ID, ファイル, キー)]
    for i, files in recs.items():
        for rel, row in files.items():
            for key, ref in refs_of(row):
                if ref != i:
                    graph.setdefault(ref, []).append((i, rel, key))
    for rel, text in snap.items():                       # Gherkin のタグ
        if rel.endswith(".feature"):
            for ref in set(TAG_RE.findall(text)):
                graph.setdefault(ref, []).append((pathlib.PurePosixPath(rel).name, rel, "タグ"))
    seen: set[tuple[str, str]] = set()
    out = []
    start = {c["id"]: c for c in changed}
    queue = [(c["id"], c["id"]) for c in changed]
    # 同じ ID を広げる別のファイル（要件の FN を設計の functions.yaml が引き継ぐ等）
    for c in changed:
        for rel in sorted(recs.get(c["id"], {})):
            if rel not in c["files"] and (c["id"], rel) not in seen:
                seen.add((c["id"], rel))
                out.append({"id": c["id"], "file": rel, "stage": stage_of(rel), "via": f"{c['id']} を引き継ぐ"})
    while queue:
        cur, origin = queue.pop(0)
        for who, rel, key in graph.get(cur, []):
            if (who, rel) in seen or who in start:
                continue
            seen.add((who, rel))
            out.append({"id": who, "file": rel, "stage": stage_of(rel), "via": f"{cur} を {key} で参照（起点 {origin}）"})
            if ID_RE.fullmatch(who) or UI_RE.fullmatch(who):
                queue.append((who, origin))
                for rel2 in sorted(recs.get(who, {})):
                    if (who, rel2) not in seen:
                        seen.add((who, rel2))
                        out.append({"id": who, "file": rel2, "stage": stage_of(rel2), "via": f"{who} を引き継ぐ（起点 {origin}）"})
    order = {name: k for k, (_, name) in enumerate(STAGES)}
    return sorted(out, key=lambda x: (order.get(x["stage"], 99), x["file"], x["id"]))


def run(root: pathlib.Path, ref_from: str | None, ref_to: str | None, ids: list[str] | None = None) -> dict:
    note = ""
    if not ref_from:
        lr = last_read(root)
        if lr:
            ref_from, note = lr[0], f"前回の設計チームが読んだ要件の版（{lr[1]}）"
        else:
            ref_from = latest_gate_tag(root)
    if not ref_from:
        raise LookupError("比べる版が無い（設計チームの実行の記録の read_versions.req も、フェーズゲートのタグ req/* か spec/* も無い。--from でコミットかタグを指定する）")
    old_snap, new_snap = snapshot(root, ref_from), snapshot(root, ref_to)
    old, new = records(old_snap), records(new_snap)
    changed = diff(old, new)
    if ids:   # 指定した ID だけ。版の間で変わっていない ID も、起点として下流をたどる
        changed = [c for c in changed if c["id"] in ids] + [
            {"id": i, "change": "指定（版の間では変わっていない）" if i in new or i in old else "指定（どちらの版にも無い）",
             "files": sorted(new.get(i) or old.get(i) or {})}
            for i in ids if i not in {c["id"] for c in changed}]
    return {"from": ref_from, "from_note": note, "to": ref_to or "作業ツリー", "ids": ids or [], "changed": changed,
            "downstream": downstream(changed, new_snap, new)}


def to_markdown(res: dict) -> str:
    frm = res["from"] + (f"。{res['from_note']}" if res.get("from_note") else "")
    lines = [f"## 影響範囲（{frm} → {res['to']}）", "", f"変わった ID: {len(res['changed'])} 件・影響する下流: {len(res['downstream'])} 件", ""]
    if res["changed"]:
        lines += ["### 変わった ID", "", "| 段 | 変化 | ID | ファイル |", "|---|---|---|---|"]
        lines += [f"| {stage_of(c['files'][0]) if c['files'] else '—'} | {c['change']} | {c['id']} | {'<br>'.join(c['files'])} |" for c in res["changed"]]
        lines.append("")
    if res["downstream"]:
        lines += ["### 直すかを見る下流", "", "| 段 | ID | ファイル | 経路 |", "|---|---|---|---|"]
        lines += [f"| {d['stage']} | {d['id']} | {d['file']} | {d['via']} |" for d in res["downstream"]]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--from", dest="ref_from")
    ap.add_argument("--to", dest="ref_to")
    ap.add_argument("--ids", help="この ID だけ下流をたどる（カンマ区切り）")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    ids = [i.strip() for i in (a.ids or "").split(",") if i.strip()] or None
    try:
        res = run(pathlib.Path(a.root), a.ref_from, a.ref_to, ids)
    except LookupError as e:
        print(f"impact: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, ensure_ascii=False, indent=1) if a.json else to_markdown(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
