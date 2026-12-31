"""全体テスト計画・総合テストの観点・移行計画（tools/plan_docs.py）と、その図・HTML・スライド・Excel・検査（オーナー 2026-12-20）。"""
import copy
import re
from pathlib import Path

import pytest
import yaml

import diagrams as dg
import plan_docs as pd
from conftest import graded

ROOT = Path(__file__).resolve().parents[2]

LEVELS = [
    {"name": "単体テスト", "purpose": "部品が詳細設計のとおりに動くか", "scope": "全部品", "pairs_with": "詳細設計", "owner": "開発側の実装チーム",
     "entry": "部品を作り終えた", "exit": "単体テストの合格率 100%", "period": "2027-06〜08", "wbs": "4"},
    {"name": "結合テスト", "purpose": "画面・機能・外部 IF のつながり", "scope": "基本設計の全機能", "pairs_with": "基本設計", "owner": "開発側のテストの担当",
     "entry": "単体テストを終えた", "exit": "重大・高の不具合 0", "period": "2027-09", "wbs": "5.1"},
    {"name": "総合テスト", "purpose": "要件を満たすか", "scope": "業務要件と非機能要件", "pairs_with": "要件定義", "owner": "開発側のテストの担当",
     "entry": "結合テストを終えた", "exit": "全観点が合格", "period": "2027-10", "wbs": "5.2"},
    {"name": "受入テスト", "purpose": "業務で使えるか", "scope": "業務の通し", "pairs_with": "要件定義", "owner": "発注元の業務の担当",
     "entry": "総合テストを終えた", "exit": "発注元が承認した", "gate": "受入のフェーズゲート", "period": "2027-11", "wbs": "5.3"},
    {"name": "移行リハーサル", "purpose": "移行の手順が通るか", "scope": "全データ", "pairs_with": "移行計画", "owner": "開発側の移行の担当", "v": False,
     "entry": "移行のツールを作った", "exit": "件数と金額の差 0", "period": "2027-11〜12", "wbs": "6.3"},
]
TEST = {
    "meta": {"title": "全体テスト計画"},
    "policy": {"text": "下の段で見つけられる不具合は下の段で見つける", "principles": ["要件の ID で観点をつなぐ"]},
    "levels": LEVELS,
    "environments": [{"name": "試しの環境", "used_by": "結合テスト・総合テスト", "setup": "本番と同じ構成を小さく", "owner": "開発側の基盤の担当"}],
    "test_data": [{"what": "取引", "used_by": "総合テスト", "how": "本番の写しを個人情報を伏せて使う", "privacy": "担当者の名前と連絡先を伏せる"}],
    "automation": {"policy": "単体と API は毎回の変更で回す",
                   "layers": [{"layer": "単体", "level": "単体テスト", "tools": "pytest", "scope": "全部品", "run": "変更ごと"}]},
    "defects": {"tool": "課題の台帳", "flow": [{"step": "起票", "who": "見つけた人", "what": "台帳に起こす"}],
                "severity": [{"level": "重大", "definition": "業務が止まる", "fix_by": "当日"},
                             {"level": "低", "definition": "表示の揺れ", "fix_by": "稼働まで", "gate_rule": "通す"}]},
    "quality": {"targets": [{"level": "結合テスト", "metric": "不具合の密度", "target": "1 KLOC あたり 3〜6 件", "status": "仮"},
                            {"level": "総合テスト", "metric": "観点の合格率", "target": "100%", "basis": "要件定義の合意"}],
                "defect_rate": [{"level": "結合テスト", "rate": "5% 以内", "density": "1 機能あたり 1.0 件以内", "status": "仮"},
                                {"level": "総合テスト", "rate": "2% 以内", "density": "1 機能あたり 0.3 件以内", "basis": "自前の目安", "status": "仮"}],
                "pass_rate": {"target": "100%", "floor": "95%", "no_impact": ["低"]},
                "nonfunctional": [{"metric": "画面の応答の時間", "req": ["NF-01"]}, {"metric": "稼働率", "req": ["NF-03"]},
                                  {"metric": "バッチの処理の時間", "note": "夜間の処理が無い"}, {"metric": "計画停止", "note": "止めない"},
                                  {"metric": "再開までの時間（RTO）", "note": "試しなので置かない"},
                                  {"metric": "データを戻せる時点（RPO）", "note": "試しなので置かない"}]},
    "deliverables": [{"level": "単体テスト", "doc": "単体テスト仕様書", "made_in": "詳細設計", "author": "開発側の設計チーム"},
                     {"level": "結合テスト", "doc": "結合テスト仕様書", "made_in": "基本設計", "author": "開発側の設計チーム"},
                     {"level": "総合テスト", "doc": "総合テストの観点表", "made_in": "要件定義", "author": "要件定義チーム"}],
    "system_test": {"policy": "システムでやる要件ごとに観点を置く", "approach": ["業務の通しで確かめる"],
                    "viewpoints": [{"req": ["BR-001"], "viewpoint": "受注を登録できるか", "method": "注文を入れる", "criteria": "受注の一覧に出る"},
                                   {"req": "NF-01", "viewpoint": "応答の時間", "method": "負荷をかける", "criteria": "2 秒以内"},
                                   {"req": "NF-03", "viewpoint": "止まる時間", "method": "停止の時間を記録する", "criteria": "月 1 時間以内"}],
                    "not_tested": [{"req": "NF-02", "reason": "保守の契約で決める"}]},
}
MIG = {
    "meta": {"title": "移行計画"},
    "policy": {"from": "いまの販売管理", "to": "新しい販売管理", "approach": "一括", "parallel_run": "なし", "period": "2027-12〜2028-01",
               "downtime": "3 日", "text": "年始の休みに一度に切り替える", "reasons": ["二重入力を避ける"]},
    "targets": [{"kind": "データ", "what": "マスタと取引", "how": "取り出して変換し取り込む"},
                {"kind": "利用者", "what": "社内の利用者 150 名", "how": "操作の説明会を 2 回開く"}],
    "data_policy": "件数と金額で突き合わせる",
    "data": [{"name": "商品のマスタ", "source": "いまのパッケージ", "count": "45,000", "when": "先に移す", "transform": "分類の欄を足す",
              "cleansing": "販売をやめた商品は移さない", "verify": "件数の突き合わせ"}],
    "rehearsals": [{"name": "1 回目", "date": "2027-11-13", "scope": "全データ", "criteria": "件数の差の理由が分かる"}],
    "cutover": {"policy": "判断の時刻を 2 つ置く",
                "steps": [{"at": "2028-01-08 17:00", "what": "受注を止める", "who": "情報システム部"},
                          {"at": "2028-01-08 21:00", "what": "取り出しの判断", "who": "開発側の PM", "judge": True, "criteria": "取り出しが終わった"},
                          {"at": "2028-01-10 15:00", "what": "稼働の判断", "who": "情報システム部", "judge": True, "criteria": "差 0"}]},
    "fallback": {"deadline": "2028-01-10 15:00", "conditions": ["差が解けない"], "steps": [{"step": "1", "who": "開発側", "what": "いまのパッケージを戻す"}]},
    "team": {"roles": [{"role": "移行の責任者", "who": "情報システム部", "duty": "判断する"}],
             "contacts": [{"what": "判断の結果", "to": "全利用者", "means": "メール", "when": "判断の後 30 分以内"}]},
    "risks": [{"risk": "取り出しが遅れる", "impact": "稼働が遅れる", "response": "リハーサルで時間を測る"}],
    "after": [{"what": "1 週間の受注と請求", "how": "件数を比べる", "who": "経理", "when": "稼働の 1 週間後"}],
}
REQS = {"business-requirements": {"items": [{"id": "BR-001", "title": "受注を登録する", "system_scope": [{"by": "システム"}]},
                                            {"id": "BR-002", "title": "電話で受ける", "system_scope": [{"by": "人"}]}]},
        "nonfunctional-requirements": {"items": [{"id": "NF-01", "requirement": "画面の応答の時間", "target": "9 割が 2 秒以内"},
                                                 {"id": "NF-02", "requirement": "保守の期間"},
                                                 {"id": "NF-03", "requirement": "止まってよい時間", "target": "月 1 時間以内"}]}}


