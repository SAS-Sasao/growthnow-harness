"""成果物のディレクトリの組み替え（backlog 123）のテストで使う小さな案件。

要件定義（サブシステム別の版・非機能要求グレード・問合せ）・設計（業務ごと・機能ごと・画面ごと・テーブルごとの 1 件 1 ファイル）・
単体テスト・補足資料（公的な様式）・社内向けの見積内訳・台帳（課題・リスク）の原本を持つ。
他のテストの原本を借りると、そのテストを直したときに期待する木が変わるので、ここに 1 組を持つ。
"""
import pathlib
import re
import textwrap

PAYLOAD = pathlib.Path(__file__).resolve().parents[2]
REQ = "docs/01-requirements"
DES = "docs/02-design"
CATALOG = PAYLOAD / "docs/documents.yaml"
LISTS = pathlib.Path(__file__).with_name("fixtures") / "lists.yaml"   # 配る既定の一覧の写し。案件の docs/lists.yaml は読まない
TODAY = "2026-12-23"

SOURCES = {
    "project.yaml": "project: {name: 試しの案件, customer: 発注元 A, business: main}\n",
    f"{REQ}/02-business/stakeholders.yaml": """
        meta: {title: ステークホルダー}
        items:
          - {id: SH-01, role: 営業事務, label: 営業事務}
          - {id: SH-02, role: 経理の課長, label: 経理の課長}
          - {id: SH-03, role: 開発側の PM, label: 開発側の PM}
    """,
    f"{REQ}/02-business/business-requirements.yaml": """
        meta: {title: 業務要件, renders_to: [{doc: DOC-R01, part: "3"}]}
        processes:
          - {id: BP-01, name: 受注}
          - {id: BP-02, name: 請求}
        items:
          - {id: BR-001, process: BP-01, problem: 受注の登録に時間がかかる}
          - {id: BR-002, process: BP-02, problem: 請求の締めが遅い}
    """,
    f"{REQ}/03-system/functional-requirements.yaml": """
        meta: {title: 機能要件, renders_to: [{doc: DOC-R02, part: "2"}, {doc: DOC-R02, part: "2.1"}]}
        items:
          - {id: FN-001, name: 受注登録, kind: 機能, br: [BR-001], inquiry: [INQ-001], subsystem: SS-01, roles: [営業事務]}
          - {id: FN-002, name: 請求書発行, kind: 機能, br: [BR-002], subsystem: SS-02}
        screens:
          - {id: SC-01, name: 受注登録, type: 登録・更新, users: [営業事務], functions: [FN-001], bp: [BP-01], subsystem: SS-01}
    """,
    f"{REQ}/03-system/architecture.yaml": """
        meta: {title: アーキテクチャ, renders_to: [{doc: DOC-R02, part: "4"}]}
        subsystems:
          - {id: SS-01, name: 受注, label: 受注, scope: 受注登録まで, owner: 受注のチーム, processes: [BP-01]}
          - {id: SS-02, name: 請求, label: 請求, scope: 請求書発行まで, owner: 請求のチーム, processes: [BP-02]}
        items:
          - {id: AR-01, layer: アプリ, choice: 1 つの Web のアプリ}
    """,
    f"{REQ}/03-system/nonfunctional-requirements.yaml": """
        meta: {title: 非機能要件, renders_to: [{doc: DOC-R02, part: "3"}]}
        items:
          - {id: NF-01, category: 可用性, requirement: 利用時間, target: 平日 7 時〜22 時, measure: 月ごと, grade: {id: A.1.1.1, level: 2}}
    """,
    f"{REQ}/shared/inquiries.yaml": """
        meta: {title: 問合せ一覧, renders_to: [{doc: DOC-P11, part: "1"}, {doc: DOC-R02, part: "7"}]}
        items:
          - {id: INQ-001, question: 受注の締めは何時か, status: 回答待ち, blocks: [FN-001], stage: 要件, due: TBD}
    """,
    f"{REQ}/04-plan/plan.yaml": """
        purpose: [{rfp: RFP-001, text: 受注から請求をつなぐ, measure: TBD}]
        team: [{role: 開発側の PM, who: SH-03, duty: 計画}]
        schedule:
          - {wbs: "1", task: 要件定義, start: "2027-01-10", end: "2027-03-31"}
          - {wbs: "2", task: 設計, start: TBD, end: TBD}
    """,
    f"{REQ}/04-plan/risks.yaml": """
        meta: {title: 課題・リスク, renders_to: [{doc: DOC-P01, part: "5"}]}
        items:
          - {id: RK-01, kind: リスク, text: 与信の扱いが決まらない, impact: 中, likelihood: 高, response: 先に決める, owner: SH-01, due: TBD}
          - {id: RK-02, kind: 課題, text: 締め日が決まっていない, impact: 高, likelihood: 中, response: 問い合わせる, owner: SH-01, due: TBD}
    """,
    f"{REQ}/04-plan/estimate.yaml": """
        meta: {title: 見積もり, renders_to: [{doc: DOC-P01, part: "3"}]}
        method: {unit: 人日, status: 案, day_rate: 60000}
        items:
          - {id: ES-01, wbs: "1", effort_days: 10, basis: 試し}
    """,
    f"{DES}/01-functions/functions.yaml": """
        meta: {title: 機能一覧, renders_to: [{doc: DOC-D11, part: "1"}]}
        items:
          - {id: FN-001, name: 受注登録, input: [数量], process: [受注を作る], output: [受注番号], screens: [SC-01]}
    """,
    f"{DES}/02-screens/screens.yaml": """
        meta: {title: 画面一覧, renders_to: [{doc: DOC-D13, part: "2"}]}
        items:
          - {id: SC-01, name: 受注登録, fn: [FN-001], roles: [SH-01]}
    """,
    "specs/design/main/entities/EN-001.yaml": """
        id: EN-001
        name: 受注
        table: orders
        attributes:
          - {name: 受注番号, column: order_no, type: string(20), pk: true}
    """,
    "specs/unit/main/order.yaml": """
        items:
          - {id: UT-001, target: {module: MD-01, function: check}, fn: [FN-001], technique: 境界値, input: {数量: 1}, expected: 確定}
    """,
}


