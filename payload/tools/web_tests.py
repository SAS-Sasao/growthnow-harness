"""web_tests — 画面の単体の試験（src/web の *.test.*・*.spec.*・__tests__/）を npm test で回し、本当に走ったかを見る（PR の CI の web）。

  python3 tools/web_tests.py

npm test の終了コードだけでは、1 本も走らなくても、落ちていても合格になる（集め方の設定・走らせ方の書き方しだい）。次の順に見て、どれかで落とす。
  1. 名前か置き場所が違い、走らず確定の一覧にも入らない試験が無いか
  2. 試験の集め方が、実装の担当の書けるファイル（vite.config.*）や台本で決まっていないか。試験を名前や変更で絞る指定が無いか
  3. npm test が通るか
  4. もう 1 度回して道具（vitest・jest・node --test）に結果の記録を書かせ、集まるはずのファイルの全部が、走って通ったと記録されているか
  5. scripts の test・test:* と、そこから呼ぶ物に、前の失敗を隠すつなぎ方（; & | ||）が無いか
記録を出せない道具では、4 の代わりに、案件の写しで試験のファイルに必ず落ちる 1 行を足して回し、全部のファイルが落ちるかを見る。
試験がまだ 1 本も無ければ「まだ無い」と出して通す。標準ライブラリだけで書く。
見つからないもの: 組み立ての道具の部品（plugin）が試験の中身を書き換える形・飛ばす印（数だけを要約に出す）。
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import pathlib
import re
import secrets
import shutil
import subprocess
import sys
import tempfile

import test_lock

CODE = re.compile(r"\.[cm]?[jt]sx?$")
LOOKS = re.compile(r"^\s*(?:test|it|describe)(?:\.\w+)*\(\s*[\"'`]", re.M)            # 試験を書いた文
SKIPS = re.compile(r"\b(?:test|it|describe)(?:\.\w+)*\.(?:skip|todo|runIf|only)\w*\b|\bx(?:it|test|describe)\s*\(|\b(?:skip|todo)\s*:\s*(?:true|[\"'`])")
NAMES = "src/web の *.test.*・*.spec.*・__tests__/"
BUILD_CONFIG = "vite.config.*"                                        # 実装の担当が書ける
TEST_CONFIG = ("vitest.config.*", "vitest.workspace.*", "jest.config.*")      # env-engineer だけが書ける（.claude/hooks/policy.json の test_config）
TEST_WORDS = re.compile(r"\b(setupFiles\w*|globalSetup|testNamePattern|passWithNoTests)\b")
SETUP = re.compile(r"\b(?:setupFiles\w*|globalSetup)\s*:\s*(\[[^\]]*\]|[\"'`][^\"'`]*[\"'`])")
NOT_COPIED = (".venv", "__pycache__")
# 試験を名前や変更で絞る指定（vitest・jest・node --test の長い指定。- と大文字を除いた形）。ファイルを選ぶ指定（include・--project など）は、記録との突き合わせで分かる
NARROW = ("testnamepattern", "testskippattern", "testonly", "tagsfilter", "changed", "related", "onlychanged", "changedsince",
          "changedfileswithancestor", "lastcommit", "findrelatedtests", "onlyfailures", "exclude")
NARROW_CONFIG = re.compile(r"(?<![\w$.])[\"']?(testNamePattern|tagsFilter|changed|related|onlyChanged|changedSince|lastCommit|findRelatedTests|onlyFailures)[\"']?\s*:")
TOOLS = {"vitest": "-t", "vitest.mjs": "-t", "jest": "-t -o -f", "jest.js": "-t -o -f", "node": ""}         # 道具 → 絞る短い指定
RUNS = r"npm|pnpm|yarn|run-s|run-p|npm-run-all|npm-run-all2|node"                                             # ほかの scripts を名前で呼ぶ物
QUOTED = re.compile(r"\"(?:\\.|[^\"\\])*\"|'[^']*'|\\.", re.S)
# 走らせる道具に結果の記録を書かせる台本（NODE_OPTIONS の --require）。vitest・jest の出し方の指定を、JSON のファイルに替える
PRELOAD = """const fs = require("node:fs"), path = require("node:path"), argv = process.argv, dir = process.env.GROWTHNOW_TEST_RECORD;
const tool = { vitest: "vitest", "vitest.mjs": "vitest", jest: "jest", "jest.js": "jest" }[path.basename(argv[1] || "")];
if (dir && tool && require("node:worker_threads").isMainThread) {
  const name = path.join(dir, `${process.pid}-${Date.now()}`), dash = argv.indexOf("--"), end = dash < 0 ? argv.length : dash, kept = [];
  fs.writeFileSync(`${name}.started`, "");
  for (let i = 2; i < end; i++) {
    if (/^--(reporters?|outputFile)$/.test(argv[i])) i++;
    else if (!/^--((reporters?|outputFile)[=.]|json$)/.test(argv[i])) kept.push(argv[i]);
  }
  argv.splice(2, end - 2, ...kept, tool === "vitest" ? "--reporter=json" : "--json", `--outputFile=${name}.json`);
}
"""
# node --test の記録の書き手（--test-reporter）
REPORTER = """import { appendFileSync, writeFileSync } from "node:fs";
export default async function* (events) {
  const name = `${process.env.GROWTHNOW_TEST_RECORD}/${process.pid}-${Date.now()}`;
  writeFileSync(`${name}.started`, "");
  for await (const { type, data } of events)
    if ((type === "test:pass" || type === "test:fail") && data.file)
      appendFileSync(`${name}.jsonl`, JSON.stringify({ file: data.file, name: data.name, ok: type === "test:pass", skip: data.skip !== undefined,
        todo: data.todo !== undefined, suite: data.details?.type === "suite" }) + "\\n");
}
"""


def read(root: pathlib.Path, rel: str) -> str:
    return (root / rel).read_text(encoding="utf-8", errors="replace")


def strip_comments(text: str) -> str:
    """// と /* */ を除く（文字列の中は残す）。"""
    return re.sub(r"(\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|//[^\n]*|/\*.*?\*/", lambda m: m[1] or " ", text, flags=re.S)


