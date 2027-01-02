"""名前の決まり（オーナー指摘 102。tools/naming.py と spec_check の T4）: 業務・業務の区分・機能・画面・帳票・バッチ・外部 IF・用語の名前は
業務用語の複合名詞。「〜の〜」の言い換えと文の形を警告し、案を出す。誤検出を少なくする条件も確かめる。"""
import pathlib

import naming
import spec_check
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_動作の名詞の言い換えは送り仮名を落とした複合名詞を案に出す():
    assert naming.advise("受注の受け付け") == ("「〜の〜」の言い換え", "受注受付")
    assert naming.advise("受注の確かめ")[1] == "受注確認"
    assert naming.advise("出荷の指示")[1] == "出荷指示"
    assert naming.advise("在庫の引き当て")[1] == "在庫引当"
    assert naming.advise("請求の締め")[1] == "請求締め"
    assert naming.advise("入金の消し込み")[1] == "入金消込"
    assert naming.advise("受注の登録（営業事務）")[1] == "受注登録（営業事務）"   # 括弧書きの補いは後ろに戻す
    assert naming.advise("契約の単価")[1] == "契約単価"   # 名詞どうし


def test_文の形は案を出さずに示す():
    assert naming.advise("注文を受ける") == ("文（「〜を〜」「〜する」）になっている", "")
    assert naming.advise("受注登録する")[0].startswith("文")


def test_合う名前と機械では決めない句は示さない():
    for ok in ("受注受付", "出荷指示連携", "受注登録（見本）", "ログイン", "利用者と権限の管理", "与信の超過の承認",
               "止まった受注の承認", "営業事務による受注の登録", "取り込めなかった注文の一覧", "医療機関向けの注文の画面と帳票", "", None):
        assert naming.advise(ok) is None, ok


def test_用語集の用語をのでつないだ名前は句でも案を出す():
    assert naming.advise("与信の超過の承認", {"与信超過"}) == ("用語集の用語を「の」で言い換えている", "与信超過の承認")
    assert naming.advise("与信の超過の承認", {"与信超過承認"})[1] == "与信超過承認"


def make(tmp: pathlib.Path, files: dict[str, object]) -> pathlib.Path:
    (tmp / "project.yaml").write_text("project: {name: 試しの案件, business: main}\n", encoding="utf-8")
    for rel, doc in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return tmp


def t4(root):
    rep = spec_check.run(root, None, False)
    return [i for i in rep.items if i["code"] == "T4"]


def test_spec_check_の_T4_は業務と区分と機能と画面と設計と用語の名前を警告で見る(tmp_path):
    R = "docs/01-requirements"
    root = make(tmp_path, {
        f"{R}/02-business/business-requirements.yaml": {"processes": [
            {"id": "BP-01", "name": "受注", "phases": [{"id": "PH-01", "name": "受注の受け付け"}, {"id": "PH-02", "name": "与信"}]},
            {"id": "BP-02", "name": "マスタの管理"}]},
        f"{R}/03-system/functional-requirements.yaml": {
            "items": [{"id": "FN-001", "name": "受注の登録", "kind": "機能"}, {"id": "FN-002", "name": "受注一覧", "kind": "帳票"},
                      {"id": "FN-003", "name": "注文を受け付ける", "kind": "機能"}],
            "screens": [{"id": "SC-01", "name": "受注登録", "label": "受注の登録"}]},
        f"{R}/shared/glossary.yaml": {"items": [{"id": "TM-001", "term": "出荷の指示"}, {"id": "TM-002", "term": "受注受付"}]},
        "docs/02-design/01-functions/functions.yaml": {"items": [{"id": "FN-001", "name": "受注の登録"}]},
        "docs/02-design/03-interfaces/interfaces.yaml": {"items": [{"id": "IF-01", "name": "倉庫への出荷の指示"}]},
    })
    hits = t4(root)
    assert all(i["level"] == "info" for i in hits)   # 重さは低
    msg = "\n".join(i["msg"] for i in hits)
    assert "業務の区分「受注の受け付け」（BP-01 の PH-01）" in msg and "「受注受付」にする（用語集にある）" in msg
    assert "業務「マスタの管理」" in msg and "用語集に「マスタ管理」が無い" in msg
    assert "機能「受注の登録」（FN-001）" in msg and msg.count("「受注の登録」（FN-001）") == 1   # 要件と設計で同じ ID・名前は 1 回
    assert "機能「注文を受け付ける」（FN-003）" in msg and "文は説明の欄に書く" in msg
    assert "画面の短い名前「受注の登録」（SC-01）" in msg and "用語「出荷の指示」（TM-001）" in msg
    assert "受注一覧" not in msg and "「与信」" not in msg
    assert "外部 IF「倉庫への出荷の指示」" not in msg   # 句（倉庫への出荷）は機械では決めない


