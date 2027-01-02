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
- 確かめの番号は、作る機能・シナリオとそのタグ・入っていない機能・凍結の版から作る。record と todo は、見せた一覧と今の一覧の番号が同じときだけ通す。
  違えば、出し直して聞く。見せた範囲と作る範囲は、同じ記録（機能の番号の並びと確かめの番号）から読む
- 人がいないとき（GROWTHNOW_LOOP・GROWTHNOW_LEAD・claude -p）は、答えを引数で受け取らない。Actions の loop:ok で人が答えた記録（--approved）だけを使う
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

import freeze_scope
import gh_rest
import id_shapes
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
DONE, HALF, NEW = "作成済み", "途中", "これから作る"
FN = re.compile(id_shapes.of("FN"))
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


def unattended() -> bool:
    """人が答えられない実行か。"""
    return "1" in (os.environ.get("GROWTHNOW_LOOP"), os.environ.get("GROWTHNOW_LEAD")) or os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk")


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
    seen: str                               # 確かめの番号（見せた一覧と、答えた一覧が同じかを見る）
    paths: list[str]
    scenarios: dict[str, list[str]]         # シナリオのファイル → 作るシナリオの名前
    left_out: dict[str, list[str]]          # 同じファイルの中で、今回は作らないシナリオ
    frozen: str                             # 凍結した版のタグ（手元に無ければ空）
    unfrozen: list[str]                     # その版に入っていないシナリオのファイル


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
        self.labels = {str(m["label"]) + (f"（{m['id']}）" if same[plain(m["label"])] > 1 else ""): self._unit(m) for m in units}
        self.words: dict[str, list[tuple[str, str, str]]] = collections.defaultdict(list)     # 比べる形 → [(種類, 名前, 見せる形)]
        for key, m in zip(self.labels, units):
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
        except ValueError:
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


def _field(body: str, name: str) -> str:
    """Issue の本文の「- 名前（注記）: 値」。例のままの値と「無し」は空とみなす。"""
    m = re.search(rf"^[ \t]*[-*][ \t]*{re.escape(name)}(?:（[^）\n]*）)?[ \t]*[:：][ \t]*(.*)$", body, re.M)
    value = m.group(1).replace("`", "").strip() if m else ""
    return "" if value.startswith("例") or "xxx" in value or value in ("無し", "なし") else value


def from_issue(root: pathlib.Path, body: str, design: Design | None = None) -> tuple[Call, list[str], list[str]]:
    """(呼び方, 足す機能, 外す機能)。"""
    call = Call()
    _targets(design or Design(root), [x for name in ("業務機能", "feature") if (x := _field(body, name))], call)
    mode = _field(body, "入口")
    call.mode = mode if mode in MODES else None                          # 3 つ並んだままなら初回とみなす（いつも聞く）
    return call, *([x for x in re.split(r"[、,，]", _field(body, name)) if x.strip()] for name in ("足す機能", "外す機能"))


