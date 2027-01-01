"""案件概要（DOC-X05）: 途中から入る開発側の人が最初に読む 1 枚の HTML を、原本の YAML から決まった変換で作る（backlog 132）。

設計は汎用版の docs/onboarding-design.md（3 章 目次・5 章 検査・7 章 見た目）。原本に無い事実を足さず、欠けは欠けと書く。
"""
import copy
import pathlib
import re
import textwrap

import onboarding
import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
CATALOG = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))

CHAPTERS = ["この文書と読む順", "目的と目標", "範囲", "業務の全体", "システムの全体", "インフラの全体", "作るものの規模",
            "体制と会議体", "日程と今の位置", "決まったこと", "まだ決まっていないこと", "最初に覚える言葉", "前回からの変化",
            "どこに何があるか"]

FILES = {
    "project.yaml": """
        project: {name: 試しの販売管理, domain: 医療機器の卸, project_type: standard}
    """,
    "docs/01-requirements/04-plan/plan.yaml": """
        purpose:
          - {text: 受注から請求までを一つにつなぐ, measure: 請求書の発行まで 5 営業日 → 2 営業日}
        project_goals:
          policy: 契約で約束した納期を守る
          items:
            - {aspect: 納期, goal: 2028-01-11 に稼働する, criteria: 稼働の日が動かない, when: 稼働の日}
        team:
          - {role: 開発側の PM, who: SH-16, duty: 計画と日程}
        meetings:
          - {name: ステアリング会議, frequency: 月 1 回, decides_here: 要件の承認}
        milestones:
          - {name: 要件の承認, date: 2027-05-28, gate: req/v1}
          - {name: 稼働, date: 2028-01-11}
        master_schedule:
          from: "2027-03"
          to: "2028-03"
          phases:
            - {id: PH-1, name: 要件定義, start: "2027-03", end: "2027-05", status: 確定}
        onboarding:
          contact: {who: SH-16, where: 案件の連絡の部屋}
    """,
    "docs/01-requirements/02-business/stakeholders.yaml": """
        items:
          - {id: SH-16, role: 開発側の PM, label: 開発側の PM, decides: [要件の承認を求める時期]}
    """,
    "docs/01-requirements/01-requests/scope.yaml": """
        in_scope:
          - {item: 受注の受け付けと登録の全部, label: 受注の登録}
        out_of_scope:
          - {item: 仕入と買掛, reason: 別の案件で扱う}
        assumptions:
          - {text: 取引はすべて企業間}
        constraints:
          - {text: フルスクラッチで作る}
    """,
    "docs/01-requirements/02-business/business-requirements.yaml": """
        processes:
          - {id: BP-01, name: 受注}
          - {id: BP-02, name: 請求}
        items:
          - {id: BR-001, title: 受注を登録する, process: BP-01}
          - {id: BR-002, title: 受注を確定する, process: BP-01}
          - {id: BR-003, title: 請求を確定する, process: BP-02}
    """,
    "docs/01-requirements/03-system/functional-requirements.yaml": """
        items:
          - {id: FN-001, name: 受注の登録}
          - {id: FN-002, name: 請求の確定}
        screens:
          - {id: SC-01, name: 受注の画面}
    """,
    "docs/01-requirements/03-system/architecture.yaml": """
        items:
          - {id: AR-01, layer: アプリ, choice: 1 つの Web のアプリ}
    """,
    "docs/00-project/decisions.yaml": """
        items:
          - {id: DC-001, decision: 大日程を決める, decided_on: 2027-03-05, decided_by: PM, basis: [RFP-002], area: 計画}
          - {id: DC-002, decision: 与信を超えた受注は保留にする, decided_on: 2027-04-01, decided_by: PM, area: 業務}
          - {id: DC-003, decision: 与信を超えた受注は経理が承認したら確定する, decided_on: 2027-04-20, decided_by: PM, basis: [INQ-005], supersedes: [DC-002], area: 業務}
    """,
    "docs/01-requirements/shared/inquiries.yaml": """
        items:
          - {id: INQ-001, question: 締めは月末ですか？, status: 下書き, due: 2027-04-10, blocks: [FN-001, BR-001]}
          - {id: INQ-002, question: EDI の形式は何ですか？, status: 反映済, blocks: [FN-002]}
          - {id: INQ-003, question: 社内の命名の決まりはどれか, status: 下書き, answer_by: 内部}
    """,
    "docs/01-requirements/04-plan/risks.yaml": """
        items:
          - {id: RK-01, kind: リスク, label: 与信の仮置きが外れる, impact: 中, status: 対応中}
          - {id: RK-02, kind: リスク, label: EDI の形式が決まらない, impact: 高, status: 未着手}
          - {id: RK-03, kind: リスク, label: 済んだリスク, impact: 高, status: 完了}
    """,
    "docs/00-project/runs/20270601-0900-design.yaml": """
        run_id: 20270601-0900-design
        design_issues: [受注の保留の扱いが要件と設計で食い違う]
    """,
    "docs/00-project/runs/20270602-0900-design.yaml": """
        run_id: 20270602-0900-design
    """,
    "docs/01-requirements/shared/glossary.yaml": """
        items:
          - {id: TM-001, term: 受注, definition: 医療機関からの注文を登録した記録, avoid: [オーダー], status: 確定}
          - {id: TM-002, term: 与信, definition: 取引先ごとの売掛の上限, status: 確定}
          - {id: TM-003, term: 候補の語, definition: まだ決めていない, status: 候補}
    """,
    "docs/00-project/revisions.yaml": """
        revisions:
          - {version: req/v1, date: 2027-05-28, docs: [DOC-R01], summary: 要件定義の初版, approved_by: SH-16}
    """,
    "docs/00-project/impact-reviews.yaml": """
        items:
          - {id: "FN-001>docs/02-design/01-functions/functions.yaml", origin: FN-001, file: docs/02-design/01-functions/functions.yaml, stage: 設計, status: 要確認, fingerprint: a1}
          - {id: "FN-001>docs/02-design/02-screens/screens.yaml", origin: FN-001, file: docs/02-design/02-screens/screens.yaml, stage: 設計, status: 確認済, fingerprint: a1, result: 直した, by: SH-16, on: 2027-06-03}
    """,
}


def sources(files: dict[str, str]) -> tuple[dict, dict]:
    srcs = {rel: yaml.safe_load(textwrap.dedent(body)) for rel, body in files.items() if rel != "project.yaml"}
    project = (yaml.safe_load(textwrap.dedent(files.get("project.yaml", "project: {}"))) or {}).get("project") or {}
    return srcs, project


