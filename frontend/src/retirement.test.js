// Run with: npm test  (Node's built-in test runner; no extra packages)
import assert from 'node:assert/strict';
import test from 'node:test';
import { accessGates, coastNumber, fireNumber, monthlyToCoastIn, neededBefore, project, realReturn, stopToday, toInputs, unlockAge } from './retirement.js';

const base = {
  age: 30, retireAge: 65, balance: 50000, pretaxShare: 0, contribution: 12000, returnRate: 0.07, fees: 0, inflation: 0.03,
  spending: 40000, socialSecurity: 0, ssAge: 67, pension: 0, withdrawalRate: 0.04, taxRate: 0.15,
};
const close = (a, b, tol = 0.001) => assert.ok(Math.abs(a - b) <= tol * Math.max(1, Math.abs(b)), `${a} vs ${b}`);

test('real return divides out inflation and takes off fees', () => {
  close(realReturn(base), 1.07 / 1.03 - 1, 1e-12);
  close(realReturn({ ...base, fees: 0.01 }), 1.06 / 1.03 - 1, 1e-12);
});

test('coast number matches the textbook example', () => {
  // $40,000 at 4% → $1,000,000; 7% return, 3% inflation, 35 years → about $263,555 (investcalculator.io's worked example).
  close(fireNumber(base).total, 1e6, 1e-12);
  close(coastNumber(base), 263555, 0.0005);
  // $50,000 at 4%, 5% real, 30 years → $289,222.
  close(coastNumber({ ...base, spending: 50000, inflation: 0, returnRate: 0.05, retireAge: 60 }), 289222, 0.0005);
  // At retirement the coast number is the FIRE number.
  close(coastNumber(base, 65), 1e6, 1e-12);
});

test('Social Security and a pension shrink the FIRE number; tax on pre-tax money grows it', () => {
  close(fireNumber({ ...base, socialSecurity: 20000, ssAge: 65 }).total, 20000 / 0.04, 1e-12);
  close(fireNumber({ ...base, pension: 10000 }).total, 30000 / 0.04, 1e-12);
  close(fireNumber({ ...base, pretaxShare: 1, taxRate: 0.2 }).total, 40000 / 0.8 / 0.04, 1e-12);
  assert.equal(fireNumber({ ...base, socialSecurity: 60000, ssAge: 65 }).total, 0); // covers everything
});

test('claiming Social Security after retiring adds a bridge for the gap years', () => {
  const f = fireNumber({ ...base, socialSecurity: 20000, ssAge: 67, inflation: 0, returnRate: 0 });
  assert.equal(f.gapYears, 2);
  close(f.steady, 20000 / 0.04, 1e-12);
  close(f.bridge, 40000, 1e-12); // two years of the $20k Social Security will later pay, with no growth
  const g = fireNumber({ ...base, socialSecurity: 20000, ssAge: 67, inflation: 0, returnRate: 0.05 });
  close(g.bridge, 20000 + 20000 / 1.05, 1e-12);
  // A Social Security bigger than the spending only bridges the spending.
  close(fireNumber({ ...base, socialSecurity: 50000, ssAge: 66, inflation: 0, returnRate: 0 }).bridge, 40000, 1e-12);
});

test('you coast the month your balance reaches the moving coast number, then contributions stop', () => {
  const r = project(base);
  assert.ok(r.coastMonths > 0);
  const k = r.coastMonths;
  // Rebuild the balance by hand: it's below the line the month before and at or above it at k.
  const m = (1 + realReturn(base)) ** (1 / 12) - 1;
  let b = base.balance;
  for (let i = 0; i < k - 1; i += 1) b = b * (1 + m) + 1000;
  assert.ok(b < coastNumber(base, base.age + (k - 1) / 12));
  b = b * (1 + m) + 1000;
  assert.ok(b >= coastNumber(base, base.age + k / 12) - 0.01);
  // After coasting the balance grows only by returns and lands on the FIRE number (or above) at retirement.
  assert.ok(r.atRetirement >= r.target - 1);
  close(r.atRetirement, r.target, 0.002);
  assert.equal(r.rows[0].age, 30);
  assert.equal(r.rows.at(-1).age, 65);
});

test('already coasting, and never coasting', () => {
  assert.equal(project({ ...base, balance: 1e6 }).coastMonths, 0);
  assert.ok(project({ ...base, balance: 1e6 }).coastingNow);
  assert.equal(project({ ...base, balance: 0, contribution: 0 }).coastMonths, null);
});

test('stopping today lands short and reaches the FIRE number later', () => {
  const p = { ...base, balance: 200000 };
  const s = stopToday(p);
  close(s.atRetirement, 200000 * (1 + realReturn(p)) ** 35, 1e-12);
  close(s.share, s.atRetirement / 1e6, 1e-12);
  assert.ok(s.reachAge > 65 && s.reachAge < 100);
  close(200000 * (1 + realReturn(p)) ** (s.reachAge - 30), 1e6, 1e-9);
  assert.equal(stopToday({ ...base, balance: 2e6 }).reachAge, 30);
  assert.equal(stopToday(base).reachAge, null); // $50k at 3.9% real takes past 100
});

