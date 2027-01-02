"""coding_std — コーディング規約を、1 つの元から作り、ずれと違反を見る。

  uv run python tools/coding_std.py <命令> [--root 案件]
    build                 担当が読む短い決まり・検査の設定（ruff.toml・biome.json）・規約の本（Excel）を作る。案件の決めのファイルが無ければ、書き足す枠を置く
    check [--base <ref>]  作った物と元のずれを見て、<ref> から後に足したファイルと中身を変えたファイルの違反で止める。前からある違反は件数だけを出す
    format [<ファイル>…]   書式を整える。当てるのは実装のファイルだけで、試験・道具が作る物・確定の一覧にある物には触らない
    list                  この案件に当たる決まりを 1 行ずつ出す

決まりの元は templates/standards/coding/（汎用版が持つ。共通と、技術ごと）、案件の足し引きは docs/02-design/00-architecture/coding-standard.yaml。
どの技術の決まりを使うかは、作り方の定義（tools/stacks/）の部品の実装の拡張子と DB で決める。定義の無い案件は、技術スタックに名前のある技術だけにする。
決まりの無い技術は「まだ無い」と出す。検査の道具を走らせる所は tools/coding_check.py、本は tools/coding_book.py。

終了コード: 0 = 止める物は無い / 1 = ずれか、止める違反がある / 2 = 確かめられない（案件の決めの誤り・道具が動かない・比べる元が読めない）。
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import hashlib
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import deliverable_paths as DP  # noqa: E402
import source_yaml as yaml  # noqa: E402
import test_lock  # noqa: E402
from stacks import definition as D  # noqa: E402
from stacks import stack as S  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parents[1]
SOURCE = "templates/standards/coding"
EDITS = "docs/02-design/00-architecture/coding-standard.yaml"
OUT = "docs/02-design/00-architecture/coding"
BOOK = f"{DP.OUT}/{DP.STAGES['B']}/コーディング規約/コーディング規約.xlsx"
MADE = f"{OUT}/made.json"
BUILD = "uv run python tools/coding_std.py build"
COMMON = "共通"
LEVELS = ("必須", "推奨")
# 決まりの元に無い言語を、名前で言うための表（拡張子 → 名前）
LANGUAGES = {"java": "Java", "kt": "Kotlin", "go": "Go", "cs": "C#", "vb": "VB.NET", "rb": "Ruby", "php": "PHP", "rs": "Rust", "scala": "Scala", "swift": "Swift",
             "c": "C 言語", "cpp": "C++", "cbl": "COBOL", "dart": "Dart", "vue": "Vue", "svelte": "Svelte", "scss": "SCSS", "pls": "PL/SQL"}
EDIT_KEYS = {"values": dict, "drop": list, "change": list, "add": list, "book": dict}
CHANGE_KEYS = {"id", "reason", "title", "level", "why", "see", "basis", "good", "bad"}
ADD_NEED = ("id", "chapter", "name", "title", "level", "why", "see")
ADD_KEYS = {*ADD_NEED, "quality", "basis", "lang", "good", "bad"}
BOOK_KEYS = ("version", "updated", "author", "reviewer", "approver", "history")


class CannotCheck(Exception):
    """確かめられない（終了コード 2）。"""


# ---------------------------------------------------------------- 決まりの元
@dataclasses.dataclass
class Rule:
    id: str
    name: str
    chapter: int
    title: str
    level: str
    quality: str
    why: str
    see: str
    basis: str
    tech: str
    how: str = ""                                   # 道具で見ない決まりの確かめ方。書かなければレビュー
    checks: dict = dataclasses.field(default_factory=dict)      # 道具 → 検査の番号
    human: str = ""                                 # 道具が見ない所。人がレビューで見る。空は、決まりの文の全部を道具が見るときだけ
    tests_only: bool = False                        # 検査の番号を、試験のファイルだけでこの決まりに数える
    lang: str = ""
    good: str = ""
    bad: str = ""

    @property
    def auto(self) -> bool:
        return bool(self.checks)

    @property
    def way(self) -> str:
        """確かめ方の言い方。道具が無ければ「自動」と書かない。"""
        if not self.checks:
            return self.how or "レビュー"
        kind = "自動整形" if all(c == ["format"] for c in self.checks.values()) else "自動検査"
        return kind + ("とレビュー" if self.human else "")

    @property
    def eye(self) -> str:
        """点検表に載せる、人が見る所。道具だけで見る決まりは空。"""
        return self.human if self.checks else self.see

    @property
    def mark(self) -> str:
        """短い決まりに付ける印。"""
        return (("止" if self.level == "必須" else "知") if self.checks else "") + ("見" if self.eye else "")


def human_text(human: str, rest: list[str]) -> str:
    """人が見る所の文。とくに見る所だけを短く書く。道具が見ない形の全部を人が見る事は、本の表の上に 1 回だけ書く（coding_book の ALL）。rest は、道具の例の無い言語。"""
    return "。".join(([human] if human else []) + ([f"{'・'.join(rest)} は道具が見ないので、決まりの全部"] if rest else []))


class Source:
    """汎用版が持つ決まりの元（templates/standards/coding/）。"""

    def __init__(self, root: pathlib.Path):
        self.dir = root / SOURCE
        self.common = self._read("common")
        self.packs = [self._read(name) for name in self.common["techs"]]
        self.chapters, self.values, self.tools = self.common["chapters"], self.common["values"], self.common["tools"]
        self.retired = self.common.get("retired") or []
        self.rules = [{**r, "tech": COMMON} for r in self.common["rules"]] + [{**r, "tech": p["tech"]} for p in self.packs for r in p["rules"]]

    def _read(self, name: str) -> dict:
        return yaml.safe_load((self.dir / f"{name}.yaml").read_text(encoding="utf-8"))

    def examples(self, techs=None):
        """(決まりの番号, 技術, 例と検査)。決まりに書いた例と、技術のファイルが足す例。techs を渡せば、その技術だけ。"""
        use = [p for p in self.packs if techs is None or p["tech"] in techs]
        names = {p["tech"] for p in use}
        for r in self.rules:
            if r.get("lang") and (r["tech"] == COMMON or r["tech"] in names):
                yield r["id"], r["tech"], r
        for p in use:
            for i, e in (p.get("examples") or {}).items():
                yield i, p["tech"], e
            for other, more in (p.get("examples_in") or {}).items():
                if other in names:
                    for i, e in more.items():
                        yield i, other, e

    def fingerprint(self) -> str:
        """決まりの元と、作る道具の指紋。ずれが汎用版の側から来たのか、案件の側から来たのかを分ける。"""
        h = hashlib.sha256()
        for p in [*sorted(self.dir.glob("*.yaml")), *(HERE / f"tools/{n}.py" for n in ("coding_std", "coding_book", "coding_check")), *sorted((HERE / "tools/stacks").glob("*/*.json"))]:
            h.update(p.read_bytes().replace(b"\r\n", b"\n"))
        return h.hexdigest()[:16]


def source(root: pathlib.Path) -> Source:
    return Source(root)


# ---------------------------------------------------------------- 案件の技術
def _has(word: str, text: str) -> bool:
    return bool(re.search(rf"(?<![A-Za-z]){re.escape(word)}(?![A-Za-z+#])", text, re.I))


def _stack_rows(root: pathlib.Path) -> list[dict]:
    path = root / S.TECH
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.is_file() else None
    except (OSError, yaml.YAMLError) as e:
        raise CannotCheck(f"{S.TECH} が読めない: {e}") from None
    return [r for r in ((data or {}).get("items") or []) if isinstance(r, dict)] if isinstance(data, dict) else []


def _ends(globs) -> set[str]:
    """glob の終わりの拡張子。"""
    out = set()
    for g in globs:
        if m := re.search(r"\.(?:\{([^}]*)\}|(\w+))$", g):
            out |= {x.strip() for x in (m[1] or m[2]).split(",")} if g[0] != "!" else set()
    return out


@dataclasses.dataclass
class Tech:
    names: list[str]            # 決まりのある技術
    missing: list[str]          # 決まりがまだ無い技術
    undecided: bool             # 技術がまだ決まっていない
    screens: dict               # 画面の置き場所（shared・internal・external）


def techs(root: pathlib.Path, src: Source, d: D.Definition) -> Tech:
    """案件の部品から、当てる技術を決める。"""
    rows = _stack_rows(root)
    said = "\n".join(f"{r.get('choice', '')} {r.get('version', '')}" for r in rows)
    try:
        files = [(f, d.place(f)) for f in S.listing(root)]
    except S.CannotRun as e:
        raise CannotCheck(str(e)) from None
    used, screens, words, unknown = set(), {}, said, []
    for c in d.components:
        exts = _ends(c.globs["source"]) | {f.rsplit(".", 1)[1].lower() for f, at in files if d.own and at.component == c.id and at.kind == "source" and "." in f.rsplit("/", 1)[-1]}
        if not d.own and not any(_has(n, said) for p in src.packs if exts & set(p["when"].get("ext", [])) for n in p.get("names_in_stack", [])):
            continue                                                    # 同梱の定義の部品でも、案件の技術スタックに名前が無ければ使わない
        known = {x for p in src.packs for x in p["when"].get("ext", [])}
        unknown += [LANGUAGES.get(x, f".{x}") for x in sorted(exts - known - S.PLAIN)]
        used |= exts
        screens.update({k: v for k, v in (c.data.get("screens") or {}).items() if v})
        words += "\n" + " ".join([c.id, str(c.data.get("bundle") or "")]) + "\n" + "\n".join(S._text(root / f) for f, at in files if at.component == c.id and at.kind == "depends" and (root / f).is_file())
        if d.own and (svc := (c.data.get("env") or {}).get("services")):
            words += "\n" + next((S._text(b / svc) for b in (root, HERE) if (b / svc).is_file()), "").replace("image: postgres", "image: postgresql")
    names = []
    for p in src.packs:
        when = p["when"]
        if ("ext" not in when or used & set(when["ext"])) and ("word" not in when or _has(when["word"], words)):
            names.append(p["tech"])
    lines = [str(r.get("choice", "")) for r in rows if "言語" in str(r.get("layer", ""))]
    if not d.own:
        unknown += [n for n in LANGUAGES.values() for t in lines if _has(n.removesuffix(" 言語"), t)]
        unknown += [t for t in lines if not any(_has(n.removesuffix(" 言語"), t) for n in (*LANGUAGES.values(), *(x for p in src.packs for x in p.get("names_in_stack", []))))]
    return Tech(names, list(dict.fromkeys(unknown)), not d.own and not rows, screens)


# ---------------------------------------------------------------- 案件の決め
@dataclasses.dataclass
class Standard:
    """この案件の規約。problems があれば、何も作らない。"""
    src: Source
    rules: list[Rule]
    techs: list[str]
    missing: list[str]
    undecided: bool
    screens: dict
    values: dict
    book: dict
    definition: D.Definition
    notes: list[str]
    problems: list[str]

    def rule_of(self, tool: str, code: str, test: bool) -> Rule | None:
        """検査の番号から決まりを引く。番号の頭だけを書いた決まり（F・DTZ）にも当てる。試験のファイルでは、試験だけの決まりが勝つ。"""
        hits = [(len(c), r.tests_only, r) for r in self.rules for c in r.checks.get(tool, []) if code == c or (tool == "Ruff" and re.fullmatch(re.escape(c) + r"\d+", code))]
        hits = [h for h in hits if test or not h[1]]
        return max(hits, key=lambda h: (h[1], h[0]))[2] if hits else None


def _edits(root: pathlib.Path) -> tuple[dict, list[str]]:
    path = root / EDITS
    if not path.is_file():
        return {}, []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
        return {}, [f"{EDITS} が読めない: {str(e).splitlines()[0]}"]
    if data is None:
        return {}, []
    if not isinstance(data, dict):
        return {}, [f"{EDITS} が読めない: 欄の組でない"]
    bad = [f"{EDITS} の知らない欄: {k}（書けるのは {'・'.join(EDIT_KEYS)}）" for k in data if k not in EDIT_KEYS and k != "meta"]
    bad += [f"{EDITS} の {k} の形が違う" for k, kind in EDIT_KEYS.items() if data.get(k) is not None and not isinstance(data[k], kind)]
    bad += [f"{EDITS} の {k} の {n + 1} 行目が欄の組でない" for k in ("drop", "change", "add") if isinstance(data.get(k), list) for n, x in enumerate(data[k]) if not isinstance(x, dict)]
    return ({} if bad else data), bad


def _check_edits(data: dict, src: Source) -> list[str]:
    bad, known = [], {r["id"] for r in src.rules}
    gone = {r["id"]: r["name"] for r in src.retired}
    for k, v in (data.get("values") or {}).items():
        if k not in src.values:
            bad.append(f"values の知らない名前: {k}（書けるのは {'・'.join(src.values)}）")
        elif not isinstance(v, int) or isinstance(v, bool) or v < 1:
            bad.append(f"values の {k} は 1 以上の整数で書く: {v}")
    touched = [(key, str(x.get("id") or "")) for key in ("drop", "change") for x in data.get(key) or []]
    for i, n in collections.Counter(i for _, i in touched).items():
        if n > 1:
            bad.append(f"{i or '番号の無い行'} が drop と change に合わせて 2 回以上ある")
    for key, i in touched:
        if i not in known and i not in gone:
            bad.append(f"{key} の {i or '（番号が無い）'} は、決まりの元に無い")
    for x in data.get("drop") or []:
        if not str(x.get("reason") or "").strip():
            bad.append(f"{x.get('id')} を外す理由（reason）が無い")
    for x in data.get("change") or []:
        if more := sorted(set(x) - CHANGE_KEYS):
            bad.append(f"{x.get('id')} の change に書けない欄: {'・'.join(more)}（書けるのは {'・'.join(sorted(CHANGE_KEYS))}）")
        if not str(x.get("reason") or "").strip():
            bad.append(f"{x.get('id')} を変える理由（reason）が無い")
        if x.get("level") not in (None, *LEVELS):
            bad.append(f"{x.get('id')} の level は {'か'.join(LEVELS)}")
    nums = {c["num"] for c in src.chapters}
    for i, n in collections.Counter(str(x.get("id") or "") for x in data.get("add") or []).items():
        if n > 1:
            bad.append(f"{i} を 2 回以上足している")
        if not re.fullmatch(r"PJ-\d{3}", i):
            bad.append(f"足す決まりの番号は PJ-001 の形で書く（CS- は、はじめからある決まりの番号）: {i}")
    for x in data.get("add") or []:
        if lack := [k for k in ADD_NEED if not str(x.get(k) or "").strip()]:
            bad.append(f"{x.get('id')} に足りない欄: {'・'.join(lack)}")
        if more := sorted(set(x) - ADD_KEYS):
            bad.append(f"{x.get('id')} の add に書けない欄: {'・'.join(more)}（自動の検査は足せない。レビューで見る）")
        if x.get("level") not in LEVELS:
            bad.append(f"{x.get('id')} の level は {'か'.join(LEVELS)}")
        if x.get("chapter") not in nums:
            bad.append(f"{x.get('id')} の chapter は 1〜{max(nums)}")
    bad += [f"book の知らない欄: {k}" for k in data.get("book") or {} if k not in BOOK_KEYS]
    return bad


def _fill(text, values: dict) -> str:
    return re.sub(r"\{(%s)\}" % "|".join(values), lambda m: str(values[m[1]]), str(text or ""))


def load(root: pathlib.Path, src_root: pathlib.Path | None = None) -> Standard:
    root, src = pathlib.Path(root), Source(pathlib.Path(src_root or HERE))
    try:
        d = D.load(root)
    except D.DefinitionError as e:
        raise CannotCheck(str(e)) from None
    t = techs(root, src, d)
    data, problems = _edits(root)
    problems += _check_edits(data, src) if data else []
    values = {k: v["value"] for k, v in src.values.items()} | ({} if problems else data.get("values") or {})
    examples = collections.defaultdict(list)
    for i, tech, e in src.examples(t.names):
        examples[i].append((tech, e))
    languages = [p["tech"] for p in src.packs if p.get("language") and p["tech"] in t.names] + t.missing
    rules, notes = [], []
    for r in src.rules:
        if r["tech"] != COMMON and r["tech"] not in t.names or any(k not in t.screens for k in r.get("applies", [])):
            continue
        watched: set[str] = set()
        rule = Rule(**{k: r.get(k, "") for k in ("id", "name", "title", "level", "quality", "why", "see", "basis", "tech", "how")}, chapter=int(r["id"][3]))
        for n, (tech, e) in enumerate(examples[r["id"]]):
            if n == 0:
                rule.lang, rule.good, rule.bad, rule.see = e["lang"], e["good"], e["bad"], e.get("see", rule.see)
            rule.human = rule.human or e.get("human", "")
            for c in (e.get("check"), e.get("also")):
                if c and all(k in t.screens for k in e.get("needs", [])):      # 見る場所が分からない検査は動かないので、自動と書かない
                    rule.checks[c["tool"]] = list(dict.fromkeys([*rule.checks.get(c["tool"], []), *c.get("codes", [])]))
                    rule.tests_only = c.get("where") == "tests"
                    watched.add(tech)
        rest = [x for x in languages if x not in watched] if r["tech"] == COMMON and rule.checks else []      # 道具の例の無い言語は、人が見る
        if rule.checks:
            rule.human = human_text(rule.human, rest)
        rule.title = rule.title.replace("{languages}", f"{' と '.join(x for x in languages if x in watched)} の" if watched and not rest else "")
        rules.append(rule)
    here = {r.id for r in rules}
    if not problems:
        for x in data.get("drop") or []:
            if x["id"] not in here:
                notes.append(f"{x['id']} は、この案件の技術に当たる決まりに無い（外す行は効いていない）")
        rules = [r for r in rules if r.id not in {x["id"] for x in data.get("drop") or []}]
        by_id = {r.id: r for r in rules}
        for x in data.get("change") or []:
            if x["id"] in by_id:
                for k in set(x) - {"id", "reason"}:
                    setattr(by_id[x["id"]], k, x[k])
            else:
                notes.append(f"{x['id']} は、この案件の技術に当たる決まりに無い（変える行は効いていない）")
        for x in data.get("add") or []:
            rules.append(Rule(**{k: str(x.get(k) or "") for k in ("id", "name", "title", "level", "why", "see", "lang", "good", "bad")}, chapter=x["chapter"],
                              quality=str(x.get("quality") or "—"), basis=str(x.get("basis") or "案件の決め"), tech="案件"))
    for r in rules:
        for k in ("title", "why", "see", "basis", "good", "bad"):
            setattr(r, k, _fill(getattr(r, k), values))
    rules.sort(key=lambda r: (r.chapter, r.id))
    if t.undecided:
        notes.insert(0, f"技術が決まっていない（作り方の定義も技術スタックも無い）ので、共通の決まりだけを出す。技術を決めてから作り直す: {BUILD}")
    if t.missing:
        notes.insert(0, f"{'・'.join(t.missing)} の決まりはまだ無い。共通の決まりだけでは足りないので、{EDITS} の add に書き足す")
    return Standard(src, rules, t.names, t.missing, t.undecided, t.screens, values, {} if problems else data.get("book") or {}, d, notes, problems)


# ---------------------------------------------------------------- 作る物
def rules_text(s: Standard) -> str:
    """担当が毎回読む文。番号と 1 行だけにし、理由と例は本に置く（長いと、ほかの決まりが読まれなくなる）。"""
    out = ["# コーディング規約の要点", "", f"`{BUILD}` が作る。手で直さない。理由と例は規約の本（`{BOOK}`）にある。", "",
           f"- 当てた技術: {'・'.join(s.techs) or '無し（共通の決まりだけ）'}", "- 「止」は検査が止める。「知」は検査が件数だけを知らせる。「見」は人がレビューで見る",
           "- 「止見」「知見」は、検査が見るのが一部だけの決まり。検査が通っても守れたとは限らない。残りは本の点検表で確かめる",
           f"- 外す・変える・足すのは、案件の決め（`{EDITS}`）だけで行う"]
    if "Python" in s.techs:
        out.append(f"- {FIXTURE_RULE}")
    if s.missing:
        out.append(f"- {'・'.join(s.missing)} の決まりはまだ無い。書き方に迷ったら、決めずに返す")
    if s.undecided:
        out.append("- 技術が決まっていないので、共通の決まりだけを出した")
    for c in s.src.chapters:
        mine = [r for r in s.rules if r.chapter == c["num"]]
        if mine:
            out += ["", f"## {c['num']}. {c['name']}", ""] + [f"- {r.id} {r.mark} {r.title}" for r in mine]
    return "\n".join(out) + "\n"


def codes(s: Standard, tool: str) -> list[str]:
    return list(dict.fromkeys(c for r in s.rules for c in r.checks.get(tool, []) if c != "format"))


def runs(s: Standard, tool: str) -> bool:
    return any(tool in r.checks for r in s.rules)


def pack(s: Standard, tech: str) -> dict:
    return next((p for p in s.src.packs if p["tech"] == tech and tech in s.techs), {})


def ruff_text(s: Standard) -> str:
    q = lambda x: json.dumps(x, ensure_ascii=False)      # noqa: E731  TOML の文字は JSON と同じ書き方でよい
    use = codes(s, "Ruff")
    out = [f"# {BUILD} が作る。手で直さない", f"line-length = {s.values['line_length']}", "exclude = []      # 道具の既定で外れるフォルダ（build など）も見る", "", "[lint]", f"select = {q(use)}", ""]
    if "C901" in use:
        out += ["[lint.mccabe]", f"max-complexity = {s.values['max_branches']}", ""]
    if "TID251" in use:
        for table, rows in (pack(s, "FastAPI").get("ruff") or {}).items():
            out += [f"[lint.{table}]", *(f"{q(k)}.{n} = {q(v)}" for k, more in rows.items() for n, v in more.items()), ""]
    free = [c for c in pack(s, "Python").get("tests_free", []) if any(c.startswith(u) for u in use)]
    if free:
        out += ["[lint.per-file-ignores]", f'"tests/**" = {q(free)}', ""]
    return "\n".join(out).rstrip("\n") + "\n"


def biome_data(s: Standard) -> dict:
    """画面の検査の設定。案件の根に置いたときの相対の場所で書く（検査は写しの根に置いて走らせる）。"""
    use, rules = codes(s, "Biome"), {}
    by_place = {"style/noRestrictedImports", "correctness/noRestrictedElements", "style/noRestrictedGlobals"}      # 業務の画面の場所だけに当てる
    kinds = ("ts", "tsx", "mts", "cts", "js", "jsx", "mjs", "cjs")
    for c in use:
        if c not in by_place:
            g, n = c.split("/")
            rules.setdefault(g, {})[n] = "error"
    if "useNamingConvention" in rules.get("style", {}):
        free = [{"selector": {"kind": k}, "match": ".*"} for k in ("objectLiteralProperty", "typeProperty")]      # API の項目名は API の定義のまま
        rules["style"]["useNamingConvention"] = {"level": "error", "options": {"strictCase": False, "requireAscii": False, "conventions": free + [
            {"selector": {"kind": "function"}, "formats": ["camelCase", "PascalCase"]},
            {"selector": {"kind": "const", "scope": "global"}, "formats": ["camelCase", "PascalCase", "CONSTANT_CASE"]}]}}
    if "useFilenamingConvention" in rules.get("style", {}):
        rules["style"]["useFilenamingConvention"] = {"level": "error", "options": {"filenameCases": ["camelCase", "PascalCase"]}}
    over = []
    for me, other in (("internal", "external"), ("external", "internal")):
        if me not in s.screens:
            continue
        mine: dict = {}
        if "style/noRestrictedImports" in use and other in s.screens:
            there = s.screens[other].rsplit("/", 1)[-1]
            mine.setdefault("style", {})["noRestrictedImports"] = {"level": "error", "options": {"patterns": [{"group": [f"**/{there}/**"], "message": f"CS-103 {there} を読み込まない"}]}}
        if "style/noRestrictedGlobals" in use:
            mine.setdefault("style", {})["noRestrictedGlobals"] = {"level": "error", "options": {"deniedGlobals": {"fetch": "CS-503 共通の関数を使う"}}}
        if "correctness/noRestrictedElements" in use:
            mine["correctness"] = {"noRestrictedElements": {"level": "error", "options": {"elements": {e: "CS-502 共通部品を使う" for e in ("table", "input", "select", "dialog")}}}}
        over.append({"includes": [f"{s.screens[me]}/**"], "linter": {"rules": mine}})
    if "style/noDefaultExport" in use:
        over.append({"includes": [f"**/*.config.{k}" for k in kinds], "linter": {"rules": {"style": {"noDefaultExport": "off"}}}})      # 道具の設定は、既定の公開で読まれる
    return {"files": {"includes": [f"**/*.{k}" for k in kinds], "maxSize": 50_000_000}, "formatter": {"lineWidth": s.values["line_length"], "indentStyle": "space"},
            "linter": {"rules": {"preset": "none", **rules}}, "assist": {"enabled": False}, "overrides": over}


def texts(s: Standard) -> dict[str, str]:
    """作る文字のファイル（案件からのパス → 中身）。使わない道具の設定は作らない。"""
    out = {f"{OUT}/rules.md": rules_text(s)}
    if runs(s, "Ruff"):
        out[f"{OUT}/ruff.toml"] = ruff_text(s)
    if runs(s, "Biome"):
        out[f"{OUT}/biome.json"] = json.dumps(biome_data(s), ensure_ascii=False, indent=2) + "\n"
    return out


FRAME = """# コーディング規約の、案件の決め（はじめからある決まりとの足し引き）。同期では上書きされない。決まりの番号は規約の本（{book}）で引く。
# 変えたら作り直す: {build}
#
# values: {{line_length: 100}}                       # 値を変える。書けるのは {values}
# drop:                                            # 外す。理由が要る
#   - {{id: CS-509, reason: 画面の枠組みが既定の公開を求める}}
# change:                                          # 文・強さ・例を変える。理由が要る
#   - {{id: CS-104, level: 必須, reason: 分けるのが案件の約束}}
# book: {{version: "0.1", updated: 2030-04-01, author: P-001, reviewer: P-002, approver: P-003}}      # 名前は参画者の番号で書く
{missing}# add:                                             # 足す。番号は PJ-001 から。自動の検査は足せない（レビューで見る）
#   - {{id: PJ-001, chapter: 4, name: 短い名前, title: 決まりの 1 文, level: 必須, why: 理由, see: レビューで見る所, good: 良い例, bad: 悪い例}}
"""


def frame(s: Standard) -> str:
    """案件の決めの枠。決まりの無い技術があれば、書き足すとよい題を並べる。"""
    lack = ""
    if s.missing:
        topics = "・".join(dict.fromkeys(r["name"] for p in s.src.packs for r in p["rules"] if p["tech"] in ("Python", "FastAPI")))
        lack = f"#\n# {'・'.join(s.missing)} の決まりはまだ無い。次の題を決めて、下の add に書き足す（ほかの技術で決めている題）: {topics.replace('Python の', '')}\n"
    return FRAME.format(book=BOOK, build=BUILD, values="・".join(f"{k}（{v['name']}）" for k, v in s.src.values.items()), missing=lack)


def digest(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()[:16]


def inputs(root: pathlib.Path, s: Standard) -> str:
    """規約を決める、案件の側の書き込みの指紋（案件の決め・技術スタック・作り方の定義・案件の名前）。注記や並びの空白の違いは数えない。
    汎用版が新しくなったときに、案件の側も変わったかを分ける。"""
    import coding_book
    rows = [[str(r.get(k) or "") for k in ("layer", "choice", "version")] for r in _stack_rows(root)]
    own = {k: v for k, v in json.loads((root / D.COMPILED).read_text(encoding="utf-8")).items() if k != "from"} if s.definition.own else None      # 同梱の部品を入れる前の形で比べる
    return hashlib.sha256(json.dumps([_edits(root)[0], rows, own, coding_book.project_name(root)], ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:16]


def build(root: pathlib.Path, s: Standard) -> list[str]:
    import coding_book
    if not (root / EDITS).is_file():
        (root / EDITS).parent.mkdir(parents=True, exist_ok=True)
        (root / EDITS).write_text(frame(s), encoding="utf-8")
    new = texts(s)
    for rel, text in new.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    for name in ("ruff.toml", "biome.json"):                # 技術を変えて要らなくなった設定を残さない
        if f"{OUT}/{name}" not in new:
            (root / OUT / name).unlink(missing_ok=True)
    (root / BOOK).parent.mkdir(parents=True, exist_ok=True)
    coding_book.write(s, root, root / BOOK)
    made = {"harness": s.src.fingerprint(), "project": inputs(root, s), "files": {**{r: digest(t.encode()) for r, t in new.items()}, BOOK: coding_book.digest(root / BOOK)}}
    (root / MADE).write_text(json.dumps(made, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return [*new, MADE, BOOK]


def drift(root: pathlib.Path, s: Standard, base: str | None = None) -> tuple[str, list[str]]:
    """作った物と元のずれ。(状態, 止める文)。状態は まだ / 合う / 新しい（汎用版の決まりが新しくなっただけ）/ ずれ。"""
    import coding_book
    have = [r for r in (f"{OUT}/rules.md", f"{OUT}/ruff.toml", f"{OUT}/biome.json", BOOK) if (root / r).is_file()]
    if not (root / MADE).is_file() and base:
        import coding_check
        if coding_check.was_there(root, base, MADE):      # 規約を消すと、検査が全部外れる
            return "ずれ", [f"{MADE} を消している。消すと検査が外れるので、戻すか作り直す: {BUILD}"]
    if not (root / MADE).is_file():
        return ("ずれ", [f"{MADE} が無い。作り直す: {BUILD}"]) if have else ("まだ", [])
    try:
        made = json.loads((root / MADE).read_text(encoding="utf-8"))
        was, harness, project = dict(made["files"]), made["harness"], made["project"]
    except (OSError, ValueError, KeyError, TypeError):
        return "ずれ", [f"{MADE} が読めない。作り直す: {BUILD}"]
    bad = []
    for rel, sha in was.items():
        p = root / rel
        if not p.is_file():
            bad.append(f"{rel} が無い。作り直す: {BUILD}")
        elif (coding_book.digest(p) if rel == BOOK else digest(p.read_bytes())) != sha:
            bad.append(f"{rel} が、作った時と違う。手で直さず {EDITS} を直して、作り直す: {BUILD}")
    now = {**{r: digest(t.encode()) for r, t in texts(s).items()}, BOOK: coding_book.digest_of(coding_book.workbook(s, root))}
    if bad:
        return "ずれ", bad
    if now == was:
        return "合う", []
    if harness != s.src.fingerprint() and project == inputs(root, s):
        return "新しい", []
    return "ずれ", [f"規約の元（{EDITS} か、技術の決め）が変わったのに、作り直していない（{'・'.join(sorted(pathlib.PurePath(r).name for r in {*now, *was} if now.get(r) != was.get(r)))}）。作り直す: {BUILD}"]


# ---------------------------------------------------------------- 命令
FIXTURE_RULE = "テストの下ごしらえ（fixture）は conftest.py に置き、テストのファイルに名前で読み込まない"


def _check(root: pathlib.Path, s: Standard, a) -> int:
    import coding_check
    state, bad = drift(root, s, a.base)
    say = {"まだ": f"規約をまだ作っていない。検査はしていない。作る: {BUILD}", "合う": "作った物と元のずれは無い",
           "新しい": f"汎用版の決まりが新しくなった。作り直すと入る（止めない）: {BUILD}", "ずれ": "作った物と元がずれている"}[state]
    r = coding_check.Judged() if a.only_made or state == "まだ" else coding_check.judge(s, root, a.base)
    code = 1 if bad or r.stop else 2 if r.blind else 0
    if a.json:
        print(json.dumps({"made": state, "drift": bad, "stop": [dataclasses.asdict(f) for f in r.stop], "count": r.count,
                          "held": [dataclasses.asdict(f) for f in r.held], "waived": r.waived, "unseen": r.unseen, "notes": [*s.notes, *r.notes]}, ensure_ascii=False))
        return code
    print(f"コーディング規約: 決まり {len(s.rules)} 件（{'・'.join(s.techs) or '共通だけ'}）。{say}")
    names = {x.id: x.name for x in s.rules}
    for x in bad:
        print(f"  ずれ: {x}")
    for x in [*s.notes, *r.notes]:
        print(f"  知らせ: {x}")
    for x in r.unseen:
        print(f"  見ていない: {x}")
    if r.stop:
        print(f"止める: {len(r.stop)} 件（新しいファイルと、中身を変えたファイル）")
        for f in r.stop[:100]:
            print(f"  {f.path}:{f.line} {f.rule} {names.get(f.rule, '')}（{f.code}）{f.message}")
        if len(r.stop) > 100:
            print(f"  ほか {len(r.stop) - 100} 件")
        if any(f.code == "format" for f in r.stop):
            print("  書式は uv run python tools/coding_std.py format で整う")
        if any(f.code in ("F401", "F811") and pathlib.PurePosixPath(f.path).name.startswith("test_") for f in r.stop):   # 下ごしらえを名前で読み込む書き方
            print(f"  {FIXTURE_RULE}（使わない読み込み F401・名前の上書き F811 になる）")
        if any(f.rule == "CS-401" for f in r.stop):
            print("  型は、引数に「x: int」、戻り値に「-> int」の形で書く。何も返さない関数は「-> None」")
    if r.held:
        print(f"確定した試験の違反（この変更で足したか変えたファイル。直すと確定がやり直しになるので止めない）: {len(r.held)} 件")
        for f in r.held[:20]:
            print(f"  {f.path}:{f.line} {f.rule} {names.get(f.rule, '')}（{f.code}）{f.message}")
    if r.waived:
        print("番号と理由を書いて外した所: " + "・".join(f"{i} {names.get(i, '')} {n}" for i, n in sorted(r.waived.items())))
    if r.count:
        print("件数だけ（前からある所・推奨・確定した試験。止めない）: " + "・".join(" ".join(filter(None, (i, names.get(i), str(n)))) for i, n in sorted(r.count.items())))
    return code


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=HERE)
    ap.add_argument("--source", type=pathlib.Path, default=HERE, help="決まりの元のある場所（試験で使う）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    sub.add_parser("list")
    c = sub.add_parser("check")
    c.add_argument("--base")
    c.add_argument("--json", action="store_true")
    c.add_argument("--only-made", action="store_true", help="作った物と元のずれだけを見る")
    sub.add_parser("format").add_argument("files", nargs="*")
    a = ap.parse_args(argv)
    root = a.root.resolve()
    try:
        s = load(root, a.source)
        if s.problems:
            raise CannotCheck("案件の決めに誤りがある\n" + "\n".join(f"  {p}" for p in s.problems))
        if a.cmd == "check":
            return _check(root, s, a)
        if a.cmd == "format":
            import coding_check
            return coding_check.tidy(s, root, a.files)
        if a.cmd == "list":
            for r in s.rules:
                print(r.id, r.level, r.tech, r.way, r.title, sep="\t")
        else:
            made = build(root, s)
            print(f"コーディング規約: 決まり {len(s.rules)} 件（{'・'.join(s.techs) or '共通だけ'}）。自動で見る {sum(r.auto for r in s.rules)} 件\n" + "\n".join(f"  {m}" for m in made))
        for n in s.notes:
            print(f"  知らせ: {n}")
        return 0
    except CannotCheck as e:
        print(f"coding_std: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    import coding_std      # 検査と本の側が読み込む物と、同じ 1 つの部品で動かす（例外の型が別物にならない）
    sys.exit(coding_std.main())