def page(files=FILES, **kw) -> tuple[dict, str]:
    srcs, project = sources(files)
    m = onboarding.model(srcs, CATALOG, project, "2027-06-05", **kw)
    body, _toc = onboarding.body_html(m)
    return m, body


def chapter(body: str, name: str) -> str:
    i = CHAPTERS.index(name)
    start = body.index(f">{name}</h2>")
    end = body.index(f">{CHAPTERS[i + 1]}</h2>") if i + 1 < len(CHAPTERS) else len(body)
    return body[start:end]


def text(fragment: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fragment))


def test_目録に社内向けの案件概要がある():
    d = next(x for x in CATALOG["documents"] if x["id"] == "DOC-X05")
    assert d["name"] == "案件概要"
    assert d["audience"] == "社内" and d["builtin"] == "onboarding"
    assert d["formats"] == ["html"] and d["map"] is False
    assert d["purpose"] and d["readers"]
    assert any("途中から" in r["who"] for r in d["readers"])


def test_14の章を順に出し_原本の値をそのまま載せる():
    _m, body = page()
    heads = re.findall(r'<h2 id="[^"]+">(?:<span class="no">[^<]*</span>)?([^<]+)</h2>', body)
    assert heads == CHAPTERS
    t = text(body)
    for want in ("試しの販売管理", "医療機器の卸", "受注から請求までを一つにつなぐ", "請求書の発行まで 5 営業日 → 2 営業日",
                 "2028-01-11 に稼働する", "受注の登録", "仕入と買掛", "別の案件で扱う", "取引はすべて企業間", "フルスクラッチで作る",
                 "ステアリング会議", "要件の承認", "案件の連絡の部屋"):
        assert want in t, want
    # 人は呼び名で出す（ID を見せない）
    assert "開発側の PM" in text(chapter(body, "体制と会議体"))
    assert "SH-16" not in text(chapter(body, "体制と会議体"))
    # 業務ごとの業務要件の数（数えた値だけ）
    biz = text(chapter(body, "業務の全体"))
    assert re.search(r"受注 2", biz) and re.search(r"請求 1", biz)


def test_読む順は_2_から_14_の章を_1_度ずつ_3_つの段に分けて引く():
    _m, body = page()
    first = chapter(body, CHAPTERS[0])
    stages = re.findall(r"<h3>([^<]+)</h3><p>読む章: (.*?)</p>", first)
    assert [s for s, _ in stages] == ["最初の 1 時間", "1 日目", "1 週目"]   # 設計 2 章 OB-4（Ju ほか V-B の週ごとの段）
    nums = [int(n) for _, links in stages for n in re.findall(r'<a href="#ob-[a-z-]+">(\d+) ', links)]
    assert sorted(nums) == list(range(2, len(CHAPTERS) + 1))


def test_作るものの規模は数えた値だけを出し_無い原本は0件と書かない():
    _m, body = page()
    t = text(chapter(body, "作るものの規模"))
    assert re.search(r"業務 2", t) and re.search(r"業務要件 3", t) and re.search(r"機能要件 2", t) and re.search(r"想定の画面 1", t)
    assert "—（まだ無い）" in t   # 設計の原本（画面一覧など）はまだ無い
    assert not re.search(r"画面（設計） 0", t)


def test_原本が無い章は欠けと書き_推測で埋めない():
    _m, body = page({"project.yaml": "project: {name: 空の案件}"})
    heads = re.findall(r'<h2 id="[^"]+">(?:<span class="no">[^<]*</span>)?([^<]+)</h2>', body)
    assert heads == CHAPTERS   # 章は消さない
    assert "まだ無い" in text(chapter(body, "目的と目標"))
    assert "質問の窓口が決まっていない" in text(chapter(body, "体制と会議体"))
    assert "0 件" in text(chapter(body, "まだ決まっていないこと"))
    assert "最初の版" in text(chapter(body, "前回からの変化"))


def test_範囲に対象外が無ければ_対象外の定めが無いと出す():
    files = dict(FILES)
    files["docs/01-requirements/01-requests/scope.yaml"] = "in_scope: [{item: 受注}]\n"
    _m, body = page(files)
    assert "対象外の定めが無い" in text(chapter(body, "範囲"))


def test_雛形の空の原本でも落ちない():
    blank = ROOT / "templates/blank/原本"
    srcs = {p.relative_to(blank).as_posix(): yaml.safe_load(p.read_text(encoding="utf-8"))
            for p in sorted(blank.rglob("*.yaml"))}
    assert len(srcs) > 20
    m = onboarding.model(srcs, CATALOG, {"name": "雛形"}, "2027-06-05")
    body, toc = onboarding.body_html(m)
    assert len(toc) >= len(CHAPTERS)
    assert "Traceback" not in body and "None" not in text(body)


def test_決定の経緯の欠けに札を付け_置き換えられた決定は出さない():
    _m, body = page()
    t = text(chapter(body, "決まったこと"))
    assert "DC-003" in t and "DC-001" in t
    assert "与信を超えた受注は保留にする" not in t   # DC-003 が置き換えた決定は行に出さない（DC-003 の「置き換えた決定」の列には出る。設計 3.1）
    assert t.index("DC-003") < t.index("DC-001")   # 新しい順
    files = dict(FILES)
    files["docs/00-project/decisions.yaml"] = "items: [{id: DC-009, decision: 根拠の無い決定, decided_on: 2027-05-01, decided_by: PM}]\n"
    _m, body = page(files)
    assert "経緯が無い" in text(chapter(body, "決まったこと"))
    assert re.search(r"計画 1", text(chapter(page()[1], "決まったこと")))   # 分野ごとの数（置き換えられた決定を除く）


def test_まだ決まっていないことは_回答待ちの問合せと_対応中のリスクと_設計の課題():
    _m, body = page()
    t = text(chapter(body, "まだ決まっていないこと"))
    assert "INQ-001" in t and "INQ-003" in t and "INQ-002" not in t   # 反映済は出さない
    assert "内部" in t and "顧客" in t   # 回答する側を列に出す
    assert "RK-02" in t and "RK-01" in t and "RK-03" not in t
    assert t.index("RK-02") < t.index("RK-01")   # 影響の大きい順
    assert "受注の保留の扱いが要件と設計で食い違う" in t   # 設計の課題を持つ最新の設計の実行の記録から
    assert "20270601-0900-design" in t


def test_用語は確定したものを原本で多く使われる順に():
    _m, body = page()
    t = text(chapter(body, "最初に覚える言葉"))
    assert "受注" in t and "与信" in t and "候補の語" not in t
    assert t.index("医療機関からの注文") < t.index("取引先ごとの売掛の上限")   # 受注の方が多く出る
    assert "オーダー" in t   # 避ける言い方


