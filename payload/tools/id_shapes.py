"""id_shapes — ID の形の定義は、ここ 1 か所に書く。

ID の形を見る道具はここから読み、自前で接頭の一覧や桁を書かない（tests/tools/test_id_shapes.py が落とす）。
形が道具ごとに散っていて桁を思い違えると、その参照は検査されずに黙って通る（画面の ID を 3 桁と書いていた）。
読むための形は桁を決めない。桁を決めるのは、新しく振る番号の書式の検査（FORMAT）だけにする。
"""
from __future__ import annotations

import re
import unicodedata

# 参照の実在を spec_check の Y3 が見る接頭
CHECKED_KINDS = ("RFP", "IN", "RQ", "TM", "SH", "Q", "INQ", "BR", "BP", "FN", "NF", "AR", "IS", "RK", "ES", "BT", "SC", "RP",
                 "IF", "DP", "ADR", "MD", "EN", "API", "RL", "UT", "DC", "TS", "IT", "XT", "ST", "CE", "DA", "TL",
                 "AT")   # AT: 受入テストのシナリオ（acceptance-tests.yaml）。XT・ST: 外部結合・総合テストのシナリオ
# 原本にあるが、実在を Y3 が見ない接頭（定義の場所が ID の登録簿に無い。汎用版の backlog 272）
# 運用の作業 OW・手順 OP・監視 OA・引き渡す物 HO・操作 UM は、tools/ops_docs.py の OM が見る
# 画面の型 PT と共通部品 PA は、画面の共通化の検査（tools/common_scan.py の UI）が見る
UNCHECKED_KINDS = ("BK", "CF", "CM", "CP", "CR", "CS", "CT", "DF", "EC", "ENV", "FL", "HO", "IM", "IP", "LA", "LS", "MAP", "MC", "MIG", "MN",
                   "MP", "MR", "MS", "MSG", "MT", "NW", "OA", "OC", "OP", "OW", "PA", "PH", "PT", "SK", "SS", "SV", "TR", "UM")
KINDS = CHECKED_KINDS + UNCHECKED_KINDS

# ---------------------------------------------------------------- 方法の台帳（tools/methods.py）の ID
# 方法の ID（MT-PM-01）は、移行の MT-数字 と別の種類で、接頭のあとに英字の分野を挟む。ほかの形がその中の一部（PM-01・RQ-04）を
# 別の ID と読まないように、下の形はどれも NOT_IN_METHOD を頭に置く。方法の ID を丸ごと読むのは METHOD_RE だけ
METHOD_DOMAINS = ("PM", "RQ", "DS", "IM", "TS", "RV", "SC", "MG", "OP", "WR", "UI", "KZ", "CI")
METHOD_ID = r"MT-[A-Z]{2,3}-\d{2}"                                                                # 読む形（分野は 2〜3 字）
METHOD_FORMAT = rf"MT-(?:{'|'.join(METHOD_DOMAINS)})-\d{{2}}"                                      # 振る書式（分野は決めた一覧）
METHOD_RE = re.compile(rf"(?<![A-Za-z0-9_-]){METHOD_ID}(?![A-Za-z0-9_])")
NOT_IN_METHOD = (rf"(?<!MT-)(?<!MT-[A-Z])(?<!MT-[A-Z]{{2}})(?!{METHOD_ID}(?![A-Za-z0-9_]))"
                 r"(?!(?<=M)T-[A-Z]{2,3}-\d{2}(?![A-Za-z0-9_]))")                                   # 方法の ID の頭・中では読まない
SOURCE_FORMAT = r"SRC-[A-Za-z0-9-]+"                                                                # 台帳の出典
CUSTOM_FORMAT = r"CU-\d{2}"                                                                         # 台帳の出典の無い慣習
WRITER_FORMAT = r"個人-\d{2,3}"                                                                     # 実務の記事の個人の書き手の番号


