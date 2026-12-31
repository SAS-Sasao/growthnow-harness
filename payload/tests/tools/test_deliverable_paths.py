"""成果物の置き場所を 1 か所で決める道具（tools/deliverable_paths.py）の期待（backlog 123・113-2・111・121）。

期待は tests/tools/data/deliverable_paths_expected.yaml に手で書く（道具の出力から期待を作らない）。
まだ道具が持たない振る舞いは strict の xfail にする（通るようになったら xfail を外す）。

道具の関数（パスは全部 deliverables/ からの相対の文字列。d は目録の文書の項目）:
  stage_dir(d)・short_name(d)・doc_dir(d)・file_stem(d)・doc_file(d, ext)・item_file(d, 名前)
  review_dir(d)・review_file(d)・review_template(d)・legacy_paths(d) → {拡張子: パス}・legacy_item_dir(d)
  find_files(base, 文書 ID, ext=None) → [Path]・inboxes(root, 目録, 種類) → [Path]・tree(目録, テーラリング=None) → 行の文字列
  STAGES（工程の文字 → フォルダ名）・SUPPLEMENT・OTHER
"""
import importlib
import pathlib
import re
import unicodedata

import pytest
import relayout_case as C
import yaml

pytestmark = pytest.mark.listing   # 一覧への載せ忘れは push の前に見つける（目印の説明は tests/conftest.py）
CATALOG = yaml.safe_load(C.CATALOG.read_text(encoding="utf-8"))
DOCS = {d["id"]: d for d in CATALOG["documents"] if d.get("status") != "廃止"}
TABLE = yaml.safe_load((pathlib.Path(__file__).parent / "data/deliverable_paths_expected.yaml").read_text(encoding="utf-8"))["documents"]
SUBDIR = re.compile(r"^[0-9]{2}-[^/]+/(?:[0-9]{2}-[^/]+/|補足資料/)?DOC-[^/]+$")   # 設計とテストは工程の下に段のフォルダ。補足資料は 00-共通 の下
ILLEGAL = re.compile(r'[\\:*?"<>|#%;&\s\x00-\x1f]')

def dp():
    return importlib.import_module("deliverable_paths")


def join(*parts: str) -> str:
    return "/".join(p for p in parts if p)


# X01 は直下（前の構成と同じ）なので、表のテストからは除いて別に見る
ENTRIES = sorted(k for k, v in TABLE.items() if v["dir"])
FORMATS = [(k, e) for k in ENTRIES for e in TABLE[k]["formats"]]


# ---------------------------------------------------------------- 表そのもの（道具が無くても回る）
def test_表は目録の全部の文書を持ち_目録に無い_ID_は無い():
    assert set(TABLE) == set(DOCS), (sorted(set(DOCS) - set(TABLE)), sorted(set(TABLE) - set(DOCS)))


def test_表の形式は目録の_formats_か様式の種類():
    for did, d in DOCS.items():
        form = d.get("form") if isinstance(d.get("form"), dict) else None
        want = [str(form.get("kind") or "docx")] if form else list(d.get("formats") or ["html"])
        if d.get("builtin") in ("review", "evidence") or (d.get("each") and not d.get("parts")):   # P15・テストの成績書と、1 件 1 ファイルだけの文書
            want = []
        assert TABLE[did]["formats"] == want, (did, want)


# ---------------------------------------------------------------- 表との一致（全部の文書 × 全部の形式）
@pytest.mark.parametrize("did", ENTRIES)
def test_文書のディレクトリと名前(did):
    m, d, x = dp(), DOCS[did], TABLE[did]
    assert m.doc_dir(d) == x["dir"]
    assert m.file_stem(d) == x["stem"]


@pytest.mark.parametrize("did,ext", FORMATS, ids=[f"{k}-{e}" for k, e in FORMATS])
def test_文書の各形式のパス(did, ext):
    x = TABLE[did]
    assert dp().doc_file(DOCS[did], ext) == join(x["dir"], f"{x['stem']}.{ext}")


