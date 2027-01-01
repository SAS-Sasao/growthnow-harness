"""PJ 計画書の「文書管理」（フォルダ構成と配置・版数・改版履歴・ファイル名・保管と廃棄・アクセス権）と「レビュー管理」の分け方。"""
import re
import subprocess
from pathlib import Path

import pytest
import yaml

import deliverable_paths as DP
import diagrams as dg
import pj_manage as pm

ROOT = Path(__file__).resolve().parents[2]
PLAN = {"meta": {"title": "PJ 計画"}, "management": {"documents": {"place": {"name": "SharePoint"}}}}


@pytest.fixture(autouse=True)
def _default_catalog(monkeypatch):
    """render・render_slides は案件の目録とインフラ方針の環境を pj_manage.CATALOG・ENVIRONMENTS に残す。同じプロセスで先に走ったテストの目録を引き継がない。"""
    monkeypatch.setattr(pm, "CATALOG", None)
    monkeypatch.setattr(pm, "ENVIRONMENTS", None, raising=False)


def _catalog():
    return yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))["documents"]


def _tables(plan, skey):
    parts = pm.section_parts(skey, plan)
    return {parts[i - 1][1]: p for i, p in enumerate(parts) if p[0] == "table"}


def test_文書管理は配置と版数とファイル名と保管と権限を持ち_レビューの流れはレビュー管理にある():
    assert list(_tables(PLAN, "documents")) == ["版数の付け方", "改訂の承認の経路", "版を管理する対象の分担", "ファイル名の付け方", "アクセス権", "フォルダ構成と配置",
                                              "保管と廃棄"]
    assert list(_tables(PLAN, "review")) == ["レビューの依頼の場所", "フォルダ", "レビューの流れ"]
    keys = pm.GROUPS[None]
    assert keys.index("review") == keys.index("documents") + 1 and "review" not in pm.SECTION_KEYS
    versions = " ".join(str(c) for r in _tables(PLAN, "documents")["版数の付け方"][2] for c in r)
    for w in ("内容の改訂", "誤字・体裁の直し", "再び承認する", "開発側の PM"):
        assert w in versions, w


def test_フォルダ構成は置き場の関数から引き_社内の文書は出さない():
    docs = _catalog()
    p01 = next(d for d in docs if d["id"] == "DOC-P01")
    rows = _tables(PLAN, "documents")["フォルダ構成と配置"][2]
    by = {r[0]: r[1] for r in rows}
    assert "PJ 計画書" in by[f"{DP.OUT}/{DP.stage_dir(p01)}/"]
    text = " ".join(str(c) for r in rows for c in r)
    assert "社内" not in text and "レビュー指摘表" in text
    assert not any(str(d["name"]) in text for d in docs if d.get("audience") == "社内")
    example = str(_tables(PLAN, "documents")["ファイル名の付け方"][2][0])
    assert DP.file_stem(p01) in example


