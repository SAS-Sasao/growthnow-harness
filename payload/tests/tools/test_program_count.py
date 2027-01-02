"""実コードの数え方の総当たり。言語ごとの部品は、1 行ずつ「実コードか（1）」を決めてあるので、答えは部品の印の合計になる（道具に数えさせない）。"""
from __future__ import annotations

import pytest
from test_program_list import ask, lines_of

# 言語 → (部品の並び, 部品を途中に置くための囲み)
PARTS = {
    "a.py": ([("x = 1", "1"), ("# 注", "0"), ("", "0"), ("x = 1  # 注", "1"), ("x = '# 字'", "1"), ("x = '''\n# 字\n\n字'''", "1101"), ("x = f'{1} # 字'", "1"),
              ("x = 1 \\\n  + 2", "11")], ("if x:\n  pass", "y = 1")),
    "b.py": ([("1,", "1"), ("# 注", "0"), ("", "0"), ("1,  # 注", "1"), ("'# 字',", "1"), ("'''\n# 字\n\n字''',", "1101"), ("'説明でない文字列',", "1")], ("x = [", "]")),
    "a.ts": ([("x = 1;", "1"), ("// 注", "0"), ("", "0"), ("x = 1; // 注", "1"), ('x = "// /* 字";', "1"), ("x = `\n// 字\n\n/* 字`;", "1101"), ("/* 注\n\n// 注 */", "000"),
              ("/* 注 */ x = 1;", "1"), ("x = /[/*`'\"]/;", "1"), ("x = a / b; // 注", "1"), ("x = `${ // 注\n  1}`;", "11")], ("function f() {", "}")),
    "a.tsx": ([("x = 1;", "1"), ("// 注", "0"), ("", "0"), ("x = <p>// 字</p>;", "1"),
               ("x = <p a='//'>\n  // 字\n\n  {/* 注 */}\n  {/* 注\n  注 */}\n  don't\n</p>; // 注", "11000011"),
               ("x = <><b c={/* 注 */ 1} /> /* 字 */\n</>;", "11"), ("/* 注\n注 */", "00")], ("function f() {", "}")),
    "a.css": ([(".a { b: c; }", "1"), ("/* 注 */", "0"), ("", "0"), (".a { b: c; } /* 注 */", "1"), (".a::after { content: '/*'; }", "1"), ("/* 注\n\n// 注 */", "000"),
               (".a { b: url(//x/y); }", "1")], ("@media print {", "}")),
    "a.sql": ([("SELECT 1;", "1"), ("-- 注", "0"), ("", "0"), ("SELECT 1; -- 注", "1"), ("SELECT '-- /* 字''';", "1"), ("SELECT '\n-- 字\n\n字';", "1101"),
               ("/* 注\n/* 注 */\n-- 注 */", "000"), ('SELECT "--字";', "1"), ("SELECT E'\\'-- 字';", "1")], ("DO $b$", "$b$;")),
    "a.html": ([("<p>x</p>", "1"), ("<!-- 注 -->", "0"), ("", "0"), ("<p>x</p> <!-- 注 -->", "1"), ("<!-- 注\n\n注 -->", "000"), ("<p>// 字 /* 字</p>", "1"),
                ("<script>\n// 注\nlet a = '<!--';\n/* 注 */\n</script>", "10101"), ("<style>\n/* 注\n注 */\na {}\n</style>", "10011")], ("<div>", "</div>")),
    "a.sh": ([("x=1", "1"), ("# 注", "0"), ("", "0"), ("x=1 # 注", "1"), ("x='# 字'", "1"), ('x="\n# 字\n\n字"', "1101"), ("cat <<E\n# 字\n\n'\nE", "11011"), ("cat <<<E", "1"),
              ("echo ${#a} a#b $#", "1"), ("echo it\\'s", "1"), ("x=1 \\\n  y", "11")], ("f() {", "}")),
}


@pytest.mark.parametrize("path", PARTS)
def test_部品を並べて作った元を_部品の印の合計と同じに数える(tmp_path, path):
    """部品 2 つの全部の並び × {そのまま, 囲みの中} × {LF, CRLF, 終わりに改行なし}。"""
    parts, (head, tail) = PARTS[path]
    files, want = {}, {}
    for i, (a, x) in enumerate(parts):
        for k, (b, y) in enumerate(parts):
            inside = (f"{head}\n{a}\n{b}\n{tail}\n", "1" * (head.count("\n") + 1) + x + y + "1")
            for shape, (text, marks) in enumerate([inside] if path == "b.py" else [inside, (f"{a}\n{b}\n", x + y)]):
                for j, t in enumerate((text, text.replace("\n", "\r\n"), text[:-1])):
                    name = f"{i}_{k}_{shape}_{j}/{path}"
                    files[name], want[name] = t, (marks.count("1"), len(lines_of(t)))
    got = ask(tmp_path, files)
    count = {p: (r["code"], r["blank"] + r["comment"] + r["code"]) for p, r in got.items()}
    wrong = [(files[p], "印", want[p], "道具", count.get(p)) for p in files if count.get(p) != want[p]]
    assert wrong[:4] == [], f"{len(wrong)} / {len(files)}"
