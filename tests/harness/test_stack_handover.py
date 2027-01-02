"""技術の違う案件でも、担当・Skill・決まり・手引きの文が正しく働くための約束。

同梱の組み合わせ（裏側が Python、画面が React）を前提にした文は、作り方の定義のある案件では、決まり
`.claude/rules/build-definition.md` の読み替えで読む。その決まりが道具の実物と合うことと、要る担当が指していることを見る。
"""
from __future__ import annotations

import fnmatch
import json
import pathlib
import re
import shutil
import subprocess
import sys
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
           "rules/coding.md", "rules/tech-stack.md", "rules/testing.md", "HARNESS.md"]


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
    for word in ("build-definition.yaml", "script/gn/", "env.tools", "env.services", "db_reset", "own_ddl"):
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


# 作り方の定義の話をする文。書く AI（担当の名前）と、承認する人を書き分ける
STACK_TEXTS = [RULE, GUIDE, ROOT / "docs/stack-definition.md", ROOT / "payload/.github/CODEOWNERS", CLAUDE / "hooks/_definition.py", CLAUDE / "HARNESS.md",
               *(CLAUDE / x for x in READERS if x.startswith(("agents/", "skills/env-setup/", "skills/build-loop/"))),
               CLAUDE / "skills/env-setup/references/components.md"]
APPROVER = "設計を承認する人"


@pytest.mark.parametrize("path", STACK_TEXTS, ids=lambda p: p.name)
def test_書く担当と承認する人のどちらにも_設計の担当と言わない(path):
    bad = [n for n, ln in enumerate(read(path).splitlines(), 1) if "設計の担当" in ln]
    assert bad == [], "書く AI は担当の名前（system-architect など）、承認するのは「設計を承認する人」と書く"


def test_承認の表の承認する人は_人だけである():
    names = {p.stem for p in (CLAUDE / "agents").glob("*.md")}
    for row in table(read(RULE), "承認する物"):
        assert row[1] == APPROVER and not [n for n in names if n in row[1]], row


def section(text, start, end):
    return text.split(start, 1)[1].split(end, 1)[0]


def test_骨組みは_外の輪の赤より前に_書ける担当が置く():
    """起動しないアプリを外から叩くと、赤でなく環境の誤りになる。書ける担当は、守りの表で分類 source を持つ担当だけ。"""
    from stacks import definition
    writer = definition.WRITERS["source"]
    loop = read(CLAUDE / "skills/build-loop/SKILL.md")
    rings = section(loop, "## 2.5", "\n## 3.")
    assert -1 < rings.find("0. **骨組み**") < rings.find("1. **外の輪の赤**")
    step = section(rings, "0. **骨組み**", "\n1. ")
    for word in (writer, "red.skeleton", "alive", "red.marker", "業務の処理と値を書かない", "DL8"):
        assert word in step, word
    assert re.search(r"(?m)^\| 骨組み \| `feat: 骨組み ", rings)
    stages = section(loop, "## 3. 1 周", "\n## 3.5")
    assert re.search(rf"(?m)^\| 0 \| 骨組み.*\| {writer} \|", stages)
    assert "feat: 骨組み" in read(CLAUDE / f"agents/{writer}.md")
    assert "骨組みに業務の処理" in read(CLAUDE / "agents/review-quality.md")


def test_環境の_PR_には骨組みを入れないと_順の説明が言う():
    for path in (RULE, GUIDE):
        text = read(path)
        assert "適合の試し" in text and "骨組み" in text, path.name
    assert "骨組み" in read(CLAUDE / "skills/env-setup/SKILL.md")


def test_表の作成の文と試験の_DB_は_書く担当の定義と環境の手順にもある():
    writes = section(read(CLAUDE / "agents/env-engineer.md"), "## 書くもの", "\n## ")
    made = section(read(CLAUDE / "skills/env-setup/SKILL.md"), "### 1.1", "\n## ")
    for word in ("own_ddl", "env.services"):
        assert word in writes and word in made, word
    assert "own_ddl" in read(ROOT / "payload/.github/CODEOWNERS")


