"""並べてマージする流れのシナリオ（外の輪）。改版履歴の断片・版を出す PR・CI の検査と main への push の CI。

根の tests には pytest-bdd を入れていないので、シナリオは Given / When / Then を関数の中に書く。
1 本ずつの振る舞いは test_release.py（内の輪）で確かめる。
"""
from __future__ import annotations

import pathlib
import subprocess
import textwrap

import pytest
import yaml

import release

ROOT = pathlib.Path(__file__).resolve().parents[2]

CHANGELOG = textwrap.dedent("""\
    # 改版履歴

    前書き。

    ## 未リリースの変更

    版を上げていない変更。次の版を出すときに、表と詳細の節へ移す。

    - なし

    ## 版の一覧

    | 版 | 日付 | PR | 変更の概要 |
    |---|---|---|---|
    | 0.8.3 | 2026-12-25 | #86 | 前の版の概要 |

    ## 0.8.3 の詳細

    ### 前の版の見出し（PR #86）

    前の版の本文。
""")

MANIFEST = "# 汎用版の定義\n\nversion: 0.8.3\ntopic: growthnow-project\n"


@pytest.fixture(autouse=True)
def git_identity(monkeypatch):
    for k, v in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                 "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}.items():
        monkeypatch.setenv(k, v)


def git(repo: pathlib.Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True).stdout


def fragment(kind: str, summary: str, level: str = "patch", detail: str = "") -> str:
    text = f"---\n分類: {kind}\n版: {level}\n---\n{summary}\n"
    return text + (f"\n{detail}\n" if detail else "")


@pytest.fixture
def repo(tmp_path: pathlib.Path) -> pathlib.Path:
    r = tmp_path / "harness"
    (r / "docs/changes").mkdir(parents=True)
    (r / "harness.yaml").write_text(MANIFEST, encoding="utf-8")
    (r / "docs/changelog.md").write_text(CHANGELOG, encoding="utf-8")
    (r / "docs/changes/README.md").write_text("# 断片の書き方\n", encoding="utf-8")
    (r / "docs/backlog.md").write_text("# 後でやること\n", encoding="utf-8")
    (r / "payload").mkdir()
    (r / "payload/tool.py").write_text("x = 1\n", encoding="utf-8")
    git(r, "init", "-q", "-b", "main")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "init")
    return r


def open_pr(repo: pathlib.Path, branch: str, files: dict[str, str]) -> None:
    """main から枝を切り、ファイルを書いてコミットする（PR を出した状態）。"""
    git(repo, "switch", "-q", "-c", branch, "main")
    for path, text in files.items():
        p = repo / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", f"change on {branch}")
    git(repo, "switch", "-q", "main")


def merge_pr(repo: pathlib.Path, branch: str, number: int) -> None:
    """GitHub の「Merge pull request」と同じ形（--no-ff の merge commit）で main に入れる。取り込みはしない。"""
    git(repo, "merge", "-q", "--no-ff", branch, "-m", f"Merge pull request #{number} from owner/{branch}")


def test_シナリオ_断片の_PR_は取り込みなしで並べて入り_版を出す_PR_1_本で版の節になる(repo):
    # Given: main から同時に切った 3 本の PR が、それぞれ改版履歴の断片だけを置く（改版履歴と版は触らない）
    open_pr(repo, "fix/a", {"payload/a.py": "a = 1\n", "docs/changes/2026-12-25-a.md": fragment("直した", "道具 A の誤りを直した。")})
    open_pr(repo, "feat/b", {"payload/b.py": "b = 1\n",
                             "docs/changes/2026-12-25-b.md": fragment("足した", "道具 B を足した。案件は同期で使える。", "minor",
                                                                      "- 使い方は手順書の 3 章\n- 前の道具は残す")})
    open_pr(repo, "docs/c", {"docs/guide.md": "# 手引き\n", "docs/changes/2026-12-25-c.md": fragment("文書", "手引きに 1 節を足した。")})
    # Then: どの PR も CI の検査（断片の決まり）に合う
    for branch in ("fix/a", "feat/b", "docs/c"):
        result = release.check(repo, "main", branch)
        assert result.problems == [] and not result.release

    # When: 3 本を、どれも main を取り込み直さずに続けてマージする
    for number, branch in ((11, "fix/a"), (12, "feat/b"), (13, "docs/c")):
        merge_pr(repo, branch, number)
    # Then: 衝突せずに入り、版はまだ上がっていない
    assert "version: 0.8.3" in (repo / "harness.yaml").read_text(encoding="utf-8")
    assert len(list((repo / "docs/changes").glob("2026-12-25-*.md"))) == 3

    # When: 区切りで、版を出す枝で断片を集める
    git(repo, "switch", "-q", "-c", "release/0.9.0", "main")
    version = release.build(repo, date="2026-12-25")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "chore: 版を 0.9.0 にする")

    # Then: minor の断片があるので 0.9.0。表の一番上の行に 3 件の PR と概要、詳細は詳細のある断片だけ
    assert version == "0.9.0"
    text = (repo / "docs/changelog.md").read_text(encoding="utf-8")
    rows = [line for line in text.splitlines() if line.startswith("| 0.")]
    assert rows[0].startswith("| 0.9.0 | 2026-12-25 | #11, #12, #13 |")
    assert "道具 A の誤りを直した。" in rows[0] and "道具 B を足した。" in rows[0] and "手引きに 1 節を足した。" in rows[0]
    assert text.index("## 0.9.0 の詳細") < text.index("## 0.8.3 の詳細")
    assert "### 道具 B を足した。（PR #12）" in text and "- 使い方は手順書の 3 章" in text
    assert "version: 0.9.0" in (repo / "harness.yaml").read_text(encoding="utf-8")
    assert sorted(p.name for p in (repo / "docs/changes").iterdir()) == ["README.md"]
    # Then: 版を出す PR は検査に合い、版を出す PR として見分けられる
    result = release.check(repo, "main", "release/0.9.0")
    assert result.problems == [] and result.release


