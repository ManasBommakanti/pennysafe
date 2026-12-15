/**
 * Stats for the Spending and People pages. Plain functions with no React so they can be tested (stats.test.js).
 * Category keys are strings: the category id, or "none" for uncategorized.
 */

export const catKey = (id) => (id === null || id === undefined ? 'none' : String(id));

const round2 = (n) => Math.round(n * 100) / 100;

/** Average, median, highest and lowest of [{ month, total }]; null when there are no months. */
export function summarize(months) {
  if (!months.length) return null;
  const totals = months.map((m) => m.total);
  const sum = totals.reduce((s, v) => s + v, 0);
  const sorted = [...totals].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  const median = sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  const average = sum / months.length;
  // Ties go to the most recent month, which is the one people remember.
  const max = months.reduce((a, b) => (b.total >= a.total ? b : a));
  const min = months.reduce((a, b) => (b.total <= a.total ? b : a));
  return {
    months: months.length, total: round2(sum), average: round2(average), median: round2(median),
    max, min, above: months.filter((m) => m.total > average + 0.005).length,
  };
}

/** Monthly totals from /api/spending/monthly rows, leaving out the excluded category keys. */
export function monthlyTotals(rows, excluded) {
  return rows.map((r) => ({
    month: r.month,
    total: round2(Object.entries(r.by_category).reduce((s, [k, v]) => (excluded.has(k) ? s : s + v), 0)),
  }));
}

/** Calendar months a period touches: 2026-11-15 to 2026-12-03 is 2. */
export function monthsInPeriod(start, end) {
  const [sy, sm] = start.split('-').map(Number);
  const [ey, em] = end.split('-').map(Number);
  return Math.max(1, (ey - sy) * 12 + (em - sm) + 1);
}

/**
 * People-page stats for one direction ('sent' or 'received') over a period of `months` months.
 * payments: [{ date, amount, payee, category_id }], amounts signed (money in is positive).
 */
export function peopleStats(payments, { direction, excluded, months }) {
  const rows = payments.filter((p) => (direction === 'sent' ? p.amount < 0 : p.amount > 0) && !excluded.has(catKey(p.category_id)));
  const describe = (list) => {
    const byMonth = {};
    let largest = null;
    for (const p of list) {
      const amt = Math.abs(p.amount);
      byMonth[p.date.slice(0, 7)] = (byMonth[p.date.slice(0, 7)] || 0) + amt;
      if (!largest || amt > largest.amount) largest = { amount: amt, date: p.date, payee: p.payee };
    }
    const total = round2(list.reduce((s, p) => s + Math.abs(p.amount), 0));
    const top = Object.entries(byMonth).reduce((a, [month, t]) => (!a || t >= a.total ? { month, total: round2(t) } : a), null);
    return {
      count: list.length, total, perMonth: round2(total / months), average: list.length ? round2(total / list.length) : 0,
      topMonth: top, largest, activeMonths: Object.keys(byMonth).length,
    };
  };
  const byPayee = {};
  rows.forEach((p) => (byPayee[p.payee] = byPayee[p.payee] || []).push(p));
  const people = Object.entries(byPayee).map(([payee, list]) => ({ payee, ...describe(list) }))
    .sort((a, b) => b.total - a.total || a.payee.localeCompare(b.payee));
  return { overall: describe(rows), people };
}
