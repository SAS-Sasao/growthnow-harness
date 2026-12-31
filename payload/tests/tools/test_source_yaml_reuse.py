"""原本を読む入口（tools/source_yaml.py の safe_load）は、同じ中身を 1 回の実行で 1 回だけ組み立てる。

使い回しで壊れうること（書き換えた後に古い中身が返る・呼び手が書き換えた物がほかの呼び手に見える・誤りを 2 回目に見逃す）を、ここで止める。
"""
import datetime as dt
import io
import os
import sys
import threading

import pytest
import source_yaml


@pytest.fixture
def built(monkeypatch):
    """組み立てた（構文から読んだ）回数。前の試験で読んだ物が残っていないところから数える。"""
    monkeypatch.setattr(source_yaml, "_KEPT", source_yaml.Kept())
    calls, real = [], source_yaml.load
    monkeypatch.setattr(source_yaml, "load", lambda text, Loader: calls.append(text) or real(text, Loader=Loader))
    return calls


def test_同じ中身は_1_回だけ組み立てる(built):
    text = "items:\n  - {id: FR-001, no: 1}\n"
    assert [source_yaml.safe_load(text) for _ in range(5)] == [{"items": [{"id": "FR-001", "no": 1}]}] * 5
    assert len(built) == 1


def test_読んだ物を書き換えても_次に読む人には元の中身が返る(built):
    text = "a: {b: [1, 2]}\n"
    for _ in range(3):   # 1 回目に返した物も、使い回した物も
        got = source_yaml.safe_load(text)
        assert got == {"a": {"b": [1, 2]}}
        got["a"]["b"].append(3)
        got["c"] = 1


def test_ファイルを書き換えたら_大きさと更新の時刻が同じでも新しい中身が返る(built, tmp_path):
    p = tmp_path / "x.yaml"
    p.write_text("n: 1\n", encoding="utf-8")
    at = p.stat().st_mtime_ns
    assert source_yaml.safe_load(p.read_text(encoding="utf-8")) == {"n": 1}
    p.write_text("n: 2\n", encoding="utf-8")
    os.utime(p, ns=(at, at))
    assert source_yaml.safe_load(p.read_text(encoding="utf-8")) == {"n": 2}


def test_読めない中身は_何回読んでも同じ文の誤りになる(built):
    said = []
    for _ in range(3):
        with pytest.raises(source_yaml.YAMLError) as e:
            source_yaml.safe_load("a: |# 注記\n  x\n")   # C の読み手なら黙って通す書き方
        said.append(str(e.value))
    assert len(set(said)) == 1 and "line 1" in said[0]


def test_使い回した物も_型と並びと別名のつながりが同じ(built):
    text = ("z: 1\na: [true, 1.5, ~, 2026-12-25, 2026-12-25 10:00:00+09:00, .inf]\nno: &x {k: yes}\nref: *x\nb: !!binary aGk=\n"
            "loop: &l [*l]\n")
    first, again = source_yaml.safe_load(text), source_yaml.safe_load(text)
    assert repr(again) == repr(first) and list(again) == ["z", "a", "no", "ref", "b", "loop"]
    assert again["a"][3] == dt.date(2026, 12, 25) and again["a"][0] is True
    assert again["ref"] is again["no"] and again["loop"][0] is again["loop"]
    assert len(built) == 1


def test_文字でない物_開いたファイルとバイト列_も今までどおり読める(built):
    assert source_yaml.safe_load(io.StringIO("a: 1\n")) == {"a": 1}
    assert source_yaml.safe_load("a: あ\n".encode()) == {"a": "あ"}


def test_覚えておく量には上限があり_超えたら古い物から忘れる(built, monkeypatch):
    monkeypatch.setattr(source_yaml, "KEEP_BYTES", 6000)   # 1 本は原本と結果で 2 千バイト弱
    texts = [f"k{i}: {'x' * 900}\n" for i in range(6)]
    for t in texts:
        source_yaml.safe_load(t)
    source_yaml.safe_load(texts[-1])
    assert len(built) == 6
    source_yaml.safe_load(texts[0])   # 忘れた物は、読み直して正しく返す
    assert len(built) == 7
    big = f"k: {'y' * 5000}\n"        # 上限より大きい 1 本も読める
    assert source_yaml.safe_load(big) == source_yaml.safe_load(big) == {"k": "y" * 5000}


def test_覚えておく量は字数でなく_メモリーのバイト数で数える(built):
    """字数で数えると、日本語や絵文字の原本では、上限の字数の何倍ものメモリーを使う。"""
    texts = [f"k{i}: {'受注' * 300}😀\n" for i in range(5)]
    for t in texts:
        source_yaml.safe_load(t)
    kept = source_yaml._KEPT
    assert kept.size == sum(sys.getsizeof(k) + sys.getsizeof(v) for k, v in kept.items.items()) > sum(map(len, texts)) * 4
    assert source_yaml.KEEP_BYTES <= 128 * 2 ** 20


def test_忘れた分と_同じ中身を覚え直した分は_数え直しで二重にならない(built, monkeypatch):
    monkeypatch.setattr(source_yaml, "KEEP_BYTES", 6000)
    kept = source_yaml._KEPT
    for i in range(12):
        source_yaml.safe_load(f"k{i}: {'x' * 900}\n")
        kept.put(next(reversed(kept.items)), b"again")   # 2 つのスレッドが同じ原本を同時に組み立てた形
        assert kept.size == sum(sys.getsizeof(k) + sys.getsizeof(v) for k, v in kept.items.items()) <= 6000


def test_別のスレッドが同時に読んで_使おうとした物を忘れさせても壊れない(built, monkeypatch):
    """見つけた後、使った印を付ける前に、別のスレッドがそれを忘れさせる順番を、わざと作る。"""
    monkeypatch.setattr(source_yaml, "KEEP_BYTES", 6000)
    mine, others = f"a: {'x' * 900}\n", [f"k{i}: {'x' * 900}\n" for i in range(6)]
    source_yaml.safe_load(mine)
    kept, started = source_yaml._KEPT, []

    class Interrupted(type(kept.items)):
        def move_to_end(self, key, last=True):
            if not started:
                started.append(threading.Thread(target=lambda: [source_yaml.safe_load(t) for t in others]))
                started[0].start()
                started[0].join(0.5)   # 守りがあれば相手はここで待つので、時間で先へ進む
            super().move_to_end(key, last)
    kept.items = Interrupted(kept.items)
    assert source_yaml.safe_load(mine) == {"a": "x" * 900}
    started[0].join()
    assert len(built) == 7
