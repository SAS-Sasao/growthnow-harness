"""証跡の道具を、本物の案件の結合テストで使って見つかった誤り（tools/evidence_capture.py・tools/evidence_leaks.py・tools/evidence_book.py）。

見本の psql の出力は、PostgreSQL 17 の json_agg が返す形（行の間に改行が入る）のまま書く。Docker は使わない。
"""
import json
import pathlib

import pytest
import yaml
from openpyxl import load_workbook

import evidence_book as EB
import evidence_capture as EC
import evidence_leaks as EL
import test_evidence_book as TE
from test_evidence_book import clock  # noqa: F401  時計を見本の日付に合わせる

USER = "0a1b2c3d-1111-4222-8333-444455556666"
TWO_ROWS = '{"rows" : [{"order_no":"J0000002","status":"確定"}, \n {"order_no":"J0000001","status":"保留"}], "total" : 2}\n'


def _recorder(root: pathlib.Path, out: str = '{"rows" : [], "total" : 0}\n') -> tuple[EC.Recorder, list[list[str]]]:
    calls: list[list[str]] = []

    def run(args: list[str]) -> str:
        calls.append(args)
        return out
    return EC.Recorder(root, root / "out/evidence/order", TE.RUN, runner=run), calls


def _entity(root: pathlib.Path, table: str, name: str, *cols: tuple[str, str, bool]) -> None:
    spec = {"id": "EN-099", "name": name, "table": table, "attributes": [{"name": n, "column": c, "pk": pk} for n, c, pk in cols]}
    (root / "specs/design/sales/entities/EN-099.yaml").write_text(yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")


def _sheet(root: pathlib.Path, table: dict) -> list[str]:
    """IT-01 P1 の手順 2 の DB の記録が table のときの、パターンのシートの字（セルごと）。"""
    recs = TE.good_records()
    recs[1] = dict(recs[1], db="IT-01_P01_S02.db.json")
    d = TE.run_dir(root, "order", recs)
    EC.put_json(d / "IT-01_P01_S02.db.json", {"tables": [table], "masked": []})
    TE.seal(root, d)
    out = root / "book"
    EB.build_it(root, out, today="2028-02-16")
    ws = load_workbook(next(out.glob("DOC-T06_*_IT-01_*.xlsx")))["2-1.P1 通常の受注が確定する"]
    return [str(c.value) for row in ws.iter_rows() for c in row if c.value is not None]


# ---------------------------------------------------------------- DB の取り方
def test_行が_2_行以上ある表も_行の間の改行ごと全部読む(tmp_path):
    rec, _ = _recorder(TE.data_project(tmp_path), TWO_ROWS)
    rows, total = rec.select("order_header", "status <> ''")
    assert [r["order_no"] for r in rows] == ["J0000002", "J0000001"] and total == 2


@pytest.mark.parametrize("table,key", [("return", "return_no"), ("user", "user"), ("order", "no")])
def test_表と列の名前が_SQL_の予約語でも取れるよう引用符で囲む(tmp_path, table, key):
    """囲まないと from return は構文の誤り、order by user はログイン中の利用者の名前での並べ替えになる（誤りも出ない）。"""
    root = TE.data_project(tmp_path)
    _entity(root, table, "予約語の表", ("番号", key, True))
    rec, calls = _recorder(root)
    rec.select(table, "", 20)
    sql = calls[-1][-1]
    assert sql.count(f'from "{table}"') == 2, sql
    if key == "user":
        assert 'order by "user" desc' in sql, sql


def test_表の名前を大文字で書いた案件でも_今までどおり取れる(tmp_path):
    """囲まない名前は PostgreSQL が小文字にそろえる。囲む時は同じ名前になるよう、先に小文字にする。"""
    root = TE.data_project(tmp_path)
    rec, calls = _recorder(root)
    rec.select("Sales.ORDER_HEADER")
    assert calls[-1][-1].count('from "sales"."order_header"') == 2, calls[-1][-1]


# ---------------------------------------------------------------- 成績書の出し方
@pytest.mark.parametrize("raw,shown", [
    ("2028-02-15T10:02:09.550845+09:00", "2028-02-15 10:02:09.550845"),
    ("2028-02-15T01:02:09+00:00", "2028-02-15 10:02:09"),        # 世界時の列も、画面と同じ時間帯で出す
    ("2028-02-15T10:02:09.5", "2028-02-15 10:02:09.5"),           # 時差の無い列は、時刻を動かさない
    ("2028-02-15", "2028-02-15"),
])
def test_DB_の日時は画面と同じ時間帯の_日付と時刻_で出す(tmp_path, raw, shown):
    """時差まで付いた 32 字は「後」の欄で 3 行に折れ、2 行の高さで切れて読めなかった。記録のファイルの値は変えない。"""
    root = TE.data_project(tmp_path)
    cells = _sheet(root, {"table": "order_header", "where": "", "key": ["order_no"], "before": [],
                          "after": [{"order_no": "J0000001", "status": raw}]})
    assert shown in [c.replace("\n", " ") for c in cells], [c for c in cells if "2028" in c]
    assert raw in (root / "out/evidence/order/IT-01_P01_S02.db.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("before,after,kind", [(True, False, "消えた行"), (False, True, "新しい行")])
def test_行の見出しは_残してよい番号と区分を伏せない(tmp_path, before, after, kind):
    """利用者 ID（UUID）は残す決まりなのに、見出しでは後ろの「（新しい行）」や「・役割コード=」まで値とみて、見出しを丸ごと伏せた。"""
    root = TE.data_project(tmp_path)
    _entity(root, "user_role", "利用者役割", ("利用者 ID", "user_id", True), ("役割コード", "role_code", True))
    row = [{"user_id": USER, "role_code": "CLERK_LEAD"}]
    cells = _sheet(root, {"table": "user_role", "where": "", "key": ["user_id", "role_code"],
                          "before": row if before else [], "after": row if after else []})
    heads = [c.replace("\n", "") for c in cells if kind in c or "伏せきれない" in c]
    assert heads == [f"行 利用者 ID={USER}・役割コード=CLERK_LEAD（{kind}）"], heads


@pytest.mark.parametrize("text", ["行 ログイン ID=tanaka01（新しい行）", "行 利用者 ID=tanaka01・役割コード=CLERK（新しい行）",
                                  "行 メール=a@example.com（新しい行）", "password=abc（def）ghi", "password=abc（新しい行）ghi"])
def test_見出しの直しの後も_人を指す値は伏せる(text):
    """伏せすぎを直す時に、伏せる物まで残さないための対照（今も通る）。"""
    got = EC.scrub(text)
    assert not any(x in got for x in ("tanaka01", "a@example.com", "abc", "ghi")), got
    assert EL.in_text(text), "見つける側も、伏せる前の字を漏れとして見つける"


# ---------------------------------------------------------------- 未実施の理由
RESULTS = "docs/00-project/test-results.yaml"


def _why(root: pathlib.Path, *rows: dict) -> None:
    (root / RESULTS).parent.mkdir(parents=True, exist_ok=True)
    (root / RESULTS).write_text(yaml.safe_dump({"not_run": list(rows)}, allow_unicode=True), encoding="utf-8")


def _results(root: pathlib.Path) -> dict:
    return EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))


