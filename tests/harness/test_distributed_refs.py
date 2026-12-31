"""配る物の説明は、読む人が開けない文書の節番号を指さない（backlog 626）。

配った先の案件には、汎用版を作った側の設計の頁が無い。「08 §5.6」「（§4.5」のような番号だけの指し方をせず、
文書の名前か、汎用版・案件の中にある文書を指す。"""
from __future__ import annotations

import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASES = ("payload", "payload-infra")
TYPES = {".py", ".md", ".yaml", ".yml", ".json", ".toml", ""}       # "" は CODEOWNERS など
SKIP_DIRS = {".venv", "node_modules", "__pycache__", "tests"}
# 括弧・文の頭の「§4.5」（文書の名前が無い。「loc（§1.3」は原本の値の例なので除く）・「08 §」・「cc-sier 08」。同じ文書の中の「（§4）」は指してよい
BARE = re.compile(r"(?<!loc)[（。]§\s?\d+\.\d|(?<![A-Za-z\d\-:/])0\d ?§|cc-sier 0\d")


def files() -> list[pathlib.Path]:
    return [p for base in BASES for p in sorted((ROOT / base).rglob("*"))
            if p.is_file() and p.suffix in TYPES and not SKIP_DIRS & set(p.relative_to(ROOT).parts)]


@pytest.mark.parametrize("line, bad", [
    ("DDL（db/schema.sql）を作る（08 §5.6）。", True), ("要件のつながり（§4.5 RFP の行き先）", True), ("対象外。§4.7）", True),
    ("# 人が読む形の決まり（cc-sier 08 §8.8）", True), ('loc: "§3.2"', False), ("根拠は「RFP §1.3」の形", False),
    ("`.claude/skills/lead/references/qa.md` §5", False), ("記録する（§4）", False), ("原本の多くは loc（§1.3 第 1 項）", False), ('detail="DOC-R01 §3・BR-001"', False),
    ("（harness-design §6）", False), ("{source.loc: \"^§1\\\\.[12]\"}", False),
])
def test_番号だけの指し方を見分ける(line, bad):
    assert bool(BARE.search(line)) is bad, line


@pytest.mark.listing
def test_配る物は_作った側のリポジトリの物を指さない():
    """配った先の案件から開けない物（作った側の設計の頁・台帳の番号）を指さない。客先の文書に出してはいけない語の一覧は別（backlog 626）。"""
    hits = []
    for p in files():
        if p.name == "customer-words.yaml":
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        hits += [f"{p.relative_to(ROOT)}:{i}: {line.strip()[:80]}" for i, line in enumerate(text.splitlines(), 1) if re.search(r"cc-sier|GrowthNow の N\d|（N5\d）", line)]
    assert not hits, "\n".join(hits)


@pytest.mark.listing
def test_配る物の説明は番号だけの節を指さない():
    seen = files()
    assert len(seen) > 100, len(seen)
    hits = []
    for p in seen:
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        hits += [f"{p.relative_to(ROOT)}:{i}: {line.strip()[:80]}" for i, line in enumerate(text.splitlines(), 1) if BARE.search(line)]
    assert not hits, "\n".join(hits)