def _cl(kind):
    return pd.load_checklist(ROOT, kind)


def _codes(kind, doc, release=None, data=REQS, exists=True, level=None):
    out = graded(pd.check(kind, doc, release, _cl(kind), data, exists=exists), release)
    return [(lv, c, m) for lv, c, m in out if level is None or lv == level]


# ---------------------------------------------------------------- 検査（Z1・Z2・Z3）
def test_書けている計画は_Z1_Z2_Z3_の指摘が無い():
    assert _codes("test", TEST, "req") == []
    assert _codes("migration", MIG, "req") == []


def test_原本が無いと警告_要件の承認ではエラー():
    assert _codes("test", None, exists=False) == [("warn", "Z1", _codes("test", None, exists=False)[0][2])]
    assert [c[:2] for c in _codes("test", None, "req", exists=False)] == [("error", "Z1")]
    assert [c[:2] for c in _codes("migration", None, "req", exists=False)] == [("error", "Z3")]


def test_記載事項の空きは警告_要件の承認ではエラー():
    t = copy.deepcopy(TEST)
    del t["defects"]["severity"]
    t["levels"][1]["exit"] = ""
    w = _codes("test", t)
    assert any(c == "Z1" and "重要度と直す期限" in m for _, c, m in w) and all(lv == "warn" for lv, _, _ in w)
    assert any(c == "Z1" and "出る条件" in m for _, c, m in w)
    assert {lv for lv, _, _ in _codes("test", t, "req")} == {"error"}


