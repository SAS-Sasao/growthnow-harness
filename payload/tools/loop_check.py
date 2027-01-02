"""loop_check — 二重の輪が build の PR のコミットの履歴に残っているかを確かめる（backlog 359）。

外の輪（BDD）: 凍結した Gherkin のシナリオのステップ定義を先に書いて赤を見る → 内の輪を回す → シナリオが緑になる。
内の輪（TDD）: 単体テスト仕様の UT（と実装の担当が設計の細部に書くテスト）を 1 件ずつ 赤 → 緑 → リファクタ。
出典と当て方は方法の台帳（templates/standards/methods.yaml）の MT-TS-14・MT-IM-06。

  uv run python tools/loop_check.py --base <ref> [--json]     # <ref>..HEAD のコミット（マージのコミットは除く）。PR の CI

  DL1 外の輪が先: 範囲の中で、ある feature の単体テスト（tests/unit/<feature>/ の test_*.py）を、その feature の
      シナリオのステップ定義（tests/steps/<feature>/ の test_*.py）より前のコミットで足した
  DL2 テストの確定が実装より先: src/ を変えたコミット（依存の定義 pyproject.toml・uv.lock・package.json・package-lock.json だけは数えない）の時点で確定の一覧（docs/00-project/test-locks/*.json）が無い・
      範囲の中で足した確定の一覧より前に src/ を変えた
  DL3 テストと実装を混ぜない: 1 つのコミットが tests/steps・tests/unit・tests/e2e・tests/external の .py か画面の単体の試験
      （src/web の *.test.* など。test_lock.WEB_TESTS。src/ の下にあるが実装に数えない）と、src/ を両方変えた
  DL4 赤の記録: tests/steps・tests/unit の test_*.py を足した・変えたコミットの本文に、red_check の記録の行
      （`red_check.py … --trailer` が出す `Red-Check: exit=0 …`）が無い・exit が 0 でない
  DL5 シナリオの結び付け: 確定の一覧のある feature の凍結した .feature のシナリオが、tests/steps の @scenario・scenarios() の
      どれにも結び付いていない（tests/e2e・tests/external の結び付けも数える。範囲が tests/steps・tests/e2e・tests/external・src/・
      specs/features・確定の一覧を変えたときだけ見る）。@外部結合 のシナリオは tests/external の結び付けだけを数える（模擬で通した
      tests/steps の結び付けは外部結合を済ませたことにならない）。@総合 のシナリオは結び付けを求めず「総合 未実施」として数える
      （手で回す分は総合テスト仕様書の Excel に記録する。自動にするときは tests/e2e に結び付ける）
  DL6 題の形: src/ を変えたコミットの題が `feat: 緑 …`・`fix: 緑 …`・`refactor: …` でない・テストのコミットの題が
      `test: 赤 …` でない・緑の題に UT 番号もシナリオも無い・緑の題の UT-N の赤のテスト（test_UT_N_…）が親のコミットに無い・
      もう緑の番号だけを題に書いて（直前の緑より後に、その番号の赤が無い）、新しい実装のファイルを足した（tools/loop_fresh.py）
  DL7 実装だけの変更の理由（知らせるだけで止めない）: src/ を変え、仕様（specs/・要件と設計の原本）もテストも変えていない範囲で、理由の無いコミットごと。
      理由は、緑の題の UT 番号かシナリオ・コミットの本文の「仕様を変えない理由: …」の行・実行の記録の loop_allow のどれか。
      機能要件の範囲（project.yaml の anchor_businesses）を書いた案件だけで見る

  DL8 骨組みの見直し（作り方の定義のある案件だけ）: 題が `feat: 骨組み …` のコミットは、定義で骨組みを使う部品（red.skeleton と entry.test）に
      限り、試験の確定より前に置ける。未実装の印（red.marker）を足していないか、後に同じ部品の確定が無ければ止める
  DL9 確定した試験を外せるのは人だけ: 範囲の中のコミットが、確定の一覧から試験を外した・指紋を変えた・一覧を消した・名前を変えた・別の一覧へ移したのに、
      仕様の改訂でも、比べる元（main）に入った人の承認の記録（docs/00-project/test-unlocks.yaml。tools/lock_release.py）でもない。一覧に足した指紋が、そのコミットにある試験の中身と違い、
      実装より前に同じ中身の試験も入っていない（これだけは、枝を作り直さないと消えない）。
      記録の形の誤りも言う。元に戻せば消える。下の loop_allow では許さない（AI が書ける記録なので）
  DL10 読まれない実装（知らせるだけで止めない）: 範囲で足した実装のファイルの名前が、確定した試験にも、そこからたどれる実装にも出てこない

案件が作り方の定義（build-definition.yaml）を持てば、どれが実装・試験・走り方かは定義の分類で決まり（tools/stacks/guards.py）、DL2 は部品ごとに見る。
定義の変更と実装の変更は同じ範囲に入れない（DL3）。無い案件は、このファイルの決めで動く。

許す: docs/00-project/runs/*.yaml の `loop_allow: [{rule, commit | target, reason}]`（実行の記録。オーケストレーターが書き、
PR で人が読む）。reason が空の行は数えない。許したものは「許した」として出す（黙って消さない）。
終了コード: 0 = 誤り 0 件 / 1 = 誤りがある / 2 = 走らせられない（比べる枝が無い・Git でない）。
止めるのはうっかり（順の取り違え・並んで入った実装で赤を見ていない・結び付け忘れ）で、履歴の書き換えや記録の偽りは
止めない（期待値の守りは test_lock.py と hooks、中身は人のレビュー）。
"""
from __future__ import annotations

