"""テーラリング（tools/tailor.py）。案件種別と data_migration から初期値を出し、人が決めた値（作成の要否・顧客提示・Pages）を原本に持つ。"""
import pathlib
import sys
import textwrap

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import case_type  # noqa: E402
import render_forms  # noqa: E402
import tailor  # noqa: E402

CATALOG = """
documents:
  - {id: DOC-X01, name: 成果物一覧, builtin: deliverables}
  - {id: DOC-P01, name: PJ 計画書}
  - {id: DOC-P03, name: 移行計画書, parts: [{part: "1", sections: [policy]}, {part: "3", sections: [rehearsals, cutover, fallback]}]}
  - {id: DOC-P04, name: 提案書}
  - {id: DOC-P06, name: 移行手順書}
  - {id: DOC-P07, name: 移行結果の報告書}
  - {id: DOC-D04, name: 移行設計書}
  - {id: DOC-D10, name: データ移行の対応表}
  - {id: DOC-D27, name: 移行ツール詳細設計書}
  - {id: DOC-P90, name: 見積の内訳, audience: 社内}
  - {id: DOC-R01, name: 要件定義書, pages: 出さない}
"""


def make(tmp: pathlib.Path, project: str = "{project_type: standard}") -> pathlib.Path:
    (tmp / "docs/templates").mkdir(parents=True, exist_ok=True)
    (tmp / "docs/documents.yaml").write_text(textwrap.dedent(CATALOG), encoding="utf-8")
    (tmp / "project.yaml").write_text(f"project: {project}\n", encoding="utf-8")
    return tmp


def values(root: pathlib.Path) -> dict:
    cat, _ = render_forms.load_catalog(root)
    return {d["id"]: d.get("tailoring") for d in cat["documents"]}


def test_種別は_project_type_と_scopes_から導く():
    assert case_type.kind({"project_type": "standard"}) == "スクラッチ"
    assert case_type.kind({"project_type": "migration"}) == "マイグレ"
    assert case_type.kind({"project_type": "migration", "scopes": [{"type": "マイグレ"}, {"type": "スクラッチ"}]}) == "混在"
    assert case_type.kind({"project_type": "{{PROJECT_TYPE}}"}) == "未定" and case_type.kind({}) == "未定"
    assert case_type.data_migration({}) == "有" and case_type.data_migration({"data_migration": "無"}) == "無"


def test_テーラリングの無い案件は初期値_データ移行が有なら全部作る(tmp_path):
    got = values(make(tmp_path))
    assert got["DOC-X01"] is None
    assert {v["create"] for k, v in got.items() if v} == {"作成する"}
    assert got["DOC-P01"]["show"] == "顧客提示" and got["DOC-P01"]["pages"] == "出す"
    assert got["DOC-P90"]["show"] == "内部管理" and got["DOC-P90"]["pages"] == "出さない"
    assert got["DOC-P04"]["pages"] == "出さない"          # 提案書は提出の前に見せない
    assert got["DOC-R01"]["pages"] == "出さない"          # 目録の pages が既定


def test_データ移行が無なら移行の文書を作らず_手順書は作る(tmp_path):
    root = make(tmp_path, "{project_type: standard, data_migration: 無}")
    got = values(root)
    for did in ("DOC-D04", "DOC-D10", "DOC-D27", "DOC-P07"):
        assert got[did]["create"] == "作成しない" and got[did]["reason"] == "データ移行が無い", did
    assert got["DOC-P06"]["create"] == "作成する"
    assert got["DOC-P03"]["create"] == "作成する" and got["DOC-P03"]["only"] == ["cutover", "fallback"]
    assert [(a["activity"], a["create"]) for a in tailor.activity_rows(root)] == [("データの照合", "作成しない"), ("移行リハーサル", "作成しない")]


