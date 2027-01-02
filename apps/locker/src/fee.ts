/** 預けた時間から料金を出す。 */
const BASE_HOURS = 3;
const BASE_YEN = 300;
const EXTRA_YEN = 100;
const MAX_YEN = 1000;

/** 基本の時間を超えた分を足し、上限で止める。 */
export function fee(hours: number): number {
  const extra = Math.max(0, hours - BASE_HOURS) * EXTRA_YEN;
  return Math.min(BASE_YEN + extra, MAX_YEN);
}
