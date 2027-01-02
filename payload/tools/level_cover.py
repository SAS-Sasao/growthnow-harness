#!/usr/bin/env python3
"""level_cover — テストの段（内部結合・外部結合・総合）ごとに、要るシナリオを設計の原本から導き、無い行を ID で出す（LV1〜LV4）。

結合テストは内部結合（アプリの中で完結する結合）と外部結合（アプリの外のシステムとつなぐ結合）に分け、総合テストは業務の流れを通しで確かめる。段ごとに要るシナリオを調べて起こす。
段の分け方は JSTQB FL シラバス v4.0 2.2.1（コンポーネント統合テスト・システム統合テスト・システムテスト）に合わせ、
テストレベルを「テスト対象・目的・テストベース・欠陥・アプローチと責務」で区別する（方法の台帳 MT-TS-15）。

段と仕様の原本（docs/02-design/06-tests/）:
  内部結合  integration-tests.yaml（IT-NN。DOC-T03 内部結合テスト仕様書）。アプリの中で完結する結合。外の相手は模擬（スタブ）
  外部結合  external-tests.yaml（XT-NN。DOC-T08 外部結合テスト仕様書）。外部 IF 1 本ごとに、相手の検証環境（か本番の相手）とつなぐ
  総合      system-tests.yaml（ST-NN。DOC-T10 総合テスト仕様書）。業務フロー 1 本ごとに、業務の流れを通しで確かめる

導き方（設計の原本の行 → 要るシナリオの行）:
  内部結合  画面の遷移（screens.yaml の next）1 本 → そのつなぎを links に書いた IT が 1 本以上（メニューの画面との行き来は要らない行）
            機能の受け渡し → そのつなぎを links に書いた IT。受け渡しは 4 種類:
              業務フローの順（flow で、機能の手順から次の機能の手順へ。判断・人の手順は飛び越える）
              同じ手順の中の機能どうし・業務をまたぐ受け渡し（next_process。前の業務の最後の機能 → 次の業務の最初の機能）
              データの受け渡し（CRUD で、前の機能が書いた表を、書き直されないまま後の機能が読む組。データフローテストの定義と使用の組）
            CRUD（crud.yaml）があれば、渡す業務のデータ（書く→読む）の無い組は「要らない（情報）」に落とす。
            記録・ログ・履歴・送信待ち・採番の表（仕組みの表）は、業務のデータの受け渡しに数えない。CRUD の無い案件は業務フローの順だけを求める
            IT が両方の ID を持つが links に無いつなぎは「両方を含むが、通るかは未確認」（LV1.未確認）。links の両端は IT の screens・fn に書く
  外部結合  外部 IF（interfaces.yaml）1 本 → その IF を通す XT が 1 本以上。IF の設計から要る観点（下の needs_of）ごとにパターンが 1 つ以上
  総合      業務フロー（processes のうち、機能を使う手順のあるもの）1 本 → その業務を通す ST が 1 本以上
            業務フローの終わり（outcomes）1 つ → そこに行き着き、その業務の手順を steps で通す ST のパターンが 1 つ以上
            業務フローの分岐（判断の手順の branch）は求めない。通っていない分岐を情報で数える（中間の判断 1）
            総合テストの観点（test-plan.yaml の system_test.viewpoints の label）1 つ → それを確かめる ST（viewpoints）が 1 本以上

検査（spec_check が呼ぶ。設計の原本 functions.yaml がある案件だけ。どれも警告で、設計の承認 --release spec ではエラー）:
  LV1 内部結合のシナリオの抜け  LV2 外部結合のシナリオと観点の抜け・相手と環境の未定（知らない観点・知らない IF はいつもエラー）
  LV3 総合のシナリオ・終わり・観点の抜け（知らない業務フロー・手順・終わりはいつもエラー）
  LV4 Gherkin の段のタグ（@内部結合・@外部結合・@総合。無ければ内部結合）: 仕様の段とタグの食い違い・2 つの段のタグはいつもエラー。
      仕様のどの scenarios にも無い @外部結合・@総合 のシナリオ・仕様が指す名前のシナリオが無い は警告
中身: 期待値・手順の空（""・[]・TBD）は無いと数える。形だけの期待値（「正しいこと」「確認する」）と、
      同じシナリオの中の同じ期待値の写しは警告。1 つのパターンに同じ業務の終わりを 2 つ並べるとエラー（中身の検査は test_trace の TC3 と同じ語）
外す: 各原本の `not_needed: [{target, reason}]`（target は行の対象。観点だけを外すときは `IF-01#再送`）。
      理由の無い行・理由が「なし」「-」や 8 字未満の行は外さない。外した行と観点は情報で出し、数と表にも出す（黙って消さない）。
読めない原本（YAML の誤り）は「読めない」と出して終了コード 1。設計の機能の一覧（functions.yaml）が無ければ「見ていない」と出す。
build の入口（--check --build）: 凍結した仕様（最後の spec/vN）に段の原本（外部結合・総合）が 1 つも無ければ、この検査の入る前の
      作り方で凍結した仕様とみなし、止めずに数を出す（build の報告に書く）。原本があれば設計の承認と同じ重さで止める。

使い方:
  uv run python tools/level_cover.py              # 段ごとの表（Markdown）
  uv run python tools/level_cover.py --gaps       # 足りない行だけ（ID つき）
  uv run python tools/level_cover.py --counts     # 段ごとの 要る行・足りない行・外した行 の数
  uv run python tools/level_cover.py --check      # LV1〜LV4 の検査だけ（spec_check と同じ）
  uv run python tools/level_cover.py --check --build   # build の入口（凍結した仕様の作り方で重さを決める）
"""
from __future__ import annotations

import argparse
import datetime
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import id_shapes  # noqa: E402

LEVELS = ("内部結合", "外部結合", "総合")
SOURCE = {"内部結合": "integration-tests.yaml", "外部結合": "external-tests.yaml", "総合": "system-tests.yaml"}
PREFIX = {"内部結合": "IT", "外部結合": "XT", "総合": "ST"}
CODE = {"内部結合": "LV1", "外部結合": "LV2", "総合": "LV3"}
TAG = {"内部結合": "@内部結合", "外部結合": "@外部結合", "総合": "@総合"}
TAG_LEVEL = {v: k for k, v in TAG.items()}
DEFAULT_LEVEL = "内部結合"   # 段のタグの無いシナリオ（アプリの中で、外の相手を模擬にして通す）

# 外部結合の観点（パターンの aspect）。上の 7 つは IF の設計から要るかを導く。順序・時刻は導かない（書いてよい）
EXT_ASPECTS = ("正常", "形式", "文字コード", "件数", "相手の異常", "再送", "二重", "順序", "時刻")
EXT_WHY = {"正常": "どの IF にも要る", "形式": "どの IF にも要る（項目・桁・区切り・見出しの行が相手の仕様と合うか）",
           "文字コード": "ファイルで受け渡す・文字コードの決めがある", "件数": "ファイルで受け渡す・件数の見込みがある（0 件と最大の件数）",
           "相手の異常": "IF の errors がある（つながらない・拒まれた・時間切れ）", "再送": "IF の retry がある",
           "二重": "受ける IF（同じものを 2 度受けても 2 度取り込まない）"}
