"""git からファイルの名前を受け取る所が、日本語・空白・引用符の名前をそのまま読めるか。

git は -z を付けないと、日本語や引用符の入る名前を "\\345\\217\\227.json" のように包んで出す（core.quotepath=off でも、引用符・改行の入る名前は包む）。
包まれた名前は、置き場所や拡張子の照らしに当たらず、検査が黙って見落とす。名前を受け取る呼び出しを全部拾い、-z の無い物を止める。"""
import ast
import functools
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
NAMES = {"--name-only", "--name-status", "ls-files", "ls-tree", "--porcelain"}
# 名前を読まず、行が有るか・何件か・自分で決めた名前だけを見る所。(ファイル, 呼び出しの中の字) → 理由
ONLY_ASKS = {
    ("bin/sync_projects.py", "docs/rendered"): "有るかだけを見る",
    ("bin/sync_projects.py", "--cached"): "件数だけを見る",
    ("bin/release.py", "--name-status"): "汎用版の断片の名前は英数字とハイフンだけ（断片の検査が止める）",
    ("payload/tools/lead_run.py", "--untracked-files=no"): "有るかだけを見る",
    ("payload/tools/spec_check.py", ".harness/lock.yaml"): "有るかだけを見る",
    ("payload/tools/coding_check.py", "--name-only"): "有るかだけを見る",
    ("payload/tools/req_ready.py", "--porcelain"): "有るかだけを見る",
    ("payload/tools/render.py", "--porcelain"): "有るかだけを見る",
    ("payload/tools/render.py", "--name-only"): "有るかだけを見る",
    ("payload/tools/evidence_capture.py", "--porcelain"): "有るかだけを見る",
    ("payload/.claude/hooks/guard_bash.py", "ls-files"): "有るかだけを見る",
    ("payload/tools/usage_report.py", "worktree"): "作業場所の一覧（名前は引用符で包まれない）",
    ("payload/.claude/hooks/check_push.py", "worktree"): "作業場所の一覧（名前は引用符で包まれない）",
}


@functools.cache
def calls() -> list[tuple[str, int, set[str]]]:
    return list(_calls())


def _calls():
    for base in ("payload/tools", "payload/.claude", "bin", ".claude", "payload-infra"):
        for p in sorted((ROOT / base).rglob("*.py")):
            rel = p.relative_to(ROOT).as_posix()
            if "/tests/" in rel or "/.venv/" in rel:
                continue
            tree = ast.parse(p.read_text(encoding="utf-8"))
            for n in ast.walk(tree):
                if isinstance(n, ast.Call):
                    words = {c.value for a in n.args for c in ([a] if isinstance(a, ast.Constant) else a.elts if isinstance(a, (ast.List, ast.Tuple)) else ())
                             if isinstance(c, ast.Constant) and isinstance(c.value, str)}
                    if words & NAMES:
                        yield rel, n.lineno, words


def test_git_の名前を受け取る呼び出しは_全部_zを付ける():
    found = calls()
    assert len(found) > 30                                       # 拾えていなければ、下の 0 件は何も確かめていない
    bad = [f"{rel}:{line} {sorted(w & NAMES)}" for rel, line, w in found
           if "-z" not in w and not any(rel == f and key in w for f, key in ONLY_ASKS)]
    assert not bad, "-z を付けて、\\0 で分ける: " + " / ".join(bad)


@pytest.mark.parametrize("key", ONLY_ASKS, ids=lambda k: f"{k[0]}:{k[1]}")
def test_除いた理由の行は_今も当たる呼び出しがある(key):
    assert any(rel == key[0] and key[1] in w for rel, _, w in calls())