def test_知らない項目と段の名前の無い行はエラー_標準の段の欠けは警告():
    t = copy.deepcopy(TEST)
    t["unknown_key"] = 1
    t["levels"] = [x for x in t["levels"] if x["name"] != "結合テスト"] + [{"purpose": "名前が無い"}]
    errs = [m for lv, c, m in _codes("test", t) if lv == "error"]
    assert any("unknown_key" in m for m in errs) and any("段の名前" in m for m in errs)
    assert any(lv == "warn" and "結合テスト が無い" in m for lv, _, m in _codes("test", t))


def test_結合テストの段は_内部結合と外部結合に分けて書いてもよい():
    """テストの段を内部結合テストと外部結合テストに分けた計画は、結合テストの段の欠けとして警告しない（2026-12-25）。"""
    t = copy.deepcopy(TEST)
    it = next(x for x in t["levels"] if x["name"] == "結合テスト")
    t["levels"] = [x for x in t["levels"] if x["name"] != "結合テスト"] + [{**it, "name": "内部結合テスト", "pairs_with": "詳細設計"},
                                                                       {**it, "name": "外部結合テスト", "pairs_with": "基本設計"}]
    assert not any("結合テスト が無い" in m or "結合テスト・" in m for _, _, m in _codes("test", t))
    t["levels"] = [x for x in t["levels"] if x["name"] != "外部結合テスト"]   # 片方だけなら、無い方を言う
    assert any(lv == "warn" and "外部結合テスト が無い" in m for lv, _, m in _codes("test", t))


def test_品質の目標の数値は根拠か仮が要る():
    t = copy.deepcopy(TEST)
    t["quality"]["targets"][0]["status"] = ""
    assert any(lv == "warn" and "根拠" in m for lv, _, m in _codes("test", t))
    assert not any("根拠" in m for _, _, m in _codes("test", TEST))


