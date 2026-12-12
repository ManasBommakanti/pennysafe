/**
 * Retirement math, year by year. Plain functions with no React so they can be tested (retirement.test.js).
 *
 * Model, per year of age:
 *   working:  balance grows by the pre-retirement return, then this year's contribution is added
 *             (contributions rise by contributionGrowth a year and stop at retirement).
 *   retired:  spending (rising with inflation) minus Social Security (also rising, from ssAge) is withdrawn at
 *             the start of the year, grossed up for income tax on the pre-tax share of the money; the rest grows
 *             by the post-retirement return.
 * Amounts in "real" fields are in today's dollars (divided by inflation since today).
 * Not modelled: taxes on a taxable account's gains, RMDs, penalties for early withdrawals, Social Security
 * taxation. It's a planning estimate, not tax advice.
 */

export const DEFAULT_RANGE = 0.02; // the optimistic/pessimistic band: returns this much higher and lower

/**
 * @param {object} p
 *   age, retireAge, planToAge: whole years
 *   balance: today's total; pretaxShare: 0-1, the part that's taxed when withdrawn
 *   contribution: per year now; contributionGrowth, returnPre, returnPost, inflation, taxRate: fractions
 *   spending: per year in retirement, in today's dollars; socialSecurity: per year in today's dollars, from ssAge
 */
export function project(p) {
  const rows = [{ age: p.age, balance: p.balance, real: p.balance, phase: p.age >= p.retireAge ? 'retired' : 'working', withdrawal: 0 }];
  let b = p.balance;
  let depletedAge = null;
  let atRetirement = p.age >= p.retireAge ? p.balance : null;
  const keep = 1 - (p.pretaxShare || 0) * (p.taxRate || 0); // what's left of each dollar withdrawn after tax
  for (let t = 0, age = p.age; age < p.planToAge; t += 1, age += 1) {
    const prices = (1 + p.inflation) ** t;
    let withdrawal = 0;
    if (age < p.retireAge) {
      b = b * (1 + p.returnPre) + p.contribution * (1 + p.contributionGrowth) ** t;
    } else {
      const ss = age >= p.ssAge ? p.socialSecurity * prices : 0;
      const need = Math.max(0, p.spending * prices - ss) / (keep > 0 ? keep : 1);
      withdrawal = Math.min(b, need);
      if (need > b + 0.005 && depletedAge === null) depletedAge = age;
      b = (b - withdrawal) * (1 + p.returnPost);
    }
    const next = age + 1;
    if (next === p.retireAge) atRetirement = b;
    const realDiv = (1 + p.inflation) ** (t + 1);
    rows.push({ age: next, balance: b, real: b / realDiv, phase: next >= p.retireAge ? 'retired' : 'working', withdrawal: withdrawal / prices });
  }
  const yearsToRetire = Math.max(0, p.retireAge - p.age);
  return {
    rows,
    depletedAge, // first age the money can't cover the year's spending; null if it lasts to planToAge
    atRetirement: atRetirement ?? b,
    atRetirementReal: (atRetirement ?? b) / (1 + p.inflation) ** yearsToRetire,
    endBalance: b,
    endReal: b / (1 + p.inflation) ** Math.max(0, p.planToAge - p.age),
  };
}

export const lasts = (p) => project(p).depletedAge === null;

/** Nest egg needed at retirement, in today's dollars, by the withdrawal-rate rule (e.g. the 4% rule). */
export function target(p) {
  const keep = 1 - (p.pretaxShare || 0) * (p.taxRate || 0);
  // Social Security counts only if it starts by retirement; a later start is covered by the year-by-year check.
  const ss = p.ssAge <= p.retireAge ? p.socialSecurity : 0;
  return Math.max(0, p.spending - ss) / (keep > 0 ? keep : 1) / p.withdrawalRate;
}

/** Smallest yearly contribution (today) that makes the money last to planToAge; null if even 10x spending won't. */
export function neededContribution(p) {
  if (p.age >= p.retireAge) return null;
  if (lasts({ ...p, contribution: 0 })) return 0;
  let lo = 0;
  let hi = Math.max(p.spending, 1000) * 10;
  if (!lasts({ ...p, contribution: hi })) return null;
  for (let i = 0; i < 50 && hi - lo > 1; i += 1) {
    const mid = (lo + hi) / 2;
    if (lasts({ ...p, contribution: mid })) hi = mid; else lo = mid;
  }
  return hi;
}

/** Earliest whole age (from next year, up to maxAge) at which retiring still lasts to planToAge; null if none. */
export function earliestRetirement(p, maxAge = 80) {
  for (let ra = p.age + 1; ra <= Math.min(maxAge, p.planToAge - 1); ra += 1) {
    if (lasts({ ...p, retireAge: ra })) return ra;
  }
  return null;
}

/** Plan inputs from the page's saved plan + defaults + account totals; null until a birth year is known. */
export function toInputs(plan, totals, year) {
  if (!plan.birth_year) return null;
  const pretax = totals.total > 0 ? (totals.by_tax.pretax || 0) / totals.total : 0;
  return {
    age: year - plan.birth_year, retireAge: plan.retire_age, planToAge: plan.plan_to_age,
    balance: totals.total, pretaxShare: pretax,
    contribution: plan.contribution, contributionGrowth: plan.contribution_growth,
    returnPre: plan.return_pre, returnPost: plan.return_post, inflation: plan.inflation,
    spending: plan.spending, socialSecurity: plan.social_security, ssAge: plan.ss_age,
    withdrawalRate: plan.withdrawal_rate, taxRate: plan.tax_rate,
  };
}
