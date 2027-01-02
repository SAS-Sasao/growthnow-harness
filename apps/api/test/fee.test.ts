/** 料金の単体の試験。番号は単体テスト仕様と対応する。 */
import assert from "node:assert/strict";
import { test } from "node:test";
import { fee } from "../src/fee.ts";

test("UT-001 3 時間ちょうどは基本の料金", () => {
  assert.equal(fee(3), 300);
});

test("UT-002 3 時間を 1 時間超える", () => {
  assert.equal(fee(4), 400);
});

test("UT-003 上限を超える", () => {
  assert.equal(fee(11), 1000);
});
