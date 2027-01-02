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
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import tokenize

import coding_std as C
import source_yaml as yaml
import test_lock
from stacks import stack as S

PY, WEB, CSS = (".py",), (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs"), (".css",)
TYPES = (".d.ts", ".d.mts", ".d.cts")      # 型だけのファイル。雛形と、API の定義から作る物がほとんどなので見ない
TESTS = ("test", "internal", "control")
UNREADABLE = "読めない"           # プログラムとして読めないファイル。決まりの番号は無いが、止める
MARK = "外しの印"                 # 番号か理由の無い外しの印・ファイルの全部を外す印
TIMEOUT = 300
SECRET = "秘密の値の直書き"
COLOR = "色と px の直書き"
# 置き場所かファイル名で決まる検査。移しただけのファイルでも止める（FILENAME は同じフォルダの中の改名でも）
FILENAME = "style/useFilenamingConvention"
PLACED = ("layers", "outside", "modules", "style/noRestrictedImports", "correctness/noRestrictedElements", "style/noRestrictedGlobals", FILENAME)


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
def sort(s: C.Standard, root: pathlib.Path) -> dict[str, str]:
    """見るファイル → 分類（source・test・internal・control）。リンク・道具が作る物・部品でない場所は見ない。"""
    out = {}
    for f in S.listing(root):
        kind = s.definition.place(f).kind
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


def formatted(s: C.Standard, files: dict[str, bytes]) -> tuple[dict[str, bytes], list[tuple[str, set[str]]]]:
    """({パス: 整えた中身}, 動かなかった道具と、そのファイル)。写しの中で整えるので、元のファイルは変わらない。読めないプログラムは元のまま返る。"""
    out, lost = dict(files), []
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
                _all_shaped(name, len(mine), tool(s, name, "format", "--no-cache", "--config", conf, ".", cwd=top, ok=(0, 2)) if name == "Ruff"
                            else tool(s, name, "format", "--write", "--reporter=json", ".", cwd=top))
            except NoTool as e:
                lost.append((str(e), set(mine)))
                continue
            out.update({f: (top / f).read_bytes() for f in mine})
    return out, lost


def _all_shaped(name: str, want: int, p: subprocess.CompletedProcess) -> None:
    """整形の道具が、渡したファイルの全部を見たと言っているか。言っていなければ NoTool。"""
    if name == "Ruff":      # 「3 files reformatted, 1 file left unchanged」と、読めないファイルごとの「Failed to parse」
        done = sum(int(n) for n in re.findall(r"(\d+) files? (?:reformatted|left unchanged)", p.stdout))
        bad = len(set(re.findall(r"^error: Failed to parse (.+?):\d+:\d+: ", p.stderr, re.M)))
        fine = done + bad == want and (p.returncode == 2) == bool(bad)
    else:
        fine = _seen_by_biome(_biome_data(p), want)
    if not fine:
        raise NoTool(f"{name} の整形の結果が、{want} 本の全部を見た形でない（終了コード {p.returncode}: {' '.join((p.stdout + p.stderr).split())[:200]}）")


def _biome_data(p: subprocess.CompletedProcess) -> dict:
    try:
        data = json.loads(p.stdout)
        return {"rows": list(data["diagnostics"]), **{k: int(data["summary"][k]) for k in ("changed", "unchanged", "diagnosticsNotPrinted")}}
    except (ValueError, KeyError, TypeError):
        raise NoTool(f"Biome の結果が読めない（終了コード {p.returncode}: {' '.join((p.stdout + p.stderr).split())[:200]}）") from None


def _seen_by_biome(data: dict, want: int) -> bool:
    return data["changed"] + data["unchanged"] == want + 1 and not data["diagnosticsNotPrinted"]      # 1 は、根に置いた biome.json


# ---------------------------------------------------------------- 検査
def _ruff(s, root, files, out: Scan) -> None:
    with _work() as tmp:
        top = pathlib.Path(tmp)
        _put({f: (root / f).read_bytes() for f in files}, top)
        (top / "ruff.toml").write_text(C.ruff_text(s), encoding="utf-8")
        p = tool(s, "Ruff", "check", "--no-cache", "--config", "ruff.toml", "--output-format", "json", *_target(s, root), ".", cwd=top)
        try:
            rows = json.loads(p.stdout)                 # 違反が無くても [] を出す。空は、動いていない
        except ValueError:
            rows = None
        if not isinstance(rows, list) or bool(rows) != (p.returncode == 1):
            raise NoTool(f"Ruff の結果が読めない（終了コード {p.returncode}: {' '.join((p.stdout + p.stderr).split())[:200]}）")
        for x in rows:
            rel = pathlib.PurePosixPath(os.path.relpath(x["filename"], os.path.realpath(top))).as_posix()
            code = x.get("code") or "invalid-syntax"
            out.findings.append(Finding(UNREADABLE if code == "invalid-syntax" else code, code, rel, (x.get("location") or {}).get("row", 1), x.get("message", "")))


def _target(s, root: pathlib.Path) -> list[str]:
    """文法の版。案件の依存の定義にある、いちばん古い版で読む（書いていなければ道具の既定）。道具の知らない新しい版は、知っている中でいちばん新しい版にする。"""
    f = root / "pyproject.toml"
    m = re.search(r"^requires-python\s*=\s*[\"'][^\"'\d]*(\d+)\.(\d+)", f.read_text(encoding="utf-8", errors="replace"), re.M) if f.is_file() else None
    return ["--target-version", f"py3{min(int(m[2]), s.src.tools['Ruff']['newest'])}"] if m and m[1] == "3" else []


def _biome(s, root, files, out: Scan) -> None:
    with _work() as tmp:
        top = pathlib.Path(tmp)
        _put({f: (root / f).read_bytes() for f in files}, top)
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
            out.findings.append(Finding(code if kind.startswith("lint/") else UNREADABLE, code, rel, (at.get("start") or {}).get("line", 1), str(x.get("message", ""))))


def _css(root, files, out: Scan) -> None:
    """色の番号と px の直書き。意味の名前を決める行（--名前: 値）・注記・画面の幅の切り替え（@ の行）は見ない。"""
    blank = lambda m: re.sub(r"[^\n]", " ", m[0])      # noqa: E731
    for f in files:
        text = re.sub(r"/\*.*?\*/", blank, (root / f).read_text(encoding="utf-8", errors="replace"), flags=re.S)
        text = re.sub(r"--[^\s:;{}()]+\s*:[^;}]*", blank, text)
        text = re.sub(r"@[^{;]*", blank, text)
        text = re.sub(r"url\([^)]*\)", blank, text)
        for m in re.finditer(r":[^;{}]*?(#[0-9a-fA-F]{3,8}\b|(?<![\w.-])\d*\.?\d+px\b)", text):
            out.findings.append(Finding(COLOR, COLOR, f, text[:m.start(1)].count("\n") + 1, f"{m[1]} を意味の名前（トークン）にする"))


WORD = r"(?:(?P<word>password|passwd|pwd)|secret|token)"
KEYS = r"(?:api|access|secret|private|auth|signing|encryption)[_-]?key"
SECRETS = (     # (見る場所, 形, 何か)。値の形まで見て、名前が似ているだけの物は見ない
    ((*PY, *WEB), re.compile(r"\b(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{36}|xox[abprs]-[A-Za-z0-9-]{10,}|sk-[A-Za-z0-9_-]{20,})|-----BEGIN [A-Z ]*PRIVATE KEY-----"), "鍵の形の文字"),
    ((*PY, *WEB), re.compile(r"[a-z][a-z0-9+.-]*://[^\s:/@\"'`{}$<]*:(?P<value>[^\s:/@\"'`{}$<>%*]+)@[\w\[]", re.I), "接続先の文字の中のパスワード"),
    (PY, re.compile(rf"\b\w*{KEYS}[\"']?\s*(?::[^=\n]*)?[=:]\s*[\"'](?P<value>[^\s\"']+)[\"']", re.I), "鍵の名前の変数"),      # パスワードの名前は Ruff が見る
    (WEB, re.compile(rf"\b[\w$]*(?:{WORD}|{KEYS})[\"']?\s*(?::[^=\n\"'`]*)?[=:]\s*[\"'`](?P<value>[^\s\"'`]+)[\"'`]", re.I), "秘密の値の名前の変数"),
)


def _secret(value: str | None, named: bool, word: str | None) -> bool:
    """名前で見つけた値は、英数の入った 8 字以上（パスワードの名前なら 6 字以上）だけを秘密と読む（場所・画面の文・項目の名前は読まない）。"""
    return not named or bool(len(value) >= (6 if word else 8) and value.isascii() and re.search(r"\d", value) and re.search(r"[A-Za-z]", value) and not re.search(r"^/|://|[{}$<>]", value))


def _secrets(root, files, out: Scan) -> None:
    for f in files:
        for n, line in enumerate((root / f).read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            for ends, form, what in SECRETS:
                if f.lower().endswith(ends) and any(_secret(m.groupdict().get("value"), what.endswith("変数"), m.groupdict().get("word")) for m in form.finditer(line)):
                    out.findings.append(Finding(SECRET, SECRET, f, n, f"{what}。環境の変数から受け取る"))
                    break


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


def _marks(s: C.Standard, root: pathlib.Path, kinds: dict[str, str]) -> tuple[list[Finding], collections.Counter, set[tuple[str, int, str]]]:
    """(止める外しの印, 番号と理由のある外しの数, 文字の照合で外す所)。この規約に無い番号の印は見ない。"""
    bad, count, skip = [], collections.Counter(), set()
    shape = [r.id for r in s.rules if any("format" in c for c in r.checks.values())]
    for f, kind in kinds.items():
        if not f.lower().endswith((*PY, *WEB, *CSS)):
            continue
        for n, x in _comments(f, (root / f).read_text(encoding="utf-8", errors="replace")):
            why = lambda m: re.sub(r"\*/.*|[\s:：\-–—.。<>]|explanation", "", m["why"])      # noqa: B023, E731  その場で使い切る
            no = lambda text: bad.append(Finding(MARK, MARK, f, n, text))      # noqa: B023, E731  その場で使い切る
            if WHOLE.search(x):
                no("ファイルの全部か範囲を外す印は使わない。外す行に、番号と理由を書く")
            elif f.lower().endswith(PY) and (m := SKIP.search(x)):
                if why(m).strip("#"):
                    count.update(shape)
                else:
                    no("整形を止める理由が無い。「# fmt: skip # 理由」と書く")
            elif f.lower().endswith(PY) and (m := NOQA.search(x)):
                codes = re.findall(r"[A-Z]+\d+", (m["codes"] or "").upper())
                mine = [r.id for c in codes if (r := s.rule_of("Ruff", c, kind in TESTS))]
                if not codes:
                    no("外す番号が無い。「# noqa: 番号  理由」と書く")
                elif mine and not why(m):
                    no(f"外す理由が無い。「# noqa: {', '.join(codes)}  理由」と書く")
                else:
                    count.update(mine)
            elif f.lower().endswith((*WEB, *CSS)) and (m := BIOME.search(x)):
                r = s.rule_of("Biome", m["code"].strip("/"), kind in TESTS)
                if m["kind"] == "lint" and m["code"].count("/") < 2:
                    no("外す番号が無い。「// biome-ignore lint/分類/番号: 理由」と書く")
                elif not why(m):
                    no("外す理由が無い。印の後に「: 理由」を書く")
                else:
                    count.update([r.id] if r else shape if m["kind"] == "format" else [])
            elif m := OURS.search(x):
                if not m["code"] or not why(m):
                    no("外す番号か理由が無い。「coding-ignore CS-番号: 理由」と書く")
                else:
                    skip.add((f, n, m["code"]))
    return bad, count, skip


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


def _layers(s, root, files, out: Scan) -> None:
    mods = _modules(root)
    layers = {str(m["layer"]) for m in mods}
    bases = _bases(files, layers)
    if not bases:
        why = f"設計のモジュール構成（{S.MODULES}）が無い" if not mods else "設計の層の名前のフォルダが無い"
        out.notes.append(f"層の向き（CS-101・CS-102）は見ていない。{why}")
        return
    rank, why = layer_order(mods)
    of = {m["id"]: m["layer"] for m in mods}
    used = {of[i] for m in mods for i in m.get("depends_on") or [] if i in of and of[i] != m["layer"]}
    top_layers = {rank[0]} if rank else layers - used                   # いちばん外か、いちばん外かもしれない層
    if rank is None:
        out.notes.append(f"層の向き（CS-101）は見ていない。{why}" + (f"。{'・'.join(sorted(top_layers))} の中の業務どうしの読み込み（CS-102）も見ていない" if top_layers else ""))
    outside = C.pack(s, "Python").get("outside", [])
    for top, pkg in bases:
        home = f"{top}/{pkg}" if top else pkg
        mine = [f for f in files if f.startswith(home + "/")]
        here = {f[len(home) + 1:].split("/")[0].removesuffix(".py") for f in mine}
        have = [x for x in rank or [] if x in here]
        where = {m["id"]: f"{pkg}.{m['layer']}.{m['name']}" for m in mods if any(f.startswith((f"{home}/{m['layer']}/{m['name']}/", f"{home}/{m['layer']}/{m['name']}.py")) for f in mine)}
        out.notes += [f"設計のモジュール {len(mods)} 件のうち {len(mods) - len(where)} 件は、{home}/ に同じ名前の場所が無い（CS-102 は見ていない）"] if len(where) < len(mods) else []
        rows: list[tuple[str, str, list[str]]] = []                     # (見る物, 種類, 設定の行)
        if len(have) > 1:
            rows.append(("layers", "layers", ["layers =", *(f"    {pkg}.{x}" for x in have)]))
        inner = [x for x in (rank[1:] if rank else []) if x in here]  # いちばん外の層だけが、外の部品を読み込んでよい
        if inner and (used := _used(root, [f for f in mine if f[len(home) + 1:].split("/")[0] in inner], outside)):
            rows.append(("outside", "forbidden", ["source_modules =", *(f"    {pkg}.{x}" for x in inner), "forbidden_modules =", *(f"    {x}" for x in used), "allow_indirect_imports = True"]))
        for m in mods:
            if m["layer"] in top_layers or m["id"] not in where:
                continue                                                # いちばん外の層は、業務ごとに分かれていない
            deny = [where[x["id"]] for x in mods if x["id"] in where and x["layer"] == m["layer"] and x["id"] != m["id"] and x["id"] not in (m.get("depends_on") or [])]
            if deny:
                rows.append(("modules", "forbidden", ["source_modules =", f"    {where[m['id']]}", "forbidden_modules =", *(f"    {x}" for x in dict.fromkeys(deny)), "allow_indirect_imports = True"]))
        if rows:
            _lint_imports(s, root, top, pkg, mine, rows, out)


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


def _lint_imports(s, root, top, pkg, files, rows, out: Scan) -> None:
    with _work() as tmp:
        work = pathlib.Path(tmp)
        base = work / "src"
        _put({f[len(top) + 1:] if top else f: (root / f).read_bytes() for f in files}, base)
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
        now, told = None, set()
        for line in part.splitlines():
            if m := re.fullmatch(r"(\w+)/(\d+)\s*", line):
                now = m
            elif now and (m := re.search(r"([\w.]+) -> ([\w.]+) \(l\.(\d+)", line)):
                rel = _file(base, m[1])
                path = (f"{top}/" if top else "") + rel
                told.add(now[0].strip())
                out.findings.append(Finding(now[1], now[1], path, int(m[3]), f"{m[1]} から {m[2]} を読み込んでいる"))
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
    bad, waived, skip = _marks(s, root, kinds)
    types = [f for f in S.listing(root) if f.lower().endswith(TYPES) and s.definition.place(f).kind == "source"]
    if types:
        done.notes.append(f"型だけのファイル（.d.ts）{len(types)} 本は見ていない")
    lost = [f for f in S.listing(root) if f.lower().endswith((*PY, *WEB)) and (at := s.definition.place(f)).component and at.kind is None]
    if lost:
        done.notes.append(f"作り方の定義の分け方に当たらないファイル {len(lost)} 本は見ていない: {'・'.join(lost[:3])}{' ほか' if len(lost) > 3 else ''}")
    both = [f for f in [*css, *py, *web] if kinds[f] == "source"]
    for name, files, go in (("Ruff", py, lambda o: _ruff(s, root, py, o)), ("import-linter", source, lambda o: _layers(s, root, source, o)),
                            ("Biome", web, lambda o: _biome(s, root, web, o)), ("文字の照合", both, lambda o: (_css(root, css, o), _secrets(root, [f for f in both if f not in css], o)))):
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
    tidy_of = {f: (root / f).read_bytes() for f in [*py, *web] if kinds[f] == "source"}
    after, lost = formatted(s, tidy_of)
    for why, files in lost:
        if not any(why in x for x in done.unseen):
            done.unseen.append(f"{why}。{len(files)} 本を見ていない")
        done.missed |= files
    shape = next((r.id for r in s.rules if any("format" in c for c in r.checks.values())), "")
    raw.findings += [Finding(shape, "format", f, 1, "整形すると変わる") for f in tidy_of if after[f] != tidy_of[f]]
    raw.findings += bad
    done.waived = dict(sorted(waived.items()))
    done.findings = sorted({f for f in raw.findings if f.rule}, key=lambda f: (f.path, f.line, f.rule, f.code))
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
    kind = "" if f.lower().endswith(TYPES) else s.definition.place(f).kind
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
    count = collections.Counter(f.rule for f in r.findings if f not in set(stop))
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
    after, lost = formatted(s, files)
    for why, _ in lost:
        print(f"coding_std: {why}。整えていない", file=sys.stderr)
    done = [f for f in files if after[f] != files[f]]
    for f in done:
        (root / f).write_bytes(after[f])
    for f in left:
        print(f"  触らない: {f}（実装のファイルでないか、確定の一覧にある）")
    print(f"整えた: {len(done)} 本（見た実装のファイル {len(files)} 本）")
    return 2 if lost else 0