def test_init_は初期値を書き_2回目は人の値を消さない(tmp_path, capsys):
    root = make(tmp_path, "{project_type: migration, data_migration: 無}")
    assert tailor.main(["--root", str(root), "init"]) == 0
    assert "種別 マイグレ・データ移行 無" in capsys.readouterr().out
    data = yaml.safe_load((root / tailor.FILE).read_text(encoding="utf-8"))
    by = {r["doc"]: r for r in data["items"]}
    assert "DOC-X01" not in by and by["DOC-D10"]["create"] == "作成しない" and by["DOC-P06"]["create"] == "作成する"
    assert by["DOC-P03"]["only"] == ["cutover", "fallback"]
    assert all("pages" not in r for r in data["items"])            # 目録の既定に任せる
    assert [a["create"] for a in data["activities"]] == ["作成しない", "作成しない"]
    assert tailor.check(root, render_forms.load_catalog(root)[0]) == []   # 初期値は指摘が無い
    assert tailor.main(["--root", str(root), "set", "DOC-D10", "作成=作成する", "理由=マスタを移す"]) == 0
    assert tailor.main(["--root", str(root), "init"]) == 0
    by = {r["doc"]: r for r in yaml.safe_load((root / tailor.FILE).read_text(encoding="utf-8"))["items"]}
    assert by["DOC-D10"]["create"] == "作成する" and by["DOC-D10"]["decided_on"] and len(by) == len(data["items"])


def test_set_はテーラリングの列が目録より勝ち_社内向けは出せない(tmp_path, capsys):
    root = make(tmp_path)
    assert tailor.main(["--root", str(root), "set", "DOC-R01", "pages=出す", "顧客提示=内部管理"]) == 0
    assert tailor.main(["--root", str(root), "set", "DOC-P04", "pages=出す"]) == 0
    got = values(root)
    assert got["DOC-R01"]["pages"] == "出す" and got["DOC-R01"]["show"] == "内部管理" and got["DOC-P04"]["pages"] == "出す"
    assert tailor.main(["--root", str(root), "set", "DOC-P90", "pages=出す"]) == 1
    assert tailor.main(["--root", str(root), "set", "DOC-Z99", "作成=作成しない"]) == 1
    assert tailor.main(["--root", str(root), "set", "DOC-P01", "作成=やめる"]) == 1
    capsys.readouterr()
    assert tailor.main(["--root", str(root), "show"]) == 0
    out = capsys.readouterr().out
    assert "| DOC-R01 | 要件定義書 | 作成する | 内部管理 | 出す |" in out and "移行リハーサル" in out


def test_原本の誤りと理由の無い値を指摘する(tmp_path):
    root = make(tmp_path)
    p = root / tailor.FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent("""
    items:
      - {doc: DOC-P01, create: 作らない}
      - {doc: DOC-Z99}
      - {doc: DOC-P90, pages: 出す}
      - {doc: DOC-P07, create: 作成しない}
      - {doc: DOC-P03, only: [cutover, nothing]}
      - {doc: DOC-P01}
    activities:
      - {activity: 知らない作業}
    """), encoding="utf-8")
    got = tailor.check(root, render_forms.load_catalog(root)[0])
    text = " / ".join(m for _, _, m in got)
    for word in ("DOC-P01 の create が「作らない」", "DOC-Z99 は目録に無い", "DOC-P90 は社内向け", "DOC-P07 は作成しない（初期値は作成する）",
                 "only の nothing", "DOC-P01 の行が 2 つ", "知らない作業 は作業の一覧に無い"):
        assert word in text, word
    assert ("warn", "Q4.理由") in {(lv, c) for lv, c, _ in got}
    # 社内向けの文書を理由と決めた日なしで Pages に出す行は、警告でなくエラー（統括 2026-12-25。社内向けを出せる形にしたので、
    # 黙って公開しないよう、理由と決めた日の無い行は止める）
    assert [lv for lv, c, m in got if c == "Q4" and m.startswith("DOC-P90 は社内向け")] == ["error"]
    assert values(root)["DOC-P01"]["create"] == "作成する" and values(root)["DOC-P90"]["pages"] == "出さない"   # 誤りの値は効かせない
    p.write_text("items: [", encoding="utf-8")
    assert [(lv, c) for lv, c, _ in tailor.check(root, {})] == [("error", "Q4")]


