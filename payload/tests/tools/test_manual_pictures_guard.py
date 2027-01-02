"""操作マニュアルの画面の写しで、誤った印を出さない・写しを黙って失わない・既にある案件を止めないための試験。

印は、撮った時に控えた部品の名前と種類が、手順の文の「」の名前と操作に合う時だけ付ける。撮った後に手順の文が変われば付けない。
合わない時は、印の無い写しにして知らせる（誤った印より、印の無い方がよい）。
文書に使う写しと印の控えは原本の置き場（docs/03-operations/manual-shots/）に置き、撮った記録（out/。Git に入らない）が無くても作れる。
"""
import json
import pathlib
import random
import re
import shutil
import subprocess
import sys
import zipfile

import pytest

import test_manual_pictures as T

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import check_levels as CL  # noqa: E402
import evidence_capture as EC  # noqa: E402
import manual_shots as MS  # noqa: E402
import ops_docs as OP  # noqa: E402

clock = T.clock
Part, project, put, detail, records, found = T.Part, T.project, T.put, T.detail, T.records, T.found

PARTS = {"氏名": ((100, 100, 300, 40), "type"), "探す": ((450, 100, 80, 40), "press"),
         "削除": ((900, 700, 120, 40), "press"), "登録": ((1050, 700, 120, 40), "press")}
VERB = {"type": "に値を入れます", "press": "を押します"}


def part(name: str) -> Part:
    box, kind = PARTS[name]
    return Part(box, name, kind)


def part_at(box) -> str:
    return next(k for k, (b, _) in PARTS.items() if list(b) == list(box))


def step(name: str, ref: str = "", mark: str = "", **kw) -> dict:
    return {"do": f"「{name}」{VERB[PARTS[name][1]]}", "expect": "—", "screen": "SC-06",
            **({"shot": ref} if ref else {}), **({"mark": mark} if mark else {}), **kw}


def write(root: pathlib.Path, steps: list, **more) -> list:
    data = {"items": [{"id": "UM-01", "name": "医療機関を登録する", "who": ["営業事務"], "screens": ["SC-06"], "steps": steps}], **more}
    put(root, T.MANUAL, data)
    return data["items"]


def recorder(root: pathlib.Path, run: str = "1", minute: int = 0) -> EC.Recorder:
    return EC.Recorder(root, root / "out/manual-shots" / run, {**T.RUN, "started": f"2028-02-16T10:{minute:02d}:00+09:00"}, runner=lambda a: "")


def take(root: pathlib.Path, marks: list, run: str = "1", minute: int = 0, page=None) -> None:
    """説明書向けの撮影。marks[k] が手順 k+1 で印を付ける部品（名前つきの dict か、部品 1 つ）。"""
    rec = recorder(root, run, minute)
    for n, mark in enumerate(marks, 1):
        with rec.step("UM-01", "P1", n, page=page or T.Page(), log=False, screen="SC-06", mark=mark):
            pass


def R(n: int) -> str:
    return f"UM-01_P01_S{n:02d}"


def marks_by_step(root: pathlib.Path, items: list) -> tuple[dict, list]:
    pictures, got = MS.resolve(root, items)
    return {n: v["marks"] for (_, n), v in pictures.items()}, got


def codes(root: pathlib.Path) -> list[str]:
    return [c for _, c, _ in found(root)]


# ---------------------------------------------------------------- 印の部品 = 文の部品。そうでなければ付けない
def _renumber(steps: list) -> list:
    return [{**s, "shot": R(n)} if s.get("shot") else s for n, s in enumerate(steps, 1)]


def _swap_text(steps: list) -> list:
    out = [dict(s) for s in steps]
    out[1]["do"], out[2]["do"] = out[2]["do"], out[1]["do"]
    return out


def _rewrite(steps: list) -> list:
    out = [dict(s) for s in steps]
    out[1]["do"] = "取り消すときは「探す」を押しません"
    return out


CHANGES = {
    "直していない": lambda s, each: s,
    "写しの無い手順を足す": lambda s, each: s[:2] + [{"do": "画面の内容を見ます", "expect": "—", "screen": "SC-06"}] + s[2:],
    "足して写しの番号を振り直す": lambda s, each: _renumber(s[:1] + [step("削除", R(0), "" if each else "削除")] + s[1:]),
    "消す": lambda s, each: s[:1] + s[2:],
    "消して写しの番号を振り直す": lambda s, each: _renumber(s[:1] + s[2:]),
    "行ごと並べ替える": lambda s, each: s[::-1],
    "文だけ入れ替える": lambda s, each: _swap_text(s),
    "文だけ書き換える": lambda s, each: _rewrite(s),
}


