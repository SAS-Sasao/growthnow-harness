"""web_tests — 画面の単体の試験（src/web の *.test.*・*.spec.*・__tests__/）を npm test で回し、本当に走ったかを見る（PR の CI の web）。

  python3 tools/web_tests.py

npm test の終了コードだけでは、1 本も走らなくても合格になる（集め方の設定・走らせ方の書き方しだい）。次の順に見て、どれかで落とす。
  1. 名前か置き場所が違い、走らず確定の一覧にも入らない試験が無いか
  2. 試験の集め方が、実装の担当の書けるファイル（vite.config.*）や台本で決まっていないか
  3. npm test が通るか
  4. 案件の写しで、試験のファイルに必ず落ちる 1 行を足して回し直し、全部のファイルが落ちるか（落ちなければ走っていない）
試験がまだ 1 本も無ければ「まだ無い」と出して通す。道具（vitest・jest・node --test）の名前には頼らない。標準ライブラリだけで書く。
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
SKIPS = re.compile(r"\b(?:test|it|describe)(?:\.\w+)*\.(?:skip|todo)\w*\b|\bx(?:it|test|describe)\s*\(|\b(?:skip|todo)\s*:\s*(?:true|[\"'`])")
NAMES = "src/web の *.test.*・*.spec.*・__tests__/"
BUILD_CONFIG = "vite.config.*"                                        # 実装の担当が書ける
TEST_CONFIG = ("vitest.config.*", "vitest.workspace.*", "jest.config.*")      # env-engineer だけが書ける（.claude/hooks/policy.json の test_config）
TEST_WORDS = re.compile(r"\b(setupFiles\w*|globalSetup|testNamePattern|passWithNoTests)\b")
SETUP = re.compile(r"\b(?:setupFiles\w*|globalSetup)\s*:\s*(\[[^\]]*\]|[\"'`][^\"'`]*[\"'`])")
NOT_COPIED = (".venv", "__pycache__")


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
    return out


def npm_test(at: pathlib.Path, quiet: bool = False) -> tuple[int, str]:
    env = {**os.environ, "CI": "true"}
    if quiet:            # 写しの失敗を、実行の頁の注記や要約に出させない
        env = {k: v for k, v in env.items() if not k.startswith(("GITHUB_", "FORCE_COLOR"))} | {"NO_COLOR": "1"}
    p = subprocess.run(["npm", "test"], cwd=at, env=env, stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                       stdout=subprocess.PIPE if quiet else None, stderr=subprocess.STDOUT if quiet else None)
    return p.returncode, p.stdout or ""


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
    if npm_test(package.parent)[0]:
        return fail("npm test が落ちた")
    if lost := not_run(root, files):
        return fail(f"npm test は通ったが、走っていない試験がある（{'・'.join(lost)}）。集め方の設定と、package.json の scripts の test を見る")
    skips = sum(len(SKIPS.findall(strip_comments(read(root, f)))) for f in files)
    summary(f"画面の単体の試験: {len(files)} 本のファイルが全部走った。飛ばす印（skip・todo）は {skips} か所")
    return 0


if __name__ == "__main__":
    sys.exit(main())
