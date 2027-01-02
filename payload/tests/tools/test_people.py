import pathlib

import pytest

import people


def _root(tmp_path: pathlib.Path) -> pathlib.Path:
    p = tmp_path / people.PEOPLE_FILE
    p.parent.mkdir(parents=True)
    p.write_text("items:\n  - {id: SH-02, role: 営業事務}\n  - {id: SH-16, role: 開発側の PM, label: 開発 PM}\n", encoding="utf-8")
    return tmp_path


def test_人の_ID_を呼び名にする_知らない_ID_はそのまま(tmp_path):
    pp = people.load(_root(tmp_path))
    assert pp.name("SH-16") == "開発側の PM" and pp.name("SH-16", short=True) == "開発 PM"
    assert pp.names(["SH-02", "SH-99"]) == ["営業事務", "SH-99"]


def test_文の中の_ID_を置き換え_呼び名と並んだ括弧の_ID_は消す(tmp_path):
    pp = people.load(_root(tmp_path))
    assert pp.humanize("SH-02 が登録し、開発側の PM（SH-16）が確かめる") == "営業事務が登録し、開発側の PMが確かめる"
    assert pp.humanize("担当: 営業事務（SH-02・SH-16）") == "担当: 営業事務"
    assert pp.humanize(None) == "" and pp.humanize("ID なし") == "ID なし"


def test_原本が無ければ_ID_をそのまま返す(tmp_path):
    assert people.load(tmp_path).name("SH-02") == "SH-02"


def test_説明の文の_ID_を名前に_参照だけの_ID_は消す(tmp_path):
    root = _root(tmp_path)
    (root / "docs/x.yaml").write_text("items:\n  - {id: FN-007, name: 契約の単価の当てはめ}\n  - {id: BP-02, name: 出荷}\n", encoding="utf-8")
    n = people.load_names(root)
    assert n.prose("当たった単価（FN-007）を表示する。扱いは TBD（INQ-071）") == "当たった単価を表示する。扱いは TBD"
    assert n.prose("FN-007 を通し BP-02 へ") == "契約の単価の当てはめを通し 出荷へ"
    assert n.prose("自分の医療機関の注文だけ（案。INQ-025 で確かめる）") == "自分の医療機関の注文だけ（案。問合せで確かめる）"
    assert n.prose("扱いは未決（INQ-003・INQ-005）") == "扱いは未決"
    assert n.prose("SH-02 が登録する") == "営業事務が登録する"


def test_括弧の中の_ID_を消した跡に空白や区切りを残さない(tmp_path):
    n = people.load_names(_root(tmp_path))
    assert n.prose("扱い（どれかは INQ-003）") == "扱い（どれかは問合せ一覧のとおり）"   # 番号が述部なら、文を切らずに置き場所を書く
    assert n.prose("扱い（INQ-003・ ）") == "扱い"


def test_呼び名の後ろに並んだ_ID_で呼び名を二重にしない(tmp_path):
    pp = people.load(_root(tmp_path))
    assert pp.humanize("記録は開発側の PM SH-16 がする") == "記録は開発側の PM がする"
    assert pp.humanize("決裁は開発側 SH-16。") == "決裁は開発側の PM。"


def test_日本語の文で名前を入れた所は前後の空白を詰める(tmp_path):
    root = _root(tmp_path)
    (root / "docs/x.yaml").write_text("items:\n  - {id: FN-007, name: 契約の単価の当てはめ}\n  - {id: FN-008, name: 出荷の指示}\n", encoding="utf-8")
    n = people.load_names(root)
    assert n.prose("先に FN-007 を通し、次に FN-008 へ") == "先に契約の単価の当てはめを通し、次に出荷の指示へ"
    assert n.prose("SH-02 が FN-007 を使う") == "営業事務が契約の単価の当てはめを使う"
    assert n.prose("担当は SH-16 です") == "担当は開発側の PM です"


def test_隣が英数字や_ID_や記号の空白は残し_置き換えない_ID_の前後も変えない(tmp_path):
    root = _root(tmp_path)
    (root / "docs/x.yaml").write_text("items:\n  - {id: FN-007, name: 契約の単価の当てはめ}\n  - {id: FN-008, name: CSV の取り込み}\n", encoding="utf-8")
    n = people.load_names(root)
    assert n.prose("API FN-007 v2") == "API 契約の単価の当てはめ v2"
    assert n.prose("FN-007 FN-008") == "契約の単価の当てはめ CSV の取り込み"
    assert n.prose("FN-007 → FN-008") == "契約の単価の当てはめ → CSV の取り込み"
    assert n.prose("先に FN-099 を通す") == "先に FN-099 を通す"
    assert n.humanize("先に SH-99 が確かめる") == "先に SH-99 が確かめる"
    assert n.prose("先に\nFN-007\nを通す") == "先に\n契約の単価の当てはめ\nを通す"


def test_種類の言葉と名前の間の空白は区切りなので残す(tmp_path):
    root = _root(tmp_path)
    (root / "docs/x.yaml").write_text("items:\n  - {id: FN-007, name: 契約の単価の当てはめ}\n  - {id: DOC-R01, name: 業務要件定義書}\n", encoding="utf-8")
    n = people.load_names(root)
    assert n.prose("詳細 DOC-R01 第 3 部") == "詳細 業務要件定義書 第 3 部"
    assert n.prose("機能 FN-007 を通す") == "機能 契約の単価の当てはめを通す"
    assert n.prose("担当 SH-02 が登録する") == "担当 営業事務が登録する"
    assert people.load(root).humanize("担当 SH-02 が登録する") == "担当 営業事務が登録する"