def misnamed(root: pathlib.Path) -> list[str]:
    """試験に見えるのに、名前か置き場所が決まりと違うファイル。"""
    out = []
    for f in test_lock.web_files(root):
        path = pathlib.PurePosixPath(f)
        if CODE.search(f) and not test_lock.is_web_test(f) and (
                re.search(r"_(test|spec)\.\w+$", f) or {"test", "tests"} & set(path.parts[2:-1]) or LOOKS.search(read(root, f))):
            out.append(f)
    return out


def test_key(text: str) -> bool:
    """設定の中に、試験の集め方を決める項目 test があるか。正規表現の値（まとめ方の決まり）と、文字列の比べ・枝分かれは数えない。"""
    text = strip_comments(text)
    if TEST_WORDS.search(text) or re.search(r"(?<![\w$.\"'`])test\s*[,}]|\.test\s*=(?!=)|\[\s*[\"'`]test[\"'`]\s*\]\s*[:=](?!=)", text):
        return True
    return any(not re.search(r"(\bcase|\?)\s*$", text[:m.start()]) for m in re.finditer(r"(?<![\w$.])([\"']?)test\1\s*:(?!\s*/)", text))


def config_problems(root: pathlib.Path) -> list[str]:
    """試験の集め方・試験の前に読む台本が、実装の担当の書ける所にあるもの。"""
    out = []
    for f in test_lock.web_files(root):
        name = f.rpartition("/")[2]
        if fnmatch.fnmatch(name, BUILD_CONFIG) and test_key(read(root, f)):
            out.append(f"{f} に試験の設定（test）がある。実装の担当が書けるファイルなので、env-engineer が vitest.config.* に移す")
        elif any(fnmatch.fnmatch(name, g) for g in TEST_CONFIG):
            files = [s for m in SETUP.finditer(strip_comments(read(root, f))) for s in re.findall(r"[\"'`]([^\"'`]+)[\"'`]", m[1])]
            out += [f"{f} が試験の前に読む台本（{s}）は、実装の担当が書ける所にある。__tests__/ の下に置く（test-writer が書く）"
                    for s in files if (s.startswith((".", "/", "<", "src")) or CODE.search(s)) and "__tests__/" not in s]
            out += [f"{f} に試験を絞る指定（{m}）がある。絞った試験は走らないのに合格になるので、env-engineer が消す"
                    for m in dict.fromkeys(NARROW_CONFIG.findall(strip_comments(read(root, f))))]
    return out


