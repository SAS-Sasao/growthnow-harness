"""方法の台帳（tools/methods.py。backlog 250）。

ME1〜ME9 の番号ごとに、わざと崩した台帳か原本でその番号が出ることを確かめる（崩した見本）。崩していない見本では、
どの番号も出ないことを確かめる。番号ごとのテストが在ることは、このファイルのテストの名前の一覧で確かめる。
"""
import ast
import copy
import datetime
import pathlib
import re

import pytest
import yaml

import methods as M

ROOT = pathlib.Path(__file__).resolve().parents[2]
TODAY = datetime.date(2026, 12, 24)
SAMPLE_TEST = '''
def test_X1_が出る():
    codes = {"X1"}
    assert "X1" in codes


def test_番号を見ない():
    assert True
'''


def ledger() -> dict:
    """崩していない台帳（方法 2 つ・出典 2 つ・慣習 1 つ）。"""
    return {
        "sources": [
            {"id": "SRC-A", "title": "手引き A", "publisher": "発行元", "edition": "1.0", "url": "https://example.org/a",
             "fetched": TODAY, "copy": "原本", "kind": "public-guide"},
            {"id": "SRC-B", "title": "手引き B", "publisher": "発行元", "edition": "2.0", "url": "https://example.org/b",
             "fetched": TODAY, "copy": "原本", "kind": "standard"},
            {"id": "SRC-A-x-01", "title": "現場の記事 1", "publisher": "会社 X", "edition": "2025-06-01", "url": "https://example.org/x1",
             "fetched": TODAY, "copy": "著者の頁", "kind": "practitioner", "author_kind": "会社の技術ブログ", "site": "会社の技術ブログ"},
            {"id": "SRC-A-x-02", "title": "現場の記事 2", "publisher": "個人", "writer": "個人-01", "edition": "2025-07-01",
             "url": "https://example.org/x2", "fetched": TODAY, "copy": "著者の頁", "kind": "practitioner", "author_kind": "個人", "site": "Zenn"},
        ],
        "methods": [
            {"id": "MT-TS-01", "domain": "TS", "name": "計画の記載事項", "kind": "方法",
             "source": {"ref": "SRC-A", "read": "1 章", "body": "読んだ"},
             "requires": [{"id": "a", "text": "段ごとの基準",
                           "verified_by": [{"kind": "check", "ref": "X1", "sample": "tests/tools/test_s.py::test_X1_が出る"}]},
                          {"id": "b", "text": "終わりの判定", "verified_by": []}],
             "practice": {"text": "順に決める", "source": ["SRC-B"], "values": [{"value": "10 日前", "from": "出典", "ref": "SRC-B"}],
                          "articles": [{"ref": "SRC-A-x-01", "says": "段ごとに基準を置いた", "numbers": [{"value": "3 段", "context": "1 社"}]}]},
             "applied_to": [{"kind": "agent", "ref": "planner"}, {"kind": "checklist", "ref": "plan.yaml#P.1"},
                            {"kind": "tool", "ref": "t.py#check"}, {"kind": "schema", "ref": "plan.yaml#levels.exit"},
                            {"kind": "viewpoint", "ref": "plan-reviewer#網羅"}],
             "plan": "足さない（例の方法）", "reviewed_on": TODAY},
            {"id": "MT-RQ-05", "domain": "RQ", "name": "要件の文型", "kind": "方法",
             "source": {"ref": "SRC-B", "read": "全体", "body": "読んだ"},
             "requires": [{"id": "a", "text": "1 要件 1 きっかけ", "verified_by": []}],
             "status": "当てない", "reason": "欄で同じ情報を持つ", "reviewed_on": TODAY},
        ],
        "customs": [{"id": "CU-01", "text": "週次で報告する", "domain": "PM", "searched": "手引き A", "where": "会議体",
                     "seen_in": [{"ref": "SRC-A-x-01", "says": "週 1 回の定例", "stance": "supports"},
                                 {"ref": "SRC-A-x-02", "says": "週 1 回で足りる", "stance": "supports"}]}],
        "no_method": [],
    }


def baseline() -> dict:
    return {"agents": ["planner"], "checklists": ["plan"], "viewpoints": ["plan-reviewer#網羅"], "check_levels": ["X1"],
            "method_ids": ["MT-RQ-05", "MT-TS-01"]}


