"""続きのある表の行の割り方（tools/render_slides.py の split_rows と short_splits）。

続きのある表は、切れ目の前後にそれぞれ 3 行以上を残す（backlog 337）。1〜2 行だけが前の枚の下や次の枚に残ると読みにくい。
下限は、組版の孤立行・寡婦行の制御（CSS の orphans / widows、Word の「改ページ時 1 行残して段落を区切らない」）を表の行に当てたもの。"""
import itertools
import re

import pytest

pptx = pytest.importorskip("pptx")
from pptx import Presentation  # noqa: E402
from pptx.util import Inches  # noqa: E402

import render_slides as rs  # noqa: E402


def _brute(hts, room, first, can_skip):
    """全部の割り方から、下限に足りない行の数が最も少なく、その中で枚の数が最も少ないものの (不足, 枚数) を返す。"""
    n, best = len(hts), None
    for k in range(n):
        for cuts in itertools.combinations(range(1, n), k):
            edges = [0, *cuts, n]
            chunks = [hts[a:b] for a, b in zip(edges, edges[1:])]
            for skip in ([False, True] if can_skip else [False]):
                all_ = ([[]] if skip else []) + chunks
                ok = all(not c or len(c) == 1 or sum(c) <= (first if i == 0 else room) for i, c in enumerate(all_))
                if not skip and can_skip and (hts[0] > first or (len(chunks) > 1 and len(chunks[0]) < rs.MIN_ROWS)):
                    ok = False   # 図の下には、下限の行数が入るときだけ置き始める
                if skip and len(chunks[0]) > 1 and sum(chunks[0]) > room:
                    ok = False
                if not ok:
                    continue
                split = len(all_) > 1 and len(chunks) > 1
                key = (sum(max(0, rs.MIN_ROWS - len(c)) for c in chunks) if split else 0, len(all_))
                best = key if best is None or key < best else best
    return best


def _score(sizes):
    body = [s for s in sizes if s]
    return (sum(max(0, rs.MIN_ROWS - s) for s in body) if len(body) > 1 else 0, len(sizes))


def test_下限は_3_行():
    assert rs.MIN_ROWS == 3


@pytest.mark.parametrize("hts,room,first,can_skip,want", [
    ([1] * 5, 10, None, False, [5]),                 # 1 枚に入る表は分けない
    ([1] * 13, 6, None, False, [6, 4, 3]),           # 最後に 1 行だけ残さず、前の枚から回す
    ([1] * 8, 7, None, False, [5, 3]),
    ([1] * 7, 10, 1, True, [0, 7]),                  # 図の下に 1 行しか入らなければ、次の枚の頭から
    ([1] * 7, 10, 2, True, [0, 7]),
    ([1] * 12, 10, 4, True, [4, 8]),                 # 図の下に下限の行数が入れば、そこから始める
    ([1] * 14, 10, 2, True, [0, 10, 4]),
    ([1] * 5, 3, None, False, [3, 2]),               # 下限を両側に置けないときは、足りない行が最も少ない形
    ([4] * 5, 9, None, False, [2, 2, 1]),            # 高い行: 1 枚に 2 行しか入らない。枚は増やさない
])
def test_割り方(hts, room, first, can_skip, want):
    assert rs.split_rows(hts, room, first=first, can_skip=can_skip) == want


def test_塊で動かすときは_表の行の数で下限を数える():
    """見出しの行と章の行の塊（2 行ずつ）: 最後の枚が 1 塊 2 行だけなら、前の枚の塊を回す。"""
    assert rs.split_rows([2] * 5, 8, weights=[2] * 5) == [3, 2]
    assert rs.split_rows([2] * 5, 8, weights=[1] * 5) != [4, 1]
    assert rs.split_rows([3, 3, 3, 2], 9, weights=[4, 4, 4, 2]) == [2, 2]


