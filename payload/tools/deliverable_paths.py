#!/usr/bin/env python3
"""deliverable_paths — 成果物の置き場所（deliverables/ の下）を 1 か所で決める（backlog 123）。

  deliverables/{工程}/{成果物 ID}_{短い名前}/{成果物 ID}_{名前}.{拡張子}    文書ごとに 1 つのフォルダ（成果物一覧だけは直下）
  deliverables/{工程}/{段}/{成果物 ID}_{短い名前}/…                          設計とテストは工程の下に段のフォルダ（設計は基本設計と詳細設計、
                                                                              テストはテストの段。設計は目録の phase、テストは test_level で決める）
  deliverables/{工程}/（{段}/）{文書のフォルダ}/_レビュー/                   客先のレビュー指摘表（取り込んだ台帳と 雛形/）

工程のフォルダはフェーズに沿う（オーナー 2026-12-25「フェーズ準拠で分ける。PJ 管理系と共通だけは専用のディレクトリ」）。
成果物 ID の工程の文字に専用のフォルダが無い文書（インフラの I）は目録の phase の工程に置き、目録の folder（migration・operation）は
専用のフォルダ（60-移行・70-運用保守）を選ぶ。補足資料は 00-共通/補足資料。

ほかの道具は、工程のフォルダの名前・レビュー指摘表と取り込みの置き場所を文字で書かず、ここの定数と関数から作る
（tests/tools/test_no_legacy_paths.py が確かめる）。パスは deliverables/ からの相対の文字列（区切りは /）で返す。
引数の d は目録（docs/documents.yaml）の文書の項目。工程のフォルダの名前は目録の legend.folders と同じ。

前の構成（英語の工程のフォルダ・10-pm/_review と、0.8 の 30-設計/{文書のフォルダ}・60-インフラ・99-補足資料）の案件は、render.py が最初に移す。
どちらの構成からも 1 回で今の置き場所へ移す。手で回すときは:

  uv run python tools/deliverable_paths.py migrate          # 移す（途中で止まっていれば続きから。何度回してもよい）
  uv run python tools/deliverable_paths.py migrate --undo   # 移す前に戻す（作り直した後は戻せない。Git で戻す）
  uv run python tools/deliverable_paths.py refs [--apply]   # 案件の文書が前のパスを指している所を出す（--apply で書き換える）
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import os
import pathlib
import re
import shutil
import subprocess
import sys
import unicodedata

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import source_yaml as yaml  # noqa: E402
import id_shapes  # noqa: E402
import made_files  # noqa: E402
import tailor  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = "deliverables"
# 工程の文字（成果物 ID の DOC- の次の字）→ フォルダ名。目録の legend.folders と同じ（テストで確かめる）
STAGES = {"X": "00-共通", "P": "10-PJ管理", "R": "20-要件定義", "D": "30-設計", "T": "40-テスト", "B": "50-実装"}
# 目録の folder で選ぶ専用のフォルダ（移行の計画と手順・運用保守）。legend.folders の同じ名前と同じ
AREAS = {"migration": "60-移行", "operation": "70-運用保守"}
LETTERS = "XPRDTBIO"   # 目録が使う工程の文字


def _legend() -> dict:
    """目録（docs/documents.yaml）の legend。段のフォルダとフェーズの対応は目録だけに持ち、道具にフェーズの名前を並べない
    （#104 の tests/tools/test_no_phase_lists.py。フェーズの原本と同じ目録の中に置く）。読めなければ空（段のフォルダを使わない）。"""
    try:
        cat = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8")) or {}
    except Exception:   # 目録の無い・壊れた案件は render が先に知らせる
        return {}
    return (cat.get("legend") or {}) if isinstance(cat, dict) else {}


_LEGEND = _legend()
# 工程の文字に専用のフォルダが無い文書（インフラの I）は、目録の phase → 工程の文字（目録の legend.by_phase）
BY_PHASE = {str(k): str(v) for k, v in (_LEGEND.get("by_phase") or {}).items()}
# 工程のフォルダの下の段のフォルダ: 工程の文字 → (段を決める目録の項目, {項目の値: フォルダ名})（目録の legend.subfolders）。
# 設計は基本設計と詳細設計、テストはテストの段で分ける（オーナー 2026-12-25 の決め）。V 字の対はフェーズの原本の pairs_with
LEVELS = {str(k): (str(v.get("by") or ""), {str(a): str(b) for a, b in (v.get("folders") or {}).items()})
          for k, v in (_LEGEND.get("subfolders") or {}).items() if isinstance(v, dict) and str(k) in STAGES}
# 段の表が無い目録（同期で前の目録が衝突として残った案件）。表が空のまま移すと、phase で決まる文書（インフラ）が 90-その他 へ入る
LEGEND_GAP = "目録（docs/documents.yaml）に段の表（legend.by_phase・legend.subfolders）が無い。成果物を 1 件も移さず、作っていない"


def legend_gap() -> str:
    """段の表が目録に無ければ、止めるわけと解き方（あれば空）。migrate・render.py・同期の PR の本文が同じ文を出す。"""
    if BY_PHASE and LEVELS:
        return ""
    return (f"{LEGEND_GAP}。同期で目録が衝突として残っているときは、同期が置いた新しい目録（.harness/conflicts/docs/documents.yaml）と見比べて"
            "目録の衝突を先に解いてから（legend.by_phase・legend.subfolders・legend.phases を入れ、文書の行の phase・test_level も新しい目録から写す）、もう一度 "
            "`uv run python tools/render.py --office-fit off` を回す（移すだけなら `uv run python tools/deliverable_paths.py migrate`）")


EVIDENCE_BOOKS = "out/evidence/成績書"   # テストの成績書の出し先（Git に入れない）。下はテストの段のフォルダ
SUPPLEMENT = "00-共通/補足資料"   # 補足資料（目録の supplement: true）
OTHER = "90-その他"          # 工程の文字が分からない文書

