"""program_scan — 案件のソースと分け方（program-map.yaml）から、プログラム一覧の元の値を測る。

人が書くのは分け方だけで、本数・行・呼ぶ相手・テーブル・試験の数は、どれもソースから出す。同じソースなら同じ結果になる。
ソースの読み方（数え方と呼ぶ相手）は技術で変わるので、ここには書かない。作り方の定義の部品が読み手（entry.programs）を
持てばそれを、無ければ同梱の読み手（tools/stacks/python-react/read_programs.py）を起こす。どちらも渡す物と返す物は同じで、
答えの無いファイルは「数えられない」になる（0 行にしない）。欄の意味は手引き「プログラム一覧」。
"""
from __future__ import annotations

import collections
import dataclasses
import functools
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

import id_shapes
import loop_check
import source_yaml as yaml
from stacks import definition as D
from stacks import launch

MAP = "docs/02-design/05-modules/program-map.yaml"
READER = D.HERE / D.DEFAULT / "read_programs.py"                       # 同梱の読み手
READER_SECONDS = 300
SYNC = ".harness/lock.yaml"                                          # 配ったファイルの記録
NOT_WRITTEN = ("generated", "depends")                                # 作り方の定義の分類のうち、人が書かない物（道具の作る物・取り寄せた物）
MADE = ("db/schema.sql", "db/migrations/")                            # 道具（gen_ddl.py）が原本から作る DDL
SHEETS = ("読み方", "サマリ", "関連図", "関連の表", "設計とのずれ", "関連の表（ファイル）", "改版履歴")      # 本の決まったシート。業務機能の名前に使えない
# 全部のソースは、この 5 つのどれか 1 つに入る。どれにも入らないファイルがあれば、measure が名前を出して止まる
SOURCES = ("実コード", "試験", "自動で作った物", "数えられない", "外すと決めた物")
GIVEN, FETCHED, AROUND = "開発の道具として配った物", "取り寄せる部品の指定", "文書・設計・開発の道具のフォルダ"      # 外す理由のうち、道具が決めている物
# 言語の分かるファイル（数え方の決まりの有無によらない）。設定とデータの形（YAML・JSON・CSV など）と文書は、roots か作り方の定義に書いた所だけを見る
LANGUAGES = frozenset("""py pyi pyx ipynb ts tsx js jsx mts cts mjs cjs vue svelte astro css scss sass less html htm jsp jspx jsf xhtml asp aspx cshtml razor php erb ejs twig
    java kt kts scala groovy gradle clj cs vb fs vbs bas cls frm c h cc cpp cxx hh hpp hxx m mm swift go rs rb pl pm lua r jl dart ex exs erl hs ml nim zig f f90 for pas dpr
    cbl cob cobol cpy pco jcl rpg rpgle clle pli asm s abap sql ddl pls plsql pkb pks prc trg sh bash zsh ksh csh fish ps1 psm1 bat cmd awk tf tfvars bicep hcl proto graphql gql sol""".split())
NAMED_SOURCES = ("Makefile", "Dockerfile", "Containerfile", "Jenkinsfile", "Rakefile", "Gemfile", "Vagrantfile", "Procfile")
# 作り方の定義が決めていないときの、試験の名前の形。下は、試験の書けない設定やデータには当てない
TEST_NAMES = ("**/*.{test,spec}.*", "**/__tests__/**", "**/test_*.py", "**/tests.py", "**/*_test.*", "**/*_spec.rb", "**/src/test/**",
              "**/*{Test,Tests,TestCase,Spec,IT}.{java,kt,kts,scala,groovy,cs,vb,swift,php}")
# 試験とみなす訳。この 3 つのほかでは試験にしない（分け方の tests.kinds は種類だけを決める）
AT_TESTS, DEFINED, BY_NAME = f"{D.TESTS} の下", "作り方の定義の、試験の置き場所", "試験の名前の形"
RUNS_TESTS = "試験の走り方を決めるファイル（作り方の定義）"
# ソースでないと分かる拡張子と名前。roots の外のほかのファイルは、言語が分からなくても本数と名前を知らせる
PLAIN = frozenset("""md txt rst adoc pdf rtf doc docx docm xls xlsx xlsm ppt pptx odt ods csv tsv json jsonl json5 yaml yml toml ini cfg conf env properties xml xsd lock log
    svg png jpg jpeg gif webp ico bmp tif tiff avif mp3 mp4 wav webm woff woff2 ttf otf eot zip gz tar tgz 7z parquet example sample map typed feature drawio""".split())
PLAIN_NAMES = ("LICENSE", "NOTICE", "README", "CHANGELOG", "CODEOWNERS", "VERSION")
TEST_KINDS = ("単体", "シナリオ", "画面")
ROLES = ("entry", "wiring", "store")                                   # 入口・組み立て・保存
# 読み手の答えの欄 → (型, 意味)。blank・comment・code は必須で、ほかは無ければ空とみなす
ANSWER = {"blank": (int, "空行"), "comment": (int, "コメントだけの行"), "code": (int, "実コードの行"), "head": (list, "先頭の説明の行"),
          "uses": (list, "読み込むファイル。読み込む名前 1 つを 1 か所と数え、同じ先は重ねて書く"), "unresolved": (list, "行き先の分からない読み込み"),
          "routes": (list, "このファイルが定義する API の道筋。変わる所は *"), "requests": (list, "このファイルが呼ぶ API の道筋"),
          "reads": (list, "読むだけのテーブル"), "writes": (list, "書くテーブル"), "any_table": (bool, "テーブルの名前を引数で受ける部品か"),
          "part": (str, "図で箱に畳む物の呼び名（CSS・型）"), "tests": (list, "試験の並び。{name} か {scenario}"),
          "unknown_tests": (list, "試験らしいが、数えられない書き方の行"), "no_head": (bool, "先頭の説明を書けない形か")}