def bare(text: str) -> str:
    """scripts の文から、引用符の中と、出力をまとめる書き方（2>&1）を除いた物。sh -c '…' の中身は残す。"""
    text = re.sub(r"\b(?:ba|da|z)?sh\s+(?:-\w+\s+)*-\w*c\s+([\"'])(.*?)\1", r" \2 ", text, flags=re.S)
    return re.sub(r"\d*[<>]&\d*-?|&>>?|>\|", " ", QUOTED.sub("x", text))


def reached(scripts: dict[str, str], start: list[str]) -> list[str]:
    """start の scripts と、そこから名前で呼ぶ scripts（前後に走る pre・post も）。"""
    out, left = [], list(start)
    while left:
        name = left.pop(0)
        if name in out or name not in scripts:
            continue
        out.append(name)
        left += ["pre" + name, "post" + name]
        if re.search(rf"(?<![\w-])(?:{RUNS})(?![\w-])", scripts[name]):
            left += re.findall(r"[^\s;&|\"']+", scripts[name])
    return out


def narrowed(text: str) -> list[str]:
    """scripts の文にある、試験を名前や変更で絞る指定。道具の名前（npm run x -- なら --）より後ろだけを見る。"""
    out = []
    for part in re.split(r"[;&|\n]+", bare(text)):
        words = part.split()
        names = [w.rpartition("/")[2] for w in words]
        at = next((i for i, n in enumerate(names) if n in TOOLS or (n == "--" and re.match(RUNS, names[0]))), None)
        if at is None:
            continue
        short = TOOLS.get(names[at], "-t").split()
        out += [w for w in words[at + 1:] if (w.startswith("--") and w[2:].partition("=")[0].replace("-", "").lower() in NARROW) or w.partition("=")[0] in short]
        out += ["related"] * (names[at].startswith("vitest") and words[at + 1:at + 2] == ["related"])
    return out


def script_problems(scripts: dict[str, str]) -> tuple[list[str], list[str]]:
    """(試験を絞る指定, 前の失敗を隠すつなぎ方)。絞る指定は npm test で走る scripts だけを見る（手元用の test:changed などは止めない）。"""
    scripts = {k: v for k, v in scripts.items() if isinstance(v, str)}
    narrow = [f"scripts の {n} に試験を絞る指定（{'・'.join(w)}）がある。絞った試験は走らないのに合格になるので、env-engineer が消す"
              for n in reached(scripts, ["test"]) if (w := narrowed(scripts[n]))]
    hides = [f"scripts の {n} に、前の失敗を隠すつなぎ方（; & | ||）がある。env-engineer が && でつなぐ"
             for n in reached(scripts, [n for n in scripts if n == "test" or n.startswith("test:")])
             if re.search(r"[;|\n]|(?<!&)&(?!&)", bare(scripts[n]).strip())]
    return narrow, hides


def npm_test(at: pathlib.Path, quiet: bool = False, more: dict | None = None) -> tuple[int, str]:
    env = {**os.environ, "CI": "true"}
    if quiet:            # 写しの失敗を、実行の頁の注記や要約に出させない
        env = {k: v for k, v in env.items() if not k.startswith(("GITHUB_", "FORCE_COLOR"))} | {"NO_COLOR": "1"}
    env |= more or {}
    p = subprocess.run(["npm", "test"], cwd=at, env=env, stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                       stdout=subprocess.PIPE if quiet else None, stderr=subprocess.STDOUT if quiet else None)
    return p.returncode, p.stdout or ""


