"""操作マニュアルの画面の写し（後でやること 399）。撮る時に印の場所と画面の番号を記録し、手順が指した写しだけを載せる。

手順と写しは、原本の手順に書いた写しの番号（shot: IT-01_P01_S02）でつなぐ。画面の番号だけから写しを選ばない。
使ってよい写しは、テストのエビデンスの判定が OK の回の物だけ。指していない手順・使えない写し・古い写しは知らせる。
"""
import datetime as dt
import json
import pathlib
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import evidence_book as EB  # noqa: E402
import evidence_capture as EC  # noqa: E402
import ops_docs as OP  # noqa: E402

SCREENS = "docs/02-design/02-screens/screens.yaml"
MANUAL = "docs/03-operations/user-manual.yaml"
SPEC = "docs/02-design/06-tests/integration-tests.yaml"
RUN = {"spec_tag": "spec/v1", "commit": "abc1234", "executor": "E2E の自動テスト", "started": "2028-02-15T10:00:00+09:00"}
AT = "2028-02-15T10:05:00.000+09:00"


def put(root: pathlib.Path, rel: str, data) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def png(path: pathlib.Path, color=(230, 235, 241)) -> None:
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (1280, 800), color).save(path)


def detail(root: pathlib.Path, **more) -> None:
    put(root, "specs/design/sales/screens/SC-06.yaml", {"id": "SC-06", "fields": [{"name": "医療機関コード"}], **more})


def project(tmp: pathlib.Path) -> pathlib.Path:
    put(tmp, "project.yaml", {"project": {"name": "試し", "business": "sales"}})
    put(tmp, SCREENS, {"items": [{"id": "SC-06", "name": "医療機関マスタ登録"}, {"id": "SC-21", "name": "マスタ一覧"}]})
    detail(tmp)
    put(tmp, SPEC, {"items": [{"id": "IT-01", "name": "医療機関の登録", "screens": ["SC-21", "SC-06"], "patterns": [
        {"id": "P1", "name": "登録する", "steps": ["新規を押す", "登録を押す"], "expected": ["登録の画面が開く"]}]}]})
    return tmp


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(EB, "_clock", lambda: dt.datetime.fromisoformat("2028-03-31T00:00:00+09:00"))
    monkeypatch.setattr(EC, "_now", lambda: AT)


class Page:
    """撮った順を calls に残す、画面の代わり。"""
    def __init__(self):
        self.calls: list = []

    def screenshot(self, path: str, **kw) -> None:
        self.calls.append(("shot", pathlib.Path(path).name, kw))
        png(pathlib.Path(path), (len(self.calls) * 30 % 250, 235, 241))


class Loc:
    def __init__(self, box, page=None):
        self.box, self.page = box, page

    def scroll_into_view_if_needed(self):
        pass

    def bounding_box(self):
        return None if self.box is None else dict(zip(("x", "y", "width", "height"), self.box))


def records(d: pathlib.Path) -> list[dict]:
    return [json.loads(x) for x in (d / "results.jsonl").read_text(encoding="utf-8").splitlines()]


def capture(root: pathlib.Path, name: str = "run1", result: str = "OK", page: Page | None = None, mark=None, screen="SC-06", **kw) -> pathlib.Path:
    """1 つの回: 手順 1（写しだけ）・手順 2（印を付ける）・期待値 1。"""
    d = root / "out/evidence" / name
    page = page or Page()
    rec = EC.Recorder(root, d, RUN, runner=lambda args: "")
    with rec.step("IT-01", "P1", 1, page=page, log=False, screen="SC-21"):
        pass
    with rec.step("IT-01", "P1", 2, page=page, log=False, screen=screen, mark=mark if mark is not None else {"登録": Loc((100, 700, 120, 40))}, **kw):
        page.calls.append(("body",))
    rec.expect("IT-01", "P1", 1, actual="登録の画面が開いた", result=result, page=page)
    return d


def manual(root: pathlib.Path, *steps) -> dict:
    base = [{"do": f"操作 {n}", "expect": f"動き {n}"} for n in range(1, len(steps) + 1)]
    data = {"items": [{"id": "UM-01", "name": "医療機関を登録する", "who": ["営業事務"], "screens": ["SC-06"],
                       "steps": [{**b, **s} for b, s in zip(base, steps)]}]}
    put(root, MANUAL, data)
    return data


