#!/usr/bin/env python3
"""req_ready — 設計チームの入口で「要件定義が一通りできているか」を確かめる（spec_check.py --ready design から呼ぶ）。

要件のタグ（req/vN）は設計の前提にしない（2026-12-21 オーナー決定。基本設計を作ってみて要件に戻ることもあるため）。
代わりに、設計に入る前に次を確かめる。足りなければ何が足りないかを出し、設計チームは止まる。
オーナーが「足りないまま進めて」と言ったときだけ進め、実行の記録（docs/00-project/runs/*-design.yaml の ready）に残す。

  1. 目録（docs/documents.yaml）で工程が要件定義の文書の原本がそろっている
     （廃止・補足資料・社内向けの文書は見ない。RFP の行き先の原本は、入力の整理（00-input/）があるときだけ。問合せの一覧は無くてもよい）
  2. その原本の中身が空でない（meta 以外に値が無いものは空）
  3. spec_check のエラーが 0 件（--release を付けないふだんの検査）
  4. 答えの出ていない問合せ（一覧に出すだけ。止めない）
  5. 参考: 要件のタグを打つときの検査（--release req）で、ふだんの検査より増えるエラー（一覧に出すだけ。止めない）。
     タグを設計の前提から外したので、以前は設計の前に直していたもの（記載事項の空き・候補のままの用語など）が見えなくならないように出す

あわせて、読んだ要件の版（コミットの SHA と、HEAD に要件のタグがあればそのタグ）を出す。実行の記録の read_versions.req に書く。
"""
from __future__ import annotations

import pathlib
import subprocess
import tailor

import naming

REQ_DIR = "docs/01-requirements"
INPUT_DIR = f"{REQ_DIR}/00-input/"
NOT_REQUIRED = {"docs/00-project/decisions.yaml"}   # 決定の記録は要件の原本ではない（無くても要件定義は一通りできうる）
OPTIONAL_NAMES = {"inquiries.yaml"}                  # 問合せが 1 件も無い案件もある（無い・空でも足りないとしない。答えの出ていないものは 4 で出す）


def _git(root: pathlib.Path, *a: str) -> str | None:
    r = subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def read_version(root: pathlib.Path) -> dict:
    """{sha, tag, dirty}。sha は HEAD のコミット（無ければ None）。dirty は要件の原本にコミットしていない変更があるか。"""
    sha = _git(root, "rev-parse", "HEAD")
    tags = (_git(root, "tag", "--points-at", "HEAD") or "").split()
    tag = next((t for t in sorted(tags, reverse=True) if t.startswith("req/")), None)
    st = _git(root, "status", "--porcelain", "--", REQ_DIR)
    return {"sha": sha, "tag": tag, "dirty": bool(st)}


def is_empty(doc) -> bool:
    if not isinstance(doc, dict):
        return not doc
    return not any(v not in (None, "", [], {}) for k, v in doc.items() if k != "meta")


def required_sources(catalog: dict, has_input: bool) -> dict[str, list[str]]:
    """{目録の想定のパス: [使う文書の名前（ID）]}。"""
    out: dict[str, list[str]] = {}
    for d in catalog.get("documents") or []:
        if d.get("stage") != "要件定義" or d.get("status") == "廃止" or d.get("supplement") or str(d.get("audience") or "") == "社内" \
                or tailor.excluded(d):
            continue
        label = f"{d.get('name', '')}（{d.get('id', '')}）"
        for p in d.get("parts") or []:
            for e in p.get("expects") or []:
                if e in NOT_REQUIRED or pathlib.PurePosixPath(e).name in OPTIONAL_NAMES or not e.startswith(REQ_DIR) or (e.startswith(INPUT_DIR) and not has_input):
                    continue
                lst = out.setdefault(e, [])
                if label not in lst:
                    lst.append(label)
    return out


