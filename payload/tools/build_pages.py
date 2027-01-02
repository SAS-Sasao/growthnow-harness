"""build_pages — 生成した文書（deliverables/）を GitHub Pages に出す形にまとめる。

- main の deliverables/ をサイトの直下に置く
- 開いている PR の deliverables/ を pr/{番号}/ に置き、各ページの先頭に「プレビュー」の帯を入れる
- サイトの直下の index.html の先頭に、プレビューの一覧の帯を入れる

- 社内向けの文書のうち、render が一覧（LIST）に書いたもの（名前は _ のまま）は、リポジトリも Pages のサイトも非公開と
  確かめられたとき（--repo と gh の API。site_private）だけ載せ、入口の index.html に一覧の帯を入れる。公開のとき・
  確かめられないときに止める印（STOP。単金・見積・個人の名前を持つ文書に「出す」の行がある）の行があれば失敗する
  （統括 2026-12-25。backlog 121 のオーナーの決め）
- 全部の文書に作成者・改版者・レビュー者・承認者の名前が載るので、main に架空と分からない名前（参画者の表に架空の印 meta.names: fictional が
  無い名前・改版の記録に直に書いた表に無い名前）があれば、サイト全体を組み立てずに失敗する（names_guard。統括 2026-12-26）。
  配信するのは、リポジトリも Pages のサイトも非公開と確かめられたときだけ。名前が 1 つも無い案件は止めない
- 公開に載せられない物が main にあれば失敗する。開いている PR にあれば、その PR のプレビューだけを外して知らせ、配信は続ける

使い方（workflow docs-pages の中で呼ぶ）:
    python tools/build_pages.py --main main/deliverables --preview 12=pr12/deliverables:"要件定義 1 回目" --out _site --repo o/r
"""
from __future__ import annotations

import argparse
import html
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote

STYLE = (
    "position:sticky;top:0;z-index:50;margin:0;padding:.5rem 1rem;font:14px/1.5 system-ui,sans-serif;"
    "background:#5a3d00;color:#fff7e0;border-bottom:1px solid #2b1d00"
)
LINK = "color:#ffe7a3;text-decoration:underline"


def _inject(page: Path, bar: str) -> None:
    s = page.read_text(encoding="utf-8")
    m = re.search(r"<body[^>]*>", s, re.I)
    s = s[: m.end()] + bar + s[m.end():] if m else bar + s
    page.write_text(s, encoding="utf-8")


def preview_bar(number: str, title: str, root: str) -> str:
    t = html.escape(title)
    return (f'<div role="note" style="{STYLE}">プレビュー: 変更の確認依頼 No.{html.escape(number)}「{t}」の文書。'
            f'まだ承認していない。<a style="{LINK}" href="{root}">承認済みの文書（main）へ</a></div>')


def index_bar(previews: list[tuple[str, str]]) -> str:
    if not previews:
        return ""
    items = "・".join(f'<a style="{LINK}" href="pr/{html.escape(n)}/">変更の確認依頼 No.{html.escape(n)} {html.escape(t)}</a>'
                      for n, t in previews)
    return f'<div role="note" style="{STYLE}">レビュー中の文書（プレビュー）: {items}</div>'


# 社内向けの頁（_trace.html など、名前が _ で始まるもの）は Pages に出さない。Pages は誰でも開けるため
INTERNAL = shutil.ignore_patterns("_*")
LIST = "_pages-internal.txt"   # render が書く、非公開のサイトでだけ載せる社内向けの文書の一覧
STOP = "公開なら止める"         # 単金・見積・個人の名前を持つ文書の行の印
PRIVATE_HEAD = "社内向けの文書（非公開のサイトだけに載せる）"


