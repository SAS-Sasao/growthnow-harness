"""成果物の作り直し（tools/render.py）を何本で並べても、できる物・知らせ・誤りが 1 本のときと同じこと。"""
import ast
import os
import pathlib
import re
import subprocess
import symtable
import sys
import zipfile

if __name__ == "__main__":
    here = pathlib.Path(__file__).resolve()
    sys.path[:0] = [str(here.parents[2] / "tools"), str(here.parents[1]), str(here.parent)]

import book_pool as BP
import pytest
import relayout_case
import render
import render_forms
import test_cloud_figure
import test_render
import yaml
from openpyxl import load_workbook

DAY = "2026-12-23"
DECIDED = "items: [{id: DC-001, title: 発注元に見せる URL を決める, status: 決定, decided_at: 2027-04-01}]\n"
needs_fork = pytest.mark.skipif(not BP.sys.platform.startswith("linux"), reason="処理を枝分かれしない環境（Windows・macOS）では、いつも 1 本で回す")


def plain(tmp):
    """スライド・決定の記録・内部の問合せ・WBS を持つ案件。成果物定義書のスライドは枚が多いので作らない。"""
    root = test_render.make(tmp, {
        **test_render.FILES,
        "docs/01-requirements/shared/inquiries.yaml": test_render.FILES["docs/01-requirements/shared/inquiries.yaml"]
        .rstrip() + "\n          - {id: INQ-002, question: 単価の扱いは？, status: 下書き, answer_by: 内部}\n",
        "docs/00-project/plan.yaml": """
            meta: {title: 計画}
            phases: [{id: PH-1, name: 要件定義, start: 2027-04-01, end: 2027-05-31}]
            wbs:
              items:
                - {id: W-1, phase: 要件定義, area: 業務, work: 業務要件, task: 聞き取り, start: 2027-04-01, end: 2027-04-09}
        """,
        "docs/00-project/decisions.yaml": DECIDED,
        "docs/02-design/07-infra/infra-design.yaml": """
            environments: [{id: ENV-01, name: 開発, purpose: 本番（ENV-02）と同じ形, url: 発注元に見せる URL は DC-001}, {id: ENV-02, name: 本番, purpose: 業務で使う}]
        """,
    }, word=False)
    cat = root / "docs/documents.yaml"
    cat.write_text(cat.read_text(encoding="utf-8").replace("formats: [pptx]", "formats: [html]"), encoding="utf-8")
    return root


def body(p: pathlib.Path):
    """ファイルの中身。スライドは、入れ物の中の時刻が作った時刻になるので、中の部品で比べる。"""
    if p.suffix != ".pptx":
        return p.read_bytes()
    with zipfile.ZipFile(p) as z:
        return [(n, z.read(n)) for n in z.namelist()]


def tree(out: pathlib.Path) -> dict:
    return {p.relative_to(out).as_posix(): body(p) for p in sorted(out.rglob("*")) if p.is_file()}


def told(res: dict, out: pathlib.Path) -> str:
    """render の答え（作った物の一覧・知らせ・誤り・図とリンクの数など）。作った場所の違いだけを除く。"""
    said = repr({k: sorted(v) if isinstance(v, set) else v for k, v in res.items() if k not in ("catalog", "jobs", "jobs_began")}).replace(str(out), "")
    return re.sub(r" at 0x[0-9a-f]+", "", said)   # 答えに入っている関数の、メモリーの中の番地


