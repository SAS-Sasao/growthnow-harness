"""汎用版の中の YAML（配る雛形・見本・テストの原本と、手引きの md の ```yaml の見本）に、
流れの書き方でカンマに切られた値が無い（spec_check の Y5）。見本は担当がそのまま写すので、md の中も見る
（見本は YAML として読めることも見る。読めない見本は Y5 でも見られない）。"""
from __future__ import annotations

import pathlib
import re
import subprocess
import sys
import textwrap

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "payload/tools"))
import spec_check  # noqa: E402

FENCE = re.compile(r"^[ \t]*```ya?ml[^\n]*\n(.*?)^[ \t]*```", re.M | re.S)


def test_no_value_is_cut_by_comma_in_harness_yaml():
    files = [f for f in subprocess.run(["git", "ls-files", "-z", "*.yaml", "*.yml", "*.md"], cwd=ROOT, capture_output=True,
                                       text=True, check=True).stdout.split("\0") if f]
    found, fences = [], 0
    for f in files:
        text = (ROOT / f).read_text(encoding="utf-8-sig")
        blocks = [(0, text)]
        if f.endswith(".md"):
            blocks = [(text[:m.start(1)].count("\n"), textwrap.dedent(m.group(1))) for m in FENCE.finditer(text)]
            fences += len(blocks)
        found += [f"{f}: {offset + c.line} 行: {c.head!r} ← {c.value!r}" for offset, block in blocks
                  for c in spec_check.flow_cuts(block)]
    assert fences > 10 and found == []


def test_yaml_examples_in_md_can_be_read():
    broken = []
    for f in subprocess.run(["git", "ls-files", "-z", "*.md"], cwd=ROOT, capture_output=True, text=True,
                            check=True).stdout.split("\0"):
        for m in FENCE.finditer((ROOT / f).read_text(encoding="utf-8-sig")) if f else []:
            try:
                list(yaml.parse(textwrap.dedent(m.group(1))))
            except yaml.YAMLError as e:
                broken.append(f"{f}: {str(e).splitlines()[0]}")
    assert broken == []


def _non_str_keys(x, path=""):
    if isinstance(x, dict):
        for k, v in x.items():
            if not isinstance(k, str):
                yield f"{path}.{k!r}"
            yield from _non_str_keys(v, f"{path}.{k}")
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from _non_str_keys(v, f"{path}[{i}]")


def test_yaml_examples_in_md_keys_are_strings():
    """手引きの md の YAML の見本のキーは、読んだ後も文字のまま。on・no・yes・off は YAML 1.1（PyYAML）で真偽値に、
    引用符の無い数字は数に化け、道具の get("no") などで読めない。見本は担当がそのまま写すので、化けるキーを見本に置かない。"""
    found, fences = [], 0
    for f in subprocess.run(["git", "ls-files", "-z", "*.md"], cwd=ROOT, capture_output=True, text=True,
                            check=True).stdout.split("\0"):
        for m in FENCE.finditer((ROOT / f).read_text(encoding="utf-8-sig")) if f else []:
            line = (ROOT / f).read_text(encoding="utf-8-sig")[:m.start(1)].count("\n") + 1
            try:   # --- で区切った複数の文書の見本も読む。読めない見本は飛ばさず落とす
                docs = list(yaml.safe_load_all(textwrap.dedent(m.group(1))))
            except yaml.YAMLError as e:
                found.append(f"{f}: {line} 行からの見本が読めない: {str(e).splitlines()[0]}")
                continue
            fences += 1
            found += [f"{f}: {line} 行からの見本: {k}" for d in docs for k in _non_str_keys(d)]
    assert fences > 10 and found == []
