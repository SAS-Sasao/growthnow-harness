#!/usr/bin/env python3
"""release — 改版履歴の断片（docs/changes/*.md）から版を出す。PR が断片の決まりに合うかも見る。

  python3 bin/release.py check [--base REF] [--head REF]     # PR の検査（CI の changes の job。最後の行に release_only=true|false）
  uv run python bin/release.py build [--version X.Y.Z] [--date YYYY-MM-DD]   # 断片を集めて版を出す（統括が版を出す枝で回す）

PR は改版履歴（docs/changelog.md）と harness.yaml の版を触らず、docs/changes/<短い名>.md に断片を 1 つ置く。
版と改版履歴の同じ行を取り合わないので、PR を取り込み直さずに並べてマージできる。区切りで build を回した 1 本の PR が、
断片を表の行と詳細の節へ移し、版を上げ、断片を消す（towncrier・changesets・GitLab の changelogs/unreleased と同じ考え）。
書き方は docs/changes/README.md。CI で uv を入れずに回すため、標準の Python だけで書く（markdown を使う HTML は build_docs.py）。
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime
import pathlib
import re
import subprocess
import sys
import zoneinfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
FRAG_DIR = "docs/changes"
CHANGELOG = "docs/changelog.md"
MANIFEST = "harness.yaml"
# 分類。表と詳細に並べる順でもある（壊すおそれのある変更を先に読ませる）
KINDS = ("消した", "変えた", "足した", "直した", "文書")
LEVELS = ("patch", "minor")   # 0.x の間は major を使わない。案件が同期の後に作り直し・移行を要する変更は minor
KEYS = ("分類", "版", "pr")
# 版を出す PR が変えてよい原本（断片は消すだけ）。生成物（generated）はどの PR でも数えない
RELEASE_FILES = {MANIFEST, CHANGELOG}
# 断片が要らない変更（ハーネスの中身を変えない。CLAUDE.md の「版を上げない」と同じ範囲）
EXEMPT = ("docs/backlog.md", "docs/notes/", f"{FRAG_DIR}/README.md")
UNRELEASED = ("版を上げていない変更は、`docs/changes/` に 1 件 1 ファイルの断片で置く（書き方は `docs/changes/README.md`）。"
              "版を出すときに `bin/release.py build` が断片を集め、下の表と詳細の節へ移して断片を消す。この節には書かない。")
TABLE_SEP = "|---|---|---|---|"
BUILD = "uv run python bin/release.py build"
# 公開する改版履歴に残さない形: 人の発言の引用と、その日付（「オーナーに出す」のような役割の語は書いてよい）
QUOTE = re.compile(r"オーナー(?:の)?(?:指摘|発言|指示|判断|決定)?[ \t（(:：]*(?:「|(?:\d{4}[-/])?\d{1,2}[-/]\d{1,2})")
DETAIL_HEAD = re.compile(r"^## \d+\.\d+\.\d+ の詳細$", re.M)


class FragmentError(ValueError):
    pass


class ReleaseError(RuntimeError):
    pass


@dataclasses.dataclass
class Fragment:
    name: str
    kind: str
    level: str
    summary: str
    detail: str
    pr: int | None


@dataclasses.dataclass
class CheckResult:
    problems: list[str]
    release: bool


# ---------- 断片 ----------

def valid_name(name: str) -> bool:
    return re.fullmatch(r"[0-9a-z][0-9a-z.-]*\.md", name) is not None


def parse_fragment(text: str, name: str) -> Fragment:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---" or "---" not in [x.strip() for x in lines[1:]]:
        raise FragmentError(f"{name}: 前書き（--- で囲んだ 分類・版）が無い")
    end = 1 + [x.strip() for x in lines[1:]].index("---")
    problems, values = [], {}
    for raw in lines[1:end]:
        line = re.sub(r"\s+#.*$", "", raw).strip()
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if key not in KEYS:
            problems.append(f"知らない項目「{key}」（書けるのは {'・'.join(KEYS)}）")
        values[key] = value
    kind = values.get("分類", "")
    if kind not in KINDS:
        problems.append(f"分類は {'・'.join(KINDS)} のどれか（「{kind}」）")
    level = values.get("版", "") or "patch"
    if level not in LEVELS:
        problems.append(f"版は patch か minor（「{level}」）。0.x の間は major を使わない")
    pr = None
    if values.get("pr"):
        if values["pr"].lstrip("#").isdigit():
            pr = int(values["pr"].lstrip("#"))
        else:
            problems.append(f"pr は PR の番号（「{values['pr']}」）")
    body = lines[end + 1:]
    while body and not body[0].strip():
        body.pop(0)
    summary = body[0].strip() if body else ""
    if not summary:
        problems.append("概要（前書きの次の 1 行）が無い")
    detail = "\n".join(body[1:]).strip("\n").rstrip()
    if m := QUOTE.search("\n".join(body)):
        problems.append(f"人の発言の引用か日付がある（「{m[0]}」）。改版履歴は公開するので、決めた中身だけを書く")
    if problems:
        raise FragmentError(f"{name}: " + "。".join(problems))
    return Fragment(name, kind, level, summary, detail, pr)


def fragments(root: pathlib.Path) -> list[pathlib.Path]:
    d = root / FRAG_DIR
    return sorted(p for p in d.glob("*.md") if p.name != "README.md") if d.is_dir() else []


def is_fragment(path: str) -> bool:
    return path.startswith(f"{FRAG_DIR}/") and path.endswith(".md") and path != f"{FRAG_DIR}/README.md"


# ---------- 版 ----------

def parse_version(v: str) -> tuple[int, int, int]:
    m = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", v.strip())
    if not m:
        raise ReleaseError(f"版の形が X.Y.Z でない（「{v}」）")
    return int(m[1]), int(m[2]), int(m[3])


def bump(version: str, level: str) -> str:
    major, minor, patch = parse_version(version)
    return f"{major}.{minor + 1}.0" if level == "minor" else f"{major}.{minor}.{patch + 1}"


def level_of(levels: list[str]) -> str:
    return "minor" if "minor" in levels else "patch"


def newer(a: str, b: str) -> bool:
    return parse_version(a) > parse_version(b)


def read_version(text: str) -> str:
    m = re.search(r"(?m)^version:[ \t]*(\S+)", text)
    return m[1] if m else ""


def set_version(text: str, version: str) -> str:
    return re.sub(r"(?m)^(version:[ \t]*)\S+", lambda m: m[1] + version, text, count=1)


# ---------- 改版履歴 ----------

def escape(s: str) -> str:
    return s.replace("|", "\\|")


def first_sentence(s: str) -> str:
    """最初の文（詳細の見出し）。括弧の中の「。」では切らない。括弧が閉じていなければ全文。"""
    depth = 0
    for i, c in enumerate(s):
        if c in "（(「『":
            depth += 1
        elif c in "）)」』":
            depth = max(depth - 1, 0)
        elif c == "。" and not depth:
            return s[: i + 1]
    return s


def ordered(frags: list[Fragment]) -> list[Fragment]:
    return sorted(frags, key=lambda f: (KINDS.index(f.kind), f.pr if f.pr is not None else 10 ** 9, f.name))


def table_row(version: str, date: str, frags: list[Fragment]) -> str:
    frags = ordered(frags)
    prs = ", ".join(f"#{n}" for n in sorted({f.pr for f in frags if f.pr is not None})) or "—"
    cell = "<br>".join(f"{f.kind}: {escape(f.summary)}" for f in frags)
    if any(f.detail for f in frags):
        cell += f"（下の「{version} の詳細」）"
    return f"| {version} | {date} | {prs} | {cell} |"


def detail_section(version: str, frags: list[Fragment]) -> str:
    parts = [f"## {version} の詳細\n"]
    for f in ordered([f for f in frags if f.detail]):
        pr = f"（PR #{f.pr}）" if f.pr is not None else ""
        parts.append(f"### {first_sentence(f.summary)}{pr}\n\n{f.detail}\n")
    return "\n".join(parts) if len(parts) > 1 else ""


def insert(text: str, row: str, section: str) -> str:
    # 未リリースの節は決まった文にする（PR はこの節を書かない。前の運用の「- なし」も消える）
    text = re.sub(r"(?ms)^(## 未リリースの変更\n).*?(?=^## )", lambda m: f"{m[1]}\n{UNRELEASED}\n\n", text, count=1)
    head = text.find("## 版の一覧")
    sep = text.find(f"\n{TABLE_SEP}\n", head)
    if head < 0 or sep < 0:
        raise ReleaseError(f"{CHANGELOG} に「## 版の一覧」の表が無い")
    at = sep + len(TABLE_SEP) + 2
    text = text[:at] + row + "\n" + text[at:]
    if section:
        m = DETAIL_HEAD.search(text)
        text = text[: m.start()] + section + "\n" + text[m.start():] if m else text.rstrip("\n") + "\n\n" + section
    return text


def top_version(changelog: str) -> str:
    sep = changelog.find(f"\n{TABLE_SEP}\n", max(changelog.find("## 版の一覧"), 0))
    if sep < 0:
        return ""
    row = changelog[sep + len(TABLE_SEP) + 2:].split("\n", 1)[0]
    return row.split("|")[1].strip() if row.startswith("|") else ""


# ---------- git ----------

def git(root: pathlib.Path, *args: str, check: bool = True) -> str:
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise ReleaseError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def show(root: pathlib.Path, ref: str, path: str) -> str:
    return git(root, "show", f"{ref}:{path}", check=False)


def find_pr(root: pathlib.Path, path: str) -> int | None:
    """断片を main に入れた merge commit（GitHub の「Merge pull request #N」）から PR の番号を引く。"""
    out = git(root, "log", "--first-parent", "--diff-merges=first-parent", "--diff-filter=A", "--format=%s", "HEAD", "--", path)
    for line in out.splitlines():
        m = re.match(r"Merge pull request #(\d+)", line)
        if m:
            return int(m[1])
    return None


