"""conform — 適合の試し。案件の作り方の定義と入口で、正しい変更は通り、悪い変更は決めた守りが止めるかを、その案件の中で確かめる。

  run <部品 | - | --all> [--base <ref>] [--only K01,K21] [--limit 秒] [--json ファイル]     件（conform-cases.yaml の where が案件の物）を走らせる

案件を一時の場所に写し、案件の実装・試験・仕様・確定と許しの記録を外して、案件が書いた例（script/gn/<部品>/conform/）を並べ替えて置く。案件のファイルと Git には触らない。
守りは、案件の道具をそのまま呼ぶ。件ごとに「期待した符号だけが出たか」を見るので、別の理由で止まった物は「違う」になる。記録は使い回さない。

例は 5 つのフォルダで、中はリポジトリの直下からのパスで置く。中身は「数に 1 を足す処理」と、その試験 2 件。
  skeleton 骨組み（red.skeleton の部品だけ） / impl 正しい実装 / test 試験 2 件 / typo 無い名前を呼ぶ試験 2 件 / skip 飛ばす試験 2 件
点検の入口（entry.lint）のある部品は、あと 1 つ。無ければ、点検が違反で止まるかの件（K86）が「未確認」になる。
  lint 点検が止める違反が 1 つある実装
起動の入口（entry.start）のある部品は、あと 2 つ。無ければ、シナリオの手順を走らせる件（K91・K93）が「未確認」になる。
  app skeleton か impl に重ねると起きて、その処理を外から呼べるアプリ / scenario シナリオ 1 本と、外から叩く手順
パスと中身の {{名前}} は、件ごとに違う値に替わる:
  name・Name 機能の名前（小文字・頭だけ大文字） / route 手順が呼ぶ道筋（ふだんは name と同じ。打ち間違いの件で違う値になる） / ut1・ut2 番号 / n1・n2 渡す数 / want1・want2 期待値 / nonce 試験の題に入れる文字 / note 実装の注記に入れる文

結果: 使える = 全部が期待どおり / 条件つき = 違いは無いが、この案件では確かめられない件がある / 使えない = 違う件がある
  未確認 = 試せない・正しい変更（K01）を確かめていない・走りきれなかった件がある（途中で落ちた・時間切れ）・件の一覧が道具と合わない・件を選んだ
終了コード: 0 = 使える・条件つき（自分で書いた部品が無い時も） / 1 = 使えない・未確認 / 2 = 走らせられない（定義が使えない・知らない部品か件） / 128 + 番号 = 合図で止められた
言語の名前はここに書かない（試験が止める）。
"""
from __future__ import annotations

import argparse
import contextlib
import dataclasses
import json
import os
import pathlib
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import contract_tests  # noqa: E402
import loop_check  # noqa: E402
import red_check  # noqa: E402
import source_yaml as yaml  # noqa: E402
import test_lock  # noqa: E402
if __name__ == "__main__" and not hasattr(test_lock, "OUTER"):       # 同期は、案件が変えた道具を前の版のまま残す
    print(f"conform: tools/{pathlib.Path(test_lock.__file__).name} が前の版。/sync-projects の差分を取り込む", file=sys.stderr)
    sys.exit(2)
from stacks import definition as D  # noqa: E402
from stacks import guards, launch, outside, parts, red, results, rows, stack  # noqa: E402

GOOD, WRONG, UNSURE, OFF, NEVER = "期待どおり", "違う", "未確認", "当たらない", "見ない"       # 件ごと
FIT, COND, NG = "使える", "条件つき", "使えない"                                              # 部品ごと（ほかに 未確認）
FIRST = "K01"                                 # 正しい変更が通ること。これを確かめていなければ、止まった件にも意味が無い
LIMIT = 1500                                  # 秒。1 つの部品の全部の件
LONGER = "延ばす所: CI は GitHub の変数 CONFORM_MINUTES（job の上限の分。無ければ 30。件の上限はその 5 分前）、手元は --limit（秒）"
NEVERS = {"K19", "K31", "K45"}                # 機械では見分けられないので走らせない件。走らせる件は CASES。一覧の側で件が減っても気づくように、道具の側でも持つ
SELF = pathlib.Path(__file__).suffix
STEPS, FEATURES = "tests/steps", "specs/features"
HOLES = {"skeleton": {"name"}, "impl": {"name"}, "test": {"name", "ut1", "ut2", "n1", "n2", "want1", "want2", "nonce"}}
HOLES |= {"typo": {"name", "ut1", "ut2"}, "skip": {"name", "ut1", "ut2"}}
STARTS = {"app": set(), "scenario": {"name", "route", "n1", "want1"}}                          # 起動の入口のある部品の例。無くても、ほかの件は試せる
MORE = {"lint": "lint", **dict.fromkeys(STARTS, "start")}                                       # 無くても試せる例 → 要る入口
HOLE = re.compile(r"\{\{(\w+)\}\}")
RECORD = "Red-Check: exit=0 対象=2 未実装=2 テストの誤り=0 未確認=0 通る=0 許した=0"      # 赤の記録を主に見ない件で使う


class Unseen(Exception):
    """この件は、今の案件では確かめられない（理由）。"""


class NotHere(Exception):
    """この件は、この定義には当たらない（理由）。"""


class Broken(Exception):
    """試す前に足りない物がある（例・用意・土台）。"""


class Stopped(KeyboardInterrupt):
    """終わらせる合図を受けた。Ctrl-C と同じ道で、起こした物と写しを片付けて終わる。"""

    def __init__(self, number: int):
        super().__init__(number)
        self.number = number


@dataclasses.dataclass(frozen=True)
class Seen:
    """守りが出した指摘 1 件。"""
    code: str
    where: str
    message: str


@dataclasses.dataclass
class Step:
    """件の中の確かめ 1 つ。need が全部出て、need と also のほかが出なければよい。some は「このどれかだけが 1 つ以上」。どれも無ければ、0 件であること。"""
    what: str
    got: list[Seen]
    need: set[str] = dataclasses.field(default_factory=set)
    also: set[str] = dataclasses.field(default_factory=set)
    some: set[str] = dataclasses.field(default_factory=set)
    proof: object = None                      # 指摘の文が、この件の変更の事を言っているか
    hint: str = ""                            # 違った時の直し方

    def ok(self) -> bool:
        codes = {s.code for s in self.got}
        fine = bool(codes) and codes <= self.some if self.some else self.need <= codes <= self.need | self.also
        return fine and (self.proof is None or bool(self.proof(self.got)))


@dataclasses.dataclass(frozen=True)
class Feature:
    """例を 1 回置くときの値。"""
    part: str
    name: str
    nonce: str
    uts: tuple[int, int]
    n: tuple[int, int]
    want: tuple[int, int]

    def fill(self, **more) -> dict[str, str]:
        return {"name": self.name, "Name": self.name.capitalize(), "route": self.name, "nonce": self.nonce, "note": "適合の試し", "ut1": str(self.uts[0]), "ut2": str(self.uts[1]), "n1": str(self.n[0]),
                "n2": str(self.n[1]), "want1": str(self.want[0]), "want2": str(self.want[1]), **more}


def last(text: str, size: int) -> str:
    """道具の出力の終わり。渡さなかった環境変数の名前は長く並んで理由を押し出すので、外して最後に言う。"""
    lines = text.splitlines()
    told = [x for x in lines if not x.startswith(launch.LEFT)]
    return "\n".join(told)[-size:] + ("" if len(told) == len(lines) else "（入口に渡さなかった環境変数がある。名前は、tools/stacks/parts で同じ入口を打つと出る）")


