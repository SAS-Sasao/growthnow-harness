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
    assert list(_tables(PLAN, "documents")) == ["版数の付け方", "版を管理する対象の分担", "ファイル名の付け方", "アクセス権", "フォルダ構成と配置",
                                              "保管と廃棄"]
    assert list(_tables(PLAN, "review")) == ["レビューの依頼の場所", "フォルダ", "レビューの流れ"]
    keys = pm.GROUPS[None]
    assert keys.index("review") == keys.index("documents") + 1 and "review" not in pm.SECTION_KEYS
    versions = " ".join(str(c) for r in _tables(PLAN, "documents")["版数の付け方"][2] for c in r)
    for w in ("v1.1", "メジャー", "マイナー", "再び承認する", "改版履歴"):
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


def test_文書管理の表は案件が書けば差し替わる():
    plan = {"management": {"documents": {"numbering": [{"version": "A 版", "when": "承認", "approve": "要る", "reason": "契約"}]}}}
    assert [r[0] for r in _tables(plan, "documents")["版数の付け方"][2]] == ["A 版"]
    assert len(_tables(plan, "documents")["保管と廃棄"][2]) == 4


def test_版数の図は承認の要らないマイナーを破線にし_HTML_の第4部に両方の図が出る():
    import render
    d = pm.dev_flow("doc_versions", PLAN)
    assert [b["dashed"] for b in d["boxes"]] == [False, False, True, False]
    part = next(p for x in _catalog() if x["id"] == "DOC-P01" for p in x["parts"] if p["part"] == "4")
    assert [f["kind"] for f in part["figures"]] == ["escalation", "doc_versions", "doc_review", "review_flow"]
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


def _minor(root, version="req/v1.1"):
    _write(root, "docs/00-project/revisions.yaml", f"revisions:\n  - {{version: {version}, docs: [DOC-R01], summary: 誤字の直し（FR-001）}}\n")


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


def test_誤字の直しは改版の記録を書くと承認なしで_v1_1_になる(approved):
    _write(approved, SRC, _source("ログインできるようにする"))
    assert _version(approved)[:2] == ("v2案", "作成中")   # 記録が無ければ内容の改訂とみなす
    _minor(approved)
    assert _version(approved) == ("v1.1", "承認済", "req/v1")   # コミットの前（直している途中）
    _commit(approved, "typo")
    assert _version(approved) == ("v1.1", "承認済", "req/v1")
    rows = _history(approved)
    assert [r["version"] for r in rows] == ["v1", "v1.1"]
    assert "誤字" not in rows[0]["summary"]
    assert "誤字" in rows[1]["summary"] and "承認不要" in rows[1]["approver"]


def test_数字や_ID_や行が変わる直しはマイナーにできない(approved):
    import revisions as REV
    _minor(approved)
    for text in (_source("ログインできるようにする", "60 分"), _source("ログインできるようにする") + "  - {id: FR-002, text: 帳票を出す}\n"):
        _write(approved, SRC, text)
        assert _version(approved)[:2] == ("v2案", "作成中")
        assert REV.minor(approved, REV.load(approved), "req", 1, "DOC-R01", [SRC])[1]   # 理由を返す（render の警告に出す）


def test_記録の後に原本を変えると_マイナーの版のままにしない(approved):
    _write(approved, SRC, _source("ログインできるようにする"))
    _minor(approved)
    _commit(approved, "typo")
    _write(approved, SRC, _source("ログインできないようにする"))   # 数字も行も変えずに意味を変える
    _commit(approved, "change")
    assert _version(approved)[:2] == ("v2案", "作成中")
    assert [r["version"] for r in _history(approved)] == ["v1", "v1.1", "v2案"]   # 出した v1.1 は履歴に残る


def test_版の表と図の名前は道具が出す版の名前と同じ定義から作る(approved):
    import revisions as REV
    heads = [r[0] for r in _tables(PLAN, "documents")["版数の付け方"][2]]
    assert heads == [REV.label(1, draft=True), REV.label(1), REV.label(1, 1) + "（マイナー）", REV.label(2) + "（メジャー）"]
    assert [b["head"] for b in pm.dev_flow("doc_versions", PLAN)["boxes"]] == heads
    made = [_version(approved)[0]]
    _write(approved, SRC, _source("ログインできるようにする"))
    _minor(approved)
    made.append(_version(approved)[0])
    assert made == [REV.label(1), REV.label(1, 1)]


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