def test_全部の割り方と比べて最も良い():
    import random
    rnd = random.Random(337)
    for _ in range(600):
        hts = [rnd.choice([1, 1, 1, 2, 3, 5]) for _ in range(rnd.randint(1, 9))]
        room = rnd.randint(3, 10)
        can_skip = rnd.random() < 0.5
        first = rnd.randint(1, room) if can_skip else None
        sizes = rs.split_rows(hts, room, first=first, can_skip=can_skip)
        assert sum(sizes) == len(hts), (hts, room, first, sizes)
        assert _score(sizes) == _brute(hts, room, first if first is not None else room, can_skip), (hts, room, first, can_skip, sizes)


def _deck():
    prs = Presentation(str(rs.TEMPLATE))
    for sid in list(prs.slides._sldIdLst):
        prs.part.drop_rel(sid.rId)
        prs.slides._sldIdLst.remove(sid)
    return prs, rs.Deck(prs, "DOC-XNN", "文書の名前")


def _rows(n):
    return [[f"項目 {i}", "中身"] for i in range(n)]


def _per_page():
    return len(rs.paged_table(_deck()[1], "数える", ["項目", "中身"], _rows(200))[0].shapes[-1].table.rows) - 1


def test_長い表は最後の枚に_1_行だけ残さない():
    n = _per_page() * 2 + 1
    prs, deck = _deck()
    made = rs.paged_table(deck, "長い表", ["項目", "中身"], _rows(n))
    counts = [len(next(s for s in sl.shapes if s.has_table).table.rows) - 1 for sl in made]
    assert sum(counts) == n and len(counts) == 3 and min(counts) >= rs.MIN_ROWS
    assert rs.short_splits(prs) == []


def test_検査は_図の下の_1_行と_最後の_1_行を拾う():
    prs, deck = _deck()
    for k, (y, n) in enumerate([(Inches(5.3), 1), (rs.BODY_TOP, 6)]):
        s = deck.add("図・表", f"下から始まる表（{k + 1}/2）" if k == 0 else "下から始まる表（続き 2/2）")
        rs.table(s, rs.MARGIN, y, rs.W - 2 * rs.MARGIN, ["項目", "中身"], _rows(n))
    for k, n in enumerate([9, 1]):
        s = deck.add("図・表", f"端数が残る表（{k + 1}/2）" if k == 0 else "端数が残る表（続き 2/2）")
        rs.table(s, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, ["項目", "中身"], _rows(n))
    s = deck.add("図・表", "図の下の表")
    rs.table(s, rs.MARGIN, Inches(5.3), rs.W - 2 * rs.MARGIN, ["会議体", "頻度"], _rows(2))
    s = deck.add("図・表", "体制: 会議体の一覧の残り")
    rs.table(s, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, ["会議体", "頻度"], _rows(5))
    got = [(x["slide"], x["before"], x["after"]) for x in rs.short_splits(prs)]
    assert got == [(1, 1, 6), (3, 9, 1), (5, 2, 5)]


def test_高い行で直せない所は拾わない():
    prs, deck = _deck()
    tall = [["長い文。" * 90, "中身"]]
    for k in range(3):
        s = deck.add("図・表", f"高い行の表（{k + 1}/3）" if k == 0 else f"高い行の表（続き {k + 1}/3）")
        rs.table(s, rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN, ["項目", "中身"], tall, widths=[1, 1])
    assert rs.short_splits(prs) == []


def test_文の下の表は_入る行が少なければ次の枚の頭から(tmp_path, monkeypatch):
    """PJ の運営の節: 文を重ねて表の始まりを下げていき、どの高さから始まっても 1〜2 行だけが残らない。"""
    import pj_manage
    for n_text in range(1, 14):
        parts = [("p", "箇条書きの文。" * 6)] * n_text + [("h", "表の見出し"), ("table", ["項目", "中身"], _rows(18))]
        monkeypatch.setattr(pj_manage, "section_parts", lambda part, src, p=parts: p)
        prs, deck = _deck()
        rs.r_manage(deck, tmp_path, {"part": "x", "source": "a.yaml", "title": "節の題"})
        assert rs.short_splits(prs) == [], n_text


