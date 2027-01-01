"""画面の単体の試験を回す道具（tools/web_tests.py）。1 本も走らないのに合格になる形を、写しに落ちる 1 行を足して見つける。"""
import json
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
A, B = "src/web/shared/money.test.ts", "src/web/portal/money.test.ts"      # 名前が同じでも、別のファイルとして数える
GOOD = 'import { test } from "node:test";\ntest("桁区切り", () => {});'      # 終わりに改行が無い
# npm の代わり。package.json の scripts の test を sh で打つ
NPM = '#!/bin/sh\necho "npm $*"\nexec sh -c "$(python3 -c \'import json; print(json.load(open("package.json"))["scripts"]["test"])\')"\n'
# 試験を走らせる道具の代わり。集めた試験を読み、throw の文か FAIL があれば落とす。--first は 1 本落ちたら終える
RUNNER = '''import pathlib, re, sys
args = [a for a in sys.argv[1:] if a != "--first"]
files = [p for a in args for p in sorted(pathlib.Path(".").glob(a))] if args else sorted(pathlib.Path(".").rglob("*.test.ts"))
bad = 0
for p in files:
    hit = re.search(r'throw new Error\\("(.*)"\\)|FAIL', p.read_text())
    if hit:
        bad += 1
        print("not ok", hit[1] or "FAIL")
        if "--first" in sys.argv:
            break
print(len(files), "files")
sys.exit(1 if bad else 0)
'''


def web(tmp, files=(A,), script="python3 runner.py", **more):
    """試しの案件を作って道具を回す。(終了コード, 出力, 要約)。"""
    texts = {"src/web/package.json": json.dumps({"scripts": {"test": script}} if script else {}), "src/web/runner.py": RUNNER,
             **{f: GOOD for f in files}, **more}
    for rel, text in texts.items():
        if text is not None:
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp / rel).write_text(text, encoding="utf-8")
    npm = tmp / "bin/npm"
    npm.parent.mkdir(exist_ok=True)
    npm.write_text(NPM)
    npm.chmod(0o755)
    before = {p: p.read_bytes() for p in (tmp / "src").rglob("*") if p.is_file()} if (tmp / "src").exists() else {}
    summary = tmp / "summary.md"
    p = subprocess.run([sys.executable, str(ROOT / "tools/web_tests.py"), "--root", str(tmp)], capture_output=True, text=True,
                       env={**os.environ, "PATH": f"{npm.parent}:{os.environ['PATH']}", "GITHUB_STEP_SUMMARY": str(summary)})
    after = {p: p.read_bytes() for p in (tmp / "src").rglob("*") if p.is_file()} if (tmp / "src").exists() else {}
    assert before == after, "作業の木を書き換えない"
    return p.returncode, p.stdout + p.stderr, summary.read_text(encoding="utf-8") if summary.exists() else ""


def test_全部の試験が走って通れば合格(tmp_path):
    code, out, summary = web(tmp_path, (A, B))
    assert code == 0, out
    assert "2 本" in summary and "npm test" in out


def test_試験が無ければ_まだ無いと出して通す(tmp_path):
    code, out, summary = web(tmp_path, ())
    assert code == 0 and "まだ無い" in out and "まだ無い" in summary and "npm test" not in out


def test_落ちる試験があれば落ちる(tmp_path):
    assert web(tmp_path, **{A: GOOD + "\n// FAIL\n"})[0] == 1


@pytest.mark.parametrize("script, lost", [
    ("true", (A, B)), ("python3 runner.py || true", (A, B)), ("python3 runner.py 'none/*.ts'", (A, B)),
    ("python3 runner.py 'shared/*.ts'", (B,)), ("python3 runner.py; exit 0", (A, B)),
])
def test_走っていない試験があれば_通っても落とし_名前を出す(tmp_path, script, lost):
    code, out, _ = web(tmp_path, (A, B), script)
    assert code == 1
    assert all(f in out for f in lost) and "走っていない" in out


@pytest.mark.parametrize("script", ["python3 runner.py --first", "python3 runner.py 'portal/*.ts' && python3 runner.py 'shared/*.ts'"])
def test_1_本落ちたら終える設定でも_全部を見る(tmp_path, script):
    code, out, _ = web(tmp_path, (A, B), script)
    assert code == 0, out