GOOD = ({"screen": "SC-21", "shot": "IT-01_P01_S01"}, {"screen": "SC-06", "shot": "IT-01_P01_S02"})


def found(root: pathlib.Path) -> list[tuple[str, str, str]]:
    import manual_shots as MS
    return [(lv, code, msg) for lv, code, _, msg in MS.check(root)]


# ---------------------------------------------------------------- 撮る側
def test_印を付けた手順は_操作の前の写しと印の場所と画面の番号を記録する(tmp_path):
    root, page = project(tmp_path), Page()
    d = capture(root, page=page, mark={"登録": Loc((100, 700, 120, 40)), "戻る": Loc((10, 10, 80, 30))}, mask=["伏せる所"])
    rec = [r for r in records(d) if r["kind"] == "step" and r["no"] == 2][0]
    assert rec["guide"] == {"image": "IT-01_P01_S02_before.png",
                            "marks": [{"mark": "登録", "box": [100, 700, 120, 40]}, {"mark": "戻る", "box": [10, 10, 80, 30]}]}
    assert rec["screen"] == "SC-06" and rec["screen_sha"] == EC.screen_sha(root, "SC-06") != ""
    assert rec["sha256"]["IT-01_P01_S02_before.png"] == EC.sha256(d / "IT-01_P01_S02_before.png")
    names = [c[1] if c[0] == "shot" else c[0] for c in page.calls]
    assert names.index("IT-01_P01_S02_before.png") < names.index("body") < names.index("IT-01_P01_S02.png"), "印を付ける写しは操作の前に撮る"
    before = next(c for c in page.calls if c[:2] == ("shot", "IT-01_P01_S02_before.png"))
    assert before[2]["mask"] == ["伏せる所"] and before[2]["scale"] == "css", "伏せる所は両方の写しに当て、印の場所と写しの画素をそろえる"


def test_1つだけの印と一覧の印は_番号を名前にする(tmp_path):
    root = project(tmp_path)
    assert records(capture(root, "a", mark=Loc((1, 2, 3, 4))))[-2]["guide"]["marks"] == [{"mark": "1", "box": [1, 2, 3, 4]}]
    got = records(capture(root, "b", mark=[Loc((1, 2, 3, 4)), Loc((5, 6, 7, 8))]))[-2]["guide"]["marks"]
    assert [m["mark"] for m in got] == ["1", "2"]


def test_印の名前が秘密の語でも_印の場所は伏せない(tmp_path):
    rec = records(capture(project(tmp_path), mark={"パスワード": Loc((1, 2, 3, 4))}))[-2]
    assert rec["guide"]["marks"] == [{"mark": "パスワード", "box": [1, 2, 3, 4]}]


@pytest.mark.parametrize("kw, word", [
    ({"mark": Loc((1, 2, 3, 4))}, "screen"),                          # 画面の番号が無い
    ({"mark": Loc((1, 2, 3, 4)), "screen": "SC-99"}, "SC-99"),        # 画面一覧に無い番号
    ({"mark": Loc(None), "screen": "SC-06"}, "見えない"),
    ({"mark": Loc((1250, 2, 100, 4)), "screen": "SC-06"}, "外"),      # 写しの外
])
def test_印と画面の番号の誤りは_手順を始める前に止める(tmp_path, kw, word):
    root, ran = project(tmp_path), []
    rec = EC.Recorder(root, root / "out/evidence/r", RUN, runner=lambda a: "")
    with pytest.raises(ValueError, match=word):
        with rec.step("IT-01", "P1", 2, page=Page(), log=False, **kw):
            ran.append(1)
    assert not ran and not (root / "out/evidence/r/results.jsonl").exists()


def test_同じ手順を撮り直しても_操作の前の写しを上書きしない(tmp_path):
    root, page = project(tmp_path), Page()
    rec = EC.Recorder(root, root / "out/evidence/r", RUN, runner=lambda a: "")
    for _ in range(2):
        with rec.step("IT-01", "P1", 2, page=page, log=False, screen="SC-06", mark=Loc((1, 2, 3, 4))):
            pass
    got = [r["guide"]["image"] for r in records(root / "out/evidence/r") if r["kind"] == "step"]
    assert got == ["IT-01_P01_S02_before.png", "IT-01_P01_S02_2回目_before.png"]


