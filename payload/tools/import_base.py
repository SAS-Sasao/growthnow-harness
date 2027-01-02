"""取り込みの前の基準の確かめ（backlog 185）。原本に書き戻す道具が共通で使う。

人に渡した文書を作った時の原本と、今の原本が、**書こうとしている項目で**違えば、新しい値を古い値に戻しうるので何も書かない。
基準が無い・読めないときも同じにする。上書きは、人が確かめて ACCEPT を付けたときだけで、通した理由を記録に残す。
案件リードに任せている間は、道具の側で ACCEPT を断る（lead_authority.refuse。文字の照合に頼らない）。

- 項目: 原本の YAML の中で、id を持つ行（items/FN-001）や、設定の 1 つのキー（system/name）。指紋は読んだ後の値から作るので、
  コメント・並び・書き方だけの直しや、別の項目の直しでは変わらない
- 刻印は客先に渡る文書に入るので、項目のキー（番号）もそのまま書かず指紋にする（内部の問合せの番号が漏れる）
- 文書の刻印: 作った時の {原本のパス: {項目: 指紋}} を生成物の中に書く。xlsx・docx は文書のプロパティ（説明。今ある注記の後ろに足す）、
  html は meta、pptx はスライドの生成器の記録（render_slides の作った元）の中
- 案の指紋: 案を作った後に置いたもの（文書・議事録）が差し替わっていれば、指定があっても書かない（digest）
- 使い方: 生成する時に write_stamp(文書, item_base(root, 作った元))。適用の時に、
  require(root, read_stamp(文書), [(原本, item_key(今の中身, path)), …], accept, 文書の名前)

使っている方法は楽観的な排他（Fowler「Optimistic Offline Lock」）で、返し方は HTTP の条件つきの更新に合わせる。
- 比べるのは中身の指紋（RFC 9110 13.1.1 If-Match の強い比較に当たる）。時刻は使わない
- 違えば何も書かない（同 13.1.1。HTTP の 412 に当たる）。基準の無い書き込みは受けない（RFC 6585 3 の 428 に当たる）
- 比較と書き込みを離さない（swap）
守るのは、うっかりの上書きである。plan.json や文書の中の記録を書き換える相手は対象にしない。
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

import source_yaml as yaml
import wbs_uid

ACCEPT = "--accept-changed-base"
KEY = "growthnow-base"
SLIDES = "growthnow-slides"   # render_slides.STAMP_KEY と同じ（pptx はその記録の中に base を持つ）
CORE = "docProps/core.xml"
DC = "http://purl.org/dc/elements/1.1/"
META_RE = re.compile(rf'<meta name="{KEY}" content="([^"]*)">')
MARK = f"\n{KEY}:"   # 説明の欄で、注記と刻印を分ける目印
NOTE = "作成時の記録"   # 注記の無い本の 1 行目。欄が改行で始まると、openpyxl で保存し直した本を Excel が開けない（xml:space が付く）
DEPTH = 3     # 項目のキーは 3 段まで。深い YAML（API 定義）で末端を全部持つと、刻印が 1 MB になる
_CACHE: dict = {}


class BaseChanged(ValueError):
    """基準が違う・分からない。missing は記録そのものが無い（この版より前の文書か、壊れている）。"""

    def __init__(self, what: str, found: list[str], missing: bool):
        super().__init__(f"{what}: " + "・".join(found))
        self.what, self.found, self.missing = what, found, missing


def digest(path: pathlib.Path) -> str | None:
    """置いたファイルそのものの指紋。案を作った時と同じかを見る。"""
    path = pathlib.Path(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.is_file() else None


def _plain(x):
    """指紋を取る形。キーを文字にそろえる（番号のキーは数になり、文字のキーと並べ替えられない）。"""
    if isinstance(x, dict):
        return {repr(k): _plain(v) for k, v in x.items()}
    return [_plain(v) for v in x] if isinstance(x, list) else x


def _h(value) -> str:
    return hashlib.sha256(json.dumps(_plain(value), ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()[:10]


def _seg(element: dict, index: int) -> str:
    return str(element["id"]) if isinstance(element.get("id"), str) else str(index)


def _units(x, at=()):
    """(項目のキー, 値)。行の並び（dict の list）は 1 行が 1 項目、ほかは DEPTH 段目か末端の値（値の list は丸ごと）。meta は数えない。"""
    if isinstance(x, dict) and x and len(at) < DEPTH:
        for k, v in x.items():
            if at or k != "meta":
                yield from _units(v, at + (str(k),))
    elif isinstance(x, list) and x and all(isinstance(v, dict) for v in x):
        for i, v in enumerate(x):
            yield "/".join(at + (_seg(v, i),)), v
    else:
        yield "/".join(at), x


def item_key(data, path) -> str:
    """原本の中の場所（get_at の path）が属する項目のキー。"""
    at, cur = [], data
    for p in path:
        if isinstance(cur, list):
            if cur and all(isinstance(v, dict) for v in cur):
                return "/".join(at + [_seg(cur[p], p)])
            break
        if len(at) >= DEPTH or not isinstance(cur, dict):
            break
        at.append(str(p))
        cur = cur[p]
    return "/".join(at)


def _items(path: pathlib.Path) -> dict:
    """1 つの原本の {項目: 指紋}。YAML でなければ全体を 1 項目にする。"""
    if not path.is_file():
        return {}
    st = path.stat()
    key = (str(path), st.st_mtime_ns, st.st_size)
    if key not in _CACHE:
        got = None
        if path.suffix in (".yaml", ".yml"):
            try:
                data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
                got = {k: _h(v) for k, v in _units(wbs_uid.hidden(data) if path.name == "plan.yaml" else data)}   # 計画の行の変わらない印は、人の直しではない
            except (yaml.YAMLError, UnicodeDecodeError):
                got = None
        _CACHE[key] = got if got is not None else {"": digest(path)}
    return _CACHE[key]


def item_base(root: pathlib.Path, rels) -> dict:
    """{原本のパス: {項目のキーの指紋: 値の指紋}}。"""
    return {r: {_h(k): v for k, v in _items(pathlib.Path(root) / r).items()} for r in sorted(set(rels))}


def changed_items(root: pathlib.Path, base: dict) -> list[str]:
    """基準の時にあって、今は値が違うか無い項目（原本:項目）。"""
    out = []
    for rel, then in sorted(base.items()):
        if not isinstance(then, dict):
            continue
        now = {_h(k): (k, v) for k, v in _items(pathlib.Path(root) / rel).items()}
        out += [f"{rel}:{now[h][0] if h in now else '（消えた項目）'}" for h, v in then.items() if now.get(h, (None, None))[1] != v]
    return out


def differences(root: pathlib.Path, base, targets=()) -> list[str]:
    """targets は [(原本のパス, 項目のキー)]。基準の時と今で違う項目を返す。空なら書いてよい。"""
    if not isinstance(base, dict) or not base:
        return ["作った時の原本の記録が無い・読めない"]
    out = []
    for rel, key in sorted(set(targets)):
        then = base.get(rel)
        if not isinstance(then, dict):
            out.append(f"{rel} は作った時の記録に無い")
        elif then.get(_h(key)) != _items(pathlib.Path(root) / rel).get(key):
            out.append(f"{rel} の {key} が作った後に変わった")
    return out


def require(root: pathlib.Path, base, targets, accept: bool, what: str) -> list[str]:
    """違いがあれば BaseChanged。accept（人の指定）があれば通し、記録に残す文を返す。"""
    found = differences(root, base, targets)
    if not found:
        return []
    if not accept:
        raise BaseChanged(what, found, not isinstance(base, dict) or not base)
    return [f"{ACCEPT} の指定で通した（{what}）: {x}" for x in found]


def same(now, then, what: str) -> None:
    """書き換える値そのものが、案を作った時のままか。違えば、別の人の直しを消すので、指定があっても書かない。"""
    if now != then:
        raise ValueError(f"{what} が案を作った後に変わった（案を作り直す）")


def swap(path: pathlib.Path, read: str, new: str) -> None:
    """読んだ時の中身のままなら new に入れ替える（compare-and-swap）。比べた後に入った別の保存を消さないために、書く直前にもう一度比べる。
    別の名前に書いてから置き換えるので、書きかけは残らない。比べると置き換えるの間の瞬間は、ファイルでは塞げない。"""
    path = pathlib.Path(path)
    if path.suffix in (".yaml", ".yml"):
        yaml.check_keys(read, new, path.name)
    tmp = path.with_name(path.name + ".importing")
    tmp.write_text(new, encoding="utf-8")
    shutil.copymode(path, tmp)
    if path.read_text(encoding="utf-8") != read:
        tmp.unlink()
        raise ValueError(f"{path.name} が書く直前に変わったので書かなかった。案を作り直す（先に書いた原本があれば git diff で確かめる）")
    os.replace(tmp, path)


ONLY_HUMAN = f"原本の新しい値を上書きしてよいと人が確かめたときだけ、人が {ACCEPT} を付ける"


# ---------------------------------------------------------------- 文書の刻印
def write_stamp(path: pathlib.Path, base: dict) -> None:
    """生成物に、作った時の項目の指紋を書く。同じ中身なら同じバイト列のまま。"""
    path = pathlib.Path(path)
    value = json.dumps(base, ensure_ascii=False, sort_keys=True)
    if path.suffix == ".html":
        meta = f'<meta name="{KEY}" content="{H.escape(value, quote=True)}">'
        text = META_RE.sub("", path.read_text(encoding="utf-8"))
        path.write_text(text.replace("</head>", meta + "</head>", 1), encoding="utf-8")
    elif path.suffix in (".xlsx", ".docx", ".pptx"):
        from lxml import etree
        with zipfile.ZipFile(path) as z:
            parts = [(i, z.read(i)) for i in z.infolist()]
        for n, (info, data) in enumerate(parts):
            if info.filename == CORE:
                core = etree.fromstring(data)
                el = core.find(f"{{{DC}}}description")
                if el is None:
                    el = etree.SubElement(core, f"{{{DC}}}description", nsmap={"dc": DC})
                if path.suffix == ".pptx":   # スライドの生成器の記録（JSON）の中に足す。記録の無い pptx には書かない
                    try:
                        info = json.loads(el.text or "")
                        info[SLIDES]["base"] = base
                    except (ValueError, KeyError, TypeError):
                        return
                    el.text = json.dumps(info, ensure_ascii=False, sort_keys=True)
                else:
                    el.text = ((el.text or "").split(MARK)[0].strip() or NOTE) + MARK + value
                parts[n] = (info, etree.tostring(core, xml_declaration=True, encoding="UTF-8", standalone=True))
        with zipfile.ZipFile(path, "w") as z:
            for info, data in parts:
                z.writestr(info, data)


def read_stamp(path: pathlib.Path) -> dict | None:
    """文書の刻印。無い・読めないときは None（呼ぶ側は require で止まる）。"""
    path = pathlib.Path(path)
    try:
        if path.suffix == ".html":
            m = META_RE.search(path.read_text(encoding="utf-8"))
            got = json.loads(H.unescape(m.group(1))) if m else None
        elif path.suffix == ".pptx":
            import render_slides
            got = (render_slides.read_stamp(path) or {}).get("base")
        else:
            from lxml import etree
            with zipfile.ZipFile(path) as z:
                el = etree.fromstring(z.read(CORE)).find(f"{{{DC}}}description")
            text = (el.text or "") if el is not None else ""
            got = json.loads(text.rsplit(MARK, 1)[1]) if MARK in text else None
    except Exception:   # noqa: BLE001  壊れた文書・別の形式は「記録が無い」と同じ
        return None
    return got if isinstance(got, dict) and got else None