def test_未実施の理由をテスト結果の原本に書くと_備考に出る_判定は変えない(tmp_path):
    root = TE.project(tmp_path)
    TE.run_dir(root, "order", TE.good_records())
    _why(root, {"id": "IT-02 P1", "reason": "保留受注承認の画面がまだ無い"}, {"id": "IT-01 P1", "reason": "実施済みの物に残った古い理由"})
    res = _results(root)
    assert res[("IT-02", "P1")]["verdict"] == "未実施"
    assert res[("IT-02", "P1")]["note"] == "実施の記録が無い。理由: 保留受注承認の画面がまだ無い"
    assert res[("IT-01", "P1")]["verdict"] == "OK" and "理由" not in res[("IT-01", "P1")]["note"]


def test_途中までの保留にも理由が出て_もう要らない行とは言わない(tmp_path):
    root = TE.project(tmp_path)
    TE.run_dir(root, "order", [{"kind": "begin", "it": "IT-01", "pattern": "P2", "no": 1, "at": "2028-02-15T10:02:00+09:00"}])
    _why(root, {"id": "IT-01 P2", "reason": "出荷の画面がまだ無い"})
    r = _results(root)[("IT-01", "P2")]
    assert r["verdict"] == "保留" and "記録が無い" in r["note"] and r["note"].endswith("。理由: 出荷の画面がまだ無い"), r["note"]
    assert not [m for level, where, m in EB.check(root) if RESULTS in where]


@pytest.mark.parametrize("text,word", [("not_run: [", "読めない"), ("not_run: {id: IT-02 P1}", "一覧でない"),
                                       ("not_run:\n- {id: IT-02 P1, reason: 画面が無い}\n- {id: IT-02 P1, reason: 別の理由}", "2 つ")])
def test_テスト結果の原本の書き方の誤りで_成績書作りを落とさず検査で言う(tmp_path, text, word):
    root = TE.project(tmp_path)
    (root / RESULTS).parent.mkdir(parents=True, exist_ok=True)
    (root / RESULTS).write_text(text, encoding="utf-8")
    assert _results(root)[("IT-02", "P1")]["verdict"] == "未実施"
    errors = [m for level, where, m in EB.check(root) if level == "error" and RESULTS in where]
    assert any(word in m for m in errors), errors


def test_欄の無い案件は今のまま(tmp_path):
    root = TE.project(tmp_path)
    assert _results(root)[("IT-02", "P1")]["note"] == "実施の記録が無い"
    (root / RESULTS).parent.mkdir(parents=True, exist_ok=True)
    (root / RESULTS).write_text("stages: []\n", encoding="utf-8")
    assert _results(root)[("IT-02", "P1")]["note"] == "実施の記録が無い"
    assert not [m for level, where, m in EB.check(root) if RESULTS in where]


@pytest.mark.parametrize("row,word", [({"id": "IT-99 P1", "reason": "画面がまだ無い"}, "IT-99 P1"), ({"id": "IT-02 P1", "reason": " "}, "理由が空"),
                                      ({"id": "IT-02 P1", "reson": "画面がまだ無い"}, "reson")])
def test_未実施の理由の欄の誤りを検査で止める(tmp_path, row, word):
    root = TE.project(tmp_path)
    _why(root, row)
    errors = [m for level, where, m in EB.check(root) if level == "error" and RESULTS in where]
    assert any(word in m for m in errors), errors


def test_実施が済んだのに残った未実施の理由を注意で知らせる(tmp_path):
    root = TE.project(tmp_path)
    TE.run_dir(root, "order", TE.good_records())
    _why(root, {"id": "IT-01 P1", "reason": "画面がまだ無い"})
    assert any("IT-01 P1" in m for level, where, m in EB.check(root) if level == "warn" and RESULTS in where)