def test_フォルダ構成は設計とテストを段のフォルダごとに出し_テストの段は対になる工程を添える():
    """客先が工程ごとに文書を探せ、V 字の対が置き場で分かるようにする（オーナー 2026-12-25）。"""
    docs = _catalog()
    rows = _tables(PLAN, "documents")["フォルダ構成と配置"][2]
    by = {r[0]: r[1] for r in rows}
    d01, d21, t03 = (next(d for d in docs if d["id"] == x) for x in ("DOC-D01", "DOC-D21", "DOC-T03"))
    assert "方式設計書" in by[f"{DP.OUT}/30-設計/31-基本設計/"] and "機能詳細設計書" in by[f"{DP.OUT}/30-設計/32-詳細設計/"]
    assert f"{DP.OUT}/30-設計/" not in by and f"{DP.OUT}/40-テスト/" not in by
    assert by[f"{DP.OUT}/40-テスト/42-内部結合テスト/"].startswith("内部結合テスト仕様書")
    assert "詳細設計と対" in by[f"{DP.OUT}/40-テスト/42-内部結合テスト/"]
    assert "基本設計と対" in by[f"{DP.OUT}/40-テスト/43-外部結合テスト/"]
    assert "要件定義と対" in by[f"{DP.OUT}/40-テスト/44-総合テスト/"]
    assert all(DP.join(DP.OUT, DP.stage_dir(d), DP.level_dir(d)) + "/" in by for d in (d01, d21, t03))
    # フェーズに沿う（オーナー 2026-12-25）: インフラは phase の工程、移行の計画と手順は 60-移行、補足資料は 00-共通 の下
    assert "インフラ方針書" in by[f"{DP.OUT}/20-要件定義/"] and "インフラ設計書" in by[f"{DP.OUT}/30-設計/31-基本設計/"]
    assert "移行計画書" in by[f"{DP.OUT}/60-移行/"] and "移行計画書" not in by[f"{DP.OUT}/10-PJ管理/"]
    assert f"{DP.OUT}/00-共通/補足資料/" in by
    assert any("{段}" in k and k.endswith(f"{DP.REVIEW}/") for k in by), list(by)   # 設計とテストは工程 → 段 → 文書（独立レビュー 8）
    assert not any(k.startswith((f"{DP.OUT}/{DP.STAGES_V2['I']}", f"{DP.OUT}/{DP.SUPPLEMENT_V2}")) for k in by)   # 0.8 の置き場所


def test_フォルダ構成の_V_字の対はフェーズの原本から引く(monkeypatch):
    """段のフォルダの表（legend.subfolders）は置き場所だけを持ち、対はフェーズの原本の pairs_with から引く（独立レビュー 13）。"""
    import wbs_phases
    phases = [dict(p, pairs_with="要件定義") if p.get("name") == "内部結合テスト" else p for p in wbs_phases.load_phases()]
    monkeypatch.setattr(wbs_phases, "load_phases", lambda *a, **k: [dict(p) for p in phases])
    assert pm.level_pairs()["42-内部結合テスト"] == "要件定義"
    assert pm.level_pairs()["43-外部結合テスト"] == "基本設計"


def test_スライドのフォルダ構成は段のフォルダを工程の1行にまとめ_段の名前を全部出す():
    """スライドは要約なので、段のフォルダ（31-基本設計・41-単体テスト…）は工程ごとに 1 行にまとめる。段ごとの行は文書（HTML）の表に残す。
    段ごとの行のままだと表が 3 枚に割れ、文書管理が 7 枚になった（2026-12-25）。"""
    rows = _tables(PLAN, "documents")["フォルダ構成と配置"][2]
    short = pm.slide_layout_rows(rows)
    by = {r[0]: r[1] for r in short}
    assert not any(r[0].startswith((f"{DP.OUT}/30-設計/", f"{DP.OUT}/40-テスト/")) and r[0].count("/") > 2 for r in short), short
    assert f"{DP.OUT}/00-共通/補足資料/" in by   # 段でない下のフォルダはまとめない
    for stage, levels in (("30-設計", ("31-基本設計", "32-詳細設計")),
                          ("40-テスト", ("40-テスト計画", "41-単体テスト", "42-内部結合テスト", "43-外部結合テスト", "44-総合テスト", "45-受入テスト"))):
        cell = by[f"{DP.OUT}/{stage}/"]
        assert all(lv in cell for lv in levels), cell
    assert by[f"{DP.OUT}/00-共通/"] == next(r[1] for r in rows if r[0] == f"{DP.OUT}/00-共通/")   # 段の無い工程の行はそのまま


def test_文書管理の表は案件が書けば差し替わる():
    plan = {"management": {"documents": {"numbering": [{"version": "A 版", "when": "承認", "approve": "要る", "reason": "契約"}]}}}
    assert [r[0] for r in _tables(plan, "documents")["版数の付け方"][2]] == ["A 版"]
    assert len(_tables(plan, "documents")["保管と廃棄"][2]) == 5


