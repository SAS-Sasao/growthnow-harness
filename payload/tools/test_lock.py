"""test_lock — 契約のテスト（tests/steps と tests/unit。tests/unit/internal は除く。src/web の画面の単体の試験も）と、
それが読む tests/ の下のファイルの確定の一覧。

  uv run python tools/test_lock.py lock --feature <名前>     # どの一覧にも無い、この機能のテストを足して確定する（見分け方は tools/lock_scope.py）
                                    [--with <ファイル>]      # どの機能の物か読めないテストを、この機能の物だと名指しする
  uv run python tools/test_lock.py unlock --feature <名前>   # 外す。新しい凍結の版で specs/ が変わっていれば一覧を解き、
                                                             # 変わっていなければ、人の承認の記録（main の test-unlocks.yaml）にあるテストだけを外す
  uv run python tools/test_lock.py check [--require-all]     # 一覧とファイルの食い違い（--require-all は確定していないテストも）
  uv run python tools/test_lock.py check --base <ref>        # <ref> の一覧から、消えた・指紋が変わった分が無いか（PR の CI）

一覧は docs/00-project/test-locks/{feature}.json（Git に残すので、Actions の新しい checkout でも効く。
docs/00-project/runs/ は案件リードが記録の枝にだけ送るので、その下に置かない）。
確定したテストを外せるのは人だけで、AI は理由を書いて申し出るだけ（tools/lock_release.py ask）。
載ったファイルは test-writer が書けない（.claude/hooks）。hooks が読むので標準ライブラリだけで書く。
案件が作り方の定義（build-definition.yaml）を持てば、どれが契約のテストかは定義の分類で決まり、一覧に UT と部品（uts）も載せる（tools/stacks/guards.py）。
無ければこのファイルの決めで動く（同梱の定義と同じ分け）。
指紋は確定の時点で tests/ の下にあったファイルの全部に取る（期待値のデータ・補助のモジュール・golden を後から変えさせない）。
道具が原本から作った相手の模擬だけは外す（made_mocks。原本と同じかは partner_mock.py check が見る）。
契約のテストに効く conftest.py・__init__.py（上の階層の分も）も一覧に入れ、確定したテストに効くものは後から足せない。
"""
from __future__ import annotations

import argparse
import datetime
import fnmatch
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys

LOCKS = "docs/00-project/test-locks"
UNLOCKS = "docs/00-project/test-unlocks.yaml"     # 人が外す承認の記録。読み方は lock_release.py（YAML を読むので、要る時だけ読み込む）
CONTRACT_DIRS = ("tests/unit", "tests/steps")
# tests/external（外部結合）は入れない: 相手が無いと理由つきで飛ぶので、U4 が飛ばしを数えてしまう。確定の後の書き換えは lock_files の指紋で止める
INTERNAL = "tests/unit/internal/"
HOOK_NAMES = ("conftest.py", "__init__.py")      # 置いた場所より下のテストに効くファイル
OUTER = ("conftest.py", "__init__.py", "tests/conftest.py", "tests/__init__.py")   # 契約のテストの上の階層の分。担当は書けない
HARNESS_TESTS = "tests/tools/"                   # 汎用版の道具のテスト（同期で増減する）。指紋を取らず、test-writer は書けない
WEB = "src/web"
# 画面の単体の試験。実装の隣に置くので、場所でなく名前で決める。書いてよい担当の表（.claude/hooks/policy.json の test-writer）と同じ並び
WEB_TESTS = ("src/web/*.test.[jt]s", "src/web/*.test.[jt]sx", "src/web/*.test.[cm][jt]s",
             "src/web/*.spec.[jt]s", "src/web/*.spec.[jt]sx", "src/web/*.spec.[cm][jt]s",
             "src/web/__tests__/*", "src/web/*/__tests__/*", "src/web/*.snap")          # .snap は道具が書く期待値の写し
WEB_MADE = ("dist", "coverage")                  # 作った物の置き場。src/web の直下だけ（画面の名前と重なるので、深い所の同じ名前は試験として数える）
WEB_LOOSE = "node_modules"                       # 取り寄せた物。どの深さでも数えない
MOCKS = "tests/external/mocks/"                   # 外部結合の相手の模擬の置き場（tools/partner_mock.py が原本から作る）
SYNCED = ("tests/conftest.py",)                  # 一覧に載るファイルのうち、汎用版の同期が書き換えるもの


