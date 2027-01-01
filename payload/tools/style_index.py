"""style_index — Excel のブックの体裁の一覧。openpyxl の一覧と同じ並び・同じ番号のまま、同じ中身を早く見つける。

tools/doc_style.py の quick_styles が、作るブックの一覧をこれに替える。openpyxl を読むので、Excel を作るときだけ読み込む。
"""
from __future__ import annotations

import operator

from openpyxl.descriptors.serialisable import Serialisable
from openpyxl.utils.indexed_list import IndexedList

_FIELDS: dict[type, object] = {}   # 体裁の種類 → 中身の項目を 1 度に取り出す関数


def _style_key(v) -> tuple:
    """体裁 1 つの中身（入れ子の色と線を含む）。openpyxl の一覧が見る項目と同じ物を、文字に直さずに並べる。"""
    get = _FIELDS.get(v.__class__)
    if get is None:
        names = (*v.__attrs__, *v.__elements__)
        get = _FIELDS[v.__class__] = operator.attrgetter(*names) if len(names) > 1 else lambda x: tuple(getattr(x, n) for n in names)
    return (v.__class__, *[_style_key(x) if isinstance(x, Serialisable) else tuple(x) if x.__class__ is list else x for x in get(v)])


class StyleIndex(IndexedList):
    """ブックの体裁の一覧。並びと番号は openpyxl の一覧のまま、同じ中身を 2 度目から早く見つける。
    openpyxl はセルに体裁を入れるたびに中身を文字に直して 2 回ずつ比べ、Excel を作る時間の半分を使っていた。
    入れた体裁は書き換えない（変えたいときは新しく作る）。書き換えた物の番号は、openpyxl の一覧でも決まらない。"""

    def __init__(self, iterable=None):
        super().__init__(iterable)
        self._seen: dict[tuple, int] = {}

    def add(self, value):
        key = _style_key(value)
        at = self._seen.get(key)
        if at is None:
            at = self._seen[key] = super().add(value)
        return at