def test_期待値の写しにも画面の番号を残せる(tmp_path):
    root = project(tmp_path)
    rec = EC.Recorder(root, root / "out/evidence/r", RUN, runner=lambda a: "")
    rec.expect("IT-01", "P1", 1, actual="開いた", result="OK", page=Page(), screen="SC-06")
    got = records(root / "out/evidence/r")[-1]
    assert got["screen"] == "SC-06" and got["screen_sha"] == EC.screen_sha(root, "SC-06")


def test_成績書の検査は_印の欄を知らないキーと言わず_差し替えた写しを誤りにする(tmp_path):
    root = project(tmp_path)
    d = capture(root)
    assert not [m for _, _, m in EB.check(root) if "知らないキー" in m]
    assert not [m for lv, _, m in EB.check(root) if lv == "error"]
    png(d / "IT-01_P01_S02_before.png", (0, 0, 0))
    assert [m for lv, _, m in EB.check(root) if lv == "error" and "IT-01_P01_S02_before.png" in m]


def test_画面の控えは_画面に出ない欄の直しでは変わらず_画面の中身の直しで変わる(tmp_path):
    root = project(tmp_path)
    first = EC.screen_sha(root, "SC-06")
    detail(root, note="決めた経緯", decided_by=["DC-001"])
    assert EC.screen_sha(root, "SC-06") == first
    detail(root, messages=["登録しました"])
    assert EC.screen_sha(root, "SC-06") != first
    detail(root)
    put(root, SCREENS, {"items": [{"id": "SC-06", "name": "医療機関の登録"}]})
    assert EC.screen_sha(root, "SC-06") != first
    assert EC.screen_sha(root, "SC-99") == "" == EC.screen_sha(root, "../SC-06")