# 客先のレビュー指摘表（DOC-P15）。成果物ごとに、その文書のフォルダの REVIEW に置く
REVIEW = "_レビュー"
REVIEW_TEMPLATE = "雛形"
REVIEW_PREFIX = "DOC-P15_レビュー指摘表_"
SUMMARY = "_集計"
SIZES = "_規模.tsv"                                    # プログラム一覧の本の隣に置く、同じ集計の文字の表の名前の終わり
REVIEW_SUMMARY_DIR = f"{STAGES['P']}/DOC-P15_レビュー指摘表/{SUMMARY}"   # 全シート集計と README
REVIEW_PAST = "_前の形"   # 途中で新しい形へ移した成果物の、前の形の台帳の名前の終わり
REVIEW_INNER_PREFIX = f"_{REVIEW_PREFIX}社内_"   # 社内（受託側の中）のレビューの台帳。客先に渡さない
REVIEW_INNER_SUMMARY = "_DOC-P15_内部レビューの集計_社内.xlsx"   # 社内の集計

# 人が置くものの受け口（名前が _ で始まるので、作り直し・--check・Pages の外）
INCOMING = "_incoming"
DONE = "done"

# ---------------------------------------------------------------- 前の構成（移し替えだけが使う）
STAGES_V1 = {"X": "00-common", "P": "10-pm", "R": "20-requirements", "D": "30-design", "T": "40-test", "B": "50-build", "I": "60-infra"}
# 0.8 の構成（工程のフォルダの直下に文書のフォルダ。インフラは 60-インフラ、補足資料は 99-補足資料、移行の計画と手順は 10-PJ管理）
STAGES_V2 = {**STAGES, "I": "60-インフラ"}
SUPPLEMENT_V2 = "99-補足資料"
OTHER_V1 = "90-other"
REVIEW_V1 = f"{STAGES_V1['P']}/_review"
REVIEW_LEDGERS_V1 = "取り込んだ台帳"
SUMMARY_FILES_V1 = ("DOC-P15_レビュー指摘の集計.xlsx", REVIEW_INNER_SUMMARY, "README.md")
FORM_SUFFIX_V1 = re.compile(r"_(?:デジタル庁|IPA)様式(?=\.[A-Za-z]+$)")   # 0.7.3 まで、ファイル名に様式の名前があった
LEGACY_NAMES = {"DOC-R00-DS": "要件定義書_デジタル庁様式", "DOC-P01-DS": "PJ計画書_デジタル庁様式", "DOC-P02-DS": "WBS_デジタル庁様式",
                "DOC-P12-DS": "課題管理簿_デジタル庁様式", "DOC-P13-DS": "リスク管理簿_デジタル庁様式",
                "DOC-R11-IPA": "非機能要求グレード活用シート_IPA様式"}

MOVED = "_移動の記録.yaml"
LIST_MAX = 30   # 一覧に出す件数の上限
# 前のパスを書き換えない記録（そのときの名前として正しい）
RECORDS = ("docs/00-project/runs/", "docs/00-project/gate-log.yaml", "docs/00-project/revisions.yaml",
           "docs/00-project/harness-feedback.yaml")
_UNSAFE = re.compile(r'[\\/:*?"<>|#%;&\s\x00-\x1f\x7f]+')


def join(*parts: str) -> str:
    """空でない部分を / でつなぐ。"""
    return "/".join(p for p in parts if p)


def safe_name(name) -> str:
    """ファイルとフォルダの名前に使えない字（Windows・共有の場）を除き、NFC にする。末尾のピリオドも除く。"""
    t = unicodedata.normalize("NFC", str(name or ""))
    return _UNSAFE.sub("", t).replace("_vti_", "").lstrip("~$").rstrip(".")


# ---------------------------------------------------------------- 文書
def _letter(d: dict) -> str:
    m = re.match(r"DOC-([A-Z])\d{2}", str(d.get("id", "")))
    return m.group(1) if m else ""


def _stage(d: dict, stages: dict, other: str, supplement: str = "") -> str:
    """前の構成の工程のフォルダ（成果物 ID の工程の文字だけで決めていた）。"""
    if d.get("builtin") == "deliverables":
        return ""
    if d.get("supplement"):
        return supplement or SUPPLEMENT_V2
    return stages.get(_letter(d), other)


def stage_key(d: dict) -> str:
    """文書を置く工程の文字（STAGES の鍵）か、専用のフォルダの名前（AREAS の鍵）。決まらなければ空（90-その他）。
    工程の文字に専用のフォルダが無い文書（インフラの I）は目録の phase の工程。"""
    if str(d.get("folder") or "") in AREAS:
        return str(d["folder"])
    letter = _letter(d)
    if letter in STAGES:
        return letter
    return BY_PHASE.get(str(d.get("phase") or ""), "") if letter in LETTERS else ""


def stage_dir(d: dict) -> str:
    """工程のフォルダ。成果物一覧（builtin: deliverables）は直下なので空。"""
    if d.get("builtin") == "deliverables":
        return ""
    if d.get("supplement"):
        return SUPPLEMENT
    k = stage_key(d)
    return STAGES.get(k) or AREAS.get(k) or OTHER


def level_dir(d: dict) -> str:
    """工程のフォルダの下の段のフォルダ（設計は目録の phase、テストは test_level で決める）。段を持たない工程・補足資料・
    段の項目が無いか知らない値の文書は空（工程のフォルダの直下に置く。undecided が知らせる）。"""
    if d.get("builtin") == "deliverables" or d.get("supplement"):
        return ""
    key, folders = LEVELS.get(stage_key(d), ("", {}))
    return folders.get(str(d.get(key) or ""), "") if key else ""


def undecided(catalog: dict) -> list[str]:
    """段のある工程（設計・テスト）に置くのに段が決まらない文書と、工程が決まらない文書（「ID: わけ」）。案件が足した文書で起きる。"""
    out = []
    for d in catalog.get("documents") or []:
        if not isinstance(d, dict) or d.get("status") == "廃止" or d.get("builtin") or d.get("supplement"):
            continue
        if d.get("per_level"):   # 段ごとに 1 ファイル。段のフォルダは中身の段の名前で決まる（level_doc_dir）
            continue
        k = stage_key(d)
        if not k and _letter(d) in LETTERS:
            out.append(f"{d.get('id')}: 工程が決まらない（目録の phase を {'・'.join(BY_PHASE)} のどれかにする）。90-その他 に置く")
        elif k in LEVELS and not level_dir(d):
            key, folders = LEVELS[k]
            out.append(f"{d.get('id')}: 段が決まらない（目録の {key} を {'・'.join(folders)} のどれかにする）。{STAGES[k]} の直下に置く")
    return out