def make(tmp: pathlib.Path, led: dict | None = None, base: dict | None = None, sync: bool = True) -> pathlib.Path:
    root = tmp / "proj"
    files = {
        M.LEVELS: yaml.safe_dump({"levels": {"X1": {"level": "中", "from": "req", "what": "記載事項の欠け"}}}, allow_unicode=True),
        f"{M.CHECKLISTS}/plan.yaml": yaml.safe_dump({"meta": {"title": "計画"}, "items": [{"id": "P.1", "name": "基準"}]}, allow_unicode=True),
        f"{M.AGENTS}/planner.md": "---\nname: planner\n---\n\n計画を作る。\n",
        M.VIEWPOINTS: "# 観点\n\n## 計画（plan-reviewer）\n\n| 観点 | 見ること | 致命 |\n|---|---|---|\n| 網羅 | 抜け | ★ |\n",
        "tools/t.py": "def check():\n    return []\n",
        "tests/tools/test_s.py": SAMPLE_TEST,
        f"{M.BLANK}/docs/plan.yaml": yaml.safe_dump({"levels": [{"name": "単体", "exit": ""}]}, allow_unicode=True),
        M.LEDGER: yaml.safe_dump(ledger() if led is None else led, allow_unicode=True, sort_keys=False),
        M.BASELINE: yaml.safe_dump(baseline() if base is None else base, allow_unicode=True),
    }
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    if sync:
        M.sync(root)
    return root


def codes(root: pathlib.Path, level: str | None = None, today=TODAY) -> set[str]:
    return M.check(root, today).codes(level)


def method(led: dict, mid: str = "MT-TS-01") -> dict:
    return next(m for m in led["methods"] if m["id"] == mid)


# ---------------------------------------------------------------- 崩していない見本
def test_崩していない見本では番号が出ない(tmp_path):
    rep = M.check(make(tmp_path), TODAY)
    assert rep.items == []


def test_汎用版の台帳はエラー0件():
    rep = M.check(ROOT, TODAY)
    assert rep.errors == [], rep.errors[:5]


def test_番号ごとに崩した見本のテストが在る():
    names = [n.name for n in ast.parse(pathlib.Path(__file__).read_text(encoding="utf-8")).body if isinstance(n, ast.FunctionDef)]
    for n in range(1, 11):
        assert any(x.startswith(f"test_ME{n}_") for x in names), f"ME{n} の崩した見本のテストが無い"


# ---------------------------------------------------------------- 状態の計算
def test_状態は項目の確かめから計算する(tmp_path):
    led = ledger()
    ctx = M.Ctx(make(tmp_path, led))
    assert M.status(ctx, method(led))[:3] == ("一部", 1, 2)
    assert M.status(ctx, method(led, "MT-RQ-05"))[0] == "当てない"
    method(led)["requires"][1]["verified_by"] = [{"kind": "test", "ref": "tests/tools/test_s.py::test_番号を見ない"}]
    ctx = M.Ctx(make(tmp_path, led))
    assert M.status(ctx, method(led))[:3] == ("当てた", 2, 2)
    method(led)["requires"][0]["verified_by"] = []
    method(led)["requires"][1]["verified_by"] = []
    assert M.status(M.Ctx(make(tmp_path, led)), method(led))[0] == "未"


def test_当て率は当てない置き換えを除いて数える(tmp_path):
    assert M.coverage(M.Ctx(make(tmp_path))) == (1, 1)


def test_担当の節は台帳から作る(tmp_path):
    text = (make(tmp_path) / M.AGENTS / "planner.md").read_text(encoding="utf-8")
    assert text.startswith("---\nname: planner\n---\n\n計画を作る。\n\n" + M.SECTION)
    assert "| MT-TS-01 | 計画の記載事項 | a. 段ごとの基準 / b. 終わりの判定 | 一部（1/2） | X1 |" in text


# ---------------------------------------------------------------- ME1 台帳の形
@pytest.mark.parametrize("broken", [
    lambda d: method(d).update(status="当てた"),
    lambda d: method(d).update(status="一部"),
    lambda d: method(d).update(id="MT-XX-01"),
    lambda d: method(d).pop("source"),
    lambda d: method(d).update(requires=[]),
    lambda d: method(d)["requires"][1].update(id="a"),
    lambda d: method(d, "MT-RQ-05").pop("reason"),
    lambda d: method(d).update(domain="RQ"),
    lambda d: d["methods"].append(copy.deepcopy(method(d))),
    lambda d: d["customs"].append({"id": "CU-01", "text": "重なり"}),
    lambda d: d["no_method"].append({"target": "x", "category": "なんとなく", "ref": "—"}),
])
def test_ME1_台帳の形が崩れていると出る(tmp_path, broken):
    led = ledger()
    broken(led)
    assert "ME1" in codes(make(tmp_path, led, sync=False), "error")


