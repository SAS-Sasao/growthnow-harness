"""ID の形（spec_check の ID_RE）が、原本で使う ID と合うことを確かめる。

形に当たらない参照は検査されずに黙って通る。画面の ID（SC-NN）を 3 桁と書いていたため、無い画面を指してもエラーにならず、
問合せの blocks の画面も読まれなかった。
"""
import pathlib
import re

import inquiries
import pytest
import spec_check

from test_spec_check import OK_REQ, R, codes, make

PAYLOAD = pathlib.Path(__file__).resolve().parents[2]
BLANK = PAYLOAD / "templates/blank/原本"

# 雛形で定義するが、ID_RE に入れていない種類（参照の実在は Y3 が見ない。汎用版の backlog 272）。
# 新しい種類を雛形に足したら、ID_RE に入れるか、理由を添えてここに足す。
NOT_IN_ID_RE = {
    "BK", "CF", "CM", "CP", "CS", "CT", "DF", "EC", "ENV", "FL", "IM", "IP", "LA", "LS", "MAP", "MC", "MIG", "MN",
    "MP", "MR", "MS", "MSG", "MT", "NW", "OC", "PH", "SK", "SV", "TR",
}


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
    missed = sorted({i for i in ids if i.split("-")[0] not in NOT_IN_ID_RE and not spec_check.ID_RE.fullmatch(i)})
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