@pytest.mark.parametrize("did", ENTRIES)
def test_レビュー指摘表と雛形のパス(did):
    m, d, x = dp(), DOCS[did], TABLE[did]
    name = f"DOC-P15_レビュー指摘表_{x['stem'].lstrip('_')}.xlsx"
    assert m.review_dir(d) == join(x["dir"], "_レビュー")
    assert m.review_file(d) == join(x["dir"], "_レビュー", name)
    assert m.review_template(d) == join(x["dir"], "_レビュー", "雛形", name)


@pytest.mark.parametrize("did", ENTRIES)
def test_前の構成のパス(did):
    m, d, x = dp(), DOCS[did], TABLE[did]
    assert m.legacy_paths(d) == {e: f"{x['legacy']}.{e}" for e in x["formats"]}
    assert m.legacy_item_dir(d) == x.get("items", "")


def test_前の構成と新しい構成は_1_対_1():
    m = dp()
    pairs = [(old, m.doc_file(d, e)) for d in DOCS.values() if TABLE[d["id"]]["dir"] for e, old in m.legacy_paths(d).items()]
    assert len({o for o, _ in pairs}) == len(pairs) == len({n for _, n in pairs})
    assert all(o != n for o, n in pairs)


def test_成果物一覧は直下():
    d = DOCS["DOC-X01"]
    assert dp().doc_dir(d) == "" and dp().doc_file(d, "xlsx") == "DOC-X01_成果物一覧.xlsx"


def test_工程のフォルダは目録の_legend_folders_と同じ():
    m = dp()
    folders = CATALOG["legend"]["folders"]
    # フェーズに沿って分け、専用のフォルダは PJ 管理・共通と、移行・運用保守だけ（オーナー 2026-12-25「フェーズ準拠で分ける。PJ 管理系と共通だけは専用のディレクトリ」）
    assert folders == {"X": "00-共通", "P": "10-PJ管理", "R": "20-要件定義", "D": "30-設計", "T": "40-テスト", "B": "50-実装",
                       "migration": "60-移行", "operation": "70-運用保守", "supplement": "00-共通/補足資料", "other": "90-その他"}
    assert m.STAGES == {k: v for k, v in folders.items() if len(k) == 1}
    assert m.AREAS == {"migration": "60-移行", "operation": "70-運用保守"}
    assert (m.SUPPLEMENT, m.OTHER) == (folders["supplement"], folders["other"])
    assert CATALOG["legend"]["by_phase"] == {"要件定義": "R", "基本設計": "D", "詳細設計": "D", "実装": "B"}
    assert m.BY_PHASE == CATALOG["legend"]["by_phase"]
    assert m.REVIEW_SUMMARY_DIR == f"{m.doc_dir(DOCS['DOC-P15'])}/_集計"
    assert m.doc_dir({"id": "DOC-Z01", "file_name": "知らない工程"}) == "90-その他/DOC-Z01_知らない工程"


# ---------------------------------------------------------------- 段のフォルダ（設計は基本設計と詳細設計、テストはテストの段。オーナー 2026-12-25）
LEVELS = {   # 目録の legend.subfolders（手で書いた期待）
    "D": {"by": "phase", "folders": {"基本設計": "31-基本設計", "詳細設計": "32-詳細設計"}},
    "T": {"by": "test_level", "folders": {"テスト計画": "40-テスト計画", "単体テスト": "41-単体テスト", "内部結合テスト": "42-内部結合テスト",
                                         "外部結合テスト": "43-外部結合テスト", "総合テスト": "44-総合テスト", "受入テスト": "45-受入テスト",
                                         "移行テスト": "46-移行テスト"}},
}


def test_段のフォルダは目録の_legend_subfolders_と同じ():
    m = dp()
    assert {k: {"by": v["by"], "folders": v["folders"]} for k, v in CATALOG["legend"]["subfolders"].items()} == LEVELS
    assert m.LEVELS == {k: (v["by"], v["folders"]) for k, v in LEVELS.items()}