def test_版数の図は発注元の承認を通さない版を破線にし_HTML_の第4部に両方の図が出る():
    import render
    d = pm.dev_flow("doc_versions", PLAN)
    assert [b["dashed"] for b in d["boxes"]] == [False, False, True, False]
    part = next(p for x in _catalog() if x["id"] == "DOC-P01" for p in x["parts"] if p["part"] == "4")
    assert [f["kind"] for f in part["figures"]] == ["escalation", "change_flow", "doc_versions", "doc_review", "review_flow"]
    for k in ("doc_versions", "doc_review"):
        svg = dg.render_figure(k, {"plan": PLAN}, doc_id="T")
        assert "fig-missing" not in svg and "…" not in svg, svg[:300]
    html = render.body_html("docs/01-requirements/04-plan/plan.yaml", PLAN, part={"keys": ["management"]})
    heads = [re.sub(r"<[^>]+>", "", h) for h in re.findall(r"<h4[^>]*>(.*?)</h4>", html)]
    assert [h.split(". ", 1)[1] for h in heads][-3:] == ["文書管理", "レビュー管理", "客先レビューの指摘"]


def test_PJ_計画書の章の文は_AI_に触れない():
    import render
    words = re.compile(r"(?<![A-Za-z])(AI|LLM)(?![A-Za-z])|生成AI|エージェント|Claude|claude|人工知能|プロンプト")
    for keys in (["management"], ["development"]):
        html = render.body_html("docs/01-requirements/04-plan/plan.yaml", PLAN, part={"keys": keys, "always": True})
        hit = words.search(re.sub(r"<[^>]+>", " ", html))
        assert not hit, (keys, hit and hit.string[max(0, hit.start() - 40):hit.end() + 40])


# ---------------------------------------------------------------- 版の上げ方（計画書の表と、道具が出す版の名前を食い違わせない）
SRC = "docs/01-requirements/04-plan/plan.yaml"
DOC = {"id": "DOC-R01"}


def _git(root, *a):
    subprocess.run(["git", "-C", str(root), "-c", "user.email=t@example.com", "-c", "user.name=t", *a], check=True, capture_output=True)


def _write(root, rel, text):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _source(text, limit="30 分"):
    return f"items:\n  - {{id: FR-001, text: {text}, limit: {limit}}}\n"


PEOPLE = {"SH-01": {"id": "SH-01", "side": "発注元"}, "SH-18": {"id": "SH-18", "side": "開発側"}}


def _record(root, kind="誤字・体裁", by="SH-18", version="req/v2", reason="読み違いを防ぐ"):
    row = f"version: {version}, docs: [DOC-R01]" + (f", reason: {reason}" if reason else "")
    row += ", changes: [{by: SH-18, place: FR-001, summary: 誤字の直し（FR-001）, reviewed_by: SH-01}]"   # 2 版目からは改版者も要る（2026-12-25）
    row += (f", kind: {kind}" if kind else "") + (f", approved_by: {by}" if by else "")
    _write(root, "docs/00-project/revisions.yaml", f"revisions:\n  - {{{row}}}\n")


def _commit(root, msg):
    _git(root, "add", "docs")
    _git(root, "commit", "-m", msg)


@pytest.fixture
def approved(tmp_path):
    """要件の原本が req/v1 で承認されたリポジトリ。"""
    _git(tmp_path, "init", "-q")
    _write(tmp_path, SRC, _source("ログインできるよにする"))
    _commit(tmp_path, "v1")
    _git(tmp_path, "tag", "req/v1")
    return tmp_path


def _version(root):
    import render
    return render.doc_version(root, DOC, [SRC])


def _history(root):
    import revisions as REV
    ver, status, _ = _version(root)
    return REV.rows(root, "DOC-R01", "req", [SRC], (ver, status), "2027-01-01")


def _problems(root, approved=True, latest=2):
    import revisions as REV
    return REV.doc_problems(root, REV.load(root), "req", latest, "DOC-R01", [SRC], PEOPLE, approved)