def test_ME1_慣習の記事に立場が無いと出る(tmp_path):
    led = ledger()
    led["customs"][0]["seen_in"][0].pop("stance")
    assert "ME1" in codes(make(tmp_path, led), "error")


def test_ME1_凍結にある_ID_を消すと出る(tmp_path):
    led = ledger()
    led["methods"] = [method(led)]
    assert "ME1" in codes(make(tmp_path, led), "error")


# ---------------------------------------------------------------- ME2 applied_to
@pytest.mark.parametrize("target", [
    {"kind": "agent", "ref": "no-such-agent"},
    {"kind": "checklist", "ref": "plan.yaml#P.9"},
    {"kind": "tool", "ref": "t.py#no_such_func"},
    {"kind": "schema", "ref": "plan.yaml#levels.no_such_key"},
    {"kind": "viewpoint", "ref": "plan-reviewer#無い観点"},
    {"kind": "tool", "ref": "t.py:12"},
    {"kind": "unknown", "ref": "x"},
])
def test_ME2_applied_to_の先が無いか行番号だと出る(tmp_path, target):
    led = ledger()
    method(led)["applied_to"].append(target)
    assert "ME2" in codes(make(tmp_path, led), "error")


# ---------------------------------------------------------------- ME3 verified_by
@pytest.mark.parametrize("v", [
    {"kind": "check", "ref": "NO1", "sample": "tests/tools/test_s.py::test_X1_が出る"},   # 表に無い番号
    {"kind": "check", "ref": "X1"},                                                      # 見本が無い（ID だけ）
    {"kind": "check", "ref": "X1", "sample": "tests/tools/test_s.py::test_無いテスト"},
    {"kind": "check", "ref": "X1", "sample": "tests/tools/test_s.py::test_番号を見ない"},  # 在るが番号を確かめない
    {"kind": "check", "ref": "X1", "sample": "見本の置き場"},
    {"kind": "test", "ref": "tests/tools/test_s.py::test_無いテスト"},
    {"kind": "measure", "ref": "M-1"},
])
def test_ME3_verified_by_の先が無いか見本が番号を確かめないと出る_数えない(tmp_path, v):
    led = ledger()
    method(led)["requires"][0]["verified_by"] = [v]
    root = make(tmp_path, led)
    assert "ME3" in codes(root, "error")
    assert M.status(M.Ctx(root), method(led))[0] == "未"


# ---------------------------------------------------------------- ME4 凍結の後に足したもの
@pytest.mark.parametrize("add", [
    lambda r: (r / M.AGENTS / "new-agent.md").write_text("新しい担当\n", encoding="utf-8"),
    lambda r: (r / M.CHECKLISTS / "new.yaml").write_text("items: []\n", encoding="utf-8"),
    lambda r: (r / M.LEVELS).write_text(yaml.safe_dump({"levels": {"X1": {}, "X2": {}}}), encoding="utf-8"),
    lambda r: (r / M.VIEWPOINTS).write_text((r / M.VIEWPOINTS).read_text(encoding="utf-8") + "| 新しい観点 | 何か | |\n", encoding="utf-8"),
])
def test_ME4_方法の_ID_も区分も無しに足すと出る(tmp_path, add):
    root = make(tmp_path)
    add(root)
    M.sync(root)
    assert "ME4" in codes(root, "error")


def test_ME4_凍結にあるものと区分を書いたものには掛けない(tmp_path):
    led = ledger()
    led["no_method"] = [{"target_kind": "agent", "target": "new-agent", "category": "内部の整合", "ref": "backlog 251"}]
    root = make(tmp_path, led, sync=False)
    (root / M.AGENTS / "new-agent.md").write_text("新しい担当\n", encoding="utf-8")
    M.sync(root)
    assert "ME4" not in codes(root)


def test_ME4_凍結の一覧が無いと出る(tmp_path):
    root = make(tmp_path)
    (root / M.BASELINE).unlink()
    assert "ME4" in codes(root, "error")


