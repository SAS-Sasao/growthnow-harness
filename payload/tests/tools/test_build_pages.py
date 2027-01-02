import re
import subprocess
import os
import zipfile
from pathlib import Path
from urllib.parse import quote

import pytest
import yaml

import build_pages
import made_files
from build_pages import build


def _site(tmp: Path, name: str, body: str) -> Path:
    d = tmp / name
    d.mkdir(parents=True)
    (d / "index.html").write_text(f"<html><body><p>{body}</p></body></html>", encoding="utf-8")
    (d / "DOC-R01.html").write_text("<html><body class='x'><p>doc</p></body></html>", encoding="utf-8")
    (d / "DOC-R01.docx").write_bytes(b"PK")
    return d


def test_main_と_プレビューを並べる(tmp_path):
    main = _site(tmp_path, "main", "承認済み")
    pr = _site(tmp_path, "pr", "レビュー中")
    out = tmp_path / "_site"
    build(main, [("2", pr, "要件定義 1 回目")], out)
    assert (out / ".nojekyll").exists()
    assert (out / "DOC-R01.docx").exists()
    top = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="pr/2/"' in top and "承認済み" in top
    doc = (out / "pr/2/DOC-R01.html").read_text(encoding="utf-8")
    assert "プレビュー: 変更の確認依頼 No.2" in doc and 'href="../../"' in doc
    assert doc.index("<body class='x'>") < doc.index("プレビュー")


def test_main_に文書が無くても出す(tmp_path):
    pr = _site(tmp_path, "pr", "レビュー中")
    out = tmp_path / "_site"
    build(None, [("5", pr, "設計")], out)
    top = (out / "index.html").read_text(encoding="utf-8")
    assert "まだ承認した文書が無い" in top and 'href="pr/5/"' in top


def test_社内向けの頁は_Pages_に出さない(tmp_path):
    main = _site(tmp_path, "main", "承認済み")
    pr = _site(tmp_path, "pr", "レビュー中")
    for d in (main, pr):
        (d / "_trace.html").write_text("<html><body>trace</body></html>", encoding="utf-8")
    out = tmp_path / "_site"
    build(main, [("2", pr, "要件定義")], out)
    assert not (out / "_trace.html").exists() and not (out / "pr/2/_trace.html").exists()
    assert (out / "pr/2/DOC-R01.html").exists()


def _answers(visibility: str, pages_public: str):
    """gh api の答えを決めた run（空なら失敗の終了コード）。"""
    def run(cmd, **kw):
        out = pages_public if any("/pages" in c for c in cmd) else visibility
        return subprocess.CompletedProcess(cmd, 0 if out else 1, stdout=out + "\n" if out else "", stderr="")
    return run


def test_BP_UT_01_サイトが非公開と言えるのはリポジトリもサイトも非公開のときだけ():
    assert build_pages.site_private("o/r", run=_answers("private", "false")) is True
    assert build_pages.site_private("o/r", run=_answers("internal", "false")) is True
    assert build_pages.site_private("o/r", run=_answers("public", "false")) is False
    assert build_pages.site_private("o/r", run=_answers("private", "true")) is False
    assert build_pages.site_private("o/r", run=_answers("private", "")) is False
    assert build_pages.site_private("o/r", run=_answers("", "false")) is False
    assert build_pages.site_private("", run=_answers("private", "false")) is False


def test_BP_UT_02_非公開のサイトでだけ一覧にある社内向けの頁を載せる(tmp_path):
    main = _site(tmp_path, "main", "承認済み")
    pr = _site(tmp_path, "pr", "レビュー中")
    for d in (main, pr):
        (d / "10").mkdir()
        (d / "10" / "_DOC-P19_g.html").write_text("<html><body>guide</body></html>", encoding="utf-8")
        (d / "_trace.html").write_text("<html><body>trace</body></html>", encoding="utf-8")
        (d / build_pages.LIST).write_text("10/_DOC-P19_g.html\n../secret.html\n/etc/passwd\n", encoding="utf-8")
    (tmp_path / "secret.html").write_text("x", encoding="utf-8")
    out = tmp_path / "_site"
    build(main, [("2", pr, "要件定義")], out, private=True)
    assert (out / "10/_DOC-P19_g.html").exists() and (out / "pr/2/10/_DOC-P19_g.html").exists()
    assert "プレビュー" in (out / "pr/2/10/_DOC-P19_g.html").read_text(encoding="utf-8")
    assert not (out / "_trace.html").exists() and not (out / build_pages.LIST).exists()
    assert not (out / "secret.html").exists() and not (out / "etc").exists()   # 外を指す行は載せない
    out2 = tmp_path / "_site2"
    build(main, [("2", pr, "要件定義")], out2)
    assert not (out2 / "10/_DOC-P19_g.html").exists() and not (out2 / "pr/2/10/_DOC-P19_g.html").exists()


