"""coding_check — コーディング規約の検査の道具（Ruff・Biome・import-linter・文字の照合）を走らせ、決まりの番号で返す。命令は tools/coding_std.py。

- 止めるのは、比べる元から後に足したファイルと中身を変えたファイルの「必須」の違反だけ。名前を変えただけ・整形しただけのファイルは、変えたと数えない
- 案件が持つ pyproject.toml の [tool.ruff] や biome.json は使わない（案件の設定と混ざると、どちらの決まりで見たか分からなくなる）。画面の検査は、ファイルの写しの中で走らせる
- 層の向きは、設計のモジュール構成（modules.yaml）から検査のたびに作る。設定のファイルに写さない
- 道具は版を固定して取ってくる（templates/standards/coding/common.yaml の tools）。動かなければ「見ていない」と返し、見るはずのファイルを変えていれば不合格にする
- 整形は写しの中で行い、整えてよいファイルだけを書き戻す
"""
from __future__ import annotations

import ast
import collections
import dataclasses
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

import coding_std as C
import source_yaml as yaml
import test_lock
from stacks import stack as S

PY, WEB, CSS = (".py",), (".ts", ".tsx", ".js", ".jsx"), (".css",)
TESTS = ("test", "internal", "control")
UNREADABLE = "読めない"           # プログラムとして読めないファイル。決まりの番号は無いが、止める
TIMEOUT = 300
LAYER = {"layers": "CS-101", "outside": "CS-101", "modules": "CS-102"}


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


@dataclasses.dataclass
class Judged:
    stop: list[Finding] = dataclasses.field(default_factory=list)
    count: dict = dataclasses.field(default_factory=dict)
    unseen: list[str] = dataclasses.field(default_factory=list)
    notes: list[str] = dataclasses.field(default_factory=list)
    blind: bool = False            # 止める対象のファイルを、道具が見ていない


class NoTool(Exception):
    pass


