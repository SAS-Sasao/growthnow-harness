"""guards — 守り（書く場所の hooks・確定の一覧・順の確かめ・終わりの確かめ）が、案件の作り方の定義から引く答え。

  g = guards.load(root)      # 案件の定義が無ければ None（守りは今の決めで動く。同梱の定義と同じ分け）。使えなければ DefinitionError（守りは止める側に倒す）
  g.may("implementer", "apps/api/a.x")      # その担当が書いてよいか
  g.impl(path) / g.mixed(path) / g.held(path)

hooks が読むので、標準の部品だけで書く。言語の名前はここに書かない（試験が止める）。
"""
from __future__ import annotations

import os
import pathlib
import re
import subprocess

from stacks import definition as D
from stacks.unit_numbers import Numbers

WRITERS = tuple(w for w in dict.fromkeys(D.WRITERS.values()) if w)        # 定義が書く場所を決める担当。ほかの担当は hooks の表のまま
STEPS = "tests/steps/"                                                    # シナリオの手順。どの技術でも汎用版の道具が外から動かす
SETTINGS = (D.DEFINITION, D.COMPILED)
OUTSIDE = re.compile(r"[/~$`]|[A-Za-z]:|(?:.*/)?\.\.(?:/|$)")             # 案件の外か、読み切れないパス
SKIPPED = (".git", ".venv", "node_modules")                          # Git でない場所で数えないフォルダ


