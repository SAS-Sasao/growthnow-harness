"""雛形集の見本（docs/templates/blank/）と、同期で案件に配らないことのテスト。

見本は payload/tools/blank_templates.py が作る（中身の作り直しは payload の環境が要るので、ここではファイルの有無を見る）。
"""
from __future__ import annotations

import pathlib

import yaml

import harness_lib as hl

ROOT = pathlib.Path(__file__).resolve().parents[2]
BLANK = ROOT / "docs/templates/blank"
REMAKE = "`cd payload && uv run python tools/blank_templates.py` で作り直してコミットする"


def documents() -> list[dict]:
    catalog = yaml.safe_load((ROOT / "payload/docs/documents.yaml").read_text(encoding="utf-8"))
    return [d for d in catalog["documents"] if d.get("status") != "廃止"]


def test_目録の全部の文書に_形式ごとの見本がある():
    files = [p.relative_to(BLANK) for p in BLANK.rglob("*") if p.is_file()]
    missing = []
    for d in documents():
        have = {p.suffix[1:] for p in files if any(part.startswith(d["id"] + "_") for part in p.parts)}
        want = set(d.get("formats") or ["html"])
        if isinstance(d.get("form"), dict):
            want = {str(d["form"].get("kind") or "docx")}
        if want - have:
            missing.append(f'{d["id"]}: {"・".join(sorted(want - have))}')
    assert not missing, f"見本が無い。{REMAKE}: " + " / ".join(missing)


def test_生成した見本は_同期でも新しい案件でも配らない():
    manifest = hl.load_manifest(ROOT)
    for name in manifest["payloads"]:
        pdef = hl.payload_def(manifest, name)
        pdir = ROOT / pdef["dir"]
        assert not BLANK.is_relative_to(pdir)
        parts = hl.classify(pdir, pdef)
        sent = parts["sync"] + parts["template"]
        assert not [f for f in sent if f.startswith("docs/templates/blank/")]
        under = [f for f in sent if f.startswith("templates/blank/")]
        assert all(f.endswith((".yaml", ".md")) for f in under), under   # 配るのは空の原本と説明だけ
        assert under or name != "app"


# 検査の道具が出す誤りの文の目印（evidence_book の備考・check の文）。雛形に出たら、空の原本の例が書き方の誤った見本になっている
CHECK_ERROR_MARKS = ("仕様の書き方が誤り", "知らないキー", "は仕様に無い（", "エンティティ定義（specs/design")


def _texts(p: pathlib.Path) -> str:
    """見本の文字（xlsx・pptx・docx は zip の中の XML、html はそのまま）。"""
    import html
    import re
    import zipfile
    if p.suffix in (".xlsx", ".pptx", ".docx"):
        with zipfile.ZipFile(p) as z:
            raw = "".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist() if n.endswith(".xml"))
    else:
        raw = p.read_text(encoding="utf-8", errors="ignore")
    return re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]+>", "", raw)))   # 文字の塊・折り返しで切れた文もつなぐ


def test_空の雛形を描いた全部の文書に_検査の誤りの文が出ない():
    hits = [f"{p.relative_to(BLANK)}: {m}" for p in sorted(BLANK.rglob("*")) if p.is_file() and p.suffix in (".xlsx", ".pptx", ".docx", ".html")
            for m in CHECK_ERROR_MARKS if m in _texts(p)]
    assert not hits, f"雛形に検査の誤りの文が出ている（空の原本の例を書き方の正しい見本に直し、{REMAKE}）: " + " / ".join(hits)