@needs_fork
def test_並べて作っても_できる物と知らせは_1_本のときと同じ(tmp_path, monkeypatch):
    root = plain(tmp_path)
    monkeypatch.setattr(BP, "alone", lambda: True)
    asked, run, here = [], BP.run, []

    def watched(work, items, jobs, **k):
        """本数と、枝分かれせずにこの処理で作った冊を残す（並べたのに答えを渡せないと、黙ってこの処理でやり直す）。"""
        asked.append((jobs, len(items)))
        return run(lambda x: here.append((jobs, x[0]["id"])) or work(x), items, jobs, **k)
    monkeypatch.setattr(BP, "run", watched)
    monkeypatch.setenv(BP.ENV, "1")
    one = render.render(root, tmp_path / "one", today=DAY)
    monkeypatch.setenv(BP.ENV, "3")
    three = render.render(root, tmp_path / "three", today=DAY)
    assert [j for j, _ in asked] == [1, 3] and asked[0][1] == asked[1][1] > 3
    assert [x for x in here if x[0] == 3] == [] and not [e for e in one["errors"] if "作れなかった" in e]
    assert [d for d, r in one["slide_results"].items() if r["slides"]] and [p for p in (tmp_path / "one").rglob("_*内部問合せ一覧.xlsx")]
    a, b = tree(tmp_path / "one"), tree(tmp_path / "three")
    assert list(a) == list(b) and [k for k in a if a[k] != b[k]] == []
    assert (one["jobs"], three["jobs"]) == (1, 3)
    assert told(one, tmp_path / "one") == told(three, tmp_path / "three")
    assert render_forms.REVISIONS is None and render_forms.BYLINE == []


@needs_fork
@pytest.mark.parametrize("jobs", ["1", "3"])
def test_図の無い冊だけを作っても_ID_を名前に直す(tmp_path, monkeypatch, jobs):
    """ID の名前の表を、前に作った冊が用意した物に頼っていると、並べたときや 1 冊だけのときに ID がそのまま出る。"""
    root = plain(tmp_path)
    cat = root / "docs/documents.yaml"
    cat.write_text(re.sub(r"formats: \[html, (docx|pptx)", "formats: [html", cat.read_text(encoding="utf-8")), encoding="utf-8")
    monkeypatch.setattr(BP, "alone", lambda: True)
    monkeypatch.setenv(BP.ENV, jobs)
    monkeypatch.setattr(render.diagrams, "_PP", render.people.People())   # 図をまだ 1 枚も作っていない状態から始める
    render.diagrams._RCACHE.clear()
    run = BP.run
    monkeypatch.setattr(BP, "run", lambda work, items, jobs, **k: run(work, sorted(items, key=lambda x: x[0]["id"] != "DOC-I11"), jobs, **k))
    render.render(root, tmp_path / "out", today=DAY)
    book = load_workbook(test_render.one(tmp_path / "out", "DOC-I11", "xlsx"))
    text = [str(c.value) for ws in book for row in ws.iter_rows() for c in row if c.value]
    assert any("決定の記録のとおり" in t for t in text) and not [t for t in text if "DC-001" in t or "ENV-02）" in t], [t for t in text if "と同じ" in t or "URL は" in t]


WAYS = {"続けて": "全部を目録の順に、1 つの処理で続けて作る", "逆": "同じことを、順を逆にして", "1冊ずつ": "どの冊も、ほかの冊を作っていない処理で作る"}


# 図の折り返しが要る長い名前（短い名前だけだと、冊の間で折り方の覚えを取り違えても、中身が変わらない）
LONG = {"name: 受注}": "name: 医療機関からの注文の受け付けと在庫の引き当てと出荷指示の業務}",
        "name: 請求}": "name: 取引先ごとの締め日に合わせた請求書の作成と入金の消込の業務}",
        "name: 受注, label: 受注,": "name: 受注の受け付けと在庫の引き当てを受け持つ販売管理のまとまり, label: 受注の受け付けと在庫の引き当て,",
        "name: 受注登録,": "name: 医療機関ごとの納品先と単価を確かめながら行う受注内容の登録,",
        "name: 請求書発行,": "name: 締め日ごとの請求書の一括作成と電子送付の状況の確認,",
        "role: 営業事務, label: 営業事務": "role: 営業事務, label: 受注と請求の内容を確かめる営業事務の担当者"}