# ---------------------------------------------------------------- 品質の目標（障害の割合・合格率・非機能。Z4。オーナー 2026-12-20 昼）
def test_品質の目標の_3_つが無いと記載事項の空き_要件の承認ではエラー():
    t = copy.deepcopy(TEST)
    for k in ("defect_rate", "pass_rate", "nonfunctional"):
        del t["quality"][k]
    w = [m for lv, c, m in _codes("test", t) if c == "Z1"]
    assert any("障害の割合" in m for m in w) and any("合格率" in m for m in w) and any("非機能の品質" in m for m in w)
    assert {lv for lv, c, _ in _codes("test", t, "req") if c == "Z1"} == {"error"}
    assert not any(c == "Z4" and "が無い。書く所" in m for _, c, m in _codes("test", t))   # 記載事項（Z1）が言うので二重にしない
    old = {"items": [x for x in _cl("test")["items"] if not str(x.get("key", "")).startswith("quality.") or x["key"] == "quality.targets"]}
    z = [(lv, m) for lv, c, m in pd.check("test", t, None, old, REQS) if c == "Z4"]   # 案件の記載事項の写しが古いときは Z4 が言う
    assert len([m for _, m in z if "書く所" in m]) == 3 and {lv for lv, _ in z} == {"warn"}
    assert {lv for lv, c, _ in graded(pd.check("test", t, "req", old, REQS), "req") if c == "Z4"} == {"error"}


def test_障害の割合は結合と総合の段ごとに百分率の上限を置く():
    t = copy.deepcopy(TEST)
    t["quality"]["defect_rate"] = [{"level": "結合テスト", "rate": "少なめ", "status": "仮"}]
    z = [(lv, m) for lv, c, m in _codes("test", t) if c == "Z4"]
    assert any("総合テスト の行が無い" in m for _, m in z) and any("% の数値が無い" in m for _, m in z)
    assert any(lv == "warn" and "密度" in m for lv, m in z)
    assert any(lv == "error" and "総合テスト の行が無い" in m for lv, c, m in _codes("test", t, "req") if c == "Z4")
    t["quality"]["defect_rate"][0].update(rate="5% 以内", density="1 件", status="")
    assert any("根拠" in m for _, c, m in _codes("test", t) if c == "Z4")


def test_合格率は目標と最低ラインと業務に影響の無い重要度が要り_重要度の表と食い違わない():
    t = copy.deepcopy(TEST)
    t["quality"]["pass_rate"] = {"target": "95%", "floor": "100%", "no_impact": ["低"]}
    assert any(lv == "error" and "最低ライン" in m for lv, c, m in _codes("test", t) if c == "Z4")
    t["quality"]["pass_rate"] = {"target": "100%", "no_impact": []}
    z = [m for _, c, m in _codes("test", t) if c == "Z4"]
    assert any("最低ライン" in m for m in z) and any("業務に影響の無い不合格" in m for m in z)
    t["quality"]["pass_rate"] = {"target": "100%", "floor": "95%", "no_impact": ["軽微"]}
    assert any(lv == "error" and "軽微" in m for lv, c, m in _codes("test", t) if c == "Z4")
    t["quality"]["pass_rate"]["no_impact"] = ["重大"]
    t["defects"]["severity"][0]["gate_rule"] = "残っていればフェーズゲートを通さない"
    assert any(lv == "error" and "通さない" in m for lv, c, m in _codes("test", t) if c == "Z4")
    t = copy.deepcopy(TEST)
    t["defects"]["severity"].append({"level": "中", "definition": "代わりの手順がある", "gate_rule": "対処の日を決めていれば通す"})
    assert any(lv == "warn" and "「中」" in m for lv, c, m in _codes("test", t) if c == "Z4")


def test_フェーズゲートの判定は最低ライン以上でも業務に影響のある不合格を不合格にする():
    rows = pd.table_rows("test", "_pass_judge", TEST)
    assert [r["_judge"] for r in rows] == ["合格", "不合格", "合格（条件つき）", "不合格"]
    assert "業務に影響のある不合格" in rows[1]["_case"] and "95%" in rows[1]["_case"]
    rule = {r["_item"]: r["_text"] for r in pd.table_rows("test", "_pass_rule", TEST)}
    assert rule["目標と最低ライン"] == "目標 100%・最低ライン 95%" and "「低」（表示の揺れ）" in rule["業務に影響の無い不合格"]
    assert "計画したテストケース" in rule["合格率の数え方"]
    cnt = pd.table_rows("test", "_defect_count", TEST)
    assert [r["_what"] for r in cnt] == ["障害の割合", "障害の密度"] and "機能の数" in cnt[1]["_den"]


