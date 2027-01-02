"""coding_check — コーディング規約の検査の道具（Ruff・Biome・import-linter・文字の照合）を走らせ、決まりの番号で返す。命令は tools/coding_std.py。

- 止めるのは、比べる元から後に足したファイルと中身を変えたファイルの「必須」の違反だけ。名前を変えただけ・整形しただけのファイルは、変えたと数えない。
  ただし、置き場所かファイル名で決まる決まりは、移しただけでも止める
- 番号か理由の無い外しの印と、ファイルの全部を外す印は止める
- 案件が持つ pyproject.toml の [tool.ruff] や biome.json は使わない（案件の設定と混ざると、どちらの決まりで見たか分からなくなる）。画面の検査は、ファイルの写しの中で走らせる
- 層の向きは、設計のモジュール構成（modules.yaml）から検査のたびに作る。設定のファイルに写さない
- 道具は版を固定して取ってくる（templates/standards/coding/common.yaml の tools）。動かなければ「見ていない」と返し、見るはずのファイルを変えていれば不合格にする。
  道具の答えは、終わりの値と出力の形の両方で読む（取れなかったときの 1 と、違反があるときの 1 は同じ値なので）
- 整形は写しの中で行い、整えてよいファイルだけを書き戻す
"""
from __future__ import annotations

import ast
import collections
import dataclasses
import io
import itertools
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import tokenize

import coding_std as C
import id_shapes as ID
import source_yaml as yaml
import test_lock
from stacks import definition as D
from stacks import stack as S