def tool(s: C.Standard, name: str, *args: str, cwd: pathlib.Path, ok=(0, 1), env: dict | None = None) -> subprocess.CompletedProcess:
    """版を固定した外の道具を走らせる。動かなければ NoTool。"""
    t = s.src.tools[name]
    cmd = [x.replace("{version}", str(t["version"])) for x in t["run"]]
    try:
        p = subprocess.run([*cmd, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT, env={**os.environ, **(env or {})})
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
        if kind in ("source", *TESTS) and not (root / f).is_symlink() and (root / f).is_file():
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
                if name == "Ruff":
                    tool(s, name, "format", "--no-cache", "--config", conf, ".", cwd=top, ok=(0, 2))      # 2 は、読めないプログラムがある
                else:
                    tool(s, name, "format", "--write", "--reporter=json", ".", cwd=top)
            except NoTool as e:
                lost.append((str(e), set(mine)))
                continue
            out.update({f: (top / f).read_bytes() for f in mine})
    return out, lost


# ---------------------------------------------------------------- 検査
def _ruff(s, root, files, out: Scan) -> None:
    with _work() as tmp:
        top = pathlib.Path(tmp)
        _put({f: (root / f).read_bytes() for f in files}, top)
        (top / "ruff.toml").write_text(C.ruff_text(s), encoding="utf-8")
        rows = json.loads(tool(s, "Ruff", "check", "--no-cache", "--config", "ruff.toml", "--output-format", "json", *_target(root), ".", cwd=top).stdout or "[]")
        for x in rows:
            rel = pathlib.PurePosixPath(os.path.relpath(x["filename"], os.path.realpath(top))).as_posix()
            code = x.get("code") or "invalid-syntax"
            out.findings.append(Finding(UNREADABLE if code == "invalid-syntax" else code, code, rel, (x.get("location") or {}).get("row", 1), x.get("message", "")))


def _target(root: pathlib.Path) -> list[str]:
    """文法の版。案件の依存の定義にある、いちばん古い版で読む（書いていなければ道具の既定）。"""
    f = root / "pyproject.toml"
    m = re.search(r"^requires-python\s*=\s*[\"'][^\"'\d]*(\d+)\.(\d+)", f.read_text(encoding="utf-8", errors="replace"), re.M) if f.is_file() else None
    return ["--target-version", f"py{m[1]}{m[2]}"] if m else []


def _biome(s, root, files, out: Scan) -> None:
    with _work() as tmp:
        top = pathlib.Path(tmp)
        _put({f: (root / f).read_bytes() for f in files}, top)
        (top / "biome.json").write_text(json.dumps(C.biome_data(s), ensure_ascii=False), encoding="utf-8")
        p = tool(s, "Biome", "lint", "--reporter=json", "--max-diagnostics=none", ".", cwd=top)
        try:
            data = json.loads(p.stdout)
            rows, left = data["diagnostics"], data["summary"].get("diagnosticsNotPrinted", 0)
        except (ValueError, KeyError, TypeError):
            raise NoTool(f"Biome の結果が読めない: {' '.join((p.stdout + p.stderr).split())[:200]}") from None
        if left:
            raise NoTool(f"Biome の結果が {left} 件出きっていない")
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
            out.findings.append(Finding("色と px の直書き", "色と px の直書き", f, text[:m.start(1)].count("\n") + 1, f"{m[1]} を意味の名前（トークン）にする"))


def _modules(root: pathlib.Path) -> list[dict]:
    path = root / S.MODULES
    if not path.is_file():
        return []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise C.CannotCheck(f"{S.MODULES} が読めない: {str(e).splitlines()[0]}") from None
    return [m for m in (data or {}).get("items") or [] if isinstance(m, dict) and m.get("id") and m.get("name") and m.get("layer")] if isinstance(data, dict) else []


def _order(mods: list[dict]) -> list[str] | None:
    """設計の依存の向きから決めた層の並び（外から中へ）。輪になっていれば None。"""
    layer = {m["id"]: str(m["layer"]) for m in mods}
    down = {x: set() for x in dict.fromkeys(layer.values())}
    for m in mods:
        down[layer[m["id"]]] |= {layer[i] for i in m.get("depends_on") or [] if i in layer} - {layer[m["id"]]}
    out: list[str] = []
    while len(out) < len(down):
        free = [x for x in down if x not in out and not any(x in down[y] for y in down if y not in out)]
        if not free:
            return None
        out += free[:1]
    return out


def order(root: pathlib.Path) -> list[str] | None:
    """設計のモジュール構成にある層の名前を、外から中への順に返す。"""
    return _order(_modules(root))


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
    rank = _order(mods)
    if rank is None:
        out.notes.append(f"{S.MODULES} の依存の向きが、層の間で輪になっている。層の向き（CS-101）は見ていない。設計を直す")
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
            if rank and m["layer"] == rank[0] or m["id"] not in where:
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
        if p.returncode and not broken or "Contracts:" not in p.stdout:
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
    for name, files, go in (("Ruff", py, lambda o: _ruff(s, root, py, o)), ("import-linter", source, lambda o: _layers(s, root, source, o)),
                            ("Biome", web, lambda o: _biome(s, root, web, o)), ("文字の照合", css, lambda o: _css(root, css, o))):
        if not files or not C.runs(s, name):
            continue
        one = Scan()
        try:
            go(one)
        except NoTool as e:
            done.unseen.append(f"{e}。{len(files)} 本を見ていない")
            done.missed |= set(files)
        raw.findings += [dataclasses.replace(f, rule=_rule(s, name, f, kinds)) for f in one.findings]
        done.notes += one.notes
    tidy_of = {f: (root / f).read_bytes() for f in [*py, *web] if kinds[f] == "source"}
    after, lost = formatted(s, tidy_of)
    for why, files in lost:
        if not any(why in x for x in done.unseen):
            done.unseen.append(f"{why}。{len(files)} 本を見ていない")
        done.missed |= files
    shape = next((r.id for r in s.rules if any("format" in c for c in r.checks.values())), "")
    raw.findings += [Finding(shape, "format", f, 1, "整形すると変わる") for f in tidy_of if after[f] != tidy_of[f]]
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


def changed(root: pathlib.Path, base: str) -> dict[str, bytes | None]:
    """比べる元から後に足したか、中身を変えたファイル → 前の中身（足した物は None）。まだ commit していない変更も入れる。
    名前を変えただけのファイルは入れない。"""
    at = _git(root, "merge-base", base, "HEAD")
    if at is None:
        raise C.CannotCheck(f"比べる元 {base} が読めない（git fetch の後に、もう一度打つ）")
    ref = at.decode().strip()
    rows = (_git(root, "diff", "--name-status", "--no-renames", "--relative", "-z", ref, "--") or b"").split(b"\0")
    fate = {os.fsdecode(rows[i + 1]): rows[i].decode() for i in range(0, len(rows) - 1, 2)}
    fate.update({os.fsdecode(x): "A" for x in (_git(root, "ls-files", "-z", "--others", "--exclude-standard") or b"").split(b"\0") if x})
    was = {f: _git(root, "show", f"{ref}:./{f}") or b"" for f, how in fate.items() if how[0] in "DMT"}
    gone = collections.Counter(was[f] for f, how in fate.items() if how[0] == "D")
    out: dict[str, bytes | None] = {}
    for f, how in fate.items():
        if how[0] == "D" or not (root / f).is_file():
            continue
        if how[0] == "A" and gone[data := (root / f).read_bytes()] > 0:
            gone[data] -= 1
            continue
        out[f] = was.get(f)
    return out


def judge(s: C.Standard, root: pathlib.Path, base: str | None) -> Judged:
    """止める物と、件数だけの物に分ける。base が無ければ、全部を件数だけにする。"""
    kinds = sort(s, root)
    touched = {f: old for f, old in changed(root, base).items() if f in kinds} if base else {}
    try:
        held = test_lock.locked(root)
    except ValueError as e:
        raise C.CannotCheck(str(e)) from None
    r = scan(s, root, kinds)
    hit = {f.path for f in r.findings}
    old = {f: data for f, data in touched.items() if data is not None and f in hit}
    now = {f: (root / f).read_bytes() for f in old}
    if old:      # 整形しただけのファイルは、前からある違反を持つだけなので止めない
        before, after = formatted(s, old)[0], formatted(s, now)[0]
        for f in old:
            if before[f] == after[f]:
                del touched[f]
    level = {x.id: x.level for x in s.rules} | {UNREADABLE: "必須"}
    stop = [f for f in r.findings if f.path in touched and f.path not in held and level[f.rule] == "必須"]
    count = collections.Counter(f.rule for f in r.findings if f not in set(stop))
    return Judged(stop, dict(sorted(count.items())), r.unseen, r.notes, bool(r.missed & set(touched)))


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
