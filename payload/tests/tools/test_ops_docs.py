"""tools/ops_docs.py（運用手順書 DOC-O02・引継ぎ一覧 DOC-O11 の Excel と、運用保守の原本の検査。内の輪）。"""
import ops_docs as OP
import pytest
import yaml

TASK = {"id": "OW-01", "name": "取り込みの確認", "area": "運用", "kind": "定常", "when": "毎日", "who": "運用の担当", "procedure": "要"}
ITEM = {"id": "OP-01", "task": "OW-01", "name": "取り込みの確認の手順", "before": ["入れる"], "done": ["差が 0"],
        "steps": [{"do": "画面を開く", "expect": "完了と出る", "on_fail": "窓口へ連絡する"}]}
ALERT = {"id": "OA-01", "what": "応答の時間", "threshold": "3 秒を 5 分", "notify": "運用の担当", "first": "運用の担当", "action": "OP-01"}


def codes(ops=None, proc=None):
    return [(lv, c) for lv, c, _, _ in OP.check_operations(ops or {"tasks": [TASK]}, proc if proc is not None else {"items": [ITEM]})]


def test_そろった原本は通る():
    assert codes({"tasks": [TASK], "alerts": [ALERT]}) == []


def test_手順書が要る作業に手順が無いと警告し_要らない作業は通す():
    assert codes(proc={"items": []}) == [("warn", "OM2")]
    assert codes({"tasks": [{**TASK, "procedure": "不要"}]}, {"items": []}) == []


def test_手順書は_客先との約束かリスクで要否を決め_書いていなければ警告する():
    assert codes({"tasks": [{**TASK, "procedure": ""}]}) == [("warn", "OM2")]


@pytest.mark.parametrize("change", [{"before": []}, {"done": []}, {"steps": []}, {"steps": [{"do": "開く", "on_fail": "x"}]},
                                    {"steps": [{"do": "開く", "expect": "出る"}]}])
def test_手順は_事前条件と完了条件と期待値と失敗のときの対応が要る(change):
    assert codes(proc={"items": [{**ITEM, **change}]}) == [("error", "OM3")]


def test_失敗のときに指す手順が無いと落ちる():
    bad = {**ITEM, "steps": [{"do": "開く", "expect": "出る", "on_fail": "OP-77"}]}
    assert codes(proc={"items": [bad]}) == [("error", "OM1")]


@pytest.mark.parametrize("key", ["threshold", "notify", "first", "action"])
def test_監視は_しきい値と知らせる先と最初に見る人と対応が要る(key):
    assert codes({"tasks": [TASK], "alerts": [{**ALERT, key: ""}]}) == [("warn", "OM4")]


def test_運用と保守のどちらの作業かが無いと落ちる():
    assert codes({"tasks": [{**TASK, "area": ""}]}) == [("error", "OM1")]


# ---------------------------------------------------------------- 引継ぎ
CATALOG = {"documents": [{"id": "DOC-R01", "name": "業務要件定義書"}]}
RISKS = {"items": [{"id": "IS-01", "kind": "課題", "text": "余白", "status": "対応中"}]}
PLAN = {"from": "開発側", "to": "運用の担当", "period": "4 月", "how": "一緒に作業する", "done": ["1 人で 1 週行えた"]}


def hand(**kw):
    return [(lv, c) for lv, c, _, _ in OP.check_handover({"plan": PLAN, **kw}, CATALOG, RISKS)]


def test_引継ぎの計画は_誰から誰へ_期間_方法_完了の条件が要る():
    assert hand() == []
    assert hand(plan={**PLAN, "done": []}) == [("error", "OM5")]


def test_受け取りの記録が_一覧に無い物を指すと落ちる():
    assert hand(received=[{"ref": "DOC-Z99", "result": "受け取った"}]) == [("error", "OM5")]


def test_完了した引継ぎは_全件に受け取りの記録と理解度の確認が要る():
    row = {"result": "受け取った", "received_on": "2028-04-28", "by": "運用の担当", "understood": "一人で手順を行えた"}
    assert hand(finished_on="2028-04-30") == [("error", "OM6")]
    assert hand(finished_on="2028-04-30", received=[{"ref": "DOC-R01", **row}]) == [("error", "OM6")]
    assert hand(finished_on="2028-04-30", received=[{"ref": r, **row} for r in ("DOC-R01", "IS-01")]) == []
    assert hand(finished_on="2028-04-30", received=[{"ref": r, **row, "understood": ""} for r in ("DOC-R01", "IS-01")]) == [("error", "OM6")]


@pytest.mark.parametrize("text", ["パスワード: " + "abcd" + "1234", "postgres://u" + ":pw@db/x", "gh" + "p_" + "a1B2" * 9, "e" + "yJhbGciOi." + "e" + "yJzdWIiOi.abc",
                                  "鍵は " + "Zk3" * 12])
def test_鍵やパスワードの値らしい文字を_行と呼び名だけで返す(text):
    got = OP.secret_lines(f"items:\n  - place: {text}\n")
    assert [n for n, _ in got] == [2] and text not in str(got)


@pytest.mark.parametrize("text", ["鍵の保管庫の本番の棚", "https://example.com/folders/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789", "9f1c" * 10, "SHA-256 で確かめる"])
def test_置き場所と版の番号は鍵と読まない(text):
    assert OP.secret_lines(f"place: {text}\n") == []