# ---------------------------------------------------------------- ME5 担当の定義の節
def test_ME5_節を手で直すと出る(tmp_path):
    root = make(tmp_path)
    p = root / M.AGENTS / "planner.md"
    p.write_text(p.read_text(encoding="utf-8").replace("一部（1/2）", "当てた（2/2）"), encoding="utf-8")
    assert "ME5" in codes(root, "error")


def test_ME5_節が無いと出る(tmp_path):
    assert "ME5" in codes(make(tmp_path, sync=False), "error")


@pytest.mark.parametrize("rel", [f"{M.AGENTS}/planner.md", f"{M.CHECKLISTS}/plan.yaml"])
def test_ME5_台帳に無い_ID_を書くと出る(tmp_path, rel):
    root = make(tmp_path)
    p = root / rel
    text = p.read_text(encoding="utf-8")
    p.write_text(("MT-TS-99 を当てる\n" + text) if rel.endswith(".md") else text + "# MT-TS-99\n", encoding="utf-8")
    assert "ME5" in codes(root, "error")


# ---------------------------------------------------------------- ME6 当てたにしない
@pytest.mark.parametrize("weaken", [
    lambda d: method(d)["source"].update(body="未確認"),
    lambda d: (d["sources"][0].update(copy="第三者の転載", via="手引き B が引いた値"), method(d)["source"].pop("also", None)),
    lambda d: method(d)["source"].update(ref="SRC-A-x-02"),   # 実務の記事だけ
])
def test_ME6_本文未確認か転載だけなら_当てた_にしない(tmp_path, weaken):
    led = ledger()
    method(led)["requires"][1]["verified_by"] = [{"kind": "test", "ref": "tests/tools/test_s.py::test_番号を見ない"}]
    weaken(led)
    root = make(tmp_path, led)
    assert "ME6" in codes(root, "info")
    assert M.status(M.Ctx(root), method(led))[0] == "一部"


# ---------------------------------------------------------------- ME7 見直しと期限
def test_ME7_見直しが1年より前だと警告(tmp_path):
    assert "ME7" in codes(make(tmp_path), "warn", today=TODAY + datetime.timedelta(days=366))
    assert "ME7" not in codes(make(tmp_path), today=TODAY + datetime.timedelta(days=365))


def test_ME7_出典の期限切れは警告(tmp_path):
    led = ledger()
    led["sources"][0]["expires"] = TODAY - datetime.timedelta(days=1)
    assert "ME7" in codes(make(tmp_path, led), "warn")


# ---------------------------------------------------------------- ME8 値の出どころ
@pytest.mark.parametrize("broken", [
    lambda d: method(d)["practice"]["values"].append({"value": "密度 80 件", "from": "事例", "ref": "SRC-B", "default": True}),
    lambda d: method(d)["practice"]["values"].append({"value": "式", "from": "転載", "ref": "SRC-B", "default": True}),
    lambda d: method(d)["practice"]["values"].append({"value": "x", "from": "うわさ"}),
    lambda d: d["customs"][0].update(default="週 1 回"),
    lambda d: method(d)["practice"]["articles"][0].update(default=True),
    lambda d: method(d)["practice"]["articles"][0]["numbers"][0].update(default=True),
])
def test_ME8_転載や事例を既定にするか慣習に既定の値があると出る(tmp_path, broken):
    led = ledger()
    broken(led)
    assert "ME8" in codes(make(tmp_path, led), "error")


def test_ME8_欄が空の原本に無ければ項目を数えない(tmp_path):
    led = ledger()
    method(led)["requires"][0]["field"] = "plan.yaml#levels.no_such_field"
    root = make(tmp_path, led)
    assert "ME8" in codes(root, "info")
    assert M.status(M.Ctx(root), method(led))[0] == "未"
    method(led)["requires"][0]["field"] = "plan.yaml#levels.exit"
    root = make(tmp_path, led)
    assert "ME8" not in codes(root)
    assert M.status(M.Ctx(root), method(led))[0] == "一部"


