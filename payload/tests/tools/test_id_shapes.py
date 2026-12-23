"""ID の形（tools/id_shapes.py）が原本で使う ID と合うこと、形の定義が 1 か所であること、形の違う参照が黙って通らないことを確かめる。

形に当たらない参照は検査されずに黙って通る。画面の ID（SC-NN）を 3 桁と書いていたため、無い画面を指してもエラーにならず、
問合せの blocks の画面も読まれなかった。
"""
import ast
import pathlib
import re

import id_shapes
import inquiries
import pytest
import spec_check

from test_spec_check import OK_REQ, R, codes, make

PAYLOAD = pathlib.Path(__file__).resolve().parents[2]
BLANK = PAYLOAD / "templates/blank/原本"

def inquiry(blocks: str) -> str:
    return f"items:\n  - {{id: INQ-001, stage: 要件, status: 下書き, blocks: [{blocks}]}}\n"


def y3(root) -> str:
    return " / ".join(i["msg"] for i in spec_check.run(root, None, False).items if i["code"] == "Y3")


def template_ids() -> list[str]:
    out = []
    for p in sorted(BLANK.rglob("*.yaml")):
        out += re.findall(r"(?:^|[{,])\s*-?\s*(?:x-)?id:\s*[\"']?([A-Z]{1,4}-\d+)\b", p.read_text(encoding="utf-8"), re.M)
    return out


def test_雛形の_ID_は_ID_RE_に当たる():
    ids = template_ids()
    assert len(ids) > 30, "雛形の ID を読めていない"
    missed = sorted({i for i in ids if i.split("-")[0] not in id_shapes.UNCHECKED_KINDS and not spec_check.ID_RE.fullmatch(i)})
    assert missed == []


@pytest.mark.parametrize("ref", ["SC-99", "SC-099", "FN-999", "FN-01", "UT-1000", "BT-100", "TL-999"])
def test_無い_ID_を指すと桁が違っても_Y3(tmp_path, ref):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = inquiry(ref)
    assert ref in y3(make(tmp_path, files))


def test_問合せの候補の番号は画面と読まない(tmp_path):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = inquiry("C-SC-01")
    assert y3(make(tmp_path, files)) == ""


def test_要件の想定の画面を指しても_Y3_にしない(tmp_path):
    files = dict(OK_REQ)
    files[R("functional-requirements.yaml")] = OK_REQ[R("functional-requirements.yaml")].rstrip() + """
        screens:
          - {id: SC-01, name: 受注登録, functions: [FN-001], status: 想定}
    """
    files[R("inquiries.yaml")] = inquiry("SC-01")
    assert y3(make(tmp_path, files)) == ""


def test_画面の問合せの対応が両方向なら_B1_も_link_も出さない(tmp_path, capsys):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = inquiry("SC-30")
    files[R("screens.yaml", "docs/02-design")] = "items:\n  - {id: SC-30, name: 受注一覧, fn: [FN-001], inquiry: INQ-001}\n"
    root = make(tmp_path, files)
    assert "B1" not in codes(root, level="info")
    inquiries.link(root, True)
    assert "link（dry-run）: 0 件" in capsys.readouterr().out


def test_画面の問合せの対応が片方向なら_B1(tmp_path):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = inquiry("SC-30")
    files[R("screens.yaml", "docs/02-design")] = "items:\n  - {id: SC-30, name: 受注一覧, fn: [FN-001]}\n"
    assert "B1" in codes(make(tmp_path, files), level="info")


def test_桁あふれの問合せの番号でも対応の片方向を見る(tmp_path):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = "items:\n  - {id: INQ-1000, stage: 要件, status: 下書き, blocks: [FN-001]}\n"
    assert "B1" in codes(make(tmp_path, files), level="info")


def test_追跡表の行は_現行に無い新規の行も指せる(tmp_path):
    files = dict(OK_REQ)
    files[R("traceability.yaml")] = "items:\n  - {id: TL-001, business: main, function: 受注, class: 踏襲}\nnew:\n  - {id: TL-101}\n"
    files[R("inquiries.yaml")] = inquiry("TL-001, TL-101")
    assert y3(make(tmp_path, files)) == ""


# ---------------------------------------------------------------- ID の形の定義は 1 か所（tools/id_shapes.py）
# 自前の形とみなす書き方: 接頭の直後の「-数字の指定」（SH-\d{2,3}・(BT|IF)-\d+）と、大文字の区分の直後の「-数字の指定」（[A-Z]{1,4}-\d）
_WORDS = "|".join(sorted({i.split("-")[0] for i in template_ids()} | set(id_shapes.KINDS) | {"IB", "HF"}, key=len, reverse=True))
_HEAD = r"(?:(?<![A-Za-z])|(?<=\\b))"              # 接頭の前は英字でない（\b の b は数えない）
_OPEN = r"(?:\((?:\?P<\w+>|\?:)?)*"                 # 「-」の後の組の開き（( ・ (?: ・ (?P<num>）
HOMEMADE = re.compile(rf"{_HEAD}(?:{_WORDS})\)?-{_OPEN}(?:\\d|\[0-9)"
                      rf"|\[A-Z[^\]]*\](?:\{{[\d,]*\}}|\+|\*)?\)?-{_OPEN}(?:\\d|\\w|\[)")