def test_誤字の直しは開発側の_PM_が承認してタグを打つと_v2_になり_履歴に種別と承認者が出る(approved):
    _write(approved, SRC, _source("ログインできるようにする"))
    _record(approved)
    _commit(approved, "typo")
    assert _version(approved)[:2] == ("v2案", "作成中")   # 承認（タグ）の前は案のまま
    assert not _problems(approved, approved=False, latest=1)
    _git(approved, "tag", "req/v2")
    assert _version(approved) == ("v2", "承認済", "req/v2")
    rows = _history(approved)
    assert [r["version"] for r in rows] == ["v1", "v2"]
    assert rows[1]["summary"].startswith("（誤字・体裁の直し）") and rows[1]["approver"] == "SH-18"
    assert "（理由: 読み違いを防ぐ）" in rows[1]["summary"]
    assert not _problems(approved)


def test_数字や行が変わる直しは誤字_体裁にできない(approved):
    import revisions as REV
    _record(approved)
    for text in (_source("ログインできるようにする", "60 分"), _source("ログインできるようにする") + "  - {id: FR-002, text: 帳票を出す}\n"):
        _write(approved, SRC, text)
        assert any("行の追加・削除か数字・ID" in m for m in _problems(approved, approved=False, latest=1))
        for release, gate in (("req", "req/v2"), (None, None)):   # 承認の直前でも作業中でもエラー
            errs = REV.gate_problems(approved, REV.load(approved), PEOPLE, release, gate)
            assert any(hard and "行の追加・削除か数字・ID" in m for hard, m in errs), errs


@pytest.mark.parametrize("kind,by,reason,word", [(None, "SH-18", "直し", "改訂の種別"), ("内容", None, "直し", "承認者"),
                                                  ("内容", "SH-18", "直し", "発注元にする"), ("内容", "SH-01", None, "理由")])
def test_種別や理由や承認者が欠けた版は道具が決めずに言う(approved, kind, by, reason, word):
    _write(approved, SRC, _source("ログインできないようにする"))
    _record(approved, kind, by, reason=reason)
    _commit(approved, "change")
    _git(approved, "tag", "req/v2")
    assert any(word in m for m in _problems(approved)), _problems(approved)


def test_承認の直前の検査は記録の無い版と欠けを_E4_のエラーにし_作業中は警告(approved):
    import spec_check
    _write(approved, "docs/01-requirements/02-business/stakeholders.yaml",
           "items:\n  - {id: SH-01, side: 発注元}\n  - {id: SH-18, side: 開発側}\n")
    _write(approved, SRC, _source("ログインできないようにする"))
    def e4(release, gate=None):
        rep = spec_check.run(approved, release, False, gate)
        return [(i["level"], i["msg"]) for i in rep.items if i["code"] == "E4"]
    assert any(l == "error" and "記録が無い" in m for l, m in e4("req", "req/v2"))
    _record(approved, kind=None)
    assert any(l == "warn" and "改訂の種別" in m for l, m in e4(None))
    assert any(l == "error" and "改訂の種別" in m for l, m in e4("req", "req/v2"))
    _record(approved, kind="内容", by="SH-01")
    assert not e4("req", "req/v2")
    _record(approved)   # 誤字・体裁なのに数字が変わる: 作業中でもエラー
    _write(approved, SRC, _source("ログインできるようにする", "60 分"))
    assert any(l == "error" and "行の追加・削除か数字・ID" in m for l, m in e4(None))


def test_小数の版は記録の形の誤りにする(approved):
    import revisions as REV
    _record(approved, version="req/v1.1")
    assert any("小数の版" in m for m in REV.problems(approved))