def test_level_dir(level: str) -> str:
    """テストの段の名前（目録の test_level の値・全体テスト計画の段の名前）→ deliverables/ からのフォルダ。知らない段は KeyError。"""
    return join(STAGES["T"], LEVELS["T"][1][level])


def level_doc_dir(d: dict, level: str) -> str:
    """段ごとに 1 ファイルの文書（目録の per_level）の、その段のフォルダ。段の名前はフェーズの原本の名前と別名で引く。
    テストの段に当たらないか、2 つ以上に当たる名前（前の呼び方の結合テスト）は、文書のフォルダに置く。"""
    import wbs_phases
    folders = LEVELS.get("T", ("", {}))[1]
    # フォルダの名前そのままの段は先に引く（単体テストは WBS では実装にまとめるので、フェーズの照合では実装になる）
    hit = [level] if level in folders else [x for x in wbs_phases.match(level, wbs_phases.load_phases()) if x in folders]
    if len(hit) != 1:
        return doc_dir(d)
    return join(STAGES["T"], folders[hit[0]], str(d.get("dir_name") or dir_name(d)))


def evidence_dir(level: str) -> str:
    """テストの段の成績書の出し先（リポジトリの根からの相対）。段ごとにフォルダを分ける。"""
    return join(EVIDENCE_BOOKS, LEVELS["T"][1][level])


def _bare_name(d: dict) -> str:
    return str(d.get("file_name") or re.sub(r"（.*?）|\(.*?\)", "", str(d.get("name") or "")))


def short_name(d: dict) -> str:
    """フォルダの名前の部分: 1 件 1 ファイルのフォルダ名（each.folder）→ file_name → 括弧を除いた name。"""
    each = d.get("each") if isinstance(d.get("each"), dict) else {}
    return safe_name(each.get("folder") or _bare_name(d)) or "文書"


def dir_name(d: dict) -> str:
    return f"{d['id']}_{short_name(d)}"


def doc_dir(d: dict) -> str:
    """文書のファイルを置くフォルダ。サブシステム別の版（subsystems.expand が dir_name を持たせる）は元の文書のフォルダ。"""
    stage = stage_dir(d)
    return join(stage, level_dir(d), str(d.get("dir_name") or dir_name(d))) if stage else ""


def file_part(d: dict) -> str:
    """ファイル名の名前の部分。目録の file_name（無ければ name から括弧を除いたもの）から、ファイル名に使えない字を除く。"""
    return safe_name(_bare_name(d)) or "文書"


def file_stem(d: dict) -> str:
    """{成果物 ID}_{名前}。Pages に出さない文書は先頭に _ を付ける（tools/tailor.py の published）。

    版はファイル名に入れない（承認のたびに名前が変わると Git の履歴と Pages のリンクが切れる）。版は表紙と成果物一覧に出す。"""
    return f"{'' if tailor.published(d) else '_'}{d['id']}_{file_part(d)}"


def doc_file(d: dict, ext: str) -> str:
    return join(doc_dir(d), f"{file_stem(d)}.{ext}")


# ---------------------------------------------------------------- 1 件 1 ファイル（目録の each）
def item_file(d: dict, name: str, base: str | None = None) -> str:
    """1 件のファイル（文書のフォルダの直下）。name は拡張子の前（{行の ID}_{名前}）。base は文書のフォルダを差し替えるとき（雛形の道具など）。"""
    return join(doc_dir(d) if base is None else base, f"{name}.xlsx")


# ---------------------------------------------------------------- レビュー指摘表
def review_name(d: dict) -> str:
    """DOC-P15_レビュー指摘表_{成果物 ID}_{成果物のファイル名}.xlsx（Pages に出さない文書も、台帳の名前に _ は付けない）。"""
    return f"{REVIEW_PREFIX}{d['id']}_{file_part(d)}.xlsx"


def review_dir(d: dict) -> str:
    return join(doc_dir(d), REVIEW)


def review_file(d: dict) -> str:
    """取り込んだ台帳。"""
    return join(review_dir(d), review_name(d))


def review_template(d: dict) -> str:
    """空の雛形。"""
    return join(review_dir(d), REVIEW_TEMPLATE, review_name(d))


def review_inner_name(d: dict) -> str:
    """_DOC-P15_レビュー指摘表_社内_{成果物 ID}_{成果物のファイル名}.xlsx。"""
    return f"{REVIEW_INNER_PREFIX}{d['id']}_{file_part(d)}.xlsx"


def review_past_name(name: str) -> str:
    """途中で新しい形へ移した成果物の、前の形の台帳の名前（{台帳の名前}_前の形.xlsx）。取り込みが付け、新しい台帳と合わせて数える。"""
    return name.removesuffix(".xlsx") + f"{REVIEW_PAST}.xlsx"


def is_review_past(p: pathlib.Path) -> bool:
    return unicodedata.normalize("NFC", p.stem).endswith(REVIEW_PAST)


def review_ledgers(base: pathlib.Path, internal: bool = False) -> list[pathlib.Path]:
    """base（deliverables/）の下の、取り込んだ台帳（各文書の REVIEW の直下。雛形と取り込みの受け口は含めない）。internal は社内のレビューの台帳。"""
    base = pathlib.Path(base)
    if not base.is_dir():
        return []
    prefix = REVIEW_INNER_PREFIX if internal else REVIEW_PREFIX
    return sorted((p for p in base.rglob(f"{prefix}*.xlsx") if p.parent.name == REVIEW and not p.name.startswith("~$")
                   and not any(x.startswith("_") for x in p.relative_to(base).parts[:-2])), key=lambda p: (p.name, p.as_posix()))