def test_段のフォルダの番号は工程のフォルダの十の位に続く():
    for letter, v in LEVELS.items():
        head = dp().STAGES[letter][0]
        assert all(re.fullmatch(rf"{head}[0-9]-[^/]+", x) for x in v["folders"].values()), v
        assert len(set(v["folders"].values())) == len(v["folders"])


def test_V_字の対はフェーズの原本の_pairs_with_だけに持ち_段のフォルダの表には持たない():
    """テストの段と、それが確かめる左の工程（要件定義 ↔ 総合・受入、基本設計 ↔ 外部結合、詳細設計 ↔ 内部結合、実装 ↔ 単体）。
    対を 2 か所に持つとずれる（独立レビュー 13）。原本は目録の legend.phases の parts の pairs_with（tools/wbs_phases.py）。"""
    import wbs_phases
    assert "pairs" not in CATALOG["legend"]["subfolders"]["T"]
    pairs = {p["name"]: p["pairs_with"] for p in wbs_phases.load_phases() if p.get("pairs_with")}
    assert pairs == {"単体テスト": "実装", "内部結合テスト": "詳細設計", "外部結合テスト": "基本設計", "総合テスト": "要件定義", "受入テスト": "要件定義"}


@pytest.mark.parametrize("did", sorted(k for k in DOCS if re.match(r"DOC-[DT]\d", k) and not DOCS[k].get("per_level")))   # 段ごとに 1 ファイルの文書は別の試験
def test_設計とテストの文書は段のフォルダの下(did):
    """入る段は目録の項目で決まる（設計は phase、テストは test_level）。道具は文書ごとの入り先を文字で持たない。"""
    m, d = dp(), DOCS[did]
    letter = did[4]
    key, folders = m.LEVELS[letter]
    assert d.get(key) in folders, (did, key, d.get(key))
    assert m.level_dir(d) == folders[d[key]]
    assert m.doc_dir(d) == f"{m.STAGES[letter]}/{folders[d[key]]}/{m.dir_name(d)}"


def test_段の項目が無い文書と_ほかの工程の文書は段のフォルダを持たない():
    m = dp()
    assert m.level_dir({"id": "DOC-D99", "file_name": "知らない"}) == ""
    assert m.doc_dir({"id": "DOC-D99", "file_name": "知らない"}) == "30-設計/DOC-D99_知らない"
    assert m.level_dir(DOCS["DOC-R01"]) == "" and m.level_dir(DOCS["DOC-X01"]) == ""
    assert m.level_dir({**DOCS["DOC-D01"], "supplement": True}) == ""


def test_テストの段のフォルダと成績書の出し先は段の名前から引く():
    m = dp()
    assert m.test_level_dir("外部結合テスト") == "40-テスト/43-外部結合テスト"
    assert m.evidence_dir("単体テスト") == "out/evidence/成績書/41-単体テスト"
    assert m.evidence_dir("内部結合テスト") == "out/evidence/成績書/42-内部結合テスト"
    with pytest.raises(KeyError):
        m.test_level_dir("結合テスト")


def test_前の構成_段のフォルダの前_の文書のディレクトリ():
    """2026-12-25 までの構成（工程のフォルダの直下に文書のフォルダ）。名前を変えた文書（目録の former_file_name）は前の名前。"""
    m = dp()
    assert m.flat_dir(DOCS["DOC-D11"]) == "30-設計/DOC-D11_機能一覧"
    assert m.flat_dir(DOCS["DOC-T03"]) == "40-テスト/DOC-T03_結合テスト仕様書"
    assert m.flat_dir(DOCS["DOC-R01"]) == ""   # 段のフォルダを持たない文書は移さない
    assert DOCS["DOC-T03"]["former_file_name"] == "結合テスト仕様書"


# ---------------------------------------------------------------- 1 件 1 ファイル（each）
ITEMS = [("DOC-D03", "BP-01_受注"), ("DOC-D03", "共通"), ("DOC-D03", "BP-07-1_返品の受付"), ("DOC-D21", "FN-001_受注登録"),
         ("DOC-D22", "BT-01_倉庫との連携"), ("DOC-D23", "SC-01_受注登録"), ("DOC-D24", "RP-01_納品書"), ("DOC-D25", "IF-01_出荷指示"),
         ("DOC-D26", "EN-001_受注"), ("DOC-D27", "MT-01_移行ツール"), ("DOC-T04", "FN-001_受注登録"), ("DOC-R05", "BP-01_受注")]


