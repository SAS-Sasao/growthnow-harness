"""案件に配る手本（env-setup の references/components.md）の、道具を取り寄せる例を、機械の種類を偽って動かす。取り寄せと指紋の照らしは偽物なので、どこでも回せる。

本物の取り寄せと DB は test_stack_env_real.py が見る。そちらは、回した機械の種類 1 つだけを見る。
"""
import os
import pathlib
import subprocess

import pytest
from test_stack_env_real import examples

FILES = {k: v for k, v in examples()["Go と MySQL"].items() if k.startswith("script/gn/")}
# go.dev/dl の値
SUMS = {"linux-amd64": "174b28eaedab04ef98bf14ee72d24122d14f66fcde618c76028b61d9f88fff91", "linux-arm64": "6646f0fca41f88090aef3ebbfc2b93a80b33c329f16f8a140302809eea0ebbdb",
        "darwin-amd64": "830cfc7aa9cac957f03908131bee2a0e0e5d5b22f1596e2b5dcdd8740e1ee597", "darwin-arm64": "fc3e42ad253316ca380b8c79650e5949a2070035240bcba14020400eef19d2b0"}
FAKES = {
    "uname": '#!/bin/sh\ncase "$1" in -s) echo "$OS";; -m) echo "$MACHINE";; *) echo "$OS $MACHINE";; esac\n',
    "curl": r"""#!/bin/sh
while [ $# -gt 1 ]; do if [ "$1" = -o ]; then to=$2; fi; shift; done
echo "$1" >> "$LOG.get"
d=$(mktemp -d); mkdir -p "$d/go/bin"
if [ "$GETS" = 別の機械の物 ]; then printf '\177ELF\001\000x' > "$d/go/bin/go"; else printf '#!/bin/sh\necho go%s\n' "${GETS:-1.27.5}" > "$d/go/bin/go"; fi
chmod 755 "$d/go/bin/go"; tar -C "$d" -czf "$to" go
""",
    "sha256sum": '#!/bin/sh\ncat >> "$LOG.sum"\n',
    "shasum": '#!/bin/sh\ncat >> "$LOG.sum"\n',
}


class Machine:
    def __init__(self, tmp: pathlib.Path):
        self.tmp, self.home = tmp, tmp / "home"
        for rel, text in {**FILES, **{f"bin/{k}": v for k, v in FAKES.items()}, "apps/api/go.mod": "module x\n", "out/x": "", "home/x": ""}.items():
            p = tmp / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
            p.chmod(0o755)

    def setup(self, system: str, machine: str, gets: str = "") -> subprocess.CompletedProcess:
        (self.tmp / "out/versions.txt").unlink(missing_ok=True)
        return subprocess.run([str(self.tmp / "script/gn/api/setup"), str(self.tmp / "out")], cwd=self.tmp, capture_output=True, text=True, timeout=30,
                              env={"PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}", "HOME": str(self.home), "LOG": str(self.tmp / "log"), "OS": system, "MACHINE": machine, "GETS": gets})

    def read(self, name: str) -> list[str]:
        p = self.tmp / name
        return p.read_text(encoding="utf-8").splitlines() if p.exists() else []

    def placed(self) -> list[str]:
        """置いた道具の、置き場所の名前。"""
        return sorted(p.parents[1].name for p in self.home.rglob("bin/go"))


@pytest.fixture
def box(tmp_path):
    return Machine(tmp_path)


@pytest.mark.parametrize("system,machine,want", [("Linux", "x86_64", "linux-amd64"), ("Linux", "aarch64", "linux-arm64"), ("Linux", "arm64", "linux-arm64"),
                                                 ("Darwin", "x86_64", "darwin-amd64"), ("Darwin", "arm64", "darwin-arm64")])
def test_機械の種類に合う物を取り寄せる(system, machine, want, box):
    p = box.setup(system, machine)
    assert p.returncode == 0, p.stderr
    assert box.read("log.get") == [f"https://go.dev/dl/go1.27.5.{want}.tar.gz"] and box.read("log.sum")[0].split()[0] == SUMS[want]
    assert box.read("out/versions.txt") == ["go\t1.27.5"] and [want in x for x in box.placed()] == [True]


@pytest.mark.parametrize("system,machine", [("Linux", "riscv64"), ("FreeBSD", "x86_64"), ("MINGW64_NT-10.0", "x86_64")])
def test_用意の無い機械は_取り寄せる前に止まる(system, machine, box):
    p = box.setup(system, machine)
    assert p.returncode and "この機械" in p.stderr and machine in p.stderr and "env.sh" in p.stderr
    assert box.read("log.get") == [] == box.placed() and box.read("out/versions.txt") == []


def test_別の種類の物を使い回さない(box):
    for machine in ("x86_64", "aarch64", "x86_64"):                          # 1 つのホームを 2 種類の機械で使う
        assert box.setup("Linux", machine).returncode == 0
    assert [u.rpartition("linux-")[2] for u in box.read("log.get")] == ["amd64.tar.gz", "arm64.tar.gz"] and len(box.placed()) == 2


@pytest.mark.parametrize("gets", ["別の機械の物", "1.26.0"])
def test_動かない物と版の違う物は置かない(gets, box):
    p = box.setup("Linux", "aarch64", gets)
    assert p.returncode and "1.27.5" in p.stderr and box.placed() == [] and box.read("out/versions.txt") == []
    assert box.setup("Linux", "aarch64").returncode == 0                       # 次の回は、正しい物を取り直せる