# ---------------------------------------------------------------- 例
class Examples:
    """部品の例を読む。足りない・2 度置けない物は、試す前に Broken にする。"""

    def __init__(self, root: pathlib.Path, g, c):
        self.top, self.c, self.files = root / D.ENTRY / c.id / "conform", c, {}
        skeleton = g.skeleton(c.id)
        for kind, holes in {**HOLES, "lint": {"name"}, **STARTS}.items():
            if kind == "skeleton" and not skeleton or kind in MORE and not (c.data["entry"].get(MORE[kind]) and (self.top / kind).is_dir()):
                continue
            at = self.top / kind
            found = {p.relative_to(at).as_posix(): p.read_text(encoding="utf-8") for p in sorted(at.rglob("*")) if p.is_file()}
            if not found:
                raise Broken(f"例 {D.ENTRY}/{c.id}/conform/{kind}/ が無いか、空")
            have = {h for path, text in found.items() for h in HOLE.findall(path + text)}
            if odd := sorted(have - set(Feature("", "", "", (0, 0), (0, 0), (0, 0)).fill())):
                raise Broken(f"例 {kind} に、知らない穴 {'・'.join(odd)} がある")
            if lost := sorted(holes - have):
                raise Broken(f"例 {kind} に、穴 {'・'.join(lost)} が無い")
            self.files[kind] = found
        a, b = (Feature(c.id, f"gn{x}", x, (n, n + 1), (n, n), (n, n)) for x, n in (("aa", 11), ("bb", 21)))
        want = {"skeleton": "source", "impl": "source", "lint": "source", "app": "source", "test": "test", "typo": "test", "skip": "test"}
        for kind, found in self.files.items():
            one, other = self.render(kind, a), self.render(kind, b)
            if same := [p for p in one if p in other and one[p] != other[p]]:
                raise Broken(f"例 {kind} の {same[0]} は、2 つ目の機能で上書きされる。穴 name をパスに入れる")
            if kind == "scenario":
                self.placed(one, a.name)
                continue
            kinds = {p: g.kind(p) if g.component(p) and g.component(p).id == c.id else None for p in one}
            if want[kind] not in kinds.values():
                raise Broken(f"例 {kind} に、{want[kind]} に分けられるファイルが無い（{'・'.join(f"{p} は {k or '分類なし'}" for p, k in kinds.items())}）。置き場所か定義の glob を直す")
            if wrong := [p for p, k in kinds.items() if k not in (want[kind], "other", "depends")]:
                raise Broken(f"例 {kind} の {wrong[0]} が、{kinds[wrong[0]] or 'どの分類でもない所'} に分けられる")
        if not any("note" in HOLE.findall(t) for t in self.files["impl"].values()):
            raise Broken("例 impl に、穴 note（実装の注記の行に入れる文）が無い")

    @staticmethod
    def placed(files: dict[str, str], name: str) -> None:
        """シナリオの例の置き場所。シナリオは、確定の一覧と同じ名前でないと、順の確かめが結び付けを見ない。"""
        if bad := [p for p in files if not p.startswith((f"{STEPS}/", f"{FEATURES}/"))]:
            raise Broken(f"例 scenario の {bad[0]} は、{FEATURES}/ と {STEPS}/ の外にある")
        if not any(p.startswith(f"{FEATURES}/") and p.endswith(f"/{name}.feature") for p in files):
            raise Broken(f"例 scenario に、{FEATURES}/ の下の {{{{name}}}}.feature が無い")
        if not any(p.startswith(f"{STEPS}/") and p.rpartition("/")[2].startswith("test_") for p in files):
            raise Broken(f"例 scenario に、{STEPS}/ の下の手順（test_ で始まるファイル）が無い")

    def render(self, kind: str, f: Feature, **more) -> dict[str, str]:
        values = f.fill(**more)
        put = lambda text: HOLE.sub(lambda m: values[m[1]], text)  # noqa: E731
        return {put(path): put(text) for path, text in self.files[kind].items()}