def own(root: pathlib.Path):
    """案件の作り方の定義の読み手。無ければ None（このファイルの決めで動く）。使えない定義は例外にする。
    隣の own_definition.py は、定義らしいファイルがある時だけ読む（このファイルだけを写した案件でも、今までのとおり動く）。"""
    if not any((root / "docs/02-design/00-architecture").glob("build-definition.*")):
        return None
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import own_definition
    return own_definition.own(root)


def is_web_test(rel: str) -> bool:
    """画面の単体の試験か（期待値の写しと、__tests__ の下の補助のファイルも含む）。"""
    parts = rel.split("/")
    return any(fnmatch.fnmatchcase(rel, g) for g in WEB_TESTS) and WEB_LOOSE not in parts and parts[2] not in WEB_MADE


def web_files(root: pathlib.Path) -> list[str]:
    """src/web の下のファイル（取り寄せた物・作った物・隠しフォルダは除く）。"""
    out = []
    for at, dirs, names in os.walk(root / WEB):
        top = pathlib.Path(at) == root / WEB
        dirs[:] = [d for d in dirs if d != WEB_LOOSE and not d.startswith(".") and not (top and d in WEB_MADE)]      # node_modules は数万件ある
        out += [(pathlib.Path(at) / n).relative_to(root).as_posix() for n in names]
    return sorted(out)


def web_tests(root: pathlib.Path) -> list[str]:
    """src/web の下の画面の単体の試験のファイル。"""
    return [f for f in web_files(root) if is_web_test(f)]


def is_contract(rel: str) -> bool:
    """tests/ の下の契約のテストか（名前だけで見る）。"""
    parts = rel.split("/")
    return rel.startswith(tuple(d + "/" for d in CONTRACT_DIRS)) and not rel.startswith(INTERNAL) and "__pycache__" not in parts \
        and not rel.endswith(".pyc") and not parts[-1].startswith(".")      # .gitkeep など


def contract_files(root: pathlib.Path) -> list[str]:
    """契約のテストのファイル（conftest・補助のモジュール・データも含む。上の階層の conftest.py・__init__.py と、画面の単体の試験も）。"""
    if g := own(root):
        return [f for f in g.files() if g.contract(f, is_contract)]
    out = [f for f in OUTER if (root / f).is_file()] + web_tests(root)
    for d in CONTRACT_DIRS:
        for p in (root / d).rglob("*"):
            rel = p.relative_to(root).as_posix()
            if p.is_file() and is_contract(rel):
                out.append(rel)
    return sorted(out)


def made_mocks(root: pathlib.Path) -> set[str]:
    """道具が原本から作った模擬（置き場の .made の一覧に載る、試験でないファイル）。
    仮の値を決めて作り直す・アプリが見本を取り込んで消すので、指紋を取らない。中身と一覧が原本どおりかは partner_mock.py の check（spec_check の LV2）が見る。"""
    try:
        rows = (root / MOCKS / ".made").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return set()
    return {MOCKS + r for r in rows if r.endswith((".csv", ".tsv", ".json", ".md")) and ".." not in r.split("/")}


