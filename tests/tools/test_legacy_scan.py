"""現行資産の数え上げ（tools/legacy_scan.py）。架空の見本 tests/tools/fixtures/legacy-mini/。"""
import pathlib
import shutil
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import legacy  # noqa: E402
import legacy_scan  # noqa: E402

SAMPLE = pathlib.Path(__file__).resolve().parent / "fixtures/legacy-mini"


def project(tmp: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    """(案件のリポジトリ, 外に置いた現行資産の一式)。"""
    root, src = tmp / "repo", tmp / "source"
    root.mkdir(parents=True)
    (root / "project.yaml").write_text("project: {project_type: migration}\n", encoding="utf-8")
    shutil.copytree(SAMPLE, src)
    return root, src


def by_name(rows):
    return {r["name"]: r for r in rows}


def test_種類と行数と呼び先と_足りない資産_呼ばれない資産(tmp_path):
    _, src = project(tmp_path)
    r = by_name(legacy_scan.scan(src))
    assert {k: v["type"] for k, v in r.items()} == {
        "ORD001": "プログラム", "ORD002": "プログラム", "OLDRPT": "プログラム", "ORDREC": "コピー句", "STKREC": "コピー句",
        "ORDJ01": "JCL", "STKJ01": "JCL", "ORDERF": "データ", "TAXCALC": "プログラム"}
    assert r["ORD001"]["calls"] == ["ORD002", "ORDREC", "TAXCALC"] and r["ORD001"]["called_by"] == ["ORDJ01"] and r["ORD001"]["lines"] == 33
    assert r["ORD002"]["called_by"] == ["ORD001", "STKJ01"]
    assert [n for n, v in r.items() if v["missing"]] == ["TAXCALC"] and r["TAXCALC"]["file"] == ""   # SORT は仕組みの道具なので数えない
    assert [n for n, v in r.items() if v["unused"]] == ["OLDRPT"]   # ジョブ（JCL）は起こす側なので数えない


def test_注記の行の呼び出しは拾わず_変数の呼び出しは印を付ける(tmp_path):
    (tmp_path / "A.cbl").write_text("       IDENTIFICATION DIVISION.\n       PROGRAM-ID. A.\n      *    CALL 'COMMENTED'.\n"
                                    "           CALL WS-PGM USING X.\n", encoding="utf-8")
    got = legacy_scan.scan(tmp_path)
    assert got[0]["calls"] == [] and "変数で呼ぶ" in got[0]["auto_note"] and len(got) == 1


def test_作り直しても人の書いた項目と_ID_は残り_本文は写さない(tmp_path, capsys):
    root, src = project(tmp_path)
    assert legacy_scan.main(["--root", str(root), "--source", str(src), "--write"]) == 0
    path = root / legacy_scan.OUT
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    row = next(x for x in doc["items"] if x["name"] == "ORD001")
    row.update({"business": "受注登録", "decision": "移す", "note": "夜間に回る"})
    doc["survey"] = [{"item": "有識者", "content": "担当は 1 人"}]
    path.write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    (src / "cbl/OLDRPT.cbl").unlink()
    (src / "cbl/TAXCALC.cbl").write_text("       IDENTIFICATION DIVISION.\n       PROGRAM-ID. TAXCALC.\n", encoding="utf-8")
    assert legacy_scan.main(["--root", str(root), "--source", str(src), "--write"]) == 0
    assert "今回の一式に無い行が 1 件" in capsys.readouterr().out
    after = yaml.safe_load(path.read_text(encoding="utf-8"))
    r = by_name(after["items"])
    assert r["ORD001"]["id"] == row["id"] and (r["ORD001"]["business"], r["ORD001"]["note"]) == ("受注登録", "夜間に回る")
    assert r["TAXCALC"]["missing"] is False and r["TAXCALC"]["file"] == "cbl/TAXCALC.cbl" and "OLDRPT" in r   # 行は消さない
    assert after["survey"] == doc["survey"]
    text = path.read_text(encoding="utf-8")
    assert "COMPUTE" not in text and "PIC " not in text and not [t for _, t in legacy.walk(after, legacy.ASSETS) if legacy.looks_like_code(t)]


def test_一式が案件のリポジトリの中なら止める(tmp_path, capsys):
    root, _ = project(tmp_path)
    shutil.copytree(SAMPLE, root / "legacy")
    assert legacy_scan.main(["--root", str(root), "--source", str(root / "legacy"), "--write"]) == 1
    assert "リポジトリの中" in capsys.readouterr().err and not (root / legacy_scan.OUT).exists()


def test_復元していない行の率(tmp_path, capsys):
    root, src = project(tmp_path)
    assert legacy_scan.main(["--root", str(root), "--source", str(src), "--write"]) == 0
    ids = {x["name"]: x["id"] for x in yaml.safe_load((root / legacy_scan.OUT).read_text(encoding="utf-8"))["items"]}
    spec = {"items": [{"id": "LS-001", "statement": "値引く", "evidence": [{"asset": ids["ORD001"], "lines": "1-10"}]},
                      {"id": "LS-002", "statement": "引き当てる", "evidence": [{"asset": ids["ORD002"], "lines": "1-8"}]},
                      {"id": "LS-003", "statement": "戻す", "evidence": [{"asset": ids["ORD002"], "lines": "9-17"}]},
                      {"id": "LS-004", "statement": "全体を引く", "evidence": [{"asset": ids["ORDJ01"], "lines": "1-4"},
                                                                          {"asset": ids["ORD001"], "lines": "1-33"}]}],
            "not_restored": [{"asset": ids["OLDRPT"], "reason_type": "未使用", "reason": "使っていない"}]}
    (root / "docs/01-requirements/00-input/legacy-spec.yaml").write_text(yaml.safe_dump(spec, allow_unicode=True), encoding="utf-8")
    capsys.readouterr()
    assert legacy_scan.main(["--root", str(root), "--source", str(src), "--coverage", "--write"]) == 0
    out = capsys.readouterr().out
    got = {x["name"]: x for x in yaml.safe_load((root / legacy_scan.COVERAGE).read_text(encoding="utf-8"))["items"]}
    assert set(got) == {"ORD001", "ORD002", "ORDJ01", "STKJ01"}   # 復元しない資産・足りない資産・コピー句は入れない
    assert got["ORD002"]["uncovered_rate"] == 0
    assert got["ORD001"]["total"] == 32 and got["ORD001"]["covered"] == 9   # 3 行目の注記は数えない
    assert "分母から外した資産 1 件（未使用 1）" in out and f"- {ids['OLDRPT']} OLDRPT: 復元しない。未使用（使っていない）" in out
    assert got["ORDJ01"]["uncovered_rate"] == 0 and got["ORDJ01"]["total"] == 3   # //* の行は数えない。短いファイルは全部引いてよい
    assert got["STKJ01"]["uncovered_rate"] == 100   # ORD001 の 1-33 は広すぎるので、覆った行が 9 のまま
    assert "全体" in out


def test_原本にソースの行が写っていれば知らせ_原本は_meta_を持つ(tmp_path, capsys):
    root, src = project(tmp_path)
    assert legacy_scan.main(["--root", str(root), "--source", str(src), "--write"]) == 0
    path = root / legacy_scan.OUT
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert [t["part"] for t in doc["meta"]["renders_to"]] == ["1", "2", "3"]
    assert "LG2" not in capsys.readouterr().err
    doc["items"][0]["note"] = "元の行は 05  ORD-PRICE       PIC 9(7). である"
    path.write_text(yaml.safe_dump(doc, allow_unicode=True), encoding="utf-8")
    assert legacy_scan.main(["--root", str(root), "--source", str(src), "--write"]) == 2
    assert "cpy/ORDREC.cpy 5 行と同じ" in capsys.readouterr().err
    assert legacy_scan.main(["--root", str(root), "--source", str(src), "--check"]) == 2
    assert legacy_scan.main(["--root", str(root), "--source", str(src), "--coverage"]) == 2


def test_日本語の注記の丸写しも知らせる_言い換えた文は通る(tmp_path, capsys):
    root, src = project(tmp_path)
    (src / "cbl/NOTE.cbl").write_text("      * 受注金額が一定の額を超えたら値引きする\n"
                                      "           DISPLAY X.            *> 在庫が足りないときは引き当てない\n", encoding="cp932")
    assert legacy_scan.main(["--root", str(root), "--source", str(src), "--write"]) == 0
    spec = root / "docs/01-requirements/00-input/legacy-spec.yaml"
    spec.write_text("items:\n  - {id: LS-001, statement: 金額が大きい受注は値引く}\n", encoding="utf-8")
    assert legacy_scan.main(["--root", str(root), "--source", str(src), "--check"]) == 0
    capsys.readouterr()
    spec.write_text("items:\n  - {id: LS-001, statement: 受注金額が一定の額を超えたら値引きする}\n"
                    "  - {id: LS-002, statement: 在庫が足りないときは引き当てない}\n", encoding="utf-8")
    assert legacy_scan.main(["--root", str(root), "--source", str(src), "--check"]) == 2
    err = capsys.readouterr().err
    assert "LS-001" in err and "cbl/NOTE.cbl 1 行と同じ" in err and "cbl/NOTE.cbl 2 行と同じ" in err


def test_データの値と文書の行の写しも知らせる_根拠の欄の文書の名前は通る(tmp_path, capsys):
    root, src = project(tmp_path)
    (src / "data/CUST.csv").write_text("cust_no,name,tel,opened\nC0000001,架空太郎,000-0000-0000,2026-01-05\n", encoding="utf-8")
    (src / "guide.txt").write_text("受注の締めの操作は毎日夕方に担当者が画面から行う\n", encoding="utf-8")
    assert legacy_scan.main(["--root", str(root), "--source", str(src), "--write"]) == 0
    spec = root / "docs/01-requirements/00-input/legacy-spec.yaml"
    spec.write_text("items:\n  - {id: LS-001, statement: 締めは日に 1 回, basis: [受注の締めの操作は毎日夕方に担当者が画面から行う]}\n"
                    "  - {id: LS-002, statement: 顧客の番号は C と 7 桁の数字。開設の日は 2026-01-05 の形}\n", encoding="utf-8")
    assert legacy_scan.main(["--root", str(root), "--source", str(src), "--check"]) == 0
    capsys.readouterr()
    spec.write_text("items:\n  - {id: LS-001, statement: 電話番号は 000-0000-0000 の人}\n"
                    "  - {id: LS-002, statement: 受注の締めの操作は毎日夕方に担当者が画面から行う}\n", encoding="utf-8")
    assert legacy_scan.main(["--root", str(root), "--source", str(src), "--check"]) == 2
    err = capsys.readouterr().err
    assert "data/CUST.csv 2 行と同じ" in err and "guide.txt 1 行と同じ" in err


def test_一式の外を指すリンクは読まない_大きいファイルは行数だけ(tmp_path, monkeypatch):
    src = tmp_path / "source"
    src.mkdir()
    (tmp_path / "outside.cbl").write_text("       IDENTIFICATION DIVISION.\n       PROGRAM-ID. SECRET1.\n           CALL 'HIDDEN'.\n", encoding="utf-8")
    (src / "LINK.cbl").symlink_to(tmp_path / "outside.cbl")
    (src / "BIG.cbl").write_text("       IDENTIFICATION DIVISION.\n       PROGRAM-ID. BIG.\n" + "           CALL 'SUB1'.\n" * 100 +
                                 "           CALL 'LAST'.", encoding="utf-8")
    monkeypatch.setattr(legacy_scan, "MAX_BYTES", 200)
    r = by_name(legacy_scan.scan(src))
    assert r["LINK"]["lines"] == 0 and "読んでいない" in r["LINK"]["auto_note"] and "HIDDEN" not in r
    assert r["BIG"]["lines"] == 103 and "大きい" in r["BIG"]["auto_note"] and r["BIG"]["calls"] == ["SUB1"]
    assert legacy_scan.copied(src, {"x": {"a": "           CALL 'HIDDEN'."}}) == []
    assets = {"items": [{"id": "LA-001", "name": "LINK", "type": "プログラム", "file": "LINK.cbl"},
                        {"id": "LA-002", "name": "BIG", "type": "プログラム", "file": "BIG.cbl"}]}
    got = legacy_scan.coverage(src, assets, {})
    assert got[0]["missing_file"] and got[1]["unreadable"] and legacy_scan.overall(got) is None


def test_EBCDIC_は文字コード不明の印を付けて数えない(tmp_path):
    src = tmp_path / "source"
    src.mkdir()
    body = "       IDENTIFICATION DIVISION.\n       PROGRAM-ID. HOSTPGM.\n           CALL 'SUB1'.\n" * 3
    (src / "HOSTPGM.cbl").write_bytes(body.encode("cp037"))
    (src / "SJIS.cbl").write_bytes("      * 注記\n           DISPLAY X.\n".encode("cp932"))
    r = by_name(legacy_scan.scan(src))
    assert r["HOSTPGM"]["lines"] == 0 and "EBCDIC" in r["HOSTPGM"]["auto_note"] and r["HOSTPGM"]["calls"] == []
    assert "文字コード不明" not in r["SJIS"]["auto_note"] and r["SJIS"]["lines"] == 2 and "SUB1" not in r
    got = legacy_scan.coverage(src, {"items": [{"id": "LA-001", "name": "HOSTPGM", "type": "プログラム", "file": "HOSTPGM.cbl"}]}, {})
    assert got[0]["unreadable"]


def test_拡張子の無い_PROC_とコピー句_TSO_の呼び先_見分けられないものは種別不明(tmp_path):
    src = tmp_path / "source"
    src.mkdir()
    (src / "NIGHT.jcl").write_text("//NIGHT  JOB\n//S1     EXEC DAILYPRC\n//S2     EXEC PGM=IKJEFT01\n//SYSTSIN DD *\n  DSN SYSTEM(DB2P)\n"
                                   "  RUN PROGRAM(DB2PGM) PLAN(P1)\n/*\n", encoding="utf-8")
    (src / "DAILYPRC").write_text("//DAILYPRC PROC\n//P1     EXEC PGM=MAIN01\n", encoding="utf-8")
    (src / "MAIN01").write_text("       IDENTIFICATION DIVISION.\n       PROGRAM-ID. MAIN01.\n           COPY CUSTREC.\n           COPY GRPREC.\n", encoding="utf-8")
    (src / "CUSTREC").write_text("       01  CUST-REC.\n           05  CUST-NO     PIC 9(7).\n", encoding="utf-8")
    (src / "GRPREC").write_text("           05  FILLER-GROUP.\n", encoding="utf-8")
    (src / "MEMO1").write_text("何かのメモ\n", encoding="utf-8")
    r = by_name(legacy_scan.scan(src))
    assert (r["DAILYPRC"]["type"], r["CUSTREC"]["type"], r["MAIN01"]["type"]) == ("JCL", "コピー句", "プログラム")
    assert r["NIGHT"]["calls"] == ["DAILYPRC", "DB2PGM", "IKJEFT01"] and r["DB2PGM"]["missing"] and r["DAILYPRC"]["called_by"] == ["NIGHT"]
    assert r["GRPREC"]["type"] == "コピー句" and "呼ぶ側から" in r["GRPREC"]["auto_note"] and not r["GRPREC"]["missing"]
    assert r["MEMO1"]["type"] == "種別不明"
    assert [x["id"] for x in legacy.in_scope({"items": [{"id": "LA-001", "type": r["MEMO1"]["type"]}]})] == ["LA-001"]
