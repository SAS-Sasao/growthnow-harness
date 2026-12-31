"""変更のファイル（docs/00-project/changes/CR-NNN.yaml。tools/change_file.py）の読み書きと検査（CH9〜CH13）。両向きに見る: 誤りでは知らせ、正しい物では知らせない。"""
import change_file as CF
import change_log as CL
import impact
import pytest
from anchor_case import FR, freeze
from change_case import ADDED, BODY, CR, LEDGER, NEW, OLD, ROW, approved, case, commit, dump, fixed, read, reflect


def codes(root, release=None):
    return sorted({c for _, c, _, _ in CF.check(root, release)})


def msgs(root, release=None):
    return " ".join(m for *_, m in CF.check(root, release))


def fr(root, fid):
    doc = read(root, FR)
    return doc, next(r for r in doc["items"] if r["id"] == fid)


# ---- 前と後の当て方（2 つの版の差を導くときも同じ形: at・field・before・after）
@pytest.mark.parametrize("change, texts, want", [
    ({"before": "a", "after": "b"}, ["a", "c"], "前"),
    ({"before": "a", "after": "b"}, ["b", "c"], "後"),
    ({"before": "a", "after": "b"}, ["c"], "どちらも無い"),
    ({"before": "a", "after": "b"}, ["a", "b"], "両方ある"),
    ({"before": "a", "after": "b"}, ["a", "a"], "前が 2 つ以上"),
    ({"after": "b"}, ["a"], "前"),
    ({"after": "b"}, ["a", "b"], "後"),
    ({"before": "a"}, ["a"], "前"),
    ({"before": "a"}, ["c"], "後"),
    ({"before": "a  の\n文", "after": "b"}, ["a の 文"], "前"),   # 折り返しと空白の違いは見ない
])
def test_足す_変える_消すの状態は_前と後の文の有り無しで決まる(change, texts, want):
    assert CF.state(change, texts) == want


def test_欄の文は_文の並び_文_番号つきの行のどれからも取れる():
    assert CF.texts({"rules": ["a", "b"]}, "rules") == ["a", "b"]
    assert CF.texts({"description": "a"}, "description") == ["a"]
    assert CF.texts({"principles": [{"number": 1, "text": "a"}]}, "principles") == ["a"]
    assert CF.texts({}, "rules") == []


# ---- 雛形
def test_雛形は今の文を前に入れ_ある文書は上書きしない(tmp_path):
    root = case(tmp_path, file=False)
    CF.draft(root, "CR-001", ["FN-001:rules", "新規:定期の注文"])
    got = read(root, CR)
    assert [c.get("before") for c in got["changes"]] == ["単価は契約の単価を当てる。手で書き換えない", OLD, None]
    assert got["changes"][2] == {"at": "新規", "name": "定期の注文", "field": "rules", "after": ""}
    assert CF.KEYS[0] == "id" and set(got) <= set(CF.KEYS)
    assert "CH10.書きかけ" in codes(root)
    with pytest.raises(ValueError, match="もうある"):
        CF.draft(root, "CR-001", ["FN-001:rules"])


@pytest.mark.parametrize("cid, at, word", [("CR-009", "FN-001:rules", "台帳に"), ("CR-001", "FN-999:rules", "FN-999"),
                                           ("CR-001", "FN-001:nothing", "nothing"), ("CR-001", "FN-001:rules:9", "9")])
def test_雛形は_台帳に無い番号と_無い機能_欄_行を断る(tmp_path, cid, at, word):
    root = case(tmp_path, file=False)
    with pytest.raises(ValueError, match=word):
        CF.draft(root, cid, [at])
    assert not (root / CR).exists()


# ---- CH9 片方だけ
def test_CH9_台帳とファイルの片方だけを知らせる(tmp_path):
    assert codes(case(tmp_path / "a")) == []
    assert codes(case(tmp_path / "b", ledger=False)) == ["CH9"]
    need = {"impact": {**ROW["impact"], "requirements": ["FN-001"]}}
    assert codes(case(tmp_path / "c", row=need, file=False)) == ["CH9"]
    assert codes(case(tmp_path / "d", file=False)) == []                                   # 影響する要件をまだ調べていない
    assert codes(case(tmp_path / "e", row={**need, "decision": "却下"}, file=False)) == []
    assert codes(case(tmp_path / "f", row={**need, "decision": "承認", "fixed_version": "1.1"}, file=False)) == []   # 仕組みの前に終えた件


