"""作り方の定義を読み、ファイルを部品と分類に分ける。守り（hooks）も読むので、標準の部品だけで書く。

  from stacks import definition
  d = definition.load(root)          # 案件の定義。無ければ同梱の定義。古い・壊れているときは DefinitionError（呼ぶ側は止める側に倒す）
  d.place("apps/api/a.x")            # Place(component="api", kind="source", claims=...)

読むのは stack の compile が作る JSON で、原本（YAML）の指紋と照らす。言語の名前はここに書かない（試験が止める）。
パスと glob は、どれもリポジトリの直下からの相対で、区切りは /。欄の意味は汎用版の手引き「作り方の定義」。
"""
from __future__ import annotations

import dataclasses
import functools
import json
import os
import pathlib
import re
import sys
import unicodedata

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from test_lock import digest  # noqa: E402  指紋の取り方（改行の違いを無視する）は、確定の一覧と同じ物を使う

SCHEMA = 1
DEFINITION = "docs/02-design/00-architecture/build-definition.yaml"    # 原本。人が承認する
COMPILED = "docs/02-design/00-architecture/build-definition.json"      # 守りが読む写し
BUNDLED = "build-definition"                                           # 同梱の定義のファイルの名前（tools/stacks/<1 式の名前>/ の下）
DEFAULT = "python-react"                                               # 定義の無い案件が使う同梱の 1 式
COMPILE = "uv run python tools/stacks/stack.py compile"                # 知らせに書く、作り直しの命令
ENTRY = "script/gn"                                                    # 入口と適合の例の置き場所（script/gn/<部品>/）
# 分類 → 書いてよい担当。None は、どの担当も手で書かない（generated は、その行の command の入口だけが作る）
WRITERS = {"source": "implementer", "test": "test-writer", "internal": "implementer", "control": "env-engineer", "depends": "env-engineer",
           "generated": None, "other": "env-engineer"}
CLASSES = tuple(WRITERS)
# 汎用版が中身か置き方を決める場所。部品の根がこの中を名指ししない限り、どの部品の物でもない
HARNESS_PLACES = (".claude", ".devcontainer", ".github", ".harness", "db", "deliverables", "docker", "docs", "poc", ENTRY, "specs", "templates",
                  "tests/e2e", "tests/external", "tests/golden", "tests/steps", "tests/tools", "tools")
# 直下の汎用版のファイルと、文書・Git の設定。部品が名前で指せばその部品の物になる
HARNESS_FILES = ("project.yaml", "pyproject.toml", "uv.lock", ".mcp.json", ".gitignore", ".gitattributes", ".editorconfig", "compose.yaml",
                 "Dockerfile", ".dockerignore", ".env.example", "LICENSE", "*.md")


class DefinitionError(Exception):
    """定義を使えない。同梱の定義に落とさず、呼ぶ側が止める。"""


# ---------------------------------------------------------------- glob
def glob_error(glob: str) -> str | None:
    """書けない書き方の理由。書けるなら None。"""
    body = glob.removeprefix("!")
    if not body:
        return "空の glob"
    if body.startswith("/"):
        return "先頭の / は要らない（いつもリポジトリの直下から読む）"
    if "\\" in body:
        return "フォルダの区切りは / で書く"
    if body.endswith("/"):
        return f"フォルダの下の全部は {body}** と書く"
    inside = False
    for c in body:
        if c == "{" and inside:
            return "{ } を入れ子にできない"
        if c == "/" and inside:
            return "{ } の中に / を書けない"
        if c == "}" and not inside:
            return "{ } が閉じていない"
        inside = c == "{" or inside and c != "}"
    if inside:
        return "{ } が閉じていない"
    parts = body.split("/")
    if "" in parts:
        return "/ が続いている"
    if "." in parts or ".." in parts:
        return "./ と .. は書けない"
    if any("**" in p and p != "**" for p in parts):
        return "** は / と / の間に 1 つだけで書く"
    return None


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)        # 濁点を分けて持つ名前と、まとめて持つ名前を同じ字にする


def _piece(text: str) -> str:
    return "".join({"*": "[^/]*", "?": "[^/]"}.get(c) or re.escape(c) for c in text)


@functools.lru_cache(maxsize=None)
def _regex(glob: str) -> re.Pattern:
    parts, out = nfc(glob).split("/"), ""
    for n, part in enumerate(parts):
        last = n == len(parts) - 1
        if part == "**":
            out += ".*" if last else "" if out.endswith("(?:.*/)?") else "(?:.*/)?"
            continue
        for i, piece in enumerate(re.split(r"\{([^{}]*)\}", part)):
            out += "(?:" + "|".join(map(_piece, piece.split(","))) + ")" if i % 2 else _piece(piece)
        out += "" if last else "/"
    return re.compile(out, re.S)


def hit(globs, path: str) -> bool:
    """path が globs に当たるか。! は除く（書いた順によらない）。* は / をまたがず、** は 0 個以上のフォルダ。大文字と小文字は分ける。"""
    path = nfc(path)
    return any(_regex(g).fullmatch(path) for g in globs if g[0] != "!") and not any(_regex(g[1:]).fullmatch(path) for g in globs if g[0] == "!")


