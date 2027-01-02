"""操作マニュアルの画面の写し（後でやること 399）。撮る時に印の場所と画面の番号を記録し、手順が指した写しだけを載せる。

手順と写しは、原本の手順に書いた写しの番号（shot: IT-01_P01_S02）でつなぐ。画面の番号だけから写しを選ばない。
使ってよい写しは、テストのエビデンスの判定が OK の回の物だけ。指していない手順・使えない写し・古い写しは知らせる。
文書に使う写しと印の控えは、`manual_shots.py keep` で原本の置き場（docs/03-operations/manual-shots/）へ写し、文書はそこから作る。
印は、撮った時に控えた部品の名前が、手順の文の「」の名前と合う時だけ付ける（tests/tools/test_manual_pictures_guard.py）。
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


class Part(Loc):
    """部品の名前と種類を返せる、画面の部品の代わり。"""
    def __init__(self, box, name="", kind="press", hidden=False):
        super().__init__(box)
        self.part = {"name": name, "kind": kind, "hidden": hidden}

    def evaluate(self, script: str):
        return dict(self.part)


def keep(root: pathlib.Path) -> list[str]:
    import manual_shots as MS
    return MS.keep(root)


def records(d: pathlib.Path) -> list[dict]:
    return [json.loads(x) for x in (d / "results.jsonl").read_text(encoding="utf-8").splitlines()]


def capture(root: pathlib.Path, name: str = "run1", result: str = "OK", page: Page | None = None, mark=None, screen="SC-06", **kw) -> pathlib.Path:
    """1 つの回: 手順 1（写しだけ）・手順 2（印を付ける）・期待値 1。"""
    d = root / "out/evidence" / name
    page = page or Page()
    rec = EC.Recorder(root, d, RUN, runner=lambda args: "")
    with rec.step("IT-01", "P1", 1, page=page, log=False, screen="SC-21"):
        pass
    with rec.step("IT-01", "P1", 2, page=page, log=False, screen=screen, mark=mark if mark is not None else {"登録": Part((100, 700, 120, 40), "登録")}, **kw):
        page.calls.append(("body",))
    rec.expect("IT-01", "P1", 1, actual="登録の画面が開いた", result=result, page=page)
    return d


def manual(root: pathlib.Path, *steps) -> dict:
    base = [{"do": f"操作 {n}", "expect": f"動き {n}"} for n in range(1, len(steps) + 1)]
    data = {"items": [{"id": "UM-01", "name": "医療機関を登録する", "who": ["営業事務"], "screens": ["SC-06"],
                       "steps": [{**b, **s} for b, s in zip(base, steps)]}]}
    put(root, MANUAL, data)
    return data


GOOD = ({"screen": "SC-21", "shot": "IT-01_P01_S01"}, {"screen": "SC-06", "shot": "IT-01_P01_S02", "do": "「登録」を押します"})


def found(root: pathlib.Path) -> list[tuple[str, str, str]]:
    import manual_shots as MS
    keep(root)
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
    keep(root)
    got = MS.pictures(root, data["items"])
    assert got["UM-01", 1] == {"image": root / MS.STORE / "IT-01_P01_S01.png", "marks": []}
    assert got["UM-01", 2] == {"image": root / MS.STORE / "IT-01_P01_S02.png", "marks": [[100, 700, 120, 40]]}
    assert got["UM-01", 1]["image"].read_bytes() == (d / "IT-01_P01_S01.png").read_bytes()
    assert got["UM-01", 2]["image"].read_bytes() == (d / "IT-01_P01_S02_before.png").read_bytes()
    assert found(root) == []


def test_写しの番号を書いていない手順は_画面が合っても載せず_知らせる(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    capture(root)
    data = manual(root, GOOD[0], {"screen": "SC-06"})
    keep(root)
    assert ("UM-01", 2) not in MS.pictures(root, data["items"])
    (lv, code, msg), = found(root)
    assert (lv, code) == ("warn", "OM9") and "UM-01" in msg and "手順 2" in msg and "1 件" in msg


def test_撮った記録が無い写しと_合格していない回の写しは載せず_知らせる(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    data = manual(root, {"screen": "SC-06", "shot": "IT-01_P01_E1"})
    keep(root)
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
    keep(root)
    assert MS.pictures(root, data["items"]) == {}
    assert [c for _, c, _ in found(root)] == ["OM10"]


def test_仕様の手順が変わった後の写しは古いと知らせ_載せない(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    capture(root)
    data = manual(root, GOOD[1])
    keep(root)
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
    keep(root)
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
def test_手順と写しの食い違いは知らせて_載せない(tmp_path, step, word):
    import manual_shots as MS
    root = project(tmp_path)
    capture(root)
    data = manual(root, step)
    keep(root)
    assert MS.pictures(root, data["items"]) == {}
    (lv, code, msg), = found(root)
    assert (lv, code) == ("warn", "OM11") and word in msg


def test_画面の番号が手順か写しに無ければ_載せずに知らせる(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    capture(root)
    data = manual(root, {"shot": "IT-01_P01_S02"})
    keep(root)
    assert MS.pictures(root, data["items"]) == {}
    assert [(lv, c) for lv, c, _ in found(root)] == [("warn", "OM10")]
    rec = EC.Recorder(root, root / "out/evidence/run3", {**RUN, "started": "2028-02-15T10:02:00+09:00"}, runner=lambda a: "")
    for n in (1, 2):
        with rec.step("IT-01", "P1", n, page=Page(), log=False):
            pass
    rec.expect("IT-01", "P1", 1, actual="開いた", result="OK")
    data = manual(root, GOOD[1])
    keep(root)
    assert MS.pictures(root, data["items"]) == {}
    (_, _, msg), = found(root)
    assert "画面の番号" in msg


def test_同じ写しを2つの手順が指すときは_印を手順ごとに選ぶ(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    capture(root, mark={"欄": Part((1, 2, 3, 4), "欄", "type"), "登録": Part((5, 6, 7, 8), "登録")})
    data = manual(root, {**GOOD[1], "do": "「欄」に入力します", "mark": "欄"}, {**GOOD[1], "mark": "登録"})
    keep(root)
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
    manual(root, GOOD[0], {"screen": "SC-06"})
    assert "OM9" in [c for _, c, _, _ in OP.check(root)]


# ---------------------------------------------------------------- 試験用の字（説明書の写しは、説明書向けのデータで撮る）
class WordsPage(Page):
    """画面に見えている字を返せる、画面の代わり。"""
    def __init__(self, text: str):
        super().__init__()
        self.text = text

    def evaluate(self, script: str):
        return self.text


BAD = "架空 結合　e2e-a7a56846@example.invalid　手元の開発用の営業所　部品の見本"
FINE = "佐藤 花子　sato@example.co.jp　東京第一営業所　部品番号 A1E2E9"


def test_撮った画面に試験用の字があれば_字の種類だけを記録し_画面の文は残さない(tmp_path):
    root = project(tmp_path)
    d = capture(root, page=WordsPage(BAD))
    got = records(d)
    step = [r for r in got if r["kind"] == "step" and r["no"] == 2][0]
    assert set(step["test_words"]) == set(step["guide"]["test_words"]) == {"架空", "e2e", ".invalid", "開発用", "部品の見本"}
    assert set(got[-1]["test_words"]) == set(step["test_words"]), "期待値の写しも見る"
    assert "a7a56846" not in (d / "results.jsonl").read_text(encoding="utf-8")


def test_説明書向けのデータの画面は_試験用の字なしと記録する(tmp_path):
    rec = records(capture(project(tmp_path), page=WordsPage(FINE)))[-2]
    assert rec["test_words"] == rec["guide"]["test_words"] == []


def test_案件は_写しに出してはいけない字を足せる(tmp_path):
    root = project(tmp_path)
    put(root, MANUAL, {"shot_ng_words": ["見本支店"], "items": []})
    rec = records(capture(root, page=WordsPage("見本支店の一覧")))[-2]
    assert rec["guide"]["test_words"] == ["見本支店"]


def test_試験用の字が写った写しを説明書が指すと知らせる(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    capture(root, page=WordsPage(BAD))
    data = manual(root, GOOD[1])
    keep(root)
    assert ("UM-01", 1) in MS.pictures(root, data["items"]), "知らせるだけで、写しは載せる"
    (lv, code, msg), = found(root)
    assert (lv, code) == ("warn", "OM12") and "架空" in msg and "説明書向けのデータ" in msg


# ---------------------------------------------------------------- 説明書向けのデータで撮る回（out/manual-shots）
def shoot(root: pathlib.Path, name: str = "1", started: str = "2028-02-16T10:00:00+09:00", fail: bool = False, page: Page | None = None) -> pathlib.Path:
    """説明書向けに、説明書の手順をなぞって撮る回。結合テストの番号でなく、説明書の番号で記録する。"""
    d = root / "out/manual-shots" / name
    rec = EC.Recorder(root, d, {**RUN, "started": started}, runner=lambda args: "")
    try:
        with rec.step("UM-01", "P1", 1, page=page or Page(), log=False, screen="SC-06", mark={"登録": Part((100, 700, 120, 40), "登録")}):
            if fail:
                raise AssertionError("画面が開かない")
    except AssertionError:
        pass
    return d


OWN = {"screen": "SC-06", "shot": "UM-01_P01_S01", "do": "「登録」を押します"}


def test_説明書向けに撮った写しは_説明書の番号で指して載せる_テストの成績には混ぜない(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    d = shoot(root)
    data = manual(root, OWN)
    keep(root)
    got = MS.pictures(root, data["items"])
    assert got["UM-01", 1] == {"image": root / MS.STORE / "UM-01_P01_S01.png", "marks": [[100, 700, 120, 40]]}
    assert got["UM-01", 1]["image"].read_bytes() == (d / "UM-01_P01_S01_before.png").read_bytes()
    assert found(root) == [] and EB.load_runs(root / EB.EVIDENCE) == []


def test_説明書向けの撮影が新しい回で落ちたら_前の写しを使わない(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    shoot(root)
    shoot(root, "2", "2028-02-16T11:00:00+09:00", fail=True)
    data = manual(root, OWN)
    keep(root)
    assert MS.pictures(root, data["items"]) == {}
    (lv, code, msg), = found(root)
    assert (lv, code) == ("warn", "OM10") and "UM-01_P01_S01" in msg


def test_説明書向けの写しも_画面の定義の違いと差し替えと無い番号は載せない(tmp_path):
    import manual_shots as MS
    root = project(tmp_path)
    d = shoot(root)
    data = manual(root, OWN)
    png(d / "UM-01_P01_S01_before.png", (1, 2, 3))
    keep(root)
    assert MS.pictures(root, data["items"]) == {} and [c for _, c, _ in found(root)] == ["OM10"]
    shoot(root, "2", "2028-02-16T11:00:00+09:00")
    keep(root)
    assert MS.pictures(root, data["items"]) != {}
    detail(root, fields=[])
    assert MS.pictures(root, data["items"]) == {} and "画面の定義が変わった" in found(root)[0][2]
    data = manual(root, {"screen": "SC-06", "shot": "UM-09_P01_S01"})
    assert [(lv, c) for lv, c, _ in found(root)] == [("warn", "OM11")]


def test_説明書向けの撮影の記録が無ければ_置き場所を知らせる(tmp_path):
    root = project(tmp_path)
    manual(root, OWN)
    (lv, code, msg), = found(root)
    assert (lv, code) == ("warn", "OM10") and "out/manual-shots" in msg


# ---------------------------------------------------------------- 利用者が読む文は です・ます
def style(root: pathlib.Path, **data) -> list[str]:
    put(root, MANUAL, {"items": [{"id": "UM-01", "name": "受注を登録する", "who": ["営業の担当"], "screens": ["SC-06", "SC-21"], "steps": data.pop("steps")}], **data})
    return [m for lv, c, _, m in OP.check(root) if c == "OM13" and lv == "warn"]


def test_手順と質問の答えが_です_ます_なら何も言わない(tmp_path):
    assert style(project(tmp_path), steps=[{"do": "「登録」を押します（F9 キー）", "expect": "番号が出ます。", "note": "必須の欄を入れてください。"},
                                          {"do": "書類を保管します", "expect": "—"}],
                 faq=[{"question": "取り消したい", "answer": "照会の画面から取り消せます。消した受注は戻せません"}]) == []


@pytest.mark.parametrize("data", [
    {"steps": [{"do": "登録を押す", "expect": "番号が出ます"}]},
    {"steps": [{"do": "登録を押します", "expect": "番号が出る"}]},
    {"steps": [{"do": "登録を押します", "expect": "番号が出ます", "note": "取り消しはできない。よく確かめます"}]},
    {"steps": [{"do": "登録を押します", "expect": "番号が出ます"}], "faq": [{"question": "取り消したい", "answer": "照会の画面から取り消す"}]},
])
def test_利用者が読む文が_である調なら知らせる(tmp_path, data):
    got = style(project(tmp_path), **data)
    assert len(got) == 1 and "です・ます" in got[0]


# ---------------------------------------------------------------- 文書（左に番号つきの文、右に画面）
NUMBERS = "❶❷❸❹❺❻❼❽❾❿⓫⓬⓭⓮⓯⓰⓱⓲⓳⓴"


def deck(root: pathlib.Path):
    rs = pytest.importorskip("render_slides")
    from pptx import Presentation
    keep(root)
    res = rs.render(root, root / "out/slides", ROOT / "templates/slides/o03.yaml", rs.build_template(root / "t.pptx"))
    prs = Presentation(res["path"])
    mine = [s for s in prs.slides if any(sh.has_text_frame and sh.text_frame.text.startswith("医療機関を登録する") for sh in s.shapes)]
    return rs, res, prs, mine


def pictures_of(slide):
    return [sh for sh in slide.shapes if sh.shape_type == 13]


def texts(slide):
    return "\n".join(sh.text_frame.text for sh in slide.shapes if sh.has_text_frame)


def steps_of(slide):
    """手順の文の段落のうち、番号で始まる物の (番号, 字の大きさ)。"""
    return [(p.runs[0].text.strip(), p.runs[1].font.size.pt) for sh in slide.shapes if sh.name == "手順の文"
            for p in sh.text_frame.paragraphs if p.runs and p.runs[0].text.strip() and p.runs[0].text.strip() in NUMBERS]


def numbers(slide):
    return [NUMBERS.index(n) + 1 for n, _ in steps_of(slide)]


def marks_of(slide):
    return {sh.name for sh in slide.shapes if sh.name.startswith("印")}


def inside(rs, prs, slide):
    p = pictures_of(slide)[0]
    assert p.left >= 0 and p.left + p.width <= prs.slide_width and p.top + p.height <= rs.FOOT_TOP
    assert p.width >= prs.slide_width * 0.6, "画面の字が読める大きさ"


def test_手順は番号つきの文で書き_右に写しと印を載せ_番号がそろう(tmp_path):
    root = project(tmp_path)
    d = capture(root, mark={"欄": Part((100, 100, 300, 40), "欄", "type"), "登録": Part((100, 700, 120, 40), "登録")})
    manual(root, GOOD[0], {**GOOD[1], "do": "「欄」に入力します", "mark": "欄", "note": "必須の欄があります"}, {**GOOD[1], "mark": "登録"}, {"screen": "SC-06"},
           {"do": "申請書を保管します", "expect": "—"})
    rs, res, prs, mine = deck(root)
    assert [len(pictures_of(s)) for s in mine] == [1, 1, 0], "同じ画面の写しの無い手順は前の頁に続け、画面の無い手順は文だけの頁"
    assert [pictures_of(s)[0].image.blob for s in mine[:2]] == [(d / n).read_bytes() for n in ("IT-01_P01_S01.png", "IT-01_P01_S02_before.png")]
    assert [numbers(s) for s in mine] == [[1], [2, 3, 4], [5]]
    assert not any(sh.has_table for s in mine for sh in s.shapes), "操作の説明は表にしない"
    assert "操作 1。動き 1。" in texts(mine[0]).replace("\v", "").replace("\n", "")
    assert "申請書を保管します。" in texts(mine[2]) and "—" not in texts(mine[2])
    assert "注意: 必須の欄があります" in texts(mine[1]).replace("\v", "")
    assert [f"（{k}/3）" in texts(s) for k, s in enumerate(mine, 1)] == [True] * 3
    assert marks_of(mine[1]) == {"印の枠 2", "印 2", "印の枠 3", "印 3"}
    assert "営業事務" in texts(mine[0]) and "医療機関マスタ登録" in texts(mine[0])
    pic = pictures_of(mine[1])[0]
    box = next(sh for sh in mine[1].shapes if sh.name == "印の枠 3")
    px = pic.width / 1280
    assert 0 <= pic.left + 100 * px - box.left <= 8 * px and 0 <= pic.top + 700 * px - box.top <= 8 * px, "枠は部品のすぐ外"
    assert box.width >= 120 * px and box.height >= 40 * px
    for s in mine[:2]:
        inside(rs, prs, s)
    assert rs.check_pptx(pathlib.Path(res["path"])) == []


def test_1つの画面に操作が10個あるときは_同じ画面をもう一度出して番号を続ける(tmp_path):
    root = project(tmp_path)
    capture(root, mark={str(i): Part((40 + i * 100, 300, 60, 30), f"項目{i}") for i in range(10)})
    data = manual(root, *[{**GOOD[1], "do": f"「項目{i}」を押します", "mark": str(i)} for i in range(10)])
    data["items"][0]["name"] = "医療機関を登録する（支払の条件と請求の宛先もあわせて決める場合の手順）"
    put(root, MANUAL, data)
    rs, res, prs, mine = deck(root)
    assert [numbers(s) for s in mine] == [[1, 2, 3, 4, 5, 6], [7, 8, 9, 10]]
    assert [len(pictures_of(s)) for s in mine] == [1, 1] and pictures_of(mine[0])[0].image.blob == pictures_of(mine[1])[0].image.blob
    assert marks_of(mine[1]) == {f"印{w} {n}" for n in (7, 8, 9, 10) for w in ("", "の枠")}
    assert {pt for s in mine for _, pt in steps_of(s)} == {14.0}, "字を小さくして詰めない"
    info = next(sh for sh in mine[0].shapes if sh.has_text_frame and "行う人" in sh.text_frame.text)
    assert info.top >= 914400, "長い題の時は、行う人と使う画面を題の横に置かない"
    for s in mine:
        inside(rs, prs, s)
    assert rs.check_pptx(pathlib.Path(res["path"])) == []


def test_使えない写しは載せず_文だけの頁にして知らせる(tmp_path):
    root = project(tmp_path)
    capture(root)
    manual(root, *GOOD)
    detail(root, fields=[])
    put(root, SCREENS, {"items": [{"id": "SC-06", "name": "医療機関の登録"}, {"id": "SC-21", "name": "一覧"}]})
    _, res, _, mine = deck(root)
    assert len(mine) == 1 and not pictures_of(mine[0]) and numbers(mine[0]) == [1, 2]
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


def test_画面の無い手順は_写しが無いと知らせない(tmp_path):
    root = project(tmp_path)
    capture(root)
    manual(root, GOOD[1], {"do": "申請書を保管します", "expect": "—"})
    assert found(root) == []


def test_客先の頁には_写しの番号と印の名前を出さない(tmp_path):
    import render
    put(tmp_path, MANUAL, {"shot_ng_words": ["見本支店"], "items": [{"id": "UM-01", "name": "登録する", "steps": [
        {"do": "押します", "expect": "出ます", "screen": "SC-06", "shot": "UM-01_P01_S01", "mark": "登録"}]}]})
    got = render.sources(tmp_path)[MANUAL]
    assert "shot_ng_words" not in got and got["items"][0]["steps"] == [{"do": "押します", "expect": "出ます", "screen": "SC-06"}]