@pytest.mark.parametrize("written_before", [True, False], ids=["原本を書いてから撮る", "撮ってから原本を書く"])
@pytest.mark.parametrize("each", [False, True], ids=["1枚に名前つきの印", "手順ごとに1枚"])
@pytest.mark.parametrize("change", CHANGES)
def test_原本をどう直しても_付く印は文の部品の印だけ(tmp_path, change, each, written_before):
    root, names = project(tmp_path), list(PARTS)
    base = [step(k, R(n) if each else R(1), "" if each else k) for n, k in enumerate(names, 1)]
    if written_before:
        write(root, base)
    take(root, [part(k) for k in names] if each else [{k: part(k) for k in names}])
    write(root, base)
    T.keep(root)
    items = write(root, CHANGES[change](base, each))
    T.keep(root)
    got, findings = marks_by_step(root, items)
    for n, s in enumerate(items[0]["steps"], 1):
        for box in got.get(n, []):
            assert f"「{part_at(box)}」" in s["do"], f"{change}: 手順 {n}「{s['do']}」に {part_at(box)} の印"
        if s.get("shot") and not got.get(n):
            assert [m for _, _, _, m in findings if f"手順 {n} " in m or f"手順 {n}・" in m or m.endswith(f"手順 {n}")], f"{change}: 手順 {n} の印が無いのに知らせが無い"
    if change in ("直していない", "写しの無い手順を足す", "行ごと並べ替える"):
        assert [got.get(n) for n, s in enumerate(items[0]["steps"], 1) if s.get("shot")] == \
            [[list(PARTS[re.search("「(.+?)」", s["do"])[1]][0])] for s in items[0]["steps"] if s.get("shot")]


def test_撮る側だけ手順を足して撮り直しても_原本の古い番号に別の印を付けない(tmp_path):
    root = project(tmp_path)
    base = [step("氏名", R(1)), step("登録", R(2))]
    write(root, base)
    take(root, [part("氏名"), part("登録")])
    T.keep(root)
    take(root, [part("氏名"), part("探す"), part("登録")], run="2", minute=1)
    T.keep(root)
    got, findings = marks_by_step(root, write(root, base))
    assert got[1] == [list(PARTS["氏名"][0])] and got[2] == []
    assert [c for _, c, _, m in findings if "手順 2" in m] == ["OM14"]


def test_撮った時に部品の名前と種類を控え_原本が指していれば手順の文の指紋も控える(tmp_path):
    root = project(tmp_path)
    write(root, [step("登録", R(1), "登録"), step("氏名", R(1), "氏名")])
    take(root, [{"登録": part("登録"), "氏名": part("氏名")}])
    marks = records(root / "out/manual-shots/1")[-1]["guide"]["marks"]
    assert [(m["mark"], m["part"], m["kind"]) for m in marks] == [("登録", "登録", "press"), ("氏名", "氏名", "type")]
    assert [m["texts"] for m in marks] == [[EC.step_sha("「登録」を押します")], [EC.step_sha("「氏名」に値を入れます")]]


def _one(root: pathlib.Path, p: Part, do: str, written_before: bool = True, mark: str = "") -> tuple[list, list[str]]:
    """部品 1 つ・手順 1 つ。返すのは (付いた印, 知らせの番号)。"""
    one = [{"do": do, "expect": "—", "screen": "SC-06", "shot": R(1), **({"mark": mark} if mark else {})}]
    if written_before:
        write(root, one)
    take(root, [{mark: p} if mark else p])
    items = write(root, one)
    T.keep(root)
    got, findings = marks_by_step(root, items)
    return got[1], [c for _, c, _, _ in findings]


@pytest.mark.parametrize("name, kind, do", [
    ("ログインID", "type", "「ログイン ID」の欄に、ご自分のログイン ID を入れます"),
    ("利用者を変更 F9", "press", "「利用者を変更」（F9 キー）を押します"),
    ("氏名 *", "type", "「氏名」を直します"),
    ("氏名（必須）", "type", "「氏名」を直します"),
    ("在籍状態", "choose", "「在籍状態」を選びます"),
    ("在籍状態", "choose", "「在籍状態」を直します"),
    ("受け付ける", "check", "「受け付ける」にチェックを入れます"),
    ("利用者・権限管理", "press", "メニューで「利用者・権限管理」を押します"),
])
def test_名前と操作が合えば印を付ける(tmp_path, name, kind, do):
    assert _one(project(tmp_path), Part((10, 10, 80, 30), name, kind), do) == ([[10, 10, 80, 30]], [])


@pytest.mark.parametrize("name, kind, do", [
    ("登録", "press", "「削除」を押します"),                      # 名前が違う
    ("登録", "press", "登録を押します"),                          # 「」が無い
    ("在籍状態", "choose", "「在籍状態」を「退職」にします"),     # 「」の数が違う
    ("氏名", "type", "「氏名」を押します"),                       # 操作が違う
    ("登録", "press", "「登録」の欄に値を入れます"),
    ("在籍状態", "choose", "「在籍状態」にチェックを入れます"),
    ("", "row", "「登録」を押します"),                            # 名前の無い部品に、名前を書いた文
])
def test_名前か操作か数が合わなければ印を付けずに知らせる(tmp_path, name, kind, do):
    assert _one(project(tmp_path), Part((10, 10, 80, 30), name, kind), do) == ([], ["OM14"])


