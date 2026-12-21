/** Database ids are PostgreSQL int4: the API answers 422 outside 1…2³¹−1, so such a URL is "not found". */
export const MAX_ID = 2 ** 31 - 1;

export function isValidId(n: number): boolean {
  return Number.isInteger(n) && n >= 1 && n <= MAX_ID;
}