def test_案件概要を作っても_渡した原本を書き換えない():
    """原本はほかの文書と共有する。用語に数を書き足すと、後で作る用語集・要件定義書の表に余計な項目が出る。"""
    srcs, project = sources(FILES)
    before = copy.deepcopy(srcs)
    onboarding.body_html(onboarding.model(srcs, CATALOG, project, "2027-06-05"))
    assert srcs == before


def test_前回からの変化は_要確認の組を文書ごとに数える():
    m, body = page(doc_of_rel={"docs/02-design/01-functions/functions.yaml": ["DOC-D02"],
                               "docs/02-design/02-screens/screens.yaml": ["DOC-D03"]})
    t = text(chapter(body, "前回からの変化"))
    assert "req/v1" in t or "要件定義の承認" in t
    assert "要件定義の初版" in t
    assert re.search(r"後の工程の文書への反映をまだ確かめていない物: 1 件", t) and "確かめ終えた物 1 件" in t
    assert "DOC-D02" in t
    assert m["stale_pairs"] == 1


def test_冒頭に鮮度の札がある():
    _m, body = page()
    head = body[:body.index("</h2>")] if "</h2>" in body else body
    band = re.search(r'<div class="fresh">(.*?)</div>', body, re.S)
    assert band, head
    b = text(band.group(1))
    assert "2027-06-05" in b and "req/v1" in b and "まだ確かめていない物 1 件" in b


def test_同じ原本からは同じ頁になる():
    assert page()[1] == page()[1]


def test_検査は欠けを警告し_フェーズゲートでは要確認の残りをエラーにする():
    srcs, _ = sources({"project.yaml": "project: {}", "docs/00-project/impact-reviews.yaml": FILES["docs/00-project/impact-reviews.yaml"],
                       "docs/00-project/decisions.yaml": "items: [{id: DC-009, decision: 根拠の無い決定, decided_on: 2027-05-01, decided_by: PM}]\n"})
    found = onboarding.check(srcs)
    codes = {(lv, code) for lv, code, _msg in found}
    assert ("警告", "OB-C1") in codes and ("警告", "OB-C5") in codes
    assert not any(lv == "エラー" for lv, _c, _m in found)
    msgs = " ".join(msg for _lv, _c, msg in found)
    assert "plan.yaml" in msgs and "DC-009" in msgs and "窓口" in msgs
    gate = onboarding.check(srcs, gate=True)
    assert ("エラー", "OB-C5") in {(lv, c) for lv, c, _ in gate}
    # PJ 計画と範囲の原本そのものが無いのは、フェーズゲートでも止めない（PJ 計画の検査 O1〜O3・Z1〜Z5 が plan.yaml の無い案件を見ないのと同じ。
    # 凍結の直前の見本 tests/harness/test_frozen_sample.py と OB1 がぶつかった 2026-12-25 の判断）。書いた原本の欄の欠けは下の試験で止める
    assert ("エラー", "OB-C1") not in {(lv, c) for lv, c, _ in gate}
    full, _ = sources(FILES)
    full["docs/00-project/impact-reviews.yaml"] = {"items": []}
    assert [x for x in onboarding.check(full, gate=True) if x[0] == "エラー"] == []
    assert [c for _lv, c, msg in onboarding.check(full) if "DC-002" in msg] == ["OB-C1"]   # 根拠の無い決定は警告だけ


def test_render_は案件概要を社内向けの名前で作り_成果物一覧とPJ計画書に窓口を出さない(tmp_path):
    import render
    from test_render import make
    files = {k: v for k, v in FILES.items() if k != "project.yaml"}
    root = make(tmp_path, files)
    (root / "project.yaml").write_text(textwrap.dedent(FILES["project.yaml"]), encoding="utf-8")
    out = tmp_path / "out"
    render.render(root, out, today="2027-06-05")
    hits = sorted(out.rglob("*DOC-X05_*.html"))
    assert [h.name for h in hits] == ["_DOC-X05_案件概要.html"]   # 社内向け: 名前が _ で始まり Pages に出ない
    x05 = hits[0].read_text(encoding="utf-8")
    assert "案件の連絡の部屋" in x05 and '<figure class="fig"' in x05   # 図は既存の部品（範囲の図など）
    assert "assets/doc.css" in x05   # 案件の文書と同じ頁の枠
    assert "DOC-X05" not in (out / "index.html").read_text(encoding="utf-8")   # 成果物一覧に出さない
    assert "DOC-X05" in (out / "_trace.html").read_text(encoding="utf-8")
    for p in out.rglob("DOC-P01_*.html"):
        assert "案件の連絡の部屋" not in p.read_text(encoding="utf-8")   # 受け入れの窓口は客先向けの PJ 計画書に出さない
    import site_links
    bad = [b for b in site_links.check(out) if "DOC-X05" in b]
    assert bad == []   # 設計 5 章 OB-C4: 社内向けの頁もリンク切れの検査の対象（ファイル名の _ では外さない）


def test_窓口が無いだけではフェーズゲートでも止めない():
    full, _ = sources(FILES)
    full["docs/01-requirements/04-plan/plan.yaml"] = {k: v for k, v in full["docs/01-requirements/04-plan/plan.yaml"].items() if k != "onboarding"}
    found = onboarding.check(full, gate=True)
    assert [(lv, c) for lv, c, msg in found if "窓口" in msg] == [("警告", "OB-C1")]   # 設計 2 章 OB-8: 止めはしない


def test_spec_check_は案件概要の欠けを出し_章の欄と要確認の残りはフェーズゲートで止め_窓口と根拠は止めない(tmp_path):
    import test_spec_check as T
    files = {
        T.R("plan.yaml"): "team: [{role: PM, who: SH-01}]\n",   # purpose・project_goals・meetings・大日程・マイルストーン・窓口が無い
        T.R("scope.yaml"): "in_scope: [{item: 受注}]\nout_of_scope: [{item: 仕入, reason: 別の案件}]\n",
        "docs/00-project/decisions.yaml": "items: [{id: DC-009, decision: 根拠の無い決定, decided_on: 2027-05-01, decided_by: PM, affects: [FN-001]}]\n",
        "docs/00-project/impact-reviews.yaml": FILES["docs/00-project/impact-reviews.yaml"],
    }
    root = T.make(tmp_path, files)

    def items(release=None):
        import spec_check
        return {(i["level"], i["code"]) for i in spec_check.run(root, release, False).items if i["code"] in ("OB1", "OB2", "OB5")}
    work = items()
    assert {("warn", "OB1"), ("warn", "OB5")} <= work and ("info", "OB2") in work
    gate = items("req")
    assert {("error", "OB1"), ("error", "OB5"), ("info", "OB2")} <= gate
    assert ("error", "OB2") not in gate


