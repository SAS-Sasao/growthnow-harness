"""警告の優先度・残す理由・フェーズゲートの記録と格上げ（tools/check_levels.py。オーナー承認 2026-12-22）。"""
import datetime
import pathlib
import re
import sys

import pytest
import yaml

import check_levels as CL
import spec_check
import test_spec_check as T

ROOT = pathlib.Path(__file__).resolve().parents[2]
TODAY = datetime.date(2027, 1, 10)
REQ = "docs/01-requirements/02-business/business-requirements.yaml"
DESIGN = "docs/02-design/01-functions/functions.yaml"
MSG = "FN-001 の説明が足りない（3 件）"


def W(code, where=REQ, msg=MSG, level="warn"):
    return {"level": level, "code": code.split(".")[0], "rule": code, "where": where, "msg": msg}


def run(root, items, release=None, gate_name=None):
    return CL.grade(items, release, root, gate_name, today=TODAY)


def waive(root, *rows):
    p = root / CL.WAIVERS
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump({"waivers": list(rows)}, allow_unicode=True), encoding="utf-8")


def row(**kw):
    return {"code": "A2", "where": REQ, "reason": "言い切れる段まで置く", "approved_by": "業務の担当", "until": "2027-01-31", **kw}


# ---------------------------------------------------------------- 優先度の表
@pytest.mark.listing
def test_表は高中低と理由を持ち_道具が警告で出す番号が全部ある():
    table = CL.load_table(ROOT)
    for code, e in table["levels"].items():
        assert e["level"] in ("高", "中", "低") and e["from"] in ("req", "spec", "file"), code
        assert e["why"] and e["what"], code
    pat = re.compile(r'(?:\.warn\(|\(\s*"warn",|\(\s*"gate",|\(soft,|\(rel_err,)\s*"([A-Z]{1,3}\d{1,2}(?:\.[^"]+)?)"')
    mods = ("spec_check data_std data_model func_design design_trace design_conflicts test_trace plan_docs mig_design infra_docs "
            "cloud_figure pj_manage subsystems wbs_sheet wbs_deps naming render_forms estimate mig_check common_scan function_anchor tech_fit master_values").split()   # spec_check が呼ぶ道具
    used = {m for n in mods for m in pat.findall((ROOT / f"tools/{n}.py").read_text(encoding="utf-8"))}
    assert len(used) > 50
    assert not sorted(used - set(table["levels"]))


@pytest.mark.parametrize("code", ["A1", "D5", "D18", "D23", "D25"])
def test_高は作業中は警告_フェーズゲートはエラー(tmp_path, code):
    release = "req" if code == "A1" else "spec"
    assert run(tmp_path, [W(code, DESIGN)])[0]["level"] == "warn"
    got = run(tmp_path, [W(code, DESIGN)], release)[0]
    assert (got["level"], got["priority"]) == ("error", "高")


def test_低は情報_どのゲートでも止めない(tmp_path):
    for release in (None, "req", "spec"):
        assert run(tmp_path, [W("W5")], release)[0]["level"] == "info"


def test_中は残す理由が無ければゲートでエラー_設計のゲートは要件の段の警告も見る(tmp_path):
    assert run(tmp_path, [W("A2")])[0]["level"] == "warn"
    assert run(tmp_path, [W("A2")], "req")[0]["level"] == "error"
    assert run(tmp_path, [W("A2")], "spec")[0]["level"] == "error"
    assert run(tmp_path, [W("D17", DESIGN)], "req")[0]["level"] == "warn"   # 設計の段の警告は要件のゲートでは止めない


def test_エラーはそのまま_表に無い番号は中(tmp_path):
    assert run(tmp_path, [W("R6", level="error")])[0]["level"] == "error"
    got = run(tmp_path, [W("Q9")], "req")[0]
    assert got["level"] == "error" and "表に無い番号" in got["msg"]


