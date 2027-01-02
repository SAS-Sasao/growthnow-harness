"""公開に出す案件概要に、出してはいけない金額が載らないこと（tools/estimate.py の public_hits。書き方の読み取りは tools/money.py）。

決まりは 2 つ。書き方を 1 つずつ足して追いかけない。
(a) 見積の単金・原価・粗利・見積の合計と同じ値の数は、単位の書き方や続く語に依らず止める。除くのは、数える物の名詞が直に続くとき
    （160 万件）だけ。月・人・時間は数える物に入れない（160 万 月額・160 万 人月 が単金のため）
(b) 単金・人月単価・原価・粗利・利益・値引きの語と同じ文か表の行にある数と率は止める。通貨の記号の付いた数は、客先向けの文書に出ている
    額でなければ止める。月額・外注費・予算・総額のように金額だと分かる語と同じ文にある万・億の数は、円が無くても通貨の付いた数と同じに扱う
STOPS と PASSES は、独立レビューが試した入力の全部（この表に無い書き方で抜けたら、ここに足す）。
"""
import pathlib
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import estimate  # noqa: E402

STOPS = [
    # 前から止まっていた書き方
    "PM は 160 万円", "PM は １６０万円", "PM は 1,600 千円", "PM は百六十万円", "PM は 160 万", "PM は160万/月", "PM は160万/人月", "ＰＭは１６０万／月",
    "PM は 1.6 百万", "PM は 1.6 百万円", "PM は 160&nbsp;万円", "PM は 160 万\n円", "PM は 1600000円", "PM は 1，600，000円", "PM は 一六〇万",
    "PM は 160 万・SE は 130 万", "PM は 160万（1 人月）", "PM は 160 万ずつ", "PM の月額 1600000", "PM の月額 1,600,000", "PM は 1 日 8 万円",
    "約 161 万円", "SE と PM で 290 万円", "PM は 150 万円台後半", "PM は 1 時間 1 万円", "PM は 160 万5千円より安い", "PM は 1600 000 円",
    # (a) 後ろに月・人・時間などが続く
    "PM は 160万 月額で契約", "PM は 160 万 人月で見積った", "PM は 160万 時間外込み", "PM は 160万 分", "PM は 160万 本人希望", "PM は 160万 日割り 8 万",
    "PM は 1 日 8 万", "PM は 1 日 80,000", "PM は 160 万程度", "PM は 160 万以上", "PM は 160 万 社内の単価", "PM は 160 万台",
    "PM は 160 万 データ整備の分", "PM は 160 万 機能追加の分", "PM は 160 万 点検", "PM は 1600000 件名",
    # (a) 単位の書き方
    "PM は 160（万円）", "PM は 1600 (千円)", "PM は 1,600（千円）", "単価（万円）: 160", "PM は 1,600K 円", "PM は 1,600k", "PM は 1.6M 円", "PM は 1.6 M円",
    "PM は 1.6M", "PM は 160 萬円", "PM は 160 マン円", "PM は 160 まん円", "PM は 壱百六拾萬円", "PM は百六十萬円", "PM は 1'600'000 円", "PM は 1.600.000 円",
    "PM は 1_600_000 円", "PM は JPY 1,600,000", "PM は 160.55555 万円", "PM は 16 0 万円", "PM は⑯0 万円",
    # (b) 通貨の記号の付いた数
    "PM は $10,000", "PM は 10,000 USD", "PM は 10,000 ドル", "予算は 12,345 円", "予算は ¥12,345",
    # (b) 円の付かない万・億。金額だと分かる語と同じ文にある
    "協力会社は月額 90 万", "協力会社は人月 90 万で頼む", "PM は人月 200 万", "987 万で受ける", "提示額は 4,500 万", "予算は 4,500 万", "総額 4,500 万",
    "人件費 987 万", "外注費は 987 万", "リスク費 300 万", "日額 9 万で頼む", "単価は 90 万", "委託費は 1.2 億", "費用は九百万", "合計 3 億 2,000 万",
    "費用は 90〜100 万", "合計 90 万 人月", "費用は 7 万人の利用で 987 万", "<table><tr><td>外注費</td><td>987 万</td></tr></table>",
    # (b) 語と同じ文にある数と率
    "PM の人月単価は 160", "人月単価は PM-160・SE-130", "原価は BR-160 万円", "単価は人月 160", "粗利 35%", "粗利は 3 割", "原価は 900", "原価 9,000,000", "利益は 3000000", "利益率 0.2 で値付けする", "値引き 10%",
    "原価率 62%", "見積の総額は 45,000,000", "粗利 35%・原価率 62%・原価 9,000,000 を下げる",
    # 表の行（同じ行の語と数・列の見出し）
    "<table><tr><td>粗利</td><td>35%</td></tr></table>", "<table><tr><td data-label=\"原価\">9000000</td></tr></table>",
    "<table><tr><td data-label=\"作業\">設計</td><td data-label=\"単価（千円）\">1,600</td></tr></table>", "<svg><title>PM 160 万円</title></svg>",
    "<img alt=\"PM は 160 万円\">", "<p>PM は <b>160</b> 万円</p>", "<p>PM は 160<br>万円</p>", "<table><tr><td>PM</td><td>160</td><td>万円</td></tr></table>",
]
PASSES = [
    "受注は 160 万件", "3 万行を 5 分で取り込む", "2 万画素", "10 万レコードまで", "千代田区", "2026 年 12 月 25 日", "1,600 件", "応答 3 秒", "百貨店の受注",
    "万一のときは手で直す", "数万件", "160 万回/日", "億単位の件数", "10 万超の明細", "明細が 10 万を超えるとき", "ピークは 1 分 2 万", "30 万 PV", "10 万ユーザー",
    "5 万 SKU", "1 万 2 千件", "上限は 100 万まで", "三万の医療機関", "一万店", "2 万トランザクション", "10万行", "50 万 件", "10 万セッション", "10 万リクエスト",
    "1 億 2,000 万件", "10 万の問合せ", "5 万アイテム", "1 万枚", "4 万コード", "10 万品目", "最大 10 万 / 日", "1 万以上", "160 万明細", "80,000 件", "160 万 明細", "160 万データを移す", "160 万 受注の月",
    # 誤って止まっていた形
    "端数は 1 円未満を切り捨てる", "1 円未満を切り捨て", "1 日 3 万の受注", "10 万錠を超える", "千円単位で表示", "万円単位", "1 円単位", "円単位で丸める",
    "20 万袋", "10 万錠", "3 万箱", "10 万包装", "2 万ケース", "10 万程度", "160 万錠", "160 万箱", "160 万袋", "160 万ケース", "百円未満は切り上げる",
    # 金額だと分かる語と同じ文にあっても、数え方の言葉が直に続く数は金額でない
    "合計 7 万人", "費用は 7 万人の利用で決まる", "合計 3 万件", "予算の対象は 1 億レコード", "合計 3 万時間", "合計 2 万名", "合計 5 万回", "総額の明細は 3 万行",
    "合計 7 万人分の履歴", "消費は 1 日 3 万", "費やす時間は 1 万以上", "費用の表は 12 行",
    # 円の字が通貨でない
    "0 円の明細", "円グラフ", "No. 12 円滑な移行", "3 円滑に進める", "2027-04 円安の影響", "第 3 四半期 円滑化", "FN-012 円の端数", "BR-003 円未満の端数",
    "JPY 建て", "ISO 4217 JPY", "2026-12-25 円の丸め",
    # 語があっても、文書の中の番号と日付は数でない
    "BR-012 粗利の計算式を決める", "原価の一覧は DOC-R02 と FN-012-1 にある", "原価の持ち方は 2026-12-25 に決めた", "原価の論点が 3 件残る", "第 2 章の利益の定義", "不利益にならない 3 つの条件", "原価の一覧を出す",
    "<table><tr><td>原価の扱い</td><td>決める</td></tr><tr><td>応答</td><td>3 秒</td></tr></table>",
]


