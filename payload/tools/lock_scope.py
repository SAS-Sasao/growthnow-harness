"""lock_scope — 確定しようとする試験が、どの機能の物かを決める（test_lock.py lock が使う。自分では何も書かない）。

ほかの機能の試験を今の一覧に載せると、その機能の周で期待値を直すときに、別の機能の一覧を外すことになる。
  1. フォルダの名前: tests/<段>/<機能>/・src/web/<機能>/ など、途中のフォルダの名前が機能（specs/features の .feature）か、今ある一覧の名前と同じ
  2. フォルダで決まらない試験は、シナリオの結び付け（@scenario・scenarios の .feature。loop_check と同じ読み方）
  3. それでも決まらない試験は、中の UT の番号の受け持ち（spec_check の unit_owners）。番号の全部が同じ機能の時だけ使う
  4. どれでも決まらない試験は、推して決めない。契約の試験なら呼んだ側が止めて聞き、ほか（起動の台本・共通の画面の試験など）は載せて知らせる
試験でないファイル（期待値のデータ・補助のモジュール・conftest.py）は、ほかの機能のフォルダの物だけを外す。共有の物は今の一覧に載せ、後から変えさせない。
.feature が 1 本も無い案件は、機能を見分ける元が無いので、全部を今の機能の物とする。
"""
from __future__ import annotations

import pathlib
import re
import unicodedata
from typing import NamedTuple

import test_lock

FEATURES = "specs/features"
LAYERS = ("unit", "steps", "e2e", "external", "golden")      # tests/ のすぐ下の、機能の名前でないフォルダ
TEST_NAME = re.compile(r"^test_|_test\.|\.(test|spec)\.")


class Scope(NamedTuple):
    mine: list[str]
    others: dict[str, list[str]]      # 確定する時の機能の名前 → ファイル
    unknown: list[str]                # どの機能の物か決まらない試験
    known: bool                       # 一覧の名前が、仕様にある機能か（違えば、機能をまたぐ共通の一覧）


def _norm(name: str) -> str:
    """名前を比べる形。空白・ハイフン・下線・全角の違いをそろえる（フォルダは order_entry、機能は order-entry と書く）。"""
    return re.sub(r"[\W_]+", "_", unicodedata.normalize("NFKC", name)).strip("_").casefold()


def _called(features: list[str]) -> dict[str, list[str]]:
    """機能 → 一覧の名前に使える呼び名（sales/order・sales・order。spec_check の U3 と同じ読み方）。"""
    stems = [f.rsplit("/", 1)[-1] for f in features]
    return {f: ["/".join(f.split("/")[:i]) for i in range(1, f.count("/") + 2)] + [s] * (stems.count(s) == 1) for f, s in zip(features, stems)}


def features_of(root: pathlib.Path, name: str, features: list[str]) -> set[str]:
    """一覧の名前 name が指す機能。"""
    return {f for f, names in _called(features).items() if name in (test_lock.path_of(root, n).stem for n in names)}


def _bound(root: pathlib.Path, features: list[str], path: str) -> set[str]:
    """試験のファイルの中の、シナリオの結び付けが指す機能。"""
    import loop_check
    pairs, places = loop_check.bindings(root, (path,))
    return {f for f in features if any(loop_check._matches(f"{f}.feature", x) for x in [*(x for x, _ in pairs), *places])}


def _folders(path: str) -> set[str]:
    parts = path.split("/")[:-1]
    skip = 2 if parts[:2] == ["src", "web"] or parts[:1] == ["tests"] and parts[1:2] and parts[1] in LAYERS else 1 if parts[:1] == ["tests"] else 0
    return {_norm(p) for p in parts[skip:]}


def _owners(root: pathlib.Path, g, features: list[str]):
    """ファイル → 中の UT の番号を受け持つ機能の集まり（番号が無い・仕様に無い番号があれば空）。"""
    import id_shapes
    import spec_check
    repo = spec_check.Repo(root, spec_check.Report())
    ut, owned = re.compile(id_shapes.of("UT", capture=True)), {}
    for uid, (names, _) in spec_check.unit_owners(repo, features).items():
        if m := ut.fullmatch(uid):
            owned[int(m[1])] = names

    def of(path: str) -> set[str]:
        text = (root / path).read_text(encoding="utf-8", errors="replace")
        found = {n for n, _ in g.units(path, text)} if g else set()
        if not found:                             # 試験の名前だけを見る。注記に書いたほかの番号は数えない
            py = path.endswith(".py")
            names = re.findall(r"def (test_\w+)" if py else r"""\b(?:it|test|describe)[\w.]*\(\s*["'`]([^"'`\n]*)""", text)
            found = {int(n) for x in names for n in re.findall(id_shapes.TEST_NAME_UT if py else id_shapes.UT_IN_CODE, x)}
        return set().union(*(owned[n] for n in found)) if found and found <= set(owned) else set()
    return of


def split(root: pathlib.Path, feature: str, files: list[str], locks, g=None, named=()) -> Scope:
    """files を、feature の物・ほかの機能の物・決まらない試験に分ける。named は、feature の物だと名指しされたファイル。"""
    features = sorted(p.relative_to(root / FEATURES).with_suffix("").as_posix() for p in (root / FEATURES).rglob("*.feature"))
    if not features:
        return Scope(list(files), {}, [], False)
    key = lambda n: test_lock.path_of(root, n).stem  # noqa: E731
    called = _called(features)
    asked = key(feature)
    own = features_of(root, asked, features)
    stray = {n for n in locks if n != asked and not any(n in map(key, names) for names in called.values())}      # 機能の名前でない一覧
    label = lambda f: f.rsplit("/", 1)[-1] if f.rsplit("/", 1)[-1] in called.get(f, ()) else f  # noqa: E731
    by_number = None
    mine, others, unknown = [], {}, []
    for path in files:
        if path in named:
            mine.append(path)
            continue
        dirs = _folders(path)
        hit = {f for f in features if _norm(f.rsplit("/", 1)[-1]) in dirs}
        if len({f.rsplit("/", 1)[-1] for f in hit}) < len(hit):                # 同じ名前の機能が 2 つの業務にある
            hit = {f for f in hit if f.count("/") and _norm(f.split("/")[0]) in dirs} or hit
        hit |= {n for n in stray if _norm(n) in dirs}
        if _norm(feature.rsplit("/", 1)[-1]) in dirs and not hit & own:
            hit |= own or {asked}
        test = bool(g and g.kind(path) == "test" or TEST_NAME.search(path.rsplit("/", 1)[-1]))
        if not hit and test and path.endswith(".py"):
            hit = _bound(root, features, path)
        if not hit and test:
            by_number = by_number or _owners(root, g, features)
            hit = by_number(path)
        ours = hit & (own or {asked})
        if ours and ours == hit or not test and (ours or not hit):
            mine.append(path)
        elif ours or not hit:
            unknown.append(path)
        else:
            others.setdefault("・".join(sorted(map(label, hit))), []).append(path)
    return Scope(mine, others, unknown, bool(own))