FILE_LIKE = re.compile(r"ファイル|CSV|TSV|固定長|XML|EDI|SFTP|FTP|全銀", re.I)
ENCODING = re.compile(r"文字コード|Shift[_-]?JIS|SJIS|UTF-?8|EBCDIC|JIS ?X|EUC", re.I)
VOLUME = re.compile(r"\d[\d,]*\s*(件|行)")
ENVIRONMENTS = ("相手の検証環境", "本番の相手", "模擬")
ST_ROW = "観点「{}」"
MENU = re.compile(r"メニュー|ホーム|トップページ")                 # 行き来は画面の単体の試験で見る（schemas.md の外す例）
SYSTEM_TABLE = re.compile(r"(記録|ログ|履歴|送信待ち|採番)$")    # 仕組みの表。業務のデータの受け渡しに数えない
UNDECIDED = re.compile(r"未定|TBD|調整中|未確定|確認中|決まっていない", re.I)
TRIVIAL = {"なし", "無し", "ない", "無い", "-", "ー", "—", "―", "不要", "特になし", "特に無し", "tbd", "未定", "n/a", "na", "対象外", "省略"}
REASON_MIN = 8                                                      # 外す理由の最短の字数（「なし」「不要」だけを拒む）
EXTRA_VAGUE = re.compile(r"正しい|確認(する|できる)(こと)?\s*$|^\s*(済み?|完了|良い|よい)\s*$")
PARTNER_FIELDS = (("environment", "環境"), ("window", "相手の窓口"), ("schedule", "つなぐ日程"))
REAL, MOCK = "本物", "模擬"
REAL_ENVS = ("相手の検証環境", "本番の相手")     # 本物の相手で回したと言える環境（partners の environment）


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _empty(v) -> bool:
    """空（None・""・[]・{}・TBD）。test_trace の TC3 と同じ。"""
    return v is None or v in ("", [], {}) or (isinstance(v, str) and v.strip().upper() in ("", "TBD"))


def _list(v) -> list:
    if _empty(v):
        return []
    return v if isinstance(v, list) else [v]


def _filled(v) -> list:
    """中身のある項目だけ（空の文字・TBD を除く）。"""
    return [x for x in _list(v) if not _empty(x)]


def _vague(v) -> list[str]:
    """形だけの期待値（test_trace の TC3 の語に「正しいこと」「確認する」を足す）。"""
    import test_trace as TT
    out = []
    for x in (_text(y) for y in _filled(v)):
        if TT.VAGUE.search(x) or (EXTRA_VAGUE.search(x) and not TT.CONCRETE.search(x)):
            out.append(x)
    return out


def reason_ok(reason) -> bool:
    """外す理由・模擬の理由が理由になっているか（「なし」「-」・8 字未満を拒む）。"""
    r = _s(reason)
    return bool(r) and r.lower() not in TRIVIAL and len(r) >= REASON_MIN


def _items(doc) -> list[dict]:
    return [i for i in (doc.get("items") or [] if isinstance(doc, dict) else []) if isinstance(i, dict)]


def scenario_levels(its_doc, xts_doc) -> dict:
    """テストの段を返す所（ここ 1 つ。design_books・wbs_plan・test_trace・level_cover と証跡が呼ぶ）。

    its_doc・xts_doc は integration-tests.yaml・external-tests.yaml の読んだ中身（ファイルが無ければ None か {}）。
    外部結合の原本がある案件では、結合テストの原本は全部が内部結合（interfaces の外部 IF は模擬でつなぐ）。
      level: 外部結合 が残っていれば移し残しの誤り。level の無い外部 IF の IT は mock に並べて知らせる（止めない）。
    外部結合の原本が無い案件（前の版の形。外部 IF を通るシナリオも integration-tests.yaml にあった）では、
      外部 IF を通る IT と level: 外部結合 の IT を外部結合に数え、移すシナリオを moved に返す（止めない）。
      level: 内部結合 は内部結合のまま（模擬でつなぐ）。
    前の版の level の値は内部結合・外部結合だけ。ほかの値は誤り。同じ ID が両方にあれば外部結合の原本を採る。
    返す: {"内部結合": [IT], "外部結合": [XT と前の版の IT], "moved": [(IT の ID, [外部 IF])],
          "mock": [(IT の ID, [外部 IF])], "errors": [文]}"""
    its, xts = _items(its_doc), _items(xts_doc)
    legacy = not xts_doc   # 無いか空のファイル（原本の口は無いファイルを {} で返す）
    xids = {_s(x.get("id")) for x in xts}
    inner, old, moved, mock, errors = [], [], [], [], []
    for it in its:
        tid = _s(it.get("id"))
        ifs = [_s(x) for x in _list(it.get("interfaces")) if _s(x)]
        lv = _s(it.get("level"))
        if lv and lv not in ("内部結合", "外部結合"):
            errors.append(f"{tid} の level「{lv}」は内部結合・外部結合のどちらでもない（段は原本のファイルで決まる。"
                          f"相手〈本物〉とつなぐなら {SOURCE['外部結合']} へ移し、模擬でつなぐなら level を消す）")
            lv = ""
        if tid in xids:
            errors.append(f"{tid} が {SOURCE['内部結合']} と {SOURCE['外部結合']} の両方にある（{SOURCE['外部結合']} の方を採る。"
                          f"{SOURCE['内部結合']} から消す）")
        elif legacy and (lv == "外部結合" or (ifs and lv != "内部結合")):
            old.append(it)
            moved.append((tid, ifs))
        else:
            if lv == "外部結合":
                errors.append(f"{tid} は level: 外部結合 のまま {SOURCE['内部結合']} にある（移し残し。"
                              f"{SOURCE['外部結合']} へ ran ごと移し、観点 aspect と相手と環境 partners を足す）")
            elif ifs and not lv:
                mock.append((tid, ifs))
            inner.append(it)
    return {"内部結合": inner, "外部結合": xts + old, "moved": moved, "mock": mock, "errors": errors}


def _text(v) -> str:
    if isinstance(v, dict):
        return " ".join(_text(x) for x in v.values())
    if isinstance(v, list):
        return " ".join(_text(x) for x in v)
    return _s(v)


# ---------------------------------------------------------------- 導き方
def needs_of(itf: dict) -> list[str]:
    """外部 IF の設計から、外部結合で要る観点。"""
    text = " ".join(_text(itf.get(k)) for k in ("method", "format", "frequency", "note"))
    out = ["正常", "形式"]
    file_like = bool(FILE_LIKE.search(_text(itf.get("method")) + " " + _text(itf.get("format"))))
    if file_like or ENCODING.search(text):
        out.append("文字コード")
    if file_like or VOLUME.search(text):
        out.append("件数")
    if _list(itf.get("errors")):
        out.append("相手の異常")
    if _retries(itf.get("retry")):
        out.append("再送")
    if "受" in _s(itf.get("direction")):
        out.append("二重")
    return out


def _retries(retry) -> bool:
    """自動の再送をするか（retry.times が 1 以上）。times の無い retry は、「しない」と書いていなければするとみなす。"""
    if _empty(retry):
        return False
    if not isinstance(retry, dict):
        return "しない" not in _text(retry)
    if retry.get("times") is None:
        return "しない" not in _text(retry)
    m = re.search(r"\d+", _s(retry.get("times")))
    return bool(m) and int(m.group()) >= 1


def _processes(repo) -> list[dict]:
    br = repo.req.get("business-requirements.yaml") or {}
    return [p for p in (br.get("processes") or [] if isinstance(br, dict) else []) if isinstance(p, dict) and p.get("id")]


