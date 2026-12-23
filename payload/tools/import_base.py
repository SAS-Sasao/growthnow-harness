"""取り込みの前の基準の確かめ（backlog 185）。原本に書き戻す道具が共通で使う。

取り込みの基準は 2 つある。(1) 人に渡した文書を作った時の原本、(2) 案を作った時の原本。どちらかが今の原本と違えば、
新しい値を古い値に戻しうるので、何も書かない。基準が無い・読めないときも同じにする。
上書きは、人が確かめて ACCEPT を付けたときだけで、通した理由を記録に残す（人がいない間は、権限の表の W10 が止める）。

使っている方法は楽観的な排他（Fowler「Optimistic Offline Lock」）で、返し方は HTTP の条件つきの更新に合わせる。
- 比べるのは中身の指紋（RFC 9110 13.1.1 If-Match の強い比較に当たる）。時刻は使わない
- 違えば何も書かない（同 13.1.1。HTTP の 412 に当たる）。基準の無い書き込みは受けない（RFC 6585 3 の 428 に当たる）。どちらもやり直し方を返す
- 比較と書き込みを離さない（swap）
守るのは、うっかりの上書きである。plan.json や文書の中の記録を書き換える相手は対象にしない。

- 指紋: {原本のパス（root から）: sha256 の先頭 16 字}。無いファイルは None
- 文書の刻印: 作った時の指紋を、生成物の中に書く。xlsx・docx は文書のプロパティ（説明。今ある注記の後ろに足す）、html は meta、
  pptx はスライドの生成器が書く記録（render_slides の作った元）を読む
- 使い方: 案を作る時に snapshot(root, 書き先) を案に入れる → 適用の時に require(root, 案の指紋, 書き先, accept, 何の) を呼ぶ。
  人が直して返した文書は、require(root, read_stamp(文書), 書き先, accept, 文書の名前) を呼ぶ
"""
from __future__ import annotations

import hashlib
import html as H
import json
import os
import pathlib
import re
import shutil
import zipfile

ACCEPT = "--accept-changed-base"
KEY = "growthnow-base"
CORE = "docProps/core.xml"
DC = "http://purl.org/dc/elements/1.1/"
META_RE = re.compile(rf'<meta name="{KEY}" content="([^"]*)">')
MARK = f"\n{KEY}:"   # 説明の欄で、注記と刻印を分ける目印


class BaseChanged(ValueError):
    """基準が違う・分からない。文は、そのまま人に見せる。"""


def digest(path: pathlib.Path) -> str | None:
    path = pathlib.Path(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.is_file() else None


def snapshot(root: pathlib.Path, rels) -> dict:
    return {r: digest(pathlib.Path(root) / r) for r in sorted(set(rels))}


def differences(root: pathlib.Path, base, targets=()) -> list[str]:
    """基準と今の原本の違い。空なら書いてよい。targets（書き先）で基準に無いものは、変わったかを確かめられないので違いに数える。"""
    if not isinstance(base, dict) or not base:
        return ["作った時の原本の記録が無い・読めない"]
    out = []
    for rel, h in sorted(base.items()):
        now = digest(pathlib.Path(root) / rel)
        if now != h:
            out.append(f"原本が無くなった: {rel}" if now is None else f"原本が変わった: {rel}")
    out += [f"書き先の、作った時の記録が無い: {t}" for t in sorted(set(targets)) if t not in base]
    return out


def require(root: pathlib.Path, base, targets, accept: bool, what: str) -> list[str]:
    """違いがあれば BaseChanged。accept（人の指定）があれば通し、記録に残す文を返す。"""
    found = differences(root, base, targets)
    if not found:
        return []
    if not accept:
        raise BaseChanged(f"{what}: " + "・".join(found))
    return [f"{ACCEPT} の指定で通した（{what}）: {x}" for x in found]


def same(now, then, what: str) -> None:
    """書き換える値そのものが、案を作った時のままか。違えば、別の人の直しを消すので、指定があっても書かない。"""
    if now != then:
        raise ValueError(f"{what} が案を作った後に変わった（案を作り直す）")


def swap(path: pathlib.Path, read: str, new: str) -> None:
    """読んだ時の中身のままなら new に入れ替える（compare-and-swap）。比べた後に入った別の保存を消さないために、書く直前にもう一度比べる。
    別の名前に書いてから置き換えるので、書きかけは残らない。比べると置き換えるの間の瞬間は、ファイルでは塞げない。"""
    path = pathlib.Path(path)
    tmp = path.with_name(path.name + ".importing")
    tmp.write_text(new, encoding="utf-8")
    shutil.copymode(path, tmp)
    if path.read_text(encoding="utf-8") != read:
        tmp.unlink()
        raise ValueError(f"{path.name} が書く直前に変わったので書かなかった。案を作り直す（先に書いた原本があれば git diff で確かめる）")
    os.replace(tmp, path)


def how_to_fix(redo: str) -> str:
    """止めた時に人に出す直し方。redo は道具ごとのやり直しの手順。"""
    return f"何も書かなかった。{redo}。原本の新しい値を上書きしてよいと人が確かめたときだけ、{ACCEPT} を付ける"


# ---------------------------------------------------------------- 文書の刻印
def write_stamp(path: pathlib.Path, base: dict) -> None:
    """xlsx・docx・html に、作った時の原本の指紋を書く。同じ中身なら同じバイト列のまま。"""
    path = pathlib.Path(path)
    value = json.dumps(base, ensure_ascii=False, sort_keys=True)
    if path.suffix == ".html":
        meta = f'<meta name="{KEY}" content="{H.escape(value, quote=True)}">'
        text = META_RE.sub("", path.read_text(encoding="utf-8"))
        path.write_text(text.replace("</head>", meta + "</head>", 1), encoding="utf-8")
    elif path.suffix in (".xlsx", ".docx"):
        from lxml import etree
        with zipfile.ZipFile(path) as z:
            parts = [(i, z.read(i)) for i in z.infolist()]
        for n, (info, data) in enumerate(parts):
            if info.filename == CORE:
                core = etree.fromstring(data)
                el = core.find(f"{{{DC}}}description")
                if el is None:
                    el = etree.SubElement(core, f"{{{DC}}}description", nsmap={"dc": DC})
                el.text = (el.text or "").split(MARK)[0] + MARK + value
                parts[n] = (info, etree.tostring(core, xml_declaration=True, encoding="UTF-8", standalone=True))
        with zipfile.ZipFile(path, "w") as z:
            for info, data in parts:
                z.writestr(info, data)


def read_stamp(path: pathlib.Path) -> dict | None:
    """文書の刻印の指紋。無い・読めないときは None（呼ぶ側は require で止まる）。"""
    path = pathlib.Path(path)
    try:
        if path.suffix == ".html":
            m = META_RE.search(path.read_text(encoding="utf-8"))
            got = json.loads(H.unescape(m.group(1))) if m else None
        elif path.suffix == ".pptx":
            import render_slides
            got = (render_slides.read_stamp(path) or {}).get("sources")
        else:
            from lxml import etree
            with zipfile.ZipFile(path) as z:
                el = etree.fromstring(z.read(CORE)).find(f"{{{DC}}}description")
            text = (el.text or "") if el is not None else ""
            got = json.loads(text.rsplit(MARK, 1)[1]) if MARK in text else None
    except Exception:   # noqa: BLE001  壊れた文書・別の形式は「記録が無い」と同じ
        return None
    return got if isinstance(got, dict) and got else None