# ---------- 版を出す ----------

def build(root: pathlib.Path, version: str | None = None, date: str | None = None) -> str:
    paths = fragments(root)
    if not paths:
        raise ReleaseError(f"出す断片が無い（{FRAG_DIR}/ に README.md のほかの断片が無い）")
    frags, problems = [], []
    for p in paths:
        if not valid_name(p.name):
            problems.append(f"{p.name}: 名前は小文字の英数とハイフン（例: 2026-12-25-changelog-fragments.md）")
            continue
        try:
            frags.append(parse_fragment(p.read_text(encoding="utf-8"), p.name))
        except FragmentError as e:
            problems.append(str(e))
    if problems:
        raise ReleaseError("断片が決まりに合わない。直してから回す:\n" + "\n".join(problems))
    for f in frags:
        if f.pr is None:
            f.pr = find_pr(root, f"{FRAG_DIR}/{f.name}")
    manifest = (root / MANIFEST).read_text(encoding="utf-8")
    current = read_version(manifest)
    new = version or bump(current, level_of([f.level for f in frags]))
    if not newer(new, current):
        raise ReleaseError(f"版は下げない（今は {current}、出そうとした版は {new}）")
    date = date or datetime.datetime.now(zoneinfo.ZoneInfo("Asia/Tokyo")).date().isoformat()
    changelog = (root / CHANGELOG).read_text(encoding="utf-8")
    changelog = insert(changelog, table_row(new, date, frags), detail_section(new, frags))
    (root / CHANGELOG).write_text(changelog, encoding="utf-8")
    (root / MANIFEST).write_text(set_version(manifest, new), encoding="utf-8")
    for p in paths:
        p.unlink()
    return new


