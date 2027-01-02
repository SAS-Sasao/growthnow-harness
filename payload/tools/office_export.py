"""office_export — 本物の Microsoft Office（Windows）で、成果物を画像と PDF にする。

LibreOffice の画像では出ない崩れ（PowerPoint の折れ線のコネクタの描き方・表の行の高さ・字の幅）を見るために使う。
WSL から Windows の PowerShell の COM で PowerPoint・Word・Excel を動かす。

- pptx: PowerPoint で各スライドを PNG に書き出し、PDF にも保存する
- docx: Word で PDF にし、PyMuPDF で各ページを PNG にする
- xlsx: Excel で PDF にし、PyMuPDF で各ページを PNG にする

Windows の Office が無い環境（Linux の CI など）では available() が (False, 理由) を返し、export() は {"error": 理由} を返す。
呼ぶ側は LibreOffice に切り替える（render_slides.py の visual --engine libreoffice）。
書き出しを始める前に、出力先の前の回の PDF と画像を除く。本が開けない・PDF が出ないときは {"error": 理由}（コマンドは終わりの値 1）。

使い方:
  uv run python tools/office_export.py <ファイル> --out <dir>
  uv run python tools/office_export.py --check          # Office が使えるかだけ見る
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import shutil
import subprocess
import sys
import uuid
import pdf_guard

TIMEOUT = 600


def _run(args, **kw):
    # Windows の実行ファイルは WSL のパス（UNC）を作業場所にすると警告を出すので、/mnt/c で動かす
    cwd = "/mnt/c" if pathlib.Path("/mnt/c").exists() else None
    return subprocess.run(args, capture_output=True, text=True, errors="replace", timeout=kw.pop("timeout", TIMEOUT), cwd=cwd, **kw)


NO_WINDOWS = "Windows を呼べない（cmd.exe の返事が空。WSL の空きメモリーが足りないと起きる。ほかの重い処理が終わってからやり直す）"


def _win_temp() -> tuple[str, pathlib.Path] | None:
    """Windows の一時フォルダ（Windows の書き方, WSL の書き方）。Windows を呼べなければ None。"""
    r = _run(["cmd.exe", "/c", "echo %TEMP%"], timeout=60)
    if not r.stdout.strip():
        return None
    wt = r.stdout.strip().splitlines()[-1].strip()
    wl = _run(["wslpath", wt], timeout=60).stdout.strip()
    return wt, pathlib.Path(wl)


def available(app: str = "PowerPoint") -> tuple[bool, str]:
    """Windows の Office の COM が使えるか。"""
    if not shutil.which("powershell.exe") or not shutil.which("cmd.exe"):
        return False, "Windows の PowerShell が見つからない（WSL 以外・Windows の Office が無い環境では使えない）"
    ps = f"$a=New-Object -ComObject {app}.Application; $a.Version; $a.Quit()"
    try:
        r = _run(["powershell.exe", "-NoProfile", "-Command", ps], timeout=120)
    except Exception as e:  # noqa: BLE001
        return False, f"PowerShell を動かせない: {e}"
    v = r.stdout.strip().splitlines()[-1].strip() if r.stdout.strip() else ""
    if r.returncode != 0 or not v:
        return False, f"{app} の COM が使えない: {r.stderr.strip()[-300:]}"
    return True, f"{app} {v}"


SCRIPTS = {
    ".pptx": r"""
$p = New-Object -ComObject PowerPoint.Application
$d = $p.Presentations.Open('{src}', $true, $false, $false)
$i = 0
foreach ($s in $d.Slides) {{ $i++; $s.Export('{dir}\s' + $i.ToString('000') + '.png', 'PNG', {w}, {h}) }}
$d.SaveAs('{dir}\out.pdf', 32)
$d.Close(); $p.Quit()
""",
    ".docx": r"""
$w = New-Object -ComObject Word.Application
$w.Visible = $false
$doc = $w.Documents.Open('{src}', $false, $true)
$doc.ExportAsFixedFormat('{dir}\out.pdf', 17)
$doc.Close($false); $w.Quit()
""",
    ".xlsx": r"""