def test_名前の無い部品は_呼び名の印と撮った時の手順の文がそろう時だけ付ける(tmp_path):
    row, do = Part((10, 10, 600, 30), "", "row"), "一覧で、変える利用者の行を押します"
    assert _one(project(tmp_path / "a"), row, do, mark="行") == ([[10, 10, 600, 30]], [])
    assert _one(project(tmp_path / "b"), row, do, written_before=False, mark="行") == ([], ["OM14"])
    assert _one(project(tmp_path / "c"), row, do) == ([], ["OM14"]), "番号だけの印の名前（1）は認めない"
    root = project(tmp_path / "d")
    _one(root, row, do, mark="行")
    items = write(root, [{"do": "一覧で、消す利用者の行を押します", "expect": "—", "screen": "SC-06", "shot": R(1), "mark": "行"}])
    got, findings = marks_by_step(root, items)
    assert got[1] == [] and [c for _, c, _, _ in findings] == ["OM14"] and "撮った後に" in findings[0][3]


def test_部品の名前を控えていない記録は_印を付けずに撮り直しを知らせる(tmp_path):
    assert _one(project(tmp_path), T.Loc((10, 10, 80, 30)), "「登録」を押します") == ([], ["OM14"])


def test_隠れている部品は_撮影を止めず_印を付けずに知らせる(tmp_path):
    root = project(tmp_path)
    assert _one(root, Part((10, 10, 80, 30), "登録", "press", hidden=True), "「登録」を押します") == ([], ["OM14"])
    assert "隠れ" in found(root)[0][2]


@pytest.mark.parametrize("box", [None, "x", [1, 2, 3], [1, 2, 3, "4"], [5000, 5000, 10, 10], [-500, -500, 10, 10]])
def test_印の場所の記録が壊れていても_文書は作れて_印を付けずに知らせる(tmp_path, box):
    root = project(tmp_path)
    _one(root, part("登録"), "「登録」を押します")
    p = root / MS.INDEX
    data = json.loads(p.read_text(encoding="utf-8"))
    data["shots"][R(1)]["marks"][0]["box"] = box
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    got, findings = marks_by_step(root, MS._items(root))
    assert got[1] == [] and [c for _, c, _, _ in findings] == ["OM14"]


# ---------------------------------------------------------------- 原本の置き場
def _two(root: pathlib.Path) -> list:
    base = [step("氏名", R(1)), step("登録", R(2))]
    write(root, base)
    take(root, [part("氏名"), part("登録"), part("削除")])
    T.keep(root)
    return base


def kept(root: pathlib.Path) -> list[str]:
    return sorted(p.name for p in (root / MS.STORE).iterdir())


def test_置き場には文書が指す写しだけを写し_指さなくなった写しは外す(tmp_path):
    root = project(tmp_path)
    base = _two(root)
    assert kept(root) == [f"{R(1)}.png", f"{R(2)}.png", "index.json"]
    write(root, base[:1])
    lines = T.keep(root)
    assert kept(root) == [f"{R(1)}.png", "index.json"] and [x for x in lines if "合計" in x and "KB" in x]


def test_撮った記録が無い場所でも_置き場の写しから同じ印が付き_何も知らせない(tmp_path):
    root = project(tmp_path)
    items = write(root, _two(root))
    before = marks_by_step(root, items)
    shutil.move(root / "out", tmp_path / "away")
    assert marks_by_step(root, items) == before and before[1] == [] and before[0] == {1: [list(PARTS["氏名"][0])], 2: [list(PARTS["登録"][0])]}


def test_元の写しが無い時は_前の控えを残して知らせる(tmp_path):
    root = project(tmp_path)
    _two(root)
    was = (root / MS.STORE / f"{R(1)}.png").read_bytes()
    shutil.move(root / "out", tmp_path / "away")
    lines = T.keep(root)
    assert (root / MS.STORE / f"{R(1)}.png").read_bytes() == was and [x for x in lines if R(1) in x and "残した" in x]
    assert codes(root) == []


def test_置き場の写しが写した後に変われば_載せずに知らせる(tmp_path):
    root = project(tmp_path)
    items = write(root, _two(root))
    T.png(root / MS.STORE / f"{R(1)}.png", (9, 9, 9))
    got, findings = marks_by_step(root, items)
    assert 1 not in got and [c for _, c, _, _ in findings] == ["OM10"]


