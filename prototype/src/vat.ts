// НДС сметы и предложения. Ставка задаётся в процентах от суммы без НДС.
// Суммы округляются до копеек так же, как стоимость нормо-часов в offer.ts.

export const vatDefault = 5;
export const vatLimit = 100;

// Приводит введённую ставку к допустимому проценту. Пустое значение даёт ставку по умолчанию.
export function vatRate(value: unknown) {
  if (value == null || value === '') return vatDefault;
  const n = Number(value);
  if (!Number.isFinite(n)) return vatDefault;
  return Math.min(vatLimit, Math.max(0, n));
}

// НДС = сумма без НДС × ставка / 100; с НДС = сумма без НДС + НДС.
export function vatAmounts(amount: number, rate: number) {
  const net = Math.round(amount * 100) / 100;
  const vat = Math.round(net * vatRate(rate)) / 100;
  return { net, vat, gross: Math.round((net + vat) * 100) / 100 };
}
