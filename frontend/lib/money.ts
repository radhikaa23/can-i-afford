export function formatMoney(value: string | number | null | undefined, currency: string) {
  return new Intl.NumberFormat(undefined, {
    style: "currency",
    currency: /^[A-Za-z]{3}$/.test(currency) ? currency.toUpperCase() : "INR",
    maximumFractionDigits: 0,
  }).format(Number(value ?? 0));
}