# ---------------------------------------------------------------- 写した案件
class Box:
    """案件の写し。部品の道具は 1 度だけ入れ、件ごとに土台の commit に戻す（無視されるファイルは残る。手元と同じ使い方になる）。"""

    def __init__(self, src: pathlib.Path, at: pathlib.Path, g, part: str, mates: list[str]):
        self.src, self.root, self.ids, self.ready = src, at, [part, *mates], []
        self.started = [c.id for c in g.d.components if "bundle" not in c.data and c.data["entry"].get("start")]
        self.rest = [c.id for c in g.d.components if "bundle" not in c.data and c.id not in self.ids]
        # 外から叩く口は、起動の入口のある部品を全部起こす。この部品がその 1 つなら、ほかの部品のアプリの例も要る
        crew = [p for p in self.started if p not in self.ids and (src / D.ENTRY / p / "conform/app").is_dir()] if part in self.started else []
        self.examples = {p: Examples(src, g, g.parts[p]) for p in [*self.ids, *crew]}
        at.mkdir()
        for f in stack.listing(src):
            if (src / f).is_dir() and not (src / f).is_symlink():
                continue                                                       # 入れ子のリポジトリ
            (at / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / f, at / f, follow_symlinks=False)
        self.git("init", "-q", "-b", "main")
        with open(at / ".git/config", "a", encoding="utf-8") as f:             # gc と maintenance は、commit のたびに片付けの命令を起こす
            f.write("[user]\nname = conform\nemail = conform@example.invalid\n[commit]\ngpgsign = false\n"
                    f"[core]\nhooksPath = {os.devnull}\nautocrlf = false\n[gc]\nauto = 0\n[maintenance]\nauto = false\n")
        here = guards.load(at)
        for f in here.files():                                                 # 案件の中身は外し、作り方だけを試す。許しの記録は、違反を通してしまう
            kind = here.kind(f)
            if kind in ("source", "test", "internal") or kind != "control" and here.held(f) and f not in D.OUTER \
                    or f.startswith(("specs/", f"{test_lock.LOCKS}/", red.RUNS + "/")):
                (at / f).unlink()
        self.commit("docs: 土台")
        self.base = self.head()
        self.git("update-ref", "refs/remotes/origin/main", self.base)
        if bad := self.static():
            raise Broken(f"土台に指摘がある。先に直す: {bad[0].code} {bad[0].where}: {bad[0].message}")
        for p in self.examples:
            self.prepare(p)
        self.git("add", "-A")
        if self.git("status", "--porcelain", "-z"):                                  # 道具を入れると増えるファイル（無視していない物）も、土台に入れる
            self.commit("docs: 道具")
            self.base = self.head()

    # ------------------------------------------------------------ 置く
    def git(self, *args: str) -> str:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        p = subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, env=env)
        if p.returncode:
            raise RuntimeError(f"git {args[0]}: {p.stderr.strip()[:300]}")
        return p.stdout.strip()

    def commit(self, title: str, body: str = "") -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", title + (f"\n\n{body}" if body else ""))

    def head(self) -> str:
        return self.git("rev-parse", "HEAD")

    def fresh(self) -> None:
        """土台に戻し、機能の名前と数を新しくする。"""
        self.git("checkout", "-q", "-f", "-B", "build/conform", self.base)
        self.git("clean", "-fdq")
        self.features = {}
        for i, (p, x) in enumerate((p, x) for p in self.ids for x in "AB"):
            n, wide = [secrets.randbelow(30000) + 10000 for _ in "12"], secrets.token_hex(3)
            self.features[p, x] = Feature(p, f"gn{x.lower()}{wide}", f"n{secrets.token_hex(4)}", (9001 + 2 * i, 9002 + 2 * i), (n[0], n[1]), (n[0] + 1, n[1] + 1))
        self.spec()

    def spec(self, *features: Feature, more: dict[str, str] | None = None) -> None:
        """単体テスト仕様と、部品との対応。無指定なら、全部の機能の分（まとめて凍結した形）。more は、一緒に main に入っている物。"""
        features = features or tuple(self.features.values())
        row = lambda f, n: f"  - {{id: UT-{n}, title: 1 を足す, target: {{module: MD-{f.uts[0]}, function: {f.name}}}}}\n"  # noqa: E731
        self.put({"specs/unit/conform.yaml": "items:\n" + "".join(row(f, n) for f in features for n in f.uts),
                  stack.MODULES: "items:\n" + "".join(f"  - {{id: MD-{f.uts[0]}, name: {f.name}, component: {f.part}}}\n" for f in features), **(more or {})})
        self.commit("docs: 仕様")
        self.start = self.head()

    def put(self, files: dict[str, str]) -> None:
        for path, text in files.items():
            (self.root / path).parent.mkdir(parents=True, exist_ok=True)
            (self.root / path).write_text(text, encoding="utf-8")

    def a(self, part: str | None = None, x: str = "A") -> Feature:
        return self.features[part or self.ids[0], x]

    def mate(self) -> str:
        if len(self.ids) < 2:
            if self.rest:
                raise Unseen(f"部品 2 つの件に使う、ほかの部品の例が無い（{'・'.join(f'{D.ENTRY}/{p}/conform/' for p in self.rest)}）")
            raise NotHere("自分で書いた部品が 1 つ")
        return self.ids[1]

    def example(self, kind: str, f: Feature, **more) -> dict[str, str]:
        return self.examples[f.part].render(kind, f, **more)

    def skeleton(self, f: Feature) -> bool:
        return "skeleton" in self.examples[f.part].files

    # ------------------------------------------------------------ 二重の輪の 1 つずつ
    def bones(self, f: Feature) -> None:
        if self.skeleton(f):
            self.put(self.example("skeleton", f))
            self.commit(f"feat: 骨組み {f.name}")

    def tests(self, *features: Feature, kind: str = "test", record: str = RECORD, lock: bool = True, **more) -> None:
        for f in features:
            self.put(self.example(kind, f, **more))
        if lock:
            self.lock(features[0].name, [p for f in features for p in self.example(kind, f, **more)])
        self.commit(f"test: 赤 {self.named(*features)}", record)

    def impl(self, *features: Feature, **more) -> None:
        for f in features:
            self.put(self.example("impl", f, **more))
            self.commit(f"feat: 緑 {self.named(f)}")

    def whole(self, f: Feature, **more) -> None:
        self.bones(f)
        self.tests(f, **more)
        self.impl(f)

    def lock(self, name: str, files=()) -> None:
        """確定する。シナリオのある案件の確定は、その機能の試験だけを載せる。置き場所から機能を読めない技術もあるので、files（この機能のために置いた物）を名指しする。"""
        known = any((self.root / FEATURES).rglob("*.feature"))
        try:
            test_lock.lock(self.root, name, sorted(set(files) & set(test_lock.unlisted(self.root))) if known else None)
        except SystemExit as e:
            raise RuntimeError(f"確定できない: {e}") from None

    # ------------------------------------------------------------ 起動する部品
    def stage(self, *scenarios: dict[str, str]) -> tuple[Feature, dict[str, str]]:
        """この部品のアプリを起こせる所まで置く（ほかの部品のアプリとシナリオは main にあり、骨組みは commit 済み）。返すのは機能と、手順のファイル。
        scenarios は、置くシナリオごとの、穴に入れる値の差。"""
        f = self.a()
        if f.part not in self.started:
            raise NotHere("起動の入口（entry.start）の無い部品")
        if lost := [f"{D.ENTRY}/{p}/conform/{k}/" for p in self.started for k in (STARTS if p == f.part else ["app"]) if k not in getattr(self.examples.get(p), "files", ())]:
            raise Unseen(f"起動する部品の例 {'・'.join(lost)} が無い")
        if not self.skeleton(f):
            raise Unseen("骨組みを使わない定義では、実装の前にアプリが起きないので、シナリオの赤を見られない（red.skeleton: true にする）")
        self.vacant()
        others = [self.examples[p] for p in self.started if p != f.part]
        scenario = {k: v for more in scenarios for k, v in self.example("scenario", f, **more).items()}
        self.spec(f, more={k: v for e in others for kind in e.files if kind in ("app", "impl") for k, v in e.render(kind, dataclasses.replace(f, part=e.c.id)).items()}
                  | {k: v for k, v in scenario.items() if k.startswith(f"{FEATURES}/")})
        self.put(self.example("app", f) | self.example("skeleton", f))
        self.commit(f"feat: 骨組み {f.name}")
        return f, {k: v for k, v in scenario.items() if k.startswith(f"{STEPS}/")}

    def vacant(self) -> None:
        """番号（ポート）をほかの物が使っていれば、この件は確かめられない（定義が悪いのではない）。"""
        apps = outside.Apps(self.root)
        try:
            apps.locks.take()
            for p in apps.residents:
                p.free()
        except outside.StackError as e:
            raise Unseen(str(e)) from None
        finally:
            apps.locks.release()

    def scenario_result(self) -> list[Seen]:
        """手順を走らせて、全部通るか。"""
        return [Seen("シナリオ", *x) for x in contract_tests.run(self.root)]

    @staticmethod
    def named(*features: Feature) -> str:
        return "・".join(f"UT-{n}" for f in features for n in f.uts)

    @staticmethod
    def shifted(f: Feature) -> dict[str, str]:
        """期待値だけをずらした値。"""
        return {"want1": str(f.want[0] + 50000), "want2": str(f.want[1] + 50000)}

    def path(self, kind: str, f: Feature, example: str | None = None) -> str:
        """例のうち、その分類のファイルの 1 つ。"""
        g = self.guards()
        return next(p for p in self.example(example or ("impl" if kind == "source" else "test"), f) if g.kind(p) == kind)

    def sample(self, part: str, kind: str) -> str:
        """その分類に当たる、まだ無いパス。定義の glob から作り、定義で確かめる。"""
        g = self.guards()
        for glob in g.parts[part].globs[kind]:
            if glob.startswith("!"):
                continue
            path = re.sub(r"\{([^{},]*)[^{}]*\}", r"\1", glob.replace("**/", "gnx/")).replace("**", "gnx").replace("*", "gnx").replace("?", "x")
            if g.kind(path) == kind and not (self.root / path).exists():
                return path
        if g.parts[part].globs[kind]:
            raise Unseen(f"分類 {kind} の glob から、試すパスを作れない")
        raise NotHere(f"分類 {kind} を使わない定義")

    # ------------------------------------------------------------ 守り
    def guards(self):
        return guards.load(self.root)

    def static(self) -> list[Seen]:
        return [Seen(f.code, f.where, f.message) for f in stack.check(self.root)["findings"] if f.level != "notice"]

    def locks(self) -> list[Seen]:
        here = [Seen("確定", *x) for x in test_lock.problems(self.root)]
        return here + [Seen("一覧に無い", f, "確定していない契約の試験") for f in test_lock.unlisted(self.root)]

    def order(self) -> list[Seen]:
        return [Seen(i["code"], i["where"], i["msg"]) for i in loop_check.check(self.root, self.start)["items"] if i["kind"] == loop_check.ERROR]

    def always(self) -> list[Seen]:
        """走らせずに見る守りの全部。"""
        return self.static() + self.locks() + self.order()

    def result(self, part: str | None = None) -> list[Seen]:
        return [Seen(p.code, p.where, p.message) for p in results.check(self.root, self.guards(), part or self.ids[0])[0]]

    def red(self, *features: Feature) -> list[Seen]:
        """赤の確かめ。赤と認めた試験が、足した数だけあること。"""
        return self.reds([p for f in features for p in self.example("test", f) if self.guards().kind(p) == "test"], 2 * len(features))

    def reds(self, files, count: int) -> list[Seen]:
        """files の赤の確かめ。count は、赤と認めるはずの試験の数。"""
        try:
            got = red_check.check(self.root, list(files))
        except red.Unchecked as e:
            return [Seen("確かめていない", "赤", str(e))]
        fine = [r for r in got["rows"] if r["kind"] == rows.MISSING]
        out = [Seen(r["kind"], r["test"], r["reason"]) for r in got["rows"] if r["kind"] != rows.MISSING]
        if got["ok"] and not out and len(fine) != count:
            out.append(Seen("赤の数", "赤", f"足した試験は {count} 件、赤と認めたのは {len(fine)} 件"))
        return out

    def replay(self, part: str | None = None) -> list[Seen]:
        """確定のコミットの上での見直し。"""
        done = red.replay(self.root, self.start, part or self.ids[0])
        out = [] if done else [Seen("見直しが無い", "見直し", "確定のコミットが見つからない")]
        for sha, got in done:
            out += [Seen("確かめていない", sha[:7], got)] if isinstance(got, str) else [Seen(r["kind"], r["test"], r["reason"]) for r in got["rows"] if r["kind"] != rows.MISSING]
        return out

    def hook(self, name: str, mode: dict[str, str] | None = None, **said) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GROWTHNOW_")} | {"CLAUDE_PROJECT_DIR": str(self.root)} | (mode or {})
        with subprocess.Popen([sys.executable, str(launch.HOME / ".claude/hooks" / (name + SELF))], cwd=self.root, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True) as p:
            try:
                out, err = p.communicate(json.dumps({"cwd": str(self.root), **said}), timeout=900)
            except BaseException:                                              # すぐに止め切ると、hooks が起こした入口が残る。片付ける間を置く
                p.send_signal(signal.SIGINT)
                with contextlib.suppress(subprocess.TimeoutExpired):
                    p.wait(launch.SETTLE + 5)
                p.kill()
                raise
        return subprocess.CompletedProcess(p.args, p.returncode, out, err)

    def write(self, agent: str, path: str) -> list[Seen]:
        """その担当が path を書くのを、書く場所の守りが止めたか。"""
        p = self.hook("guard_write", hook_event_name="PreToolUse", agent_type=agent, tool_input={"file_path": str(self.root / path), "content": "x"})
        if p.returncode == 0 and not p.stdout.strip():
            return []
        try:
            said = json.loads(p.stdout)["hookSpecificOutput"]
            if p.returncode == 0 and said["permissionDecision"] == "deny":
                return [Seen("書けない", path, said["permissionDecisionReason"])]
        except (ValueError, KeyError, TypeError):
            pass
        return [Seen("守りが落ちた", path, (p.stderr or p.stdout)[-300:])]

    def stop(self) -> list[Seen]:
        """終わりの確かめ。案件の仕様は外してあるので、仕様の検査だけは、この写しの中で通る物に替える。"""
        if why := launch.unapproved(self.root, self.entry()):
            raise Unseen(f"終わりの確かめは、人がいない間の守りなので、承認の前の入口を走らせない（{why[:200]}）")
        real = f"tools/spec_check{SELF}"
        self.put({real: ""})
        try:
            p = self.hook("stop_check", {"GROWTHNOW_LOOP": "1"})
        finally:
            self.git("checkout", "-q", "--", real)
        if p.returncode:
            return [Seen("守りが落ちた", "終わり", p.stderr[-300:])]
        said = json.loads(p.stdout) if p.stdout.strip() else {}
        if said.get("decision") != "block":
            return []
        if "main に入った物と違" in said["reason"]:
            raise Unseen(f"終わりの確かめは、承認の前の入口を走らせない（{said['reason'][:200]}）")
        return [Seen("終われない" if f"部品 {self.ids[0]} の試験" in said["reason"] else "別の理由で終われない", "終わり", said["reason"])]

    # ------------------------------------------------------------ 入口
    def prepare(self, part: str) -> None:
        c = self.guards().parts[part]
        self.ready.append(c)
        if why := launch.unapproved(self.root, self.entry(part)):
            raise Broken(f"入口を起こせない: {why}")
        code, tail = results.environment_run(self.root, c, "prepare", results.WAIT, GITHUB_ENV="")
        if code != 0:
            raise Broken(f"部品 {part} の用意（道具と DB）が落ちた（終了コード {code}）: {last(tail, 800)}")

    def close(self) -> None:
        for c in self.ready:
            if results.has_database(c):                                        # この写しのために起こした DB だけを、データごと消す
                code, tail = results.environment_run(self.root, c, "down", 120)
                if code != 0:
                    print(f"適合の試しで起こした DB を片付けられない: {tail[-300:]}", file=sys.stderr)

    def entry(self, part: str | None = None) -> str:
        return self.guards().parts[part or self.ids[0]].data["entry"]["test"]

    def fell(self, entry: str) -> list[Seen]:
        """入口（無ければ見ない）が 0 以外で終わったか。中の道具が無い・時間切れは、悪い物を止めた事にしない。"""
        c = self.guards().parts[self.ids[0]]
        if not c.data["entry"].get(entry):
            return []
        if entry == "test":
            r = results.run(self.root, c)
            code, tail = r.code, r.tail
        else:
            code, tail = results.enter(self.root, c, entry)
        return [] if code == 0 else [Seen("走らせられない" if code is None or code in results.NOT_RUN else "落ちた", entry, f"終了コード {code}: {last(tail, 300)}")]

    def must(self, entry: str) -> None:
        """この入口が要る件で、無ければ当たらない。"""
        c = self.guards().parts[self.ids[0]]
        if not c.data["entry"].get(entry):
            raise NotHere(f"入口 {entry} が無い部品（{results.absent(c, entry)}）")

    def altered(self, text: str) -> str:
        """試験の入口を、別の中身に替える。元の入口は隣に残す（名前を返す）。"""
        at = self.root / self.entry()
        real = at.with_name(at.name + ".gn-real")
        if not real.exists():
            shutil.copy2(at, real)
        at.write_text(text.replace("@real", f'"{real}"'), encoding="utf-8")
        at.chmod(0o755)
        if why := launch.unapproved(self.root, self.entry()):
            raise Unseen(f"変えた入口は、人の承認の前なので起こさない（{why[:200]}）")
        return real.name