def make(tmp: pathlib.Path, sources: dict[str, str] = SOURCES) -> pathlib.Path:
    """原本と目録・選択肢を持つ案件を tmp に作る。"""
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    for src in (CATALOG, LISTS):
        (tmp / "docs" / src.name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    for rel, body in sources.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body).lstrip("\n"), encoding="utf-8")
    return tmp


def tree(base: pathlib.Path) -> list[str]:
    """base の下の全部のファイル（base からの相対パス）。"""
    return sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file())


# ---------------------------------------------------------------- 前の構成の案件（移し替えのテストの土台）
# 前の構成（英語の工程のフォルダ・10-pm/_review）で render が出していたファイル → 新しい構成の置き場所。
# 構成を切り替えた後は render が前の構成を作れないので、ここに固定して持つ。移し替えは中身を変えずに移すので、中身は仮でよい
# （取り込んだ台帳と雛形は、集計が読むので本物の Excel にする）。
_P, _R, _D = "10-PJ管理", "20-要件定義", "30-設計"
_BD, _DD, _UT = f"{_D}/31-基本設計", f"{_D}/32-詳細設計", "40-テスト/41-単体テスト"   # 段のフォルダ（2026-12-25）
_RV = "DOC-P15_レビュー指摘表_"
_R02 = f"{_R}/DOC-R02_システム要件定義書"
MOVES: dict[str, str] = {}


def _files(old_dir: str, new_dir: str, stem: str, exts: str, new_stem: str = "") -> None:
    for e in exts.split():
        MOVES[f"{old_dir}/{stem}.{e}"] = f"{new_dir}/{new_stem or stem}.{e}"