class _Flow:
    """業務フロー 1 本の手順のつながり（判断の branch・手順の next・無ければ次の手順）。"""

    def __init__(self, bp: dict):
        self.bp = bp
        self.pid = _s(bp.get("id"))
        self.steps = [s for s in _list(bp.get("flow")) if isinstance(s, dict) and s.get("id")]
        self.ids = {_s(s["id"]): s for s in self.steps}
        self.pos = {_s(s["id"]): i for i, s in enumerate(self.steps)}

    def full(self, x) -> str | None:
        x = _s(x)
        if x in self.ids:
            return x
        return f"{self.pid}-{x}" if f"{self.pid}-{x}" in self.ids else None

    def succ(self, sid: str) -> list[str]:
        s, i = self.ids[sid], self.pos[sid]
        if s.get("branch"):
            return [y for b in _list(s.get("branch")) if isinstance(b, dict) for y in [self.full(b.get("to"))] if y]
        if s.get("next"):
            return [y for n in _list(s.get("next")) for y in [self.full(n)] if y]
        if _s(s.get("kind")) != "end" and i + 1 < len(self.steps):
            return [_s(self.steps[i + 1]["id"])]
        return []

    def fns(self, sid: str) -> list[str]:
        return [_s(x) for x in _filled(self.ids[sid].get("fn"))]

    def fn_steps(self) -> list[str]:
        return [sid for sid in self.ids if self.fns(sid)]

    def next_fn_steps(self, sid: str) -> list[str]:
        """sid の後で最初に行き着く、機能のある手順（機能の無い手順は飛び越える）。"""
        out, seen, todo = [], set(), list(self.succ(sid))
        while todo:
            n = todo.pop(0)
            if n in seen:
                continue
            seen.add(n)
            if self.fns(n):
                out.append(n)
            else:
                todo += self.succ(n)
        return out

    def first_fn_steps(self) -> list[str]:
        if not self.steps:
            return []
        start = next((sid for sid, s in self.ids.items() if _s(s.get("kind")) == "start"), _s(self.steps[0]["id"]))
        return [start] if self.fns(start) else self.next_fn_steps(start)

    def last_fn_steps(self) -> list[str]:
        return [sid for sid in self.fn_steps() if not self.next_fn_steps(sid)]

    def links(self) -> list[tuple[str, str]]:
        """業務フローの順の機能の受け渡し。"""
        out: list[tuple[str, str]] = []
        for sid in self.fn_steps():
            for n in self.next_fn_steps(sid):
                out += [(a, b) for a in self.fns(sid) for b in self.fns(n) if a != b and (a, b) not in out]
        return out

    def same_step(self) -> list[tuple[str, str]]:
        """同じ手順の中の機能どうし（並べた順と逆の順の両方）。"""
        out: list[tuple[str, str]] = []
        for sid in self.fn_steps():
            f = self.fns(sid)
            out += [(a, b) for a in f for b in f if a != b and (a, b) not in out]
        return out

    def fns_order(self, a: str, b: str) -> bool:
        """同じ手順に a が b より前に並んでいるか。"""
        return any(a in f and b in f and f.index(a) < f.index(b) for f in (self.fns(s) for s in self.fn_steps()))

    def def_use(self, crud: dict) -> list[tuple[str, str, str]]:
        """前の機能が書いた表を、書き直されないまま後の機能が読む組（a, b, 表）。"""
        out: list[tuple[str, str, str]] = []
        for sid in self.fn_steps():
            for a in self.fns(sid):
                for e in _writes(crud, a):
                    seen, todo = set(), list(self.succ(sid))
                    while todo:
                        n = todo.pop(0)
                        if n in seen:
                            continue
                        seen.add(n)
                        fb = self.fns(n)
                        out += [(a, b, e) for b in fb if b != a and _reads(crud, b, e) and (a, b, e) not in out]
                        if any(_writes(crud, b) and e in _writes(crud, b) for b in fb):
                            continue
                        todo += self.succ(n)
        return out


def _flow_links(bp: dict) -> list[tuple[str, str]]:
    return _Flow(bp).links()


def _crud(repo) -> dict[str, dict[str, str]]:
    """機能 → {表の名前: ops}（test_trace の TC3 と同じ読み方）。"""
    out: dict[str, dict[str, str]] = {}
    for r in _items(repo.d("crud.yaml")):
        out.setdefault(_s(r.get("fn")), {})[_s(r.get("entity"))] = _s(r.get("ops")).upper()
    return out


def _writes(crud: dict, fn: str) -> list[str]:
    return [e for e, ops in (crud.get(fn) or {}).items() if set(ops) & set("CUD") and not SYSTEM_TABLE.search(e)]


def _reads(crud: dict, fn: str, e: str) -> bool:
    return bool(set((crud.get(fn) or {}).get(e, "")) & set("RU"))


def hands(crud: dict, a: str, b: str) -> list[str]:
    """a が書き b が読む業務の表（仕組みの表を除く）。"""
    return [e for e in _writes(crud, a) if _reads(crud, b, e)]


def _norm_link(x) -> str:
    return re.sub(r"\s+", "", _s(x)).replace("->", "→").replace("=>", "→").replace("：", ":")


def _it_links(t: dict) -> set[str]:
    """IT が通すと書いたつなぎ（シナリオとパターンの links）。手順は文の list で、links を持たない（2026-12-25 の決め）。"""
    rows = [t] + [p for p in _list(t.get("patterns")) if isinstance(p, dict)]
    return {_norm_link(x) for r in rows for x in _filled(r.get("links"))}


def _it_cover(its: list[dict], ends: tuple[str, str], keys: set[str], field: str) -> tuple[list[str], list[str]]:
    """(links に書いた IT, 両方の ID を持つが links に無い IT)。links の両端は IT の screens・fn に書いたものだけを数える。"""
    a, b = ends
    cov, unc = [], []
    for t in its:
        have = {_s(x) for x in _list(t.get(field))}
        if not (a in have and b in have):
            continue
        (cov if _it_links(t) & keys else unc).append(_s(t.get("id")))
    return cov, unc


def _viewpoints(repo) -> list[dict]:
    tp = repo.req.get("test-plan.yaml") or {}
    st = (tp.get("system_test") or {}) if isinstance(tp, dict) else {}
    return [v for v in _list(st.get("viewpoints")) if isinstance(v, dict) and _s(v.get("label"))]


def _uses_system(bp: dict) -> bool:
    """業務フローに機能を使う手順があるか（flow が無い業務は分からないので、あるとして数える）。"""
    flow = [s for s in _list(bp.get("flow")) if isinstance(s, dict)]
    return not flow or any(_list(s.get("fn")) or _s(s.get("means")) in ("screen", "auto") for s in flow)