def test_原本そのものが無いのは止めず_書いた原本の欄の欠けはフェーズゲートで止める():
    empty, _ = sources({"project.yaml": "project: {}"})
    got = onboarding.findings(empty)
    assert {c for c, _w, _m in got} == {"OB2"}                          # plan.yaml・scope.yaml が無い: 止めない（低）
    assert any("plan.yaml" in m for _c, _w, m in got) and any("scope.yaml" in m for _c, _w, m in got)
    part, _ = sources({"project.yaml": "project: {}",
                       "docs/01-requirements/04-plan/plan.yaml": "team: [{role: PM, who: SH-01}]\n",
                       "docs/01-requirements/01-requests/scope.yaml": "in_scope: [{item: 受注}]\n"})
    gate = {(lv, c) for lv, c, _m in onboarding.check(part, gate=True)}
    assert ("エラー", "OB-C1") in gate                                   # 書いた原本の 2・3・8・9 章の欄の欠け


def test_spec_check_は_PJ_計画の無い案件で_OB1_を出さない(tmp_path):
    import spec_check
    import test_spec_check as T
    root = T.make(tmp_path, {})
    got = {(i["level"], i["code"]) for i in spec_check.run(root, "req", False).items if i["code"].startswith("OB")}
    assert ("error", "OB1") not in got and ("warn", "OB1") not in got


# ---------------------------------------------------------------- 独立レビュー（rev83）の指摘 2・7: 確かめていないことを 0 件と見せない
REV_FILE = "docs/00-project/impact-reviews.yaml"


def _gate_codes(srcs):
    return {(lv, c) for lv, c, _m in onboarding.check(srcs, gate=True)}


def _unconfirmed_shown(files):
    m, body = page(files)
    band = text(re.search(r'<div class="fresh">(.*?)</div>', body, re.S).group(1))
    week = [a for s, q, a, _ in m["questions"] if s == "1 週目"]
    head = text(chapter(body, "前回からの変化"))
    return band, week, head


def test_影響の記録が無い_読めない_状態が決まった語でないときは_0_件でなく未確認と出し_関門で止める():
    cases = {
        "記録が無い": {k: v for k, v in FILES.items() if k != REV_FILE},
        "読めない": {**FILES, REV_FILE: "items: [\n"},
        "状態が決まった語でない": {**FILES, REV_FILE: "items:\n  - {id: 'FN-001>a.yaml', origin: FN-001, file: a.yaml, status: 未確認}\n"},
        "人と結果の無い確認済": {**FILES, REV_FILE: "items:\n  - {id: 'FN-001>a.yaml', origin: FN-001, file: a.yaml, status: 確認済}\n"},
    }
    for why, files in cases.items():
        if why == "読めない":
            srcs, _ = sources({k: v for k, v in files.items() if k != REV_FILE})
            srcs[REV_FILE] = {"_broken": True}
            m = onboarding.model(srcs, CATALOG, {}, "2027-06-05")
            body, _ = onboarding.body_html(m)
            band = text(re.search(r'<div class="fresh">(.*?)</div>', body, re.S).group(1))
            week = [a for s, q, a, _ in m["questions"] if s == "1 週目"]
            head = text(chapter(body, "前回からの変化"))
        else:
            band, week, head = _unconfirmed_shown(files)
            srcs, _ = sources(files)
        # 記録が無いときは冒頭の帯に出さず、13 章だけに書く。記録はあるのに数えられないときは帯にも出す（どちらも 0 件と見せない）
        assert ("数は分からない" in band) == (why != "記録が無い") and "0 件" not in band, why
        assert week and all("数は分からない" in a and "0 件" not in a for a in week), why
        assert "数は分からない" in head and "0 件" not in head, why
        assert ("エラー", "OB-C5") in _gate_codes(srcs), why


def test_前回の承認も設計の実行も無い案件は_影響の記録が無くても止めない():
    files = {k: v for k, v in FILES.items() if k not in (REV_FILE, "docs/00-project/revisions.yaml")
             and not k.startswith("docs/00-project/runs/")}
    srcs, _ = sources(files)
    assert ("エラー", "OB-C5") not in _gate_codes(srcs)
    _m, body = page(files)
    assert "0 件" not in text(re.search(r'<div class="fresh">(.*?)</div>', body, re.S).group(1))


# ---------------------------------------------------------------- 指摘 4: 原本の書き方の揺れで落ちない
def test_日付のキーや並びでない欄があっても落ちず_1_つの書き方の_ID_は_1_件として読む():
    files = {**FILES,
             "docs/01-requirements/shared/calendar.yaml": "cal: {2027-01-01: 元日}\n",
             "docs/01-requirements/01-requests/scope.yaml": "in_scope: 3\nout_of_scope: 作らないもの\n",
             "docs/00-project/decisions.yaml": textwrap.dedent("""
                 items:
                   - {id: DC-001, decision: 古い決定, decided_on: 2027-03-05, decided_by: PM, basis: RFP-002}
                   - {id: DC-002, decision: 新しい決定, decided_on: 2027-04-20, decided_by: PM, basis: INQ-005, supersedes: DC-001, affects: FN-001}
             """)}
    m, body = page(files)
    assert [d["id"] for d in m["decisions"]] == ["DC-002"]                    # 1 つの書き方の supersedes も効く
    assert m["decisions"][0]["basis"] == ["INQ-005"] and m["decisions"][0]["affects"] == ["FN-001"]
    assert "I N Q" not in text(body)
    srcs, _ = sources(files)
    onboarding.findings(srcs)                                                 # 検査も落ちない


def test_render_は案件概要が作れなくても他の文書を作り_エラーとして残す(tmp_path, monkeypatch):
    import render
    import test_render as TR
    root = TR.make(tmp_path, TR.LINKED)
    def boom(*a, **k):
        raise RuntimeError("試しの壊れ")
    monkeypatch.setattr(onboarding, "body_html", boom)
    out = root / "deliverables"
    res = render.render(root, out, today="2027-06-05")
    assert any("DOC-X05" in e and "試しの壊れ" in e for e in res["errors"])
    assert list(out.rglob("DOC-R02_*.html"))


# ---------------------------------------------------------------- 指摘 5: 日をまたいでも作り直しの検査で落ちない
def test_日付で変わる所は比べる前に除き_ほかは同じ頁になる():
    import render
    a = onboarding.body_html(onboarding.model(*_src_proj(), "2027-05-20"))[0]
    b = onboarding.body_html(onboarding.model(*_src_proj(), "2027-06-05"))[0]
    assert a != b
    assert render.norm(a) == render.norm(b)