@pytest.mark.parametrize("text", [
    "export default { test: { testNamePattern: 'zzz' } }", 'export default defineConfig({ plugins: [], "test": { exclude: [] } })',
    "const test = {};\nexport default { plugins: [], test };", "const c = {};\nc.test = { setupFiles: [] };\nexport default c;",
    "export default { ['test']: {} }", "const o = { passWithNoTests: true };\nexport default o;",
])
def test_実装の担当が書ける設定に_試験の集め方があれば落とす(tmp_path, text):
    code, out, _ = web(tmp_path, **{"src/web/vite.config.ts": text})
    assert code == 1 and "vite.config.ts" in out and "vitest.config" in out


@pytest.mark.parametrize("text", [
    "export default { build: { outDir: 'dist' } } // test: {}", "/* test: {} */ export default {}", "export default ({ mode }) => mode === 'test' ? {} : { base: '/' }",
    "export default { advancedChunks: { groups: [{ name: 'a', test: /react/ }] } }", "switch (mode) { case 'test': break }\nexport default {}",
    "export default { define: { url: 'http://x/test' } }",
])
def test_組み立ての設定だけなら落とさない(tmp_path, text):
    code, out, _ = web(tmp_path, **{"src/web/vite.config.ts": text})
    assert code == 0, out


def test_試験の前に読む台本は_実装の担当が書けない所に置く(tmp_path):
    code, out, _ = web(tmp_path, **{"src/web/vitest.config.ts": "export default { test: { setupFiles: ['./shared/setup.ts'] } }"})
    assert code == 1 and "./shared/setup.ts" in out and "__tests__" in out
    code, out, _ = web(tmp_path, **{"src/web/vitest.config.ts": "export default { test: { setupFiles: ['./__tests__/setup.ts', '@testing-library/jest-dom/vitest'] } }"})
    assert code == 0, out


@pytest.mark.parametrize("name, text", [
    ("src/web/shared/money_test.ts", "x"), ("src/web/test/money.ts", "x"), ("src/web/shared/test-money.ts", GOOD), ("src/web/shared/money.check.ts", GOOD),
])
def test_名前か置き場所が違う試験は_まだ無いで通さず_知らせて落とす(tmp_path, name, text):
    for files in ((), (A,)):
        code, out, _ = web(tmp_path, files, **{name: text})
        assert code == 1 and name in out and "*.test.*" in out


def test_試験でないプログラムは_名前で落とさない(tmp_path):
    code, out, _ = web(tmp_path, **{"src/web/shared/test-results.tsx": "export const x = /a/.test('b');\n", "src/web/shared/latest.ts": "x",
                                    "src/web/node_modules/x/a_test.js": "x", "src/web/shared/test.css": "x"})
    assert code == 0, out


@pytest.mark.parametrize("script, pkg, word", [(None, "", "scripts"), ("x", None, "package.json")])
def test_試験があるのに走らせ方が無ければ落とす(tmp_path, script, pkg, word):
    more = {"src/web/package.json": None} if pkg is None else {}
    code, out, _ = web(tmp_path, script=script, **more)
    assert code == 1 and word in out


def test_飛ばす印の数を要約に出す(tmp_path):
    text = 'import { test } from "node:test";\ntest.skip("a", () => {});\ntest.todo("b");\nxit("c");\ntest("d", { skip: true }, () => {});\n'
    code, _, summary = web(tmp_path, **{A: text})
    assert code == 0 and "飛ばす印" in summary and "4 か所" in summary


def test_下請けのフォルダの補助は_走る数に入れない(tmp_path):
    code, out, summary = web(tmp_path, (A, "src/web/shared/__snapshots__/a.snap"), **{"src/web/shared/__tests__/helper.ts": "export const x = 1;\n"})
    assert code == 0 and "1 本" in summary, out
    code, out, _ = web(tmp_path, **{"src/web/shared/__tests__/other.ts": GOOD})       # 試験の形なら、走ったかを見る
    assert code == 1 and "__tests__/other.ts" in out