PY, WEB, CSS = (".py",), (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs"), (".css",)
TYPES = (".d.ts", ".d.mts", ".d.cts")      # 型だけのファイル。雛形と、API の定義から作る物がほとんどなので見ない
TESTS = ("test", "internal", "control")
UNREADABLE = "読めない"           # プログラムとして読めないファイル。決まりの番号は無いが、止める
MARK = "外しの印"                 # 番号か理由の無い外しの印・ファイルの全部を外す印
TIMEOUT = 300
SECRET = "秘密の値の直書き"
COLOR = "色と px の直書き"
FETCH = "窓の名前を付けた fetch"
# 置き場所かファイル名で決まる検査。移しただけのファイルでも止める（FILENAME は同じフォルダの中の改名でも）
FILENAME = "style/useFilenamingConvention"
PLACED = ("layers", "outside", "modules", "style/noRestrictedImports", "correctness/noRestrictedElements", "style/noRestrictedGlobals", FETCH, FILENAME)


@dataclasses.dataclass(frozen=True)
class Finding:
    rule: str
    code: str
    path: str
    line: int
    message: str


@dataclasses.dataclass
class Scan:
    findings: list[Finding] = dataclasses.field(default_factory=list)
    unseen: list[str] = dataclasses.field(default_factory=list)
    hidden: list[Finding] = dataclasses.field(default_factory=list)      # 番号と理由のある外しに無い印が、外していた違反
    missed: set[str] = dataclasses.field(default_factory=set)      # 道具が動かず、見られなかったファイル
    notes: list[str] = dataclasses.field(default_factory=list)
    waived: dict = dataclasses.field(default_factory=dict)         # 番号と理由を書いて外した数


@dataclasses.dataclass
class Judged:
    stop: list[Finding] = dataclasses.field(default_factory=list)
    held: list[Finding] = dataclasses.field(default_factory=list)  # この変更で足したか変えた、確定した試験の違反
    waived: dict = dataclasses.field(default_factory=dict)
    count: dict = dataclasses.field(default_factory=dict)
    unseen: list[str] = dataclasses.field(default_factory=list)
    notes: list[str] = dataclasses.field(default_factory=list)
    blind: bool = False            # 止める対象のファイルを、道具が見ていない


class NoTool(Exception):
    pass


def tool(s: C.Standard, name: str, *args: str, cwd: pathlib.Path, ok=(0, 1), env: dict | None = None) -> subprocess.CompletedProcess:
    """版を固定した外の道具を走らせる。動かなければ NoTool。"""
    t = s.src.tools[name]
    cmd = [*(x.replace("{version}", str(t["version"])) for x in t["run"]), *args]
    how = {"cwd": cwd, "capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": TIMEOUT, "env": {**os.environ, **(env or {})}}
    try:
        if cmd[0] == "uvx":      # 起こすのは、版を固定して取ってくる 2 つだけ（案件の入口は走らせない）
            p = subprocess.run(["uvx", *cmd[1:]], **how)
        elif cmd[0] == "npx":
            p = subprocess.run(["npx", *cmd[1:]], **how)
        else:
            raise NoTool(f"{name} の起動の仕方 {cmd[0]} は使えない（uvx か npx）")
    except (OSError, subprocess.TimeoutExpired) as e:
        raise NoTool(f"{name} {t['version']} が動かない（{type(e).__name__}: {cmd[0]}）") from None
    if p.returncode not in ok:
        raise NoTool(f"{name} {t['version']} が動かない（終了コード {p.returncode}: {' '.join((p.stderr or p.stdout).split())[:200]}）")
    return p


# ---------------------------------------------------------------- 見るファイル
def kind_of(s: C.Standard, f: str) -> str | None:
    """f の分類。作り方の定義の部品の物はその分類。画面を通す結合・外部結合などの、汎用版が置き方を決める試験の場所は、
    どの部品の物でもないので、ここで試験にする（見ないと、案件の試験が黙って対象から落ちる）。"""
    at = s.definition.place(f)
    if at.component is None and f.startswith(tuple(p + "/" for p in D.HELD_PLACES)):
        return "test"
    return at.kind


def sort(s: C.Standard, root: pathlib.Path) -> dict[str, str]:
    """見るファイル → 分類（source・test・internal・control）。リンク・道具が作る物・部品でない場所は見ない。"""
    out = {}
    for f in S.listing(root):
        kind = kind_of(s, f)
        if kind in ("source", *TESTS) and not f.lower().endswith(TYPES) and not (root / f).is_symlink() and (root / f).is_file():
            out[f] = kind
    return out


def _ends(files, ends) -> list[str]:
    return [f for f in files if f.lower().endswith(ends)]


def _put(files: dict[str, bytes], top: pathlib.Path) -> None:
    for rel, data in files.items():
        p = top / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


def _work():
    """写しの置き場。案件の中に置くと案件の設定が効くので、外に置く。"""
    return tempfile.TemporaryDirectory(prefix="coding-", dir=os.environ.get("HARNESS_SCRATCH_DIR") or None)


def formatted(s: C.Standard, files: dict[str, bytes]) -> tuple[dict[str, bytes], list[tuple[str, set[str]]], dict[str, str]]:
    """({パス: 整えた中身}, 動かなかった道具と、そのファイル, {読めないファイル: 訳})。写しの中で整えるので、元のファイルは変わらない。読めないファイルは元のまま返る。"""
    out, lost, broken = dict(files), [], {}
    made = C.texts(s)
    for name, ends, conf in (("Ruff", PY, "ruff.toml"), ("Biome", WEB, "biome.json")):
        mine = _ends(files, ends)
        if not mine or not any("format" in r.checks.get(name, []) for r in s.rules):
            continue
        with _work() as tmp:
            top = pathlib.Path(tmp)
            _put({f: files[f] for f in mine}, top)
            (top / conf).write_text(made[f"{C.OUT}/{conf}"], encoding="utf-8")
            try:
                broken.update(_all_shaped(name, mine, tool(s, name, "format", "--no-cache", "--config", conf, ".", cwd=top, ok=(0, 2)) if name == "Ruff"
                                          else tool(s, name, "format", "--write", "--reporter=json", ".", cwd=top)))
            except NoTool as e:
                lost.append((str(e), set(mine)))
                continue
            out.update({f: (top / f).read_bytes() for f in mine})
    return out, lost, broken


def _all_shaped(name: str, mine: list[str], p: subprocess.CompletedProcess) -> dict[str, str]:
    """{読めないファイル: 訳}。整形の道具が、渡したファイルの全部を見たと言っていなければ NoTool。"""
    if name == "Ruff":      # 「3 files reformatted, 1 file left unchanged」と、読めないファイルごとの「Failed to …」
        done = sum(int(n) for n in re.findall(r"(\d+) files? (?:reformatted|left unchanged)", p.stdout))
        bad = _skipped(p.stderr, mine)
        fine = done + len(bad) == len(mine) and (p.returncode == 2) == bool(bad)
    else:
        data = _biome_data(p)
        fine, bad = _seen_by_biome(data, len(mine)), {f: str(x.get("message", "")) for x in data["rows"] if x.get("category") != "format" and (f := str((x.get("location") or {}).get("path") or "").removeprefix("./")) in mine}
    if not fine:
        raise NoTool(f"{name} の整形の結果が、{len(mine)} 本の全部を見た形でない（終了コード {p.returncode}: {' '.join((p.stdout + p.stderr).split())[:200]}）")
    return bad


def _skipped(said: str, files: list[str]) -> dict[str, str]:
    """Ruff が「Failed to parse・read・lint …」と書いて飛ばしたファイル → 訳。文字コードと文法のどちらでも、終わりの値が 0 でも出る。"""
    out = {}
    for m in re.finditer(r"^(?:error|warning): Failed to \w+ (.+)", said, re.M):
        if f := next((f for f in files if m[1].startswith(f + ":")), None):
            out.setdefault(f, m[1][len(f) + 1:].strip())
    return out


def _biome_data(p: subprocess.CompletedProcess) -> dict:
    try:
        data = json.loads(p.stdout)
        return {"rows": list(data["diagnostics"]), **{k: int(data["summary"][k]) for k in ("changed", "unchanged", "diagnosticsNotPrinted")}}
    except (ValueError, KeyError, TypeError):
        raise NoTool(f"Biome の結果が読めない（終了コード {p.returncode}: {' '.join((p.stdout + p.stderr).split())[:200]}）") from None


def _seen_by_biome(data: dict, want: int) -> bool:
    return data["changed"] + data["unchanged"] == want + 1 and not data["diagnosticsNotPrinted"]      # 1 は、根に置いた biome.json


# ---------------------------------------------------------------- 検査
def _ruff(s, root, files, out: Scan, ok: dict[tuple[str, int], set[str]]) -> None:
    """ok は、番号と理由のある外し（(ファイル, 行) → 番号）。印を全部無い物として見た結果と比べ、ok に無い外しを出す（印の書き方を数え上げない）。"""
    with _work() as tmp:
        top = pathlib.Path(tmp)
        _put({f: (root / f).read_bytes() for f in files}, top)
        (top / "ruff.toml").write_text(C.ruff_text(s), encoding="utf-8")
        seen: set[tuple] = set()
        for bare in (False, True):
            p = tool(s, "Ruff", "check", "--no-cache", "--config", "ruff.toml", "--output-format", "json", *(["--ignore-noqa"] if bare else []), *_target(s, root), ".", cwd=top)
            try:
                rows = json.loads(p.stdout)                 # 違反が無くても [] を出す。空は、動いていない
            except ValueError:
                rows = None
            if not isinstance(rows, list) or bool(rows) != (p.returncode == 1):
                raise NoTool(f"Ruff の結果が読めない（終了コード {p.returncode}: {' '.join((p.stdout + p.stderr).split())[:200]}）")
            for x in rows:
                rel = pathlib.PurePosixPath(os.path.relpath(x["filename"], os.path.realpath(top))).as_posix()
                code, at = x.get("code") or "invalid-syntax", x.get("location") or {}
                key = (rel, at.get("row", 1), at.get("column", 1), code)
                found = Finding(code if re.fullmatch(r"[A-Z]+\d+", code) else UNREADABLE, code, rel, at.get("row", 1), x.get("message", ""))
                if not bare:
                    seen.add(key)
                    out.findings.append(found)
                elif key not in seen and code not in ok.get((rel, x.get("noqa_row") or at.get("row", 1)), ()):
                    out.hidden.append(found)
            if not bare:
                out.findings += [Finding(UNREADABLE, UNREADABLE, f, 1, why) for f, why in _skipped(p.stderr, files).items()]


def _target(s, root: pathlib.Path) -> list[str]:
    """文法の版。案件の依存の定義にある、いちばん古い版で読む（書いていなければ道具の既定）。道具の知らない新しい版は、知っている中でいちばん新しい版にする。"""
    f = root / "pyproject.toml"
    m = re.search(r"^requires-python\s*=\s*[\"'][^\"'\d]*(\d+)\.(\d+)", f.read_text(encoding="utf-8", errors="replace"), re.M) if f.is_file() else None
    return ["--target-version", f"py3{min(int(m[2]), s.src.tools['Ruff']['newest'])}"] if m and m[1] == "3" else []


def _biome(s, root, files, out: Scan, keep: set[tuple[str, int]]) -> None:
    """keep は、番号と理由のある外しの行。ほかの外しの印を消した写しと比べ、消すと増える違反を出す。"""
    out.findings += (have := _biome_rows(s, {f: (root / f).read_bytes() for f in files}))
    bare = {f: data for f in files if (data := _erased(f, (was := (root / f).read_bytes()), keep)) != was}
    if bare:
        old = {(f.path, f.line, f.code) for f in have}
        out.hidden += [f for f in _biome_rows(s, bare) if (f.path, f.line, f.code) not in old]


def _erased(f: str, data: bytes, keep: set[tuple[str, int]]) -> bytes:
    """keep に無い外しの印を、同じ長さの、効かない文字にした中身。"""
    form = rb"(?i)\b(fm)t(?=\s*:)|\b(yap)f(?=\s*:)" if f.lower().endswith(PY) else rb"(?i)(biome)-(?=ignore)"
    return b"".join(x if (f, n) in keep else re.sub(form, lambda m: (m[1] or m[2]) + b"_", x) for n, x in enumerate(data.splitlines(keepends=True), 1))


def _biome_rows(s, files: dict[str, bytes]) -> list[Finding]:
    got = []
    with _work() as tmp:
        top = pathlib.Path(tmp)
        _put(files, top)
        (top / "biome.json").write_text(json.dumps(C.biome_data(s), ensure_ascii=False), encoding="utf-8")
        p = tool(s, "Biome", "lint", "--reporter=json", "--max-diagnostics=none", ".", cwd=top)
        data = _biome_data(p)
        rows = data["rows"]
        if not _seen_by_biome(data, len(files)):
            raise NoTool(f"Biome が {len(files)} 本の全部を見た形でない（見た数 {data['changed'] + data['unchanged'] - 1}、出きっていない結果 {data['diagnosticsNotPrinted']} 件）")
        for x in rows:
            at, kind = x.get("location") or {}, str(x.get("category") or "")
            rel = str(at.get("path") or "").removeprefix("./")
            if rel not in files:
                raise NoTool(f"Biome が設定か場所の誤りを返した: {kind} {x.get('message')}")
            code = kind.removeprefix("lint/")
            got.append(Finding(code if kind.startswith("lint/") else UNREADABLE, code, rel, (at.get("start") or {}).get("line", 1), str(x.get("message", ""))))
    return got


def _css(root, files, out: Scan) -> None:
    """色の番号と px の直書き。意味の名前を決める行（--名前: 値）・注記・画面の幅の切り替え（@ の行）は見ない。"""
    blank = lambda m: re.sub(r"[^\n]", " ", m[0])      # noqa: E731
    for f in files:
        text = re.sub(r"/\*.*?\*/", blank, (root / f).read_text(encoding="utf-8", errors="replace"), flags=re.S)
        text = re.sub(r"--[^\s:;{}()]+\s*:[^;}]*", blank, text)
        text = re.sub(r"@[^{;]*", blank, text)
        text = re.sub(r"url\([^)]*\)", blank, text)
        for m in re.finditer(r":[^;{}]*?(#[0-9a-fA-F]{3,8}\b|(?<![\w.-])\d*\.?\d+px\b)(?=[^;{}]*(?:[;}]|$))", text):      # 後に { が来る物は、選ぶ側の名前
            out.findings.append(Finding(COLOR, COLOR, f, text[:m.start(1)].count("\n") + 1, f"{m[1]} を意味の名前（トークン）にする"))


WORD = r"(?:(?P<word>password|passwd|pwd)|secret|token)"
KEYS = r"(?:api|access|secret|private|auth|signing|encryption)[_-]?key"
SECRETS = (     # (見る場所, 形, 何か)。値の形まで見て、名前が似ているだけの物は見ない
    ((*PY, *WEB), re.compile(r"\b(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{36}|xox[abprs]-[A-Za-z0-9-]{10,}|sk-[A-Za-z0-9_-]{20,})|-----BEGIN [A-Z ]*PRIVATE KEY-----"), "鍵の形の文字"),
    ((*PY, *WEB), re.compile(r"[a-z][a-z0-9+.-]*://[^\s:/@\"'`{}$<]*:(?P<value>[^\s:/@\"'`{}$<>%*]+)@[\w\[]", re.I), "接続先の文字の中のパスワード"),
    (PY, re.compile(rf"\b\w*{KEYS}[\"']?\s*(?::[^=\n]*)?[=:]\s*[\"'](?P<value>[^\s\"']+)[\"']", re.I), "鍵の名前の変数"),      # パスワードの名前は Ruff が見る
    (PY, re.compile(rf"\b(?:getenv|environ\.get)\(\s*[\"'][^\"']*(?:{WORD}|{KEYS})[^\"']*[\"']\s*,\s*[\"'](?P<value>[^\s\"']+)[\"']", re.I), "環境の変数の予備の値に書いた、秘密の値の名前の変数"),
    (PY, re.compile(rf"[\"'][\w-]*{WORD}[\"']\s*:\s*[\"'](?P<value>[^\s\"']+)[\"']", re.I), "辞書に書いた、秘密の値の名前の変数"),
    (WEB, re.compile(rf"\b[\w$]*(?:{WORD}|{KEYS})[\"']?\s*(?::[^=\n\"'`]*)?[=:]\s*[\"'`](?P<value>[^\s\"'`]+)[\"'`]", re.I), "秘密の値の名前の変数"),
)


TOKEN = r"[a-z]+\d?(?:-(?:[a-z]+\d?|\d{1,3}))+"                         # 色の名前・欄の名前（語と 3 桁までの数を、ハイフンでつないだ物）


def _label(value: str) -> bool:
    """番号か名前に見える値。番号は、英大文字・ハイフン・数字だけで 3 つまでの組（MSG-C012・MSG-C31-001）。4 つ以上の組は鍵の形にもあるので、番号と読まない。"""
    return bool(ID.BODY_RE.fullmatch(value)) and value.count("-") <= 2 or bool(re.fullmatch(TOKEN, value))


def _secret(value: str | None, named: bool, word: str | None) -> bool:
    """名前で見つけた値は、英数の入った 8 字以上（パスワードの名前なら 6 字以上）だけを秘密と読む（場所・画面の文・項目の名前・番号は読まない）。"""
    return not named or bool(len(value) >= (6 if word else 8) and value.isascii() and re.search(r"\d", value) and re.search(r"[A-Za-z]", value) and not re.search(r"^/|://|[{}$<>]", value) and not _label(value))


def _secrets(root, files, out: Scan) -> None:
    for f in files:
        for n, line in enumerate((root / f).read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for ends, form, what in SECRETS:
                if f.lower().endswith(ends) and any(_secret(m.groupdict().get("value"), what.endswith("変数"), m.groupdict().get("word")) for m in form.finditer(line)):
                    out.findings.append(Finding(SECRET, SECRET, f, n, f"{what}。環境の変数から受け取る"))
                    break


def _fetch(s, root, files, out: Scan) -> None:
    """window.fetch の形の呼び出し。名前だけの fetch は Biome が見る。当てる場所も Biome と同じ、業務の画面だけ。"""
    here = tuple(f"{s.screens[k]}/" for k in ("internal", "external") if k in s.screens)
    for f in files:
        if not here or not f.startswith(here):
            continue
        for n, line in enumerate((root / f).read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if re.search(r"\b(?:window|globalThis|self)\s*\??\.\s*fetch\b", re.sub(r"(?<!:)//.*|^\s*/?\*.*", "", line)):
                out.findings.append(Finding(FETCH, FETCH, f, n, "共通の関数を使う"))


# ---------------------------------------------------------------- 外しの印
NOQA = re.compile(r"#\s*noqa(?P<codes>\s*:\s*[A-Z]+\d+(?:[,\s]+[A-Z]+\d+)*)?(?P<why>.*)", re.I)
WHOLE = re.compile(r"#\s*(?:ruff|flake8)\s*:\s*noqa|#\s*(?:fmt:\s*off|yapf:\s*disable)|biome-ignore-(?:all|start)", re.I)
SKIP = re.compile(r"#\s*fmt:\s*skip(?P<why>.*)", re.I)
BIOME = re.compile(r"(?://|/\*)\s*biome-ignore\s+(?P<kind>\w+)(?P<code>(?:/\w+)*)\s*(?:\([^)]*\))?\s*:?(?P<why>.*)")
OURS = re.compile(r"(?:#|//|/\*)\s*coding-ignore\s*(?P<code>(?:CS|PJ)-\d+)?\s*:?(?P<why>.*)")


def _comments(f: str, text: str) -> list[tuple[int, str]]:
    """注記のある行（行の番号, 文）。Python は文字の中の印を数えないように、字句で読む。"""
    if not f.lower().endswith(PY):
        return [(n, x) for n, x in enumerate(text.splitlines(), 1) if "//" in x or "/*" in x]
    out = []
    try:
        for t in tokenize.generate_tokens(io.StringIO(text).readline):
            if t.type == tokenize.COMMENT:
                out.append((t.start[0], t.string))
    except (tokenize.TokenError, SyntaxError):
        pass                                                            # 読めないファイルは Ruff が止める
    return out


def _marks(s: C.Standard, root: pathlib.Path, kinds: dict[str, str]) -> tuple[list[Finding], collections.Counter, set[tuple[str, int, str]], dict[tuple[str, int], set[str]], set[tuple[str, int]]]:
    """(止める外しの印, 番号と理由のある外しの数, 文字の照合で外す所, noqa で番号と理由のある行 → 番号, 整形と画面で番号と理由のある行)。この規約に無い番号の印は見ない。
    ここで読めない書き方の印は、印を無い物として見た結果との差（Scan.hidden）で見つける。"""
    bad, count, skip, ok, keep = [], collections.Counter(), set(), {}, set()
    shape = [r.id for r in s.rules if any("format" in c for c in r.checks.values())]
    for f, kind in kinds.items():
        if not f.lower().endswith((*PY, *WEB, *CSS)):
            continue
        for n, x in _comments(f, (root / f).read_text(encoding="utf-8", errors="replace")):
            why = lambda m: re.sub(r"\*/.*|[\s:：\-–—.。<>]|explanation", "", m["why"])      # noqa: B023, E731  その場で使い切る
            no = lambda text: bad.append(Finding(MARK, MARK, f, n, text))      # noqa: B023, E731  その場で使い切る
            if WHOLE.search(x):
                no("ファイルの全部か範囲を外す印は使わない。外す行に、番号と理由を書く")
                continue
            if f.lower().endswith(PY) and (m := SKIP.search(x)):
                if why(m).strip("#"):
                    count.update(shape)
                    keep.add((f, n))
                else:
                    no("整形を止める理由が無い。「# fmt: skip # 理由」と書く")
            if f.lower().endswith(PY) and (m := NOQA.search(x)):
                codes = re.findall(r"[A-Z]+\d+", (m["codes"] or "").upper())
                mine = [r.id for c in codes if (r := s.rule_of("Ruff", c, kind in TESTS))]
                if not codes:
                    no("外す番号が無い。「# noqa: 番号  理由」と書く")
                elif mine and not why(m):
                    no(f"外す理由が無い。「# noqa: {', '.join(codes)}  理由」と書く")
                else:
                    count.update(mine)
                    ok[f, n] = set(codes)
            elif f.lower().endswith((*WEB, *CSS)) and (m := BIOME.search(x)):
                r = s.rule_of("Biome", m["code"].strip("/"), kind in TESTS)
                if m["kind"] == "lint" and m["code"].count("/") < 2:
                    no("外す番号が無い。「// biome-ignore lint/分類/番号: 理由」と書く")
                elif not why(m):
                    no("外す理由が無い。印の後に「: 理由」を書く")
                else:
                    count.update([r.id] if r else shape if m["kind"] == "format" else [])
                    keep.add((f, n))
            elif m := OURS.search(x):
                if not m["code"] or not why(m):
                    no("外す番号か理由が無い。「coding-ignore CS-番号: 理由」と書く")
                else:
                    skip.add((f, n, m["code"]))
    return bad, count, skip, ok, keep


def _modules(root: pathlib.Path) -> list[dict]:
    path = root / S.MODULES
    if not path.is_file():
        return []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise C.CannotCheck(f"{S.MODULES} が読めない: {str(e).splitlines()[0]}") from None
    return [m for m in (data or {}).get("items") or [] if isinstance(m, dict) and m.get("id") and m.get("name") and m.get("layer")] if isinstance(data, dict) else []


def layer_order(mods: list[dict]) -> tuple[list[str] | None, str]:
    """(設計の依存の向きから決めた層の並び（外から中へ）, 決まらない訳)。並びが 1 つに決まるときだけ返す。
    依存の書いていない層の向きを推し量ると、正しい読み込みを止め、誤りを見逃す。"""
    layer = {m["id"]: str(m["layer"]) for m in mods}
    down = {x: set() for x in dict.fromkeys(layer.values())}
    for m in mods:
        down[layer[m["id"]]] |= {layer[i] for i in m.get("depends_on") or [] if i in layer} - {layer[m["id"]]}
    out: list[str] = []
    unsure: list[str] = []
    while len(out) < len(down):
        free = [x for x in down if x not in out and not any(x in down[y] for y in down if y not in out)]
        if not free:
            return None, f"{S.MODULES} の依存の向きが、層の間で輪になっている。設計を直す"
        unsure = unsure or (free if len(free) > 1 else [])
        out += free[:1]
    return (None, f"{'・'.join(unsure)} の層の上下が決まらない。{S.MODULES} の depends_on を書く") if unsure else (out, "")


def above(mods: list[dict]) -> dict[str, set[str]]:
    """層 → その層を（間の層を通してでも）使う、外側の層。互いに入っていれば輪、どちらにも入っていなければ向きが決まらない。"""
    layer = {m["id"]: str(m["layer"]) for m in mods}
    up: dict[str, set[str]] = {x: set() for x in layer.values()}
    for m in mods:
        for i in m.get("depends_on") or []:
            if i in layer and layer[i] != layer[m["id"]]:
                up[layer[i]].add(layer[m["id"]])
    while any(more - up[x] for x in up for more in [set().union(*(up[y] for y in up[x]))]):
        for x in up:
            up[x] |= set().union(*(up[y] for y in up[x]))
    return {x: ys - {x} for x, ys in up.items()}


def order(root: pathlib.Path) -> list[str] | None:
    """設計のモジュール構成にある層の名前を、外から中への順に返す。1 つに決まらなければ None。"""
    return layer_order(_modules(root))[0]


def _bases(files: list[str], layers: set[str]) -> list[tuple[str, str]]:
    """層のフォルダを持つ所。(読み込みの起点のフォルダ, その下のパッケージ)。"""
    out = set()
    for f in files:
        parts = f.split("/")
        for n, x in enumerate(parts[:-1]):
            if x in layers and n:
                out.add(("/".join(parts[:n - 1]), parts[n - 1]))
                break
    return sorted(out)


def _layers(s, root, files, out: Scan, broken: set[str]) -> None:
    mods = _modules(root)
    layers = {str(m["layer"]) for m in mods}
    bases = _bases(files, layers)
    if not bases:
        why = f"設計のモジュール構成（{S.MODULES}）が無い" if not mods else "設計の層の名前のフォルダが無い"
        out.notes.append(f"層の向き（CS-101・CS-102）は見ていない。{why}")
        return
    up = above(mods)
    pairs = list(itertools.combinations(up, 2))
    ring = [(a, b) for a, b in pairs if a in up[b] and b in up[a]]
    loose = [(a, b) for a, b in pairs if a not in up[b] and b not in up[a]]
    over = {x: ys - {y for p in ring if x in p for y in p} for x, ys in up.items()}      # その層から読み込んではいけない、外側の層
    top_layers = {x for x in up if not up[x]}                          # いちばん外か、いちばん外かもしれない層
    told = lambda ps: "・".join(f"{a} と {b}" for a, b in ps)      # noqa: E731
    if ring:
        out.notes.append(f"{S.MODULES} の依存の向きが、層の間で輪になっている（{told(ring)}）。その間の向き（CS-101）は見ていない。設計を直す")
    if loose:
        out.notes.append(f"層の向き（CS-101）のうち、{told(loose)} の間は見ていない。片方がもう片方を使うなら、{S.MODULES} の depends_on に書く。{'・'.join(sorted(top_layers))} の中の業務どうしの読み込み（CS-102）も見ていない")
    outside = C.pack(s, "Python").get("outside", [])
    for top, pkg in bases:
        home = f"{top}/{pkg}" if top else pkg
        mine = [f for f in files if f.startswith(home + "/")]
        here = {f[len(home) + 1:].split("/")[0].removesuffix(".py") for f in mine}
        where = {m["id"]: f"{pkg}.{m['layer']}.{m['name']}" for m in mods if any(f.startswith((f"{home}/{m['layer']}/{m['name']}/", f"{home}/{m['layer']}/{m['name']}.py")) for f in mine)}
        out.notes += [f"設計のモジュール {len(mods)} 件のうち {len(mods) - len(where)} 件は、{home}/ に同じ名前の場所が無い（CS-102 は見ていない）"] if len(where) < len(mods) else []
        rows: list[tuple[str, str, list[str]]] = []                     # (見る物, 種類, 設定の行)
        for x in over:
            if x in here and (deny := [y for y in over if y in over[x] and y in here]):
                rows.append(("layers", "forbidden", ["source_modules =", f"    {pkg}.{x}", "forbidden_modules =", *(f"    {pkg}.{y}" for y in deny)]))
        inner = [x for x in over if over[x] and x in here]            # ほかの層から使われている層は、外の部品を読み込まない
        if inner and (used := _used(root, [f for f in mine if f[len(home) + 1:].split("/")[0] in inner], outside)):
            rows.append(("outside", "forbidden", ["source_modules =", *(f"    {pkg}.{x}" for x in inner), "forbidden_modules =", *(f"    {x}" for x in used), "allow_indirect_imports = True"]))
        for m in mods:
            if m["layer"] in top_layers or m["id"] not in where:
                continue                                                # いちばん外の層は、業務ごとに分かれていない
            deny = [where[x["id"]] for x in mods if x["id"] in where and x["layer"] == m["layer"] and x["id"] != m["id"] and x["id"] not in (m.get("depends_on") or [])]
            if deny:
                rows.append(("modules", "forbidden", ["source_modules =", f"    {where[m['id']]}", "forbidden_modules =", *(f"    {x}" for x in dict.fromkeys(deny)), "allow_indirect_imports = True"]))
        if rows:
            _lint_imports(s, root, top, pkg, mine, rows, set(up), broken, out)


def _used(root: pathlib.Path, files: list[str], names: list[str]) -> list[str]:
    """files が読み込んでいる外の部品（names の中から）。"""
    seen = set()
    for f in files:
        try:
            tree = ast.parse((root / f).read_bytes())
        except (SyntaxError, ValueError):
            continue                                                    # 読めないファイルは Ruff が止める
        for n in ast.walk(tree):
            seen |= {a.name.split(".")[0] for a in n.names} if isinstance(n, ast.Import) else {n.module.split(".")[0]} if isinstance(n, ast.ImportFrom) and n.module and not n.level else set()
    return [n for n in names if n in seen]


def _lint_imports(s, root, top, pkg, files, rows, layers: set[str], broken_files: set[str], out: Scan) -> None:
    """broken_files は読めないファイル。1 本あると道具が全部を見なくなるので、中身を空にして渡す（読めない事は Ruff の結果で止める）。"""
    with _work() as tmp:
        work = pathlib.Path(tmp)
        base = work / "src"
        _put({f[len(top) + 1:] if top else f: b"" if f in broken_files else (root / f).read_bytes() for f in files}, base)
        for d in {p.parent for p in base.rglob("*.py")} | {base / pkg}:             # 目印のファイルが無いフォルダも、パッケージとして読む
            while d != base:
                (d / "__init__.py").touch()
                d = d.parent
        text = ["[importlinter]", f"root_package = {pkg}", "include_external_packages = True"]
        for n, (what, kind, lines) in enumerate(rows):
            text += ["", f"[importlinter:contract:c{n}]", f"name = {what}/{n}", f"type = {kind}", *lines]
        (work / "il.ini").write_text("\n".join(text) + "\n", encoding="utf-8")
        p = tool(s, "import-linter", "--config", "il.ini", "--no-cache", cwd=work, env={"PYTHONPATH": "src", "COLUMNS": "400", "NO_COLOR": "1", "PYTHONDONTWRITEBYTECODE": "1"})
        broken = set(re.findall(r"^(\w+/\d+)\b.*\bBROKEN\b", p.stdout, re.M))
        told_of = re.search(r"^Contracts: (\d+) kept, (\d+) broken", p.stdout, re.M)
        if not told_of or int(told_of[1]) + int(told_of[2]) != len(rows) or int(told_of[2]) != len(broken) or bool(broken) != (p.returncode == 1):
            raise NoTool(f"import-linter の結果が読めない: {' '.join((p.stdout + p.stderr).split())[-300:]}")
        part = p.stdout.split("Broken contracts", 1)[-1] if broken else ""
        now, told, chains = None, set(), []                            # chains: (見る物, 読み込みのつながり [(から, へ, 行)])
        for line in part.splitlines():
            if m := re.fullmatch(r"(\w+)/(\d+)\s*", line):
                now = m
            elif now and (m := re.search(r"([\w.]+) -> ([\w.]+) \(l\.(\d+)", line)):
                if line.lstrip().startswith("-") or not chains or chains[-1][0] is not now:
                    chains.append((now, []))
                chains[-1][1].append((m[1], m[2], int(m[3])))
                told.add(now[0].strip())
        layer = lambda m: next(iter([x for x in m.split(".")[1:2] if x in layers]), None)      # noqa: E731
        for now, steps in chains:
            if now[1] == "layers" and {layer(m) for a, b, _ in steps for m in (a, b)} - {None, layer(steps[0][0]), layer(steps[-1][1])}:
                continue                                                # ほかの層を通るつながりは、その層との間の向きとして見る
            for a, b, n in steps:
                out.findings.append(Finding(now[1], now[1], (f"{top}/" if top else "") + _file(base, a), n, f"{a} から {b} を読み込んでいる"))
        if broken - told:
            raise NoTool(f"import-linter の結果から、読み込みの場所が読み取れない（{'・'.join(sorted(broken - told))}）")


def _file(base: pathlib.Path, module: str) -> str:
    p = pathlib.PurePosixPath(*module.split("."))
    return f"{p}/__init__.py" if (base / p / "__init__.py").is_file() and (base / p).is_dir() else f"{p}.py"


def scan(s: C.Standard, root: pathlib.Path, kinds: dict[str, str] | None = None) -> Scan:
    """全部のファイルの違反。Finding.rule は決まりの番号（プログラムとして読めないものは「読めない」）。"""
    root = pathlib.Path(root)
    kinds = sort(s, root) if kinds is None else kinds
    raw, done = Scan(), Scan()
    py, web, css = _ends(kinds, PY), _ends(kinds, WEB), [f for f in _ends(kinds, CSS) if kinds[f] == "source"]
    source = [f for f in py if kinds[f] == "source"]
    bad, waived, skip, ok, keep = _marks(s, root, kinds)
    types = [f for f in S.listing(root) if f.lower().endswith(TYPES) and s.definition.place(f).kind == "source"]
    if types:
        done.notes.append(f"型だけのファイル（.d.ts）{len(types)} 本は見ていない")
    lost = [f for f in S.listing(root) if f.lower().endswith((*PY, *WEB)) and (at := s.definition.place(f)).component and at.kind is None]
    if lost:
        done.notes.append(f"作り方の定義の分け方に当たらないファイル {len(lost)} 本は見ていない: {'・'.join(lost[:3])}{' ほか' if len(lost) > 3 else ''}")
    both = [f for f in [*css, *py, *web] if kinds[f] == "source"]
    hidden: list[Finding] = []
    unread = lambda: {f.path for f in raw.findings if f.rule == UNREADABLE}      # noqa: E731
    for name, files, go in (("Ruff", py, lambda o: _ruff(s, root, py, o, ok)), ("import-linter", source, lambda o: _layers(s, root, source, o, unread())),
                            ("Biome", web, lambda o: _biome(s, root, web, o, keep)),
                            ("文字の照合", both, lambda o: (_css(root, css, o), _secrets(root, [f for f in both if f not in css], o), _fetch(s, root, [f for f in web if kinds[f] == "source"], o)))):
        if not files or not C.runs(s, name):
            continue
        one = Scan()
        try:
            go(one)
        except NoTool as e:
            done.unseen.append(f"{e}。{len(files)} 本を見ていない")
            done.missed |= set(files)
        for f in [dataclasses.replace(f, rule=_rule(s, name, f, kinds)) for f in one.findings]:
            if name == "文字の照合" and (f.path, f.line, f.rule) in skip:
                waived[f.rule] += 1
            else:
                raw.findings.append(f)
        done.notes += one.notes
        hidden += [f for f in (dataclasses.replace(f, rule=_rule(s, name, f, kinds)) for f in one.hidden) if f.rule]
    tidy_of = {f: (root / f).read_bytes() for f in [*py, *web] if kinds[f] == "source"}
    after, lost, broken = formatted(s, tidy_of)
    raw.findings += [Finding(UNREADABLE, UNREADABLE, f, 1, why) for f, why in broken.items() if f not in unread()]
    for why, files in lost:
        if not any(why in x for x in done.unseen):
            done.unseen.append(f"{why}。{len(files)} 本を見ていない")
        done.missed |= files
    shape = next((r.id for r in s.rules if any("format" in c for c in r.checks.values())), "")
    raw.findings += [Finding(shape, "format", f, 1, "整形すると変わる") for f in tidy_of if after[f] != tidy_of[f]]
    bare = {f: data for f, was in tidy_of.items() if after[f] == was and (data := _erased(f, was, keep)) != was}
    shaped = formatted(s, bare)[0] if bare else {}
    hidden += [Finding(shape, "format", f, 1, "整形すると変わる") for f in bare if shaped[f] != bare[f]]
    marked = {f.path for f in bad}
    for f in dict.fromkeys(f.path for f in hidden if f.path not in marked):      # 印を無い物として見ると増える違反が、番号と理由のある外しに無い
        mine = sorted({x for x in hidden if x.path == f}, key=lambda x: (x.line, x.code))
        what = "・".join(f"{i} {n}" for i, n in sorted(collections.Counter(x.rule for x in mine).items()))
        bad.append(Finding(MARK, MARK, f, mine[0].line, f"番号と理由のある外しに無い印が、違反を {len(mine)} 件外している（{what}）。その印を消し、外す行に番号と理由を書く（Python は「# noqa: 番号  理由」、画面は「// biome-ignore lint/分類/番号: 理由」）"))
    raw.findings += bad
    done.waived = dict(sorted(waived.items()))
    found = sorted({f for f in raw.findings if f.rule}, key=lambda f: (f.path, f.line, f.rule, f.code))
    first = {f.path: f for f in reversed(found) if f.rule == UNREADABLE}      # 読めないファイルは、1 本を 1 件と数える
    done.findings = [f for f in found if f.rule != UNREADABLE or first[f.path] is f]
    return done


def _rule(s: C.Standard, name: str, f: Finding, kinds: dict[str, str]) -> str:
    if f.rule == UNREADABLE:
        return UNREADABLE
    test = kinds.get(f.path) in TESTS
    if name == "import-linter":
        r = next((r for r in s.rules if f.code in r.checks.get(name, [])), None)
    elif name == "Ruff" and test and any(f.code == c for c in C.pack(s, "Python").get("tests_free", [])):
        return ""
    else:
        r = s.rule_of(name, f.code, test)
    return r.id if r else ""


# ---------------------------------------------------------------- 変えたファイル
def _git(root: pathlib.Path, *args: str) -> bytes | None:
    p = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    return None if p.returncode else p.stdout


def _start(root: pathlib.Path, base: str) -> str:
    at = _git(root, "merge-base", base, "HEAD")
    if at is None:
        raise C.CannotCheck(f"比べる元 {base} が読めない（git fetch の後に、もう一度打つ）")
    return at.decode().strip()


def _must(got: bytes | None, base: str) -> bytes:
    """Git の答え。失敗を「変えた物は無い」と読まない。"""
    if got is None:
        raise C.CannotCheck(f"比べる元 {base} との差が読めない（履歴か中身が手元に無い。git fetch の後に、もう一度打つ）")
    return got


def was_there(root: pathlib.Path, base: str, rel: str) -> bool:
    """比べる元に rel があったか。"""
    return bool(_must(_git(root, "ls-tree", "--name-only", _start(root, base), "--", rel), base))


@dataclasses.dataclass
class Changes:
    """比べる元から後の変更。まだ commit していない変更も入れる。"""
    touched: dict[str, bytes | None] = dataclasses.field(default_factory=dict)      # 足したか中身を変えたファイル → 前の中身（足した物は None）
    moved: dict[str, str] = dataclasses.field(default_factory=dict)                 # 名前だけを変えたファイル → 前のパス
    gone: dict[str, bytes] = dataclasses.field(default_factory=dict)                # 消した、検査の対象のファイル → 前の中身


def _group(s: C.Standard, f: str) -> str:
    """検査での扱い。同じ扱いの間の移動だけを「名前を変えただけ」と読む（対象でない場所から移した物は、新しいファイル）。"""
    kind = "" if f.lower().endswith(TYPES) else kind_of(s, f)
    return "test" if kind in TESTS else "source" if kind == "source" else ""


def _pair(s: C.Standard, now: dict[str, bytes], gone: dict[str, bytes]) -> dict[str, str]:
    """中身の同じ、足したファイルと消したファイルの組。"""
    out, left = {}, dict(gone)
    for f, data in now.items():
        if old := next((g for g, was in left.items() if was == data and _group(s, g) == _group(s, f)), None):
            out[f] = old
            del left[old]
    return out


def changes(s: C.Standard, root: pathlib.Path, base: str, kinds: dict[str, str]) -> Changes:
    ref = _start(root, base)
    rows = _must(_git(root, "diff", "--name-status", "--no-renames", "--relative", "-z", ref, "--"), base).split(b"\0")
    fate = {os.fsdecode(rows[i + 1]): rows[i].decode() for i in range(0, len(rows) - 1, 2)}
    fate.update({os.fsdecode(x): "A" for x in _must(_git(root, "ls-files", "-z", "--others", "--exclude-standard"), base).split(b"\0") if x})
    was = {f: _must(_git(root, "show", f"{ref}:./{f}"), base) for f, how in fate.items() if how[0] in "DMT" and _group(s, f)}
    gone = {f: was[f] for f, how in fate.items() if how[0] == "D" and f in was}
    new = {f: (root / f).read_bytes() for f, how in fate.items() if how[0] == "A" and f in kinds}
    moved = _pair(s, new, gone)
    touched = {f: was.get(f) for f, how in fate.items() if how[0] != "D" and f in kinds and f not in moved}
    return Changes(touched, moved, {f: x for f, x in gone.items() if f not in moved.values()})


def _only_shaped(s: C.Standard, root: pathlib.Path, c: Changes, hit: set[str]) -> None:
    """整形しただけのファイル（名前も一緒に変えた物を含む）を、変えたファイルから外す。前からある違反を持つだけなので止めない。"""
    old = {f: data for f, data in c.touched.items() if data is not None and f in hit}
    new = {f: (root / f).read_bytes() for f, data in c.touched.items() if data is None and f in hit} if c.gone else {}
    if not old and not new:
        return
    after = formatted(s, {**{f: (root / f).read_bytes() for f in old}, **new})[0]
    before = formatted(s, old)[0]
    for f in old:
        if before[f] == after[f]:
            del c.touched[f]
    for f, g in _pair(s, {f: after[f] for f in new}, formatted(s, c.gone)[0] if new else {}).items():
        del c.touched[f]
        c.moved[f] = g


def _by_place(f: Finding, moved: dict[str, str]) -> bool:
    """移したか名前を変えたために起きた違反か。"""
    if f.path not in moved or f.code not in PLACED:
        return False
    now, was = pathlib.PurePosixPath(f.path), pathlib.PurePosixPath(moved[f.path])
    return now.name != was.name if f.code == FILENAME else now.parent != was.parent


def judge(s: C.Standard, root: pathlib.Path, base: str | None) -> Judged:
    """止める物と、件数だけの物に分ける。base が無ければ、全部を件数だけにする。"""
    kinds = sort(s, root)
    c = changes(s, root, base, kinds) if base else Changes()
    try:
        held = test_lock.locked(root)
    except ValueError as e:
        raise C.CannotCheck(str(e)) from None
    aimed = {*c.touched, *c.moved}
    r = scan(s, root, kinds)
    _only_shaped(s, root, c, {f.path for f in r.findings})
    level = {x.id: x.level for x in s.rules} | {UNREADABLE: "必須", MARK: "必須"}
    new = [f for f in r.findings if (f.path in c.touched or _by_place(f, c.moved)) and level[f.rule] == "必須"]
    stop = [f for f in new if f.path not in held]
    halt = set(stop)
    count = collections.Counter(f.rule for f in r.findings if f not in halt)
    return Judged(stop, [f for f in new if f.path in held], r.waived, dict(sorted(count.items())), r.unseen, r.notes, bool(r.missed & aimed))


# ---------------------------------------------------------------- 整形
def tidy(s: C.Standard, root: pathlib.Path, names: list[str]) -> int:
    """実装のファイルだけを整える。確定の一覧にある物は、実装の場所にあっても触らない（指紋が変わり、確定がやり直しになる）。"""
    try:
        held = test_lock.locked(root)
    except ValueError as e:
        raise C.CannotCheck(f"{e}。確定した試験を見分けられないので、何も整えない") from None
    may = [f for f, kind in sort(s, root).items() if kind == "source" and f not in held and f.lower().endswith((*PY, *WEB))]
    want = [pathlib.PurePosixPath(os.path.relpath(pathlib.Path(n) if os.path.isabs(n) else root / n, root)).as_posix() for n in names]
    left = [n for n in want if n not in may]
    files = {f: (root / f).read_bytes() for f in may if not names or f in want}
    after, lost, broken = formatted(s, files)
    for why, _ in lost:
        print(f"coding_std: {why}。整えていない", file=sys.stderr)
    done = [f for f in files if after[f] != files[f]]
    for f in done:
        (root / f).write_bytes(after[f])
    for f in left:
        print(f"  触らない: {f}（実装のファイルでないか、確定の一覧にある）")
    for f, why in broken.items():
        print(f"  読めない: {f}（{why}）。整えていない")
    print(f"整えた: {len(done)} 本（見た実装のファイル {len(files)} 本）")
    return 2 if lost else 0