def test_汎用版の見本と雛形は名前の決まりに合う():
    flow = yaml.safe_load((ROOT / "templates/slides/sample-flow.yaml").read_text(encoding="utf-8"))
    names = [p["name"] for p in flow["processes"]] + [ph["name"] for p in flow["processes"] for ph in p.get("phases", [])]
    cs = yaml.safe_load((ROOT / "templates/checklists/common-screens.yaml").read_text(encoding="utf-8"))
    names += [c["name"] for c in cs["items"]]
    assert [n for n in names if naming.advise(n)] == []


# ---------------------------------------------------------------- 処理・確認・状態の呼び名（オーナー指摘 130。2026-12-21）
def test_和語の名詞を含む名前は漢語を案に出す():
    assert naming.advise("与信比べ") == ("処理・確認の呼び名が和語", "与信確認")
    assert naming.advise("販売許可の確かめ")[1] == "販売許可確認"
    assert naming.advise("契約単価の当てはめ（出荷）")[1] == "契約単価確定（出荷）"
    assert naming.advise("与信の限度との比べ") == ("処理・確認の呼び名が和語", "")   # 句は案を作らない
    assert naming.advise("与信確認") is None


def test_文の中の呼び名は名詞だけを見て_動詞は見ない():
    got = naming.text_hits("販売許可の確かめと与信比べを行う。確かめの結果を残し、後の突き合わせへ渡す。")
    assert got == [("販売許可の確かめ", "販売許可確認"), ("与信比べ", "与信確認"), ("確かめ", "確認"), ("突き合わせ", "照合")]
    for ok in ("与信を比べ、超えたら保留", "担当が確かめ、記録する", "毎朝突き合わせる", "件数を毎朝突き合わせ、ずれを出す",
               "許可を確かめていない", "契約単価を当てはめた受注", "前の版と比べ、直す"):
        assert naming.text_hits(ok) == [], ok


def test_状態の値は動詞の形を業務の名詞にする():
    assert naming.state_form("請求した") == ["請求確定", "請求済"]
    assert naming.state_form("出荷の指示を送った") == ["出荷指示確定", "出荷指示済"]
    assert naming.state_form("受け取った") == ["受信確定", "受信済"]
    assert naming.state_form("送り中") == ["送信中"]
    assert naming.state_form("出せた") == []   # 案は作れないが、指摘する
    assert naming.state_form("探している") == []
    for ok in ("請求確定", "請求済", "取り消し", "打ち切り", "未送信", "一部出荷", "（始まり）", "", None):
        assert naming.state_form(ok) is None, ok


def test_状態の値の済みは送り仮名なしの済にする():
    assert naming.state_form("出荷済み") == ["出荷済"]
    assert naming.state_form("入金済み") == ["入金済"]
    assert naming.state_form("済み") == ["済"]
    assert naming.state_form("消込済") is None


def test_案件の表で例外にした値は指摘しない():
    rules = {**naming.DEFAULT_RULES, "allow": ["出荷した", "与信比べ"]}
    assert naming.state_form("出荷した", rules) is None
    assert naming.text_hits("与信比べを行う", rules) == []
    assert naming.advise("与信比べ", rules=rules) is None


def test_spec_check_の_T4_状態と_T4_文は原本の場所ごとにまとめて出し_状態は中(tmp_path):
    R = "docs/01-requirements"
    root = make(tmp_path, {
        f"{R}/02-business/business-requirements.yaml": {"processes": [
            {"id": "BP-01", "name": "受注", "summary": "販売許可の確かめの後、与信比べをする",
             "states": {"of": "受注", "order": ["登録", "請求した"], "transitions": [{"from": "登録", "to": "請求した"}]}}]},
        "specs/design/main/entities/EN-001.yaml": {"id": "EN-001", "name": "受注", "attributes": [
            {"name": "状態", "column": "status", "type": "enum(登録,出荷した,請求した)"}]},
        "specs/design/main/screens/SC-01.yaml": {"id": "SC-01", "fields": [
            {"name": "状態", "type": "enum(登録,出荷した)"}, {"name": "状況", "type": "enum(受け付けた)"}]},
    })
    rep = spec_check.run(root, None, False)
    state = [i for i in rep.items if i.get("rule") == "T4.状態"]
    assert [i["where"].split("/")[-1] for i in state] == ["business-requirements.yaml", "EN-001.yaml", "SC-01.yaml"]
    assert all(i["level"] == "warn" and i["priority"] == "中" for i in state)
    msg = "\n".join(i["msg"] for i in state)
    assert "業務 BP-01（受注）の状態の値が業務の名詞の形でない（請求した→請求確定・請求済）" in msg
    assert "EN-001（受注）の状態の値が業務の名詞の形でない（出荷した→出荷確定・出荷済、請求した→請求確定・請求済）" in msg
    assert "受け付けた→受付確定・受付済" in msg and state[2]["msg"].count("出荷した") == 0   # 画面はほかに無い値だけ
    text = [i for i in rep.items if i.get("rule") == "T4.文"]
    assert len(text) == 1 and text[0]["level"] == "info"
    assert "販売許可の確かめ→販売許可確認 1 か所" in text[0]["msg"] and "与信比べ→与信確認" in text[0]["msg"]
    gate = spec_check.run(root, "req", False)
    assert any(i["level"] == "error" and i.get("rule") == "T4.状態" and "business-requirements" in i["where"] for i in gate.items)