# ---------------------------------------------------------------- ME9 出典の一覧と頁
@pytest.mark.parametrize("broken", [
    lambda d: d["sources"][0].pop("url"),
    lambda d: d["sources"][0].pop("fetched"),
    lambda d: d["sources"][0].pop("edition"),
    lambda d: d["sources"][0].update(copy="第三者の転載"),          # via が無い
    lambda d: d["sources"][0].update(copy="まとめ記事"),
    lambda d: d["sources"].append({"id": "SRC-C", "title": "誰も引かない", "publisher": "p", "edition": "1", "url": "https://example.org/c",
                                   "fetched": TODAY, "copy": "原本"}),
    lambda d: method(d)["practice"].update(source=["SRC-NONE"]),
    lambda d: d["sources"][0].pop("kind"),
    lambda d: d["sources"][0].update(kind="まとめ"),
    lambda d: d["sources"][2].pop("author_kind"),
    lambda d: method(d)["practice"]["articles"].append({"ref": "SRC-A-NONE", "says": "無い記事"}),
    lambda d: d["customs"][0]["seen_in"].append({"ref": "SRC-A-NONE", "says": "無い記事", "stance": "supports"}),
])
def test_ME9_出典の一覧の形が崩れていると出る(tmp_path, broken):
    led = ledger()
    broken(led)
    assert "ME9" in codes(make(tmp_path, led), "error")


def test_ME9_取れなかった出典は理由があれば通る(tmp_path):
    led = ledger()
    led["sources"][0].pop("url")
    led["sources"][0]["unreachable"] = "ボットの確かめの頁しか返さない"
    assert "ME9" not in codes(make(tmp_path, led))


def test_ME9_汎用版の頁が台帳と違うと出る(tmp_path):
    root = make(tmp_path / "h")
    payload = tmp_path / "h" / "payload"
    root.rename(payload)
    (tmp_path / "h/bin").mkdir()
    (tmp_path / "h/bin/sync_projects.py").write_text("", encoding="utf-8")
    (tmp_path / "h/docs").mkdir()
    assert "ME9" in codes(payload, "error")
    M.sync(payload)
    assert codes(payload) == set()
    p = tmp_path / "h/docs/sources.md"
    p.write_text(p.read_text(encoding="utf-8") + "手で足した行\n", encoding="utf-8")
    assert "ME9" in codes(payload, "error")


def test_頁は_先頭で要点と引き方が分かる(tmp_path):
    ctx = M.Ctx(make(tmp_path))
    for text in (M.methods_page(ctx), M.sources_page(ctx)):
        head = text.split("\n## ")[0]
        assert "この頁で分かること: " in head and "| 読む人 |" in head
        assert 1 <= sum(x.startswith("- ") for x in head.splitlines()) <= 3
    page = M.methods_page(ctx)
    names = [x[3:] for x in page.splitlines() if x.startswith("## ") and x[3:5] in M.DOMAINS]
    assert names and all(f"(#s-{re.sub(r'[^0-9A-Za-z_ぁ-んァ-ヶー一-龥]+', '-', n)})" in page.split("\n## ")[0] for n in names)   # 工程から、その表へ飛べる
    for word in (M.APPLIED, M.PARTLY, M.NOT_YET, M.NOT_APPLIED, M.SUPERSEDED):
        assert f"| {word} |" in page                                                       # 状態の意味を表で引ける
    for why in ("本文を確かめていない", "第三者の転載だけ", "実務の記事だけ"):              # capped の 3 つの理由を全部書く
        assert why in page.split("\n## ")[0], why


# ---------------------------------------------------------------- 実務の記事の広がり
def test_慣習は同じことを言う別々の書き手が2人以上で広く見られる(tmp_path):
    led = ledger()
    ctx = M.Ctx(make(tmp_path, led))
    assert M.breadth(ctx, led["customs"][0]["seen_in"]).startswith("実務で広く見られる（同じことを言う記事 2 本・書き手 2")
    led["sources"][3].update(author_kind="会社の技術ブログ", publisher="会社 X")   # 同じ書き手の 2 本は 1 と数える
    ctx = M.Ctx(make(tmp_path, led))
    assert M.breadth(ctx, led["customs"][0]["seen_in"]).startswith("実例 1 社・1 人")
    led["customs"][0]["seen_in"][0]["stance"] = "differs"
    led["customs"][0]["seen_in"][1]["stance"] = "related"
    ctx = M.Ctx(make(tmp_path, led))
    assert M.breadth(ctx, led["customs"][0]["seen_in"]) == "同じことを言う記事は無い（別のやり方・別の値の記事 1 本）"


