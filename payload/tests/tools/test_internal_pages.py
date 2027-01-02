"""社内向けの文書を Pages に出す決まり（統括 2026-12-25）と、成果物の関連の図の更新漏れの検査（N7）。

- 社内向けの文書（目録の audience: 社内）は、テーラリングの行に pages: 出す と理由（reason）・決めた日（decided_on）が
  あるときだけ Pages に出す（tools/tailor.py の published）。行が無ければ今までどおり出さない
- 出すと決めた後も audience: 社内 は変えない。成果物一覧の Excel（DOC-X01）・成果物定義書（DOC-X04）に載せず、
  客先の語（N5）・単金（K5）の検査では社内向けとして扱う
- 「出さない」に戻すと、名前の先頭に _ の無い古いファイルを残さない
- 公開の範囲で条件を分ける（統括 2026-12-25 の差し替え。backlog 121 のオーナーの決め）。単金・見積・個人の名前を持つ文書
  （目録の holds_private）と、目録で既定で載せる社内向けの文書（pages: 出す）は、リポジトリも Pages のサイトも非公開と
  確かめられたときだけ載る（名前は _ のまま。render が書く一覧 _pages-internal.txt を tools/build_pages.py が読む）。
  公開のとき・確かめられないときに、単金・見積・個人の名前を持つ文書に「出す」の行があれば Pages の組み立てを止める
"""
import pathlib
import re
import sys
import textwrap

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import render_forms  # noqa: E402
import tailor  # noqa: E402

P90_DIR = "10-PJ管理/DOC-P90_見積内訳_社内用"
OPEN_ROW = "items:\n  - {doc: DOC-P90, pages: 出す, reason: 試しの案件で架空の数だけなので公開してよい, decided_on: 2026-12-25}\n"


def tailoring(root: pathlib.Path, body: str) -> None:
    p = root / tailor.FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body, encoding="utf-8")


def p90(root: pathlib.Path) -> dict:
    cat, _ = render_forms.load_catalog(root)
    return next(d for d in cat["documents"] if d["id"] == "DOC-P90")


# ---------------------------------------------------------------- テーラリング
def test_社内向けの文書は_理由と決めた日のある行でだけ_Pages_に出す(tmp_path):
    import test_tailor as T
    root = T.make(tmp_path)
    assert not tailor.published(p90(root))                                                     # 行が無ければ出さない
    assert tailor.main(["--root", str(root), "set", "DOC-P90", "pages=出す", "理由=試し"]) == 1         # 決めた日が無い
    assert tailor.main(["--root", str(root), "set", "DOC-P90", "pages=出す", "決めた日=2026-12-25"]) == 1   # 理由が無い
    assert not tailor.published(p90(root))
    assert tailor.main(["--root", str(root), "set", "DOC-P90", "pages=出す", "理由=試しの案件", "決めた日=2026-12-25"]) == 0
    d = p90(root)
    assert tailor.private_only(d) == "行" and tailor.internal(d) and d.get("audience") == "社内"  # 行は効く。社内向けのまま
    assert not tailor.published(d)                                                              # 公開に出してよいと分かる印が無い（rev107 の指摘 1）
    assert not [x for x in tailor.check(root, render_forms.load_catalog(root)[0]) if x[1] == "Q4" and x[0] == "error"]
    tailoring(root, "items:\n  - {doc: DOC-P90, pages: 出す, reason: 試しの案件}\n")           # 手で書いて決めた日が欠けた
    assert not tailor.published(p90(root))
    got = tailor.check(root, render_forms.load_catalog(root)[0])
    assert [lv for lv, c, m in got if c == "Q4" and "DOC-P90" in m] == ["error"]


@pytest.mark.parametrize("pages, fictional, sample", [("出す", True, True), ("出す", False, False), ("出さない", True, False)])
def test_頁の上の_1_行は_公開に出す架空の案件だけ見本の文にする(tmp_path, pages, fictional, sample):
    """公開に出さない版（非公開のサイトだけ）と、架空の印の無い案件は、社内向けの 1 行のまま（backlog 580）。"""
    import render
    out = tmp_path / "deliverables"
    out.mkdir()
    name = "DOC-X05_案件概要.html"
    (out / name).write_text("<html><body><h1>案件概要</h1></body></html>", encoding="utf-8")
    d = {"id": "DOC-X05", "audience": "社内", "tailoring": {"pages": pages, "private_only": "" if pages == "出す" else "行"}}
    render.mark_internal_files(out, [(d, [name])], fictional=fictional)
    text = (out / name).read_text(encoding="utf-8")
    want, other = (tailor.SAMPLE_NOTE, tailor.INTERNAL_NOTE) if sample else (tailor.INTERNAL_NOTE, tailor.SAMPLE_NOTE)
    assert text.count(want) == 1 and other not in text and text.index(want) < text.index("<h1>")
    render.mark_internal_files(out, [(d, [name])], fictional=fictional)
    assert (out / name).read_text(encoding="utf-8") == text


# ---------------------------------------------------------------- 生成物と Pages
def _p90_case(tmp_path):
    import test_estimate as E
    import estimate
    root = E.make(tmp_path, {E.EST: E.EST_BODY, E.FR: E.FR_BODY, E.PLAN: E.PLAN_BODY})
    rates = {"unit": "人月", "days_per_month": 20, "roles": [{"role": "SE", "rate": 1300000}, {"role": "PM", "rate": 1600000}]}
    E.write_est(root, rates=rates, work_days=E.WORK,
                scope_basis={"sizes": [{"unit": "画面", "count": 3}, {"unit": "機能", "count": 2}], "change_note": estimate.CHANGE_NOTE})
    return root


def _files(out: pathlib.Path) -> set[str]:
    return {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}


def test_出すと決めた社内向けの文書は_Pages_と成果物一覧の頁に出し_客先に渡す一覧と検査では社内のまま(tmp_path):
    """公開でも載る道は、公開に出してよいと分かる印のある文書（架空の名前の案件の案件概要）で見る。見積内訳は印が欠けても
    公開に載らない（独立レビュー rev107 の指摘 1。下の試験）。"""
    import build_pages
    import deliverable_spec
    import render
    import spec_check
    root = _x05_case(tmp_path)
    out = root / "deliverables"
    render.render(root, out, today="2027-06-05")
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert 'id="pages-internal"' not in idx and "DOC-X05" not in idx                          # 出すと決めていない案件: 節もリンクも無い

    tailoring(root, X05_OPEN)
    render.render(root, out, today="2027-06-05")
    shown = f"{X05_DIR}/DOC-X05_案件概要.html"
    idx = (out / "index.html").read_text(encoding="utf-8")
    top = idx.index('id="pages-internal"')
    assert top < idx.index('<h2 id="list">') and f'href="{shown}"' in idx[top:idx.index('<h2 id="list">')]
    assert 'id="id-DOC-X05"' in idx                                                             # 表にも行を出す
    from openpyxl import load_workbook
    ws = load_workbook(next(out.glob("DOC-X01_*.xlsx")))["成果物一覧"]
    assert "DOC-X05" not in {r[0] for r in ws.iter_rows(min_row=2, values_only=True)}           # 客先に渡す Excel には載せない
    assert not deliverable_spec.listed(x05(root))                                               # 成果物定義書（DOC-X04）にも載せない
    items = spec_check.run(root, None, False).items
    assert not [i for i in items if i["code"] in ("K5", "N5") and "DOC-X05" in i["where"]]      # 社内向けとして見る
    assert not [i for i in items if i["code"] == "Q4"]
    page = (out / shown).read_text(encoding="utf-8")   # 公開に出す頁で「客先には出さない」と言うのは食い違う（backlog 580）
    assert page.count(tailor.SAMPLE_NOTE) == 1 and tailor.INTERNAL_NOTE not in page
    site = tmp_path / "_site"
    build_pages.build(out, [], site)
    assert (site / shown).read_bytes() == (out / shown).read_bytes()                            # 見せた版と公開の版で行が増えない

    tailoring(root, "items: []\n")                                                               # 「出さない」に戻す
    render.render(root, out, today="2027-06-05")
    assert f"{X05_DIR}/_DOC-X05_案件概要.html" in _files(out) and shown not in _files(out)       # _ の無い古いファイルを残さない
    idx = (out / "index.html").read_text(encoding="utf-8")
    assert 'id="pages-internal"' not in idx and "DOC-X05" not in idx
    build_pages.build(out, [], site)
    assert not [p for p in site.rglob("*DOC-X05*") if p.is_file()]


