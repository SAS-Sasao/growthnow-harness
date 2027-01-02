"""公開の頁に置く空の見本（docs/templates/blank）は、元にした公的な様式の機密ラベルと印刷の Confidential を持たない。"""
import pathlib
import zipfile

BLANK = pathlib.Path(__file__).resolve().parents[2] / "docs/templates/blank"


def test_置いてある空の見本に_元の機関の印が無い():
    files = sorted(p for p in BLANK.rglob("*") if p.suffix in (".docx", ".xlsx", ".pptx"))
    assert files
    found = []
    for p in files:
        with zipfile.ZipFile(p) as z:
            for name in z.namelist():
                data = z.read(name) if name.endswith(".xml") else b""
                if name == "docMetadata/LabelInfo.xml" or b"MSIP_Label" in data or b"&amp;LConfidential" in data:
                    found.append(f"{p.relative_to(BLANK).as_posix()}: {name}")
    assert not found, "\n".join(found)