def test_BP_UT_03_renderの一覧は社内向けでpagesが出すの文書だけ():
    import render
    written = [({"id": "DOC-P19", "audience": "社内", "pages": "出す"}, ["10/_DOC-P19_g.html"]),
               ({"id": "DOC-P90", "audience": "社内"}, ["10/_DOC-P90_e.pptx"]),
               ({"id": "DOC-P01", "pages": "出す"}, ["10/DOC-P01_p.html"])]
    assert render.pages_internal(written) == ["10/_DOC-P19_g.html"]


TABLE = "docs/01-requirements/02-business/stakeholders.yaml"
MARKED = "meta: {names: fictional}\nitems: [{id: SH-01, name: 山田 花子}]\n"
UNMARKED = "meta: {title: 参画者}\nitems: [{id: SH-01, name: 山田 花子}]\n"


def _case(tmp: Path, name: str, table: str | None) -> Path:
    """案件の写し（deliverables と参画者の表）。返すのは deliverables。"""
    if table is not None:
        (tmp / name / TABLE).parent.mkdir(parents=True)
        (tmp / name / TABLE).write_text(table, encoding="utf-8")
    return _site(tmp / name, "deliverables", name)


def _cli(monkeypatch, tmp: Path, private: bool | None, main: Path, *previews: tuple[str, Path], site: bool = False) -> tuple[int, Path]:
    import kickoff
    monkeypatch.setattr(kickoff, "visibility", lambda *a, **k: (private, "試験の答え"))
    monkeypatch.setattr(build_pages, "site_private", lambda repo, **k: site)
    out = tmp / "_site"
    args = [x for n, p in previews for x in ("--preview", f"{n}={p}:題 {n}")]
    return build_pages.main_cli(["--main", str(main), *args, "--out", str(out), "--repo", "o/r"]), out


def _why(tmp: Path, name: str, table: str | None, revisions: str | None = None) -> str:
    root = _case(tmp, name, table).parent
    if revisions is not None:
        (root / "docs/00-project").mkdir(parents=True, exist_ok=True)
        (root / "docs/00-project/revisions.yaml").write_text(revisions, encoding="utf-8")
    return build_pages.names_gap(root)


def test_BP_UT_04_架空の印が無い理由を返す(tmp_path):
    def why(name, table):
        return _why(tmp_path, name, table)
    assert why("ok", MARKED) == ""
    assert "印（meta.names: fictional）が無い" in why("no", UNMARKED)
    assert "印（meta.names: fictional）が無い" in why("row", "items: [{id: SH-01, name: 山田 花子, names: fictional}, {id: SH-02, name: 佐藤 一郎}]\n")
    assert "読めない" in why("broken", "meta: {names: fictional\nitems: [")
    assert "読めない" in why("shape", "items: [山田 花子]\n") and "読めない" in why("shape2", "山田 花子\n")   # 中の名前を確かめられない形


def test_BP_UT_08_名前のある人が1人もいなければ止めない(tmp_path):
    assert _why(tmp_path, "role", "items: [{id: SH-01, role: 業務の担当}]\n") == ""
    assert _why(tmp_path, "mask", "items: [{id: SH-01, role: 業務の担当, name: P-07}, {id: SH-02, name: 調整中}]\n") == ""
    assert _why(tmp_path, "zero", "items: []\n") == ""
    (tmp_path / "none/docs").mkdir(parents=True)
    assert _why(tmp_path, "none", None) == ""
    assert "docs/" in _why(tmp_path, "nodocs", None)   # 原本ごと無ければ、名前があるか分からない（文書だけを取り出したプレビュー）
    assert "印（meta.names" in _why(tmp_path, "one", "items: [{id: SH-01, name: P-07}, {id: SH-02, name: 山田 花子}]\n")


