"""quote_cuts（Y5 の直しを機械でする道具）。"""
import pathlib

import pytest
import quote_cuts
import spec_check
import yaml

SCREEN = "specs/design/main/screens/SC-01.yaml"
BODY = """# 見出し
messages:
  - {id: MSG-01, text: 1,000 件を超えました, kind: エラー}   # 注
  - {id: MSG-02, text: 数量は 1〜9,999 で入れてください}
items: [在庫（引当, 返品, 訂正）, 出荷]
fields:
  - {name: 金額, type: decimal(12,0), note: it's "A", B}
rates: [0.01,999.99]
"""


def put(root: pathlib.Path, rel: str, text: str, raw: bytes | None = None) -> pathlib.Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(raw if raw is not None else text.encode("utf-8"))
    return p


def test_指定が無ければ書き換えずに差分を出す(tmp_path, capsys):
    p = put(tmp_path, SCREEN, BODY)
    assert quote_cuts.main(["--root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert p.read_text(encoding="utf-8") == BODY
    assert f"+++ b/{SCREEN}" in out and "text: '1,000 件を超えました', kind: エラー}   # 注" in out and "--write" in out


def test_write_で直すと値が元の全体になり_Y5_が無くなる(tmp_path, capsys):
    p = put(tmp_path, SCREEN, BODY)
    assert quote_cuts.main(["--root", str(tmp_path), "--write"]) == 0
    text = p.read_text(encoding="utf-8")
    assert spec_check.flow_cuts(text) == []
    d = yaml.safe_load(text)
    assert d["messages"][0] == {"id": "MSG-01", "text": "1,000 件を超えました", "kind": "エラー"}
    assert d["messages"][1]["text"] == "数量は 1〜9,999 で入れてください"
    assert d["items"] == ["在庫（引当, 返品, 訂正）", "出荷"]
    assert d["fields"][0] == {"name": "金額", "type": "decimal(12,0)", "note": 'it\'s "A", B'}
    assert d["rates"] == [0.01, 999.99]
    assert text.startswith("# 見出し\n") and "# 注\n" in text
    assert "直した 5 件" in capsys.readouterr().out


def test_BOM_と_CRLF_を保つ(tmp_path):
    raw = "\ufeffa:\r\n  - {t: 1,000 件}\r\n  - {t: 長い値は 2\r\n     行にまたがる, 続き}\r\n".encode("utf-8")
    p = put(tmp_path, "docs/x.yaml", "", raw)
    assert quote_cuts.main(["--root", str(tmp_path), "--write"]) == 0
    after = p.read_bytes()
    assert after.startswith("\ufeff".encode("utf-8")) and b"{t: '1,000 " in after and after.count(b"\r\n") == 3
    assert yaml.safe_load(after.decode("utf-8-sig"))["a"][1]["t"] == "長い値は 2 行にまたがる, 続き"


@pytest.mark.parametrize("body", [
    "a:\n  - {t: 1,   # 途中の注\n     000 件}\n",
    "a:\n  - {t: &x 1,000 件}\n",
    'a:\n  - {t: "引用符の値", 続き}\n',
])
def test_機械で直せない形は書き換えずに知らせる(tmp_path, capsys, body):
    p = put(tmp_path, "docs/x.yaml", body)
    assert quote_cuts.main(["--root", str(tmp_path), "--write"]) == 1
    assert p.read_text(encoding="utf-8") == body
    assert "手で直す" in capsys.readouterr().out


def test_直す所が無ければ_0(tmp_path, capsys):
    put(tmp_path, "docs/x.yaml", "a: [1,200,300]\n")
    assert quote_cuts.main(["--root", str(tmp_path), "--write"]) == 0
    assert "直す所は無い" in capsys.readouterr().out