# ---------------------------------------------------------------- status --gaps
def test_gaps_は分ける項目と足す見本とbacklogごとの上がりを数で出す(tmp_path):
    led = ledger()
    method(led)["requires"][0]["verified_by"] = []                      # 未 にする
    method(led)["requires"][0]["partial"] = [{"ref": "X1", "sample": "tests/tools/test_s.py::test_X1_が出る", "covers": "段の基準", "missing": "ほか"}]
    method(led)["requires"][1]["partial"] = [{"ref": "X1", "sample": "tests/tools/test_s.py::test_X1_が出る", "covers": "全部の空き",
                                              "missing": "項目", "why_not_bound": "見本が原本の丸ごとの欠け"}]
    method(led)["backlog"] = [252, 253]
    ctx = M.Ctx(make(tmp_path, led))
    g = M.gaps(ctx)
    assert [(r["method"], r["item"], r["gain"]) for r in g["split"]] == [("MT-TS-01", "a", 1)]
    assert [(r["method"], r["item"]) for r in g["blocked"]] == [("MT-TS-01", "b")]
    assert g["gain_split"] == 1 and g["gain_backlog"] == 1
    assert g["unplanned"] == []
    method(led).pop("backlog")
    method(led)["plan"] = "未（252）。検査を足す"                        # 番号の無い 未 は、足さない（理由）でなければ出す
    assert M.gaps(M.Ctx(make(tmp_path / "2", led)))["unplanned"] == ["MT-TS-01"]
    method(led)["plan"] = "足さない（例の方法）"
    assert M.gaps(M.Ctx(make(tmp_path / "3", led)))["unplanned"] == []
    assert g["backlog"][252] == {"methods": ["MT-TS-01"], "gain": 1, "items": 2}
    assert "当てない" not in str(g)                                      # 当てない の方法は数えない
    text = M.gaps_text(ctx)
    assert "| MT-TS-01 | a | X1 | 段の基準 | ほか |" in text and "| 252 | +1 | 2 | MT-TS-01 |" in text


def test_gaps_一部の方法は当て率の上がりに数えない(tmp_path):
    led = ledger()
    method(led)["backlog"] = [252]
    g = M.gaps(M.Ctx(make(tmp_path, led)))
    assert g["backlog"][252] == {"methods": ["MT-TS-01"], "gain": 0, "items": 1}
    assert g["gain_backlog"] == 0


# ---------------------------------------------------------------- ME8 会社ごとに聞くときの案（ask_hint）
def hinted() -> dict:
    led = ledger()
    for u, n in zip(led["customs"][0]["seen_in"], ("週 1 回 15 分", "週 1 回 30 分")):
        u["numbers"] = [{"value": n, "context": "1 社の運用"}]
    led["customs"][0]["ask_hint"] = {"values": "週 1 回（15〜30 分）", "refs": ["SRC-A-x-01", "SRC-A-x-02"]}
    return led


def test_ME8_案は別々の書き手2本以上の数から幅で出し既定にしない(tmp_path):
    root = make(tmp_path, hinted())
    assert "ME8" not in codes(root, "error")
    ctx = M.Ctx(root)
    assert M.ask_hint(ctx, ctx.ledger["customs"][0]) == "2 社・人の実例で 週 1 回（15〜30 分）"
    assert M.ask_hint(ctx, ledger()["customs"][0]) == "出典なし"


@pytest.mark.parametrize("broken", [
    lambda d: d["customs"][0]["ask_hint"].update(default="週 1 回"),                       # 既定にした
    lambda d: d["customs"][0]["seen_in"][1].pop("numbers"),                                # 数を持たない記事から幅を出した
    lambda d: d["customs"][0]["ask_hint"]["refs"].append("SRC-B"),                         # 慣習の記事でない出典
    lambda d: d["customs"][0]["seen_in"][1].update(stance="differs"),                      # 立場が混ざる
    lambda d: d["customs"][0]["ask_hint"].update(refs=["SRC-A-x-01"]),                     # 1 本だけ
    lambda d: d["sources"][2].update(author_kind="個人", publisher="個人", writer="個人-01"),  # 2 本でも同じ書き手
    lambda d: d["customs"][0].update(ask_hint="週 1 回"),                                  # 形が違う
])
def test_ME8_案が1本の記事や混ざった立場や既定になっていると出る(tmp_path, broken):
    led = hinted()
    broken(led)
    assert "ME8" in codes(make(tmp_path, led), "error")


