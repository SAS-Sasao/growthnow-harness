"""現行の引き継ぎの原本の検査（tools/mig_check.py の MG1: トレーサビリティマトリックス）。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import spec_check  # noqa: E402
import yaml  # noqa: E402

TM = "docs/01-requirements/03-system/traceability.yaml"
ASSETS = "docs/01-requirements/00-input/legacy-assets.yaml"
SPEC = "docs/01-requirements/00-input/legacy-spec.yaml"
FR = "docs/01-requirements/03-system/functional-requirements.yaml"
DEC = "docs/00-project/decisions.yaml"
D05 = "docs/02-design/08-migration/incompatibilities.yaml"

BASE = {
    ASSETS: "items:\n  - {id: LA-001, name: ORD001, type: プログラム, lines: 33, business: 受注登録}\n",
    SPEC: """items:
  - {id: LS-001, business: 受注登録, function: 金額の計算, statement: 値引く, evidence: [{asset: LA-001, lines: "27-29"}]}
  - {id: LS-002, business: 受注登録, function: 金額の計算, statement: 丸める, evidence: [{asset: LA-001, lines: "30"}]}
  - {id: LS-003, business: 受注登録, function: 受注の一覧, statement: 出す, evidence: [{asset: LA-001, lines: "20"}]}
""",
    FR: "items:\n  - {id: FN-001, name: 受注登録}\n",
    DEC: "items:\n  - {id: DC-001, decision: 帳票は作らない, decided_on: 2026-12-01, decided_by: 会議, affects: [FN-001]}\n",
}


def check(tmp: pathlib.Path, files: dict[str, str], release: str | None = None) -> list[tuple[str, str, str]]:
    """(重さ, 番号の細目, 文) の並び。MG の番号と、削除にした行を指す Y4 だけ。"""
    (tmp / "project.yaml").write_text("project: {project_type: migration, business: main}\n", encoding="utf-8")
    for rel, body in {**BASE, **files}.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    rep = spec_check.run(tmp, release, False)
    return [(i["level"], i.get("rule") or i["code"], i["msg"]) for i in rep.items if i["code"].startswith("MG") or i["code"] == "Y4"]


def rules(got) -> list[str]:
    return [r for _, r, _ in got]


FULL = """items:
  - {id: TL-001, business: 受注登録, function: 金額の計算, spec: [LS-001, LS-002], assets: [LA-001], class: 踏襲, req: [FN-001], how: 自動変換, decided: DC-001}
  - {id: TL-002, business: 受注登録, function: 受注の一覧, spec: [LS-003], class: 廃止, reason: 帳票を作らない, decided: DC-001}
new:
  - {id: TL-101, business: 受注登録, req: [FN-001], reason: 取引先の Web からの受注を足す}
"""


def test_対応表が無ければ何も出ない(tmp_path):
    assert check(tmp_path, {}) == []
    assert check(tmp_path, {TM: "items: []\nnew: []\n"}) == []


def test_全部そろっていれば何も出ない_承認の段でも(tmp_path):
    assert check(tmp_path, {TM: FULL}) == []
    assert check(tmp_path, {TM: FULL}, "req") == []


def test_現行仕様の機能に対応の行が無ければ_MG1(tmp_path):
    got = check(tmp_path, {TM: "items:\n  - {id: TL-001, business: 受注登録, function: 金額の計算, class: 踏襲, req: [FN-001]}\n"
                               "  - {id: TL-002, business: 受注登録, function: 受注の一覧, class: 踏襲, req: [FN-001], status: 削除}\n"})
    assert rules(got) == ["MG1"] and "受注の一覧" in got[0][2] and got[0][0] == "warn"


def test_区分の空きは件数をまとめて低(tmp_path):
    got = check(tmp_path, {TM: "items:\n  - {id: TL-001, business: 受注登録, function: 金額の計算}\n"
                               "  - {id: TL-002, business: 受注登録, function: 受注の一覧, class: ''}\n"}, "req")
    assert rules(got) == ["MG1.区分"] and got[0][0] == "info" and "2 件" in got[0][2] and "TL-001" in got[0][2]


def test_踏襲と変更に要件が無ければ高_非互換と廃止は見ない(tmp_path):
    body = """items:
  - {id: TL-001, business: 受注登録, function: 金額の計算, class: 踏襲}
  - {id: TL-002, business: 受注登録, function: 受注の一覧, class: 変更, req: []}
  - {id: TL-003, business: 受注登録, function: その他, class: 非互換による変更}
  - {id: TL-004, business: 受注登録, function: ほか, class: 廃止, reason: 使わない, decided: DC-001}
"""
    got = check(tmp_path, {TM: body}, "req")
    assert rules(got) == ["MG1.要件", "MG1.要件"] and [x[0] for x in got] == ["error", "error"]
    assert "TL-001" in got[0][2] and "TL-002" in got[1][2]


def test_廃止に理由か決定が無ければ中(tmp_path):
    body = """items:
  - {id: TL-001, business: 受注登録, function: 金額の計算, class: 廃止, reason: 使わない}
  - {id: TL-002, business: 受注登録, function: 受注の一覧, class: 廃止, decided: DC-001}