def test_既存の画面を使う部品では_共有の部品を作る周を回さない():
    loop = section(read(CLAUDE / "skills/build-loop/SKILL.md"), "**画面のある案件の最初の feature は共通部品**", "\n\n")
    worker = next(ln for ln in read(CLAUDE / "agents/implementer.md").splitlines() if ln.startswith("- **画面は共通部品で組む**"))
    for text in (loop, worker, read(RULE)):
        assert re.search(r"`screens` を `absent`", text)


def test_入口が無い時は_書く担当を呼んでから_承認を待つ():
    """まだ誰も書いていない時に待つと、承認する PR が無いまま止まる。"""
    loop = read(CLAUDE / "skills/build-loop/SKILL.md")
    assert "loop:blocked" not in section(loop, "## 1. 読む", "\n1. ")
    step = section(loop, "## 2. 環境", "\n**依存を足すとき**")
    assert -1 < step.find("`env-engineer` を呼") < step.find("人の承認を待つ") and "loop:blocked" in step


def test_名前の標準は_PostgreSQL_のほかの_DB_での直し方を言う():
    text = read(ROOT / "payload/templates/standards/data.yaml")
    for word in ("reserved_words", "max_bytes"):
        assert word in text
    note = section(text, "# PostgreSQL のほかの DB", "\n    max_bytes")
    assert len(re.findall(r"https://\S+", note)) >= 2
    for path in (RULE, CLAUDE / "agents/data-architect.md", CLAUDE / "skills/env-setup/SKILL.md"):
        assert "reserved_words" in read(path), path.name


def test_DB_の値に直した案件でも_配る試験は通る(tmp_path):
    """手引きどおりに data.yaml を直すと、標準の値を決め打ちした試験が案件の CI で落ち、どの道でも進めなくなる。"""
    root = tmp_path / "case"
    shutil.copytree(ROOT / "payload", root, ignore=shutil.ignore_patterns(".venv", "node_modules", "out", "__pycache__"), symlinks=True)
    at = root / "templates/standards/data.yaml"
    text, n = re.subn(r"reserved_words: \[[^\]]*\]", "reserved_words: [access, comment, number, rowid]", at.read_text(encoding="utf-8"))
    text, m = re.subn(r"max_bytes: \d+", "max_bytes: 128", text)
    assert (n, m) == (1, 1)
    at.write_text(text, encoding="utf-8")
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/tools/test_data_std.py", "-k", "D11 or 標準"], cwd=root, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout[-3000:] + p.stderr[-500:]


def test_共有の部品にも_設計の段で_UT_を書くと決まっている():
    """番号の無い試験は確定できない。仕様は凍結済みなので、実装の段では番号を作れない。"""
    writer = section(read(CLAUDE / "agents/test-designer.md"), "## 書き方", "\n## ")
    line = next(ln for ln in writer.splitlines() if "共有の部品" in ln)
    for word in ("screens", "PA-", "component"):
        assert word in line, word
    assert POINTER in read(CLAUDE / "agents/test-designer.md")
    rule = section(read(RULE), "### 共有の画面の部品", "\n#")
    assert "test-designer" in rule and "UT" in rule
    loop = section(read(CLAUDE / "skills/build-loop/SKILL.md"), "**画面のある案件の最初の feature は共通部品**", "\n\n")
    assert "UT" in loop and "lock --feature shared-parts" in loop


def test_後の機能で増えた表の作成の文は_ループの前の環境の_PR_に入る():
    step = section(read(CLAUDE / "skills/build-loop/SKILL.md"), "## 2. 環境", "\n**依存を足すとき**")
    assert "own_ddl" in step and "env-engineer" in step
    for path in (RULE, GUIDE):
        assert re.search(r"(?m)^.*後の機能で.*環境の PR.*$", read(path)), path.name
    assert "後の機能で" in read(CLAUDE / "skills/env-setup/SKILL.md")

