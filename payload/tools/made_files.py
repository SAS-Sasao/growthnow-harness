"""made_files — deliverables/ のファイルのうち、道具（tools/render.py）が作った物を見分ける。作り直しで消してよいのはそれだけ。

見分け方は 2 つ。
1. 記録（.harness/made-files.txt。客先に渡す deliverables/ には置かない）: 作り直すたびに、作った物の指紋と置き場所を、名前順に
   1 行 1 ファイルで書く。次に消すのは、記録にあり、中身が作った時のままの物だけ。Office のファイルは、中身が違っても人が保存した跡が無ければ道具の物とする（枝を合わせた時など）。
   名前を変えた写し・人が足した物は記録に無いので残る。目録から外れた後に人の直しが見つかった物も残る
   記録に衝突の印や同じ物の行が 2 つあるときは、読める行を合わせて使い、どちらかの指紋と合えば道具の物とする。行の無い物・読めない物は残る
2. 記録の無い案件（この版より前に作った案件の最初の 1 回）: 次の 2 つがそろう物だけを道具の物とする
   - 文書の中の印: Excel・Word は、作成と更新の日時が同じ 0 時ちょうど・作成者と更新者が空か昔の版の道具の名前・zip の中の時刻が固定の値。
     PowerPoint は、その日時と名前に加え、スライドの生成器の記録（render_slides.STAMP_KEY）。HTML は render.page が書く頭と終わりの形
     （人が HTML を直に直した跡は、ここでは分からない）
   - 置き場所と名前の組: 今と前の目録から、道具が作り得るもの（tools/deliverable_paths.py の MadePlaces）。人が取った控えも印を持つので、
     別のフォルダの同名の写し・名前を変えた写しは、ここで分けて残す

迷う物は残して知らせる（消した物は戻しにくく、残った物は人が消せる）。
"""
from __future__ import annotations

import hashlib
import html
import pathlib
import re
import zipfile

RECORD = ".harness/made-files.txt"     # 案件のルートから。lock.yaml（同期の記録）とは別
HEAD = "# 道具が作った成果物の指紋と置き場所（deliverables/ から）。tools/render.py が書く。手で直さない。成果物と同じコミットに入れる"
ROW = re.compile(r"([0-9a-f]{16})  (\S.*)")
KEPT_HEAD = "道具が作った物ではないので残したファイル"
GONE_HEAD = "目録から外れた・置き場所の変わった古い生成物を消した"
OFFICE = (".xlsx", ".docx", ".pptx")
MAKERS = ("", "開発側")               # 道具が書いてきた作成者（今の版は空）
MAKER_PREFIX = "GrowthNow ハーネス"    # 0.7 の途中までの作成者
SLIDES = '"growthnow-slides"'          # render_slides.STAMP_KEY
CORE = "docProps/core.xml"
FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)   # render_forms.FIXED_ZIP_TIME と同じ
HTML_HEAD = re.compile(r'<link rel="stylesheet" href="(?:\.\./)*assets/doc\.css"|<style>\s*:root\{--bg:#fbfbf8;')   # 後ろは docs/rendered の頃の形
HTML_TAIL = re.compile(r"(?:<script src=\"(?:\.\./)*assets/doc\.js\"></script>|</main>)</body></html>\s*$")


def digest(path: pathlib.Path) -> str:
    """中身の指紋。文字のファイルは、Git が改行を変えても同じになるようにする。"""
    data = path.read_bytes()
    if path.suffix not in OFFICE:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()[:16]


def read(root: pathlib.Path) -> dict[str, set[str]] | None:
    """{deliverables/ からのパス: 指紋の集まり}。記録が無ければ None。衝突の印と読めない行は飛ばす（その行の物は記録に無いので残る）。
    枝を合わせた時に両側の行が残っていれば、同じ物に指紋が 2 つ以上ある。"""
    try:
        text = (pathlib.Path(root) / RECORD).read_bytes().decode("utf-8-sig", errors="replace")
    except OSError:
        return None
    files: dict[str, set[str]] = {}
    for m in filter(None, map(ROW.fullmatch, text.splitlines())):
        files.setdefault(m.group(2), set()).add(m.group(1))
    return files


