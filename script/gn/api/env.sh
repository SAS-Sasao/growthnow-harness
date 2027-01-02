# どの入口も始めに読む。手元の Node でなく、setup が置いた版を使う
NODE_VERSION=24.16.0
case "$(uname -s)-$(uname -m)" in                                            # この機械用の物の名前と、nodejs.org/dist にある指紋（SHASUMS256.txt の .tar.gz の行）
  Linux-x86_64)               NODE_FOR=linux-x64    NODE_SHA256=2faf6a387e9b62b888e21c54f01249fb27537ffecf1842f29f4c919d0a59a0ff ;;
  Linux-aarch64|Linux-arm64)  NODE_FOR=linux-arm64  NODE_SHA256=589f5b6dd4fcfee4dfda73013903c966abaa8abd93dbc9d436544e472b4f0e74 ;;
  Darwin-x86_64)              NODE_FOR=darwin-x64   NODE_SHA256=298b4c7b3cb80765c8703e42b90324a4ece3b6634947b89e769c3c980ab55185 ;;
  Darwin-arm64)               NODE_FOR=darwin-arm64 NODE_SHA256=39189dab4eeb15706c424af0ac08a3044c9e48f7db12a7d77f6b7aafc7dd5df6 ;;
  *) echo "Node $NODE_VERSION: この機械（$(uname -s) $(uname -m)）用の物を決めていない。公式に有れば script/gn/api/env.sh に 1 行足す" >&2; exit 1 ;;
esac
NODE_HOME="$HOME/.cache/project-tools/node-$NODE_VERSION-$NODE_FOR"          # 機械の種類ごとに分け、別の種類の物を使い回さない
export PATH="$NODE_HOME/bin:$PATH"
