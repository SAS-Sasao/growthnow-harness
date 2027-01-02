#!/usr/bin/env python3
"""ci_defined — 作り方の定義のある小さな案件を作り、その中で回す道具の試験を選ぶ（ci.yml と nightly.yml の defined の job）。

    uv run --project payload python bin/ci_defined.py make <置き場所>    # 案件を作り、場所を最後の行に出す
    python3 bin/ci_defined.py files [--base <比べる元>]                 # 守りの hooks を打つ試験と、元から変わった試験（案件の根から見たパス）

配る道具の試験は、案件の CI でも回る。汎用版の中だけで回すと、案件に定義があるときだけ落ちる試験に、案件で初めて気づく。
案件の中身は手引きの例を読んで置く（docs/stack-definition.md「最小の案件」・env-setup と build-loop の references）。例が古くなると、ここでも落ちる。
"""
from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
TESTS = ROOT / "payload/tests/tools"
SKILLS = ROOT / "payload/.claude/skills"
NAME = "defined-app"
LATER = ("tests/steps/", "apps/api/test/")                     # 試験は、赤を見てから確定する物なので、始めの案件に入れない
UNUSED = "src/app/__init__.py"                                 # 同梱の見本。src/ を使う部品が無い定義では、どの分類にも当たらない
# PR では回さず、毎晩の全部に任せるファイル → 理由。この木を案件として渡す試験が入ったら外す（tests/harness/test_ci_defined.py が見る）
NIGHTLY = {n: "どの試験も、自分で作った案件に当てる。重い" for n in ("test_build_scope", "test_entry_tools", "test_guard_targets", "test_stack_guards", "test_stack_run", "test_test_lock")}
WHO = {f"GIT_{x}_{k}": v for x in ("AUTHOR", "COMMITTER") for k, v in (("NAME", "ci"), ("EMAIL", "ci@example.invalid"))}


def _headed(text: str) -> dict[str, str]:
    """#### `パス` の見出しの下の、囲みの中身。"""
    return dict(re.findall(r"^#### `([^`]+)`\n+```\w*\n(.*?)^```", text, flags=re.M | re.S))


def texts() -> dict[str, str]:
    """手引きに載せた、最小の案件のファイル → 中身。"""
    parts = (SKILLS / "env-setup/references/components.md").read_text(encoding="utf-8").split("\n### 例: TypeScript と Node\n", 1)
    page = (ROOT / "docs/stack-definition.md").read_text(encoding="utf-8").split("\n## 最小の案件\n", 1)
    if len(parts) != 2 or len(page) != 2:
        raise SystemExit("ci_defined: 手引きに、TypeScript と Node の例か「最小の案件」の節が無い")
    return {**_headed(parts[1].split("\n### ", 1)[0]), **_headed((SKILLS / "build-loop/references/skeleton.md").read_text(encoding="utf-8")),
            **dict(re.findall(r"^```\w+ (\S+/\S+)\n(.*?)^```", page[1].split("\n## ", 1)[0], flags=re.M | re.S))}


def make(dest: pathlib.Path, python: str = sys.executable) -> pathlib.Path:
    """dest の下に、汎用版から案件を作り、手引きの定義・入口・原本・骨組みを置いて commit する。python は、配る道具の依存が入った物。"""
    def run(*args: str) -> None:
        p = subprocess.run(args, cwd=root if root.is_dir() else ROOT, env={**os.environ, **WHO}, capture_output=True, text=True)
        if p.returncode:
            raise SystemExit(f"ci_defined: {' '.join(args[:4])} が落ちた\n{p.stdout[-3000:]}{p.stderr[-3000:]}")

    root = pathlib.Path(dest).resolve() / NAME
    run(python, str(ROOT / "bin/new_project.py"), "--repo", f"example/{NAME}", "--dest", str(root.parent), "--local")
    (root / UNUSED).unlink()
    for rel, text in texts().items():
        if not rel.startswith(LATER):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
            if rel.startswith("script/gn/") and not rel.endswith(".sh"):
                (root / rel).chmod(0o755)
    for args in (("stacks/stack.py", "compile"), ("coding_std.py", "build"), ("program_list.py", "write")):
        run(python, f"tools/{args[0]}", args[1])
    run("git", "add", "-A")
    run("git", "commit", "-q", "-m", "docs: 最小の案件")
    return root


def files() -> list[str]:
    """守りの hooks に案件の場所を渡す試験と、そこから呼び方を借りる物（回す側の名前は手で持たない。外す側だけを NIGHTLY に書く）。"""
    text = {p.stem: p.read_text(encoding="utf-8") for p in TESTS.glob("*.py")}
    found = {n for n, t in text.items() if "CLAUDE_PROJECT_DIR" in t}
    while more := {n for n, t in text.items() if n not in found and set(re.findall(r"^\s*(?:from|import) (\w+)", t, flags=re.M)) & found}:
        found |= more
    return [f"tests/tools/{n}.py" for n in sorted(found) if n.startswith("test_") and n not in NIGHTLY]


def changed(base: str, root: pathlib.Path = ROOT) -> list[str]:
    """base から足したか変えた、配る道具の試験（NIGHTLY は毎晩に任せる）。base が読めなければ落ちる。"""
    said = subprocess.run(["git", "-C", str(root), "-c", "core.quotepath=false", "diff", "--name-only", "--no-renames", "--diff-filter=d", "-z", base, "HEAD", "--",
                           "payload/tests/tools/test_*.py"], capture_output=True, text=True, check=True).stdout
    return sorted(p.removeprefix("payload/") for p in said.split("\0") if p and pathlib.PurePosixPath(p).stem not in NIGHTLY)


def main(argv: list[str]) -> int:
    if argv == ["files"] or argv[:2] == ["files", "--base"] and len(argv) == 3:
        always, more = files(), changed(argv[2]) if len(argv) == 3 else []
        print(f"ci_defined: 守りの試験 {len(always)} 本と、変わった試験 {len(more)} 本（{'・'.join(more) or 'なし'}）", file=sys.stderr)
        print("\n".join(sorted({*always, *more})))
    elif argv[:1] == ["make"] and len(argv) == 2:
        print(make(pathlib.Path(argv[1])))
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