def test_壊れた原本の誤りにも値を出さない(tmp_path):
    p = tmp_path / OP.HANDOVER
    p.parent.mkdir(parents=True)
    p.write_text("plan: {from: a\nkey: Secretvalue9 : x\n", encoding="utf-8")
    got = OP.check(tmp_path)
    assert [(lv, c) for lv, c, _, _ in got] == [("error", "OM5")] and "Secretvalue9" not in str(got)


def test_運用手順書の_Excel_は_1作業1シートで_実測値と記録の欄が空く(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    for rel, d in ((OP.OPERATIONS, {"tasks": [TASK]}), (OP.PROCEDURES, {"items": [{**ITEM, "caution": "本番だけで行う"}]})):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    out = tmp_path / "o02.xlsx"
    assert OP.build_procedures(tmp_path, {"id": "DOC-O02", "name": "運用手順書"}, out, "2028-01-01", "v1", "試し") == []
    wb = openpyxl.load_workbook(out)
    ws = next(w for w in wb if "取り込みの確認" in w.title)
    head = [c.value for c in ws[4]]
    rows = [[c.value for c in r] for r in ws.iter_rows(min_row=5, max_row=7)]
    assert [r[head.index("区分")] for r in rows] == ["事前条件", "手順", "完了条件"]
    assert rows[1][head.index("期待値")] == "完了と出る" and all(r[head.index(h)] is None for r in rows for h in ("実測値", "結果", "記録"))
    assert "本番だけで行う" in "".join(str(c.value) for r in ws.iter_rows() for c in r if c.value)


def test_手順が無ければ作らない(tmp_path):
    out = tmp_path / "o02.xlsx"
    assert OP.build_procedures(tmp_path, {"id": "DOC-O02", "name": "運用手順書"}, out) and not out.exists()


def test_失敗のときに指す手順は_手順の名前を先に出す(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    redo = {**ITEM, "id": "OP-02", "name": "取り込みをやり直す手順"}
    look = {**ITEM, "steps": [{"do": "画面を開く", "expect": "完了と出る", "on_fail": "OP-02 を行う"}]}
    for rel, d in ((OP.OPERATIONS, {"tasks": [TASK]}), (OP.PROCEDURES, {"items": [look, redo]})):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    out = tmp_path / "o02.xlsx"
    assert OP.build_procedures(tmp_path, {"id": "DOC-O02", "name": "運用手順書"}, out) == []
    text = [str(c.value) for w in openpyxl.load_workbook(out) for r in w.iter_rows() for c in r if c.value]
    assert "取り込みをやり直す手順（OP-02）を行う" in text


UM = {"id": "UM-01", "name": "受注を登録する", "who": ["営業の担当"], "screens": ["SC-01"], "steps": [{"do": "登録を押す", "expect": "番号が出る"}]}
SCREENS = {"items": [{"id": "SC-01", "name": "受注登録"}, {"id": "SC-02", "name": "受注照会"}]}


def manual(items, screens=None, **more):
    return [(lv, c) for lv, c, _, _ in OP.check_manual({"items": items, **more}, screens or {"items": SCREENS["items"][:1]})]


def test_操作マニュアルが無い案件には何も言わない():
    assert OP.check_manual({}, SCREENS) == []


@pytest.mark.parametrize("change", [{"name": ""}, {"who": []}, {"steps": []}, {"steps": [{"do": "押す"}]}, {"steps": [{"expect": "出る"}]}])
def test_操作マニュアルの項目は_行う人と操作と画面の動きが要る(change):
    assert manual([UM]) == []
    assert manual([{**UM, **change}]) == [("error", "OM7")]


def test_画面は_したいこと_手順_質問のどこかに出ていれば足りる():
    assert manual([UM], SCREENS) == [("warn", "OM8")]
    assert manual([{**UM, "steps": [{"do": "押す", "expect": "出る", "screen": "SC-02"}]}], SCREENS) == []
    assert manual([UM], SCREENS, faq=[{"question": "取り消したい", "answer": "照会から", "screens": ["SC-02"]}]) == []


def test_載せない画面は_理由があるときだけ外す_削除した画面は見ない():
    assert manual([UM], SCREENS, not_covered=[{"screen": "SC-02", "why": "管理者だけ"}]) == []
    assert manual([UM], SCREENS, not_covered=[{"screen": "SC-02", "why": ""}]) == [("warn", "OM8")]
    assert manual([UM], {"items": [SCREENS["items"][0], {**SCREENS["items"][1], "status": "削除"}]}) == []


@pytest.mark.parametrize("create", ["作成しない", "ほかで代える"])
def test_運用手順書を作らないと決めた案件では_手順が無いと言わない(tmp_path, create):
    (tmp_path / OP.OPERATIONS).parent.mkdir(parents=True)
    (tmp_path / OP.OPERATIONS).write_text(yaml.safe_dump({"tasks": [TASK]}, allow_unicode=True), encoding="utf-8")
    cat = {"documents": [{"id": "DOC-O02", "tailoring": {"create": create}}]}
    assert [c for _, c, _, m in OP.check(tmp_path, cat) if "手順が" in m] == []
    assert [c for _, c, _, m in OP.check(tmp_path, {"documents": []}) if "手順が" in m] == ["OM2"]