# ---------------------------------------------------------------- 探す・受け口
def find_files(base: pathlib.Path, doc_id: str, ext: str | None = None) -> list[pathlib.Path]:
    """base（deliverables/）の下から、文書 ID で始まるファイルを探す（Pages に出さない文書の _ 付きは後ろに並ぶ）。

    名前が _ で始まるフォルダ（人が置いたもの・取り込んだもの・レビュー指摘表）の下は見ない。"""
    base = pathlib.Path(base)
    if not base.is_dir():
        return []
    heads = (f"{doc_id}_", f"_{doc_id}_")
    hits = [p for p in base.rglob("*") if unicodedata.normalize("NFC", p.name).startswith(heads)
            and (ext is None or p.suffix == f".{ext}") and p.is_file()
            and not any(x.startswith("_") for x in p.relative_to(base).parts[:-1])]
    return sorted(hits, key=lambda p: (p.name.startswith("_"), p.as_posix()))


def inboxes(root: pathlib.Path, catalog: dict, kind: str = "") -> list[pathlib.Path]:
    """取り込むものを読むフォルダ。kind は ""（手で直した文書）・minutes・inquiries・review・wbs。"""
    base = pathlib.Path(root) / OUT / INCOMING
    return [base / kind if kind else base]


def in_inbox(root: pathlib.Path, target: str, kinds: tuple[str, ...]) -> bool:
    """target（root からの相対か絶対のファイル）が、受け口（kinds のフォルダ）の下にあるか。

    取り込みの道具が done/ へ移してよいものを決める。.. を含む形は受けず、フォルダの symlink は解いて比べる。"""
    path = pathlib.Path(root) / target
    if ".." in pathlib.Path(target).parts or not path.name:
        return False
    path = path.parent.resolve() / path.name
    return any(path.is_relative_to(d.resolve()) and path != d.resolve() for k in kinds for d in inboxes(root, {}, k))


# ---------------------------------------------------------------- 前の構成
def legacy_stage(d: dict) -> str:
    return _stage(d, STAGES_V1, OTHER_V1)


def _former(d: dict) -> dict:
    """名前を変えた文書（目録の former_file_name）の前の名前の項目。変えていなければそのまま。"""
    return {**d, "file_name": d["former_file_name"], "each": None} if d.get("former_file_name") else d


def flat_dir(d: dict) -> str:
    """0.8 の構成（2026-12-25 まで。工程の文字のフォルダの直下に文書のフォルダ）の文書のフォルダ。今と同じ場所の文書
    （要件定義の文書など。移さない）と成果物一覧は空。"""
    stage = _stage(d, STAGES_V2, OTHER, SUPPLEMENT_V2)
    if not stage:
        return ""
    old = join(stage, f"{d['id']}_{short_name(_former(d)) if d.get('former_file_name') else short_name(d)}")
    return "" if old == doc_dir(d) else old


def _renamed(name: str, d: dict) -> str:
    """前の名前（former_file_name）を含むファイル名を今の名前にする（文書のファイルとレビュー指摘表）。"""
    if not d.get("former_file_name"):
        return name
    return unicodedata.normalize("NFC", name).replace(f"{d['id']}_{file_part(_former(d))}", f"{d['id']}_{file_part(d)}")


def legacy_stem(d: dict) -> str:
    name = LEGACY_NAMES.get(str(d.get("id"))) or d.get("former_file_name")
    old = {**d, "file_name": name} if name else d
    return f"{'' if tailor.published(d) else '_'}{d['id']}_{file_part(old)}"


def formats_of(d: dict) -> list[str]:
    """その文書が自分の名前で出すファイルの拡張子（P15・テストの成績書（T06・T07。out/evidence/ に作る）と、1 件 1 ファイルだけの文書は持たない）。"""
    if d.get("builtin") in ("review", "evidence") or (d.get("each") and not d.get("parts")):
        return []
    form = d.get("form") if isinstance(d.get("form"), dict) else None
    return [str(form.get("kind") or "docx")] if form else [str(x) for x in d.get("formats") or ["html"]]


def legacy_paths(d: dict) -> dict[str, str]:
    """前の構成での置き場所 {拡張子: パス}。"""
    return {e: join(legacy_stage(d), f"{legacy_stem(d)}.{e}") for e in formats_of(d)}


def legacy_item_dir(d: dict) -> str:
    """前の構成で 1 件 1 ファイルを置いたフォルダ。"""
    each = d.get("each") if isinstance(d.get("each"), dict) else {}
    return join(legacy_stage(d), str(each.get("folder") or d.get("file_name") or d.get("name"))) if d.get("each") else ""


# ---------------------------------------------------------------- 移し替え
class MigrationError(Exception):
    """移し替えを始められない・戻せない（1 件も動かしていない）。"""