def check(root: pathlib.Path) -> dict:
    import spec_check as SC
    rep = SC.run(root, None, False)
    repo = SC.Repo(root, SC.Report())
    has_input = any((root / INPUT_DIR).glob("*.yaml")) if (root / INPUT_DIR).exists() else False
    missing, empty = [], []
    for e, docs in sorted(required_sources(repo.catalog, has_input).items()):
        name = pathlib.PurePosixPath(e).name
        if name not in repo.req:
            missing.append({"source": e, "docs": docs})
        elif is_empty(repo.req[name]):
            empty.append({"source": repo.rp(name), "docs": docs})
    open_inq = [{"id": str(it.get("id")), "stage": str(it.get("stage") or ""), "status": str(it.get("status") or ""),
                 "question": " ".join(str(it.get("question") or "").split())}
                for it in SC.items_of(repo.r("inquiries.yaml")) if naming.sumi(it.get("status")) not in SC.DONE_INQ]
    seen = {(e["code"], e["where"], e["msg"]) for e in rep.errors}
    release_extra = [e for e in SC.run(root, "req", False).errors if e["code"] != "R6" and (e["code"], e["where"], e["msg"]) not in seen]
    ready = not missing and not empty and not rep.errors
    return {"ready": ready, "version": read_version(root), "missing": missing, "empty": empty,
            "errors": rep.errors, "warnings": len(rep.warnings), "open_inquiries": open_inq, "release_extra": release_extra}


def to_markdown(res: dict) -> str:
    v = res["version"]
    nm, ne = len(res["missing"]), len(res["empty"])
    ver = (v["sha"] or "（コミットが無い）")[:12] + (f"（タグ {v['tag']}）" if v["tag"] else "")
    head = "設計に入れる" if res["ready"] else "足りないものがある。設計チームは止まる（オーナーが「足りないまま進めて」と言ったときだけ進め、実行の記録に残す）"
    lines = ["## 設計に入る前の確かめ（要件定義が一通りできているか）", "", f"結論: {head}", "",
             f"読んだ要件の版: {ver}"]
    lines.append(f"実行の記録に書く: `read_versions: {{req: \"{v['sha'] or ''}\", req_tag: {v['tag'] or 'null'}, spec: null}}`"
                 "（SHA は引用符で囲む。数字だけの SHA が数として読まれないように）")
    if v["dirty"]:
        lines.append("注意: 要件の原本にコミットしていない変更がある。コミットしてから読む（読んだ版をコミットで残すため）")
    lines += ["", "| 確かめること | 結果 |", "|---|---|",
              f"| 要件の段の文書の原本がそろっている | {f'無い原本 {nm} 件' if nm else 'そろっている'} |",
              f"| 原本の中身が空でない | {f'空の原本 {ne} 件' if ne else '空の原本は無い'} |",
              f"| spec-check のエラーが 0 件 | エラー {len(res['errors'])} 件（警告 {res['warnings']} 件） |",
              f"| 答えの出ていない問合せ（止めない。一覧に出す） | {len(res['open_inquiries'])} 件 |",
              f"| 参考: 要件のタグを打つときに増えるエラー（止めない） | {len(res.get('release_extra') or [])} 件 |", ""]
    if res["missing"] or res["empty"]:
        lines += ["### 足りない原本", "", "| 原本 | 状態 | 使う文書 |", "|---|---|---|"]
        lines += [f"| {m['source']} | 無い | {'・'.join(m['docs'])} |" for m in res["missing"]]
        lines += [f"| {m['source']} | 中身が空 | {'・'.join(m['docs'])} |" for m in res["empty"]]
        lines.append("")
    if res["errors"]:
        lines += ["### spec-check のエラー", "", "| 検査 | 場所 | 中身 |", "|---|---|---|"]
        lines += [f"| {e['code']} | {e['where']} | {e['msg']} |" for e in res["errors"]]
        lines.append("")
    if res["open_inquiries"]:
        lines += ["### 答えの出ていない問合せ", "", "| ID | 止まるもの | 状態 | 問い |", "|---|---|---|---|"]
        lines += [f"| {q['id']} | {q['stage']} | {q['status']} | {q['question']} |" for q in res["open_inquiries"]]
        lines.append("")
    if res.get("release_extra"):
        lines += ["### 参考: 要件のタグを打つときに増えるエラー（設計は止めない。客先の承認の前には直す）", "",
                  "| 検査 | 場所 | 中身 |", "|---|---|---|"]
        lines += [f"| {e['code']} | {e['where']} | {e['msg']} |" for e in res["release_extra"]]
        lines.append("")
    return "\n".join(lines)
