"""原本の YAML を読む入口は payload/tools/source_yaml.py の 1 か所。PyYAML を直に使う所が増えたら落とす。

PyYAML を直に使うと、原本の `no:`・`yes:` のキーが真偽値になり、番号の列が客先向けの表から消える（payload/tests/tools/test_source_yaml.py）。
呼び出しの形（safe_load・load・compose…）を数えると抜けるので、import を見る。
"""
import ast
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
ENTRY = "payload/tools/source_yaml.py"
# 入口を通さない所と理由
DIRECT = {
    ENTRY: "入口そのもの",
    "payload/.claude/hooks/post_edit.py": "書いた YAML が読めるかだけを見る。キーを使わない",
    "payload/.claude/hooks/session_start.py": "id を数えるだけ。hook は案件の環境の外の Python でも動かすので、道具を読み込まない",
    "payload-infra/tools/infra_check.py": "基盤のリポジトリに単独で配る。隣に入口が無い",
    "bin/harness_lib.py": "汎用版の harness.yaml と同期の記録だけを読む",
    "bin/sync_projects.py": "道具が書いた移し替えの記録と同期の記録だけを読む",
    "bin/collect_feedback.py": "案件の改善の台帳を GitHub から読む。書き戻さない",
    "bin/conduct_map.py": "汎用版の対応の表だけを読む",
    "bin/tech_words.py": "技術の名前の分けの表だけを読む",
}


# 直に読み込む文なら必ず当たる字（構文を読むのは遅いので、当たらないファイルは読まない）。`import source_yaml as yaml` だけなら当たらない。
# import の名前は 1 行に並ぶ（折り返すのは行末の \\ だけ。from の後の ( より前に、読み込む元の名前が来る）
MAYBE = re.compile(r"\b(?:import|from)\b[^\n]*(?<![\w.])(?<!\bas )(?:_?yaml|ruamel)\b|import_module|__import__")


def uses_pyyaml(text: str) -> bool:
    if not MAYBE.search(text.replace("\\\n", " ")):
        return False
    for n in ast.walk(ast.parse(text)):
        names = [a.name for a in n.names] if isinstance(n, ast.Import) else [n.module or ""] if isinstance(n, ast.ImportFrom) and not n.level else []
        if any(x.split(".")[0] in ("yaml", "_yaml", "ruamel") for x in names):
            return True
        if isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant) and n.args[0].value == "yaml" \
                and getattr(n.func, "attr", getattr(n.func, "id", "")) in ("import_module", "__import__"):
            return True
    return False


def scripts() -> list[pathlib.Path]:
    out = [p for d in ("payload/tools", "payload/.claude", "payload-infra", "bin") for p in (ROOT / d).rglob("*.py")]
    return [p for p in out if not {".venv", "node_modules", "tests"} & set(p.relative_to(ROOT).parts)]


@pytest.mark.listing
def test_PyYAML_を直に読み込むのは_入口と_理由を書いた所だけ():
    files = scripts()
    assert len(files) > 80, "道具を数えられていない"
    direct = {p.relative_to(ROOT).as_posix() for p in files if uses_pyyaml(p.read_text(encoding="utf-8"))}
    assert sorted(direct - set(DIRECT)) == [], "原本の YAML は `import source_yaml as yaml` で読む（tools/source_yaml.py）"
    assert sorted(set(DIRECT) - direct) == [], "もう直に読んでいない所は DIRECT から消す"


@pytest.mark.parametrize("text", ["import yaml\n", "from yaml import safe_load\n", "def f():\n    import yaml as y\n", "import ruamel.yaml\n",
                                  "import importlib\ny = importlib.import_module('yaml')\n",
                                  "import os, yaml\n", "import os, \\\n    yaml\n", "import  yaml.nodes as n\n", "import os; import yaml\n",
                                  "from  yaml.nodes  import Node\n", "from \\\n  yaml import load\n", "import source_yaml as yaml, yaml as y\n",
                                  "from _yaml import (\n    CParser)\n", "y = __import__('yaml')\n", "y = __import__(\n    'ya' 'ml')\n"])
def test_直の読み込みはどの書き方でも見つける(text):
    assert uses_pyyaml(text)
    assert not uses_pyyaml("import source_yaml as yaml\nyaml.safe_load('a: 1')\n")