def derive(repo) -> list[dict]:
    """段ごとに要るシナリオの行。{level, kind, target, label, needs, covered_by, got, lack, excluded}。"""
    lv_of = scenario_levels(repo.d(SOURCE["内部結合"]), repo.d(SOURCE["外部結合"]))
    its, xts, sts = lv_of["内部結合"], lv_of["外部結合"], _items(repo.d(SOURCE["総合"]))
    real_xts = _items(repo.d(SOURCE["外部結合"]))
    rows: list[dict] = []
    # 内部結合
    screens = {_s(s.get("id")): s for s in _items(repo.d("screens.yaml"))}

    def add(kind, target, label, ends, field, keys, optional=False, data=()):
        cov, unc = _it_cover(its, ends, {_norm_link(k) for k in keys}, field)
        rows.append({"level": "内部結合", "kind": kind, "target": target, "label": label, "covered_by": cov, "unconfirmed": unc,
                     "optional": optional, "data": list(data), "lack": [] if (cov or unc or optional) else ["シナリオ"]})

    for sid, sc in screens.items():
        for n in [_s(x) for x in _list(sc.get("next"))]:
            if n and n != sid and n in screens:
                menu = any(MENU.search(_s(screens[x].get("name"))) for x in (sid, n))
                add("画面の遷移", f"{sid}→{n}", f"{_s(sc.get('name')) or sid}→{_s(screens[n].get('name')) or n}", (sid, n), "screens",
                    {f"{sid}→{n}"}, optional=menu)
    fns = {_s(f.get("id")): f for f in _items(repo.d("functions.yaml"))}
    name = lambda x: _s((fns.get(x) or {}).get("name")) or x
    crud = _crud(repo)
    flows = {_s(bp["id"]): _Flow(bp) for bp in _processes(repo)}
    seen: set[str] = set()

    def fn_row(kind, pre, a, b, data_needed=True):
        target = f"{pre}: {a}→{b}"
        if target in seen:
            return
        seen.add(target)
        data = hands(crud, a, b) if crud else []
        add(kind, target, f"{name(a)}→{name(b)}", (a, b), "fn", {f"{a}→{b}", target}, optional=bool(crud) and data_needed and not data and bool(_writes(crud, a)) and bool(_writes(crud, b)), data=data)

    for pid, fl in flows.items():
        for a, b in fl.links():
            fn_row("業務フローの機能の受け渡し", pid, a, b)
        if not crud:
            continue
        for a, b in fl.same_step():   # 渡すデータのある向きを要る行に。どちらの向きにも無ければ並べた順の 1 行を要らない行に
            if hands(crud, a, b) or (fl.fns_order(a, b) and not hands(crud, b, a)):
                fn_row("同じ手順の機能の受け渡し", pid, a, b)
        for a, b, _e in fl.def_use(crud):
            fn_row("データの受け渡し", pid, a, b)
    if crud:
        for pid, fl in flows.items():
            for nx in [_s(x) for x in _list(fl.bp.get("next_process"))]:
                if nx not in flows:
                    continue
                for la in [f for s in fl.last_fn_steps() for f in fl.fns(s)]:
                    for fb in [f for s in flows[nx].first_fn_steps() for f in flows[nx].fns(s)]:
                        if la != fb:
                            fn_row("業務をまたぐ受け渡し", f"{pid}→{nx}", la, fb)
    # 外部結合
    for itf in _items(repo.d("interfaces.yaml")):
        iid = _s(itf.get("id"))
        hit = [t for t in real_xts if iid in map(_s, _list(t.get("interfaces")))]   # 前の版の IT は本数に数えるが観点には数えない
        got = {_s(p.get("aspect")) for t in hit for p in _list(t.get("patterns")) if isinstance(p, dict) and _filled(p.get("expected"))}
        needs = needs_of(itf)
        rows.append({"level": "外部結合", "kind": "外部 IF", "target": iid, "label": _s(itf.get("name")) or iid, "needs": needs,
                     "covered_by": [_s(t.get("id")) for t in hit], "got": sorted(got), "lack": [a for a in needs if a not in got]})
    # 総合（業務の手順を steps で通すパターンだけを数える。業務と終わりの ID を並べただけでは数えない）
    proc_of = _step_process(repo)
    for bp in _processes(repo):
        if not _uses_system(bp):
            continue
        pid = _s(bp["id"])
        hit = [t for t in sts if pid in map(_s, _list(t.get("processes"))) and any(pid in _touched(p, proc_of) for p in _st_patterns(t))]
        rows.append({"level": "総合", "kind": "業務フロー", "target": pid, "label": _s(bp.get("name")) or pid,
                     "covered_by": [_s(t.get("id")) for t in hit]})
        for oc in [o for o in _list(bp.get("outcomes")) if isinstance(o, dict) and _s(o.get("id"))]:
            key = f"{pid}#{_s(oc['id'])}"
            cov = [f"{_s(t.get('id'))} {_s(p.get('id'))}".strip() for t in sts for p in _st_patterns(t)
                   if key in map(_s, _list(p.get("outcomes"))) and pid in _touched(p, proc_of)]
            rows.append({"level": "総合", "kind": "業務フローの終わり", "target": key,
                         "label": f"{_s(bp.get('name')) or pid}の「{_s(oc.get('result')) or _s(oc['id'])}」", "covered_by": cov})
    for lb in dict.fromkeys(_s(v.get("label")) for v in _viewpoints(repo)):   # 同じ名前の観点（要件ごとに分けた行）は 1 行
        cov = [_s(t.get("id")) for t in sts if lb in map(_s, _list(t.get("viewpoints")))
               and any(_filled(s.get("expected")) for p in _st_patterns(t) for s in _list(p.get("steps")) if isinstance(s, dict))]
        rows.append({"level": "総合", "kind": "総合テストの観点", "target": ST_ROW.format(lb), "label": lb, "covered_by": cov})
    # 外す行
    for lv in LEVELS:
        ex = _exclusions(repo, lv)
        for r in [r for r in rows if r["level"] == lv]:
            r.setdefault("lack", [] if r["covered_by"] else ["シナリオ"])
            reason = ex.get(r["target"])
            r["excluded"] = reason or ""
            for a in list(r["lack"]):
                if ex.get(f"{r['target']}#{a}"):
                    r["lack"].remove(a)
                    r.setdefault("excluded_aspects", {})[a] = ex[f"{r['target']}#{a}"]
            if r["level"] == "外部結合" and not r["covered_by"]:
                r["lack"] = ["シナリオ"]
    return rows


def _st_patterns(t: dict) -> list[dict]:
    pats = [p for p in _list(t.get("patterns")) if isinstance(p, dict)]
    return pats or [t]


def _step_process(repo) -> dict[str, str]:
    """業務フローの手順の ID → 業務フローの ID。"""
    return {_s(s.get("id")): _s(bp["id"]) for bp in _processes(repo) for s in _list(bp.get("flow")) if isinstance(s, dict) and s.get("id")}


def _flows_of(p: dict) -> set[str]:
    return {_s(s.get("flow")) for s in _list(p.get("steps")) if isinstance(s, dict) and _s(s.get("flow"))}


def _touched(p: dict, proc_of: dict[str, str]) -> set[str]:
    """パターンの手順（steps の flow）が通る業務フロー。"""
    return {proc_of[f] for f in _flows_of(p) if f in proc_of}


def branches(repo) -> list[dict]:
    """総合: 業務フローの分岐（判断の手順の branch）1 本ごとに、通すパターンがあるか。分岐は求めない（中間の判断 1。情報で数える）。
    通すとは、パターンの手順が分岐の行き先の手順を通るか、判断の手順を通って行き先の終わりに行き着くこと。"""
    sts = _items(repo.d(SOURCE["総合"]))
    if not sts:
        return []
    pats = [p for t in sts for p in _st_patterns(t)]
    ex = _exclusions(repo, "総合")
    out = []
    for bp in _processes(repo):
        pid = _s(bp["id"])
        if not _uses_system(bp) or pid in ex:
            continue
        fl = _Flow(bp)
        ends = {sid: _s(s.get("outcome")) for sid, s in fl.ids.items() if _s(s.get("outcome"))}
        ocs = {_s(o.get("id")) for o in _list(bp.get("outcomes")) if isinstance(o, dict)}
        for sid, s in fl.ids.items():
            for br in [b for b in _list(s.get("branch")) if isinstance(b, dict)]:
                to = fl.full(br.get("to"))
                oc = ends.get(to) if to else (_s(br.get("to")) if _s(br.get("to")) in ocs else "")
                taken = any((to and to in _flows_of(p)) or (oc and sid in _flows_of(p) and f"{pid}#{oc}" in map(_s, _list(p.get("outcomes"))))
                            for p in pats)
                out.append({"process": pid, "name": _s(bp.get("name")) or pid, "step": sid, "when": _s(br.get("when")), "taken": bool(taken)})
    return out


RAN_KEYS = ("with", "date", "result", "by", "note")   # 回した記録 ran の 1 行に書いてよいキー
RAN_WITH = (MOCK, REAL)       # 外部結合のパターンを回した相手（ran の with）
RAN_RESULT = ("合格", "不合格")
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _day(v):
    """回した日（引用符の無い日付は date 型、引用符つきは文字で来る）。実在しない日・形の違う日・時刻つきは None。"""
    if isinstance(v, datetime.datetime):   # 引用符の無い時刻つき（2027-09-10 10:00:00）。date と比べられないので行の誤りにする
        return None
    if isinstance(v, datetime.date):
        return v
    try:
        return datetime.date.fromisoformat(_s(v)) if DATE.match(_s(v)) else None
    except ValueError:
        return None


def ran_problems(ran) -> list[str]:
    """回した記録（書いた順の並び）の誤り。行ごとに 知らないキー・値・日付と結果の欠け・実在しない日付・前の行より戻る日付。
    「ran の N 行目」を頭に付ける（N は ran の並びの何番目か）。"""
    out, prev = [], None
    for i, rec in enumerate(_list(ran), 1):
        at = f"ran の {i} 行目"
        if not isinstance(rec, dict):
            out.append(f"{at}が {{with, date, result}} の形でない（{_s(rec)}）")
            continue
        out += [f"{at}の知らないキー「{k}」（書けるのは {'・'.join(RAN_KEYS)}）" for k in rec if k not in RAN_KEYS]
        if _s(rec.get("with")) not in RAN_WITH:
            out.append(f"{at}の with「{_s(rec.get('with'))}」は {'・'.join(RAN_WITH)} のどれでもない")
        if _s(rec.get("result")) not in RAN_RESULT:
            out.append(f"{at}の result「{_s(rec.get('result'))}」は {'・'.join(RAN_RESULT)} のどれでもない（結果の無い記録は書かない）")
        day = _day(rec.get("date"))
        if isinstance(rec.get("date"), datetime.datetime):
            out.append(f"{at}の date「{_s(rec.get('date'))}」に時刻がある（回した日だけを YYYY-MM-DD で書く）")
        elif day is None:
            out.append(f"{at}の date（回した日付）「{_s(rec.get('date'))}」が無いか、実在する YYYY-MM-DD でない")
        if day is not None and prev is not None and day < prev:
            out.append(f"{at}の date {day} が前の行の {prev} より戻る（記録は回した順に下へ足す）")
        prev = day or prev
    return out


