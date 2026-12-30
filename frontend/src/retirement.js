/**
 * Coast FIRE math. Plain functions with no React so they can be tested (retirement.test.js).
 *
 * Everything is in today's dollars. Money grows by the real return: the expected return minus fees,
 * adjusted for inflation the exact way, (1 + return − fees) / (1 + inflation) − 1.
 *
 *   FIRE number  what you need invested on the day you retire: the yearly spending your portfolio has to
 *                cover (after Social Security and any pension, grossed up for tax on pre-tax money) divided
 *                by the withdrawal rate, plus a bridge that pays the full Social Security amount for each
 *                year between retiring and claiming it.
 *   Coast number the FIRE number discounted back to an age: what, invested then, grows into the FIRE
 *                number by retirement with nothing more added.
 *   Access       money sits in pots that open at different ages: brokerage and cash any time, IRAs at 59½,
 *                401(k)s at 59½ (55 with the Rule of 55), HSAs at 65. Retiring before a pot opens, the
 *                pots already open have to pay every year until it does. So for each opening age after you
 *                retire there is a second test: the pots open before it must cover the withdrawals before it.
 *   Coast age    when your balance, growing with your monthly contributions, first passes every test.
 *                From then on contributions are optional; your paycheck only has to cover your spending.
 *
 * Not modelled: taxes on a taxable account's gains, withdrawing Roth contributions or 72(t) payments before
 * 59½, RMDs, healthcare before Medicare, or years that return more or less than the average.
 */

export const RANGE = 0.01; // the "returns 1 point higher or lower" comparison

/** Pots, by when they open. 'any' is brokerage and cash. */
export const POTS = ['any', '401k', 'ira', 'hsa'];
export const POT_LABEL = { any: 'Brokerage and cash', '401k': '401(k)s', ira: 'IRAs', hsa: 'HSAs' };

/** The age a pot's money can be withdrawn without the 10% penalty. */
export function unlockAge(pot, p) {
  if (pot === '401k') return p.ruleOf55 && p.retireAge >= 55 ? 55 : 59.5;
  if (pot === 'ira') return 59.5;
  if (pot === 'hsa') return 65; // any time for medical costs; we plan as if it's for everything else
  return 0;
}

/** The yearly return after fees and inflation. */
export const realReturn = (p) => (1 + p.returnRate - (p.fees || 0)) / (1 + p.inflation) - 1;

/** The share of each dollar withdrawn that's left after income tax on the pre-tax part of the money. */
const keepRate = (p) => {
  const k = 1 - (p.pretaxShare || 0) * (p.taxRate || 0);
  return k > 0 ? k : 1;
};

/** Balances by pot; without pots, everything counts as reachable any time. */
const potsOf = (p) => ({ any: 0, '401k': 0, ira: 0, hsa: 0, ...(p.pots || { any: p.balance }) });

/**
 * The portfolio you need at retirement, in today's dollars.
 * @returns {{ total, steady, bridge, need, gapYears }}
 *   steady: the part sized by the withdrawal rate; bridge: extra to cover the years before Social Security
 *   starts; need: the yearly amount the portfolio pays once Social Security has started (before tax).
 */
export function fireNumber(p) {
  const keep = keepRate(p);
  const income = Math.max(0, p.spending - (p.pension || 0)); // what's left after a pension, which starts at retirement
  const need = Math.max(0, income - (p.socialSecurity || 0));
  const steady = need / keep / p.withdrawalRate;
  // Before Social Security starts, the portfolio also pays what it will later cover, for each year of the gap.
  const gapYears = p.socialSecurity > 0 ? Math.max(0, p.ssAge - p.retireAge) : 0;
  const perYear = (income - need) / keep;
  const r = realReturn(p);
  let bridge = 0;
  for (let k = 0; k < gapYears; k += 1) bridge += perYear / (1 + r) ** k; // withdrawn at the start of each year
  return { total: steady + bridge, steady, bridge, need, gapYears };
}

