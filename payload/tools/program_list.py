#!/usr/bin/env python3
"""program_list — ソースからプログラム一覧（本数・実コードの行数・試験の数・関連図）を作り、一覧とソースのずれを止める。

  uv run python tools/program_list.py write                    # 一覧（docs/00-project/program-list.tsv）をソースから書き直す
  uv run python tools/program_list.py check [--base <ref>]     # 一覧とソースのずれ・分け方に無いファイルで止める。--base から新しく足したソースに先頭の説明が無ければ止める
  uv run python tools/program_list.py size                     # 業務機能ごとの本数・実コード・試験の数を、タブ区切りで出す（見積の根拠に使う）
  uv run python tools/program_list.py book [--out <xlsx>]      # Excel の本（集計・1 行 1 ファイルの一覧・関連図）と、同じ集計の TSV を作る

人が書くのは分け方（docs/02-design/05-modules/program-map.yaml。ひな形は templates/program-map.yaml）だけ。無い案件は、check が「見ていない」と知らせる。
一覧は 1 行 1 ファイルなので、別のファイルを直した枝どうしでは取り合わない。合計は一覧に書かず、size がそのつど数える。
Excel は一覧より古くなる。check は古いことを知らせ、--book を付けたときだけ止める（納める前に使う）。
終わりの値: 0 = ずれ無し / 1 = ずれか、測れない所がある / 2 = 確かめていない所がある（どこにも数えていないソースがある・--base と比べられない）。
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

import customer_words
import deliverable_paths
import program_scan as S
import source_yaml as yaml

TABLE = "docs/00-project/program-list.tsv"
DOC = "DOC-B10"                                  # 文書の目録の番号。本の置き場所と名前は、ほかの成果物と同じく目録から決まる
HEAD = ("区分", "パス", "業務機能", "モジュール", "種類", "規模に数える", "実コード", "全部の行", *S.TEST_KINDS)
UNKNOWN = "数えられない"
SIZE = ("業務機能", "名前", "本数", "実コード", "キロライン", "うち数えられない本数", *S.TEST_KINDS)
INWARD = (".github/", ".devcontainer/")           # 開発の仕組みのファイル。本には載せない
SHOWN = 30                                       # 1 度に出すずれの行


def _book() -> str:
    got = yaml.safe_load((pathlib.Path(__file__).resolve().parent.parent / "docs/documents.yaml").read_text(encoding="utf-8"))
    return "deliverables/" + deliverable_paths.doc_file(next(d for d in got["documents"] if d["id"] == DOC), "xlsx")


BOOK = _book()


def table(m: dict) -> str:
    """1 行 1 ファイルの一覧。試験のファイルは、業務機能ごとに 1 行。"""
    out = [HEAD]
    for r in sorted(m["rows"], key=lambda r: r["path"]):
        out.append(("プログラム", r["path"], r["area"], r["module"] or "", r["kind"], "数える" if r["counted"] else "数えない",
                    UNKNOWN if r["code"] is None else str(r["code"]), str(r["lines"]), "", "", ""))
    for path, got in sorted(m["tests"].items()):
        for area in [a["id"] for a in m["areas"]]:
            n = [sum(v for (a, k, _), v in got.items() if (a, k) == (area, kind)) for kind in S.TEST_KINDS]
            if any(n):
                out.append(("試験", path, area, "", "", "", "", "", *(str(x) if x else "" for x in n)))
    return "".join("\t".join(x) + "\n" for x in out)


def size(text: str, areas: list[dict]) -> str:
    """一覧（table の文字）から、業務機能ごとの規模。"""
    rows = [dict(zip(HEAD, line.split("\t"))) for line in text.splitlines()[1:]]
    out, total = ["\t".join(SIZE)], [0] * 6
    for area in areas:
        mine = [r for r in rows if r["業務機能"] == area["id"]]
        programs = [r for r in mine if r["規模に数える"] == "数える"]
        n = [len(programs), sum(int(r["実コード"]) for r in programs if r["実コード"] != UNKNOWN), sum(r["実コード"] == UNKNOWN for r in programs),
             *(sum(int(r[k] or 0) for r in mine) for k in S.TEST_KINDS)]
        total = [x + y for x, y in zip(total, n)]
        out.append(_size_row(area["id"], area["name"], n))
    return "\n".join([*out, _size_row("合計", "", total)]) + "\n"


def _size_row(key: str, name: str, n: list[int]) -> str:
    return "\t".join([key, name, str(n[0]), str(n[1]), f"{n[1] / 1000:.3f}", *map(str, n[2:])])


def differences(old: str, new: str) -> list[str]:
    """一覧 old と、今のソースから作った new の、食い違い。"""
    def rows(text: str) -> dict[tuple, tuple]:
        lines = [tuple(x.split("\t")) for x in text.splitlines()]
        return {(x[0], x[1], x[2] if x[0] == "試験" else ""): x for x in lines[1:] if len(x) == len(HEAD)}
    a, b = rows(old), rows(new)
    out = [f"{k[1]}: 一覧にあるがソースに無い" for k in a if k not in b] + [f"{k[1]}: ソースにあるが一覧に無い" for k in b if k not in a]
    for k in sorted(a.keys() & b.keys()):
        if gaps := [f"{h} {x or 0} → {y or 0}" for h, x, y in zip(HEAD, a[k], b[k]) if x != y]:
            out.append(f"{k[1]}: {'・'.join(gaps)}")
    return sorted(out) or ["一覧の形が違う"]


def added(root: pathlib.Path, base: str) -> set[str] | None:
    """base から新しく足したファイル（名前を変えた・動かしただけの物は除く）。まだ commit していない物も。base が読めなければ None。"""
    def git(*args: str, **env: str) -> str:
        r = subprocess.run(["git", "-C", str(root), "-c", "core.quotepath=false", *args], capture_output=True, text=True, encoding="utf-8", env={**os.environ, **env})
        if r.returncode:
            raise LookupError(r.stderr.strip())
        return r.stdout
    try:
        fork = git("merge-base", base, "HEAD").strip()
        with tempfile.TemporaryDirectory() as tmp:                        # まだ足していないファイルの名前の変更も見分けるため、別の索引に全部を足して比べる
            index = pathlib.Path(tmp, "index")
            shutil.copyfile(pathlib.Path(root, git("rev-parse", "--git-path", "index").strip()), index)
            git("add", "-A", GIT_INDEX_FILE=str(index))
            return set(git("diff", "--cached", "--name-only", "--relative", "--diff-filter=A", "-M", "-z", fork, GIT_INDEX_FILE=str(index)).split("\0")) - {""}
    except (LookupError, OSError):
        return None


def _plain(x):
    """JSON にできる形。集合は並べ、組の鍵は文字にする。知らない型は json が止める（毎回変わる字を指紋に入れないため）。"""
    if isinstance(x, dict):
        return {"→".join(map(str, k)) if isinstance(k, tuple) else str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (set, frozenset)):
        return sorted(map(_plain, x), key=str)
    return [_plain(v) for v in x] if isinstance(x, (list, tuple)) else x


def digest(m: dict) -> str:
    """本に出る中身の指紋。一覧に無い説明・呼び合い・設計の名前・分け方も入れる。日付とソースの控え、文書と配った道具の本数は入れない（ソースが同じなら古くない）。"""
    d, keys = m["design"], ("areas", "modules", "rows", "sources", "unknown_tests", "tests", "edges", "missing_modules")
    refs = sorted({x for r in m["rows"] for x in r["ids"]} | {*m["missing_modules"]})
    ours = {k: {p: why for p, why in v.items() if why not in (S.GIVEN, S.AROUND)} for k, v in m["sources"].items()}
    shown = [table(m), {k: m[k] for k in keys} | {"sources": ours}, m["plan"].data, {x: d.name(x) for x in refs}, d.table_names]
    return hashlib.sha256(json.dumps(_plain(shown), ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def whole(m: dict) -> str:
    """合計の式: 全部のソース ＝ 5 つの和。"""
    n = {k: len(v) for k, v in m["sources"].items()}
    return f"全部のソース {sum(n.values()):,} 本 ＝ " + " ＋ ".join(f"{k} {v:,}" for k, v in n.items())


def reasons(m: dict, group: str) -> str:
    """その分けに入れた理由ごとの本数（多い順）。無ければ空。"""
    return "・".join(f"{why} {n:,}" for why, n in collections.Counter(m["sources"][group].values()).most_common() if why)


def outward(m: dict) -> list[dict]:
    """客先に渡す本に載せる行。開発の仕組みのファイルは、文字の一覧にだけ載せる。"""
    return [r for r in m["rows"] if r["counted"] or not r["path"].startswith(INWARD)]


def _gaps(root: pathlib.Path, now: str) -> list[str]:
    """一覧と、今のソースから作った now のずれ。ずれていなければ空。"""
    path = root / TABLE
    if not path.is_file():
        bad = [f"{TABLE} が無い"]
    elif (old := path.read_text(encoding="utf-8")) != now:
        gaps = differences(old, now)
        bad = [f"{TABLE} とソースがずれている（{len(gaps)} 件）", *(f"  {x}" for x in gaps[:SHOWN]), *([f"  ほか {len(gaps) - SHOWN} 件"] if len(gaps) > SHOWN else [])]
    else:
        return []
    return [*bad, "直し方: uv run python tools/program_list.py write を打ち、変わった一覧を一緒に commit する"]


def _measure(root: pathlib.Path) -> dict:
    """check が使う値。どこにも数えていないソースがあれば、残りの物のずれと分け方の抜けも一緒に言って止まる（1 つ直すたびに次が出る形にしない）。"""
    try:
        return S.measure(root)
    except S.CannotMeasure as e:
        if e.code != 2:
            raise
        lost = []
        try:
            more = _gaps(root, table(S.measure(root, lost)))
        except S.CannotMeasure as also:
            more = also.why
        raise S.CannotMeasure(*lost, *more, code=2) from None


def check(root: pathlib.Path, base: str | None, book: bool) -> int:
    if not (root / S.MAP).is_file():
        if not (n := len(S.sources_without_plan(root))):
            print("program_list: ソースがまだ無いので、プログラム一覧は見ていない")
            return 0
        print(f"program_list: {S.MAP} が無いので、プログラム一覧は見ていない（ソースは {n} 本ある）。templates/program-map.yaml を写して分け方を書き、write を打つ",
              file=sys.stderr if book else sys.stdout)
        return 1 if book else 0
    m = _measure(root)
    if not m["rows"] and not (root / TABLE).is_file() and not book:
        print("program_list: 分け方に当たるソースがまだ無い")
        return 0
    bad = _gaps(root, table(m))
    bare = [r["path"] for r in m["rows"] if r["counted"] and not r["head"] and r["code"]]
    new = added(root, base) if base else set()
    if new is None:
        print(f"program_list: {base} と比べられないので、新しく足したソースの先頭の説明は確かめていない（比べる先を取り直して、もう一度打つ）", file=sys.stderr)
    fresh = new or set()
    bad += [f"{p}: 新しく足したソースに、先頭の説明が無い（何をするファイルかを 1 文で書く）" for p in bare if p in fresh]
    notes = [f"先頭の説明が無いソース {len(left)} 本（前からある分。一覧には「ソースに説明なし」と出る）"] if (left := [p for p in bare if p not in fresh]) else []
    unknown = [r for r in m["rows"] if r["counted"] and r["code"] is None]
    notes += [f"{r['path']}: {UNKNOWN}（{r['why']}）" for r in unknown]
    notes += [f"{r['path']}: 行き先の分からない相手 {'・'.join(r['unresolved'])}" for r in m["rows"] if r["unresolved"]]
    notes += [f"{p}: 試験の数に入っていない（{w}）" for p, w in m["unread_tests"]]
    notes += [f"{p}: 数えられない試験 {len(n)} 本（{'・'.join(map(str, n[:9]))}{' ほか' if len(n) > 9 else ''} 行目。題を文字で書くと数えられる）" for p, n in m["unknown_tests"].items()]
    tests = S.tests_by_area(m)
    notes += [f"{a['name']}（{a['id']}）: 実コードがあるのに、試験が 1 本も無い" for a in m["areas"] if not sum(tests[a["id"]].values()) and any(r["counted"] and r["code"] for r in m["rows"] if r["area"] == a["id"])]
    if odd := m["unfamiliar"]:
        notes.append(f"roots の外に、種類の分からないファイル {len(odd):,} 本（{'・'.join(odd[:5])}{f' ほか {len(odd) - 5:,} 本' if len(odd) > 5 else ''}）。ソースなら {S.MAP} の roots に入れる")
    notes += [f"{S.MAP} の {x}" for x in m["stale"]]
    wrong = [f"{r['path']}: 説明か名前に社内の語がある（{'・'.join(w)}）。本にそのまま出るので書き換える" for r in outward(m) if (w := customer_words.program_words(f"{r['path']}\n{r['desc']}", root))]
    notes += wrong
    if (root / BOOK).is_file():
        import program_book
        if program_book.made_from(root / BOOK) != digest(m):
            (bad if book else notes).append(f"{BOOK} が一覧より古い（ソース・設計の名前・分け方のどれかが変わった）。作り直す: uv run python tools/program_list.py book")
        elif book and (words := customer_words.program_words(customer_words.text_of(root / BOOK), root)):
            bad += [f"本に社内の語が残っている（{'・'.join(words[:20])}）。客先に渡す前に、元のソース・設計・分け方の文を直して作り直す", *(f"  {x}" for x in wrong)]
    elif book:
        bad.append(f"{BOOK} が無い。作る: uv run python tools/program_list.py book")
    for x in notes:
        print(f"知らせ: {x}")
    print(f"program_list: {whole(m)}")
    for group in S.SOURCES:                                             # 実コードに入れなかったファイルは、いつも本数と理由を出す
        if why := reasons(m, group):
            print(f"program_list: {group}の理由: {why}")
    for x in bad:
        print(x, file=sys.stderr)
    if bad:
        return 1
    counted = [r for r in m["rows"] if r["counted"]]
    print(f"program_list: 一覧とソースのずれは{'無い' if new is not None else '見つからない'}（{len(counted)} 本" + (f"。うち {len(unknown)} 本は数えられない" if unknown else "")
          + f"・実コード {sum(r['code'] or 0 for r in counted):,} 行）")
    return 2 if new is None else 0


def write(root: pathlib.Path) -> int:
    m = S.measure(root)
    path = root / TABLE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(table(m), encoding="utf-8", newline="\n")
    print(f"{TABLE} を書いた（{len(m['rows'])} 本）")
    for r in m["rows"]:
        if r["counted"] and r["code"] is None:
            print(f"知らせ: {r['path']}: {UNKNOWN}（{r['why']}）")
    return 0


def make_book(m: dict, out: pathlib.Path) -> None:
    """Excel の本と、隣に同じ集計の TSV。"""
    import program_book
    program_book.build(m, out, digest(m))
    out.with_name(out.stem + deliverable_paths.SIZES).write_text(size(table(m), m["areas"]), encoding="utf-8", newline="\n")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("write")
    c = sub.add_parser("check")
    c.add_argument("--base")
    c.add_argument("--book", action="store_true")
    sub.add_parser("size")
    b = sub.add_parser("book")
    b.add_argument("--out")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root).resolve()
    try:
        if a.command == "check":
            return check(root, a.base, a.book)
        if a.command == "write":
            return write(root)
        m = S.measure(root)
        if a.command == "size":
            print(size(table(m), m["areas"]), end="")
            return 0
        out = pathlib.Path(a.out) if a.out else root / BOOK
        make_book(m, out)
        print(f"{out} を作った")
        return 0
    except S.CannotMeasure as e:
        for w in e.why:
            print(w, file=sys.stderr)
        return e.code


if __name__ == "__main__":
    sys.exit(main())
