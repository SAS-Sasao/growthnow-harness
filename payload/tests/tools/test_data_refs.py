"""設計の文とデータの突き合わせ（tools/data_std.py の check_refs。spec_check の D18 の続き・D23・D24）と gen_ddl の番号の採り方。

汎用版 0.4.3。試しの案件で設計チームを初回で回した独立レビューの重い指摘から:
R1-03 受注残と「出荷の指示を送った」の後に終わらせる道が無い / R2-01 方式が使う「受付の記録」の表がエンティティにも DDL にも無い /
R2-02 番号の採り方（シーケンス・採番の表）が DDL に無い / R4-01 受注明細の状態の遷移が決定表と合わない / R4-02 利用者の参照先が列ごとに違う
"""
import copy

import pytest
import yaml

import check_levels
import data_std as DS
import gen_ddl
import spec_check
import test_data_std as TD

FUNCS = """
items:
  - id: FN-001
    name: 受注登録
    backend:
      steps:
        - {kind: 検査, what: 受付の番号で受付の記録を引き、済みなら前の結果を返す}
        - {kind: 更新, entity: 受注, op: C, what: 受注を作る, detail: 受注番号は DB のシーケンスで取る。状態は登録}
        - {kind: 更新, entity: 受注明細, op: C, what: 受注明細を作る}
"""
ARCH = """
data_protection:
  - {id: DP-09, topic: 二重登録の防止, decision: API は受付の番号と結果を受付の記録の表に一意で残し、24 時間で消す}
  - {id: DP-04, topic: 排他, method: 悲観ロック, decision: 欠番を許さない番号（受注番号）だけ採番の表の行を取って足す}
"""