def site_private(repo: str, run=subprocess.run) -> bool:
    """リポジトリの公開の範囲が private か internal で、かつ Pages のサイトの public が false のときだけ真。
    非公開のリポジトリでも Pages のサイトは公開になり得る（GitHub Docs「Creating a GitHub Pages site」の警告。
    私的な公開は「Changing the visibility of your GitHub Pages site」）。API が答えないときは非公開と言わない。"""
    if not repo:
        return False

    def ask(path: str, jq: str) -> str:
        try:
            p = run(["gh", "api", path, "--jq", jq], capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return ""
        return p.stdout.strip() if p.returncode == 0 else ""
    return ask(f"repos/{repo}", ".visibility") in ("private", "internal") and ask(f"repos/{repo}/pages", ".public") == "false"


def _listed(src: Path) -> list[tuple[str, bool]]:
    """一覧の行（ファイル, 止める印）。外を指す行（絶対パス・..）と、名前が _ で始まらない行は読まない。"""
    p = src / LIST
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        rel, _, mark = line.partition("\t")
        rel = rel.strip()
        parts = Path(rel).parts
        if not rel or rel.startswith("/") or ".." in parts or not parts[-1].startswith("_"):
            continue
        f = (src / rel).resolve()
        if src.resolve() not in f.parents or not f.is_file():
            continue
        out.append((rel, mark.strip() == STOP))
    return out


def _copy_listed(src: Path, dst: Path, private: bool) -> tuple[list[str], list[str]]:
    """一覧の社内向けの頁を、非公開のサイトでだけ写す。(写したファイル, 止める行)。"""
    copied, stops = [], []
    for rel, stop in _listed(src):
        if private:
            (dst / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / rel, dst / rel)
            copied.append(rel)
        elif stop:
            stops.append(rel)
    return copied, stops


def gate_files(tree: Path, root: Path) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """公開の木（名前が _ で始まらないファイル）に入った社内向けの文書を外す。root は案件の原本の場所。
    (止めるもの, 外すだけでよいもの)。外すだけでよいのは、出さないと決めた案件概要の古い版（止めると、前に出した版が載ったままになる）。"""
    import tailor
    stop, stale = [], []
    for p in sorted(tree.rglob("*")):
        rel = p.relative_to(tree)
        if not p.is_file() or any(x.startswith("_") for x in rel.parts):
            continue
        did = p.name.split("_")[0]
        old = tailor.closed_row(root, did) if did in tailor.PUBLIC_INTERNAL else ""
        why = old or tailor.public_file_gate(rel.as_posix(), p.read_text(encoding="utf-8", errors="ignore") if p.suffix.lower() in (".html", ".htm") else "", root)
        if why:
            p.unlink()
            (stale if old else stop).append((rel.as_posix(), why))
    return stop, stale


def _links(tree: Path, pages) -> set[str]:
    """pages のリンクが指すファイル（tree からのパス）。フォルダを指すリンクは、その中の index.html も。"""
    got: set[str] = set()
    for page in pages:
        if not page.is_file():
            continue
        base = page.parent.relative_to(tree).as_posix()
        for x in re.findall(r'(?:href|src)="([^"]+)"', page.read_text(encoding="utf-8", errors="ignore")):
            ref = unquote(html.unescape(x)).partition("#")[0].partition("?")[0]
            if ref and "://" not in ref:
                to = posixpath.normpath(posixpath.join(base, ref))
                got |= {to, posixpath.normpath(posixpath.join(to, "index.html"))}
    return got


def drop_unlisted(tree: Path, root: Path) -> tuple[list[str], list[str]] | None:
    """公開の木 tree のうち、道具が作った物の記録（made_files.RECORD）に無い物を外す。(外した物, うち外すと公開する物が欠ける物)。
    記録の無い案件は None（何も外さない）。社内向けの印が付かないファイル（改名した控え・pptx・xlsx）は中身で見分けられないので、
    許す一覧の側で守る。写した先を数える（フォルダへのリンクの中身も、写した先では普通のファイルになる）。
    欠ける物は、入口の頁かそこからリンクのある物と、残るページからリンクのある道具の物（道具の印があるか、印を持てない css・js）。
    人が置いた物は、ページからリンクがあっても外すだけにする（人が置いた物で公開を止めない）。"""
    import made_files
    made = made_files.read(root)
    if made is None:
        return None
    entry, gone, tool = _links(tree, [tree / "index.html"]), [], set()
    for p in sorted(tree.rglob("*")):
        rel = p.relative_to(tree)
        if p.is_file() and rel.as_posix() != ".nojekyll" and not any(x.startswith("_") for x in rel.parts) and rel.as_posix() not in made:
            if p.suffix in (".css", ".js") or made_files.marked(p):
                tool.add(rel.as_posix())
            gone.append(rel.as_posix())
    for x in gone:
        (tree / x).unlink()
    linked = _links(tree, tree.rglob("*.html"))   # 外した後なので、公開に残るページだけ
    return gone, [x for x in gone if x == "index.html" or x in entry or x in tool and x in linked]


def _tell_unlisted(names: list[str]) -> None:
    """外した物の名前を、実行の要約に出す。"""
    said = (f"道具が作った物の一覧（.harness/made-files.txt）に無いファイル {len(names)} 件は、公開に出さなかった: {'・'.join(names)}。"
            "出す文書は tools/render.py で作り直し、記録と一緒にコミットする")
    print(f"::warning title=公開に出さなかったファイル::{said}")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as f:
            f.write(said + "\n")


def names_gap(root: Path) -> str:
    """文書に出る名前を、だれでも読める所に出せない理由（無ければ空）。理由に人の名前は書かない。
    参画者の表に名前のある人がいて架空の印が無い（検査 PK6 と同じ kickoff.unmarked_names）・改版の記録に表に無い名前が直に書いてある
    （表の印はその人に及ばない）・どちらかの原本が読めず、名前があるか分からない、のどれか。名前が 1 つも無い案件は止めない。"""
    import kickoff
    import people
    import revisions
    import source_yaml
    import tailor
    if not (root / "docs").is_dir():
        return "文書の原本（docs/）が無く、名前が載っているか分からない"
    p = root / tailor.STAKEHOLDERS   # 文書の名前はここから引く（people.load）。別の場所に置いた案件は PK6 と同じ探し方
    p = p if p.is_file() else kickoff.src_path(root, "stakeholders.yaml") or p
    broken = f"参画者の表（{tailor.STAKEHOLDERS}）が読めない（まず形を直す）"
    try:
        st = source_yaml.safe_load(p.read_text(encoding="utf-8")) if p.is_file() else None
    except (OSError, UnicodeDecodeError, source_yaml.YAMLError):
        return broken
    st = {} if st is None else st
    rows = (st.get("items") or []) if isinstance(st, dict) else None
    if not isinstance(rows, list) or not all(isinstance(x, dict) for x in rows):
        return broken
    if kickoff.unmarked_names(st):
        return f"参画者の表（{tailor.STAKEHOLDERS}）に、名前が架空である印（meta.names: {tailor.NAMES_MARK}）が無い"
    try:
        found = revisions.outsiders(revisions.load(root), people.People(rows))
    except (OSError, ValueError):   # Broken も ValueError
        return f"改版の記録（{revisions.FILE}）が読めない（まず形を直す）"
    if found:
        where = "・".join(dict.fromkeys(f"{v} の{w}" for v, w, _ in found))
        return f"改版の記録（{revisions.FILE}）の {where} に、参画者の表に無い名前が直に書いてある（表に行を足し、ID で書く）"
    return ""


def names_guard(main: Path | None, previews: list[tuple[str, Path, str]], site: bool,
                repo: str = "") -> tuple[str, list[tuple[str, Path, str]]]:
    """名前の載った文書を、だれでも読める所に出さない関門。(main で止める理由。無ければ空, 載せてよいプレビュー)。
    site はリポジトリも Pages のサイトも非公開と確かめられたか（site_private）。真のときだけ、架空と分からない名前があっても配信する。
    リポジトリの公開の範囲（kickoff.visibility）は、止める文に書くためだけに聞く。確認依頼の側の理由は、gate_files と同じく
    そのプレビューだけを外す。"""
    gap = names_gap(main.resolve().parent) if main and main.is_dir() else ""
    gaps = {n: names_gap(src.resolve().parent) for n, src, _ in previews if src.is_dir()}
    if site or not (gap or any(gaps.values())):
        return "", previews
    import kickoff
    import tailor
    home = main.resolve().parent if main else Path.cwd()
    private, how = kickoff.visibility(home if home.is_dir() else Path.cwd(), asked=repo)
    state = {True: "リポジトリは非公開だが、Pages のサイトが公開か、公開か分からない", False: f"リポジトリが公開（{how}）"}.get(
        private, f"リポジトリが非公開と確かめられない（{how}）")
    fix = (f"直し方は次のどれか: 名前が全部架空なら、参画者の表（{tailor.STAKEHOLDERS}）の先頭に meta: {{names: {tailor.NAMES_MARK}}} を書く。"
           "実在の人がいるなら印を付けず、リポジトリと Pages のサイトを非公開にするか、名前を伏せ字（P-07 など）か役割だけにして文書を作り直す")
    if gap:
        return (f"{state}。{gap}。文書には作成者・改版者・レビュー者・承認者の名前が載るので、サイト全体を配信しない。{fix}。"
                "前に配信した版は Pages に残るので、実在の名前が載っていれば GitHub の Pages の設定で公開をやめる"), previews
    for n, why in gaps.items():
        if why:
            print(f"::warning title=プレビューを載せなかった::変更の確認依頼 No.{n}: {state}。{why}。{fix}")
    return "", [x for x in previews if not gaps.get(x[0])]


def _say(found: list[tuple[str, str]]) -> str:
    return "・".join(f"{r}: {w}" for r, w in found)


def private_bar(files: list[str]) -> str:
    if not files:
        return ""
    items = "・".join(f'<a style="{LINK}" href="{html.escape(f)}">{html.escape(Path(f).stem.lstrip("_"))}</a>' for f in files)
    return f'<div role="note" style="{STYLE}">{PRIVATE_HEAD}: {items}</div>'


def _broken(e: Exception, src: Path) -> str:
    """組み立てられなかった理由。写せなかったファイルは名前を出す（手元のパスは出さない）。"""
    if isinstance(e, shutil.Error) and e.args and isinstance(e.args[0], list):
        names = [os.path.relpath(row[0], src) for row in e.args[0][:5]]
        return f"写せないファイル: {'・'.join(names)}"
    return type(e).__name__


def build(main: Path | None, previews: list[tuple[str, Path, str]], out: Path, private: bool = False) -> int:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / ".nojekyll").write_text("", encoding="utf-8")
    stops: list[str] = []
    main_private: list[str] = []
    blocked: list[tuple[str, str]] = []
    stale: list[tuple[str, str]] = []
    unlisted: list[str] = []
    cut: list[str] = []   # main で、公開するページからリンクがあるのに記録に無くて外した物
    # 公開の関門（tools/tailor.py の public_file_gate）。非公開のサイトでも、名前が _ で無い物は公開の扱いで見る
    if main and main.is_dir():
        shutil.copytree(main, out, dirs_exist_ok=True, ignore=INTERNAL)
        main_private, stops = _copy_listed(main, out, private)
        blocked, stale = gate_files(out, main.resolve().parent)
        got = drop_unlisted(out, main.resolve().parent)
        if got is None:
            print("build_pages: 道具が作った物の記録（.harness/made-files.txt）が無いので、一覧に無いファイルは外していない。tools/render.py で作り直すと記録ができる")
        else:
            unlisted, cut = got
    listed: list[tuple[str, str]] = []
    for number, src, title in previews:
        if not src.is_dir():
            continue
        try:
            # 組み立ては公開の木の外でする。外す依頼のファイルが消せなくても、公開の木には入らない
            with tempfile.TemporaryDirectory(prefix=".preview-", dir=out.parent, ignore_cleanup_errors=True) as tmp:
                stage = Path(tmp) / "pr"
                shutil.copytree(src, stage, ignore=INTERNAL)
                _c, s_ = _copy_listed(src, stage, private)
                bad, old = gate_files(stage, src.resolve().parent)
                got = drop_unlisted(stage, src.resolve().parent)
                stale += [(f"pr/{number}/{r}", w) for r, w in old]
                gone, missing = got or ([], [])
                unlisted += [f"pr/{number}/{r}" for r in gone]
                if bad or s_ or missing:   # 1 本の確認依頼の誤りで、承認済みの文書とほかの確認依頼の配信を止めない。このプレビューだけを外して知らせる
                    why = _say(bad + [(x, "公開のサイトに出せない社内向けの文書に「出す」の行がある") for x in s_]
                               + [(x, "公開するページからリンクがあるのに、.harness/made-files.txt に無い") for x in missing])
                    print(f"::warning title=プレビューを載せなかった::変更の確認依頼 No.{number}: {why}")
                    continue
                for page in stage.rglob("*.html"):
                    if page.is_file():
                        depth = len(page.relative_to(stage).parts) - 1
                        _inject(page, preview_bar(number, title, "../" * (depth + 2)))
                (out / "pr").mkdir(exist_ok=True)
                stage.rename(out / "pr" / number)
        except MemoryError:
            raise
        except Exception as e:   # 壊れたリンク・UTF-8 でない頁など。1 本の確認依頼の誤りで、公開の全部を止めない
            print(f"::warning title=プレビューを載せなかった::変更の確認依頼 No.{number}: 文書を組み立てられない（{_broken(e, src)}）。deliverables/ の壊れたリンクや UTF-8 でない頁などを直す")
            continue
        listed.append((number, title))
    index = out / "index.html"
    if not index.exists():
        index.write_text('<!doctype html><html lang="ja"><head><meta charset="utf-8">'
                         '<meta name="viewport" content="width=device-width,initial-scale=1"><title>文書</title></head>'
                         '<body><main style="font:16px/1.7 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem">'
                         '<h1>文書</h1><p>main にはまだ承認した文書が無い。レビュー中の文書は上の帯から開く。</p></main></body></html>',
                         encoding="utf-8")
    bar = index_bar(listed) + private_bar(main_private)
    if bar:
        _inject(index, bar)
    if unlisted:
        _tell_unlisted(unlisted)
    if stale:
        print(f"build_pages: 出さないと決めた社内向けの文書の古い版を外した（{_say(stale)}）。リポジトリのファイルも消す", file=sys.stderr)
    if blocked:
        print(f"build_pages: 公開の木に入れられない社内向けの文書を外した（{_say(blocked)}）。目録の audience とテーラリングの行、本文を直す",
              file=sys.stderr)
    if stops:
        print("build_pages: リポジトリか Pages のサイトが公開、または公開の範囲を確かめられないのに、単金・見積・個人の名前を持つ"
              f"社内向けの文書に「出す」の行がある（{'・'.join(stops)}）。テーラリングの行を消すか、非公開にして確かめられるようにする",
              file=sys.stderr)
        return 1
    if blocked:
        return 1
    if cut:
        print(f"build_pages: 入口の頁か公開するページからリンクのあるファイル {len(cut)} 件が、道具が作った物の記録（.harness/made-files.txt）に無いので、公開を止める"
              f"（前に配信した版が残る）: {'・'.join(cut)}。tools/render.py で作り直し、記録を成果物と同じコミットに入れる（人が置いた物なら、リンクを消す）", file=sys.stderr)
        return 1
    print(f"build_pages: main={'あり' if main and main.is_dir() else 'なし'}・プレビュー {len(listed)} 件"
          f"・非公開のサイトでだけ載せる社内向けの頁 {len(main_private)} 件 → {out}")
    return 0


def main_cli(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--main", type=Path, default=None)
    ap.add_argument("--preview", action="append", default=[], help="番号=ディレクトリ[:題名]")
    ap.add_argument("--out", type=Path, default=Path("_site"))
    ap.add_argument("--repo", default="", help="owner/name。公開の範囲を gh の API で確かめる（無ければ公開とみなす）")
    a = ap.parse_args(argv)
    previews = []
    for p in a.preview:
        number, _, rest = p.partition("=")
        path, _, title = rest.partition(":")
        previews.append((number, Path(path), title or ""))
    site = site_private(a.repo) if a.repo else False
    stop, previews = names_guard(a.main, previews, site, a.repo)
    if stop:
        print(f"build_pages: {stop}", file=sys.stderr)
        return 1
    return build(a.main, previews, a.out, private=site)


if __name__ == "__main__":
    sys.exit(main_cli())
