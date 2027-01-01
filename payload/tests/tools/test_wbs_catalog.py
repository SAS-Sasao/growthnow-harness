"""目録の文書から WBS の L5 の行を起こす（tools/wbs_plan.py from-catalog。定義 6.2）。"""
import re

import yaml

import render_forms
import wbs_catalog as C
import wbs_plan as W
import wbs_sheet
from test_wbs_plan import _case, _plan

ARCH = """
meta: {title: アーキテクチャ, renders_to: [{doc: DOC-R02, part: "6"}]}
subsystems:
  - {id: SS-01, name: 受注, processes: [BP-01]}
  - {id: SS-02, name: 在庫, processes: [BP-02]}
"""


def _root(tmp_path, migration="無", arch=False):
    root = _case(tmp_path)
    (root / "project.yaml").write_text(f"project: {{project_type: standard, data_migration: {migration}}}\n", encoding="utf-8")
    if arch:
        (root / C.ARCH).parent.mkdir(parents=True, exist_ok=True)
        (root / C.ARCH).write_text(ARCH, encoding="utf-8")
    return root


def _items(root):
    return _plan(root)["wbs"]["items"]


def _keys(root):
    return [x["key"] for x in _items(root) if x.get("key")]


def _cat(root):
    return render_forms.load_catalog(root if (root / W.CATALOG).exists() else W.ROOT)[0]


def test_データ移行が無い案件の移行のフェーズに移行の文書と作業の行を置かない(tmp_path):
    root = _root(tmp_path)
    assert W.main(["from-catalog", "--root", str(root)]) == 0 and len(_keys(root)) == 0   # 書かなければ原本はそのまま
    assert W.main(["from-catalog", "--root", str(root), "--write"]) == 0
    keys = _keys(root)
    # 移行計画書は切り替えと戻しの章で残す。運用保守の文書（稼働の前に書く）も移行のフェーズに置く
    assert [k for k in keys if k.startswith("mig:")] == ["mig:DOC-P03", "mig:DOC-P06", "mig:DOC-O01", "mig:DOC-O02", "mig:DOC-O03", "mig:DOC-O11"]
    assert not any(d in k for k in keys for d in ("DOC-D04", "DOC-D10", "DOC-D27", "DOC-P04", "DOC-P07"))
    p03 = next(x for x in _items(root) if x.get("key") == "mig:DOC-P03")
    assert p03["deliverable"] == "DOC-P03（切り替え・切り戻し）" and "切り替え・切り戻し" in p03["task"]
    # 1 文書 1 行。要件定義の業務要件定義書だけ章の範囲で 2 行。行の手直し（deps）はしないので人の行はそのまま先頭
    assert "req:DOC-R01#1-2" in keys and "req:DOC-R01#3-7" in keys and "req:DOC-R12" in keys and "dd:DOC-D23" in keys
    assert _items(root)[0]["task"] == "受注の実装"
    r1 = next(x for x in _items(root) if x.get("key") == "req:DOC-R01#1-2")
    assert r1["deliverable"] == "DOC-R01 1〜2 章" and r1["from"] == "目録" and r1["phase"] == "1"
    # 社内の文書の行に客先の作業は付けない
    p90 = next(x for x in _items(root) if x.get("key") == "req:DOC-P90")
    assert not any(s.startswith("客先") for s in p90["steps"])
    # 二度目は足さない
    before = (root / W.PLAN).read_text(encoding="utf-8")
    assert W.main(["from-catalog", "--root", str(root), "--apply"]) == 0
    assert (root / W.PLAN).read_text(encoding="utf-8") == before