def run_state(p: dict) -> str:
    """外部結合のパターン 1 つの状態: 済み・不合格・記録の不足・未実施。
    回した記録は書いた順の並びで、いちばん下の本物の記録が今の状態（同じ日に何度も回すので日付で並べ替えない）。
    どの行かに誤り（ran_problems）があれば済みに数えず「記録の不足」。模擬で回した分は済みに数えない。"""
    rows = _list(p.get("ran"))
    real = [r for r in rows if isinstance(r, dict) and _s(r.get("with")) == REAL]
    if not real:
        return "未実施"
    if ran_problems(rows):
        return "記録の不足"
    return "済み" if _s(real[-1].get("result")) == "合格" else "不合格"


def env_problems(t: dict, doc) -> list[str]:
    """本物の記録の裏付け: シナリオの通す外部 IF の環境（partners の environment）が、全部本物の環境と書いてあるか。
    模擬・未定・ほかの語の外部 IF が 1 本でもあれば、その記録は本物で済んだことにしない。"""
    rows = [x for x in _list(doc.get("partners") if isinstance(doc, dict) else None) if isinstance(x, dict)]
    partners, twice = {_s(x.get("interface")): x for x in rows}, twice_partners(doc)
    iids = [_s(x) for x in _filled(t.get("interfaces"))]
    if not iids:
        return ["通す外部 IF（interfaces）が無い"]
    envs = {i: _s((partners.get(i) or {}).get("environment")) for i in iids}
    return [f"{i} の環境の行が {twice[i]} 行" if i in twice else f"{i} の環境が「{e or '未定'}」" for i, e in envs.items() if i in twice or e not in REAL_ENVS]


def twice_partners(doc) -> dict[str, int]:
    """環境の行（partners）が 2 行以上ある外部 IF と、その行の数。どちらが正か決まらない。"""
    ids = [_s(x.get("interface")) for x in _list(doc.get("partners") if isinstance(doc, dict) else None) if isinstance(x, dict)]
    return {i: ids.count(i) for i in dict.fromkeys(ids) if i and ids.count(i) > 1}


def _has_real(p: dict) -> bool:
    return any(isinstance(r, dict) and _s(r.get("with")) == REAL for r in _list(p.get("ran")))


def _runs(repo) -> list[tuple[dict, dict, str]]:
    """外部結合の（シナリオ, パターン, 状態）。本物の記録があっても、環境が本物と書いていなければ「記録の不足」。"""
    doc = repo.d(SOURCE["外部結合"])
    out = []
    for t in scenario_levels(repo.d(SOURCE["内部結合"]), doc)["外部結合"]:   # 前の版の形の案件では、外部結合に数えた結合テストの ran も実績に数える
        for p in [p for p in _list(t.get("patterns")) if isinstance(p, dict)]:
            st = run_state(p)
            if doc and _has_real(p) and env_problems(t, doc):   # 前の版の形（外部結合の原本が無い）には、環境を書く所が無い
                st = "記録の不足"
            out.append((t, p, st))
    return out


def run_states(repo) -> dict[str, list[str]]:
    """外部結合のパターンを状態ごとに（{状態: [XT-01 P1, …]}）。"""
    out: dict[str, list[str]] = {k: [] for k in ("済み", "不合格", "記録の不足", "未実施")}
    for t, p, st in _runs(repo):
        out[st].append(f"{_s(t.get('id'))} {_s(p.get('id'))}".strip())
    return out


def mock_state(p: dict) -> str:
    """本物でまだのパターンを、相手の模擬で回した状態。いちばん下の記録が今の状態（run_state と同じ読み方）。"""
    rows = _list(p.get("ran"))
    if not rows:
        return "模擬でもまだ"
    if ran_problems(rows):
        return "記録が読めない"
    return "模擬で合格" if _s(rows[-1].get("result")) == "合格" else "模擬で不合格"


def mock_counts(repo) -> dict[str, int]:
    """未実施（本物でまだ）の内訳。はじめの 4 つを足すと未実施の数になる。模擬だけと決めた分も未実施から引かない。"""
    import partner_mock
    n = dict.fromkeys(("模擬で合格", "模擬で不合格", "記録が読めない", "模擬でもまだ", "模擬だけと決めた", "仮の値のある模擬で合格"), 0)
    kari = {p["id"] for p in partner_mock.plan(_items(repo.d("interfaces.yaml"))) if p["assumed"]}
    for t, p, st in _runs(repo):
        if st != "未実施":
            continue
        m = mock_state(p)
        n[m] += 1
        n["模擬だけと決めた"] += reason_ok(p.get("mock_only"))
        n["仮の値のある模擬で合格"] += m == "模擬で合格" and bool(kari & {_s(x) for x in _list(t.get("interfaces"))})
    return n


def _mock_line(repo) -> str:
    """未実施の内訳の文。模擬の記録も、模擬だけの決めも無ければ空。"""
    n = mock_counts(repo)
    if not (n["模擬で合格"] or n["模擬で不合格"] or n["模擬だけと決めた"]):
        return ""
    kari = f"。模擬で合格のうち、仮に置いた値のある外部 IF を通る {n['仮の値のある模擬で合格']} 本は、値が決まったら回し直す" if n["仮の値のある模擬で合格"] else ""
    return ("。未実施の内訳: " + "・".join(f"{k} {n[k]} 本" for k in ("模擬で合格", "模擬で不合格", "記録が読めない", "模擬でもまだ"))
            + f"（うち模擬だけと決めた {n['模擬だけと決めた']} 本）{kari}")


def not_run(repo) -> list[str]:
    """外部結合: 相手（本物）と回した記録の無いパターン。"""
    return run_states(repo)["未実施"]


def run_line(repo) -> str:
    n = run_states(repo)
    return (f"外部結合 未実施 {len(n['未実施'])} 本・不合格 {len(n['不合格'])} 本・記録の不足 {len(n['記録の不足'])} 本"
            "（相手〈本物〉と回した記録で数える。記録は書いた順で、いちばん下の本物の記録が今の状態。どの行かに日付・結果の欠けや誤りがあれば済みに数えない。模擬で回した分は済みに数えない）" + _mock_line(repo))


def _not_needed(repo, level: str) -> list[dict]:
    doc = repo.d(SOURCE[level])
    return [x for x in _list(doc.get("not_needed") if isinstance(doc, dict) else None) if isinstance(x, dict)]


def _exclusions(repo, level: str) -> dict[str, str]:
    """理由になっている理由のある行だけを外す（「なし」「-」・短すぎる文は外さない）。"""
    return {_s(x.get("target")): _s(x.get("reason")) for x in _not_needed(repo, level) if _s(x.get("target")) and reason_ok(x.get("reason"))}