def _src_proj():
    srcs, project = sources(FILES)
    return srcs, CATALOG, project


# ---------------------------------------------------------------- 指摘 6: 確かめの問いの答えを当てずっぽうにしない
def test_問いの答えは名前が合うものだけで_合わなければまだ書かれていないと出す():
    files = dict(FILES)
    files["docs/01-requirements/04-plan/plan.yaml"] = FILES["docs/01-requirements/04-plan/plan.yaml"].replace(
        "          - {name: ステアリング会議, frequency: 月 1 回, decides_here: 要件の承認}",
        "          - {name: 変更管理会議, frequency: 随時, decides_here: 変更の承認}\n"
        "          - {name: ステアリング会議, frequency: 月 1 回, decides_here: 要件の承認}").replace(
        "          - {name: 要件の承認, date: 2027-05-28, gate: req/v1}",
        "          - {name: 稼働判定, date: 2027-12-20}\n          - {name: 要件の承認, date: 2027-05-28, gate: req/v1}").replace(
        "            - {aspect: 納期, goal: 2028-01-11 に稼働する",
        "            - {aspect: 納期, goal: 2027-09-30 に設計を凍結する, criteria: a, when: b}\n            - {aspect: 納期, goal: 2028-01-11 に稼働する")
    m, _ = page(files)
    ans = {q: a for _s, q, a, _ in m["questions"]}
    assert ans["要件の承認はどの会議体でするか"] == "ステアリング会議"
    assert ans["稼働はいつか"] == "2028-01-11"
    plan = FILES["docs/01-requirements/04-plan/plan.yaml"].replace("          - {name: 稼働, date: 2028-01-11}\n", "").replace(
        "decides_here: 要件の承認", "decides_here: 進み具合の確認")
    m, _ = page({**FILES, "docs/01-requirements/04-plan/plan.yaml": plan})
    ans = {q: a for _s, q, a, _ in m["questions"]}
    assert ans["稼働はいつか"] == "まだ書かれていない" and ans["要件の承認はどの会議体でするか"] == "まだ書かれていない"


# ---------------------------------------------------------------- 指摘 9: 決定の表を枠に収める
def test_決定の表は決めたことを短く切り_全文は決定の記録へつなぎ_影響する_ID_は_5_件までと件数():
    long = "与信を超えた受注は" + "経理が承認したら確定し、" * 12 + "それまでは保留にする"
    affects = [f"FN-{i:03d}" for i in range(1, 9)]
    dec = f"items:\n  - {{id: DC-010, decision: {long}, decided_on: 2027-05-01, decided_by: PM, basis: [INQ-005], affects: [{', '.join(affects)}]}}\n"
    _m, body = page({**FILES, "docs/00-project/decisions.yaml": dec})
    t = text(chapter(body, "決まったこと"))
    assert long not in t and "…" in t and "DOC-P14" in t
    assert "8 件" in t and "FN-005" in t and "FN-006" not in t


# ---------------------------------------------------------------- 指摘 10: OB1 は頁と同じ値で判定する
def test_OB1_は欄があるかでなく頁に出る値で判定する():
    plan = textwrap.dedent("""
        purpose: [{text: 受注をつなぐ}]
        project_goals: {policy: 守る}
        team: [{role: ''}]
        meetings: [{name: 定例}]
        master_schedule: {from: "2027-03"}
        milestones: [{name: 稼働, date: 2028-01-11}]
    """)
    srcs, _ = sources({**FILES, "docs/01-requirements/04-plan/plan.yaml": plan})
    msgs = [msg for code, _w, msg in onboarding.findings(srcs) if code == "OB1"]
    assert any("project_goals" in x for x in msgs) and any("team" in x for x in msgs) and any("master_schedule" in x for x in msgs)
    assert not any("purpose" in x or "meetings" in x or "milestones" in x for x in msgs)


# ---------------------------------------------------------------- 見直し（4904f372）の B: 比べない所は今日の線だけ
PLAN_REL = "docs/01-requirements/04-plan/plan.yaml"


def test_大日程の図は今日の線だけを比べず_フェーズの月の直しは比べる():
    srcs, project = sources(FILES)
    fig = onboarding.default_figure(srcs, "2027-05-20")
    import itertools
    import diagrams
    import render

    def body(s, today):
        diagrams._seq = itertools.count(1)   # 図の通し番号は 1 回の作りの中の数（別々に作った頁どうしで比べるため戻す）
        return onboarding.body_html(onboarding.model(s, CATALOG, project, today), figure=onboarding.default_figure(s, today))[0]
    a, b = body(srcs, "2027-05-20"), body(srcs, "2027-06-05")          # 月をまたぐ（今月の線が動く）
    assert '<figure class="fig"' in a and fig is not None
    assert render.norm(a) == render.norm(b)
    moved = dict(FILES)
    moved[PLAN_REL] = FILES[PLAN_REL].replace('end: "2027-05"', 'end: "2027-06"')
    assert moved[PLAN_REL] != FILES[PLAN_REL]
    srcs2, _ = sources(moved)
    assert render.norm(body(srcs2, "2027-06-05")) != render.norm(b)    # フェーズの終わりの月を直したら違う


def test_PJ計画書を作る案件も作らない案件も_フェーズの日付の作り直し忘れを止める(tmp_path):
    import render
    from test_render import make
    for mode in ("作る", "作らない"):
        files = {k: v for k, v in FILES.items() if k != "project.yaml"}
        if mode == "作らない":
            files["docs/00-project/tailoring.yaml"] = ("items:\n  - {doc: DOC-P01, create: 作成しない, show: 内部管理, "
                                                       "reason: 発注元の様式を使う, decided_on: 2027-03-01}\n")
        (tmp_path / mode).mkdir()
        root = make(tmp_path / mode, files)
        out = root / "deliverables"
        render.render(root, out)
        assert render.check(root, out) == [], mode
        p = root / PLAN_REL
        p.write_text(p.read_text(encoding="utf-8").replace('end: "2027-05"', 'end: "2027-06"'), encoding="utf-8")
        diffs = render.check(root, out)
        assert any("DOC-X05" in d for d in diffs), (mode, diffs)