def whole(tmp):
    """文書の種類が多い案件（サブシステムごとに分ける文書を含む）に、ID で互いを指す環境・ネットワーク・決定と、
    クラウドの構成図と、折り返しの要る長い名前を足したもの。"""
    srcs = dict(relayout_case.SOURCES)
    for short, long_ in LONG.items():
        assert any(short in v for v in srcs.values()), short
        srcs = {k: v.replace(short, long_) for k, v in srcs.items()}
    policy = {**test_cloud_figure.POLICY, "cloud": {**test_cloud_figure.POLICY["cloud"], "env": "ENV-02"}}
    return relayout_case.make(tmp, {**srcs, "docs/00-project/decisions.yaml": DECIDED,
                                    "docs/01-requirements/04-plan/infra-policy.yaml": yaml.safe_dump(policy, allow_unicode=True, sort_keys=False),
                                    "docs/02-design/07-infra/infra-design.yaml": """
        environments:
          - {id: ENV-01, name: 開発, purpose: 本番（ENV-02）と同じ形, url: 発注元に見せる URL は DC-001}
          - {id: ENV-02, name: 本番, purpose: 業務で使う}
        network:
          - {id: NW-01, env: ENV-02, name: 公開のサブネット, cidr: 10.0.0.0/24, routing: 本番の入口}
          - {id: NW-02, env: ENV-01, name: 公開のサブネット, cidr: 10.1.0.0/24, routing: 本番（NW-01）と同じ形}
    """})


def run_way(way: str, root: pathlib.Path, out: pathlib.Path) -> None:
    """way のとおりに作る。別の処理で呼ぶ（前に作った物が何も残っていない所から始める）。"""
    run = BP.run
    BP.alone = lambda: True
    os.environ[BP.ENV] = "2" if way == "1冊ずつ" else "1"
    if way == "逆":
        BP.run = lambda work, items, jobs, **k: run(work, list(items)[::-1], jobs, **k)[::-1]
    res = render.render(root, out, today=DAY, slides="plan")   # スライドは上の plain で見る
    out.with_suffix(".txt").write_text(told(res, out), encoding="utf-8")


@needs_fork
def test_冊を_1_つだけ作っても_続けて作っても_順を逆にしても_中身は同じ(tmp_path):
    """冊の間で覚えた値を頼りにする冊があると、並べ方で中身が変わる（環境一覧に ID がそのまま出たことがある）。"""
    root = whole(tmp_path)
    here = pathlib.Path(__file__)
    going = {w: subprocess.Popen([sys.executable, str(here), w, str(root), str(tmp_path / w)], stderr=subprocess.PIPE, text=True) for w in WAYS}
    try:
        for w, p in going.items():
            err = p.communicate(timeout=600)[1]
            assert p.returncode == 0 and "やり直す" not in err, (w, err[-2000:])
    finally:
        for p in going.values():   # 1 つが赤でも、ほかの処理を残さない
            p.kill()
            p.wait()
    want = tree(tmp_path / "続けて")
    assert len({pathlib.PurePosixPath(k).name[:7] for k in want}) > 25 and any("環境一覧" in k for k in want)
    assert any("fig-cloud" in v.decode("utf-8") for k, v in want.items() if k.endswith(".html")), "クラウドの構成図を描いていない"
    for w in ("逆", "1冊ずつ"):
        got = tree(tmp_path / w)
        assert list(got) == list(want) and [k for k in want if got[k] != want[k]] == [], w
        assert (tmp_path / f"{w}.txt").read_text(encoding="utf-8") == (tmp_path / "続けて.txt").read_text(encoding="utf-8"), w


