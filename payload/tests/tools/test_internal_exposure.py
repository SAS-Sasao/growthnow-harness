"""客先向けの成果物への内部の問合せの混入（Q5）は、短い問い・言い換えた語尾・全角半角の違い・内部だけの語も拾う（backlog 158）。"""
import pathlib
import textwrap

import spec_check

LONG = "与信の残りはどの時点で計算するのがよいでしょうか？"


def run(tmp: pathlib.Path, internal: list[str], html: str, client: list[str] | None = None, extra: dict | None = None):
    rows = [f"  - {{id: INQ-{n:03d}, question: '{q}', answer_by: 内部}}" for n, q in enumerate(internal, 1)]
    rows += [f"  - {{id: INQ-{n:03d}, question: '{q}', answer_by: 顧客}}" for n, q in enumerate(client or [], 101)]
    files = {"docs/01-requirements/shared/inquiries.yaml": "items:\n" + "\n".join(rows) + "\n",
             "deliverables/a.html": html, **(extra or {})}
    for rel, body in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body), encoding="utf-8")
    repo = spec_check.Repo(tmp, spec_check.Report())
    spec_check.check_internal_exposure(repo, repo.rep)
    return [(i["level"], i["rule"]) for i in repo.rep.items]


ERR = [("error", "Q5")]


def test_短い問いは全文で拾う(tmp_path):
    assert run(tmp_path, ["単価は税込？"], "<p>単価は税込？</p>") == ERR


def test_短い問いは_半角の疑問符と空白の違いでも拾う(tmp_path):
    assert run(tmp_path, ["単価は 税込？"], "<td>単価は税込?</td>") == ERR


def test_短い問いは_文の中の同じ語だけでは止めない(tmp_path):
    assert run(tmp_path, ["単価は税込？"], "<p>単価は税込と税抜を選べる</p>") == []


def test_短い問いが公開の原本にもある言い方なら止めない(tmp_path):
    doc = {"docs/01-requirements/01-business/business-requirements.yaml": "items:\n  - {id: BR-001, title: 与信の扱い}\n"}
    assert run(tmp_path, ["与信の扱い"], "<p>与信の扱い</p>", extra=doc) == []


def test_短い問いの中の_ID_は呼び名に言い換えて出ても拾う(tmp_path):
    assert run(tmp_path, ["FN-001の締め日は？"], "<p>受注の登録の締め日は？</p>") == ERR


def test_語尾と読点と空白の違いは拾う(tmp_path):
    assert run(tmp_path, [LONG], "<p>与信の残りは、どの時点で 計算するのがよいですか。</p>") == ERR


def test_全角と半角の違いは拾う(tmp_path):
    q = "ＥＤＩの受信は１日に何回まとめて取り込みますか"
    assert run(tmp_path, [q], "<p>EDIの受信は1日に何回まとめて取り込みますでしょうか?</p>") == ERR


def test_顧客の問合せと同じ書き出しは_全文が違えば止めない(tmp_path):
    head = "現行のシステムから移すデータの範囲は、"
    out = run(tmp_path, [head + "開発側で過去何年分と見積もりますか"], f"<p>{head}過去何年分ですか</p>",
              client=[head + "過去何年分ですか"])
    assert out == []


def test_内部の問合せだけの固有の語が出たら警告(tmp_path):
    out = run(tmp_path, ["排他制御を楽観ロックにして開発の工数を抑えてよいですか"], "<p>楽観ロックで更新する</p>")
    assert out == []          # 3 字までの語（楽観・排他）は一般の語が多いので見ない
    out = run(tmp_path, ["ステートマシンの実装は開発側で決めてよいですか"], "<p>ステートマシンで表す</p>")
    assert out == [("warn", "Q5.語")]


def test_ほかの原本にもある語は警告しない(tmp_path):
    doc = {"docs/02-design/01-functions/functions.yaml": "items:\n  - {id: FN-001, title: ステートマシンの定義}\n"}
    assert run(tmp_path, ["ステートマシンの実装は開発側で決めてよいですか"], "<p>ステートマシンで表す</p>", extra=doc) == []


def test_候補の控えとゲートの記録にある語は公開の語と見ない(tmp_path):
    extra = {"docs/01-requirements/shared/candidates/a.yaml": "items:\n  - {question: ステートマシン}\n",
             "docs/00-project/gate-log.yaml": "gates:\n  - {open: [{msg: ステートマシン}]}\n"}
    out = run(tmp_path, ["ステートマシンの実装は開発側で決めてよいですか"], "<p>ステートマシンで表す</p>", extra=extra)
    assert out == [("warn", "Q5.語")]


def test_回答の文だけにある語も警告する(tmp_path):
    rows = ("items:\n  - {id: INQ-001, question: 実装の方式は？, answer_by: 内部, answer: {text: オンメモリで持つ}}\n")
    out = run(tmp_path, [], "<p>オンメモリの表</p>", extra={"docs/01-requirements/shared/inquiries.yaml": rows})
    assert out == [("warn", "Q5.語")]


def test_語の警告は中_残す理由で通せる(tmp_path):
    import check_levels
    table = check_levels.load_table(pathlib.Path(__file__).resolve().parents[2])
    assert check_levels.entry(table, "Q5.語")["level"] == "中"


def test_書き出しが公開の原本の言い方なら_長めに比べる(tmp_path):
    head = "使用期限まで90日未満のロット番号を"
    doc = {"specs/features/sales/shipment.feature": f"# language: ja\n機能: 出荷\n\n  シナリオ: {head}出さない\n"}
    q = head + "倉庫が出したときは取り込みを止めますか"
    assert run(tmp_path, [q], f"<p>{head}出さないことを確認する</p>", extra=doc) == []
    assert run(tmp_path, [q], f"<p>{q}</p>", extra=doc) == ERR


def test_書き出しが公開の言い方でも_長く写した問いは拾う(tmp_path):
    head = "使用期限まで90日未満のロット番号を"
    q = head + "倉庫管理システムが出荷実績で返してきた場合に取り込みを止めて知らせる扱いを開発側で決めてよいですか、その場合の知らせ先もあわせて決めます"
    part = q[:48]
    doc = {"docs/01-requirements/01-business/business-requirements.yaml": f"items:\n  - {{id: BR-001, title: '{part}'}}\n"}
    assert run(tmp_path, [q], f"<p>{part}</p>", extra=doc) == ERR