class NoisyPage(T.Page):
    def screenshot(self, path: str, **kw) -> None:
        from PIL import Image
        rnd = random.Random(1)
        pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
        Image.frombytes("RGB", (1280, 800), bytes(rnd.randrange(236, 244) for _ in range(1280 * 800 * 3))).save(path)


def test_大きい写しは色の数を減らして置き_大きさは変えない(tmp_path):
    from PIL import Image
    root = project(tmp_path)
    write(root, [step("登録", R(1))])
    take(root, [part("登録")], page=NoisyPage())
    T.keep(root)
    src, dst = root / "out/manual-shots/1" / f"{R(1)}_before.png", root / MS.STORE / f"{R(1)}.png"
    assert src.stat().st_size > MS.SIZE_AIM and dst.stat().st_size < src.stat().st_size / 2
    with Image.open(dst) as im:
        assert im.size == (1280, 800)
    assert codes(root) == []


def test_置き場へ写す命令は_1つで打てる(tmp_path):
    root = project(tmp_path)
    write(root, [step("登録", R(1))])
    take(root, [part("登録")])
    got = subprocess.run([sys.executable, str(ROOT / "tools/manual_shots.py"), "keep", "--root", str(root)], capture_output=True, text=True)
    assert got.returncode == 0 and "合計" in got.stdout and (root / MS.STORE / f"{R(1)}.png").is_file(), got.stdout + got.stderr


# ---------------------------------------------------------------- 文書を作る
def _build(root: pathlib.Path):
    rs = pytest.importorskip("render_slides")
    out = root / "deliverables/o03.pptx"
    return rs, out, rs.build(root, out, ROOT / "templates/slides/o03.yaml")


def _pictures(path: pathlib.Path) -> int:
    from pptx import Presentation
    return sum(sh.name == "画面の写し" for s in Presentation(str(path)).slides for sh in s.shapes)


def _stale(rs, root, out) -> list:
    return [w for w in rs.stale_reasons(root, out, ROOT / "templates/slides/o03.yaml") if "写し" in w]


def test_撮った記録が無い場所で作り直しても_写しは残り_大きさの合計を1行で出す(tmp_path):
    root = project(tmp_path)
    base = _two(root)
    rs, out, res = _build(root)
    assert _pictures(out) == 2
    assert len([w for w in res["warnings"] if w["kind"] == "画面の写しの大きさ" and "2 枚" in w["text"] and "KB" in w["text"]]) == 1
    shutil.move(root / "out", tmp_path / "away")
    assert _stale(rs, root, out) == []
    write(root, base, faq=[{"question": "取り消したい", "answer": "取り消せます"}])
    _build(root)
    assert _pictures(out) == 2 and _stale(rs, root, out) == []


def test_作った文書のどこにも_写しの番号を残さない(tmp_path):
    root = project(tmp_path)
    _two(root)
    _, out, _ = _build(root)
    with zipfile.ZipFile(out) as z:
        assert not [n for n in z.namelist() if n.endswith((".xml", ".rels")) and re.search(rb"UM-01_P|_before", z.read(n))]


def test_置き場の写しが無くなっていたら_前に作った文書を残して知らせる(tmp_path):
    root = project(tmp_path)
    base = _two(root)
    rs, out, _ = _build(root)
    was = out.read_bytes()
    shutil.move(root / MS.STORE, tmp_path / "away")
    write(root, base, faq=[{"question": "取り消したい", "answer": "取り消せます"}])
    _, _, res = _build(root)
    assert out.read_bytes() == was and res["kept_old"]
    assert [w for w in res["warnings"] if w["kind"] == "画面の写し" and "残した" in w["text"]]
    assert _stale(rs, root, out), "--check は写しが合わないと言う"


def test_原本が写しを指さなくなれば_文書は作り直す(tmp_path):
    root = project(tmp_path)
    base = _two(root)
    _, out, _ = _build(root)
    write(root, base[:1])
    _build(root)
    assert _pictures(out) == 1


def test_撮り直して置き場へ写せば_作り直しの理由になり_写さないままなら知らせる(tmp_path):
    root = project(tmp_path)
    _two(root)
    rs, out, res = _build(root)
    assert not [w for w in res["warnings"] if "keep" in w["text"]]

    class Other(T.Page):
        def screenshot(self, path: str, **kw) -> None:
            T.png(pathlib.Path(path), (10, 20, 30))
    take(root, [part("氏名"), part("登録")], run="2", minute=1, page=Other())
    _, _, res = _build(root)
    assert [w for w in res["warnings"] if w["kind"] == "画面の写し" and "keep" in w["text"]]
    T.keep(root)
    assert _stale(rs, root, out)


