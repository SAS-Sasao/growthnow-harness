#!/usr/bin/env python3
"""lead_merge — 案件リードが PR をマージする・自分のドラフトの PR を閉じるときの道具（条件を確かめてから）。

  uv run python tools/lead_merge.py 12             # 条件を満たせばマージする
  uv run python tools/lead_merge.py 12 --dry-run   # 条件を見るだけ
  uv run python tools/lead_merge.py 12 --close     # 自分が開いたドラフトの PR を閉じる（枝は消さない）

マージの条件: 権限の表の段（main へは W12、作業の枝どうしは N03）が人を待つでない・ドラフトでない・
CI の検査を先に読んで全部合格・レビュー合格の記録（PR が足した実行の記録の review が pass）。
main へはさらに、承認者（lead-policy.yaml の approvers）の合格（PR の Approve か、コメント「レビュー合格 <head の 7 桁>」。
実行の記録は案件リードが書けるので、それだけでは main へマージしない）と、merge_always_wait_paths（ハーネス・仕様・権限の表など）と、作り方の定義が指す表の作成の文・試験の DB に触っていないこと。
権限の表と案件の値は、作業中の枝でなく、fetch した後の既定の枝（refs/remotes/origin/main）の中身を読む。fetch に失敗したら何もしない。
終了コード: 0 = マージした（閉じた） / 1 = 条件を満たさない（人を待つ）か失敗
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import lead_authority as LA  # noqa: E402
import gh_rest as GR  # noqa: E402
import lead_brief as LB  # noqa: E402
import source_yaml as yaml  # noqa: E402
from stacks import definition as D  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
RECORDS = ("docs/00-project/lead/", "docs/00-project/runs/")
PASSED = ("SUCCESS", "SKIPPED", "NEUTRAL")
APPROVAL = re.compile(r"^\s*レビュー合格\s*[:：]?\s*`?([0-9a-f]{7,40})`?\s*$", re.M)


class Refused(Exception):
    pass


def rest(fn, *args, **kw):
    """GitHub の REST の道具（gh_rest。クラウドのセッションでは GraphQL が使えない）を呼び、読めなければ Refused。"""
    try:
        return fn(*args, **kw)
    except GR.GhError as e:
        raise Refused(f"読めない・実行できない: {e}") from e


def ask(run, root: pathlib.Path, cmd: list[str], ok=(0,)) -> str:
    got = run(cmd, root, 60)
    if not got or got[0] not in ok:
        raise Refused(f"読めない・実行できない: {' '.join(cmd[:3])}")
    return got[1]


def authority(root: pathlib.Path, run) -> tuple[dict, str]:
    """(既定の枝の権限の表, 既定の枝の名前)。"""
    default = rest(GR.default_branch, root, run)
    ask(run, root, ["git", "fetch", "--quiet", "origin", default])     # 取り込めなければ、古い・偽の記録で決めない
    try:   # 完全な参照名で読む（同じ名前の枝・タグに差し替えられない）
        cfg = LA.load(root, f"refs/remotes/origin/{default}")
    except ValueError as e:
        raise Refused(f"既定の枝の権限の表が読めない（{e}）") from e
    return cfg, default


def defined(root: pathlib.Path, ref: str) -> list[str]:
    """作り方の定義が指す、人が承認する所（own_ddl の表の作成の文・env.services の試験の DB）。機械が設計と照らさないので、人が見る。
    場所は案件ごとに違うため、表に書き写さず、既定の枝の定義から読む（定義そのものの変更は、表の側で人を待つ）。"""
    text = LA._read(root, D.COMPILED, ref)
    if text is None:
        return []
    try:
        doc = D.parse(text, D.COMPILED)
        own = doc.get("own_ddl")
        found = [own["glob"]] if own is not None else []
        found += [s for c in doc["components"] if (s := (c.get("env") or {}).get("services")) is not None]
        if not all(isinstance(g, str) and g for g in found):
            raise TypeError("場所が文字でない")
        return found
    except (D.DefinitionError, KeyError, TypeError, AttributeError) as e:
        raise Refused(f"既定の枝の作り方の定義が読めないので、人を待つ（{e}）") from e


def view(root: pathlib.Path, run, pr: int) -> dict:
    return rest(GR.pr_view, root, pr, run)


def files_of(root: pathlib.Path, run, pr: int) -> list[str]:
    files = rest(GR.pr_files, root, pr, run)
    if not files:
        raise Refused("変更のファイルが読めない")
    return files


def passed(value) -> bool:
    if isinstance(value, dict):
        value = value.get("verdict")
    return str(value).strip().lower() in ("pass", "合格")


def reviewed(root: pathlib.Path, run, files: list[str], head: str) -> bool:
    """PR が足した・直した実行の記録の、いちばん新しい review が合格か。"""
    for path in sorted((f for f in files if f.startswith(RECORDS[1]) and f.endswith(".yaml")), reverse=True):
        try:
            text = GR.api(root, run, f"repos/{{repo}}/contents/{path}?ref={head}",
                          headers=("Accept: application/vnd.github.raw+json",), raw=True)
        except GR.GhError:
            continue
        try:
            doc = yaml.safe_load(text) or {}
        except yaml.YAMLError:
            return False
        if not isinstance(doc, dict):
            continue
        verdicts = [s["review"] for s in doc.get("stages") or [] if isinstance(s, dict) and s.get("review") is not None]
        verdicts += [doc["review"]] if doc.get("review") is not None else []
        if verdicts:
            return passed(verdicts[-1])
    return False


def rows_of(root: pathlib.Path, run, path: str) -> list[dict]:
    return rest(GR.pages, root, run, path)


def approved(root: pathlib.Path, run, pr: int, head: str, approvers: list[str]) -> bool:
    """承認者が今の head を合格にしたか。GitHub の側の記録（案件リードは書けない）だけを読む。
    承認者の誰かの最後のレビューが「変更を求める」なら、合格にしない。"""
    people = {a.lower() for a in approvers}

    def theirs(x: dict) -> str | None:
        user = x.get("user") or {}
        login = str(user.get("login", "")).lower()
        return login if user.get("type") == "User" and login in people else None

    last = {}
    for r in rows_of(root, run, f"repos/{{repo}}/pulls/{pr}/reviews"):
        if (who := theirs(r)) and r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            last[who] = r
    if any(r["state"] == "CHANGES_REQUESTED" for r in last.values()):
        return False
    if any(r["state"] == "APPROVED" and r.get("commit_id") == head for r in last.values()):
        return True
    return any(head.startswith(sha) for c in rows_of(root, run, f"repos/{{repo}}/issues/{pr}/comments")
               if theirs(c) for sha in APPROVAL.findall(str(c.get("body") or "").replace("\r", "")))


def judge(root: pathlib.Path, run, pr: int) -> dict:
    """条件を確かめる。満たせば {op, head, base, title}。満たさなければ Refused（理由を全部並べる）。"""
    cfg, default = authority(root, run)
    info = view(root, run, pr)
    checks = rest(GR.pr_checks, root, pr, run, sha=info["headRefOid"])
    files = files_of(root, run, pr)
    op = "W12" if info["baseRefName"] == default else "N03"
    why = []
    if cfg["ops"][op]["level"] == "wait":
        why.append(f"{op}（{cfg['ops'][op]['what']}）は人を待つ")
    if info["state"] != "OPEN":
        why.append(f"開いていない（{info['state']}）")
    if info["isDraft"]:
        why.append("ドラフトの PR は人を待つ")
    if info.get("isCrossRepository"):
        why.append("ほかのリポジトリからの PR は人を待つ")
    states = [str(c.get("state", "")).upper() for c in checks]
    bad = [f"{c.get('name')}={c.get('state')}" for c in checks if str(c.get("state", "")).upper() not in PASSED]
    if "SUCCESS" not in states:
        why.append("CI の合格した検査が無い")
    if bad:
        why.append("CI が合格でない: " + ", ".join(bad[:5]))
    if op == "W12":
        hit = [f for f in files if any(fnmatch.fnmatch(f, g) for g in cfg["merge_always_wait_paths"])]
        if own := defined(root, f"refs/remotes/origin/{default}"):
            hit += [f for f in files if f not in hit and D.hit(own, f)]
        if hit:
            why.append("main へは人を待つファイルに触っている: " + ", ".join(hit[:5]))
        if not approved(root, run, pr, info["headRefOid"], cfg["approvers"]):
            why.append("承認者の合格が無い（PR の Approve か、コメント「レビュー合格 " + str(info["headRefOid"])[:7] + "」。"
                       "承認者は lead-policy.yaml の approvers）")
    if not all(f.startswith(RECORDS) for f in files) or not any(f.startswith(RECORDS[0]) for f in files):
        if not reviewed(root, run, files, info["headRefOid"]):
            why.append("レビュー合格の記録が無い（PR の実行の記録の review が pass でない）")
    if why:
        raise Refused("\n".join(f"- {w}" for w in why))
    return {"op": op, "head": info["headRefOid"], "base": info["baseRefName"], "title": info["title"]}


def merge(root: pathlib.Path, run, pr: int, dry: bool = False) -> str:
    ok = judge(root, run, pr)
    if dry:
        return f"PR #{pr} は条件を満たす（{ok['op']}）。--dry-run なのでマージしない"
    rest(GR.pr_merge, root, pr, run, sha=ok["head"])   # head が変わっていれば GitHub が断る
    jd, ib = LB.add_judgment(root, ok["op"], f"PR #{pr} を {ok['base']} へマージした（{ok['title']}）",
                             f"{ok['title']} を {ok['base']} へマージした（PR #{pr}）",
                             basis=["CI 合格", "承認者の合格" if ok["op"] == "W12" else "レビュー合格の記録"],
                             undo=f"PR #{pr} のマージを戻す PR を出す", refs=[f"PR #{pr}"])
    return f"PR #{pr} をマージした（{jd}・{ib} に残した）"


def close(root: pathlib.Path, run, pr: int, dry: bool = False) -> str:
    cfg, _ = authority(root, run)
    info = view(root, run, pr)
    me = rest(GR.api, root, run, "user")["login"]
    why = []
    if cfg["ops"]["N10"]["level"] == "wait":
        why.append("N10 は人を待つ")
    if info["state"] != "OPEN" or not info["isDraft"]:
        why.append("閉じてよいのは開いているドラフトの PR だけ")
    if (info.get("author") or {}).get("login") != me:
        why.append("自分が開いた PR でない")
    if why:
        raise Refused("\n".join(f"- {w}" for w in why))
    if dry:
        return f"PR #{pr} は閉じられる。--dry-run なので閉じない"
    rest(GR.pr_close, root, pr, run)
    jd, ib = LB.add_judgment(root, "N10", f"PR #{pr} を閉じた（{info['title']}）", f"{info['title']} のドラフトを閉じた（PR #{pr}。枝は残した）",
                             undo=f"uv run python tools/gh_rest.py pr-reopen {pr}", refs=[f"PR #{pr}"])
    return f"PR #{pr} を閉じた（{jd}・{ib} に残した）"


def main(argv: list[str] | None = None, run=LB.sh) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pr", type=int)
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    ap.add_argument("--close", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    try:
        print((close if a.close else merge)(a.root.resolve(), run, a.pr, a.dry_run))
    except (Refused, json.JSONDecodeError, KeyError) as e:
        print(f"lead_merge: PR #{a.pr} は人を待つ。受け箱の「聞きたいこと」にする\n{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