def test_ME8_違う値を言う記事の案は慣習と違うと示す(tmp_path):
    led = hinted()
    for u in led["customs"][0]["seen_in"]:
        u["stance"] = "differs"
    root = make(tmp_path, led)
    assert "ME8" not in codes(root, "error")
    ctx = M.Ctx(root)
    assert M.ask_hint(ctx, ctx.ledger["customs"][0]).endswith("（台帳の慣習の値と違う）")


# ---------------------------------------------------------------- ME9 書き手の名前を載せない
@pytest.mark.parametrize("broken", [
    lambda d: d["sources"][3].update(publisher="山田 太郎"),                 # 個人の記事に名前
    lambda d: d["sources"][3].update(publisher="個人（yamada_t）"),          # 括弧でハンドル
    lambda d: d["sources"][3].pop("writer"),                                 # 番号が無いと別々の書き手を数えられない
    lambda d: d["sources"][3].update(writer="yamada_t"),                     # 番号の代わりにハンドル
    lambda d: d["sources"][2].update(publisher="会社 X（yamada_t）"),        # 会社の記事に人の名前を足した
])
def test_ME9_記事の書き手の本名やハンドルを載せると出る(tmp_path, broken):
    led = ledger()
    broken(led)
    assert "ME9" in codes(make(tmp_path, led), "error")


def test_個人の書き手は番号で別々かを数える(tmp_path):
    led = ledger()
    led["sources"][2].update(author_kind="個人", publisher="個人", writer="個人-02")
    ctx = M.Ctx(make(tmp_path, led))
    assert M.article_uses(ctx, led["customs"][0]["seen_in"]) == (2, 2)
    led["sources"][2]["writer"] = "個人-01"
    ctx = M.Ctx(make(tmp_path / "2", led))
    assert M.article_uses(ctx, led["customs"][0]["seen_in"]) == (2, 1)


def test_頁は本文と照らした一文と担当の要約のままを分けて出す(tmp_path):
    led = ledger()
    led["customs"][0]["seen_in"][0]["quote"] = "週に一度の定例で共有する。"
    page = M.methods_page(M.Ctx(make(tmp_path, led)))
    assert "本文: 「週に一度の定例で共有する。」" in page
    assert page.count("担当の要約のまま（本文の一文とは照らしていない）") == 2   # 慣習のもう 1 本と方法の 1 本


# ---------------------------------------------------------------- ME10 plan の形と状態の照らし
def unproven(led: dict, plan: str, backlog=None) -> dict:
    method(led)["requires"][0]["verified_by"] = []           # 未 にする
    method(led)["plan"] = plan
    if backlog is None:
        method(led).pop("backlog", None)
    else:
        method(led)["backlog"] = backlog
    return led


@pytest.mark.parametrize("plan,backlog", [
    ("済。ID で引く", None),                      # 未 なのに 済
    ("済。ID で引く", [252]),                     # 番号があっても 済 は 未 と合わない
    ("ID で引く", [252]),                          # 形が無い
    ("未（252）。検査を足す", [253]),              # 番号が違う
    ("未（252・253）。検査を足す", [252]),         # 番号が足りない
    ("足さない（手引きの改訂を待つ）", [252]),     # 足さないのに番号がある
    ("", None),                                    # plan が無い
])
def test_ME10_planの形が無いか状態やbacklogと合わないと落ちる(tmp_path, plan, backlog):
    led = unproven(ledger(), plan, backlog)
    assert "ME10" in codes(make(tmp_path, led), "error")


@pytest.mark.parametrize("plan,backlog", [
    ("未（252）。検査を足す", [252]),
    ("未（252・253）。検査を足す", [253, 252]),
    ("足さない（公的な手引きの改訂を待つ）", None),
])
def test_ME10_未の方法は番号か足さない理由があれば通る(tmp_path, plan, backlog):
    led = unproven(ledger(), plan, backlog)
    assert "ME10" not in codes(make(tmp_path, led), "error")


def test_ME10_当てたになったらplanを済に直す(tmp_path):
    led = ledger()
    method(led)["requires"].pop()                           # 項目 a だけ → 当てた
    method(led).update(plan="未（252）。検査を足す", backlog=[252])
    assert "ME10" in codes(make(tmp_path, led), "error")
    method(led).update(plan="済。X1 で確かめる")
    assert "ME10" not in codes(make(tmp_path / "2", led), "error")
