"""案件リードの進め方（.claude/skills/lead/references/conduct.md。backlog 346）の形。

人が統括に出した指摘を、どの案件の統括にも届く形で持つ。届く道（いつも読み込まれる HARNESS.md → Skill lead → conduct.md）と、
決めごとの「止める」が実在するか、権限の表と食い違わないかを確かめる。"""
import pathlib
import re

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
LEAD = ROOT / ".claude/skills/lead"
CONDUCT = LEAD / "references/conduct.md"
TABLE = yaml.safe_load((ROOT / "templates/standards/lead-authority.yaml").read_text(encoding="utf-8"))


def rules() -> list[str]:
    """決めの行（箇条書きと番号つきの行）。"""
    return [ln for ln in CONDUCT.read_text(encoding="utf-8").splitlines() if re.match(r"^(- |\d+\. )", ln)]


def test_進め方は_HARNESS_と_lead_の_SKILL_から読める():
    harness = (ROOT / ".claude/HARNESS.md").read_text(encoding="utf-8")
    lead_part = harness.split("## 案件リード", 1)[1].split("\n## ", 1)[0]
    assert "references/conduct.md" in lead_part, "いつも読み込まれる HARNESS の案件リードの節から指す"
    assert "](references/conduct.md)" in (LEAD / "SKILL.md").read_text(encoding="utf-8")


def test_決めごとに止めるを書く():
    lines = rules()
    assert len(lines) >= 20
    missing = [ln[:40] for ln in lines if "止める:" not in ln]
    assert missing == []


def test_止めるに挙げたテストは実在する():
    defined: dict[str, set[str]] = {}
    for f in (ROOT / "tests").rglob("test_*.py"):
        defined.setdefault(f.name, set()).update(re.findall(r"^def (test_\w+)", f.read_text(encoding="utf-8"), re.M))
    cited = re.findall(r"(test_\w+\.py)(?:::(test_[^\s`（）()・、。|]+))?", CONDUCT.read_text(encoding="utf-8"))
    assert cited
    missing = [f"{f}::{fn}" for f, fn in cited if f not in defined or (fn and fn not in defined[f])]
    assert missing == []


def test_挙げた権限の表の_ID_は実在し_人を待つ行は人を待つ段():
    text = CONDUCT.read_text(encoding="utf-8")
    ids = set(re.findall(r"\b([SNW]\d{2})\b", text))
    assert ids and ids <= set(TABLE["ops"]), ids - set(TABLE["ops"])
    for op in re.findall(r"権限の表 ((?:W\d{2}・?)+)", text):
        for w in op.split("・"):
            if w:
                assert TABLE["ops"][w]["level"] == "wait", w


def test_公開してよい書き方():
    text = CONDUCT.read_text(encoding="utf-8")
    local = ["/" + "home/", "/" + "tmp/", "@" + "gmail", "C:" + "\\Users"]   # 手元のパスと私用のメール（この行も公開の grep に掛からない形）
    assert not any(w in text for w in local)
    assert "オーナー" not in text, "案件の責任者の呼び方は「人」にする（公開の汎用版。個人の呼び名を出さない）"
