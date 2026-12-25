"""source_yaml — 原本の YAML を読む入口は、ここ 1 か所。道具は `import source_yaml as yaml` で読み、PyYAML を直に使わない。

PyYAML は YAML 1.1 の決まりで `no`・`yes`・`on`・`off` を真偽値に読む。対応のキーまで真偽値になるので、原本に `no: 1` と書いた番号は
"no" で探しても見つからず、客先向けの表から列ごと消えていた。読んだ物を書き戻す道具は、原本の `no:` を `false:` に変えて保存していた。
YAML 1.2 では `no`・`yes`・`on`・`off` は文字なので、ここではキーだけをそれに合わせ、書かれた字のまま文字で読む。

- 値の `true`・`false`・`yes`・`no` は今までと同じく真偽値になる。数・日付のキーも今までと同じ
- safe_load は Python の読み手で読む。C の読み手（CSafeLoader）は 5 倍ほど速いが、Python の読み手が誤りにする書き方の一部
  （`|# 注記` を空の文にする・1 行の書き方のキーの中の `?` など）を黙って通すので、大きい台帳を読む道具が名指しで使うだけにする
- 使う名前は PyYAML と同じ（safe_load・safe_dump・compose・YAMLError など）。ここに無い名前が要るときは、下の import に足す

直の読み込みが増えたら汎用版の tests/harness/test_source_yaml_entry.py が落とす。
"""
from __future__ import annotations

import yaml as _yaml
from yaml import (CollectionEndEvent, CollectionStartEvent, MappingNode, NodeEvent, ScalarEvent, ScalarNode,  # noqa: F401
                  SequenceNode, SequenceStartEvent, YAMLError, compose, load, parse, safe_dump)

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


def safe_load(stream):
    return load(stream, Loader=SafeLoader)