def test_版の表と図の版の名前は道具が出す版の名前と同じ定義から作る(approved):
    import revisions as REV
    cols, rows = _tables(PLAN, "documents")["版数の付け方"][1:]
    assert cols == ["版", "種類", "承認する人の役割", "理由"]
    assert [r[0] for r in rows] == [REV.label(1, draft=True), REV.label(1), REV.label(2), REV.label(2)]
    assert [b["head"] for b in pm.dev_flow("doc_versions", PLAN)["boxes"]] == [
        REV.label(1, draft=True), REV.label(1), REV.label(2) + "（誤字・体裁）", REV.label(2) + "（内容の改訂）"]
    made = [_version(approved)[0]]
    _write(approved, SRC, _source("ログインできるようにする"))
    made.append(_version(approved)[0])
    _commit(approved, "typo")
    _git(approved, "tag", "req/v2")
    made.append(_version(approved)[0])
    assert made == [REV.label(1), REV.label(2, draft=True), REV.label(2)]
    assert all(v in " ".join(str(c) for r in _tables(PLAN, "documents")["版数の付け方"][2] for c in r) for v in made)


def test_表紙と成果物一覧と改版履歴の版は同じで_タグ名を出さない(tmp_path):
    pytest.importorskip("pptx")
    import render
    import test_pj_dev as T
    from pptx import Presentation
    root = T._project(tmp_path, T._plan())
    _write(root, "docs/documents.yaml", (ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    plan = (root / SRC).read_text(encoding="utf-8")
    _write(root, SRC, plan + "\nnote_typo: ログインできるよにする\n")
    _git(root, "init", "-q")
    _commit(root, "v1")
    _git(root, "tag", "req/v1")
    _write(root, SRC, plan + "\nnote_typo: ログインできるようにする\n")
    _write(root, "docs/00-project/revisions.yaml",
           "revisions:\n  - {version: req/v2, kind: 誤字・体裁, approved_by: 開発側の PM, summary: 誤字の直し, reason: 読み違いを防ぐ}\n")
    _commit(root, "typo")
    _git(root, "tag", "req/v2")
    res = render.render(root, root / "deliverables", today="2026-12-24", office_fit="off")
    assert not [w for w in res["warnings"] if "改版の記録" in w]

    def text(f):
        h = re.sub(r"(?s)<(script|style)\b.*?</\1>", " ", f.read_text(encoding="utf-8"))
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))
    doc = text(next((root / "deliverables").rglob("DOC-P01_*.html")))
    assert "版 v2（承認済）" in doc and "いまの版は v2" in doc and "（誤字・体裁の直し）誤字の直し" in doc and "開発側の PM" in doc
    index = text(root / "deliverables/index.html")
    assert re.search(r"DOC-P01 .{0,400}?承認済 .{0,80}? v2 ", index), index[:2000]
    assert not re.findall(r"(?:req|spec)/v\d", doc + index)
    cover = Presentation(next((root / "deliverables").rglob("DOC-P01_*.pptx"))).slides[0]
    assert "版: v2（承認済）" in " ".join(sh.text_frame.text for sh in cover.shapes if sh.has_text_frame)


# ---------------------------------------------------------------- 開発計画の既定は、同じ案件の大日程とインフラ方針から引く
PHASES = ["提案と契約", "要件定義", "設計", "実装（単体のテストを含む）", "結合テスト", "総合テスト", "受入テスト", "移行のリハーサル", "切り替え", "運用保守"]
ENVS = [{"id": "ENV-01", "name": "PoC", "role": "画面の確認", "place": "Vercel", "data": "架空", "approval": "承認なし"},
        {"id": "ENV-02", "name": "開発", "role": "結合の一部", "place": "AWS", "data": "架空", "approval": "担当が承認"},
        {"id": "ENV-03", "name": "本番", "role": "業務で使う", "place": "AWS", "data": "本番", "approval": "発注元が承認", "promote_from": "ENV-02"},
        {"id": "ENV-04", "name": "DR の待機", "role": "再開", "place": "AWS 大阪", "data": "写し", "approval": "発注元が判断", "copies_from": "ENV-03"}]
SCHEDULE = {"master_schedule": {"phases": [{"id": f"PH-{i}", "name": n} for i, n in enumerate(PHASES, 1)]}}


def _col(plan, skey, key):
    return [r.get(key) for r in pm.section_rows(skey, "items", plan)]