# ---------------------------------------------------------------- 台帳の状態の値（回答済・反映済・送付済）。前の「済み」も読める
def test_前の済みの台帳の値も同じに扱い_L1_旧_で知らせる(tmp_path):
    assert naming.sumi("回答済み") == "回答済" and naming.sumi("回答済") == "回答済" and naming.sumi(None) == ""
    R = "docs/01-requirements"
    root = make(tmp_path, {
        f"{R}/shared/inquiries.yaml": {"items": [{"id": "INQ-001", "stage": "要件", "status": "回答済み", "reflected_to": ["DC-001"]},
                                                 {"id": "INQ-002", "stage": "要件", "status": "反映済"}]},
        "docs/lists.yaml": {"lists": {"inquiry_status": {"values": ["下書き", "回答済", "反映済"]}},
                            "checks": [{"file": "inquiries.yaml", "key": "items", "field": "status", "list": "inquiry_status"}]},
    })
    rep = spec_check.run(root, "req", False)
    codes = {(i["code"], i.get("rule")) for i in rep.items}
    assert not any(c == "R6" for c, _ in codes)        # 回答済みは未回答にしない
    assert not any(i["code"] == "L1" and i.get("rule") != "L1.旧" for i in rep.items)   # 一覧に無い値にしない
    old = [i for i in rep.items if i.get("rule") == "L1.旧"]
    assert len(old) == 1 and old[0]["level"] == "info" and "1 件" in old[0]["msg"] and "naming.py migrate-sumi" in old[0]["msg"]


def test_migrate_sumi_は台帳と一覧の状態の値だけを書き換え_check_は見るだけ(tmp_path, capsys):
    files = {
        "docs/01-requirements/shared/inquiries.yaml": "items:\n  - {id: INQ-001, status: 回答済み, question: 確認済みですか}\n  - id: INQ-002\n    status: '送付済み'  # 前は送付済み\n",
        "docs/00-project/environments.yaml": "environments:\n  - name: aws\n    status: 反映済み\n",
        "docs/00-project/harness-feedback.yaml": "items:\n  - {status: 反映済み（0.4.1）}\n",
        "docs/lists.yaml": "lists:\n  inquiry_status: {label: 回答済みの扱い, values: [下書き, 送付済み, 回答済み]}\n  other:\n    values:\n      - 反映済み\n      - 完了\n  note: 使用済み\n",
    }
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    assert naming.main(["migrate-sumi", "--check", "--root", str(tmp_path)]) == 1
    assert all((tmp_path / rel).read_text(encoding="utf-8") == text for rel, text in files.items())
    assert naming.main(["migrate-sumi", "--root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "docs/lists.yaml: 3 件" in out and "migrate-sumi: 7 件を書き換えた" in out
    read = lambda rel: (tmp_path / rel).read_text(encoding="utf-8")
    inq = read("docs/01-requirements/shared/inquiries.yaml")
    assert "status: 回答済, question: 確認済みですか" in inq and "status: '送付済'  # 前は送付済み" in inq
    assert "status: 反映済\n" in read("docs/00-project/environments.yaml")
    assert "status: 反映済（0.4.1）" in read("docs/00-project/harness-feedback.yaml")
    lists = read("docs/lists.yaml")
    assert "values: [下書き, 送付済, 回答済]" in lists and "- 反映済\n" in lists and "label: 回答済みの扱い" in lists and "note: 使用済み" in lists
    assert naming.main(["migrate-sumi", "--check", "--root", str(tmp_path)]) == 0


def test_前の名前のレビューのフォルダは_L1_旧_で知らせる(tmp_path):
    root = make(tmp_path, {})
    (root / "docs/review/02.レビュー指摘対応済み").mkdir(parents=True)
    old = [i for i in spec_check.run(root, None, False).items if i.get("rule") == "L1.旧"]
    assert len(old) == 1 and old[0]["level"] == "info" and "改名するか" in old[0]["msg"]
    (root / "docs/review/02.レビュー指摘対応済").mkdir()
    old = [i for i in spec_check.run(root, None, False).items if i.get("rule") == "L1.旧"]
    assert "中身を移す" in old[0]["msg"]