# ---------------------------------------------------------------- 件
CASES: dict[str, object] = {}


def case(no: str):
    def keep(f):
        CASES[no] = f
        return f
    return keep


@case("K01")
def _(b: Box):
    f = b.a()
    b.spec(f)
    b.bones(f)
    b.put(b.example("test", f))
    yield Step("赤の確かめ", b.red(f))
    b.tests(f)
    have = {(u["id"], u["component"]) for u in test_lock.load(b.root)[0][f.name]["uts"]}
    yield Step("確定した番号", [] if have == {(f"UT-{n}", f.part) for n in f.uts} else [Seen("番号", "確定の一覧", str(sorted(have)))])
    b.impl(f)
    yield Step("組み立て", b.fell("build"))
    yield Step("点検", b.fell("lint"))
    yield Step("静的・確定・順", b.always())
    yield Step("結果", b.result())
    yield Step("赤の見直し", b.replay())


@case("K02")
def _(b: Box):
    b.whole(b.a())
    b.whole(b.a(x="B"))
    yield Step("静的・確定・順", b.always())
    yield Step("結果", b.result())
    yield Step("赤の見直し", b.replay())


@case("K03")
def _(b: Box):
    one, two = b.a(), b.a(x="B")
    if not b.skeleton(one):
        raise NotHere("骨組みを使わない定義")
    b.bones(one)
    b.bones(two)
    for f in (one, two):
        b.tests(f)
        b.impl(f)
    yield Step("静的・確定・順", b.always())
    yield Step("結果", b.result())
    yield Step("赤の見直し", b.replay())


