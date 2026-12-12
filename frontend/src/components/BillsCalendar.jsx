import { useState } from 'react';
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useAppData } from '../appdata';
import Icon from './icons';
import { axisMoney, ChartTip, Empty, ErrorBox, Loading, StatTile } from './ui';
import { dateLabel, money, money0, monthLabel } from '../format';
import { useApi } from '../hooks';
import { useTheme } from '../theme';

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MAX_PER_DAY = 4;
const STORE_KEY = 'calendar_accounts';

const ym = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
function shift(month, n) {
  const [y, m] = month.split('-').map(Number);
  return ym(new Date(y, m - 1 + n, 1));
}
function savedAccounts() {
  try {
    const v = JSON.parse(localStorage.getItem(STORE_KEY));
    return Array.isArray(v) ? v : null;
  } catch {
    return null;
  }
}

function EventRow({ e, t }) {
  const late = e.status === 'late';
  const title = `${e.payee}: ${money(e.amount)} · ${e.account_name || 'unknown account'}`
    + (e.status === 'paid' ? ' · paid' : late ? ` · expected ${dateLabel(e.date)}, not seen yet` : ' · expected')
    + (e.counted ? '' : ' · not in the balance line');
  const color = t.series(e.color);
  return (
    <div className={`cal-ev ${e.status}`} title={title}>
      {/* Filled dot: counts toward the balance line. Hollow: an account the line doesn't include. */}
      <i className="dot" style={e.counted ? { background: color } : { boxShadow: `inset 0 0 0 1.5px ${color}` }} />
      <span className="p">{e.status === 'paid' && <Icon name="check" width={10} height={10} />}{e.payee}</span>
      <span className={`num ${e.amount > 0 ? 'inflow' : ''}`}>{e.amount > 0 ? '+' : ''}{money0(e.amount)}</span>
    </div>
  );
}

