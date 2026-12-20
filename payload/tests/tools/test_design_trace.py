"""要件からアプリの設計への落とし込みと、機能ごとの実装できるかの点検（オーナー指摘 2026-12-21）。

オーナー:「RFP とかだとシステムへ落ちていないことが多いから、そこからシステム要件にした内容は必ず設計チームで
よりアプリケーションとしての設計を行っているのか？抜け漏れないか？詳細設計→実装することが可能なのか？はよくよく考慮してほしい」。

- 要件（機能要件・想定の画面・非機能要件・業務ルールのある業務要件・データ）ごとに、当たる設計の部品の ID を出す（tools/design_trace.py rows）
- D19 落ちていない / D20 粗い（要件の入出力の項目・例外が設計に無い・要件の文を写しただけ）/ D21 機能ごとの実装できるかの点検
- データの行は data_std.data_rows を取り込み、警告はデータ設計の標準の D12 に任せる
"""
import design_trace as DT
import spec_check
from test_func_design import _files
from test_render import make

FR_ITEMS = "  - {id: FN-001, name: 受注登録, kind: 機能, br: [BR-001], roles: [営業事務], description: 電話の注文を登録する}\n"


def _ready():
    """D19〜D21 が出ない原本（型・API の要求・エラー・使う人まで書いた設計）。"""
    files = _files()
    fn = files["docs/02-design/01-functions/functions.yaml"]
    fn = fn.replace("output: [受注番号]", "output: [{name: 受注番号, type: string(20)}]")
    fn = fn.replace("input: [出荷指示], process: [ファイルを置く], output: [ファイル],",
                    "input: [{name: 出荷指示, type: 受注の行}], process: [ファイルを置く], output: [{name: ファイル, type: CSV}], "
                    "errors: [{code: SEND_FAIL, when: 置けない, action: 再送の印を残す}],")
    fn = fn.replace("input: [医療機関コード], process: [登録する], output: [医療機関],",
                    "input: [{name: 医療機関コード, type: string(10)}], process: [登録する], output: [{name: 医療機関, type: 医療機関の行}], "
                    "errors: [{code: DUP, when: 同じコードがある, action: 登録しない}],")
    files["docs/02-design/01-functions/functions.yaml"] = fn
    files["docs/02-design/02-screens/screens.yaml"] = files["docs/02-design/02-screens/screens.yaml"].replace(
        "{id: SC-04, name: 医療機関マスタ, fn: [FN-004], next: [SC-05]}", "{id: SC-04, name: 医療機関マスタ, fn: [FN-004], next: [SC-05], roles: [SH-01]}")
    files["specs/design/main/openapi.yaml"] = files["specs/design/main/openapi.yaml"].replace(
        "x-error-codes: [CREDIT_OVER], responses:", "x-error-codes: [CREDIT_OVER], requestBody: {content: {application/json: {}}}, responses:")
    return files


def _repo(root):
    return spec_check.Repo(root, spec_check.Report())


def _d(root, release=None):
    rep = spec_check.run(root, release, False)
    return [(i["level"], i["code"], i["msg"]) for i in rep.items if i["code"] in ("D19", "D20", "D21")]


def test_要件ごとに当たる設計の部品のIDが出て_そろっていればD19からD21は出ない(tmp_path):
    root = make(tmp_path, _ready())
    rows = {r["id"]: r for r in DT.rows(_repo(root))}
    assert rows["FN-001"]["to"][:3] == ["FN-001", "SC-03", "API-001"] and "RL-01" in rows["FN-001"]["to"]
    assert any(x.startswith("EN-") for x in rows["FN-001"]["to"])        # CRUD のエンティティ（テストの表とつなぐ ID）
    assert rows["FN-003"]["to"] == ["IF-01"]                              # 外部 IF の機能要件 → IF 一覧
    assert rows["SC-06"]["to"][0] == "SC-06"                              # 想定の画面 → 画面一覧
    assert rows["FN-002"]["lack"] == ["設計の機能が無い"] and rows["FN-002"].get("quiet")   # 機能一覧に無いのは D1 が言う
    assert _d(root) == [] and _d(root, "spec") == []
    md = DT.markdown(DT.rows(_repo(root)))
    assert md.splitlines()[0] == "| 区分 | 要件 | 名前 | 設計の部品 | 落ちていないもの | 粗いところ |"


def test_要件の入出力と例外が設計に無いと_粗いところに出る(tmp_path):
    files = _ready()
    fr = files["docs/01-requirements/03-system/functional-requirements.yaml"]
    files["docs/01-requirements/03-system/functional-requirements.yaml"] = fr.replace(
        "roles: [営業事務], description: 電話の注文を登録する}",
        "roles: [営業事務], description: 電話の注文を登録する, inputs: [数量, 希望の納品日（医療機関が希望する着く日）, 緊急の受注の印], "
        "outputs: [受注番号, 受注の状態], exceptions: [与信を超える → 保留, 販売の許可が無い → 拒否, マスタに無い → 保留]}")
    root = make(tmp_path, files)
    got = [m for lv, c, m in _d(root) if c == "D20"]
    assert any("要件の入力「希望の納品日・緊急の受注の印」が設計の入力・画面の項目に無い" in m for m in got)   # 原文の言葉のまま（括弧の注記は落とす）
    assert not any("「数量" in m for m in got)                             # 設計の入力にある項目は言わない
    assert any("要件の例外 3 件に対し、設計のエラーと保留・拒否の場合分けが 2 件" in m for m in got)   # エラー 1 + 決定表の保留 1
    assert all(lv == "warn" for lv, c, m in _d(root, "spec") if c == "D20")   # 粗さは判断が要るので承認でも警告