@needs_fork
def test_スライドのメモリー不足は_壊れた物を残さず_1_本でやり直す(tmp_path, monkeypatch, capfd):
    root, me = plain(tmp_path), os.getpid()
    monkeypatch.setattr(BP, "alone", lambda: True)
    lib = render.slides_lib()
    build = lib.build

    def short(*a, **k):
        if os.getpid() != me:
            raise MemoryError("足りない")
        return build(*a, **k)
    monkeypatch.setattr(lib, "build", short)
    monkeypatch.setenv(BP.ENV, "3")
    res = render.render(root, tmp_path / "out", today=DAY)
    err = capfd.readouterr().err
    assert not [e for e in res["errors"] if "作れなかった" in e] and [d for d, r in res["slide_results"].items() if r["slides"]]
    # どのスライドの冊が先に落ちるかは、冊を作る速さで変わる。ID は決めない
    assert re.search(r"1 本でやり直す（DOC-[A-Z]\d+ が途中で落ちた: MemoryError", err), err
    assert (res["jobs"], res["jobs_began"]) == (1, 3)


@pytest.mark.parametrize("jobs, began, want, no", [(3, 3, "作った本数: 3 本", "やり直した"), (1, 1, "作った本数: 1 本", "やり直した"),
                                                   (1, 3, "作った本数: 1 本（3 本で始め、途中から 1 本でやり直した", "作った本数: 3 本")])
def test_画面には_実際に作った本数を出す(jobs, began, want, no):
    line = render.jobs_line({"jobs": jobs, "jobs_began": began})
    assert want in line and no not in line


@needs_fork
def test_本物の_PowerPoint_で測るときは_並べない(tmp_path, monkeypatch):
    """PowerPoint は 1 つの起動を分け合うので、並べると、ほかの冊が測っている物を閉じる。"""
    root = test_render.make(tmp_path, test_render.FILES)
    monkeypatch.setattr(BP, "alone", lambda: True)
    monkeypatch.setenv(BP.ENV, "3")
    for fit, want in (("auto", 1), ("off", 3)):   # slides="plan" なので、PowerPoint は起動しない
        assert render.render(root, tmp_path / fit, today=DAY, slides="plan", office_fit=fit)["jobs"] == want


def test_どの冊も_前の冊が残した番号と名前を引き継がずに始まる(tmp_path, monkeypatch):
    root = test_render.make(tmp_path, test_render.FILES)
    run, seen = BP.run, []

    def dirty(work, items, jobs, **k):
        def one(x):
            render.NAMES["前の冊の ID"] = "前の冊の名前"
            render.LINKS.start("前の冊の頁")
            render.LINKS.anchored.add("FN-001")
            got = work(x)
            seen.append((x[0]["id"], "前の冊の ID" in render.NAMES, render.LINKS.page))
            return got
        return run(one, items, jobs, **k)
    monkeypatch.setattr(BP, "run", dirty)
    render.render(root, tmp_path / "out", today=DAY, slides="plan")
    assert len(seen) > 3 and [x for x in seen if x[1] or x[2] == "前の冊の頁"] == []


def test_使い回す字と塗りは_成果物を作った後も_作り直した物と同じ(tmp_path):
    """1 か所で書き換えると、同じ物を使うほかのセルと、次に作る文書まで変わる。"""
    import doc_style as ST
    import wbs_sheet
    root = whole(tmp_path)
    render.render(root, tmp_path / "out", today=DAY, slides="plan")
    assert repr(ST.excel_fonts()) == repr(ST.excel_fonts.__wrapped__()) and repr(ST.excel_grid()) == repr(ST.excel_grid.__wrapped__())
    for key in (*wbs_sheet.LEVEL_WHITE, "off", "today", "warn", "late", "over", "chip_late"):
        assert repr(wbs_sheet._fill(key)) == repr(wbs_sheet._fill.__wrapped__(key)), key


TOOLS = pathlib.Path(render.__file__).parent


