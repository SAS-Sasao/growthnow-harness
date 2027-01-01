"""bin/release.py の 1 本ずつの振る舞い（内の輪）。流れのシナリオは test_release_flow.py。"""
from __future__ import annotations

import pathlib
import subprocess

import pytest

import release

ROOT = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def git_identity(monkeypatch):
    for k, v in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                 "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}.items():
        monkeypatch.setenv(k, v)


# ---------- 断片の読み方 ----------

def test_断片は分類と版と_1_行目の概要と詳細を読む():
    f = release.parse_fragment("---\n分類: 足した\n版: minor\n---\n道具を足した。\n\n- 詳細 1\n- 詳細 2\n", "2026-12-25-x.md")
    assert (f.kind, f.level, f.summary, f.detail, f.pr) == ("足した", "minor", "道具を足した。", "- 詳細 1\n- 詳細 2", None)


def test_版を書かなければ_patch_で_pr_を書けばその番号():
    f = release.parse_fragment("---\n分類: 直した\npr: 97\n---\n直した。\n", "a.md")
    assert (f.level, f.pr, f.detail) == ("patch", 97, "")


@pytest.mark.parametrize("text, word", [
    ("分類: 直した\n---\n直した。\n", "---"),                      # 前書きが無い
    ("---\n分類: 直しました\n---\n直した。\n", "分類"),             # 決まった分類でない
    ("---\n分類: 直した\n版: major\n---\n直した。\n", "版"),        # 0.x の間は major を使わない
    ("---\n分類: 直した\n---\n\n", "概要"),                        # 概要が無い
    ("---\n分類: 直した\n担当: x\n---\n直した。\n", "担当"),        # 知らない項目
    ("---\n分類: 直した\npr: abc\n---\n直した。\n", "pr"),          # 番号でない
])
def test_決まりに合わない断片は理由つきで止める(text, word):
    with pytest.raises(release.FragmentError) as e:
        release.parse_fragment(text, "a.md")
    assert word in str(e.value)


@pytest.mark.parametrize("name, ok", [("2026-12-25-changelog-fragments.md", True), ("fix-a.md", True),
                                      ("README.md", False), ("日本語.md", False), ("a b.md", False), ("a.txt", False)])
def test_断片の名前は小文字の英数とハイフン(name, ok):
    assert release.valid_name(name) is ok


# ---------- 版の上げ方 ----------

@pytest.mark.parametrize("old, level, new", [("0.8.3", "patch", "0.8.4"), ("0.8.3", "minor", "0.9.0"), ("0.9.12", "patch", "0.9.13")])
def test_版は断片の中で一番大きい上げ方で上げる(old, level, new):
    assert release.bump(old, level) == new


def test_上げ方は_minor_が_1_件でもあれば_minor():
    assert release.level_of(["patch", "minor", "patch"]) == "minor" and release.level_of(["patch"]) == "patch"


def test_版は大小を数で比べる():
    assert release.newer("0.8.10", "0.8.9") and not release.newer("0.8.3", "0.8.3") and not release.newer("0.7.99", "0.8.0")


# ---------- 改版履歴への書き込み ----------

TABLE = "## 版の一覧\n\n| 版 | 日付 | PR | 変更の概要 |\n|---|---|---|---|\n| 0.8.3 | 2026-12-25 | #86 | 前 |\n\n## 0.8.3 の詳細\n\n本文\n"


def test_表の行は分類の順に並べ_表の区切りの字を逃がす():
    a = release.Fragment("a.md", "直した", "patch", "A を直した（a|b）。", "", 11)
    b = release.Fragment("b.md", "消した", "patch", "B を消した。", "", 12)
    row = release.table_row("0.8.4", "2026-12-25", [a, b])
    assert row == "| 0.8.4 | 2026-12-25 | #11, #12 | 消した: B を消した。<br>直した: A を直した（a\\|b）。 |"


def test_詳細のある断片があれば表の行から詳細の節を指す():
    a = release.Fragment("a.md", "足した", "minor", "A を足した。案件は同期で使える。", "- 細かいこと", None)
    assert release.table_row("0.9.0", "2026-12-25", [a]).endswith("足した: A を足した。案件は同期で使える。（下の「0.9.0 の詳細」） |")
    section = release.detail_section("0.9.0", [a])
    assert section.startswith("## 0.9.0 の詳細\n\n### A を足した。\n\n- 細かいこと")   # PR の番号が分からなければ見出しに付けない


def test_表の一番上と前の版の詳細の前に入れ_未リリースの節は決まった文にする():
    text = "# 改版履歴\n\n## 未リリースの変更\n\n- なし\n\n" + TABLE
    out = release.insert(text, "| 0.8.4 | d | #1 | x |", "## 0.8.4 の詳細\n\n### x（PR #1）\n\n本文 2\n")
    lines = out.splitlines()
    assert lines[lines.index("|---|---|---|---|") + 1] == "| 0.8.4 | d | #1 | x |"
    assert out.index("## 0.8.4 の詳細") < out.index("## 0.8.3 の詳細")
    assert "- なし" not in out and "docs/changes/" in out.split("## 版の一覧")[0]