def homemade_in(source: str) -> list[str]:
    tree = ast.parse(source)
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body and isinstance(n.body[0], ast.Expr)}
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs and HOMEMADE.search(n.value)]


@pytest.mark.parametrize("literal", [
    r"\bSH-\d{2,3}\b", r"^(BT|IF)-\d+", r"(?<![A-Za-z0-9])(?:MS|MR|EN)-\d+", r"\bINQ-(\d{3})\b", r"[A-Z]{1,4}-\d+",
    r"^(?P<head>[A-Z]{1,4})-(?P<num>[A-Z]{0,3}\d{1,4})$", r"C-[A-Z]{2,3}-\d{2,3}", r"[A-Z]{1,4}-\w+", r"LA-(\d+)",
])
def test_自前の形の見つけ方は今までの書き方を拾う(literal):
    assert homemade_in(f"import re\nX = re.compile(r'{literal}')\n") == [literal]


NOT_ID = {"tools/legacy.py": ["COBOL の変数名（ハイフンを含む）を読む形で、ID ではない"]}


def test_ID_の形は_id_shapes_だけに書く():
    files = [p for base in ("tools", ".claude/hooks") for p in sorted((PAYLOAD / base).rglob("*.py")) if p.name != "id_shapes.py"]
    assert len(files) > 50
    found = {p.relative_to(PAYLOAD).as_posix(): homemade_in(p.read_text(encoding="utf-8")) for p in files}
    assert all(len(found[k]) == len(v) for k, v in NOT_ID.items()), "除外した書き方の数が変わった。ID の形なら id_shapes.py に移す"
    assert {k: v for k, v in found.items() if v and k not in NOT_ID} == {}, "ID の形は tools/id_shapes.py に足して、そこから読む"


# ---------------------------------------------------------------- 参照の種類 × 形の違い
ALL_KINDS = sorted(id_shapes.KINDS)
MALFORMED = {
    "接尾辞": lambda k: f"{k}-01a",
    "区切りなし": lambda k: f"{k}01",
    "全角の横棒": lambda k: f"{k}－01",
    "小文字": lambda k: f"{k.lower()}-01",
}


def messages(root, code: str) -> str:
    return "\n".join(i["msg"] for i in spec_check.run(root, None, False).items if i["code"] == code)


@pytest.mark.parametrize("key", ["blocks", "fn"])   # blocks は地の文も入る項目、fn は ID だけの項目
def test_参照の種類ごとに形の違う書き方は黙って通らない(tmp_path, key):
    over = [f"{k}-99999" for k in id_shapes.CHECKED_KINDS]                        # 桁違い（形は ID。無いので Y3）
    bad = [f(k) for k in ALL_KINDS for f in MALFORMED.values()]              # 形の違う書き方（Y6）
    files = dict(OK_REQ)
    values = ", ".join(f'"{v}"' for v in over + bad)
    files[R("inquiries.yaml")] = f"items:\n  - {{id: INQ-001, stage: 要件, status: 下書き, {key}: [{values}]}}\n"
    root = make(tmp_path, files)
    items = spec_check.run(root, None, False).items
    y3, y6 = ("\n".join(i["msg"] for i in items if i["code"] == c) for c in ("Y3", "Y6"))
    assert [v for v in over if f"の {v} が" not in y3] == [] and [v for v in bad if f"「{v}」" not in y6] == []


def test_地の文と空の値は_Y6_にしない(tmp_path):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = ('items:\n  - {id: INQ-001, stage: 要件, status: 下書き, blocks: ["開発の環境を作る日（2027-09）", "EC2 を 2 台", '
                                  '"S3", "SC-01 の画面", "C-SC-01", ""], fn: [TBD, FN-001], to: ["取り消し", "2028-03"]}\n')
    assert "Y6" not in codes(make(tmp_path, files), level="warn")


def test_ID_だけの項目に名前を書くと_Y6(tmp_path):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = 'items:\n  - {id: INQ-001, stage: 要件, status: 下書き, fn: ["受注の登録"], screens: ["SC-01、SC02"]}\n'
    y6 = messages(make(tmp_path, files), "Y6")
    assert "受注の登録" in y6 and "SC02" in y6