# ---------------------------------------------------------------- 検査（spec_check から呼ぶ）
def check(repo, release: str | None = None) -> list[tuple[str, str, str, str]]:
    """[(level, code, where, msg)]。設計の機能（functions.yaml）がまだ無い案件は見ない（main は「見ていない」と出す）。"""
    if not _items(repo.d("functions.yaml")):
        return []
    out: list[tuple[str, str, str, str]] = []
    rows = derive(repo)
    for lv in LEVELS:
        code, where = CODE[lv], repo.dp(SOURCE[lv])
        mine = [r for r in rows if r["level"] == lv]
        for x in _not_needed(repo, lv):
            tg, why = _s(x.get("target")), _s(x.get("reason"))
            if tg and not why:
                out.append(("warn", code, where, f"not_needed の {tg} に外す理由が無い（理由の無い行は外さない）"))
            elif tg and not reason_ok(why):
                out.append(("warn", code, where, f"not_needed の {tg} の外す理由「{why}」は理由になっていない"
                                                 f"（「なし」「-」や {REASON_MIN} 字未満は外さない。なぜ要らないかと、根拠の決定・問合せの番号を書く）"))
        if not mine:
            continue
        if not repo.design.get(SOURCE[lv]):
            lacks = [r for r in mine if not r["excluded"] and not r.get("optional")]
            moved = scenario_levels(repo.d(SOURCE["内部結合"]), repo.d(SOURCE["外部結合"]))["moved"] if lv == "外部結合" else []
            old = (f"。前の版の形として、外部 IF を通る結合テスト {len(moved)} 本（{'・'.join(i for i, _ in moved)}）を"
                   f"外部結合に数えた（仕様書・WBS・実績の本数だけ。観点が足りたことには数えない）。"
                   f"docs/02-design/06-tests/{SOURCE[lv]} へ ran ごと移す（観点 aspect と相手と環境 partners を足し、level を消す）") if moved else ""
            if moved and not lacks:
                out.append(("warn", code, where, f"{lv}テストの原本（{SOURCE[lv]}）が無い" + old))
            if lacks:
                msg = (f"{lv}テストの原本（{SOURCE[lv]}）が無い。設計から{lv}のシナリオが {len(lacks)} 行要る"
                       "（uv run python tools/level_cover.py --gaps で一覧）" + old)
                if not _listed(repo, SOURCE[lv]):   # 一覧に載る前は meta.renders_to を書けない（M2）。載ったら止める
                    out.append(("info", code, where, msg + "。成果物の一覧（documents.yaml の layout）にまだ載っていないので、設計の承認では止めない"))
                else:
                    out.append(("warn", code, where, msg))
            continue
        for r in mine:
            if r["excluded"]:
                out.append(("info", code, where, f"{r['target']} を外した（{r['excluded']}）"))
                continue
            for a, why in (r.get("excluded_aspects") or {}).items():
                out.append(("info", code, where, f"{r['target']}#{a} を外した（{why}）"))
            if r.get("optional"):
                why = "メニューの画面との行き来（画面の単体の試験で見る）" if r["kind"] == "画面の遷移" else "CRUD で渡す業務のデータが無い"
                out.append(("info", code, where, f"内部結合: {r['kind']}「{r['label']}」（{r['target']}）は要らない行（{why}）"))
                continue
            if r.get("unconfirmed") and not r["covered_by"]:
                out.append(("warn", f"{code}.未確認", where,
                            f"内部結合: {r['kind']}「{r['label']}」（{r['target']}）は {'・'.join(r['unconfirmed'])} が両方を含むが、通るかは未確認"
                            f"（そのシナリオのパターンの links に「{r['target'].split(': ')[-1]}」を書く）"))
                continue
            if "シナリオ" in r["lack"]:
                out.append(("warn", code, where, _lack_msg(r)))
                continue
            for a in r["lack"]:
                out.append(("warn", code, where, (f"外部結合: 外部 IF「{r['label']}」の {r['target']}#{a} を確かめるパターンが無い"
                                                  f"（{EXT_WHY.get(a, '')}。{'・'.join(r['covered_by'])} のパターンの aspect に「{a}」を足す）")))
    out += _check_internal(repo)
    out += _check_external(repo)
    out += _check_system(repo)
    out += check_tags(repo)
    return out


def _listed(repo, name: str) -> bool:
    """成果物の一覧の layout に原本が載っているか。一覧が layout を持たない（試しの材料など）ときは載っているとみなす。"""
    if not (getattr(repo, "catalog", None) or {}).get("layout"):
        return True
    return repo.expected_dir("docs/02-design", name) is not None


def _lack_msg(r: dict) -> str:
    lv = r["level"]
    if lv == "内部結合":
        return (f"内部結合: {r['kind']}「{r['label']}」（{r['target']}）を確かめる内部結合テストのシナリオが無い"
                "（integration-tests.yaml に、両方を通るシナリオを足してパターンの links に書くか、not_needed に理由を書く）")
    if lv == "外部結合":
        return (f"外部結合: 外部 IF「{r['label']}」（{r['target']}）の外部結合のシナリオが無い"
                f"（external-tests.yaml に足す。要る観点: {'・'.join(r.get('needs') or [])}）")
    if r["kind"] == "業務フロー":
        return (f"総合: 業務フロー「{r['label']}」（{r['target']}）を通す総合テストのシナリオが無い"
                "（system-tests.yaml の processes に書き、パターンの steps の flow でその業務の手順を通す）")
    if r["kind"] == "業務フローの終わり":
        return f"総合: 業務フロー{r['label']}（{r['target']}）に行き着く総合テストのパターンが無い（パターンの outcomes と、その業務の手順の steps）"
    return f"総合: 総合テストの観点「{r['label']}」を確かめる総合テストのシナリオが無い（シナリオの viewpoints に観点の名前を書く）"


def _dup_expected(tid: str, pats: list[tuple[str, str]], code: str, where: str) -> list[tuple[str, str, str, str]]:
    """同じシナリオの中で、違うパターンに同じ期待値を写したもの。pats は (パターンの名前, 期待値の文)。"""
    by: dict[str, list[str]] = {}
    for name, exp in pats:
        if exp:
            by.setdefault(exp, []).append(name)
    return [("warn", code, where, f"{tid} のパターン「{'」「'.join(names)}」が同じ期待値「{exp[:40]}」（観点ごとに、確かめる値を書く）")
            for exp, names in by.items() if len(names) > 1]


def _check_internal(repo) -> list[tuple[str, str, str, str]]:
    """IT の links の両端が、その IT の screens・fn に書いてあるか。"""
    out = []
    where = repo.dp(SOURCE["内部結合"])
    lv_of = scenario_levels(repo.d(SOURCE["内部結合"]), repo.d(SOURCE["外部結合"]))
    for e in lv_of["errors"]:
        out.append(("error", "LV1", where, e))
    if lv_of["mock"]:
        ids = "・".join(i for i, _ in lv_of["mock"])
        out.append(("info", "LV1.模擬", where, f"外部 IF（interfaces）を持つ結合テスト {len(lv_of['mock'])} 本（{ids}）を内部結合に数えた。"
                                          f"模擬でつなぐ内部結合なら、このままでよい。相手〈本物〉とつなぐなら {SOURCE['外部結合']} へ ran ごと移す"))
    for t in lv_of["内部結合"]:
        tid = _s(t.get("id"))
        have = {_s(x) for k in ("screens", "fn") for x in _list(t.get(k))}
        for ln in sorted(_it_links(t)):
            ends = [x for x in re.split(r"[:→]", ln) if x]
            ends = ends[-2:] if len(ends) >= 2 else ends
            miss = [x for x in ends if x not in have]
            if len(ends) != 2:
                out.append(("warn", "LV1", where, f"{tid} の links「{ln}」は「SC-01→SC-02」「FN-001→FN-003」の形でない"))
            elif miss:
                out.append(("warn", "LV1", where, f"{tid} の links「{ln}」の {'・'.join(miss)} が {tid} の screens・fn に無い（数えない）"))
    return out


