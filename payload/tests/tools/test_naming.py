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
