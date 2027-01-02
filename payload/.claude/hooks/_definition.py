"""書く場所を、案件の作り方の定義（tools/stacks/guards.py）から引く。標準ライブラリだけで動く。

定義が場所を決めるのは DEFINED の 3 つの担当だけ。ほかの担当と、定義の無い案件は policy.json の表のまま。
_common.py と tools/test_lock.py には足さず、足した名前も求めない（同期は案件が変えたファイルを前の版のまま残すので、新しい hook が読み込みで落ちる）。"""
import hashlib
import os
import pathlib
import sys

import after_bash
from _common import HOOKS, RECORD, deny, match, policy, record_git, test_locks

DEFINED = ("implementer", "test-writer", "env-engineer")
WHO = {"implementer": "実装の担当", "test-writer": "試験の担当", "env-engineer": "環境の担当"}

NAMES = tuple(f"docs/02-design/00-architecture/build-definition.{x}" for x in ("yaml", "yml", "json"))      # tools/own_definition.py の DEFINITIONS と同じ（試験が比べる）
ENTRY = "script/gn"                       # 部品の入口の置き場（tools/stacks/definition.py の ENTRY と同じ）


def rules(base: pathlib.Path) -> pathlib.Path:
    """決まりのファイル（作り方の定義・確定の一覧）を読む根。違いが残っている間も、人が最後に認めた版で決める。"""
    return pathlib.Path(after_bash.view(str(base)))


def defined(base: pathlib.Path) -> bool:
    """案件が自分の作り方の定義を持つか（壊れた物・名前の違う写しも「持つ」と見る）。"""
    return any(os.path.lexists(rules(base) / n) for n in NAMES)


def own(base: pathlib.Path):
    """定義の読み手。無ければ None（道具を 1 つも読まない）。使えなければ例外。"""
    if not defined(base):
        return None
    sys.path.insert(0, str(HOOKS.parent.parent / "tools"))
    import own_definition
    g = own_definition.own(base, rules(base))
    if not hasattr(test_locks(), "own"):
        from stacks.definition import DefinitionError
        raise DefinitionError("tools/test_lock.py が前の版で、定義の試験を確定できない。/sync-projects の差分を取り込む")
    return g


def entry_changed(base: pathlib.Path, record: pathlib.Path | None = None, past: bool = False) -> str | None:
    """base の入口の置き場所が main の記録（人が承認した物）と違えば、その 1 つ。同じなら None。
    record は記録を読む案件。base が別の場所に作った写しなら、写しの側の記録は信じず、元の案件を渡す。
    past なら、main が前に指した版の置き場所と丸ごと同じ物も通す（確定した時の赤を見直す時だけ）。版をまたいだ混ぜ合わせは通さない。
    Git の差分は使わない。索引の印（assume-unchanged など）や、比べる前に中身を替える設定で、違いが消えるため。"""
    record = record or base
    want = entry_tree(record, RECORD)
    if want is None:
        return "main の記録が読めない"
    size = len(next(iter(want.values()))[1]) if want else 40
    have, top = {}, base / ENTRY
    if top.is_symlink() or top.parent.is_symlink():
        return f"{ENTRY}（リンク）"
    for at, dirs, names in os.walk(top):
        for n in [*names, *[d for d in dirs if os.path.islink(os.path.join(at, d))]]:
            p = pathlib.Path(at) / n
            link = p.is_symlink()
            data = os.fsencode(os.readlink(p)) if link else p.read_bytes()
            number = (hashlib.sha256 if size == 64 else hashlib.sha1)(b"blob %d\0" % len(data) + data).hexdigest()
            have[p.relative_to(base).as_posix()] = ("120000" if link else "100755" if p.stat().st_mode & 0o100 else "100644", number)
    if want != have and past:                                       # --first-parent: PR の途中だけにあった版は、承認されていない
        older = record_git(record, "rev-list", "--first-parent", RECORD, "--", ENTRY) or ""
        if any(entry_tree(record, commit) == have for commit in older.split()):
            return None
    return next((p for p in sorted({*want, *have}) if want.get(p) != have.get(p)), None)


def entry_tree(record: pathlib.Path, commit: str) -> dict | None:
    """その時点の、入口の置き場所の中身（場所 → 実行の印と中身の番号）。読めなければ None。"""
    rows = record_git(record, "ls-tree", "-r", "-z", commit, "--", ENTRY)
    if rows is None:
        return None
    return {path: (head.split()[0], head.split()[2]) for head, _, path in (row.partition("\t") for row in rows.split("\0") if row)}


def definition(base: pathlib.Path, unknown=lambda: True):
    """定義の読み手。定義が無ければ None。使えなければ止める（同梱の表に落とすと、守りが外れる）。
    書かないコマンドで読むときは unknown（知らない実行か）を渡し、読むだけのコマンドと汎用版の道具は止めない。"""
    try:
        return own(base)
    except Exception as e:
        if not unknown():
            return None
        deny(f"作り方の定義が使えないので書かない（{e}）。system-architect が定義を直し、uv run python tools/stacks/stack.py compile を打つ")


def table(agent: str, path: str) -> bool:
    """担当の表（policy.json）に当たるか。"""
    return match(path, policy()["agents"][agent])


def place_reason(g, agent: str, path: str, shown: str = "") -> str:
    at, by = g.d.place(path), g.writer(path, lambda a, p: False)
    kinds = "・".join(f"{c} の {k}" for c, k in at.claims) or "どの分類にも当たらない"
    return (f"{agent} は {shown or path} を書けない（作り方の定義で {kinds}。" + (f"書くのは{WHO[by]} {by}" if by else "どの担当も手で書かない") +
            "）。置き場所は uv run python tools/stacks/stack.py classify で確かめる")