@pytest.fixture(scope="module")
def case(tmp_path_factory):
    import test_internal_pages as T
    return T._issue_case(tmp_path_factory.mktemp("money") / "a", "照会の並び順")


@pytest.mark.parametrize("text", STOPS)
def test_公開に出す文にあると止まる書き方(case, text):
    assert estimate.public_hits(case, text)


@pytest.mark.parametrize("text", PASSES)
def test_公開に出す文にあっても止めない書き方(case, text):
    assert estimate.public_hits(case, text) == []


def test_見積の合計_原価_粗利と同じ値は_円が無くても止める(tmp_path):
    import test_internal_pages as T
    root = T._issue_case(tmp_path, "x")
    p = estimate.est_path(root)
    est = yaml.safe_load(p.read_text(encoding="utf-8"))
    est["pricing"] = {"margin_rate": 0.2, "cost_ratio": 0.7}
    p.write_text(yaml.safe_dump(est, allow_unicode=True, sort_keys=False), encoding="utf-8")
    m = estimate.internal_model(est)
    rows = {r["item"]: r["amount"] for r in m["pricing"]}
    want = {m["plan_amount"], m["calc"]["amount"], rows["原価"], rows["今の金額での利益"], rows["提示額の目安"]}
    assert all(v and v >= 1000 for v in want)
    for v in want:
        assert estimate.public_hits(root, f"全体で {v:,} になる"), v
        assert estimate.public_hits(root, f"全体で {v:,} 件になる") == [], v


def test_出してよい額は_客先向けの節にある金額だけで_見積の知らない鍵の中の額は数えない(tmp_path):
    import test_internal_pages as T
    root = T._issue_case(tmp_path, "x")
    p = estimate.est_path(root)
    body = p.read_text(encoding="utf-8")
    assert estimate.public_hits(root, "5 万円以上の受注")
    p.write_text(body + "\ninternal_memo: 見込みは 987 万円\n", encoding="utf-8")
    assert estimate.public_hits(root, "見込みは 987 万円")
    scope = root / "docs/01-requirements/01-requests/scope.yaml"
    scope.parent.mkdir(parents=True, exist_ok=True)
    scope.write_text("in_scope: [受注]\nassumptions: [5 万円以上の受注は課長が承認する]\n", encoding="utf-8")
    assert estimate.public_hits(root, "50,000 円以上の受注") == []                       # 書き方が違っても同じ額
    assert estimate.public_hits(root, "合計 5 万以上の受注") == [] and estimate.public_hits(root, "合計 7 万以上の受注")   # 円の無い万も同じ一覧で比べる
    assert estimate.public_hits(root, "$50,000 以上の受注")                             # 通貨が違えば別の額


@pytest.mark.parametrize("name", ["estimate.yml", "Estimate.yaml", "estimate_v2.yaml", "estimate-社内.yml"])
def test_見積の原本の名前が違って見つからないときは載せない(tmp_path, name):
    import test_internal_pages as T
    root = T._issue_case(tmp_path, "x")
    p = estimate.est_path(root)
    p.rename(p.with_name(name))
    assert estimate.public_hits(root, "照会の並び順")