def build_with_html(root: pathlib.Path, version: str | None = None, date: str | None = None) -> str:
    """版を出し、HTML を作り直す。HTML を作れなければ、断片・改版履歴・版を元のままにして止める。"""
    def failed(err: str) -> ReleaseError:
        why = (err.strip().splitlines() or ["理由の出力なし"])[-1]
        return ReleaseError(f"HTML を作れないので、断片も版も変えていない（{why}）。`{BUILD}` で打つ")

    r = subprocess.run([sys.executable, "-B", "-c", "import build_docs"], cwd=root / "bin", capture_output=True, text=True)
    if r.returncode != 0:
        raise failed(r.stderr)
    before = {p: p.read_bytes() for p in (root / CHANGELOG, root / MANIFEST, *fragments(root))}
    new = build(root, version, date)
    r = subprocess.run([sys.executable, "-B", str(root / "bin/build_docs.py")], cwd=root, stderr=subprocess.PIPE, text=True)
    if r.returncode != 0:   # 読み込めても、作る途中で落ちることがある
        for p, data in before.items():
            p.write_bytes(data)
        raise failed(r.stderr)
    return new


# ---------- PR の検査 ----------

def generated(path: str) -> bool:
    """build_docs.py の生成物（docs/*.html・検索の索引）。全部の頁が横の目次を持つので、頁を足すと changelog.html も変わる。
    生成物が原本と合っているかは build_docs.py --check の受け持ちで、この検査は原本（docs/changelog.md・harness.yaml）だけで決める。"""
    return (path.startswith("docs/") and path.count("/") == 1 and path.endswith(".html")) or path == "docs/search-index.json"


def needs_fragment(path: str) -> bool:
    return not generated(path) and not any(path == e or (e.endswith("/") and path.startswith(e)) for e in EXEMPT)