/** The Recurring page's Calendar view: bills and paychecks by day, and a balance line from today. */
export default function BillsCalendar() {
  const { version } = useAppData();
  const t = useTheme();
  const [month, setMonth] = useState(() => ym(new Date()));
  const [picked, setPicked] = useState(savedAccounts);
  const { data, error } = useApi('/api/calendar', picked ? { month, accounts: picked.join(',') } : { month }, [version]);

  const head = (
    <div className="row">
      <div className="seg" role="group" aria-label="Month">
        <button onClick={() => setMonth(shift(month, -1))} aria-label="Previous month">‹</button>
        <button className="on" onClick={() => setMonth(ym(new Date()))} title="Back to this month">{monthLabel(month, true)}</button>
        <button onClick={() => setMonth(shift(month, 1))} aria-label="Next month">›</button>
      </div>
    </div>
  );
  if (error) return <ErrorBox error={error} />;
  if (!data) return <>{head}<Loading /></>;

  const toggle = (id) => {
    const cur = data.accounts.filter((a) => a.selected).map((a) => a.id);
    const next = cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id];
    localStorage.setItem(STORE_KEY, JSON.stringify(next));
    setPicked(next);
  };

  const byDay = {};
  data.events.forEach((e) => (byDay[e.day] = [...(byDay[e.day] || []), e]));
  const balanceOn = Object.fromEntries(data.days.map((d) => [d.date, d.balance]));
  const [y, m] = month.split('-').map(Number);
  const daysInMonth = new Date(y, m, 0).getDate();
  const lead = new Date(y, m - 1, 1).getDay();
  const cells = [...Array(lead).fill(null), ...Array.from({ length: daysInMonth }, (_, i) => `${month}-${String(i + 1).padStart(2, '0')}`)];
  while (cells.length % 7) cells.push(null);

  const hasLine = data.days.length > 0;
  const end = hasLine ? data.days[data.days.length - 1].balance : null;
  const minBal = hasLine ? Math.min(...data.days.map((d) => d.balance)) : 0;
  const picks = data.accounts.filter((a) => a.selected);

  return (
    <div className="stack">
      {head}

      <div className="grid grid-4">
        <StatTile label="Balance today" value={hasLine ? money0(data.start_balance) : '—'}>
          <div className="delta secondary">{picks.length ? picks.map((a) => a.name).join(', ') : 'No accounts picked'}</div>
        </StatTile>
        <StatTile label={`Lowest in ${monthLabel(month)}`} value={data.low ? money0(data.low.balance) : '—'}>
          <div className={`delta ${data.low && data.low.balance < 0 ? 'bad' : 'secondary'}`}>{data.low ? dateLabel(data.low.date) : 'Past month'}</div>
        </StatTile>
        <StatTile label={`End of ${monthLabel(month)}`} value={hasLine ? money0(end) : '—'}>
          <div className="delta secondary">{hasLine ? 'If only these bills and paychecks happen' : 'Past month'}</div>
        </StatTile>
        <StatTile label="Bills · Paychecks" value={<>{money0(data.totals.out)} <span className="muted">·</span> <span className="inflow">{money0(data.totals.in)}</span></>}>
          <div className="delta secondary">All accounts, {monthLabel(month, true)}</div>
        </StatTile>
      </div>

      <div className="card">
        <div className="card-head">
          <h2>Balance</h2>
          <span className="sub">Bills and paychecks only. Card payments and everyday spending aren't included, so real balances will be lower.</span>
        </div>
        <div className="row wrap small" style={{ gap: 14, marginBottom: 8 }}>
          <span className="muted">Accounts in the line:</span>
          {data.accounts.map((a) => (
            <label key={a.id} className="row" style={{ gap: 6 }}>
              <input type="checkbox" checked={a.selected} onChange={() => toggle(a.id)} />
              {a.name} <span className="muted num">{money0(a.current_balance)}</span>
            </label>
          ))}
        </div>
        {!hasLine ? (
          <div className="small muted" style={{ padding: '24px 0' }}>This month is over; the calendar below shows what was paid.</div>
        ) : (
          <ResponsiveContainer width="100%" height={200}>
            <LineChart data={data.days} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke={t.grid} />
              <XAxis dataKey="date" tickFormatter={(d) => Number(d.slice(8))} tickLine={false} axisLine={{ stroke: t.axis }} tick={{ fill: t.muted }} minTickGap={12} />
              <YAxis tickFormatter={axisMoney} tickLine={false} axisLine={false} tick={{ fill: t.muted }} width={52} />
              {minBal < 0 && <ReferenceLine y={0} stroke={t.bad} strokeDasharray="4 3" />}
              <Tooltip content={<ChartTip labelFormat={(d) => dateLabel(d)} />} />
              <Line type="stepAfter" dataKey="balance" name="Balance" stroke={t.accent} strokeWidth={2} dot={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        )}
      </div>

      <div className="card">
        <div className="card-head">
          <h2>{monthLabel(month, true)}</h2>
          <span className="sub">Filled dot: counts toward the balance line. Hollow: an account the line doesn't include.</span>
        </div>
        {data.events.length === 0 && !hasLine ? (
          <Empty title="Nothing this month">Recurring bills and paychecks show up after 2–3 regular payments.</Empty>
        ) : (
          <div className="cal-grid">
            {WEEKDAYS.map((w) => <div key={w} className="cal-head small muted">{w}</div>)}
            {cells.map((d, i) => {
              if (!d) return <div key={`x${i}`} className="cal-cell blank" />;
              const evs = byDay[d] || [];
              const bal = balanceOn[d];
              const extra = evs.slice(MAX_PER_DAY);
              return (
                <div key={d} className={`cal-cell ${d === data.today ? 'today' : ''} ${d < data.today ? 'past' : ''}`}>
                  <span className="cal-day">{Number(d.slice(8))}</span>
                  {evs.slice(0, MAX_PER_DAY).map((e) => <EventRow key={`${e.payee}-${e.date}-${e.amount}`} e={e} t={t} />)}
                  {extra.length > 0 && <div className="small muted" title={extra.map((e) => `${e.payee} ${money(e.amount)}`).join('\n')}>+{extra.length} more</div>}
                  {bal !== undefined && evs.some((e) => e.counted && e.status !== 'paid') && (
                    <span className={`cal-bal num ${bal < 0 ? 'bad' : ''}`} title="Balance after this day's bills and paychecks">{money0(bal)}</span>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