# ---------------------------------------------------------------- 定義
@dataclasses.dataclass(frozen=True)
class Place:
    component: str | None                       # 1 つに決まらなければ None
    kind: str | None                            # 1 つに決まらなければ None（守りは止める側に倒す）
    claims: tuple[tuple[str, str], ...] = ()    # 当たった（部品, 分類）の全部


class Component:
    def __init__(self, data: dict):
        self.data, self.id = data, data["id"]
        self.roots = tuple(data.get("roots") or ())
        self.globs = {k: tuple(g["glob"] if isinstance(g, dict) else g for g in (data.get("files") or {}).get(k) or ()) for k in CLASSES}
        # 根の外にある直下のファイルは、直下を名指しした glob（/ を含まない物）だけが指せる
        self.top = {k: tuple(g for g in v if g[0] == "!" or "/" not in g) for k, v in self.globs.items()}

    def kinds(self, path: str, mine: bool) -> tuple[str, ...]:
        """path が当たる分類。mine は path が自分の根の下か（外なら、直下を名指しした glob だけで見る）。"""
        out = tuple(k for k, globs in (self.globs if mine else self.top).items() if hit(globs, path))
        return tuple(k for k in out if k != "source") or out      # source だけは広く書いてよく、ほかが勝つ


class Definition:
    def __init__(self, data: dict, own: bool = True):
        self.data, self.own = data, own                       # own: 案件の定義（False は同梱の定義）
        self.components = [Component(c) for c in data.get("components") or []]
        self.outside = tuple(o["glob"] for o in data.get("outside") or [])
        # 長い（内側の）場所が勝つ。同じ場所なら、名指しした部品の根が汎用版の場所に勝つ。直下（.）はいちばん後
        places = [("" if r == "." else nfc(r) + "/", c) for c in self.components for r in c.roots] + [(h + "/", None) for h in HARNESS_PLACES]
        self._places = sorted(places, key=lambda p: (-len(p[0]), p[1] is None))

    def owner(self, path: str) -> tuple[Component | None, bool]:
        """(path を根の下に持つ部品, 汎用版の置き場所の中か)。"""
        path = nfc(path)
        for prefix, c in self._places:
            if path.startswith(prefix):
                return c, c is None
        return None, False

    def place(self, path: str) -> Place:
        mine, _ = self.owner(path)
        claims = [(mine.id, k) for k in mine.kinds(path, True)] if mine else []
        if "/" not in path:
            claims += [(c.id, k) for c in self.components if c is not mine for k in c.kinds(path, False)]
        names = {c for c, _ in claims} or ({mine.id} if mine else set())
        return Place(names.pop() if len(names) == 1 else None, claims[0][1] if len(claims) == 1 else None, tuple(claims))


# ---------------------------------------------------------------- 読む
def parse(text: str, name: str) -> dict:
    try:
        data = json.loads(text)
        if not isinstance(data, dict) or not isinstance(data.get("components"), list):
            raise ValueError("形が違う")
    except ValueError as e:
        raise DefinitionError(f"{name} が読めない（{e}）。作り直す: {COMPILE}") from None
    if data.get("schema") != SCHEMA:
        raise DefinitionError(f"{name} の schema が {data.get('schema')}。この道具が読めるのは {SCHEMA}（汎用版の同期が要る）")
    return data


def _json(path: pathlib.Path) -> dict:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise DefinitionError(f"{path.name} が読めない（{e}）") from None
    return parse(text, path.name)


def bundles() -> dict[str, dict]:
    """同梱の部品（名前 → 中身）。"""
    return {c["id"]: c for p in sorted(HERE.glob(f"*/{BUNDLED}.json")) for c in _json(p)["components"]}


def expand(data: dict) -> dict:
    """bundle: と書いた部品に、同梱の部品の中身を入れる。案件の JSON には入れず読むたびに入れるので、汎用版の同期で古くならない。"""
    if not any("bundle" in c for c in data["components"]):
        return data
    have = bundles()
    if lost := [str(c["bundle"]) for c in data["components"] if "bundle" in c and c["bundle"] not in have]:
        raise DefinitionError(f"同梱の部品 {'・'.join(lost)} が無い（ある: {'・'.join(have)}）")
    return {**data, "components": [{**have[c["bundle"]], **c} if "bundle" in c else c for c in data["components"]]}


def bundled(name: str = DEFAULT) -> Definition:
    return Definition(_json(HERE / name / f"{BUNDLED}.json"), own=False)


def has_own(root: pathlib.Path) -> bool:
    """案件が自分の定義を持つか。名前の書き間違いと、写しだけが残った形は、定義が無いと見ずに止める。"""
    source = root / DEFINITION
    if source.is_file():
        return True
    for p in (source, source.with_suffix(".yml"), root / COMPILED):
        if os.path.lexists(p):                                # 先の無いリンクも「ある」と見る
            raise DefinitionError(f"{p.relative_to(root).as_posix()} があるのに、{DEFINITION} をファイルとして読めない（名前かリンクを直すか、残った写しを消す）")
    return False


def load(root: pathlib.Path) -> Definition:
    if not has_own(root):
        return bundled()
    path = root / COMPILED
    if not path.is_file():
        raise DefinitionError(f"{COMPILED} が無い。作る: {COMPILE}")
    data = _json(path)
    if data.get("from") != digest(root / DEFINITION):
        raise DefinitionError(f"{COMPILED} が {DEFINITION} より古い。作り直す: {COMPILE}")
    return Definition(expand(data))