def _catalog_edit(root: pathlib.Path, did: str, **kw) -> None:
    p = root / "docs/documents.yaml"
    cat = yaml.safe_load(p.read_text(encoding="utf-8"))
    d = next(x for x in cat["documents"] if x["id"] == did)
    for k, v in kw.items():
        if v is None:
            d.pop(k, None)
        else:
            d[k] = v
    p.write_text(yaml.safe_dump(cat, allow_unicode=True, sort_keys=False), encoding="utf-8")


def test_単金や見積を持つ文書は_行があっても非公開のサイトでだけ載る道に入り_検査で知らせる(tmp_path):
    import test_tailor as T
    shipped = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    assert next(d for d in shipped["documents"] if d["id"] == "DOC-P90").get("holds_private")  # 同梱の目録の見積内訳は印を持つ
    root = T.make(tmp_path)                                                                       # テーラリングの試験の小さな目録
    _catalog_edit(root, "DOC-P90", holds_private=["単金", "見積"])
    tailoring(root, OPEN_ROW)
    d = p90(root)
    assert not tailor.published(d) and tailor.private_only(d) == "行"
    got = [(lv, m) for lv, c, m in tailor.check(root, render_forms.load_catalog(root)[0]) if c == "Q4" and "DOC-P90" in m]
    assert [lv for lv, _m in got] == ["warn"] and "非公開" in got[0][1]


def test_目録で既定で載せる社内向けの文書は_行が無くても非公開のサイトでだけ載り_出さないの行で止まる(tmp_path):
    import test_tailor as T
    root = T.make(tmp_path)
    _catalog_edit(root, "DOC-P90", holds_private=None, pages="出す")
    d = p90(root)
    assert not tailor.published(d) and tailor.private_only(d) == "既定"
    tailoring(root, "items:\n  - {doc: DOC-P90, pages: 出さない}\n")
    assert tailor.private_only(p90(root)) == ""
    tailoring(root, OPEN_ROW)                                                                   # 印が無く行がある: 非公開のサイトでだけ載る
    d = p90(root)
    assert not tailor.published(d) and tailor.private_only(d) == "行"


def test_非公開のサイトでだけ載る文書は_名前を_のままにし_一覧に書き_公開のサイトでは単金や見積があれば止める(tmp_path):
    import build_pages
    import render
    root = _p90_case(tmp_path)
    tailoring(root, OPEN_ROW)
    out = root / "deliverables"
    render.render(root, out, today="2026-12-25", office_fit="off")
    names = _files(out)
    hidden = f"{P90_DIR}/_DOC-P90_見積内訳_社内用.pptx"
    assert hidden in names and f"{P90_DIR}/DOC-P90_見積内訳_社内用.pptx" not in names
    lines = (out / build_pages.LIST).read_text(encoding="utf-8").splitlines()
    assert lines == [f"{hidden}\t{build_pages.STOP}"]                                         # 公開のサイトでは止める印つき
    assert "DOC-P90" not in (out / "index.html").read_text(encoding="utf-8")                  # 公開のサイトで切れるリンクを置かない
    from pptx import Presentation
    cover = " ".join(sh.text_frame.text for sh in Presentation(str(out / hidden)).slides[0].shapes if sh.has_text_frame)
    assert "社内用（客先には出さない）" in cover and "Pages には出さない" not in cover
    pub = tmp_path / "_site_pub"
    assert build_pages.build(out, [], pub) == 1                                                 # 公開か分からない: 止める
    assert not [p for p in pub.rglob("*DOC-P90*") if p.is_file()]
    priv = tmp_path / "_site_priv"
    assert build_pages.build(out, [], priv, private=True) == 0
    assert (priv / hidden).exists()
    idx = (priv / "index.html").read_text(encoding="utf-8")
    assert build_pages.PRIVATE_HEAD in idx and f'href="{hidden}"' in idx                        # 非公開のサイトの入口から開ける
    tailoring(root, "items: []\n")                                                               # 行を消すと一覧からも消える
    render.render(root, out, today="2026-12-25", office_fit="off")
    assert not (out / build_pages.LIST).exists() or not (out / build_pages.LIST).read_text(encoding="utf-8").strip()
    assert build_pages.build(out, [], tmp_path / "_site_pub2") == 0


def test_Pages_の組み立ては_repo_を受けて公開の範囲を確かめ_workflow_は_repo_を渡す(tmp_path, monkeypatch):
    import build_pages
    main = tmp_path / "main"
    (main / "10").mkdir(parents=True)
    (main / "index.html").write_text("<html><body>i</body></html>", encoding="utf-8")
    (main / "10" / "_DOC-P19_g.html").write_text("<html><body>g</body></html>", encoding="utf-8")
    (main / build_pages.LIST).write_text("10/_DOC-P19_g.html\n", encoding="utf-8")
    names = tmp_path / "docs/01-requirements/02-business/stakeholders.yaml"   # 架空の印。無いと公開のサイトは全体が止まる（test_build_pages.py の BP-UT-04）
    names.parent.mkdir(parents=True)
    names.write_text("meta: {names: fictional}\n", encoding="utf-8")
    asked = []
    monkeypatch.setattr(build_pages, "site_private", lambda repo, run=None: asked.append(repo) or True)
    assert build_pages.main_cli(["--main", str(main), "--out", str(tmp_path / "s"), "--repo", "o/r"]) == 0
    assert asked == ["o/r"] and (tmp_path / "s/10/_DOC-P19_g.html").exists()
    assert build_pages.main_cli(["--main", str(main), "--out", str(tmp_path / "s2")]) == 0          # repo が無い: 確かめられない
    assert not (tmp_path / "s2/10/_DOC-P19_g.html").exists()
    wf = (ROOT / ".github/workflows/docs-pages.yml").read_text(encoding="utf-8")
    assert re.search(r'build_pages\.py .*--repo "\$GITHUB_REPOSITORY"', wf)


# ---------------------------------------------------------------- 案件概要（DOC-X05）を Pages に出す（統括 2026-12-25）
X05_DIR = "00-共通/DOC-X05_案件概要"
X05_OPEN = "items:\n  - {doc: DOC-X05, pages: 出す, reason: 途中から入る人が Pages で読めるようにする, decided_on: 2026-12-25}\n"
STK = "docs/01-requirements/02-business/stakeholders.yaml"


def _x05_case(tmp_path, names: str | None = "fictional"):
    """案件概要の試験の案件（test_onboarding の原本）。names は参画者の表の meta.names（None なら meta を書かない）。"""
    import textwrap
    import test_onboarding as O
    from test_render import make
    tmp_path.mkdir(parents=True, exist_ok=True)
    files = {k: v for k, v in O.FILES.items() if k != "project.yaml"}
    root = make(tmp_path, files)
    (root / "project.yaml").write_text(textwrap.dedent(O.FILES["project.yaml"]), encoding="utf-8")
    _names(root, names)
    return root


def _names(root: pathlib.Path, names: str | None) -> None:
    p = root / STK
    doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    doc.pop("meta", None)
    if names is not None:
        doc = {"meta": {"names": names}, **doc}
    p.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")