def test_版の定義の書き換えは版の行だけ():
    text = "# 説明 version: 1\n\nversion: 0.8.3\ntopic: x   # 注\n"
    assert release.set_version(text, "0.8.4") == "# 説明 version: 1\n\nversion: 0.8.4\ntopic: x   # 注\n"
    assert release.read_version(text) == "0.8.3"


# ---------- git を読む所 ----------

def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "h"
    (r / "docs/changes").mkdir(parents=True)
    (r / "harness.yaml").write_text("version: 0.8.3\n", encoding="utf-8")
    (r / "docs/changelog.md").write_text("# 改版履歴\n\n## 未リリースの変更\n\n- なし\n\n" + TABLE, encoding="utf-8")
    git(r, "init", "-q", "-b", "main")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "init")
    return r


def add_fragment_pr(repo, branch, name, number, body="---\n分類: 直した\n---\n直した。\n"):
    git(repo, "switch", "-q", "-c", branch, "main")
    (repo / "docs/changes" / name).write_text(body, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "frag")
    git(repo, "switch", "-q", "main")
    if number:
        git(repo, "merge", "-q", "--no-ff", branch, "-m", f"Merge pull request #{number} from o/{branch}")


def test_PR_の番号は断片を足した_merge_commit_の題から引く(repo):
    add_fragment_pr(repo, "fix/a", "a.md", 41)
    add_fragment_pr(repo, "fix/b", "b.md", 42)
    assert release.find_pr(repo, "docs/changes/a.md") == 41 and release.find_pr(repo, "docs/changes/b.md") == 42