_files("00-common", "00-共通/DOC-X04_成果物定義書", "DOC-X04_成果物定義書", "pptx")
_files("10-pm", f"{_P}/DOC-P01_PJ計画書", "DOC-P01_PJ計画書", "html pptx xlsx")
_files("10-pm", f"{_P}/DOC-P11_問合せ一覧", "DOC-P11_問合せ一覧", "html xlsx")
_files("10-pm", f"{_P}/DOC-P12-DS_課題管理簿", "DOC-P12-DS_課題管理簿_デジタル庁様式", "xlsx", "DOC-P12-DS_課題管理簿")
_files("10-pm", f"{_P}/DOC-P13-DS_リスク管理簿", "DOC-P13-DS_リスク管理簿_デジタル庁様式", "xlsx", "DOC-P13-DS_リスク管理簿")
_files("10-pm", f"{_P}/DOC-P90_見積内訳_社内用", "_DOC-P90_見積内訳_社内用", "pptx")
_files("20-requirements", f"{_R}/DOC-R01_業務要件定義書", "DOC-R01_業務要件定義書", "html pptx xlsx")
_files("20-requirements", _R02, "DOC-R02-SS01_システム要件定義書_受注", "html pptx xlsx")
_files("20-requirements", _R02, "DOC-R02-SS02_システム要件定義書_請求", "html pptx xlsx")
_files("20-requirements", _R02, "DOC-R02_システム要件定義書_全体", "html pptx")
_files("20-requirements", f"{_R}/DOC-R11-IPA_非機能要求グレード活用シート", "DOC-R11-IPA_非機能要求グレード活用シート_IPA様式", "xlsx",
       "DOC-R11-IPA_非機能要求グレード活用シート")
_files("20-requirements", f"{_R}/DOC-R12_ステークホルダー一覧", "DOC-R12_ステークホルダー一覧", "xlsx")
for _id, _name, _ext, _lv in [("D02", "モジュール設計書", "html", _DD), ("D11", "機能一覧", "html xlsx", _BD),
                              ("D13", "画面一覧", "html xlsx", _BD), ("D17", "エンティティ一覧", "html xlsx", _BD),
                              ("D18", "CRUDマトリックス", "html", _BD), ("D19", "テーブル一覧", "html xlsx", _DD),
                              ("D10", "データ移行の対応表", "html", _BD)]:
    _files("30-design", f"{_lv}/DOC-{_id}_{_name}", f"DOC-{_id}_{_name}", _ext)
_files("30-design", f"{_BD}/DOC-D03_基本設計書", "DOC-D03_基本設計書_業務の一覧", "html")
_files("30-design/テーブル定義書", f"{_DD}/DOC-D26_テーブル定義書", "EN-001_受注", "xlsx")
_files("30-design/基本設計書", f"{_BD}/DOC-D03_基本設計書", "BP-01_受注", "xlsx")
_files("30-design/機能詳細設計書", f"{_DD}/DOC-D21_機能詳細設計書", "FN-001_受注登録", "xlsx")
_files("30-design/画面詳細設計書", f"{_DD}/DOC-D23_画面詳細設計書", "SC-01_受注登録", "xlsx")
_files("40-test/単体テスト仕様書", f"{_UT}/DOC-T04_単体テスト仕様書", "FN-001_受注登録", "xlsx")
for _id, _name, _ext in [("P01-DS", "PJ計画書", "docx"), ("P02-DS", "WBS", "xlsx"), ("R00-DS", "要件定義書", "docx")]:
    _files("99-補足資料", f"00-共通/補足資料/DOC-{_id}_{_name}", f"DOC-{_id}_{_name}_デジタル庁様式", _ext, f"DOC-{_id}_{_name}")