import argparse
import ast
import json
import pathlib
import re
import subprocess
import sys

import id_shapes
import lock_release
import loop_fresh
import own_definition
import test_lock

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOCKS = "docs/00-project/test-locks/"
RUNS = "docs/00-project/runs/"
FEATURES = "specs/features/"
STEPS, UNIT, E2E, SRC = "tests/steps/", "tests/unit/", "tests/e2e/", "src/"
EXTERNAL = "tests/external/"               # 外部結合（@外部結合。相手の検証環境で回す。テストの段は design-docs の schemas.md）
BIND_DIRS = (STEPS, E2E, EXTERNAL)        # シナリオを結び付ける所（画面を通す結合は tests/e2e、外部結合は tests/external）
DEPENDENCY_FILES = ("pyproject.toml", "uv.lock", "package.json", "package-lock.json")   # 環境の担当が書く依存の定義（実装に数えない）
TEST_DIRS = (STEPS, UNIT, E2E, EXTERNAL)  # 実装と混ぜない（DL3）
RED_DIRS = (STEPS, UNIT)                  # 赤の記録が要る（DL4）。e2e は画面ができてから回すので外す
# tests/external も外す: 相手（本物・模擬）の無い所では外部結合の赤を見られない。赤は周の報告に書く（build-loop 2.5 の 1）
RED_KEYS = ("対象", "未実装", "テストの誤り", "未確認", "通る", "許した")
RED_RE = re.compile(r"^Red-Check:\s*exit=(\d+)((?:\s+\S+=\d+)*)\s*$", re.M)
GREEN_TITLE = re.compile(r"^(feat|fix): 緑[ 　]")
REFACTOR_TITLE = re.compile(r"^refactor: ")
SKELETON_TITLE = re.compile(r"^feat: 骨組み[ 　]")
RED_TITLE = re.compile(r"^test: 赤[ 　]")
UT_RE = re.compile(id_shapes.of("UT", capture=True))
SCENARIO_KW = ("Scenario Outline", "Scenario Template", "Scenario", "Example",
               "シナリオアウトライン", "シナリオテンプレート", "シナリオテンプレ", "テンプレ", "シナリオ")
ERROR, ALLOWED, NOTICE = "error", "allowed", "notice"   # notice は知らせるだけ（終了コードを変えない）
SPEC_DIRS = ("specs/", "docs/01-requirements/", "docs/02-design/", "tests/")   # 仕様とテスト（DL7）
REASON_RE = re.compile(r"^仕様を変えない理由[:：][ \t　]*\S", re.M)


class GitError(RuntimeError):
    pass


def _git(root: pathlib.Path, *args: str) -> str:
    p = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if p.returncode != 0:
        raise GitError(f"git {' '.join(args)}: {p.stderr.strip()[:300]}")
    return p.stdout


def red_record(message: str) -> dict | None:
    """コミットの本文の `Red-Check:` の行（最後のもの）を読む。無ければ None。"""
    found = RED_RE.findall(message)
    if not found:
        return None
    code, rest = found[-1]
    out = {"exit": int(code)}
    for kv in rest.split():
        k, _, v = kv.partition("=")
        out[k] = int(v)
    return out


def _is_test(path: str, dirs=TEST_DIRS) -> bool:
    name = path.rsplit("/", 1)[-1]
    return path.startswith(dirs) and name.endswith(".py") and (name.startswith("test_") or name.endswith("_test.py"))


def _is_impl(path: str) -> bool:
    return path.startswith(SRC) and path.rsplit("/", 1)[-1] not in DEPENDENCY_FILES and not test_lock.is_web_test(path)


def _feature_of(path: str, top: str) -> str | None:
    rest = path[len(top):].split("/")
    return rest[0] if path.startswith(top) and len(rest) > 1 and rest[0] != "internal" else None


def commits(root: pathlib.Path, base: str) -> list[dict]:
    """<base>..HEAD のコミット（古い順・マージを除く）と、変えたファイル（状態つき）・題・本文。

    履歴が浅いと、base より前のコミットが base につながらず、過去の全部がこの範囲に入る。数えずに止める。"""
    if _git(root, "rev-parse", "--is-shallow-repository").strip() == "true":
        raise GitError("履歴が浅い（--depth で取った）ので、比べる元からのコミットを数えられない。git fetch --unshallow で全部の履歴を取ってから回す")
    _git(root, "rev-parse", "--verify", f"{base}^{{commit}}")
    out = []
    for sha in _git(root, "rev-list", "--reverse", "--no-merges", f"{base}..HEAD").split():
        msg = _git(root, "show", "-s", "--format=%B", sha)
        files = {}
        said = _git(root, "show", "--format=", "--name-status", "--no-renames", "-z", sha).split("\0")      # -z: 日本語や引用符の入る名前を包ませない
        for st, path in zip(said[::2], said[1::2]):
            files[path] = st.strip()[:1]
        out.append({"sha": sha, "title": msg.splitlines()[0] if msg else "", "message": msg, "files": files})
    return out