REC = "revisions:\n  - {version: req/v1, approved_by: %s, changes: [{by: %s, reviewed_by: %s, summary: 初版}]}\n"


def test_BP_UT_09_改版の記録に直に書いた表に無い名前を見る(tmp_path):
    for i, who in enumerate([("田中 実", "SH-01", "SH-01"), ("SH-01", "田中 実", "SH-01"), ("SH-01", "SH-01", "[SH-01, 田中 実]")]):
        for j, table in enumerate([MARKED, "items: []\n", None]):   # 印は表の人の分だけ。表が空でも抜けない
            got = _why(tmp_path, f"c{i}{j}", table, REC % who)
            assert "revisions.yaml" in got and "req/v1" in got and "田中" not in got
    assert _why(tmp_path, "ok", MARKED, REC % ("開発側の PM", "SH-01", "SH-01")) == ""
    assert "読めない" in _why(tmp_path, "bad", MARKED, "revisions: [")


def test_BP_UT_05_印の無い確認依頼はそのプレビューだけを外す(tmp_path, monkeypatch, capsys):
    main, good, bad = _case(tmp_path, "main", MARKED), _case(tmp_path, "good", MARKED), _case(tmp_path, "bad", UNMARKED)
    rc, out = _cli(monkeypatch, tmp_path, False, main, ("2", good), ("3", bad))
    assert rc == 0 and (out / "DOC-R01.html").exists() and (out / "pr/2/DOC-R01.html").exists() and not (out / "pr/3").exists()
    said = capsys.readouterr().out
    assert "::warning" in said and "No.3" in said and "No.2" not in said
    assert 'href="pr/3/"' not in (out / "index.html").read_text(encoding="utf-8")


def test_BP_UT_06_mainに文書が無ければ参画者の表を見ない(tmp_path, monkeypatch):
    rc, out = _cli(monkeypatch, tmp_path, False, tmp_path / "main" / "deliverables", ("2", _case(tmp_path, "good", MARKED)))
    assert rc == 0 and (out / "pr/2/DOC-R01.html").exists()


def test_BP_UT_07_非公開のリポジトリでもサイトが非公開と確かめられなければ止める(tmp_path, monkeypatch, capsys):
    main = _case(tmp_path, "main", UNMARKED)
    rc, out = _cli(monkeypatch, tmp_path, True, main)
    said = capsys.readouterr().err
    assert rc == 1 and not (out / "DOC-R01.html").exists()
    assert "names: fictional" in said and "サイトを非公開" in said and "伏せ字" in said   # 直し方の 3 つ
    rc, _ = _cli(monkeypatch, tmp_path, True, main, site=True)
    assert rc == 0 and (out / "DOC-R01.html").exists()


def test_仕様のidが全部試験にある():
    spec = yaml.safe_load((Path(__file__).parent / "specs" / "build_pages.yaml").read_text(encoding="utf-8"))
    names = Path(__file__).read_text(encoding="utf-8")
    for it in spec["items"]:
        assert f"test_{it['id'].replace('-', '_')}_" in names, it["id"]


def _made(main: Path, *names: str) -> None:
    """道具が作った物の記録（.harness/made-files.txt）を、deliverables の隣の案件の根に置く。"""
    p = main.parent / ".harness/made-files.txt"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("# 記録\n" + "".join(f"0123456789abcdef  {n}\n" for n in names), encoding="utf-8")


