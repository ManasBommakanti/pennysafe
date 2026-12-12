// Run with: npm test  (Node's built-in test runner; no extra packages)
import assert from 'node:assert/strict';
import test from 'node:test';
import { earliestRetirement, lasts, neededContribution, project, target, toInputs } from './retirement.js';

const base = {
  age: 30, retireAge: 65, planToAge: 95, balance: 100000, pretaxShare: 0, contribution: 10000, contributionGrowth: 0,
  returnPre: 0.07, returnPost: 0.05, inflation: 0.03, spending: 60000, socialSecurity: 0, ssAge: 67, withdrawalRate: 0.04, taxRate: 0.15,
};
const close = (a, b, tol = 0.01) => assert.ok(Math.abs(a - b) <= tol * Math.max(1, Math.abs(b)), `${a} vs ${b}`);

test('working years compound and add contributions at year end', () => {
  const p = { ...base, retireAge: 32, planToAge: 33, spending: 0 };
  const r = project(p);
  close(r.rows[1].balance, 100000 * 1.07 + 10000, 1e-9);
  close(r.rows[2].balance, (100000 * 1.07 + 10000) * 1.07 + 10000, 1e-9);
  close(r.atRetirement, r.rows[2].balance, 1e-9);
  close(r.atRetirementReal, r.rows[2].balance / 1.03 ** 2, 1e-9);
});

test('a balance with no growth and no inflation lasts exactly balance / spending years', () => {
  const p = { ...base, age: 65, retireAge: 65, planToAge: 75, balance: 500000, returnPost: 0, inflation: 0, spending: 50000, taxRate: 0 };
  assert.equal(project(p).depletedAge, null);
  assert.equal(project({ ...p, planToAge: 76 }).depletedAge, 75);
});

test('tax on pre-tax money and Social Security change the withdrawals', () => {
  const p = { ...base, age: 65, retireAge: 65, planToAge: 66, balance: 1e6, inflation: 0, spending: 50000 };
  close(project({ ...p, pretaxShare: 1, taxRate: 0.2 }).rows[1].withdrawal, 62500, 1e-9);
  close(project({ ...p, socialSecurity: 20000, ssAge: 65, taxRate: 0 }).rows[1].withdrawal, 30000, 1e-9);
  close(project({ ...p, socialSecurity: 20000, ssAge: 70, taxRate: 0 }).rows[1].withdrawal, 50000, 1e-9);
});

test('target follows the withdrawal-rate rule', () => {
  close(target({ ...base, pretaxShare: 0 }), 60000 / 0.04, 1e-9);
  close(target({ ...base, socialSecurity: 20000, ssAge: 65 }), 40000 / 0.04, 1e-9);
  close(target({ ...base, socialSecurity: 20000, ssAge: 67 }), 60000 / 0.04, 1e-9); // starts after retiring
  close(target({ ...base, pretaxShare: 1, taxRate: 0.2 }), 60000 / 0.8 / 0.04, 1e-9);
});

test('needed contribution is the smallest that lasts', () => {
  const c = neededContribution(base);
  assert.ok(c > 0 && lasts({ ...base, contribution: c }) && !lasts({ ...base, contribution: c - 50 }));
  assert.equal(neededContribution({ ...base, balance: 1e8 }), 0);
});

test('earliest retirement is the first age that lasts', () => {
  const ra = earliestRetirement(base);
  assert.ok(ra && lasts({ ...base, retireAge: ra }) && !lasts({ ...base, retireAge: ra - 1 }));
  assert.equal(earliestRetirement({ ...base, balance: 0, contribution: 0 }), null);
});

test('inputs need a birth year and take the pre-tax share from the accounts', () => {
  const plan = { birth_year: 1990, retire_age: 65, plan_to_age: 95, contribution: 1, contribution_growth: 0, return_pre: 0.07,
    return_post: 0.05, inflation: 0.03, spending: 1, social_security: 0, ss_age: 67, withdrawal_rate: 0.04, tax_rate: 0.1 };
  const totals = { total: 200, by_tax: { pretax: 50 } };
  assert.equal(toInputs({ ...plan, birth_year: null }, totals, 2026), null);
  const i = toInputs(plan, totals, 2026);
  assert.equal(i.age, 36);
  assert.equal(i.pretaxShare, 0.25);
});