# ---------------------------------------------------------------- 一覧
def plan(root: pathlib.Path, call: Call, add=(), drop=(), design: Design | None = None) -> Plan:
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
            if c and sum(n for fn, n in c.items() if fn in wide) * 2 >= c.total() and any(c[fn] for fn in wanted):
                features[f] = None
    for fn in sorted(named):
        home = d.owner(fn)
        if home not in features:
            features[home] = []
        if features[home] is not None:
            features[home].append(fn)
    make = {fn for fn in wanted if fn in named or d.owner(fn) in features and features[d.owner(fn)] is None}

    def inside(f: str, tags: set[str]) -> bool:
        part = features[f]
        return bool(tags & set(part)) if part is not None else bool(tags & make) or not tags & out

    chosen = {f: [(name, tags) for name, tags in d.scenarios[f] if inside(f, tags)] for f in sorted(features)}
    left_out = {f: [name for name, tags in d.scenarios[f] if not inside(f, tags)] for f in sorted(features) if chosen[f]}
    features = {f: features[f] for f, rows in chosen.items() if rows}
    if not features or not make and (units or named):                     # シナリオのファイルで呼んだときは、機能のタグが無くても作れる
        raise ScopeError(f"作る機能が無い。外しすぎていないかを見る。{d.names()}")
    count = collections.Counter(t for rows in chosen.values() for _, tags in rows for t in tags)
    ask, needs = [], []
    for fn in sorted(wanted - make):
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
    frozen, inside_freeze = d.freeze
    seen = hashlib.sha256(json.dumps([sorted(make), sorted(wanted - make), {f: sorted([n, *sorted(t)] for n, t in rows) for f, rows in chosen.items() if rows}, frozen],
                                     ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]
    return Plan(call, list(add), list(drop),
                [*more.units, *[d.functions[x] for x in more.fns], *more.features], [*less.units, *[d.functions[x] for x in less.fns], *less.features],
                units or [u for u, fns in d.labels.items() if fns & make], [d.row(fn, count[fn]) for fn in sorted(make)], ask, needs,
                features, sum(map(len, chosen.values())), seen, [g for s in sorted(stems) for g in (f"**/{s}/**", f"**/{s}.*")],
                {f: [n for n, _ in chosen[f]] for f in features}, {f: left_out[f] for f in features if left_out[f]},
                frozen, [f for f in features if inside_freeze is not None and f not in inside_freeze])


def _table(head: list[str], rows: list[list]) -> list[str]:
    cell = lambda x: str(x).replace("|", "／").replace("\n", " ")  # noqa: E731
    return ["| " + " | ".join(map(cell, r)) + " |" for r in (head, ["---"] * len(head), *rows)]


def listing(p: Plan) -> str:
    """一覧の中身（端末にも Issue にも同じ物を出す）。"""
    out = [f"作る予定の機能: {len(p.make)} 件（シナリオ {p.total} 本）"]
    changed = [f"{k}: {'・'.join(v)}" for k, v in (("足した", p.add_names), ("外した", p.drop_names)) if v]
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
    if p.left_out:
        names = [n for rows in p.left_out.values() for n in rows]
        out += ["", f"同じファイルの中で、今回は作らないシナリオ: {len(names)} 本（{'、'.join(names[:5])}{' ほか' if len(names) > 5 else ''}）"]
    if blocked(p):
        out += ["", f"**{blocked(p)}**"]
    files = [pathlib.PurePosixPath(f).stem + (f"（{'・'.join(part)} の分だけ）" if part else "") for f, part in p.features.items()]
    return "\n".join([*out, "", f"シナリオのファイル: {'・'.join(files)}（1 本ずつ順に作る）", f"確かめの番号: {p.seen}"])


def blocked(p: Plan) -> str:
    """凍結の側で始められない理由。無ければ空。"""
    if not p.frozen:
        return "凍結した版のタグ（spec/vN）が手元に無いので、始められない。git fetch --tags で取り寄せる。1 つも無ければ、設計の凍結を待つ"
    if p.unfrozen:
        names = "・".join(pathlib.PurePosixPath(f).stem for f in p.unfrozen)
        return f"凍結した版（{p.frozen}）に入っていないので、始められないシナリオのファイル: {names}。凍結するか、その機能を外す"
    return ""


def to_text(p: Plan, answer: dict | None = None) -> str:
    if answer:
        return listing(p) + f"\n\n前に答えた範囲と同じなので、聞かずに始めてよい（答えた人: {answer['answered_by']}・{answer['answered_at']}）。"
    offer = "・".join(r.name for r in p.ask if r.add)
    choices = ["このまま始める", *([f"おすすめのとおり足して始める（{offer}）"] if offer else []), "自分で選んで足す・外す", "やめる"]
    return "\n".join([listing(p), "", "これでよいですか。追加しますか。", *[f"{i}. {c}" for i, c in enumerate(choices, 1)], "答えるまで始めない。"])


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


def answered(root: pathlib.Path, call: Call, p: Plan) -> dict | None:
    """続きのとき、同じ一覧に人が答えた記録。無ければ None（聞く）。"""
    if call.mode != "続き":
        return None
    return next((d["scope"] for _, d in _records(root) if d["scope"].get("seen") == p.seen and d["scope"].get("answered_by")), None)


def marker(p: Plan) -> str:
    """PR の本文に入れる、作業の宣言（tools/work_overlap.py が、同じ業務機能かを見る）。"""
    return f"<!-- build-scope: {'・'.join(p.units)} -->"


def _write(path: pathlib.Path, scope: dict) -> None:
    """実行の記録の scope の欄だけを書き直す。ほかの行と注記は変えない。"""
    block = yaml.safe_dump({"scope": scope}, allow_unicode=True, sort_keys=False, width=200)
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    text = re.sub(r"^scope:.*\n(?:[ \t-].*\n)*", "", text, flags=re.M)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text + ("" if not text or text.endswith("\n") else "\n") + block, encoding="utf-8")