def of(*kinds: str, capture: bool = False) -> str:
    """決まった接頭の参照を読む形（文字列）。of("SH") / of("BT", "IF")。capture は番号を組にする。"""
    head = kinds[0] if len(kinds) == 1 else f"(?:{'|'.join(kinds)})"
    return rf"{head}-(\d+)" if capture else rf"{head}-\d+"


# 新しく振る番号の書式（桁を含む。合わなければ道具がエラーを出すので、黙って通ることはない）
FORMAT = {"CE": r"CE-\d{3}", "CR": r"CR-\d{3,}", "DA": r"DA-\d{2}", "IB": r"IB-\d{4,}", "SS": r"SS-\d{2}"}
HF_RE = re.compile(r"\bHF-\d+\b")                                                     # 汎用版への要望（harness-feedback.yaml の HF-NNN）

# 参照の項目で読む ID。問合せの候補の番号（C-SC-NN）は画面の ID と読まない
REF_RE = re.compile(rf"\b(?<!\bC-){NOT_IN_METHOD}((?:{'|'.join(CHECKED_KINDS)})-\d+)\b")

# 図の箱と文でリンクにする ID（図に出す種類だけ）
FIGURE_KINDS = ("RFP", "IN", "RQ", "TM", "SH", "BR", "BP", "FN", "NF", "AR", "INQ", "WBS", "RK", "IS", "ES", "DC", "TS", "Q", "MT", "CM")
FIGURE_RE = re.compile(rf"\b{NOT_IN_METHOD}(?:{'|'.join(FIGURE_KINDS)})-\d+\b")

# 接頭を決めない形
_BODY = NOT_IN_METHOD + r"[A-Z]{1,4}-[A-Z]{0,3}\d{1,4}(?:-[A-Z0-9]{1,4})*"
BODY_RE = re.compile(_BODY)
PARTS_RE = re.compile(r"^(?P<head>[A-Z]{1,4})-(?P<num>[A-Z]{0,3}\d{1,4}(?:-[A-Z0-9]{1,4})*)$")   # 接頭と番号に分ける
TEXT_RE = re.compile(rf"(?<![A-Za-z0-9_-])({_BODY})(?![A-Za-z0-9_])")                             # 文の中の ID
# リンクにする ID と文書の番号（HTML を作る側と、リンクの抜けを見る側で同じ形を使う）
LINK_RE = re.compile(r"(?<![A-Za-z0-9_-])((?:DOC-[A-Z]\d{2}(?:-[A-Z0-9]+)?)|(?:[A-Z]{1,4}-\d{1,4}(?:\.\d+)*))(?![A-Za-z0-9_]|-\d)")
ROW_RE = re.compile(r"(?<![A-Za-z0-9_-])[A-Z]{1,4}-\d{2,4}(?![A-Za-z0-9_])")                     # 原本の行の ID
NUMBERED_RE = re.compile(NOT_IN_METHOD + r"[A-Z]{1,4}-\d+")
WORDED_RE = re.compile(NOT_IN_METHOD + r"[A-Z]{1,4}-\w+")
PEOPLE_RE = re.compile(r"\b" + NOT_IN_METHOD + r"(?:[A-Z]{1,4}-[A-Z]{0,3}\d{1,3}(?:-[A-Z0-9]{1,4})*)\b")
PROSE_RE = re.compile(r"\b(?!DOC-)" + NOT_IN_METHOD + r"[A-Z]{1,4}-[A-Z]{0,3}\d{1,3}(?:-[A-Z0-9]{1,4})*\b")
ONLY_IDS_RE = re.compile(r"^\s*[A-Z]{1,5}-[A-Z0-9]+(?:[-.][A-Z0-9]+)*(?:〜\d+)?"
                         r"(?:\s*[・、]\s*[A-Z]{1,5}-[A-Z0-9]+(?:[-.][A-Z0-9]+)*(?:〜\d+)?)*\s*$")   # ID（の並び）だけの文字
