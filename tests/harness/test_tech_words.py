"""配る文に技術の名前（pytest・React・OpenAPI など）を足したとき、どの分けかを書いていなければ知らせる（bin/tech_words.py）。

分けは 3 つ。定義を読む文に替える（技術の名前が消える）・同じ行か見出しで「同梱の組み合わせ」と限る・分けの表に理由を書いてそのまま残す。
知らせるだけで、落とさない。CI と push の前の検査で、知らせの行が見えることまでを確かめる。
"""
from __future__ import annotations

import pathlib
import subprocess
import sys
import warnings

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bin"))

import tech_words as T  # noqa: E402

TABLE = """\
words: {Python の試験: 'pytest', 画面の道具: '\\bReact\\b|vitest', 置き場所: '(?<![\\w/])src/'}
files: ["payload/**/*.md", "payload/**/*.yaml"]
tables: [{file: payload/data/*.yaml, why: 技術の対応表}]
entries:
  - {file: payload/a.md, kind: そのまま, why: 道具を動かす命令, counts: {Python の試験: 1}}
"""


@pytest.fixture
def repo(tmp_path):
    """分けの表と、試験のある道具 1 つを持つ小さいリポジトリ。"""
    def make(files: dict[str, str], table: str = TABLE) -> pathlib.Path:
        for name, text in {"bin/tech-words.yaml": table, "payload/a.md": "uv run pytest を打つ\n", "payload/tools/react_tool.py": "",
                           **files}.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return tmp_path
    return make


def test_表のとおりなら_何も知らせない(repo):
    assert T.notices(repo({})) == []


@pytest.mark.parametrize("text", ["試験は vitest で回す\n", "| 実装 | `src/` |\n", "- React の部品に足す\n", "# src/ の下\n"])
def test_分けの無い名前は_場所と語と行を知らせる(repo, text):
    [n] = T.notices(repo({"payload/b.md": "始め\n" + text}))
    assert (n.file, n.lines, n.now, n.allowed) == ("payload/b.md", [2], 1, 0)
    assert n.word in n.text() and "payload/b.md:2" in n.text()


def test_表の数より増えたときだけ知らせ_減ったときは知らせない(repo):
    [n] = T.notices(repo({"payload/a.md": "pytest を打つ\n途中\npytest をまた打つ\n"}))
    assert (n.now, n.allowed, n.lines) == (2, 1, [1, 3])
    assert T.notices(repo({"payload/a.md": "何も無い\n"})) == []


@pytest.mark.parametrize("text", ["同梱の組み合わせでは vitest で回す\n", "| 実装の分類（同梱の組み合わせでは `src/`） | x |\n",
                                  "## 画面の試験（同梱の組み合わせ）\n\nvitest で回す\n\n### 細目\n\nReact の部品\n"])
def test_行か見出しで_同梱の組み合わせと限れば知らせない(repo, text):
    assert T.notices(repo({"payload/b.md": text})) == []


@pytest.mark.parametrize("text, line", [("## 同梱の組み合わせ\n\nvitest\n\n## 次\n\nvitest\n", 7), ("### 同梱の組み合わせ\n## 上の段\nvitest\n", 3),
                                        ("同梱の組み合わせでは vitest\nvitest\n", 2), ("```bash\n# 同梱の組み合わせ\nvitest\n```\n", 3)])
def test_限る印は_その行か_その見出しの節だけに効く(repo, text, line):
    [n] = T.notices(repo({"payload/b.md": text}))
    assert n.lines == [line]


@pytest.mark.parametrize("text", ["`uv run python tools/react_tool.py --src/ x`\n", "`react_tool.py` を回す\n", "tests/tools/test_pytest_x.py::test_React_の表\n"])
def test_汎用版の道具と試験の名前は_技術の名前に数えない(repo, text):
    root = repo({"payload/b.md": text.replace("--src/ x", ""), "payload/tests/tools/test_pytest_x.py": ""})
    assert T.notices(root) == []


def test_技術の対応表のファイルは数えない(repo):
    assert T.notices(repo({"payload/data/fit.yaml": "- React\n- pytest\n"})) == []


@pytest.mark.parametrize("old, new, says", [("kind: そのまま", "kind: なんとなく", "kind"), ("why: 道具を動かす命令, ", "", "why"), ("why: 道具を動かす命令", 'why: ""', "why"),
                                            ("Python の試験: 1}", "知らない語: 1}", "知らない語"), ("Python の試験: 1}", "Python の試験: 0}", "counts"),
                                            ("payload/a.md, kind", "payload/none.md, kind", "payload/none.md")])
def test_表の書き間違いは_どこが悪いかを知らせる(repo, old, new, says):
    assert old in TABLE
    assert any(says in p for p in T.problems(repo({}, TABLE.replace(old, new))))


def test_後で直す物は_数と一緒に一覧に出る(repo):
    table = TABLE + "  - {file: payload/b.md, kind: 後で直す, why: 別の変更が触っている, counts: {置き場所: 1}}\n"
    root = repo({"payload/b.md": "`src/` に書く\n"}, table)
    assert T.notices(root) == [] and T.problems(root) == []
    assert "payload/b.md" in T.later(root)[0]


def test_命令は_知らせがあっても_0_で終わり_GitHub_では注記の形で出す(repo):
    root = repo({"payload/b.md": "vitest\n"})
    cmd = [sys.executable, str(ROOT / "bin/tech_words.py"), "check", "--root", str(root)]
    plain = subprocess.run(cmd, capture_output=True, text=True, env={"PATH": "/usr/bin"})
    assert plain.returncode == 0 and "payload/b.md:1" in plain.stdout and "::warning" not in plain.stdout
    marked = subprocess.run(cmd, capture_output=True, text=True, env={"PATH": "/usr/bin", "GITHUB_ACTIONS": "true"})
    assert marked.returncode == 0 and "::warning file=payload/b.md,line=1::" in marked.stdout


def test_本物の表に書き間違いが無く_数える文を見つけている():
    assert T.problems(ROOT) == []
    assert len(T.documents(ROOT)) > 200   # 数える文が無ければ、知らせ 0 件は何も確かめていない
    assert sum(T.count(ROOT).values()) > 100


@pytest.mark.listing
def test_配る文の技術の名前は_分けを書いてある(capsys):
    """落とさずに知らせる。GitHub では、注記の行を画面に出す（取り込むと PR の差分の所に見える）。"""
    found = T.notices(ROOT)
    with capsys.disabled():
        for line in T.report(found):
            print("\n" + line, end="")
    for n in found:
        warnings.warn(n.text(), stacklevel=1)