def test_データ移行が有れば移行の文書と照合とリハーサルの行を担当のチームつきで起こす(tmp_path):
    root = _root(tmp_path, "有")
    assert W.main(["from-catalog", "--root", str(root), "--write"]) == 0
    mig = {x["key"]: x for x in _items(root) if x.get("key", "").startswith("mig:")}
    assert set(mig) == {"mig:DOC-P06", "mig:DOC-P03", "mig:DOC-D04", "mig:DOC-D10", "mig:DOC-D27", "mig:DOC-T11", "mig:reconcile", "mig:rehearsal",
                        "mig:DOC-O01", "mig:DOC-O02", "mig:DOC-O03", "mig:DOC-O11"}
    assert mig["mig:DOC-P03"]["scope"] == "移行" and mig["mig:DOC-P03"]["by"]
    assert mig["mig:DOC-P03"]["deliverable"] == "DOC-P03"   # 節を絞らない案件は文書だけ


def test_サブシステムで分かれる文書は単位ごとに_1_行(tmp_path):
    root = _root(tmp_path, arch=True)
    rows = C.proposals(root, _plan(root), _cat(root))[0]
    r02 = {r["key"]: r for r in rows if "DOC-R02" in r["key"]}
    assert set(r02) == {"req:DOC-R02", "req:DOC-R02#SS-01", "req:DOC-R02#SS-02"}
    assert r02["req:DOC-R02#SS-02"]["deliverable"] == "DOC-R02（在庫）"
    assert W.main(["from-catalog", "--root", str(root), "--write"]) == 0
    assert not C.diff(root, _plan(root), _cat(root), rows)["add"]


def test_章の分け方は案件の_doc_rows_で変え_4_行以上は止める(tmp_path, capsys):
    root = _root(tmp_path)
    plan = _plan(root)
    plan["wbs"]["doc_rows"] = {"DOC-R01": [], "DOC-R04": ["1-2", "3", "4-5"]}
    keys = [r["key"] for r in C.proposals(root, plan, _cat(root))[0]]
    assert "req:DOC-R01" in keys and "req:DOC-R04#4-5" in keys
    plan["wbs"]["doc_rows"] = {"DOC-R01": ["1", "2", "3", "4"]}
    (root / W.PLAN).write_text(yaml.safe_dump(plan, allow_unicode=True), encoding="utf-8")
    assert W.main(["from-catalog", "--root", str(root)]) == 1
    assert "上限 3 行" in capsys.readouterr().out


def test_手で書いた行がある文書には足さない(tmp_path):
    root = _root(tmp_path)
    p = root / W.PLAN
    p.write_text(p.read_text(encoding="utf-8").replace(
        "  items:\n", "  items:\n    - {phase: \"1\", area: アプリ, scope: 受注, task: 業務要件, deliverable: 業務要件定義書（受注の章）}\n"),
        encoding="utf-8")
    assert W.main(["from-catalog", "--root", str(root), "--write"]) == 0
    assert not any("DOC-R01" in k for k in _keys(root))


def test_仮の_key_の行は目録の文書の_key_に引き継ぎ_実績があれば触らない(tmp_path):
    root = _root(tmp_path)
    assert W.main(["from-catalog", "--root", str(root), "--write"]) == 0
    p, n = root / W.PLAN, len(_keys(root))

    def old_key(extra=""):   # 目録に DOC-P06 が入る前に起こした行（仮の key）にする
        text, hit = re.subn(r"key: '?mig:DOC-P06'?,", f"key: mig:P06,{extra}", p.read_text(encoding="utf-8"))
        assert hit == 1
        p.write_text(text, encoding="utf-8")

    old_key()
    assert W.main(["from-catalog", "--root", str(root), "--write"]) == 0
    assert "mig:DOC-P06" in _keys(root) and "mig:P06" not in _keys(root) and len(_keys(root)) == n
    # 実績の入った行は key を変えない（重ねて足さない）
    old_key(" actual_start: 2027-09-01,")
    assert W.main(["from-catalog", "--root", str(root), "--write"]) == 0
    assert "mig:P06" in _keys(root) and "mig:DOC-P06" not in _keys(root) and len(_keys(root)) == n