def record(root: pathlib.Path, path: pathlib.Path, p: Plan, by: str, seen: str) -> None:
    by = " ".join(by.split())
    if not by:
        raise ScopeError("答えた人（--by）が無い。一覧を人に見せ、答えた人の名前を書く")
    if blocked(p):
        raise ScopeError(blocked(p))
    if seen != p.seen:
        raise ScopeError(f"見せた一覧（{clean(seen)}）と今の一覧（{p.seen}）が違う。もう一度出して聞く")
    done = next((d["scope"].get("done") or [] for _, d in _records(root) if d["scope"].get("seen") == p.seen), [])     # 続きに、済んだ物を引き継ぐ
    _write(path, {"call": p.call.words(), "add": p.added, "drop": p.dropped, "units": p.units, "fn": [r.id for r in p.make], "features": list(p.features),
                  "paths": p.paths, "seen": p.seen, "answered_by": by, "answered_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                  "done": done})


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
    call = Call()
    _targets(design, words["call"], call)
    p = plan(root, call, words["add"], words["drop"], design)
    return p, (have.get("fn"), have.get("features"), have.get("seen")) == ([r.id for r in p.make], list(p.features), p.seen)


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


def issue_gate(root: pathlib.Path, *, label: str, body: str, comments: list[dict], sender: str, sender_type: str, permission: str, at: str) -> dict:
    """ラベルが付いたときに、始めてよいか（go）と、ループへ渡す範囲の記録（scope）・Issue に書く文・付け外しするラベルを返す。
    始めるのは、今の一覧と同じ番号の一覧に、書く権限のある人が、その後で loop:ok を付けたときだけ。例外は、続きで前に答えた範囲と同じとき。"""
    stop = {"go": False, "scope": "", "add": ["loop:blocked"], "remove": ["loop:ok"]}
    try:
        design = Design(root)
        call, add, drop = from_issue(root, body, design)
        p = plan(root, call, add, drop, design)
    except ScopeError as e:
        return {**stop, "comment": f"### 実装を始める前に、範囲を決めてください\n\n{e}\n\n"
                                   "Issue の「業務機能」か「feature」の欄を直し、ラベル `loop:run` を外して付け直すと、もう一度一覧を出します。"}
    now = {"call": p.call.words(), "add": p.added, "drop": p.dropped, "fn": [r.id for r in p.make], "features": list(p.features), "seen": p.seen,
           "body": hashlib.sha256(body.strip().encode()).hexdigest()[:12]}
    notes = _notes(comments)
    asked = [(i, when, d) for i, (kind, when, d) in enumerate(notes) if kind == ASKED]
    last = asked[-1] if asked else None
    same = bool(last) and last[2] == now
    used = bool(last) and any(kind == STARTED and d.get("seen") == p.seen for kind, _, d in notes[last[0]:])
    person = sender_type == "User" and bool(LOGIN.fullmatch(sender or "")) and permission in ("admin", "maintain", "write")
    before = [d for kind, _, d in notes if kind == STARTED and d.get("seen") == p.seen and LOGIN.fullmatch(str(d.get("by") or ""))]
    by = ""
    if blocked(p):
        why = blocked(p)
    elif label == "loop:run":
        by, why = (str(before[-1]["by"]), "") if call.mode == "続き" and before else ("", "")
    elif not last:
        why = "一覧を出す前に `loop:ok` が付いたので、始めていません。"
    elif not same:
        why = "一覧を出した後に、Issue の本文か設計が変わったので、出し直します。"
    elif used:
        return {"go": False, "scope": "", "add": [], "remove": [], "comment": "この一覧の範囲は、もう始めているので、二重には始めません。続きを頼むときは、入口を「続き」にして `loop:run` を付け直します。"}
    elif not person:
        why = "`loop:ok` を付けたのが、このリポジトリに書く権限のある人だと確かめられなかったので、始めていません。"
    elif not last[1] or not at or at <= last[1]:
        why = "`loop:ok` が一覧より先に付いていたので、始めていません。"
    else:
        by, why = sender, ""
    if by:
        scope = {**{k: v for k, v in now.items() if k != "body"}, "by": by}
        return {"go": True, "scope": json.dumps(scope, ensure_ascii=False, separators=(",", ":")), "add": [], "remove": ["loop:blocked"],
                "comment": f"{_note(STARTED, {'seen': p.seen, 'by': by})}\nこの範囲で始めます（答えた人: {by}・機能 {len(p.make)} 件・シナリオ {p.total} 本）。"}
    return {**stop, "comment": "\n".join([
        _note(ASKED, now), "### この機能を作ります。これでよいですか", *(["", why] if why else []), "", listing(p), "",
        "- **このまま始める**: ラベル `loop:ok` を付ける（このリポジトリに書ける人）",
        "- **足す・外す**: Issue の「足す機能」「外す機能」に番号を書き、ラベル `loop:run` を外して付け直す（一覧を出し直す）",
        "- **やめる**: Issue を閉じる", "",
        "`loop:ok` が付くまで始めません。ラベルが無いときは、Issues の Labels の画面で `loop:ok` という名前のラベルを作ります。"])}


# ---------------------------------------------------------------- コマンドの口
def resolve(root: pathlib.Path, words: list[str], add: list[str], drop: list[str], run=None) -> tuple[Call, Plan]:
    """引数から一覧まで。範囲を書かず Issue の番号だけなら Issue の本文、続きだけなら前の記録の範囲を使う。"""
    design = Design(root)
    call = parse(root, words, design)
    target = call
    if not call.words() and call.issue:
        try:
            body = (gh_rest.api(root, run or gh_rest.sh, f"repos/{{repo}}/issues/{call.issue}") or {}).get("body") or ""
        except gh_rest.GhError as e:
            raise ScopeError(f"Issue #{call.issue} が読めない（{e}）。業務機能を引数に書いても始められる") from e
        target, more, less = from_issue(root, body, design)
        add, drop = [*more, *add], [*less, *drop]
        call.mode = call.mode or target.mode
    elif not call.words() and call.mode == "続き":
        last = next((d["scope"] for _, d in _records(root)), None)
        if last:
            target = parse(root, [str(x) for x in last.get("call") or []], design)
            add, drop = [*map(str, last.get("add") or []), *add], [*map(str, last.get("drop") or []), *drop]
    return call, plan(root, target, add, drop, design)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("show", "record"):
        s = sub.add_parser(name, usage=f"build_scope.py {name} {hint()} [--add 機能] [--drop 機能]")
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
    for flag in ("--label", "--sender", "--sender-type", "--permission", "--at"):
        s.add_argument(flag, required=True)
    for flag in ("--body-file", "--comments-file", "--out"):
        s.add_argument(flag, type=pathlib.Path, required=True)
    a, rest = ap.parse_known_args(argv)
    root = a.root.resolve()
    try:
        if a.cmd == "record":
            if a.approved:
                p, a.by = approved(root, root / a.approved)
                a.seen = p.seen
            else:
                call, p = resolve(root, rest, a.add, a.drop)
                if before := answered(root, call, p):                     # 続きで範囲が同じなら、前に答えた人を写す
                    a.by, a.seen = str(before["answered_by"]), p.seen
                elif unattended():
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
                print(to_text(p, answer))
            if answer is None and unattended():
                print("人がいない実行なので、ここで止まる。自分で答えない。", file=sys.stderr if a.json else sys.stdout)
                return 3
            return 0
        if rest:
            raise ScopeError(f"知らない引数 {clean(' '.join(rest))}")
        if a.cmd == "todo":
            print(todo_text(todo(root, root / a.run)))
            return 0
        if a.cmd == "done":
            finish(root, root / a.run, a.feature)
            print(todo_text(todo(root, root / a.run)))
            return 0
        if a.cmd == "outside":
            print(outside_text(outside(root, a.base)) or "範囲の記録が無い変更なので、範囲の外は見ていない")
            return 0
        comments = [json.loads(x) for x in a.comments_file.read_text(encoding="utf-8").splitlines() if x.strip()]
        got = issue_gate(root, label=a.label, body=a.body_file.read_text(encoding="utf-8"), comments=comments, sender=a.sender, sender_type=a.sender_type,
                         permission=a.permission, at=a.at)
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "comment.md").write_text(got["comment"] + "\n", encoding="utf-8")
        for k in ("add", "remove"):
            (a.out / f"{k}.txt").write_text(",".join(got[k]), encoding="utf-8")
        print(f"go={'true' if got['go'] else 'false'}\nscope={got['scope']}")
        return 0
    except ScopeError as e:
        print(f"build_scope: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
