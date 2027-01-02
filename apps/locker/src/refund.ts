/** 途中で返したときの返金を出す。 */
export function refund(paid: number, used: number): number {
  return Math.max(0, paid - used);
}