# ---------------------------------------------------------------- つなぐ
def test_手順が指した写しだけを使う_印のある記録は操作の前の写し_無ければ操作の後の写し(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    d = capture(root)
    data = manual(root, *GOOD)
    got = MS.pictures(root, data["items"])
    assert got["UM-01", 1] == {"image": d / "IT-01_P01_S01.png", "marks": []}
    assert got["UM-01", 2] == {"image": d / "IT-01_P01_S02_before.png", "marks": [[100, 700, 120, 40]]}
    assert found(root) == []


def test_写しの番号を書いていない手順は_画面が合っても載せず_知らせる(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    capture(root)
    data = manual(root, GOOD[0], {"screen": "SC-06"})
    assert ("UM-01", 2) not in MS.pictures(root, data["items"])
    (lv, code, msg), = found(root)
    assert (lv, code) == ("warn", "OM9") and "UM-01" in msg and "手順 2" in msg and "1 件" in msg


def test_撮った記録が無い写しと_合格していない回の写しは載せず_知らせる(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    data = manual(root, {"screen": "SC-06", "shot": "IT-01_P01_E1"})
    capture(root, result="NG")
    assert MS.pictures(root, data["items"]) == {}
    (lv, code, msg), = found(root)
    assert (lv, code) == ("warn", "OM10") and "IT-01_P01_E1" in msg and "NG" in msg
    data = manual(root, {"screen": "SC-06", "shot": "IT-01_P01_S09"})
    (lv, code, msg), = found(root)
    assert (lv, code) == ("warn", "OM10") and "IT-01_P01_S09" in msg


def test_新しい回が落ちていたら_前の回の写しを使わない(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    capture(root, "run1")
    later = root / "out/evidence/run2"
    rec = EC.Recorder(root, later, {**RUN, "started": "2028-02-15T10:01:00+09:00"}, runner=lambda a: "")
    rec.expect("IT-01", "P1", 1, actual="開かない", result="NG")
    data = manual(root, GOOD[1])
    assert MS.pictures(root, data["items"]) == {}
    assert [c for _, c, _ in found(root)] == ["OM10"]


def test_仕様の手順が変わった後の写しは古いと知らせ_載せない(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    capture(root)
    data = manual(root, GOOD[1])
    spec = yaml.safe_load((root / SPEC).read_text(encoding="utf-8"))
    spec["items"][0]["patterns"][0]["steps"][1] = "確定を押す"
    put(root, SPEC, spec)
    assert MS.pictures(root, data["items"]) == {}
    (lv, code, msg), = found(root)
    assert (lv, code) == ("warn", "OM10") and "仕様が変わった" in msg


def test_画面の定義が変わった後の写しは古いと知らせ_載せない(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    capture(root)
    data = manual(root, GOOD[1])
    detail(root, fields=[{"name": "医療機関コード"}, {"name": "担当営業所"}])
    assert MS.pictures(root, data["items"]) == {}
    (lv, code, msg), = found(root)
    assert (lv, code) == ("warn", "OM10") and "画面の定義が変わった" in msg and "SC-06" in msg


@pytest.mark.parametrize("step, word", [
    ({"screen": "SC-21", "shot": "IT-01_P01_S02"}, "SC-06"),          # 手順の画面と写しの画面が違う
    ({"screen": "SC-06", "shot": "IT-01-2"}, "IT-01-2"),              # 番号の形でない
    ({"screen": "SC-06", "shot": "IT-09_P01_S01"}, "IT-09"),          # 結合テストの原本に無い
    ({"screen": "SC-06", "shot": "IT-01_P01_S02", "mark": "取消"}, "取消"),
])
def test_手順と写しの食い違いは誤りにする(tmp_path, step, word):
    import manual_shots as MS
    root = project(tmp_path)
    capture(root)
    data = manual(root, step)
    assert MS.pictures(root, data["items"]) == {}
    (lv, code, msg), = found(root)
    assert (lv, code) == ("error", "OM11") and word in msg


def test_画面の番号が手順か写しに無ければ_載せずに知らせる(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    capture(root)
    data = manual(root, {"shot": "IT-01_P01_S02"})
    assert MS.pictures(root, data["items"]) == {}
    assert [(lv, c) for lv, c, _ in found(root)] == [("warn", "OM10")]
    rec = EC.Recorder(root, root / "out/evidence/run3", {**RUN, "started": "2028-02-15T10:02:00+09:00"}, runner=lambda a: "")
    for n in (1, 2):
        with rec.step("IT-01", "P1", n, page=Page(), log=False):
            pass
    rec.expect("IT-01", "P1", 1, actual="開いた", result="OK")
    data = manual(root, GOOD[1])
    assert MS.pictures(root, data["items"]) == {}
    (_, _, msg), = found(root)
    assert "画面の番号" in msg


def test_同じ写しを2つの手順が指すときは_印を手順ごとに選ぶ(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    capture(root, mark={"欄": Loc((1, 2, 3, 4)), "登録": Loc((5, 6, 7, 8))})
    data = manual(root, {**GOOD[1], "mark": "欄"}, {**GOOD[1], "mark": "登録"})
    got = MS.pictures(root, data["items"])
    assert [got["UM-01", n]["marks"] for n in (1, 2)] == [[[1, 2, 3, 4]], [[5, 6, 7, 8]]] and found(root) == []
    data = manual(root, GOOD[1], {**GOOD[1], "mark": "登録"})
    got = MS.pictures(root, data["items"])
    assert got["UM-01", 1]["marks"] == [], "どの印か選んでいない手順には印を付けない"
    assert [(lv, c) for lv, c, _ in found(root)] == [("warn", "OM10")]


def test_撮った記録がこの場所に無ければ_1件だけ知らせる(tmp_path):
    root = project(tmp_path)
    manual(root, *GOOD)
    (lv, code, msg), = found(root)
    assert (lv, code) == ("warn", "OM10") and "out/evidence" in msg


def test_写しも撮った記録も使わない案件には何も言わない(tmp_path):
    root = project(tmp_path)
    manual(root, {"screen": "SC-06"})
    assert found(root) == []


def test_運用保守の検査から_写しの検査も回る(tmp_path):
    root = project(tmp_path)
    capture(root)
    manual(root, {"screen": "SC-06"})
    assert "OM9" in [c for _, c, _, _ in OP.check(root)]


# ---------------------------------------------------------------- 文書
def deck(root: pathlib.Path):
    rs = pytest.importorskip("render_slides")
    from pptx import Presentation
    put(root, "map.yaml", {"document": {"id": "DOC-O03", "title": "操作マニュアル", "file_name": "操作マニュアル"}, "slides": [
        {"type": "item_tables", "source": MANUAL, "path": "items", "rows": "steps", "title": "{name}",
         "above": [{"key": "who", "label": "行う人"}, {"key": "screens", "label": "使う画面"}],
         "columns": [{"key": "_no", "label": "番号", "width": 1}, {"key": "do", "label": "操作", "width": 5},
                     {"key": "expect", "label": "画面の動き", "width": 5}, {"key": "note", "label": "注意", "width": 2}]}]})
    res = rs.render(root, root / "out/slides", root / "map.yaml", rs.build_template(root / "t.pptx"))
    prs = Presentation(res["path"])
    mine = [s for s in prs.slides if any(sh.has_text_frame and "医療機関を登録する" in sh.text_frame.text for sh in s.shapes)
            and any(sh.has_table for sh in s.shapes)]
    return rs, res, prs, mine


def pictures_of(slide):
    return [sh for sh in slide.shapes if sh.shape_type == 13]


def rows_of(slide):
    return [[c.text_frame.text for c in r.cells] for sh in slide.shapes if sh.has_table for r in sh.table.rows][1:]


def texts(slide):
    return "\n".join(sh.text_frame.text for sh in slide.shapes if sh.has_text_frame)


def test_写しのある手順は_写しと印を載せ_表の番号と印の番号がそろう(tmp_path):
    root = project(tmp_path)
    d = capture(root, mark={"欄": Loc((100, 100, 300, 40)), "登録": Loc((100, 700, 120, 40))})
    manual(root, GOOD[0], {**GOOD[1], "mark": "欄", "note": "必須の欄がある"}, {**GOOD[1], "mark": "登録"}, {"screen": "SC-06"})
    rs, res, prs, mine = deck(root)
    assert len(mine) == 3, "写し 2 枚分の頁と、写しの無い手順の表の頁"
    assert [len(pictures_of(s)) for s in mine] == [1, 1, 0]
    assert [pictures_of(s)[0].image.blob for s in mine[:2]] == [(d / n).read_bytes() for n in ("IT-01_P01_S01.png", "IT-01_P01_S02_before.png")]
    assert [[r[0] for r in rows_of(s)] for s in mine] == [["❶"], ["❷", "❸"], ["❹"]]
    assert {sh.name for sh in mine[1].shapes if sh.name.startswith("印")} == {"印の枠 2", "印 2", "印の枠 3", "印 3"}
    assert "必須の欄がある" in texts(mine[1]) + str(rows_of(mine[1]))
    assert "営業事務" in texts(mine[0]) and "医療機関マスタ登録" in texts(mine[0])
    pic = pictures_of(mine[1])[0]
    box = next(sh for sh in mine[1].shapes if sh.name == "印の枠 3")
    scale = pic.width / 1280
    assert abs(box.left - (pic.left + 100 * scale)) < 20000 and abs(box.top - (pic.top + 700 * scale)) < 20000
    for s in mine[:2]:
        p = pictures_of(s)[0]
        assert p.left >= 0 and p.left + p.width <= prs.slide_width and p.top + p.height <= rs.FOOT_TOP
        assert p.width >= prs.slide_width * 0.6, "画面の字が読める大きさ"
    assert rs.check_pptx(pathlib.Path(res["path"])) == []


def test_使えない写しは載せず_これまでの表にする(tmp_path):
    root = project(tmp_path)
    capture(root)
    manual(root, *GOOD)
    detail(root, fields=[])
    put(root, SCREENS, {"items": [{"id": "SC-06", "name": "医療機関の登録"}, {"id": "SC-21", "name": "一覧"}]})
    rs, res, _, mine = deck(root)
    assert len(mine) == 1 and not pictures_of(mine[0]) and [r[0] for r in rows_of(mine[0])] == ["1", "2"]
    assert [w for w in res["warnings"] if "写し" in w["kind"]]


def test_画面の名前は_要件の想定の画面でなく画面一覧の名前を出す(tmp_path):
    root = project(tmp_path)
    put(root, "docs/01-requirements/03-system/functional-requirements.yaml", {"screens": [{"id": "SC-06", "name": "医療機関マスタ"}]})
    manual(root, {"screen": "SC-06"})
    _, _, _, mine = deck(root)
    assert "医療機関マスタ登録" in texts(mine[0])


def test_HTML_の画面の名前も_画面一覧の名前を出す():
    import render
    got = render.build_names({"docs/01-requirements/03-system/functional-requirements.yaml": {"screens": [{"id": "SC-06", "name": "医療機関マスタ"}]},
                              SCREENS: {"items": [{"id": "SC-06", "name": "医療機関マスタ登録"}]}})
    assert got["SC-06"] == "医療機関マスタ登録"