def x05(root: pathlib.Path) -> dict:
    cat, _ = render_forms.load_catalog(root)
    return next(d for d in cat["documents"] if d["id"] == "DOC-X05")


def test_案件概要は_出すと決めると_成果物一覧の頁の一番上と表から開け_Pages_の出力に入り_中のリンクが切れない(tmp_path):
    import build_pages
    import render
    import site_links
    root = _x05_case(tmp_path)                                   # 参画者の表は架空と書いてある（公開でも載せてよい）
    out = root / "deliverables"
    render.render(root, out, today="2027-06-05")
    hidden, shown = f"{X05_DIR}/_DOC-X05_案件概要.html", f"{X05_DIR}/DOC-X05_案件概要.html"
    assert hidden in _files(out) and shown not in _files(out)    # 行が無ければ社内向けの名前のまま
    memo = out / X05_DIR / "人のメモ.html"                         # 人が同じフォルダに置いた物（道具が作ったと分からない）
    memo.write_text("<html><body>人が書いたメモ</body></html>", encoding="utf-8")

    tailoring(root, X05_OPEN)
    render.render(root, out, today="2027-06-05")
    names = _files(out)
    assert shown in names and hidden not in names               # 名前の _ を外し、前の名前の物を残さない
    assert memo.exists()                                         # 人の物は消さない
    idx = (out / "index.html").read_text(encoding="utf-8")
    top = idx.index('id="pages-internal"')
    assert top < idx.index('<h2 id="list">') and f'href="{shown}"' in idx[top:idx.index('<h2 id="list">')]
    assert 'id="id-DOC-X05"' in idx                              # 表にも行を出す
    site = tmp_path / "_site"
    assert build_pages.build(out, [], site) == 0
    assert (site / shown).exists() and not (site / "_trace.html").exists()
    bad = [b for b in site_links.check(site) if "DOC-X05" in b or "index.html" in b.split(": ", 1)[0]]
    assert bad == []                                             # 公開のサイトで、案件概要と成果物一覧の頁のリンクが切れない（_trace.html を含む）

    tailoring(root, "items: []\n")                               # 「出さない」に戻す
    render.render(root, out, today="2027-06-05")
    names = _files(out)
    assert hidden in names and shown not in names and memo.exists()


def test_案件概要は個人の名前の印を持ち_架空と書いた案件だけ公開でも載り_印が無い_読めないときは非公開のサイトでだけ載る(tmp_path):
    shipped = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    assert "個人の名前" in next(d for d in shipped["documents"] if d["id"] == "DOC-X05").get("holds_private", [])
    root = _x05_case(tmp_path / "a", names="fictional")
    tailoring(root, X05_OPEN)
    d = x05(root)
    assert tailor.published(d) and tailor.private_only(d) == ""                                 # 架空: 公開でも載る
    assert not [m for lv, c, m in tailor.check(root, render_forms.load_catalog(root)[0]) if c == "Q4" and "DOC-X05" in m]
    for case, names in (("b", None), ("c", "real"), ("d", ""), ("e", ["fictional"])):         # 印が無い・架空でない・形が違う
        root = _x05_case(tmp_path / case, names=names)
        tailoring(root, X05_OPEN)
        d = x05(root)
        assert not tailor.published(d) and tailor.private_only(d) == "行", case
    root = _x05_case(tmp_path / "f")
    (root / STK).write_text("meta: [names: fictional\n", encoding="utf-8")                     # 読めない
    tailoring(root, X05_OPEN)
    assert tailor.private_only(x05(root)) == "行" and not tailor.published(x05(root))
    (root / STK).unlink()                                                                         # 参画者の表が無い
    assert tailor.private_only(x05(root)) == "行" and not tailor.published(x05(root))


def test_見積内訳は_参画者の表が架空でも_公開のサイトには載らない(tmp_path):
    import build_pages
    import render
    root = _p90_case(tmp_path)
    p = root / STK
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("meta: {names: fictional}\nstakeholders: []\n", encoding="utf-8")
    tailoring(root, OPEN_ROW)
    d = p90(root)
    assert not tailor.published(d) and tailor.private_only(d) == "行"                           # 架空の印は個人の名前だけを外す
    out = root / "deliverables"
    render.render(root, out, today="2025-12-25", office_fit="off")
    assert not [n for n in _files(out) if "DOC-P90" in n and not pathlib.PurePosixPath(n).name.startswith("_")]
    assert build_pages.build(out, [], tmp_path / "_site_pub") == 1                               # 公開のサイトでは止める
    assert not [x for x in (tmp_path / "_site_pub").rglob("*DOC-P90*") if x.is_file()]


BAD_DATES = ["TBD", "未定", "-", False, "2099-01-01", "2026-02-30", "2026/12/25", "", None]
BAD_REASONS = ["TBD", "未定", "未決", "-", "ー", "なし", " ", [], None, "未定です", "TBD（後で決める）", "確認中", "確認中です。", "検討中", "調整中のため",
               "?", "？", "…", "なし。", "　"]


def test_決めた日が日付でないか先の日_理由が未定の語だけなら_出すの行は効かず_検査がエラーにする(tmp_path):
    """原本の決まりで TBD・未定は「決まっていない」。欠けているのと同じに扱う（独立レビュー rev107 の指摘 2）。"""
    import test_tailor as T
    root = T.make(tmp_path)
    _catalog_edit(root, "DOC-P90", holds_private=None)
    for k, bad in [("decided_on", v) for v in BAD_DATES] + [("reason", v) for v in BAD_REASONS]:
        row = {"doc": "DOC-P90", "pages": "出す", "reason": "試しの案件", "decided_on": "2026-12-25", k: bad}
        tailoring(root, yaml.safe_dump({"items": [row]}, allow_unicode=True))
        d = p90(root)
        assert not tailor.published(d) and tailor.private_only(d) == "", (k, bad)
        got = [lv for lv, c, m in tailor.check(root, render_forms.load_catalog(root)[0]) if c == "Q4" and "DOC-P90" in m]
        assert got == ["error"], (k, bad, got)
    assert tailor.main(["--root", str(root), "set", "DOC-P90", "pages=出す", "理由=TBD", "決めた日=2026-12-25"]) == 1
    assert tailor.main(["--root", str(root), "set", "DOC-P90", "pages=出す", "理由=試し", "決めた日=未定"]) == 1
    assert tailor.main(["--root", str(root), "set", "DOC-P90", "pages=出す", "理由=試し", "決めた日=2099-01-01"]) == 1


def test_公開に出してよいと分かる印が無い社内向けの文書と見積内訳は_出すの行があっても公開に載らない(tmp_path):
    """印が無い・空・形が違う・知らない語・鍵の書き違いの社内向けの文書は、非公開のサイトでだけ載る側に倒す。見積内訳は目録の印に
    依らず道具の側でも単金・見積を持つとみなす（独立レビュー rev107 の指摘 1）。"""
    import test_tailor as T
    root = T.make(tmp_path)
    p = root / STK
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("meta: {names: fictional}\nstakeholders: []\n", encoding="utf-8")            # 架空の名前の案件でも
    tailoring(root, OPEN_ROW)
    for kw in ({"holds_private": None}, {"holds_private": []}, {"holds_private": None, "hold_private": ["単金"]},
               {"holds_private": ["個人の名前"]}, {"holds_private": "個人の名前"}, {"holds_private": ["社外秘"]},
               {"holds_private": [None]}):
        _catalog_edit(root, "DOC-P90", **{"holds_private": None, "hold_private": None, **kw})
        d = p90(root)
        assert not tailor.published(d) and tailor.private_only(d) == "行", kw
        got = [(lv, m) for lv, c, m in tailor.check(root, render_forms.load_catalog(root)[0]) if c == "Q4" and "DOC-P90" in m]
        assert [lv for lv, _m in got] == ["warn"] and "非公開" in got[0][1], (kw, got)
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))           # 見積内訳でない社内向けの文書
    doc = dict(next(d for d in cat["documents"] if d["id"] == "DOC-P90"), id="DOC-P91", name="社内メモ", file_name="社内メモ")
    for hp, want in ((None, "行"), (["個人の名前"], "行"), (["個人の名前", "単金"], "行")):   # 道具の一覧（案件概要だけ）に無い
        doc.pop("holds_private", None)
        if hp is not None:
            doc["holds_private"] = hp
        cat["documents"] = [d for d in cat["documents"] if d["id"] != "DOC-P91"] + [doc]
        (root / "docs/documents.yaml").write_text(yaml.safe_dump(cat, allow_unicode=True, sort_keys=False), encoding="utf-8")
        tailoring(root, OPEN_ROW.replace("DOC-P90", "DOC-P91"))
        d = next(x for x in render_forms.load_catalog(root)[0]["documents"] if x["id"] == "DOC-P91")
        assert tailor.private_only(d) == want and tailor.published(d) == (want == ""), hp