# ---------------------------------------------------------------- 見直し（4904f372）の C: 表が枠からはみ出さない
@__import__("pytest").mark.needs_chromium
def test_案件概要の表は_1280px_と_390px_で枠からはみ出さない(tmp_path):
    import pytest
    sync_api = pytest.importorskip("playwright.sync_api")
    import render
    from test_render import make
    long = "与信を超えた受注は" + "経理が承認したら確定し、" * 12 + "それまでは保留にする"
    by = "開発側の PM と発注元の業務の責任者と経理の担当（月末の締めの会議で合意）"
    files = {k: v for k, v in FILES.items() if k != "project.yaml"}
    files["docs/00-project/decisions.yaml"] = (
        "items:\n"
        f"  - {{id: DC-010, decision: {long}, decided_on: 2027-05-01, decided_by: {by}, basis: [INQ-005, RFP-002, INQ-001], "
        f"affects: [{', '.join(f'FN-{i:03d}' for i in range(1, 9))}], supersedes: [DC-002, DC-003]}}\n"
        "  - {id: DC-011, decision: 根拠の無い決定}\n")
    root = make(tmp_path, files)
    out = root / "deliverables"
    render.render(root, out, today="2027-06-05")
    page = next(out.rglob("_DOC-X05_*.html"))
    with sync_api.sync_playwright() as pw:
        try:
            br = pw.chromium.launch()
        except Exception as e:  # noqa: BLE001
            pytest.skip(f"Chromium を起動できない: {e}")
        bad = []
        for w in (1280, 390):
            pg = br.new_page(viewport={"width": w, "height": 900})
            pg.goto(page.as_uri())
            got = pg.evaluate("""() => [...document.querySelectorAll('.table-wrap')].map(e => ({
                label: e.getAttribute('aria-label'), box: e.clientWidth, table: e.scrollWidth}))
                .filter(x => x.table > x.box + 1)""")
            bad += [(w, g["label"], g["box"], g["table"]) for g in got]
            pg.close()
        br.close()
    assert not bad


# ---------------------------------------------------------------- 見直し（7eb0726f）の G: 期間の外の注記も比べない
@__import__("pytest").mark.parametrize("a,b", [
    ("2027-02-20", "2027-03-05"),   # 期間（2027-03 から 2028-03）の外から中へ入る: 注記が消え、今月の線が出る
    ("2027-01-20", "2027-02-05"),   # 期間の前で月が変わる: 注記の月だけが変わる
    ("2028-04-20", "2028-05-05"),   # 期間の後で月が変わる
])
def test_大日程の期間の外の注記も_月が変わっても比べない(a, b):
    import itertools
    import diagrams
    import render
    srcs, project = sources(FILES)

    def body(today):
        diagrams._seq = itertools.count(1)
        return onboarding.body_html(onboarding.model(srcs, CATALOG, project, today), figure=onboarding.default_figure(srcs, today))[0]
    x, y = body(a), body(b)
    assert "表の期間の外" in x + y   # 注記が出る形を試している
    assert render.norm(x) == render.norm(y)


# ---------------------------------------------------------------- はじめて参画する人に通じる文と、読み比べられる形
TRACE = "原本との対応（社内向け）"   # 社内向けの別の頁の名前。ここだけは「原本」を書いてよい
SCOPE_REL = "docs/01-requirements/01-requests/scope.yaml"
BR_REL = "docs/01-requirements/02-business/business-requirements.yaml"
RICH = {**FILES,
        SCOPE_REL: """
            in_scope:
              - {item: 電話とメールの注文を営業事務が画面から登録する, label: 受注の登録, source: [RQ-005]}
              - {item: 締めと請求書の発行, source: [RFP-024]}
              - {item: 操作の説明の資料, label: 案内の資料, source: [RFP-074]}
            out_of_scope:
              - {item: 仕入と買掛, reason: 別の案件で扱う}
            assumptions:
              - {text: 取引はすべて企業間, source: [RFP-005]}
            constraints:
              - {text: フルスクラッチで作る, source: [RFP-067], decided_by: [DC-001]}
        """,
        BR_REL: """
            processes:
              - {id: BP-01, name: 受注}
              - {id: BP-02, name: 請求}
            items:
              - {id: BR-001, title: 受注を登録する, process: BP-01, requests: [RQ-005]}
              - {id: BR-003, title: 請求を確定する, process: BP-02, source: [RFP-024]}
        """}


def _tables(fragment: str) -> dict[str, tuple[list[str], list[list[str]]]]:
    """節の名前 → (見出しの並び, 行の並び)。"""
    out = {}
    for h, sec in re.findall(r"<h[34]>(.*?)</h[34]>(.*?)(?=<h[34]>|<h2|$)", fragment, re.S):
        out[text(h).strip()] = ([text(x).strip() for x in re.findall(r"<th[^>]*>(.*?)</th>", sec, re.S)],
                                [[text(c).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)]
                                 for r in re.findall(r"<tbody[^>]*>(.*?)</tbody>", sec, re.S)])
    return out


def _blank_page() -> str:
    blank = ROOT / "templates/blank/原本"
    srcs = {p.relative_to(blank).as_posix(): yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(blank.rglob("*.yaml"))}
    return onboarding.body_html(onboarding.model(srcs, CATALOG, {"name": "雛形"}, "2027-06-05"))[0]


def test_頁に作り方の語を出さない():
    """「原本」「YAML」は作る側の語で、はじめて参画する人には分からない。元のファイルは社内向けの対応表の頁で引く。"""
    no_reviews = {k: v for k, v in FILES.items() if k != REV_FILE}
    for name, body in {"全部ある": page(RICH)[1], "空": page({"project.yaml": "project: {name: 空の案件}"})[1], "記録が無い": page(no_reviews)[1],
                       "公開": page(RICH, public=True)[1], "雛形": _blank_page()}.items():
        t = text(body).replace(TRACE, "")
        assert not re.findall(r".{0,20}(?:原本|YAML|ya?ml|design_issues|要確認の組).{0,10}", t), name
    assert TRACE in text(page(RICH)[1])                                       # 社内の版は、元のファイルの引き方を案内する


def test_目録の案件概要の説明にも作り方の語を出さない():
    d = next(x for x in CATALOG["documents"] if x["id"] == "DOC-X05")
    shown = " ".join([d["purpose"], d["summary"], *(f'{r["who"]} {r["why"]}' for r in d["readers"])])
    assert "原本" not in shown and "YAML" not in shown


def test_最初の章は_何の頁かを参画する人に向けて書く():
    first = text(chapter(page(RICH)[1], CHAPTERS[0]))
    assert "要件・設計・計画の文書の要点を 1 枚にまとめた物" in first


def test_記録が無いときの未確認は_冒頭に出さず_13_章に何の数かが分かる文で書く():
    body = page({k: v for k, v in FILES.items() if k != REV_FILE})[1]
    band = text(re.search(r'<div class="fresh">(.*?)</div>', body, re.S).group(1))
    assert "未確認" not in band and "まだ確かめていない" not in band and "ファイル" not in band
    t = text(chapter(body, "前回からの変化"))
    assert "要件や決定の変更のうち、後の工程の文書への反映をまだ確かめていない物: 記録が無いので数は分からない" in t