# 表に寄せる前に、道具の中で release を見てエラーにしていた所は、同じゲートで同じ重さになる
@pytest.mark.parametrize("code,release,where", [
    ("D5", "spec", DESIGN), ("D9", "spec", DESIGN), ("D10", "spec", DESIGN), ("D12", "spec", DESIGN), ("D13", "spec", DESIGN),
    ("D14", "spec", DESIGN), ("D16", "spec", DESIGN), ("D18", "spec", DESIGN), ("D19", "spec", DESIGN), ("D21", "spec", DESIGN),
    ("D22", "spec", DESIGN), ("D23", "spec", DESIGN), ("TC1", "spec", DESIGN), ("TC2", "spec", DESIGN), ("TC3", "spec", DESIGN),
    ("G3", "spec", "specs/features/"), ("U1", "spec", "specs/unit/a.yaml"), ("M1", "req", REQ), ("M2", "spec", DESIGN),
    ("L1", "req", REQ), ("L1", "spec", DESIGN), ("T2", "req", REQ), ("V2", "req", REQ), ("K4", "req", REQ),
    ("H1", "req", REQ), ("H2", "req", REQ), ("H3", "req", REQ), ("DM1", "req", REQ), ("DM2", "req", REQ),
    ("Z1", "req", REQ), ("Z1.原本", "req", REQ), ("Z2", "req", REQ), ("Z3", "req", REQ), ("Z4", "req", REQ), ("Z5", "spec", DESIGN),
    ("O1", "req", REQ), ("O2", "req", REQ), ("I1", "req", REQ), ("I1.原本", "req", REQ), ("I2", "spec", DESIGN),
    ("I3", "spec", DESIGN), ("I4", "req", REQ)])
def test_前に承認でエラーだった番号は表でも同じ(tmp_path, code, release, where):
    assert run(tmp_path, [W(code, where)])[0]["level"] == "warn"
    assert run(tmp_path, [W(code, where)], release)[0]["level"] == "error"


# ---------------------------------------------------------------- 残す理由
def test_残す理由があれば通り_理由と承認者と期限が出る(tmp_path):
    waive(tmp_path, row())
    got = run(tmp_path, [W("A2", REQ + ":12")], "req")
    assert [i["level"] for i in got] == ["warn"]
    assert "残す理由: 言い切れる段まで置く。承認 業務の担当・期限 2027-01-31" in got[0]["msg"]


def test_残す理由は番号と場所と_about_が合うものだけに効く(tmp_path):
    waive(tmp_path, row(about="FN-002"))
    assert run(tmp_path, [W("A2")], "req")[0]["level"] == "error"
    waive(tmp_path, row(where=DESIGN))
    assert run(tmp_path, [W("A2")], "req")[0]["level"] == "error"
    waive(tmp_path, row(code="C1"))
    assert run(tmp_path, [W("A2")], "req")[0]["level"] == "error"


def test_期限の切れた残す理由はエラーで_効かない(tmp_path):
    waive(tmp_path, row(until="2027-01-09"))
    got = run(tmp_path, [W("A2")], "req")
    assert [(i["level"], i["code"]) for i in got] == [("error", "A2"), ("error", "C4")]
    assert [i["code"] for i in run(tmp_path, [])] == ["C4"]          # 作業中でも言う
    waive(tmp_path, row(until=datetime.date(2027, 1, 10)))            # 期限の日は有効。引用符の無い日付も読む
    assert [i["level"] for i in run(tmp_path, [W("A2")], "req")] == ["warn"]


@pytest.mark.parametrize("bad,word", [
    ({"approved_by": ""}, "approved_by が無い"), ({"reason": ""}, "reason が無い"), ({"until": "来月"}, "日付"),
    ({"by": "x"}, "知らない項目 by"), ({"code": "D5"}, "中の番号だけ"), ({"code": "W5"}, "中の番号だけ")])
def test_残す理由の形の誤りはエラー(tmp_path, bad, word):
    waive(tmp_path, row(**bad))
    got = run(tmp_path, [])
    assert [(i["level"], i["code"]) for i in got] == [("error", "C3")] and word in got[0]["msg"]


def test_残す理由のファイルが読めないとエラー_雛形はエラーにならない(tmp_path):
    p = tmp_path / CL.WAIVERS
    p.parent.mkdir(parents=True)
    p.write_text("- これは並び\n", encoding="utf-8")
    assert [i["code"] for i in run(tmp_path, [])] == ["C3"]
    real = ROOT / CL.WAIVERS   # 雛形は後から足した template なので、同期した案件には無いことがある
    text = real.read_text(encoding="utf-8") if real.exists() else "waivers: []\n"
    p.write_text("waivers: []\n" if yaml.safe_load(text).get("waivers") else text, encoding="utf-8")
    assert run(tmp_path, []) == []


# ---------------------------------------------------------------- ゲートの記録と格上げ
def record(root, name, items):
    return CL.record_gate(root, name.split("/")[0], name, run(root, items, name.split("/")[0], name), today=TODAY)


