import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))


def graded(results, release=None):
    """道具の check() が返す [(level, code, [where,] msg)] を、優先度の表（check_levels）の重さにする。
    案件の残す理由・ゲートの記録は読まない。"""
    import check_levels
    return check_levels.grade_results(results, release, pathlib.Path("/no-such-project"))