@pytest.mark.parametrize("did,name", ITEMS)
def test_1_件_1_ファイルは文書のディレクトリに置く(did, name):
    assert dp().item_file(DOCS[did], name) == f"{TABLE[did]['dir']}/{name}.xlsx"


def test_設計の道具の個別の設計書のパス(tmp_path):
    """design_books.Model.item_file（render が一覧からのリンクに使う）も同じ場所を指す。"""
    import design_books as DB
    root = C.make(tmp_path)
    m = DB.Model(root, CATALOG, {"business": "main"})
    assert m.item_file("functions", "FN-001") == "30-設計/32-詳細設計/DOC-D21_機能詳細設計書/FN-001_受注登録.xlsx"


def test_使えない字は名前から除く():
    m = dp()
    assert m.short_name({"file_name": "C#の 入出庫&在庫;100%."}) == "Cの入出庫在庫100"
    assert m.short_name({"name": "基本設計書（業務ごと）"}) == "基本設計書"
    assert m.short_name({"each": {"folder": "基本設計書"}, "file_name": "基本設計書_業務の一覧"}) == "基本設計書"
    assert m.doc_dir({"id": "DOC-R01", "file_name": unicodedata.normalize("NFD", "データ")}) == "20-要件定義/DOC-R01_データ"


# ---------------------------------------------------------------- サブシステム別の版・Pages に出さない文書
ARCH = """
subsystems:
  - {id: SS-01, name: 受注, label: 受注, processes: [BP-01]}
  - {id: SS-02, name: 請求, label: 請求, processes: [BP-02]}
"""


def test_サブシステム別の版は元の文書のディレクトリに置く(tmp_path):
    import subsystems as SS
    root = C.make(tmp_path, {"docs/01-requirements/03-system/architecture.yaml": ARCH})
    cat, _, _ = SS.expand(CATALOG, {}, SS.load(root))
    got = {d["id"]: dp().doc_file(d, "html") for d in cat["documents"] if d["id"].startswith("DOC-R02")}
    base = "20-要件定義/DOC-R02_システム要件定義書"
    assert got == {"DOC-R02": f"{base}/DOC-R02_システム要件定義書_全体.html",
                   "DOC-R02-SS01": f"{base}/DOC-R02-SS01_システム要件定義書_受注.html",
                   "DOC-R02-SS02": f"{base}/DOC-R02-SS02_システム要件定義書_請求.html"}


def test_インフラの文書は目録の_phase_の工程に置き_移行の計画と手順は移行のフォルダ():
    """工程の文字に専用のフォルダを持たない文書（I）は phase の工程（段も phase）。目録の folder で専用のフォルダを選ぶ（オーナー 2026-12-25）。"""
    m = dp()
    assert m.doc_dir(DOCS["DOC-I01"]) == "20-要件定義/DOC-I01_インフラ方針書"
    assert [m.doc_dir(DOCS[x]).rsplit("/", 1)[0] for x in ("DOC-I02", "DOC-I11", "DOC-I12")] == ["30-設計/31-基本設計"] * 3
    assert [DOCS[x].get("folder") for x in ("DOC-P03", "DOC-P06")] == ["migration", "migration"]
    assert m.doc_dir(DOCS["DOC-P03"]) == "60-移行/DOC-P03_移行計画書"
    assert not any(m.doc_dir(d).startswith(("60-インフラ", "99-補足資料")) for d in DOCS.values())
    assert [k for k, d in DOCS.items() if m.doc_dir(d).startswith("70-運用保守")] == ["DOC-O01", "DOC-O02", "DOC-O03", "DOC-O11"]
    assert m.doc_dir({"id": "DOC-I50", "file_name": "段の無いインフラ"}) == "90-その他/DOC-I50_段の無いインフラ"


