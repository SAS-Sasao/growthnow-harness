"""追加開発の総当たりの試験（test_change_replay.py）に使う、架空の案件の世界と、人が持つ正解。

- World: main が 1 本の履歴を、メモリーに持つ。作業ツリーは本物のファイルで、git の返事だけを代わりに出す（1 つの検査が数ミリ秒で済む）
- Story: 起票・承認・反映・確かめの記録・凍結を進める人。正解は、道具の関数を使わずに、次の決まりだけから作る
  1. 1 つの文は 1 つの升。升の期待する文は、効く件のうち、いちばん後に承認された件の後の文。効く件が無ければ元の文
  2. 効く件は、双方の承認が main にある件から、効く件がやめた件を除いた物（やめる件がやめられれば、元の件がまた効く）
  3. 反映した件は、起票の後に main へ入った変更で、その升の文が本当に変わった件。入った時に、別の件にやめられていても、入った事実は変わらない
  4. 凍結・締めが通るのは、どの升も期待する文と同じで、効く件が全部反映され、確かめの記録があるときだけ。入れる版が後の件は、今の原本がその件を除いて当て直した形と
     同じなら数えない（一度入れても、やめて取り除けば、入れる前と同じに戻る）。1 行でも今の原本に見えていれば、残りの行も要る。やめることは、入れる版に関わらず、承認で効く
  5. 新しい機能は、承認の時に振った番号で決まる。同じ名前でも、番号が違えば別の機能である
"""
import copy
import json
import types

import change_file as CF
import change_record as REC
import impact

NEW = "新規"
ENTITY = "specs/design/main/entities/EN-003.yaml"
MASTER = ("specs/design/main/entities/EN-002.yaml", {"id": "EN-002", "name": "商品", "attributes": [{"name": "商品コード"}, {"name": "商品名"}]})
FR = "docs/01-requirements/03-system/functional-requirements.yaml"
LEDGER, FOLDER = "docs/00-project/changes.yaml", "docs/00-project/changes"
OTHER, OLD, SECOND = "単価は契約の単価を当てる", "与信の限度との比べを通す", "出荷の前に在庫の数を確かめる"
TEXTS = ("受注の取り消しは課長だけが行う", "返品は七日のうちに受け付ける", "納期の変更は倉庫へ知らせる", "送料は地域の表から決める", "請求は月の終わりにまとめる")
WRONG = "だれも承認していない別の文である"
ROW = {"title": "x", "raised_on": "2027-01-05", "requested_by": "営業事務", "content": "x", "reason": "x", "kind": "変更", "priority": "高",
       "baseline": "設計の第 1 版", "impact": {"schedule_effect": "無", "cost_effect": "無", "quality": "x"}, "contract": "範囲内", "contract_change": "不要"}


