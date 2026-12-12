import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { useAppData } from '../appdata';
import Icon from '../components/icons';
import { ErrorBox, Loading, PageHead } from '../components/ui';
import { money, money0, monthLabel, pct } from '../format';
import { useApi } from '../hooks';
import { useTheme } from '../theme';

function monthEnd(ym) {
  const [y, m] = ym.split('-').map(Number);
  return `${ym}-${String(new Date(y, m, 0).getDate()).padStart(2, '0')}`;
}

function shiftMonth(ym, n) {
  const [y, m] = ym.split('-').map(Number);
  const d = new Date(y, m - 1 + n, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
}

function BudgetInput({ cat, onSaved }) {
  const [v, setV] = useState(cat.budget ?? '');
  const { pushToast } = useAppData();
  const save = async (value) => {
    const num = value === '' ? null : Number(value);
    if (num === cat.budget || (num === null && !cat.budget)) return;
    try {
      await api.patch(`/api/categories/${cat.category_id}`, { budget: num });
      onSaved();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };
  return (
    <div className="row" style={{ gap: 4 }}>
      <span className="muted">$</span>
      <input style={{ width: 84 }} inputMode="decimal" value={v} placeholder="—" aria-label={`Budget for ${cat.name}`}
        onChange={(e) => setV(e.target.value.replace(/[^0-9.]/g, ''))} onBlur={() => save(v)}
        onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()} />
    </div>
  );
}

export default function Budgets() {
  const today = new Date();
  const [month, setMonth] = useState(`${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, '0')}`);
  const { version, dataChanged } = useAppData();
  const t = useTheme();
  const { data, error, reload } = useApi('/api/budgets', { month }, [version]);

  if (error) return <ErrorBox error={error} />;
  const head = (
    <PageHead title="Budgets" sub="Monthly targets per category. Type a number to set one; leave blank for none.">
      <div className="row">
        <button className="icon" onClick={() => setMonth(shiftMonth(month, -1))} aria-label="Previous month">‹</button>
        <b style={{ minWidth: 90, textAlign: 'center' }}>{monthLabel(month, true)}</b>
        <button className="icon" onClick={() => setMonth(shiftMonth(month, 1))} aria-label="Next month">›</button>
      </div>
    </PageHead>
  );
  if (!data) return <>{head}<Loading /></>;

  const budgeted = data.categories.filter((c) => c.budget);
  const unbudgeted = data.categories.filter((c) => !c.budget);
  const ratio = data.total_budget ? data.total_spent_budgeted / data.total_budget : 0;
  const paceLabel = data.elapsed >= 1 ? 'Month complete' : data.elapsed === 0 ? 'Month not started' : `${pct(data.elapsed)} of the month gone`;
  const fillAll = async (key) => {
    const targets = data.categories.filter((c) => c.category_id && !c.budget && c[key] >= 10);
    await Promise.all(targets.map((c) => api.patch(`/api/categories/${c.category_id}`, { budget: Math.ceil(c[key] / 10) * 10 })));
    dataChanged();
  };

  const row = (c) => {
    const r = c.budget ? c.spent / c.budget : 0;
    const state = !c.budget ? '' : r > 1 ? 'over' : r > data.elapsed + 0.1 && data.elapsed < 1 ? 'warn' : '';
    const left = (c.budget || 0) - c.spent;
    return (
      <tr key={c.name}>
        <td style={{ minWidth: 170 }}>
          <div className="row"><i className="dot" style={{ background: t.series(c.color) }} />
            <Link to={`/transactions?category_id=${c.category_id ?? 'none'}&start=${month}-01&end=${monthEnd(month)}`} style={{ color: 'inherit' }}>{c.name}</Link>
          </div>
        </td>
        <td style={{ minWidth: 200, width: '38%' }}>
          {c.budget ? (
            <>
              <div className="meter" title={`${pct(r)} of budget used`}>
                <div className={`meter-fill ${state}`} style={{ width: `${Math.min(r, 1) * 100}%` }} />
                {data.elapsed > 0 && data.elapsed < 1 && <div className="meter-pace" style={{ left: `${data.elapsed * 100}%` }} />}
              </div>
              <div className="small" style={{ marginTop: 4 }}>
                {state === 'over' ? <span className="bad"><Icon name="alert" width={11} height={11} /> Over by {money0(-left)}</span>
                  : state === 'warn' ? <span style={{ color: 'var(--warn)' }}><Icon name="alert" width={11} height={11} /> Ahead of pace · {money0(left)} left</span>
                    : <span className="secondary">{money0(left)} left</span>}
              </div>
            </>
          ) : <span className="small muted">No budget</span>}
        </td>
        <td className="amount"><b>{money(c.spent)}</b></td>
        <td>{c.category_id ? <BudgetInput key={`${c.category_id}-${c.budget}`} cat={c} onSaved={reload} /> : null}</td>
        <td className="amount secondary">{money0(c.avg3)}</td>
        <td className="amount secondary">{money0(c.avg6)}</td>
      </tr>
    );
  };

  return (
    <div className="stack">
      {head}
      <div className="grid grid-3">
        <div className="card">
          <div className="stat-label">Spent in budgeted categories</div>
          <div className="stat-value">{money0(data.total_spent_budgeted)} <span className="secondary" style={{ fontSize: 16, fontWeight: 500 }}>of {money0(data.total_budget)}</span></div>
          <div className="meter" style={{ marginTop: 12 }}>
            <div className={`meter-fill ${ratio > 1 ? 'over' : ratio > data.elapsed + 0.1 && data.elapsed < 1 ? 'warn' : ''}`} style={{ width: `${Math.min(ratio, 1) * 100}%` }} />
            {data.elapsed > 0 && data.elapsed < 1 && <div className="meter-pace" style={{ left: `${data.elapsed * 100}%` }} />}
          </div>
          <div className="small muted" style={{ marginTop: 6 }}>{paceLabel}. The dark tick marks where spending "should" be today.</div>
        </div>
        <div className="card">
          <div className="stat-label">Total spending this month</div>
          <div className="stat-value">{money0(data.total_spent)}</div>
          <div className="small muted">Includes {unbudgeted.length} categories without a budget</div>
        </div>
        <div className="card">
          <div className="stat-label">Quick start</div>
          <p className="small secondary" style={{ margin: '6px 0 10px' }}>Fill empty budgets from your recent averages, rounded up to $10.</p>
          <div className="row wrap">
            <button className="sm" onClick={() => fillAll('avg3')}>Use 3-month averages</button>
            <button className="sm" onClick={() => fillAll('avg6')}>Use 6-month averages</button>
          </div>
        </div>
      </div>
      <div className="card">
        <div className="table-wrap">
          <table>
            <thead><tr><th>Category</th><th>Progress</th><th className="amount">Spent</th><th>Budget</th><th className="amount">3-mo avg</th><th className="amount">6-mo avg</th></tr></thead>
            <tbody>
              {budgeted.map(row)}
              {unbudgeted.length > 0 && (
                <tr><td colSpan={6} className="small muted" style={{ paddingTop: 18, fontWeight: 600 }}>Without a budget</td></tr>
              )}
              {unbudgeted.map(row)}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