def lock_files(root: pathlib.Path) -> list[str]:
    """確定で指紋を取るファイル: 契約のテストと、tests/ の下のほかの全部。
    実装者の細部のテスト・汎用版の道具のテスト・隠しファイル・Git が無視する実行の出力・道具が作った相手の模擬は除く。"""
    if g := own(root):
        return [f for f in g.files() if g.held(f) and f not in made_mocks(root)]
    out = set(contract_files(root))
    more = set()
    for p in (root / "tests").rglob("*"):
        rel = p.relative_to(root).as_posix()
        if p.is_file() and not rel.startswith((INTERNAL, HARNESS_TESTS)) and p.suffix != ".pyc" \
                and not any(x == "__pycache__" or x.startswith(".") for x in p.relative_to(root).parts):
            more.add(rel)
    ignored = git(root, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--", "tests")
    if ignored.returncode == 0:
        more -= set(ignored.stdout.split("\0"))
    return sorted(out | more - made_mocks(root))


def digest(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()   # 改行の変換では変わらない


def load(root: pathlib.Path) -> tuple[dict[str, dict], list[str]]:
    """(一覧のファイル名 → 中身, 読めなかった一覧)。"""
    locks, bad = {}, []
    for p in sorted((root / LOCKS).glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(d, dict) or not isinstance(d.get("files"), dict):
                raise ValueError
        except (OSError, ValueError):
            bad.append(p.name)
            continue
        locks[p.stem] = d
    return locks, bad


def locked(root: pathlib.Path) -> set[str]:
    """今、書き換えてはいけないファイル。読めない一覧があれば ValueError（呼ぶ側は止める側に倒す）。"""
    locks, bad = load(root)
    if bad:
        raise ValueError(f"{LOCKS}/{', '.join(bad)} が読めない")
    return held_files(locks)


def affects(path: str, test: str) -> bool:
    """path を新しく置くと、test の走り方か import の先が変わるか。
    conftest.py・__init__.py と、テストの名前でない .py（同じ名前の補助のモジュールや src を横取りする）は、同じディレクトリかその上。
    確定した .py と同じ名前のパッケージは、どこに置いても当たる。"""
    d, t = pathlib.PurePosixPath(path), pathlib.PurePosixPath(test)
    above = str(d.parent) == "." or test.startswith(f"{d.parent}/")
    if d.name == "__init__.py" and d.parent.name == t.stem and t.suffix == ".py":
        return True
    if d.name in HOOK_NAMES:
        return above
    return above and d.suffix == t.suffix == ".py" and not d.name.startswith("test_") and not d.stem.endswith("_test")


def held_files(locks: dict[str, dict]) -> set[str]:
    return {f for d in locks.values() if not d.get("unlocked") for f in d["files"]}


def problems(root: pathlib.Path) -> list[tuple[str, str]]:
    """一覧とファイルの食い違いを (場所, 中身) で返す。"""
    g = own(root)
    locks, bad = load(root)
    out = [(f"{LOCKS}/{n}", "確定の一覧が読めない") for n in bad]
    for name, d in locks.items():
        where = f"{LOCKS}/{name}.json"
        if d.get("unlocked"):
            out.append((where, f"解いたまま確定し直していない（test_lock.py lock --feature {name}）"))
            continue
        for rel, sha in d["files"].items():
            p = root / rel
            if not p.is_file():
                out.append((rel, f"確定したテストが無い（{where}）"))
            elif digest(p) != sha:
                out.append((rel, f"確定したテストが変わっている（{where}）。期待値を変えるのは人だけが決める"))
            elif g and not g.held(rel):
                out.append((rel, f"確定したテストなのに、作り方の定義では確定の対象でない（{where}）。定義の分類を直す"))
    held, listed = held_files(locks), {f for d in locks.values() for f in d["files"]}
    out += [(f, "確定したテストに効くファイルが後から増えている（消すか、下の階層の新しいディレクトリに置く）")
            for f in lock_files(root) if f not in listed and any(affects(f, t) or g and g.affects(f, t) for t in held)]
    return out


def unlisted(root: pathlib.Path) -> list[str]:
    """どの一覧にも載っていない契約のテスト。"""
    listed = {f for d in load(root)[0].values() for f in d["files"]}
    return [f for f in contract_files(root) if f not in listed]


def git(root: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)


def latest_spec(root: pathlib.Path) -> str | None:
    p = git(root, "tag", "--list", "spec/v*", "--sort=-v:refname")
    return (p.stdout.split() or [None])[0] if p.returncode == 0 else None


def path_of(root: pathlib.Path, feature: str) -> pathlib.Path:
    name = re.sub(r"[^\w.-]+", "-", feature).strip("-.")
    if not name:
        raise SystemExit(f"feature の名前が使えない: {feature!r}")
    return root / LOCKS / f"{name}.json"


def now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def uts_of(root: pathlib.Path, g, files) -> list[dict]:
    """確定するファイルの中の UT と部品。番号の書き方は単体テスト仕様に合わせる（仕様に無ければ 3 桁）。"""
    from stacks import stack                      # YAML を読むので、hooks からは呼ばない
    names = stack.units(root, g.d)[2]
    found = {u for f in files if (root / f).is_file() for u in g.units(f, (root / f).read_text(encoding="utf-8", errors="replace"))}
    return [{"id": i, "component": c} for i, c in sorted((names.get(n, f"UT-{n:03}"), c) for n, c in found)]


def owned(root: pathlib.Path, g, feature: str, files: list[str], locks: dict, named: list[str]) -> tuple[list[str], str]:
    """(この機能の一覧に載せるファイル, 載せなかったほかの機能の分の知らせ)。どの機能の物か読めないテストがあれば、載せずに止める。"""
    if bad := [f for f in named if f not in files]:
        raise SystemExit(f"--with のファイルが無い・ほかの一覧にある・確定の対象でない: {', '.join(bad)}")
    if not any((root / "specs/features").rglob("*.feature")):
        return files, ""                          # 機能を見分ける元が無い
    import lock_scope                             # YAML を読むことがあるので、hooks からは呼ばない
    got = lock_scope.split(root, feature, files, locks, g, named)
    from lock_release import quoted
    lock_by = "uv run python tools/test_lock.py lock --feature "
    contract = set(contract_files(root))
    if got.known and (stop := [f for f in got.unknown if f in contract]):                 # 機能の名前でない一覧（共通の試験）には、決まらない物を載せる
        rest = "".join(f" --with {quoted(f)}" for f in stop)
        raise SystemExit(f"どの機能のテストか読めないので確定しない: {', '.join(stop)}。フォルダの名前（tests/unit/<機能>/）にも、シナリオの結び付けにも、UT の番号の受け持ちにも当たらない。次のどれかを打つ\n"
                         f"  {feature} のために書いた物: {lock_by}{quoted(feature)}{rest}\n"
                         f"  ほかの機能の物: {lock_by}<その機能>{rest}（その後で、もう一度 {feature} を確定する）\n"
                         f"  どの機能の物でもない共通の試験: {lock_by}shared-parts{rest}（同じく）")
    told = "".join(f"\n載せなかった（{n} のテスト）: {', '.join(fs)}。確定するときは test_lock.py lock --feature {quoted(n)}" for n, fs in sorted(got.others.items()))
    if got.unknown:
        told += (f"\nどの機能の物か決まらないので、この一覧に載せた: {', '.join(got.unknown)}。ほかの機能の物と分かっていれば、commit の前に一覧を元に戻し、"
                 f"先に {lock_by}<その機能> --with <ファイル> を打つ")
    return got.mine + got.unknown, told


def lock(root: pathlib.Path, feature: str, named: list[str] | None = None) -> str:
    path, g = path_of(root, feature), own(root)
    locks, bad = load(root)
    if bad:
        raise SystemExit(f"確定の一覧が読めない: {', '.join(bad)}")
    mine = locks.get(path.stem)
    others = {f for n, d in locks.items() if n != path.stem for f in d["files"]}
    files = {}
    if mine and not mine.get("unlocked"):
        changed = [f for f, sha in mine["files"].items() if not (root / f).is_file() or digest(root / f) != sha]
        if changed:
            raise SystemExit("確定したテストが変わっているので確定し直さない（仕様の改訂なら先に unlock）: " + ", ".join(changed))
        files = dict(mine["files"])
    wanted = set(mine["files"]) if mine and mine.get("unlocked") else set()
    shared = {f for f in others if g and g.kind(f) == "control"}          # 走り方のファイルは、どの部品の確定にも全部の分を入れる
    added = [f for f in lock_files(root) if f not in files and (f in wanted or f not in others or f in shared)]
    fresh, told = owned(root, g, feature, [f for f in added if f not in wanted | shared], locks, named or [])
    added = [f for f in added if f in wanted | shared or f in fresh]
    files.update({f: digest(root / f) for f in added})
    held = held_files(locks)
    if (bad := [f for f in added if f not in wanted | shared and any(affects(f, t) or g and g.affects(f, t) for t in held)]) and (
            bad := [f for f in bad if f not in released(root)]):
        raise SystemExit(f"確定したテストに効くファイルが増えているので確定しない（消すか、下の階層の新しいディレクトリに置く）: {', '.join(bad)}")
    if not files or (mine is None and not (set(added) - shared) & set(contract_files(root))):
        raise SystemExit("確定するテストが無い（" + ("作り方の定義の契約の試験と tests/steps" if g else "tests/steps・tests/unit・src/web の画面の単体の試験") + "に、どの一覧にも無いファイルが無い）" + told)
    removed = sorted(wanted - set(files))
    doc = {"feature": feature, "spec": latest_spec(root), "locked_at": now(), "unlocked": None,
           "files": dict(sorted(files.items()))}
    if g:
        doc["uts"] = uts_of(root, g, files)
        if any(g.kind(f) == "test" and g.component(f) and not g.given(f) for f in set(added) - shared) and not doc["uts"]:
            raise SystemExit("足した契約の試験に UT の番号が読めないので確定しない（試験の名前に UT-001 の形で書く。違う形なら定義の unit_id に書く）")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    msg = f"{path.relative_to(root).as_posix()}: {len(files)} ファイルを確定した（足した {len(added)}）"
    return msg + (f"。無くなった: {', '.join(removed)}" if removed else "") + told


def released(root: pathlib.Path) -> set[str]:
    """人の承認で外したファイル。ほかのテストに効く補助のファイルでも、確定し直せる。"""
    import lock_release
    ref = lock_release.main_ref(root)
    return {f for r in lock_release.approvals(root, ref) for f in r["files"]} if ref else set()


def release(root: pathlib.Path, path: pathlib.Path, d: dict, why: str) -> str:
    """main に入った人の承認にあるテストだけを、一覧から外す。"""
    import lock_release as R
    ref = R.main_ref(root)
    rows = R.approvals(root, ref) if ref else []
    gone = [f for f, sha in d["files"].items() if R.covers(root, rows, path.stem, f, sha)]
    if not gone:
        raise SystemExit(f"{why}。" + (f"{ref} の {R.FILE} に、この一覧の今のテストを外す承認も無い" if ref else "origin/main が読めないので、承認も確かめられない")
                         + f"。{R.RULE}（作業の枝の記録は数えない）。申し出る: {R.ASK.format(d.get('feature') or path.stem)}")
    d["files"] = {f: sha for f, sha in d["files"].items() if f not in gone}
    if "uts" in d and (g := own(root)):
        d["uts"] = uts_of(root, g, d["files"])
    path.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return f"{path.name} から、承認のある {len(gone)} 件を外した: {', '.join(gone)}。直して lock し直す（確定し直すまで実装を変えない）"


def unlock(root: pathlib.Path, feature: str) -> str:
    path = path_of(root, feature)
    d = load(root)[0].get(path.stem)
    if d is None:
        raise SystemExit(f"確定の一覧が無い・読めない: {path.name}")
    import lock_release as R
    old, new = R.locked_at(root, R.main_ref(root), path.stem, d), latest_spec(root)       # 一覧の版の欄は手で書けるので、履歴から求め直す
    if not old or not new or old == new:
        return release(root, path, d, f"凍結した仕様の版が変わっていないので解けない（確定したときの版 {old} / 今 {new}）")
    diff = git(root, "diff", "--quiet", old, new, "--", "specs/")
    if diff.returncode != 1:
        return release(root, path, d, f"{old} と {new} で specs/ の差が確かめられないので解けない")
    d["unlocked"] = {"at": now(), "spec": new}
    path.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return f"{path.name} を解いた（{old} → {new}）。外せるようになった試験 {len(d['files'])} 件: {R.names(d['files'])}。変わった UT・シナリオ（tools/impact.py --from {old}）だけを直して、lock し直す"


def spec_revised(root: pathlib.Path, old: str | None, new: str | None) -> bool:
    """凍結の版が新しくなり、2 つの版で specs/ に差があるか（解いて確定し直してよい改訂の跡）。"""
    nums = [re.fullmatch(r"spec/v(\d+(?:\.\d+)*)", str(v)) for v in (old, new)]
    if not all(nums) or [int(x) for x in nums[1][1].split(".")] <= [int(x) for x in nums[0][1].split(".")]:
        return False
    for tag in (old, new):
        if git(root, "rev-parse", "-q", "--verify", f"refs/tags/{tag}").returncode != 0:   # CI の浅い checkout はタグを持たない
            git(root, "fetch", "-q", "--no-tags", "--depth=1", "origin", f"+refs/tags/{tag}:refs/tags/{tag}")
    return git(root, "diff", "--quiet", old, new, "--", "specs/").returncode == 1


def synced(root: pathlib.Path, rel: str) -> bool:
    """汎用版の同期が持つファイルで、中身が同期の記録（.harness/lock.yaml）の指紋と同じか。"""
    path, record = root / rel, root / ".harness/lock.yaml"
    if rel not in SYNCED or not path.is_file() or not record.is_file():
        return False
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    return bool(re.search(rf"^\s*{re.escape(rel)}:\s*['\"]?{sha}\b", record.read_text(encoding="utf-8"), re.M))


def changed_since(root: pathlib.Path, ref: str, told: list[str] | None = None) -> list[tuple[str, str]]:
    """ref の一覧と今の一覧を比べる（PR の CI）。一覧が消えた・載っていたファイルの指紋が変わった・行が消えた分を返す。
    通すのは、仕様の改訂で確定し直した一覧・汎用版の同期が書き換えた分・ref（main）に入った人の承認にある分だけ。
    承認の記録（tools/lock_release.py）は、この PR で足した行を数えず、形の誤りもここで言う。改訂で変わった試験の名前は told に入れる（止めない）。"""
    p = git(root, "ls-tree", "-z", "--name-only", ref, "--", f"{LOCKS}/")    # -z: 日本語の名前を引用符で包ませない
    if p.returncode != 0:
        return [(LOCKS, f"{ref} が読めないので、一覧が変わっていないか確かめられない")]
    now_locks, out = load(root)[0], []
    if (root / UNLOCKS).is_file():
        import lock_release as R
        out += [(UNLOCKS, bad) for bad in R.working(root)[1]]
    behind = git(root, "merge-base", "--is-ancestor", ref, "HEAD").returncode == 1
    hint = f"（この枝は {ref} より古い。先に {ref} を取り込む: ほかの人が足した一覧も、外したように見える）" if behind else ""
    same = set()                          # この枝で変えていない一覧
    for f in p.stdout.split("\0"):
        if not f.endswith(".json"):
            continue
        name = pathlib.PurePosixPath(f).stem
        new = now_locks.get(name) if (root / f).is_file() else {"files": {}}
        if new is None:
            continue                      # 読めない一覧は problems() が出す
        try:
            old = json.loads(git(root, "show", f"{ref}:{f}").stdout)
            moved = {r: sha for r, sha in old["files"].items() if new["files"].get(r) != sha and not (new["files"] and synced(root, r))}
        except (ValueError, KeyError, TypeError, AttributeError):
            out.append((f, f"{ref} の一覧が読めない"))
            continue
        if {**old, "files": 0} == {**new, "files": 0} and not moved and set(new["files"]) == set(old["files"]):
            same.add(name)
        if moved:
            import lock_release as R
            there = (root / f).is_file()
            stop, tell = R.compare(root, ref, name, old, new if there else None, moved)
            if stop:
                out.append((f, ("" if there else f"{ref} にあった確定の一覧が無い。") + stop + hint))
            if tell and told is not None:
                told.append(tell)
    for name in sorted(set(now_locks) - same):
        import lock_release as R
        if why := R.stale(root, ref, name, now_locks[name]):
            out.append((f"{LOCKS}/{name}.json", why + hint))
    return out


def rehash(root: pathlib.Path, before: dict[str, str]) -> list[str]:
    """汎用版の同期が書き換えたファイル（before は当てる前の指紋）のうち、一覧と同じだったものの指紋を今の中身にする。"""
    changed = []
    for name, d in load(root)[0].items():
        hit = [f for f, sha in d["files"].items() if before.get(f) == sha and (root / f).is_file() and digest(root / f) != sha]
        if hit:
            d["files"].update({f: digest(root / f) for f in hit})
            path = root / LOCKS / f"{name}.json"
            path.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            changed.append(f"{LOCKS}/{name}.json")
    return changed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[1])
    ap.add_argument("command", choices=["lock", "unlock", "check"])
    ap.add_argument("--feature")
    ap.add_argument("--with", dest="named", action="append", default=[], metavar="ファイル", help="lock で、どの機能の物か読めないテストを、この機能の物だと名指しする")
    ap.add_argument("--require-all", action="store_true", help="check で、確定していない契約のテストもエラーにする")
    ap.add_argument("--base", help="check で、この ref の一覧から消えた・指紋が変わった分も見る")
    a = ap.parse_args()
    root = a.root.resolve()
    try:
        own(root)
    except MemoryError:
        raise
    except Exception as e:                        # 定義の道具は標準の部品だけで読む。落ちたら、確定も検査も通さない
        print(f"test_lock: 作り方の定義が使えない: {e}", file=sys.stderr)
        return 2
    if a.command != "check":
        if not a.feature:
            ap.error(f"{a.command} には --feature が要る")
        print(lock(root, a.feature, a.named) if a.command == "lock" else unlock(root, a.feature))
        return 0
    rows = problems(root)
    if a.base:
        told: list[str] = []
        rows += changed_since(root, a.base, told)
        print("".join(x + "\n" for x in told), end="")
        if (root / UNLOCKS).is_file():
            import lock_release as R
            print("".join(x + "\n" for x in R.notices(root, a.base)), end="")
    if a.require_all:
        rows += [(f, "確定していない（test_lock.py lock --feature <名前>）") for f in unlisted(root)]
    for where, msg in rows:
        print(f"{where}: {msg}")
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