def test_承認の日付が書かれていなければ_空の括弧を出さない():
    files = {**FILES, "docs/00-project/revisions.yaml": "revisions:\n  - {version: req/v2, docs: [DOC-R01], summary: 直し, approved_by: SH-16}\n"}
    t = text(page(files)[1])
    assert "（）" not in t and "req/v2（日付の記載が無い）" in t


def test_作るものと作らないものは_どちらも表で_作るものに中身と業務を出す():
    got = _tables(chapter(page(RICH)[1], "範囲"))
    assert got["作るもの"][0] == ["作るもの", "中身", "対応する業務"]
    assert got["作るもの"][1] == [["受注の登録", "電話とメールの注文を営業事務が画面から登録する", "受注"],
                                ["締めと請求書の発行", "—", "請求"], ["案内の資料", "操作の説明の資料", "—"]]
    assert got["作らないもの"] == (["作らないもの", "理由"], [["仕入と買掛", "別の案件で扱う"]])
    assert got["前提と制約"][0] == ["区分", "内容", "根拠"]
    assert got["前提と制約"][1] == [["前提", "取引はすべて企業間", "RFP-005"], ["制約", "フルスクラッチで作る", "RFP-067 DC-001"]]


def test_設計の課題も表で出す():
    files = {**RICH, "docs/00-project/runs/20270601-0900-design.yaml":
             "run_id: 20270601-0900-design\ndesign_issues: [機能 FN-001 の扱いが要件と設計で食い違う, 帳票の項目が決まらない]\n"}
    got = _tables(chapter(page(files)[1], "まだ決まっていないこと"))
    heads, rows = next(v for k, v in got.items() if k.startswith("設計の課題"))
    assert heads == ["No", "課題", "関わる ID"]
    assert rows == [["1", "機能 FN-001 の扱いが要件と設計で食い違う", "FN-001"], ["2", "帳票の項目が決まらない", "—"]]


def test_読む順の章のほかは_節の中身をどれも表にし_箇条書きと混ぜない():
    """同じ章で対になる節・並べて比べる節は同じ形にする。箇条書きと表が混ざると、列が無い側の中身と理由が抜ける。"""
    body = page(RICH)[1]
    for name in CHAPTERS[1:]:
        sec = chapter(body, name)
        assert "<ul>" not in sec and "<ol>" not in sec, name
        bare = [h for h, (heads, _rows) in _tables(sec).items() if not heads and not h.endswith("0 件") and "数は分からない" not in h]
        assert bare == [], name                                               # 中身のある節は表


def test_業務の全体に_システム要件定義書と同じシステム化業務フローを業務全体図の後に置き_元の節へつなぐ():
    calls = []

    def fig(kind, **kw):
        calls.append(kind)
        return f"[{kind}]"
    srcs, project = sources(RICH)
    m = onboarding.model(srcs, CATALOG, project, "2027-06-05")
    body, _ = onboarding.body_html(m, figure=fig, href=lambda did: f"../x/{did}.html")
    sec = chapter(body, "業務の全体")
    assert re.findall(r"\[([a-z_]+)\]", sec) == ["business_overview", "system_flow"]     # 流れの図は 1 枚だけ（業務の並びの図は業務要件定義書にある）
    assert "業務ごとの業務要件" in text(sec)                                              # 業務の一覧は表に残る
    part = next(p for d in CATALOG["documents"] if d["id"] == "DOC-R02" for p in d["parts"]
                if any(f.get("kind") == "system_flow" for f in p.get("figures") or []))
    assert f'href="../x/DOC-R02.html#p{part["part"]}"' in sec and part["name"] in text(sec)


# ---------------------------------------------------------------- ID の読み方
def _guide(body: str) -> dict:
    return _tables(chapter(body, CHAPTERS[0]))


def test_最初の章の読む順の後に_ID_の読み方があり_文書の_ID_の組み立てを目録の凡例から出す():
    body = page(RICH)[1]
    first = chapter(body, CHAPTERS[0])
    assert first.index("<h3>1 週目</h3>") < first.index("<h3>ID の読み方</h3>")
    heads, rows = _guide(body)["文書の ID"]
    t = " ".join(" ".join(r) for r in rows)
    for letter, what in CATALOG["legend"]["stages"].items():
        assert [r for r in rows if letter in r and what in r], letter
    for no in CATALOG["legend"]["numbers"]:
        assert str(no) in t, no
    assert "DOC-{" not in text(first)                                         # 組み立ては記号でなく例で示す


def test_この頁に出る文書の中の_ID_は_種類が全部_ID_の読み方の表にある():
    import id_shapes
    for name, body in {"全部ある": page(RICH)[1], "ID の多い案件": page({**RICH, "docs/00-project/decisions.yaml": "items:\n  - {id: DC-010, decision: 決め事, "
                       "decided_on: 2027-05-01, decided_by: PM, basis: [INQ-005, NF-01, AR-02], affects: [API-095, BT-01, IF-05, DP-03, EN-049]}\n"})[1]}.items():
        rest = body.replace(chapter(body, CHAPTERS[0]), "")
        used = {m.group(1) for m in re.finditer(r"(?<![A-Za-z0-9_-])([A-Z]{1,4})-\d+", text(rest))} & set(id_shapes.KINDS)
        heads, rows = _guide(body)["文書の中の ID"]
        assert heads == ["頭の文字", "何の番号か", "例", "一覧が載っている文書"]
        assert used and used == {r[0] for r in rows}, name
        for r in rows:
            assert r[1] == id_shapes.KIND_NAMES[r[0]] and r[2].startswith(r[0] + "-") and r[3] not in ("", "—"), (name, r)


def test_公開に出す版の_ID_の読み方は_公開に載らない文書の名前を出さない():
    import copy
    import tailor
    cat = copy.deepcopy(CATALOG)
    for d in cat["documents"]:
        d["tailoring"] = {"pages": "出す" if d["id"] == "DOC-X05" or not tailor.internal(d) else "出さない", "create": "作成する"}
    files = {**RICH, "docs/00-project/runs/20270601-0900-design.yaml": "run_id: r\ndesign_issues: [作業 ES-01 の見直し]\n"}
    srcs, project = sources(files)
    row = lambda public: next(r for r in _guide(onboarding.body_html(  # noqa: E731
        onboarding.model(srcs, cat, project, "2027-06-05", public=public))[0])["文書の中の ID"][1] if r[0] == "ES")
    assert "見積内訳" in row(False)[3] and "見積内訳" not in row(True)[3] and "DOC-P90" not in row(True)[3]