def test_K5_は公開に出すと決めた社内向けの文書の単金を見て_公開に出ない社内向けの文書は外す(tmp_path):
    """独立レビュー rev107 の指摘 3。案件概要は設計の課題などの原本の文をそのまま載せるので、公開に出すと決めたら単金を見る。"""
    import spec_check
    import test_estimate as E
    root = E.make(tmp_path, {E.EST: E.EST_BODY, E.FR: E.FR_BODY})
    E.write_est(root, rates=E.RATES)
    p = root / STK
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("meta: {names: fictional}\nstakeholders: []\n", encoding="utf-8")
    folder = root / "deliverables" / X05_DIR
    folder.mkdir(parents=True)
    (folder / "DOC-X05_案件概要.html").write_text("<p>設計の課題: PM の単金 1,600,000 円で見積る</p>", encoding="utf-8")
    k5 = lambda: {i["where"].rsplit("/", 1)[-1] for i in spec_check.run(root, None, False).items if i["code"] == "K5"}  # noqa: E731
    tailoring(root, X05_OPEN)
    assert tailor.published(x05(root)) and "DOC-X05_案件概要.html" in k5()      # 公開に出す: 単金を見る
    tailoring(root, "items: []\n")
    assert "DOC-X05_案件概要.html" not in k5()                                   # 公開に出ない社内向けの文書は外す
    (folder / "DOC-X05_案件概要.html").write_text("<p>設計の課題: 利益の見込みは 987 万円</p>", encoding="utf-8")
    tailoring(root, X05_OPEN)
    assert "DOC-X05_案件概要.html" in k5()                                       # 公開に出す頁は、出してよいと分かる金額だけを通す


def test_見積内訳は目録の_audience_が欠けても書き違えても社内向けで_公開に出ない(tmp_path):
    """独立レビュー rev107 の指摘 4。見積内訳は目録の audience に依らず社内向けとみなす（名前を _ で始め、公開に載せない）。"""
    import build_pages
    import render
    root = _p90_case(tmp_path)
    for i, aud in enumerate((None, "社内用", "内部", "")):
        _catalog_edit(root, "DOC-P90", audience=aud)
        assert tailor.internal(p90(root)) and not tailor.published(p90(root)), aud
        out = root / "deliverables"
        render.render(root, out, today="2026-12-25", office_fit="off")
        assert not [n for n in _files(out) if "DOC-P90" in n and not any(x.startswith("_") for x in pathlib.PurePosixPath(n).parts)], aud
        site = tmp_path / f"_site{i}"
        build_pages.build(out, [], site)
        assert not [x for x in site.rglob("*DOC-P90*") if x.is_file()], aud


