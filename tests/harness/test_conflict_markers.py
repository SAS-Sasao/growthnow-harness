"""追跡しているテキストのファイルに、マージの衝突の印が残っていない。印が残っていても、
生成物の鮮度の検査（build_docs --check）やほかのテストは通ることがある。"""
from __future__ import annotations

import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[2]
ENDS = re.compile(r"^(?:<<<<<<<|>>>>>>>)(?: |$)")


def leftover_markers(root: pathlib.Path) -> list[str]:
    """残っている印の「ファイル:行」。======= の行は Markdown の見出しの下線と同じ形なので、
    同じファイルに <<<<<<< と >>>>>>> の両方があるときだけ数える。"""
    names = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, text=True,
                           check=True).stdout.split("\0")
    found = []
    for name in sorted(set(filter(None, names))):
        path = root / name
        if not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data:  # バイナリ
            continue
        lines = data.decode("utf-8-sig", errors="replace").split("\n")
        lines = [line.rstrip("\r") for line in lines]
        ends = [(number, line) for number, line in enumerate(lines, 1) if ENDS.match(line)]
        numbers = [number for number, _ in ends]
        if {line[0] for _, line in ends} == {"<", ">"}:
            numbers += [number for number, line in enumerate(lines, 1) if line == "======="]
        found += [f"{name}:{number}" for number in sorted(numbers)]
    return found


def test_no_conflict_marker_is_left():
    assert leftover_markers(ROOT) == []


def test_markers_are_found(tmp_path):
    start, middle, end = "<" * 7, "=" * 7, ">" * 7
    (tmp_path / "both.md").write_text(f"{start} HEAD\na\n{middle}\nb\n{end} origin/main\n", encoding="utf-8")
    (tmp_path / "crlf.yaml").write_bytes(f"a: 1\r\n{end} origin/main\r\n".encode())
    (tmp_path / "heading.md").write_text(f"見出し\n{middle}\n本文 {start} は行の途中\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    assert leftover_markers(tmp_path) == ["both.md:1", "both.md:3", "both.md:5", "crlf.yaml:2"]
