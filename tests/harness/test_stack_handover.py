"""技術の違う案件でも、担当・Skill・決まり・手引きの文が正しく働くための約束。

同梱の組み合わせ（裏側が Python、画面が React）を前提にした文は、作り方の定義のある案件では、決まり
`.claude/rules/build-definition.md` の読み替えで読む。その決まりが道具の実物と合うことと、要る担当が指していることを見る。
"""
from __future__ import annotations

import fnmatch
import json
import pathlib
import re
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
CLAUDE = ROOT / "payload/.claude"
RULE = CLAUDE / "rules/build-definition.md"
GUIDE = ROOT / "docs/guide-stack.md"
POINTER = ".claude/rules/build-definition.md"
sys.path.insert(0, str(ROOT / "payload/tools"))


def read(path: pathlib.Path) -> str:
    return path.read_text(encoding="utf-8")


def table(text: str, head: str) -> list[list[str]]:
    """見出しの列が head で始まる表の行。"""
    lines = text.splitlines()
    at = next((i for i, ln in enumerate(lines) if ln.startswith(f"| {head} |")), None)
    assert at is not None, f"表「{head}」が無い"
    rows = []
    for ln in lines[at + 2:]:
        if not ln.startswith("|"):
            break
        rows.append([c.strip() for c in ln.strip().strip("|").split(" | ")])
    return rows


# 定義を書く・読む・承認の材料にする担当と手順
READERS = ["agents/system-architect.md", "agents/module-designer.md", "agents/interface-designer.md", "agents/design-reviewer.md", "agents/env-engineer.md",
           "agents/implementer.md", "agents/test-writer.md", "agents/review-quality.md", "skills/design-team/SKILL.md", "skills/env-setup/SKILL.md", "skills/build-loop/SKILL.md",
           "rules/tech-stack.md", "rules/testing.md", "HARNESS.md"]


@pytest.mark.parametrize("name", READERS)
def test_作り方の定義に関わる担当と手順は_読み替えの決まりを指す(name):
    assert POINTER in read(CLAUDE / name)


def test_読み替えの表は_定義の全部の分類を受け持つ():
    from stacks import definition
    said = " ".join(" ".join(r) for r in table(read(RULE), "ほかの文にある語"))
    assert [c for c in definition.CLASSES if f"`{c}`" not in said] == []


def test_読み替えの決まりに書いた入口と命令は_道具にある():
    from stacks import stack
    text = read(RULE) + read(GUIDE)
    entries = set(re.findall(r"script/gn/<部品>/(\w+)", text))
    assert entries and entries <= set(stack.ENTRIES)
    known = set(re.findall(r"(?m)^    (\w+) ", stack.__doc__.split("終了コード")[0]))
    used = set(re.findall(r"tools/stacks/stack\.py (\w+)", text))
    assert used and used <= known


def test_設計の段_1_で_定義を書く担当と_承認までの順が決まっている():
    team = read(CLAUDE / "skills/design-team/SKILL.md")
    row = next(ln for ln in team.splitlines() if ln.startswith("| 1 方式と技術の確定 |"))
    assert "build-definition.yaml" in row
    architect = read(CLAUDE / "agents/system-architect.md")
    writes = architect.split("## 書くもの", 1)[1].split("\n## ", 1)[0]
    assert "build-definition.yaml" in writes and "build-definition.json" in writes


def test_承認の表は_決まりと手引きで同じ物を_同じ人と時にする():
    rule, guide = (table(read(p), "承認する物") for p in (RULE, GUIDE))
    assert [r[:3] for r in rule] == [r[:3] for r in guide]
    said = " ".join(" ".join(r) for r in rule)
    for word in ("build-definition.yaml", "script/gn/", "env.tools", "env.services", "db_reset"):
        assert word in said, word


def test_承認の表の置き場所は_人の承認が要る場所に入っている():
    owners = read(ROOT / "payload/.github/CODEOWNERS")
    for place in ("/docs/02-design/", "/script/gn/", "/docker/"):
        assert re.search(rf"(?m)^{re.escape(place)}\s+@", owners), place


def test_手引きは_作り手が要る順に並ぶ():
    heads = re.findall(r"(?m)^## (.+)$", read(GUIDE))
    order = ["決める", "定義を書く", "入口を書く", "承認する", "回す", "止まったとき"]
    found = [next((i for i, h in enumerate(heads) if word in h), -1) for word in order]
    assert -1 not in found and found == sorted(found), heads


def test_実装を書かない担当は_置き場所でなく_アプリのコードを書かないと言う():
    """`src/` は同梱の組み合わせの置き場所で、ほかの技術では別の場所になる。"""
    bad = [p.name for p in sorted((CLAUDE / "agents").glob("*.md")) if "コード（`src/`）" in read(p)]
    assert bad == []


def test_手引きの例の定義は_道具を通り_例のファイルは書いたとおりの分類になる(tmp_path):
    """写して始める例なので、形の誤りがあれば始めから止まる。残ってよい誤りは、入口と DB のファイルがまだ無い S2 だけ。"""
    text = read(GUIDE)
    block = re.search(r"(?ms)^```yaml\n(schema: 1\n.*?)^```", text).group(1)
    place = tmp_path / "docs/02-design/00-architecture/build-definition.yaml"
    place.parent.mkdir(parents=True)
    place.write_text(block, encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    tool = ROOT / "payload/tools/stacks/stack.py"

    def run(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(tool), *args, "--root", str(tmp_path)], capture_output=True, text=True)

    made = run("compile")
    assert made.returncode == 0, made.stdout + made.stderr
    bad = [ln for ln in run("check").stdout.splitlines() if ln.startswith("誤り")]
    assert bad and [ln for ln in bad if not re.search(r"^誤り S2 \| .*(入口が無いか|が無い$)", ln)] == []
    from stacks import guards as reader
    policy = json.loads(read(CLAUDE / "hooks/policy.json"))["agents"]
    guards, in_table = reader.load(tmp_path), lambda agent, path: any(fnmatch.fnmatch(path, x) for x in policy[agent])
    said = table(text, "置く物")
    assert len(said) >= 4
    for _, path, kind in said:
        path, kind = path.strip("`"), kind.strip("`")
        assert run("classify", path).stdout.split("\t")[2].strip() == kind, path
        assert guards.writer(path, in_table), f"{path} を書ける担当がいない"
    ddl = re.search(r'(?m)^own_ddl: \{glob: "([^"*]+)\*\*"', block).group(1) + "tables.sql"
    assert guards.writer(ddl, in_table) == "env-engineer", f"{ddl} を書ける担当がいない"
