const DEFAULT_USD_TO_INR = Number(process.env.NEXT_PUBLIC_USD_TO_INR_RATE || "93.66");

export function getUsdToInrRate(): number {
  return Number.isFinite(DEFAULT_USD_TO_INR) && DEFAULT_USD_TO_INR > 0
    ? DEFAULT_USD_TO_INR
    : 93.66;
}

export function usdToInr(usd: number, rate = getUsdToInrRate()): number {
  return (Number(usd) || 0) * rate;
}

export function formatINR(usd: number, rate = getUsdToInrRate()): string {
  const inr = usdToInr(usd, rate);
  if (inr === 0) return "₹0.00";
  if (inr < 0.01) return `₹${inr.toFixed(4)}`;
  if (inr < 1) return `₹${inr.toFixed(3)}`;
  return `₹${inr.toFixed(2)}`;
}

export function formatINRValue(inr: number): string {
  const val = Number(inr) || 0;
  if (val === 0) return "₹0.00";
  if (val < 0.01) return `₹${val.toFixed(4)}`;
  if (val < 1) return `₹${val.toFixed(3)}`;
  return `₹${val.toFixed(2)}`;
}
