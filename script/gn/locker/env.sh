# どの入口も始めに読む。setup が置いた版の Node を使う
NODE_VERSION=24.16.0
case "$(uname -s)-$(uname -m)" in                                            # 機械ごとの物の名前と、nodejs.org の指紋
  Linux-x86_64)               NODE_FOR=linux-x64    NODE_SHA256=d804845d34eddc21dc1092b519d643ef40b1f58ec5dec5c22b1f4bd8fabde6c9 ;;
  Linux-aarch64|Linux-arm64)  NODE_FOR=linux-arm64  NODE_SHA256=524659219d6a207a7400f2bde15d19ba060ffbe0d32a8643319ad67e3bb64c78 ;;
  Darwin-x86_64)              NODE_FOR=darwin-x64   NODE_SHA256=6b144acbcfdbca75a1366100ff96e6bf6a4fe666b88a4bda7bfbd0299c82cca2 ;;
  Darwin-arm64)               NODE_FOR=darwin-arm64 NODE_SHA256=e28ad5531b2aafe0ea555a51b2412c42fdc0f91a6a53fbd03ac93e3847e91389 ;;
  *) echo "Node $NODE_VERSION: この機械（$(uname -s) $(uname -m)）用の物を決めていない" >&2; exit 1 ;;
esac
NODE_HOME="$HOME/.cache/project-tools/node-$NODE_VERSION-$NODE_FOR"
if [ -d "$NODE_HOME" ]; then export PATH="$NODE_HOME/bin:$PATH"; fi            # 置いていない時は、同じ版が PATH にある（setup が確かめる）
