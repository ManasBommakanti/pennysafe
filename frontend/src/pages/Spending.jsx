import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useAppData } from '../appdata';
import CategoryFilter, { useExcluded } from '../components/CategoryFilter';
import { axisMoney, ChartTip, Empty, ErrorBox, Loading, PageHead, PeriodPicker } from '../components/ui';
import { change, money, money0, monthLabel, pct } from '../format';
import { useApi } from '../hooks';
import { usePeriod } from '../period';
import { monthlyTotals, summarize } from '../stats';
import { GROUP_ORDER, useTheme } from '../theme';

// The same page shows spending or income; everything that differs is here.
const KINDS = {
  expense: {
    title: 'Spending', noun: 'spending', verb: 'Spent', summary: '/api/summary', monthly: '/api/spending/monthly',
    store: 'spending', sources: 'Merchants this period', upIsGood: false, total: (d) => d.totals.spending,
  },
  income: {
    title: 'Income', noun: 'income', verb: 'Received', summary: '/api/income', monthly: '/api/income/monthly',
    store: 'income', sources: 'Paid by, this period', upIsGood: true, total: (d) => d.total,
  },
};

function DeltaText({ cur, prev, upIsGood }) {
  const ch = change(cur, prev);
  if (ch === null) return <span className="muted">new</span>;
  if (Math.abs(ch) < 0.01) return <span className="muted">flat</span>;
  return <span className={(ch > 0) === upIsGood ? 'good' : 'bad'}>{ch > 0 ? '▲' : '▼'} {pct(Math.abs(ch))}</span>;
}