def test_決めた日の今日は日本の日付で見る(monkeypatch):
    """独立レビュー rev107 の (c)。CI（UTC）で日本の 0〜9 時に書いた今日の日付が先の日にならない。"""
    import datetime as dt
    from zoneinfo import ZoneInfo
    assert tailor.today() == dt.datetime.now(ZoneInfo("Asia/Tokyo")).date()
    class _Fixed(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return dt.datetime(2026, 12, 25, 23, 30, tzinfo=dt.timezone.utc).astimezone(tz) if tz else dt.datetime(2026, 12, 25, 23, 30)
    monkeypatch.setattr(tailor.dt, "datetime", _Fixed)
    assert tailor.today() == dt.date(2026, 12, 26) and tailor.date_ok("2026-12-26")               # UTC は 25 日、日本は 26 日


def _internal_in(site: pathlib.Path) -> set[str]:
    """公開の木に入った社内向けの文書の ID（社内向けの頁の印のある HTML と、見積内訳のファイル）。"""
    got = set()
    for p in site.rglob("*"):
        if p.is_file() and not p.name.startswith("_"):
            did = p.name.split("_")[0]
            if did == "DOC-P90" or (p.suffix == ".html" and any(n in p.read_text(encoding="utf-8", errors="ignore")
                                                           for n in (tailor.INTERNAL_NOTE, tailor.SAMPLE_NOTE))):
                got.add(did)
    return got


BOTH_OPEN = OPEN_ROW + X05_OPEN.replace("items:\n", "")


def test_公開の関門_目録やテーラリングを壊しても_公開の木に入る社内向けの文書は案件概要だけで_見積内訳は_0_件(tmp_path):
    """通す側の一覧（統括 2026-12-25）。目録の audience・holds_private は載せない側に倒すことだけができる。"""
    import build_pages
    import render
    root = _p90_case(tmp_path)
    p = root / STK
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("meta: {names: fictional}\nstakeholders: []\n", encoding="utf-8")
    cases = [
        ("行なし", "items: []\n", {}, set()),
        ("両方に出すの行", BOTH_OPEN, {}, {"DOC-X05"}),
        ("見積内訳の audience が無い", BOTH_OPEN, {"DOC-P90": {"audience": None}}, {"DOC-X05"}),
        ("見積内訳の audience の書き違い", BOTH_OPEN, {"DOC-P90": {"audience": "社内用"}}, {"DOC-X05"}),
        ("見積内訳の印が無い", BOTH_OPEN, {"DOC-P90": {"holds_private": None}}, {"DOC-X05"}),
        ("見積内訳の印の鍵の書き違い", BOTH_OPEN, {"DOC-P90": {"holds_private": None, "hold_private": ["単金"]}}, {"DOC-X05"}),
        ("案件概要の印が無い", BOTH_OPEN, {"DOC-X05": {"holds_private": None}}, set()),
        ("行なし・案件概要の audience が無い", "items: []\n", {"DOC-X05": {"audience": None}}, set()),
        ("行なし・案件概要の audience の鍵の書き違い", "items: []\n", {"DOC-X05": {"audience": None, "audiense": "社内"}}, set()),
        ("行なし・案件概要の audience が客先", "items: []\n", {"DOC-X05": {"audience": "客先"}}, set()),
        ("行なし・案件概要の audience の値の書き違い", "items: []\n", {"DOC-X05": {"audience": "社内用"}}, set()),
        ("架空でない案件・案件概要の audience が無い", BOTH_OPEN, {"DOC-X05": {"audience": None, "holds_private": ["個人の名前", "単金"]}}, set()),
        ("案件概要の印の書き違い", BOTH_OPEN, {"DOC-X05": {"holds_private": ["個人名"]}}, set()),
        ("案件概要の決めた日が未定", OPEN_ROW + X05_OPEN.replace("items:\n", "").replace("decided_on: 2026-12-25}\n", "decided_on: 未定}\n"), {}, set()),
    ]
    shipped = (root / "docs/documents.yaml").read_text(encoding="utf-8")
    for i, (label, rows, edits, want) in enumerate(cases):
        (root / "docs/documents.yaml").write_text(shipped, encoding="utf-8")
        for did, kw in edits.items():
            _catalog_edit(root, did, **kw)
        tailoring(root, rows)
        out = root / "deliverables"
        render.render(root, out, today="2026-12-25", office_fit="off")
        site = tmp_path / f"_pub{i}"
        build_pages.build(out, [], site)
        assert _internal_in(site) == want, label
        assert {n for n in ("DOC-X05", "DOC-P90") if [x for x in site.rglob(f"{n}_*") if x.is_file()]} == want, label   # 印に依らずファイルの名前でも見る
        priv = tmp_path / f"_priv{i}"
        build_pages.build(out, [], priv, private=True)
        assert "DOC-X05" not in want or (priv / X05_DIR / "DOC-X05_案件概要.html").exists(), label   # 非公開のサイトでも落ちない
        if "DOC-P90" in rows:
            assert [x for x in priv.rglob("_DOC-P90_*") if x.is_file()], label                          # 見積内訳は非公開のサイトでだけ載る


def test_公開の関門_設計の課題に単金を書いた案件では案件概要が公開に載らず_組み立てが止まり_非公開のサイトでは載る(tmp_path):
    import build_pages
    import render
    root = _p90_case(tmp_path)
    p = root / STK
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("meta: {names: fictional}\nstakeholders: []\n", encoding="utf-8")
    run = root / "docs/00-project/runs/2026-12-20-design.yaml"
    run.parent.mkdir(parents=True, exist_ok=True)
    run.write_text("run_id: 2026-12-20-design\ndesign_issues:\n  - PM の単金 1,600,000 円で見積った工数の見直し\n", encoding="utf-8")
    tailoring(root, X05_OPEN)
    out = root / "deliverables"
    res = render.render(root, out, today="2026-12-25", office_fit="off")
    names = _files(out)
    assert f"{X05_DIR}/_DOC-X05_案件概要.html" in names and f"{X05_DIR}/DOC-X05_案件概要.html" not in names
    assert [w for w in res["warnings"] if "DOC-X05" in w and "単金" in w]                          # 名前と理由を知らせる
    assert "DOC-X05" not in (out / "index.html").read_text(encoding="utf-8")                        # 成果物一覧の頁からもリンクしない
    site = tmp_path / "_pub"
    assert build_pages.build(out, [], site) == 1                                                     # 公開のサイトでは止める
    assert "DOC-X05" not in _internal_in(site)
    priv = tmp_path / "_priv"
    assert build_pages.build(out, [], priv, private=True) == 0
    assert (priv / X05_DIR / "_DOC-X05_案件概要.html").exists()                                     # 非公開のサイトでは載る


def _issue_case(tmp_path, text: str) -> pathlib.Path:
    """架空の印と見積のある案件の、設計の課題（案件概要の 11 章に出る）に text を書く。"""
    tmp_path.mkdir(parents=True, exist_ok=True)
    root = _p90_case(tmp_path)
    p = root / STK
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("meta: {names: fictional}\nstakeholders: []\n", encoding="utf-8")
    run = root / "docs/00-project/runs/2026-12-20-design.yaml"
    run.parent.mkdir(parents=True, exist_ok=True)
    run.write_text(yaml.safe_dump({"run_id": "2026-12-20-design", "design_issues": [text]}, allow_unicode=True), encoding="utf-8")
    tailoring(root, X05_OPEN)
    return root


def _public(root: pathlib.Path) -> tuple[bool, list[str]]:
    """(案件概要が公開に載ると決まったか, 知らせ)。文書を作る前の決め（render.decide_public）だけを見る。"""
    import render
    cat, _ = render_forms.load_catalog(root)
    srcs = {p.relative_to(root).as_posix(): yaml.safe_load(p.read_text(encoding="utf-8")) or {} for p in (root / "docs").rglob("*.yaml")
            if "rendered" not in p.parts and "templates" not in p.parts}
    notes = render.decide_public(root, cat, srcs, {}, "2026-12-25")
    return tailor.published(next(d for d in cat["documents"] if d["id"] == "DOC-X05")), notes


@pytest.mark.parametrize("text", ["PM は 160 万円で見積った", "PM は １，６００，０００円", "PM は 1,600 千円", "PM は百六十万円", "PM の単価は 160 万",
                                  "PM は 1 600 000 円"])
def test_公開の関門_単金の書き方を変えても公開に出る前に止まる(tmp_path, text):
    ok, notes = _public(_issue_case(tmp_path, text))
    assert not ok and [n for n in notes if n.startswith("DOC-X05") and "1,600,000" in n]


def test_公開の関門_出してよいと分かる金額だけを通し_ほかの金額は単金でなくても止める(tmp_path):
    """公開に出す案件概要の金額は、客先向けの文書に出ている金額（費用の表・範囲・業務要件・RFP の文）だけを通す。"""
    ok, notes = _public(_issue_case(tmp_path / "a", "利益の見込みは 987 万円"))          # 単金の一覧に無い金額
    assert not ok and [n for n in notes if "987 万円" in n]
    root = _issue_case(tmp_path / "b", "5 万円以上の受注の承認が決まっていない")
    assert not _public(root)[0]
    p = root / "docs/01-requirements/01-requests/scope.yaml"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("in_scope: [受注]\nout_of_scope: []\nassumptions: [5 万円以上の受注は課長が承認する]\n", encoding="utf-8")
    assert _public(root)[0]                                                              # 範囲（客先向けの要件定義書）にある金額
    ok, notes = _public(_issue_case(tmp_path / "c", "受注は月 160 万件・1 件 3,000 字まで"))   # 金額でない数は止めない
    assert ok, notes


def test_公開の関門_図の中にだけある金額は_描いた後の確かめで見つけ_公開の名前で作らない(tmp_path):
    """先に決める段（decide_public）は図を描かないので、図の字は本文を作った後にもう一度見る。"""
    import render
    root = _x05_case(tmp_path)
    plan = root / "docs/01-requirements/04-plan/plan.yaml"
    text = plan.read_text(encoding="utf-8")
    assert text.count("name: 要件定義,") == 1
    plan.write_text(text.replace("name: 要件定義,", "name: 要件定義 987 万円,"), encoding="utf-8")   # 大日程の図の帯の名前
    tailoring(root, X05_OPEN)
    ok, notes = _public(root)
    assert ok, notes                                                                     # 先に決める段では見えない
    out = root / "deliverables"
    r = render.render(root, out, today="2027-06-05")
    assert [e for e in r["errors"] if "DOC-X05" in e and "最初の確かめと食い違う" in e]
    assert not (out / X05_DIR / "DOC-X05_案件概要.html").exists()
    assert "987 万円" in (out / X05_DIR / "_DOC-X05_案件概要.html").read_text(encoding="utf-8")


def test_公開の関門_見積の原本が読めないときは公開に載せない(tmp_path):
    import estimate
    root = _issue_case(tmp_path, "照会の並び順")
    assert _public(root)[0]
    good = estimate.est_path(root).read_text(encoding="utf-8")
    assert estimate.public_hits(root, "照会の並び順") == []
    estimate.est_path(root).write_text(good + "\n: [こわれた", encoding="utf-8")
    assert estimate.public_hits(root, "照会の並び順")                                     # 単金と比べられないなら、載せない側に倒す


def test_audience_に知らない値を書いた文書は公開に載せず_Q4_が名前を出し_書かない文書は客先向けのまま(tmp_path):
    """統括 2026-12-25。audience が無い文書は今までどおり客先向け（同梱の目録の 66 文書は audience を書かない）。"""
    import test_tailor as T
    root = T.make(tmp_path)
    _catalog_edit(root, "DOC-R01", audience="内部")
    cat = render_forms.load_catalog(root)[0]
    r01 = next(d for d in cat["documents"] if d["id"] == "DOC-R01")
    assert tailor.internal(r01) and not tailor.published(r01)
    got = [m for lv, c, m in tailor.check(root, cat) if c == "Q4" and lv == "warn"]
    assert [m for m in got if m.startswith("DOC-R01 の audience が「内部」")]
    p01 = next(d for d in cat["documents"] if d["id"] == "DOC-P01")
    assert not tailor.internal(p01) and tailor.published(p01)                                    # 書かない文書は客先向け
    assert not [m for m in got if m.startswith("DOC-P01")]


def test_お試し案件の形で案件概要が公開に載り_本文に見積内訳と単金が無く_リンクが切れない(tmp_path):
    """統括 2026-12-25。架空の印と見積内訳のある案件。公開に出す版の案件概要は「どこに何があるか」から公開に載らない社内向けの
    文書の行を外す（関門は K5 と同じ判定のまま緩めない）。"""
    import build_pages
    import render
    import site_links
    root = _p90_case(tmp_path)
    p = root / STK
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("meta: {names: fictional}\nstakeholders: []\n", encoding="utf-8")
    tailoring(root, BOTH_OPEN)
    out = root / "deliverables"
    res = render.render(root, out, today="2026-12-25", office_fit="off")
    assert not [w for w in res["warnings"] if "DOC-X05" in w and "公開に載せない" in w]
    shown = f"{X05_DIR}/DOC-X05_案件概要.html"
    site = tmp_path / "_pub"
    assert build_pages.build(out, [], site) == 1                                   # 見積内訳の出すの行で止まる（公開か分からない）
    assert (site / shown).exists() and _internal_in(site) == {"DOC-X05"}
    text = re.sub(r"<[^>]+>", " ", (site / shown).read_text(encoding="utf-8"))
    assert text.count("見積内訳") == 0 and text.count("単金") == 0
    assert [b for b in site_links.check(site) if "DOC-X05" in b or b.split(": ", 1)[0] == "index.html"] == []
    priv = tmp_path / "_priv"
    assert build_pages.build(out, [], priv, private=True) == 0
    assert (priv / shown).exists() and [x for x in priv.rglob("_DOC-P90_*") if x.is_file()]     # 社内のサイトでは全部載る
    tailoring(root, OPEN_ROW)                                                       # 案件概要を出さない: 社内の版は全部載せる
    render.render(root, out, today="2026-12-25", office_fit="off")
    inner = (out / X05_DIR / "_DOC-X05_案件概要.html").read_text(encoding="utf-8")
    assert "見積内訳" in re.sub(r"<[^>]+>", " ", inner)


def test_公開に出す版の案件概要は_公開に載らない社内向けの文書の行と社内の頁の案内を載せず_社内の版は全部載せる():
    """独立レビュー rev107 の (e)(f)。公開の木に無い頁（原本との対応・見積内訳）を案内しない。"""
    import onboarding
    import test_onboarding as O
    import copy
    cat = copy.deepcopy(O.CATALOG)
    for d in cat["documents"]:
        d["tailoring"] = {"pages": "出す" if d["id"] == "DOC-X05" else ("出さない" if tailor.internal(d) else "出す"), "create": "作成する"}
    srcs, project = O.sources(O.FILES)
    pub, _ = onboarding.body_html(onboarding.model(srcs, cat, project, "2027-06-05", public=True))
    inner, _ = onboarding.body_html(onboarding.model(srcs, cat, project, "2027-06-05"))
    text = lambda h: re.sub(r"<[^>]+>", " ", h)  # noqa: E731
    assert "DOC-P90" not in pub and "見積内訳" not in text(pub) and "単金" not in text(pub)
    assert "原本との対応（社内向け）" not in text(pub)
    assert "DOC-P90" in inner and "原本との対応（社内向け）" in text(inner)               # 社内の版は全部載せる


def test_PJ_計画書のフォルダの表と_N5_は_公開に出すと決めた社内向けの文書を客先向けとして扱わない_N5_は語を見る(tmp_path):
    """独立レビュー rev107 の (d)(f)。PJ 計画書（客先に渡す）のフォルダの表に社内向けの文書を出さない。公開に出す社内向けの
    文書は N5 の社内の語を見る（公開に出ない社内向けの文書は今までどおり見ない）。"""
    import pj_manage
    import spec_check
    import test_estimate as E
    shown = {"id": "DOC-X05", "name": "案件概要", "audience": "社内", "stage": "共通", "tailoring": {"pages": "出す", "create": "作成する"}}
    plain = {"id": "DOC-R01", "name": "業務要件定義書", "stage": "要件定義", "tailoring": {"pages": "出す", "create": "作成する"}}
    names = " ".join(str(r) for r in pj_manage.layout_rows([shown, plain]))
    assert "案件概要" not in names and "業務要件定義書" in names
    root = E.make(tmp_path, {E.EST: E.EST_BODY, E.FR: E.FR_BODY})
    p = root / STK
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("meta: {names: fictional}\nstakeholders: []\n", encoding="utf-8")
    folder = root / "deliverables" / X05_DIR
    folder.mkdir(parents=True)
    (folder / "DOC-X05_案件概要.html").write_text("<p>申し送り: design_trace.py の D1</p>", encoding="utf-8")
    n5 = lambda: {i["where"].rsplit("/", 1)[-1] for i in spec_check.run(root, None, False).items if i["code"] == "N5"}  # noqa: E731
    tailoring(root, X05_OPEN)
    assert "DOC-X05_案件概要.html" in n5()
    tailoring(root, "items: []\n")
    assert "DOC-X05_案件概要.html" not in n5()


# ---------------------------------------------------------------- 途中のコミットで消えていた試験（戻した）
def test_成果物一覧の頁の見出しは目録の_pages_entry_で決め_無ければ社内向けの文書の見出し():
    import render
    plain = {"id": "DOC-P90", "name": "見積内訳（社内用）"}
    entry = {"id": "DOC-X05", "name": "案件概要", "pages_entry": "はじめて参画する方へ"}
    got = render.internal_pages_html([(entry, ["90-社内/DOC-X05_案件概要.html"]), (plain, ["10-PJ管理/DOC-P90_見積内訳_社内用.pptx"])])
    assert got.index("はじめて参画する方へ") < got.index("社内向けの文書（Pages に出すと決めたもの）")
    assert 'href="90-社内/DOC-X05_案件概要.html"' in got and 'href="10-PJ管理/DOC-P90_見積内訳_社内用.pptx"' in got
    assert render.internal_pages_html([]) == ""


# ---------------------------------------------------------------- 関連の図の更新漏れ（N7）
def test_N7_図に出るのに線の無い文書と_相手も理由も無い_map_false_を出す():
    import map_lint
    cat = yaml.safe_load(textwrap.dedent("""
        documents:
          - {id: DOC-R01, name: 業務要件定義書, phase: 要件定義, feeds: [DOC-R02]}
          - {id: DOC-R02, name: システム要件定義書, phase: 要件定義}
          - {id: DOC-R12, name: ステークホルダー一覧, phase: 要件定義}
          - {id: DOC-X02, name: 用語集, phase: 横断}
          - {id: DOC-X01, name: 成果物一覧, phase: 横断, map: false}
          - {id: DOC-X04, name: 成果物定義書, phase: 横断, map: false, map_reason: 全部の文書の定義を持つ}
          - {id: DOC-D05, name: 画面設計書, phase: 設計, map: false, map_with: DOC-R02}
          - {id: DOC-R99, name: 廃止した文書, phase: 要件定義, status: 廃止}
    """))
    got = map_lint.findings(cat)
    assert sorted(i for i, _m in got) == ["DOC-R12", "DOC-X01"]          # 共通の列・相手の箱のある map: false・廃止は見ない
    assert all("map_reason" in m for _i, m in got)


@pytest.mark.listing
def test_N7_同梱の目録は_図の更新漏れが_0_件():
    import map_lint
    cat = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    assert map_lint.findings(cat) == []


def test_N7_は_spec_check_のエラーで_検査の重さの表と方法の台帳にある(tmp_path):
    import spec_check
    import test_spec_check as T
    root = T.make(tmp_path, {})
    cat = root / "docs/documents.yaml"
    data = yaml.safe_load(cat.read_text(encoding="utf-8"))
    data["documents"].append({"id": "DOC-R98", "name": "線の無い文書", "phase": "要件定義"})
    cat.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    got = [i for i in spec_check.run(root, None, False).items if i["code"] == "N7"]
    assert [(i["level"], "DOC-R98" in i["msg"]) for i in got] == [("error", True)]
    levels = yaml.safe_load((ROOT / "templates/standards/check-levels.yaml").read_text(encoding="utf-8"))
    assert "N7" in levels["levels"]
    led = (ROOT / "templates/standards/methods.yaml").read_text(encoding="utf-8")
    assert re.search(r"target: N7\b", led)


def test_K5_は社内向けの文書を_ID_で厳密に除き_同じフォルダの客先向けのファイルと似た_ID_は見る(tmp_path):
    import spec_check
    import test_estimate as E
    root = E.make(tmp_path, {E.EST: E.EST_BODY, E.FR: E.FR_BODY})
    E.write_est(root, rates=E.RATES)
    tailoring(root, OPEN_ROW)
    folder = root / "deliverables" / P90_DIR
    folder.mkdir(parents=True)
    (folder / "DOC-P90_見積内訳_社内用.html").write_text("<p>PM は 1,600,000 円</p>", encoding="utf-8")       # 社内向け（出すと決めた）
    (folder / "DOC-P01_PJ計画書_写し.html").write_text("<p>PM は 1,600,000 円</p>", encoding="utf-8")       # 同じフォルダの客先向け
    (folder / "DOC-P90-DS_見積内訳_様式.html").write_text("<p>PM は 1,600,000 円</p>", encoding="utf-8")    # 似た ID の別の文書
    where = {i["where"].rsplit("/", 1)[-1] for i in spec_check.run(root, None, False).items if i["code"] == "K5"}
    assert "DOC-P90_見積内訳_社内用.html" not in where
    assert {"DOC-P01_PJ計画書_写し.html", "DOC-P90-DS_見積内訳_様式.html"} <= where


def test_出すと決めた社内向けの文書の_HTML_の頁の上に社内向けと分かる_1_行を出す(tmp_path):
    import render
    page = "<!doctype html><html><head></head><body class=\"doc\"><h1>案件概要</h1></body></html>"
    got = render.mark_internal_page(page)
    assert got.count(render.INTERNAL_NOTE) == 1 and got.index(render.INTERNAL_NOTE) < got.index("<h1>")
    assert render.mark_internal_page(got) == got                                        # 作り直しても 1 行のまま
    out = tmp_path / "deliverables"
    (out / "90-社内").mkdir(parents=True)
    (out / "90-社内/DOC-X05_案件概要.html").write_text(page, encoding="utf-8")
    (out / "90-社内/DOC-R01_業務要件定義書.html").write_text(page, encoding="utf-8")
    shown = {"id": "DOC-X05", "audience": "社内", "tailoring": {"pages": "出す"}}
    plain = {"id": "DOC-R01"}
    render.mark_internal_files(out, [(shown, ["90-社内/DOC-X05_案件概要.html"]), (plain, ["90-社内/DOC-R01_業務要件定義書.html"])])
    assert render.INTERNAL_NOTE in (out / "90-社内/DOC-X05_案件概要.html").read_text(encoding="utf-8")
    assert render.INTERNAL_NOTE not in (out / "90-社内/DOC-R01_業務要件定義書.html").read_text(encoding="utf-8")


# ---------------------------------------------------------------- 独立レビュー（2 回目）の指摘
def test_案件概要は目録の_audience_に依らず社内向けで_客先向けの一覧と名前の決まりから外れない(tmp_path):
    root = _x05_case(tmp_path, names=None)
    tailoring(root, "items: []\n")
    for kw in ({"audience": None}, {"audience": None, "audiense": "社内"}, {"audience": "客先"}, {"audience": ""}):
        _catalog_edit(root, "DOC-X05", **{"audiense": None, **kw})
        assert tailor.internal(x05(root)) and not tailor.published(x05(root)), kw


def test_同じ文書の行が_2_つあるときは出さない側を採る(tmp_path):
    root = _x05_case(tmp_path)
    shown = X05_OPEN.replace("items:\n", "")
    for other in ("  - {doc: DOC-X05, pages: 出さない, reason: やめた, decided_on: 2026-12-25}\n", "  - {doc: DOC-X05, reason: 作る理由}\n"):
        for rows in (shown + other, other + shown):
            tailoring(root, "items:\n" + rows)
            assert not tailor.published(x05(root)), rows
    tailoring(root, "items:\n" + shown + shown)
    assert tailor.published(x05(root))                                       # どちらも出すなら出す
    tailoring(root, "items:\n  - {doc: DOC-R01, pages: 出さない}\n  - {doc: DOC-R01, pages: 出す}\n")   # 客先向けの文書も同じ
    cat, _ = render_forms.load_catalog(root)
    assert not tailor.published(next(d for d in cat["documents"] if d["id"] == "DOC-R01"))


def test_公開に出す版の案件概要は_内部の問合せの_ID_を決定の記録と同じ言い方に隠す(tmp_path):
    import render
    root = _x05_case(tmp_path)
    q = next(p for p in (root / "docs").rglob("inquiries.yaml"))
    doc = yaml.safe_load(q.read_text(encoding="utf-8"))
    doc["items"].append({"id": "INQ-901", "question": "社内だけの相談", "answer_by": "内部"})
    q.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    run = root / "docs/00-project/runs/20270603-0900-design.yaml"
    run.parent.mkdir(parents=True, exist_ok=True)
    run.write_text("run_id: 20270603-0900-design\ndesign_issues: [並び順は INQ-901 の答えを待つ]\n", encoding="utf-8")
    out = root / "deliverables"
    tailoring(root, X05_OPEN)
    render.render(root, out, today="2027-06-05")
    text = (out / X05_DIR / "DOC-X05_案件概要.html").read_text(encoding="utf-8")
    assert "INQ-901" not in text
    assert "開発側の確認事項" in text and "の答えを待つ" in text and "社内だけの相談" not in text
    tailoring(root, "items: []\n")
    render.render(root, out, today="2027-06-05")
    assert "INQ-901" in (out / X05_DIR / "_DOC-X05_案件概要.html").read_text(encoding="utf-8")      # 社内の版は番号で追える


def _x05_page(root: pathlib.Path, body: str) -> pathlib.Path:
    """人が手で直した（または古い）公開の名前の案件概要を置く。"""
    p = root / "deliverables" / X05_DIR / "DOC-X05_案件概要.html"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(f"<html><body><p>{tailor.INTERNAL_NOTE}</p><p>{body}</p></body></html>", encoding="utf-8")
    return p


def test_組み立ては_出さないと決めた案件概要の公開の名前のファイルを_手直しの有無に依らず外す(tmp_path, capsys):
    import build_pages
    import render
    root = _issue_case(tmp_path, "照会の並び順")
    out = root / "deliverables"
    render.render(root, out, today="2026-12-25", office_fit="off")
    page = out / X05_DIR / "DOC-X05_案件概要.html"
    page.write_text(page.read_text(encoding="utf-8") + "<!-- 手直し -->", encoding="utf-8")
    assert build_pages.build(out, [], tmp_path / "s0") == 0 and (tmp_path / "s0" / X05_DIR / page.name).exists()
    for i, rows in enumerate(("items: []\n", X05_OPEN.replace("pages: 出す", "pages: 出さない"),
                              X05_OPEN.replace("pages: 出す", "create: 作成しない, pages: 出す"))):
        tailoring(root, rows)
        render.render(root, out, today="2026-12-25", office_fit="off")
        _x05_page(root, "前に出した版")
        site = tmp_path / f"s{i + 1}"
        assert build_pages.build(out, [], site) == 0, rows                  # 外せば足りる。止めると、前に出した版が載ったままになる
        assert not [p for p in site.rglob("*DOC-X05*") if p.is_file()], rows
        assert "DOC-X05" in capsys.readouterr().err                          # 外したことは知らせる


def test_組み立ても案件概要の本文の金額を見て_数を出さずに知らせる(tmp_path, capsys):
    import build_pages
    root = _issue_case(tmp_path, "照会の並び順")
    _x05_page(root, "照会の並び順")
    assert build_pages.build(root / "deliverables", [], tmp_path / "ok") == 0
    _x05_page(root, "PM の単金 1,600,000 円")
    site = tmp_path / "ng"
    assert build_pages.build(root / "deliverables", [], site) == 1
    assert not [p for p in site.rglob("*DOC-X05*") if p.is_file()]
    err = capsys.readouterr().err
    assert "DOC-X05" in err and "1,600,000" not in err                        # 公開のリポジトリでは実行の記録も誰でも読める
    _x05_page(root, "照会の並び順").rename(root / "deliverables" / X05_DIR / "DOC-X05_案件概要の控え.xlsx")
    assert build_pages.build(root / "deliverables", [], tmp_path / "ng2") == 1   # 本文を確かめられない形は載せない


def test_組み立ては_架空の印の無い案件の案件概要を_公開の名前で残っていても載せない(tmp_path):
    import build_pages
    root = _issue_case(tmp_path, "照会の並び順")
    _x05_page(root, "照会の並び順")
    (root / STK).write_text("stakeholders: []\n", encoding="utf-8")            # 出すと決めた後に、名前を実名にして印を外した
    site = tmp_path / "s"
    assert build_pages.build(root / "deliverables", [], site) == 1
    assert not [p for p in site.rglob("*DOC-X05*") if p.is_file()]


@pytest.mark.parametrize("note", ["SAMPLE_NOTE", "INTERNAL_NOTE"])
def test_公開の関門は_名前を変えた社内向けの頁を_頁の印で外す(tmp_path, capsys, note):
    """見本の頁（上の 1 行が「架空の案件の見本」）と社内向けの頁の控え・改名は、文でなく頁の印（class="internal-note"）で
    見分けて、公開の木に入れない。同じ語を本文に書いただけの頁は外さない。"""
    import build_pages
    import render
    root = _issue_case(tmp_path, "照会の並び順")
    out = root / "deliverables"
    page = render.mark_internal_page("<html><body><h1>案件概要</h1></body></html>", getattr(tailor, note))
    copies = ["案件概要_控え.html", f"{X05_DIR}/案件概要 - コピー.html", "控え/案件概要.HTML", "案件概要.htm"]
    for rel in copies:
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_text(page, encoding="utf-8")
    (out / "用語.html").write_text(f"<html><body><p>{tailor.SAMPLE_NOTE}を作る</p></body></html>", encoding="utf-8")
    site = tmp_path / "main"
    assert build_pages.build(out, [], site) == 1
    assert not [r for r in copies if (site / r).exists()] and (site / "用語.html").exists(), _files(site)
    assert "案件概要_控え.html" in capsys.readouterr().err
    pr = tmp_path / "pr"
    assert build_pages.build(None, [("7", out, "控え")], pr) == 0          # 確認依頼のプレビューは、その 1 本だけを外す
    assert not (pr / "pr" / "7").exists()


def test_止まった_PR_はプレビューだけ外して知らせ_main_とほかの_PR_は載せる(tmp_path, capsys):
    import build_pages
    main, good, bad, stop = (_issue_case(tmp_path / n, "照会の並び順") for n in ("main", "good", "bad", "stop"))
    for r in (main, good):
        _x05_page(r, "照会の並び順")
    _x05_page(bad, "PM の単金 1,600,000 円")
    _x05_page(stop, "照会の並び順")
    hidden = stop / "deliverables" / P90_DIR / "_DOC-P90_見積内訳_社内用.pptx"
    hidden.parent.mkdir(parents=True)
    hidden.write_bytes(b"x")
    (stop / "deliverables" / build_pages.LIST).write_text(f"{P90_DIR}/{hidden.name}\t{build_pages.STOP}\n", encoding="utf-8")
    site = tmp_path / "_site"
    pr = [("7", good / "deliverables", "良い版"), ("8", bad / "deliverables", "単金の版"), ("9", stop / "deliverables", "見積を出す版")]
    assert build_pages.build(main / "deliverables", pr, site) == 0
    assert (site / X05_DIR / "DOC-X05_案件概要.html").exists() and (site / "pr/7" / X05_DIR / "DOC-X05_案件概要.html").exists()
    assert not (site / "pr/8").exists() and not (site / "pr/9").exists()
    idx = (site / "index.html").read_text(encoding="utf-8")
    assert 'href="pr/7/"' in idx and "pr/8" not in idx and "pr/9" not in idx                     # 切れるリンクを置かない
    got = capsys.readouterr()
    assert [x for x in got.out.splitlines() if x.startswith("::warning") and "No.8" in x]        # 実行の画面に出る知らせ
    assert [x for x in got.out.splitlines() if x.startswith("::warning") and "No.9" in x]
    assert "1,600,000" not in got.out + got.err
    assert build_pages.build(bad / "deliverables", pr[:1], tmp_path / "_site2") == 1             # main の側で止まれば今までどおり失敗


def test_Pages_の_workflow_は_PyYAML_を入れて組み立て_プレビューの原本も渡す():
    wf = yaml.safe_load((ROOT / ".github/workflows/docs-pages.yml").read_text(encoding="utf-8"))
    steps = wf["jobs"]["build"]["steps"]
    at = next(i for i, x in enumerate(steps) if "build_pages.py" in str(x.get("run")))
    assert re.search(r"uv run --no-project --with pyyaml==[\d.]+ python main/tools/build_pages\.py ", steps[at]["run"])
    uv = [i for i, x in enumerate(steps) if str(x.get("uses", "")).startswith("astral-sh/setup-uv@")]
    assert uv and uv[0] < at and steps[uv[0]].get("if") == steps[at].get("if")                   # 組み立てる回には必ず uv がある
    assert re.search(r"git -C main archive FETCH_HEAD deliverables docs\b", steps[at]["run"])      # 案件概要の本文を、その PR の原本で確かめる


def test_Pages_の組み立ては_PyYAML_だけで動く(tmp_path):
    """workflow は PyYAML だけを入れて呼ぶ。openpyxl・python-pptx などを読み込むと、サイト全体が配信されなくなる。"""
    import subprocess
    root = _issue_case(tmp_path, "照会の並び順")
    _x05_page(root, "照会の並び順")
    code = textwrap.dedent(f"""
        import sys
        class Deny:
            def find_spec(self, name, path=None, target=None):
                if name.split(".")[0] in ("openpyxl", "pptx", "docx", "lxml", "PIL", "jsonschema"):
                    raise ModuleNotFoundError(name)
        sys.meta_path.insert(0, Deny())
        sys.path.insert(0, {str(ROOT / "tools")!r})
        import build_pages
        sys.exit(build_pages.main_cli(["--main", {str(root / "deliverables")!r}, "--out", {str(tmp_path / "s")!r}]))
    """)
    p = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    assert (tmp_path / "s" / X05_DIR / "DOC-X05_案件概要.html").exists()
