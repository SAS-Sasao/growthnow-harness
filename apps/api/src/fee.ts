/** 預けた時間から料金を出す。 */
export function fee(hours: number): number {
  return Math.min(300 + Math.max(0, hours - 3) * 100, 1000);
}