class Guards:
    def __init__(self, root: pathlib.Path, d: D.Definition):
        self.root, self.d = pathlib.Path(root), d
        self.parts = {c.id: c for c in d.components}
        self._files: list[str] | None = None

    # ---------------------------------------------------------------- 分け
    def component(self, path: str) -> D.Component | None:
        """path を受け持つ部品。根の下でも、汎用版の直下のファイルや . で始まる直下の物で、分類に当たらない物は数えない。"""
        at = self.d.place(path)
        if at.claims:
            return self.parts.get(at.component or at.claims[0][0])
        loose = path in D.OUTER or "/" not in path and D.hit(D.HARNESS_FILES, path) or path.startswith(".")
        return None if loose else self.d.owner(path)[0]

    def kind(self, path: str) -> str | None:
        return self.d.place(path).kind

    def given(self, path: str) -> bool:
        """同梱の部品の物か（試験の見分け方は、今の決めに従う）。"""
        c = self.component(path)
        return bool(c and "bundle" in c.data)

    def held(self, path: str) -> bool:
        return self.d.held(path)

    def impl(self, path: str) -> bool:
        """実装に数えるか。分類に当たらない物・2 つに当たる物も、部品の中なら実装と見る（止める側）。"""
        kind = self.kind(path)
        return not self.held(path) and (kind == "source" or kind is None and self.component(path) is not None)

    def mixed(self, path: str) -> bool:
        """実装と同じコミットに入れない試験か（契約の試験・走り方・細部の試験）。"""
        return self.held(path) or self.kind(path) == "internal"

    def settings(self, path: str) -> bool:
        """定義・入口・適合の例か。実装と同じコミットで変えない。"""
        return path in SETTINGS or path.startswith(D.ENTRY + "/")

    def red(self, path: str, given) -> bool:
        """足す・変えるときに赤の記録が要る試験か。given は今の決めの見分け方（同梱の部品とシナリオの手順に使う）。"""
        if self.given(path) or path.startswith(STEPS):
            return given(path)
        return self.kind(path) in ("test", "internal")

    def contract(self, path: str, given) -> bool:
        """確定の一覧に載っていなければならない試験か。given は今の決めの見分け方。"""
        if path in D.OUTER:
            return True
        if path.startswith(D.TESTS) and (self.given(path) or self.component(path) is None):
            return given(path)
        return self.kind(path) in ("test", "control")

    def affects(self, path: str, test: str) -> bool:
        """path を新しく置くと、確定した test の走り方が変わるか（同じ部品の物と、直下の物）。"""
        if self.kind(path) != "control":
            return False
        mine, other = self.component(path), self.component(test)
        return "/" not in path or mine is other

    # ---------------------------------------------------------------- 書く場所
    def decided(self, path: str) -> bool:
        """書く担当を定義が決める場所か。同梱の部品の中と、どの部品の物でもない所は、担当の表（policy.json）のまま。"""
        c = self.component(path)
        return not OUTSIDE.match(path) and (self.entry(path) or ("bundle" not in c.data if c else D.hit(self.d.outside, path)))

    def entry(self, path: str) -> bool:
        """案件が自分で書く部品の、入口と適合の例か。"""
        return any(path.startswith(f"{D.ENTRY}/{c.id}/") for c in self.d.components if "bundle" not in c.data)

    def writer(self, path: str, table) -> str | None:
        """書いてよい担当。None は、定義が決める担当のどれも書かない。table(担当, path) は、担当の表に当たるか。同梱の部品の物には使わない（may を見る）。"""
        if OUTSIDE.match(path) or path in SETTINGS:
            return None
        at = self.d.place(path)
        if path.startswith(D.ENTRY + "/"):
            return D.WRITERS["control"] if self.entry(path) else None
        if at.kind == "control":
            return D.WRITERS["control"]
        if self.held(path):
            return D.WRITERS["test"]
        if at.claims:
            return D.WRITERS.get(at.kind)
        if path.startswith(D.HARNESS_TESTS):
            return None
        if path.startswith(D.TESTS) and self.component(path) is None:
            return D.WRITERS["test"]
        return D.WRITERS["other"] if table(D.WRITERS["other"], path) or self.component(path) is None and D.hit(self.d.outside, path) else None

    def may(self, agent: str, path: str, table) -> bool:
        if self.given(path) and not OUTSIDE.match(path):
            return table(agent, path)
        return self.writer(path, table) == agent

    def may_all(self, agent: str, target: str, table, reaches) -> bool:
        """コマンドの書き先（フォルダ・* の形も）に agent が書いてよいか。今あるファイルで当たる物は、全部が書ける物であること。"""
        hits = [f for f in self.files() if reaches(target, f)]
        if not hits:
            return self.may(agent, target, table)
        return all(self.may(agent, f, table) for f in hits) and (all(self.decided(f) for f in hits) or table(agent, target))

    def dependency(self, commands) -> str | None:
        """依存を変える命令（定義の dependency_commands）なら、その頭。間に指定が挟まっても同じに見る。"""
        for words in commands:
            head, rest = words[0].rpartition("/")[2], words[1:]
            for c in self.d.components:
                for line in c.data.get("dependency_commands") or []:
                    first, *want = line.split()
                    left = iter(rest)
                    if first == head and all(w in left for w in want):
                        return line
        return None

    # ---------------------------------------------------------------- 実物
    def files(self) -> list[str]:
        """案件のファイル（Git が無視する物は除く。まだ足していない物は入る）。"""
        if self._files is None:
            p = subprocess.run(["git", "-C", str(self.root), "ls-files", "-z", "-co", "--exclude-standard"], capture_output=True)
            if p.returncode == 0:
                names = {x for x in os.fsdecode(p.stdout).split("\0") if x}
                self._files = sorted(x for x in names if os.path.isfile(f"{self.root}/{x}"))
            else:
                self._files = []
                for at, dirs, names in os.walk(self.root):
                    dirs[:] = [x for x in dirs if x not in SKIPPED]
                    self._files += [(pathlib.Path(at) / n).relative_to(self.root).as_posix() for n in names]
                self._files.sort()
        return self._files

    def units(self, path: str, text: str) -> set[tuple[int, str]]:
        """契約の試験のファイルにある（UT の番号, 部品）。"""
        c = self.component(path)
        return {(n, c.id) for n in Numbers(c).titled(text)} if c and self.kind(path) == "test" else set()

    def tested(self, component: str) -> bool:
        """契約の試験を持てる部品か。"""
        return bool(self.parts[component].globs["test"])

    def skeleton(self, component: str) -> bool:
        """骨組みを試験の確定より前に置いてよい部品か（試験の入口が無ければ、赤を見直せないので認めない）。"""
        data = self.parts[component].data
        return bool((data.get("red") or {}).get("skeleton") and (data.get("entry") or {}).get("test"))

    def marks(self, component: str) -> list[str]:
        """未実装の印。"""
        marker = (self.parts[component].data.get("red") or {}).get("marker") or []
        return marker if isinstance(marker, list) else [marker]

    def locked_parts(self, files) -> set[str]:
        """確定したファイルのうち、契約の試験を持つ部品。"""
        return {c.id for f in files if self.kind(f) == "test" and (c := self.component(f))}

    def suites(self) -> list[tuple[str, str, int]]:
        """（部品, 試験の入口, 待つ秒）。"""
        return [(c.id, c.data["entry"]["test"], c.data.get("timeout") or 600) for c in self.d.components if (c.data.get("entry") or {}).get("test")]


def load(root: pathlib.Path, rules: pathlib.Path | None = None) -> Guards | None:
    """rules は定義を読む根。守りの hook は、人が最後に認めた版の置き場（after_bash.view）を渡す。"""
    return Guards(root, D.load(rules or root)) if D.has_own(rules or root) else None