def _save(root: pathlib.Path, files: dict[str, set[str]]) -> None:
    p = pathlib.Path(root) / RECORD
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join([HEAD, *(f"{x}  {k}" for k in sorted(files) for x in sorted(files[k]))]) + "\n", encoding="utf-8")


def write(root: pathlib.Path, out: pathlib.Path, rels) -> None:
    """いま作った物の記録を書き直す。"""
    _save(root, {r: {digest(out / r)} for r in set(rels) if (out / r).is_file()})


def outdated(root: pathlib.Path, out: pathlib.Path, rels) -> int:
    """いまの成果物と記録が合わない数（記録のコミット忘れ・枝を合わせた後に作り直していない）。"""
    files = read(root) or {}
    return sum(1 for r in set(rels) if (out / r).is_file() and files.get(r) != {digest(out / r)})


def follow(root: pathlib.Path, moves: list[tuple[str, str]]) -> None:
    """置き場所を移したときに、記録の置き場所も移す（何度呼んでも同じ）。"""
    files = read(root)
    if not files:
        return
    new = {dst: files[src] for src, dst in moves if src in files}
    if new:
        gone = {src for src, _ in moves} - set(new)
        _save(root, {**{k: v for k, v in files.items() if k not in gone}, **new})


def _tag(xml: str, name: str) -> str:
    m = re.search(rf"<{name}(?:\s[^>]*)?>([^<]*)</{name}>", xml)
    return m.group(1).strip() if m else ""


def marked(path: pathlib.Path) -> bool:
    """道具が書いた印があり、人が保存した跡が無いか。"""
    try:
        if path.suffix == ".html":
            text = path.read_text(encoding="utf-8")
            return bool(HTML_HEAD.search(text) and HTML_TAIL.search(text[-200:]))
        if path.suffix not in OFFICE:
            return False
        with zipfile.ZipFile(path) as z:
            core = z.read(CORE).decode("utf-8")
            fixed = all(i.date_time == FIXED_ZIP_TIME for i in z.infolist())
    except (OSError, KeyError, UnicodeDecodeError, zipfile.BadZipFile):
        return False
    people = (_tag(core, "dc:creator"), _tag(core, "cp:lastModifiedBy"))
    if not all(x in MAKERS or x.startswith(MAKER_PREFIX) for x in people):
        return False
    made = _tag(core, "dcterms:created")
    if not made.endswith("T00:00:00Z") or made != _tag(core, "dcterms:modified"):
        return False
    return SLIDES in core.replace("&quot;", '"') if path.suffix == ".pptx" else fixed


def own(out: pathlib.Path, rel: str, record: dict[str, set[str]] | None, possible) -> bool:
    """out の下の rel が、道具が作ったままの物か（消してよいか）。possible は、道具が作り得る置き場所と名前か（記録の無いときに使う）。"""
    path = pathlib.Path(out) / rel
    if record is None:
        return marked(path) and possible(rel, path)
    return rel in record and (digest(path) in record[rel] or (path.suffix in OFFICE and marked(path)))


def cells(path: pathlib.Path) -> set[str]:
    """Excel のセルの文字。"""
    with zipfile.ZipFile(path) as z:
        xml = [z.read(n).decode("utf-8", "replace") for n in z.namelist() if n == "xl/sharedStrings.xml" or n.startswith("xl/worksheets/sheet")]
    return {html.unescape(re.sub(r"<[^>]+>", "", m[1])) for x in xml for m in re.findall(r"(?s)<(si|is)>(.*?)</\1>", x)}


def listing(head: str, rels, note: str = "") -> list[str]:
    """画面に出す行。名前は全部出す（同期の PR の本文は、この形を読んで写す。bin/sync_projects.py）。"""
    rels = sorted(rels)
    return [f"  {head} {len(rels)} 件{note}", *(f"    - {x}" for x in rels)] if rels else []
