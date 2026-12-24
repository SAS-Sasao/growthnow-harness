"""テストの段ごとの仕様書（内部結合 DOC-T03・外部結合 DOC-T06・総合 DOC-T07）の章の表（design_books の view）のテスト。

オーナー（2026-12-25）「内部と外部結合の分けは必須だね」。章と列は design-docs の schemas.md「段ごとの仕様書の章と列」。
"""
import copy

import design_books as DB
from test_level_cover import BR, FEATURE, FUNCS, IFS, ITS, SCREENS, STS, TP, XTS


def model(**over):
    m = DB.Model()
    y = {"functions": FUNCS, "screens": SCREENS, "interfaces": IFS, "integration-tests": ITS, "external-tests": XTS,
         "system-tests": STS, "req:business-requirements": BR, "req:test-plan": TP}
    for k, v in (y | over).items():
        if v is not None:
            m.y[k] = copy.deepcopy(v)
    m.features = DB.parse_feature(FEATURE, "specs/features/main/order.feature")
    m.index()
    return m


def rows_of(m, view):
    cols, rows, _ = DB.view_rows(m, view)
    return [c[0] for c in cols], [[DB.cell_text(v) for v in r] for r in rows]


def test_新しい章の表は元の原本を持つ():
    for v in ("it_links", "xt_partners", "xt_scenarios", "xt_patterns", "xt_cover", "st_scenarios", "st_steps", "st_cover"):
        assert v in DB.VIEW_SOURCES, v


def test_外部結合_相手と環境の表は_IF_ごとに相手の窓口とつなぐ日程を出す():
    cols, rows = rows_of(model(), "xt_partners")
    assert cols[:3] == ["外部 IF", "相手のシステム", "向き"] and "つなぐ日程" in cols and "相手の準備" in cols
    first = " ".join(rows[0])
    assert "倉庫出荷指示" in first and "相手の検証環境" in first and "2027-09 第 2 週" in first


def test_外部結合_パターンの表に観点を出し_成績の列に相手の確認者がある():
    cols, rows = rows_of(model(), "xt_patterns")
    assert "観点" in cols and any("再送" in " ".join(r) for r in rows)
    assert [c[0] for c in DB.RECORD_COLS["xt_patterns"]] == ["結果", "確認日", "確認者", "相手の確認者"]
    assert [c[0] for c in DB.RECORD_COLS["st_steps"]] == ["結果", "確認日", "確認者"]


def test_外部結合_外部_IF_との対応に足りない観点を出す():
    xts = copy.deepcopy(XTS)
    xts["items"][0]["patterns"] = [p for p in xts["items"][0]["patterns"] if p["aspect"] != "再送"]
    _, rows = rows_of(model(**{"external-tests": xts}), "xt_cover")
    line = next(" ".join(r) for r in rows if "倉庫出荷指示" in r[0])
    assert "再送" in line.split("倉庫出荷指示の送信")[-1]   # 確かめるパターンの後ろの「足りない観点」に再送


def test_総合_シナリオ一覧と手順の表は業務フローと手順の_ID_を出す():
    cols, rows = rows_of(model(), "st_scenarios")
    assert "通す業務フロー" in cols and "総合テストの観点" in cols and "受注" in " ".join(rows[0])
    cols, rows = rows_of(model(), "st_steps")
    assert "業務の手順" in cols and "行き着く終わり" in cols
    assert any("BP-01-S02" in " ".join(r) and "受注が確定になる" in " ".join(r) for r in rows)


def test_総合_業務フローと観点との対応に足す候補を出す():
    sts = copy.deepcopy(STS)
    sts["items"][0]["processes"] = ["BP-01"]
    _, rows = rows_of(model(**{"system-tests": sts}), "st_cover")
    assert any("請求" in r[1] and "足す候補" in " ".join(r) for r in rows)


def test_内部結合_機能のつながりとの対応は確かめるシナリオの名前を出す():
    _, rows = rows_of(model(), "it_links")
    line = next(" ".join(r) for r in rows if "SC-01→SC-02" in " ".join(r))
    assert "電話の注文の登録から出荷指示まで" in line


def test_内部結合_受け入れのシナリオとの対応は内部結合の段のシナリオだけ():
    m = model()
    for sc in m.features:
        sc["tags"] = sc["tags"] + (["@api"] if "@api" not in sc["tags"] else [])
    _, rows = rows_of(m, "it_gherkin")
    names = [r[0] for r in rows]
    assert "受注を登録すると確定する" in names and "倉庫へ出荷指示を送る" not in names and "受注から請求まで" not in names


def test_外部結合_成績書のパターンの表に回した相手を出し_外部_IF_との対応に本物でまだの数を出す():
    xts = copy.deepcopy(XTS)
    xts["items"][0]["patterns"][0]["ran"] = [{"with": "模擬", "on": "2027-08-01", "result": "合格"}]
    m = model(**{"external-tests": xts})
    cols, rows = rows_of(m, "xt_patterns")
    assert "回した相手" in cols
    i = cols.index("回した相手")
    assert "模擬 合格（2027-08-01）" in rows[0][i] and "本物 まだ" in rows[0][i]
    cols, rows = rows_of(m, "xt_cover")
    assert "本物でまだ" in cols
    line = next(r for r in rows if "倉庫出荷指示" in r[0])
    assert line[cols.index("本物でまだ")] == str(len(xts["items"][0]["patterns"]))