def test_道具が作った物の一覧に無いファイルは公開に出さず_名前を知らせる(tmp_path, capsys, monkeypatch):
    """社内向けの印が付かないファイル（改名した控え・pptx・xlsx）は中身で見分けられないので、許す一覧の側で守る（backlog 640）。"""
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    main = _site(tmp_path / "m", "deliverables", "承認済み")
    (main / "見積の控え.xlsx").write_bytes(b"PK")
    (main / "sub").mkdir()
    (main / "sub/memo.pptx").write_bytes(b"PK")
    _made(main, "index.html", "DOC-R01.html", "DOC-R01.docx")
    pr = _site(tmp_path / "p", "deliverables", "レビュー中")
    (pr / "控え.docx").write_bytes(b"PK")
    _made(pr, "index.html", "DOC-R01.html", "DOC-R01.docx")
    out = tmp_path / "_site"
    assert build(main, [("2", pr, "題")], out) == 0
    published = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
    assert published == [".nojekyll", "DOC-R01.docx", "DOC-R01.html", "index.html",
                         "pr/2/DOC-R01.docx", "pr/2/DOC-R01.html", "pr/2/index.html"]
    said = capsys.readouterr().out
    for name in ("見積の控え.xlsx", "sub/memo.pptx", "pr/2/控え.docx"):
        assert name in said and name in summary.read_text(encoding="utf-8"), name


def test_作った物の一覧が無い案件は_今までどおり出して知らせる(tmp_path, capsys):
    main = _site(tmp_path / "m", "deliverables", "承認済み")
    (main / "手で置いた資料.pptx").write_bytes(b"PK")
    out = tmp_path / "_site"
    assert build(main, [], out) == 0
    assert (out / "手で置いた資料.pptx").exists()
    assert "made-files" in capsys.readouterr().out


