"""成果物の置き場所（deliverables/ の下）を 1 か所で決める（backlog 123）。

ほかの道具は、工程のフォルダの名前・レビュー指摘表の置き場所・取り込みの置き場所を文字で書かず、ここの定数と関数から作る
（tests/tools/test_no_legacy_paths.py が確かめる）。パスは deliverables/ からの相対の文字列（区切りは /）で返す。
引数の d は目録（docs/documents.yaml）の文書の項目。
"""
from __future__ import annotations

import pathlib
import re
import sys
import unicodedata

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import tailor  # noqa: E402

OUT = "deliverables"
# 工程の文字（成果物 ID の DOC- の次の字）→ フォルダ名
STAGES = {"X": "00-common", "P": "10-pm", "R": "20-requirements", "D": "30-design", "T": "40-test", "B": "50-build", "I": "60-infra"}
SUPPLEMENT = "99-補足資料"   # 補足資料（目録の supplement: true）。工程のフォルダと同じ「番号-名前」の形
OTHER = "90-other"           # 工程の文字が分からない文書

# 客先のレビュー指摘表（DOC-P15）。全部の文書の分を 1 つのフォルダ（DOC-P15 のフォルダの下の REVIEW_FOLDER）に置く
REVIEW_FOLDER = "_review"
REVIEW_DIR = f"{STAGES['P']}/{REVIEW_FOLDER}"
REVIEW_TEMPLATE = "雛形"
REVIEW_LEDGERS = "取り込んだ台帳"
REVIEW_PREFIX = "DOC-P15_レビュー指摘表_"
REVIEW_INNER_PREFIX = f"_{REVIEW_PREFIX}社内_"   # 社内（受託側の中）のレビューの台帳。客先に渡さない
REVIEW_EFFORT = "_DOC-P15_レビューの工数_社内.xlsx"   # 社内の工数の記録
REVIEW_INNER_SUMMARY = "_DOC-P15_レビューの工数と品質_社内.xlsx"   # 社内の集計

# 人が置くものの受け口（名前が _ で始まるので、作り直し・--check・Pages の外）
INCOMING = "_incoming"
DONE = "done"


def join(*parts: str) -> str:
    """空でない部分を / でつなぐ。"""
    return "/".join(p for p in parts if p)


# ---------------------------------------------------------------- 文書
def stage_dir(d: dict) -> str:
    """工程のフォルダ。成果物一覧（builtin: deliverables）は直下なので空。"""
    if d.get("builtin") == "deliverables":
        return ""
    if d.get("supplement"):
        return SUPPLEMENT
    m = re.match(r"DOC-([A-Z])\d{2}", str(d.get("id", "")))
    return STAGES.get(m.group(1), OTHER) if m else OTHER


def doc_dir(d: dict) -> str:
    """文書のファイルを置くフォルダ（今は工程のフォルダの直下）。"""
    return stage_dir(d)


def file_part(d: dict) -> str:
    """ファイル名の名前の部分。目録の file_name（無ければ name から括弧を除いたもの）から、ファイル名に使えない字を除く。"""
    name = str(d.get("file_name") or re.sub(r"（.*?）|\(.*?\)", "", str(d.get("name") or "")))
    return re.sub(r'[\\/:*?"<>|\s]+', "", name) or "文書"


def file_stem(d: dict) -> str:
    """{成果物 ID}_{名前}。Pages に出さない文書は先頭に _ を付ける（tools/tailor.py の published）。

    版はファイル名に入れない（承認のたびに名前が変わると Git の履歴と Pages のリンクが切れる）。版は表紙と成果物一覧に出す。"""
    return f"{'' if tailor.published(d) else '_'}{d['id']}_{file_part(d)}"


def doc_file(d: dict, ext: str) -> str:
    return join(doc_dir(d), f"{file_stem(d)}.{ext}")


# ---------------------------------------------------------------- 1 件 1 ファイル（目録の each）
def item_folder(d: dict) -> str:
    """1 件 1 ファイルの設計書を置くフォルダの名前。"""
    each = d.get("each") if isinstance(d.get("each"), dict) else {}
    return str(each.get("folder") or d.get("file_name") or d.get("name"))


def item_file(d: dict, name: str, base: str | None = None) -> str:
    """1 件のファイル。name は拡張子の前（{行の ID}_{名前}）。base は文書のフォルダを差し替えるとき（雛形の道具など）。"""
    return join(doc_dir(d) if base is None else base, item_folder(d), f"{name}.xlsx")


# ---------------------------------------------------------------- レビュー指摘表
def review_name(d: dict) -> str:
    """DOC-P15_レビュー指摘表_{成果物 ID}_{成果物のファイル名}.xlsx（Pages に出さない文書も、台帳の名前に _ は付けない）。"""
    return f"{REVIEW_PREFIX}{d['id']}_{file_part(d)}.xlsx"


def review_inner_name(d: dict) -> str:
    """_DOC-P15_レビュー指摘表_社内_{成果物 ID}_{成果物のファイル名}.xlsx。"""
    return f"{REVIEW_INNER_PREFIX}{d['id']}_{file_part(d)}.xlsx"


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