def _check_external(repo) -> list[tuple[str, str, str, str]]:
    doc = repo.d(SOURCE["外部結合"])
    if not doc:
        return []
    where, out = repo.dp(SOURCE["外部結合"]), []
    ifs = {_s(i.get("id")): i for i in _items(repo.d("interfaces.yaml"))}
    for iid, n in twice_partners(doc).items():
        out.append(("error", "LV2", where, f"外部結合: {iid} の相手と環境（partners）が {n} 行ある。どちらが正か決まらないので、1 行にする（直すまで、本物で回した記録も済みに数えない）"))
    for t in _items(doc):
        tid = _s(t.get("id"))
        for i in [_s(x) for x in _list(t.get("interfaces"))]:
            if i not in ifs:
                out.append(("error", "LV2", where, f"{tid} が通す外部 IF {i} が外部 IF 一覧に無い"))
        pats = [p for p in _list(t.get("patterns")) if isinstance(p, dict)]
        if not pats:
            out.append(("error", "LV2", where, f"{tid} にパターンが無い"))
        import test_trace as TT
        for p in pats:
            a, pname = _s(p.get("aspect")), _s(p.get("name")) or _s(p.get("id"))
            if a and a not in EXT_ASPECTS:
                out.append(("error", "LV2", where, f"{tid} のパターン「{pname}」の観点「{a}」は外部結合の観点に無い"
                                                   f"（{'・'.join(EXT_ASPECTS)}）"))
            if not _filled(p.get("expected")):
                out.append(("error", "LV2", where, f"{tid} のパターン「{pname}」に期待値が無い"))
            for x in _vague(p.get("expected")):
                out.append(("warn", "LV2", where, f"{tid} のパターン「{pname}」の期待値「{x}」が具体的でない"
                                                  "（相手の取込の件数・ファイルの中身・画面の表示・データの状態を値で書く）"))
            for x in ran_problems(p.get("ran")):
                out.append(("error", "LV2", where, f"{tid} のパターン「{pname}」の {x}"))
            envs = env_problems(t, doc) if _has_real(p) else []
            if envs:
                out.append(("error", "LV2", where, f"{tid} のパターン「{pname}」に本物で回した記録があるのに、{'・'.join(envs)}"
                                                   f"（partners の environment に回した環境〈{'・'.join(REAL_ENVS)}〉を書くか、模擬で回したなら with を模擬に直す。直すまで済みに数えない）"))
            if "mock_only" in p and not reason_ok(p.get("mock_only")):
                out.append(("warn", "LV2", where, f"{tid} のパターン「{pname}」の mock_only（模擬だけで確かめる理由）「{_s(p.get('mock_only'))}」が理由になっていない"
                                                  f"（{REASON_MIN} 字以上で、なぜ本物の相手で回せないかと、根拠の決定・問合せの番号を書く）"))
            if not _filled(p.get("steps")) and not _filled(p.get("input")):
                out.append(("warn", "LV2", where, f"{tid} のパターン「{pname}」に手順も入力も無い"))
            pre = _text([t.get("precondition"), p.get("precondition")])
            if not pre:
                out.append(("warn", "LV2", where, f"{tid} のパターン「{pname}」に前提のデータが無い（シナリオか パターンの precondition）"))
            elif not TT.CONCRETE.search(pre):
                out.append(("warn", "LV2", where, f"{tid} のパターン「{pname}」の前提のデータ「{pre[:40]}」が具体的でない（架空のデータの名前・件数・値で書く）"))
        out += _dup_expected(tid, [(_s(p.get("name")) or _s(p.get("id")), _text(_filled(p.get("expected")))) for p in pats], "LV2", where)
    left = run_states(repo)["未実施"]
    if left and any(_list(p.get("ran")) for t in _items(doc) for p in _list(t.get("patterns")) if isinstance(p, dict)):   # 回し始めてから言う
        out.append(("info", "LV2", where, f"外部結合: 本物の相手でまだ回していないパターンが {len(left)} 本{_mock_line(repo)}"
                                          "（模擬で通っても本物の相手で確かめたことにはならない）"))
    partners = {_s(x.get("interface")): x for x in _list(doc.get("partners")) if isinstance(x, dict)}
    excluded = _exclusions(repo, "外部結合")
    for iid, itf in ifs.items():
        if iid in excluded:
            continue
        pt = partners.get(iid)
        if not pt or not _s(pt.get("environment")):
            out.append(("warn", "LV2", where, f"外部結合: {iid}（{_s(itf.get('name'))}）の相手と環境（partners の environment・window・schedule）が決まっていない"))
            continue
        env = _s(pt.get("environment"))
        if env not in ENVIRONMENTS:
            out.append(("warn", "LV2", where, f"外部結合: {iid} の環境「{env}」は {'・'.join(ENVIRONMENTS)} のどれでもない"))
        for key, label in PARTNER_FIELDS[1:]:
            v = _s(pt.get(key))
            if not v:
                out.append(("warn", "LV2", where, f"外部結合: {iid} の{label}（partners の {key}）が決まっていない"))
            elif UNDECIDED.search(v) and not re.search(id_shapes.of("INQ"), v):
                out.append(("warn", "LV2", where, f"外部結合: {iid} の{label}「{v}」が未定のまま。相手に聞く問合せの番号（INQ-NNN）を書く"))
        if env == "模擬" and not reason_ok(pt.get("reason")):
            out.append(("warn", "LV2", where, f"外部結合: {iid} を模擬でつなぐ理由（reason）が無いか、理由になっていない（「{_s(pt.get('reason'))}」）"
                                              "（模擬は相手が環境を出せないときだけ。相手の仕様の写しで作る）"))
    return out


def _check_system(repo) -> list[tuple[str, str, str, str]]:
    doc = repo.d(SOURCE["総合"])
    if not doc:
        return []
    where, out = repo.dp(SOURCE["総合"]), []
    procs = {_s(p["id"]): p for p in _processes(repo)}
    proc_of = _step_process(repo)
    outcomes = {f"{pid}#{_s(o.get('id'))}" for pid, p in procs.items() for o in _list(p.get("outcomes")) if isinstance(o, dict)}
    labels = {_s(v.get("label")) for v in _viewpoints(repo)}
    for t in _items(doc):
        tid = _s(t.get("id"))
        for b in [_s(x) for x in _list(t.get("processes"))]:
            if b not in procs:
                out.append(("error", "LV3", where, f"{tid} が通す業務フロー {b} が業務要件に無い"))
        for lb in [_s(x) for x in _list(t.get("viewpoints"))]:
            if labels and lb not in labels:
                out.append(("warn", "LV3", where, f"{tid} の観点「{lb}」が総合テストの観点表（test-plan.yaml の viewpoints の label）に無い"))
        dup = []
        for p in _st_patterns(t):
            pname = _s(p.get("name")) or _s(p.get("id")) or tid
            ocs = [_s(x) for x in _list(p.get("outcomes"))]
            for o in ocs:
                if o not in outcomes:
                    out.append(("error", "LV3", where, f"{tid} の「{pname}」の終わり {o} が業務フローの outcomes に無い"))
                elif o.split("#")[0] not in _touched(p, proc_of):
                    out.append(("warn", "LV3", where, f"{tid} の「{pname}」は終わり {o} を挙げるのに、{o.split('#')[0]} の手順を 1 つも通らない"
                                                      "（steps の flow にその業務の手順を書く。通らない終わりは数えない）"))
            by_proc: dict[str, list[str]] = {}
            for o in ocs:
                by_proc.setdefault(o.split("#")[0], []).append(o)
            for b, os_ in by_proc.items():
                if len(os_) > 1:
                    out.append(("error", "LV3", where, f"{tid} の「{pname}」に、同じ業務 {b} の終わりが {len(os_)} つある（{'・'.join(os_)}）。"
                                                       "1 回の通しで行き着く業務の終わりは業務ごとに 1 つ（パターンを分ける）"))
            sts = [s for s in _list(p.get("steps")) if isinstance(s, dict)]
            if not sts:
                out.append(("error", "LV3", where, f"{tid} の「{pname}」に手順（steps）が無い"))
            for s in sts:
                f = _s(s.get("flow"))
                if f and f not in proc_of:
                    out.append(("error", "LV3", where, f"{tid} の「{pname}」の手順が指す業務フローの手順 {f} が無い"))
                if not _s(s.get("step")):
                    out.append(("warn", "LV3", where, f"{tid} の「{pname}」の手順（{f or '業務の手順なし'}）に操作の文（step）が無い"))
                if not _filled(s.get("expected")):
                    out.append(("warn", "LV3", where, f"{tid} の「{pname}」の手順「{_s(s.get('step'))}」に期待値が無い"))
                for x in _vague(s.get("expected")):
                    out.append(("warn", "LV3", where, f"{tid} の「{pname}」の手順「{_s(s.get('step'))}」の期待値「{x}」が具体的でない"
                                                      "（画面の表示・データの状態・件数を値で書く）"))
            dup.append((pname, _text([_filled(s.get("expected")) for s in sts])))
        out += _dup_expected(tid, dup, "LV3", where)
    for b in branches(repo):
        if not b["taken"]:
            out.append(("info", "LV3", where, f"総合: 業務フロー「{b['name']}」（{b['process']}）の分岐 {b['step']}「{b['when']}」を通すパターンが無い"
                                              "（分岐は求めない。情報）"))
    return out


