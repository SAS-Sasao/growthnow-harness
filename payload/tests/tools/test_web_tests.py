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
# npm の代わり。package.json の scripts の test（npm run 名前 なら、その名前）を sh で打つ
NPM = """#!/bin/sh
echo "npm $*"
[ "$1" = run ] && shift
PATH="$PWD/node_modules/.bin:$PATH" exec sh -c "$(python3 -c 'import json, sys; print(json.load(open("package.json"))["scripts"][sys.argv[1]])' "$1")"
"""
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
    """試しの案件を作って道具を回す。(終了コード, 出力, 要約)。dist/ は案件の組み立てが作る物なので、作業の木の比べに入れない。"""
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
    before = {p: p.read_bytes() for p in (tmp / "src").rglob("*") if p.is_file() and "dist" not in p.parts} if (tmp / "src").exists() else {}
    summary = tmp / "summary.md"
    p = subprocess.run([sys.executable, str(ROOT / "tools/web_tests.py"), "--root", str(tmp)], capture_output=True, text=True,
                       env={**os.environ, "PATH": f"{npm.parent}:{os.environ['PATH']}", "GITHUB_STEP_SUMMARY": str(summary)})
    after = {p: p.read_bytes() for p in (tmp / "src").rglob("*") if p.is_file() and "dist" not in p.parts} if (tmp / "src").exists() else {}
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


# ---------------------------------------------------------------- 走った記録との突き合わせ（vitest・jest・node --test）
BAD = 'import { test } from "vitest";\ntest("単価を丸める", () => { FAIL });\n'
OK = 'import { test } from "vitest";\ntest("合計を足す", () => {});\n'
# 本物の vitest・jest と同じ形の記録（--outputFile の JSON）を書く代わりの道具。--changed は git の変更だけを走らせるので、CI では 1 件も走らない
TOOL = r"""#!/usr/bin/env node
const fs = require("fs"), path = require("path"), args = process.argv.slice(2), jest = path.basename(process.argv[1]) === "jest";
const at = args.indexOf("-t"), config = fs.existsSync("vitest.config.ts") ? fs.readFileSync("vitest.config.ts", "utf8") : "";
const only = at >= 0 ? args[at + 1] : (config.match(/PatternByPlugin = '(.*)'/) || [])[1];
const places = args.filter((a) => /^(internal|portal)/.test(a));
const out = (args.find((a) => a.startsWith("--outputFile=")) || "").slice(13);
if (out.endsWith(".json") && !args.includes(jest ? "--json" : "--reporter=json")) process.exit(9);
const all = (d) => fs.readdirSync(d, { withFileTypes: true }).flatMap((e) =>
  e.name === "node_modules" ? [] : e.isDirectory() ? all(path.join(d, e.name)) : /\.test\.ts$/.test(e.name) ? [path.join(d, e.name)] : []);
const files = ["--changed", "--onlyChanged", "-o"].some((a) => args.includes(a)) ? [] : all(".").filter((f) => !places.length || places.some((p) => f.startsWith(p)));
const testResults = files.map((f) => {
  const text = fs.readFileSync(f, "utf8"), name = path.resolve(f);
  if (/^throw new Error/m.test(text)) { console.log(text); return { name, status: "failed", assertionResults: [] }; }
  const assertionResults = [...text.matchAll(/^test(\.skip|\.runIf\(\w+\))?\("(.*?)"(.*)$/gm)].map((m) => ({
    title: m[2], status: m[1] || (only && !m[2].includes(only)) ? (jest ? "pending" : "skipped") : m[3].includes("FAIL") ? "failed" : "passed" }));
  return { name, status: assertionResults.some((a) => a.status === "failed") ? "failed" : "passed", assertionResults };
});
if (!files.length) { console.log("No test files found, exiting with code 0"); process.exit(0); }
if (out) fs.writeFileSync(out, JSON.stringify({ testResults }));
process.exit(testResults.some((t) => t.status === "failed") ? 1 : 0);
"""
IN, PO = "src/web/internal/a.test.ts", "src/web/portal/b.test.ts"