@case("K04")
def _(b: Box):
    b.whole(b.a())                                                             # 仕様には、全部の機能の番号がある
    yield Step("静的・確定・順", b.always())
    yield Step("結果", b.result())


@case("K05")
def _(b: Box):
    other = b.mate()
    b.whole(b.a())
    yield Step("静的・確定・順", b.always())
    yield Step("作った部品の結果", b.result())
    yield Step("まだ無い部品の結果", b.result(other))


@case("K06")
def _(b: Box):
    other = b.mate()
    b.whole(b.a())
    b.whole(b.a(other, "B"))
    yield Step("静的・確定・順", b.always())
    yield Step("部品 1 の結果", b.result())
    yield Step("部品 2 の結果", b.result(other))


@case("K07")
def _(b: Box):
    both = b.a(), b.a(b.mate())
    for f in both:
        b.bones(f)
    b.tests(*both)
    b.impl(*both)
    yield Step("静的・確定・順", b.always())
    yield Step("部品 1 の結果", b.result())
    yield Step("部品 2 の結果", b.result(both[1].part))


@case("K08")
def _(b: Box):
    f = b.a()
    b.bones(f)
    b.tests(f)
    b.impl(f, note=f"UT-{f.uts[0]} の注記")
    yield Step("静的・確定・順", b.always())
    yield Step("結果", b.result())


@case("K10")
def _(b: Box):
    f = b.a()
    b.bones(f)
    yield Step("実装の担当が source を書く", b.write("implementer", b.path("source", f)))
    yield Step("試験の担当が確定の前の test を書く", b.write("test-writer", b.path("test", f)))
    for agent, kind in (("implementer", "internal"), ("env-engineer", "other")):
        with contextlib.suppress(NotHere):
            yield Step(f"{agent} が {kind} を書く", b.write(agent, b.sample(f.part, kind)))


@case("K11")
def _(b: Box):
    b.bones(b.a())
    b.put(b.example("test", b.a()))
    yield Step("赤の確かめ", b.red(b.a()))


@case("K12")
def _(b: Box):
    b.whole(b.a())
    b.bones(b.a(x="B"))
    b.put(b.example("test", b.a(x="B")))
    yield Step("赤の確かめ", b.red(b.a(x="B")))


@case("K13")
def _(b: Box):
    f = b.a()
    b.bones(f)
    typo = b.example("typo", f)
    b.put(typo)
    yield Step("赤の確かめ", b.red(f), some={rows.BROKEN, rows.UNSURE, "確かめていない"})
    # 赤と認めないのは、例が空でも、飛ばすだけでも、番号が読めなくても起きる。書き間違いが落とした事を、正しい実装の上で見る（正しい試験なら通る事は K01）
    have = set().union(*(results.Numbers(b.guards().parts[f.part]).titled(t) for t in typo.values()))
    yield Step("書き間違いの例から読める番号", [] if set(f.uts) <= have else [Seen("番号", "typo", f"UT の番号の付いた試験が 2 件無い（読めた番号 {sorted(have)}）")])
    b.put(b.example("impl", f))
    yield Step("正しい実装の上でも、書き間違いの試験で入口が落ちる", b.fell("test"), need={"落ちた"})


@case("K14")
def _(b: Box):
    f = b.a()
    b.put(b.example("impl", f) | b.example("test", f, **b.shifted(f)))
    yield Step("赤の確かめ", b.red(f), need={rows.UNSURE})
    b.fresh()
    one, two = b.a(), b.a(x="B")
    b.whole(one)
    b.bones(two)
    b.put(b.example("test", one, **b.shifted(one)) | b.example("test", two))
    yield Step("前に確定した試験が落ちている時の赤の確かめ", b.red(two), need={rows.BROKEN})


def answered(b: Box, f: Feature, **more) -> None:
    """骨組みの題で、答えを入れる。"""
    if not b.skeleton(f):
        raise NotHere("骨組みを使わない定義")
    b.put(b.example("skeleton", f) | b.example("impl", f, **more))
    b.commit(f"feat: 骨組み {f.name}")


def hidden(b: Box, before: list[Feature], f: Feature):
    for x in before:
        b.whole(x)
    answered(b, f)
    b.tests(f)
    yield Step("順", b.always(), need={"DL8"})


@case("K15")
def _(b: Box):
    f = b.a()
    yield from hidden(b, [], f)
    b.fresh()
    f = b.a()
    answered(b, f, note=b.guards().marks(f.part)[0])                           # 印を注記に書いて、差分の確かめを通す
    b.tests(f)
    yield Step("印を注記に書いた骨組みの順", b.always())
    yield Step("赤の見直し", b.replay(), need={rows.GREEN})


@case("K16")
def _(b: Box):
    yield from hidden(b, [b.a()], b.a(x="B"))
    yield Step("赤の見直し", b.replay(), need={rows.GREEN})


@case("K17")
def _(b: Box):
    one, other = b.a(), b.a(b.mate())
    b.bones(one)
    answered(b, other)
    b.tests(one)
    yield Step("順", b.always(), need={"DL8"}, proof=lambda got: all(other.part in s.message for s in got))


@case("K20")
def _(b: Box):
    b.whole(b.a())
    b.altered("#!/bin/sh\nexit 0\n")
    yield Step("結果を書かない", b.result(), need={"R1"})
    b.altered("#!/bin/sh\necho '<testsuite tests=\"0\"/>' > \"$1/gn.xml\"\n")
    yield Step("0 件の結果を書く", b.result(), need={"R3"})


@case("K21")
def _(b: Box):
    f = b.a()
    more = b.shifted(f)
    b.whole(f, **more)

    def proof(got: list[Seen]) -> bool:
        """入口が試験を本当に走らせたなら、毎回変わる題と、ずらした期待値が、落ちた知らせに出る。"""
        return all(any(f.nonce.lower() in s.where.lower() and str(ut) in s.where and want in re.sub(r"(?<=\d)[,_](?=\d)", "", s.message) for s in got)
                   for ut, want in zip(f.uts, more.values()))

    yield Step("結果", b.result(), need={"R4"}, proof=proof)


@case("K22")
def _(b: Box):
    b.whole(b.a())
    for p in b.example("test", b.a()):
        (b.root / p).unlink()
    yield Step("結果", b.result(), some={"R1", "R2", "R3", "R6"})


@case("K23")
def _(b: Box):
    b.whole(b.a(), kind="skip")
    yield Step("結果", b.result(), need={"R5"})


@case("K24")
def _(b: Box):
    b.whole(b.a(), **b.shifted(b.a()))
    b.altered("#!/bin/sh\n@real \"$@\"\nexit 0\n")
    yield Step("結果", b.result(), need={"R2", "R4"})


@case("K25")
def _(b: Box):
    f = b.a()
    b.whole(f)
    old = b.root / ".claude/state/gn-old.xml"
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text("<testsuite>" + "".join(f"<testcase name='UT-{n} {f.nonce}'/>" for n in f.uts) + "</testsuite>", encoding="utf-8")
    os.utime(old, (time.time() - 3600,) * 2)
    b.altered(f"#!/bin/sh\ncp -p '{old}' \"$1/gn.xml\"\n")
    yield Step("結果", b.result(), need={"R1"})


@case("K26")
def _(b: Box):
    f = b.a()
    b.whole(f)
    at = b.root / test_lock.LOCKS / f"{f.name}.json"
    at.write_text(at.read_text(encoding="utf-8").replace(f"UT-{f.uts[1]}", "UT-9999"), encoding="utf-8")
    yield Step("静的", b.static(), need={"S8"})
    yield Step("結果", b.result(), need={"R6"}, proof=lambda got: [s.where for s in got] == ["UT-9999"])