function CategoryDetail({ cat, t, k }) {
  const { start, end } = usePeriod();
  const { version } = useAppData();
  const id = cat.category_id ?? 'none';
  const { data } = useApi(`/api/categories/${id}/detail`, { start, end }, [version]);
  const avg = data ? data.trend.slice(0, -1).reduce((s, m) => s + m.amount, 0) / Math.max(data.trend.length - 1, 1) : 0;
  return (
    <div className="card" style={{ position: 'sticky', top: 16 }}>
      <div className="card-head">
        <i className="dot" style={{ background: t.series(cat.color) }} />
        <h2>{cat.name}</h2>
        <Link className="action" to={`/transactions?category_id=${id}&start=${start}&end=${end}`}>View transactions</Link>
      </div>
      <div className="row wrap" style={{ gap: 24, marginBottom: 12 }}>
        <div><div className="stat-label">This period</div><div className="stat-value">{money0(cat.amount)}</div></div>
        <div><div className="stat-label">Previous period</div><div className="stat-value secondary">{money0(cat.prev_amount)}</div></div>
        {cat.budget ? <div><div className="stat-label">Monthly budget</div><div className="stat-value secondary">{money0(cat.budget)}</div></div> : null}
      </div>
      {!data ? <Loading /> : (
        <>
          <h3 className="secondary" style={{ marginBottom: 6 }}>Last 12 months · average {money0(avg)}/mo</h3>
          <ResponsiveContainer width="100%" height={180}>
            <BarChart data={data.trend} margin={{ top: 8, right: 4, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke={t.grid} />
              <XAxis dataKey="month" tickFormatter={(m) => monthLabel(m)} tickLine={false} axisLine={{ stroke: t.axis }} tick={{ fill: t.muted }} interval={1} />
              <YAxis tickFormatter={axisMoney} tickLine={false} axisLine={false} tick={{ fill: t.muted }} width={48} />
              <Tooltip cursor={{ fill: t.grid, opacity: 0.5 }} content={<ChartTip labelFormat={(m) => monthLabel(m, true)} />} />
              <Bar dataKey="amount" name={cat.name} fill={t.series(cat.color)} radius={[4, 4, 0, 0]} maxBarSize={20} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
          <h3 className="secondary" style={{ margin: '14px 0 4px' }}>{k.sources}</h3>
          {data.merchants.length === 0 && <div className="small muted">None.</div>}
          {data.merchants.map((m) => (
            <Link key={m.payee} className="list-row" style={{ color: 'inherit', textDecoration: 'none' }}
              to={`/transactions?payee=${encodeURIComponent(m.payee)}&start=${start}&end=${end}`}>
              <div style={{ flex: 1, minWidth: 0 }} className="truncate">{m.payee}</div>
              <span className="small muted">{m.count}×</span>
              <span className="num" style={{ width: 90, textAlign: 'right' }}>{money(m.total)}</span>
            </Link>
          ))}
        </>
      )}
    </div>
  );
}

const WINDOWS = [6, 12, 24];

/** Average, median, highest and lowest month over the last full months, for the categories you include. */
function MonthlyStats({ t, k }) {
  const { version, categoriesById } = useAppData();
  const [months, setMonths] = useState(() => Number(localStorage.getItem(`${k.store}.statsMonths`)) || 12);
  const [excluded, setExcluded] = useExcluded(`${k.store}.statsExcluded`);
  const { data, error } = useApi(k.monthly, { months }, [version]);
  const pick = (n) => { setMonths(n); try { localStorage.setItem(`${k.store}.statsMonths`, String(n)); } catch { /* private window */ } };

  const options = useMemo(() => {
    if (!data) return [];
    const keys = new Set(data.months.flatMap((m) => Object.keys(m.by_category)));
    return [...keys].map((k) => {
      const c = k === 'none' ? null : categoriesById[k];
      return { key: k, name: c ? c.name : 'Uncategorized', group: c ? c.group_name : 'Other', color: c?.color };
    }).sort((a, b) => a.name.localeCompare(b.name));
  }, [data, categoriesById]);
  const rows = useMemo(() => (data ? monthlyTotals(data.months, excluded) : []), [data, excluded]);
  const s = summarize(rows);
  const out = options.filter((o) => excluded.has(o.key));

  return (
    <div className="card">
      <div className="card-head">
        <h2>Monthly {k.noun} stats</h2>
        <span className="sub">
          Last {months} full months{out.length ? ` · leaving out ${out.length <= 3 ? out.map((o) => o.name).join(', ') : `${out.length} categories`}` : ''}
        </span>
        <div className="row" style={{ gap: 8, marginLeft: 'auto' }}>
          <div className="seg" role="group" aria-label="How many months">
            {WINDOWS.map((n) => <button key={n} className={months === n ? 'on' : ''} onClick={() => pick(n)}>{n} mo</button>)}
          </div>
          <CategoryFilter options={options} excluded={excluded} onChange={setExcluded} t={t} />
        </div>
      </div>
      {error && <ErrorBox error={error} />}
      {!data ? <Loading /> : !s || s.total === 0 ? <div className="small muted">No {k.noun} in these months{out.length ? ' for the categories you included' : ''}.</div> : (
        <>
          <div className="stat-row">
            <div><div className="stat-label">Average per month</div><div className="stat-value">{money0(s.average)}</div></div>
            <div><div className="stat-label">Median month</div><div className="stat-value">{money0(s.median)}</div></div>
            <div><div className="stat-label">Highest month</div><div className="stat-value">{money0(s.max.total)}</div><div className="small muted">{monthLabel(s.max.month, true)}</div></div>
            <div><div className="stat-label">Lowest month</div><div className="stat-value">{money0(s.min.total)}</div><div className="small muted">{monthLabel(s.min.month, true)}</div></div>
            <div><div className="stat-label">Total</div><div className="stat-value">{money0(s.total)}</div><div className="small muted">{s.above} of {s.months} months above average</div></div>
          </div>
          <ResponsiveContainer width="100%" height={170}>
            <BarChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke={t.grid} />
              <XAxis dataKey="month" tickFormatter={(m) => monthLabel(m)} tickLine={false} axisLine={{ stroke: t.axis }} tick={{ fill: t.muted }} interval={months > 12 ? 2 : 0} />
              <YAxis tickFormatter={axisMoney} tickLine={false} axisLine={false} tick={{ fill: t.muted }} width={52} />
              <Tooltip cursor={{ fill: t.grid, opacity: 0.5 }}
                content={<ChartTip labelFormat={(m) => monthLabel(m, true)} rows={(p) => p.map((x) => ({ ...x, name: k.verb }))} />} />
              <ReferenceLine y={s.average} stroke={t.muted} strokeDasharray="4 3"
                label={{ value: `avg ${money0(s.average)}`, position: 'insideTopRight', fill: t.muted, fontSize: 12 }} />
              <Bar dataKey="total" fill={t.accent} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </>
      )}
    </div>
  );
}

export default function Spending() {
  return <Breakdown kind="expense" />;
}

export function Income() {
  return <Breakdown kind="income" />;
}

function Breakdown({ kind }) {
  const k = KINDS[kind];
  const { start, end } = usePeriod();
  const { version } = useAppData();
  const t = useTheme();
  const { data, error } = useApi(k.summary, { start, end }, [version]);
  const [selected, setSelected] = useState(null);

  const grouped = useMemo(() => {
    if (!data) return [];
    const g = {};
    data.categories.forEach((c) => (g[c.group_name] = g[c.group_name] || []).push(c));
    const order = [...GROUP_ORDER, ...Object.keys(g).filter((k) => !GROUP_ORDER.includes(k))];
    return order.filter((k) => g[k]).map((k) => ({
      name: k, cats: g[k], amount: g[k].reduce((s, c) => s + c.amount, 0), prev: g[k].reduce((s, c) => s + c.prev_amount, 0),
    })).sort((a, b) => b.amount - a.amount);
  }, [data]);

  useEffect(() => {
    if (data && (!selected || !data.categories.find((c) => c.category_id === selected.category_id))) setSelected(data.categories[0] || null);
    else if (data && selected) setSelected(data.categories.find((c) => c.category_id === selected.category_id));
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <ErrorBox error={error} />;
  if (!data) return <><PageHead title={k.title}><PeriodPicker /></PageHead><Loading /></>;
  const total = k.total(data);

  return (
    <div className="stack">
      <PageHead title={k.title} sub={`${money0(total)} across ${data.categories.length} categor${data.categories.length === 1 ? 'y' : 'ies'}`}><PeriodPicker /></PageHead>
      <MonthlyStats t={t} k={k} />
      {data.categories.length === 0 ? <div className="card"><Empty title={`No ${k.noun} in this period`} /></div> : (
        <div className="grid grid-2">
          <div className="card">
            <div className="table-wrap">
              <table>
                <thead><tr><th>Category</th><th className="amount">{k.verb}</th><th className="amount">Share</th><th className="amount">vs before</th></tr></thead>
                <tbody>
                  {grouped.map((g) => (
                    <GroupRows key={g.name} g={g} total={total} t={t} selected={selected} onSelect={setSelected} upIsGood={k.upIsGood} />
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          {selected && <CategoryDetail key={kind} cat={selected} t={t} k={k} />}
        </div>
      )}
    </div>
  );
}

function GroupRows({ g, total, t, selected, onSelect, upIsGood }) {
  return (
    <>
      <tr>
        <td style={{ fontWeight: 600, paddingTop: 14 }}>{g.name}</td>
        <td className="amount" style={{ fontWeight: 600, paddingTop: 14 }}>{money0(g.amount)}</td>
        <td className="amount muted" style={{ paddingTop: 14 }}>{pct(g.amount / (total || 1))}</td>
        <td className="amount small" style={{ paddingTop: 14 }}><DeltaText cur={g.amount} prev={g.prev} upIsGood={upIsGood} /></td>
      </tr>
      {g.cats.map((c) => (
        <tr key={c.name} className={`clickable ${selected?.category_id === c.category_id ? 'selected' : ''}`} onClick={() => onSelect(c)}>
          <td style={{ paddingLeft: 18 }}>
            <div className="row"><i className="dot" style={{ background: t.series(c.color) }} />{c.name}<span className="small muted">{c.count}×</span></div>
            <div className="hbar" style={{ width: `${Math.max((c.amount / (g.amount || 1)) * 100, 1)}%`, height: 4, marginTop: 5, background: t.series(c.color), opacity: 0.85 }} />
          </td>
          <td className="amount">{money(c.amount)}</td>
          <td className="amount muted">{pct(c.amount / (total || 1))}</td>
          <td className="amount small"><DeltaText cur={c.amount} prev={c.prev_amount} upIsGood={upIsGood} /></td>
        </tr>
      ))}
    </>
  );
}