def check_tags(repo) -> list[tuple[str, str, str, str]]:
    """LV4 Gherkin の段のタグと、仕様の scenarios の段の食い違い。"""
    if not repo.features:
        return []
    import spec_check
    out: list[tuple[str, str, str, str]] = []
    level_of: dict[str, tuple[str, str]] = {}
    for rel, name, tags, _ in spec_check.parse_features(repo, spec_check.Report()):
        lvs = sorted({TAG_LEVEL[t] for t in tags if t in TAG_LEVEL}, key=LEVELS.index)
        if len(lvs) > 1:
            out.append(("error", "LV4", rel, f"シナリオ「{name}」に段のタグが 2 つある（{'・'.join(TAG[x] for x in lvs)}。1 つにする）"))
        level_of[name] = (lvs[0] if lvs else DEFAULT_LEVEL, rel)
    listed: dict[str, set[str]] = {lv: set() for lv in LEVELS}
    for lv in LEVELS:
        where = repo.dp(SOURCE[lv])
        for t in _items(repo.d(SOURCE[lv])):
            for name in [_s(x) for x in _list(t.get("scenarios"))]:
                listed[lv].add(name)
                if name not in level_of:
                    out.append(("warn", "LV4", where, f"{_s(t.get('id'))} の受け入れのシナリオ「{name}」が specs/features に無い"))
                    continue
                got, rel = level_of[name]
                if got != lv:
                    tag = TAG[got] if got != DEFAULT_LEVEL else "なし（内部結合）"
                    out.append(("error", "LV4", rel, (f"{_s(t.get('id'))}（{lv}）が指すシナリオ「{name}」の段のタグが {tag}"
                                                      f"（{TAG[lv] if lv != DEFAULT_LEVEL else '@外部結合・@総合 を外す'}）")))
    for name, (lv, rel) in level_of.items():
        if lv != DEFAULT_LEVEL and name not in listed[lv]:
            out.append(("warn", "LV4", rel, f"シナリオ「{name}」は {TAG[lv]} なのに、{lv}テストの仕様（{PREFIX[lv]}）のどの scenarios にも無い"))
    return out


# ---------------------------------------------------------------- 人が読む表
SAID = "つなぎを申告した（手順との照合はしていない）"   # links・aspect・outcomes は書いた人の申告。手順と照らしてはいない
COUNT_COLS = ("要る行", SAID, "両方を含むが通るかは未確認", "足りない", "外した", "要らない（情報）")


def tally(rows: list[dict], lv: str) -> dict[str, int]:
    mine = [r for r in rows if r["level"] == lv]
    req = [r for r in mine if not r.get("optional")]
    live = [r for r in req if not r["excluded"]]
    return {"要る行": len(req),
            SAID: sum(1 for r in live if r["covered_by"] and not r["lack"]),
            "両方を含むが通るかは未確認": sum(1 for r in live if not r["covered_by"] and r.get("unconfirmed")),
            "足りない": sum(1 for r in live if r["lack"]),
            "外した": sum(1 for r in req if r["excluded"]) + sum(len(r.get("excluded_aspects") or {}) for r in live),
            "要らない（情報）": sum(1 for r in mine if r.get("optional"))}


def counts(rows: list[dict], repo=None) -> str:
    lines = ["| 段 | " + " | ".join(COUNT_COLS) + " |", "|---|" + "---|" * len(COUNT_COLS)]
    for lv in LEVELS:
        n = tally(rows, lv)
        lines.append(f"| {lv} | " + " | ".join(str(n[c]) for c in COUNT_COLS) + " |")
    if repo is not None:
        lines += ["", run_line(repo)]
        br = [b for b in branches(repo) if not b["taken"]]
        lines.append(f"通っていない分岐（情報）: {len(br)} 本（総合。分岐は求めない）")
    return "\n".join(lines)


def markdown(rows: list[dict], gaps_only: bool = False) -> str:
    lines = ["| 段 | 区分 | 対象 | ID | 確かめるシナリオ | 足りないもの |", "|---|---|---|---|---|---|"]
    for r in rows:
        ex = "".join(f"・観点「{a}」は外した（{w}）" for a, w in (r.get("excluded_aspects") or {}).items())
        if r["excluded"]:
            lack = f"外した（{r['excluded']}）"
        elif r.get("optional") and not r["covered_by"]:
            lack = "要らない（情報）"
        elif not r["covered_by"] and r.get("unconfirmed"):
            lack = "通るかは未確認（links に無い）"
        elif "シナリオ" in r["lack"]:
            lack = "シナリオが無い"
        else:
            lack = "・".join(f"観点「{a}」" for a in r["lack"]) or "なし"
        if gaps_only and (lack in ("なし", "要らない（情報）") or r["excluded"]):
            continue
        cov = "・".join(r["covered_by"]) or ("・".join(r.get("unconfirmed") or []) + "（未確認）" if r.get("unconfirmed") else "—")
        lines.append(f"| {r['level']} | {r['kind']} | {r['label']} | {r['target']} | {cov} | {lack}{ex} |")
    return "\n".join(lines)


def _frozen_before_levels(root: pathlib.Path) -> str | None:
    """最後の spec/vN に段の原本（外部結合・総合）が 1 つも無ければ、その tag の名前（この検査の前の作り方で凍結した仕様）。"""
    import subprocess
    tag = subprocess.run(["git", "-C", str(root), "tag", "--list", "spec/v*", "--sort=-v:refname"], capture_output=True, text=True)
    name = (tag.stdout.split() or [None])[0] if tag.returncode == 0 else None
    if not name:
        return None
    tree = subprocess.run(["git", "-C", str(root), "ls-tree", "-r", "-z", "--name-only", name, "docs/02-design"], capture_output=True, text=True)
    files = {pathlib.PurePosixPath(x).name for x in tree.stdout.split("\0")}
    return None if files & {SOURCE["外部結合"], SOURCE["総合"]} else name


def main(argv=None) -> int:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import spec_check as SC
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".")
    ap.add_argument("--gaps", action="store_true", help="足りない行だけ出す")
    ap.add_argument("--counts", action="store_true", help="段ごとの数だけ出す")
    ap.add_argument("--check", action="store_true", help="LV1〜LV4 の検査だけ出す")
    ap.add_argument("--release", choices=["spec"])
    ap.add_argument("--build", action="store_true", help="build の入口。凍結した仕様の作り方で重さを決める（--check と使う）")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    rep = SC.Report()
    repo = SC.Repo(root, rep)
    has_fn = bool(_items(repo.d("functions.yaml")))
    res = check(repo, a.release) if a.check else []
    rows = derive(repo) if not a.check else []
    broken = [i for i in rep.items if i["code"] == "Y1"]
    if broken:
        for i in broken:
            print(f"読めない {i['where']}: {i['msg']}")
        print(f"level_cover: 原本 {len(broken)} 件が読めないので、段の網羅を数えられない（直してから回す）")
        return 1
    if not has_fn:
        print("level_cover: 設計の機能の一覧（docs/02-design/01-functions/functions.yaml）が無いので、段の網羅は見ていない")
        return 0
    if a.check:
        import check_levels
        release = a.release
        if a.build:
            old = _frozen_before_levels(root)
            release = None if old else "spec"
            if old:
                print(f"凍結した仕様 {old} は段の原本（外部結合・総合）の前に凍結した。build は止めない。"
                      "下の数を build の報告に書き、次の仕様の改訂で段の原本を足す")
        res = check_levels.grade_results(check(repo, release), release, repo.root)
        for lv, c, w, m in res:
            print(f"{ {'error': 'エラー', 'warn': '警告', 'info': '情報'}[lv]} {c} {w}: {m}")
        print(f"level_cover: エラー {sum(1 for r in res if r[0] == 'error')} 件 / 警告 {sum(1 for r in res if r[0] == 'warn')} 件")
        return 1 if any(r[0] == "error" for r in res) else 0
    print(counts(rows, repo) if a.counts else markdown(rows, a.gaps))
    return 0


if __name__ == "__main__":
    sys.exit(main())