def reached() -> list[str]:
    """tools/render.py から読み込みでたどれる道具（関数の中の import を含む）。名前を並べて持つと、後から足した道具が漏れる。"""
    have = {p.stem: p for p in TOOLS.glob("*.py")}
    seen, todo = set(), ["render"]
    while todo:
        n = todo.pop()
        if n in seen:
            continue
        seen.add(n)
        for x in ast.walk(ast.parse(have[n].read_text(encoding="utf-8"))):
            names = [a.name for a in x.names] if isinstance(x, ast.Import) else [x.module or ""] if isinstance(x, ast.ImportFrom) else []
            todo += [m for m in (m.split(".")[0] for m in names) if m in have]
    return sorted(f"{n}.py" for n in seen)


# 広く受け止めてよい所（ファイル → その文の始まり）。作る物の中身に関わらないか、render が通らないか、失敗が作り直しの側に倒れる
SWALLOW = {
    "book_pool.py": ["_follow(parent)"],   # 冊の中の失敗は全部受けて、親へ渡す
    "deliverable_paths.py": ["cat = yaml.safe_load(", "catalog = load_catalog("],   # 置き場所の一覧（親の処理）
    "design_trace.py": ["import data_std"],   # 設計の点検（tools/spec_check.py）だけが通る
    "doc_import.py": ["if path.suffix == '.pptx':", "import render_slides"],   # 取り込みの命令だけが通る
    "evidence_capture.py": ["yield (rid or '')", "self._take("],   # 止まった印を記録に残して投げ直す（手順の例外が先にあれば、そちらが上がる）。素通しにすると、止まった手順が済みの記録になる
    "import_base.py": ["if path.suffix == '.html':"],   # 記録が読めなければ、スライドを作り直す側になる
    "intake.py": ["import render", "return names.prose("],   # 取り込みの案を出す命令だけが通る
    "kickoff.py": ["got = gh_rest.api("],   # リポジトリの公開の範囲を gh に聞く
    "office_export.py": ["r = _run("],   # 本物の Office で測るとき（1 本で回す）
    "render.py": ["m_ = OB_.model(", "here = posixpath.dirname(name)"],   # 親の処理だけが通る
    "render_forms.py": ["if form.get('kind') == 'docx':"],   # 様式の点検
    "render_slides.py": ["ast = shp.auto_shape_type"],
    "review_sheet.py": ["wb = load_workbook(path, read_only=True"],   # 台帳を読む（render では親の処理。読めない雛形は前のまま残る）
    "spec_check.py": ["import openpyxl", "cat = render_forms.load_catalog(", "doc = Parser()"],   # 点検の命令
    "wbs_phases.py": ["levels = WP.scenario_levels(", "kk = scenario_kind(root)", "for rel in changed:", "for rel, data in orig.items():"],   # 計画の命令
}


def test_調べる道具は_成果物を作る道具から読み込みでたどる():
    got = reached()
    assert {"cloud_figure.py", "design_books.py", "diagrams.py", "func_design.py", "line_breaks.py", "org_layout.py", "origins.py",
            "render.py", "render_forms.py", "render_slides.py", "state_fig.py", "system_flow.py"} <= set(got)
    assert set(SWALLOW) <= set(got)


@pytest.mark.parametrize("tool", reached())
def test_図とスライドを作る所は_メモリー不足を受け止めて先へ進まない(tool):
    """広い except が受け止めると、図や画像の欠けた成果物ができ、1 本でのやり直しにもならない。"""
    left, used = [], set()
    for n in ast.walk(ast.parse((TOOLS / tool).read_text(encoding="utf-8"))):
        for k, h in enumerate(getattr(n, "handlers", [])):
            wide = h.type is None or {"Exception", "BaseException"} & {x.id for x in ast.walk(h.type) if isinstance(x, ast.Name)}
            passed = any(isinstance(b.type, ast.Name) and b.type.id == "MemoryError" and isinstance(b.body[0], ast.Raise) for b in n.handlers[:k])
            if wide and not passed:
                first = ast.unparse(n.body[0])
                ok = [s for s in SWALLOW.get(tool, ()) if first.startswith(s)]
                used.update(ok)
                if not ok:
                    left.append((h.lineno, first[:60]))
    assert left == []
    assert used == set(SWALLOW.get(tool, ())), "当たる所の無い行が SWALLOW に残っている"