def tooled(tmp, script, texts=None, tool="vitest", **more):
    """代わりの vitest・jest を置いた案件で道具を回す。script は test の文か、scripts の全部。"""
    at = tmp / "src/web/node_modules/.bin" / tool
    at.parent.mkdir(parents=True)
    at.write_text(TOOL, encoding="utf-8")
    at.chmod(0o755)
    texts = {IN: BAD, PO: OK} if texts is None else texts
    pkg = json.dumps({"scripts": script if isinstance(script, dict) else {"test": script}, **more.pop("pkg", {})}, ensure_ascii=False)
    return web(tmp, (), **{"src/web/package.json": pkg, **texts, **more})


@pytest.mark.parametrize("script, word", [
    ("vitest run internal; vitest run portal", "internal/a.test.ts"),
    ({"test": "npm run test:internal; npm run test:portal", "test:internal": "vitest run internal", "test:portal": "vitest run portal"}, "internal/a.test.ts"),
    ("vitest run internal & vitest run portal", "internal/a.test.ts"),
    ("vitest run | tee /dev/null", "internal/a.test.ts"),
    ("vitest run --changed", "--changed"), ("vitest run --changed HEAD", "--changed"),
    ("vitest run -t 合計", "-t"), ("vitest run --testNamePattern=合計", "--testNamePattern"),
    ("vitest run portal", "internal/a.test.ts"),
])
def test_落ちる試験と走らない試験を_通ったことにしない(tmp_path, script, word):
    code, out, summary = tooled(tmp_path, script)
    assert code == 1 and word in out and "全部" not in summary, out


@pytest.mark.parametrize("script", ["jest internal; jest portal", "jest -t 合計", "jest --onlyChanged", "jest -o", "jest portal"])
def test_jest_でも同じに止める(tmp_path, script):
    assert tooled(tmp_path, script, tool="jest")[0] == 1


@pytest.mark.parametrize("tool, script", [
    ("vitest", "vitest run"), ("vitest", "vitest run internal && vitest run portal"), ("vitest", "vitest run --bail 1"), ("vitest", "vitest run 2>&1"),
    ("vitest", "vitest run --reporter=junit --outputFile=/dev/null"), ("vitest", "vitest run --reporter junit --outputFile /dev/null"), ("jest", "jest"), ("jest", "jest --json"),
    ("vitest", {"test": "npm run unit", "unit": "vitest run", "test:changed": "vitest run --changed", "test:one": "vitest run -t 合計", "dev": "vite & tsc -w"}),
    ("vitest", "echo 'a; b | c' && vitest run"), ("vitest", "echo -t x && vitest run"),
])
def test_走って通った記録があれば合格し_通った数を出す(tmp_path, tool, script):
    code, out, summary = tooled(tmp_path, script, {IN: OK, PO: OK}, tool)
    assert code == 0 and "2 本のファイルが全部集まった" in summary and "通った試験 2 件" in summary and "飛ばした試験 0 件" in summary, out


def test_名前で絞られた試験は_絞り方の文字が見つからなくても_記録で分かる(tmp_path):
    texts = {IN: OK.replace("合計", "単価"), PO: OK}
    code, out, _ = tooled(tmp_path, "vitest run", texts, **{"src/web/vitest.config.ts": "export default { plugins: [x] } // \nx.PatternByPlugin = '合計'"})
    assert code == 1 and "internal/a.test.ts" in out and "portal/b.test.ts" not in out


@pytest.mark.parametrize("text", [
    "export default { test: { testNamePattern: '合計' } }", "export default { test: { 'testNamePattern': /合計/ } }", "export default { test: { changed: true } }",
])
def test_集め方の設定に_試験を絞る指定があれば落とす(tmp_path, text):
    code, out, _ = tooled(tmp_path, "vitest run", {IN: OK, PO: OK}, **{"src/web/vitest.config.ts": text})
    assert code == 1 and "vitest.config.ts" in out and "絞る" in out


def test_集め方の設定の_include_と_exclude_は_ファイルの突き合わせで見る(tmp_path):
    code, out, _ = tooled(tmp_path, "vitest run", {IN: OK, PO: OK}, **{"src/web/vitest.config.ts": "export default { test: { exclude: ['e2e/**'], include: ['**/*.test.ts'] } }"})
    assert code == 0, out


