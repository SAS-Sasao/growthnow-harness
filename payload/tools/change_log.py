#!/usr/bin/env python3
"""change_log — 変更管理台帳（DOC-P18。原本は docs/00-project/changes.yaml）。管理の台帳の設計 2026-12-24 の 2 章。

  uv run python tools/change_log.py add --title 件名 --by 依頼元 --content 中身 --reason 理由 --kind 変更   # 依頼 1 件を台帳に起こす（番号と基準の版は道具が入れる）
  uv run python tools/change_log.py check            # 記入の欠け・判断の記録の欠け・起票の漏れを一覧にする（エラーがあれば終了コード 1）
  uv run python tools/change_log.py draft            # レビュー指摘表の「要望」と、範囲・費用を変える問合せの回答から、起票の案を出す
  uv run python tools/change_log.py draft --apply    # 案を台帳に足し、問合せの原本に変更管理の番号（cr）を書く
  uv run python tools/change_log.py draft --cr CR-001 --at FN-001:rules:2 --at 新規:定期の注文   # 変更の中身のファイルの雛形を作る（前の文は原本から写す）
  uv run python tools/change_log.py show CR-001      # 番号 1 つから、理由・前と後・影響・承認・反映した版までを出す

  uv run python tools/change_log.py reviewed CR-001 --by 設計の担当 --note "…"   # 反映した後に、影響する所を確かめ終えた記録を残す（凍結の検査が見る）

台帳は費用・日程・承認を持ち、何をどう変えるかは 1 件 1 ファイル（docs/00-project/changes/CR-NNN.yaml。tools/change_file.py。CH9〜CH14）が持つ。
承認と却下の記録（approve）は、人が GitHub の画面で起動する workflow「変更の承認」（change-approve）だけが打つ。判断は、その記録から導く（tools/change_record.py）。
guard は CI が打つ: 承認の欄が変わる依頼を、承認の workflow が出した物でなければ止める。

判断（承認・却下・保留）は人がする。draft は依頼の中身を写すだけで、影響・判断・契約の扱いは書かない。

欄の元（IPA「情報システム・モデル取引・契約書（第二版）」第37条 変更管理手続）:
  1 項の変更管理書の記載事項 = 名称・提案の責任者・年月日・理由・詳細・費用の額・作業の日程・契約条件（納期・委託料など）への影響
  2 項 = 双方の責任者の承認（受託側・発注元）   3 項 = 双方の承認で変更が確定し、契約条件に影響する場合は変更契約の締結で確定
  優先度と基準にした版（ベースライン）は、同じ手引き群の要件の管理（IPA ユーザのための要件定義ガイド）と実務の記事による。
変更の影響の工数（人日）は原本にだけ持ち、客先に渡す本には出さない（2027-01-01 の決め）。発注元は費用・日程・品質の影響を見て承認する。
起票の元は 2 つ:
  レビュー指摘表  取り込んだ台帳の、区分「要望」か対応方針「変更管理へ」の指摘で、対応内容に台帳にある CR の番号が無いもの
  問合せ          scope_change: true（回答で範囲か費用が変わる）で、cr が無いもの
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import os
import pathlib
import re
import sys
import time

try:
    import fcntl
except ImportError:     # Windows
    fcntl = None

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import deliverable_paths as DP  # noqa: E402
import estimate as ESTIMATE
import doc_style as ST  # noqa: E402
import id_shapes  # noqa: E402
from intake import append_rows, set_fields  # noqa: E402
import source_yaml as yaml  # noqa: E402

FILE = "docs/00-project/changes.yaml"
INQUIRIES = "docs/01-requirements/shared/inquiries.yaml"
KINDS = ["追加", "変更", "削除"]
DECISIONS = ["承認", "却下", "保留"]
CONTRACTS = ["範囲内", "追加費用"]
PRIORITIES = ["高", "中", "低"]
EFFECTS = ["有", "無"]
CONTRACT_CHANGES = ["要", "不要"]
APPROVALS = [("vendor", "受託側"), ("client", "発注元")]   # approved_{側}_by / approved_{側}_on
LISTS = {"change_kind": {"label": "変更の種類", "values": KINDS}, "change_decision": {"label": "変更の判断", "values": DECISIONS},
         "change_contract": {"label": "契約の扱い", "values": CONTRACTS}, "change_priority": {"label": "変更の優先度", "values": PRIORITIES},
         "change_effect": {"label": "影響の有無", "values": EFFECTS},
         "contract_change": {"label": "契約の変更の要否", "values": CONTRACT_CHANGES}}
WAIT_DAYS = 14   # 起票から判断が無いまま知らせる日数
ID_RE = re.compile(rf"^{id_shapes.FORMAT['CR']}$")   # 番号の書式（形と重なりはこの道具が見る）
CR_IN_TEXT = re.compile(rf"(?<![A-Za-z0-9]){id_shapes.of('CR')}")
HEAD = """# 変更管理台帳の原本（DOC-P18）。範囲・日程・費用を変える依頼を 1 件ずつ残す。tools/change_log.py draft が起票の案を足す。
# 影響（impact。日程・費用の有無と額・品質）を調べて書いてから判断する。判断・判断者・判断日・会議体・契約の扱い・双方の承認は人が決めて書く。
"""
META = {"title": "変更管理台帳", "renders_to": [{"doc": "DOC-P18", "part": "1"}]}


# ---------------------------------------------------------------- 読む
def _s(v) -> str:
    return str(v if v is not None else "").strip()


def _load(root: pathlib.Path, rel: str) -> dict:
    p = root / rel
    d = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    return d if isinstance(d, dict) else {}


def _items(doc) -> list[dict]:
    v = doc.get("items") if isinstance(doc, dict) else None
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def load(root: pathlib.Path) -> list[dict]:
    return _items(_load(root, FILE))


def _date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(_s(v).replace("/", "-"))
    except ValueError:
        return None


def day(v) -> str:
    """日を 2027-01-08 の形で出す。読めない日は、書いたまま出す。"""
    d = _date(v)
    return d.isoformat() if d else _s(v)


VERSION_RE = re.compile(r"(?<![\w./-])(spec|req)/v(\d+)")


def version_text(v) -> str:
    """客先に出す版の書き方。凍結の版の名前（spec/v2）は、設計の第 2 版 と出す（読み戻すのは change_file.version_of）。"""
    return VERSION_RE.sub(lambda m: f"{'設計' if m.group(1) == 'spec' else '要件'}の第 {m.group(2)} 版", _s(v))


def _impact(r: dict) -> dict:
    v = r.get("impact")
    return v if isinstance(v, dict) else {}


def _has_impact(r: dict) -> bool:
    return any(_impact(r).get(k) not in (None, "", [], {})
               for k in ("requirements", "documents", "effort_days", "schedule", "cost", "quality"))


def _approved(r: dict, side: str) -> bool:
    return bool(_s(r.get(f"approved_{side}_by")) and _s(r.get(f"approved_{side}_on")))


def next_id(items: list[dict]) -> str:
    nums = [int(m.group(1)) for r in items if (m := re.match(rf"^{id_shapes.of('CR', capture=True)}$", _s(r.get("id"))))]
    return f"CR-{max(nums, default=0) + 1:03d}"


def settled(root: pathlib.Path, rows: list[dict], docs: dict | None = None) -> list[dict]:
    """判断・判断した人・判断した日を、承認の記録から導いて入れた行（tools/change_record.py の decide）。手元の台帳と中身だけで決まる。"""
    import change_record as REC
    docs = REC.files(root) if docs is None else docs
    return [{**r, **REC.decide(r, docs.get(_s(r.get("id"))), _s(r.get("id")) not in docs and REC.by_hand(r))} for r in rows]


# ---------------------------------------------------------------- 起票の元
def _doc_names(root: pathlib.Path) -> dict[str, str]:
    cat = _load(root, "docs/documents.yaml")
    return {_s(d.get("id")): _s(d.get("name")) for d in cat.get("documents") or [] if isinstance(d, dict)}


def candidates(root: pathlib.Path, today: dt.date | None = None) -> list[dict]:
    """台帳にまだ無い依頼の案。[{source, title, content, requested_by, raised_on, documents, cr（指摘表に書いてある番号）, inquiry}]。"""
    today = today or dt.date.today()
    items = load(root)
    have_ids = {_s(r.get("id")) for r in items}
    have_src = {_s(r.get("source")) for r in items}
    out: list[dict] = []
    ledgers = DP.review_ledgers(root / DP.OUT)
    if ledgers:
        import review_sheet as RS
        names = _doc_names(root)
        for p in ledgers:
            if RS.is_internal(p):   # 社内のレビューの指摘は、依頼の起票の元にしない
                continue
            pr = RS.parse(p)
            if pr["error"]:
                continue
            m = re.search(r"DOC-[A-Z]\d+", p.name.removeprefix(DP.REVIEW_PREFIX))   # 台帳の名前の先頭は指摘表の ID
            did = m.group(0) if m else ""
            for r in pr["rows"]:
                if _s(r.get("category")) != "要望" and _s(r.get("policy")) != "変更管理へ":
                    continue
                written = CR_IN_TEXT.findall(_s(r.get("answer")))
                if any(x in have_ids for x in written):
                    continue
                src = f"{names.get(did) or p.stem}の指摘（第 {_s(r.get('round')) or '?'} 回 No {_s(r.get('no')) or '?'}）"
                if src in have_src or src in {x["source"] for x in out}:   # 新しい形へ移した台帳に書き写した指摘は 1 件
                    continue
                what = _s(r.get("what"))
                out.append({"source": src, "title": what.split("\n")[0][:40], "content": what,
                            "requested_by": _s(r.get("by")), "raised_on": _date(r.get("raised")) or today,
                            "documents": [did] if did else [], "cr": written[0] if written else "", "inquiry": ""})
    for q in _items(_load(root, INQUIRIES)):
        iid = _s(q.get("id"))
        if q.get("scope_change") is not True or _s(q.get("cr")) in have_ids - {""}:
            continue
        src = f"問合せ {iid}"
        if src in have_src:
            continue
        ans = q.get("answer") if isinstance(q.get("answer"), dict) else {}
        out.append({"source": src, "title": _s(q.get("question")).split("\n")[0][:40],
                    "content": _s(ans.get("text")) or _s(q.get("question")),
                    "requested_by": _s(ans.get("by")) or "発注元", "raised_on": _date(ans.get("answered_on")) or today,
                    "documents": [], "cr": _s(q.get("cr")), "inquiry": iid})
    return out


# ---------------------------------------------------------------- 確かめる
def check_items(root: pathlib.Path, today: dt.date | None = None) -> list[tuple[str, str, str]]:
    """[(level, code, msg)]。level は error / warn。判断は承認の記録から導いた物で見る（前の形の記録は、手で書いた判断のまま）。"""
    import change_record as REC
    book, ids = REC.book(root), [_s(r.get("id")) for r in load(root)]
    today = today or dt.date.today()
    out: list[tuple[str, str, str]] = []
    items = load(root)
    seen: set[str] = set()
    for i, r in enumerate(items, 1):
        rid = _s(r.get("id"))
        at = rid or f"{i} 行目"
        case = book.get(rid)
        if ids.count(rid) > 1:      # 番号が重なっている行は、行ごとに見る
            r = {**r, **REC.decide(r, case.doc, case.doc is None and REC.by_hand(r))}
        elif case is not None and case.row is not None:
            r = {**r, **REC.decide(case.row, case.doc, case.old)}
        lack = [lab for k, lab in (("id", "番号"), ("raised_on", "起票日"), ("requested_by", "依頼元"), ("title", "件名"),
                                   ("reason", "理由"), ("kind", "種類")) if not _s(r.get(k))]
        if lack:
            out.append(("error" if set(lack) - {"理由"} else "warn", "CH1", f"{at}: {'・'.join(lack)}が無い"))
        if rid and not ID_RE.match(rid):
            out.append(("error", "CH2", f"{at}: 番号が CR-001 の形でない"))
        if rid and rid in seen:
            out.append(("error", "CH2", f"{at}: 番号が重なる"))
        seen.add(rid)
        im = _impact(r)
        for v, lab, values in ((r.get("kind"), "種類", KINDS), (r.get("decision"), "判断", DECISIONS),
                               (r.get("contract"), "契約の扱い", CONTRACTS), (r.get("priority"), "優先度", PRIORITIES),
                               (im.get("schedule_effect"), "日程の影響の有無", EFFECTS), (im.get("cost_effect"), "費用の影響の有無", EFFECTS),
                               (r.get("contract_change"), "契約の変更の要否", CONTRACT_CHANGES)):
            if _s(v) and _s(v) not in values:
                out.append(("error", "CH3", f"{at}: {lab}「{_s(v)}」は選べる値（{'・'.join(values)}）に無い"))
        if _s(im.get("cost_amount")) and _n(im.get("cost_amount")) is None:
            out.append(("error", "CH3", f"{at}: 費用の額が数でない"))
        if not _s(r.get("priority")):
            out.append(("warn", "CH1", f"{at}: 優先度が無い"))
        for k, lab in (("raised_on", "起票日"), ("decided_on", "判断日"), ("approved_vendor_on", "受託側の承認日"),
                       ("approved_client_on", "発注元の承認日"), ("contract_signed_on", "変更契約の締結日"),):
            if _s(r.get(k)) and _date(r.get(k)) is None:
                out.append(("warn", "CH3", f"{at}: {lab}が日付でない"))
        dec = _s(r.get("decision"))
        if dec:
            miss = [lab for k, lab in (("decided_by", "判断者"), ("decided_on", "判断日"), ("meeting", "会議体")) if not _s(r.get(k))]
            if miss:
                out.append(("warn", "CH4", f"{at}: 判断（{dec}）の{'・'.join(miss)}が無い"))
        if dec == "承認":
            miss = [] if _has_impact(r) else ["影響"]
            miss += [lab for v, lab in ((im.get("schedule_effect"), "日程の影響の有無"), (im.get("cost_effect"), "費用の影響の有無"),
                                        (r.get("baseline"), "基準にした版"), (r.get("contract"), "契約の扱い"),
                                        (r.get("contract_change"), "契約の変更の要否")) if not _s(v)]
            if _s(im.get("cost_effect")) == "有" and not _s(im.get("cost_amount")):
                miss.append("費用の額")
            if miss:
                out.append(("warn", "CH4", f"{at}: 承認したのに{'・'.join(miss)}が無い"))
            lack = [lab for side, lab in APPROVALS if not _approved(r, side)]
            if lack:
                out.append(("warn", "CH8", f"{at}: {'と'.join(lack)}の承認（人と日）が無いので、変更はまだ確定していない"))
        raised = _date(r.get("raised_on"))
        if not dec and raised and (today - raised).days > WAIT_DAYS and not (case is not None and case.dropped):
            out.append(("warn", "CH5", f"{at}: 起票から {(today - raised).days} 日たつのに判断が無い"))
        if _s(r.get("fixed_version")):
            if dec != "承認":
                out.append(("error" if case is not None and case.doc is not None else "warn", "CH6", f"{at}: 承認していないのに反映した版がある"))
            elif not all(_approved(r, side) for side, _ in APPROVALS):
                out.append(("error", "CH8", f"{at}: 双方の承認が無いのに版に反映している"))
            elif _s(r.get("contract_change")) == "要" and not _s(r.get("contract_signed_on")):
                out.append(("error", "CH8", f"{at}: 契約の変更が要るのに、締結の前に版に反映している"))
    for c in candidates(root, today):
        hint = f"（指摘表に書いた {c['cr']} が台帳に無い）" if c["cr"] else ""
        out.append(("warn", "CH7", f"{c['source']}: 変更管理台帳に起こしていない{hint}。tools/change_log.py draft で起票の案を出す"))
    return out


# ---------------------------------------------------------------- 起票の案
def _row(cid: str, c: dict) -> dict:
    return {"id": cid, "raised_on": c["raised_on"], "requested_by": c["requested_by"], "title": c["title"], "content": c["content"],
            "reason": "", "kind": "", "priority": "", "baseline": "",
            "impact": {"requirements": [], "documents": c["documents"], "effort_days": "", "schedule_effect": "", "schedule": "",
                       "cost_effect": "", "cost_amount": "", "cost": "", "quality": ""},
            "decision": "", "decided_by": "", "decided_on": "", "meeting": "",
            "approved_vendor_by": "", "approved_vendor_on": "", "approved_client_by": "", "approved_client_on": "",
            "contract": "", "contract_change": "", "contract_signed_on": "", "target_version": "", "fixed_version": "",
            "source": c["source"]}


def _dump(d: dict) -> str:
    return yaml.safe_dump(d, allow_unicode=True, sort_keys=False, width=1000, default_flow_style=False)


STATE = ".claude/state/changes"     # 鍵と書きかけの置き場（Git に入らない）
STALE = 60                          # 秒。OS の鍵が無い機械で、落ちた処理が残した鍵とみなす古さ


@contextlib.contextmanager
def locked(root: pathlib.Path, wait: float = 20):
    """台帳を読んでから書き終わるまで、ほかの書き込みを待たせる。同時に起こした依頼を、後の書き込みが消さない。
    OS の鍵（flock）なので、途中で落ちても外れる。鍵のファイルは残るが、次の処理を止めない。"""
    lock, end = root / STATE / "lock", time.monotonic() + wait
    lock.parent.mkdir(parents=True, exist_ok=True)
    (lock.parent / ".gitignore").write_text("*\n", encoding="utf-8")      # 案件の .gitignore に頼らず、この場所ごと Git に入れない
    fd = None
    while fd is None:
        try:
            if fcntl:
                fd = os.open(lock, os.O_CREAT | os.O_RDWR)
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            else:
                with contextlib.suppress(FileNotFoundError):
                    if time.time() - lock.stat().st_mtime > STALE:
                        lock.unlink()
                fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_RDWR)
        except (BlockingIOError, FileExistsError):
            if fd is not None:
                os.close(fd)
                fd = None
            if time.monotonic() > end:
                raise ValueError("台帳をほかの処理が書いている。終わるのを待ってやり直す") from None
            time.sleep(0.05)
    try:
        yield
    finally:
        os.close(fd)
        if not fcntl:
            lock.unlink(missing_ok=True)


def save(root: pathlib.Path, text: str) -> None:
    """台帳を、別の所に書いてから入れ替える（書きかけの台帳を残さない）。locked の中で呼ぶ。"""
    tmp, path = root / STATE / "writing.yaml", root / FILE
    tmp.write_text(text.rstrip("\n") + "\n", encoding="utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    os.replace(tmp, path)


def _append(root: pathlib.Path, rows: list[dict]) -> None:
    """台帳の終わりに行を足す（台帳が無ければ作る）。locked の中で呼ぶ。読めない形の台帳は、書き換えずに断る。"""
    path = root / FILE
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    doc = yaml.safe_load(text)
    have = doc.get("items") if isinstance(doc, dict) else None
    if doc is None:
        new = text.rstrip("\n") + "\n" + _dump({"meta": META, "items": rows}) if text.strip() else HEAD + _dump({"meta": META, "items": rows})
    elif not isinstance(doc, dict) or "items" not in doc or have is not None and not (isinstance(have, list) and all(isinstance(x, dict) for x in have)):
        raise ValueError(f"台帳の形が違うので、書き換えない（{FILE}。items に、1 件ずつ項目の組を並べる）")
    elif have:
        new = append_rows(text, "items", rows)
    else:            # 件がまだ無い。items の値だけを替え、注記とほかの欄は残す
        new, n = re.subn(r"(?m)^items:[ \t]*(?:\[\s*\]|null|~)?(?P<rest>[ \t]*(?:#.*)?)$", lambda m: ("items:" + m["rest"]).rstrip() + "\n" + _dump({"items": rows}).partition("\n")[2].rstrip("\n"), text, count=1)
        if not n:
            raise ValueError(f"台帳の形が違うので、書き換えない（{FILE}。件の無い items は「items: []」と書く）")
    got = yaml.safe_load(new)   # 前の件とほかの欄が、そのまま残っているか
    if got["items"][:len(have or [])] != (have or []) or len(got["items"]) != len(have or []) + len(rows) or any(got.get(k) != v for k, v in (doc or {}).items() if k != "items"):
        raise ValueError(f"台帳の前の件かほかの欄が変わるので、書かなかった（{FILE}）")
    save(root, new)


def add(root: pathlib.Path, title, by, content, reason, kind, on=None) -> dict:
    """依頼 1 件を台帳に起こす（発注元か社内から直に受けた物）。影響・判断・契約の扱いは書かない。"""
    import change_file as CF
    lack = [lab for v, lab in ((title, "件名（--title）"), (by, "依頼元（--by）"), (content, "中身（--content）")) if not _s(v)]
    if lack:
        raise ValueError(f"{'・'.join(lack)} が要る")
    if _s(kind) not in KINDS:
        raise ValueError(f"種類（--kind）は {'・'.join(KINDS)} のどれかを書く")
    day_ = _date(on) if _s(on) else dt.date.today()
    if day_ is None:
        raise ValueError(f"起票日（--on）「{_s(on)}」が日付（2027-01-08 の形）でない")
    with locked(root):
        row = _row(next_id([*load(root), *_files(root)]), {"raised_on": day_.isoformat(), "requested_by": _s(by), "title": _s(title), "content": _s(content), "documents": [], "source": "依頼"})
        row |= {"reason": _s(reason), "kind": _s(kind), "baseline": version_text(CF.last_tag(root))}
        _append(root, [row])
    return row


def _files(root: pathlib.Path) -> list[dict]:
    """変更の中身のファイルの番号。台帳に行が無くても、その番号を別の依頼に使うと、他人の中身が付く。"""
    return [{"id": p.stem} for p in (root / FILE).with_suffix("").glob("*.yaml")]


def draft(root: pathlib.Path, apply: bool, today: dt.date | None = None) -> list[dict]:
    """起票の案（番号を振った行）。apply なら台帳に足し、問合せの原本に番号を書く。"""
    if apply:
        with locked(root):
            return _draft(root, True, today)
    return _draft(root, False, today)


def _draft(root: pathlib.Path, apply: bool, today: dt.date | None) -> list[dict]:
    items, files = load(root), _files(root)
    rows, links = [], []
    for c in candidates(root, today):
        cid = c["cr"] if c["cr"] and not any(_s(r.get("id")) == c["cr"] for r in items + rows) else next_id(items + files + rows)
        rows.append(_row(cid, c))
        if c["inquiry"]:
            links.append((c["inquiry"], cid))
    if not apply or not rows:
        return rows
    _append(root, rows)
    if links:
        q = root / INQUIRIES
        t = q.read_text(encoding="utf-8")
        for iid, cid in links:
            try:
                t = set_fields(t, "items", iid, {"cr": cid})
            except ValueError as e:
                print(f"問合せ {iid} に番号を書けない（手で cr: {cid} を足す）: {e}")
        yaml.safe_load(t)
        q.write_text(t.rstrip("\n") + "\n", encoding="utf-8")
    return rows


# ---------------------------------------------------------------- Excel（render.py から）
# 客先と共有する台帳。印刷で読める大きさにするため、一覧と「影響と承認」の 2 枚に分ける
COLS = [("番号", 8, "id"), ("起票日", 11, "short"), ("依頼元", 12, "text"), ("優先度", 7, "short"), ("件名と内容", 36, "text"),
        ("理由", 26, "text"), ("種類", 7, "short"), ("基準にした版", 14, "text"), ("判断", 8, "short"), ("反映した版", 17, "short"),
        ("起票の元", 19, "text")]
IMPACT_COLS = [("番号", 8, "id"), ("影響する要件と成果物", 24, "text"), ("日程の影響", 20, "text"), ("費用の影響", 20, "text"),
               ("品質の影響", 16, "text"), ("判断の記録", 16, "text"), ("受託側の承認", 13, "text"), ("発注元の承認", 13, "text"),
               ("契約の扱い", 9, "short"), ("契約の変更", 13, "text")]
SUM_COLS = [("判断", 14, "text"), ("件数", 9, "short"), ("うち追加費用の件数", 14, "short"), ("費用の額の合計（千円）", 18, "short")]
DROPDOWNS = {"優先度": PRIORITIES, "種類": KINDS, "判断": DECISIONS, "契約の扱い": CONTRACTS}


def _names_of(root: pathlib.Path | None) -> dict[str, str]:
    """ID → 人が読む名前（成果物・要件・関係者）。台帳に ID の羅列を出さない。"""
    if root is None:
        return {}
    out = dict(_doc_names(root))
    for p in sorted((root / "docs/01-requirements").glob("*/*.yaml")):
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        for r in _items(data):
            name = _s(r.get("name") or r.get("title"))
            if p.name == "stakeholders.yaml":
                name = _s(r.get("abbr") or r.get("label") or r.get("role"))
            if _s(r.get("id")) and name:
                out[_s(r.get("id"))] = name
    return out


def _n(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return int(x) if x == int(x) else x


def build(data: dict, d: dict, path: pathlib.Path, today: str = "", ver: str = "", project_name: str = "",
          root: pathlib.Path | None = None) -> list[str]:
    """変更管理台帳の Excel（表紙・変更の一覧・判断ごとのまとめ・改版履歴・出典と生成）。起票が無くても空の表を作る。"""
    import design_books as DB
    from openpyxl.worksheet.datavalidation import DataValidation
    doc = data.get("changes") if isinstance(data.get("changes"), dict) else None
    if doc is None:
        return ["変更管理台帳: 原本（docs/00-project/changes.yaml）が無いので作らなかった"]
    rows = _items(doc)
    contents = _contents(root, rows)
    if root is not None:
        rows = settled(root, rows)
    names = _names_of(root)
    nm = lambda v: "・".join(names.get(_s(x), _s(x)) for x in (v if isinstance(v, list) else [v]) if _s(x))  # noqa: E731
    bk = DB.Book(d["name"], [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"), ("版", ver), ("更新日", today)],
                 DB.about_pairs(d), "")
    parts = {str(p.get("part")): p for p in d.get("parts") or [] if isinstance(p, dict)}
    body, impacts = [], []
    targets = {cid: _targets(root, doc, src) for cid, (_, doc, src) in contents.items()}
    over = {_s(x): cid for cid, (r, doc, _) in contents.items() if _done(root, r, doc) for x in doc.get("withdraws") or []}   # {やめた件: やめる件}
    for r in rows:
        what = "\n".join(x for x in (_s(r.get("title")), _s(r.get("content"))) if x)
        if _s(r.get("content")).startswith(_s(r.get("title"))) and _s(r.get("content")):
            what = _s(r.get("content"))
        body.append([_s(r.get("id")), day(r.get("raised_on")), nm(r.get("requested_by")), _s(r.get("priority")), what, _s(r.get("reason")),
                     _s(r.get("kind")), version_text(r.get("baseline")), _s(r.get("decision")),
                     version_text(r.get("fixed_version")) or (f"{over[_s(r.get('id'))]} でやめた" if _s(r.get("id")) in over else ""), _s(r.get("source"))])
        impacts.append(_impact_row(r, nm, targets.get(_s(r.get("id")))))
    bk.table(parts.get("1", {}).get("name") or "変更の一覧",
             (parts.get("1", {}).get("lead") or "") + "色の付いた行は、まだ判断していない依頼である。", COLS, body)
    amounts = [(_s(r.get("id")), _n(_impact(r).get("cost_amount"))) for r in rows]
    bk.table("影響と承認", "依頼ごとの影響（日程・費用・品質）と、判断の記録、双方の承認、契約の扱いを示す。双方が承認して変更が確定する。"
             "契約の条件に影響する場合は、変更契約の締結で確定する。色の付いた行は、まだ判断していない依頼である。", IMPACT_COLS, impacts,
             note=ESTIMATE.exact_note(amounts) or "")
    summary, sums = [], []
    for lab, key in [(x, x) for x in DECISIONS] + [("判断の前", "")] + ([("やめた", None)] if over else []):   # やめた件は、判断ごとの件数に入れない
        hit = [r for r in rows if (_s(r.get("id")) in over if key is None else _s(r.get("id")) not in over and _s(r.get("decision")) == key)]
        costs = [_n(_impact(r).get("cost_amount")) or 0 for r in hit]
        sums.append((costs, sum(costs)))
        summary.append([lab, len(hit), sum(1 for r in hit if _s(r.get("contract")) == "追加費用"),
                        ESTIMATE.thousand(sum(costs))])
    bk.table("判断ごとのまとめ", "判断ごとの件数と、追加費用になる件数と額を示す。判断の前の件数が残っていれば、次の会議体で決める。"
             + ("やめた件は、ほかの変更の承認でやめた依頼で、判断の件数に入れない。" if over else ""),
             SUM_COLS, summary, note="。".join(x for x in (ESTIMATE.exact_note([(r[0], s[1]) for r, s in zip(summary, sums)]),
                                                        ESTIMATE.sum_note(sums)) if x))
    ws = bk.wb[bk.toc[2][1]]
    for i, row in enumerate(summary, 5):   # 件数と額は数のまま（Excel で足せるように）
        for j, v in enumerate(row[1:], 2):
            ws.cell(row=i, column=j).value = v
            if j == 4:
                ws.cell(row=i, column=j).number_format = "#,##0"
    _mark_undecided(bk.wb[bk.toc[0][1]], rows, len(COLS), over)
    _mark_undecided(bk.wb[bk.toc[1][1]], rows, len(IMPACT_COLS), over)
    ws = bk.wb[bk.toc[0][1]]
    for j, (label, _, _) in enumerate(COLS, 1):
        if label in DROPDOWNS:
            dv = DataValidation(type="list", formula1=f'"{",".join(DROPDOWNS[label])}"', allow_blank=True)
            ws.add_data_validation(dv)
            dv.add(f"{ws.cell(row=5, column=j).coordinate}:{ws.cell(row=ws.max_row + 50, column=j).coordinate}")
    if contents:   # 変更のファイルがある件だけ、1 件 1 枚で中身を足す
        import change_sheet
        for i, (r, doc, src) in enumerate(contents.values(), 1):
            change_sheet.add(bk, r, doc, src, root, i)
    bk.finish(path, today, "本表は PJ 管理の変更の記録から作った。判断と契約の扱いは、記録した会議体で決めたものである。")
    return []


def _contents(root: pathlib.Path | None, rows: list[dict]) -> dict[str, tuple]:
    """変更のファイルがある件 {番号: (台帳の行, 変更の中身, 原本)}。読めないファイルは検査（CH10）が知らせるので、ここでは飛ばす。"""
    if root is None or not (root / "docs/00-project/changes").is_dir():
        return {}
    import change_file as CF
    docs = CF.files(root)
    hit = [(r, docs[_s(r.get("id"))]) for r in rows if isinstance(docs.get(_s(r.get("id"))), dict)]
    now = CF.Source(root) if hit else None
    return {_s(r.get("id")): (r, doc, CF.source_of(root, r, now)) for r, doc in hit}


def _done(root: pathlib.Path, r: dict, doc: dict) -> bool:
    import change_record as REC
    return REC.is_approved(r, doc)


def _targets(root: pathlib.Path, doc: dict, src) -> list[str]:
    """影響する要件と成果物: 変える機能の名前の行と、影響する所の一覧が載る成果物の名前の行。"""
    import change_file as CF
    names = _doc_names(root)
    docs = [d for kind, _, _ in CF.effects(root, doc, src) for d in CF.DOCS.get(kind, ())]
    return ["・".join(CF.targets(doc, src)), "・".join(dict.fromkeys(names[d] for d in docs if d in names))]


def _impact_row(r: dict, nm, found: list[str] | None = None) -> list:
    """影響と承認の 1 行。found は変更のファイルから引いた「影響する要件と成果物」（あれば、人が書いた欄の代わりに出す）。"""
    im = _impact(r)
    lines = lambda *xs: "\n".join(x for x in xs if x)   # noqa: E731
    target = lines(*found) if found else lines(nm(im.get("requirements")), nm(im.get("documents")))
    amount = _n(im.get("cost_amount"))
    sched = lines(_s(im.get("schedule_effect")), _s(im.get("schedule")))
    cost = lines(_s(im.get("cost_effect")), "" if amount is None else ESTIMATE.sen_yen(amount), _s(im.get("cost")))
    decided = lines(nm(r.get("decided_by")), day(r.get("decided_on")), _s(r.get("meeting")))
    approved = [lines(nm(r.get(f"approved_{side}_by")), day(r.get(f"approved_{side}_on"))) for side, _ in APPROVALS]
    signed = day(r.get("contract_signed_on"))
    change = lines(_s(r.get("contract_change")), f"締結 {signed}" if signed else "")
    return [_s(r.get("id")), target, sched, cost, _s(im.get("quality")), decided, *approved, _s(r.get("contract")), change]


def _mark_undecided(ws, rows: list[dict], ncols: int, over=()) -> None:
    """判断の前の行に色を付ける（表の行は 5 行目から、rows の順）。over（やめた件）には付けない。"""
    from openpyxl.styles import PatternFill
    fill = PatternFill("solid", fgColor="FF" + ST.mix(ST.color("warn"), ST.color("white"), 0.8).lstrip("#").upper())
    for i, r in enumerate(rows, 5):
        if not _s(r.get("decision")) and _s(r.get("id")) not in over:
            for j in range(1, ncols + 1):
                ws.cell(row=i, column=j).fill = fill


def _one(a, root: pathlib.Path) -> int:
    """1 件の変更の中身（tools/change_file.py）を扱う口: draft --cr・show・approve・reviewed。"""
    import change_file as CF
    if a.cmd != "draft" and not a.id:
        print("change_log: 変更管理の番号（例 CR-001）が要る", file=sys.stderr)
        return 2
    try:
        if a.cmd == "draft":
            print(f"draft: {CF.draft(root, a.cr, a.at).relative_to(root).as_posix()} を作った。後の文（after）と、要る節を書く")
        elif a.cmd == "show":
            print(CF.show(root, a.id))
        elif a.cmd == "reviewed":
            CF.reviewed(root, a.id, a.by or "", a.note)
            print(f"reviewed: {a.id} の影響の確かめを記録した")
        else:
            CF.approve(root, a.id, a.side or "", a.by or "", a.on or "", verdict=a.verdict)
            now = next(r for r in settled(root, load(root)) if _s(r.get("id")) == a.id)
            print(f"approve: {a.id} の{a.side}の{a.verdict}を記録した。" + (f"判断は「{now['decision']}」" if now["decision"] else "もう一方の承認を待つ"))
    except ValueError as e:
        print(f"change_log: {e}", file=sys.stderr)
        return 2
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "add", "draft", "show", "approve", "reviewed", "guard"])
    ap.add_argument("id", nargs="?", help="変更管理の番号（show・approve・reviewed）")
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--cr", help="draft: この番号の、変更の中身のファイルの雛形を作る")
    ap.add_argument("--at", action="append", default=[], help="draft --cr: 変える所。番号:欄 / 番号:欄:何番目の文 / 番号:欄:+（足す） / 新規:名前")
    ap.add_argument("--title", help="add: 件名")
    ap.add_argument("--content", help="add: 依頼の中身")
    ap.add_argument("--reason", default="", help="add: 理由")
    ap.add_argument("--kind", help="add: 追加 / 変更 / 削除")
    ap.add_argument("--side", help="approve: 受託側 か 発注元")
    ap.add_argument("--verdict", default="承認", choices=["承認", "却下"], help="approve: 承認か却下")
    ap.add_argument("--by", help="add: 依頼元 / approve: 承認した人 / reviewed: 確かめた担当")
    ap.add_argument("--note", default="", help="reviewed: 確かめた結果")
    ap.add_argument("--base", default="origin/main", help="guard: 比べる元")
    ap.add_argument("--head", default="", help="guard: 依頼の枝の名前")
    ap.add_argument("--author", default="", help="guard: 依頼を出した人の GitHub の名前")
    ap.add_argument("--sha", default="HEAD", help="guard: 依頼の枝の先端の commit")
    ap.add_argument("--on", help="add: 起票日（書かなければ今日） / approve: 承認した日（YYYY-MM-DD）")
    a = ap.parse_args()
    root = pathlib.Path(a.root)
    if a.cmd == "guard":
        import change_record as REC
        bad = REC.guard(root, a.base, a.head, a.author, a.sha)
        print("\n".join(f"エラー CH13 {x}" for x in bad) or "guard: 承認の欄の変わり方に問題は無い")
        return 1 if bad else 0
    if a.cmd == "add":
        try:
            r = add(root, a.title, a.by, a.content, a.reason, a.kind, a.on)
        except ValueError as e:
            print(f"change_log: {e}", file=sys.stderr)
            return 2
        print(f"add: {r['id']}「{r['title']}」を台帳に起こした（基準にした版: {r['baseline'] or 'まだ無い。人が書く'}）。優先度と影響は人が書く。"
              + ("" if r["reason"] else "理由が無いので、台帳の reason に書く（承認の前に要る）。") +
              f"決まり・原則・データの残し方が変わる件は、続けて `draft --cr {r['id']} --at 番号:欄` で中身の雛形を作る")
        return 0
    if a.cmd in ("show", "approve", "reviewed") or a.cr:
        return _one(a, root)
    if a.cmd == "check":
        import change_file
        res = check_items(root) + [(lv, code, msg) for lv, code, _, msg in change_file.check(root)]
        for lv, code, msg in res:
            print(f"{ {'error': 'エラー', 'warn': '警告'}.get(lv, '情報') } {code} {msg}")
        print(f"check: {len(load(root))} 件。エラー {sum(1 for x in res if x[0] == 'error')}・警告 {sum(1 for x in res if x[0] == 'warn')}")
        return 1 if any(x[0] == "error" for x in res) else 0
    try:
        rows = draft(root, a.apply)
    except ValueError as e:
        print(f"change_log: {e}", file=sys.stderr)
        return 2
    if not rows:
        print("draft: 起票の案は無い")
        return 0
    print("| 番号 | 起票の元 | 件名 |\n|---|---|---|")
    for r in rows:
        print(f"| {r['id']} | {r['source']} | {r['title']} |")
    print(f"draft: {len(rows)} 件" + ("を台帳に足した。理由・種類・優先度・影響を書いてから判断する" if a.apply else "（--apply で台帳に足す）"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
