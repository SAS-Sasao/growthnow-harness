"""書く場所を、案件の作り方の定義（tools/stacks/guards.py）から引く。標準ライブラリだけで動く。

定義が場所を決めるのは DEFINED の 3 つの担当だけ。ほかの担当と、定義の無い案件は policy.json の表のまま。
_common.py には足さない（同期は案件が変えた _common.py を残すので、新しい hook が読み込みで落ちる）。"""
import pathlib

from _common import deny, match, policy, test_locks

DEFINED = ("implementer", "test-writer", "env-engineer")
WHO = {"implementer": "実装の担当", "test-writer": "試験の担当", "env-engineer": "環境の担当"}


def definition(base: pathlib.Path, unknown=lambda: True):
    """定義の読み手。定義が無ければ None。使えなければ止める（同梱の表に落とすと、守りが外れる）。
    書かないコマンドで読むときは unknown（知らない実行か）を渡し、読むだけのコマンドと汎用版の道具は止めない。"""
    try:
        return test_locks().own(base)
    except Exception as e:
        if not unknown():
            return None
        deny(f"作り方の定義が使えないので書かない（{e}）。設計の担当が定義を直し、uv run python tools/stacks/stack.py compile を打つ")


def table(agent: str, path: str) -> bool:
    """担当の表（policy.json）に当たるか。"""
    return match(path, policy()["agents"][agent])


def place_reason(g, agent: str, path: str, shown: str = "") -> str:
    at, by = g.d.place(path), g.writer(path, lambda a, p: False)
    kinds = "・".join(f"{c} の {k}" for c, k in at.claims) or "どの分類にも当たらない"
    return (f"{agent} は {shown or path} を書けない（作り方の定義で {kinds}。" + (f"書くのは{WHO[by]} {by}" if by else "どの担当も手で書かない") +
            "）。置き場所は uv run python tools/stacks/stack.py classify で確かめる")