class World:
    def __init__(self, root, monkeypatch):
        self.root, self.commits, self.ids, self.tags, self.work, self.made = root, [], [], {}, {}, 0
        root.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(impact, "git", self.git)
        monkeypatch.setattr(impact, "snapshot", lambda r, ref: {k: v for k, v in (self.work if ref is None else self.commits[self.at(ref)]).items() if impact._wanted(k)})

    def put(self, files):
        """作業ツリーを files にする。"""
        for rel in [r for r in self.work if r not in files]:
            (self.root / rel).unlink(missing_ok=True)
        for rel, text in files.items():
            if self.work.get(rel) != text:
                p = self.root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text, encoding="utf-8")
        self.work = dict(files)

    def at(self, ref):
        ref = ref.replace("^{commit}", "").replace("refs/tags/", "")
        if ref.endswith("~1"):
            n = self.at(ref[:-2])
            return n - 1 if n else None
        if ref in ("HEAD", "refs/remotes/origin/main", "origin/main"):
            return len(self.commits) - 1
        return self.tags[ref] if ref in self.tags else self.ids.index(ref) if ref in self.ids else None

    def add(self, files):
        """main の先端に 1 つ足す。番号は使い回さない（覚えておく道具が、前の並びの物と取り違えないように）。"""
        self.made += 1
        self.commits.append(files)
        self.ids.append(f"{self.made:040x}")
        self.put(files)

    def back(self, n, tags):
        """先端を n 個目まで戻す（次の並びを試す）。"""
        del self.commits[n:], self.ids[n:]
        self.tags = dict(tags)
        self.put(self.commits[-1])

    def git(self, _root, *a):
        done = lambda out="", code=0: types.SimpleNamespace(stdout=out, stderr="", returncode=code)   # noqa: E731
        sha = lambda n: self.ids[n]   # noqa: E731
        if a[0] == "rev-parse":
            if "--is-shallow-repository" in a:
                return done("false\n")
            n = self.at(a[-1])
            return done("", 1) if n is None else done(sha(n) + "\n")
        if a[0] == "merge-base":
            return done(sha(min(self.at(a[1]), self.at(a[2]))) + "\n")
        if a[0] == "tag":
            return done("".join(f"{t}\n" for t in self.tags))
        if a[0] == "show":
            ref, _, rel = a[1].partition(":./")
            text = self.commits[self.at(ref)].get(rel)
            return done("", 128) if text is None else done(text)
        if a[0] == "ls-tree":
            n = self.at(next(x for x in a[1:] if not x.startswith("-")))
            end = "\0" if "-z" in a else "\n"                     # git と同じ。-z なら名前を包まず、NUL で区切る
            return done("".join(f"{r}{end}" for r in self.commits[n] if any(r.startswith(x[2:]) for x in a if x.startswith("./"))))
        if a[0] == "log":
            cut = a.index("--")
            paths = [x.removeprefix("./") for x in a[cut + 1:]]
            part = lambda n: {r: t for r, t in self.commits[n].items() if any(r == p or r.startswith(p.rstrip("/") + "/") for p in paths)} if n >= 0 else {}   # noqa: E731
            start, _, tip = next(x for x in reversed(a[1:cut]) if not x.startswith("-")).rpartition("..")
            return done("".join(sha(n) + "\n" for n in range(self.at(tip), self.at(start) if start else -1, -1) if part(n) != part(n - 1)))
        raise AssertionError(f"この世界に無い git の命令: {a}")