def test_補足資料は共通の下_台帳の様式は_PJ_管理():
    m = dp()
    for did in ("DOC-R00-DS", "DOC-P01-DS", "DOC-P02-DS"):
        assert m.doc_dir(DOCS[did]) == f"00-共通/補足資料/{TABLE[did]['stem']}"
    for did in ("DOC-P12-DS", "DOC-P13-DS"):
        assert m.doc_dir(DOCS[did]).startswith("10-PJ管理/")


def test_Pages_に出さない文書はファイル名にだけ下線を付ける():
    m = dp()
    hidden = {**DOCS["DOC-P03"], "pages": "出さない"}
    assert m.doc_file(hidden, "html") == "60-移行/DOC-P03_移行計画書/_DOC-P03_移行計画書.html"
    assert m.doc_file(DOCS["DOC-P03"], "html") == "60-移行/DOC-P03_移行計画書/DOC-P03_移行計画書.html"
    p90 = {**DOCS["DOC-P90"], "pages": "出す"}   # 社内向けは「出す」にしても出さない（2026-12-22 の決定）
    assert m.doc_file(p90, "pptx") == "10-PJ管理/DOC-P90_見積内訳_社内用/_DOC-P90_見積内訳_社内用.pptx"


def test_P15_は集計のディレクトリだけを持つ():
    m = dp()
    assert m.doc_dir(DOCS["DOC-P15"]) == "10-PJ管理/DOC-P15_レビュー指摘表"


def test_目録のファイル名に様式の名前を含まない():
    assert [d["id"] for d in DOCS.values() if "様式" in str(d.get("file_name"))] == []


# ---------------------------------------------------------------- 名前の安全と長さ
def all_paths(m) -> list[str]:
    out = []
    for d in DOCS.values():
        x = TABLE[d["id"]]
        out += [m.doc_file(d, e) for e in x["formats"]]
        if x["dir"]:
            out += [m.review_file(d), m.review_template(d)]
    return out


def test_全部のパスは_OS_と共有の場で使える名前():
    m = dp()
    paths = all_paths(m)
    for p in paths:
        assert unicodedata.normalize("NFC", p) == p, p
        for part in p.split("/"):
            assert not ILLEGAL.search(part), p
            assert not part.endswith(".") and "_vti_" not in part and not part.startswith("~$"), p
    assert len({unicodedata.normalize("NFC", p).casefold() for p in paths}) == len(paths)
    dirs = [m.doc_dir(d) for d in DOCS.values() if TABLE[d["id"]]["dir"]]
    assert all(SUBDIR.match(x) and not x.split("/")[-1].startswith("_") for x in dirs), dirs


# 試しの案件（2026-12-23）でいちばん長い 1 件 1 ファイルの名前
LONGEST_ITEM = "FN-017_出荷実績データ（ロット番号・シリアル番号・使用期限）"


def test_パスの長さは_120_字以内():
    """Windows の 260 字から、共有の場の同期のフォルダの分を引いた残り（見込み。実際の深さは確かめていない）。"""
    m = dp()
    paths = all_paths(m) + [m.item_file(d, LONGEST_ITEM) for d in DOCS.values() if d.get("each")]
    longest = max(paths, key=len)
    assert longest.startswith(("00-共通/", "10-PJ管理/", "20-要件定義/", "30-設計/", "40-テスト/", "60-移行/"))
    assert len(longest) <= 120, (len(longest), longest)


# ---------------------------------------------------------------- ファイルを探す・受け口
def test_ID_で探すときはファイルだけを拾う(tmp_path):
    d = tmp_path / "20-要件定義/DOC-R01_業務要件定義書"
    (d / "_レビュー").mkdir(parents=True)
    (d / "DOC-R01_業務要件定義書.html").write_text("", encoding="utf-8")
    (d / "_レビュー/DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx").write_text("", encoding="utf-8")
    (tmp_path / "DOC-R01_フォルダ").mkdir()
    nfd = unicodedata.normalize("NFD", "DOC-R01_データの直し.pptx")
    (tmp_path / nfd).write_text("", encoding="utf-8")
    got = sorted(unicodedata.normalize("NFC", p.name) for p in dp().find_files(tmp_path, "DOC-R01"))
    assert got == ["DOC-R01_データの直し.pptx", "DOC-R01_業務要件定義書.html"]
    assert [p.name for p in dp().find_files(tmp_path, "DOC-R01", "html")] == ["DOC-R01_業務要件定義書.html"]