def test_CH9_原則を変えるのに台帳に無ければ_承認が要ると伝える(tmp_path):
    root = case(tmp_path, ledger=False, body={"principles": [{"at": "FN-001", "number": 1, "effect": "やめる", "how": "x"}]})
    assert "原則を変える" in msgs(root)


def test_CH9_名前と中の番号が違えば知らせる(tmp_path):
    assert "CH9" in codes(case(tmp_path, body={"id": "CR-002"}))


# ---- CH10 指す先
@pytest.mark.parametrize("body, word", [
    ({"changes": [{"at": "FN-999", "field": "rules", "after": "x"}]}, "FN-999"),
    ({"changes": [{"at": "FN-001", "field": "kisoku", "after": "x"}]}, "kisoku"),
    ({"changes": [{"at": "FN-001", "field": "rules", "before": "無い文", "after": "x"}]}, "前の文"),
    ({"changes": [{"at": "FN-001", "field": "rules"}]}, "前も後も"),
    ({"changes": "文"}, "書き方"),
    ({"principles": [{"at": "FN-001", "number": 9, "effect": "守る", "how": "x"}]}, "原則 9"),
    ({"principles": [{"at": "FN-001", "number": 1, "effect": "見る", "how": "x"}]}, "見る"),
    ({"master_values": [{"at": "EN-999", "fk": "商品", "keep": ["商品名"], "when": "w", "reason": "r"}]}, "EN-999"),
    ({"master_values": [{"at": "EN-001", "fk": "商品", "keep": ["色"], "when": "w", "reason": "r"}]}, "色"),
    ({"acceptance": [{"for": ["FN-998"], "given": "g", "when": "w", "then": "t"}]}, "FN-998"),
    ({"unchanged": [{"at": ["SC-99"], "reason": "r"}]}, "SC-99"),
    ({"cost": 100}, "cost"),
])
def test_CH10_実在しない先と_合わない前の文と_決めていない項目を止める(tmp_path, body, word):
    res = CF.check(case(tmp_path, body=body), None)
    assert [(lv, c) for lv, c, _, _ in res] == [("error", "CH10")] and word in res[0][3], res


def test_CH10_足す原則の番号と_新しい機能は_まだ無くてよい(tmp_path):
    body = {"principles": [{"at": "FN-001", "number": 3, "effect": "足す", "how": "x"}],
            "changes": [{"at": "新規", "name": "定期の注文", "field": "rules", "after": "月の初めに注文を作る"}]}
    assert codes(case(tmp_path, body=body)) == []


def test_CH10_読めないファイルは止め_ほかの検査は続ける(tmp_path):
    root = case(tmp_path)
    (root / "docs/00-project/changes/CR-002.yaml").write_text("id: [", encoding="utf-8")
    assert "CR-002" in msgs(root) and "CH10" in codes(root)


def test_CH10_先に入った変更で前の文が変われば_後の変更は止まる(tmp_path):
    root = case(tmp_path)
    dump(root, "docs/00-project/changes/CR-002.yaml", {"id": "CR-002", "base": "x", "changes": [
        {"at": "FN-001", "field": "rules", "before": OLD, "after": "別の文"}]})
    doc = read(root, LEDGER)
    doc["items"].append({**ROW, "id": "CR-002"})
    dump(root, LEDGER, doc)
    assert codes(root) == []
    approved(root)
    reflect(root)
    res = CF.check(root, None)
    assert [(c, w) for _, c, w, _ in res] == [("CH10", "docs/00-project/changes/CR-002.yaml")]


# ---- CH11 承認の前の反映
def test_CH11_承認が_main_に無ければ止め_入れば止めない(tmp_path):
    root = case(tmp_path)
    reflect(root, only=1)
    assert codes(root) == ["CH11"]
    approved(root, main=False)
    assert codes(root) == ["CH11"]
    commit(root, main=True)
    assert codes(root) == []