$x = New-Object -ComObject Excel.Application
$x.Visible = $false; $x.DisplayAlerts = $false
$wb = $x.Workbooks.Open('{src}', 0, $true)
$wb.ExportAsFixedFormat(0, '{dir}\out.pdf')
$wb.Close($false); $x.Quit()
""",
}


MEASURE_PS = r"""
$p = New-Object -ComObject PowerPoint.Application
$d = $p.Presentations.Open('{src}', $true, $false, $false)
$rows = @()
foreach ($s in $d.Slides) {{
  foreach ($sh in $s.Shapes) {{
    $bh = 0; $mt = 0; $mb = 0; $ast = 0
    if ($sh.HasTextFrame -and $sh.TextFrame.HasText) {{
      $bh = $sh.TextFrame.TextRange.BoundHeight; $mt = $sh.TextFrame.MarginTop; $mb = $sh.TextFrame.MarginBottom
    }}
    if ($sh.Type -eq 1) {{ $ast = $sh.AutoShapeType }}
    $rows += (@($s.SlideIndex, $sh.Name, $sh.Left, $sh.Top, $sh.Width, $sh.Height, [int]$sh.HasTable, $bh, $mt, $mb, $ast) -join [char]9)
  }}
}}
$d.Close(); $p.Quit()
[IO.File]::WriteAllLines('{dir}\shapes.tsv', $rows, (New-Object Text.UTF8Encoding $false))
"""


def measure_pptx(path: pathlib.Path) -> dict:
    """PowerPoint で開いた後の、各図形の実際の位置と大きさ（ポイント）を読む。表の行の高さは PowerPoint が字に合わせて伸ばすので、
    ファイルに書いた値より大きくなることがある。text_h は文字の実際の高さ（TextRange.BoundHeight）、autoshape は図形の種類の番号。
    返す: {"shapes": [{slide, name, left, top, width, height, table, text_h, margin_t, margin_b, autoshape}]} か {"error"}。"""
    path = pathlib.Path(path)
    if not shutil.which("powershell.exe"):
        return {"error": "Windows の PowerShell が見つからない（Windows の Office が無い環境では使えない）"}
    if (temp := _win_temp()) is None:
        return {"error": NO_WINDOWS}
    wt, wl = temp
    job = f"gn-office-{uuid.uuid4().hex[:8]}"
    wdir, ldir = f"{wt}\\{job}", wl / job
    ldir.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy(path, ldir / "src.pptx")
        (ldir / "run.ps1").write_text(MEASURE_PS.format(src=f"{wdir}\\src.pptx", dir=wdir), encoding="utf-8-sig")
        r = _run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", f"{wdir}\\run.ps1"])
        tsv = ldir / "shapes.tsv"
        if not tsv.exists():
            return {"error": f"PowerPoint で読めない: {(r.stderr or r.stdout).strip()[-500:]}"}
        shapes = []
        for ln in tsv.read_text(encoding="utf-8").splitlines():
            f = ln.split("\t")
            if len(f) == 11:
                shapes.append({"slide": int(f[0]), "name": f[1], "left": float(f[2]), "top": float(f[3]),
                               "width": float(f[4]), "height": float(f[5]), "table": f[6] not in ("0", ""),  # COM の真は -1
                               "text_h": float(f[7]), "margin_t": float(f[8]), "margin_b": float(f[9]), "autoshape": int(float(f[10]))})
        if not shapes and (r.returncode != 0 or r.stderr.strip()):   # 開けないときも PowerShell は空の表を書いて進む
            return {"error": f"PowerPoint で読めない: {(r.stderr or r.stdout).strip()[-500:]}"}
        return {"shapes": shapes}
    finally:
        shutil.rmtree(ldir, ignore_errors=True)


PPTX_PDF_ONLY = r"""
$p = New-Object -ComObject PowerPoint.Application
$d = $p.Presentations.Open('{src}', $true, $false, $false)
$d.SaveAs('{dir}\out.pdf', 32)
$d.Close(); $p.Quit()
"""


def _clear(out: pathlib.Path, stem: str) -> None:
    """前の回の出力（<名前>.office.pdf・<名前>-office-NNN.png）を除く。本が開けないときに、前の物を新しい結果と見ないため。"""
    if out.is_dir():
        mine = re.compile(rf"{re.escape(stem)}(\.office\.pdf|-office-\d+\.png)")
        for p in out.iterdir():
            if mine.fullmatch(p.name):
                p.unlink()


@pdf_guard.guard()
def _readable(pdf: pathlib.Path) -> bool:
    """1 頁以上ある PDF として開けるか。"""
    import pymupdf
    try:
        with pdf_guard.guard():
            with pymupdf.open(pdf) as doc:
                return doc.page_count > 0
    except MemoryError:   # 開けない PDF と、メモリーが足りないのを分ける
        raise
    except Exception:  # noqa: BLE001
        return False


@pdf_guard.guard()
def export(path: pathlib.Path, out: pathlib.Path, width: int = 1600, height: int = 900, dpi: int = 110, pngs: bool = True) -> dict:
    """path を本物の Office で PNG（と PDF）にして out に置く。pngs=False なら PDF だけ。返す: {"engine", "pdf", "pngs"} か {"error"}。"""
    path, out = pathlib.Path(path), pathlib.Path(out)
    ext = path.suffix.lower()
    if ext not in SCRIPTS:
        return {"error": f"対応していない形式: {ext}"}
    if path.is_file():
        _clear(out, path.stem)
    app = {".pptx": "PowerPoint", ".docx": "Word", ".xlsx": "Excel"}[ext]
    if not shutil.which("powershell.exe"):
        return {"error": "Windows の PowerShell が見つからない（Windows の Office が無い環境では使えない）"}
    if (temp := _win_temp()) is None:
        return {"error": NO_WINDOWS}
    wt, wl = temp
    job = f"gn-office-{uuid.uuid4().hex[:8]}"
    wdir, ldir = f"{wt}\\{job}", wl / job
    ldir.mkdir(parents=True, exist_ok=True)
    try:
        # 元のファイル名のまま写す（Excel のフッタの「&F」等がファイル名を出すため）。名前の ' は PowerShell の文字列を壊すので替える
        name = path.name.replace("'", "_")
        shutil.copy(path, ldir / name)
        script = PPTX_PDF_ONLY if (ext == ".pptx" and not pngs) else SCRIPTS[ext]
        ps = script.format(src=f"{wdir}\\{name}", dir=wdir, w=width, h=height)
        (ldir / "run.ps1").write_text(ps, encoding="utf-8-sig")
        r = _run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", f"{wdir}\\run.ps1"])
        pdf_src = ldir / "out.pdf"
        slides = sorted(ldir.glob("s*.png"))
        # 本が開けなくても PowerShell は成功の値で終わることがあるので、出来た物で見る
        if not _readable(pdf_src) or (ext == ".pptx" and pngs and not slides):
            return {"error": f"{app} で書き出せない（本が開けないか、PDF・画像が出ていない）: {(r.stderr or r.stdout).strip()[-500:]}"}
        if ext == ".pptx" and pngs:   # 途中の枚の画像化に失敗しても PDF は出る。画像が頁より少なければ失敗（非表示の枚は画像が多くなる）
            import pymupdf
            with pymupdf.open(pdf_src) as doc:
                total = len(doc)
            if len(slides) < total:
                return {"error": f"{app} の画像化が途中で失敗した（PDF は {total} 頁、画像は {len(slides)} 枚）: {(r.stderr or r.stdout).strip()[-500:]}"}
        out.mkdir(parents=True, exist_ok=True)
        pdf = out / f"{path.stem}.office.pdf"
        shutil.copy(pdf_src, pdf)
        want, pngs = pngs, []
        if not want:
            pass
        elif ext == ".pptx":
            for i, f in enumerate(slides, 1):
                dst = out / f"{path.stem}-office-{i:03d}.png"
                shutil.copy(f, dst)
                pngs.append(str(dst))
        else:
            import pymupdf
            doc = pymupdf.open(pdf)
            for i, pg in enumerate(doc, 1):
                dst = out / f"{path.stem}-office-{i:03d}.png"
                pg.get_pixmap(dpi=dpi).save(dst)
                pngs.append(str(dst))
        return {"engine": f"office:{app}", "pdf": str(pdf), "pngs": pngs}
    finally:
        shutil.rmtree(ldir, ignore_errors=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("file", nargs="?")
    ap.add_argument("--out")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.check or not a.file:
        for app in ("PowerPoint", "Word", "Excel"):
            ok, msg = available(app)
            print(f"{app}: {'使える' if ok else '使えない'}（{msg}）")
        return 0
    res = export(pathlib.Path(a.file), pathlib.Path(a.out or "."))
    print(json.dumps({k: (v if k != "pngs" else len(v)) for k, v in res.items()}, ensure_ascii=False, indent=1))
    return 1 if res.get("error") else 0


if __name__ == "__main__":
    sys.exit(main())
