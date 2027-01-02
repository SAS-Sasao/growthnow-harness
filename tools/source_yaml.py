"""source_yaml — 原本の YAML を読む入口は、ここ 1 か所。道具は `import source_yaml as yaml` で読み、PyYAML を直に使わない。

PyYAML は YAML 1.1 の決まりで `no`・`yes`・`on`・`off` を真偽値に読む。対応のキーまで真偽値になるので、原本に `no: 1` と書いた番号は
"no" で探しても見つからず、客先向けの表から列ごと消えていた。読んだ物を書き戻す道具は、原本の `no:` を `false:` に変えて保存していた。
YAML 1.2 では `no`・`yes`・`on`・`off` は文字なので、ここではキーだけをそれに合わせ、書かれた字のまま文字で読む。

- 値の `true`・`false`・`yes`・`no` は今までと同じく真偽値になる。数・日付のキーも今までと同じ
- safe_load は Python の読み手で読む。C の読み手（CSafeLoader）は 5 倍ほど速いが、Python の読み手が誤りにする書き方の一部
  （`|# 注記` を空の文にする・1 行の書き方のキーの中の `?` など）を黙って通すので、大きい台帳を読む道具が名指しで使うだけにする
- 原本へ書く道具は、書く前に check_keys を通す（tools/import_base.py の swap は中で通す）。前の版で書き換わった原本は spec_check の Y7 が知らせる
- 使う名前は PyYAML と同じ（safe_load・safe_dump・compose・YAMLError など）。ここに無い名前が要るときは、下の import に足す

直の読み込みが増えたら汎用版の tests/harness/test_source_yaml_entry.py が落とす。
"""
from __future__ import annotations

import collections
import pickle
import re
import sys
import threading

import yaml as _yaml
from yaml import (BaseLoader, CollectionEndEvent, CollectionStartEvent, MappingNode, NodeEvent, ScalarEvent, ScalarNode,  # noqa: F401
                  SafeDumper, SequenceNode, SequenceStartEvent, YAMLError, compose, load, parse, safe_dump, serialize)

_BOOL, _STR = "tag:yaml.org,2002:bool", "tag:yaml.org,2002:str"


def _as_written(key):
    """真偽値と読まれたキーを、書かれた字のままの文字にする。別名（*a）で値にも使う節は変えないよう、新しい節を作る。"""
    if key.tag != _BOOL:
        return key
    return ScalarNode(_STR, key.value, key.start_mark, key.end_mark, style=key.style)


class _KeysAsWritten:
    def flatten_mapping(self, node):   # 対応を組み立てる前に、PyYAML が必ず通す所（<< の取り込み先も通る）
        super().flatten_mapping(node)
        node.value = [(_as_written(k), v) for k, v in node.value]


class SafeLoader(_KeysAsWritten, _yaml.SafeLoader):
    pass


if hasattr(_yaml, "CSafeLoader"):
    class CSafeLoader(_KeysAsWritten, _yaml.CSafeLoader):
        pass
else:   # libyaml の無い環境
    CSafeLoader = SafeLoader


KEEP_BYTES = 128 * 2 ** 20   # 覚えておく量（原本の文字と読んだ結果の、メモリーのバイト数の合計）。試しの案件は原本 300 本あまりで 26 MB ほど


class Kept:
    """原本の中身 → 読んだ結果（pickle）。量が KEEP_BYTES を超えたら、しばらく使っていない物から忘れる。
    見つけてから使った印を付けるまでに別のスレッドが忘れさせると壊れるので、出し入れは 1 つずつ通す（組み立てと写しは外でする）。"""

    def __init__(self):
        self.items: collections.OrderedDict[str, bytes] = collections.OrderedDict()
        self.size = 0
        self._lock = threading.Lock()

    def get(self, text: str) -> bytes | None:
        with self._lock:
            made = self.items.get(text)
            if made is not None:
                self.items.move_to_end(text)
            return made

    def put(self, text: str, made: bytes) -> None:
        with self._lock:
            self._forget(text)
            self.items[text] = made
            self.size += sys.getsizeof(text) + sys.getsizeof(made)
            while self.size > KEEP_BYTES:   # 1 本で上限を超える物は、それ自身も残らない
                self._forget(next(iter(self.items)))

    def _forget(self, text: str) -> None:
        made = self.items.pop(text, None)
        if made is not None:
            self.size -= sys.getsizeof(text) + sys.getsizeof(made)


_KEPT = Kept()


def safe_load(stream):
    """同じ中身は 1 回の実行で 1 回だけ組み立てる（検査は同じ原本を何度も読み、時間の 6 割が読み直しだった）。
    - 鍵はパスや時刻でなく中身そのもの。書き換えたファイルに、前の結果が返ることはない
    - 覚えるのは pickle の形で、返すのは毎回新しい物。呼び手が書き換えても、ほかの呼び手には見えない
    - 誤りは覚えない。読めない原本は、毎回同じ文の誤りになる"""
    if not isinstance(stream, str):
        return load(stream, Loader=SafeLoader)
    made = _KEPT.get(stream)
    if made is not None:
        return pickle.loads(made)   # noqa: S301（この関数が作った物だけを読む）
    data = load(stream, Loader=SafeLoader)
    _KEPT.put(stream, pickle.dumps(data, pickle.HIGHEST_PROTOCOL))
    return data


# ---------------------------------------------------------------- 書き換わったキーを見つける
_MAYBE = re.compile(r"\b(?:true|false)[ \t]*:", re.I)   # 読む前のふるい（組み立ては遅いので、当たるファイルだけ読む）


def bool_keys(text: str) -> list[tuple[int, str]]:
    """引用符の無い true・false のキーの (行, 書かれた字)。`yes:`・`no:` を前の読み方で読んで書き戻すと、この形になる。"""
    if not _MAYBE.search(text):
        return []
    out, stack, seen = [], [compose(text, Loader=SafeLoader)], set()
    while stack:
        node = stack.pop()
        if node is None or id(node) in seen or isinstance(node, ScalarNode):
            continue
        seen.add(id(node))
        if isinstance(node, MappingNode):
            out += [(k.start_mark.line + 1, k.value) for k, _ in node.value if k.tag == _BOOL and k.value.lower() in ("true", "false")]
            stack += [x for pair in node.value for x in pair]
        else:
            stack += node.value
    return sorted(out)


def check_keys(before: str, after: str, name: str) -> None:
    """原本へ書く前の確かめ。引用符の無い true・false のキーの数が、書く前と後で違えば ValueError（呼ぶ側は書かない）。
    - 増える: 読む入口が壊れて yes・no・on・off が化けた。書く側が読み直して比べても、同じ読み方では気づけないので、書かれた字で見る
    - 減る: 前の版で化けたキーが残る原本を書き戻した。'false'（文字）になり、元のキーに戻らないまま spec_check の Y7 の知らせだけが消える"""
    was, now = bool_keys(before), bool_keys(after)

    def where(keys):
        return "・".join(f"{line} 行の {key}:" for line, key in keys[:5])
    if len(now) > len(was):
        raise ValueError(f"{name}: 書いた後の YAML に、前に無かった true・false のキーがある（{where(now)}）。"
                         "原本の yes・no・on・off のキーが化けたので書かなかった")
    if len(now) < len(was):
        raise ValueError(f"{name}: 前の版の道具で化けた見込みのキーが残っている（{where(was)}）。このまま書くと跡が消えるので書かなかった。"
                         "先に spec_check の Y7 が知らせる行を直してから、もう一度行う")