def test_節を絞る文書は章とスライドの枚だけ残す(tmp_path):
    root = make(tmp_path, "{project_type: standard, data_migration: 無}")
    cat, _ = render_forms.load_catalog(root)
    p03 = next(d for d in cat["documents"] if d["id"] == "DOC-P03")
    got = tailor.narrow(p03)
    assert [(p["part"], p["sections"]) for p in got["parts"]] == [("3", ["cutover", "fallback"])]
    assert len(p03["parts"]) == 2                                             # 目録は変えない
    assert tailor.slide_variant(p03)["only"] == ["cutover", "fallback"]
    other = next(d for d in cat["documents"] if d["id"] == "DOC-P01")
    assert tailor.narrow(other) is other and tailor.slide_variant(other) is None


MIG_DOCS = ("DOC-R05", "DOC-R06", "DOC-R14", "DOC-R15", "DOC-R16", "DOC-P17", "DOC-D05", "DOC-D06", "DOC-T05", "DOC-T11")


def mig_make(tmp: pathlib.Path, project: str) -> pathlib.Path:
    """マイグレの 10 文書だけの目録。初期値の表は道具の側（templates/standards/tailoring-defaults.yaml）。"""
    make(tmp, project)
    docs = "".join(f"  - {{id: {i}, name: {i}}}\n" for i in MIG_DOCS)
    (tmp / "docs/documents.yaml").write_text("documents:\n" + docs, encoding="utf-8")
    return tmp


def creates(tmp: pathlib.Path, project: str) -> set[str]:
    return {i for i, v in values(mig_make(tmp, project)).items() if v["create"] == "作成する"}


def test_マイグレの文書は種別とデータ移行の印で初期値が決まる(tmp_path):
    base = set(MIG_DOCS) - {"DOC-R16"}   # Fit&Gap 表は製品への置き換えのときだけ
    assert creates(tmp_path / "a", "{project_type: standard}") == {"DOC-D06", "DOC-T11"}   # 共通のデータ移行の部分
    assert creates(tmp_path / "b", "{project_type: standard, data_migration: 無}") == set()
    assert creates(tmp_path / "c", "{project_type: migration}") == base
    assert creates(tmp_path / "d", "{project_type: migration, data_migration: 無}") == base   # マイグレの部分があるので作る
    assert creates(tmp_path / "e", "{project_type: migration, scopes: [{area: 受注, type: マイグレ}, {area: 在庫, type: スクラッチ}]}") == base
    assert creates(tmp_path / "f", '{project_type: "{{PROJECT_TYPE}}"}') == base   # 未定は作るにしておく（漏れない側）
    got = values(mig_make(tmp_path / "g", "{project_type: standard}"))
    assert got["DOC-R14"]["reason"] == got["DOC-R16"]["reason"] == "マイグレのまとまりが無い"
    assert tailor.check(mig_make(tmp_path / "h", "{project_type: standard, data_migration: 無}"), render_forms.load_catalog(tmp_path / "h")[0]) == []


def project(root: pathlib.Path, body: str):
    (root / "project.yaml").write_text(f"project: {body}\n", encoding="utf-8")


def test_init_の行は印を変えると今の初期値で評価する(tmp_path):
    root = make(tmp_path, "{project_type: standard, data_migration: 無}")
    tailor.init(root)
    data = yaml.safe_load((root / tailor.FILE).read_text(encoding="utf-8"))
    assert all(r["auto"] is True for r in data["items"] + data["activities"])
    project(root, "{project_type: standard, data_migration: 有}")       # 無 → 有に戻す
    got = values(root)
    assert got["DOC-D10"]["create"] == "作成する" and got["DOC-D10"]["reason"] == "" and got["DOC-P03"]["only"] == []
    assert {a["create"] for a in tailor.activity_rows(root)} == {"作成する"}
    assert [c for _, c, _ in tailor.check(root, render_forms.load_catalog(root)[0])] == ["Q4.写し"]   # 写しが前の値のまま
    assert tailor.init(root) == []                                      # init し直すと写しも今の値になる
    assert tailor.check(root, render_forms.load_catalog(root)[0]) == []
    by = {r["doc"]: r for r in yaml.safe_load((root / tailor.FILE).read_text(encoding="utf-8"))["items"]}
    assert by["DOC-D10"]["create"] == "作成する" and "only" not in by["DOC-P03"]
    project(root, "{project_type: standard, data_migration: 無}")       # 有 → 無
    assert values(root)["DOC-D10"]["create"] == "作成しない"