# インフラの文書は目録の phase の工程、移行の計画と手順は移行のフォルダ（オーナー 2026-12-25「フェーズ準拠で分ける」）
_files("60-infra", f"{_R}/DOC-I01_インフラ方針書", "DOC-I01_インフラ方針書", "html pptx")
_files("60-infra", f"{_BD}/DOC-I02_インフラ設計書", "DOC-I02_インフラ設計書", "html pptx")
_files("60-infra", f"{_BD}/DOC-I11_環境一覧", "DOC-I11_環境一覧", "xlsx")
_files("10-pm", "60-移行/DOC-P03_移行計画書", "DOC-P03_移行計画書", "html pptx")
_files("10-pm", "60-移行/DOC-P06_移行手順書", "DOC-P06_移行手順書", "xlsx html")
# 上の 5 文書は、この案件の原本（SOURCES）に元が無いので render は作らない。移し替えは中身を見ないので、移す土台にだけ使う
NOT_BUILT = (f"{_R}/DOC-I01_", f"{_BD}/DOC-I02_", f"{_BD}/DOC-I11_", "60-移行/")
TEMPLATES = {   # 雛形（文書のファイル名 → 文書のディレクトリ）
    "DOC-D03_基本設計書_業務の一覧": f"{_BD}/DOC-D03_基本設計書", "DOC-D10_データ移行の対応表": f"{_BD}/DOC-D10_データ移行の対応表",
    "DOC-D11_機能一覧": f"{_BD}/DOC-D11_機能一覧", "DOC-D13_画面一覧": f"{_BD}/DOC-D13_画面一覧",
    "DOC-D17_エンティティ一覧": f"{_BD}/DOC-D17_エンティティ一覧", "DOC-D18_CRUDマトリックス": f"{_BD}/DOC-D18_CRUDマトリックス",
    "DOC-P01_PJ計画書": f"{_P}/DOC-P01_PJ計画書", "DOC-R01_業務要件定義書": f"{_R}/DOC-R01_業務要件定義書",
    "DOC-I02_インフラ設計書": f"{_BD}/DOC-I02_インフラ設計書", "DOC-P03_移行計画書": "60-移行/DOC-P03_移行計画書",
    "DOC-R02_システム要件定義書_全体": _R02, "DOC-R12_ステークホルダー一覧": f"{_R}/DOC-R12_ステークホルダー一覧"}
for _stem, _dir in TEMPLATES.items():
    MOVES[f"10-pm/_review/雛形/{_RV}{_stem}.xlsx"] = f"{_dir}/_レビュー/雛形/{_RV}{_stem}.xlsx"
    MOVES[f"10-pm/_review/雛形/_{_RV}社内_{_stem}.xlsx"] = f"{_dir}/_レビュー/雛形/_{_RV}社内_{_stem}.xlsx"   # 社内のレビューの台帳
RECEIVED = ["DOC-R01_業務要件定義書", "DOC-R12_ステークホルダー一覧"]   # 取り込んだ台帳を置く文書
for _stem in RECEIVED:
    MOVES[f"10-pm/_review/取り込んだ台帳/{_RV}{_stem}.xlsx"] = f"{TEMPLATES[_stem]}/_レビュー/{_RV}{_stem}.xlsx"
    MOVES[f"10-pm/_review/取り込んだ台帳/_{_RV}社内_{_stem}.xlsx"] = f"{TEMPLATES[_stem]}/_レビュー/_{_RV}社内_{_stem}.xlsx"
_SUM = f"{_P}/DOC-P15_レビュー指摘表/_集計"
MOVES["10-pm/_review/DOC-P15_レビュー指摘の集計.xlsx"] = f"{_SUM}/DOC-P15_レビュー指摘の集計.xlsx"
MOVES["10-pm/_review/_DOC-P15_内部レビューの集計_社内.xlsx"] = f"{_SUM}/_DOC-P15_内部レビューの集計_社内.xlsx"
MOVES["10-pm/_review/README.md"] = f"{_SUM}/README.md"
# 前の構成（0.8.0 より前）には無く、移し替えの後に render が初めて作る文書（移す元が無い）
NEW = ["00-共通/DOC-X05_案件概要/_DOC-X05_案件概要.html"]
# 内部結合テスト仕様書の 4 章「機能のつながりとの対応」は画面と機能の原本から作るので、結合テストの原本が無い案件でも html を作る。
# 章の行が 1 つも無いので Excel は作らない（design_books.list_book）。レビュー指摘表の雛形は文書ごとに置く
_T03_NEW_DIR = "40-テスト/42-内部結合テスト/DOC-T03_内部結合テスト仕様書"
NEW += [f"{_T03_NEW_DIR}/DOC-T03_内部結合テスト仕様書.html",
        f"{_T03_NEW_DIR}/_レビュー/雛形/DOC-P15_レビュー指摘表_DOC-T03_内部結合テスト仕様書.xlsx",
        f"{_T03_NEW_DIR}/_レビュー/雛形/_DOC-P15_レビュー指摘表_社内_DOC-T03_内部結合テスト仕様書.xlsx"]
STAYS = ["DOC-X01_成果物一覧.xlsx", "_trace.html", "assets/doc.css", "assets/doc.js", "index.html",
         "_incoming/minutes/2027-01-01_定例.md", "_incoming/done/20270101-000000/plan.md"]