def test_置いてある物が動かなければ_取り直す(box):
    assert box.setup("Linux", "x86_64").returncode == 0
    (go,) = box.home.rglob("bin/go")
    go.write_bytes(b"\x7fELF\x01\x00x")
    p = box.setup("Linux", "x86_64")
    assert p.returncode == 0 and box.read("out/versions.txt") == ["go\t1.27.5"] and len(box.placed()) == 1, p.stderr
    assert len(box.read("log.get")) == 2


# ---------------------------------------------------------------- TypeScript と Node の例
NODE_FILES = {k: v for k, v in examples().get("TypeScript と Node", {}).items() if k.startswith("script/gn/")}
# nodejs.org/dist/v24.16.0/SHASUMS256.txt の値
NODE_SUMS = {"linux-x64": "d804845d34eddc21dc1092b519d643ef40b1f58ec5dec5c22b1f4bd8fabde6c9", "linux-arm64": "524659219d6a207a7400f2bde15d19ba060ffbe0d32a8643319ad67e3bb64c78",
             "darwin-x64": "6b144acbcfdbca75a1366100ff96e6bf6a4fe666b88a4bda7bfbd0299c82cca2", "darwin-arm64": "e28ad5531b2aafe0ea555a51b2412c42fdc0f91a6a53fbd03ac93e3847e91389"}
NODE_FAKES = {
    "curl": r"""#!/bin/sh
while [ $# -gt 1 ]; do if [ "$1" = -o ]; then to=$2; fi; shift; done
echo "$1" >> "$LOG.get"
top=$(basename "$1" .tar.gz); d=$(mktemp -d); mkdir -p "$d/$top/bin"
printf '#!/bin/sh\nif [ "$1" = --version ]; then echo v%s; else echo "$@" >> "$LOG.node"; fi\n' "${GETS:-24.16.0}" > "$d/$top/bin/node"
chmod 755 "$d/$top/bin/node"; tar -C "$d" -czf "$to" "$top"
""",
    "node": '#!/bin/sh\necho v20.0.0\n',                                     # 手元の別の版
    "npm": '#!/bin/sh\necho "$@" >> "$LOG.npm"\n',
}


class NodeMachine(Machine):
    def __init__(self, tmp: pathlib.Path):
        super().__init__(tmp)
        for rel, text in {**NODE_FILES, **{f"bin/{k}": v for k, v in NODE_FAKES.items()}, "apps/api/package.json": "{}\n"}.items():
            p = tmp / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
            p.chmod(0o755)

    def placed(self) -> list[str]:
        return sorted(p.parents[1].name for p in self.home.rglob("bin/node"))

    def enter(self, name: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([str(self.tmp / f"script/gn/api/{name}"), *args], cwd=self.tmp, capture_output=True, text=True, timeout=30,
                              env={"PATH": f"{self.tmp / 'bin'}:{os.environ['PATH']}", "HOME": str(self.home), "LOG": str(self.tmp / "log"), "OS": "Linux", "MACHINE": "x86_64"})


@pytest.fixture
def node(tmp_path):
    assert NODE_FILES, "TypeScript と Node の例が無い"
    return NodeMachine(tmp_path)


@pytest.mark.parametrize("system,machine,want", [("Linux", "x86_64", "linux-x64"), ("Linux", "aarch64", "linux-arm64"), ("Linux", "arm64", "linux-arm64"),
                                                 ("Darwin", "x86_64", "darwin-x64"), ("Darwin", "arm64", "darwin-arm64")])
def test_Node_も_機械の種類に合う物を取り寄せる(system, machine, want, node):
    p = node.setup(system, machine)
    assert p.returncode == 0, p.stderr
    assert node.read("log.get") == [f"https://nodejs.org/dist/v24.16.0/node-v24.16.0-{want}.tar.gz"] and node.read("log.sum")[0].split()[0] == NODE_SUMS[want]
    assert node.read("out/versions.txt") == ["node\t24.16.0"] and [want in x for x in node.placed()] == [True]
    assert node.read("log.npm") == ["ci --no-audit --no-fund"]
    assert node.setup(system, machine).returncode == 0 and len(node.read("log.get")) == 1      # 2 度目は取らない


def test_Node_も_用意の無い機械と版の違う物で止まる(node):
    p = node.setup("Linux", "riscv64")
    assert p.returncode and "この機械" in p.stderr and node.read("log.get") == []
    p = node.setup("Linux", "x86_64", "24.1.0")
    assert p.returncode and "24.16.0" in p.stderr and node.placed() == [] and node.read("out/versions.txt") == []


def test_試験のファイルが無い間は_Node_に試験を探させない(node):
    """0 個のまま node --test を打つと、Node がリポジトリの全部から試験を探す。"""
    assert node.setup("Linux", "x86_64").returncode == 0
    p = node.enter("test", str(node.tmp / "out"))
    assert p.returncode == 0 and "まだ無い" in p.stdout and node.read("log.node") == []
    at = node.tmp / "apps/api/test/fee.test.ts"
    at.parent.mkdir(parents=True)
    at.write_text("", encoding="utf-8")
    assert node.enter("test", str(node.tmp / "out"), "UT-001", "UT-003").returncode == 0
    (said,) = node.read("log.node")
    assert "--test-name-pattern=UT-001|UT-003" in said and said.endswith(" apps/api/test/fee.test.ts") and f"{node.tmp}/out/unit.xml" in said