def test_設計の原本の_1_件ごとの行ができたら目録の粗い行と置き換える(tmp_path):
    root = _root(tmp_path)
    assert W.main(["from-catalog", "--root", str(root), "--write"]) == 0
    assert "dd:DOC-D23" in _keys(root) and "bd:DOC-D01" in _keys(root)
    assert W.main(["from-design", "--root", str(root), "--write"]) == 0
    keys = _keys(root)
    assert "dd:DOC-D23" not in keys and any(k.startswith("dd:SC-") for k in keys)
    assert keys.count("bd:DOC-D01") == 1 and "bd:DOC-D11" in keys and keys.count("bd:DOC-D11") == 1
    # 目録をもう一度起こしても、粗い行は戻らない
    assert W.main(["from-catalog", "--root", str(root), "--write"]) == 0
    assert "dd:DOC-D23" not in _keys(root)


def test_作らないとした作業は行を起こさず_残った行は_W8(tmp_path):
    root = _root(tmp_path, "有")
    (root / "docs/00-project").mkdir(parents=True, exist_ok=True)
    (root / "docs/00-project/tailoring.yaml").write_text(
        "items: []\nactivities:\n  - {activity: 移行リハーサル, create: 作成しない, reason: 対象が少ない, rows: [mig:x-dry]}\n",
        encoding="utf-8")
    assert W.main(["from-catalog", "--root", str(root), "--write"]) == 0
    assert "mig:rehearsal" not in _keys(root) and "mig:reconcile" in _keys(root)
    plan = _plan(root)
    plan["wbs"]["items"] += [{"key": "mig:R1", "task": "移行のリハーサル", "deliverable": "1 回目"},
                             {"key": "mig:x-dry", "task": "予行", "deliverable": "予行の結果"}]
    got = [(c, m) for _, c, m in wbs_sheet.check_docs(plan, _cat(root), root)]
    assert [c for c, _ in got] == ["W8", "W8"] and all("移行リハーサル" in m for _, m in got)


def test_作らない文書と作業は設計の原本からの行にも出さない(tmp_path):
    root = _root(tmp_path)   # data_migration 無: 移行の設計の文書と照合・リハーサルは作らない
    (root / "docs/01-requirements/04-plan").mkdir(parents=True, exist_ok=True)
    (root / W.MIG_PLAN).write_text("rehearsals: [{name: 1 回目}]\n", encoding="utf-8")
    assert W.main(["from-design", "--root", str(root), "--write"]) == 0
    keys = _keys(root)
    assert not any(k.startswith("mig:R") or k.endswith(("DOC-D04", "DOC-D10")) for k in keys)


def test_手で足した章の行が_4_行以上なら_W10(tmp_path):
    root = _root(tmp_path)
    plan = {"wbs": {"items": [{"key": f"req:DOC-R01#{n}", "deliverable": f"DOC-R01 {n} 章"} for n in ("1", "2", "3-7")]}}   # 全部の章を覆う 3 行
    assert not [x for x in wbs_sheet.check_docs(plan, _cat(root), root) if x[1] == "W10"]
    plan["wbs"]["items"].append({"deliverable": "DOC-R01 4 章"})
    hit = [x for x in wbs_sheet.check_docs(plan, _cat(root), root) if x[1] == "W10"]
    assert len(hit) == 1 and "DOC-R01" in hit[0][2] and "4 行" in hit[0][2]