def test_CH11_新しい機能は_名前で見つける(tmp_path):
    root = case(tmp_path, body={"changes": [{"at": "新規", "name": "定期の注文", "field": "rules", "after": "月の初めに注文を作る"}]})
    doc = read(root, FR)
    doc["items"].append({"id": "FN-020", "name": "定期の注文", "rules": ["月の初めに注文を作る"]})
    dump(root, FR, doc)
    assert codes(root) == ["CH11"]


def test_CH11_却下した変更を反映しても止める(tmp_path):
    root = case(tmp_path, row={"decision": "却下"})
    commit(root, main=True)
    assert codes(root) == []
    reflect(root)
    assert codes(root) == ["CH11"]


# ---- CH12 承認したのに反映していない
def test_CH12_反映した版を書いたのに_その版の原本に無ければ止める(tmp_path):
    root = case(tmp_path)
    approved(root)
    freeze(root, "spec/v2")   # 反映せずに凍結した
    fixed(root)
    assert codes(root) == ["CH12"]
    reflect(root)
    assert codes(root) == ["CH12"]   # 作業ツリーでなく、書いた版の原本を見る


def test_CH12_反映した版の後に_次の変更が同じ文を直しても知らせない(tmp_path):
    root = case(tmp_path)
    approved(root)
    reflect(root)
    freeze(root, "spec/v2")
    fixed(root)
    doc, row = fr(root, "FN-001")
    row["rules"] = ["まったく別の文"]
    dump(root, FR, doc)
    assert codes(root, "spec") == []


def test_CH12_言葉で書いた版では_前の文が残っているときだけ知らせる(tmp_path):
    root = case(tmp_path)
    approved(root)
    fixed(root, "要件定義書 1.1")
    assert codes(root) == ["CH12"]
    reflect(root)
    assert codes(root) == []


# ---- CH13 承認の後の書き換え
def test_CH13_承認の後に中身が変われば止め_書き方だけの直しは止めない(tmp_path):
    root = case(tmp_path)
    approved(root)
    p = root / CR
    p.write_text("# 注記\n" + p.read_text(encoding="utf-8"), encoding="utf-8")
    assert codes(root) == []
    dump(root, CR, BODY | {"acceptance": []})
    assert codes(root) == ["CH13"]


def test_CH13_画面を通さずに書いた承認は_指紋が無いと知らせる(tmp_path):
    row = {"decision": "承認", "approved_vendor_by": "a", "approved_vendor_on": "2027-01-08", "approved_client_by": "b", "approved_client_on": "2027-01-09"}
    root = case(tmp_path, row=row)
    assert codes(root) == ["CH13.記録"]


# ---- 承認の記録
def test_承認は_誤りの残る変更と_知らない側_日付でない日_二重の承認を断る(tmp_path):
    root = case(tmp_path, body={"changes": [{"at": "FN-999", "field": "rules", "after": "x"}]})
    with pytest.raises(ValueError, match="FN-999"):
        CF.approve(root, "CR-001", "受託側", "PM", "2027-01-08")
    root = case(tmp_path / "b")
    for side, by, on in (("客先", "PM", "2027-01-08"), ("受託側", " ", "2027-01-08"), ("受託側", "PM", "きのう")):
        with pytest.raises(ValueError):
            CF.approve(root, "CR-001", side, by, on)
    CF.approve(root, "CR-001", "受託側", "PM", "2027-01-08")
    with pytest.raises(ValueError, match="承認の記録がもうある"):
        CF.approve(root, "CR-001", "受託側", "別の人", "2027-01-08")


def test_承認は_片方の承認の後に中身が変わっていれば断る(tmp_path):
    root = case(tmp_path)
    CF.approve(root, "CR-001", "受託側", "PM", "2027-01-08")
    dump(root, CR, BODY | {"acceptance": []})
    with pytest.raises(ValueError, match="変わっている"):
        CF.approve(root, "CR-001", "発注元", "PM", "2027-01-09")


def test_承認は_費用と日程と契約の欄を書かない(tmp_path):
    root = case(tmp_path, row={"contract": "", "contract_change": ""})
    was = CL.load(root)[0]
    approved(root)
    now = CL.load(root)[0]
    changed = {k for k in now if now[k] != was.get(k)}
    assert changed == {"decision", "decided_by", "decided_on", "approved_vendor_by", "approved_vendor_on", "approved_client_by", "approved_client_on",
                       "approved_file", "approved_commit"}