def _repo(tmp_path, ents=None, funcs=FUNCS, arch=ARCH, crud_text=None, rules=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    root = TD._root(tmp_path, ents=ents)
    files = {"docs/02-design/01-functions/functions.yaml": funcs, "docs/02-design/00-architecture/architecture.yaml": arch}
    if crud_text is not None:
        files["docs/02-design/04-data/crud.yaml"] = crud_text
    for r in rules or []:
        files[f"specs/design/main/rules/{r['id']}.yaml"] = yaml.safe_dump(r, allow_unicode=True, sort_keys=False)
    for rel, body in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    rep = spec_check.Report()
    repo = spec_check.Repo(root, rep)
    n = len(rep.items)
    return repo, rep, n


def _items(tmp_path, release=None, **kw):
    repo, rep, n = _repo(tmp_path, **kw)
    DS.check_refs(repo, rep, release)
    return check_levels.grade(rep.items[n:], release, repo.root)   # spec_check と同じ表で重さにする


def _with(e, **attrs_by_col):
    e = copy.deepcopy(e)
    for a in e["attributes"]:
        a.update(attrs_by_col.get(a["column"], {}))
    return e


# ---------------------------------------------------------------- 「〜の表」「〜の記録」（R2-01）
def test_named_tables_extracts_the_table_name():
    got = DS.named_tables("API は受付の番号と結果を受付の記録の表に一意で残し、操作記録・送信待ちの表への行を足す。請求書番号だけ採番の表の行を取る")
    assert [(x, k) for x, _, k in got] == [("受付の記録", "の表"), ("送信待ち", "の表"), ("採番", "の表")]
    assert [(x, k) for x, _, k in DS.named_tables("子の表から親の表の順に消す。連携の記録に残す")] == [("連携", "の記録")]


def test_table_named_in_protection_but_no_entity_is_d18(tmp_path):
    items = _items(tmp_path, release="spec")
    hit = [i for i in items if i["code"] == "D18" and "受付の記録の表" in i["msg"]]
    assert hit and hit[0]["level"] == "error" and "DP-09" in hit[0]["msg"]
    weak = [i for i in items if i["code"] == "D18" and "「受付の記録」" in i["msg"]]
    assert weak and weak[0]["level"] == "error" and "FN-001 の段 1" in weak[0]["msg"]   # 「〜の記録」とだけ書いて表が無いのも高
    # 設計の承認でなければ警告
    assert all(i["level"] == "warn" for i in _items(tmp_path / "x", release=None) if "受付の記録の表" in i["msg"])


def test_named_table_found_by_entity_name_alias_or_not_tables(tmp_path):
    rec = {"id": "EN-006", "name": "受付記録", "table": "idempotency_records", "concept": "CE-012", "history": {"way": "持たない", "reason": "24 時間で消す"},
           "standalone": "方式の共通部品", "attributes": [{"name": "受付の番号", "column": "idempotency_key", "type": "string(64)", "pk": True}]}
    items = _items(tmp_path, ents=TD.GOOD + [rec])
    assert not [i for i in items if "受付の記録" in i["msg"]]
    crud = "not_tables:\n  - {name: 受付の記録, reason: 方式の共通部品のライブラリが持つ}\nitems: []\n"
    assert not [i for i in _items(tmp_path / "b", crud_text=crud) if "受付の記録" in i["msg"] and "エンティティに無い" in i["msg"]]


def test_step_entity_not_in_entities_is_d18(tmp_path):
    funcs = FUNCS + "        - {kind: 更新, entity: 受付記録, op: C, what: 受付の番号を残す}\n"
    items = _items(tmp_path, funcs=funcs, release="spec")
    assert [i for i in items if i["code"] == "D18" and "「受付記録」がエンティティに無い" in i["msg"] and i["level"] == "error"]


def test_crud_note_that_defers_a_table_is_a_warning(tmp_path):
    crud = "# - DP-09 の受付の記録は詳細設計で足す（この回では置いていない）\nitems: []\n"
    items = _items(tmp_path, crud_text=crud)
    hit = [i for i in items if i["code"] == "D18" and "先送り" in i["msg"]]
    assert hit and hit[0]["level"] == "warn" and hit[0]["where"].endswith("crud.yaml:1")


# ---------------------------------------------------------------- 番号の採り方（R2-02）
def test_number_written_as_sequence_without_numbering_is_d18(tmp_path):
    items = _items(tmp_path, release="spec")
    hit = [i for i in items if i["code"] == "D18" and "「受注番号」" in i["msg"]]
    assert len(hit) == 1 and hit[0]["level"] == "error" and "採番の表" in hit[0]["msg"]   # DP-04 は採番の表と書く
    # 同じ文の他の属性（受注日など）は番号として数えない
    assert not [i for i in items if "「受注日」" in i["msg"]]


def test_numbering_written_clears_d18_and_checks_its_shape(tmp_path):
    ents = [_with(TD.ORDER, order_no={"numbering": {"way": "シーケンス", "format": "年 4 桁 + 8 桁の連番"}})] + TD.GOOD[1:]
    arch = ARCH.replace("欠番を許さない番号（受注番号）だけ採番の表の行を取って足す", "番号は DB のシーケンスで取る")
    assert not [i for i in _items(tmp_path, ents=ents, arch=arch) if "「受注番号」" in i["msg"]]
    # 採番と書いたのにシーケンス
    assert [i for i in _items(tmp_path / "b", ents=ents) if "採番の表で取ると書くが" in i["msg"]]
    bad = [_with(TD.ORDER, order_no={"numbering": {"way": "連番"}})] + TD.GOOD[1:]
    items = _items(tmp_path / "c", ents=bad)
    assert [i for i in items if i["level"] == "error" and "番号の採り方「連番」" in i["msg"]]
    assert [i for i in items if "形（format" in i["msg"]]
    gap = [_with(TD.ORDER, order_no={"numbering": {"way": "採番の表", "table": "EN-099", "format": "8 桁"}})] + TD.GOOD[1:]
    assert [i for i in _items(tmp_path / "d", ents=gap) if i["level"] == "error" and "EN-099" in i["msg"]]


def test_gen_ddl_writes_sequence_and_numbering_table_comment():
    counter = {"id": "EN-009", "name": "採番", "table": "number_counters", "history": {"way": "持たない", "reason": "次の値だけ"},
               "attributes": [{"name": "番号の種類", "column": "counter_kind", "type": "string(64)", "pk": True},
                              {"name": "次の値", "column": "next_value", "type": "bigint", "required": True}]}
    order = _with(TD.ORDER, order_no={"numbering": {"way": "シーケンス", "format": "年 4 桁 + 8 桁"}})
    line = _with(TD.LINE, line_no={"numbering": "シーケンス"})
    item = _with(TD.ITEM, item_code={"numbering": {"way": "採番の表", "table": "EN-009"}})
    sql = gen_ddl.generate([order, line, TD.CUSTOMER, item, TD.PRICE, counter])
    assert "CREATE SEQUENCE order_header_order_no_seq;" in sql
    assert sql.index("CREATE SEQUENCE order_header_order_no_seq;") < sql.index("CREATE TABLE order_header (")
    assert "COMMENT ON SEQUENCE order_header_order_no_seq IS '受注番号（年 4 桁 + 8 桁）';" in sql
    assert "order_no varchar(20) NOT NULL," in sql and "order_no varchar(20) NOT NULL DEFAULT" not in sql   # 文字の番号はアプリが整える
    assert "line_no integer NOT NULL DEFAULT nextval('order_detail_line_no_seq')" in sql                     # 数の番号は既定の値
    assert "採番の表 number_counters の番号の種類 product.item_code の行を取って足す" in sql
    assert "nextval" not in sql.split("CREATE TABLE order_detail_history")[1].split(");")[0]                  # 履歴テーブルには付けない


# ---------------------------------------------------------------- 状態の遷移（R1-03・R4-01）
LINE_STATES = {"field": "状態", "transitions": [
    {"from": "登録", "to": "確定", "by": "システム", "when": "販売の許可・与信が通る"},
    {"from": "登録", "to": "保留", "by": "システム", "when": "与信超過・マスタ未登録"},
    {"from": "保留", "to": "確定", "by": "経理の課長", "when": "与信の超過を承認した"},
    {"from": "保留", "to": "取り消し", "by": "営業事務", "when": "確定の前に取り消した"},
    {"from": "確定", "to": "保留", "by": "システム", "when": "数量を変えて確かめ直し、与信超過"},
    {"from": "確定", "to": "取り消し", "by": "営業事務", "when": "出荷の指示を送る前に取り消した"},
    {"from": "確定", "to": "出荷の指示を送った", "by": "システム", "when": "出荷の指示を送った"},
    {"from": "出荷の指示を送った", "to": "出荷した", "by": "システム", "when": "出荷実績が数量どおり"},
    {"from": "出荷の指示を送った", "to": "一部出荷", "by": "システム", "when": "出荷実績が少ない"},
    {"from": "一部出荷", "to": "出荷した", "by": "システム", "when": "残りの出荷実績"},
]}


def _line_with_states(states=None, extra_attrs=()):
    e = copy.deepcopy(TD.LINE)
    e["attributes"] += [{"name": "状態", "column": "status", "type": "enum(登録,保留,確定,出荷の指示を送った,一部出荷,出荷した,取り消し)", "required": True},
                        {"name": "保留理由", "column": "hold_reason", "type": "enum(与信超過,マスタ未登録,単価なし)"}] + list(extra_attrs)
    e["states"] = copy.deepcopy(states or LINE_STATES)
    return e


def test_dead_end_state_without_a_person_to_end_it_is_d23(tmp_path):
    ents = [TD.ORDER, _line_with_states()] + TD.GOOD[2:]
    items = [i for i in _items(tmp_path, ents=ents, release="spec") if i["code"] == "D23" and "終わりの状態でない" in i["msg"]]
    got = sorted(i["msg"].split("「")[1].split("」")[0] for i in items)
    assert got == ["一部出荷", "出荷の指示を送った"]          # 登録は始まり（システムがその場で振り分ける）・確定と保留は人が取り消せる
    assert all(i["level"] == "error" for i in items)


def test_dead_end_cleared_by_a_person_transition_or_a_reason(tmp_path):
    st = copy.deepcopy(LINE_STATES)
    st["transitions"] += [{"from": "出荷の指示を送った", "to": "打ち切り", "by": "営業事務", "when": "倉庫が出せない受注残を打ち切った"},
                          {"from": "一部出荷", "to": "打ち切り", "by": "営業事務", "when": "残りを打ち切った"}]
    ents = [TD.ORDER, _line_with_states(st)] + TD.GOOD[2:]
    assert not [i for i in _items(tmp_path, ents=ents) if i["code"] == "D23" and "終わりの状態でない" in i["msg"]]
    st2 = copy.deepcopy(LINE_STATES)
    st2["no_manual_end"] = [{"state": "出荷の指示を送った", "reason": "倉庫管理システムが必ず実績を返す（契約）"},
                            {"state": "一部出荷", "reason": "残りは必ず出荷される（契約）"}]
    ents2 = [TD.ORDER, _line_with_states(st2)] + TD.GOOD[2:]
    assert not [i for i in _items(tmp_path / "b", ents=ents2) if i["code"] == "D23" and "終わりの状態でない" in i["msg"]]
    # 理由の無い外しは効かない
    st3 = copy.deepcopy(LINE_STATES)
    st3["no_manual_end"] = [{"state": "一部出荷"}]
    ents3 = [TD.ORDER, _line_with_states(st3)] + TD.GOOD[2:]
    assert [i for i in _items(tmp_path / "c", ents=ents3) if "「一部出荷」" in i["msg"]]


def test_start_and_end_markers_are_respected(tmp_path):
    st = {"field": "状態", "transitions": [{"from": "（始まり）", "to": "受付", "by": "システム"},
                                           {"from": "受付", "to": "取込済", "by": "システム"},
                                           {"from": "取込済", "to": "（終わり）", "by": "システム"}]}
    ents = [TD.ORDER, _line_with_states(st)] + TD.GOOD[2:]
    assert not [i for i in _items(tmp_path, ents=ents) if i["code"] == "D23"]


RULE = {"id": "RL-06", "name": "受注確定の判定", "rules": [
    {"id": "R4", "when": "単価適用で単価を当てられない明細がある", "then": "受注明細の全部を保留（保留理由は単価なし）にする"},
    {"id": "R5", "when": "与信限度確認が超過", "then": "受注明細の全部を保留（保留理由は与信超過）にする"},
    {"id": "R8", "when": "確定した受注明細の数量を変えた", "then": "単価が無ければ保留（単価なし）にする"},
    {"id": "R9", "when": "受注明細の状態が出荷の指示を送った・一部出荷", "then": "変更と取り消しを受けない"},
    {"id": "R10", "when": "保留の受注明細を営業事務が直した", "then": "受注明細を登録に戻す"},
]}


def test_decision_table_reason_missing_from_transition_is_d23_warning(tmp_path):
    ents = [TD.ORDER, _line_with_states()] + TD.GOOD[2:]
    items = [i for i in _items(tmp_path, ents=ents, rules=[RULE]) if i["code"] == "D23"]
    words = sorted((i for i in items if "語が食い違う" in i["msg"]), key=lambda i: i["msg"])
    assert len(words) == 2 and all("「単価なし」" in i["msg"] and i["level"] == "warn" for i in words)   # 与信超過は遷移に書いてある
    assert "RL-06 R4 は" in words[0]["msg"] and "（登録・確定 → 保留）" in words[0]["msg"]                  # 今の状態を言わない規則は入る遷移の全部
    assert "RL-06 R8 は" in words[1]["msg"] and "（確定 → 保留）" in words[1]["msg"]                        # 確定から
    pairs = [i for i in items if "にすると読めるが" in i["msg"]]
    assert len(pairs) == 1 and "保留 → 登録" in pairs[0]["msg"]                                              # R9 の否定は見ない
    assert all(i["level"] == "warn" for i in items if "終わりの状態でない" not in i["msg"])


def _pairs(tmp_path, when, then):
    rule = {"id": "RL-09", "name": "判定", "rules": [{"id": "R1", "when": when, "then": then}]}
    ents = [TD.ORDER, _line_with_states()] + TD.GOOD[2:]
    return [i for i in _items(tmp_path, ents=ents, rules=[rule]) if i["code"] == "D23" and "にすると読めるが" in i["msg"]]


@pytest.mark.parametrize("when,then", [
    ("出荷確定を受けた受注明細の数量を変えた", "受注明細を登録に戻す"),        # 出荷確定の中の「確定」は状態ではない
    ("未確定の受注明細の数量を変えた", "受注明細を登録に戻す"),
    ("一部出荷の受注明細を直した", "受注明細の出荷確定を待つ"),
])
def test_別の語の一部の状態の値は_D23_にしない(tmp_path, when, then):
    assert _pairs(tmp_path, when, then) == []


@pytest.mark.parametrize("when", [
    "確定した受注明細の数量を変えた", "確定中の受注明細の数量を変えた", "状態が確定の受注明細を直した", "受注明細確定の後に直した",
    "出荷確定の前で、確定の受注明細を直した",
])
def test_状態の値そのものを指す文は_D23_にする(tmp_path, when):
    hits = _pairs(tmp_path, when, "受注明細を登録に戻す")
    assert len(hits) == 1 and "確定 → 登録" in hits[0]["msg"], hits


def test_再確定するは_確定に移すと読む(tmp_path):
    hits = _pairs(tmp_path, "出荷した受注明細の数量を直した", "受注明細を再確定する")
    assert len(hits) == 1 and "出荷した → 確定" in hits[0]["msg"], hits


def test_理由の食い違いの今の状態も別の語の一部を数えない(tmp_path):
    rule = {"id": "RL-09", "name": "判定", "rules": [
        {"id": "R1", "when": "出荷確定を受けた受注明細で単価を当てられない", "then": "受注明細を保留（保留理由は単価なし）にする"}]}
    ents = [TD.ORDER, _line_with_states()] + TD.GOOD[2:]
    words = [i for i in _items(tmp_path, ents=ents, rules=[rule]) if i["code"] == "D23" and "語が食い違う" in i["msg"]]
    assert len(words) == 1 and "（登録・確定 → 保留）" in words[0]["msg"]


def test_state_in_は長い状態の値の一部を数えない():
    states = {"確定", "引き当て確定", "確定済"}
    assert not DS.state_in("確定", "引き当て確定を受けた", states)
    assert not DS.state_in("確定", "確定済の受注", states)
    assert DS.state_in("確定", "引き当て確定の後に確定にする", states)
    assert DS.state_in("確定", "受注明細を再確定する", states) and DS.state_in("確定", "いったん仮確定にする", states)
    assert not DS.state_in("確定", "仮確定にする", states | {"仮確定"})     # 仮確定が状態の値なら、そちらを指す
    assert DS.state_in("確定", "受注確定にする", states, own=("受注",))
    assert not DS.state_in("確定", "受注確定にする", states)


# ---------------------------------------------------------------- 操作した人の列（R4-02）
def test_actor_column_pointing_to_employee_needs_a_reason(tmp_path):
    user = {"id": "EN-007", "name": "利用者", "table": "users", "concept": "CE-012", "history": {"way": "履歴テーブル"},
            "attributes": [{"name": "利用者 ID", "column": "user_id", "type": "string(36)", "pk": True}]}
    emp = {"id": "EN-008", "name": "社員", "table": "employees", "concept": "CE-012", "history": {"way": "履歴テーブル"},
           "attributes": [{"name": "社員番号", "column": "employee_no", "type": "string(10)", "pk": True}]}
    order = copy.deepcopy(TD.ORDER)
    order["attributes"] += [{"name": "受付者", "column": "received_by", "type": "string(36)", "fk": "EN-007.user_id"},
                            {"name": "与信承認者", "column": "credit_approved_by", "type": "string(10)", "fk": "EN-008.employee_no"},
                            {"name": "確認者", "column": "checked_by", "type": "string(10)"}]
    items = [i for i in _items(tmp_path, ents=[order] + TD.GOOD[1:] + [user, emp], release="spec") if i["code"] == "D24"]
    assert sorted(i["msg"].split("（")[0] for i in items) == ["EN-001.checked_by", "EN-001.credit_approved_by"]
    assert all(i["level"] == "error" for i in items)   # 重さは高: 設計の承認では止める
    order["attributes"][-2]["actor_reason"] = "承認は人事の社員として記録する（利用者を消しても残す）"
    order["attributes"][-1]["fk"] = "EN-007.user_id"
    assert not [i for i in _items(tmp_path / "b", ents=[order] + TD.GOOD[1:] + [user, emp]) if i["code"] == "D24"]


def test_standard_has_numbering_and_actor_rules():
    assert DS.load_standard()["numbering"]["ways"] == ["シーケンス", "採番の表"]
    assert DS.load_standard()["actor_columns"] == {"entity": "利用者", "suffixes": ["_by"]}


def test_spec_check_runs_check_refs(tmp_path):
    root = TD._root(tmp_path)
    (root / "docs/02-design/00-architecture").mkdir(parents=True, exist_ok=True)
    (root / "docs/02-design/00-architecture/architecture.yaml").write_text(ARCH, encoding="utf-8")
    rep = spec_check.run(root, "spec", False)
    assert [i for i in rep.items if i["code"] == "D18" and "受付の記録の表" in i["msg"]]


# ---------------------------------------------------------------- D23 システムが送り直しを続けて人が止められない（オーナー承認 2026-12-22）
def _resend(tmp_path, transitions, **states):
    send = {"id": "EN-006", "name": "送信依頼", "table": "send_requests", "concept": "CE-012", "history": {"way": "履歴テーブル"},
            "standalone": "方式の共通部品", "attributes": [{"name": "依頼番号", "column": "request_no", "type": "string(20)", "pk": True},
                                                  {"name": "状態", "column": "status", "type": "enum(未送信,送信済,送信エラー,送信中止)"}],
            "states": {"field": "状態", "transitions": transitions, **states}}
    items = _items(tmp_path, ents=TD.GOOD + [send], release="spec")
    return [i for i in items if i["code"] == "D23" and "送り直し" in i["msg"]]


SENT = {"from": "未送信", "to": "送信済", "by": "システム", "when": "置けた"}


def test_始まりの状態でもシステムが送り直し続けて人が止められなければ_D23(tmp_path):
    loop = [SENT, {"from": "未送信", "to": "未送信", "by": "システム", "when": "置けないときは 5 分おきに送る"}]
    got = _resend(tmp_path / "a", loop)
    assert len(got) == 1 and got[0]["level"] == "error" and "「未送信」" in got[0]["msg"]
    endless = [SENT, {"from": "未送信", "to": "送信済", "by": "システム", "when": "置けるまで再送し続ける"}]
    assert len(_resend(tmp_path / "b", endless)) == 1
    two = [SENT, {"from": "未送信", "to": "送信エラー", "by": "システム", "when": "置けない"},
           {"from": "送信エラー", "to": "未送信", "by": "システム", "when": "次の回に送る"}]
    assert len(_resend(tmp_path / "c", two)) == 1


def test_人が止める操作_回数の限りと人の後始末_理由があれば言わない(tmp_path):
    loop = [SENT, {"from": "未送信", "to": "未送信", "by": "システム", "when": "置けないときは送り直す"}]
    stop = loop + [{"from": "未送信", "to": "送信中止", "by": "SH-01", "when": "送るのをやめる"}]
    assert _resend(tmp_path / "a", stop) == []
    bounded = [SENT, {"from": "未送信", "to": "送信エラー", "by": "システム", "when": "5 分おきに 3 回送り直しても置けない"},
               {"from": "送信エラー", "to": "送信中止", "by": "SH-01", "when": "送らないと決めた"}]
    assert _resend(tmp_path / "b", bounded) == []
    reason = [{"state": "未送信", "reason": "相手は社内で、止めずに直す（試し）"}]
    assert _resend(tmp_path / "c", loop, no_manual_end=reason) == []
