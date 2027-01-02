"""office_speed — PowerPoint の部品（python-pptx）の、同じ答えを何度も組み立て直す 2 か所を、1 回だけにする。

- XPath: 図形の名前や位置を読むたびに、同じ式を組み立て直していた（1 つの案件の 4 冊で 15 万回）
- 名前の読み替え（`p:sp` → `{…}sp`）: 子の要素を探すたびに、同じ文字から作り直していた（同じく 200 万回）

組み立てた物を覚えておくだけで、答えと出来上がりのファイルは元と同じである（tests/tools/test_office_speed.py）。
読み込むと効く。スライドの生成器（tools/render_slides.py）は tools/slide_points.py を通して読み込む。
"""
from __future__ import annotations

import functools
import sys

import pptx  # noqa: F401  （下で、読み込み済みの部品の中を見る）
from lxml import etree
from pptx.oxml import ns
from pptx.oxml.xmlchemy import BaseOxmlElement


@functools.lru_cache(maxsize=512)
def _compiled(expr: str) -> etree.XPath:
    return etree.XPath(expr, namespaces=ns._nsmap)


def xpath(self, xpath_str: str):
    """BaseOxmlElement.xpath の代わり。"""
    return _compiled(xpath_str)(self)


def _install(slow) -> object:
    fast = functools.lru_cache(maxsize=4096)(slow)
    for name, module in list(sys.modules.items()):   # 部品の中では、それぞれのファイルが名前で取り込んでいる
        if name.startswith("pptx.") and getattr(module, "qn", None) is slow:
            module.qn = fast
    return fast


BaseOxmlElement.xpath = xpath
qn = _install(ns.qn)