def test_要件定義の文書を業務ごとに分けた行は章の範囲でなくても数えて_W10(tmp_path):
    """backlog 341: R 系の文書は目次の章の範囲で最大 3 行（オーナー決定 2026-12-23）。業務ごとの行（「（受注の章）」）は章の範囲に
    読めないので、前は W7（中）だけで W10 が数えず、試しの案件で DOC-R01 が 5 行・DOC-R02 が 9 行のまま通っていた。"""
    root = _root(tmp_path)

    def w10(*delivs, phase="2"):
        plan = {"wbs": {"items": [{"phase": phase, "deliverable": d} if isinstance(d, str) else d for d in delivs]}}
        return [x for x in wbs_sheet.check_docs(plan, _cat(root), root) if x[1] == "W10"]

    biz = [f"業務要件定義書（{b}の章）" for b in ("受注", "出荷", "在庫", "請求", "回収")]
    hit = w10(*biz)
    assert len(hit) == 1 and hit[0][0] == "warn" and "DOC-R01" in hit[0][2] and "5 行" in hit[0][2]
    assert "章の範囲でない" in hit[0][2]
    # 2 行でも、章の範囲でない分け方が混じれば止める
    hit = w10("DOC-R01 1〜2 章", "業務要件定義書（受注の章）")
    assert len(hit) == 1 and "章の範囲でない" in hit[0][2] and "受注の章" in hit[0][2]
    # 章の範囲で 3 行まで・分けない 1 行は通す
    assert w10("DOC-R01 1〜2 章", "DOC-R01 3 章", "DOC-R01 4〜7 章") == []
    assert w10("DOC-R01") == [] and w10("業務要件定義書") == []
    # 業務の名前の行は 1 行でも止める（その業務の話は文書の色々な頁にまたがり、行ごとの担当の範囲が頁で切れない。オーナー 2026-12-24）
    hit = w10("業務要件定義書（受注の章）")
    assert len(hit) == 1 and "受注の章" in hit[0][2]
    # 行ごとの範囲は章の連続した範囲で、重ならず、全部の行で全部の章を覆う
    assert "章 3 がどの行にも無い" in w10("DOC-R01 1〜2 章", "DOC-R01 4〜7 章")[0][2]
    assert "章 3 が 2 つ以上の行に入っている" in w10("DOC-R01 1〜3 章", "DOC-R01 3〜7 章")[0][2]
    assert "章が続いていない行（1・3 章）" in w10("DOC-R01 1・3 章", "DOC-R01 2 章", "DOC-R01 4〜7 章")[0][2]
    # 章で切れば、その下の節も同じ行に入る（システム要件定義書の 2 章を指せば 2.1 も）
    assert w10("DOC-R02 1〜2 章", "DOC-R02 3〜7 章") == []
    assert "章 2.1 がどの行にも無い" not in str(w10("DOC-R02 1〜2 章", "DOC-R02 3〜7 章"))
    # 別のフェーズの行（要件の見直しなど）は別に数える
    assert w10({"phase": "2", "deliverable": "DOC-R01 1〜3 章"}, {"phase": "2", "deliverable": "DOC-R01 4〜7 章"},
               {"phase": "3", "deliverable": "DOC-R01 3 章"}) == []
    # 設計以降と計画の文書は前のまま（章の範囲で分けた行だけを数える）
    assert w10("DOC-P01", "DOC-P01", "DOC-P01", "DOC-P01") == []


def test_分かれるファイルと_WBS_の行が_1_対_1_でなければ_W11(tmp_path):
    root = _root(tmp_path, arch=True)
    cat = _cat(root)

    def w11(*delivs):
        plan = {"wbs": {"items": [{"deliverable": d} for d in delivs]}}
        return [x[2] for x in wbs_sheet.check_docs(plan, cat, root) if x[1] == "W11"]

    assert not w11("DOC-R02", "DOC-R02（受注）", "DOC-R02（在庫）")
    assert any("行が無い: 在庫" in m for m in w11("DOC-R02", "DOC-R02（受注）"))   # ファイルだけ
    assert any("「回収」が無い" in m for m in w11("DOC-R02（受注）", "DOC-R02（在庫）", "DOC-R02（回収）"))   # 行だけ
    assert any("2 行ある" in m for m in w11("DOC-R02（受注）", "DOC-R02（受注）", "DOC-R02（在庫）"))


