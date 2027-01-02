"""契約の試験の番号（UT）を、試験と実装の文から読む。守りも読むので、標準の部品だけで書く。言語の名前はここに書かない（試験が止める）。"""
from __future__ import annotations

import re

import id_shapes

# 行の頭にある注記。閉じる印が同じ行にあれば閉じる所までだけを除き、後ろは読む。閉じる印が無ければ行の終わりまで（#[ で始まる行は属性）
_CLOSED = r"(?:/\*.*?\*/|\*/|\*(?!/).*?\*/|<!--.*?-->)"
REMARK = re.compile(rf"^[ \t]*(?:{_CLOSED}[ \t]*)*(?:(?://|#(?!\[)|\*|/\*|--|<!--).*)?", re.M)


class Numbers:
    """部品の試験の番号の読み方。"""

    def __init__(self, c: D.Component):
        self.told = bool(c.data.get("unit_id"))                                                     # 定義に番号の形が書いてある
        unit = f"(?:{c.data.get('unit_id') or id_shapes.UT_IN_CODE})"
        self.anywhere, self.hint = re.compile(unit), "" if c.data.get("unit_id") else "ut"      # hint の無い文は正規表現に掛けない（速くするため）
        self.forms = [re.compile(x) for x in (
            rf"(?<![\"'`])[\"'`]{unit}",                                                       # 題と表示の名前: 引用符か逆引用符の直後
            rf"(?<![A-Za-z0-9_])(?:def|func?|fun|fn|function|sub)\s+(?:\([^()\n]*\)\s*)?\w*?{unit}",       # 関数を作る語の後の名前
            rf"(?<![A-Za-z0-9_])(?:[Tt]est\w*?|\w*_)?{unit}\w*\s*\(",                          # 型の後の名前と括弧。途中で始まる名前（defaultUT1）は読まない
            rf"\(\s*\w+\s*,\s*(?:\w*_)?{unit}\w*\s*\)\s*\{{",                                  # 組の名前と試験の名前を渡して中身を書く形
            *([rf"(?m)^[ \t]*(?:\d{{6}}[ \t]+)?{unit}"] if self.told else []))]                     # 行の頭の題（6 桁の行番号の後も）。形を書いた部品だけ

    @staticmethod
    def _read(shape: re.Pattern, text: str) -> set[int]:
        return {int(m[1]) for m in shape.finditer(text) if m[1] and m[1].isdecimal()}

    def all(self, text: str) -> set[int]:
        return self._read(self.anywhere, text) if self.hint in text.lower() else set()

    def stated(self, text: str) -> set[int]:
        """注記の行を除いた、どこかにある番号（細部の試験で使う）。"""
        return self.all(REMARK.sub("", text))

    def titled(self, text: str) -> set[int]:
        """契約の試験のファイルの番号。定義に番号の形（unit_id）を書いた部品では、題の書き方を問わず、注記の外の番号を全部読む。

        題を行の頭や表に書く技術は、書き方を数え上げられない。余分に読んだ番号は「走っていない」で止まるので、見落とす側には倒れない。"""
        return self.stated(text) if self.told else self.named(text)

    def named(self, text: str) -> set[int]:
        """題の頭か関数の名前の形で出た番号だけ（実装で使う。注記・途中の文字・ただの呼び出しは読まない）。"""
        return set().union(*(self._read(x, REMARK.sub("", text)) for x in self.forms)) if self.all(text) else set()