def test_要件の文を写しただけの処理は粗いところに出る(tmp_path):
    files = _ready()
    files["docs/02-design/01-functions/functions.yaml"] = files["docs/02-design/01-functions/functions.yaml"].replace(
        "process: [与信の残りと比べる（RL-01）, 受注を作る]", "summary: 電話の注文を登録する\n            process: [電話の注文を登録する]")
    root = make(tmp_path, files)
    assert any("FN-001" in m and "設計の処理が要件の説明を写しただけ" in m for lv, c, m in _d(root) if c == "D20")


def test_帳票と非機能要件と業務ルールが設計に落ちていないとD19(tmp_path):
    files = _ready()
    fr = files["docs/01-requirements/03-system/functional-requirements.yaml"]
    files["docs/01-requirements/03-system/functional-requirements.yaml"] = fr.replace(
        "- {id: FN-004, name: 医療機関登録, kind: 機能, br: [BR-007]}\n",
        "- {id: FN-004, name: 医療機関登録, kind: 機能, br: [BR-007]}\n          - {id: FN-005, name: 請求書, kind: 帳票}\n")
    files["docs/01-requirements/03-system/nonfunctional-requirements.yaml"] = """
        meta: {title: 非機能要件, renders_to: [{doc: DOC-R03, part: "4"}]}
        items:
          - {id: NF-01, label: 利用時間, category: 可用性, requirement: 使える時間帯, target: 平日 7〜22 時}
          - {id: NF-02, label: 応答時間, category: 性能, requirement: 画面の応答, target: 3 秒以内}
    """
    files["docs/02-design/00-architecture/architecture.yaml"] += "      - {id: DP-07, topic: 二重登録の防止, decision: 受付の番号, nf: [NF-02]}\n"
    br = files["docs/01-requirements/02-business/business-requirements.yaml"]
    files["docs/01-requirements/02-business/business-requirements.yaml"] = br.replace(
        "{id: BR-007, title: 医療機関を登録する, process: BP-07}",
        "{id: BR-007, title: 医療機関を登録する, process: BP-07, rules: [同じ医療機関コードは登録しない]}")
    root = make(tmp_path, files)
    got = _d(root)
    assert ("warn", "D19", "機能要件（帳票） FN-005「請求書」: 帳票一覧に無い") in got
    assert ("warn", "D19", "非機能要件 NF-01「利用時間」: 方式・インフラのどの決めも引いていない") in got
    assert not any("NF-02" in m for _, _, m in got)                        # 方式の決め（DP-07）が引いている
    assert any("BR-007" in m and "どの機能の決定表・業務ルールの段にも、方式・インフラの決めにも落ちていない" in m for _, _, m in got)
    spec = _d(root, "spec")
    assert ("error", "D19", "機能要件（帳票） FN-005「請求書」: 帳票一覧に無い") in spec           # 設計の承認ではエラー
    assert ("warn", "D19", "非機能要件 NF-01「利用時間」: 方式・インフラのどの決めも引いていない") in spec   # 非機能要件は警告のまま


def test_実装できるかの点検_型と要求とエラーと使う人が無いとD21(tmp_path):
    root = make(tmp_path, _files())
    got = [m for lv, c, m in _d(root) if c == "D21"]
    assert "FN-001（受注登録）の実装の点検「入力と出力の項目と型」: 型の無い項目: 受注番号。設計で決めるか、設計の未決（問合せの候補）に起こす" in got
    assert any("FN-001" in m and "API-001 の要求（requestBody）" in m for m in got)
    assert any("FN-003" in m and "エラー（errors）が無い" in m for m in got)
    assert any("FN-004" in m and "画面に使う人（roles）が無い" in m for m in got)
    assert all(lv == "error" for lv, c, m in _d(root, "spec") if c == "D21")
    imp = {r["id"]: r["items"] for r in DT.impl_rows(_repo(root))}
    assert imp["FN-001"]["tx"][0] is True and imp["FN-001"]["tables"] == (True, "受注")   # 使うテーブルと更新の順・トランザクションと排他（D18 が言う。表には出す）
    assert imp["FN-003"]["role"][0] is None                                # 画面の無い機能は権限を問わない
    assert DT.impl_markdown(DT.impl_rows(_repo(root)), gaps_only=True).count("\n| FN-") == 3


def test_データの行はデータ設計の標準から取り込み_警告はD12に任せる(tmp_path, monkeypatch):
    import data_std
    monkeypatch.setattr(data_std, "data_rows", lambda repo, ents=None: [
        {"kind": "エンティティ", "source": "CE-001", "need": "受注", "to": ["EN-001"], "ok": True, "note": "", "excluded": False, "where": "x", "msg": ""},
        {"kind": "状態の列", "source": "BP-01", "need": "受注の状態", "to": [], "ok": False, "note": "状態の列が無い", "excluded": False, "where": "x",
         "msg": "業務の状態の列が無い"}])
    root = make(tmp_path, _ready())
    rows = [r for r in DT.rows(_repo(root)) if r["kind"].startswith("データ")]
    assert [(r["kind"], r["id"], r["to"], r["lack"]) for r in rows] == [
        ("データ（エンティティ）", "CE-001", ["EN-001"], []), ("データ（状態の列）", "BP-01", [], ["状態の列が無い"])]
    assert _d(root) == []                                                   # D19 は出さない（D12 が言う）