/** What you need invested at a given age (up to retirement) to coast to the FIRE number. */
export function coastNumber(p, atAge = p.age) {
  const years = Math.max(0, p.retireAge - atAge);
  return fireNumber(p).total / (1 + realReturn(p)) ** years;
}

/** The year's withdrawal at an age in retirement (today's dollars, grossed up for tax). */
function withdrawalAt(p, age) {
  const ss = p.socialSecurity > 0 && age >= p.ssAge ? p.socialSecurity : 0;
  return Math.max(0, p.spending - (p.pension || 0) - ss) / keepRate(p);
}

/** Value at retirement of every withdrawal from retiring until `age` (a part year counts in part). */
export function neededBefore(p, age) {
  const r = realReturn(p);
  let pv = 0;
  for (let y = 0; p.retireAge + y < age; y += 1) {
    const part = Math.min(1, age - p.retireAge - y);
    pv += (withdrawalAt(p, p.retireAge + y) * part) / (1 + r) ** y;
  }
  return pv;
}

/**
 * The access tests: one for each age after retiring when a pot you have (or are saving into) opens.
 * @returns [{ age, need, pots }]  need: value at retirement of the withdrawals before that age;
 *   pots: the pots open before it, which have to cover them.
 */
export function accessGates(p) {
  const bal = potsOf(p);
  const target = contributionTargets(p);
  const ages = [...new Set(POTS.filter((k) => k !== 'any' && (bal[k] > 0 || target[k] > 0))
    .map((k) => unlockAge(k, p)).filter((a) => a > p.retireAge))].sort((a, b) => a - b);
  return ages.map((age) => ({ age, need: neededBefore(p, age), pots: POTS.filter((k) => unlockAge(k, p) < age) }));
}

/** How each dollar of saving splits across pots: lockedShare to retirement accounts, split like their balances. */
function contributionTargets(p) {
  const bal = potsOf(p);
  const locked = (p.lockedShare ?? 0);
  const lockedPots = ['401k', 'ira', 'hsa'];
  const lockedTotal = lockedPots.reduce((s, k) => s + bal[k], 0);
  const out = { any: 1 - locked, '401k': 0, ira: 0, hsa: 0 };
  if (lockedTotal > 0) lockedPots.forEach((k) => { out[k] = (locked * bal[k]) / lockedTotal; });
  else out['401k'] = locked;
  return out;
}

/**
 * Month by month to retirement: contributions go in at the end of each month until every test passes,
 * then stop. Ages are fractional (age + months / 12).
 * @returns {{ coastMonths, coastAge, coastingNow, rows, atRetirement, target, gates, short }}
 *   coastMonths: months from now until you can stop saving (0 if you already can); null if not before retiring.
 *   rows: one per year: { age, balance (with contributions until coasting), reachable (the part in pots open
 *   by the first test), coastOnly (no more contributions from today), coastLine (the coast number) }.
 *   short: if you never coast, the tests still failing at retirement: [{ age, need, have }] (age null = the total).
 */