def test_移行の行の担当は文書の作るチーム(tmp_path):
    root = _root(tmp_path, "有")
    plan = _plan(root)
    plan["team"] = [{"role": "開発側の要件定義チーム", "who": "SH-01"}, {"role": "開発側の設計チーム", "who": "SH-02"},
                    {"role": "開発側の実装チーム", "who": "SH-03"}, {"role": "開発側のインフラチーム", "who": "SH-04"}]
    by = {r["key"]: r.get("by") for r in C.proposals(root, plan, _cat(root))[0] if r["key"].startswith("mig:")}
    assert by["mig:DOC-D04"] == by["mig:DOC-D10"] == by["mig:DOC-D27"] == "SH-02"
    assert by["mig:DOC-P03"] == by["mig:DOC-P06"] == ["SH-01", "SH-04"]
    assert by["mig:rehearsal"] == "SH-03"


def test_要件定義でない文書の_wbs_rows_は使わず知らせる(tmp_path, capsys):
    root = _root(tmp_path)
    cat = _cat(root)
    next(d for d in cat["documents"] if d.get("id") == "DOC-P01")["wbs_rows"] = ["1", "2"]
    assert any("DOC-P01" in x for x in C.stray_rows(cat))
    assert [r["key"] for r in C.proposals(root, _plan(root), cat)[0] if "DOC-P01" in r["key"]] == ["req:DOC-P01"]
    assert C.stray_rows(_cat(root)) == []


def test_フェーズ完了台帳は要件定義でなく_PJ_管理の_1_行(tmp_path):
    root = _root(tmp_path)
    plan = _plan(root)
    plan["schedule"] = [*plan["schedule"], {"wbs": "9", "label": "プロジェクト管理", "start": "2027-03-01", "end": "2028-03-31"}]
    plan["team"] = [{"role": "開発側の PM", "who": "SH-01"}]
    rows = [r for r in C.proposals(root, plan, _cat(root))[0] if "DOC-P16" in r["key"]]
    assert len(rows) == 1 and rows[0]["key"] == "pm:DOC-P16"
    assert (rows[0]["phase"], rows[0]["area"], rows[0]["scope"], rows[0]["by"]) == ("9", "共通", "PJ 管理", "SH-01")


MIG_REQ = ("DOC-R14", "DOC-R05", "DOC-R06", "DOC-R15", "DOC-T05")


def _docs(rows):
    return {m[0] for r in rows if (m := re.search(r"DOC-[A-Z]\d+", r["key"]))}


def test_マイグレの文書の行は工程ごとに置き_現行を知る側の担当はマイグレのチーム(tmp_path):
    root = _root(tmp_path, "有")
    (root / "project.yaml").write_text("project: {project_type: migration, data_migration: 有}\n", encoding="utf-8")
    plan = _plan(root)
    plan["team"] = [*(plan.get("team") or []), {"role": "マイグレチーム", "who": "SH-90"}]
    rows = {r["key"]: r for r in C.proposals(root, plan, _cat(root))[0]}
    for did in MIG_REQ:
        assert f"req:{did}" in rows, did
    assert "bd:DOC-D05" in rows and "bd:DOC-D06" in rows and "mig:DOC-T11" in rows
    assert not any(d in k for k in rows for d in ("DOC-P17", "DOC-R16"))   # 台帳と、置き換えでない案件の Fit&Gap 表は置かない
    assert {rows[k]["by"] for k in ("req:DOC-R14", "req:DOC-R05", "bd:DOC-D05", "req:DOC-T05", "mig:DOC-T11")} == {"SH-90"}
    assert rows["req:DOC-R06"].get("by") != "SH-90" and rows["bd:DOC-D06"].get("by") != "SH-90"   # 要件定義・設計が主


def test_スクラッチの案件の_WBS_にはマイグレの文書を置かない(tmp_path):
    root = _root(tmp_path, "有")
    rows = C.proposals(root, _plan(root), _cat(root))[0]
    got = _docs(rows)
    assert not got & {"DOC-R05", "DOC-R06", "DOC-R14", "DOC-R15", "DOC-R16", "DOC-P17", "DOC-D05", "DOC-T05"}
    assert {"DOC-D06", "DOC-T11"} <= got   # データ移行があれば共通の部分で作る