def _collect_one_pr(tmp: Path) -> Path:
    """docs-pages の「開いている確認依頼の文書を集める」手順のうち、1 件分の shell を本物の git で走らせる。返すのは集めた先。"""
    text = yaml.safe_load((Path(__file__).resolve().parents[2] / ".github/workflows/docs-pages.yml").read_text(encoding="utf-8"))
    script = next(st["run"] for job in text["jobs"].values() for st in job["steps"] if "prs.tsv" in st.get("run", ""))
    one = script[script.index('if git -C main archive'):script.index('done < prs.tsv')]
    main = tmp / "main"
    main.mkdir()
    for rel in ("deliverables/index.html", "docs/a.yaml", ".harness/made-files.txt"):
        (main / rel).parent.mkdir(parents=True, exist_ok=True)
        (main / rel).write_text("x\n", encoding="utf-8")
    git = ["git", "-C", str(main), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.hooksPath=/dev/null"]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "x"], ["fetch", "-q", ".", "HEAD"]):
        subprocess.run([*git, *args], check=True, capture_output=True)
    subprocess.run(["bash", "-euc", f'num=1; title=t; dir="pr-1"; args=(); mkdir -p "$dir"\n{one}'], cwd=tmp, check=True, capture_output=True)
    return tmp / "pr-1"


def test_確認依頼の枝からは_作った物の一覧も取り出して置く(tmp_path):
    """置けていないと、プレビューは一覧が無い扱いになり、全部出てしまう。"""
    got = _collect_one_pr(tmp_path)
    assert (got / ".harness/made-files.txt").read_text(encoding="utf-8") == "x\n"
    assert (got / "deliverables/index.html").is_file()


def test_一覧だけを直したコミットでも_公開を回す():
    on = yaml.safe_load((Path(__file__).resolve().parents[2] / ".github/workflows/docs-pages.yml").read_text(encoding="utf-8"))[True]
    assert ".harness/made-files.txt" in on["push"]["paths"] and ".harness/made-files.txt" in on["pull_request"]["paths"]


def test_BP_UT_10_フォルダへのリンクの中身も_一覧に無ければ出さない(tmp_path, capsys):
    main = _site(tmp_path / "m", "deliverables", "承認済み")
    (main / "_secret").mkdir()
    (main / "_secret/memo.xlsx").write_bytes(b"PK")
    (main / "ref").symlink_to(main / "_secret", target_is_directory=True)
    _made(main, "index.html", "DOC-R01.html", "DOC-R01.docx")
    out = tmp_path / "_site"
    assert build(main, [], out) == 0
    assert not (out / "ref/memo.xlsx").exists() and "ref/memo.xlsx" in capsys.readouterr().out


def test_BP_UT_11_入口の頁からリンクのあるファイルが一覧に無ければ_公開を止める(tmp_path, capsys):
    """記録を同じコミットに入れ忘れた形。黙って外すと、出ていた文書が消える。止めれば、前に配信した版が残る。"""
    main = _site(tmp_path / "m", "deliverables", "承認済み")
    (main / "00-共通").mkdir()
    (main / "00-共通/DOC-R01_業務要件定義書.html").write_text("<html><body>x</body></html>", encoding="utf-8")
    (main / "index.html").write_text('<html><body><a href="00-%E5%85%B1%E9%80%9A/DOC-R01_%E6%A5%AD%E5%8B%99%E8%A6%81%E4%BB%B6%E5%AE%9A%E7%BE%A9%E6%9B%B8.html#a">要件</a></body></html>',
                                     encoding="utf-8")
    _made(main, "index.html", "DOC-R01.html", "DOC-R01.docx")
    assert build(main, [], tmp_path / "_site") == 1
    said = capsys.readouterr()
    assert "00-共通/DOC-R01_業務要件定義書.html" in said.err and "made-files" in said.err
    _made(main, "DOC-R01.html", "DOC-R01.docx", "00-共通/DOC-R01_業務要件定義書.html")   # 入口の頁そのものが一覧に無い
    assert build(main, [], tmp_path / "_site2") == 1
    _made(main, "index.html", "DOC-R01.html", "DOC-R01.docx", "00-共通/DOC-R01_業務要件定義書.html")
    assert build(main, [], tmp_path / "_site3") == 0


def test_プレビューは_リンクのある文書が外れるなら載せず_一覧が無ければ全部を出す(tmp_path, capsys):
    main = _site(tmp_path / "m", "deliverables", "承認済み")
    _made(main, "index.html", "DOC-R01.html", "DOC-R01.docx")
    broken = _site(tmp_path / "a", "deliverables", "足した")
    (broken / "index.html").write_text('<html><body><a href="DOC-R01.html">d</a></body></html>', encoding="utf-8")
    _made(broken, "index.html")
    bare = _site(tmp_path / "b", "deliverables", "一覧の無い枝")
    out = tmp_path / "_site"
    assert build(main, [("3", broken, "題"), ("4", bare, "題")], out) == 0
    assert not (out / "pr/3").exists() and (out / "pr/4/DOC-R01.docx").exists()
    said = capsys.readouterr().out
    assert "No.3" in said and "made-files" in said


@pytest.mark.listing
def test_成果物を_git_add_する手順は_作った物の一覧も載せる():
    """一覧を載せ忘れると、足した文書が公開の頁に出ない。手順書・Skill・workflow を全部読む。"""
    root = Path(__file__).resolve().parents[2]
    says = re.compile(r"git add[^`\n]*deliverables|deliverables[^\n]*(?:名指しして add|コミットに入れ)|コミットに入れ[^\n]*deliverables")
    seen, missing = 0, []
    for p in [*sorted((root / ".claude").rglob("*.md")), *sorted((root / ".github/workflows").glob("*.yml"))]:
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if says.search(line):
                seen += 1
                if "made-files" not in line:
                    missing.append(f"{p.relative_to(root)}:{n}")
    assert seen >= 8 and missing == [], (seen, missing)


# ---------------------------------------------------------------- 一覧に無い文書は、公開に残るどのページからのリンクでも見る（708）
def _tool_made(p: Path) -> Path:
    """道具が書いた印（tools/made_files.marked）を持つファイルを置く。css と js は印を持てない。"""
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.suffix == ".html":
        p.write_text("<style>:root{--bg:#fbfbf8;}</style><main>x</main></body></html>\n", encoding="utf-8")
    elif p.suffix == ".xlsx":
        with zipfile.ZipFile(p, "w") as z:
            z.writestr(zipfile.ZipInfo("docProps/core.xml", (1980, 1, 1, 0, 0, 0)),
                       "<c><dcterms:created>2028-01-01T00:00:00Z</dcterms:created><dcterms:modified>2028-01-01T00:00:00Z</dcterms:modified></c>")
    else:
        p.write_text("body{}\n", encoding="utf-8")
    assert made_files.marked(p) == (p.suffix in (".html", ".xlsx"))
    return p


# リンクを書くページの場所 → そのページから見た、公開の根への戻り方
PAGES = {"一覧.html": "", "共通/DOC-R02.html": "../", "共通/受注/DOC-R03.html": "../../"}
TARGETS = ["業務/DOC-D01_基本設計.xlsx", "業務/DOC-D02_基本設計.html", "assets/doc.css", "assets/doc.js"]


def _linked(tmp: Path, page: str, ref: str, target: str, made: bool = True) -> tuple[Path, list[str]]:
    main = _site(tmp, "deliverables", "承認済み")
    (main / page).parent.mkdir(parents=True, exist_ok=True)
    (main / page).write_text(f'<html><body><a {ref}>d</a></body></html>', encoding="utf-8")
    if made:
        _tool_made(main / target)
    else:
        (main / target).parent.mkdir(parents=True, exist_ok=True)
        (main / target).write_bytes(b"PK")
    return main, ["index.html", "DOC-R01.html", "DOC-R01.docx", page]


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("page", PAGES)
def test_BP_UT_12_入口でないページからリンクのある道具の文書が一覧に無ければ_公開を止める(tmp_path, capsys, page, target):
    for n, ref in enumerate((f'href="{PAGES[page]}{quote(target)}#a"', f'src="{PAGES[page]}{target}?v=1"')):
        main, listed = _linked(tmp_path / str(n), page, ref, target)
        _made(main, *listed)
        assert build(main, [], tmp_path / str(n) / "_site") == 1, ref
        assert target in capsys.readouterr().err
        _made(main, *listed, target)
        assert build(main, [], tmp_path / str(n) / "_site2") == 0, ref
        capsys.readouterr()


@pytest.mark.parametrize("target", ["資料/手順.xlsx", "資料/図.png", "資料/説明.pdf", "資料/メモ.html"])
def test_BP_UT_12_入口でないページからのリンクでも_人が置いた物では公開を止めない(tmp_path, capsys, target):
    main, listed = _linked(tmp_path, "共通/DOC-R02.html", f'href="../{target}"', target, made=False)
    _made(main, *listed)
    assert build(main, [], tmp_path / "_site") == 0
    assert not (tmp_path / "_site" / target).exists() and target in capsys.readouterr().out


def test_BP_UT_12_リンクの無い控えと_出さないページからのリンクでは公開を止めない(tmp_path):
    """道具の印を持つ控え（改名した写し）と、一覧に無くて外れるページの先は、今までどおり外すだけ。"""
    main = _site(tmp_path, "deliverables", "承認済み")
    _tool_made(main / "控え.xlsx")
    _tool_made(main / "古い.xlsx")
    (main / "古いページ.html").write_text('<a href="古い.xlsx">x</a>', encoding="utf-8")
    _made(main, "index.html", "DOC-R01.html", "DOC-R01.docx")
    assert build(main, [], tmp_path / "_site") == 0


def test_BP_UT_12_プレビューも_入口でないページからのリンクで外す(tmp_path, capsys):
    main = _site(tmp_path / "m", "deliverables", "承認済み")
    _made(main, "index.html", "DOC-R01.html", "DOC-R01.docx")
    pr, listed = _linked(tmp_path / "p", "共通/DOC-R02.html", f'href="../{TARGETS[0]}"', TARGETS[0])
    _made(pr, *listed)
    assert build(main, [("5", pr, "題")], tmp_path / "_site") == 0
    assert not (tmp_path / "_site/pr/5").exists()
    assert "No.5" in capsys.readouterr().out


def _broken(d: Path, kind: str) -> None:
    (d / "sub").mkdir(exist_ok=True)
    if kind == "行き先の無いリンク":
        (d / "sub/ref.xlsx").symlink_to(d / "nai.xlsx")
    elif kind == "自分を指すリンク":
        (d / "sub/ref.xlsx").symlink_to(d / "sub/ref.xlsx")
    elif kind == "親を指すリンク":
        (d / "sub/up").symlink_to(d, target_is_directory=True)
    else:                                   # 読めない一覧（社内向けの頁の一覧が、フォルダになっている・行き先が無い）
        (d / "_pages-internal.txt").symlink_to(d / "nai.txt")
        (d / "sub/ref.xlsx").symlink_to(d / "nai.xlsx")


@pytest.mark.parametrize("kind", ["行き先の無いリンク", "自分を指すリンク", "親を指すリンク", "壊れた一覧"])
def test_BP_UT_13_確認依頼_1_本の壊れたリンクで_公開の全部を止めない(tmp_path, capsys, kind):
    main = _site(tmp_path / "m", "deliverables", "承認済み")
    bad = _site(tmp_path / "a", "deliverables", "壊れた")
    good = _site(tmp_path / "b", "deliverables", "ほかの依頼")
    _broken(bad, kind)
    out = tmp_path / "_site"
    assert build(main, [("3", bad, "題"), ("4", good, "題")], out) == 0
    assert (out / "DOC-R01.docx").exists() and (out / "pr/4/DOC-R01.docx").exists() and not (out / "pr/3").exists()
    said = capsys.readouterr().out
    assert "No.3" in said and "No.4" not in said, said
    assert 'href="pr/3/' not in (out / "index.html").read_text(encoding="utf-8")


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() == 0, reason="書けないフォルダを作れる利用者でだけ確かめる")
@pytest.mark.parametrize("why", ["壊れたリンク", "記録に無いリンク先"])
def test_BP_UT_13_外した確認依頼のファイルが消せなくても_公開の木には入らない(tmp_path, capsys, why):
    main = _site(tmp_path / "m", "deliverables", "承認済み")
    if why == "壊れたリンク":
        bad = _site(tmp_path / "a", "deliverables", "壊れた")
        (bad / "sub").mkdir()
        (bad / "sub/ref.xlsx").symlink_to(bad / "nai.xlsx")
    else:
        bad, listed = _linked(tmp_path / "a", "共通/DOC-R02.html", f'href="../{TARGETS[0]}"', TARGETS[0])
        _made(bad, *listed)
    (bad / "ro").mkdir()
    (bad / "ro/社内.xlsx").write_bytes(b"PK")
    (bad / "ro").chmod(0o555)
    out = tmp_path / "_site"
    try:
        assert build(main, [("3", bad, "題")], out) == 0
        assert (out / "DOC-R01.docx").exists()
        assert not (out / "pr/3").exists() and not list(out.rglob("社内.xlsx")), list(out.rglob("*"))
        assert "No.3" in capsys.readouterr().out
    finally:
        for d in tmp_path.rglob("ro"):
            d.chmod(0o755)