"""
    got = check(tmp_path, {TM: body})
    assert rules(got) == ["MG1.廃止", "MG1.廃止"]
    assert "決定" in got[0][2] and "理由" in got[1][2]
    assert [x[0] for x in check(tmp_path, {TM: body}, "req")] == ["error", "error"]   # 中は残す理由が無ければゲートで止まる


def test_原本に無い_ID_を指せばエラー(tmp_path):
    body = """items:
  - {id: TL-001, business: 受注登録, function: 金額の計算, spec: [LS-099], class: 踏襲, req: [FN-099], incompat: [IC-009], decided: DC-099}
  - {id: TL-002, business: 受注登録, function: 受注の一覧, spec: [LS-003], class: 非互換による変更, req: FN-001, assets: [LA-099]}
new:
  - {id: TL-101, business: 受注登録, req: [BR-050], reason: 足す}
"""
    got = check(tmp_path, {TM: body, D05: "items:\n  - {id: IC-001}\n"})
    assert {x[0] for x in got} == {"error"} and set(rules(got)) == {"MG1"}
    text = "\n".join(x[2] for x in got)
    for i in ("LS-099", "FN-099", "IC-009", "DC-099", "LA-099", "BR-050"):
        assert i in text, i
    assert len(got) == 6 and "TL-101" in text


def test_削除にした行を指せば_Y4_と同じ警告で置き換え先を出す(tmp_path):
    fr = "items:\n  - {id: FN-001, name: 受注登録}\n  - {id: FN-002, name: 旧の受注の画面, status: 削除, replaced_by: FN-001}\n"
    body = ("items:\n  - {id: TL-001, business: 受注登録, function: 金額の計算, class: 踏襲, req: [FN-002]}\n"
            "  - {id: TL-002, business: 受注登録, function: 受注の一覧, class: 踏襲, req: [FN-001]}\n")
    got = check(tmp_path, {FR: fr, TM: body})
    assert [(x[0], x[1]) for x in got] == [("warn", "Y4")]
    assert "TL-001" in got[0][2] and "削除にした FN-002" in got[0][2] and "置き換え先は FN-001" in got[0][2]


WITH_IC = ("items:\n  - {id: TL-001, business: 受注登録, function: 金額の計算, class: 非互換による変更, incompat: [IC-001]}\n"
           "  - {id: TL-002, business: 受注登録, function: 受注の一覧, class: 非互換による変更, incompat: [IC-002]}\n")


def test_D05_の原本が無いあいだは_incompat_を見ない(tmp_path):
    got = check(tmp_path, {TM: WITH_IC}, "req")
    assert [(x[0], x[1]) for x in got] == [("info", "MG1")] and "D05" in got[0][2] and "incompat" in got[0][2]


def test_D05_の原本があれば_incompat_の_ID_を見る(tmp_path):
    got = check(tmp_path, {TM: WITH_IC, D05: "items:\n  - {id: IC-001, old: 並び順}\n"})
    assert [(x[0], x[1]) for x in got] == [("error", "MG1")] and "IC-002" in got[0][2]


TM_WORDS = {"tm_class": ["踏襲", "変更", "非互換による変更", "廃止", "新規"], "tm_how": ["流用", "自動変換", "手修正", "再作成"]}


def tm_lists(root: pathlib.Path):
    """区分と移し方の選択肢の一覧を置く。案件の docs/lists.yaml は同期しないので、前に作った案件には無い（案件の一覧は写さない）。"""
    (root / "docs").mkdir(exist_ok=True)
    (root / "docs/lists.yaml").write_text(yaml.safe_dump(
        {"lists": {k: {"label": k, "values": v} for k, v in TM_WORDS.items()},
         "checks": [{"file": "traceability.yaml", "key": "items", "field": f, "list": f"tm_{f}"} for f in ("class", "how")]},
        allow_unicode=True), encoding="utf-8")


def test_区分と移し方の語は_L1_で見る(tmp_path):
    tm_lists(tmp_path)
    body = "items:\n  - {id: TL-001, business: 受注登録, function: 金額の計算, class: 継続, req: [FN-001], how: 自動}\n" \
           "  - {id: TL-002, business: 受注登録, function: 受注の一覧, class: 踏襲, req: [FN-001], how: 流用}\n"
    check(tmp_path, {TM: body})
    rep = spec_check.run(tmp_path, None, False)
    msgs = [i["msg"] for i in rep.items if i["code"] == "L1"]
    assert len(msgs) == 2 and any("継続" in m and "tm_class" in m for m in msgs) and any("自動" in m and "tm_how" in m for m in msgs)


def test_移し方の語は業務の漢語(tmp_path):
    tm_lists(tmp_path)
    body = "items:\n" + "".join(f"  - {{id: TL-00{n}, business: 受注登録, function: f{n}, class: 踏襲, req: [FN-001], how: {h}}}\n"
                                for n, h in enumerate(("流用", "自動変換", "手修正", "再作成"), 1))
    check(tmp_path, {TM: body})
    assert [i["msg"] for i in spec_check.run(tmp_path, None, False).items if i["code"] == "L1"] == []