def test_merge_commit_が無ければ番号は分からない(repo):
    (repo / "docs/changes/c.md").write_text("---\n分類: 直した\n---\n直した。\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "direct")
    assert release.find_pr(repo, "docs/changes/c.md") is None


def test_出す断片が無ければ版を出さない(repo):
    with pytest.raises(release.ReleaseError, match="断片"):
        release.build(repo, date="2026-12-25")


def test_版は下げない_指定の版が今より古ければ止める(repo):
    add_fragment_pr(repo, "fix/a", "a.md", 41)
    with pytest.raises(release.ReleaseError, match="0.8.3"):
        release.build(repo, version="0.8.2", date="2026-12-25")


def test_決まりに合わない断片が_1_つでもあれば何も書かない(repo):
    add_fragment_pr(repo, "fix/a", "a.md", 41)
    add_fragment_pr(repo, "fix/b", "b.md", 42, body="---\n分類: ?\n---\nx\n")
    before = (repo / "docs/changelog.md").read_text(encoding="utf-8")
    with pytest.raises(release.ReleaseError, match="b.md"):
        release.build(repo, date="2026-12-25")
    assert (repo / "docs/changelog.md").read_text(encoding="utf-8") == before and (repo / "docs/changes/a.md").exists()


def test_版を出す_PR_が消した断片の概要が改版履歴に無ければ落とす(repo):
    add_fragment_pr(repo, "fix/a", "a.md", 41)
    git(repo, "switch", "-q", "-c", "release/bad", "main")
    (repo / "docs/changes/a.md").unlink()
    (repo / "harness.yaml").write_text("version: 0.8.4\n", encoding="utf-8")
    text = (repo / "docs/changelog.md").read_text(encoding="utf-8")
    (repo / "docs/changelog.md").write_text(text.replace("|---|---|---|---|\n", "|---|---|---|---|\n| 0.8.4 | d | #41 | 別の文 |\n"), encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "bad release")
    problems = release.check(repo, "main", "release/bad").problems
    assert any("a.md" in p and "概要" in p for p in problems)


def test_版を出す_PR_の表の一番上が新しい版でなければ落とす(repo):
    add_fragment_pr(repo, "fix/a", "a.md", 41)
    git(repo, "switch", "-q", "-c", "release/bad", "main")
    release.build(repo, date="2026-12-25")
    (repo / "harness.yaml").write_text("version: 0.8.5\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "mismatch")
    assert any("0.8.5" in p for p in release.check(repo, "main", "release/bad").problems)


def test_版を下げる_PR_は落とす(repo):
    git(repo, "switch", "-q", "-c", "release/down", "main")
    (repo / "harness.yaml").write_text("version: 0.8.2\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "down")
    assert any("下げない" in p for p in release.check(repo, "main", "release/down").problems)


def test_普段の_PR_が断片を消したら落とす(repo):
    add_fragment_pr(repo, "fix/a", "a.md", 41)
    git(repo, "switch", "-q", "-c", "fix/del", "main")
    (repo / "docs/changes/a.md").unlink()
    (repo / "docs/changes/b.md").write_text("---\n分類: 直した\n---\n直した。\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "del")
    assert any("a.md" in p and "消さない" in p for p in release.check(repo, "main", "fix/del").problems)


def test_コマンドの出口は問題があれば_1_で_版を出すだけかを最後の行に出す(repo, capsys):
    add_fragment_pr(repo, "fix/a", "a.md", 0)
    assert release.main(["check", "--root", str(repo), "--base", "main", "--head", "fix/a"]) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "release_only=false"
    git(repo, "switch", "-q", "-c", "fix/nofrag", "main")
    (repo / "harness.yaml").write_text("version: 0.8.3\nx: 1\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "nofrag")
    assert release.main(["check", "--root", str(repo), "--base", "main", "--head", "fix/nofrag"]) == 1


def test_道具は標準の_Python_だけで動く():
    """CI の changes の job は uv を入れずに python3 で回す。"""
    src = (ROOT / "bin/release.py").read_text(encoding="utf-8")
    imports = {line.split()[1].split(".")[0] for line in src.splitlines() if line.startswith(("import ", "from ")) and "__future__" not in line}
    assert imports <= {"argparse", "dataclasses", "datetime", "pathlib", "re", "subprocess", "sys", "zoneinfo"}


def test_版を出す_PR_の生成物の_HTML_は他の変更に数えない(repo):
    """build_docs.py は全部の頁の目次を作り直すので、版を出す PR でも changelog.html 以外の頁の HTML が変わることがある。"""
    (repo / "docs/backlog.html").write_text("<nav>1</nav>\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "html")
    add_fragment_pr(repo, "fix/a", "a.md", 41)
    git(repo, "switch", "-q", "-c", "release/html", "main")
    release.build(repo, date="2026-12-25")
    (repo / "docs/changelog.html").write_text("<p>0.8.4</p>\n", encoding="utf-8")
    (repo / "docs/backlog.html").write_text("<nav>2</nav>\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "release")
    result = release.check(repo, "main", "release/html")
    assert result.problems == [] and result.release


# ---------- 詳細の見出し ----------

@pytest.mark.parametrize("text, want", [
    ("A を直した。B も直した。", "A を直した。"),
    ("概要（DOC-X05。1 枚）を足した。案件は同期で使える。", "概要（DOC-X05。1 枚）を足した。"),
    ("待つ(403 になるため。)ようにした。次。", "待つ(403 になるため。)ようにした。"),
    ("「進めて。」で始める。次。", "「進めて。」で始める。"),
    ("外（中「引用。」の後。）の文。次。", "外（中「引用。」の後。）の文。"),
    ("閉じない（途中。次の文。", "閉じない（途中。次の文。"),
    ("1) 閉じる方だけ。次。", "1) 閉じる方だけ。"),
    ("句点の無い概要", "句点の無い概要"),
])
def test_見出しは括弧の外の句点で切る(text, want):
    assert release.first_sentence(text) == want


# ---------- HTML を作れないとき ----------

@pytest.mark.parametrize("script", [
    "import no_such_module_for_test\n",                                   # 部品が無い Python で直に打った
    "if __name__ == '__main__':\n    raise SystemExit('途中で落ちた')\n",   # 読み込めるが、作る途中で落ちた
])
def test_HTML_を作れなければ_断片も版も変えずに打ち方を出す(repo, capsys, script):
    (repo / "bin").mkdir()
    (repo / "bin/build_docs.py").write_text(script, encoding="utf-8")
    add_fragment_pr(repo, "fix/a", "a.md", 41)
    assert git(repo, "status", "--porcelain") == ""
    assert release.main(["build", "--root", str(repo), "--date", "2026-12-25"]) == 1
    assert "uv run python bin/release.py build" in capsys.readouterr().err
    assert git(repo, "status", "--porcelain") == ""


# ---------- 公開する断片に人の発言を残さない ----------

QUOTES = ["木を分けた（オーナー 2026-12-25「分ける」）。", "オーナー「分ける」により分けた。", "オーナー指摘 2026-12-21 の直し。",
          "オーナーの判断（12-25）で分けた。", "オーナー（2026/12/25）の決め。"]


@pytest.mark.parametrize("text", QUOTES)
def test_断片に人の発言の引用があれば止める(repo, text):
    for body in (f"---\n分類: 直した\n---\n{text}\n", f"---\n分類: 直した\n---\n直した。\n\n- {text}\n"):
        with pytest.raises(release.FragmentError, match="引用"):
            release.parse_fragment(body, "a.md")
    add_fragment_pr(repo, "fix/a", "a.md", 0, body=f"---\n分類: 直した\n---\n{text}\n")
    assert any("a.md" in p and "引用" in p for p in release.check(repo, "main", "fix/a").problems)


def test_役割としてのオーナーは書ける():
    text = "環境の組をオーナーに出す。オーナー向けの頁の「はじめに」も直した。"
    assert release.parse_fragment(f"---\n分類: 直した\n---\n{text}\n", "a.md").summary == text


def test_いまある断片は全部決まりに合う():
    for p in release.fragments(ROOT):
        release.parse_fragment(p.read_text(encoding="utf-8"), p.name)
