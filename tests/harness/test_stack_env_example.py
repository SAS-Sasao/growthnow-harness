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

    def setup(self, system: str, machine: str, gets: str = "", **fakes: str) -> subprocess.CompletedProcess:
        for name, text in fakes.items():
            (self.tmp / "bin" / name).write_text(text, encoding="utf-8")
            (self.tmp / "bin" / name).chmod(0o755)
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


CURL = FAKES["curl"]


def test_取り寄せられなければ_訳と見る所を出して止まる(box):
    p = box.setup("Linux", "x86_64", curl='#!/bin/sh\necho "curl: (7) Failed to connect" >&2\nexit 7\n')
    assert p.returncode == 1 and [w for w in ("curl: (7)", "https://go.dev/dl/go1.27.5", "HTTPS_PROXY", "CURL_CA_BUNDLE", "社内の置き場", "打ち直す") if w not in p.stderr] == [], p.stderr
    assert box.placed() == []
    assert box.setup("Linux", "x86_64", curl=CURL).returncode == 0               # 直したら、同じ命令で続けられる


def test_指紋が合わなければ_置かず_書き換えないと言う(box):
    p = box.setup("Linux", "x86_64", shasum="#!/bin/sh\ncat > /dev/null\nexit 1\n")
    assert p.returncode == 1 and box.placed() == [] and "指紋が合わない" in p.stderr and "書き換えない" in p.stderr, p.stderr


def test_空きが足りなければ_取り寄せる前に止まる(box):
    p = box.setup("Linux", "x86_64", df='#!/bin/sh\necho "Filesystem 1024-blocks Used Available Capacity Mounted"\necho "tmpfs 307200 0 307200 0% /x"\n')
    assert p.returncode == 1 and "500 MB 要る（今 300 MB）" in p.stderr and box.read("log.get") == [], p.stderr


def test_取り寄せた物は_道具が片付けるフォルダの中だけに置く(box):
    """落ちても時間切れでも、数百 MB の物が一時の場所に残らない。"""
    assert box.setup("Linux", "x86_64").returncode == 0
    assert [str(p.relative_to(box.tmp)).split("/")[0] for p in box.tmp.rglob("go.tar.gz")] == ["out"]


def test_置いた物が動かない訳を出す(box):
    """OS の部品が足りないと、取り寄せた物は正しくても動かない。道具の言い分を隠すと、版の違いに見える。"""
    broken = CURL.replace("#!/bin/sh\\necho go%s\\n", "#!/bin/sh\\necho libfoo.so is missing >&2; exit 1 #%s\\n")
    assert broken != CURL
    p = box.setup("Linux", "x86_64", curl=broken)
    assert p.returncode == 1 and "libfoo.so is missing" in p.stderr and "OS の部品" in p.stderr and box.placed() == [], p.stderr


# ---------------------------------------------------------------- TypeScript と Node の例
NODE_FILES = {k: v for k, v in examples().get("TypeScript と Node", {}).items() if k.startswith("script/gn/")}
# nodejs.org/dist/v24.16.0/SHASUMS256.txt の値
NODE_SUMS = {"linux-x64": "2faf6a387e9b62b888e21c54f01249fb27537ffecf1842f29f4c919d0a59a0ff", "linux-arm64": "589f5b6dd4fcfee4dfda73013903c966abaa8abd93dbc9d436544e472b4f0e74",
             "darwin-x64": "298b4c7b3cb80765c8703e42b90324a4ece3b6634947b89e769c3c980ab55185", "darwin-arm64": "39189dab4eeb15706c424af0ac08a3044c9e48f7db12a7d77f6b7aafc7dd5df6"}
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


# ---------------------------------------------------------------- 取り寄せる例の全部に当てる、止まり方の決まり
FETCHING = {"Go と MySQL": (Machine, "https://go.dev/dl/go1.27.5", "go.tar.gz"), "TypeScript と Node": (NodeMachine, "https://nodejs.org/dist/v24.16.0/node-v24.16.0", "node.tar.gz")}


@pytest.fixture(params=FETCHING)
def fetch(request, tmp_path):
    make, url, name = FETCHING[request.param]
    return make(tmp_path), url, name


@pytest.mark.listing
def test_取り寄せる例は_全部が止まり方の試験に当たる():
    assert {k for k, v in examples().items() if "curl " in v.get("script/gn/api/setup", "")} == set(FETCHING)


def test_取り寄せる例は_取れない時に訳と見る所を出す(fetch):
    box, url, _ = fetch
    good = (box.tmp / "bin/curl").read_text(encoding="utf-8")
    p = box.setup("Linux", "x86_64", curl='#!/bin/sh\necho "curl: (7) Failed to connect" >&2\nexit 7\n')
    assert p.returncode == 1 and [w for w in ("curl: (7)", url, "HTTPS_PROXY", "CURL_CA_BUNDLE", "社内の置き場", "打ち直す") if w not in p.stderr] == [], p.stderr
    assert box.placed() == [] and box.setup("Linux", "x86_64", curl=good).returncode == 0


def test_取り寄せる例は_指紋違いで訳を出し_書き換えさせない(fetch):
    box, url, _ = fetch
    p = box.setup("Linux", "x86_64", shasum="#!/bin/sh\ncat > /dev/null\nexit 1\n")
    assert p.returncode == 1 and box.placed() == [] and [w for w in ("指紋が合わない", url, "書き換えない", "打ち直す") if w not in p.stderr] == [], p.stderr


def test_取り寄せる例は_空きが足りなければ取る前に止まる(fetch):
    box, *_ = fetch
    p = box.setup("Linux", "x86_64", df='#!/bin/sh\necho "Filesystem 1024-blocks Used Available Capacity Mounted"\necho "tmpfs 102400 0 102400 0% /x"\n')
    assert p.returncode == 1 and "MB 要る（今 100 MB）" in p.stderr and box.read("log.get") == [], p.stderr


def test_取り寄せる例は_動かない訳を出し_取った物を片付くフォルダにだけ置く(fetch):
    box, _, name = fetch
    good = (box.tmp / "bin/curl").read_text(encoding="utf-8")
    broken = good.replace("'#!/bin/sh\\n", "'#!/bin/sh\\necho libfoo.so is missing >&2; exit 1\\n")
    assert broken != good
    p = box.setup("Linux", "x86_64", curl=broken)
    assert p.returncode == 1 and "libfoo.so is missing" in p.stderr and "OS の部品" in p.stderr and box.placed() == [], p.stderr
    assert {str(x.relative_to(box.tmp)).split("/")[0] for x in box.tmp.rglob(name)} == {"out"}


def test_取り寄せる例は_依存が取れない時も見る所を出す(fetch):
    box, _, name = fetch
    curl = (box.tmp / "bin/curl").read_text(encoding="utf-8")
    if name.startswith("go"):                                                 # 依存を取るのは、取り寄せた go そのもの
        p = box.setup("Linux", "x86_64", curl=curl.replace("'#!/bin/sh\\n", "'#!/bin/sh\\n[ \"$1\" = mod ] && { echo no such host >&2; exit 1; }\\n"))
    else:
        p = box.setup("Linux", "x86_64", npm='#!/bin/sh\necho "no such host" >&2\nexit 1\n')
    assert p.returncode == 1 and [w for w in ("no such host", "依存を入れられない", "社内の置き場", "打ち直す") if w not in p.stderr] == [], p.stderr
    assert box.read("out/versions.txt") == []
