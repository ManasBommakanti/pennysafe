import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useAppData } from '../appdata';
import { DataHealthBanner } from '../components/DataHealth';
import Icon from '../components/icons';
import { axisMoney, ChartTip, Delta, Empty, ErrorBox, Loading, PageHead, PeriodPicker, StatTile } from '../components/ui';
import { dateLabel, daysUntil, iso, money, money0, monthLabel, pct } from '../format';
import { useApi } from '../hooks';
import { usePeriod } from '../period';
import { GROUP_ORDER, useTheme } from '../theme';

function IncomeVsSpending({ daily, period, t }) {
  const today = new Date().toISOString().slice(0, 10);
  const last = [...daily].reverse().find((d) => d.current !== null);
  const income = t.series('#1baf7a');
  const endLabel = (key) => (p) => (daily[p.index] === last ? (
    <text key={`lbl-${key}`} x={p.x + 8} y={p.y + 4} fill={t.text} fontSize={12} fontWeight={600}>{money0(p.value)}</text>
  ) : null);
  const endDot = (color) => (p) => (p.payload === last
    ? <circle key="end" cx={p.cx} cy={p.cy} r={4.5} fill={color} stroke={t.surface} strokeWidth={2} />
    : <g key={p.index} />);
  return (
    <div className="card">
      <div className="card-head">
        <h2>Income vs spending</h2>
        <span className="sub">Running totals, day by day. Transfers and card payments are left out</span>
      </div>
      <div className="legend" style={{ marginBottom: 8 }}>
        <span><i className="line-key" style={{ background: income }} />Income</span>
        <span><i className="line-key" style={{ background: t.accent }} />Spending</span>
        <span><i className="line-key" style={{ background: `repeating-linear-gradient(90deg, ${t.accent} 0 2px, transparent 2px 5px)`, opacity: 0.6 }} />Spending, previous period</span>
        <span><i className="line-key" style={{ background: `repeating-linear-gradient(90deg, ${income} 0 4px, transparent 4px 7px)`, opacity: 0.6 }} />Income, previous period</span>
      </div>
      <ResponsiveContainer width="100%" height={340}>
        <LineChart data={daily} margin={{ top: 8, right: 64, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke={t.grid} />
          <XAxis dataKey="day" tickLine={false} axisLine={{ stroke: t.axis }} tick={{ fill: t.muted }} interval="preserveStartEnd"
            tickFormatter={(d) => (daily.length > 40 ? '' : `Day ${d}`)} minTickGap={24} />
          <YAxis tickFormatter={axisMoney} tickLine={false} axisLine={false} tick={{ fill: t.muted }} width={52} />
          <Tooltip cursor={{ stroke: t.axis }} content={<ChartTip labelFormat={(l, p) => {
            const d = p[0]?.payload;
            const net = d && d.income !== null && d.current !== null ? d.income - d.current : null;
            return `Day ${l} · ${dateLabel(d?.date)}${net === null ? '' : ` · ${net >= 0 ? 'earned' : 'spent'} ${money0(Math.abs(net))} more`}`;
          }} />} />
          <Line type="monotone" dataKey="previous" name="Spending, previous period" stroke={t.accent} strokeOpacity={0.6} strokeWidth={2}
            strokeDasharray="1 4" strokeLinecap="round" dot={false}
            activeDot={{ r: 4, stroke: t.surface, strokeWidth: 2 }} isAnimationActive={false} />
          <Line type="stepAfter" dataKey="previous_income" name="Income, previous period" stroke={income} strokeOpacity={0.6} strokeWidth={2}
            strokeDasharray="4 3" dot={false} activeDot={{ r: 4, stroke: t.surface, strokeWidth: 2 }} isAnimationActive={false} />
          <Line type="stepAfter" dataKey="income" name="Income" stroke={income} strokeWidth={2} isAnimationActive={false}
            dot={endDot(income)} activeDot={{ r: 4.5, stroke: t.surface, strokeWidth: 2 }} label={endLabel('income')} />
          <Line type="monotone" dataKey="current" name="Spending" stroke={t.accent} strokeWidth={2} isAnimationActive={false}
            dot={endDot(t.accent)} activeDot={{ r: 4.5, stroke: t.surface, strokeWidth: 2 }} label={endLabel('spending')} />
        </LineChart>
      </ResponsiveContainer>
      {period.end > today && <div className="small muted">The period runs to {dateLabel(period.end)}; the lines stop at today.</div>}
    </div>
  );
}

function CategoryBars({ categories, total, t }) {
  const navigate = useNavigate();
  const { start, end } = usePeriod();
  const top = categories.slice(0, 10);
  const rest = categories.slice(10);
  const rows = rest.length ? [...top, { name: `${rest.length} more categories`, amount: rest.reduce((s, c) => s + c.amount, 0), prev_amount: rest.reduce((s, c) => s + c.prev_amount, 0), rest: true }] : top;
  const max = Math.max(...rows.map((r) => r.amount), 1);
  return (
    <div className="card">
      <div className="card-head">
        <h2>Where it went</h2>
        <span className="sub">Spending by category · select a row to see its transactions</span>
        <Link className="action" to="/spending">All categories</Link>
      </div>
      <div className="stack-sm">
        {rows.map((c) => (
          <div key={c.name} className={c.rest ? '' : 'clickable'} role={c.rest ? undefined : 'button'} tabIndex={c.rest ? undefined : 0}
            title={`${c.name}: ${money(c.amount)} (${pct(c.amount / (total || 1))} of spending), previous period ${money(c.prev_amount)}`}
            onClick={() => !c.rest && navigate(`/transactions?category_id=${c.category_id ?? 'none'}&start=${start}&end=${end}`)}
            onKeyDown={(e) => e.key === 'Enter' && !c.rest && navigate(`/transactions?category_id=${c.category_id ?? 'none'}&start=${start}&end=${end}`)}
            style={{ display: 'grid', gridTemplateColumns: 'minmax(110px, 180px) minmax(0, 1fr) 84px', gap: 10, alignItems: 'center', padding: '3px 0' }}>
            <div className="row truncate" style={{ gap: 7 }}>
              <i className="dot" style={{ background: c.rest ? t.muted : t.series(c.color) }} />
              <span className="truncate">{c.name}</span>
            </div>
            <div className="row" style={{ gap: 8 }}>
              <div className="hbar" style={{ width: `${(c.amount / max) * 100}%`, background: t.accent, opacity: c.rest ? 0.45 : 1 }} />
              <span className="small muted nowrap">{pct(c.amount / (total || 1))}</span>
            </div>
            <div className="num right" style={{ fontWeight: 500 }}>{money0(c.amount)}</div>
          </div>
        ))}
      </div>
    </div>
  );
}

function GroupTrend({ monthly, t }) {
  const navigate = useNavigate();
  const { setPeriod } = usePeriod();
  // Click a month's bar to open the Spending page for that month.
  const openMonth = (month) => {
    if (!month) return;
    const [y, m] = month.split('-').map(Number);
    const now = new Date();
    const back = (now.getFullYear() - y) * 12 + now.getMonth() - (m - 1);
    setPeriod(back === 0 ? { key: 'this_month' } : back === 1 ? { key: 'last_month' }
      : { key: 'custom', custom: { start: iso(new Date(y, m - 1, 1)), end: iso(new Date(y, m, 0)) } });
    navigate('/spending');
  };
  const groups = GROUP_ORDER.filter((g) => monthly.some((m) => m.groups[g]));
  const colorFor = (g) => (g === 'Other' ? t.muted : t.series({
    Housing: '#2a78d6', 'Food & Dining': '#eb6834', Transportation: '#1baf7a', Shopping: '#eda100',
    Lifestyle: '#e87ba4', Travel: '#008300', Health: '#6250d6', 'Bills & Fees': '#e34948',
  }[g]));
  // A group nets below zero when its refunds outweigh its purchases that month (money friends paid back, a tax
  // refund). Stacked, that segment would hang below the axis and cut into the bars, so only spending is drawn;
  // the leftover credit shows in the tooltip and comes off the month's total there.
  const data = monthly.map((m) => {
    const row = { month: m.month, raw: m.groups };
    for (const [g, v] of Object.entries(m.groups)) if (v > 0) row[g] = v;
    return row;
  });
  // Click a legend entry to hide that group; the bars and axis rescale to the rest. Remembered per browser.
  const [hidden, setHidden] = useState(() => {
    try { return new Set(JSON.parse(localStorage.getItem('dashboard.hiddenGroups') || '[]')); } catch { return new Set(); }
  });
  const toggle = (g) => {
    const next = new Set(hidden);
    if (next.has(g)) next.delete(g); else next.add(g);
    setHidden(next);
    try { localStorage.setItem('dashboard.hiddenGroups', JSON.stringify([...next])); } catch { /* private window */ }
  };
  const showAll = () => {
    setHidden(new Set());
    try { localStorage.removeItem('dashboard.hiddenGroups'); } catch { /* private window */ }
  };
  const visible = groups.filter((g) => !hidden.has(g));
  const net = (raw) => visible.reduce((sum, g) => sum + (raw[g] || 0), 0);
  const credits = (raw) => visible.filter((g) => raw[g] < 0)
    .map((g) => ({ dataKey: `${g}-credit`, name: `${g} refunds`, value: raw[g], color: 'transparent' }));
  const anyCredit = data.some((d) => credits(d.raw).length > 0);
  return (
    <div className="card">
      <div className="card-head"><h2>Monthly spending by group</h2><span className="sub">Last 12 months · click a bar to see that month · click a group to hide it</span></div>
      <div className="legend" style={{ marginBottom: 8 }}>
        {groups.map((g) => {
          const off = hidden.has(g);
          return (
            <button key={g} type="button" className={`legend-toggle ${off ? 'off' : ''}`} aria-pressed={!off} onClick={() => toggle(g)}
              title={off ? `Show ${g}` : `Hide ${g}`}>
              <i className="key" style={off ? { boxShadow: `inset 0 0 0 1.5px ${colorFor(g)}` } : { background: colorFor(g) }} />{g}
            </button>
          );
        })}
        {hidden.size > 0 && <button type="button" className="legend-toggle reset" onClick={showAll}>Show all</button>}
      </div>
      {visible.length === 0 ? <div className="empty small" style={{ height: 260 }}>All groups are hidden. Click one above to show it.</div> : (
      <ResponsiveContainer width="100%" height={260}>
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }} onClick={(e) => openMonth(e?.activeLabel)} style={{ cursor: 'pointer' }}>
          <CartesianGrid vertical={false} stroke={t.grid} />
          <XAxis dataKey="month" tickFormatter={(m) => monthLabel(m)} tickLine={false} axisLine={{ stroke: t.axis }} tick={{ fill: t.muted }} />
          <YAxis tickFormatter={axisMoney} tickLine={false} axisLine={false} tick={{ fill: t.muted }} width={52} />
          <Tooltip cursor={{ fill: t.grid, opacity: 0.5 }}
            content={<ChartTip labelFormat={(m, p) => `${monthLabel(m, true)} · ${money0(net(p[0]?.payload.raw || {}))}`}
              rows={(p) => [...[...p].filter((x) => x.value).reverse(), ...credits(p[0]?.payload.raw || {})]} />} />
          {visible.map((g, i) => (
            <Bar key={g} dataKey={g} name={g} stackId="a" fill={colorFor(g)} stroke={t.surface} strokeWidth={1.5} maxBarSize={24}
              radius={i === visible.length - 1 ? [4, 4, 0, 0] : 0} isAnimationActive={false} />
          ))}
        </BarChart>
      </ResponsiveContainer>
      )}
      {anyCredit && visible.length > 0 && (
        <div className="small muted" style={{ marginTop: 6 }}>
          When a group's refunds outweigh its spending in a month, the extra isn't drawn. It's listed in the tooltip and taken off that month's total.
        </div>
      )}
    </div>
  );
}