def _tree_has(root: pathlib.Path, rev: str, prefix: str, pattern: str | None = None) -> list[str]:
    try:
        names = [n for n in _git(root, "ls-tree", "-r", "-z", "--name-only", rev, "--", prefix.rstrip("/")).split("\0") if n]
    except GitError:
        return []
    return [n for n in names if pattern is None or re.search(pattern, n)]


def _grep_tree(root: pathlib.Path, rev: str, prefix: str, needle: str) -> bool:
    p = subprocess.run(["git", "grep", "-q", "-E", needle, rev, "--", prefix.rstrip("/")], cwd=root, capture_output=True)
    return p.returncode == 0


# ---------------------------------------------------------------- 許す
def allowances(root: pathlib.Path) -> list[dict]:
    import source_yaml as yaml
    out = []
    for p in sorted((root / RUNS).glob("*.yaml")):
        try:
            text = p.read_text(encoding="utf-8")
            doc = yaml.safe_load(text) or {}
            raw = yaml.load(text, Loader=yaml.BaseLoader) or {}   # 全部を文字で読む
        except yaml.YAMLError:
            continue
        for i, a in enumerate(doc.get("loop_allow") or [] if isinstance(doc, dict) else []):
            if isinstance(a, dict) and str(a.get("reason") or "").strip() and a.get("rule"):
                # 番号は書いた字のまま使う。頭の 7 字が数字だけだと数に読まれ、頭の 0 が消えて許しが効かない
                sha = {"commit": raw["loop_allow"][i]["commit"]} if a.get("commit") is not None else {}
                out.append({**a, **sha, "from": p.relative_to(root).as_posix()})
    return out


def _allowed(allow: list[dict], code: str, sha: str | None = None, target: str | None = None) -> dict | None:
    for a in allow:
        if str(a.get("rule")) != code:
            continue
        c, t = str(a.get("commit") or ""), str(a.get("target") or "")
        if sha and len(c) >= 7 and sha.startswith(c):
            return a
        if target and t and (t == target or target.endswith(": " + t)):
            return a
    return None


# ---------------------------------------------------------------- シナリオの結び付け（DL5）
def scenarios_in(text: str) -> list[str]:
    names = []
    for line in text.splitlines():
        s = line.strip()
        for kw in SCENARIO_KW:
            if s.startswith(kw) and s[len(kw):].lstrip().startswith((":", "：")):
                names.append(s[len(kw):].lstrip()[1:].strip())
                break
    return names


def _const_strings(tree: ast.Module) -> dict[str, str]:
    out = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    out[t.id] = n.value.value
    return out


