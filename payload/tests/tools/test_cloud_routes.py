"""クラウドの構成図の線引き（tools/cloud_figure.py の route_all）を速くしても、線の道が 1 点も変わらないこと。

道の値は、速くする前の実装で取って固定した物。本物の入口（fig_cloud）と同じく、行の数を変えない折り方（diagrams.same_line_count）の中で
置いて引く。道を変える直しをするときは、図を見て確かめてから取り直す:
    python tests/tools/test_cloud_routes.py
"""
import hashlib
import json
import pathlib
import sys

if __name__ == "__main__":
    here = pathlib.Path(__file__).resolve()
    sys.path[:0] = [str(here.parents[2] / "tools"), str(here.parents[1]), str(here.parent)]

import cloud_figure as CF
import diagrams as dg
import pytest
from test_cloud_figure import DESIGN, FLOWS, POLICY

CASES = {   # 名前: (設計の原本, 線の数, 置き方)
    "方針_下に並べる": (None, 14, {"pt": 12.0, "compact": False, "rcols": 0, "split": False}),
    "方針_サブネットを2列": (None, 14, {"pt": 12.0, "compact": False, "rcols": 0, "split": True}),
    "方針_右に2列_帯をまとめる": (None, 14, {"pt": 9.0, "compact": True, "rcols": 2, "split": False, "zmerge": True}),
    "設計_詳しい版": (DESIGN, 14, {"pt": 12.0, "compact": True, "rcols": 0, "split": False}),
    "方針_線が5本": (None, 5, {"pt": 10.0, "compact": False, "rcols": 1, "split": False}),
}
WANT = json.loads("""
{
 "方針_下に並べる": [
  "59c1e0449d993e7f",
  "805f8face0407d42",
  "6ae2ba046d84aeff"
 ],
 "方針_サブネットを2列": [
  "68eaf60aeaa4e6c4",
  "9f0a46b7639aba40",
  "14e6bb4c7ef415cc"
 ],
 "方針_右に2列_帯をまとめる": [
  "23b328438b9d30fd",
  "f56f6bd3e4e81e45",
  "b7b1917bf78ebc3b"
 ],
 "設計_詳しい版": [
  "5cc2f6abea77a4ff",
  "a1a93818f0fed7c0",
  "29313dbea1f7811a"
 ],
 "方針_線が5本": [
  "2fea65d2fb45590a",
  "9cc14e18e79dc132",
  "2fea65d2fb45590a"
 ]
}
""")


def lay_of(name: str) -> tuple[dict, list[dict]]:
    design, count, how = CASES[name]
    m = CF.model({**POLICY, "flows": FLOWS[:count]}, design)
    with dg.same_line_count():
        lay = CF.layout(m, W=980, measure=lambda t, w, s: dg.text_h(t, w, s), textw=CF._html_textw, icons=True, words_ok=False,
                        **{"zmerge": False, **how})
    return lay, m["flows"]


def digest(routes: list[dict]) -> str:
    return hashlib.sha256(repr([(r["flow"]["id"], r["pts"], r["cost"]) for r in routes]).encode()).hexdigest()[:16]


def results(name: str) -> list[str]:
    """そのままの順・逆の順・全部の順を比べて選んだ道。"""
    lay, flows = lay_of(name)
    with dg.same_line_count():
        return [digest(CF._route_order(lay, flows)), digest(CF._route_order(lay, flows[::-1], 6.0)), digest(CF.route_all(lay, flows))]


@pytest.mark.parametrize("name", CASES)
def test_線の道は_速くする前と_1_点も変わらない(name):
    assert results(name) == WANT[name]


def test_引く順を変えて比べるとき_通れる所の表は_1_つの置き方につき_1_回だけ作る(monkeypatch):
    lay, flows = lay_of("方針_サブネットを2列")
    made, orders, grid, order = [], [], CF._grid, CF._route_order
    monkeypatch.setattr(CF, "_grid", lambda *a: made.append(1) or grid(*a))
    monkeypatch.setattr(CF, "_route_order", lambda *a, **k: orders.append(1) or order(*a, **k))
    monkeypatch.setattr(CF, "problems", lambda lay, rs: {"unrouted": [], "through": [], "cross": [("FL-01", "FL-02")]})
    CF.route_all(lay, flows)
    assert len(orders) == 8 and len(made) == 1


if __name__ == "__main__":
    print(json.dumps({n: results(n) for n in CASES}, ensure_ascii=False, indent=1))