# 分け方の欄 → (行に書ける欄, 要る欄)
MAP_KEYS = {"schema": None, "roots": None, "trim": None, "skip": (("glob", "reason"), ("glob", "reason")),
            "layers": (("name", "column"), ("name",)), "areas": (("id", "name", "about", "common"), ("id", "name", "about")),
            "files": (("glob", "area"), ("glob", "area")), "modules": (("glob", "key", "name", "layer", "md", "column", "role", "reason"), ("glob",)),
            "kinds": (("glob", "kind", "count"), ("glob", "kind", "count")), "tests": None,
            "figures": (("id", "area", "name", "glob", "fn"), ("id", "area", "name", "glob"))}
TEST_KEYS = {"kinds": (("glob", "kind"), ("glob", "kind")), "areas": (("glob", "area", "first"), ("glob", "area"))}
NAMED = ("FN", "SC", "API", "BT", "RP", "IF", "RL", "EN", "PA", "PT", "MD")   # 対応する設計書に出す番号の順


class CannotMeasure(Exception):
    """測れない。理由の並びを持つ。"""

    def __init__(self, *why: str, code: int = 1):
        super().__init__("\n".join(why))
        self.why, self.code = list(why), code              # code: 終わりの値（2 = 数えていないソースがある）


def globs_of(row: dict) -> list[str]:
    return row["glob"] if isinstance(row["glob"], list) else [row["glob"]]


# ---------------------------------------------------------------- 分け方
class Plan:
    def __init__(self, data: dict):
        self.data = data
        self.why: list[str] = []
        self._form()
        if self.why:
            raise CannotMeasure(*(f"{MAP}: {w}" for w in self.why))
        self.areas, self.layers = data["areas"], [x["name"] for x in data["layers"]]
        self.columns = list(dict.fromkeys(x.get("column") or x["name"] for x in data["layers"]))
        column = {x["name"]: x.get("column") or x["name"] for x in data["layers"]}
        self.modules = [{"md": None, "role": None, **m, "column": m.get("column") or column[m["layer"]]} for m in data["modules"] if m.get("key")]
        self.modules.sort(key=lambda m: self.layers.index(m["layer"]))        # 並びは層の順。層の中は書いた順（前から後ろへ呼ぶ）
        self.figures = data.get("figures") or []

    def _form(self) -> None:
        d = self.data
        if not isinstance(d, dict):
            self.why.append("欄の組で書く")
            return
        if d.get("schema") != 1:
            self.why.append(f"schema は 1 と書く（今は {d.get('schema')}）")
        self.why += [f"{k}: 知らない欄（書けるのは {'・'.join(MAP_KEYS)}）" for k in d if k not in MAP_KEYS]
        self.why += [f"{k}: 並びで 1 つ以上書く" for k in ("roots", "layers", "areas", "files", "modules", "kinds") if not isinstance(d.get(k), list) or not d[k]]
        tests = d.get("tests") or {}
        if not isinstance(tests, dict):
            self.why.append("tests: kinds と areas の組で書く")
            tests = {}
        self.why += [f"tests.{k}: 知らない欄（書けるのは {'・'.join(TEST_KEYS)}）" for k in tests if k not in TEST_KEYS]
        for key, spec in [*((k, v) for k, v in MAP_KEYS.items() if v), *((f"tests.{k}", v) for k, v in TEST_KEYS.items())]:
            part = tests.get(key[6:]) if key.startswith("tests.") else d.get(key)
            for i, row in enumerate(part if isinstance(part, list) else []):
                self._row(f"{key}[{i}]", row, *spec)
        if self.why:
            return
        names = {"areas": [a["id"] for a in d["areas"]], "layers": [x["name"] for x in d["layers"]]}
        for where, value, kind in [*((f"files[{i}].area", r["area"], "areas") for i, r in enumerate(d["files"])),
                                   *((f"tests.areas[{i}].area", r["area"], "areas") for i, r in enumerate(tests.get("areas") or [])),
                                   *((f"figures[{i}].area", r["area"], "areas") for i, r in enumerate(d.get("figures") or [])),
                                   *((f"modules[{i}].layer", r.get("layer"), "layers") for i, r in enumerate(d["modules"]) if r.get("key"))]:
            if value not in names[kind]:
                self.why.append(f"{where}: {value} が {kind} に無い")
        columns = {x.get("column") or x["name"] for x in d["layers"]}
        for i, m in enumerate(d["modules"]):
            if m.get("key") and not m.get("name"):
                self.why.append(f"modules[{i}]: name を書く")
            if not m.get("key") and not m.get("reason"):
                self.why.append(f"modules[{i}]: key を書くか、図に出さない理由（reason）を書く")
            if m.get("role") and m["role"] not in ROLES:
                self.why.append(f"modules[{i}].role: {'・'.join(ROLES)} のどれかを書く")
            if m.get("column") and m["column"] not in columns:
                self.why.append(f"modules[{i}].column: {m['column']} が layers の column に無い")
        self.why += [f"tests.kinds[{i}].kind: {'・'.join(TEST_KINDS)} のどれかを書く" for i, r in enumerate(tests.get("kinds") or []) if r["kind"] not in TEST_KINDS]
        for what, values in (("areas", names["areas"]), ("layers", names["layers"]), ("figures", [f["id"] for f in d.get("figures") or []])):
            self.why += [f"{what}: {v} が 2 つある" for v, n in collections.Counter(values).items() if n > 1]
        sheets = collections.Counter(a["name"].lower() for a in d["areas"])
        self.why += [f"areas: 名前 {a['name']} は、本のシートの名前にできない（26 字まで。\\ / ? * [ ] : を使わない。ほかの業務機能やシートと同じ名前にしない）" for a in d["areas"]
                     if re.search(r"[\\/?*\[\]:']", a["name"]) or len(a["name"]) > 26 or sheets[a["name"].lower()] > 1 or a["name"] in SHEETS]

    def _row(self, where: str, row, can: tuple, need: tuple) -> None:
        if not isinstance(row, dict):
            self.why.append(f"{where}: 欄の組で書く")
            return
        self.why += [f"{where}.{k}: 知らない欄（書けるのは {'・'.join(can)}）" for k in row if k not in can]
        self.why += [f"{where}: {k} を書く" for k in need if row.get(k) in (None, "", [])]
        if "glob" in can and row.get("glob"):
            self.why += [f"{where}: {g}: {w}" for g in globs_of(row) if (w := D.glob_error(g) if isinstance(g, str) else "文字で書く")]

    def first(self, key: str, path: str) -> dict | None:
        """上から見て、先に当たった行。"""
        rows = (self.data.get("tests") or {}).get(key[6:]) if key.startswith("tests.") else self.data.get(key)
        return next((r for r in rows or [] if D.hit(globs_of(r), path)), None)

    def short(self, path: str) -> str:
        """表に出す短いパス。trim の一番長い頭を省く。"""
        cut = max((t for t in self.data.get("trim") or [] if path.startswith(t)), key=len, default="")
        return path[len(cut):]