def test_非機能の品質は要件の目標を引き_観点表の行につなぎ_要件に無い指標を出す():
    rows = pd.nf_rows(TEST, REQS)
    by = {r["_metric"]: r for r in rows}
    assert by["画面の応答の時間"]["_target"] == "9 割が 2 秒以内" and by["画面の応答の時間"]["_vp"] == "No.2"
    assert by["稼働率"]["_req"] == "止まってよい時間" and by["稼働率"]["_vp"] == "No.3"
    assert by["バッチの処理の時間"]["_req"] == pd.NO_REQ
    assert not any(c == "Z4" for _, c, _ in _codes("test", TEST))   # 要件に無い指標でも理由（注）があれば言わない
    t = copy.deepcopy(TEST)
    t["quality"]["nonfunctional"] = [{"metric": "画面の応答の時間", "req": ["NF-09"]}, {"metric": "稼働率"}]
    z = [(lv, m) for lv, c, m in _codes("test", t) if c == "Z4"]
    assert any(lv == "error" and "NF-09" in m for lv, m in z)
    assert any(lv == "warn" and "「稼働率」が要件に無い" in m for lv, m in z)
    assert any(lv == "warn" and "「計画停止」が無い" in m for lv, m in z)
    rows = pd.nf_rows(t, REQS)
    assert any(r["_metric"] == "データを戻せる時点（RPO）" and r["_req"] == pd.NO_REQ for r in rows)
    t = copy.deepcopy(TEST)
    t["system_test"]["viewpoints"] = t["system_test"]["viewpoints"][:2]   # NF-03 の観点を外す
    assert any("観点が無い" in m for _, c, m in _codes("test", t) if c == "Z4")


def test_PJ_計画書の品質の注は全体テスト計画書の品質の目標を要約して指す():
    note = pd.quality_note(TEST, REQS)
    assert "全体テスト計画書（DOC-T01）" in note and "最低ライン 95%" in note and "結合テスト 5% 以内" in note
    assert "画面の応答の時間（9 割が 2 秒以内）" in note
    assert pd.quality_note({}, REQS) == "" and pd.quality_note(None) == ""
    summ = {r["_item"]: r["_text"] for r in pd.quality_summary({"quality": {"targets": []}})}
    assert set(summ.values()) == {"まだ書いていない"}


def test_総合テストの観点は要件の_ID_でつなぐ_Z2():
    t = copy.deepcopy(TEST)
    t["system_test"]["viewpoints"].append({"req": ["BR-999"], "viewpoint": "x", "criteria": "y"})
    assert any(lv == "error" and c == "Z2" and "BR-999" in m for lv, c, m in _codes("test", t))
    t = copy.deepcopy(TEST)
    t["system_test"]["viewpoints"] = t["system_test"]["viewpoints"][1:]   # BR-001 の観点を外す
    assert any(c == "Z2" and "受注を登録する" not in m and "BR-001" in m for _, c, m in _codes("test", t))
    t["system_test"]["not_tested"].append({"req": "BR-001"})   # 理由の無い行は数えず、理由が無いことを指摘する
    msgs = [m for _, c, m in _codes("test", t) if c == "Z2"]
    assert any("BR-001" in m and "理由" in m for m in msgs) and any("観点の無い業務要件" in m for m in msgs)
    # 人がやる業務要件（BR-002）は数えない
    assert not any("BR-002" in m for _, _, m in _codes("test", TEST))


def test_移行の切り替えは時刻の順と判断の段が要る_Z3():
    m = copy.deepcopy(MIG)
    m["cutover"]["steps"][1]["at"] = "2028-01-07 09:00"
    assert any(lv == "error" and "前の段より前" in x for lv, _, x in _codes("migration", m))
    m = copy.deepcopy(MIG)
    for s in m["cutover"]["steps"]:
        s.pop("judge", None)
    assert any("判断する段" in x for _, _, x in _codes("migration", m))
    m = copy.deepcopy(MIG)
    m["cutover"]["steps"][2]["criteria"] = ""
    assert any("判断の基準" in x for _, _, x in _codes("migration", m))
    m = copy.deepcopy(MIG)
    m["policy"]["approach"] = "ビッグバン"
    assert any(lv == "warn" and "一括・段階" in x for lv, _, x in _codes("migration", m))


