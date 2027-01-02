#!/usr/bin/env python3
"""build_scope — 実装のループの範囲を業務機能で決め、作る前に「作る予定の機能の一覧」を出す道具。

  uv run python tools/build_scope.py show 受注 在庫                     # 一覧と、足すか聞く機能と、問いを出す
  uv run python tools/build_scope.py show 受注 --add FN-038 --drop FN-005   # 答えで変えた一覧をもう一度出す
  uv run python tools/build_scope.py record 受注 --run <実行の記録> --by <答えた人> --seen <確かめの番号>
  uv run python tools/build_scope.py todo --run <実行の記録>             # 記録した範囲から、作る物と次にする物を出す
  uv run python tools/build_scope.py done --run <実行の記録> --feature <シナリオのファイル>   # 1 本が終わった印
  uv run python tools/build_scope.py outside --base origin/main          # 範囲の外を変えた所（止めない）

一覧は設計の原本（modules.yaml・functions.yaml・screens.yaml）とシナリオの @FN のタグから作る。手で書かない。
- 業務機能の名前は modules.yaml の layer: domain の label。機能は、その fn と、fn が重なる application の fn を合わせた物
- シナリオのファイルは、付いた @FN の半分以上が範囲の機能の物を採る。機能の受け持ちは、その @FN を一番多く付けたファイル
- 外した機能のタグが付いたシナリオは作らず、「今回は作らないシナリオ」に数えて出す
- 答えは、始める物の全部（作る機能・シナリオの中身・デプロイ先・入口・指示の文・凍結の版）に結び付く。確かめの番号は、その全部の指紋である。
  record と todo は、見せた時と今の番号が同じときだけ通す。続きで聞かないのは、入口のほかが全部同じときだけ。違えば、変わった所を出して聞き直す
- 作る側は、答えた包み（実行の記録の scope）だけを読む。Issue の本文は読み直さない
- 人がいないとき（tools/lead_authority.py の nobody）は、答えを引数で受け取らない。Actions の loop:ok で人が答えた記録（--approved）だけを使う
終了コード: 0 = 出した・書いた / 1 = 範囲が読めない・答えと合わない（理由を標準エラーに出す）/ 3 = 人がいないのに、まだ答えが無い
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import datetime
import functools
import hashlib
import json
import os
import pathlib
import re
import sys
import unicodedata

import deploy_gate
import freeze_scope
import gh_rest
import id_shapes
import lead_authority
import loop_check
import source_yaml as yaml
import test_lock
from stacks import definition

ROOT = pathlib.Path(__file__).resolve().parent.parent
MODULES = "docs/02-design/05-modules/modules.yaml"
FUNCTIONS = "docs/02-design/01-functions/functions.yaml"
SCREENS = "docs/02-design/02-screens/screens.yaml"
PLACES = ("templates/standards/overlap-places.yaml", "docs/00-project/overlap-places.yaml")     # 汎用版の既定と、案件が足す分
MODES, DEPLOYS = ("初回", "改訂", "続き"), ("local", "poc", "aws")
FROM_PJ = ("--until", "--env", "--input")                                # /pj の答え。付いてきても範囲には使わない
APPROVED = ".claude/state/build-scope.json"                              # Actions で人が答えた範囲。workflow が AI の前に置く
NAMES = 30                                                               # 一覧に名前を出すシナリオの数
DONE, HALF, NEW = "作成済み", "途中", "これから作る"
FN = re.compile(id_shapes.of("FN"))
NOT_PERSON = re.compile(r"claude.*|.*\[bot\]|ai|bot|assistant|lead|loop-main|(案件)?リード|担当|統括|オーケストレーター", re.I)     # 答えた人に書けない名前
AGENTS = ".claude/agents"
LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")
BOT = "github-actions[bot]"                                              # 一覧を Issue に書く側。ほかの人のコメントは一覧と数えない


@dataclasses.dataclass(frozen=True)
class Arg:
    form: str       # 手引きの表に書く形
    hint: str       # Skill の引数の欄に書く形
    meaning: str
    example: str


ARGS = (
    Arg("業務機能", "[業務機能 …]", "作る業務の名前。いくつでも並べられる", "受注 在庫"),
    Arg("機能の番号", "[機能の番号 …]", "機能の一覧の番号か名前。1 つだけ作るとき", "FN-001"),
    Arg("feature のファイル", "[feature のファイル]", "シナリオのファイル。画面の共通の動きなど、業務をまたぐ物", "specs/features/sales/order.feature"),
    Arg("Issue 番号", "[Issue 番号]", "Issue に書いた範囲・入口・デプロイ先を使う", "{Issue 番号}"),
    Arg("--mode", f"[--mode {'|'.join(MODES)}]", "入口。書かなければ初回", "--mode 続き"),
    Arg("--deploy", f"[--deploy {'|'.join(DEPLOYS)}]", "どこまで出すか。書かなければ local", "--deploy poc"),
    Arg("--limit", "[--limit 分]", "実行時間の上限（分）。書かなければ 180", "--limit 90"),
)


class ScopeError(Exception):
    pass


def hint() -> str:
    return " ".join(a.hint for a in ARGS)


def clean(text, n: int = 40) -> str:
    """ほかの人が書いた字を、字としてだけ出す。制御文字・改行・飾り・呼び出しの記号・リンクを落とし、長さを切る。"""
    t = re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u2028-\u202e\u2066-\u2069`<>\[\]|*@$#\\]", "", str(text or "")).replace("://", " ").strip()
    return t if len(t) <= n else t[:n - 1] + "…"


def plain(text) -> str:
    """名前を比べる形。全角の英数・いろいろな横棒・空白の違いをそろえる。"""
    return re.sub(r"\s+", "", re.sub(r"(?<=[A-Za-z])[‐‑‒–—―−ー](?=\d)", "-", unicodedata.normalize("NFKC", str(text))))


def digest(data, n: int = 16) -> str:
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:n]


def tidy(text) -> str:
    """指示の文を比べる形。改行・行末の空白をそろえ、画面に出ない物（注記・幅の無い字）を落とす。人が見た物だけを、答えた物とする。"""
    t = re.sub(r"<!--.*?(?:-->|\Z)", "", str(text or "").replace("\r\n", "\n").replace("\r", "\n"), flags=re.S)
    t = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u2028-\u202e\u2066-\u2069\ufeff]", "", t)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in t.split("\n"))).strip()


# ---------------------------------------------------------------- 置き場所の分け方
class Places:
    """path を 作る物（made）・台帳（ledger）・共通の所（shared）・受け持ちのファイル（own）に分ける。"""

    def __init__(self, root: pathlib.Path):
        self.globs = {k: [] for k in ("made", "ledger", "shared")}
        for base, rel in ((ROOT, PLACES[0]), (root, PLACES[1])):
            if (base / rel).is_file():
                doc = yaml.safe_load((base / rel).read_text(encoding="utf-8")) or {}
                for k, v in self.globs.items():
                    v += [str(g) for g in doc.get(k) or []]
        try:
            self.stack = definition.load(root)
        except definition.DefinitionError:
            self.stack = definition.bundled()

    def kind(self, path: str) -> str:
        for k, globs in self.globs.items():
            if definition.hit(globs, path):
                return k
        return "shared" if self.stack.place(path).kind in ("depends", "control") else "own"


# ---------------------------------------------------------------- 設計の原本
@dataclasses.dataclass(frozen=True)
class Row:
    id: str
    name: str
    screens: list[str]
    scenarios: int
    state: str
    why: str = ""
    add: bool = False


@dataclasses.dataclass
class Call:
    units: list[str] = dataclasses.field(default_factory=list)
    fns: list[str] = dataclasses.field(default_factory=list)
    features: list[str] = dataclasses.field(default_factory=list)
    issue: int | None = None
    mode: str | None = None
    deploy: str | None = None
    limit: int | None = None
    request: str = ""                       # Issue の指示の文

    def words(self) -> list[str]:
        return [*self.units, *self.fns, *self.features]


@dataclasses.dataclass
class Plan:
    call: Call
    added: list[str]                        # 答えで足した・外した指定（書いたまま）
    dropped: list[str]
    add_names: list[str]
    drop_names: list[str]
    units: list[str]
    make: list[Row]
    ask: list[Row]
    needs: list[Row]
    features: dict[str, list[str] | None]   # シナリオのファイル → None は全部、並びはその機能の分だけ
    total: int
    seen: str                               # 確かめの番号（parts の指紋。見せた物と、答えた物が同じかを見る）
    parts: dict[str, str]                   # 始める物の全部。名前 → 指紋か値
    mode: str
    deploy: str
    request: str
    unit_ids: list[str]                     # 業務機能の番号（作業の宣言に使う）
    paths: list[str]
    scenarios: dict[str, list[str]]         # シナリオのファイル → 作るシナリオの名前
    left_out: dict[str, list[str]]          # 同じファイルの中で、今回は作らないシナリオ
    cut: list[tuple[str, list[str]]]        # 外した機能のタグが付いているので作らないシナリオ → その機能
    names: dict[str, str]                   # 機能の番号 → 名前（外した物の分）
    missed: list[str]                       # 外すと書かれたが、範囲に無かった物
    frozen: str                             # 凍結した版のタグ（手元に無ければ空）
    unfrozen: list[str]                     # その版と違うシナリオのあるファイル
    changed: dict[str, list[str]]           # そのうち、版に入っているファイルで、中身が違うシナリオの名前
    way_out: list[str]                      # これを外せば始められる、という機能かファイル。無ければ空


def _items(root: pathlib.Path, rel: str) -> list[dict]:
    if not (root / rel).is_file():
        return []                                                        # 表の無い案件でも、シナリオのファイルでは呼べる
    try:
        doc = yaml.safe_load((root / rel).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as e:
        raise ScopeError(f"設計の原本 {rel} が読めない。設計を凍結してから始める") from e
    return [x for x in doc.get("items") or [] if isinstance(x, dict) and x.get("id")]


class Design:
    def __init__(self, root: pathlib.Path):
        self.root = root
        self.modules = _items(root, MODULES)
        self.functions = {str(x["id"]): str(x.get("name") or x["id"]) for x in _items(root, FUNCTIONS)}
        self.function_screens = {str(x["id"]): [str(s) for s in x.get("screens") or []] for x in _items(root, FUNCTIONS)}
        self.screens = {str(x["id"]): str(x.get("name") or x["id"]) for x in _items(root, SCREENS)}
        units = [m for m in self.modules if m.get("layer") == "domain" and str(m.get("label") or "").strip()]
        same = collections.Counter(plain(m["label"]) for m in units)     # 同じ名前が 2 つあれば、番号を添えて分ける
        self.unit_ids: dict[str, str] = {}
        self.labels = {str(m["label"]) + (f"（{m['id']}）" if same[plain(m["label"])] > 1 else ""): self._unit(m) for m in units}
        self.words: dict[str, list[tuple[str, str, str]]] = collections.defaultdict(list)     # 比べる形 → [(種類, 名前, 見せる形)]
        for key, m in zip(self.labels, units):
            self.unit_ids[key] = str(m["id"])
            for word in {plain(m["label"]), plain(m["id"])}:
                self.words[word].append(("units", key, f"業務機能 {m['id']} {m['label']}"))
        for i, name in self.functions.items():
            for word in {plain(i), plain(name)}:
                self.words[word].append(("fns", i, f"機能 {i} {name}"))
        # シナリオのファイル → [(シナリオの名前, 付いた機能)]
        self.scenarios = {
            p.relative_to(root).as_posix(): [(name, {t[1:] for t in tags if FN.fullmatch(t[1:])})
                                             for name, tags in loop_check.scenario_tags(p.read_text(encoding="utf-8"))]
            for p in sorted((root / freeze_scope.FEATURES_DIR).rglob("*.feature"))}
        self.tags = {f: collections.Counter(t for _, ts in rows for t in ts) for f, rows in self.scenarios.items()}

    @staticmethod
    def _fn(m: dict) -> set[str]:
        return {str(x) for x in m.get("fn") or []}

    def _unit(self, m: dict) -> set[str]:
        """業務の機能と、その処理（application）が受け持つ機能。"""
        own = self._fn(m)
        return own.union(*[self._fn(a) for a in self.modules if a.get("layer") == "application" and self._fn(a) & own])

    def names(self) -> str:
        if not self.labels:
            return f"選べる業務機能は無い（{MODULES} に、業務の段〔layer: domain〕と名前〔label〕のある行が無い）。シナリオのファイルで呼ぶ"
        return f"選べる業務機能: {'・'.join(self.labels)}"

    def owner(self, fn: str) -> str | None:
        """その @FN を一番多く付けたシナリオのファイル。同じ数なら、その機能の割合が大きい方。"""
        have = [(c[fn], c[fn] / c.total(), f) for f, c in self.tags.items() if c[fn]]
        return max(have)[2] if have else None

    def owned(self, feature: str) -> set[str]:
        return {fn for fn in self.tags[feature] if self.owner(fn) == feature}

    def find(self, word: str) -> tuple[str, list[str]] | None:
        """(種類, 名前)。業務機能・機能の番号と名前・シナリオのファイルに当てる。2 つに当たる名前は、選ばずに両方を出して止める。"""
        key = plain(word)
        have = self.words.get(key) or self.words.get(key.upper()) or []
        if len(have) > 1:
            raise ScopeError(f"「{clean(word)}」は {len(have)} つに当たる（{'・'.join(h[2] for h in have)}）。どれかを番号で書く")
        if have:
            return have[0][0], [have[0][1]]
        path = word.strip().removeprefix("./").removeprefix(freeze_scope.FEATURES_DIR + "/")
        if not path or path.startswith("/") or ".." in path.split("/"):
            return None
        try:
            return "features", freeze_scope._feature_files(self.root, [path])
        except (ValueError, OSError):                                     # OSError は、長すぎて名前にならない語
            return None

    @functools.cached_property
    def freeze(self) -> tuple[str, set[str] | None]:
        """(最新の凍結の版, その版に入ったシナリオのファイル。None は全部)。"""
        tag = test_lock.latest_spec(self.root) or ""
        body = test_lock.git(self.root, "tag", "-l", "--format=%(contents)", tag).stdout if tag else ""
        line = re.search(r"^features: (.*)$", body, re.M)                # 行の無い版は、部分の凍結より前の形（全部の凍結）
        names = line[1].split() if line else ["all"]
        if names == ["all"]:
            return tag, None
        out: set[str] = set()
        for n in names:
            try:
                out |= set(freeze_scope._feature_files(self.root, [n]))
            except ValueError:
                continue                                                 # 凍結の後に消えたシナリオのファイル
        return tag, out

    @functools.cached_property
    def texts(self) -> dict[str, list[str]]:
        """シナリオのファイル → そのファイルの各シナリオの中身の指紋（scenarios と同じ並び）。"""
        return {f: prints((self.root / f).read_text(encoding="utf-8")) for f in self.scenarios}

    def frozen_rows(self, feature: str) -> list[tuple[str, set[str], str]] | None:
        """凍結した版での (シナリオの名前, 機能, 中身の指紋)。その版に無いか、承認した一覧に入っていなければ None。"""
        tag, listed = self.freeze
        got = test_lock.git(self.root, "show", f"{tag}:{feature}") if tag and (listed is None or feature in listed) else None
        if got is None or got.returncode:
            return None
        rows = loop_check.scenario_tags(got.stdout)
        return [(name, {t[1:] for t in tags if FN.fullmatch(t[1:])}, mark) for (name, tags), mark in zip(rows, prints(got.stdout))]

    @functools.cached_property
    def _bound(self) -> tuple[set[str], set[str], set[tuple[str, str]]]:
        """(確定の一覧のある feature, そのうち main に入った物, 結び付いていないシナリオ〔理由のある物は除く〕)。"""
        locks = {p.stem for p in (self.root / test_lock.LOCKS).glob("*.json")}
        if test_lock.git(self.root, "rev-parse", "-q", "--verify", "origin/main").returncode:
            merged = locks
        else:
            listed = test_lock.git(self.root, "ls-tree", "--name-only", "origin/main", test_lock.LOCKS + "/").stdout.splitlines()
            merged = {pathlib.PurePosixPath(x).stem for x in listed}
        allow = loop_check.allowances(self.root)
        loose = {(f"{freeze_scope.FEATURES_DIR}/{rel}", name) for rel, name in loop_check.unbound(self.root)
                 if not loop_check._allowed(allow, "DL5", target=f"{rel}: {name}")}
        return locks, merged, loose

    def state(self, fn: str) -> str:
        home = self.owner(fn)
        locks, merged, loose = self._bound
        stem = pathlib.PurePosixPath(home).stem if home else ""
        if stem not in locks:
            return NEW
        return HALF if stem not in merged or any((home, name) in loose for name, ts in self.scenarios[home] if fn in ts) else DONE

    def row(self, fn: str, scenarios: int, **more) -> Row:
        return Row(fn, self.functions.get(fn, fn), [self.screens.get(s, s) for s in self.function_screens.get(fn, [])], scenarios, self.state(fn), **more)


def prints(text: str) -> list[str]:
    """シナリオごとの中身の指紋（loop_check.scenario_tags と同じ並び）。背景・ルール・機能の説明は全部のシナリオに効くので、全部に混ぜる。"""
    common, blocks, tags, into = [], [], [], None
    for line in text.splitlines():
        s = line.strip()
        if loop_check.scenarios_in(s):
            blocks.append([*tags, line.rstrip()])
            into, tags = blocks[-1], []
        elif s.startswith("@"):
            tags.append(line.rstrip())
        elif re.match(r"(機能|背景|ルール|Feature|Background|Rule)\s*[:：]", s):
            common += [*tags, line.rstrip()]
            into, tags = common, []
        elif s:
            (common if into is None else into).append(line.rstrip())
    return [digest([common, b]) for b in blocks]


# ---------------------------------------------------------------- 呼び方
def _targets(design: Design, words: list[str], call: Call) -> None:
    def put(hit: tuple[str, list[str]]) -> None:
        have = getattr(call, hit[0])
        have += [x for x in hit[1] if x not in have]

    words, i = [w for word in words for w in re.split(r"[\s、,，]+", word) if w], 0
    while i < len(words):
        for j in range(len(words), i, -1):                                # 空白の入った名前は、続く語をつないで当てる
            hit = design.find(" ".join(words[i:j])) if j > i + 1 else design.find(words[i])
            if hit:
                put(hit)
                break
        else:
            j = i + 1
            for part in [x for x in words[i].split("・") if x] or [words[i]]:
                hit = design.find(part)
                if not hit:
                    raise ScopeError(f"業務機能・機能・シナリオのファイル「{clean(part)}」が無い。{design.names()}")
                put(hit)
        i = j


def parse(root: pathlib.Path, words: list[str], design: Design | None = None) -> Call:
    """/build-loop の引数を読む。今までの呼び方（Issue の番号・シナリオのファイル・--mode・--deploy・--limit）はそのまま。"""
    call, rest, i = Call(), [], 0
    words = [w for w in words if w.strip()]
    while i < len(words):
        word = words[i]
        i += 1
        if word.startswith("--"):
            key, eq, value = word.partition("=")
            if key not in ("--mode", "--deploy", "--limit", *FROM_PJ):
                raise ScopeError(f"知らない引数 {clean(key)}。使える物: {hint()}")
            if not eq:
                value, i = (words[i] if i < len(words) else ""), i + 1
            value = plain(value)
            if key in FROM_PJ:
                continue
            allowed = {"--mode": MODES, "--deploy": DEPLOYS}.get(key)
            if allowed and value not in allowed:
                raise ScopeError(f"{key} は {'・'.join(allowed)} のどれか")
            if key == "--limit":
                if not re.fullmatch(r"[1-9]\d{0,3}分?", value):
                    raise ScopeError("--limit は分を数で書く")
                value = int(value.rstrip("分"))
                i += i < len(words) and words[i] == "分"
            setattr(call, key[2:], value)
        elif re.fullmatch(r"#?\d+", plain(word)):
            call.issue = int(plain(word).lstrip("#"))
        else:
            rest.append(word)
    if rest:
        _targets(design or Design(root), rest, call)
    return call


FIELDS = ("入口", "上限", "デプロイ先", "きっかけ", "業務機能", "足す機能", "外す機能", "feature", "仕様の版", "単体テスト仕様")       # ひな形の欄
LEAD_IN = r"[ \t>]*(?:(?:[-*+]|\d+[.)])[ \t]+)?(?:\[[ xX]\][ \t]+)?[*_`]{0,3}"                                              # 箇条書き・太字の印
NOTE = r"(?:[ \t]*(?:（[^）\n]*）|\([^)\n]*\)))?"                                                                          # 名前の後ろの注記


def _values(body: str, name: str) -> list[str]:
    """Issue の欄「- 名前（注記）: 値」の値。次の行からの箇条書き・字下げも読む。例のままの値と「無し」は落とす。
    欄の名前があるのに、値を読める形になっていなければ、黙って捨てずに止める。"""
    lines, out, i = body.split("\n"), [], 0
    head = re.compile(rf"{LEAD_IN}{re.escape(name)}{NOTE}[*_`]{{0,3}}[ \t]*[:：][*_`]{{0,3}}(.*)$", re.I)
    other = re.compile(rf"(?:[-*+][ \t]+)?[*_`]{{0,3}}[^\s:：][^:：]*[:：]|{LEAD_IN}(?:{'|'.join(FIELDS)}){NOTE}[*_`]{{0,3}}[ \t]*[:：]|#|\|", re.I)
    odd = re.compile(rf"[ \t>]*(?:#{{1,6}}[ \t]+|\|[ \t]*)?{LEAD_IN}{re.escape(name)}{NOTE}[*_`]{{0,3}}[ \t]*(?:$|[|=＝→])"
                     + (rf"|[ \t>]*[-*+][ \t]+[*_`]{{0,3}}{re.escape(name)}[^:：]{{1,12}}[:：]" if name.endswith("機能") else ""), re.I)
    while i < len(lines):
        m, i = head.match(lines[i]), i + 1
        if not m:
            if odd.match(lines[i - 1]):
                raise ScopeError(f"Issue の「{name}」の欄が読めない。「- {name}: 値」の形で、1 行に書く")
            continue
        got = [m[1]]
        while i < len(lines):
            line = lines[i]
            if not line.strip():                                         # 空行の後ろは、値がまだ無いか、字下げのあるときだけ続きと見る
                after = next((x for x in lines[i:] if x.strip()), "")
                if not after or not (after[:1] in " \t" or not "".join(got).strip() and re.match(r"[-*+][ \t]", after)) or other.match(after):
                    break
            elif other.match(line):
                break
            else:
                got.append(re.sub(r"^[ \t>]*(?:(?:[-*+]|\d+[.)])[ \t]+)?(?:\[[ xX]\][ \t]+)?", "", line))
            i += 1
        out += [v for x in got if (v := re.sub(r"[`*]", "", x).strip()) and not re.match(r"例[ 　:：]", v) and v not in ("無し", "なし", "specs/features/main/xxx.feature")]
    return out


def _one(body: str, name: str, allowed: tuple[str, ...]) -> str | None:
    """決まった値から 1 つを選ぶ欄。欄が無いか空なら None。ひな形のまま全部並んでいる時も None。"""
    found = set()
    for v in _values(body, name):
        m = re.match(rf"({'|'.join(allowed)})(?![A-Za-z0-9])(?=$|[ \t　（(、。,/／])", v, re.I)
        if re.fullmatch(r"[ \t]*[/／][ \t]*".join(allowed), v):
            continue
        rest = re.sub(r"（[^）]*）|\([^)]*\)", "", v[m.end():]) if m else ""
        if not m or any(w in rest.lower() for w in allowed):
            raise ScopeError(f"Issue の「{name}」の欄の「{clean(v)}」が読めない。{'・'.join(allowed)} のどれか 1 つを書く")
        found.add(m[1].lower())
    if len(found) > 1:
        raise ScopeError(f"Issue の「{name}」の欄が {len(found)} つあり、値が違う（{'・'.join(sorted(found))}）。1 つにする")
    return next(iter(found), None)


def _request(text: str) -> str:
    """指示の文から、入口の値だけを除いた物。入口は別に比べるので、続きに書き換えただけでは変わらない。"""
    line = rf"^({LEAD_IN}入口{NOTE}[*_`]{{0,3}}[ \t]*[:：])[*_` \t]*(?:(?:{'|'.join(MODES)})[ \t/／`]*)+"
    return tidy(re.sub(line, r"\1", tidy(text), flags=re.M))


def from_issue(root: pathlib.Path, body: str, design: Design | None = None) -> tuple[Call, list[str], list[str]]:
    """(呼び方, 足す機能, 外す機能)。"""
    text, call = tidy(body), Call()
    _targets(design or Design(root), [x for name in ("業務機能", "feature") for x in _values(text, name)], call)
    call.mode, call.deploy, call.request = _one(text, "入口", MODES), _one(text, "デプロイ先", DEPLOYS), text
    return call, *([x.strip() for v in _values(text, name) for x in re.split(r"[、,，]", v) if x.strip()] for name in ("足す機能", "外す機能"))


# ---------------------------------------------------------------- 一覧
def plan(root: pathlib.Path, call: Call, add=(), drop=(), design: Design | None = None, request: str | None = None, advise: bool = True) -> Plan:
    d = design or Design(root)
    if not call.words():
        raise ScopeError(f"範囲が無い。業務機能・機能の番号・シナリオのファイルのどれかを書く。{d.names()}")
    more, less = Call(), Call()
    _targets(d, list(add), more)
    _targets(d, list(drop), less)

    def spread(c: Call) -> set[str]:
        return set(c.fns).union(*[d.labels[u] for u in c.units], *[d.owned(f) for f in c.features])

    out = spread(less)
    units = list(dict.fromkeys([*call.units, *more.units]))
    named = (set(call.fns) | set(more.fns)) - out                         # 名指しした機能は、シナリオがどこにあっても作る
    wide = spread(call) | spread(more)
    wanted = wide - out
    for fn in sorted(named):
        if not d.owner(fn):
            raise ScopeError(f"{fn} {d.functions[fn]} のシナリオが無い。設計でシナリオを書いて凍結してから作る")
    features: dict[str, list[str] | None] = dict.fromkeys([*call.features, *more.features])
    if units or named:
        for f, c in d.tags.items():
            if c and sum(n for fn, n in c.items() if fn in wide) * 2 >= c.total() and any(c[fn] for fn in wide):
                features[f] = None
    for fn in sorted(named):
        home = d.owner(fn)
        if home not in features:
            features[home] = []
        if features[home] is not None:
            features[home].append(fn)
    for f in less.features:
        features.pop(f, None)
    make = {fn for fn in wanted if d.owner(fn) in features and (fn in named or features[d.owner(fn)] is None)}

    def part(f: str, tags: set[str]) -> bool:
        """そのシナリオが、範囲の機能の物か（外した機能は、まだ見ない）。"""
        return features[f] is None or bool(tags & set(features[f]))

    inside = {f: [part(f, tags) and not tags & out for _, tags in d.scenarios[f]] for f in features}
    chosen = {f: [x for x, ok in zip(d.scenarios[f], inside[f]) if ok] for f in sorted(features)}
    by_hand = {*call.features, *more.features}                            # 名指ししたファイルのほかは、範囲の機能のシナリオが残らなければ外れる
    chosen = {f: rows for f, rows in chosen.items() if rows and (f in by_hand or any(tags & wanted for _, tags in rows))}
    cut = [(name, sorted(tags & out)) for f in sorted(features) for name, tags in d.scenarios[f] if part(f, tags) and tags & out]
    left_out = {f: [name for (name, _), ok in zip(d.scenarios[f], inside[f]) if not ok] for f in chosen}
    features = {f: features[f] for f in chosen}
    if not features or not make and (units or named):                     # シナリオのファイルで呼んだときは、機能のタグが無くても作れる
        raise ScopeError(f"作る機能が無い。外しすぎていないかを見る。{d.names()}")
    count = collections.Counter(t for rows in chosen.values() for _, tags in rows for t in tags)
    lost, make = {fn for fn in make if not count[fn]}, {fn for fn in make if count[fn]}
    if not make and (units or named):
        raise ScopeError(f"作る機能が無い。外しすぎていないかを見る。{d.names()}")
    ask, needs = [], []
    for fn in sorted(lost):
        ask.append(d.row(fn, 0, why="シナリオが全部、外した機能と一緒に確かめる物なので、今回は作れない"))
    for fn in sorted(wanted - make - lost):
        home = d.owner(fn)
        unit = next((u for u in units if fn in d.labels[u]), "")
        if home:
            n = d.tags[home][fn]
            ask.append(d.row(fn, n, add=True, why=f"業務は{unit or '範囲の中'}だが、シナリオ（{n} 本）が {pathlib.PurePosixPath(home).stem} の側にある"))
        else:
            ask.append(d.row(fn, 0, why="シナリオが無いので、設計で書いて凍結するまで作れない"))
    for fn in sorted(set(count) - wanted - out):
        if d.state(fn) == DONE:
            needs.append(d.row(fn, count[fn]))
        else:
            ask.append(d.row(fn, count[fn], why=f"まだ無いので、範囲のシナリオ {count[fn]} 本が確かめられない"))
    stems = make | {pathlib.PurePosixPath(f).stem for f in features}     # 単体テスト仕様は機能の番号の名前（specs/unit/…/FN-001.yaml）
    stems |= {str(m["name"]) for m in d.modules if m.get("layer") != "adapter" and m.get("name") and d._fn(m) & make}
    changed, unfrozen = {}, []
    for f in features:
        then = d.frozen_rows(f)
        if then is None:
            unfrozen.append(f)
            continue
        now = collections.Counter((name, mark) for (name, _), mark, ok in zip(d.scenarios[f], d.texts[f], inside[f]) if ok)
        was = collections.Counter((name, mark) for name, tags, mark in then if part(f, tags) and not tags & out)
        if now != was:
            unfrozen.append(f)
            changed[f] = list(dict.fromkeys(name for name, _ in [*(now - was), *(was - now)]))
    mode, deploy, text = call.mode or MODES[0], call.deploy or deploy_gate.default_mode(root), tidy(call.request if request is None else request)
    parts = {"作る機能": digest([sorted(make), sorted(wanted - make)]),
             "シナリオ": digest({f: [[name, sorted(tags), mark] for (name, tags), mark, ok in zip(d.scenarios[f], d.texts[f], inside[f]) if ok] for f in features}),
             "デプロイ先": deploy, "入口": mode, "指示の文": digest(_request(text)) if text else "", "凍結の版": d.freeze[0]}
    shown_units = units or [u for u, fns in d.labels.items() if fns & make]
    inscope = wide | {t for f in features for t in d.tags[f]} | {t for _, fns in cut for t in fns}
    dropped = [(d.functions[x], x in inscope) for x in less.fns] + [(u, bool(d.labels[u] & inscope)) for u in less.units] + [(f, bool(d.owned(f) & inscope)) for f in less.features]
    p = Plan(call=call, added=list(add), dropped=list(drop),
             add_names=[*more.units, *[d.functions[x] for x in more.fns], *more.features], drop_names=[n for n, hit in dropped if hit],
             units=shown_units, make=[d.row(fn, count[fn]) for fn in sorted(make)], ask=ask, needs=needs, features=features,
             total=sum(map(len, chosen.values())), seen=digest(parts, 12), parts=parts, mode=mode, deploy=deploy, request=text,
             unit_ids=[d.unit_ids[u] for u in shown_units], paths=[g for x in sorted(stems) for g in (f"**/{x}/**", f"**/{x}.*")],
             scenarios={f: [n for n, _ in chosen[f]] for f in features}, left_out={f: rows for f, rows in left_out.items() if rows}, cut=cut,
             names={fn: d.functions.get(fn, "") for _, fns in cut for fn in fns},
             missed=[n for n, hit in dropped if not hit], frozen=d.freeze[0], unfrozen=unfrozen, changed=changed, way_out=[])
    return dataclasses.replace(p, way_out=_way_out(root, d, p)) if p.frozen and unfrozen and advise else p


def _way_out(root: pathlib.Path, d: Design, p: Plan) -> list[str]:
    """何を外せば始められるか。機能で外し、足りなければファイルで外す。作り直して確かめた物だけを返す。無ければ空。"""
    def free(drop: list[str]) -> bool:
        try:
            return not blocked(plan(root, p.call, p.added, [*p.dropped, *drop], d, p.request, advise=False))
        except ScopeError:
            return False

    bad = [tags for f in p.unfrozen for name, tags in d.scenarios[f]
           if name in p.scenarios[f] and (f not in p.changed or name in p.changed[f])]
    bad += [tags for f, names in p.changed.items() for name, tags, _ in d.frozen_rows(f) or [] if name in names]
    drop: list[str] = []
    while rest := [tags for tags in bad if tags and not tags & set(drop)]:
        most = collections.Counter(t for tags in rest for t in tags)
        drop.append(max(sorted(most), key=lambda t: (d.owner(t) in p.unfrozen, most[t])))     # そのファイルの機能から、多く効く順に
    return next((x for x in (sorted(drop), [*p.unfrozen]) if x and free(x)), [])


def _table(head: list[str], rows: list[list]) -> list[str]:
    cell = lambda x: str(x).replace("|", "／").replace("\n", " ")  # noqa: E731
    return ["| " + " | ".join(map(cell, r)) + " |" for r in (head, ["---"] * len(head), *rows)]


def listing(p: Plan) -> str:
    """一覧の中身（端末にも Issue にも同じ物を出す）。"""
    out = [f"作る予定の機能: {len(p.make)} 件（シナリオ {p.total} 本）"]
    changed = [f"{k}: {'・'.join(v)}" for k, v in (("足した", p.add_names), ("外した", p.drop_names), ("範囲に無いので、外す物が無い", p.missed)) if v]
    out += [f"（{'／'.join(changed)}）"] if changed else []
    table = _table(["番号", "機能", "使う画面", "シナリオ", "今の状態"],
                   [[r.id, r.name, "、".join(r.screens) or "（画面なし）", r.scenarios, r.state] for r in p.make])
    out += ["", *(table if p.make else ["機能の番号（@FN）が付いていないシナリオなので、ファイルの全部を作る。"])]
    if sum(r.scenarios for r in p.make) > p.total:
        out += ["", "1 本のシナリオが 2 つ以上の機能を確かめることがあるので、列の合計は本数を超える。"]
    if p.ask:
        out += ["", "入っていない機能で、足すか決めてほしいもの", "",
                *_table(["番号", "機能", "なぜ聞くか", "おすすめ"],
                        [[r.id, r.name, r.why, "足す" if r.add else "足さない" + (f"。その {r.scenarios} 本は後に回す" if r.scenarios else "")] for r in p.ask])]
    if p.needs:
        out += ["", f"先に要る機能: {'、'.join(f'{r.name}（{r.state}）' for r in p.needs)}"]
    if p.cut:
        why = "・".join(" ".join(x) for x in sorted({(fn, p.names.get(fn, "")) for _, fns in p.cut for fn in fns}))
        names = [n for n, _ in p.cut]
        out += ["", f"今回は作らないシナリオ: {len(names)} 本（理由: {why.strip()} を外した）: {'、'.join(names[:NAMES])}{f' ほか {len(names) - NAMES} 本' if len(names) > NAMES else ''}"]
    cut = {n for n, _ in p.cut}
    if names := [n for rows in p.left_out.values() for n in rows if n not in cut]:
        out += ["", f"同じファイルの中で、範囲に無い機能のシナリオ: {len(names)} 本（{'、'.join(names[:5])}{' ほか' if len(names) > 5 else ''}）"]
    if blocked(p):
        out += ["", f"**{blocked(p)}**"]
    files = [pathlib.PurePosixPath(f).stem + (f"（{'・'.join(part)} の分だけ）" if part else "") for f, part in p.features.items()]
    return "\n".join([*out, "", f"シナリオのファイル: {'・'.join(files)}（1 本ずつ順に作る）", "", f"入口: {p.mode}／デプロイ先: {p.deploy}／指示の文: "
                      + (f"Issue の本文のとおり（{len(p.request)} 字）" if p.request else "無し"), "", f"確かめの番号: {p.seen}（ここまでの全部と、シナリオの中身に付く番号）"])


def blocked(p: Plan) -> str:
    """凍結の側で始められない理由。無ければ空。"""
    if not p.frozen:
        return "凍結した版のタグ（spec/vN）が手元に無いので、始められない。git fetch --tags で取り寄せる。1 つも無ければ、設計の凍結を待つ"
    if not p.unfrozen:
        return ""
    stem = lambda f: pathlib.PurePosixPath(f).stem  # noqa: E731
    out = []
    if names := [stem(f) for f in p.unfrozen if f not in p.changed]:
        out.append(f"凍結した版（{p.frozen}）に入っていないので、始められないシナリオのファイル: {'・'.join(names)}。")
    for f, names in p.changed.items():
        out.append(f"凍結した版（{p.frozen}）と中身が違うので、始められない {stem(f)} のシナリオ: {'、'.join(names[:NAMES])}{f' ほか {len(names) - NAMES} 本' if len(names) > NAMES else ''}。")
    return "".join(out) + ("凍結するか、" + "、".join(p.way_out) + " を外す" if p.way_out else "凍結するまで待つ")


def to_text(p: Plan, answer: dict | None = None, differs: str = "") -> str:
    if answer:
        return listing(p) + f"\n\n前に答えた範囲と同じなので、聞かずに始めてよい（答えた人: {answer['answered_by']}・{answer['answered_at']}）。"
    offer = "・".join(r.name for r in p.ask if r.add)
    choices = ["このまま始める", *([f"おすすめのとおり足して始める（{offer}）"] if offer else []), "自分で選んで足す・外す", "やめる"]
    return "\n".join([listing(p), *(["", differs] if differs else []), "", "これでよいですか。追加しますか。", *[f"{i}. {c}" for i, c in enumerate(choices, 1)], "答えるまで始めない。"])


# ---------------------------------------------------------------- 答えの記録
def _records(root: pathlib.Path) -> list[tuple[str, dict]]:
    """[(実行の記録のパス, 中身)]。新しい順。"""
    out = []
    for p in sorted((root / loop_check.RUNS).glob("*.yaml"), reverse=True):
        try:
            doc = yaml.safe_load(p.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            continue
        if isinstance(doc, dict) and isinstance(doc.get("scope"), dict):
            out.append((p.relative_to(root).as_posix(), doc))
    return out


def _differs(now: dict, before: dict, but: tuple[str, ...] = ()) -> list[str]:
    """答えた時から変わった所の名前。人が読める値なら、前と今を添える。"""
    plain_value = ("デプロイ先", "入口", "凍結の版")
    return [f"{k}（{clean(before.get(k)) or '無し'} → {clean(now[k]) or '無し'}）" if k in plain_value else k
            for k in now if k not in but and now[k] != before.get(k)]


def answered(root: pathlib.Path, call: Call, p: Plan) -> dict | None:
    """続きのとき、入口のほかが全部同じ物に、人が答えた記録。無ければ None（聞く）。"""
    if call.mode != "続き":
        return None
    return next((d["scope"] for _, d in _records(root) if isinstance(d["scope"].get("parts"), dict) and d["scope"].get("answered_by")
                 and not _differs(p.parts, d["scope"]["parts"], ("入口",))), None)


def moved(root: pathlib.Path, call: Call, p: Plan) -> str:
    """続きなのに聞くとき、最後に答えた物から変わった所。"""
    last = next((d["scope"] for _, d in _records(root) if isinstance(d["scope"].get("parts"), dict)), None) if call.mode == "続き" else None
    names = _differs(p.parts, last["parts"], ("入口",)) if last else []
    return f"前に答えた物から変わった所: {'・'.join(names)}" if names else ""


def marker(p: Plan) -> str:
    """PR の本文に入れる、作業の宣言（tools/work_overlap.py が、同じ業務機能かを見る）。"""
    return f"<!-- build-scope: {' '.join(p.unit_ids)} -->"                # 名前は「・」を含み得るので、番号で書く


def _write(path: pathlib.Path, scope: dict) -> None:
    """実行の記録の scope の欄だけを書き直す。ほかの行と注記は変えない。書く前に読み直して、ほかの欄が変わっていないことを確かめる。"""
    block = yaml.safe_dump({"scope": scope}, allow_unicode=True, sort_keys=False, width=200)
    old = path.read_text(encoding="utf-8") if path.is_file() else ""
    # scope の中の行: 字下げか「- 」で始まる行と、その間にある空行・注記
    text = re.sub(r"^scope:.*(?:\n|\Z)(?:(?:[ \t]*\n|#.*\n)*(?:[ \t]+\S|- ).*(?:\n|\Z))*", "", old, flags=re.M)
    text += ("" if not text or text.endswith("\n") else "\n") + block
    try:
        have, got = yaml.safe_load(old) or {}, yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise ScopeError(f"実行の記録 {path.name} が YAML として読めない。直してから、もう一度打つ") from e
    if not isinstance(have, dict) or got != {**have, "scope": scope}:
        raise ScopeError(f"実行の記録 {path.name} の scope の欄を書き直せない。scope の欄を消してから、もう一度打つ")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def record(root: pathlib.Path, path: pathlib.Path, p: Plan, by: str, seen: str) -> None:
    by = " ".join(by.split())
    if not by:
        raise ScopeError("答えた人（--by）が無い。一覧を人に見せ、答えた人の名前を書く")
    if NOT_PERSON.fullmatch(plain(by)) or plain(by).lower() in {x.stem for x in (ROOT / AGENTS).glob("*.md")}:
        raise ScopeError(f"答えた人（--by）には、人の名前を書く。「{clean(by)}」は答えた人にならない")
    if blocked(p):
        raise ScopeError(blocked(p))
    if seen != p.seen:
        raise ScopeError(f"見せた一覧（{clean(seen)}）と今の一覧（{p.seen}）が違う。もう一度出して聞く")
    old = (answered(root, Call(mode="続き"), p) or {}) if p.mode == "続き" else {}              # 済んだ物を引き継ぐのは、続きだけ
    _write(path, {**pack(p), "units": p.units, "paths": p.paths, "answered_by": by, "answered_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                  "done": old.get("done") or []})


def pack(p: Plan) -> dict:
    """答えた包み。作り直して照らすのに要る物と、作る側が読む物の全部。"""
    return {"call": p.call.words(), "add": p.added, "drop": p.dropped, "issue": p.call.issue, "mode": p.mode, "deploy": p.deploy, "request": p.request,
            "fn": [r.id for r in p.make], "features": list(p.features), "parts": p.parts, "seen": p.seen}


def approved(root: pathlib.Path, path: pathlib.Path) -> tuple[Plan, str]:
    """Actions で人が答えた記録から、(範囲, 答えた人)。今の設計から作り直した範囲と、機能の並び・番号が同じときだけ返す。"""
    try:
        have = json.loads(path.read_text(encoding="utf-8"))
        p, same = _again(root, have)
    except (OSError, ValueError, TypeError, AttributeError) as e:
        raise ScopeError(f"人が答えた範囲の記録 {path.name} が読めない。始めずに止める") from e
    if not same:
        raise ScopeError("人が答えた範囲と今の一覧が違う。もう一度出して聞く")
    return p, str(have.get("by") or "")


def _again(root: pathlib.Path, have: dict) -> tuple[Plan, bool]:
    """記録の指定から範囲を作り直し、記録した機能・シナリオのファイル・番号と同じかを返す。"""
    design = Design(root)
    words = {k: [str(x) for x in have.get(k) or []] for k in ("call", "add", "drop")}
    if have.get("mode") not in MODES or have.get("deploy") not in DEPLOYS:
        raise ScopeError("答えた範囲の記録に、入口かデプロイ先が無い。もう一度出して聞く")
    call = Call(mode=have["mode"], deploy=have["deploy"], issue=have.get("issue"), request=str(have.get("request") or ""))
    _targets(design, words["call"], call)
    p = plan(root, call, words["add"], words["drop"], design)
    return p, all(have.get(k) == v for k, v in pack(p).items() if k in ("fn", "features", "parts", "seen"))


def _scope(path: pathlib.Path) -> dict:
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise ScopeError(f"実行の記録 {path.name} が読めない") from e
    scope = doc.get("scope") if isinstance(doc, dict) else None
    if not isinstance(scope, dict) or not scope.get("answered_by"):
        raise ScopeError(f"実行の記録 {path.name} に、人が答えた範囲（scope）が無い。先に一覧を出して聞く")
    return scope


def todo(root: pathlib.Path, path: pathlib.Path) -> list[dict]:
    """記録した範囲から、作るシナリオのファイルを順に。state は 済み・続きから（確定した一覧がある）・これから。"""
    scope = _scope(path)
    p, same = _again(root, scope)
    if not same:
        raise ScopeError("答えた範囲と今の設計が違う。もう一度出して聞く")
    locks = {x.stem for x in (root / test_lock.LOCKS).glob("*.json")}
    done = set(scope.get("done") or [])
    return [{"feature": f, "state": "済み" if f in done else "続きから" if pathlib.PurePosixPath(f).stem in locks else "これから",
             "fn": p.features[f] or "全部", "scenarios": p.scenarios[f], "left_out": p.left_out.get(f, [])} for f in p.features]


def finish(root: pathlib.Path, path: pathlib.Path, feature: str) -> None:
    scope = _scope(path)
    if feature not in (scope.get("features") or []):
        raise ScopeError(f"{clean(feature, 120)} は、記録した範囲のシナリオのファイルでない")
    _write(path, {**scope, "done": sorted({*(scope.get("done") or []), feature})})


def todo_text(rows: list[dict]) -> str:
    out = _table(["順", "シナリオのファイル", "次にすること", "シナリオ"], [[i, r["feature"], r["state"], len(r["scenarios"])] for i, r in enumerate(rows, 1)])
    for r in rows:
        if r["left_out"]:
            out += ["", f"{r['feature']} のうち今回は作らないシナリオ（実行の記録の loop_allow に DL5 の理由を書く）:", *[f"- {n}" for n in r["left_out"]]]
    return "\n".join([*out, "", "「続きから」は確定した試験があるので、書き直さずに続ける。"])


def order_text(scope: dict) -> str:
    """答えた包みのうち、作る側が読む指示。Issue の本文の代わりに、これを読む。"""
    head = f"入口: {scope.get('mode')}\nデプロイ先: {scope.get('deploy')}"
    return f"{head}\n指示の文（人が答えた時の Issue の本文。ここだけを読み、Issue は読み直さない）:\n\n{scope['request']}" if scope.get("request") else head


def pr_text(p: Plan, by: str) -> str:
    """下書きの PR の本文の始め。"""
    return "\n".join([marker(p), f"作業の宣言: {'・'.join(p.units)}（範囲に答えた人: {clean(by)}）", "", listing(p)])


# ---------------------------------------------------------------- 範囲の外
def changed(root: pathlib.Path, base: str) -> list[str]:
    got = test_lock.git(root, "-c", "core.quotepath=off", "diff", "--name-only", "--no-renames", "-z", f"{base}...HEAD")
    if got.returncode:
        raise ScopeError(f"{base} との差が読めない")
    return [x for x in got.stdout.split("\0") if x]


def outside(root: pathlib.Path, base: str) -> list[tuple[str, str]] | None:
    """範囲の外を変えたファイルと、その理由（無ければ空）。この変更に範囲の記録が無ければ None。"""
    files = changed(root, base)
    docs = [d for rel, d in _records(root) if rel in files]
    if not docs:
        return None
    inside = [str(g) for d in docs for g in d["scope"].get("paths") or []]
    allow = [a for d in docs for a in d.get("scope_allow") or [] if isinstance(a, dict) and a.get("path")]
    places, out = Places(root), []
    for f in sorted(files):
        if places.kind(f) == "own" and not definition.hit(inside, f):
            why = next((str(a.get("reason") or "").strip() for a in allow
                        if f == str(a["path"]) or f.startswith(str(a["path"]).rstrip("/") + "/") or definition.hit([str(a["path"])], f)), "")
            out.append((f, why))
    return out


def outside_text(rows: list[tuple[str, str]] | None) -> str:
    if not rows:
        return "" if rows is None else "範囲の外を変えた所: 無し"
    by = collections.defaultdict(list)
    for f, why in rows:
        by[why].append(f)
    parts = [f"{clean(fs[0], 120)}{f' ほか {len(fs) - 1}' if len(fs) > 1 else ''}（{'理由: ' + clean(why, 120) if why else '理由なし'}）" for why, fs in sorted(by.items())]
    return f"範囲の外を変えた所: {len(rows)} ファイル。{'、'.join(parts)}"


# ---------------------------------------------------------------- Actions
ASKED, STARTED = "build-loop:asked", "build-loop:started"


def _note(kind: str, data: dict) -> str:
    """Issue のコメントに残す、機械が読む 1 行。< と > を逃がし、中の字で注記が閉じないようにする。"""
    text = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return f"<!-- {kind} {text.replace('<', chr(92) + 'u003c').replace('>', chr(92) + 'u003e')} -->"


def _notes(comments: list[dict]) -> list[tuple[str, str, dict]]:
    """[(種類, 書いた時刻, 中身)]。この仕組みが書いたコメントの 1 行目だけを読む。"""
    out = []
    for c in comments:
        m = re.match(rf"<!-- ({ASKED}|{STARTED}) (\{{.*\}}) -->$", str(c.get("body") or "").split("\n", 1)[0]) if c.get("login") == BOT else None
        try:
            data = json.loads(m.group(2)) if m else None
        except ValueError:
            continue
        if isinstance(data, dict):
            out.append((m.group(1), str(c.get("at") or ""), data))
    return out


def _answer_time(events: list[dict], label: str, sender: str) -> str:
    """その人が label を付けた、最後の時刻。その後で自分で外していれば空。ほかの人や機械が付けた時刻は使わない。"""
    own = [e for e in events if e.get("label") == label and e.get("login") == sender and e.get("event") in ("labeled", "unlabeled")]
    last = max(own, key=lambda e: str(e.get("at") or ""), default={})
    return str(last.get("at") or "") if last.get("event") == "labeled" else ""


def issue_gate(root: pathlib.Path, *, label: str, body: str, comments: list[dict], sender: str, sender_type: str, permission: str, events: list[dict]) -> dict:
    """ラベルが付いたときに、始めてよいか（go）と、ループへ渡す答えた包み（scope）・Issue に書く文・付け外しするラベルを返す。
    始めるのは、今の包みと同じ番号の一覧に、書く権限のある人が、その後で loop:ok を付けたときだけ。
    例外は続きで、入口のほかが全部、前に答えて始めた物と同じとき。その時も、loop:run を付けた人の種類と権限を見る。"""
    stop = {"go": False, "scope": "", "deploy": "", "add": ["loop:blocked"], "remove": ["loop:ok"]}
    try:
        design = Design(root)
        call, add, drop = from_issue(root, body, design)
        p = plan(root, call, add, drop, design)
    except ScopeError as e:
        return {**stop, "comment": f"### 実装を始める前に、範囲を決めてください\n\n{e}\n\n"
                                   "Issue の欄を直し、ラベル `loop:run` を外して付け直すと、もう一度一覧を出します。"}
    notes = [n for n in _notes(comments) if isinstance(n[2].get("parts"), dict)]
    asked = [(i, when, d) for i, (kind, when, d) in enumerate(notes) if kind == ASKED]
    begun = [d for kind, _, d in notes if kind == STARTED and LOGIN.fullmatch(str(d.get("by") or ""))]
    last = asked[-1] if asked else None
    used = bool(last) and any(kind == STARTED and d.get("seen") == p.seen for kind, _, d in notes[last[0]:])
    person = sender_type == "User" and bool(LOGIN.fullmatch(sender or "")) and permission in ("admin", "maintain", "write")
    not_person = f"`{label}` を付けたのが、このリポジトリに書く権限のある人だと確かめられなかったので、始めていません。"
    by, why = "", ""
    if blocked(p):
        pass                                                              # 理由は一覧の中に出る
    elif label == "loop:run":
        same = [d for d in begun if not _differs(p.parts, d["parts"], ("入口",))]
        if call.mode == "続き" and same and person:
            by = str(same[-1]["by"])
        elif call.mode == "続き" and same:
            why = not_person
        elif call.mode == "続き" and begun:
            why = f"前に答えた物から変わった所があるので、聞き直します: {'・'.join(_differs(p.parts, begun[-1]['parts'], ('入口',)))}"
    elif not last:
        why = "一覧を出す前に `loop:ok` が付いたので、始めていません。"
    elif last[2].get("seen") != p.seen:
        why = f"一覧を出した後に変わった所があるので、出し直します: {'・'.join(_differs(p.parts, last[2]['parts'])) or '番号'}"
    elif used:
        return {**stop, "add": [], "remove": [], "comment": "この一覧の範囲は、もう始めているので、二重には始めません。続きを頼むときは、入口を「続き」にして `loop:run` を付け直します。"}
    elif not person:
        why = not_person
    elif not last[1] or _answer_time(events, label, sender) <= last[1]:
        why = "`loop:ok` が一覧より先に付いていたか、外されていたので、始めていません。"
    else:
        by = sender
    if by:
        return {"go": True, "scope": json.dumps({**pack(p), "by": by}, ensure_ascii=False, separators=(",", ":")), "deploy": p.deploy, "add": [], "remove": ["loop:blocked"],
                "comment": f"{_note(STARTED, {'seen': p.seen, 'parts': p.parts, 'by': by})}\nこの範囲で始めます（答えた人: {by}・機能 {len(p.make)} 件・シナリオ {p.total} 本・デプロイ先 {p.deploy}）。"}
    return {**stop, "comment": "\n".join([
        _note(ASKED, {"seen": p.seen, "parts": p.parts}), "### この機能を作ります。これでよいですか", *(["", why] if why else []), "", listing(p), "",
        "- **このまま始める**: ラベル `loop:ok` を付ける（このリポジトリに書ける人）",
        "- **足す・外す**: Issue の「足す機能」「外す機能」に番号を書き、ラベル `loop:run` を外して付け直す（一覧を出し直す）",
        "- **やめる**: Issue を閉じる", "",
        "`loop:ok` が付くまで始めません。答えは、今の Issue の本文の全部に付きます。本文・設計・デプロイ先を変えたら、もう一度聞きます。"
        "ラベルが無いときは、Issues の Labels の画面で `loop:ok` という名前のラベルを作ります。"])}


# ---------------------------------------------------------------- コマンドの口
def _issue_body(root: pathlib.Path, number: int, run=None) -> str:
    try:
        return (gh_rest.api(root, run or gh_rest.sh, f"repos/{{repo}}/issues/{number}") or {}).get("body") or ""
    except gh_rest.GhError as e:
        raise ScopeError(f"Issue #{number} が読めない（{e}）。番号を外して、業務機能だけを引数に書いても始められる（Issue の指示の文は使わない）") from e


def resolve(root: pathlib.Path, words: list[str], add: list[str], drop: list[str], run=None) -> tuple[Call, Plan]:
    """引数から一覧まで。範囲を書かず Issue の番号だけなら Issue の欄、続きだけなら前の記録の範囲を使う。Issue の番号があれば、本文を指示の文として答えに入れる。"""
    design = Design(root)
    call = parse(root, words, design)
    if not call.words() and not call.issue and call.mode == "続き":
        last = next((d["scope"] for _, d in _records(root)), None)
        if last:
            _targets(design, [str(x) for x in last.get("call") or []], call)
            add, drop = [*map(str, last.get("add") or []), *add], [*map(str, last.get("drop") or []), *drop]
            call.issue = last.get("issue") if isinstance(last.get("issue"), int) else None
            call.deploy = call.deploy or (last.get("deploy") if last.get("deploy") in DEPLOYS else None)
    if call.issue:
        body = _issue_body(root, call.issue, run)
        if call.words():
            call.deploy, call.request = call.deploy or _one(tidy(body), "デプロイ先", DEPLOYS), tidy(body)
        else:
            had, more, less = from_issue(root, body, design)
            add, drop = [*more, *add], [*less, *drop]
            call = dataclasses.replace(had, issue=call.issue, mode=call.mode or had.mode, deploy=call.deploy or had.deploy, limit=call.limit)
    return call, plan(root, call, add, drop, design)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("show", "record"):
        s = sub.add_parser(name, allow_abbrev=False, usage=f"build_scope.py {name} {hint()} [--add 機能] [--drop 機能]")
        s.add_argument("--add", action="append", default=[], help="足す機能・業務機能（何回でも）")
        s.add_argument("--drop", action="append", default=[], help="外す機能・業務機能（何回でも）")
        if name == "show":
            s.add_argument("--json", action="store_true")
        else:
            s.add_argument("--run", type=pathlib.Path, required=True, help="実行の記録")
            s.add_argument("--by", default="", help="答えた人")
            s.add_argument("--seen", default="", help="見せた一覧の、確かめの番号")
            s.add_argument("--approved", type=pathlib.Path, help=f"Actions で人が答えた範囲の記録（{APPROVED}）")
    for name in ("todo", "done"):
        s = sub.add_parser(name)
        s.add_argument("--run", type=pathlib.Path, required=True, help="実行の記録")
        if name == "done":
            s.add_argument("--feature", required=True, help="終わったシナリオのファイル")
    s = sub.add_parser("outside")
    s.add_argument("--base", default="origin/main")
    s = sub.add_parser("issue", help="Actions の build-loop が使う")
    for flag in ("--label", "--sender", "--sender-type", "--permission"):
        s.add_argument(flag, required=True)
    for flag in ("--body-file", "--comments-file", "--events-file", "--out"):
        s.add_argument(flag, type=pathlib.Path, required=True)
    a, rest = ap.parse_known_args(argv)
    root = a.root.resolve()
    try:
        if a.cmd == "record":
            if a.approved:
                if a.approved.as_posix() != APPROVED or os.environ.get("GITHUB_ACTIONS") != "true" or lead_authority.unattended(root):
                    raise ScopeError(f"--approved は、Actions の build-loop が {APPROVED} に置いた記録だけを受ける")
                p, a.by = approved(root, root / a.approved)
                a.seen = p.seen
            else:
                call, p = resolve(root, rest, a.add, a.drop)
                if before := answered(root, call, p):                     # 続きで範囲が同じなら、前に答えた人を写す
                    a.by, a.seen = str(before["answered_by"]), p.seen
                elif lead_authority.nobody(root):
                    raise ScopeError("人がいない実行では、答えを引数で受け取らない。一覧を Issue か受け箱に出して止める")
            record(root, root / a.run, p, a.by, a.seen)
            print(pr_text(p, a.by))
            return 0
        if a.cmd == "show":
            call, p = resolve(root, rest, a.add, a.drop)
            answer = answered(root, call, p)
            if a.json:
                print(json.dumps({**dataclasses.asdict(p), "ask_person": answer is None}, ensure_ascii=False, indent=1))
            else:
                print(to_text(p, answer, moved(root, call, p)))
            if answer is None and lead_authority.nobody(root):
                print("人がいない実行なので、ここで止まる。自分で答えない。", file=sys.stderr if a.json else sys.stdout)
                return 3
            return 0
        if rest:
            raise ScopeError(f"知らない引数 {clean(' '.join(rest))}")
        if a.cmd == "todo":
            print(todo_text(todo(root, root / a.run)) + "\n\n" + order_text(_scope(root / a.run)))
            return 0
        if a.cmd == "done":
            finish(root, root / a.run, a.feature)
            print(todo_text(todo(root, root / a.run)))
            return 0
        if a.cmd == "outside":
            print(outside_text(outside(root, a.base)) or "範囲の記録が無い変更なので、範囲の外は見ていない")
            return 0
        comments, events = ([json.loads(x) for x in f.read_text(encoding="utf-8").split("\n") if x.strip()] for f in (a.comments_file, a.events_file))
        got = issue_gate(root, label=a.label, body=a.body_file.read_text(encoding="utf-8"), comments=comments, sender=a.sender, sender_type=a.sender_type,
                         permission=a.permission, events=events)
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "comment.md").write_text(got["comment"] + "\n", encoding="utf-8")
        for k in ("add", "remove"):
            (a.out / f"{k}.txt").write_text(",".join(got[k]), encoding="utf-8")
        if got["go"]:
            (a.out / pathlib.PurePosixPath(APPROVED).name).write_text(got["scope"] + "\n", encoding="utf-8")
        print(f"go={'true' if got['go'] else 'false'}\ndeploy={got['deploy']}")
        return 0
    except ScopeError as e:
        print(f"build_scope: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