def _arg(node, consts: dict[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return consts.get(node.id)
    return None


TAG_EXTERNAL, TAG_SYSTEM = "@外部結合", "@総合"   # テストの段のタグ（level_cover の LV4 と同じ）


def scenario_tags(text: str) -> list[tuple[str, set[str]]]:
    """[(シナリオの名前, タグ)]。機能（Feature）に付けたタグは全部のシナリオに効く。"""
    out, pending, feature = [], set(), set()
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("@"):
            pending |= {w for w in s.split() if w.startswith("@")}
            continue
        if s.startswith(("機能", "Feature")) and s.split(":")[0].split("：")[0].strip() in ("機能", "Feature"):
            feature, pending = pending, set()
            continue
        names = scenarios_in(s)
        if names:
            out.append((names[0], feature | pending))
            pending = set()
        elif s and not s.startswith("#"):
            pending = set()
    return out


def _passed(call: ast.Call, slot: tuple[int, str]):
    """手元の関数の呼び出しで、slot（何番目・引数の名前）に渡した値。"""
    i, param = slot
    return call.args[i] if i < len(call.args) else next((k.value for k in call.keywords if k.arg == param), None)


def _bind_helpers(tree: ast.Module) -> dict[str, tuple]:
    """scenario を呼ぶだけの手元の関数（1 段）: 名前 → (feature, シナリオの名前)。それぞれ、引数なら (何番目, 引数の名前)、ほかは式。"""
    out = {}
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef):
            continue
        params = [a.arg for a in fn.args.args]
        for n in ast.walk(fn):
            if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == "scenario" and len(n.args) >= 2:
                slots = tuple((params.index(a.id), a.id) if isinstance(a, ast.Name) and a.id in params else a for a in n.args[:2])
                if isinstance(slots[1], tuple):   # シナリオの名前を引数で受ける関数だけ
                    out[fn.name] = slots
    return out


def bindings(root: pathlib.Path, dirs: tuple[str, ...] = BIND_DIRS) -> tuple[set[tuple[str, str]], list[str]]:
    """dirs（既定は tests/steps・tests/e2e・tests/external）の下の @scenario(feature, 名前) と scenarios(場所)。ファイルも渡せる。"""
    pairs, places = set(), []
    for p in sorted(x for d in dirs for x in ([root / d] if (root / d).is_file() else (root / d).rglob("*.py"))):
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        consts = _const_strings(tree)
        helpers = _bind_helpers(tree)
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            name = getattr(n.func, "id", getattr(n.func, "attr", ""))
            if name in helpers and isinstance(n.func, ast.Name):   # 同じ名前の持ち物（table.bind）は別の物
                f, s = (_arg(_passed(n, slot), consts) if isinstance(slot, tuple) else _arg(slot, consts) for slot in helpers[name])
                if f and s:
                    pairs.add((f.strip("./"), s.strip()))
            elif name == "scenario" and len(n.args) >= 2:
                f, s = _arg(n.args[0], consts), _arg(n.args[1], consts)
                if f and s:
                    pairs.add((f.strip("./"), s.strip()))
            elif name == "scenarios":
                places += [a.strip("./") for a in (_arg(x, consts) for x in n.args) if a is not None]
    return pairs, places


def _matches(rel: str, ref: str) -> bool:
    """features の下の相対のパス rel が、@scenario・scenarios() の書いた場所 ref に当たるか。"""
    ref = ref.removeprefix(FEATURES).strip("/")
    if not ref:
        return True
    if ref.endswith(".feature"):
        return rel == ref or rel.endswith("/" + ref)
    return rel.startswith(ref + "/") or ("/" + ref + "/") in ("/" + rel)


def _locked_features(root: pathlib.Path):
    locked = {p.stem for p in (root / LOCKS).glob("*.json")}
    for f in sorted((root / FEATURES).rglob("*.feature")):
        if {f.stem, test_lock.path_of(root, f.stem).stem} & locked:      # 空白の入る名前は、一覧の名前では - に替わる
            yield f.relative_to(root / FEATURES).as_posix(), scenario_tags(f.read_text(encoding="utf-8"))


def unbound(root: pathlib.Path) -> list[tuple[str, str]]:
    """確定の一覧のある feature の、結び付いていないシナリオ（feature のパス, シナリオの名前）。
    @外部結合 は tests/external の結び付けだけを数える。@総合 は数えない（pending_system）。"""
    every, ext = bindings(root), bindings(root, (EXTERNAL,))
    out = []
    for rel, scs in _locked_features(root):
        for name, tags in scs:
            if TAG_SYSTEM in tags:
                continue
            pairs, places = ext if TAG_EXTERNAL in tags else every
            if any(_matches(rel, p) for p in places) or any(_matches(rel, ref) and s == name for ref, s in pairs):
                continue
            out.append((rel, name))
    return out


def pending_system(root: pathlib.Path) -> list[str]:
    """確定の一覧のある feature の @総合 のシナリオ（結び付けを求めず、総合 未実施 として数える）。"""
    return [f"{rel}: {name}" for rel, scs in _locked_features(root) for name, tags in scs if TAG_SYSTEM in tags]


def _external_tagged(root: pathlib.Path) -> set[tuple[str, str]]:
    return {(rel, name) for rel, scs in _locked_features(root) for name, tags in scs if TAG_EXTERNAL in tags}


def _anchored(root: pathlib.Path) -> bool:
    """機能要件の範囲（anchor_businesses）を書いた案件か。"""
    import source_yaml as yaml
    from function_anchor import scope_of
    p = root / "project.yaml"
    try:
        doc = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    except yaml.YAMLError:
        return False
    return bool(scope_of(doc.get("project"))) if isinstance(doc, dict) else False


# ---------------------------------------------------------------- 作り方の定義のある案件
def _added(diff: str) -> list[str]:
    """差分の文で、足した行（ファイルの名前の行は除く）。"""
    out, inside = [], False
    for x in diff.splitlines():
        if x.startswith(("diff --git ", "@@")):
            inside = x.startswith("@@")
        elif inside and x.startswith("+"):
            out.append(x[1:])
    return out


class Order:
    """コミットの順を、定義の分類と確定の一覧の中身で見る。"""

    def __init__(self, root: pathlib.Path, g, cs: list[dict]):
        self.root, self.g, self.cs, self._locks = root, g, cs, {}
        self.passed: dict[str, str] = {}                  # 題の番号で通したコミット → その中身（知らせに出す）

    def parts(self, c: dict) -> set[str]:
        """コミットが実装を変えた部品。"""
        return {p.id for f in c["files"] if self.g.impl(f) and (p := self.g.component(f))}

    def locks(self, rev: str) -> dict[str, dict]:
        """rev の時点の確定の一覧。名前 → {files, uts: {(番号, 部品)}, parts}。"""
        try:
            tree = _git(self.root, "rev-parse", "--verify", "--quiet", f"{rev}:{LOCKS.rstrip('/')}").strip()
        except GitError:
            return {}
        if tree not in self._locks:
            out = {}
            for path in _tree_has(self.root, rev, LOCKS, r"\.json$"):
                try:
                    doc = json.loads(_git(self.root, "show", f"{rev}:{path}"))
                    files = list(doc["files"])
                    uts = {(int(m[1]), str(r["component"])) for r in doc["uts"] if (m := UT_RE.fullmatch(str(r["id"])))} if "uts" in doc \
                        else {u for f in files if self.g.kind(f) == "test" for u in self.g.units(f, self.text(rev, f))}
                except (ValueError, KeyError, TypeError):
                    raise GitError(f"{rev[:7]} の {path} が確定の一覧として読めない") from None
                out[path[len(LOCKS):-5]] = {"files": files, "uts": uts, "parts": self.g.locked_parts(files) | {c for _, c in uts}}
            self._locks[tree] = out
        return self._locks[tree]

    def text(self, rev: str, path: str) -> str:
        p = subprocess.run(["git", "show", f"{rev}:{path}"], cwd=self.root, capture_output=True)
        return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else ""

    def gained(self, c: dict) -> dict[str, tuple[str, set]]:
        """コミットが新しく確定した部品 → (一覧の名前, 増えた UT)。前からある一覧に足した分も数える。"""
        if not any(p.startswith(LOCKS) for p in c["files"]):
            return {}
        was, now, out = self.locks(f"{c['sha']}^"), self.locks(c["sha"]), {}
        old_files = {f for x in was.values() for f in x["files"]}
        old_uts = {u for x in was.values() for u in x["uts"]}
        for name, x in now.items():
            uts = x["uts"] - old_uts
            for part in self.g.locked_parts(set(x["files"]) - old_files) | {p for _, p in uts}:
                out[part] = (name, {u for u in uts if u[1] == part})
        return out

    def early(self, i: int) -> str | None:
        """i 番目のコミットが、部品の試験の確定より前に実装を変えていれば、その理由（DL2）。"""
        c = self.cs[i]
        before = self.locks(f"{c['sha']}^")
        ids = {int(n) for n in UT_RE.findall(c["title"])}
        for part in sorted(self.parts(c)):
            if not self.g.tested(part):
                if not before:
                    return f"の時点で確定の一覧（{LOCKS}）が無い"
                continue
            if not any(part in x["parts"] for x in before.values()):
                return f"の時点で、部品 {part} の試験の確定が無い"
            if not (later := sorted({x[part][0] for d in self.cs[i + 1:] if part in (x := self.gained(d))})):
                continue
            after = f"{'・'.join(later)} のテスト（部品 {part}）の確定より前に"
            uts = {u for x in before.values() for u in x["uts"]}
            if not (ids and ids <= {n for n, _ in uts} and any((n, part) in uts for n in ids)):
                return f"が、{after}実装を変えた（先に確定した UT の直しなら、題に UT の番号を書く）"
            # 題の UT は全部、先に確定してある。今ある実装の直しだけを通す（新しいファイルは、次の機能の実装を先に置いた物と見分けられない）
            if new := [f for f, st in c["files"].items() if st not in ("M", "D") and self.g.impl(f) and self.g.component(f).id == part]:
                return f"が、{after}実装のファイル（{new[0]}{' ほか' if len(new) > 1 else ''}）を足した（題の UT の番号で通るのは、今ある実装の直しだけ）"
            self.passed[c["sha"]] = after
        return None

    def skeleton(self, i: int) -> dict | str | None:
        """骨組みのコミットなら、見直した確定（無ければ、認めない理由）。骨組みの題でない・骨組みを使わない部品なら None。"""
        c = self.cs[i]
        parts = self.parts(c)
        if not SKELETON_TITLE.match(c["title"]) or not parts or not all(self.g.skeleton(p) for p in parts):
            return None
        found, lines = [], 0
        for part in sorted(parts):
            mine = [f for f in c["files"] if self.g.impl(f) and self.g.component(f).id == part]
            diff = _git(self.root, "show", "--format=", "--unified=0", "--no-renames", "--no-ext-diff", "--no-textconv", "--text", c["sha"], "--", *mine)
            added = _added(diff)
            lines += len(added)
            if not any(m in x for m in self.g.marks(part) for x in added):
                return f"部品 {part} の骨組みが、未実装の印（{'・'.join(self.g.marks(part)) or '定義に無い'}）を足していない。答えを書いた実装なら、試験の確定の後に「feat: 緑 …」で入れる"
            at = next(((d, x[part]) for d in self.cs[i + 1:] if part in (x := self.gained(d))), None)
            if at is None:
                return f"部品 {part} の骨組みの後に、同じ部品の試験の確定が無い。骨組みが答えを持たないことを、赤で見直せない"
            found.append({"commit": c["sha"], "component": part, "lock_commit": at[0]["sha"], "feature": at[1][0], "uts": [f"UT-{n:03}" for n, _ in sorted(at[1][1])]})
        return {"rows": found, "lines": lines}

    def red_before(self, sha: str, n: int) -> bool:
        """UT の番号 n の契約の試験が、sha の親にあるか。"""
        p = subprocess.run(["git", "grep", "-l", "-z", "-I", "-F", "-e", str(n), f"{sha}^"], cwd=self.root, capture_output=True)
        files = [x.partition(":")[2] for x in p.stdout.decode("utf-8", "replace").split("\0") if x]
        return any(n in {u for u, _ in self.g.units(f, self.text(f"{sha}^", f))} for f in files if self.g.kind(f) == "test")


def definition_of(root: pathlib.Path):
    """案件の作り方の定義の読み手。無ければ None。原本と写しの中身・形まで確かめ、だめなら例外。"""
    if (g := own_definition.own(root)) is None:
        return None
    from stacks import definition as D, stack
    if not hasattr(test_lock, "own"):                     # 同期が残した前の版は、定義の試験を確定しない
        raise D.DefinitionError("tools/test_lock.py が前の版。/sync-projects の差分を取り込む")
    data, bad = stack.read(root / D.DEFINITION)
    if bad:
        raise D.DefinitionError(f"{D.DEFINITION} の形に誤りがある（{bad[0].where}: {bad[0].message}）。直して作り直す: {D.COMPILE}")
    if json.loads((root / D.COMPILED).read_text(encoding="utf-8")) != stack.compiled(data, root / D.DEFINITION):
        raise D.DefinitionError(f"{D.COMPILED} の中身が原本と合わない。作り直す: {D.COMPILE}")
    return g


def hidden_impl(root: pathlib.Path, base: str, g, had: list[str]):
    """定義を変えた範囲で、実装かどうかを見る決め。足した・変えた定義が実装を外しても見えるように、比べる元の決めか今の定義のどちらかが実装と言えば実装と見る。"""
    from stacks import definition as D, guards
    if not had:
        return lambda p: _is_impl(p) or g.impl(p)
    try:
        was = guards.Guards(root, D.Definition(D.expand(D.parse(_git(root, "show", f"{base}:{D.COMPILED}"), "比べる元の定義"))))
    except (GitError, D.DefinitionError, KeyError, TypeError):      # 元の定義が読めなければ、文書と入口のほかは全部、実装と見る
        return lambda p: not p.startswith(("docs/", "script/gn/"))
    return lambda p: was.impl(p) or g.impl(p)


# ---------------------------------------------------------------- 本体
def check(root: pathlib.Path, base: str) -> dict:
    root = pathlib.Path(root).resolve()
    g = definition_of(root)
    cs = commits(root, base)
    order = Order(root, g, cs) if g else None
    impl = g.impl if g else _is_impl
    is_red = lambda p: _is_test(p, RED_DIRS)  # noqa: E731
    is_case = lambda p: _is_test(p) or test_lock.is_web_test(p) or bool(g and g.kind(p) == "test")  # noqa: E731
    allow = allowances(root)
    items: list[dict] = []

    def add(code, where, msg, sha=None, target=None):
        a = _allowed(allow, code, sha, target)
        items.append({"code": code, "where": where, "msg": msg, "kind": ALLOWED if a else ERROR,
                      **({"reason": a["reason"], "from": a["from"]} if a else {})})

    short = lambda c: c["sha"][:7]  # noqa: E731
    touches = lambda c, pref: any(p.startswith(pref) for p in c["files"])  # noqa: E731
    src_commits = [c for c in cs if any(impl(p) for p in c["files"])]

    # DL1 外の輪が先（feature ごとに、単体とステップ定義を最初に足したコミットの順）
    first: dict[tuple[str, str], int] = {}
    for i, c in enumerate(cs):
        for p, st in c["files"].items():
            for top in (STEPS, UNIT):
                f = _feature_of(p, top)
                if f and st == "A" and _is_test(p):
                    first.setdefault((top, f), i)
    for f, x in (order.locks("HEAD") if g else {}).items():      # 定義のある案件は、試験の置き場所が機能の名前を持たない。確定の一覧で引く
        for i, c in enumerate(cs):
            for p in x["files"]:
                if c["files"].get(p) == "A" and (top := STEPS if p.startswith(STEPS) and is_red(p) else UNIT if g.kind(p) == "test" else None):
                    first[top, f] = min(first.get((top, f), i), i)
    for (top, f), i in sorted(first.items(), key=lambda x: x[1]):
        if top != UNIT:
            continue
        j = first.get((STEPS, f))
        if j is not None and j > i:
            add("DL1", f"{LOCKS}{f}.json" if g else f"{UNIT}{f}/", f"{f} の単体テスト（{short(cs[i])}）をシナリオのステップ定義（{short(cs[j])}）より先に足した。"
                "外の輪（シナリオの赤）から始め、内の輪（単体の赤・緑・リファクタ）へ進む", cs[i]["sha"])

    # DL2 テストの確定が実装より先
    lock_at = {}
    for i, c in enumerate(cs):
        for p, st in c["files"].items():
            if p.startswith(LOCKS) and p.endswith(".json") and st == "A":
                lock_at.setdefault(p[len(LOCKS):-5], i)
    bones: dict[str, dict] = {}                   # 骨組みと認めたコミット（DL8）
    for c in src_commits if g else []:
        i = cs.index(c)
        found = order.skeleton(i)
        if isinstance(found, str):
            add("DL8", short(c), f"{short(c)}「{c['title']}」: {found}", c["sha"])
        if found:
            bones[c["sha"]] = found if isinstance(found, dict) else {"rows": [], "lines": 0}
        elif why := order.early(i):
            add("DL2", short(c), f"{short(c)}「{c['title']}」{why}。テストを書いて赤を見て、test_lock.py lock で確定してから実装する", c["sha"])
    for c in src_commits if not g else []:
        i = cs.index(c)
        parent = f"{c['sha']}^"
        if not _tree_has(root, parent, LOCKS, r"\.json$"):
            add("DL2", c["sha"][:7], f"{short(c)}「{c['title']}」の時点で確定の一覧（{LOCKS}）が無い。テストを書いて赤を見て、"
                "test_lock.py lock で確定してから実装する", c["sha"])
            continue
        later = [f for f, j in lock_at.items() if j > i]
        if later:
            add("DL2", c["sha"][:7], f"{short(c)}「{c['title']}」が、{'・'.join(sorted(later))} のテストの確定より前に実装を変えた", c["sha"])

    # DL9 確定した試験を外せるのは、仕様の改訂か、main に入った人の承認だけ。loop_allow（AI が書ける記録）では許さない
    touched = [(i, c["sha"]) for i, c in enumerate(cs) if any(p.startswith(LOCKS) for p in c["files"])]
    errors, free = lock_release.history(root, touched, base, [c["sha"] for c in src_commits])
    items += [{"code": "DL9", "where": sha[:7], "msg": f"{sha[:7]} が、{msg}", "kind": ERROR} for sha, msg in errors]
    items += [{"code": "DL9", "where": lock_release.FILE, "msg": bad, "kind": ERROR} for bad in lock_release.working(root)[1]]
    early = {i["where"] for i in items if i["code"] == "DL2"}
    for i, c in enumerate(cs) if free else []:
        if any(impl(p) for p in c["files"]) and short(c) not in early and (left := lock_release.still_free(root, free, i, f"{c['sha']}^")):
            add("DL2", short(c), f"{short(c)}「{c['title']}」が、確定から外した試験（{left[0]}{' ほか' if len(left) > 1 else ''}）を確定し直す前に実装を変えた。"
                "直して赤を見て、test_lock.py lock で確定し直してから実装する", c["sha"])

    names = [n for f in sorted((root / FEATURES).rglob("*.feature")) for n in scenarios_in(f.read_text(encoding="utf-8"))] if g else []
    had = _tree_has(root, base, own_definition.DEFINITIONS[0].rpartition("/")[0], r"/build-definition\.ya?ml$")
    moved = [p for p in own_definition.DEFINITIONS if any(p in c["files"] for c in cs)] if g else []
    if had and g is None and (beside := [(c, p) for c in cs for p in c["files"] if not p.startswith(("docs/", "script/gn/"))]):
        add("DL3", had[0], f"作り方の定義を消した範囲で、ほかのファイル（{short(beside[0][0])} の {beside[0][1]}{' ほか' if len(beside) > 1 else ''}）も変えた。"
            "定義が無くなると、どれが実装かを見分けられない。定義を消す変更だけを先に PR にして、人の承認を得る", target=had[0])
    counts = hidden_impl(root, base, g, had) if moved else None
    if moved and (beside := [c for c in cs if any(counts(p) for p in c["files"])]):
        add("DL3", moved[0], f"作り方の定義の変更と実装の変更（{short(beside[0])}{' ほか' if len(beside) > 1 else ''}）が同じ範囲にある。"
            "分類を変えると、どの守りが効くかが変わる。定義の変更だけを先に PR にして、人の承認を得る", target=moved[0])

    for c in cs:
        tests = [p for p in c["files"] if (p.startswith(TEST_DIRS) and p.endswith(".py")) or test_lock.is_web_test(p)
                 or g and (g.mixed(p) or g.settings(p))]
        src = [p for p in c["files"] if impl(p)]
        # DL3 テストと実装を混ぜない
        if tests and src:
            add("DL3", short(c), f"{short(c)}「{c['title']}」がテスト（{tests[0]}{' ほか' if len(tests) > 1 else ''}）と"
                f"実装（{src[0]}{' ほか' if len(src) > 1 else ''}）を同じコミットで変えた。赤のコミットと緑のコミットに分ける", c["sha"])
        # DL4 赤の記録
        red_files = [p for p, st in c["files"].items() if st != "D" and (g.red(p, is_red) if g else is_red(p))]
        if red_files:
            rec = red_record(c["message"])
            if rec is None:
                add("DL4", short(c), f"{short(c)}「{c['title']}」がテスト（{red_files[0]}）を足した・変えたのに、赤の記録の行が本文に無い。"
                    "red_check.py <書いたテスト> --trailer の最後の行（Red-Check: …）を本文に写す", c["sha"])
            elif rec["exit"] != 0:
                add("DL4", short(c), f"{short(c)}「{c['title']}」の赤の記録が exit={rec['exit']}（"
                    + "・".join(f"{k} {rec[k]}" for k in RED_KEYS if k in rec) + "）。赤を確かめられていない", c["sha"])
        # DL6 題の形
        if src:
            if c["sha"] in bones:
                pass
            elif not (GREEN_TITLE.match(c["title"]) or REFACTOR_TITLE.match(c["title"])):
                add("DL6", short(c), f"{short(c)}「{c['title']}」: 実装のコミットの題は「feat: 緑 <UT 番号かシナリオ>」か「refactor: …」にする", c["sha"])
            elif GREEN_TITLE.match(c["title"]):
                ids = UT_RE.findall(c["title"])
                if not ids and not (any(n and n in c["title"] for n in names) if g else "シナリオ" in c["title"]):
                    add("DL6", short(c), f"{short(c)}「{c['title']}」: 緑にした UT 番号（UT-…）かシナリオを題に書く", c["sha"])
                for n in ids:
                    if not _grep_tree(root, f"{c['sha']}^", UNIT, rf"def test_UT_0*{int(n)}(_|\()") and not (g and order.red_before(c["sha"], int(n))):
                        add("DL6", short(c), f"{short(c)}「{c['title']}」: UT-{n} の赤のテスト（test_UT_{n}_…）が、このコミットより前に無い", c["sha"])
                told = any(x["code"] == "DL2" and x["where"] == short(c) for x in items)           # 確定より前に足したと言った物は、重ねて言わない
                if not told and (more := loop_fresh.again(root, cs, cs.index(c), [int(n) for n in ids], impl, is_case)):
                    add("DL6", short(c), f"{short(c)}「{c['title']}」が、もう緑の番号だけを題に書いて、新しい実装のファイル（{more[0]}{' ほか' if len(more) > 1 else ''}）を足した。"
                        "新しい動きなら、先に試験を書いて「test: 赤 …」の commit を置く。動きを変えずに分けただけなら、題を「refactor: …」にする", c["sha"])
        elif red_files and not RED_TITLE.match(c["title"]):
            add("DL6", short(c), f"{short(c)}「{c['title']}」: テストのコミットの題は「test: 赤 <UT 番号かシナリオ>」にする", c["sha"])

    # DL5 シナリオの結び付け
    pend: list[str] = []
    if any(touches(c, d) for c in cs for d in (STEPS, E2E, EXTERNAL, SRC, FEATURES, LOCKS)) or g and src_commits:
        ext = _external_tagged(root)
        for rel, name in unbound(root):
            if (rel, name) in ext:
                msg = (f"シナリオ「{name}」は {TAG_EXTERNAL} なのに、tests/external のステップ定義に結び付いていない"
                       "（tests/steps・tests/e2e の結び付けは模擬で通すので数えない）。tests/external に結び付けるか、先送りの理由を loop_allow に書く")
            else:
                msg = (f"シナリオ「{name}」がどのステップ定義（@scenario・scenarios()）にも結び付いていない。"
                       "結び付けて赤を見るか、先送りの理由を実行の記録の loop_allow に書く")
            add("DL5", f"{FEATURES}{rel}", msg, target=f"{rel}: {name}")
        pend = pending_system(root)

    # DL7 実装だけの変更の理由（知らせるだけ）
    stated = lambda c: REASON_RE.search(c["message"]) or (GREEN_TITLE.match(c["title"]) and (UT_RE.search(c["title"]) or "シナリオ" in c["title"]))  # noqa: E731
    silent = [c for c in src_commits if not stated(c)]
    if silent and not any(touches(c, SPEC_DIRS) or g and any(g.mixed(p) for p in c["files"]) for c in cs) and _anchored(root):
        for c in silent:   # 1 つに理由があっても、ほかのコミットの理由にはならない
            add("DL7", short(c), f"{short(c)}「{c['title']}」が、仕様もテストも変えずに実装（src/）だけを変えたのに、理由が書かれていない。動きが変わるなら仕様から直し"
                "（決まりは .claude/rules/spec-anchor.md）、変わらないならコミットの本文に「仕様を変えない理由: …」の行を書く", c["sha"])
            if items[-1]["kind"] == ERROR:
                items[-1]["kind"] = NOTICE

    if loose := loop_fresh.unread(root, base, cs, impl):
        items.append({"code": "DL10", "where": loose[0], "kind": NOTICE, "msg": f"確定した試験からたどれない実装のファイルを {len(loose)} 件足した: {lock_release.names(loose)}。"
                      "試験の無い動きを足していないかを差分で読む（ファイルの名前が、試験にも、試験からたどれる実装にも出てこない）"})
    for sha, after in order.passed.items() if g else []:
        items.append({"code": "DL2", "where": sha[:7], "kind": NOTICE, "msg": f"{sha[:7]}「{next(c['title'] for c in cs if c['sha'] == sha)}」は、{after}実装を変えている。"
                      "題の UT が先に確定してあるので通した。次の機能の実装が混ざっていないかを差分で読む"})
    for sha, b in bones.items():
        if b["rows"]:
            items.append({"code": "DL8", "where": sha[:7], "kind": NOTICE, "msg": f"{sha[:7]} は試験の確定より前に置いた骨組み（部品 {'・'.join(r['component'] for r in b['rows'])}。実装の {b['lines']} 行を足した）。"
                          "ここでは印と後の確定だけを見ており、骨組みの上で試験を走らせ直していない（CI の parts の「赤の見直し」が走らせる）。試験の無い所に答えを書いていないかを差分で読む"})
    return {"ok": not any(i["kind"] == ERROR for i in items), "commits": len(cs), "items": items, "pending_system": pend,
            **({"skeletons": [r for b in bones.values() for r in b["rows"]]} if g else {})}


def to_markdown(res: dict) -> str:
    errs = [i for i in res["items"] if i["kind"] == ERROR]
    oks = [i for i in res["items"] if i["kind"] == ALLOWED]
    tell = [i for i in res["items"] if i["kind"] == NOTICE]
    lines = [f"## 二重の輪の検査: {'通った' if res['ok'] else '止める'}（コミット {res['commits']} 件・誤り {len(errs)} 件・許した {len(oks)} 件" + (f"・知らせ {len(tell)} 件" if tell else "") + "）", ""]
    if res["items"]:
        lines += ["| 検査 | 場所 | 中身 |", "|---|---|---|"]
        for i in errs + tell + oks:
            msg = i["msg"] + (f"（許した理由: {i['reason']}。{i['from']}）" if i["kind"] == ALLOWED else "")
            lines.append(f"| {i['code']}{'（許した）' if i['kind'] == ALLOWED else '（知らせるだけ）' if i['kind'] == NOTICE else ''} | {i['where']} | {msg.replace('|', '｜')} |")
    if res.get("pending_system"):
        lines += ["", f"総合 未実施 {len(res['pending_system'])} 本（@総合 のシナリオ。結び付けを求めない。総合テストの周で回し、成績を記録する）: "
                  + "・".join(res["pending_system"])]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, help="比べる枝（PR の CI では取ってきた base の先端）")
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    try:
        res = check(a.root, a.base)
    except (GitError, OSError) as e:
        print(f"loop_check: {e}", file=sys.stderr)
        return 2
    except MemoryError:
        raise
    except Exception as e:                        # 定義が使えなければ、どれが実装かが決まらない
        if not type(e).__module__.startswith("stacks"):
            raise
        print(f"loop_check: 作り方の定義が使えない: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, ensure_ascii=False, indent=1) if a.json else to_markdown(res))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
