"""pdf_guard — PDF と絵の部品（pymupdf）の呼び出しで、OS 側の失敗を Python の例外にする。

    with pdf_guard.guard():      # 関数の全体なら @pdf_guard.guard()
        doc = pymupdf.open(path)

pymupdf はメモリーを取れないときも、書き出せないときも、自前の例外（FzErrorSystem）を出す。MemoryError の仲間でも OSError の
仲間でもないので、「絵を読めないときは絵なし」の広い受け止めが拾うと、絵の欠けた成果物が黙ってできる。メモリー不足は
MemoryError（並べて作っている冊は 1 本でやり直す。tools/book_pool.py）、ほかは OSError にする。
壊れた絵・無い絵の例外はそのまま通す。
"""
from __future__ import annotations

import contextlib
import sys


@contextlib.contextmanager
def guard():
    try:
        yield
    except MemoryError:
        raise
    except Exception as e:
        lib = sys.modules.get("pymupdf")
        if lib is None or not isinstance(e, lib.mupdf.FzErrorSystem):
            raise
        raise (MemoryError if "alloc" in str(e) else OSError)(str(e)) from e