def check(root: pathlib.Path, base: str, head: str) -> CheckResult:
    mb = git(root, "merge-base", base, head).strip()
    diff = [line.split("\t", 1) for line in git(root, "-c", "core.quotepath=false", "diff", "--name-status", "--no-renames", mb, head).splitlines() if line]
    v_base, v_head = read_version(show(root, mb, MANIFEST)), read_version(show(root, head, MANIFEST))
    problems: list[str] = []
    if v_base != v_head:
        if not newer(v_head, v_base):
            problems.append(f"版は下げない（{v_base} → {v_head}）")
        others = [p for s, p in diff if p not in RELEASE_FILES and not generated(p) and not (is_fragment(p) and s == "D")]
        if others:
            problems.append(f"版を出す PR に他の変更を混ぜない（{', '.join(others)}）。版を上げるのは bin/release.py build で作る版を出す PR だけで、"
                            f"普段の PR は {MANIFEST} の版と {CHANGELOG} を触らず {FRAG_DIR}/ に断片を置く")
        if set_version(show(root, mb, MANIFEST), v_head) != show(root, head, MANIFEST):
            problems.append(f"版を出す PR は {MANIFEST} の version の行だけを変える")
        deleted = [p for s, p in diff if s == "D" and is_fragment(p)]
        if not deleted:
            problems.append(f"版を出す PR は断片（{FRAG_DIR}/）を集めて消す。bin/release.py build で作る")
        changelog = show(root, head, CHANGELOG)
        if top_version(changelog) != v_head:
            problems.append(f"{CHANGELOG} の表の一番上の行が {v_head} でない（「{top_version(changelog)}」）")
        for p in deleted:
            try:
                f = parse_fragment(show(root, mb, p), p.rsplit("/", 1)[1])
            except FragmentError:
                continue
            if escape(f.summary) not in changelog:
                problems.append(f"{f.name}: 消した断片の概要が {CHANGELOG} に無い（断片を消すだけで版の節へ移していない）")
        return CheckResult(problems, True)
    touched = False
    for s, p in diff:
        if p == CHANGELOG:
            problems.append(f"{p} は直接直さない。変更は {FRAG_DIR}/<短い名>.md に断片で置く（版を出す PR が改版履歴へ移す。"
                            f"前の運用で書いた未リリースの行は断片に移し、{p} は origin/main の形に戻してから bin/build_docs.py で HTML を作り直す）")
        elif is_fragment(p):
            name = p.rsplit("/", 1)[1]
            if s == "D":
                problems.append(f"{name}: 断片は消さない（消すのは版を出す PR だけ）")
                continue
            touched = True
            if not valid_name(name):
                problems.append(f"{name}: 名前は小文字の英数とハイフン（例: 2026-12-25-changelog-fragments.md）")
            try:
                parse_fragment(show(root, head, p), name)
            except FragmentError as e:
                problems.append(str(e))
    content = [p for _, p in diff if needs_fragment(p)]
    if content and not touched:
        problems.append(f"改版履歴の断片が無い。{FRAG_DIR}/<短い名>.md を 1 つ足す（書き方は {FRAG_DIR}/README.md。"
                        f"断片が要らないのは {'・'.join(EXEMPT)} だけの変更）")
    return CheckResult(problems, False)


# ---------- コマンド ----------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="PR の変更が断片の決まりに合うか")
    c.add_argument("--root", default=str(ROOT))
    c.add_argument("--base", default="origin/main")
    c.add_argument("--head", default="HEAD")
    b = sub.add_parser("build", help="断片を集めて版を出す")
    b.add_argument("--root", default=str(ROOT))
    b.add_argument("--version", help="出す版（既定は断片の 版 の一番大きい上げ方）")
    b.add_argument("--date", help="日付（既定は今日。JST）")
    b.add_argument("--no-html", action="store_true", help="docs/changelog.html を作り直さない")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    try:
        if a.cmd == "check":
            r = check(root, a.base, a.head)
            for p in r.problems:
                print(f"release: {p}")
            if not r.problems:
                print(f"release: 決まりに合う（{'版を出す PR' if r.release else '普段の PR'}）")
            print(f"release_only={'true' if r.release and not r.problems else 'false'}")
            return 1 if r.problems else 0
        n = len(fragments(root))
        new = (build if a.no_html else build_with_html)(root, a.version, a.date)
        print(f"release: 版を {new} にした（断片 {n} 件を {CHANGELOG} へ移して消した）。"
              f"git add {MANIFEST} {CHANGELOG} docs/changelog.html docs/search-index.json {FRAG_DIR} して、版を出す PR を 1 本出す")
        return 0
    except ReleaseError as e:
        print(f"release: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