def test_冒頭の文つきの表も_最後の枚に_1_行だけ残さない():
    prs, deck = _deck()
    rs.lead_table(deck, "対の表", "どう読むかの文。", ["項目", "中身"], _rows(200), [1, 1])
    per = len(next(s for s in prs.slides[0].shapes if s.has_table).table.rows) - 1
    prs, deck = _deck()
    made = rs.lead_table(deck, "対の表", "どう読むかの文。", ["項目", "中身"], _rows(per * 2 + 1), [1, 1])
    assert len(made) == 3 and rs.short_splits(prs) == []


def test_端数が出る表は_字を_1_段下げて_1_枚に収まれば分けない():
    per = _per_page()
    prs, deck = _deck()
    made = rs.paged_table(deck, "少しはみ出す表", ["項目", "中身"], _rows(per + 1))
    sizes = [len(next(s for s in sl.shapes if s.has_table).table.rows) - 1 for sl in made]
    assert sizes == [per + 1] or (len(sizes) == 2 and min(sizes) >= rs.MIN_ROWS)
    assert rs.short_splits(prs) == []


def test_字を下げた表を_はみ出しと数えない(tmp_path):
    """端数を無くすために字を下げた表は、その字の大きさで高さを測る（標準の字で測ると、はみ出すと数え違える）。"""
    prs, deck = _deck()
    w = rs.W - 2 * rs.MARGIN
    cols, widths = ["項目", "A", "B", "C", "D"], [1] * 5
    ws = rs.col_ws(w, widths)
    row = ["あ" * 16, "a", "b", "c", "d"]   # 下限の字では 1 行、標準の字では 2 行
    assert rs.row_height(row, ws, rs.SIZES["table"]) > rs.row_height(row, ws, rs.MIN_PT) * 1.3
    n = int((rs.TABLE_ROOM - rs.BODY_TOP - rs.HEAD_H) / rs.ROW_SCALE / rs.row_height(row, ws, rs.MIN_PT))
    s = deck.add("図・表", "字を下げた表")
    rs.table(s, rs.MARGIN, rs.BODY_TOP, w, cols, [row] * n, widths, pt=rs.MIN_PT)
    prs.save(str(tmp_path / "a.pptx"))
    assert not [x for x in rs.check_pptx(tmp_path / "a.pptx", toc=False) if x["kind"] == "表が下へはみ出す見込み"]


@pytest.mark.needs_chromium
@pytest.mark.parametrize("rec", [False, True])
def test_HTML_の印刷でも_表の頭と末尾に_1_2_行だけ残さない(tmp_path, rec):
    """表の始まりを頁の下の方へ少しずつ下げ、どの高さでも、頁をまたぐ表の最初の頁と最後の頁に 3 行以上がある。"""
    sync_api = pytest.importorskip("playwright.sync_api")
    pymupdf = pytest.importorskip("pymupdf")
    import render
    n = 60
    cell = lambda i: f"<tr><td>§{i}§</td><td>中身</td></tr>"  # noqa: E731
    body = "".join(f'<tbody class="rec">{cell(i)}</tbody>' for i in range(n)) if rec else f"<tbody>{''.join(cell(i) for i in range(n))}</tbody>"
    with sync_api.sync_playwright() as pw:
        try:
            br = pw.chromium.launch()
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"Chromium を起動できない: {e}")
        pg = br.new_page()
        bad = []
        for pad in range(300, 800, 20):   # 表の上に置く空き（px）
            pg.set_content(f"<style>{render.CSS}</style><div style='height:{pad}px'></div><table><thead><tr><th>項目</th><th>中身</th></tr></thead>{body}</table>")
            doc = pymupdf.open(stream=pg.pdf(prefer_css_page_size=True), filetype="pdf")
            counts = [len(re.findall(r"§\d+§", page.get_text())) for page in doc]
            counts = [c for c in counts if c]
            if len(counts) > 1 and min(counts[0], counts[-1]) < rs.MIN_ROWS:
                bad.append((pad, counts))
        br.close()
    assert not bad
