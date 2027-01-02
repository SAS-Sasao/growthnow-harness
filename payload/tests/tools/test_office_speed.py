"""PowerPoint の部品の読み方を速くしても、答えが元と同じこと（tools/office_speed.py）。"""
import sys

import office_speed
import pytest
import render_slides
from lxml import etree
from pptx import Presentation
from pptx.oxml.ns import _nsmap
from pptx.oxml.xmlchemy import BaseOxmlElement

ASKED = ("./*[1]", "./*[1]/p:nvPr/p:ph", "//@id", "count(./*)", "string(./*[1]/p:cNvPr/@name)", "./p:sp | ./p:pic", "./a:無い")


def test_生成器を読み込むと_速い読み方になっている():
    assert BaseOxmlElement.xpath is office_speed.xpath and render_slides.SP


def test_名前の読み替えも_部品の中の全部の所で覚えておき_答えは同じ():
    from pptx.oxml import ns
    users = {name: m for name, m in sys.modules.items() if name.startswith("pptx.") and hasattr(m, "qn")}
    assert {"pptx.oxml.xmlchemy", "pptx.shapes.shapetree"} <= set(users)   # 呼ぶ回数の多い 2 つ
    assert [name for name, m in users.items() if m.qn is not office_speed.qn] == []
    for tag in ("p:sp", "a:t", "r:id", "xml:lang"):
        assert office_speed.qn(tag) == ns.NamespacePrefixedTag(tag).clark_name
    with pytest.raises(KeyError):
        office_speed.qn("zz:sp")


@pytest.mark.parametrize("expr", ASKED)
def test_どの要素でも_元の読み方と同じ答えを返す(expr):
    prs = Presentation(str(render_slides.TEMPLATE))
    seen = 0
    for part in [*prs.slide_layouts][:3]:
        for el in part.element.iter():
            if isinstance(el, BaseOxmlElement):
                want = etree._Element.xpath(el, expr, namespaces=_nsmap)
                got = el.xpath(expr)
                assert type(got) is type(want) and got == want
                seen += 1
    assert seen > 100


def test_書き方の誤りは_元と同じく例外になる():
    el = Presentation(str(render_slides.TEMPLATE)).slide_master.element
    with pytest.raises(etree.XPathError):
        el.xpath("./*[")
    with pytest.raises(etree.XPathError):
        el.xpath("./zz:sp")


def test_速くする部品を直しても_スライドの指紋は変わらない():
    """見た目に効かないので、案件の PowerPoint を古い扱いにしない。"""
    used = render_slides.FP.reachable(render_slides.pathlib.Path(render_slides.__file__).parent, "render_slides")
    assert "office_speed" not in used and "office_speed" not in used.get("slide_points", "")
