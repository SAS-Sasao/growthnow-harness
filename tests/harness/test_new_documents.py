"""目録に足した成果物が、版を上げただけの案件の検査を落とさないこと（payload/docs/documents.yaml・templates/standards/tailoring-defaults.yaml）。

成果物が 1 つ増えると、PJ 計画書の置き場所の表や位置づけの図が変わり、案件が書いた文が「書き直しが要る」になって、案件の CI が止まる。
足す成果物には、案件が作ると決めるまで待つ初期値（wait: true）を付ける。
"""
import pathlib

import pytest
import yaml

PAYLOAD = pathlib.Path(__file__).resolve().parents[2] / "payload"
KNOWN = {f"DOC-{x}" for x in """
    X01 R01 R12 R13 R03 R02 R04 X04 X05 X03 P11 X02 P01 P90 P14 P15 D01 D02 D03 D11 D12 D13 D14 D15 D16 D17 D04 D10 D18 D19 D21 D22 D23 D24 D25 D26 D27
    R14 R05 R06 R15 R16 P17 D05 D06 T05 T11 T03 T08 T10 T09 T04 T01 T02 P03 I01 I02 I11 I12 R00-DS P01-DS P02 P02-DS P12-DS P13-DS R11-IPA P18 P16 P19 P06
    O01 O02 O03 O11 T21
""".split()}   # 2027-01-01 までに案件へ配った成果物。足した成果物は、ここに書かずに wait の行を足す


@pytest.mark.listing
def test_目録に足した成果物には_案件が決めるまで待つ初期値が_どれにもある():
    ids = {d["id"] for d in yaml.safe_load((PAYLOAD / "docs/documents.yaml").read_text(encoding="utf-8"))["documents"]}
    rules = yaml.safe_load((PAYLOAD / "templates/standards/tailoring-defaults.yaml").read_text(encoding="utf-8"))["rules"]
    wait = {i for r in rules if r.get("wait") is True and r.get("create") == "作成しない" and not r.get("when") for i in r.get("docs") or []}
    assert ids - KNOWN <= wait, f"待つ初期値の無い成果物: {sorted(ids - KNOWN - wait)}"
    assert wait <= ids