def _slides(root: pathlib.Path):
    rs = pytest.importorskip("render_slides")
    from pptx import Presentation
    res = rs.render(root, root / "out/slides", ROOT / "templates/slides/o03.yaml", rs.build_template(root / "t.pptx"))
    prs = Presentation(res["path"])
    return rs, res, [s for s in prs.slides if any(sh.name in ("手順の文", "画面の写し") for sh in s.shapes)]


def _paragraphs(slides) -> list[tuple[str, set]]:
    return [(p.text.replace("\v", "\n"), {r.font.size.pt for r in p.runs if r.text.strip() and r.text.strip() not in T.NUMBERS})
            for s in slides for sh in s.shapes if sh.name == "手順の文" for p in sh.text_frame.paragraphs]


def test_手順の文は客先向けに整え_内の番号を出さず_並びと改行は1行ずつ同じ字の大きさにする(tmp_path):
    root = project(tmp_path)
    write(root, [{"do": ["「登録」を押します", "「はい」を押します"], "expect": "—", "screen": "SC-06",
                  "note": ["取り消しはできません。", "先に控えを取ってください。"]},
                 {"do": "「登録」を押します", "expect": "番号が出ます", "screen": "SC-06", "note": "INQ-003 の回答によります\n（DC-012）で決めました"}])
    _, _, slides = _slides(root)
    got = _paragraphs(slides)
    text = "\n".join(t for t, _ in got)
    assert not re.search(r"INQ-\d|DC-\d|\['|'\]", text), text
    assert "「登録」を押します。\n「はい」を押します。" in text and "注意: 取り消しはできません。\n先に控えを取ってください。" in text
    assert [sizes for t, sizes in got if t.startswith("注意:")] == [{16.0}, {16.0}] and len(got) == 4, got   # 写しの無い手順だけの頁は 18pt、注意は 2pt 小さい


def test_代わりの文は画面の名前と手順の番号で_内の番号を出さない(tmp_path):
    root = project(tmp_path)
    _two(root)
    _, res, slides = _slides(root)
    got = [sh._element.nvPicPr.cNvPr.get("descr") for s in slides for sh in s.shapes if sh.name == "画面の写し"]
    assert got == ["医療機関マスタ登録の画面（手順 1）", "医療機関マスタ登録の画面（手順 2）"]
    with zipfile.ZipFile(res["path"]) as z:
        assert not [n for n in z.namelist() if n.endswith((".xml", ".rels")) and re.search(rb"UM-01_P|_before", z.read(n))]


def _shapes(slide, head: str) -> dict:
    return {int(sh.name.split()[-1]): sh for sh in slide.shapes if sh.name.startswith(head)}


def test_番号の丸は自分の枠のそばに置き_丸どうしは重ねない(tmp_path):
    root = project(tmp_path)
    boxes = [(500, 400, 120, 40), (500, 400, 120, 40), (505, 405, 120, 40), (40, 700, 120, 40)]
    write(root, [{"do": f"「項目{i}」を押します", "expect": "—", "screen": "SC-06", "shot": R(1), "mark": str(i)} for i in range(4)])
    take(root, [{str(i): Part(b, f"項目{i}", "press") for i, b in enumerate(boxes)}])
    T.keep(root)
    _, _, (slide,) = _slides(root)
    dots, frames = _shapes(slide, "印 "), _shapes(slide, "印の枠 ")
    assert sorted(dots) == sorted(frames) == [1, 2, 3, 4]
    mid = {n: (d.left + d.width / 2, d.top + d.height / 2) for n, d in dots.items()}
    for n, f in frames.items():
        gap = max(f.left - mid[n][0], 0, mid[n][0] - f.left - f.width) ** 2 + max(f.top - mid[n][1], 0, mid[n][1] - f.top - f.height) ** 2
        assert gap ** 0.5 <= dots[n].width * 1.5, f"印 {n} が枠から離れている"
    for a in dots:
        for b in dots:
            if a < b:
                assert ((mid[a][0] - mid[b][0]) ** 2 + (mid[a][1] - mid[b][1]) ** 2) ** 0.5 >= dots[a].width * 0.9, f"印 {a} と {b} が重なる"


def test_21を超える手順にも番号が出る(tmp_path):
    root = project(tmp_path)
    write(root, [{"do": f"書類 {i} を保管します", "expect": "—"} for i in range(1, 23)])
    _, _, slides = _slides(root)
    heads = [p.runs[0].text.strip() for s in slides for sh in s.shapes if sh.name == "手順の文" for p in sh.text_frame.paragraphs]
    assert len(heads) == 22 and all(heads) and heads[20:] == ["21.", "22."] and len(set(heads)) == 22


def test_写しの知らせは_文書を作った結果に載る(tmp_path):
    root = project(tmp_path)
    write(root, [step("登録", R(1))])
    _, _, res = _build(root)
    assert [w for w in res["warnings"] if w["kind"] == "画面の写し" and R(1) in w["text"]]