# ---- 影響する所
def test_影響は_残す値を今のマスタから出す所も_番号と別に見つける(tmp_path):
    root = case(tmp_path)
    got = {k: (names, what) for k, names, what in CF.effects(root, read(root, CR))}
    assert got["画面"][0] == ["注文履歴"] and "残した値" in got["画面"][1]
    assert got["帳票"][0] == ["受注の一覧表"]              # 書式の「コードと商品名」からも見つける
    assert got["外部との連携"][0] == ["倉庫への出荷指示"]
    assert got["決まった時刻の処理"][0] == ["受注の締め"]    # 機能の番号から
    assert got["データ"][0] == ["受注明細に 1 項目"]
    assert got["画面（変わらない）"] == (["受注登録"], "確定する前の画面なので、今のマスタの値を出す")
    assert got["テスト"][0] == ["受け入れのシナリオ 3 本", "単体テスト仕様 2 件"]   # 土台のシナリオ 2 本とアウトライン 1 本


def test_影響は_残す値の無い変更では_機能の番号でつながる所だけを出す(tmp_path):
    root = case(tmp_path, body={"master_values": [], "unchanged": []})
    got = {k: names for k, names, _ in CF.effects(root, read(root, CR))}
    assert got["画面"] == ["受注登録"] and "帳票" not in got and "データ" not in got


# ---- 影響の道具は、承認の前の案を仕様として読まない
def test_変更のファイルと台帳は_影響の道具が比べる原本に入らない(tmp_path):
    root = case(tmp_path)
    assert not [p for p in impact.snapshot(root, None) if "changes" in p]


def test_足す_変える_消す_戻す_承認するの並びで_影響の道具が見る変化は原本の変化だけ(tmp_path):
    root = case(tmp_path)
    ids = lambda: [c["id"] for c in impact.run(root, "spec/v1", None)["changed"]]   # noqa: E731
    assert ids() == []
    approved(root)
    assert ids() == []                       # 承認の記録だけでは、原本は変わらない
    reflect(root, only=1)
    assert ids() == ["FN-005"]               # 足す
    reflect(root, only=2)
    assert ids() == ["FN-001", "FN-005"]     # 変える
    doc, row = fr(root, "FN-005")
    row.pop("rules")
    dump(root, FR, doc)
    assert ids() == ["FN-001"]               # 消す
    doc, row = fr(root, "FN-001")
    row["rules"][row["rules"].index(NEW)] = OLD
    dump(root, FR, doc)
    assert ids() == []                       # 戻す
    assert ADDED not in str(read(root, FR))


def test_影響は_シートでは種類ごとにまとめ_たどる口では_1_つずつの内訳を出す(tmp_path):
    body = {"unchanged": [], "master_values": [{"at": "EN-001", "fk": "商品", "keep": ["商品名", "メーカー名"], "when": "w", "reason": "r"}]}
    root = case(tmp_path, body=body)
    p = root / "specs/design/main/screens/SC-07.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("商品.商品名", "商品.メーカー名"), encoding="utf-8")
    doc = read(root, CR)
    assert [x for x in CF.effects(root, doc) if x[0] == "画面"] == [("画面", ["受注登録", "注文履歴"], "商品名・商品のメーカー名を、残した値から出す")]
    each = [x for x in CF.effects(root, doc, each=True) if x[0] == "画面"]
    assert each == [("画面", ["受注登録"], "商品名を、残した値から出す"), ("画面", ["注文履歴"], "商品のメーカー名を、残した値から出す")]
    assert "注文履歴 — 商品のメーカー名を" in CF.show(root, "CR-001")
    # 番号でつながるだけの所は、決まりに合わせるかを人が見る
    assert ("決まった時刻の処理", ["受注の締め"], "変更 1 の決まりに合わせるかを見る") in CF.effects(root, doc)


def test_台帳の空の見本に_変更の中身の項目は混ざらない():
    import blank_templates as BT
    root = pathlib.Path(__file__).resolve().parents[2]
    ledger = yaml.safe_load((root / "templates/blank/原本/docs/00-project/changes.yaml").read_text(encoding="utf-8"))
    assert set(ledger) == {"meta", "items"} == set(BT.shapes(root)[("req", "changes")]["data"])