def test_工程の既定は大日程のフェーズから_環境の既定はインフラ方針から引く(monkeypatch):
    monkeypatch.setattr(pm, "ENVIRONMENTS", ENVS)
    assert _col(SCHEDULE, "dev_stages", "stage") == PHASES
    for r in pm.section_rows("dev_stages", "items", SCHEDULE):
        assert all(r.get(k) for k in ("work", "entry", "exit", "outputs", "approve")), r["stage"]
    assert _col(SCHEDULE, "dev_environments", "env") == ["PoC", "開発", "本番", "DR の待機"]
    assert [b["dashed"] for b in pm.dev_flow("dev_environments", SCHEDULE)["boxes"]] == [True, False, False, True]   # 反映の順の外
    assert not [m for m in pm.check_dev({**SCHEDULE, "development": {"approach": {"policy": "反復"}}}, environments=ENVS) if "食い違" in m[2]]


def test_書いた工程と環境が原本と食い違えば_O3_で警告する():
    dev = {"stages": {"items": [{"stage": n} for n in PHASES[1:]] + [{"stage": "保守"}]},
           "environments": {"items": [{"env": "手元（開発）"}, {"env": "CI"}] + [{"env": e["name"]} for e in ENVS[:3]]}}
    msgs = [m for _, code, m in pm.check_dev({**SCHEDULE, "development": dev}, environments=ENVS) if code == "O3" and "食い違" in m]
    assert len(msgs) == 2, msgs
    assert "提案と契約" in msgs[0] and "保守" in msgs[0]
    assert "DR の待機" in msgs[1] and "手元" not in msgs[1]
    dev = {"stages": {"items": [{"stage": n} for n in PHASES]},
           "environments": {"items": [{"env": "手元（開発）"}] + [{"env": e["name"]} for e in ENVS]}}
    assert not [m for m in pm.check_dev({**SCHEDULE, "development": dev}, environments=ENVS) if "食い違" in m[2]]


def test_開発計画と文書管理の既定に内部の語を出さない(monkeypatch):
    """客先が読む文。語の表は成果物の定義の道具に 1 か所で持つ予定で、入ったらそれを読む形にする。"""
    monkeypatch.setattr(pm, "ENVIRONMENTS", ENVS)
    for plan in (SCHEDULE, {}):
        texts = []
        for s in pm.SECTIONS:
            if s.get("group") == "development" or s["key"] in ("documents", "review", "customer_review"):
                texts.append(str(pm.section_parts(s["key"], plan)))
        texts += [str(pm.dev_flow(k, plan)) for k in pm.DEV_FIGS]
        hits = re.findall(r".{0,20}(?:\bPR\b|\bmain\b|\bCI\b|spec/v|req/v|ハーネス).{0,20}", " ".join(texts))
        assert not hits, hits


def test_様式の_7_4_開発計画の見出しは第5部の枚が受け持つ():
    """付録の「デジタル庁の様式の見出し → 頁」の表は、枚の covers から作る。"""
    slides = yaml.safe_load((ROOT / "templates/slides/p01.yaml").read_text(encoding="utf-8"))
    found = {}

    def walk(v):
        if isinstance(v, dict):
            for c in v.get("covers") or []:
                if c.startswith("DS:PP.7.4"):
                    found.setdefault(c[3:], []).append(v.get("part"))
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(slides)
    assert found == {"PP.7.4": ["dev_approach"], "PP.7.4.1": ["dev_approach"], "PP.7.4.2": ["dev_stages"], "PP.7.4.3": ["dev_standards"]}


def test_フォルダ構成の表は_1_つのフォルダの文書を並べきらず_全部は成果物一覧に任せる():
    rows = _tables(PLAN, "documents")["フォルダ構成と配置"][2]
    assert max(len(r[1]) for r in rows) <= 90, max((r[1] for r in rows), key=len)
    assert any("ほか" in r[1] and "件" in r[1] for r in rows)
    assert "成果物一覧" in str(pm.section_parts("documents", PLAN))