def plan_of(root: pathlib.Path) -> Plan:
    try:
        return Plan(yaml.safe_load((root / MAP).read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
        raise CannotMeasure(f"{MAP} が読めない: {e}") from None


# ---------------------------------------------------------------- 設計の原本
def _yaml(path: pathlib.Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else None
    return data if isinstance(data, dict) else {}


class Design:
    """番号の名前と、機能 → モジュール、モジュールの使う相手、テーブル。無い原本は空とみなす。"""

    def __init__(self, root: pathlib.Path):
        base = root / "docs/02-design"
        items = functools.partial(self._items, base)
        self.functions, self.modules = items("01-functions/functions.yaml"), items("05-modules/modules.yaml")
        self.names = {"FN": self.functions, "MD": self.modules, "SC": items("02-screens/screens.yaml"), "BT": items("01-functions/batches.yaml"),
                      "RP": items("01-functions/reports.yaml"), "IF": items("03-interfaces/interfaces.yaml")}
        parts = _yaml(base / "02-screens/ui-parts.yaml")
        self.names["PA"], self.names["PT"] = ({x["id"]: x for x in parts.get(k) or [] if isinstance(x, dict) and "id" in x} for k in ("parts", "patterns"))
        self.names["API"], self.names["RL"], self.names["EN"] = {}, {}, {}
        for p in sorted(root.glob("specs/design/*/openapi.yaml")):
            for ops in (_yaml(p).get("paths") or {}).values():
                self.names["API"].update({o["x-id"]: {"name": o.get("summary")} for o in ops.values() if isinstance(o, dict) and "x-id" in o})
        for kind, folder in (("RL", "rules"), ("EN", "entities")):
            for p in sorted(root.glob(f"specs/design/*/{folder}/*.yaml")):
                d = _yaml(p)
                for x in d["items"] if isinstance(d.get("items"), list) else [d]:
                    self.names[kind][str(x.get("id") or p.stem)] = x
        schema = root / "db/schema.sql"
        made = re.findall(r'^CREATE TABLE (?:IF NOT EXISTS )?(?:"?\w+"?\.)?"?(\w+)"?', schema.read_text(encoding="utf-8"), re.M) if schema.is_file() else []
        self.table_names = {str(e["table"]): str(e.get("name") or e["table"]) for e in self.names["EN"].values() if e.get("table")}
        self.tables = sorted({*made, *self.table_names})

    @staticmethod
    def _items(base: pathlib.Path, rel: str) -> dict[str, dict]:
        return {i["id"]: i for i in _yaml(base / rel).get("items") or [] if isinstance(i, dict) and "id" in i}

    def name(self, ref: str) -> str:
        x = self.names.get(ref.split("-")[0], {}).get(ref) or {}
        return str(x.get("label") or x.get("name") or "")


def first_sentence(head: list[str]) -> str:
    """先頭の説明の 1 文目。短ければ 2 文目まで。1 行目が文の途中で長く終わるときだけ、次の行へ続ける。"""
    if not head:
        return ""
    text = head[0]
    for line in head[1:]:
        if len(text) < 72 or "。" in text or re.search(r"[）)]$", text):
            break
        text += line
    parts, now, depth = [], "", 0
    for c in text:
        now += c
        depth += (c in "（(「") - (c in "）)」")
        if c == "。" and depth <= 0:
            parts.append(now)
            now = ""
    parts += [now] if now else []
    return (parts[0] + (parts[1] if len(parts[0]) < 22 and len(parts) > 1 else "")).strip()


# ---------------------------------------------------------------- 読み手
def _git(root: pathlib.Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), "-c", "core.quotepath=false", *args], capture_output=True, text=True, encoding="utf-8").stdout


def files_of(root: pathlib.Path) -> list[str]:
    """Git が見るファイル（まだ足していない物も。無視する物は除く）。"""
    got = _git(root, "ls-files", "-co", "--exclude-standard", "-z").split("\0")
    return sorted({p for p in got if p and (root / p).is_file() and not (root / p).is_symlink()})


def misplaced(root: pathlib.Path, part: str, entry: str) -> str | None:
    """部品 part の読み手 entry を走らせない訳。よければ None。置き場の外は、人の承認の照らしが見ない所なので、実体の場所で確かめる。"""
    home, top = f"{D.ENTRY}/{part}/", os.path.realpath(root)
    real = os.path.realpath(os.path.join(top, entry))
    if entry.startswith(home) and real == os.path.join(top, entry) and os.path.isfile(real):
        return None
    return f"読み手（{entry}）を走らせない。部品 {part} の entry.programs は、{home} の下の、リンクでないファイルにする（人の承認が要る場所）"


def _call(root: pathlib.Path, part: dict | None, name: str, order: dict) -> tuple[dict, dict]:
    """(ファイル → 答え, ファイル → 数えられない訳)。頼む中身は、JSON のファイルの場所を 1 つ目の引数で渡す。
    part（作り方の定義の部品）が持つ読み手は launch が起こす。人がいない間の承認の照らしも、渡す環境変数も、そこで決まる。"""
    utf8 = {"PYTHONIOENCODING": "utf-8"}
    with tempfile.TemporaryDirectory() as t:
        ask = pathlib.Path(t) / "order.json"
        ask.write_text(json.dumps(order, ensure_ascii=False), encoding="utf-8")
        if part:
            got = launch.run(root, part, "programs", [ask], seconds=READER_SECONDS, values=utf8, split=True)
            said, why = got.out, None if got.ok else f"{got.why}\n{got.err.strip()[-400:]}".strip()
        else:
            try:
                r = subprocess.run([sys.executable, str(READER), str(ask)], stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", cwd=root, timeout=READER_SECONDS,
                                   env={**os.environ, **utf8})
                said, why = r.stdout, f"終わりの値 {r.returncode} で止まった: {r.stderr.strip()[-400:]}" if r.returncode else None
            except subprocess.TimeoutExpired:
                said, why = "", f"{READER_SECONDS} 秒で終わらない"
    if why:
        raise CannotMeasure(f"{name}: {why}")
    try:
        answer = json.loads(said)
        files, unread = answer["files"], answer.get("unread") or {}
        if not isinstance(files, dict) or not isinstance(unread, dict) or set(answer) - {"files", "unread"}:
            raise ValueError("files と unread の組でない")
    except (ValueError, KeyError, TypeError) as e:
        raise CannotMeasure(f"{name} の答えが読めない（{e}）") from None
    return files, unread


def lines_in(path: pathlib.Path) -> int:
    """全部の行。改行（LF・CRLF・CR）だけで数える。"""
    raw = path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return raw.count(b"\n") + bool(raw and not raw.endswith(b"\n"))


def _wrong(path: str, row, order: dict, known: set[str], tables: set[str], root: pathlib.Path) -> str | None:
    """読み手の答え 1 件の誤り。"""
    if path not in order["files"]:
        return "渡していないファイルの答え"
    if not isinstance(row, dict):
        return "欄の組でない"
    if more := [k for k in row if k not in ANSWER]:
        return f"知らない欄 {'・'.join(more)}"
    for k, (kind, _) in ANSWER.items():
        value = row.get(k)
        if k in ("blank", "comment", "code"):
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                return f"{k} が 0 以上の整数でない"
        elif value is not None and not isinstance(value, kind):
            return f"{k} の型が違う"
    total = lines_in(root / path)
    if row["blank"] + row["comment"] + row["code"] != total:
        return f"行の合計が合わない（空行 {row['blank']}・コメント {row['comment']}・実コード {row['code']}。ファイルは {total} 行）"
    if lost := [x for x in row.get("uses") or [] if x not in known]:
        return f"uses の {lost[0]} が一覧に無い"
    if lost := [x for k in ("reads", "writes") for x in row.get(k) or [] if x not in tables]:
        return f"テーブル {lost[0]} が無い"
    if [x for x in row.get("unknown_tests") or [] if not isinstance(x, int) or isinstance(x, bool)]:
        return "unknown_tests は行の番号の並び"
    if [t for t in row.get("tests") or [] if not isinstance(t, dict) or len(t) != 1 or set(t) - {"name", "scenario"}]:
        return "tests は {name: 名前} か {scenario: 題} の並び"
    return None


def read_all(root: pathlib.Path, files: list[str], known: list[str], design: Design, features: dict[str, list[str]], tests: list[str]) -> tuple[dict[str, dict], dict[str, str]]:
    """(ファイル → 読み手の答え, ファイル → 数えられない訳)。部品が読み手を持てばそれ、無ければ同梱の読み手に渡す。"""
    try:
        d = D.load(root)
    except D.DefinitionError as e:
        raise CannotMeasure(str(e)) from None
    parts: dict[tuple[str, str], list[str]] = collections.defaultdict(list)
    datas = {c.id: c.data for c in d.components}
    for p in files:
        owner, _ = d.owner(p)
        entry = (owner.data.get("entry") or {}).get("programs") if owner else None
        parts[(owner.id, str(entry)) if entry else ("", "")].append(p)
    if why := [w for part, entry in sorted(parts) if entry and (w := misplaced(root, part, entry))]:
        raise CannotMeasure(*why)
    out, unread, tables = {}, {}, set(design.tables)
    for (part, entry), mine in sorted(parts.items()):
        order = {"files": mine, "known": known, "tables": design.tables, "scenarios": sorted({t for ts in features.values() for t in ts}), "features": features,
                 "test_files": [p for p in mine if p in set(tests)]}
        name = entry or f"同じ組の読み手 {READER.name}"
        got, left = _call(root, datas.get(part) if entry else None, name, order)
        unread.update({p: str(left.get(p) or "この種類の読み手が無い。作り方の定義の entry.programs に読み手を足す") for p in mine if p not in got})
        if why := [f"{name} の答えの誤り: {p}: {w}" for p, row in got.items() if (w := _wrong(p, row, order, set(known), tables, root))]:
            raise CannotMeasure(*why)
        out.update({p: {**{k: kind() if kind is not str else None for k, (kind, _) in ANSWER.items()}, **{k: v for k, v in row.items() if v is not None}} for p, row in got.items()})
    return out, unread


# ---------------------------------------------------------------- 測る
def _fits(a: str, b: str) -> bool:
    """宛先 a が経路 b に当たるか。* は 1 つの区切りの中の何にでも当たる。"""
    x, y = a.split("/"), b.split("/")
    return len(x) <= len(y) and all(p == q or "*" in p or "*" in q for p, q in zip(x, y))


def _calls(answers: dict[str, dict], files: list[str]) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """(ファイル → 呼ぶ API を定義したファイル, ファイル → 経路の見つからない宛先)。"""
    routes = collections.defaultdict(set)
    for p in files:
        for r in answers.get(p, {}).get("routes", []):
            routes[r].add(p)
    calls, lost = {}, {}
    for p in files:
        to = set()
        for u in answers.get(p, {}).get("requests", []):
            whole = [r for r in routes if len(r.split("/")) == len(u.split("/")) and _fits(u, r)]
            found = {x for r in whole or [r for r in routes if _fits(u, r)] for x in routes[r]}      # 後ろに続きが付く宛先は、前の一致でよい
            to |= found
            if not found:
                lost.setdefault(p, []).append(u)
        calls[p] = sorted(to - {p})
    return calls, lost


def circles(graph: dict[str, set[str]]) -> list[list[str]]:
    """互いにたどり着ける組（2 つ以上）。"""
    index, low, stack, on, out = {}, {}, [], set(), []
    for start in sorted(graph):
        if start in index:
            continue
        work = [(start, iter(sorted(graph[start])))]
        index[start] = low[start] = len(index)
        stack.append(start)
        on.add(start)
        while work:
            v, rest = work[-1]
            for w in rest:
                if w not in index:
                    index[w] = low[w] = len(index)
                    stack.append(w)
                    on.add(w)
                    work.append((w, iter(sorted(graph.get(w, ())))))
                    break
                if w in on:
                    low[v] = min(low[v], index[w])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == index[v]:
                    group = []
                    while not group or group[-1] != v:
                        group.append(stack.pop())
                        on.discard(group[-1])
                    if len(group) > 1:
                        out.append(sorted(group))
    return sorted(out)


def tagged(text: str) -> dict[str, list[str]]:
    """シナリオの題 → 機能の番号。シナリオに付けた番号が先で、無ければ機能（Feature）に付けた番号。"""
    out, feature, now = {}, [], []
    for line in (x.strip() for x in text.splitlines()):
        if line.startswith("@"):
            now += re.findall(rf"@({id_shapes.of('FN')})(?!\d)", line)
        elif re.match(r"(?:機能|Feature)\s*[:：]", line):
            feature, now = now, []
        elif names := loop_check.scenarios_in(line):
            out[names[0]], now = now or feature, []
        elif line and not line.startswith("#"):
            now = []
    return out


class _Tests:
    """試験 1 本の業務機能: 場所が先（first）→ 番号（UT → 機能 → モジュール → 業務機能）か、シナリオのタグの機能 → 場所。"""

    def __init__(self, root: pathlib.Path, plan: Plan, design: Design, rows: list[dict]):
        self.plan, self.design = plan, design
        home = collections.defaultdict(collections.Counter)
        for r in rows:
            if r["md"]:
                home[r["md"]][r["area"]] += 1
        order = [a["id"] for a in plan.areas]
        self.area_of = {md: min(n, key=lambda a: (-n[a], order.index(a))) for md, n in home.items()}
        self.units, self.tags, self.features = {}, {}, {}
        for p in sorted((root / "specs/unit").rglob("*.yaml")):
            for i in _yaml(p).get("items") or []:
                if isinstance(i, dict) and i.get("fn") and (m := re.search(r"\d+", str(i.get("id")))):
                    self.units[int(m[0])] = i["fn"][0] if isinstance(i["fn"], list) else i["fn"]
        for p in sorted((root / "specs/features").rglob("*.feature")):
            got = tagged(p.read_text(encoding="utf-8"))
            self.features[p.relative_to(root).as_posix()] = list(got)
            self.tags.update(got)

    def area(self, fn: str | None) -> str | None:
        return self.area_of.get((self.design.functions.get(fn) or {}).get("module"))

    def sort(self, path: str, tests: list[dict]) -> tuple[collections.Counter, list[str]]:
        """((業務機能, 種類, 機能) → 本数, 業務機能の決まらない試験)。"""
        out, lost = collections.Counter(), []
        kind, place = self.plan.first("tests.kinds", path), self.plan.first("tests.areas", path) or self.plan.first("files", path) or {}
        for t in tests:
            if "scenario" in t:
                fns, name = self.tags.get(t["scenario"], []), t["scenario"]
            else:
                m, name = re.search(id_shapes.UT_IN_CODE, t["name"]), t["name"]
                fns = [self.units[int(m[1])]] if m and int(m[1]) in self.units else []
            fn = next((f for f in fns if self.area(f)), None)
            by_place = place.get("first") and "scenario" not in t                   # シナリオはタグが先
            area = place["area"] if by_place else self.area(fn) or place.get("area")
            what = "シナリオ" if "scenario" in t else (kind or {}).get("kind")
            if not area or not what:
                lost.append(f"{path}: {name}")
                continue
            out[area, what, fn if fn and self.area(fn) == area else ""] += 1
        return out, lost


def language(root: pathlib.Path, path: str) -> bool:
    """言語の分かるファイルか。拡張子の無い物は、名前か、先頭の #! で見分ける。"""
    name = path.rsplit("/", 1)[-1]
    if "." in name.lstrip("."):
        return name.rsplit(".", 1)[-1].lower() in LANGUAGES
    if name in NAMED_SOURCES:
        return True
    try:
        with open(root / path, "rb") as f:
            return f.read(2) == b"#!"
    except OSError:
        return False


def named_test(root: pathlib.Path, path: str) -> bool:
    return D.hit(TEST_NAMES, path) and language(root, path)


def plain(path: str) -> bool:
    """文書・画像・データ・設定と分かるファイルか。"""
    name = path.rsplit("/", 1)[-1]
    return name.startswith(".") or name in PLAIN_NAMES or name.rsplit(".", 1)[-1].lower() in PLAIN


def _as_test(root: pathlib.Path, path: str, kind: str) -> str | None:
    """試験とみなす訳。試験でなければ None。"""
    if path.startswith(D.TESTS):
        return AT_TESTS
    if kind in ("test", "internal"):
        return DEFINED
    return BY_NAME if kind not in NOT_WRITTEN and not path.startswith(MADE) and named_test(root, path) else None


@dataclasses.dataclass
class Sorted:
    """ファイルの分け。sources は 5 つの分け → {ファイル: 理由}（実コードと数えられない物は、行を数えてから入る）。"""
    sources: dict[str, dict[str, str]]
    listed: list[str]                                                  # 一覧に載せるファイル
    tests: list[str]                                                   # 試験のファイル
    unfamiliar: list[str]                                              # roots の外の、種類の分からないファイル（知らせるだけ）


def _sort(root: pathlib.Path, plan: Plan, owner: D.Definition, every: list[str], given: set[str], told: list[str] | None = None) -> Sorted:
    """全部のファイルを分ける。どれにも入らないソースがあれば、名前を出して止める（told を渡せば、止めずにそこへ足す）。

    試験は、tests/ の下・作り方の定義が言う置き場所・名前の形の 3 つだけで決める。分け方（tests.kinds）では決めない。実コードが試験に紛れて減るため。
    """
    out: dict[str, dict[str, str]] = {k: {} for k in SOURCES}
    listed, lost, odd = [], [], []
    off = {g["glob"]: g["reason"] for c in owner.components for g in (c.data.get("files") or {}).get("other") or [] if isinstance(g, dict) and g.get("reason")}
    off |= {o["glob"]: o.get("reason") or "作り方の定義で外した物" for o in owner.data.get("outside") or []}
    for p in every:
        inside = any(p == r or p.startswith(r.rstrip("/") + "/") for r in plan.data["roots"])
        kind = owner.place(p).kind
        known = inside or language(root, p) or kind in ("source", "test", "internal")
        skip = plan.first("skip", p)
        around = kind != "source" and (D.hit(D.HARNESS_FILES, p) or owner.owner(p)[1] and not p.startswith(("db/", "docker/", D.TESTS)))
        if not known:
            if not (skip or p in given or around or plain(p) or kind or any(D.hit([g], p) for g in off)):
                odd.append(p)
        elif skip:
            out["外すと決めた物"][p] = skip["reason"]
        elif p.startswith("tests/tools/") or p in given and not inside:
            out["外すと決めた物"][p] = GIVEN
        elif p not in given and (why := _as_test(root, p, kind)):
            out["試験"][p] = why
        elif inside:
            listed.append(p)
        elif kind == "generated" or p.startswith(MADE):
            out["自動で作った物"][p] = "道具が作る"
        elif kind in ("depends", "control"):
            out["外すと決めた物"][p] = FETCHED if kind == "depends" else RUNS_TESTS
        elif why := next((w for g, w in off.items() if D.hit([g], p)), None):
            out["外すと決めた物"][p] = why
        elif around:
            out["外すと決めた物"][p] = AROUND
        else:
            lost.append(p)
    why = [f"{p}: どこにも数えていないソース（{MAP} の roots に入れて分け方を書くか、skip に理由を書いて外す）" for p in lost]
    if why and told is None:
        raise CannotMeasure(*why, code=2)
    (told if told is not None else []).extend(why)
    return Sorted(out, listed, list(out["試験"]), odd)


def measure(root: pathlib.Path, lost: list[str] | None = None) -> dict:
    """プログラム一覧の元の値。測れなければ CannotMeasure。lost を渡すと、どこにも数えていないソースの知らせをそこに足し、残りだけを測る（ずれを一緒に見るため。数には使わない）。"""
    root = pathlib.Path(root).resolve()
    plan, design = plan_of(root), Design(root)
    every = files_of(root)
    given = set(_yaml(root / SYNC).get("files") or {})                     # 配った物は、案件が書いた本数にも試験にも入れない
    try:
        owner = D.load(root)
    except D.DefinitionError as e:
        raise CannotMeasure(str(e)) from None
    split = _sort(root, plan, owner, every, given, lost)
    sources, listed, at_tests = split.sources, split.listed, split.tests
    why = []
    rows = []
    layered = sorted({g.split("*")[0].split("{")[0] for m in plan.data["modules"] for g in globs_of(m)})
    for p in listed:
        area, kind, module = plan.first("files", p), plan.first("kinds", p), plan.first("modules", p)
        made = owner.place(p).kind == "generated" or p.startswith(MADE)
        fetched = owner.place(p).kind == "depends"
        counted = bool(kind and kind["count"] and not made and not fetched and p not in given)
        need = counted and any(p.startswith(x) for x in {x.split("/")[0] + "/" for x in layered})
        for name, got in (("files", area), ("kinds", kind), ("modules", module or not need)):
            if not got:
                why.append(f"{p}: 分け方（{MAP}）の {name} のどの行にも当たらない")
        if area and kind:
            key = (module or {}).get("key") if counted else None
            info = next((m for m in plan.modules if m["key"] == key), {}) if key else {}
            rows.append({"path": p, "area": area["area"], "kind": kind["kind"], "counted": counted, "module": key, "md": info.get("md"), "layer": info.get("layer")})
            if not counted:
                sources["自動で作った物" if made else "外すと決めた物"][p] = "道具が作る" if made else GIVEN if p in given else FETCHED if fetched else f"規模に数えない種類（{kind['kind']}）"
    if why:
        raise CannotMeasure(*why)
    tests = _Tests(root, plan, design, rows)
    answers, unread = read_all(root, [r["path"] for r in rows] + at_tests, [*listed, *at_tests], design, tests.features, at_tests)
    calls, lost = _calls(answers, listed)
    here = set(listed)
    tables = set(design.tables)
    for r in rows:
        a = answers.get(r["path"])
        r["lines"], r["code"], r["why"] = lines_in(root / r["path"]), a["code"] if a else None, unread.get(r["path"])
        a = a or {k: [] for k in ANSWER}
        if r["counted"]:
            sources["実コード" if r["why"] is None else "数えられない"][r["path"]] = r["why"] or ""
        r["head"], r["desc"], r["ids"] = bool(a["head"]) or bool(a["no_head"]), first_sentence(a["head"]), id_shapes.opened(" ".join(a["head"]), NAMED)
        r["uses"], r["calls"] = [x for x in a["uses"] if x in here], calls[r["path"]]
        r["reads"], r["writes"], r["any_table"], r["part"] = a["reads"], a["writes"], bool(a["any_table"]), a["part"] or None
        r["unresolved"] = [*a["unresolved"], *lost.get(r["path"], [])]
        r["route"] = bool(a["routes"])
        stem = pathlib.PurePosixPath(r["path"]).stem
        if not r["counted"] and stem in tables and not r["writes"]:
            r["writes"] = [stem]                                          # テーブルの名前を付けたデータ
        fig = next((f for f in plan.figures if f["area"] == r["area"] and D.hit(globs_of(f), r["path"])), None)
        r["figure"] = fig["id"] if fig and r["counted"] else None
    used = collections.Counter(t for r in rows for t in set(r["uses"]))
    for r in rows:
        r["used_by"] = used[r["path"]]
    sorted_tests, undecided, unread_tests, unknown_tests = {}, [], [], {}
    for p in sorted(at_tests):
        a = answers.get(p) or {}
        if lines := a.get("unknown_tests"):
            unknown_tests[p] = lines
        if p in unread and language(root, p):
            unread_tests.append((p, unread[p]))
        elif a.get("code") and not a["tests"] and not lines and named_test(root, p):
            unread_tests.append((p, "試験の名前なのに、試験が 1 本も読めない"))
        got, left = tests.sort(p, a.get("tests") or [])
        undecided += left
        if got:
            sorted_tests[p] = got
    if undecided:
        raise CannotMeasure(*(f"{x}: 業務機能か種類が決まらない試験（{MAP} の tests に場所を足す）" for x in undecided))
    have = {m["md"] for m in plan.modules if m["md"] and any(r["module"] == m["key"] for r in rows)}
    return {"commit": _git(root, "log", "-1", "--format=%h").strip(), "date": _git(root, "log", "-1", "--format=%cs").strip(), "plan": plan, "design": design,
            "areas": plan.areas, "modules": [m for m in plan.modules if any(r["module"] == m["key"] for r in rows)], "rows": rows, "sources": {k: dict(sorted(v.items())) for k, v in sources.items()}, "unknown_tests": unknown_tests, "unfamiliar": split.unfamiliar, "stale": stale(plan, every), "unread_tests": unread_tests, "tests": sorted_tests,
            "missing_modules": [k for k in design.modules if k not in have], **relations(rows, plan, design)}


def stale(plan: Plan, every: list[str]) -> list[str]:
    """分け方の行のうち、当たるファイルが 1 つも無い物（消した・動かしたフォルダの行）。"""
    tests = plan.data.get("tests") or {}
    return [f"{key}[{i}]: {'・'.join(globs_of(r))} に当たるファイルが無い" for key in ("skip", "files", "modules", "kinds", "figures", "tests.kinds", "tests.areas")
            for i, r in enumerate((tests.get(key[6:]) if key.startswith("tests.") else plan.data.get(key)) or []) if not any(D.hit(globs_of(r), p) for p in every)]


def sources_without_plan(root: pathlib.Path) -> list[str]:
    """分け方の無い案件にある、数える相手になるソース。"""
    try:
        d = D.load(root)
    except D.DefinitionError as e:
        raise CannotMeasure(str(e)) from None
    given = set(_yaml(root / SYNC).get("files") or {})
    return [p for p in files_of(root) if p not in given and d.place(p).kind == "source"]


def relations(rows: list[dict], plan: Plan, design: Design) -> dict:
    """モジュールの組ごとの読み込みと API の呼び出し、循環。"""
    by = {r["path"]: r for r in rows}
    order, info = {m["key"]: i for i, m in enumerate(plan.modules)}, {m["key"]: m for m in plan.modules}
    found: dict[str, dict] = {"uses": collections.defaultdict(list), "calls": collections.defaultdict(list)}
    for r in rows:
        for kind, pairs in found.items():
            for t in r[kind]:
                a, b = r["module"], by[t]["module"]
                if a and b and a != b:
                    pairs[a, b].append((r["path"], t))
    graph = collections.defaultdict(set)
    for a, b in found["uses"]:
        graph[a].add(b)
        graph.setdefault(b, set())
    cycles = circles(graph)
    files = {r["path"]: {t for t in r["uses"]} for r in rows}
    edges = []
    for (a, b), sites in sorted(found["uses"].items(), key=lambda x: (order[x[0][0]], order[x[0][1]])):
        x, y = info[a], info[b]
        both = x["md"] and y["md"] and x["md"] != y["md"] and x["md"] in design.modules
        edges.append({"a": a, "b": b, "n": len(sites), "sites": sorted(set(sites)), "back": order[a] > order[b],
                      "cycle": any(a in g and b in g for g in cycles), "up": plan.layers.index(x["layer"]) > plan.layers.index(y["layer"]),
                      "designed": y["md"] in (design.modules[x["md"]].get("depends_on") or []) if both else None})
    calls = [{"a": a, "b": b, "n": len(s)} for (a, b), s in sorted(found["calls"].items(), key=lambda x: (order[x[0][0]], order[x[0][1]]))]
    return {"edges": edges, "calls": calls, "cycles": cycles, "file_cycles": circles(files)}


def tests_by_area(m: dict) -> dict[str, collections.Counter]:
    """業務機能 → 種類 → 本数。"""
    out = {a["id"]: collections.Counter() for a in m["areas"]}
    for got in m["tests"].values():
        for (area, kind, _), n in got.items():
            out[area][kind] += n
    return out


def tests_by_function(m: dict) -> dict[str, collections.Counter]:
    """業務機能 → 機能の番号（無ければ空）→ 本数。"""
    out = {a["id"]: collections.Counter() for a in m["areas"]}
    for got in m["tests"].values():
        for (area, _, fn), n in got.items():
            out[area][fn] += n
    return out