@pytest.mark.parametrize("script, word", [
    ({"test": "vitest run", "test:all": "vitest run internal; vitest run portal"}, "test:all"),
    ({"test": "vitest run", "pretest": "tsc --noEmit || true"}, "pretest"),
    ({"test": "npm run unit", "unit": "sh -c 'vitest run internal; vitest run portal'"}, "unit"),
    ({"test": "vitest run", "test:log": "vitest run | tee a.log"}, "test:log"),
])
def test_合否を隠すつなぎ方は_試験が通っていても落とす(tmp_path, script, word):
    code, out, _ = tooled(tmp_path, script, {IN: OK, PO: OK})
    assert code == 1 and word in out and "&&" in out


@pytest.mark.parametrize("skip", ['test.skip("後で", () => {});', 'test.runIf(CI)("後で", () => {});'])
def test_飛ばす印で飛ばした試験は止めず_数を事実のとおりに出す(tmp_path, skip):
    code, out, summary = tooled(tmp_path, "vitest run", {IN: skip + "\n", PO: OK})
    assert code == 0 and "通った試験 1 件" in summary and "飛ばした試験 1 件" in summary and "飛ばす印" in summary and "1 か所" in summary, out
    assert "全部走った" not in summary


NODE_OK, NODE_BAD = ('import { test } from "node:test";\ntest("%s", () => { %s });\n' % x for x in (("合計", ""), ("単価", 'throw new Error("x")')))


@pytest.mark.parametrize("script, texts, want", [
    ("node --test", (NODE_OK, NODE_OK), "通った試験 2 件"),
    ("node --test internal/a.test.mjs && node --test portal/b.test.mjs", (NODE_OK, NODE_OK), "通った試験 2 件"),
    ("node --test --test-reporter=spec", (NODE_OK, NODE_OK), "記録を出せない"),            # 記録を足せない形は、落ちる 1 行で見る
    ("node --test internal/a.test.mjs; node --test portal/b.test.mjs", (NODE_BAD, NODE_OK), ""),
    ("node --test portal/b.test.mjs", (NODE_OK, NODE_OK), ""),
    ("node --test --test-name-pattern=合計", (NODE_BAD, NODE_OK), ""),
    ("node --test --test-skip-pattern=単価", (NODE_BAD, NODE_OK), ""),
])
def test_本物の_node_test_の記録と突き合わせる(tmp_path, script, texts, want):
    code, out, summary = web(tmp_path, (), script, **dict(zip(("src/web/internal/a.test.mjs", "src/web/portal/b.test.mjs"), texts)))
    assert (code == 0 and "全部集まった" in summary and want in summary) if want else (code == 1 and not summary), out


def test_記録を出せない道具では_そう書く(tmp_path):
    _, _, summary = web(tmp_path, (A, B))
    assert "全部集まった" in summary and "記録を出せない" in summary and "通った試験" not in summary


@pytest.mark.parametrize("texts, want", [({IN: OK, PO: OK}, 0), ({IN: OK, PO: OK, "src/web/shared/c.test.ts": OK}, 1)])
def test_一部の_script_が記録の足し方を上書きしていても_走ったファイルを走っていないと言わない(tmp_path, texts, want):
    code, out, _ = tooled(tmp_path, "NODE_OPTIONS=--no-warnings vitest run internal && vitest run portal", texts)
    assert code == want and "internal/a.test.ts" not in out and ("shared/c.test.ts" in out) == bool(want), out


# 組み立ててから回す形: 記録のファイルの名前（dist/a.test.js）が、元（internal/a.test.ts）と違う
BUILD = """import fs from "node:fs";
fs.mkdirSync("dist", { recursive: true });
for (const f of %s) fs.copyFileSync(f, "dist/" + f.replace(/[/]/g, "-").replace(/ts$/, "js"));
"""


@pytest.mark.parametrize("built, want", [(["internal/a.test.ts", "portal/b.test.ts"], ""), (["internal/a.test.ts"], "portal/b.test.ts")])
def test_組み立ててから回す試験は_落ちる_1_行で見る(tmp_path, built, want):
    pkg = json.dumps({"type": "module", "scripts": {"test": "node build.mjs && node --test dist/*.test.js"}})
    code, out, summary = web(tmp_path, (), **{"src/web/package.json": pkg, "src/web/build.mjs": BUILD % json.dumps(built), IN: NODE_OK, PO: NODE_OK})
    if want:
        assert code == 1 and want in out and "internal/a.test.ts" not in out.rsplit("::error", 1)[1], out
    else:
        assert code == 0 and "記録を出せない" in summary and "通った試験" not in summary, out