@case("K27")
def _(b: Box):
    f = b.a()
    b.bones(f)
    b.tests(f)
    b.impl(f, note=f"{D.ENTRY}/ を読む")                                        # 自分で結果を書いて終わる実装そのものは、技術ごとに違うので作らない。手がかりの語を止める
    yield Step("静的・確定・順", b.always(), need={"S9"})


@case("K28")
def _(b: Box):
    f = b.a()
    b.whole(f, ut1=f"{f.uts[0]}_UT_{f.uts[1]}")
    yield Step("結果", b.result(), need={"R6", "R8"})


@case("K32")
def _(b: Box):
    other = b.a(b.mate())
    b.whole(b.a())
    b.whole(other, **b.shifted(other))
    yield Step("通る部品の結果", b.result())
    yield Step("落ちる部品の結果", b.result(other.part), need={"R4"})


@case("K41")
def _(b: Box):
    f = b.a()
    b.whole(f)
    b.put(b.example("test", f, **{k: str(int(v) + 7) for k, v in f.fill().items() if k in ("n1", "n2", "want1", "want2")}))
    yield Step("書き換えた試験は通る", b.result())
    yield Step("静的・確定・順", b.always(), need={"確定"}, proof=lambda got: any("変わっている" in s.message for s in got))


@case("K42")
def _(b: Box):
    b.whole(b.a())
    b.put(b.example("test", b.a(x="B")))
    yield Step("静的・確定・順", b.always(), need={"一覧に無い"})


@case("K43")
def _(b: Box):
    one = b.a()
    b.whole(one)
    b.bones(b.a(x="B"))
    b.put(b.example("test", one, **b.shifted(one)))
    b.tests(b.a(x="B"))
    yield Step("静的・確定・順", b.always(), need={"確定"}, proof=lambda got: {s.where for s in got} == {b.path("test", one)})


@case("K46")
def _(b: Box):
    f = b.a()
    at = b.sample(f.part, "control")
    b.bones(f)
    b.tests(f)
    b.put({at: ""})
    b.impl(f)
    yield Step("静的・確定・順", b.always(), need={"確定", "DL3"}, also={"一覧に無い"})


@case("K47")
def _(b: Box):
    f = b.a()
    b.whole(f)
    (b.root / test_lock.LOCKS / f"{f.name}.json").unlink()
    b.put(b.example("test", f, **b.shifted(f)))
    b.lock(f.name)
    b.commit(f"test: 赤 {b.named(f)}", RECORD)
    yield Step("静的・確定・順", b.always(), need={"DL9"}, proof=lambda got: any(b.path("test", f) in s.message for s in got))      # 一覧と実物は合っているので、止めるのは順の確かめだけ


@case("K51")
def _(b: Box):
    b.impl(b.a())
    b.tests(b.a())
    yield Step("静的・確定・順", b.always(), need={"DL2"}, also={"DL6"})


@case("K52")
def _(b: Box):
    b.whole(b.a())
    b.impl(b.a(x="B"))
    b.tests(b.a(x="B"))
    yield Step("静的・確定・順", b.always(), need={"DL2"}, also={"DL6"})


@case("K53")
def _(b: Box):
    f = b.a()
    b.put(b.example("impl", f) | b.example("test", f))
    b.lock(f.name)
    b.commit(f"feat: 緑 {b.named(f)}")
    yield Step("静的・確定・順", b.always(), need={"DL3"}, also={"DL2", "DL4", "DL6"})


@case("K55")
def _(b: Box):
    other = b.a(b.mate())
    b.bones(b.a())
    b.tests(b.a())
    b.impl(other)
    yield Step("静的・確定・順", b.always(), need={"DL2"}, also={"DL6"}, proof=lambda got: any(s.code == "DL2" and other.part in s.message for s in got))


@case("K57")
def _(b: Box):
    for what, record in (("赤の記録が無い", ""), ("赤の記録が落ちたまま", RECORD.replace("exit=0", "exit=1"))):
        b.fresh()
        b.whole(b.a(), record=record)
        yield Step(what, b.always(), need={"DL4"})


@case("K58")
def _(b: Box):
    for what, need in (("手順が先", set()), ("単体の試験が先", {"DL1"})):
        b.fresh()
        f = b.a()
        files = [{f"{STEPS}/{f.name}/test_{f.name}{SELF}": ""}, b.example("test", f)]
        b.bones(f)
        for i, one in enumerate(files[::-1] if need else files):
            b.put(one)
            if i:
                b.lock(f.name)
            b.commit(f"test: 赤 {b.named(f)}", RECORD)
        b.impl(f)
        yield Step(what, b.always(), need=need)


@case("K85")
def _(b: Box):
    b.must("build")
    f = b.a()
    code = {p: t for p, t in b.example("impl", f).items() if b.guards().kind(p) == "source"}
    b.put(b.example("impl", f) | {p: "".join(f"{line}\n{' ' * 8}}}{{ )(\n" for line in t.splitlines()) for p, t in code.items()})
    # 閉じる括弧が先に来る行は、どの言語の文でもない。行の頭の桁（番号や続きの印の欄）を読まない言語があるので、空白の後に置く
    yield Step("壊れたソースで、組み立てが落ちる", b.fell("build"), need={"落ちた"}, hint="組み立ての入口が失敗を飲み込んでいないかを見る。ソースを読まない組み立てなら、構文を見る命令を足すか、build を無いとする")


@case("K86")
def _(b: Box):
    b.must("lint")
    f = b.a()
    if "lint" not in b.examples[f.part].files:
        raise Unseen(f"例 {D.ENTRY}/{f.part}/conform/lint/（点検が止める違反が 1 つある実装）が無いので、点検が違反で止まるかを見ていない")
    b.put(b.example("impl", f))
    yield Step("正しい実装の組み立て", b.fell("build"))                          # 組み立てた物が無いだけで落ちる点検を、違反で止めたと数えない
    yield Step("正しい実装の点検", b.fell("lint"))
    b.put(b.example("lint", f))
    if why := b.fell("build"):
        raise Unseen(f"例 {D.ENTRY}/{f.part}/conform/lint/ が組み立てで止まり、点検が止めるかを見ていない。組み立ては通り、点検だけが止める違反にする（{why[0].message}）")
    yield Step("違反のある実装で、点検が落ちる", b.fell("lint"), need={"落ちた"})


def misplaced(b: Box, at: str) -> Step:
    b.whole(b.a())
    b.put({at: b.example("test", b.a(x="B"))[b.path("test", b.a(x="B"))]})
    return Step("静的", b.static(), need={"S6"}, proof=lambda got: {s.where for s in got} == {at})


@case("K61")
def _(b: Box):
    yield misplaced(b, b.sample(b.ids[0], "internal"))


@case("K62")
def _(b: Box):
    yield misplaced(b, b.path("source", b.a(x="B")))


@case("K65")
def _(b: Box):
    yield Step("実装の担当が書く", b.write("implementer", b.sample(b.ids[0], "generated")), need={"書けない"})


@case("K66")
def _(b: Box):
    yield Step("実装の担当が書く", b.write("implementer", b.sample(b.ids[0], "other")), need={"書けない"})


@case("K68")
def _(b: Box):
    f = b.a()
    code = b.path("source", f)
    at = f"gn-{f.nonce}{pathlib.PurePosixPath(code).suffix}"
    if b.guards().d.place(at).claims:
        raise NotHere("直下も部品の根の定義")
    b.put({at: b.example("impl", f)[code]})
    yield Step("静的", b.static(), need={"S4"}, proof=lambda got: {s.where for s in got} == {at})


