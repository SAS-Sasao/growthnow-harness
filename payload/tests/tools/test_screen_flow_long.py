"""想定の画面の遷移図: 画面の名前が長くて箱が伸びても、同じ列の下の箱と重ならない。"""
import diagrams as dg
import figure_lint

LONG = "受注の内容を確かめて在庫を引き当てる画面（取引先ごとの例外があるときは、営業の担当が内容を確かめてから登録する）"


def test_長い名前の画面の箱が_下の箱と重ならない():
    screens = [{"id": "SC-01", "name": "ログイン", "type": "ログイン・認証"},
               {"id": "SC-02", "name": LONG, "type": "検索と一覧", "to": ["SC-04"]},
               {"id": "SC-03", "name": "出荷の一覧", "type": "検索と一覧", "to": ["SC-04"]},
               {"id": "SC-04", "name": "受注の登録", "type": "登録・更新"}]
    html = dg.fig_screen_flow({"functional-requirements": {"screens": screens}}, doc_id="DOC-R02")
    assert "取引先ごとの例外" in html
    assert figure_lint.lint_svg(html) == []