def test_中が_2_回のゲートをまたいで残ると高に格上げ_残す理由では通らない(tmp_path):
    waive(tmp_path, row())
    record(tmp_path, "req/v1", [W("A2")])
    assert run(tmp_path, [W("A2")], "req", "req/v2")[0]["level"] == "warn"      # 1 回またいだだけ
    record(tmp_path, "req/v2", [W("A2", msg="FN-001 の説明が足りない（2 件）")])      # 件数が減っても同じ警告
    got = run(tmp_path, [W("A2")], "req", "req/v3")[0]
    assert got["level"] == "error" and got["priority"] == "高" and got["msg"].startswith("【格上げ: 2 回のゲートをまたいで残った】")
    work = run(tmp_path, [W("A2")])[0]                                        # 作業中は警告のまま、格上げと出る
    assert work["level"] == "warn" and "格上げ" in work["msg"]
    assert run(tmp_path, [W("A2")], "req", "req/v2")[0]["level"] == "warn"      # いま確かめているゲートの記録は数えない


def test_直した後に再び出ると高に格上げ(tmp_path):
    waive(tmp_path, row())
    record(tmp_path, "req/v1", [W("A2")])
    record(tmp_path, "req/v2", [])
    got = run(tmp_path, [W("A2")], "req", "req/v3")[0]
    assert got["level"] == "error" and "【格上げ: 直した後に再び出た】" in got["msg"]
    assert "格上げ" not in run(tmp_path, [W("A2", msg="FN-009 の説明が足りない")], "req", "req/v3")[0]["msg"]


def test_設計の段の警告は_要件のゲートの記録で直したことにしない(tmp_path):
    waive(tmp_path, row(code="D17", where=DESIGN))
    record(tmp_path, "spec/v1", [W("D17", DESIGN)])
    record(tmp_path, "req/v2", [])
    assert run(tmp_path, [W("D17", DESIGN)], "spec", "spec/v2")[0]["level"] == "warn"


def test_記録は通ったゲートだけ_中だけ_同じ名前は置き換える(tmp_path):
    waive(tmp_path, row())
    with pytest.raises(ValueError):
        record(tmp_path, "req/v1", [W("A1")])                                  # 高が残る＝通っていない
    with pytest.raises(ValueError):
        CL.record_gate(tmp_path, "req", "spec/v1", [])
    record(tmp_path, "req/v1", [W("A2"), W("W5"), W("D17", DESIGN)])          # 低と、まだ効かない段は記録しない
    record(tmp_path, "req/v1", [W("A2", REQ + ":3")])
    gates = yaml.safe_load((tmp_path / CL.GATE_LOG).read_text(encoding="utf-8"))["gates"]
    assert [g["version"] for g in gates] == ["req/v1"] and gates[0]["open"] == [{"code": "A2", "where": REQ, "msg": MSG}]


def test_記録の形の誤りはエラー_指定したゲートの記録が無いと情報(tmp_path):
    p = tmp_path / CL.GATE_LOG
    p.parent.mkdir(parents=True)
    p.write_text("gates:\n  - {gate: x, version: 1}\n", encoding="utf-8")
    assert [(i["level"], i["code"]) for i in run(tmp_path, [])] == [("error", "C5")]
    p.write_text("gates: []\n", encoding="utf-8")
    assert [(i["level"], i["code"]) for i in run(tmp_path, [], "spec", "spec/v1")] == [("info", "C6")]


def test_spec_check_で通す_記録する_2_回の後に止まる(tmp_path, monkeypatch, capsys):
    def fake(root, release, build, gate_name=None):     # 検査の中身は ほかのテスト。ここは引数と記録の流れ
        rep = spec_check.Report()
        rep.warn("A2", REQ, "BR-001 に曖昧な言葉がある")
        rep.warn("B1", REQ, "問合せと行の対応が片方だけ")
        rep.items = CL.grade(rep.items, release, root, gate_name)
        return rep

    monkeypatch.setattr(spec_check, "run", fake)

    def main(*args):
        monkeypatch.setattr(sys, "argv", ["spec_check", "--root", str(tmp_path), *args])
        code = spec_check.main()
        return code, capsys.readouterr().out

    code, out = main("--release", "req", "--record-gate", "req/v1")
    assert code == 1 and "| エラー | A2 | 中 |" in out and "| 情報 | B1 | 低 |" in out
    assert "spec-check: エラー 1 件 / 警告 0 件 / 情報 1 件" in out
    assert not (tmp_path / CL.GATE_LOG).exists()                     # 通っていないゲートは記録しない
    waive(tmp_path, row(until="2099-12-31"))
    for v in (1, 2):
        assert main("--release", "req", "--record-gate", f"req/v{v}")[0] == 0
    code, out = main("--release", "req", "--gate-name", "req/v3")
    assert code == 1 and "格上げ: 2 回のゲートをまたいで残った" in out
    assert main("--release", "req", "--gate-name", "req/v2")[0] == 0    # そのゲートを確かめ直すときは、自分の記録を数えない
    for bad in (("--release", "req", "--gate-name", "spec/v3"), ("--record-gate", "req/v3")):
        with pytest.raises(SystemExit):
            main(*bad)
