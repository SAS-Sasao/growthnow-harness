"""画面の単体の試験の見分け。決まりは tools/test_lock.py の is_web_test・web_tests。
同期は、案件が変えた test_lock.py を前の版のまま残す。前の版にこの名前が無ければ、担当の表（policy.json の test-writer。test_lock.py の WEB_TESTS と同じ並び）で見る。"""
import fnmatch
import os
import pathlib

from _common import policy, test_locks

WEB, MADE, LOOSE = "src/web", ("dist", "coverage"), "node_modules"      # test_lock.py の WEB・WEB_MADE・WEB_LOOSE と同じ


def _named(path: str) -> bool:
    parts = path.split("/")
    globs = [g for g in policy()["agents"]["test-writer"] if g.startswith(WEB + "/")]
    return any(fnmatch.fnmatchcase(path, g) for g in globs) and LOOSE not in parts and parts[2] not in MADE


def is_web_test(path: str) -> bool:
    return getattr(test_locks(), "is_web_test", _named)(path)


def web_tests(base: pathlib.Path) -> list[str]:
    if hasattr(test_locks(), "web_tests"):
        return test_locks().web_tests(base)
    out = []
    for at, dirs, names in os.walk(base / WEB):
        dirs[:] = [d for d in dirs if d != LOOSE and not d.startswith(".")]
        out += [p for n in names if _named(p := (pathlib.Path(at) / n).relative_to(base).as_posix())]
    return sorted(out)