def test_ID_の読み方の番号の意味は_成果物一覧の凡例の但し書きを写さず_ひと言で書く():
    rows = [r for r in _guide(page(RICH)[1])["文書の ID"][1] if r[0] == "番号"]
    assert len(rows) == len(CATALOG["legend"]["numbers"])
    assert [r for r in rows if "。" in r[2] or len(r[2]) > 40 or r[2].count("（") != r[2].count("）")] == []


def test_対応する業務の決め方と_空欄の意味を_表の前に書く():
    sec = chapter(page(RICH)[1], "範囲")
    note = text(sec[sec.index("<h3>作るもの</h3>"):sec.index("<table", sec.index("<h3>作るもの</h3>"))])
    assert "同じ要望や RFP の項目を根拠に持つ業務要件の業務" in note and "「—」" in note


def test_規模の表の行の名前は_略語だけにしない():
    names = [r[1] for r in _tables("<h3>x</h3>" + chapter(page(RICH)[1], "作るものの規模"))["x"][1]]
    assert "CRUD の行" not in names and "機能とデータの組（どの機能がどのデータを作る・読む・直す・消すか）" in names


def test_図の下に_作る側への注記と_この頁に無い表への案内を出さない():
    import diagrams

    def fig(kind, **kw):
        f = diagrams.Fig(kind, "DOC-X05")
        f.long.append("BP-01")
        return f.wrap(100, 50, kind, purpose=kw.get("purpose"),
                      notes=["画面・機能・データは原本の機能の番号からたどった。全部の名前は下の表", "業務の順に 5 枚に分けた",
                             "アイコンの対応が無い技術らしい語（アイコンの対応表に足すと描ける）: SFTP"])
    srcs, project = sources(RICH)
    t = text(onboarding.body_html(onboarding.model(srcs, CATALOG, project, "2027-06-05"), figure=fig)[0])
    assert "短い名前" not in t and "下の表" not in t and "対応表に足す" not in t                             # 書き足すのは作る側。表は元の文書にある
    assert "業務の順に 5 枚に分けた" in t                                       # 読み方の注記は残す


def test_ID_の列は_見出しに_ID_と書く():
    files = {**RICH, "docs/02-design/07-infra/infra-design.yaml": "environments:\n  - {id: ENV-01, name: 開発, purpose: 作る}\n"}
    body = page(files)[1]
    rows = re.findall(r"<table.*?</table>", body, re.S)
    for tbl in rows:
        heads = [text(h).strip() for h in re.findall(r"<th[^>]*>(.*?)</th>", tbl, re.S)]
        first = [text(x).strip() for x in re.findall(r"<tbody[^>]*><tr><td[^>]*>(.*?)</td>", tbl, re.S)]
        if first and all(re.fullmatch(r"[A-Z]{2,4}-\d+", x) for x in first):
            assert heads[0] == "ID", heads


def test_決めた人は_文の途中で切らず_長い但し書きを外して出す():
    files = {**FILES, "docs/00-project/decisions.yaml": "items:\n  - {id: DC-010, decision: 決め事, decided_on: 2027-05-01, "
             "decided_by: 開発側の設計の担当（設計チームのリードが、採り直しの指摘を受けて案を出し、独立したレビューを通した）, basis: [INQ-005]}\n"}
    sec = text(chapter(page(files)[1], "決まったこと"))
    assert "開発側の設計の担当" in sec and "設計チームのリード" not in sec and "担当（" not in sec


def test_この文書についての根拠の表し方は_この頁の書き方の_ID_に合わせる():
    """ほかの文書は「No.」で示すが、案件概要は ID をそのまま出す。違うことを書くと ID の読み方と食い違う。"""
    import doc_map
    d = next(x for x in CATALOG["documents"] if x["id"] == "DOC-X05")
    got = dict(doc_map.about_sentences(d, [{"label": "RFP", "name": "提案依頼書"}]))["根拠の表し方"]
    assert "No." not in got and "ID" in got and "ID の読み方" in got and "提案依頼書" in got


def test_範囲の図に_もう決まった論点を未決として出さない():
    """決まった論点（決定済みの状態・答え・決めた日のどれかがある）を未決に数えると、作るものの表と食い違う。"""
    files = {**RICH, SCOPE_REL: RICH[SCOPE_REL] + """
            items:
              - {id: Q-01, question: メールの注文を入れるか, status: 決定済み}
              - {id: Q-02, question: 帳票は何種か, answer: 5 種}
              - {id: Q-03, question: 端末を配るか, decided_on: "2027-05-21"}
              - {id: Q-04, question: 休日の扱いをどうするか, due: TBD}
              - {id: Q-05, question: 消した論点か, status: 削除}
    """}
    srcs, _ = sources(files)
    fig = onboarding.default_figure(srcs, "2027-06-18")("scope", purpose="範囲")
    assert "未決 1）" in fig and "休日の扱い" in fig
    assert not [w for w in ("メールの注文を入れるか", "帳票は何種か", "端末を配るか", "消した論点か") if w in fig]
    files[SCOPE_REL] = files[SCOPE_REL].replace("due: TBD", "status: 決定済み")
    assert "境目が決まっていないもの" not in onboarding.default_figure(sources(files)[0], "2027-06-18")("scope", purpose="範囲")


@pytest.mark.parametrize("other", ["要確認", "確認済"])
def test_記録の同じ組の_2_行は_1_組と数える(other):
    """2 つの枝の記録を両方残すと同じ組が 2 行並ぶ。案件概要の数は、影響の確かめの道具と同じく 1 組にまとめる（backlog 629）。"""
    open_ = {"id": "FN-001>a.yaml", "origin": "FN-001", "file": "a.yaml", "status": "要確認"}
    second = dict(open_, status=other, by="担当", result="直した")
    for items in ([open_, second], [second, open_]):
        got = onboarding._impact({REV_FILE: {"items": items}}, {})
        assert (got["stale"], got["done"], [f["count"] for f in got["by_file"]]) == (1, 0, [1]), (items, got)


def test_言葉の使われている回数は_計画の版の写しと見直しの記録の字を数えない():
    import onboarding as OB
    srcs = {"docs/shared/glossary.yaml": {"items": [{"id": "T-1", "term": "棚卸", "status": "確定"}]}, "docs/01-requirements/04-plan/plan.yaml": {"a": "棚卸の画面"}}
    copies = {"docs/00-project/plan-baselines/v1.yaml": {"a": "棚卸 棚卸"}, "docs/00-project/plan-reviews.yaml": {"a": "棚卸"}}
    assert [x["_count"] for x in OB._terms(srcs | copies)] == [x["_count"] for x in OB._terms(srcs)] == [1]