def results(at: pathlib.Path) -> dict[str, dict] | None:
    """npm test をもう 1 度回し、道具が書いた記録から {ファイル: 走った数・飛ばした数・落ちたか・試験があったか}。記録を出せない道具なら None。"""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        (tmp / "record").mkdir()
        (tmp / "preload.cjs").write_text(PRELOAD, encoding="utf-8")
        (tmp / "reporter.mjs").write_text(REPORTER, encoding="utf-8")
        options = f'{os.environ.get("NODE_OPTIONS", "")} --require "{tmp}/preload.cjs" --test-reporter="{tmp}/reporter.mjs" --test-reporter-destination="{tmp}/reporter.out"'
        code, out = npm_test(at, True, {"NODE_OPTIONS": options.strip(), "GROWTHNOW_TEST_RECORD": str(tmp / "record")})
        found: dict[str, dict] = {}

        def add(file: str, status: str) -> None:
            row = found.setdefault(os.path.realpath(file), {"passed": 0, "skipped": 0, "failed": False, "tests": False})
            row["failed"] |= status == "failed"
            row["tests"] |= status != "file"
            if status in ("passed", "skipped"):
                row[status] += 1

        for p in (tmp / "record").glob("*.json"):                       # vitest・jest（同じ形）
            for r in json.loads(p.read_text(encoding="utf-8"))["testResults"]:
                add(r["name"], "failed" if r["status"] == "failed" else "file")
                for a in r["assertionResults"]:
                    add(r["name"], a["status"] if a["status"] in ("passed", "failed", "todo") else "skipped")
        for p in (tmp / "record").glob("*.jsonl"):                      # node --test。試験が 1 件も無いファイルは、ファイルの名前の 1 件になる
            for r in map(json.loads, p.read_text(encoding="utf-8").splitlines()):
                whole = os.path.realpath(at / r["name"]) == os.path.realpath(r["file"])
                add(r["file"], "failed" if not r["ok"] and not r["todo"] else "file" if whole else "skipped" if r["skip"] else
                    "todo" if r["todo"] or r["suite"] else "passed")
        started = any((tmp / "record").glob("*.started"))
    if not started or (code and not any(r["failed"] for r in found.values())):          # 記録の足し方が合わずに落ちた形も
        return None
    if code:
        print(out[-3000:])
    return found


def record_problems(root: pathlib.Path, rows: dict[str, dict | None]) -> list[str]:
    """集まるはずのファイル（とその記録）のうち、走って通ったと言えない物。"""
    helpers = [f for f in test_lock.web_tests(root) if f not in rows and CODE.search(f)]                  # 飛ばす印を、補助のファイルに置く形もある
    marked = {f for f in rows if any(re.search(r"\b(?:skip|todo|only|runIf)|\bx(?:it|test|describe)\b", read(root, g)) for g in (f, *helpers))}
    failed = [f for f, r in rows.items() if r and r["failed"]]
    lost = [f for f, r in rows.items() if not r or (not r["failed"] and not r["tests"] and LOOKS.search(read(root, f)))]
    cut = [f for f, r in rows.items() if r and not r["failed"] and r["skipped"] and f not in marked]
    return [f"{text}（{'・'.join(fs)}）" for fs, text in (
        (failed, "記録では落ちた試験がある"), (lost, "走っていない試験がある"), (cut, "飛ばす印が無いのに飛ばされた試験がある。名前で絞られている")) if fs]