def _sha(p: pathlib.Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _records(out: pathlib.Path) -> list[dict]:
    p = out / MOVED
    if not p.is_file():
        return []
    return list((yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("items") or [])


def _write_records(out: pathlib.Path, items: list[dict]) -> None:
    head = {"title": "成果物の置き場所の移し替えの記録（tools/deliverable_paths.py が書く。手で直さない）"}
    (out / MOVED).write_text(yaml.safe_dump({"meta": head, "items": items}, allow_unicode=True, sort_keys=False, width=1000),
                             encoding="utf-8")


def _catalog_docs(catalog: dict) -> dict[str, dict]:
    return {str(d["id"]): d for d in catalog.get("documents") or [] if isinstance(d, dict) and d.get("id")}


def _lookup(docs: dict[str, dict], token: str) -> dict | None:
    """ファイル名の先頭の ID の文書（サブシステム別の版は元の文書）。"""
    return docs.get(token) or docs.get(re.sub(r"-SS[0-9A-Za-z]+$", "", token))


def _doc_of_file(docs: dict[str, dict], name: str) -> dict | None:
    n = unicodedata.normalize("NFC", name).removeprefix("_")
    return _lookup(docs, n.split("_", 1)[0]) if n.startswith("DOC-") and "_" in n else None


def _new_name(name: str, d: dict | None = None) -> str:
    return _renamed(FORM_SUFFIX_V1.sub("", unicodedata.normalize("NFC", name)), d or {})


def _legacy_dirs() -> list[str]:
    """英語の構成の工程のフォルダ（直下にファイル）と、0.8 まで補足資料を置いた 99-補足資料。"""
    return [*STAGES_V1.values(), OTHER_V1, SUPPLEMENT_V2]


def _v2_only() -> list[str]:
    """0.8 にあって今は無い工程のフォルダ（60-インフラ・99-補足資料）。"""
    now = {*STAGES.values(), *AREAS.values(), OTHER}
    return [x for x in dict.fromkeys([*STAGES_V2.values(), SUPPLEMENT_V2]) if x not in now]


def plan_moves(out: pathlib.Path, catalog: dict) -> tuple[list[tuple[str, str]], list[str]]:
    """前の構成のファイルと移す先（deliverables/ からの相対）。([(前, 後)], [移せない理由])。"""
    docs = _catalog_docs(catalog)
    items = {legacy_item_dir(d): d for d in docs.values() if d.get("each")}
    moves: list[tuple[str, str]] = []
    bad: list[str] = []
    for stage in _legacy_dirs():
        base = out / stage
        if not base.is_dir():
            continue
        for p in sorted(base.iterdir()):
            if p.is_file():
                d = _doc_of_file(docs, p.name)
                if d is not None and doc_dir(d):
                    moves.append((p.relative_to(out).as_posix(), join(doc_dir(d), _new_name(p.name, d))))
            elif p.is_dir() and join(stage, p.name) in items:
                d = items[join(stage, p.name)]
                moves += [(x.relative_to(out).as_posix(), join(doc_dir(d), x.relative_to(p).as_posix()))
                          for x in sorted(p.rglob("*")) if x.is_file() and not x.name.startswith("~$")]
    review = out / REVIEW_V1
    for sub, inner in ((REVIEW_TEMPLATE, REVIEW_TEMPLATE), (REVIEW_LEDGERS_V1, "")):
        folder = review / sub
        if not folder.is_dir():
            continue
        for p in sorted([*folder.glob(f"{REVIEW_PREFIX}*"), *folder.glob(f"{REVIEW_INNER_PREFIX}*")]):
            if not p.is_file() or p.name.startswith("~$"):
                continue
            name = unicodedata.normalize("NFC", p.name)
            token = name.removeprefix(REVIEW_INNER_PREFIX).removeprefix(REVIEW_PREFIX).split("_", 1)[0]
            d = _lookup(docs, token)
            if d is None:
                bad.append(f"目録に無い成果物の台帳: {p.relative_to(out).as_posix()}（{token}）")
                continue
            moves.append((p.relative_to(out).as_posix(), join(review_dir(d), inner, _new_name(p.name, d))))
    moves += [(f"{REVIEW_V1}/{n}", f"{REVIEW_SUMMARY_DIR}/{n}") for n in SUMMARY_FILES_V1 if (review / n).is_file()]
    # 0.8 の構成（2026-12-25 まで）: 文書のフォルダを、中身ごと今の置き場所へ（段のフォルダ・phase の工程・専用のフォルダ・共通の下の補足資料）
    seen: dict = {}
    for d in docs.values():
        now = doc_dir(d)
        if not now:
            continue
        old = flat_dir(d)
        base = out / old if old else None
        if base is not None and base.is_dir() and old != now:
            moves += [(x.relative_to(out).as_posix(), join(now, *[_renamed(t, d) for t in x.relative_to(base).parts]))
                      for x in sorted(base.rglob("*")) if x.is_file() and not x.name.startswith("~$")]
        for old in _other_dirs(out, d):   # 90-その他 からは道具の物だけ（人の控え・直した物・メモは残し、残りの知らせに出す）
            if not seen:   # 作った物の記録と、名前を比べるほかのファイル（初めて要るときに 1 回だけ読む）
                seen.update(record=made_files.read(out.parent), possible=MadePlaces([catalog]))
            base = out / old
            for x in sorted(base.rglob("*")):
                rel = x.relative_to(out).as_posix()
                dst = join(now, *[_renamed(t, d) for t in x.relative_to(base).parts])
                if x.is_file() and not x.name.startswith("~$") and not (out / dst).exists() and _tool_made(out, rel, d, old, seen, dst):
                    moves.append((rel, dst))   # 今の置き場所に作り直した物があれば動かさない（古い物は作り直しが片付ける）
    return moves, bad


def _other_dirs(out: pathlib.Path, d: dict) -> list[str]:
    """90-その他 に入った、その文書のフォルダ（段の表の無い目録のまま移した案件。#106 の 3 回目のレビュー 3-1）。道具が付ける名前
    （今と前の dir_name）と丸ごと同じフォルダだけ（ID で始まる人の控えのフォルダは見ない）。今の置き場所が 90-その他 の文書は空。"""
    if stage_dir(d) == OTHER:
        return []
    names = dict.fromkeys([str(d.get("dir_name") or dir_name(d)), dir_name(d), dir_name(_former(d))])
    return [join(OTHER, n) for n in names if (out / OTHER / n).is_dir()]


def _tool_made(out: pathlib.Path, rel: str, d: dict, folder: str, seen: dict, dst: str) -> bool:
    """90-その他 の文書のフォルダの中の rel が道具の物か。レビュー指摘表の置き場所の台帳と雛形（取り込みと render が置く名前）と、
    作った物の記録か、文書の中の印と道具の作り得る置き場所と名前で道具の物と分かる物（made_files.own と MadePlaces。render.py の split_others と同じ見分け）。"""
    ledgers = {f(x) for f in (review_name, review_inner_name) for x in (d, _former(d))}
    ledgers |= {review_past_name(n) for n in ledgers}
    if rel in {join(folder, REVIEW, *sub, n) for n in ledgers for sub in ((), (REVIEW_TEMPLATE,))}:
        return True
    # 記録の無い案件は「道具が作り得る置き場所と名前か」を移す先（dst）のパスで聞く（90-その他 のパスのままでは道具の物も道具の物と分からない）
    return made_files.own(out, rel, seen["record"], lambda _rel, path: seen["possible"](dst, path))


def _flat_dirs(out: pathlib.Path, catalog: dict | None = None) -> list[pathlib.Path]:
    """0.8 の構成の文書のフォルダ（0.8 の工程のフォルダの直下の DOC- で始まるフォルダ）。catalog を渡すと、今の置き場所でもあるもの
    （段の無い工程の文書・段の決まらない案件の文書）を除く。"""
    found = [p for x in dict.fromkeys([*STAGES_V2.values(), SUPPLEMENT_V2]) for p in sorted((out / x).glob("DOC-*")) if p.is_dir()]
    other = [p for p in sorted((out / OTHER).glob("DOC-*")) if p.is_dir()]   # 段の表の無いまま 90-その他 へ入った文書のフォルダ
    if catalog is None:
        return found + other
    docs = _catalog_docs(catalog).values()
    now = {doc_dir(d) for d in docs}
    moved = {p for d in docs for p in _other_dirs(out, d)}
    return [p for p in found if p.relative_to(out).as_posix() not in now] + [p for p in other if p.relative_to(out).as_posix() in moved]


def _check_targets(out: pathlib.Path, moves: list[tuple[str, str]]) -> tuple[list[dict], list[str]]:
    """移す前の検査。移す先に別の中身があれば止める理由に、同じ中身なら前のほうを消すだけ（same）にする。"""
    rows, bad, taken = [], [], {}
    for src, dst in moves:
        sha = _sha(out / src)
        row = {"from": src, "to": dst, "sha256": sha}
        other = taken.get(dst) or (_sha(out / dst) if (out / dst).is_file() else None)
        if (out / dst).is_dir() or (other is not None and other != sha):
            bad.append(f"移す先に別の中身がある: {src} → {dst}")
        elif other is not None:
            row["same"] = True
        taken[dst] = sha
        rows.append(row)
    return rows, bad


def _remove_empty(dirs: list[pathlib.Path]) -> None:
    for d in sorted(set(dirs), key=lambda x: len(x.parts), reverse=True):
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()


def _run(out: pathlib.Path, rows: list[dict]) -> None:
    """記録の行を移す（移し終えた行は飛ばすので、途中からでも回せる）。"""
    for r in rows:
        src, dst = out / r["from"], out / r["to"]
        if not src.is_file():
            continue
        if dst.is_file():
            if _sha(dst) != _sha(src):
                raise MigrationError(f"移す先に別の中身がある: {r['from']} → {r['to']}")
            src.unlink()
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            os.replace(src, dst)
    olds = []
    for stage in [*_legacy_dirs(), *_v2_only()]:
        base = out / stage
        if base.is_dir():
            olds += [base, *(x for x in base.rglob("*") if x.is_dir())]
    for base in _flat_dirs(out):   # 空になった文書のフォルダだけを消す（今の置き場所でもあるフォルダは中身があるので残る）
        olds += [base, *(x for x in base.rglob("*") if x.is_dir())]
    if (out / OTHER).is_dir():
        olds.append(out / OTHER)   # 空になったときだけ消える
    _remove_empty(olds)


def harness_version(root: pathlib.Path) -> str:
    p = root / ".harness/lock.yaml"
    return str((yaml.safe_load(p.read_text(encoding="utf-8")) or {}).get("harness_version") or "") if p.is_file() else ""


def load_catalog(root: pathlib.Path) -> dict:
    import render_forms
    return render_forms.load_catalog(root)[0]


def migrate(root: pathlib.Path, catalog: dict | None = None, today: str | None = None) -> int:
    """前の構成の deliverables/ を移す。移した件数を返す（移すものが無ければ 0）。始められなければ MigrationError（何も動かさない）。"""
    root = pathlib.Path(root)
    out = root / OUT
    if not out.is_dir():
        return 0
    gap = legend_gap()
    if gap:   # 表が空のまま移すと 90-その他 へ入り、戻らない。途中の移し替えの続きも動かさない
        raise MigrationError(gap)
    items = _records(out)
    done = 0
    if items and items[-1].get("status") == "途中":   # 前に止まった分を先に終える
        _run(out, items[-1].get("moves") or [])
        made_files.follow(root, [(r["from"], r["to"]) for r in items[-1].get("moves") or []])
        items[-1]["status"] = "済"
        _write_records(out, items)
        done = len(items[-1].get("moves") or [])
    moves, bad = plan_moves(out, catalog or load_catalog(root))
    rows, more = _check_targets(out, moves)
    if bad or more:
        raise MigrationError("成果物の置き場所を移せない（何も動かしていない）。どちらを残すかを決めてから、もう一度回す:\n"
                             + "\n".join(f"  - {x}" for x in bad + more))
    if not rows:
        return done
    items.append({"date": today or dt.date.today().isoformat(), "version": harness_version(root), "status": "途中",
                  "count": len(rows), "moves": rows})
    _write_records(out, items)
    _run(out, rows)
    made_files.follow(root, [(r["from"], r["to"]) for r in rows])   # 作った物の記録の置き場所も移す（移した後も道具の物と分かるように）
    items[-1]["status"] = "済"
    _write_records(out, items)
    return done + len(rows)


def undo(root: pathlib.Path) -> int:
    """最後の移し替えを戻す。戻した件数。移した後に中身が変わったもの（作り直し等）があれば MigrationError（何も動かさない）。"""
    out = pathlib.Path(root) / OUT
    items = _records(out)
    last = next((x for x in reversed(items) if x.get("status") in ("済", "途中")), None)
    if last is None:
        return 0
    todo, bad = [], []
    for r in last.get("moves") or []:
        src, dst = out / r["from"], out / r["to"]
        if src.is_file():   # まだ移していない
            continue
        if not dst.is_file() or _sha(dst) != r["sha256"]:
            bad.append(f"{r['to']}（移した後に変わった・無くなった）")
            continue
        todo.append(r)
    if bad:
        raise MigrationError("戻せない（何も動かしていない）。作り直した後は Git で戻す:\n" + "\n".join(f"  - {x}" for x in bad[:20]))
    for r in reversed(todo):
        src, dst = out / r["from"], out / r["to"]
        src.parent.mkdir(parents=True, exist_ok=True)
        if r.get("same"):
            shutil.copy2(dst, src)
        else:
            os.replace(dst, src)
    made = []
    for r in todo:
        d = (out / r["to"]).parent
        while d != out:
            made.append(d)
            d = d.parent
    _remove_empty(made)
    made_files.follow(pathlib.Path(root), [(r["to"], r["from"]) for r in last.get("moves") or []])
    last["status"] = "戻した"
    _write_records(out, items)
    return len(todo)


def pending(root_out: pathlib.Path, catalog: dict) -> str:
    """移し替えが残っているわけ（残っていなければ空）。render.py --check が使う。"""
    out = pathlib.Path(root_out)
    if not out.is_dir():
        return ""
    gap = legend_gap()
    if gap:
        return gap
    items = _records(out)
    if items and items[-1].get("status") == "途中":
        return "移し替えが途中（render.py を回すと続きを移す。戻すなら tools/deliverable_paths.py migrate --undo）"
    moves, bad = plan_moves(out, catalog)
    n = len(moves) + len(bad)
    return f"前の構成のまま（{n} 件。render.py を回すと移る）" if n else ""


def leftovers(base: pathlib.Path, catalog: dict | None = None) -> list[str]:
    """base（deliverables/）の前の構成の場所に残る、移す対象でないファイル（人が置いた図・前の構成の _ で始まるフォルダの中など）。
    catalog（無ければ案件の目録）で今の置き場所になる文書のフォルダは数えない（段の決まらない案件の文書は工程の直下が今の置き場所）。"""
    base = pathlib.Path(base)
    if catalog is None:
        try:
            catalog = load_catalog(base.parent)
        except Exception:   # 目録の読めない案件（render が先に知らせる）は、前の構成のフォルダの全部を見る
            catalog = {}
    found = [p for stage in (*STAGES_V1.values(), OTHER_V1, *_v2_only()) for p in (base / stage).rglob("*")]
    found += [p for d in _flat_dirs(base, catalog) for p in d.rglob("*")]   # 0.8 の文書のフォルダに残るもの（目録に無い文書など）
    return sorted(p.relative_to(base).as_posix() for p in found if p.is_file() and not p.name.startswith(("~$", ".")))


LEFTOVERS_HEAD = "前の構成のフォルダに、移さないファイルが残っている（目録の文書でないもの。要るものは新しいフォルダへ人が移し、空のフォルダは消す）"


def _print_leftovers(root: pathlib.Path) -> None:
    left = leftovers(root / OUT)
    if left:
        print(f"{LEFTOVERS_HEAD}: {len(left)} 件")
        for x in left[:LIST_MAX]:
            print(f"  - {OUT}/{x}")
        if len(left) > LIST_MAX:
            print(f"  - ほか {len(left) - LIST_MAX} 件")


# ---------------------------------------------------------------- 道具が作り得る置き場所と名前
def past_catalogs(root: pathlib.Path):
    """Git にある前の目録（新しい順）。目録から外れた文書・名前や置き場所の変わった文書の、前の置き場所を知る。Git や履歴が無ければ出さない。"""
    def git(*args: str) -> bytes:
        try:
            r = subprocess.run(["git", *args], cwd=root, capture_output=True)
        except OSError:
            return b""
        return r.stdout if r.returncode == 0 else b""
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    for path in ("docs/documents.yaml", "docs/templates/templates.yaml"):   # render_forms.CATALOG・LOCAL_CATALOG
        for rev in git("log", "--format=%H", "--", path).decode().split():
            try:
                got = yaml.load(git("show", f"{rev}:./{path}").decode("utf-8", "replace"), Loader=loader)   # noqa: S506（CSafeLoader）
            except yaml.YAMLError:
                continue
            if isinstance(got, dict):
                yield got


class MadePlaces:
    """今と前の目録から、道具が作り得る置き場所と名前の組か。MadePlaces(目録の集まり)(deliverables/ からのパス, ファイル) で聞く。

    目録は要るときに順に読む（前の目録を全部読むのは、今の目録で分からない物があるときだけ）。flat は、工程のフォルダの無い前の置き場所（docs/rendered）。"""

    def __init__(self, catalogs, flat: bool = False):
        self._rest, self._flat = iter(catalogs), flat
        self._docs: set[str] = {"index", "_trace"}   # フォルダ/名前（拡張子なし）
        self._items: set[str] = set()                # 1 件 1 ファイルのフォルダ

    def _add(self, catalog: dict) -> None:
        for d in catalog.get("documents") or []:
            if not isinstance(d, dict) or not d.get("id"):
                continue
            plain = {k: v for k, v in d.items() if k != "supplement"}   # 補足資料のフォルダができる前は、工程のフォルダに置いた
            names = {dir_name(d), dir_name(_former(d)), str(d.get("dir_name") or dir_name(d))}
            dirs = {doc_dir(d), *(join(_stage(x, STAGES_V2, OTHER), n) for x in (d, plain) for n in names)}
            stages = {_stage(x, STAGES_V1, OTHER_V1) for x in (d, plain)}
            files = {file_part(d), file_part(_former(d)), LEGACY_NAMES.get(str(d["id"])) or file_part(d), "内部問合せ一覧"}
            if d.get("builtin") == "deliverables":
                dirs, stages = {""}, set()
            if self._flat:
                dirs, stages = {""}, set()
                self._docs.add(str(d["id"]))
            self._docs |= {join(x, f"{u}{d['id']}_{n}") for x in dirs | stages for n in files for u in ("", "_")}
            if d.get("each"):
                self._items |= {short_name(d)} if self._flat else {*dirs, legacy_item_dir(d)}

    def _known(self, rel: str, path: pathlib.Path) -> bool:
        p = pathlib.PurePosixPath(unicodedata.normalize("NFC", rel))
        if join(*p.parts[:-1], p.stem) in self._docs:
            return True
        if p.suffix != ".xlsx" or p.parent.as_posix() not in self._items or p.name.startswith(("DOC-", "_")):
            return False
        # 1 件 1 ファイルの名前（{行の ID}_{名前}）は原本の行で決まり、目録からは分からない。道具は名前を表題に書くので、中身と合わせる。
        # ID は中身に出ない文書があるので、形だけを見る（「控え_」「2026-12-25_」のように頭を変えた写しと、ID を外した写しは人の物）
        head, _, name = p.stem.partition("_")
        if not name and head == "共通":   # ID の無い業務
            name = head
        elif not name or not id_shapes.FILE_HEAD_RE.fullmatch(head):
            return False
        return any(safe_name(x).endswith(name) for x in made_files.cells(path))

    def __call__(self, rel: str, path: pathlib.Path) -> bool:
        while not self._known(rel, path):
            catalog = next(self._rest, None)
            if catalog is None:
                return False
            self._add(catalog)
        return True


# ---------------------------------------------------------------- 前のパスを指している所
def _project_files(root: pathlib.Path) -> list[pathlib.Path]:
    r = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True)
    rels = [x for x in r.stdout.decode("utf-8", errors="replace").split("\0") if x] if r.returncode == 0 else \
        [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and ".git" not in p.relative_to(root).parts]
    lock = root / ".harness/lock.yaml"
    given = set((yaml.safe_load(lock.read_text(encoding="utf-8")) or {}).get("files") or {}) if lock.is_file() else set()
    return [root / x for x in sorted(rels) if x not in given and not x.startswith(f"{OUT}/")
            and pathlib.PurePosixPath(x).suffix in (".md", ".yaml", ".yml", ".html", ".txt", ".json")]


def _doc_folder(path: str) -> str:
    """パスの中の文書のフォルダ（DOC- で始まるフォルダ）まで。無ければ空。"""
    parts = path.split("/")[:-1]
    i = next((n for n, x in enumerate(parts) if x.startswith("DOC-")), None)
    return "/".join(parts[:i + 1]) if i is not None else ""


def _moved_table(root: pathlib.Path) -> dict[str, str]:
    """移し替えの記録からの {前のパス: 今のパス}。何度か移した案件では、行き先が後の移し替えの移す前なら最後までたどる
    （英語の構成 → 0.8 → 今。たどらないと、もう無い 0.8 のパスへ書き換えてしまう。独立レビュー 3）。"""
    table: dict[str, str] = {}
    for item in _records(root / OUT):
        if item.get("status") != "済":
            continue
        for r in item.get("moves") or []:
            table[r["from"]] = r["to"]
            old, new = r["from"].rsplit("/", 1)[0], r["to"].rsplit("/", 1)[0]
            if old.count("/") == 1 and not old.startswith(REVIEW_V1) and not old.split("/")[1].startswith("DOC-"):
                table.setdefault(f"{old}/", f"{new}/")   # 英語の構成の 1 件 1 ファイルのフォルダ（フォルダで指す書き方）
            a, b = _doc_folder(r["from"]), _doc_folder(r["to"])
            if a and b and a != b:
                table[f"{a}/"] = f"{b}/"   # 0.8 の文書のフォルダ（フォルダで指す書き方）
    for k in list(table):
        seen, v = {k}, table[k]
        while v in table and v not in seen:
            seen.add(v)
            v = table[v]
        table[k] = v
    return {k: v for k, v in table.items() if k != v}


def _table_rx(table: dict[str, str]) -> re.Pattern:
    return re.compile("|".join(re.escape(k) for k in sorted(table, key=len, reverse=True)))


def folder_refs(root: pathlib.Path) -> list[str]:
    """前の工程のフォルダの名前だけを指している所（ファイルまでは決まらないので、一覧に出すだけで書き換えない）。
    移し替えの記録が無ければ空。"""
    root = pathlib.Path(root)
    table = _moved_table(root)
    if not table:
        return []
    rx = _table_rx(table)
    flat = "|".join(re.escape(f"{STAGES[k]}/DOC-") for k in LEVELS)   # 0.8 の設計とテストの文書のフォルダ
    olds = (*STAGES_V1.values(), OTHER_V1, *_v2_only())
    old = re.compile(r"(?<![A-Za-z0-9_\-])(?:(?:" + "|".join(map(re.escape, olds)) + r")/|" + flat + r")[^\s`'\")\]|]*")
    found = []
    for p in _project_files(root):
        rel = p.relative_to(root).as_posix()
        if rel.startswith(RECORDS):
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        # ファイルまで分かるパス（refs が直す）を除いてから探す
        found += [f"{rel}:{n}: {m.group(0)}" for n, line in enumerate(text.splitlines(), 1)
                  for m in old.finditer(rx.sub(lambda x: table[x.group(0)], line))]
    return found


def refs(root: pathlib.Path, apply: bool = False) -> tuple[list[str], list[str]]:
    """案件の Git 管理の文書（汎用版が配るファイルは除く）で、移した前のパスを指している所。(直す所, 記録なので残す所)。
    apply なら直す所を新しいパスに書き換える。"""
    root = pathlib.Path(root)
    table = _moved_table(root)
    if not table:
        return [], []
    rx = _table_rx(table)
    hits, kept = [], []
    for p in _project_files(root):
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        rel = p.relative_to(root).as_posix()
        found = [f"{rel}:{n}: {m.group(0)} → {table[m.group(0)]}" for n, line in enumerate(text.splitlines(), 1)
                 for m in rx.finditer(line)]
        if not found:
            continue
        if rel.startswith(RECORDS):
            kept += found
            continue
        hits += found
        if apply:
            p.write_text(rx.sub(lambda m: table[m.group(0)], text), encoding="utf-8")
    return hits, kept


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("migrate", help="前の構成を新しい置き場所に移す")
    m.add_argument("--undo", action="store_true", help="最後の移し替えを戻す")
    r = sub.add_parser("refs", help="前のパスを指している所を出す")
    r.add_argument("--apply", action="store_true", help="書き換える（記録のファイルは書き換えない）")
    for s in (m, r):
        s.add_argument("--root", default=str(ROOT))
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root).resolve()
    if a.cmd == "refs":
        _print_leftovers(root)   # 先に出す（同期の PR の本文は長いと後ろが切れる）
        folders = folder_refs(root)
        if folders:
            print(f"前の工程のフォルダを指している所（書き換えない。人が直す）: {len(folders)} 件")
            for x in folders[:LIST_MAX]:
                print(f"  - {x}")
            if len(folders) > LIST_MAX:
                print(f"  - ほか {len(folders) - LIST_MAX} 件")
        hits, kept = refs(root, a.apply)
        print(f"前のパスを指している所: {len(hits)} 件" + ("（書き換えた）" if a.apply and hits else ""))
        for x in hits:
            print(f"  - {x}")
        if kept:
            print(f"記録なので書き換えない所: {len(kept)} 件")
            for x in kept:
                print(f"  - {x}")
        return 0
    try:
        if a.undo:
            print(f"deliverable_paths: {undo(root)} 件を前の置き場所に戻した")
        else:
            print(f"deliverable_paths: {migrate(root)} 件を移した")
            _print_leftovers(root)
    except MigrationError as e:
        print(f"deliverable_paths: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