# 0.7.4 で作り直した案件は、前の構成のフォルダに、様式の名前を外した名前のファイルを持つ
MOVES_074 = {re.sub(r"_(?:デジタル庁|IPA)様式(?=\.[a-z]+$)", "", k): v for k, v in MOVES.items()}


# ---------------------------------------------------------------- 1 つ前の構成（0.8。工程のフォルダの直下に文書のフォルダ）
# 前のパス → 新しいパス。設計とテストの文書のフォルダが、段のフォルダ（31-基本設計・41-単体テスト …）の下に 1 段下がる。
# インフラの文書は 60-インフラ から phase の工程へ、補足資料は 99-補足資料 から 00-共通/補足資料 へ、移行の計画と手順は 10-PJ管理 から 60-移行 へ。
# 結合テスト仕様書（DOC-T03）は内部結合テスト仕様書に名前が変わるので、ファイルとレビュー指摘表の名前も変わる。
_LEVEL = re.compile(r"^(30-設計|40-テスト)/[0-9]{2}-[^/]+/")


def v08(path: str) -> str:
    """今の置き場所 → 1 つ前の構成（0.8）の置き場所。"""
    p = _LEVEL.sub(r"\1/", path)
    p = re.sub(r"^00-共通/補足資料/", "99-補足資料/", p)
    p = re.sub(r"^(?:20-要件定義|30-設計)/(DOC-I)", r"60-インフラ/\1", p)
    return re.sub(r"^60-移行/", "10-PJ管理/", p)


MOVES_FLAT = {v08(v): v for v in MOVES.values() if v08(v) != v}
_T03, _T03_NEW = "40-テスト/DOC-T03_結合テスト仕様書", "40-テスト/42-内部結合テスト/DOC-T03_内部結合テスト仕様書"
for _e in ("html", "xlsx"):
    MOVES_FLAT[f"{_T03}/DOC-T03_結合テスト仕様書.{_e}"] = f"{_T03_NEW}/DOC-T03_内部結合テスト仕様書.{_e}"
for _pre in (_RV, f"_{_RV}社内_"):
    MOVES_FLAT[f"{_T03}/_レビュー/{_pre}DOC-T03_結合テスト仕様書.xlsx"] = f"{_T03_NEW}/_レビュー/{_pre}DOC-T03_内部結合テスト仕様書.xlsx"
    MOVES_FLAT[f"{_T03}/_レビュー/雛形/{_pre}DOC-T03_結合テスト仕様書.xlsx"] = f"{_T03_NEW}/_レビュー/雛形/{_pre}DOC-T03_内部結合テスト仕様書.xlsx"
# 置き場所の変わらない文書は動かない
STAYS_FLAT = [*STAYS, *(v for v in MOVES.values() if v08(v) == v)]


_LEDGERS: dict[tuple[str, bool], bytes] = {}   # (文書の ID, 社内の台帳か) → 台帳のファイルの中身


def _ledger(p: pathlib.Path, did: str) -> None:
    """空の台帳を p に置く。中身は ID と社内の台帳かだけで決まり、作るのに 1 冊で約 1 秒かかるので、1 回だけ作って写す。"""
    import review_sheet
    key = (did, review_sheet.is_internal(p))
    if key not in _LEDGERS:
        review_sheet.build(p, {"id": did, "name": did}, [], None, TODAY, internal=key[1])
        _LEDGERS[key] = p.read_bytes()
    else:
        p.write_bytes(_LEDGERS[key])


def legacy_case(tmp: pathlib.Path, moves: dict[str, str] = MOVES, stays: list[str] | None = None) -> pathlib.Path:
    """原本と、前の構成の deliverables/（MOVES の前のパスと STAYS）を持つ案件。段のフォルダの前の構成は moves=MOVES_FLAT, stays=STAYS_FLAT。"""
    root = make(tmp)
    for rel in [*moves, *(STAYS if stays is None else stays)]:
        p = root / "deliverables" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if ("_review/" in rel or "_レビュー/" in rel) and rel.endswith(".xlsx") and "集計" not in rel:
            _ledger(p, re.search(r"DOC-[A-Z]\d+", rel.split(_RV)[1]).group(0))
        else:
            p.write_bytes(f"前の構成の仮の中身: {rel}\n".encode())
    return root