def test_冊を作る関数は_外の一覧に足さない():
    """別の処理で回るので、render の一覧に足した物は黙って消える（1 本のときは残るので、中身を比べても、足す所を通る原本が要る）。
    main の取り込みで、繰り返しの中に足す行が増えても、ここで止まる。渡した先の関数が書き足す形は、上の中身を比べる試験が見る。"""
    src = (TOOLS / "render.py").read_text(encoding="utf-8")
    fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "render")
    book = next(n for n in fn.body if isinstance(n, ast.FunctionDef) and n.name == "book")
    scope = next(c for c in symtable.symtable(src, "render.py", "exec").get_children() if c.get_name() == "render")
    outer = set(next(c for c in scope.get_children() if c.get_name() == "book").get_frees())
    assert {"srcs", "no_meta", "views"} <= outer
    grow = {"append", "extend", "update", "add", "setdefault", "pop", "clear", "remove", "insert", "discard", "sort", "reverse", "popitem"}

    def base(e):
        while isinstance(e, (ast.Attribute, ast.Subscript)):
            e = e.value
        return e.id if isinstance(e, ast.Name) else None
    wrote = []
    for n in ast.walk(book):
        if isinstance(n, (ast.Global, ast.Nonlocal)):
            wrote.append((n.lineno, n.names))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in grow and base(n.func.value) in outer:
            wrote.append((n.lineno, ast.unparse(n)[:60]))
        elif isinstance(n, (ast.Assign, ast.AugAssign, ast.Delete)):
            for t in getattr(n, "targets", None) or [n.target]:
                if base(t) in outer:
                    wrote.append((n.lineno, ast.unparse(n)[:60]))
    assert wrote == []


def test_名前の表が変わったら_前の表で測った折り方を使い回さない():
    """幅を ID の呼び名に直して測る折り方は、呼び名の表が冊ごとに違うと、前の冊の折り方が残る。"""
    import diagrams as dg
    import line_breaks as LB
    text = "BR-001 を受注の担当が確かめて BR-001 の在庫を引き当てる"

    def table(name):
        return {"items": {"items": [{"id": "BR-001", "name": name}]}}

    def fold():
        return LB.wrap(text, 100, lambda t: dg.text_w(t, 12), "overview:test:12")
    long_ = "受注内容の確認を受け持つ担当者"
    LB.forget()
    dg.set_people(table(long_))
    want = fold()
    LB.forget()
    dg.set_people(table("係"))
    assert fold() != want
    dg.set_people(table(long_))
    assert fold() == want


@needs_fork
def test_冊の中の失敗は_並べて作っても同じ例外で止まる(tmp_path, monkeypatch):
    root = plain(tmp_path)
    monkeypatch.setattr(BP, "alone", lambda: True)

    def broken(*a, **k):
        raise RuntimeError("様式が壊れている")
    monkeypatch.setattr(render, "document_html", broken)
    for jobs in ("1", "3"):
        monkeypatch.setenv(BP.ENV, jobs)
        with pytest.raises(RuntimeError, match="様式が壊れている"):
            render.render(root, tmp_path / jobs, today=DAY)


if __name__ == "__main__":
    run_way(sys.argv[1], *map(pathlib.Path, sys.argv[2:4]))


@pytest.mark.parametrize("turn", [1, 2])
def test_前の試験が残した改版履歴の行と作成者の行を_次の試験へ持ち越さない(turn):
    """どちらも道具の全体で 1 つの値。残ると、同じ処理で後に回る別の本（成績書など）の目次に改版履歴が出て、試験の順で結果が変わる。"""
    assert render_forms.REVISIONS is None and render_forms.BYLINE == []
    render_forms.REVISIONS, render_forms.BYLINE = [["v1", "2026-12-01", "初版", "発注元の PM"]], [("作成者", "山田")]
