"""person_name — 承認した人・答えた人の欄に書けない名前の表（1 か所だけ）。

使う所: 確定した試験を外す承認（lock_release.py）・警告を残す理由（check_levels.py）・照らしを外す承認（tech_fit.py）・実装の範囲に答えた人（build_scope.py）。
人の名前かは機械では分からないので、人の名前でないと分かる物だけを断る: 空・様式の見本のまま・決まっていない印・道具やモデルの名前・役割の名前。
役割を受ける欄（残す理由の承認した人は「業務の担当」と書く）では、roles=True にして役割だけを通す。
名前を足すときは、ここと tests/tools/test_person_name.py の両方に足す。標準ライブラリだけで書く。
"""
from __future__ import annotations

import pathlib
import re
import unicodedata

AGENTS = ".claude/agents"
_TOOLS = "claude|opus|sonnet|haiku|fable|anthropic|openai|chatgpt|gpt|codex|gemini|copilot|cursor|dependabot|renovate|github-?actions?"
_TITLE = "部長|課長|係長|主任|社長|役員"
_WORK = "担当|責任|承認|管理|実装|発注|受注|開発|設計|運用|利用|決裁|確認|作成|試験|検証|依頼|代表|監督|技術|業務"
# 種類 → (名前の全部が当たる形, 途中に入っていても当たる形)。空白を除き、全角の英数をそろえた名前に当てる
TABLE = {
    "空": (r"[\W\d_]*", None),
    "見本のまま": (r"[(<\[{「『【〈《].*[)>\]}」』】〉》]|x+|foo|test|テスト|example|sample|名前|氏名", r"の名前|アカウント名|yourname"),
    "決まっていない": (r"tbd|todo|n/a|na|none|null|ok|yes|done|auto|system|未定|未記入|未確認|保留|な?無?し|承認(済み?)?|済み?|はい|自動.*|だれか|誰か|自分|私|someone|anyone", None),
    "道具か AI の名前": (r"claude.*|devin|bot|assistant|lead|loop-main|(案件)?リード|担当|統括|オーケストレーター",
                  rf"(?<![A-Za-z])(AI|{_TOOLS})(?![a-z])|\[bot\]|[-_]bot$|エージェント|人工知能"),
    "役割の名前": (rf".*(({_WORK})者|担当|リーダー|リード|オーナー|統括|マネー?ジャー?|レビュー?アー?|レビュワー|エンジニア|デザイナー|プログラマー?|発注元|発注側|受注側|開発側|客先|顧客|お客様|チーム)|(.*の)?({_TITLE})"
              r"|p[mlo]|pmo|人|本人|人間|承認した人|human|person|user|owner|admin|manager|leader|engineer|developer|tester|customer|client|reviewer|approver|root|team", None),
}
ROLE = "役割の名前"


def plain(text) -> str:
    """名前を比べる形。全角の英数・いろいろな横棒・空白の違いをそろえる。"""
    return re.sub(r"\s+", "", re.sub(r"(?<=[A-Za-z])[‐‑‒–—―−ー](?=\d)", "-", unicodedata.normalize("NFKC", str(text))))


def problem(name, *tops: pathlib.Path, roles: bool = False) -> str:
    """書けない名前なら、その種類。書けるなら空。tops は案件の根（担当の定義の名前も、道具の名前とみなす）。"""
    if not isinstance(name, str):
        return "空"
    p = plain(name)
    forms = {p, re.sub(r"(?<=.)[(（].*[)）]$", "", p)}                     # 案件リード（無人）も、案件リードと読む
    for kind, (whole, part) in TABLE.items():
        if kind == ROLE and roles:
            continue
        if any(re.fullmatch(whole, x, re.I) or part and re.search(part, x, re.I) for x in forms):
            return kind
    return "道具か AI の名前" if p.lower() in {x.stem for top in tops for x in (top / AGENTS).glob("*.md")} else ""
