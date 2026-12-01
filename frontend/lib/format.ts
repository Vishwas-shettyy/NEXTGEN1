// Indian number formatting (RULES.md §1.12): ₹1,20,000 · 320 t/month.

const IN_NUMBER = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });

export function formatNumber(n: number): string {
  return IN_NUMBER.format(n);
}

/** ₹1,20,000 or −₹150 (a negative price is a gate fee the supplier pays). */
export function formatRupees(n: number): string {
  return n < 0 ? `−₹${IN_NUMBER.format(-n)}` : `₹${IN_NUMBER.format(n)}`;
}

/**
 * Parse what a person types into a number box: "1,20,000", "₹ 1200", "-150", "4.2".
 * Returns null for empty or unreadable input.
 */
export function parseNumber(raw: string): number | null {
  const cleaned = raw.replace(/[₹,\s]/g, "").replace(/^rs\.?/i, "").replace(/[−–]/g, "-");
  if (cleaned === "" || !/^-?\d*\.?\d+$/.test(cleaned)) return null;
  const n = Number(cleaned);
  return Number.isFinite(n) ? n : null;
}
