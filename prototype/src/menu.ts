export const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Следующий индекс при обходе фокуса по кругу; -1, если элементов нет. */
export function nextFocusIndex(length: number, index: number, backwards = false): number {
  if (length <= 0) return -1;
  if (index < 0) return backwards ? length - 1 : 0;
  return (index + (backwards ? -1 : 1) + length) % length;
}
