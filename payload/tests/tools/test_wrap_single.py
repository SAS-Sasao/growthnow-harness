"""折り返しを 1 つの決まりに寄せる（backlog 618）。字の幅だけで折る道具は、日本語の語の途中で折れるときに
line_breaks.wrap（文節の区切り）で折り直す。自前の折り返しを足したら落ちる。"""
import ast
import pathlib

import pytest

pytest.importorskip("budoux")

import business_overview as BO
import diagrams as D
import er_diagram as ER
import func_design as FD
import line_breaks as LB
import render as R
import render_slides as RS

TOOLS = pathlib.Path(__file__).resolve().parents[2] / "tools"


def whole(lines, word) -> bool:
    return any(word in x for x in lines)


CASES = {
    "HTML の図の箱（体制図の組の名前）": (lambda: D.wrap("関係する案件の持ち主", 90, 11)[0], "持ち主"),
    "HTML の会議体の行": (lambda: D.wrap("毎週。必要に応じて臨時に開く。", 80, 9.5)[0], "応じて"),
    "業務の全体の図": (lambda: BO._wrap("関係する案件の持ち主", 60, 11, D._tw), "案件"),
    "業務の全体の図（スライドの幅の測り方）": (lambda: BO._wrap("関係する案件の持ち主", 60, 11, RS._bo_width), "案件"),
    "ER 図の名前": (lambda: ER.wrap("医療機関ごとの締め日で請求する", 50, 11), "請求"),
    "構成の図の箱": (lambda: R.wrap("関係する案件の持ち主", 4, 3), "持ち主"),
    "機能仕様の処理の流れの図": (lambda: FD._flow_wrap("取引先マスタの登録を依頼する", 11, 50), "マスタ"),
    "状態の表の列の見出し": (lambda: RS._st_head_name("情報システム部の担当", 50), "システム"),
}


@pytest.mark.parametrize("case", list(CASES))
def test_語の途中で折らない(case):
    make, word = CASES[case]
    lines = make()
    assert whole(lines, word), lines


def test_行の頭に句読点を置かない():
    """前の行の末尾が英数だと、行の頭の「。」が残っていた。"""
    for width in range(60, 200, 2):
        for text in ("週 1 回の定例は SV。", "毎週の定例で進み具合を報告する PM。", "連絡の窓口は情シスの担当の SE。"):
            lines = D.wrap(text, width, 9.5)[0]
            assert not any(x[:1] in "、。）」』】" for x in lines[1:]), (text, width, lines)


def test_語の途中の折れが無ければ_折り方を変えない():
    for lines in (["受注の内容を", "確かめる"], ["関係する案件の", "持ち主"], ["order_", "number"], ["受注"]):
        text = "".join(lines)
        assert LB.mend(text, lines, 7, LB.zen, "zen") is lines, lines


def test_行を切る上限があるときは_見えていた文を_折り直しで減らさない():
    text = "受注の内容を確かめて出荷を指示する"
    for width in range(50, 200, 10):
        lines, cut = D.wrap(text, width, 11)
        n = len(lines)
        same, cut2 = D.wrap(text, width, 11, max_lines=n)
        assert not cut2 and "".join(same) == text, (width, lines, same)


# ---------------------------------------------------------------- 自前の折り返し
WIDTH_CALLS = {"text_w", "_tw", "tw", "zen", "text_width_em", "measure", "dwidth", "width_em", "_text_w", "em_width"}
DELEGATES = {"wrap_lines"}   # line_breaks を呼ぶ関数
NOT_FOLDING = {   # 名前に wrap があるか、幅を測って切り出すが、line_breaks で折らないもの: 理由
    "common_scan.py:wraps_of": "画面の部品の包み方を数える（文の折り返しではない）",
    "common_scan.py:_wrapped": "画面の部品の包み方を数える（文の折り返しではない）",
    "data_model.py:_wrap": "diagrams.wrap を呼ぶ",
    "design_books.py:_wrapped_lines": "行の数の見積もり。折る位置を決めない",
    "diagrams.py:svg_wrap": "SVG の外枠を付ける（文の折り返しではない）",
    "diagrams.py:Fig.wrap": "図の部品を SVG の外枠で包む（文の折り返しではない）",
    "doc_layout.py:grow_wrapped_rows": "行の高さを決める（折る位置を決めない）",
    "doc_map.py:wrap": "成果物の関連の図（doc_map_grid）の下請け。折り方を変えると行の数と箱の置き場所が動き、了承した列と順が崩れる",
    "doc_layout.py:text_lines": "描き手（Excel）の行の数の見積もり。折る位置を決めない",
    "e2e_capture.py:wrapper": "画面を開く関数を包んで、開いた画面を覚える（文の折り返しではない）",
    "doc_map_grid.py:wrap": "成果物の名前は文節の区切りが無い長い複合名詞で、語の辞書（WORDS）で切れ目を選ぶ",
    "doc_map_grid.py:_balance": "doc_map_grid.wrap の中（語の切れ目で行の長さをそろえる）",
    "doc_map_grid.py:_nice": "doc_map_grid.wrap の中（切れ目を選び直す）",
}


def _name(call) -> str:
    f = call.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def _folds(fn) -> bool:
    """名前に wrap がある関数か、繰り返しの中で幅を測って、変数の位置で切り出す関数。"""
    if "wrap" in fn.name.lower():
        return True
    for loop in ast.walk(fn):
        if isinstance(loop, (ast.For, ast.While)):
            measures = any(isinstance(n, ast.Call) and _name(n) in WIDTH_CALLS for n in ast.walk(loop))
            cuts = any(isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and isinstance(n.slice, ast.Slice)
                       and any(isinstance(b, ast.Name) for b in (n.slice.lower, n.slice.upper)) for n in ast.walk(loop))
            if measures and cuts:
                return True
    return False