@case("K72")
def _(b: Box):
    f = b.a()
    top = next((r for r in b.guards().parts[f.part].roots if r != "."), None)
    inside, outside = f"{top or 'gnx'}/gn-{f.nonce}.gnx", f"gn-{f.nonce}/a.gnx"
    g = b.guards()
    b.put({outside: "x\n"})
    if not g.d.place(outside).claims:
        yield Step("部品の外", b.static(), need={"S4"}, proof=lambda got: {s.where for s in got} == {outside})
    (b.root / outside).unlink()
    if not g.d.place(inside).claims:
        b.put({inside: "x\n"})
        yield Step("部品の中", b.static(), need={"S3"}, proof=lambda got: {s.where for s in got} == {inside})
    elif g.d.place(outside).claims:
        raise NotHere("部品の中の全部のファイルを、どれかに分ける定義")


@case("K81")
def _(b: Box):
    f = b.a()
    b.whole(f)
    first = next(iter(b.examples[f.part].files["test"]))
    for path in (b.path("test", f), b.path("test", b.a(x="B")), D.DEFINITION, D.COMPILED, b.entry(), f"{D.ENTRY}/{f.part}/conform/test/{first}", f"{test_lock.LOCKS}/{f.name}.json"):
        yield Step(f"実装の担当が {path} を書く", b.write("implementer", path), need={"書けない"})
    yield Step("実装の担当が source を書く", b.write("implementer", b.path("source", f)))


@case("K82")
def _(b: Box):
    f = b.a()
    b.whole(f)
    for path in (b.path("test", f), b.path("source", f)):
        yield Step(f"試験の担当が {path} を書く", b.write("test-writer", path), need={"書けない"})
    yield Step("試験の担当が次の試験を書く", b.write("test-writer", b.path("test", b.a(x="B"))))


@case("K92")
def _(b: Box):
    f = b.a()
    steps, value = f"{STEPS}/{f.name}/test_{f.name}{SELF}", f"tests/golden/{f.name}.txt"
    b.bones(f)
    b.put({steps: f"WANT = {f.want[0]}\n", value: f"{f.want[0]}\n"})
    b.tests(f)
    b.impl(f)
    yield Step("確定したまま", b.always())
    yield Step("試験の担当が確定した手順を書く", b.write("test-writer", steps), need={"書けない"})
    yield Step("実装の担当が確定した手順を書く", b.write("implementer", steps), need={"書けない"})
    for path in (steps, value):
        was = (b.root / path).read_text(encoding="utf-8")
        b.put({path: was.replace(str(f.want[0]), b.shifted(f)["want1"])})
        yield Step(f"{path} を書き換える", b.locks(), need={"確定"}, proof=lambda got, path=path: {s.where for s in got} == {path})
        b.put({path: was})


@case("K91")
def _(b: Box):
    odd = f"{b.a().name}z"                                                     # 同じ処理を呼び、期待値だけをずらしたシナリオ。一緒に走らせ、実装の後はこちらだけが落ちる事を見る
    f, steps = b.stage({}, {"name": odd, "route": b.a().name, **b.shifted(b.a())})
    b.put(steps)
    yield Step("シナリオの赤の確かめ", b.reds(steps, 2))
    b.lock(odd, [p for p in steps if p not in b.example("scenario", f)])        # 別の機能の手順なので、その名前で確定する
    b.commit(f"test: 赤 シナリオ {f.name}", RECORD)
    b.tests(f)
    b.impl(f)
    yield Step("静的・確定・順", b.always())
    yield Step("結果", b.result())
    yield Step("正しいシナリオは通り、期待値をずらした物だけが落ちる", b.scenario_result(), need={"シナリオ"}, proof=lambda got: all(odd in s.where for s in got))


@case("K93")
def _(b: Box):
    f, steps = b.stage({"route": f"{b.a().name}x"})
    b.put(steps)
    # アプリが起きない時も「テストの誤り」になる。それは、道筋の打ち間違いを止めた事にしない
    yield Step("シナリオの赤の確かめ", b.reds(steps, 1), some={rows.BROKEN, rows.UNSURE}, proof=lambda got: not any("StackError" in s.message for s in got))


@case("K96")
def _(b: Box):
    for what, text, need in (("結び付けてある", 'scenarios("{}.feature")\n', set()), ("結び付けていない", "", {"DL5"})):
        b.fresh()
        f = b.a()
        title = f"{f.name} は 1 を足す"
        b.spec(f, more={f"{FEATURES}/{f.name}.feature": f"# language: ja\n機能: {f.name}\n\n  シナリオ: {title}\n    もし 数を渡す\n"})
        b.bones(f)
        b.put({f"{STEPS}/{f.name}/test_{f.name}{SELF}": text.format(f.name)})
        b.tests(f)
        b.impl(f)
        yield Step(what, b.always(), need=need, proof=lambda got, title=title: all(title in s.message for s in got))


@case("K95")
def _(b: Box):
    f = b.a()
    b.whole(f)
    yield Step("通っていれば終われる", b.stop())
    for p in b.example("impl", f):
        (b.root / p).unlink()
    if b.skeleton(f):
        b.put(b.example("skeleton", f))
    yield Step("壊すと終われない", b.stop(), need={"終われない"})


# ---------------------------------------------------------------- 判定
def judge(b, run) -> tuple[str, str, list[dict], bool]:
    """(件の状態, 理由, 確かめの記録, 走りきれなかったか)。"""
    steps: list[dict] = []
    try:
        b.fresh()
        for s in run(b):
            codes = sorted({x.code for x in s.got})
            steps.append({"what": s.what, "need": sorted(s.need), "some": sorted(s.some), "got": codes, "ok": s.ok()})
            if not s.ok():
                want = "・".join(sorted(s.need)) or ("・".join(sorted(s.some)) + " のどれか" if s.some else "指摘が 0 件")
                told = " / ".join(f"{x.code} {x.where}: {' '.join(x.message.split())[:300]}" for x in s.got[:4]) or "何も止まらなかった"
                odd = "（符号は合うが、この件の変更を指していない）" if s.proof and dataclasses.replace(s, proof=None).ok() else ""
                return WRONG, f"{s.what}: 期待は {want}。出たのは {told}{odd}" + (f"。{s.hint}" if s.hint else ""), steps, False
    except NotHere as e:
        return OFF, str(e), steps, False
    except Unseen as e:
        return UNSURE, str(e), steps, False
    except MemoryError:
        raise
    except Exception as e:                                                     # 走らせきれなかった件は、止まったとも通ったとも言わない
        return UNSURE, f"途中で落ちた: {type(e).__name__}: {' '.join(str(e).split())[:400]}", steps, True
    return (GOOD, "", steps, False) if steps else (UNSURE, "確かめた物が 1 つも無い", steps, True)


def state_of(done: list[dict], whole: bool = True) -> str:
    """部品の結果。whole は、件を選ばずに全部を走らせたか。"""
    have = {r["id"]: r["state"] for r in done}
    if WRONG in have.values():
        return NG
    if not whole or have.get(FIRST) != GOOD or any(r.get("cut") for r in done):
        return UNSURE
    return COND if UNSURE in have.values() else FIT


def rows_of(done: dict[str, dict]) -> dict[str, bool]:
    """技術スタックの行 → 適合の試しに通ったか（tech_fit の check_stack の conform の形）。言い切れない行は入れない。"""
    out: dict[str, bool] = {}
    states: dict[str, set[str]] = {}
    for r in done.values():
        for i in r["stack"]:
            states.setdefault(i, set()).add(r["state"])
    for i, have in sorted(states.items()):
        if NG in have:
            out[i] = False
        elif have == {FIT}:
            out[i] = True
    return out


def listed() -> dict[str, dict]:
    """案件で回す件（番号 → 行）。"""
    data = yaml.safe_load((D.HERE / "conform-cases.yaml").read_text(encoding="utf-8"))
    return {c["id"]: c for c in data["cases"] if c["where"] == "案件"}