def test_記載事項の一覧の_key_は原本の項目を指す():
    for kind in ("test", "migration"):
        cl = _cl(kind)
        assert cl["items"], kind
        tops = {it["key"].split(".")[0] for it in cl["items"] if it.get("key")}
        assert tops <= pd.KINDS[kind]["keys"], tops - pd.KINDS[kind]["keys"]


def test_移行の記載事項は非機能要求グレードの移行性の項目と突き合わせた():
    grade = yaml.safe_load((ROOT / "templates/checklists/ipa-nfr-grade-2018.yaml").read_text(encoding="utf-8"))
    ids = {it["id"] for it in grade["items"]}
    used = {x for it in _cl("migration")["items"] for x in it.get("nfr", [])}
    assert used <= ids and len(used) >= 15


# ---------------------------------------------------------------- 図
def test_V_字は左の工程と右の段を対にし_移行リハーサルは入れない():
    m = pd.v_model(TEST)
    assert [r["left"] for r in m["rows"]] == ["要件定義", "基本設計", "詳細設計"]
    assert m["rows"][0]["right"] == ["総合テスト", "受入テスト"]
    assert "総合テストの観点表" in m["rows"][0]["spec"] and "結合テスト仕様書" in m["rows"][1]["spec"]
    assert all("移行リハーサル" not in r["right"] for r in m["rows"])


@pytest.mark.parametrize("kind,data", [("v_model", {"test-plan": TEST}), ("migration", {"migration-plan": MIG}),
                                       ("cutover", {"migration-plan": MIG})])
def test_図は省かず描ける(kind, data):
    svg = dg.render_figure(kind, data, doc_id="DOC-X")
    assert "fig-missing" not in svg and "…" not in svg and "<svg" in svg
    assert dg.render_figure(kind, {}, doc_id="DOC-X").count("fig-missing") >= 1


def test_切り替えの図は判断の時刻をひし形で描く():
    steps = pd.cutover_model(MIG)
    assert [s["judge"] for s in steps] == [False, True, True]
    svg = dg.render_figure("cutover", {"migration-plan": MIG}, doc_id="DOC-P03")
    assert svg.count("21:00（判断）") == 1 and "17:00" in svg


# ---------------------------------------------------------------- HTML（人が読む面に原本の項目名を出さない）
def test_HTML_の節は文と表で_原本の項目名を出さない():
    import html as H

    def table(rows):   # render.py の table と同じ形（行は {列名: 値}）
        cols = list(rows[0]) if rows else []
        return ("<table>" + "".join(f"<th>{c}</th>" for c in cols)
                + "".join("<tr>" + "".join(f"<td>{r[c]}</td>" for c in cols) + "</tr>" for r in rows) + "</table>")
    for kind, doc, sections in (("test", TEST, [s["key"] for s in pd.TEST_SECTIONS]), ("migration", MIG, [s["key"] for s in pd.MIG_SECTIONS])):
        out = pd.section_html(kind, doc, H.escape, table, figure=lambda k: f'<figure data-k="{k}"></figure>', part={"sections": sections},
                              data=REQS)
        text = re.sub(r"<[^>]+>", " ", out)
        for key in ("viewpoints", "pairs_with", "not_tested", "cutover", "fallback", "judge", "yaml", "defect_rate", "pass_rate", "no_impact",
                    "nonfunctional", "when_over"):
            assert key not in text, (kind, key)
        assert "…" not in text
        if kind == "test":
            assert "テストの段" in text and '<figure data-k="v_model">' in out and "総合テストで確かめない要件" in text
        else:
            assert '<figure data-k="migration">' in out and '<figure data-k="cutover">' in out and "判断" in text