def test_シナリオ_PR_が改版履歴か版を直接変えたら検査で落ちる(repo):
    # Given: これまでの流れのように、PR が改版履歴の未リリースの行と版を自分で直す
    old = CHANGELOG.replace("- なし", "- 道具を直した")
    open_pr(repo, "fix/old-way", {"payload/a.py": "a = 2\n", "docs/changelog.md": old,
                                  "docs/changes/2026-12-25-old.md": fragment("直した", "道具を直した。")})
    open_pr(repo, "fix/bump", {"payload/a.py": "a = 3\n", "harness.yaml": MANIFEST.replace("0.8.3", "0.8.4")})
    # When / Then: どちらも落ちる。直し方が分かる文で出る
    changelog = release.check(repo, "main", "fix/old-way").problems
    assert any("docs/changelog.md" in p and "docs/changes/" in p for p in changelog)
    bump = release.check(repo, "main", "fix/bump").problems
    assert any("版を出す PR" in p for p in bump)


def test_シナリオ_断片の無い_PR_は落ち_後でやることだけの_PR_は通る(repo):
    # Given: 道具を変えたのに断片を置かない PR と、後でやること（docs/backlog.md）だけを直す PR
    open_pr(repo, "fix/nofrag", {"payload/tool.py": "x = 2\n"})
    open_pr(repo, "docs/backlog", {"docs/backlog.md": "# 後でやること\n\n- 1 件\n"})
    # When / Then
    assert any("断片" in p for p in release.check(repo, "main", "fix/nofrag").problems)
    assert release.check(repo, "main", "docs/backlog").problems == []


def test_シナリオ_版を出す_PR_に他の変更を混ぜると落ちる(repo):
    open_pr(repo, "fix/a", {"payload/a.py": "a = 1\n", "docs/changes/2026-12-25-a.md": fragment("直した", "道具 A を直した。")})
    merge_pr(repo, "fix/a", 11)
    git(repo, "switch", "-q", "-c", "release/x", "main")
    release.build(repo, date="2026-12-25")
    (repo / "payload/tool.py").write_text("x = 9\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "release with extra")
    assert any("payload/tool.py" in p for p in release.check(repo, "main", "release/x").problems)


def test_シナリオ_CI_は_main_への_push_でも回り_PR_では断片の検査をする():
    """取り込みなしで並べて入れると、PR ごとの CI は他の PR と合わせた形を見ていない（意味の衝突）。main への push で全部を回して拾う。"""
    wf = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    on = wf[True] if True in wf else wf["on"]   # PyYAML は on: を真偽の True と読む
    assert "pull_request" in on and on["push"]["branches"] == ["main"]
    # main の実行は打ち切らない（後から来た push は待ちに入り、待ちの古いものだけが新しいものに置き換わる）
    assert "github.ref" in wf["concurrency"]["group"]
    assert wf["concurrency"]["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"
    changes = "\n".join(s.get("run", "") for s in wf["jobs"]["changes"]["steps"])
    assert "bin/release.py check --base HEAD^1 --head HEAD" in changes
    assert "release_only=true" in changes   # 版を出すだけの PR は payload のテストを飛ばす


def test_シナリオ_頁を足して生成物の_changelog_html_の目次だけ変わった普段の_PR_は通る(repo):
    """changelog.html は build_docs.py の生成物で、全部の頁が横の目次を持つ。頁を足すと目次の 1 行が必ず変わる（#83 で止まった）。"""
    # Given: main に生成物の HTML がある
    for name in ("changelog", "backlog"):
        (repo / f"docs/{name}.html").write_text("<nav>目次 1</nav>\n", encoding="utf-8")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "html")
    # When: 頁を 1 つ足し、build_docs で作り直したので全部の頁の目次が 1 行変わる
    open_pr(repo, "docs/new-page", {"docs/guide-new.md": "# 新しい頁\n", "docs/guide-new.html": "<nav>目次 2</nav>\n",
                                    "docs/changelog.html": "<nav>目次 2</nav>\n", "docs/backlog.html": "<nav>目次 2</nav>\n",
                                    "docs/changes/2026-12-25-new-page.md": fragment("文書", "新しい頁を足した。")})
    # Then: 原本の改版履歴（changelog.md）は変えていないので通る
    assert release.check(repo, "main", "docs/new-page").problems == []


def test_シナリオ_改版履歴の原本を直接変えた普段の_PR_は_html_を戻しても止まる(repo):
    open_pr(repo, "fix/md-only", {"payload/a.py": "a = 5\n", "docs/changelog.md": CHANGELOG.replace("- なし", "- 直した"),
                                  "docs/changes/2026-12-25-md-only.md": fragment("直した", "直した。")})
    problems = release.check(repo, "main", "fix/md-only").problems
    assert any("docs/changelog.md" in p for p in problems)
    assert not any("docs/changelog.html" in p for p in problems)