# ---------------------------------------------------------------- 撮る側
def test_画面の字を読めなかった写しは_確かめていないと知らせる(tmp_path):
    class Broken(T.Page):
        def evaluate(self, script: str):
            raise RuntimeError("画面が移り変わった")
    root = project(tmp_path)
    write(root, [step("登録", R(1))])
    take(root, [part("登録")], page=Broken())
    T.keep(root)
    (lv, code, msg), = found(root)
    assert (lv, code) == ("warn", "OM12") and "確かめていない" in msg


def test_画面の字を読む時のメモリー不足は_先へ出す(tmp_path):
    class Full(T.Page):
        def evaluate(self, script: str):
            raise MemoryError
    with pytest.raises(MemoryError):
        take(project(tmp_path), [part("登録")], page=Full())


def test_壊れた原本があっても_撮影は落ちない(tmp_path):
    root = project(tmp_path)
    (root / T.MANUAL).parent.mkdir(parents=True, exist_ok=True)
    (root / T.MANUAL).write_text("items: [", encoding="utf-8")
    take(root, [part("登録")], page=T.WordsPage("画面"))
    assert records(root / "out/manual-shots/1")[-1]["guide"]["marks"][0]["part"] == "登録"


PAGE = """<body style="margin:0;font:16px sans-serif">
<label for=u>ログイン ID <span>必須</span></label><input id=u>
<label>在籍状態 <select><option>在籍</option><option>退職</option></select></label>
<button id=a>利用者を変更 <kbd>F9</kbd></button>
<a href="#" id=l><svg width=10 height=10></svg> 利用者・権限管理</a>
<table><tr id=r><td>佐藤</td></tr></table>
<div role=group aria-label="役割の選択" id=g><div id=gg><label><input type=checkbox>担当</label></div></div>
<div style="height:60px;overflow:auto"><div style="height:300px">一覧</div><button id=b>下の行</button></div>
<button id=c style="margin-top:40px">削除</button></body>"""


def test_本物のブラウザーで_部品の名前と種類を読み_隠れた部品を見分ける(tmp_path):
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except api.Error as e:
            pytest.skip(f"ブラウザーが無い: {str(e).splitlines()[0]}")
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.set_content(PAGE)
        marks = {"id": page.locator("#u"), "状態": page.locator("select"), "変更": page.locator("#a"), "入口": page.locator("#l"),
                 "行": page.locator("#r"), "役割": page.locator("#gg"), "下": page.locator("#b"), "削除": page.locator("#c")}
        take(project(tmp_path), [marks], page=page)
        browser.close()
    got = {m["mark"]: m for m in records(tmp_path / "out/manual-shots/1")[-1]["guide"]["marks"]}
    assert {k: (v["part"], v["kind"]) for k, v in got.items() if k != "下"} == {
        "id": ("ログイン ID 必須", "type"), "状態": ("在籍状態", "choose"), "変更": ("利用者を変更", "press"), "入口": ("利用者・権限管理", "press"),
        "行": ("", "row"), "役割": ("", "group"), "削除": ("削除", "press")}
    assert [k for k, v in got.items() if v.get("hidden")] == ["下"]


# ---------------------------------------------------------------- 重さ（凍結で止めるのは、写しを使い始めた案件の食い違いと欠けだけ）
def graded(root: pathlib.Path, gate: str) -> list[tuple[str, str]]:
    items = [{"level": lv, "code": c, "rule": c, "where": w, "msg": m} for lv, c, w, m in OP.check(root) if c in {f"OM{n}" for n in range(9, 15)}]
    return [(i["level"], i["code"]) for i in CL.grade(items, gate, root)]


@pytest.mark.listing
def test_写しの検査の番号は_どれも重さの表にある():
    used = set(re.findall(r'say\("(OM\d+)"', (ROOT / "tools/manual_shots.py").read_text(encoding="utf-8")))
    used |= set(re.findall(r'\("warn", "(OM\d+)"', (ROOT / "tools/ops_docs.py").read_text(encoding="utf-8")))   # 誤りでしか出さない番号は、重さを当てない
    assert {"OM9", "OM10", "OM11", "OM12", "OM13", "OM14"} <= used
    assert not used - set(CL.load_table(ROOT)["levels"])


@pytest.mark.parametrize("gate", ["req", "spec"])
def test_写しを使い始めていない案件は_凍結を止めない(tmp_path, gate):
    root = project(tmp_path)
    T.capture(root)
    write(root, [{"do": "登録を押す", "expect": "番号が出る", "screen": "SC-06"}])
    assert graded(root, gate) == [("info", "OM13")]


@pytest.mark.parametrize("gate", ["req", "spec"])
def test_写しを正しく使う案件は_撮った記録が無い場所でも凍結を止めない(tmp_path, gate):
    root = project(tmp_path)
    write(root, _two(root))
    shutil.move(root / "out", tmp_path / "away")
    assert graded(root, gate) == []