PAREN_ID_RE = re.compile(r"[（(]?" + NOT_IN_METHOD + r"[A-Z]{1,4}-\d{2,4}[）)]?")                                        # かっこで添えた ID
ANY_RE = re.compile(r"(?<![A-Za-z0-9_-])[A-Z]{1,4}-\d{1,4}(?![A-Za-z0-9_])")                     # 桁を問わない行の ID
PREFIX_NUM = r"[A-Z]{1,6}(?:-[A-Z]{1,4})?-\d+"                                                   # 2 段の接頭（DOC-A-01 など）も
PREFIXED_RE = re.compile(r"^([A-Z]{1,6}(?:-[A-Z]{1,4})?)-\d+$")                                  # 接頭を組に取る
FILE_HEAD_RE = re.compile(r"^[A-Z]+[0-9]*(?:-[0-9]+)+$")                                           # 1 件 1 ファイルの文書の名前の頭（SC-01・BP-01-02。枝番も）
# 値の全体が ID・章の番号（書式の値を空にするときに残す）
VALUE_RE = re.compile(r"^(?:[A-Z]{1,6}(?:-[A-Z0-9]{1,8})+(?:[.#][^\s、。]*)?|[A-F](?:\.\d+)+|\d+(?:\.\d+)*)$")
ACRONYM_NUMBER = NOT_IN_METHOD + r"[A-Z]{2,}-\d"                                                                   # 文に ID があるか
TAG_ID = NOT_IN_METHOD + r"[A-Z]{2,3}-\d{2,3}"                                                                     # シナリオのタグの ID
CANDIDATE = r"C-[A-Z]{2,3}-\d{2,3}"                                                                # 採番前の問合せの候補
CANDIDATE_LOOSE = r"C-[A-Z]{2,}-\d+"
TEST_NAME_UT = r"(?<![A-Za-z])UT_?(\d+)"   # テストの関数の名前の中の UT 番号（test_UT_001_…。桁は決めない。input_1 は読まない）

# ---------------------------------------------------------------- 形の違う参照（spec_check の Y6）
# 参照の項目の値が ID のつもりなのに形が違うと、どの検査も読まずに通る（SC-01a・SC01・SC－01・sc-01）
NOT_A_REF = {"", "TBD", "—", "-", "－", "なし", "無し"}
_KIND_ALT = "|".join(sorted(KINDS, key=len, reverse=True))
_SEP = r"[\s\-‐‑‒–—―−ー_.]"
SHAPE_RE = re.compile(rf"(?<![A-Za-z0-9_]){NOT_IN_METHOD}(?:{CANDIDATE_LOOSE}|(?:{_KIND_ALT})-\d+)(?![A-Za-z0-9_])")
# ID の書き損じに見える形（区切りが無いものは 2 桁以上だけ。EC2・Q3 のような語を拾わない）
LOOSE_RE = re.compile(rf"{NOT_IN_METHOD}(?:C{_SEP}+)?(?:{_KIND_ALT})(?:{_SEP}+\d+|\d{{2,}})(?:[-_.]?[A-Za-z]{{1,3}})?", re.I)


def malformed(value: str, id_only: bool) -> bool:
    """参照の項目の値が、ID の形に合わないのに黙って通るものか。

    地の文も書く項目では、値の全体が ID の書き損じに見えるものだけ。ID だけを書く項目では、ID を 1 つも含まない値と、
    含んでいても残りに書き損じがある値も。
    """
    v = value.strip()
    if v in NOT_A_REF:
        return False
    if LOOSE_RE.fullmatch(unicodedata.normalize("NFKC", v)) and not SHAPE_RE.fullmatch(v):
        return True
    if not id_only:
        return False
    if not SHAPE_RE.search(v):
        return True
    return bool(LOOSE_RE.search(unicodedata.normalize("NFKC", SHAPE_RE.sub(" ", v))))
