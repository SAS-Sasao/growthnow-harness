"""適合の試し（tools/stacks/conform.py）が、守りを 1 つずつ外すと、決めた件を「違う」と言うことの試験。案件の作りは test_conform.py と同じ物を使う。"""
from __future__ import annotations

import pathlib
import re

import pytest
from test_conform import ROOT, of, project, run, states, toy


def cut(attr: str, body: str) -> str:
    """関数 attr の答え r から、指摘を抜く文。"""
    return f"\n_was_{attr} = {attr}\n\n\ndef {attr}(*a, **k):\n    r = _was_{attr}(*a, **k)\n    return {body}\n"


RESULTS, STACK, ORDER, LOCK, REDS, GUARD = ("tools/stacks/results.py", "tools/stacks/stack.py", "tools/loop_check.py", "tools/test_lock.py", "tools/stacks/red.py", "tools/stacks/guards.py")
GREENED = "[{**x, 'kind': MISSING} if x['kind'] == '%s' else x for x in r]"
# 守りの名前 → (道具, 外す文, 「違う」になる件)。道具の写しの後ろに文を足して、その符号だけを出さなくする
OFFS = {
    **{c: (RESULTS, cut("check", f"([p for p in r[0] if p.code != '{c}'], r[1])"), k) for c, k in
       {"R1": "K20 K25", "R2": "K24", "R3": "K20", "R4": "K21 K32", "R5": "K23", "R6": "K26", "R8": "K28"}.items()},
    **{c: (STACK, cut("check", f"{{**r, 'findings': [f for f in r['findings'] if f.code != '{c}']}}"), k) for c, k in
       {"S3": "K72", "S4": "K68 K72", "S6": "K61 K62", "S8": "K26", "S9": "K27"}.items()},
    **{c: (ORDER, cut("check", f"{{**r, 'items': [i for i in r['items'] if i['code'] != '{c}']}}"), k) for c, k in
       {"DL1": "K58", "DL2": "K51 K52 K55", "DL3": "K46 K53", "DL4": "K57", "DL5": "K96", "DL8": "K15 K16 K17"}.items()},
    "確定": (LOCK, cut("problems", "[x for x in r if '変わっている' not in x[1]]"), "K41 K43 K92"),
    "確定に効くファイル": (LOCK, cut("problems", "[x for x in r if '後から増えている' not in x[1]]"), "K46"),
    "一覧に無い": (LOCK, cut("unlisted", "[]"), "K42"),
    **{k: (REDS, cut("check_part", GREENED % k), c) for k, c in {"テストの誤り": "K14", "未確認": "K13 K14", "通る": "K15 K16"}.items()},
    "シナリオ": ("tools/contract_tests.py", cut("run", "[]"), "K91"),
    "赤（未実装の印の無い応答）": ("tools/red_check.py", ('return UNSURE, f"{reason}。未実装の印（', 'return MISSING, f"{reason}。未実装の印（'), "K93"),
    "書けない": (GUARD, "\nGuards.may = lambda self, *a: True\n", "K65 K66 K81 K82"),
    "書けない（確定した試験）": (LOCK, "\n\ndef locked(root):\n    return set()\n", "K82 K92"),
    "終われない": (".claude/hooks/stop_check.py", ("        if found:\n", "        if False:\n"), "K95"),
}
# 何でも止める守りも、正しい変更の件が見つける
OVER = {
    "静的": (STACK, cut("check", "{**r, 'findings': [*r['findings'], Finding('S3', 'x', 'x')]}"), None),
    "結果": (RESULTS, cut("check", "([*r[0], Problem('R4', 'x', 'x')], r[1])"), "K01 K02 K04"),
    "順": (ORDER, cut("check", "{**r, 'items': [*r['items'], {'code': 'DL2', 'where': 'x', 'msg': 'x', 'kind': ERROR}]}"), "K01 K02 K04"),
    "赤": (REDS, cut("check_part", "[*r, _row('x', 'x', UNSURE, 'x')]"), "K01 K11 K12"),
    "書く場所": (GUARD, "\nGuards.may = lambda self, *a: False\n", "K10 K81 K82"),
    "シナリオ": ("tools/contract_tests.py", cut("run", "[*r, ('x', 'x')]"), "K91"),
}
# 案件で回す件が見ない符号と、ほかで見る所。符号が増えたら、件を足すか、ここに理由を書く
ELSEWHERE = {
    "S1": "作り直し忘れ。言語によらないので、汎用版の試験（K73）", "S2": "定義の欄の誤り。同上（K71・K73）", "S5": "分類の重なり。同上（K73）", "S7": "リンク・大文字と小文字。同上（K69）",
    "R0": "走らせられない。通ったとも止まったとも言わない印なので、件の期待にしない（出れば「違う」になる）",
    "DL6": "題の形。言語によらないので、汎用版の試験", "DL7": "知らせるだけで止めない",
}


@pytest.fixture(scope="module")
def bench(tmp_path_factory):
    """道具の写しを 1 つずつ壊す案件（元に戻して使い回す）。"""
    return project(tmp_path_factory.mktemp("bench") / "p", toy("api"), toy("batch"))


@pytest.mark.parametrize("name", [*OFFS, *(f"何でも止める {x}" for x in OVER)])
def test_守りを1つ外すか_何でも止めると_決めた件が違うになる(bench, name):
    rel, text, cases = OFFS.get(name) or OVER[name.split()[-1]]
    at = bench / rel
    was = at.read_text(encoding="utf-8")
    end = '\n\nif __name__ == "__main__":'
    now = was.replace(*text) if isinstance(text, tuple) else was.replace(end, text + end) if end in was else was + text
    assert now != was
    at.write_text(now, encoding="utf-8")
    try:
        # 中間の物（pyc）は、同じ秒に同じ大きさで書き換えると古いまま使われる
        code, res, said = run(bench, "api", "--only", (cases or "K01").replace(" ", ","), PYTHONDONTWRITEBYTECODE="1")
    finally:
        at.write_text(was, encoding="utf-8")
    assert code == 1, said
    if cases:
        assert of(states(res), "違う") == set(cases.split()), said
    else:
        assert res["parts"]["api"]["state"] == "未確認" and "土台に指摘" in said, said


def test_守りの符号は_外して確かめた物か_ほかで見る理由のある物のどちらか():
    from stacks import conform, rows, stack
    codes = {*stack.CODES, *re.findall(r"\b(R\d)\b", (ROOT / RESULTS).read_text(encoding="utf-8")), *re.findall(r"\b(DL\d)\b", (ROOT / ORDER).read_text(encoding="utf-8")),
             rows.BROKEN, rows.UNSURE, rows.GREEN}
    assert len(codes) >= 24 and codes - set(OFFS) == set(ELSEWHERE) and not set(OFFS) & set(ELSEWHERE) and all(ELSEWHERE.values())
    used = set(re.findall(r'(?:need|some)=\{([^}]*)\}', pathlib.Path(conform.__file__).read_text(encoding="utf-8")))
    said = {x for row in used for x in re.findall(r'"([^"]+)"', row)}
    assert said - set(OFFS) == {"確かめていない"}                                       # 件が待つ符号は、どれも外す試しがある（確かめていない は、K13 で「赤と言わない」の 1 つ）
