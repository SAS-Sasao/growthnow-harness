#!/usr/bin/env python3
"""plan_docs — 要件定義チームが作る全体テスト計画・総合テスト計画・移行計画を、文と表の並びにする（オーナー 2026-12-20）。

原本（形は req-docs の schemas.md「全体テスト計画と移行計画」）:
  docs/01-requirements/04-plan/test-plan.yaml       全体テスト計画書（DOC-T01）と総合テストの観点表（DOC-T02）の元
  docs/01-requirements/04-plan/migration-plan.yaml  移行計画書（DOC-P03）の元

テストの文書は V 字で上流から作る: 要件定義で全体テスト計画と総合テスト計画（観点と合否の基準）、基本設計で内部結合・外部結合テスト仕様書、
詳細設計で単体テスト仕様書。全体テスト計画の levels（テストの段）が V 字の右側で、pairs_with が対になる左側の工程。

人が読む面（HTML・PowerPoint・Excel）には項目名（YAML の名前）を出さない。各節は「何を決めるか・どう読むか」の文＋方針の文＋表で組む。
図: V 字（v_model）・移行の全体像（migration）・切り替えのタイムライン（cutover）。HTML は tools/diagrams.py、PowerPoint は図形。

記載事項の網羅は templates/checklists/test-plan.yaml・migration-plan.yaml。各項目の key が原本のどこに書くかを持ち、
spec_check の Z1（全体テスト計画）・Z3（移行計画）が空の項目を見る（警告）。
Z2 は総合テストの観点と要件のつながり（観点の無い要件・知らない要件を指す観点）。
Z4 は品質の目標の中身（障害の割合の段と %・テストの合格率の目標と最低ラインと業務に影響の無い重要度・非機能の指標と要件のつながり）。

使い方（手元で中身を見る）:
  python tools/plan_docs.py --root . test        # 全体テスト計画の節ごとの文と表を Markdown で出す
  python tools/plan_docs.py --root . migration   # 移行計画
  python tools/plan_docs.py --root . --check     # spec_check の Z1〜Z3 と同じ検査だけ
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

import mig_design as MD  # 移行設計書（DOC-D04）の節と検査（同じ tools/ の下）
import source_yaml as yaml

TEST_FILE = "docs/01-requirements/04-plan/test-plan.yaml"
MIG_FILE = "docs/01-requirements/04-plan/migration-plan.yaml"
PLAN_FILE = "docs/01-requirements/04-plan/plan.yaml"

# テストの段・V 字の工程はフェーズの原本（目録の legend.phases。tools/wbs_phases.py）から読む
import wbs_phases as WPH  # noqa: E402

V_BOTTOM = "実装"
V_TOP = "要求の定義"   # V 字の一番上（発注元の要求。フェーズの原本の外）
FIRST_PHASE = "要件定義"
DEV_SIDE = "開発側"


def _phases() -> list[dict]:
    """原本のフェーズ（WBS で束ねる相手を外す。テストの段では単体テストも 1 つの段）。"""
    return [{**p, "wbs_group": ""} for p in WPH.load_phases()]


def v_left() -> list[str]:
    """V 字の左側の工程の並び（上から）: 要求の定義・要件定義から実装の前まで。levels の pairs_with はこのどれかか、案件の言い方（並びの外は最後に足す）。"""
    names = WPH.targets(_phases())
    return [V_TOP] + names[names.index(FIRST_PHASE):names.index(V_BOTTOM)]


def std_levels() -> list[str]:
    """これが欠けると Z1 の警告（無くてよい理由はその段の行に書く）: 原本のテストの段の全部。"""
    return [p["name"] for p in _phases() if p.get("test")]


def rate_levels() -> list[str]:
    """障害の割合と合格率で判定する段（levels にあって defect_rate に無いと Z4 の警告）: 開発側が行う、単体テストより後の段。
    品質の目標（オーナー 2026-12-20 昼）: 障害の割合・テストの合格率・非機能の品質。spec_check の Z4 が中身を見る。"""
    return [p["name"] for p in WPH.load_phases() if p.get("test") and not p.get("wbs_group") and s_(p.get("actor")) == DEV_SIDE]


def level_kinds(name) -> list[str]:
    """段の名前 → 原本のテストの段（「結合テスト」は内部結合テストと外部結合テストの両方）。"""
    return [k for k in WPH.match(name, _phases()) if k in std_levels()]


def s_(v) -> str:
    return "" if v is None else str(v).strip()


V_LEFT = v_left()
STD_LEVELS = tuple(std_levels())
RATE_LEVELS = tuple(rate_levels())
DEFAULT_COUNT = [
    {"metric": "障害の割合", "numerator": "その段で見つけた障害の件数（障害として数えるもの。テストの誤り・操作の誤り・仕様どおり・再現しないと分かったものは除く）",
     "denominator": "その段で実行したテストケースの数", "unit": "%（件数 ÷ ケースの数 × 100）"},
    {"metric": "障害の密度", "numerator": "同じ（その段で見つけた障害の件数）", "denominator": "機能の数（機能要件の件数。見積と同じ物差し）",
     "unit": "件／機能"},
]
DEFAULT_PASS_COUNT = "合格したテストケースの数 ÷ 計画したテストケースの数（実行していないもの・保留は合格に数えない）"
# 非機能の品質で必ず見る指標（名前, 原本の指標の名前に当てる式）。当てる順は表の順と別（計画停止を稼働率より先に当てる）
NF_METRICS = [("画面の応答の時間", r"応答"), ("バッチの処理の時間", r"バッチ|締め|夜間|一括の処理"), ("稼働率", r"稼働率|SLA|止まってよい|止まる時間"),
              ("計画停止", r"計画停止|計画の停止"), ("再開までの時間（RTO）", r"RTO|再開"), ("データを戻せる時点（RPO）", r"RPO|戻せる")]
NF_MATCH_ORDER = [3, 4, 5, 0, 1, 2]
NO_REQ = "要件に無い"
CUTOVER_AT = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:[ T](\d{1,2}):(\d{2}))?")

# 節: {key, title, read（何を決めるか・どう読むか）, texts: [(パス, 小見出し)], lists: [(パス, 小見出し)],
#       tables: [(パス, 小見出し, [(列のキー, 列名)])], figure}。パスは原本の中の場所（. でたどる）。_ で始まる表は組み立てた行
TEST_SECTIONS: list[dict] = [
    {"key": "policy", "title": "テストの全体方針",
     "read": "何を確かめるためにテストをし、どの順で確かめるかの考え方を決める。下の段で見つけられる不具合は下の段で見つけ、上の段は業務と要件の確かめに使う",
     "texts": [("policy.text", None)], "lists": [("policy.principles", "守ること")], "tables": []},
    {"key": "levels", "title": "テストの段と V 字",
     "read": "テストの段ごとに、何を確かめ、どこまでを対象にし、誰が受け持つかを決める。図は V 字で、左の工程で作った文書を右の段で確かめる",
     "texts": [], "lists": [],
     "tables": [("levels", "テストの段", [("name", "段"), ("purpose", "目的"), ("scope", "範囲"), ("pairs_with", "対になる工程"),
                                          ("owner", "担当"), ("approver", "結果を承認する人")])],
     "figure": "v_model"},
    {"key": "criteria", "title": "入る条件と出る条件",
     "read": "各段を始めてよい条件と、終えてよい条件を決める。出る条件は、表の右の列のフェーズゲートで確かめる",
     "texts": [], "lists": [],
     "tables": [("levels", "入る条件と出る条件", [("name", "段"), ("entry", "入る条件"), ("exit", "出る条件"), ("gate", "確かめるフェーズゲート")])]},
    {"key": "environments", "title": "環境とテストのデータ",
     "read": "どの段をどの環境で行い、テストのデータをどう作るかを決める。本番のデータを使うときは個人情報の扱いを表の右の列で確かめる",
     "texts": [], "lists": [],
     "tables": [("environments", "環境", [("name", "環境"), ("used_by", "使う段"), ("setup", "構成"), ("owner", "用意する人")]),
                ("test_data", "テストのデータ", [("what", "データ"), ("used_by", "使う段"), ("how", "作り方"), ("privacy", "個人情報の扱い")])]},
    {"key": "automation", "title": "道具と自動化",
     "read": "どの段のどこまでを自動で回し、何を手で確かめるかを決める。表の層は、開発の BDD のループ（単体・API・E2E）の層に当たる",
     "texts": [("automation.policy", None)], "lists": [],
     "tables": [("automation.layers", "自動化の層", [("layer", "層"), ("level", "当たる段"), ("tools", "道具"), ("scope", "自動化の範囲"),
                                                   ("run", "回すとき")])]},
    {"key": "defects", "title": "不具合の管理",
     "read": "見つけた不具合をどこに起票し、誰がどの順に閉じるか、重要度ごとにいつまでに直すかを決める",
     "texts": [("defects.policy", None), ("defects.tool", "起票の場所")], "lists": [],
     "tables": [("defects.flow", "起票から完了まで", [("step", "段"), ("who", "誰が"), ("what", "すること"), ("within", "期限")]),
                ("defects.severity", "重要度と直す期限", [("level", "重要度"), ("definition", "当てはまるもの"), ("fix_by", "直す期限"),
                                                     ("gate_rule", "フェーズゲートでの扱い")])]},
    {"key": "quality", "title": "品質の目標",
     "read": "テストが十分かを何で判定するかを決める。障害の割合・テストの合格率・非機能の品質は次の 3 つの節で決め、ここには段ごとのそのほかの指標を置く。"
             "数値の目安は根拠の列に出典を書き、出典の無いものは「仮」として案件の実績で見直す",
     "texts": [("quality.policy", None)], "lists": [],
     "tables": [("_quality_summary", "3 つの指標の要約", [("_item", "指標"), ("_text", "目標"), ("_where", "決める節")]),
                ("quality.targets", "段ごとのそのほかの指標", [("level", "段"), ("metric", "指標"), ("target", "目標"), ("basis", "根拠"),
                                                         ("status", "確度")])]},
    {"key": "defect_rate", "title": "障害の割合と密度",
     "read": "結合テストと総合テストで、見つかった障害がどれだけ多ければ品質が足りないと見るかを決める。上の表で何を何で割るかを確かめ、"
             "下の表で段ごとの上限を読む。上限を超えた段は、終える前に原因を調べ、テストを足すか作り直すかを決める",
     "texts": [], "lists": [],
     "tables": [("_defect_count", "数え方", [("_what", "指標"), ("_num", "分子（数えるもの）"), ("_den", "分母（割るもの）"), ("_unit", "単位")]),
                ("quality.defect_rate", "段ごとの上限", [("level", "段"), ("rate", "障害の割合の上限"), ("density", "密度の上限"),
                                                     ("when_over", "超えたとき"), ("basis", "根拠"), ("status", "確度")])]},
    {"key": "pass_rate", "title": "テストの合格率とフェーズゲートの判定",
     "read": "結合テストと総合テストを終えてよいかを、テストケースの合格率で判定する。目標は 100% で、最低ラインを下回れば終えない。"
             "最低ライン以上でも、業務に影響のある不合格が 1 件でも残れば終えない。下の表の上から順に当てはめる",
     "texts": [("quality.pass_rate.policy", None)], "lists": [],
     "tables": [("_pass_rule", "目標と最低ライン", [("_item", "項目"), ("_text", "内容")]),
                ("_pass_judge", "フェーズゲートでの判定", [("_case", "結果"), ("_judge", "判定"), ("_then", "その後")])]},
    {"key": "nf_quality", "title": "非機能の品質",
     "read": "性能と稼働の品質を、どの指標で測り、どの値を目標にするかを示す。目標は非機能要件の値をそのまま使い、右の列で総合テストの観点表のどの行で"
             "確かめるかをつなぐ。要件の列が「要件に無い」の指標は、非機能要件に足すか、要らない理由を注に書く",
     "texts": [], "lists": [],
     "tables": [("_nf_quality", "性能と稼働の指標", [("_metric", "指標"), ("_req", "要件"), ("_target", "目標"), ("_level", "測る段"),
                                                ("_vp", "総合テストの観点表"), ("note", "注"), ("_ids", "要件の ID")])]},
    {"key": "schedule", "title": "日程",
     "read": "各段をいつ行うかを、大日程と WBS の作業につなげて示す。日程を変えるときは WBS の側を直す",
     "texts": [], "lists": [],
     "tables": [("levels", "段ごとの日程", [("name", "段"), ("period", "期間"), ("wbs", "WBS の作業"), ("gate", "終わりのフェーズゲート")])]},
    {"key": "deliverables", "title": "成果物",
     "read": "どの段でどの仕様書と報告書を、どの工程で誰が作るかを決める。テストの仕様書は V 字の左の工程で作る",
     "texts": [], "lists": [],
     "tables": [("deliverables", "テストの成果物", [("level", "段"), ("doc", "文書"), ("made_in", "作る工程"), ("author", "書く人"),
                                                ("approver", "承認する人")])]},
    {"key": "system_test", "title": "総合テスト計画",
     "read": "総合テストで、業務要件と非機能要件のそれぞれを何の観点で確かめ、何をもって合格とするかを決める。観点の全件は総合テストの観点表（Excel）にある",
     "texts": [("system_test.policy", None)], "lists": [("system_test.approach", "進め方")],
     "tables": [("_st_summary", "要件ごとの観点の数", [("_kind", "要件の種類"), ("_reqs", "要件の数"), ("_points", "観点の数"),
                                                     ("_missing", "観点の無い要件")]),
                ("_not_tested", "総合テストで確かめない要件", [("_req", "要件"), ("reason", "理由"), ("_id", "要件の ID")])]},
]

MIG_SECTIONS: list[dict] = [
    {"key": "policy", "title": "移行の方針",
     "read": "いまのシステムから新しいシステムへ、一度に切り替えるか段階に分けるか、並行して動かすかを決める。表は方式と、止めてよい時間の前提",
     "texts": [("policy.text", None)], "lists": [("policy.reasons", "この方式にする理由")],
     "tables": [("_policy", "移行の方式", [("_item", "項目"), ("_text", "内容")])]},
    {"key": "targets", "title": "移行の対象",
     "read": "移すものを、データ・業務・システム・利用者の 4 つに分けて決める。図で全体の流れをつかみ、表で対象ごとの移し方を確かめる",
     "texts": [], "lists": [],
     "tables": [("targets", "移行の対象", [("kind", "区分"), ("what", "対象"), ("how", "移し方"), ("note", "注")])],
     "figure": "migration"},
    {"key": "data", "title": "データ移行",
     "read": "移すデータごとに、移行元・件数・いつ移すか、変換・クレンジング・検証の方法を決める。上の表で量をつかみ、下の表で確かめ方を見る",
     "texts": [("data_policy", None)], "lists": [],
     "tables": [("data", "移すデータと件数", [("name", "データ"), ("source", "移行元"), ("count", "件数"), ("when", "いつ移す"), ("owner", "取り出す人"),
                                         ("id", "ID")]),
                ("data", "変換・クレンジング・検証", [("name", "データ"), ("transform", "変換"), ("cleansing", "クレンジング"),
                                                ("verify", "検証の方法")])]},
    {"key": "rehearsals", "title": "移行リハーサル",
     "read": "本番の前に移行を何回通し、それぞれで何を確かめるかを決める。合格の基準に届かなければ次の回で直す",
     "texts": [], "lists": [],
     "tables": [("rehearsals", "移行リハーサル", [("name", "回"), ("date", "日"), ("scope", "範囲"), ("purpose", "確かめること"),
                                              ("criteria", "合格の基準")])]},
    {"key": "cutover", "title": "切り替えの手順と日程",
     "read": "切り替えの当日に、いつ・誰が・何をするかと、続けるか戻すかを判断する時刻を決める。図は時刻の順で、ひし形が判断の時刻",
     "texts": [("cutover.policy", None)], "lists": [],
     "tables": [("cutover.steps", "切り替えのタイムライン", [("at", "時刻"), ("what", "すること"), ("who", "誰が"), ("_judge", "判断"),
                                                       ("criteria", "判断の基準")])],
     "figure": "cutover"},
    {"key": "fallback", "title": "切り戻し",
     "read": "切り替えがうまく行かないとき、どの条件で、いつまでに、どの手順でいまのシステムに戻すかを決める",
     "texts": [("fallback.policy", None), ("fallback.deadline", "戻す判断の期限")], "lists": [("fallback.conditions", "戻す条件")],
     "tables": [("fallback.steps", "切り戻しの手順", [("step", "段"), ("who", "誰が"), ("what", "すること"), ("within", "時間")])]},
    {"key": "team", "title": "体制と連絡",
     "read": "移行の当日とリハーサルで、誰が何を受け持ち、何を誰へどの手段で知らせるかを決める",
     "texts": [], "lists": [],
     "tables": [("team.roles", "移行の体制", [("role", "役割"), ("who", "誰"), ("duty", "受け持つこと")]),
                ("team.contacts", "連絡", [("what", "何を"), ("to", "誰へ"), ("means", "手段"), ("when", "いつ")])]},
    {"key": "risks", "title": "リスクと対策",
     "read": "移行で起こりうることと、その対策を決める。影響の大きいものから読む",
     "texts": [], "lists": [],
     "tables": [("risks", "移行のリスク", [("risk", "リスク"), ("impact", "影響"), ("response", "対策"), ("owner", "持ち主")])]},
    {"key": "after", "title": "移行の後の確かめ",
     "read": "切り替えた後に、何を・どう・誰が・いつ確かめて、移行を終えたとするかを決める",
     "texts": [], "lists": [],
     "tables": [("after", "移行の後の確かめ", [("what", "確かめること"), ("how", "確かめ方"), ("who", "誰が"), ("when", "いつ")])]},
]

KINDS = {
    "test": {"file": TEST_FILE, "stem": "test-plan", "title": "全体テスト計画", "sections": TEST_SECTIONS,
             "checklist": "templates/checklists/test-plan.yaml", "code": "Z1",
             "keys": {"meta", "policy", "levels", "environments", "test_data", "automation", "defects", "quality", "deliverables",
                      "system_test"}},
    "migration": {"file": MIG_FILE, "stem": "migration-plan", "title": "移行計画", "sections": MIG_SECTIONS,
                  "checklist": "templates/checklists/migration-plan.yaml", "code": "Z3",
                  "keys": {"meta", "policy", "targets", "data_policy", "data", "rehearsals", "cutover", "fallback", "team", "risks",
                           "after"}},
    "migdesign": MD.KIND,   # 移行設計書（DOC-D04。設計チーム。tools/mig_design.py）
}
FILE_KIND = {pathlib.PurePosixPath(v["file"]).name: k for k, v in KINDS.items()}
TITLES = {k: {s["key"]: s["title"] for s in v["sections"]} for k, v in KINDS.items()}
TITLES_TEST = TITLES["test"]
PERSON_COLS = {"who", "owner", "author", "approver", "to"}   # 人の列（表の升では呼び名にする）
ID_COLS = {"要件の ID", "ID"}   # ID だけの列。HTML と Excel は右の細い列に出し、スライドは要件の名前の列だけにする（名前に置き換わって重なるため）


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def empty(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or v == [] or v == {}


def _rows(v) -> list[dict]:
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _join(v) -> str:
    if isinstance(v, list):
        return "・".join(_s(x) for x in v if _s(x))
    return _s(v)


def at(doc, path: str):
    v = doc
    for k in path.split("."):
        v = v.get(k) if isinstance(v, dict) else None
    return v


def kind_of(rel: str) -> str | None:
    """原本のパス → test / migration（この仕組みの原本でなければ None）。"""
    return FILE_KIND.get(pathlib.PurePosixPath(str(rel)).name)


def section(kind: str, key: str) -> dict:
    return next(s for s in KINDS[kind]["sections"] if s["key"] == key)


# ---------------------------------------------------------------- 総合テストの観点（DOC-T02 の Excel と HTML）
def req_index(data: dict | None) -> dict[str, dict]:
    """要件の ID → {name, kind（業務要件・非機能要件・機能要件）, system（システムでやる業務要件か）}。"""
    out: dict[str, dict] = {}
    data = data or {}
    for stem, kind in (("business-requirements", "業務要件"), ("nonfunctional-requirements", "非機能要件"),
                       ("functional-requirements", "機能要件")):
        d = data.get(stem)
        for it in _rows((d or {}).get("items")) if isinstance(d, dict) else []:
            i = _s(it.get("id"))
            if not i:
                continue
            name = _s(it.get("label") or it.get("title") or it.get("name") or it.get("requirement"))
            sys_ = kind != "業務要件" or any(isinstance(s, dict) and s.get("by") == "システム" for s in (it.get("system_scope") or []))
            out[i] = {"name": name or i, "kind": kind, "system": sys_, "category": _s(it.get("category")),
                      "removed": _s(it.get("status")) in ("削除", "廃止"), "target": _s(it.get("target"))}
    return out


def viewpoints(doc: dict | None) -> list[dict]:
    st = (doc or {}).get("system_test") if isinstance(doc, dict) else None
    return _rows((st or {}).get("viewpoints")) if isinstance(st, dict) else []


def not_tested(doc: dict | None) -> list[dict]:
    """総合テストで確かめない要件（system_test.not_tested: [{req, reason}]）。理由の無い行は数えない（Z2 の警告）。"""
    st = (doc or {}).get("system_test") if isinstance(doc, dict) else None
    return [x for x in _rows((st or {}).get("not_tested")) if _s(x.get("req")) and _s(x.get("reason"))]


def _ids(v) -> list[str]:
    if isinstance(v, list):
        return [_s(x) for x in v if _s(x)]
    return [x for x in re.split(r"[、,・\s]+", _s(v)) if x]


def coverage(doc: dict | None, data: dict | None) -> dict:
    """{kinds: [(種類, 要件の数, 観点の数, 観点の無い要件の ID)], unknown: [(観点の番号, ID)]}。
    数える要件: システムでやる業務要件（system_scope に by: システム）と、非機能要件の全件。"""
    idx = req_index(data)
    vps = viewpoints(doc)
    by_req: dict[str, int] = {}
    unknown = []
    skip = {e["req"] for e in not_tested(doc)}   # 総合テストで確かめない要件（理由つき）は「観点の無い要件」に数えない
    for n, v in enumerate(vps, 1):
        for i in _ids(v.get("req")):
            if idx and i not in idx:
                unknown.append((n, i))
            by_req[i] = by_req.get(i, 0) + 1
    kinds = []
    for k in ("業務要件", "非機能要件"):
        reqs = [i for i, r in idx.items() if r["kind"] == k and r["system"] and not r["removed"]]
        if not reqs:
            continue
        pts = sum(1 for v in vps if any(idx.get(i, {}).get("kind") == k for i in _ids(v.get("req"))))
        kinds.append((k, len(reqs), pts, [i for i in reqs if not by_req.get(i) and i not in skip]))
    return {"kinds": kinds, "unknown": unknown, "total": len(vps)}


VP_COLS = [("_no", "No"), ("_kind", "要件の種類"), ("_req", "要件"), ("viewpoint", "確かめる観点"), ("method", "確かめ方"),
           ("criteria", "合否の基準"), ("level", "段"), ("data", "使うデータ"), ("_ids", "要件の ID")]


def viewpoint_rows(doc: dict | None, data: dict | None) -> list[dict]:
    """観点の表の行（要件の名前つき）。要件の ID は右の細い列に。"""
    idx = req_index(data)
    out = []
    for n, v in enumerate(viewpoints(doc), 1):
        ids = _ids(v.get("req"))
        out.append({"_no": str(n), "_kind": "・".join(dict.fromkeys(idx[i]["kind"] for i in ids if i in idx)) or "—",
                    "_req": "\n".join(idx[i]["name"] if i in idx else i for i in ids), "viewpoint": v.get("viewpoint"),
                    "method": v.get("method"), "criteria": v.get("criteria"), "level": v.get("level") or "総合テスト",
                    "data": v.get("data"), "_ids": ids})
    return out


# ---------------------------------------------------------------- 品質の目標（障害の割合・合格率・非機能）
def pct(v) -> float | None:
    """「5% 以内」「95%」→ 5.0・95.0。% の無い値は None。"""
    m = re.search(r"(\d+(?:\.\d+)?)\s*[%％]", _s(v))
    return float(m.group(1)) if m else None


def _pass(doc: dict | None) -> dict:
    v = at(doc or {}, "quality.pass_rate")
    return v if isinstance(v, dict) else {}


def severity_rows(doc: dict | None) -> list[dict]:
    return _rows(at(doc or {}, "defects.severity"))


def nf_metric(text: str) -> int | None:
    """原本の指標の名前 → NF_METRICS の番号（当たらなければ None）。"""
    for n in NF_MATCH_ORDER:
        if re.search(NF_METRICS[n][1], _s(text)):
            return n
    return None


def nf_rows(doc: dict | None, data: dict | None) -> list[dict]:
    """非機能の品質の行: 原本の quality.nonfunctional の行（要件の名前と目標をつなぐ）と、無い標準の指標の行（要件に無い）。
    {_metric, _req, _target, _level, _vp, note, _ids, _known: 要件の原本にある ID}"""
    idx = req_index(data)
    vps = viewpoints(doc)
    out, seen = [], set()
    for r in _rows(at(doc or {}, "quality.nonfunctional")):
        ids = _ids(r.get("req"))
        n = nf_metric(_s(r.get("metric")))
        if n is not None:
            seen.add(n)
        known = [i for i in ids if i in idx]
        vp = [str(k) for k, v in enumerate(vps, 1) if set(_ids(v.get("req"))) & set(ids)]
        target = _s(r.get("target")) or "・".join(idx[i]["target"] for i in known if idx[i]["target"])
        out.append({"_metric": _s(r.get("metric")), "_req": "\n".join(idx[i]["name"] if i in idx else i for i in ids) or NO_REQ,
                    "_target": target or "—", "_level": _s(r.get("level")) or "総合テスト",
                    "_vp": ("No." + "・No.".join(vp)) if vp else ("観点が無い" if ids else "—"), "note": r.get("note"), "_ids": ids,
                    "_known": known})
    for n, (lab, _) in enumerate(NF_METRICS):
        if n not in seen:
            out.append({"_metric": lab, "_req": NO_REQ, "_target": "—", "_level": "—", "_vp": "—",
                        "note": "非機能要件に足すか、要らない理由をこの行に書く", "_ids": [], "_known": [], "_missing": True})
    return out


def quality_summary(doc: dict | None, data: dict | None = None) -> list[dict]:
    """3 つの指標の要約の行 {_item, _text, _where}。全体テスト計画書の品質の目標の節と、PJ 計画書の PJ の目標〔品質〕の注に使う。"""
    doc = doc or {}
    rows = _rows(at(doc, "quality.defect_rate"))
    parts = []
    for r in rows:
        t = [x for x in (_s(r.get("rate")), (f"密度 {_s(r.get('density'))}" if _s(r.get("density")) else "")) if x]
        parts.append(f"{_s(r.get('level')) or '?'} {'・'.join(t) or '—'}")
    pr = _pass(doc)
    if _s(pr.get("target")) or _s(pr.get("floor")):
        pt = f"目標 {_s(pr.get('target')) or '—'}・最低ライン {_s(pr.get('floor')) or '—'}（業務に影響のある不合格は 0 件）"
    else:
        pt = ""
    rows_nf = nf_rows(doc, data)
    nfs = [r for r in rows_nf if not r.get("_missing")]
    nmiss = sum(1 for r in rows_nf if r["_req"] == NO_REQ)
    if nfs:
        head = nfs[0]
        nt = f"{head['_metric']}（{head['_target']}）" + (f"ほか {len(nfs) - 1} 指標" if len(nfs) > 1 else "")
        nt += f"。要件に無い指標 {nmiss} 件" if nmiss else ""
    else:
        nt = ""
    return [{"_item": "障害の割合", "_text": "。".join(parts) or "まだ書いていない", "_where": TITLES_TEST["defect_rate"]},
            {"_item": "テストの合格率", "_text": pt or "まだ書いていない", "_where": TITLES_TEST["pass_rate"]},
            {"_item": "非機能の品質", "_text": nt or "まだ書いていない", "_where": TITLES_TEST["nf_quality"]}]


def quality_note(doc: dict | None, data: dict | None = None) -> str:
    """PJ 計画書の PJ の目標〔品質〕の下に置く 1 文（全体テスト計画書の品質の目標の要約と参照）。原本が無ければ空。"""
    if not isinstance(doc, dict) or not isinstance(doc.get("quality"), dict):
        return ""
    got = [f"{r['_item']}は{r['_text']}" for r in quality_summary(doc, data) if r["_text"] != "まだ書いていない"]
    if not got:
        return ""
    return "品質の目標の詳細は全体テスト計画書（DOC-T01）の品質の目標の節にある。" + "。".join(got) + "。"


def _no_impact_text(doc: dict) -> str:
    levels = _ids(_pass(doc).get("no_impact"))
    sev = {_s(r.get("level")): _s(r.get("definition")) for r in severity_rows(doc)}
    if not levels:
        return ""
    body = "・".join(f"「{lv}」" + (f"（{sev[lv]}）" if sev.get(lv) else "") for lv in levels)
    return f"重要度が{body}の障害だけが原因の不合格。重要度の定義は不具合の管理の節の表による"


# ---------------------------------------------------------------- 組み立てた行
def _derived(kind: str, key: str, doc: dict, data: dict | None, name) -> list[dict]:
    if kind == "test" and key == "_st_summary":
        cov = coverage(doc, data)
        rows = []
        for k, nreq, npt, miss in cov["kinds"]:
            idx = req_index(data)
            rows.append({"_kind": k, "_reqs": f"{nreq} 件", "_points": f"{npt} 件",
                         "_missing": "・".join(idx[i]["name"] for i in miss) if miss else "無し"})
        if not rows and cov["total"]:
            rows.append({"_kind": "（要件の原本が無い）", "_reqs": "—", "_points": f"{cov['total']} 件", "_missing": "—"})
        return rows
    if kind == "test" and key == "_not_tested":
        idx = req_index(data)
        return [{"_req": idx.get(x["req"], {}).get("name") or x["req"], "reason": x["reason"], "_id": x["req"]} for x in not_tested(doc)]
    if kind == "test" and key == "_quality_summary":
        return quality_summary(doc, data) if isinstance(doc.get("quality"), dict) else []
    if kind == "test" and key == "_defect_count":
        if empty(at(doc, "quality.defect_rate")) and empty(at(doc, "quality.counting")):
            return []
        rows = _rows(at(doc, "quality.counting")) or DEFAULT_COUNT
        return [{"_what": r.get("metric"), "_num": r.get("numerator"), "_den": r.get("denominator"), "_unit": r.get("unit")} for r in rows]
    if kind == "test" and key == "_pass_rule":
        pr = _pass(doc)
        if not pr:
            return []
        out = [{"_item": "対象の段", "_text": _join(pr.get("levels")) or "・".join(RATE_LEVELS)},
               {"_item": "合格率の数え方", "_text": _s(pr.get("count")) or DEFAULT_PASS_COUNT},
               {"_item": "目標と最低ライン", "_text": f"目標 {_s(pr.get('target')) or '—'}・最低ライン {_s(pr.get('floor')) or '—'}"},
               {"_item": "業務に影響の無い不合格", "_text": _no_impact_text(doc) or "—"}]
        if _s(pr.get("no_impact_note")):
            out.append({"_item": "業務に影響の無い不合格の補足", "_text": _s(pr.get("no_impact_note"))})
        return out
    if kind == "test" and key == "_pass_judge":
        pr = _pass(doc)
        if not pr:
            return []
        t, f = _s(pr.get("target")) or "目標", _s(pr.get("floor")) or "最低ライン"
        return [{"_case": f"合格率が目標（{t}）に届いた", "_judge": "合格", "_then": "次の段へ進む"},
                {"_case": f"最低ライン（{f}）以上だが、業務に影響のある不合格が残る", "_judge": "不合格",
                 "_then": "直して再テストし、判定し直す（最低ラインを超えていても終えない）"},
                {"_case": f"最低ライン（{f}）以上で、残りがすべて業務に影響の無い不合格", "_judge": "合格（条件つき）",
                 "_then": "残りに直す日を決めて課題の台帳に載せ、次の段の始まりまでに直す"},
                {"_case": f"合格率が最低ライン（{f}）より下", "_judge": "不合格", "_then": "直して再テストし、判定し直す"}]
    if kind == "test" and key == "_nf_quality":
        if not isinstance(doc.get("quality"), dict) or empty(at(doc, "quality.nonfunctional")):
            return []
        return nf_rows(doc, data)
    if kind == "migration" and key == "_policy":
        p = doc.get("policy") if isinstance(doc.get("policy"), dict) else {}
        out = []
        for k, lab in (("approach", "方式（一括か段階か）"), ("parallel_run", "並行稼働"), ("period", "移行の期間"),
                       ("downtime", "止めてよい時間"), ("steps", "段階の分け方")):
            if not empty(p.get(k)):
                out.append({"_item": lab, "_text": _join(p.get(k))})
        return out
    if kind == "migration" and key == "cutover.steps":
        rows = _rows(at(doc, key))
        return [dict(r, _judge="判断" if r.get("judge") else "") for r in rows]
    return []


def table_rows(kind: str, path: str, doc: dict, data: dict | None = None, name=None) -> list[dict]:
    if kind == "migdesign" and path.startswith("_"):
        return MD.derived(path, doc, data) or []
    if path.startswith("_") or (kind == "migration" and path == "cutover.steps"):
        return _derived(kind, path, doc, data, name)
    return _rows(at(doc, path))


def section_parts(kind: str, key: str, doc: dict, *, data: dict | None = None, with_read: bool = True, name=None) -> list[tuple]:
    """1 つの節を、文と表の並びにする。[("lead", 読み方) | ("p", 文) | ("h", 小見出し) | ("list", [文]) | ("note", 文) |
    ("table", 列名, 行) | ("empty", 文)]。name は人の ID を呼び名にする関数。"""
    spec = section(kind, key)
    doc = doc if isinstance(doc, dict) else {}
    out: list[tuple] = []
    if with_read:
        out.append(("lead", spec["read"]))
    for path, lab in spec["texts"]:
        v = at(doc, path)
        if empty(v):
            continue
        out.append(("p", (f"{lab}: " if lab else "") + _join(v)))
    for path, lab in spec.get("lists", []):
        v = at(doc, path)
        if empty(v):
            continue
        out.append(("h", lab))
        out.append(("list", [_s(x) for x in (v if isinstance(v, list) else [v]) if _s(x)]))
    if kind == "test" and key == "system_test" and viewpoints(doc):
        out.append(("note", f"観点は {len(viewpoints(doc))} 件。全件（要件・確かめる観点・確かめ方・合否の基準）は総合テストの観点表の Excel にある"))
    if kind == "test" and key == "schedule":
        out.append(("note", "期間は大日程のフェーズ、WBS の作業は PJ 計画書と WBS の番号に当たる"))
    for path, title, cols in spec["tables"]:
        rows = table_rows(kind, path, doc, data, name)
        if not rows:
            continue
        cols_ = [c for c in cols if any(not empty(r.get(c[0])) for r in rows)]
        out.append(("h", title))
        out.append(("table", [c[1] for c in cols_],
                    [[name(r.get(k)) if name and k in PERSON_COLS and not empty(r.get(k)) else r.get(k) for k, _ in cols_] for r in rows]))
    if len(out) == (1 if with_read else 0):
        out.append(("empty", f"{spec['title']}はまだ書いていない"))
    return out


def has_section(kind: str, key: str, doc: dict) -> bool:
    return not any(p[0] == "empty" for p in section_parts(kind, key, doc, with_read=False))


# ---------------------------------------------------------------- 図のモデル（HTML の diagrams.py と PowerPoint の render_slides.py が同じ並びを描く）
def v_model(doc: dict | None) -> dict:
    """V 字: {rows: [{left, right: [段], spec: 仕様書（作る工程）}]（上が先）, bottom: 実装}。v: false の段は描かない。"""
    levels = [lv for lv in _rows((doc or {}).get("levels")) if lv.get("v") is not False and _s(lv.get("name"))]
    specs = {}
    for d in _rows((doc or {}).get("deliverables")):
        if _s(d.get("level")) and ("仕様" in _s(d.get("doc")) or "観点" in _s(d.get("doc"))):
            specs.setdefault(_s(d.get("level")), f"{_s(d.get('doc'))}（{_s(d.get('made_in'))}で作る）" if _s(d.get("made_in")) else _s(d.get("doc")))
    order = list(V_LEFT)
    for lv in levels:
        p = _s(lv.get("pairs_with"))
        if p and p not in order:
            order.append(p)
    groups: dict[str, list[str]] = {}
    for lv in levels:
        groups.setdefault(_s(lv.get("pairs_with")) or "（対になる工程が無い）", []).append(_s(lv["name"]))
    rows = []
    for left in sorted(groups, key=lambda x: order.index(x) if x in order else len(order)):
        rows.append({"left": left, "right": groups[left], "spec": "・".join(specs[r] for r in groups[left] if r in specs)})
    return {"rows": rows, "bottom": V_BOTTOM}


def have_levels_order(doc: dict) -> list[str]:
    return [_s(lv.get("name")) for lv in _rows(doc.get("levels")) if _s(lv.get("name"))]


def cutover_model(doc: dict | None) -> list[dict]:
    """切り替えのタイムライン: [{day, time, what, who, judge, criteria}]（原本の順）。"""
    out = []
    for r in _rows(at(doc or {}, "cutover.steps")):
        m = CUTOVER_AT.match(_s(r.get("at")))
        day, tm = (m.group(1), f"{int(m.group(2)):02d}:{m.group(3)}" if m.group(2) else "") if m else ("", _s(r.get("at")))
        out.append({"day": day, "time": tm, "what": _s(r.get("label") or r.get("what")), "who": r.get("who"),
                    "judge": bool(r.get("judge")), "criteria": _s(r.get("criteria"))})
    return out


def migration_model(doc: dict | None) -> dict:
    """移行の全体像: {from: いまのシステム, to: 新しいシステム, data: [データの名前], steps: [取り出す・変換・検証・取り込む],
    others: [(区分, 対象)]（データ以外の対象）}。"""
    doc = doc or {}
    p = doc.get("policy") if isinstance(doc.get("policy"), dict) else {}
    data = [_s(r.get("label") or r.get("name")) for r in _rows(doc.get("data")) if _s(r.get("label") or r.get("name"))]
    src = list(dict.fromkeys(_s(r.get("source")) for r in _rows(doc.get("data")) if _s(r.get("source"))))
    steps = [_s(x) for x in (p.get("flow") or []) if _s(x)] or ["取り出す", "変換・クレンジング", "取り込む", "件数と金額を突き合わせる"]
    others = [(_s(t.get("kind")), _s(t.get("label") or t.get("what"))) for t in _rows(doc.get("targets")) if _s(t.get("kind")) != "データ"]
    return {"from": _s(p.get("from")) or ("・".join(src) if src else "いまのシステム"), "to": _s(p.get("to")) or "新しいシステム",
            "data": data, "steps": steps, "others": others, "approach": _s(p.get("approach")), "parallel": _s(p.get("parallel_run"))}


# ---------------------------------------------------------------- HTML
def section_html(kind: str, doc: dict, esc, table, figure=None, name=None, part: dict | None = None, data: dict | None = None) -> str:
    """HTML の節（h4 ごと）。part の sections（目録の章の節の並び）で出す節を絞る（無ければ全部）。table は render.py の表、figure(kind) は図の HTML。
    part の plan_view: viewpoints は総合テストの観点の全件の表（DOC-T02）。"""
    if (part or {}).get("plan_view") == "viewpoints":
        rows = viewpoint_rows(doc, data)
        if not rows:
            return '<p class="empty">総合テストの観点はまだ書いていない</p>'
        cov = coverage(doc, data)
        miss = sum(len(m) for _, _, _, m in cov["kinds"])
        lead = (f"総合テストの観点 {len(rows)} 件を、要件ごとに示す。1 行 = 1 つの観点で、合否の基準を満たせばその観点は合格とする。"
                + (f"観点の無い要件が {miss} 件ある（全体テスト計画書の総合テスト計画の節）。" if miss else "数える要件には全部に観点がある。"))
        cols = VP_COLS   # No は Excel と同じ番号（全体テスト計画書の非機能の品質の表が No で指す）
        body = [{lab: (r[k] if k != "_ids" else ", ".join(r[k])) for k, lab in cols} for r in rows]
        return f'<h4>総合テストの観点</h4><p class="lead-sum">{esc(lead)}</p>' + table(body)
    keys = [k for k in ((part or {}).get("sections") or [s["key"] for s in KINDS[kind]["sections"]])
            if any(s["key"] == k for s in KINDS[kind]["sections"])]
    out = []

    def emit(parts) -> str:
        o = []
        for p in parts:
            if p[0] == "lead":
                o.append(f'<p class="lead-sum">{esc(p[1])}</p>')
            elif p[0] == "p":
                o.append(f"<p>{esc(p[1])}</p>")
            elif p[0] == "note":
                o.append(f'<p class="fig-note">{esc(p[1])}</p>')
            elif p[0] == "h":
                o.append(f'<h5 style="font-size:.95rem;margin:1.25rem 0 .3rem">{esc(p[1])}</h5>')
            elif p[0] == "list":
                o.append('<ul class="prose">' + "".join(f"<li>{esc(x)}</li>" for x in p[1] if x) + "</ul>")
            elif p[0] == "empty":
                o.append(f'<p class="empty">{esc(p[1])}</p>')
            elif p[0] == "table" and p[2]:
                o.append(table([dict(zip(p[1], r)) for r in p[2]]))
        return "".join(o)
    for i, k in enumerate(keys, 1):
        s = section(kind, k)
        out.append(f'<h4 id="{esc(KINDS[kind]["stem"])}-{esc(k)}">{i}. {esc(s["title"])}</h4>')
        parts = section_parts(kind, k, doc, data=data, name=name)
        out.append(emit(parts[:1]))
        if s.get("figure") and figure is not None and not any(p[0] == "empty" for p in parts):
            out.append(figure(s["figure"]))
        out.append(emit(parts[1:]))
    return "".join(out)


# ---------------------------------------------------------------- 検査（spec_check の Z1・Z2・Z3）
def load_checklist(root: pathlib.Path, kind: str) -> dict:
    for base in (pathlib.Path(root), pathlib.Path(__file__).resolve().parent.parent):
        p = base / KINDS[kind]["checklist"]
        if p.exists():
            return trim_checklist(root, kind, yaml.safe_load(p.read_text(encoding="utf-8")) or {})
    return {}


def trim_checklist(root: pathlib.Path, kind: str, cl: dict) -> dict:
    """テーラリングで移行計画書の節を絞る案件は、その節の記載事項だけを見る（tools/tailor.py）。"""
    if kind != "migration":
        return cl
    import render_forms
    import tailor
    doc = next((d for d in render_forms.load_catalog(root)[0].get("documents") or [] if d.get("id") == "DOC-P03"), {})
    keep = set(tailor.only(doc))
    if not keep:
        return cl
    def mine(it):
        keys = it.get("keys") or ([it["key"]] if it.get("key") else [])
        return not keys or any(str(k).split(".")[0] in keep for k in keys)
    return {**cl, "items": [it for it in cl.get("items") or [] if mine(it)]}


def item_filled(doc: dict, it: dict) -> bool:
    """記載事項の項目が原本に書かれているか。keys のどれかに中身があり、field があれば全行にその欄がある。"""
    keys = it.get("keys") or ([it["key"]] if it.get("key") else [])
    if not keys:
        return True
    vals = [at(doc, k) for k in keys]
    if all(empty(v) for v in vals):
        return False
    if it.get("field"):
        rows = [r for v in vals for r in _rows(v)]
        if it.get("where"):   # 行を絞る（例: 段の名前が総合テストの行だけ）
            w = it["where"]
            rows = [r for r in rows if all(re.search(str(pat), _s(r.get(k))) for k, pat in w.items())]
            if not rows:
                return False
        return bool(rows) and all(not empty(r.get(it["field"])) for r in rows)
    return True


QUALITY_PARTS = (("quality.defect_rate", "障害の割合と密度"), ("quality.pass_rate", "テストの合格率（目標と最低ライン）"),
                 ("quality.nonfunctional", "非機能の品質"))


def check_quality(doc: dict, data: dict | None, listed: set | None = None) -> list[tuple[str, str, str]]:
    """Z4: 品質の目標の中身（障害の割合・テストの合格率・非機能の品質）。節が空かどうかは記載事項（Z1）が見る。
    案件の記載事項の写しが古く、その項目を持たないとき（listed に無いとき）は、空かどうかも Z4 が言う。
    警告の重さは優先度の表（check_levels）。"""
    out: list[tuple[str, str, str]] = []
    q = doc.get("quality") if isinstance(doc.get("quality"), dict) else {}
    for key, lab in QUALITY_PARTS:
        if key not in (listed or set()) and empty(at(doc, key)):
            out.append(("warn", "Z4", f"品質の目標に{lab}が無い。書く所: {key}（形は schemas.md の「全体テスト計画と移行計画」）"))
    if not q:
        return out
    have_levels = {_s(lv.get("name")) for lv in _rows(doc.get("levels"))}
    rows = _rows(q.get("defect_rate"))
    if rows:
        got = {_s(r.get("level")) for r in rows}
        got_k = {k for g in got for k in level_kinds(g)}
        miss = [lv for lv in have_levels_order(doc) if set(level_kinds(lv)) & set(RATE_LEVELS)
                and lv not in got and not set(level_kinds(lv)) & set(RATE_LEVELS) & got_k]
        if miss:
            out.append(("warn", "Z4", f"障害の割合に {'・'.join(miss)} の行が無い（段ごとに上限を置く）"))
        for r in rows:
            lv = _s(r.get("level")) or "?"
            if have_levels and lv not in have_levels:
                out.append(("warn", "Z4", f"障害の割合の段「{lv}」がテストの段に無い"))
            if pct(r.get("rate")) is None:
                out.append(("warn", "Z4", f"障害の割合（{lv}）の上限に % の数値が無い（例: 5% 以内）"))
            if empty(r.get("density")):
                out.append(("warn", "Z4", f"障害の割合（{lv}）に密度の上限（件／機能）が無い"))
            if empty(r.get("basis")) and _s(r.get("status")) != "仮":
                out.append(("warn", "Z4", f"障害の割合（{lv}）に根拠（出典）が無い。出典が無ければ status を「仮」にする"))
    pr = _pass(doc)
    if pr:
        t, f = pct(pr.get("target")), pct(pr.get("floor"))
        if t is None or f is None:
            lack = [lab for v, lab in ((t, "目標"), (f, "最低ライン")) if v is None]
            out.append(("warn", "Z4", f"テストの合格率に{'と'.join(lack)}の % が無い（例: 目標 100%・最低ライン 95%）"))
        elif f > t:
            out.append(("error", "Z4", f"テストの合格率の最低ライン（{f:g}%）が目標（{t:g}%）より高い"))
        ni = _ids(pr.get("no_impact"))
        sev = {_s(r.get("level")): r for r in severity_rows(doc)}
        if not ni:
            out.append(("warn", "Z4", "テストの合格率に、業務に影響の無い不合格と見なす重要度（no_impact）が無い。最低ライン以上の残りの不合格をどう判定するかが決まらない"))
        for lv in ni:
            if sev and lv not in sev:
                out.append(("error", "Z4", f"業務に影響の無い不合格と見なす重要度「{lv}」が、不具合の管理の重要度の表に無い"))
            elif "通さない" in _s((sev.get(lv) or {}).get("gate_rule")):
                out.append(("error", "Z4", f"重要度「{lv}」を業務に影響の無い不合格と見なしているが、重要度の表では「フェーズゲートを通さない」になっている"))
        for lv, r in sev.items():   # 重要度の表で通すことにしている重要度が、合格率の判定では業務に影響のある不合格になる（二つの表が食い違う）
            if ni and lv and lv not in ni and "通す" in _s(r.get("gate_rule")) and "通さない" not in _s(r.get("gate_rule")):
                out.append(("warn", "Z4", (f"重要度「{lv}」は重要度の表でフェーズゲートを通すことになっているが、業務に影響の無い不合格に入っていない"
                                           "（合格率の判定では不合格になる）。重要度の表か no_impact のどちらかに揃える")))
        for lv in _ids(pr.get("levels")):
            if have_levels and lv not in have_levels:
                out.append(("warn", "Z4", f"テストの合格率の対象の段「{lv}」がテストの段に無い"))
    if not empty(q.get("nonfunctional")):
        idx = req_index(data)
        for r in nf_rows(doc, data):
            if r.get("_missing"):
                out.append(("warn", "Z4", f"非機能の品質に「{r['_metric']}」が無い。非機能要件に足して行を置くか、要らない理由を注に書いた行を置く"))
                continue
            if not r["_ids"] and empty(r.get("note")):
                out.append(("warn", "Z4", f"非機能の品質「{r['_metric']}」が要件に無い。非機能要件に足すか、要らない理由を注（note）に書く"))
            for i in r["_ids"]:
                if idx and i not in idx:
                    out.append(("error", "Z4", f"非機能の品質「{r['_metric']}」が、要件の原本に無い {i} を指す"))
                elif idx and idx[i]["kind"] != "非機能要件":
                    out.append(("warn", "Z4", f"非機能の品質「{r['_metric']}」の {i} は非機能要件でない"))
            if r["_known"] and r["_vp"] == "観点が無い":
                out.append(("warn", "Z4", f"非機能の品質「{r['_metric']}」の要件（{'・'.join(r['_known'])}）に総合テストの観点が無い"))
    return out


def _cutover_key(v) -> tuple | None:
    m = CUTOVER_AT.match(_s(v))
    if not m:
        return None
    return (m.group(1), int(m.group(2) or 0), int(m.group(3) or 0))


def check(kind: str, doc, release: str | None = None, checklist: dict | None = None, data: dict | None = None,
          exists: bool = True, design_started: bool = False) -> list[tuple[str, str, str]]:
    """[(level, code, msg)]。kind は test（Z1・Z2・Z4）か migration（Z3）か migdesign（Z5。移行設計）。
    exists=False は原本が無い（番号は Z1.原本・Z3.原本。移行設計は設計の原本があるか --release spec のときだけ言う）。"""
    k = KINDS[kind]
    if kind == "migdesign":
        out = MD.check(doc, data, release, exists=exists, design_started=design_started)
        if exists and isinstance(doc, dict) and doc:
            for it in (checklist or {}).get("items") or []:
                if int(it.get("level", 1)) >= 2 and (it.get("key") or it.get("keys")) and not item_filled(doc, it):
                    extra = f"（全行に「{it.get('field_label') or it['field']}」）" if it.get("field") else ""
                    out.append(("warn", MD.CODE, f"移行設計の記載事項「{it.get('chapter', '')} {it['name']}」が空{extra}。書く所: {it.get('key') or '・'.join(it.get('keys'))}"))
        return out
    code, title = k["code"], k["title"]
    out: list[tuple[str, str, str]] = []
    if not exists or not isinstance(doc, dict) or not doc:
        out.append(("warn", f"{code}.原本", f"{title}の原本（{k['file']}）が無い。設計に入る前に書く（設計チームの入口の確かめ spec_check --ready design が見る）"))
        return out
    for key in doc:
        if key not in k["keys"]:
            out.append(("error", code, f"{title}に知らない項目「{key}」がある（使える項目: {'・'.join(sorted(k['keys'] - {'meta'}))}）"))
    for it in (checklist or {}).get("items") or []:
        if int(it.get("level", 1)) < 2 or not (it.get("key") or it.get("keys")):
            continue
        if not item_filled(doc, it):
            where = it.get("key") or "・".join(it.get("keys") or [])
            extra = f"（全行に「{it.get('field_label') or it['field']}」）" if it.get("field") else ""
            out.append(("warn", code, f"{title}の記載事項「{it.get('chapter', '')} {it['name']}」が空{extra}。書く所: {where}"))
    if kind == "test":
        levels = _rows(doc.get("levels"))
        for i, lv in enumerate(levels, 1):
            if empty(lv.get("name")):
                out.append(("error", code, f"テストの段の {i} 行目に段の名前（name）が無い"))
        have = {k for lv in levels for k in ([_s(lv.get("name"))] + level_kinds(lv.get("name")))}
        miss = [n for n in STD_LEVELS if n not in have]
        if levels and miss:
            out.append(("warn", code, f"テストの段に {'・'.join(miss)} が無い（無くてよい理由があれば、その段の行を置いて scope に書く）"))
        for t in _rows(at(doc, "quality.targets")):
            if empty(t.get("basis")) and _s(t.get("status")) != "仮":
                out.append(("warn", code, f"品質の目標「{_s(t.get('metric')) or '?'}」に根拠（出典）が無い。出典が無ければ status を「仮」にする"))
        listed = {kk for it in (checklist or {}).get("items") or [] for kk in (it.get("keys") or [it.get("key")]) if kk}
        out += check_quality(doc, data, listed)
        cov = coverage(doc, data)
        for n, i in cov["unknown"]:
            out.append(("error", "Z2", f"総合テストの観点 {n} 件目が、要件の原本に無い {i} を指す"))
        for x in _rows(at(doc, "system_test.not_tested")):
            if empty(x.get("reason")):
                out.append(("warn", "Z2", f"総合テストで確かめない要件 {_s(x.get('req')) or '?'} に理由（reason）が無い"))
            elif data and req_index(data) and _s(x.get("req")) not in req_index(data):
                out.append(("error", "Z2", f"総合テストで確かめない要件に、要件の原本に無い {_s(x.get('req'))} がある"))
        for n, v in enumerate(viewpoints(doc), 1):
            lack = [lab for f_, lab in (("req", "要件"), ("viewpoint", "確かめる観点"), ("criteria", "合否の基準")) if empty(v.get(f_))]
            if lack:
                out.append(("warn", "Z2", f"総合テストの観点 {n} 件目に {'・'.join(lack)} が無い"))
        if viewpoints(doc):
            for kk, nreq, _, miss in cov["kinds"]:
                if miss:
                    head = "・".join(miss[:8]) + (f" ほか {len(miss) - 8} 件" if len(miss) > 8 else "")
                    out.append(("warn", "Z2", f"総合テストの観点の無い{kk}が {len(miss)} 件（{head}）。観点を足すか、確かめない理由を not_tested に書く"))
    if kind == "migration":
        steps = _rows(at(doc, "cutover.steps"))
        keys = [_cutover_key(s.get("at")) for s in steps]
        for i in range(1, len(keys)):
            if keys[i] and keys[i - 1] and keys[i] < keys[i - 1]:
                out.append(("error", code, f"切り替えの手順の時刻が前の段より前になっている（{_s(steps[i].get('at'))}）"))
        if steps and not any(s.get("judge") for s in steps):
            out.append(("warn", code, "切り替えの手順に、続けるか戻すかを判断する段（judge: true）が無い"))
        for s in steps:
            if s.get("judge") and empty(s.get("criteria")):
                out.append(("warn", code, f"切り替えの判断の段「{_s(s.get('what'))}」に判断の基準（criteria）が無い"))
        p = doc.get("policy") if isinstance(doc.get("policy"), dict) else {}
        if _s(p.get("approach")) and _s(p.get("approach")) not in ("一括", "段階"):
            out.append(("warn", code, f"移行の方式「{_s(p.get('approach'))}」は 一括・段階 のどちらでもない（どちらかにして、細かい分け方は steps に書く）"))
    return out


# ---------------------------------------------------------------- CLI
def _md(parts) -> str:
    out = []
    for p in parts:
        if p[0] in ("p", "lead", "note", "empty"):
            out.append(p[1])
        elif p[0] == "h":
            out.append(f"#### {p[1]}")
        elif p[0] == "list":
            out += [f"- {x}" for x in p[1]]
        elif p[0] == "table":
            out.append("| " + " | ".join(p[1]) + " |")
            out.append("|" + "---|" * len(p[1]))
            out += ["| " + " | ".join(_join(c) for c in r) + " |" for r in p[2]]
        out.append("")
    return "\n".join(out)


def _load(root: pathlib.Path, rel: str):
    p = root / rel
    return (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.exists() else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    ap.add_argument("kind", nargs="?", choices=list(KINDS), help="test か migration か migdesign（--check で省くと全部。節を出すときの既定は test）")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--release", choices=["req", "spec"])
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    data = {s: _load(root, f"docs/01-requirements/{d}/{s}.yaml")
            for d, s in (("02-business", "business-requirements"), ("03-system", "nonfunctional-requirements"))}
    data |= {"migration-plan": _load(root, MIG_FILE), "test-plan": _load(root, TEST_FILE), "migration-mapping": _load(root, MD.MAP_FILE),
             "migration-tools": _load(root, MD.TOOLS_FILE), "integration-tests": _load(root, "docs/02-design/06-tests/integration-tests.yaml"),
             "_entities": MD.load_entities(root)}   # 移行設計（migdesign）が読む
    started = any(p.name != pathlib.PurePosixPath(MD.FILE).name for p in (root / "docs/02-design").rglob("*.yaml")) if (root / "docs/02-design").is_dir() else False
    if a.check:
        res = []
        for kind in ([a.kind] if a.kind else list(KINDS)):
            doc = _load(root, KINDS[kind]["file"])
            res += check(kind, doc or {}, a.release, load_checklist(root, kind), data, exists=doc is not None, design_started=started)
        import check_levels
        res = check_levels.grade_results(res, a.release, root)
        for lv, code, msg in res:
            print(f"{ {'error': 'エラー', 'warn': '警告', 'info': '情報'}[lv]} {code} {msg}")
        return 1 if any(lv == "error" for lv, _, _ in res) else 0
    kind = a.kind or "test"
    doc = _load(root, KINDS[kind]["file"]) or {}
    for s in KINDS[kind]["sections"]:
        print(f"### {s['title']}\n")
        print(_md(section_parts(kind, s["key"], doc, data=data)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