def homegrown(source: str, file: str) -> list[str]:
    """line_breaks を通さずに文を折っていそうな関数（"ファイル:関数"。メソッドは "ファイル:クラス.関数"）。"""
    out = []
    tree = ast.parse(source)
    owner = {f: f"{c.name}." for c in ast.walk(tree) if isinstance(c, ast.ClassDef) for f in c.body}   # 同じ名前の関数とメソッドを混ぜない
    for fn in ast.walk(tree):
        if not (isinstance(fn, ast.FunctionDef) and _folds(fn)):
            continue
        calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
        shared = any(isinstance(c.func, ast.Attribute) and isinstance(c.func.value, ast.Name) and c.func.value.id in ("LB", "line_breaks")
                     or _name(c) in DELEGATES for c in calls)
        if not shared:
            out.append(f"{file}:{owner.get(fn, '')}{fn.name}")
    return out


@pytest.mark.listing
def test_自前の折り返しを足していない():
    found = {x for p in sorted(TOOLS.glob("*.py")) if p.name != "line_breaks.py" for x in homegrown(p.read_text(encoding="utf-8"), p.name)}
    new = sorted(found - set(NOT_FOLDING))
    assert not new, f"line_breaks（wrap・mend）を通すか、NOT_FOLDING に理由を書く: {new}"
    assert not set(NOT_FOLDING) - found, f"NOT_FOLDING に残った古い行: {sorted(set(NOT_FOLDING) - found)}"


def test_自前の折り返しの探し方は_足した折り返しを拾う():
    by_width = "def fold(t, w):\n    out = []\n    while t:\n        k = 1\n        while zen(t[:k]) < w:\n            k += 1\n        out.append(t[:k])\n        t = t[k:]\n    return out\n"
    assert homegrown(by_width, "x.py") == ["x.py:fold"]
    assert homegrown("def wrap(t, n):\n    return [t[i:i + n] for i in range(0, len(t), n)]\n", "x.py") == ["x.py:wrap"]
    assert homegrown("def wrap(t, n):\n    return LB.wrap(t, n)\n", "x.py") == []


def test_短い名前の無い長い文の知らせは_折り直しで行が増えても変えない(monkeypatch):
    """知らせは「短い名前を書き足す」対象の一覧。折り直しのたびに対象が増えると、図の中身が変わったように見える（backlog 618）。"""
    def ids():
        out = []
        for width in range(50, 200, 6):
            f = D.Fig("t", "T")
            f.note_long("受注の内容を確かめて出荷を指示し、毎週の定例で進み具合を報告する", width, 11, f"BP-{width:03d}")
            out += f.long
        return out

    got = ids()
    monkeypatch.setattr(LB, "mend", lambda text, lines, *a, **k: lines)
    assert got == ids() and got, got


# ---------------------------------------------------------------- 折り直しを入れない条件（壊すと落ちることを見る）
def test_行を切る上限があるときは_折り直しで行が増える文も切らない():
    """字の幅だけなら上限に入るが、折り直すと 1 行増える文は、字の幅で折ったまま全部を出す。"""
    text = "受注の内容を確かめて出荷を指示する"
    plain = D.wrap(text, 40, 11, mend=False)[0]
    assert len(D.wrap(text, 40, 11)[0]) > len(plain)
    lines, cut = D.wrap(text, 40, 11, max_lines=len(plain))
    assert not cut and "".join(lines) == text, lines


def test_構成の図の箱は_折り直しで行が上限を超える文を切らない():
    text = "毎週の定例で進み具合を報告する PM。"
    assert len(LB.mend(text, [text[:10], text[10:]], 10, len, "len")) > 2
    assert R.wrap(text, 10) == [text[:10], text[10:]]


def test_同じ回に幅の測り方が違う図を作っても_それぞれの幅で折る():
    """HTML とスライドを同じ回で作る。先に使った測り方の幅で、後の図を折らない。"""
    def narrow(t, size):
        return D._tw(t, size)

    def wide(t, size):
        return D._tw(t, size) * 1.5

    def forget():   # 覚えた測り方と折った結果を捨てて、1 つ目の呼び出しからにする
        for k in [k for k in LB._WFN if k != "zen"]:
            del LB._WFN[k]
        LB._wrap.cache_clear()

    text = "関係する案件の持ち主を確かめて受注を登録する"
    for width in range(60, 150, 4):
        forget()
        alone = BO._wrap(text, width, 11, wide)
        forget()
        BO._wrap(text, width, 11, narrow)
        assert BO._wrap(text, width, 11, wide) == alone, width


def test_折り直しで語の途中の折れが減らなければ_元の行のまま():
    text = "医薬品卸の基幹システムを刷新する"
    lines = ["医薬品卸", "の基幹シ", "ステムを", "刷新する"]
    assert [x.strip() for x in LB.wrap(text, 4, len, "len", breaks="")] != lines
    assert LB.mend(text, lines, 4, len, "len") is lines


def test_折り直すと幅を超える行が出るなら_元の行のまま():
    text = "ABCDEFGHIJKL sheetの内容を確かめて出荷を指示する"
    lines = ["ABCDEF", "GHIJKL", " sheet", "の内容を確か", "めて出荷を指", "示する"]
    assert any(len(x.strip()) > 6 for x in LB.wrap(text, 6, len, "len", breaks=""))
    assert LB.mend(text, lines, 6, len, "len") is lines