def not_run(root: pathlib.Path, files: list[str]) -> list[str]:
    """写しの試験に必ず落ちる 1 行を足して回し、落ちた跡の無いファイル。1 本落ちたら終える設定もあるので、跡が増える間は残りだけで回し直す。"""
    with tempfile.TemporaryDirectory() as tmp:
        copy = pathlib.Path(tmp) / "case"
        shutil.copytree(root, copy, symlinks=True, ignore=shutil.ignore_patterns(*NOT_COPIED))
        marks = {f: f"growthnow-canary-{secrets.token_hex(6)}" for f in files}
        left = list(files)
        while left:
            for f in files:
                text = read(root, f)
                (copy / f).write_text(text + f'\nthrow new Error("{marks[f]}");\n' if f in left else text, encoding="utf-8")
            code, out = npm_test(copy / test_lock.WEB, quiet=True)
            still = [f for f in left if code == 0 or marks[f] not in out]
            if still == left:
                print(out[-3000:])
                break
            left = still
    return left


def fail(text: str) -> int:
    print(f"::error title=画面の単体の試験::{text}", flush=True)
    return 1


def summary(text: str) -> None:
    print(text, flush=True)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[1])
    root = ap.parse_args().root.resolve()
    if (g := test_lock.own(root)) and (c := g.component(f"{test_lock.WEB}/package.json")) and not g.given(f"{test_lock.WEB}/package.json"):
        summary(f"{test_lock.WEB} は、作り方の定義で案件が自分で書いた部品 {c.id} の物。試験は部品の入口で走らせる（CI の parts の組）")
        return 0
    if bad := misnamed(root):
        return fail(f"名前か置き場所が違うので、走らず確定の一覧にも入らない試験がある（{'・'.join(bad)}）。{NAMES} にする")
    # __tests__/ の下の補助（試験の文が無いもの）は、走る数に入れない
    files = [f for f in test_lock.web_tests(root) if CODE.search(f) and (re.search(r"\.(test|spec)\.\w+$", f) or LOOKS.search(read(root, f)))]
    if not files:
        summary(f"画面の単体の試験（{NAMES}）はまだ無い。回していない")
        return 0
    if bad := config_problems(root):
        return fail("。".join(bad))
    package = root / test_lock.WEB / "package.json"
    if not package.is_file():
        return fail("試験があるのに src/web/package.json が無い")
    if not (json.loads(package.read_text(encoding="utf-8")).get("scripts") or {}).get("test"):
        return fail("試験があるのに、走らせ方（package.json の scripts の test）が無い。env-engineer が足す")
    narrow, hides = script_problems(json.loads(package.read_text(encoding="utf-8"))["scripts"])
    if narrow:
        return fail("。".join(narrow))
    if npm_test(package.parent)[0]:
        return fail("npm test が落ちた")
    found = results(package.parent)
    if found is None:
        lost = not_run(root, files)
        bad = [f"走っていない試験がある（{'・'.join(lost)}）"] if lost else []
    else:
        rows = {f: found.get(os.path.realpath(root / f)) for f in files}
        blank = [f for f in files if not rows[f]]
        if blank == files or blank and "NODE_OPTIONS" in package.read_text(encoding="utf-8"):
            lost = not_run(root, blank)                     # 記録の足し方（NODE_OPTIONS）を上書きする scripts の分と、組み立てた別の名前のファイル（dist/）を走らせる形は、落ちる 1 行で見る
            rows = {f: r for f, r in rows.items() if r or f in lost}
        bad = record_problems(root, rows)
    if bad or hides:
        return fail("npm test は通ったが、" + "。".join(bad + hides) + "。集め方の設定と、package.json の scripts を見る")
    skips = sum(len(SKIPS.findall(strip_comments(read(root, f)))) for f in files)
    ran = [r for r in rows.values() if r] if found else []
    found = ran and found                                   # 元のファイルの記録が 1 つも無ければ、数は出せない
    summary(f"画面の単体の試験: {len(files)} 本のファイルが全部集まった。飛ばす印（skip・todo・runIf・only）は {skips} か所。"
            + (f"記録では、通った試験 {sum(r['passed'] for r in ran)} 件・飛ばした試験 {sum(r['skipped'] for r in ran)} 件" if found else
               "記録を出せない道具なので、落ちる 1 行を足して、全部のファイルが読まれたことだけを見た"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
