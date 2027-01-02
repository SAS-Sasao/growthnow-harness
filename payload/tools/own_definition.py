"""own_definition — 案件が自分の作り方の定義を持つかを見て、持てばその読み手を返す。標準の部品だけで書く（hooks も読む）。

test_lock.py と別のファイルに置く。同期は、案件が変えた test_lock.py を前の版のまま残すので、そこに足した名前は hooks から使えないことがある。"""
import os
import pathlib
import sys

DEFINITIONS = tuple(f"docs/02-design/00-architecture/build-definition.{x}" for x in ("yaml", "yml", "json"))      # どれかがあれば tools/stacks/ が読む


def own(root: pathlib.Path, rules: pathlib.Path | None = None):
    """案件が作り方の定義を持てば、それで答える読み手（tools/stacks/guards.py の Guards）。無ければ None（今までの決めで動く）。
    使えない定義（古い・壊れた・名前の誤り）は例外にする（呼ぶ側は止める側に倒す）。
    rules は定義を読む根（守りの hook だけが渡す。人が最後に認めた版の置き場）。"""
    if not any(os.path.lexists((rules or root) / d) for d in DEFINITIONS):
        return None
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    from stacks import guards
    return guards.load(root, rules)