def test_BP_UT_13_確認依頼の_UTF8_でない頁は_その依頼だけを外す(tmp_path, capsys):
    main = _site(tmp_path / "m", "deliverables", "承認済み")
    bad = _site(tmp_path / "a", "deliverables", "壊れた")
    good = _site(tmp_path / "b", "deliverables", "ほかの依頼")
    (bad / "古い文字.html").write_bytes(b"<html><body>\x93\xfa</body></html>")
    out = tmp_path / "_site"
    assert build(main, [("3", bad, "題"), ("4", good, "題")], out) == 0
    assert (out / "pr/4/DOC-R01.docx").exists() and not (out / "pr/3").exists()
    said = capsys.readouterr().out
    assert "No.3" in said and "No.4" not in said, said
    assert 'href="pr/3/' not in (out / "index.html").read_text(encoding="utf-8")


def test_BP_UT_13_確認依頼の_html_で終わる名前のフォルダで_公開を止めない(tmp_path, capsys):
    main = _site(tmp_path / "m", "deliverables", "承認済み")
    pr = _site(tmp_path / "a", "deliverables", "フォルダ")
    (pr / "x.html").mkdir()
    (pr / "x.html/中.txt").write_text("x", encoding="utf-8")
    out = tmp_path / "_site"
    assert build(main, [("3", pr, "題")], out) == 0
    assert "No.3" in (out / "pr/3/index.html").read_text(encoding="utf-8") and (out / "pr/3/x.html/中.txt").exists()
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".preview-")] == []   # 組み立ての作業の場所は残さない


def test_BP_UT_12_止める文に_人が置いた物の直し方も書く(tmp_path, capsys):
    main, listed = _linked(tmp_path, "共通/DOC-R02.html", 'href="../見た目.css"', "見た目.css", made=False)
    _made(main, *listed)
    assert build(main, [], tmp_path / "_site") == 1
    assert "人が置いた物なら、リンクを消す" in capsys.readouterr().err
