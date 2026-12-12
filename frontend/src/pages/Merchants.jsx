import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useAppData } from '../appdata';
import { Empty, ErrorBox, Loading, PageHead, PeriodPicker } from '../components/ui';
import { dateLabel, money, money0 } from '../format';
import { useApi, useDebounced } from '../hooks';
import { usePeriod } from '../period';
import { useTheme } from '../theme';

const COLS = [
  { key: 'payee', label: 'Merchant' },
  { key: 'count', label: 'Purchases', num: true },
  { key: 'per_month', label: 'Per month', num: true },
  { key: 'avg', label: 'Avg purchase', num: true },
  { key: 'total', label: 'Total', num: true },
  { key: 'last_date', label: 'Last', num: true },
];

export default function Merchants() {
  const { start, end } = usePeriod();
  const { version } = useAppData();
  const t = useTheme();
  const [q, setQ] = useState('');
  const dq = useDebounced(q);
  const [sort, setSort] = useState({ key: 'total', dir: -1 });
  const { data, error } = useApi('/api/merchants', { start, end, q: dq }, [version]);

  const rows = useMemo(() => {
    if (!data) return [];
    return [...data].sort((a, b) => {
      const av = a[sort.key], bv = b[sort.key];
      return (typeof av === 'string' ? av.localeCompare(bv) : av - bv) * sort.dir;
    });
  }, [data, sort]);
  const maxTotal = Math.max(...rows.map((r) => r.total), 1);
  const habits = data ? [...data].filter((m) => m.count >= 4).sort((a, b) => b.count - a.count).slice(0, 4) : [];

  return (
    <div className="stack">
      <PageHead title="Merchants" sub="Where you spend most often and most money"><PeriodPicker /></PageHead>
      {error && <ErrorBox error={error} />}
      {habits.length > 0 && (
        <div className="grid grid-4">
          {habits.map((m) => (
            <div key={m.payee} className="card">
              <div className="stat-label truncate">{m.payee}</div>
              <div className="stat-value">{m.count}×</div>
              <div className="small secondary">{money0(m.total)} total{m.refunded > 0 ? ` after ${money0(m.refunded)} back` : ''} · about {m.per_month}× a month at {money(m.avg)}</div>
            </div>
          ))}
        </div>
      )}
      <div className="card">
        <div className="row" style={{ marginBottom: 10 }}>
          <input style={{ flex: '1 1 260px', maxWidth: 360 }} placeholder="Search merchants" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search merchants" />
          <div className="spacer" />
          <span className="small muted">{rows.length} merchants · rename one from any of its transactions to merge it with another</span>
        </div>
        {!data ? <Loading /> : rows.length === 0 ? <Empty title="No merchants in this period" /> : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  {COLS.map((c) => (
                    <th key={c.key} className={`sortable ${c.num ? 'amount' : ''}`}
                      onClick={() => setSort((s) => ({ key: c.key, dir: s.key === c.key ? -s.dir : c.key === 'payee' ? 1 : -1 }))}>
                      {c.label} {sort.key === c.key ? (sort.dir === -1 ? '↓' : '↑') : ''}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((m) => (
                  <tr key={m.payee}>
                    <td style={{ minWidth: 220 }}>
                      <Link to={`/transactions?payee=${encodeURIComponent(m.payee)}&start=${start}&end=${end}`} style={{ color: 'inherit', fontWeight: 500 }}>{m.payee}</Link>
                      <div className="row small muted" style={{ gap: 6 }}><i className="dot" style={{ background: t.series(m.category?.color) }} />{m.category?.name}</div>
                    </td>
                    <td className="amount">{m.count}</td>
                    <td className="amount">{m.per_month}</td>
                    <td className="amount">{money(m.avg)}</td>
                    <td className="amount" style={{ minWidth: 150 }}>
                      <div className="row" style={{ justifyContent: 'flex-end' }}>
                        <div style={{ width: 60 }}><div className="hbar" style={{ width: `${(m.total / maxTotal) * 100}%`, height: 6, marginLeft: 'auto', borderRadius: '4px 0 0 4px', background: t.accent }} /></div>
                        <b>{money(m.total)}</b>
                      </div>
                      {m.refunded > 0 && (
                        <div className="small muted">{money(m.charged)} − {money(m.refunded)} refunded ({m.refund_count})</div>
                      )}
                    </td>
                    <td className="amount secondary">{dateLabel(m.last_date)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