@pytest.mark.parametrize("kind", ["", "minutes", "inquiries", "review", "wbs"])
def test_受け口は全体の_incoming_を読む(tmp_path, kind):
    root = C.make(tmp_path)
    want = root / "deliverables/_incoming" / kind
    assert want in dp().inboxes(root, CATALOG, kind)


@pytest.mark.xfail(strict=True, reason="backlog 123（定義の 2 章の D）: PR-4 で通す")
def test_受け口は文書のディレクトリの_取込_も読む(tmp_path):
    root = C.make(tmp_path)
    got = dp().inboxes(root, CATALOG, "")
    assert root / "deliverables/20-要件定義/DOC-R01_業務要件定義書/_取込" in got
    assert root / "deliverables/30-設計/31-基本設計/DOC-D11_機能一覧/_取込" in got
    assert root / "deliverables/_incoming" in got


@pytest.mark.xfail(strict=True, reason="backlog 121: PR-6 で通す")
def test_フォルダの木は作らない文書を含まない():
    text = "\n".join(dp().tree(CATALOG, {"items": [{"doc": "DOC-D01", "create": "作成しない"}]}))
    assert "10-PJ管理" in text and "DOC-R01_業務要件定義書" in text and "DOC-D01_方式設計書" not in text


def test_置き場所を差し替えると_設計の道具と_WBS_の道具が付いてくる(tmp_path, monkeypatch):
    """design_books と wbs_sheet はパスを自分で組み立てない（切り替えは deliverable_paths の中だけで済む）。"""
    import design_books as DB
    import wbs_sheet as W
    m = dp()
    monkeypatch.setattr(m, "doc_dir", lambda d: f"new/{d['id']}")
    monkeypatch.setattr(m, "item_file", lambda d, name, base=None: m.join(m.doc_dir(d) if base is None else base, f"{name}.xlsx"))
    model = DB.Model(C.make(tmp_path), CATALOG, {"business": "main"})
    assert model.item_file("functions", "FN-001") == "new/DOC-D21/FN-001_受注登録.xlsx"
    base = tmp_path / "out"
    docs = W.catalog_docs(CATALOG)
    for it, rel in (({"doc": "DOC-D21", "target": "FN-001"}, "new/DOC-D21/FN-001.xlsx"),
                    ({"doc": "DOC-R01"}, f"new/DOC-R01/{m.file_stem(DOCS['DOC-R01'])}.html")):
        ref = W.deliverable_ref(it, docs)
        assert W.files_of(ref)[0].startswith(f"{m.OUT}/new/{it['doc']}")
        assert not W.has_file(base, ref)
        (base / rel).parent.mkdir(parents=True, exist_ok=True)
        (base / rel).write_text("x", encoding="utf-8")
        assert W.has_file(base, ref), rel


# 配る雛形の中身の確かめ。案件は自分の原本や設定を書き換えるので、汎用版でだけ行う
GENERIC = pytest.mark.skipif(not (pathlib.Path(__file__).resolve().parents[2].parent / "bin/sync_projects.py").exists(), reason="汎用版のリポジトリでだけ確認する")


@GENERIC
def test_案件の様式の手引きに_段を決める項目_phase_と_test_level_を書く():
    """案件が足した設計とテストの文書に phase・test_level が無いと段が決まらず工程の直下に置く（独立レビュー 9）。"""
    text = (pathlib.Path(__file__).resolve().parents[2] / "docs/templates/README.md").read_text(encoding="utf-8")
    assert "phase" in text and "test_level" in text and "段が決まらない" in text
