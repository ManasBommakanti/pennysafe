import assert from 'node:assert/strict';
import { test } from 'node:test';
import { catKey, monthlyTotals, monthsInPeriod, peopleStats, summarize } from './stats.js';

test('summarize finds the average, median, highest and lowest month', () => {
  const s = summarize([{ month: '2026-01', total: 100 }, { month: '2026-02', total: 300 }, { month: '2026-03', total: 200 }, { month: '2026-04', total: 400 }]);
  assert.equal(s.average, 250);
  assert.equal(s.median, 250);
  assert.equal(s.max.month, '2026-04');
  assert.equal(s.min.month, '2026-01');
  assert.equal(s.above, 2);
  assert.equal(s.total, 1000);
  assert.equal(summarize([]), null);
});

test('ties go to the most recent month', () => {
  const s = summarize([{ month: '2026-01', total: 50 }, { month: '2026-02', total: 50 }]);
  assert.equal(s.max.month, '2026-02');
  assert.equal(s.min.month, '2026-02');
});

test('excluded categories are left out of each month', () => {
  const rows = [{ month: '2026-01', by_category: { 1: 1200, 2: 80.5, none: 10 } }, { month: '2026-02', by_category: {} }];
  assert.deepEqual(monthlyTotals(rows, new Set(['1'])), [{ month: '2026-01', total: 90.5 }, { month: '2026-02', total: 0 }]);
  assert.deepEqual(monthlyTotals(rows, new Set(['none', '2'])), [{ month: '2026-01', total: 1200 }, { month: '2026-02', total: 0 }]);
});

test('months in a period count every calendar month it touches', () => {
  assert.equal(monthsInPeriod('2026-11-15', '2026-12-03'), 2);
  assert.equal(monthsInPeriod('2026-12-01', '2026-12-12'), 1);
  assert.equal(monthsInPeriod('2025-01-01', '2025-12-31'), 12);
});

test('people stats by direction, per person, with categories left out', () => {
  const payments = [
    { date: '2026-10-02', amount: -40, payee: 'Zelle to Alex Sample', category_id: 7 },
    { date: '2026-10-20', amount: -60, payee: 'Zelle to Alex Sample', category_id: 7 },
    { date: '2026-11-05', amount: -30, payee: 'Venmo', category_id: 9 },
    { date: '2026-11-06', amount: 500, payee: 'Zelle from Alex Sample', category_id: null },
  ];
  const sent = peopleStats(payments, { direction: 'sent', excluded: new Set(), months: 2 });
  assert.equal(sent.overall.total, 130);
  assert.equal(sent.overall.perMonth, 65);
  assert.equal(sent.overall.count, 3);
  assert.deepEqual(sent.overall.topMonth, { month: '2026-10', total: 100 });
  assert.equal(sent.overall.largest.amount, 60);
  assert.deepEqual(sent.people.map((p) => [p.payee, p.total]), [['Zelle to Alex Sample', 100], ['Venmo', 30]]);

  const noVenmo = peopleStats(payments, { direction: 'sent', excluded: new Set(['9']), months: 2 });
  assert.equal(noVenmo.overall.total, 100);
  const received = peopleStats(payments, { direction: 'received', excluded: new Set(), months: 2 });
  assert.equal(received.overall.total, 500);
  assert.equal(catKey(null), 'none');
  const empty = peopleStats(payments, { direction: 'received', excluded: new Set(['none']), months: 2 });
  assert.equal(empty.overall.count, 0);
  assert.equal(empty.overall.topMonth, null);
});