class Story:
    """1 つの並びを進める人。src は今の main の文、crs は起票した件（起票の順）、order は承認した順。focus は、次の操作が向かう升。
    機能があるかどうかは、名前の升（names）の文があるかで決まる。機能の番号は、承認のたびに前の番号の次を使い、消した番号は使い回さない。"""

    def __init__(self, world, numbers, focus="A"):
        self.w, self.numbers, self.focus = world, numbers, focus
        self.cells = {"A": ("FN-001", "rules"), "K": ("FN-001", "rules"), "B": ("FN-006", "rules"), "N": ("FN-001", "name"), "P": ("FN-001", "principles"),
                      "D": ("EN-003", "attributes")}
        self.base = {"A": OLD, "K": OTHER, "B": SECOND, "N": "受注登録", "P": "同じ注文を 2 件にしない", "D": "受注番号"}
        self.names = {"FN-001": "N"}
        self.src = dict(self.base)
        self.crs, self.order, self.seen, self.entered, self.frozen, self.sealed = [], [], {}, set(), set(), {}
        self.made, self.version, self.first, self.next = 0, 1, {}, 7      # first: 小さな直しの後の文 → 直す前の文（前の凍結から）
        self.commit()
        world.tags["spec/v1"] = 0

    def copy(self):
        new = copy.copy(self)
        for k in ("cells", "base", "names", "src", "crs", "order", "seen", "entered", "frozen", "sealed", "first"):
            setattr(new, k, copy.copy(getattr(self, k)))
        return new

    def text(self):
        """まだ使っていない文。"""
        self.made += 1
        return TEXTS[self.made - 1]

    def cell(self, at, text=None):
        """升を足す。"""
        c = f"升{len(self.cells)}"
        self.cells[c], self.base[c], self.src[c] = at, text, text
        return c

    def name_of(self, cell):
        """升の機能の名前の升（ずっとある機能なら None）。"""
        return self.names.get(self.cells[cell][0])

    # ---- 正解
    def effective(self, drop=()):
        """効く件（承認した順）。後の件から見て、効く件がやめた件を除く。凍結の後の小さな直しも、文を変えた物として並びに入る。drop は、これからやめる件。"""
        alive = []
        for k in reversed(self.order):
            if k["id"] not in drop and not any(k["id"] in o["withdraws"] for o in alive):
                alive.append(k)
        return alive[::-1]

    def waiting(self, gate):
        """gate 番目の凍結より後の版に入れると書いてあり、今の原本に見えている行が無い件の番号。見えている行とは、後の版の件を除いて当て直した文と違う、その件の後の文。"""
        late = [k for k in self.effective() if k["target"] > gate]
        rows = lambda c: {self.shown(x) for x, at in self.cells.items() if at == self.cells[c]}   # noqa: E731
        while True:                  # 見えている件は待たないので、その件は入れた形で、もう一度比べる
            plain = self.target({k["id"] for k in late})
            # 消す行が見えているのは、消す文がその欄に 1 つも無いとき（同じ文は原本に 1 つしか残らない）
            rest = [k for k in late if not any(self.shown(c) == b != self.shown(c, plain) and (b or self.shown(c, plain) not in rows(c)) for c, (_, b) in k["lines"].items())]
            if rest == late:
                return {k["id"] for k in late}
            late = rest

    def want(self, cell, drop=(), out=()):
        """升の期待する文: 効く件のうち、いちばん後に承認された件の後の文。無ければ元の文。out は、まだ入れなくてよい件。"""
        hit = [k["lines"][cell][1] for k in self.effective(drop) if cell in k["lines"] and k["id"] not in out]
        return hit[-1] if hit else self.base[cell]

    def target(self, out=()):
        """期待する原本（升ごとの文）。"""
        return {c: self.want(c, out=out) for c in self.cells}

    def there(self, cell, src=None):
        """升の機能が、原本にあるか。"""
        n = self.name_of(cell)
        return n is None or (src or self.src)[n] is not None

    def shown(self, cell, src=None):
        """原本に見えている升の文。"""
        return (src or self.src)[cell] if self.there(cell, src) else None

    def same(self, src, out=()):
        """原本が、期待する文のとおりか。同じ欄の同じ文は原本に 1 つしか残らないので、升ごとでなく、欄ごとの文の集まりで比べる。"""
        rows = lambda x: {(at, self.shown(c, x)) for c, at in self.cells.items()} - {(at, None) for at in self.cells.values()}   # noqa: E731
        return rows(src) == rows(self.target(out))

    def stands(self, k, cell):
        """件の行が、今も入ったままか: 升の文が、その件の後の文か、その後に承認した件の後の文である（取り除かれていない）。"""
        alive = self.effective()
        at = next(n for n, x in enumerate(alive) if x["id"] == k["id"])
        return not self.there(cell) or self.shown(cell) in {x["lines"][cell][1] for x in alive[at:] if cell in x["lines"]}

    def touched(self, cell):
        """期待する文を決める、いちばん上の件がまだ凍結されていないか、期待する文とまだ違う升か（小さな直しをしてはいけない升）。
        下に重なった件は、後の版に入れる物でも、もう文を決めないので数えない。"""
        top = next((k for k in reversed(self.effective()) if cell in k["lines"]), None)
        return bool(top and top["id"] and top["id"] not in self.frozen) or self.src[cell] != self.want(cell)

    def asked(self):
        """効く件のうち、原本を変える件（確かめの記録が要る）。"""
        return [k for k in self.effective() if k["lines"] and k["id"]]

    def clear(self, gate=0):
        """gate 番目の凍結（締めは、済んだ凍結の番号）が通ってよいか。"""
        out = self.waiting(gate or self.version + 1)
        return self.same(self.src, out) and all(k["id"] in self.seen for k in self.asked() if k["id"] not in out)

    def may_review(self, k):
        """確かめの記録を残してよいか: 原本が期待する文と同じで、その件の変更が、起票の後に本当に入り、取り除かれていない。"""
        return self.same(self.src, self.waiting(self.version + 1)) and all((k["id"], c) in self.entered and self.stands(k, c) for c in k["lines"])

    # ---- 原本と台帳を書く
    def files(self, src=None, extra=()):
        """原本と台帳。extra は、承認していない機能の行。"""
        src = src or self.src
        rows = {f: {"id": f, "name": n, "rules": []} for f, n in (("FN-001", ""), ("FN-005", "受注確定"), ("FN-006", "受注一覧"))}
        rows |= {f: {"id": f, "name": "", "rules": []} for f in self.names if f not in rows}
        rows["FN-001"]["principles"] = [] if src["P"] is None else [{"number": 1, "text": src["P"], "status": "採用"}]
        for cell, (fid, field) in self.cells.items():
            if field == "rules" and src[cell] is not None and src[cell] not in rows[fid]["rules"]:
                rows[fid]["rules"].append(src[cell])
        for fid, n in self.names.items():
            rows[fid]["name"] = src[n]
        dump = lambda x: json.dumps(x, ensure_ascii=False)   # noqa: E731
        out = {FR: dump({"items": [*(r for r in rows.values() if r["name"] is not None), *extra]}), MASTER[0]: dump(MASTER[1]),
               ENTITY: dump({"id": "EN-003", "name": "受注明細", "attributes": [{"name": src[c]} for c, at in self.cells.items() if at[1] == "attributes" and src[c]]})}
        if self.crs:
            out[LEDGER] = dump({"items": [k["row"] for k in self.crs]})
            out |= {f"{FOLDER}/{k['id']}.yaml": dump(k["doc"]) for k in self.crs}
        if self.seen:
            out[impact.REVIEWS] = dump({"items": [], "changes": list(self.seen.values())})
        return out

    def commit(self):
        self.w.add(self.files())

    def raise_(self, lines, withdraws=(), fate="承認", new="", target=0):
        """起票 1 件。lines は {升: (前の文, 後の文)}。new は、この件が作る機能の名前（lines は、後の文だけを持つ 1 行）。target は入れる版。"""
        cid = f"CR-{self.numbers[len(self.crs)]:03d}"
        doc = {"id": cid, "base": "spec/v1", "acceptance": [{"for": ["FN-006"], "given": "a", "when": "b", "then": "c"}], "changes": [], "principles": []}
        for cell, (a, b) in lines.items():
            fid, field = (NEW, "rules") if new else self.cells[cell]
            if field == "attributes":
                doc.setdefault("master_values", []).append({"at": fid, "fk": "商品", "keep": ["商品名"], "into": [b], "when": "確定した時", "reason": "x"})
                continue
            doc["changes"].append({"at": fid, **({"name": new} if new else {}), "field": field, **({"before": a} if a else {}), **({"after": b} if b else {})})
            if field == "principles":
                doc["principles"].append({"at": fid, "number": 1 if a else 2, "effect": "変える" if a and b else "足す" if b else "やめる", "how": "x"})
        if withdraws:
            doc["withdraws"] = sorted(withdraws)
        row = {"id": cid, **ROW, **({"target_version": f"spec/v{target}"} if target else {})}
        k = {"id": cid, "doc": doc, "row": row, "lines": dict(lines), "withdraws": set(withdraws), "fate": fate, "new": new, "target": target}
        self.crs.append(k)
        return k

    def decide(self, k, fate):
        """承認か却下の記録を足す（前の並びの物を書き換えないよう、行は写してから変える）。機能を作る件には、次の番号を付ける。"""
        new = {**k, "fate": fate, "row": dict(k["row"])}
        if fate in ("承認", "片方"):
            new["row"].update(approved_vendor_by="a", approved_vendor_on="2027-01-08", approved_file=REC.fingerprint(k["doc"], k["row"]))
            if k["new"]:
                fid, self.next = f"FN-{self.next:03d}", self.next + 1
                new["row"]["new_ids"] = [fid]
                text = next(iter(k["lines"].values()))[1]
                self.names[fid], self.focus = self.cell((fid, "name")), self.cell((fid, "rules"))
                new["lines"] = {self.names[fid]: (None, k["new"]), self.focus: (None, text)}
        if fate == "承認":
            new["row"].update(approved_client_by="b", approved_client_on="2027-01-09")
            self.order.append(new)
            # やめて起こし直す件が、やめた件と同じ物を残す（足す）なら、やめた件で入った物を引き継ぐ
            self.entered |= {(new["id"], c) for c, (_, b) in new["lines"].items() for o in self.order if o["id"] in new["withdraws"]
                             and b and o["lines"].get(c, ("", ""))[1] == b and (o["id"], c) in self.entered}
        if fate == "却下":
            new["row"].update(rejected_side="発注元", rejected_by="b", rejected_on="2027-01-09")
        self.crs[self.crs.index(k)] = new
        return new

    def edit(self, cell, text):
        """台帳に起こさない小さな直し。"""
        a, self.src = self.src[cell], {**self.src, cell: text}
        self.first[text] = self.first.get(a, a)
        if any(cell in k["lines"] for k in self.effective()):
            self.order.append({"id": "", "lines": {cell: (a, text)}, "withdraws": set(), "fate": "直し", "target": 0})
        else:
            self.base[cell] = text

    def stale(self, src):
        """原本が src になると、前の文が無くなる承認の前の件。"""
        return [k for k in self.crs if k["fate"] in ("起票", "片方") and not k["new"] and not any(k["id"] in o["withdraws"] for o in self.effective()) and any(
            not self.there(c, src) or a and a not in (src[c], self.want(c)) for c, (a, _) in k["lines"].items())]

    def moved(self, cell, src):
        """原本の上で、升の文が本当に変わるか。同じ欄で、消す文と足す文が同じなら、差し引き 0 で何も変わっていない。機能ごと無くなれば、その機能の升は全部変わる。"""
        if self.there(cell) and not self.there(cell, src):
            return True
        was, now = ({self.shown(c, x) for c, at in self.cells.items() if at == self.cells[cell]} - {None} for x in (self.src, src))
        return self.shown(cell) != self.shown(cell, src) and bool({self.shown(cell), self.shown(cell, src)} & (was ^ now))

    def arrive(self, src, early=()):
        """原本が src になると入る物を、反映した物に足す。升の文が、その件の後の文か、その後に承認した件の後の文（2 件を 1 つの依頼で入れた形）に変われば、入る。承認の前に入れる件は early。
        やめられている件は、その件の後の文そのものが入ったときに入る（履歴に残る事実なので、後でまた効いたときに使える）。"""
        # 消す件は、差し引き 0 で残っていた前の文が、後の依頼で無くなったときに入る
        rows = lambda x, at: {self.shown(c, x) for c, y in self.cells.items() if y == at}   # noqa: E731
        come = [*self.asked(), *early]
        gone = {c for k in come for c, (a, b) in k["lines"].items() if b is None and a in rows(self.src, self.cells[c]) - rows(src, self.cells[c])}
        self.entered |= {(k["id"], cell) for n, k in enumerate(come) for cell in k["lines"] if cell in gone or self.moved(cell, src) and (
            not self.there(cell, src) or self.shown(cell, src) in {x["lines"][cell][1] for x in come[n:] if cell in x["lines"]})}
        alive = {k["id"] for k in self.effective()}
        self.entered |= {(k["id"], c) for k in self.order if k["id"] not in alive for c, (_, b) in k["lines"].items() if self.moved(c, src) and self.shown(c, src) == b}

    def merge(self, src):
        """反映の変更が main に入った。"""
        self.arrive(src)
        self.src = dict(src)
        self.commit()

    def freeze(self):
        out = self.waiting(self.version + 1)
        self.version, self.first = self.version + 1, {}
        self.w.tags[f"spec/v{self.version}"] = len(self.w.commits) - 1
        self.frozen |= {k["id"] for k in self.order} - out
        self.sealed |= {k["id"]: self.version for k in self.asked() if k["id"] in self.seen and k["id"] not in self.sealed}


# ---- 道具に聞く
def warned(world, code):
    return any(c == code for _, c, _, _ in CF.check(world.root))


def errors(world, release=None, gate=None):
    return [(c, m) for lv, c, _, m in CF.check(world.root, release, gate) if lv == "error"]


def reviewed(world, cid):
    """確かめの記録を頼む。断られたら None。作業ツリーは元に戻す。"""
    try:
        return CF.reviewed(world.root, cid, "設計の担当", today="2027-01-12")
    except ValueError:
        return None
    finally:
        world.work[impact.REVIEWS] = ""