def _broken(root: pathlib.Path, tmp_path: pathlib.Path, how: str) -> str:
    """写しを使う案件を、1 通り崩す。返すのは出るはずの番号。"""
    base = _two(root)
    if how == "文の違い":
        write(root, [{**base[0], "do": "「削除」を押します"}, base[1]])
        return "OM14"
    if how == "置き場の欠け":
        shutil.move(root / MS.STORE, tmp_path / "away")
        shutil.move(root / "out", tmp_path / "away2")
        return "OM10"
    if how == "画面の定義の変更":
        detail(root, fields=[{"name": "担当営業所"}])
        return "OM10"
    if how == "番号の誤り":
        write(root, [{**base[0], "shot": "UM-1"}, base[1]])
        return "OM11"
    write(root, _two_words(root))
    return "OM12"


def _two_words(root: pathlib.Path) -> list:
    base = [step("氏名", R(1)), step("登録", R(2))]
    write(root, base)
    take(root, [part("氏名"), part("登録")], run="3", minute=3, page=T.WordsPage("架空の医療機関"))
    T.keep(root)
    return base


@pytest.mark.parametrize("gate", [None, "req", "spec"])
@pytest.mark.parametrize("how", ["文の違い", "置き場の欠け", "画面の定義の変更", "番号の誤り", "試験用の字"])
def test_操作マニュアルの絵のことでは_凍結を止めず_名前つきで知らせる(tmp_path, how, gate):
    root = project(tmp_path)
    code = _broken(root, tmp_path, how)
    got = graded(root, gate)
    assert got and code in {c for _, c in got} and {lv for lv, _ in got} == {"info"}, got
    assert [m for _, c, m in found(root) if c == code and "UM-01" in m or c == code and R(1) in m]


@pytest.mark.listing
def test_写しの検査は_どれも低で_誤りを出さない(tmp_path):
    table = CL.load_table(ROOT)["levels"]
    assert {table[f"OM{n}"]["level"] for n in range(9, 15)} == {"低"}


def test_撮った記録が無い場所でも_原本だけで分かる誤りは出す(tmp_path):
    root = project(tmp_path)
    one = {"do": "「登録」を押します", "expect": "—", "screen": "SC-06"}
    write(root, [{**one, "shot": "UM-1"}, {**one, "shot": "IT-99_P01_S01"}, {**one, "shot": "UM-09_P01_S01"}, {**one, "shot": "IT-01_P09_S01"}])
    assert [(lv, c) for lv, c, _ in found(root) if c == "OM11"] == [("warn", "OM11")] * 4


# ---------------------------------------------------------------- 見分けられない部品（同じ名前が 2 つ以上・名前が無い）
A, B = (100, 300, 80, 30), (100, 500, 80, 30)


def add(box) -> Part:
    p = Part(box, "追加", "press")
    p.part["same"] = 2          # 画面に「追加」が 2 つある
    return p


def row(box) -> Part:
    return Part(box, "", "row")


def pick(ref: str, mark: str, do: str) -> dict:
    return {"do": do, "expect": "—", "screen": "SC-06", "shot": ref, **({"mark": mark} if mark else {})}


def _placed(root: pathlib.Path, steps: list, runs: list, written_first: bool = True) -> dict:
    """runs は撮影（手順ごとの mark の並び）を順に。返すのは手順ごとに付いた印。"""
    if written_first:
        write(root, steps)
    for k, marks in enumerate(runs):
        take(root, marks, run=str(k + 1), minute=k)
        write(root, steps)
        T.keep(root)
    got, findings = marks_by_step(root, write(root, steps))
    for n in range(1, len(steps) + 1):
        if not got.get(n):
            assert any(f"手順 {n} " in m for _, _, _, m in findings), f"手順 {n} の印が無いのに知らせが無い: {findings}"
    return got


def test_同じ名前の部品も_呼び名が文にあり撮影の中で1つで_撮った時の文のままなら付ける(tmp_path):
    steps = [pick(R(1), "担当営業所の追加", "担当営業所の「追加」を押します"), pick(R(2), "連絡先の追加", "連絡先の「追加」を押します")]
    got = _placed(project(tmp_path), steps, [[{"担当営業所の追加": add(A)}, {"連絡先の追加": add(B)}]])
    assert got == {1: [list(A)], 2: [list(B)]}


@pytest.mark.parametrize("labels", [True, False], ids=["呼び名つき", "呼び名なし"])
def test_撮る側だけ手順を足して撮り直しても_同じ名前の別の部品に印を付けない(tmp_path, labels):
    one = (lambda label, p: {label: p}) if labels else (lambda label, p: p)
    mark = (lambda label: label) if labels else (lambda label: "")
    steps = [pick(R(1), mark("追加"), "担当営業所の「追加」を押します")]
    root = project(tmp_path)
    got = _placed(root, steps, [[one("追加", add(A))], [one("追加", add(B)), one("追加", add(A))]])
    assert got.get(1, []) in ([], [list(A)]), "別の部品に印が付いた"