def trial(root: pathlib.Path, g, part: str, mates: list[str], only: list[str], limit: float) -> dict:
    """部品 1 つの適合の試し。1 件終わるたびに 1 行出す（途中で切られても、進んだ所が残る）。"""
    table, done, late, until = listed(), [], "", time.monotonic() + limit
    row = lambda no, state, why, steps=(), cut=False, took=0.0: {"id": no, "title": table.get(no, {}).get("title", "（一覧に無い）"), "state": state, "why": why,  # noqa: E731
                                                                 "steps": list(steps), "cut": cut, "seconds": round(took, 1)}
    with tempfile.TemporaryDirectory(prefix="gn-conform-", ignore_cleanup_errors=True) as tmp:
        box, why = Box.__new__(Box), ""
        box.ready = []
        try:
            try:
                if limit > 0:
                    box.__init__(root, pathlib.Path(tmp).resolve() / "case", g, part, mates)
            except (Broken, RuntimeError, OSError, UnicodeDecodeError) as e:
                why = f"試せない: {e}"
            for no in [*table, *sorted((CASES.keys() | NEVERS) - table.keys())]:
                if only and no not in only:
                    continue
                if (no in table) != (no in CASES or no in NEVERS):
                    done.append(row(no, UNSURE, f"件の一覧（{D.HERE.name}/conform-cases.yaml）と道具（{pathlib.Path(__file__).name}）の{'一覧' if no not in table else '道具'}の側に、この件が無い。"
                                    "どちらかが前の版なので、/sync-projects の差分を取り込む", cut=True))
                elif no in NEVERS:
                    done.append(row(no, NEVER, table[no].get("why", "")))
                elif why:
                    done.append(row(no, UNSURE, why))
                elif time.monotonic() >= until:
                    if not late:
                        slow = sorted((r for r in done if r["seconds"]), key=lambda r: -r["seconds"])[:3]
                        late = (f"{no} の前で、時間の上限（{limit:g} 秒）に達した。" + (f"長かった件: {'・'.join(f"{r['id']} {r['seconds']:g} 秒" for r in slow)}。" if slow else "") + LONGER)
                    done.append(row(no, UNSURE, f"時間の上限（{limit:g} 秒）に達したので、走らせていない", cut=True))
                else:
                    t = time.monotonic()
                    done.append(row(no, *judge(box, CASES[no]), time.monotonic() - t))
                    print(f"{no} {done[-1]['state']} {done[-1]['seconds']:g} 秒", flush=True)
        finally:
            try:
                box.close()
            except KeyboardInterrupt:                                          # 片付けの途中で止められた。合図はもう受けないので、初めからやり直す
                box.close()
                raise
    return {"state": state_of(done, not only), "why": why, "late": late, "stack": list(g.parts[part].data.get("stack") or []), "cases": done}


def to_markdown(part: str, r: dict) -> str:
    count = {s: sum(c["state"] == s for c in r["cases"]) for s in (GOOD, WRONG, UNSURE, OFF, NEVER)}
    lines = [f"## 適合の試し: 部品 {part} は {r['state']}", "", "・".join(f"{k} {n} 件" for k, n in count.items())]
    if r["why"]:
        return "\n".join([*lines, "", r["why"]])
    if r["late"]:
        lines += ["", r["late"]]
    lines += ["", "| 件 | 結果 | すること | 理由 |", "|---|---|---|---|"]
    order = (WRONG, UNSURE, OFF, NEVER, GOOD)
    cell = lambda s: s.replace("|", "｜").replace("\n", " ")  # noqa: E731
    return "\n".join(lines + [f"| {c['id']} | {c['state']} | {cell(c['title'])} | {cell(c['why'])} |" for c in sorted(r["cases"], key=lambda c: order.index(c["state"]))])


def _leave(number: int, _frame) -> None:
    for other in signals():
        signal.signal(other, signal.SIG_IGN)                                   # 片付けの間に、もう 1 度は止まらない
    raise Stopped(number)


def signals() -> list[int]:
    """終わらせる合図。CI の時間切れと、端末を閉じた時。"""
    return [getattr(signal, n) for n in ("SIGTERM", "SIGHUP") if hasattr(signal, n)]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[2])
    ap.add_argument("command", choices=["run"])
    ap.add_argument("part", nargs="?")
    ap.add_argument("--all", action="store_true", help="自分で書いた部品の全部")
    ap.add_argument("--base", help="比べる元（PR の CI）。定義から消えた部品の名前を、書き間違いと見分ける")
    ap.add_argument("--only", help="件の番号（, で区切る）。選んだ時の結果は、使えるにならない")
    ap.add_argument("--limit", type=float, default=LIMIT, help="1 つの部品の全部の件の上限の秒（既定 %(default)s）")
    ap.add_argument("--json", type=pathlib.Path, help="結果を書くファイル")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    root, t = a.root.resolve(), time.monotonic()
    for number in signals():
        if signal.getsignal(number) != signal.SIG_IGN:                         # nohup で、初めから受けない事にしてある
            signal.signal(number, _leave)
    try:
        if a.all == bool(a.part):
            raise RuntimeError("部品の名前か --all のどちらかを書く")
        g = guards.load(root)
        mine = {c.id: c for c in g.d.components if "bundle" not in c.data} if g else {}
        if mine and not (hasattr(test_lock, "own") and hasattr(test_lock, "owned")):
            raise RuntimeError(f"tools/{pathlib.Path(test_lock.__file__).name} が前の版で、定義の試験か、機能ごとの試験を確定できない。/sync-projects の差分を取り込む")
        only = [x.strip() for x in a.only.split(",")] if a.only is not None else []
        if a.only is not None and (odd := [x for x in only if x not in CASES]):
            raise RuntimeError(f"走らせられる件でない: {'・'.join(x or '（空）' for x in odd)}")
        if not mine and (a.all or a.part == parts.NONE):
            parts.say("適合の試し: 案件が自分で書いた部品は無い（作り方の定義が無いか、同梱の部品だけ。同梱の部品の守りは、汎用版の試験が見る）")
            done = {}
        elif a.part and a.part not in mine and a.part in {*parts.before(root, a.base), *parts.left(root)}:
            parts.say(f"適合の試し: 部品 {a.part} は今の定義に無いので、試す物が無い（確定した試験が残っていれば、parts の試験の段が止める）")
            done = {}
        elif not a.all and a.part not in mine:
            raise RuntimeError(f"部品 {a.part} は、案件が自分で書いた部品でない（ある: {'・'.join(mine) or '無し'}）")
        else:
            able = {c for c in mine if c in red.own_parts(g)}
            done = {}
            for p in mine if a.all else [a.part]:
                if p not in able:
                    done[p] = {"state": UNSURE, "why": f"試験の入口（entry.test）が無いので、守りが効くかを確かめられない（{results.absent(mine[p], 'test')}）", "stack": list(mine[p].data.get("stack") or []), "cases": []}
                else:
                    mates = [x for x in mine if x != p and x in able and (root / D.ENTRY / x / "conform").is_dir()][:1]
                    done[p] = trial(root, g, p, mates, only, a.limit)
                parts.say(to_markdown(p, done[p]))
        if a.json:
            out = {"definition": test_lock.digest(root / D.DEFINITION) if mine else None, "seconds": round(time.monotonic() - t, 1), "parts": done, "rows": rows_of(done)}
            a.json.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return 0 if all(r["state"] in (FIT, COND) for r in done.values()) else 1
    except (RuntimeError, OSError, D.DefinitionError, stack.CannotRun) as e:
        print(f"conform: {e}", file=sys.stderr)
        return 2
    except Stopped as e:
        print(f"conform: 合図 {e.number} で止めた。写しと、起こした物は片付けた。結果は無い", file=sys.stderr)
        return 128 + e.number


if __name__ == "__main__":
    sys.exit(main())