export function project(p) {
  const r = realReturn(p);
  const m = (1 + r) ** (1 / 12) - 1;
  const months = Math.max(0, Math.round((p.retireAge - p.age) * 12));
  const target = fireNumber(p).total;
  const gates = accessGates(p);
  const split = contributionTargets(p);
  const monthly = (p.contribution || 0) / 12;
  const discount = (k) => (1 + r) ** ((months - k) / 12);
  const b = potsOf(p);
  const sum = (keys) => keys.reduce((s, k) => s + b[k], 0);
  const failing = (k) => {
    const d = discount(k);
    const out = [];
    if (sum(POTS) < target / d - 0.005) out.push({ age: null, need: target / d, have: sum(POTS) });
    gates.forEach((g) => { if (sum(g.pots) < g.need / d - 0.005) out.push({ age: g.age, need: g.need / d, have: sum(g.pots) }); });
    return out;
  };
  const start = sum(POTS);
  let coastMonths = null;
  const rows = [];
  for (let k = 0; k <= months; k += 1) {
    if (coastMonths === null && failing(k).length === 0) coastMonths = k;
    if (k % 12 === 0 || k === months) {
      rows.push({
        age: p.age + k / 12, balance: sum(POTS), reachable: gates.length ? sum(gates[0].pots) : null,
        coastOnly: start * (1 + m) ** k, coastLine: target / discount(k),
      });
    }
    if (k < months) POTS.forEach((key) => { b[key] = b[key] * (1 + m) + (coastMonths === null ? monthly * split[key] : 0); });
  }
  return {
    coastMonths,
    coastAge: coastMonths === null ? null : p.age + coastMonths / 12,
    coastingNow: coastMonths === 0,
    rows,
    atRetirement: sum(POTS),
    target,
    gates,
    short: coastMonths === null ? failing(months) : [],
    // Each access test on the day you retire, on this path: { age, need, have }.
    gatesAtRetirement: gates.map((g) => ({ age: g.age, pots: g.pots, need: g.need, have: sum(g.pots) })),
  };
}

/** If you stopped contributing today: the balance at retirement and the age it would reach the FIRE number. */
export function stopToday(p, maxAge = 100) {
  const r = realReturn(p);
  const target = fireNumber(p).total;
  const years = Math.max(0, p.retireAge - p.age);
  const atRetirement = p.balance * (1 + r) ** years;
  let reachAge = null;
  if (p.balance >= target) reachAge = p.age;
  else if (p.balance > 0 && r > 0) {
    // FIRE number fixed at the planned retirement's size; when would coasting alone get there?
    const t = Math.log(target / p.balance) / Math.log(1 + r);
    if (p.age + t <= maxAge) reachAge = p.age + t;
  }
  return { atRetirement, share: target > 0 ? atRetirement / target : 1, reachAge };
}

/**
 * The monthly contribution (split as you save now) that lets you coast within `years` from now.
 * 0 if you already can without saving; null if `years` goes past retirement or no amount gets there.
 */
export function monthlyToCoastIn(p, years) {
  const n = Math.round(years * 12);
  const months = Math.round((p.retireAge - p.age) * 12);
  if (n <= 0 || n > months) return null;
  const ok = (yearly) => {
    const c = project({ ...p, contribution: yearly }).coastMonths;
    return c !== null && c <= n;
  };
  if (ok(0)) return 0;
  let hi = 1000;
  while (!ok(hi)) {
    hi *= 2;
    if (hi > 1e9) return null; // e.g. all saving goes into pots that open too late
  }
  let lo = hi / 2;
  for (let i = 0; i < 40 && hi - lo > 1; i += 1) {
    const mid = (lo + hi) / 2;
    if (ok(mid)) hi = mid; else lo = mid;
  }
  return hi / 12;
}

/** Plan inputs from the page's saved plan + defaults + accounts; null until a birth year is known. */
export function toInputs(plan, data, year) {
  if (!plan.birth_year) return null;
  const pretax = data.total > 0 ? (data.by_tax.pretax || 0) / data.total : 0;
  const pots = { any: 0, '401k': 0, ira: 0, hsa: 0 };
  (data.accounts || []).filter((a) => a.included).forEach((a) => { pots[a.access || 'any'] += a.balance; });
  if (!data.accounts) pots.any = data.total;
  return {
    age: year - plan.birth_year, retireAge: plan.retire_age,
    balance: data.total, pots, pretaxShare: pretax, contribution: plan.contribution, lockedShare: plan.locked_share,
    ruleOf55: !!plan.rule_of_55,
    returnRate: plan.return_rate, fees: plan.fees, inflation: plan.inflation,
    spending: plan.spending, socialSecurity: plan.social_security, ssAge: plan.ss_age, pension: plan.pension,
    withdrawalRate: plan.withdrawal_rate, taxRate: plan.tax_rate,
  };
}
