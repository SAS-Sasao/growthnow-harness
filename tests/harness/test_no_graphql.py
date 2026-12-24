"""クラウドのセッションで動かない GitHub の呼び方（GraphQL）を、道具・手順・許可の表に残さない（backlog 353）。

クラウドのセッションの GitHub の代理は GraphQL を 403 で拒み、GraphQL を使う `gh pr`・`gh issue`・`gh repo view` も拒む。
REST の `gh api repos/<owner>/<repo>/...` と `payload/tools/gh_rest.py` を使う。
`gh api` の `{owner}/{repo}` の置き換え文字は gh が git の remote から解くので、代理の URL では解けない見込みがあり、使わない。"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]

# 見るファイル（道具・Skill・担当の定義・設定・権限の表・手引き・根の決まり）
SCAN = ["bin/*.py", "payload/tools/*.py", "payload/.claude/**/*.md", "payload/.claude/settings.json",
        "payload-infra/.claude/**/*.md", "payload-infra/.claude/settings.json", "payload-infra/tools/*.py",
        "payload/templates/standards/lead-authority.yaml", "CLAUDE.md", ".claude/**/*.md", "docs/*.md"]
# 見ないファイルと理由
SKIP = {
    "docs/changelog.md": "過去の版の記録",
    "docs/backlog.md": "後でやることの記録（置き換える前の形を名指しする）",
    "payload/tools/gh_rest.py": "置き換え先の道具。説明の文で置き換える前の形を名指しする",
    "payload-infra/tools/gh_rest.py": "同じ道具の写し（基盤の案件には payload/tools が無い。写しの一致は下の試験で見る）",
}
# 見ない行（ファイル, 行に含む文字）と理由
SKIP_LINES = {
    ("docs/guide-lead.md", "守りの hooks が `gh pr merge` を止め"): "測りの記録（止めた形の名前）",
    (".claude/skills/harness-dev/references/pitfalls.md", "| P28 | `gh pr edit` を `--repo` なしで打ち"): "過去の失敗の記録（打った形の名前。対策の欄は gh_rest.py を指す）",
}
CALLS = [
    (re.compile(r"(?<![\w\\-])gh\s+(pr|issue|project)\s"), "gh pr・gh issue・gh project は GraphQL を使う"),
    (re.compile(r"(?<![\w\\-])gh\s+repo\s+(view|list|edit)\b"), "gh repo view・list・edit は GraphQL を使う"),
    (re.compile(r"""["']gh["']\s*,\s*["'](pr|issue|project)["']"""), "道具から gh pr・gh issue を呼んでいる"),
    (re.compile(r"""["']gh["']\s*,\s*["']repo["']\s*,\s*["'](view|list|edit)["']"""), "道具から gh repo view・list を呼んでいる"),
    (re.compile(r"\bgh\s+api\s+graphql\b|[\"']graphql[\"']"), "GraphQL の口"),
    (re.compile(r"repos/\{\{?owner\}?\}/\{\{?repo\}?\}"), "{owner}/{repo} の置き換え文字（gh_rest の {repo} か repo() を使う）"),
]


def files():
    seen = set()
    for g in SCAN:
        for p in sorted(ROOT.glob(g)):
            rel = p.relative_to(ROOT).as_posix()
            if p.is_file() and rel not in SKIP and "/hooks/" not in rel and rel not in seen:
                seen.add(rel)
                yield rel, p


def hits(rel: str, text: str) -> list[str]:
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        if any(f == rel and s in line for (f, s) in SKIP_LINES):
            continue
        for pat, why in CALLS:
            if pat.search(line):
                out.append(f"{rel}:{n}: {why}: {line.strip()[:100]}")
    return out


def test_GraphQL_を使う呼び方が残っていない():
    bad = [h for rel, p in files() for h in hits(rel, p.read_text(encoding="utf-8"))]
    assert bad == [], "クラウドのセッションでは動かない。gh api（REST）か tools/gh_rest.py にする:\n" + "\n".join(bad)


def test_見張りが拾う形と拾わない形():
    for line in ("gh pr create --draft", "`gh issue list --label x`", '["gh", "pr", "view", "3"]', "gh repo view --json x",
                 "gh api graphql -f query=x", 'f"repos/{{owner}}/{{repo}}/pulls"', "gh api repos/{owner}/{repo}/pulls"):
        assert hits("x.md", line), line
    for line in ("gh api repos/o/r/pulls/3", "uv run python tools/gh_rest.py pr-view 3", "gh run list", "gh workflow run x",
                 r"'gh\s+pr\s+(merge|ready)\b'", "gh-pr-x", "gh_rest.py pr-create"):
        assert not hits("x.md", line), line


def test_見ないファイルと行は理由を持ち_実在する():
    for rel, why in {**SKIP, **{f: w for (f, _), w in SKIP_LINES.items()}}.items():
        assert why and (ROOT / rel).is_file(), rel
    for (rel, s) in SKIP_LINES:
        assert s in (ROOT / rel).read_text(encoding="utf-8"), (rel, s)


def test_基盤の写しの道具は_本体の道具と同じ():
    """基盤の案件（payload-infra）は payload/tools を持たないので写しを置く。片方だけ直すと食い違う。"""
    a, b = (ROOT / "payload/tools/gh_rest.py").read_bytes(), (ROOT / "payload-infra/tools/gh_rest.py").read_bytes()
    assert a == b, "payload/tools/gh_rest.py を直したら payload-infra/tools/gh_rest.py にも写す"