// Income categories in a fixed order so each source keeps its color; extras fold into "Other".
const INCOME_ORDER = ['Paycheck', 'Interest', 'Refunds & Reimbursements', 'Other Income'];
const INCOME_COLORS = ['#1baf7a', '#2a78d6', '#eda100', '#6250d6'];

function IncomeTrend({ monthly, t }) {
  const seen = new Set(monthly.flatMap((m) => Object.keys(m.income_sources)));
  const known = INCOME_ORDER.filter((s) => seen.has(s));
  const extra = [...seen].filter((s) => !INCOME_ORDER.includes(s)).sort();
  // Custom income categories get the open slots, then share the last one as "Other".
  const free = INCOME_COLORS.length - known.length;
  const named = [...known, ...(extra.length <= free ? extra : extra.slice(0, free - 1))];
  const folded = extra.filter((s) => !named.includes(s));
  const sources = folded.length ? [...named, 'Other'] : named;
  const open = INCOME_COLORS.filter((_, i) => !known.includes(INCOME_ORDER[i]));
  const colors = Object.fromEntries(sources.map((s) => [s, INCOME_ORDER.includes(s)
    ? INCOME_COLORS[INCOME_ORDER.indexOf(s)] : open.shift()]));
  const colorOf = (s) => t.series(colors[s]);
  const data = monthly.map((m) => {
    const row = { month: m.month, total: m.income };
    for (const [k, v] of Object.entries(m.income_sources)) {
      const key = folded.includes(k) ? 'Other' : k;
      row[key] = (row[key] || 0) + v;
    }
    return row;
  });

  // Compare whole months only: the current month is still in progress.
  const now = new Date();
  const thisMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
  const full = monthly.filter((m) => m.month < thisMonth);
  const avg = (ms) => (ms.length ? ms.reduce((s, m) => s + m.income, 0) / ms.length : null);
  const recent = avg(full.slice(-3));
  const before = avg(full.slice(-6, -3));
  const yearAvg = avg(full);

  if (!sources.length) {
    return (
      <div className="card">
        <div className="card-head"><h2>Income over time</h2></div>
        <Empty title="No income yet">Paychecks and interest show up here once they're categorized as income.</Empty>
      </div>
    );
  }
  return (
    <div className="card">
      <div className="card-head"><h2>Income over time</h2><span className="sub">Last 12 months, by source</span></div>
      {recent !== null && (
        <div className="row" style={{ gap: 24, marginBottom: 10 }}>
          <div>
            <div className="small muted">Last 3 months</div>
            <div className="num" style={{ fontSize: 20, fontWeight: 600 }}>{money0(recent)}<span className="small muted">/mo</span></div>
            {before !== null && before > 0 && <Delta cur={recent} prev={before} upIsGood format="pct" vs="vs the 3 before" />}
          </div>
          {yearAvg !== null && full.length > 3 && (
            <div>
              <div className="small muted">{full.length}-month average</div>
              <div className="num" style={{ fontSize: 20, fontWeight: 600 }}>{money0(yearAvg)}<span className="small muted">/mo</span></div>
            </div>
          )}
        </div>
      )}
      <div className="legend" style={{ marginBottom: 8 }}>
        {sources.map((s) => <span key={s}><i className="key" style={{ background: colorOf(s) }} />{s}</span>)}
      </div>
      <ResponsiveContainer width="100%" height={240}>
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke={t.grid} />
          <XAxis dataKey="month" tickFormatter={(m) => monthLabel(m)} tickLine={false} axisLine={{ stroke: t.axis }} tick={{ fill: t.muted }} />
          <YAxis tickFormatter={axisMoney} tickLine={false} axisLine={false} tick={{ fill: t.muted }} width={52} />
          <Tooltip cursor={{ fill: t.grid, opacity: 0.5 }}
            content={<ChartTip labelFormat={(m, p) => `${monthLabel(m, true)}${m === thisMonth ? ' so far' : ''} · ${money0(p[0]?.payload?.total ?? 0)}`}
              rows={(p) => [...p].filter((x) => x.value).reverse()} />} />
          {sources.map((s, i) => (
            <Bar key={s} dataKey={s} name={s} stackId="inc" fill={colorOf(s)} stroke={t.surface} strokeWidth={1.5} maxBarSize={24}
              radius={i === sources.length - 1 ? [4, 4, 0, 0] : 0} isAnimationActive={false} />
          ))}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

// One trend line, as asked: the single-month rate with a dot per month. The 3-month rate smooths
// out odd months in the headline numbers and the tooltip instead of as a second line on the chart.
function SavingsRateTip({ active, payload, thisMonth }) {
  const m = active && payload?.[0]?.payload;
  if (!m) return null;
  const rows = [
    ['Income', m.income],
    ['Spending', -m.spending],
    ...(m.payroll_retirement ? [['401(k) from paychecks', m.payroll_retirement]] : []),
    ['Saved', m.saved],
  ];
  const parts = [
    ['Kept as cash or other', m.kept],
    ...(m.to_investments ? [['Moved to investment accounts', m.to_investments]] : []),
    ...(m.payroll_retirement ? [['401(k) from paychecks', m.payroll_retirement]] : []),
  ];
  return (
    <div className="chart-tip">
      <div className="tip-title">{monthLabel(m.month, true)}{m.month === thisMonth ? ' so far' : ''} · {m.rate === null ? 'no income' : `${pct(m.rate)} saved`}</div>
      {m.rate_3mo !== null && <div className="tip-row"><span>3-month rate</span><span className="num">{pct(m.rate_3mo)}</span></div>}
      {rows.map(([k, v]) => <div key={k} className="tip-row"><span>{k}</span><span className="num">{money0(v)}</span></div>)}
      {m.rate !== null && (
        <>
          <div className="tip-title" style={{ marginTop: 6 }}>Where the savings went</div>
          {parts.map(([k, v]) => <div key={k} className="tip-row"><span>{k}</span><span className="num">{money0(v)}</span></div>)}
        </>
      )}
    </div>
  );
}

function SavingsRate({ months, t }) {
  const now = new Date();
  const thisMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
  const withRate = months.filter((m) => m.rate !== null);
  if (!withRate.length) {
    return (
      <div className="card">
        <div className="card-head"><h2>Savings rate</h2></div>
        <Empty title="No income yet">The savings rate shows up once paychecks are categorized as income.</Empty>
      </div>
    );
  }
  // Whole months only for the headline numbers: the current month is still in progress.
  const full = withRate.filter((m) => m.month < thisMonth);
  const latest = full[full.length - 1];
  const ratio = (ms) => {
    const base = ms.reduce((s, m) => s + m.income + m.payroll_retirement, 0);
    return base > 0 ? ms.reduce((s, m) => s + m.saved, 0) / base : null;
  };
  const yearRate = ratio(full);
  const prev3 = latest ? full.slice(-6, -3) : [];
  const negative = withRate.some((m) => m.rate < 0);
  const last = withRate[withRate.length - 1];
  const endLabel = (p) => (months[p.index] === last ? (
    <text key="lbl" x={p.x + 8} y={p.y + 4} fill={t.text} fontSize={12} fontWeight={600}>{pct(p.value)}</text>
  ) : null);
  return (
    <div className="card">
      <div className="card-head"><h2>Savings rate</h2><span className="sub">Last 12 months · share of income you kept</span></div>
      {latest && (
        <div className="row" style={{ gap: 24, marginBottom: 10 }}>
          {latest.rate_3mo !== null && (
            <div>
              <div className="small muted">Last 3 months</div>
              <div className="num" style={{ fontSize: 20, fontWeight: 600 }}>{pct(latest.rate_3mo)}</div>
              {prev3.length > 0 && ratio(prev3) !== null && (
                <div className="delta secondary">
                  {latest.rate_3mo >= ratio(prev3) ? 'Up' : 'Down'} {Math.abs(Math.round((latest.rate_3mo - ratio(prev3)) * 100))} pts
                  <span className="vs">vs {pct(ratio(prev3))} the 3 before</span>
                </div>
              )}
            </div>
          )}
          {yearRate !== null && full.length > 3 && (
            <div>
              <div className="small muted">{full.length}-month rate</div>
              <div className="num" style={{ fontSize: 20, fontWeight: 600 }}>{pct(yearRate)}</div>
            </div>
          )}
        </div>
      )}
      <ResponsiveContainer width="100%" height={240}>
        <LineChart data={months} margin={{ top: 8, right: 48, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke={t.grid} />
          <XAxis dataKey="month" tickFormatter={(m) => monthLabel(m)} tickLine={false} axisLine={{ stroke: t.axis }} tick={{ fill: t.muted }} />
          <YAxis tickFormatter={(v) => pct(v)} tickLine={false} axisLine={false} tick={{ fill: t.muted }} width={52}
            domain={[(lo) => Math.min(0, Math.floor(lo * 10) / 10), (hi) => Math.max(0.1, Math.ceil(hi * 10) / 10)]} />
          {negative && <ReferenceLine y={0} stroke={t.axis} />}
          <Tooltip cursor={{ stroke: t.axis }} content={<SavingsRateTip thisMonth={thisMonth} />} />
          <Line type="linear" dataKey="rate" name="Savings rate" stroke={t.accent} strokeWidth={2} connectNulls={false}
            dot={{ r: 4, fill: t.accent, stroke: t.surface, strokeWidth: 2 }} activeDot={{ r: 5, stroke: t.surface, strokeWidth: 2 }}
            label={endLabel} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
      <div className="small muted">
        Income minus spending, plus 401(k) contributions from paychecks (with any employer match), as a share of income plus those contributions.
        Transfers to investment accounts count as saved. Months without income are left blank.
      </div>
    </div>
  );
}

function MerchantList({ title, sub, items, mode, t }) {
  const { start, end } = usePeriod();
  return (
    <div className="card">
      <div className="card-head"><h2>{title}</h2><span className="sub">{sub}</span><Link className="action" to="/merchants">All merchants</Link></div>
      {items.length === 0 && <div className="muted small">Nothing in this period.</div>}
      {items.map((m) => (
        <Link key={m.payee} to={`/transactions?payee=${encodeURIComponent(m.payee)}&start=${start}&end=${end}`} className="list-row" style={{ color: 'inherit', textDecoration: 'none' }}>
          <i className="dot" style={{ background: t.series(m.category?.color) }} />
          <div style={{ flex: 1, minWidth: 0 }}>
            <div className="truncate" style={{ fontWeight: 500 }}>{m.payee}</div>
            <div className="small muted truncate">{m.category?.name} · last {dateLabel(m.last_date)}</div>
          </div>
          <div className="right">
            <div className="num" style={{ fontWeight: 500 }}>{mode === 'count' ? `${m.count}×` : money0(m.total)}</div>
            <div className="small muted num">{mode === 'count' ? `${money0(m.total)} total` : `${m.count} visit${m.count === 1 ? '' : 's'} · avg ${money0(m.avg)}`}</div>
          </div>
        </Link>
      ))}
    </div>
  );
}

const TONE_ICON = { warn: 'alert', good: 'check', info: 'info' };

export default function Dashboard() {
  const period = usePeriod();
  const { version } = useAppData();
  const t = useTheme();
  const { data, error, loading } = useApi('/api/summary', { start: period.start, end: period.end }, [version]);
  const nw = useApi('/api/networth', null, [version]);

  if (error) return <><PageHead title="Dashboard" /><ErrorBox error={error} /></>;
  if (!data) return <><PageHead title="Dashboard"><PeriodPicker /></PageHead><Loading /></>;

  const noData = !data.monthly.some((m) => m.spending || m.income) && !data.totals.spending;
  const tot = data.totals;
  const prev = data.prev_totals;
  // Compare budgeted categories only, against every budget you've set.
  const budgetTotal = data.budget_total || 0;
  const budgetedSpent = data.categories.filter((c) => c.budget).reduce((s, c) => s + c.amount, 0);
  const isThisMonth = period.key === 'this_month';
  const net = nw.data;

  return (
    <div className="stack" style={{ opacity: loading ? 0.6 : 1, transition: 'opacity .15s' }}>
      <PageHead title="Dashboard" sub={`${dateLabel(period.start, { year: true })} – ${dateLabel(period.end, { year: true })}`}>
        <PeriodPicker />
      </PageHead>

      {noData && (
        <div className="card">
          <Empty title="No transactions yet"
            action={<Link to="/accounts"><button className="primary"><Icon name="upload" />Import or connect accounts</button></Link>}>
            Download CSV or OFX files from your bank, or connect your banks with Plaid's free Trial plan. The dashboard fills in as soon as transactions arrive.
          </Empty>
        </div>
      )}

      {!noData && <DataHealthBanner />}

      {data.uncategorized > 0 && (
        <div className="banner">
          <Icon name="alert" width={16} height={16} />
          <span><b>{data.uncategorized}</b> transaction{data.uncategorized === 1 ? '' : 's'} in this period {data.uncategorized === 1 ? 'needs' : 'need'} a category.</span>
          <div className="spacer" />
          <Link to={`/transactions?category_id=none&start=${period.start}&end=${period.end}`}><button className="sm">Review now</button></Link>
        </div>
      )}

      <div className="grid grid-4">
        <StatTile label="Spent" value={money0(tot.spending)} hero>
          <Delta cur={tot.spending} prev={prev.spending} upIsGood={false} />
          {isThisMonth && budgetTotal > 0 && (
            <div style={{ marginTop: 12 }}>
              <div className="meter" title={`Budgeted categories: ${money0(budgetedSpent)} of ${money0(budgetTotal)}`}>
                <div className={`meter-fill ${budgetedSpent > budgetTotal ? 'over' : ''}`} style={{ width: `${Math.min(100, (budgetedSpent / budgetTotal) * 100)}%` }} />
                <div className="meter-pace" style={{ left: `${Math.min(100, (new Date().getDate() / new Date(new Date().getFullYear(), new Date().getMonth() + 1, 0).getDate()) * 100)}%` }} />
              </div>
              <div className="small muted" style={{ marginTop: 6 }}>{money0(budgetedSpent)} of {money0(budgetTotal)} budgeted ({pct(budgetedSpent / budgetTotal)}) · the tick marks today</div>
            </div>
          )}
        </StatTile>
        <StatTile label="Income" value={money0(tot.income)}>
          <Delta cur={tot.income} prev={prev.income} upIsGood />
        </StatTile>
        <StatTile label="Saved" value={money0(tot.net)}>
          <div className="delta secondary">
            {tot.savings_rate === null ? 'No income in this period' : `${pct(tot.savings_rate)} of income`}
            {prev.savings_rate !== null && tot.savings_rate !== null && <span className="vs">vs {pct(prev.savings_rate)} before</span>}
          </div>
        </StatTile>
        <StatTile label="Net worth" value={net ? money0(net.net) : '—'}>
          {net && net.history.length > 1 && (
            <Delta cur={net.net} prev={net.history[net.history.length - 2].net} upIsGood format="money" vs="vs last month-end" />
          )}
          {net && net.investments > 0 && (
            <div className="small muted" style={{ marginTop: 6 }}>{money0(net.cash)} cash · <Link to="/investments">{money0(net.investments)} invested</Link></div>
          )}
          {net && net.liquid && net.liquid.excluded > 0 && (
            <div className="small muted" style={{ marginTop: 2 }}><Link to="/accounts">{money0(net.liquid.net)} liquid</Link>, without retirement and locked accounts</div>
          )}
        </StatTile>
      </div>

      <div className="grid grid-2-1">
        <IncomeVsSpending daily={data.daily} period={period} t={t} />
        <div className="card">
          <div className="card-head"><h2>Highlights</h2></div>
          {data.insights.length === 0 && <div className="muted small">Nothing unusual this period.</div>}
          {data.insights.map((i) => (
            <div key={i.text} className="insight">
              <div className={`insight-icon ${i.tone}`}><Icon name={TONE_ICON[i.tone]} /></div>
              <div>{i.link ? <Link to={i.link} style={{ color: 'inherit' }}>{i.text}</Link> : i.text}</div>
            </div>
          ))}
          {data.largest.length > 0 && (
            <>
              <h3 style={{ margin: '14px 0 4px' }} className="secondary">Largest purchases</h3>
              {data.largest.map((l) => (
                <div key={l.id} className="list-row small">
                  <div style={{ flex: 1, minWidth: 0 }} className="truncate">{l.payee} <span className="muted">· {dateLabel(l.date)}</span></div>
                  <div className="num">{money(-l.amount)}</div>
                </div>
              ))}
            </>
          )}
        </div>
      </div>

      <div className="grid grid-2">
        <CategoryBars categories={data.categories} total={tot.spending} t={t} />
        <GroupTrend monthly={data.monthly} t={t} />
      </div>

      <div className="grid grid-3">
        <MerchantList title="Top merchants" sub="By amount spent" items={data.top_merchants} mode="total" t={t} />
        <MerchantList title="Most frequent" sub="By number of purchases" items={data.frequent_merchants} mode="count" t={t} />
        <div className="card">
          <div className="card-head"><h2>Coming up</h2><span className="sub">Detected recurring charges</span><Link className="action" to="/recurring?view=calendar">Calendar</Link></div>
          {data.upcoming.length === 0 && <div className="muted small">No recurring charges detected yet. They show up after 2–3 regular payments.</div>}
          {data.upcoming.map((r) => {
            const d = daysUntil(r.next_date);
            return (
              <div key={r.payee + r.direction} className="list-row">
                <i className="dot" style={{ background: t.series(r.color) }} />
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div className="truncate" style={{ fontWeight: 500 }}>{r.payee}</div>
                  <div className="small muted">{r.cadence} · {d < 0 ? `expected ${-d} day${d === -1 ? '' : 's'} ago` : d === 0 ? 'expected today' : `in ${d} day${d === 1 ? '' : 's'}`}</div>
                </div>
                <div className={`num ${r.direction === 'in' ? 'inflow' : ''}`}>{r.direction === 'in' ? '+' : ''}{money(r.amount)}</div>
              </div>
            );
          })}
        </div>
      </div>

      <IncomeTrend monthly={data.monthly} t={t} />
      <SavingsRate months={data.savings_rate} t={t} />
    </div>
  );
}