def test_set_は変えた列だけを持ち_初期値の節と理由を消さない(tmp_path):
    root = make(tmp_path, "{project_type: standard, data_migration: 無}")
    for started in (False, True):                                       # init の前でも後でも同じ
        if started:
            (root / tailor.FILE).unlink()
            tailor.init(root)
        tailor.set_values(root, "DOC-P03", {"顧客提示": "内部管理"}, today="2026-12-22")
        tailor.set_values(root, "DOC-D10", {"pages": "出さない"})
        got = values(root)
        assert got["DOC-P03"]["only"] == ["cutover", "fallback"] and got["DOC-P03"]["show"] == "内部管理"
        assert got["DOC-P03"]["reason"].startswith("データ移行が無い")
        assert (got["DOC-D10"]["create"], got["DOC-D10"]["reason"], got["DOC-D10"]["pages"]) == ("作成しない", "データ移行が無い", "出さない")
        row = next(r for r in yaml.safe_load((root / tailor.FILE).read_text(encoding="utf-8"))["items"] if r["doc"] == "DOC-D10")
        assert row == {"doc": "DOC-D10", "pages": "出さない"}
        assert tailor.check(root, render_forms.load_catalog(root)[0]) == []
    project(root, "{project_type: standard, data_migration: 有}")       # 変えていない列は印に付いて行く
    got = values(root)
    assert got["DOC-D10"]["create"] == "作成する" and got["DOC-D10"]["pages"] == "出さない" and got["DOC-P03"]["only"] == []
    tailor.set_values(root, "DOC-P03", {"作成": "作成する", "節": "cutover"})
    assert values(root)["DOC-P03"]["only"] == ["cutover"]
    tailor.set_values(root, "DOC-P03", {"節": ""})
    assert values(root)["DOC-P03"]["only"] == []


def test_人が決めた値が今の初期値と違えば知らせる(tmp_path):
    root = make(tmp_path, "{project_type: standard, data_migration: 無}")
    tailor.set_values(root, "DOC-D10", {"作成": "作成しない", "理由": "移すデータが無い"})
    cat = render_forms.load_catalog(root)[0]
    assert tailor.check(root, cat) == []
    project(root, "{project_type: standard, data_migration: 有}")
    got = tailor.check(root, render_forms.load_catalog(root)[0])
    assert [c for _, c, _ in got] == ["Q4.初期値"] and "初期値は作成する" in got[0][2]
    assert values(root)["DOC-D10"]["create"] == "作成しない"             # 人の値は変えない


def test_auto_の行を手で書き換えたら知らせる(tmp_path):
    root = make(tmp_path, "{project_type: standard}")
    tailor.init(root)
    cat = lambda: render_forms.load_catalog(root)[0]   # noqa: E731
    assert tailor.check(root, cat()) == []
    text = (root / tailor.FILE).read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    by = {r["doc"]: r for r in data["items"]}
    by["DOC-D10"]["create"] = "作成しない"
    by["DOC-P01"]["show"] = "内部管理"
    by["DOC-P03"]["only"] = ["cutover"]
    data["activities"][0]["create"] = "作成しない"
    (root / tailor.FILE).write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    assert values(root)["DOC-D10"]["create"] == "作成する"              # 効くのは初期値
    got = tailor.check(root, cat())
    assert [c for _, c, _ in got] == ["Q4.写し"]
    for word in ("DOC-D10（作成の要否）", "DOC-P01（顧客提示）", "DOC-P03（節）", "データの照合（作成の要否）", "auto を消す", "init"):
        assert word in got[0][2], word


def test_作業は理由だけの_set_も効く(tmp_path):
    root = make(tmp_path, "{project_type: standard, data_migration: 無}")
    tailor.set_values(root, "データの照合", {"理由": "件数だけを手で確かめる"})
    got = {a["activity"]: a for a in tailor.activity_rows(root)}["データの照合"]
    assert (got["create"], got["reason"]) == ("作成しない", "件数だけを手で確かめる")