def test_観点表の節は要件の名前を主に_ID_を右に置く():
    import html as H
    out = pd.section_html("test", TEST, H.escape, lambda rows: repr(rows), part={"plan_view": "viewpoints"}, data=REQS)
    assert "受注を登録する" in out and "要件の ID" in out and "'No': '2'" in out   # 非機能の品質の表が No で指す


# ---------------------------------------------------------------- 目録・スライド・Excel
def test_目録の文書は要件定義で承認し_図の列も作る工程の要件定義():
    cat = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    docs = {d["id"]: d for d in cat["documents"]}
    for i in ("DOC-T01", "DOC-T02", "DOC-P03"):
        d = docs[i]
        assert d["stage"] == "要件定義" and d["purpose"] and d["readers"], i
        assert all(p.get("lead") for p in d["parts"]), i
    assert docs["DOC-T01"]["phase"] == docs["DOC-P03"]["phase"] == "要件定義"   # 図の列は作る工程（親の決定 104。前はテスト・移行）
    assert set(docs["DOC-T01"]["formats"]) == {"html", "pptx"} and set(docs["DOC-P03"]["formats"]) == {"html", "pptx"}
    assert docs["DOC-T02"]["xlsx"] == "test_viewpoints"
    assert {"test-plan.yaml", "migration-plan.yaml"} <= set(cat["layout"]["docs/01-requirements"]["04-plan"])


def _case(tmp_path):
    root = tmp_path / "case"
    files = {"project.yaml": {"project": {"name": "T"}},
             pd.TEST_FILE: TEST, pd.MIG_FILE: MIG,
             "docs/01-requirements/02-business/business-requirements.yaml": REQS["business-requirements"],
             "docs/01-requirements/03-system/nonfunctional-requirements.yaml": REQS["nonfunctional-requirements"]}
    for rel, data in files.items():
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return root


@pytest.mark.parametrize("tmpl,checklist,fig_shape", [("t01.yaml", "test-plan.yaml", "V 字の工程"),
                                                      ("p03.yaml", "migration-plan.yaml", "判断の時刻")])
def test_スライドは崩れず_記載事項を残り_0_で受け持ち_文の無い枚は要点の文を待つ続きの枚だけ(tmp_path, tmpl, checklist, fig_shape):
    pytest.importorskip("pptx")
    import render_slides as rs
    from pptx import Presentation
    root = _case(tmp_path)
    res = rs.build(root, tmp_path / "out" / tmpl.replace(".yaml", ".pptx"), rs.SLIDES_DIR / tmpl, office_fit="off")
    assert res["issues"] == [], res["issues"][:3]
    assert res["coverage"][checklist]["missing"] == []
    prs = Presentation(res["path"])
    assert rs.toc_mismatches(prs) == [] and {w["slide"] for w in rs.bare_slides(prs)} <= {n for n, _ in res["points"]["empty"]}
    names = {sh.name.split(":")[0] for s in prs.slides for sh in s.shapes}
    assert fig_shape in names
    texts = " ".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    assert "…" not in texts and ".yaml" not in texts


def test_総合テストの観点表の_Excel_は観点を_1_行ずつ_要件の_ID_を右の列に(tmp_path):
    pytest.importorskip("openpyxl")
    import test_sheet
    from openpyxl import load_workbook
    p = tmp_path / "t11.xlsx"
    w = test_sheet.build({"test-plan": TEST, **REQS}, p, "2026-12-20")
    assert p.exists(), w
    wb = load_workbook(p)
    ws = wb["総合テストの観点"]
    head = [c.value for c in next(ws.iter_rows(min_row=1, max_row=ws.max_row)) if c.value]
    rows = [[c.value for c in r] for r in ws.iter_rows()]
    flat = [str(v) for r in rows for v in r if v is not None]
    assert "受注を登録する" in flat and "BR-001" in flat
    assert any("要件の ID" in str(v) for r in rows for v in r), head
    assert "要件ごとの数" in wb.sheetnames
    assert test_sheet.build({"test-plan": {}}, tmp_path / "none.xlsx") and not (tmp_path / "none.xlsx").exists()