def _names(tmp_path, items: dict[str, str]):
    root = _root(tmp_path)
    (root / "docs/x.yaml").write_text("items:\n" + "".join(f"  - {{id: {i}, name: {v}}}\n" for i, v in items.items()), encoding="utf-8")
    return people.load_names(root)


@pytest.mark.parametrize("name, text, want", [
    # 名詞の隣の空白は区切り。詰めると 2 つの言葉がつながって読めなくなる
    ("電話の受注の入力の誤り", "FN-001 受注の確定", "電話の受注の入力の誤り 受注の確定"),
    ("注文の取り込み", "FN-001 取り込めなかったデータの扱い", "注文の取り込み 取り込めなかったデータの扱い"),
    ("期限の記録", "FN-001 ロット番号等の読み取り", "期限の記録 ロット番号等の読み取り"),
    ("商品の出荷", "FN-001 了承の記録", "商品の出荷 了承の記録"),
    ("社内メニュー", "メニュー FN-001 の送信エラー", "メニュー 社内メニューの送信エラー"),
    ("医療機関", "用語集の候補 FN-001 に反映", "用語集の候補 医療機関に反映"),
    ("出荷実績の受信", "結合テスト FN-001 から", "結合テスト 出荷実績の受信から"),
    ("送信エラー一覧", "画面として FN-001 送信エラー一覧を足す", "画面として送信エラー一覧 送信エラー一覧を足す"),
    # 平仮名で終わる名詞（問合せ・扱い・読み取り）の後ろも区切り
    ("出荷の指示", "経理への問合せ FN-001 を確かめる", "経理への問合せ 出荷の指示を確かめる"),
    ("出荷の指示", "在庫の扱い FN-001 を確かめる", "在庫の扱い 出荷の指示を確かめる"),
    ("出荷の指示", "番号の読み取り FN-001 を通す", "番号の読み取り 出荷の指示を通す"),
    # 名前の端が英数字の側は、日本語との間の半角の空白を残す
    ("PostgreSQL", "版は FN-001", "版は PostgreSQL"),
    ("DB", "インフラ設計の FN-001 の版", "インフラ設計の DB の版"),
    ("EDI の注文", "数量が数かは FN-001", "数量が数かは EDI の注文"),
    ("EDI の注文", "（要件 FN-001 の取り込み）", "（要件 EDI の注文の取り込み）"),
    ("画面と API", "FN-001 と同じ", "画面と API と同じ"),
    ("CSV の取り込み", "先に FN-001 を通す", "先に CSV の取り込みを通す"),
    ("在庫引当 API", "FN-001 を呼ぶ", "在庫引当 API を呼ぶ"),
    ("IT 部門", "決裁は FN-001。", "決裁は IT 部門。"),
    ("受注", "コード FN-001 を参照", "コード 受注を参照"),
])
def test_名詞の隣と英数字の側の空白は詰めない(tmp_path, name, text, want):
    assert _names(tmp_path, {"FN-001": name}).prose(text) == want


def test_参照の言葉も名詞の後ろでは詰めない(tmp_path):
    n = _names(tmp_path, {})
    assert n.prose("経理への問合せ INQ-001 で聞く") == "経理への問合せ 問合せで聞く"
    assert n.prose("問合せの候補 INQ-001 の回答待ち") == "問合せの候補 問合せの回答待ち"


def test_呼び名の端が英数字なら人の_ID_でも空白を残す(tmp_path):
    pp = people.load(_root(tmp_path))
    assert pp.humanize("記録は SH-16 がする") == "記録は開発側の PM がする"
    assert pp.humanize("扱い SH-02 が登録する") == "扱い 営業事務が登録する"


def test_ID_の後ろに同じ名前が括弧で並ぶときは_名前を_2_回出さない():
    """原本や雛形の「DOC-D14（帳票一覧）」が「帳票一覧（帳票一覧）」になった（backlog 675）。"""
    pp = people.Names([{"id": "DOC-D14", "name": "帳票一覧"}, {"id": "BP-01", "name": "受注"}], [])
    assert pp.prose("一覧は設計の DOC-D14（帳票一覧）、レイアウトは帳票詳細設計書で確定") == "一覧は設計の帳票一覧、レイアウトは帳票詳細設計書で確定"
    assert pp.prose("BP-01（受注）の後で出荷する") == "受注の後で出荷する"
    assert pp.prose("BP-01（出荷の前の段）の後") == "受注（出荷の前の段）の後"


def test_名前に括弧がある物や_かぎ括弧_コロンで書いた名前も_1_回だけ(tmp_path):
    root = _root(tmp_path)
    (root / "docs/x.yaml").write_text("items:\n  - {id: FN-007, name: 受注の登録（新規）}\n", encoding="utf-8")
    n = people.load_names(root)
    for text in ("FN-007（受注の登録（新規））を使う", "FN-007「受注の登録（新規）」を使う", "FN-007: 受注の登録（新規）を使う", "FN-007：受注の登録（新規）を使う"):
        assert n.prose(text) == "受注の登録（新規）を使う", text
    assert n.prose("FN-007「別の名前」を使う") != "「別の名前」を使う"   # 違う名前のときは、番号の置き換えを残す