test('monthly needed to coast by a date is exactly enough', () => {
  const c = monthlyToCoastIn(base, 10);
  assert.ok(c > 0);
  const r = project({ ...base, contribution: c * 12 });
  assert.ok(Math.abs(r.coastMonths - 120) <= 1);
  assert.ok(project({ ...base, contribution: c * 12 * 0.98 }).coastMonths > 120);
  assert.equal(monthlyToCoastIn({ ...base, balance: 1e6 }, 5), 0);
  assert.equal(monthlyToCoastIn(base, 40), null); // past retirement
});

test('pots open at their ages; the Rule of 55 opens 401(k)s only when you retire at 55 or later', () => {
  assert.equal(unlockAge('any', base), 0);
  assert.equal(unlockAge('ira', base), 59.5);
  assert.equal(unlockAge('hsa', base), 65);
  assert.equal(unlockAge('401k', base), 59.5);
  assert.equal(unlockAge('401k', { ...base, retireAge: 56, ruleOf55: true }), 55);
  assert.equal(unlockAge('401k', { ...base, retireAge: 50, ruleOf55: true }), 59.5);
});

test('withdrawals before an age count in part for a part year', () => {
  const p = { ...base, retireAge: 55, inflation: 0, returnRate: 0, taxRate: 0 };
  close(neededBefore(p, 59.5), 40000 * 4.5, 1e-12);
  close(neededBefore({ ...p, socialSecurity: 10000, ssAge: 57 }, 59.5), 40000 * 2 + 30000 * 2.5, 1e-12);
  assert.equal(neededBefore(p, 50), 0);
});

test('retiring after every pot opens has no access tests', () => {
  assert.deepEqual(accessGates({ ...base, retireAge: 65, pots: { any: 1, '401k': 1, ira: 1, hsa: 1 } }), []);
  assert.deepEqual(accessGates({ ...base, retireAge: 60, pots: { any: 1, '401k': 1, ira: 1 } }), []);
});

test('retiring early needs reachable money to bridge to 59½', () => {
  const p = { ...base, age: 30, retireAge: 50, balance: 1e6, pots: { any: 0, '401k': 1e6, ira: 0, hsa: 0 }, lockedShare: 1 };
  const g = accessGates(p);
  assert.deepEqual(g.map((x) => [x.age, x.pots]), [[59.5, ['any']]]);
  // $1M in a 401(k) is past the total coast number, but none of it can pay for ages 50 to 59½.
  assert.ok(1e6 > coastNumber(p));
  const r = project(p);
  assert.equal(r.coastMonths, null); // all saving goes into the 401(k), so the bridge never fills
  assert.equal(r.short.length, 1);
  assert.equal(r.short[0].age, 59.5);
  close(r.short[0].need, g[0].need, 1e-9);
  // Put half the saving in a brokerage and the bridge fills; with the same money all in a brokerage you coast today.
  assert.ok(project({ ...p, lockedShare: 0.5, contribution: 40000 }).coastMonths > 0);
  assert.ok(project({ ...p, pots: { any: 1e6 } }).coastingNow);
  assert.equal(monthlyToCoastIn(p, 5), null);
  assert.ok(monthlyToCoastIn({ ...p, lockedShare: 0 }, 5) > 0);
});

test('with the Rule of 55 a 401(k) covers ages 55 on, so the bridge shrinks', () => {
  const p = { ...base, retireAge: 55, pots: { any: 100000, '401k': 300000, ira: 0, hsa: 0 }, balance: 400000, lockedShare: 0.5 };
  const without = accessGates(p);
  const withRule = accessGates({ ...p, ruleOf55: true });
  assert.equal(without.length, 1);
  assert.deepEqual(withRule, []);
  assert.ok(project({ ...p, ruleOf55: true }).coastMonths <= project(p).coastMonths || project(p).coastMonths === null);
});

test('an IRA bridges to an HSA: each test only counts pots open before its age', () => {
  const p = { ...base, retireAge: 58, pots: { any: 50000, '401k': 0, ira: 100000, hsa: 20000 }, balance: 170000 };
  assert.deepEqual(accessGates(p).map((x) => [x.age, x.pots]), [[59.5, ['any']], [65, ['any', '401k', 'ira']]]);
});

test('inputs need a birth year and take the pre-tax share from the accounts', () => {
  const plan = { birth_year: 1990, retire_age: 65, contribution: 1, return_rate: 0.07, fees: 0.001, inflation: 0.03,
    spending: 1, social_security: 0, ss_age: 67, pension: 0, withdrawal_rate: 0.04, tax_rate: 0.1 };
  const data = { total: 200, by_tax: { pretax: 50 }, accounts: [
    { included: true, access: '401k', balance: 50 }, { included: true, access: 'any', balance: 150 }, { included: false, access: 'ira', balance: 999 }] };
  assert.equal(toInputs({ ...plan, birth_year: null }, data, 2026), null);
  const i = toInputs({ ...plan, rule_of_55: true, locked_share: 0.3 }, data, 2026);
  assert.equal(i.age, 36);
  assert.equal(i.pretaxShare, 0.25);
  assert.equal(i.returnRate, 0.07);
  assert.deepEqual(i.pots, { any: 150, '401k': 50, ira: 0, hsa: 0 });
  assert.equal(i.ruleOf55, true);
  assert.equal(i.lockedShare, 0.3);
});