def test_名前の無い行は_撮る側だけ足して撮り直しても_別の行に印を付けない(tmp_path):
    steps = [pick(R(1), "行", "一覧で、止める利用者の行を押します")]
    got = _placed(project(tmp_path), steps, [[{"行": row(A)}], [{"行": row(B)}, {"行": row(A)}]])
    assert got.get(1, []) == []


@pytest.mark.parametrize("written_first", [True, False], ids=["原本が先", "撮ってから原本"])
@pytest.mark.parametrize("texts", [("担当営業所の「追加」を押します", "連絡先の「追加」を押します"), ("「追加」を押します", "「追加」を押します")], ids=["文が違う", "文が同じ"])
def test_同じ名前の2つの番号を取り違えても_逆の印を付けない(tmp_path, texts, written_first):
    root = project(tmp_path)
    right = [pick(R(1), "担当営業所の追加", texts[0]), pick(R(2), "連絡先の追加", texts[1])]
    swapped = [{**right[0], "shot": R(2), "mark": ""}, {**right[1], "shot": R(1), "mark": ""}]
    if written_first:
        write(root, right)
    take(root, [{"担当営業所の追加": add(A)}, {"連絡先の追加": add(B)}])
    write(root, right)
    T.keep(root)
    got, _ = marks_by_step(root, write(root, swapped))
    assert got.get(1, []) == [] and got.get(2, []) == [], got


def test_本物のブラウザーで_同じ名前の部品が2つあることを控える(tmp_path):
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except api.Error as e:
            pytest.skip(f"ブラウザーが無い: {str(e).splitlines()[0]}")
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.set_content('<button id=a>追加</button> <button id=b>追加</button> <a href="#" hidden>削除</a> <button id=c>削除</button>'
                         '<label>氏名 <input id=d></label> <label>氏名 必須 <input></label>')
        take(project(tmp_path), [{"a": page.locator("#a"), "c": page.locator("#c"), "d": page.locator("#d")}], page=page)
        browser.close()
    got = {m["mark"]: m.get("same", 1) for m in records(tmp_path / "out/manual-shots/1")[-1]["guide"]["marks"]}
    assert got == {"a": 2, "c": 1, "d": 2}


# ---------------------------------------------------------------- 照らすのは、手順の最初の文（すること）
@pytest.mark.parametrize("do", [
    "「登録」を押して、入力の画面に進みます",
    "「登録」を押すと、入力した内容が保存されます",
    "「登録」を押し、一覧で選び直します",
    "「登録」を押します。確認の窓で「はい」を選びます",
    ["「登録」を押します", "「はい」を入力します"],
])
def test_結果や注意の文の名前と操作では_印を落とさない(tmp_path, do):
    assert _one(project(tmp_path), Part((10, 10, 80, 30), "登録", "press"), do) == ([[10, 10, 80, 30]], [])


# ---------------------------------------------------------------- 画面の定義のうち、画面に出る物だけで古さを決める
def test_画面に出ない欄を直しても_写しは落ちない(tmp_path):
    root = project(tmp_path)
    items = write(root, _two(root))
    first = EC.screen_sha(root, "SC-06")
    detail(root, basis=["根拠を足した"], purpose="目的を書き直した", updated="2027-01-03", roles=["営業事務"], events=[{"trigger": "登録", "action": "登録する"}])
    assert EC.screen_sha(root, "SC-06") == first and marks_by_step(root, items)[1] == []
    for change in ({"fields": [{"name": "担当営業所"}]}, {"layout": {"areas": [{"name": "見出し", "items": ["戻る"]}]}}, {"actions": [{"label": "登録"}]}):
        detail(root, **change)
        assert EC.screen_sha(root, "SC-06") != first, change


# ---------------------------------------------------------------- 置き場へ写す時に知らせる
def test_大きすぎる写し_試験用の字_外した写しは_写す時に知らせる(tmp_path):
    class Huge(T.WordsPage):
        def screenshot(self, path: str, **kw) -> None:
            from PIL import Image
            pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
            Image.frombytes("RGB", (1280, 800), random.Random(1).randbytes(1280 * 800 * 3)).save(path)
    root = project(tmp_path)
    base = [step("登録", R(1)), step("氏名", R(2))]
    write(root, base)
    take(root, [part("登録"), part("氏名")], page=Huge("架空"))
    lines = T.keep(root)
    assert [x for x in lines if R(1) in x and "150KB" in x] and [x for x in lines if R(1) in x and "架空" in x], lines
    write(root, base[:1])
    assert [x for x in T.keep(root) if R(2) in x and "外した" in x]
