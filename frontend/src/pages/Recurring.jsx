import { useSearchParams } from 'react-router-dom';
import { api } from '../api';
import { useAppData } from '../appdata';
import BillsCalendar from '../components/BillsCalendar';
import { Empty, ErrorBox, Loading, PageHead } from '../components/ui';
import { dateLabel, daysUntil, money, money0 } from '../format';
import { useApi } from '../hooks';
import { useTheme } from '../theme';

const PER_MONTH = { weekly: 52 / 12, biweekly: 26 / 12, monthly: 1, quarterly: 1 / 3, yearly: 1 / 12 };

export default function Recurring() {
  const { version, pushToast } = useAppData();
  const t = useTheme();
  const { data, error, reload } = useApi('/api/recurring', null, [version]);
  const [params, setParams] = useSearchParams();
  const view = params.get('view') === 'calendar' ? 'calendar' : 'list';
  const head = (
    <PageHead title="Recurring" sub="Subscriptions, bills and paychecks detected from regular, similar-sized payments">
      <div className="seg" role="group" aria-label="View">
        <button className={view === 'list' ? 'on' : ''} onClick={() => setParams({})}>List</button>
        <button className={view === 'calendar' ? 'on' : ''} onClick={() => setParams({ view: 'calendar' })}>Calendar</button>
      </div>
    </PageHead>
  );
  if (view === 'calendar') return <div className="stack">{head}<BillsCalendar /></div>;
  if (error) return <ErrorBox error={error} />;
  if (!data) return <>{head}<Loading /></>;

  const out = data.filter((r) => r.direction === 'out');
  const active = out.filter((r) => r.active);
  const inactive = out.filter((r) => !r.active);
  const income = data.filter((r) => r.direction === 'in' && r.active);
  const monthly = active.reduce((s, r) => s + r.amount * PER_MONTH[r.cadence], 0);
  const subs = active.filter((r) => r.category === 'Subscriptions');

  const ignore = async (payee) => {
    await api.post('/api/recurring/ignore', { payee });
    pushToast({ text: `${payee} won't be shown as recurring.` });
    reload();
  };

  const table = (rows, showIgnore = true) => (
    <div className="table-wrap">
      <table>
        <thead><tr><th>Payee</th><th>How often</th><th className="amount">Amount</th><th>Next expected</th><th className="amount">Per year</th><th /></tr></thead>
        <tbody>
          {rows.map((r) => {
            const d = daysUntil(r.next_date);
            return (
              <tr key={r.payee + r.direction}>
                <td>
                  <div style={{ fontWeight: 500 }}>{r.payee}</div>
                  <div className="row small muted" style={{ gap: 6 }}><i className="dot" style={{ background: t.series(r.color) }} />{r.category} · {r.count} payments, last {dateLabel(r.last_date)}{r.aliases?.length > 0 && ` · also as ${r.aliases.join(', ')}`}</div>
                </td>
                <td style={{ textTransform: 'capitalize' }}>{r.cadence}{r.variable && <span className="badge" style={{ marginLeft: 6 }}>varies</span>}</td>
                <td className={`amount ${r.direction === 'in' ? 'inflow' : ''}`}>{r.variable ? '~' : ''}{money(r.amount)}</td>
                <td className="nowrap">{dateLabel(r.next_date)} <span className="small muted">{r.active ? (d < 0 ? `(${-d}d late)` : d === 0 ? '(today)' : `(in ${d}d)`) : ''}</span></td>
                <td className="amount secondary">{money0(r.annual)}</td>
                <td className="right">{showIgnore && <button className="sm ghost" onClick={() => ignore(r.payee)}>Not recurring</button>}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );

  return (
    <div className="stack">
      {head}
      <div className="grid grid-3">
        <div className="card"><div className="stat-label">Recurring costs per month</div><div className="stat-value">{money0(monthly)}</div><div className="small muted">{active.length} active bills and subscriptions</div></div>
        <div className="card"><div className="stat-label">Per year</div><div className="stat-value">{money0(monthly * 12)}</div><div className="small muted">If nothing changes</div></div>
        <div className="card"><div className="stat-label">Subscriptions alone</div><div className="stat-value">{money0(subs.reduce((s, r) => s + r.annual, 0))}<span className="secondary" style={{ fontSize: 15 }}> /yr</span></div><div className="small muted">{subs.length} services · worth a yearly review</div></div>
      </div>
      <div className="card">
        <div className="card-head"><h2>Bills & subscriptions</h2></div>
        {active.length === 0 ? <Empty title="Nothing detected yet">Recurring charges appear after two or three regular payments.</Empty> : table(active)}
      </div>
      {income.length > 0 && <div className="card"><div className="card-head"><h2>Recurring income</h2></div>{table(income)}</div>}
      {inactive.length > 0 && (
        <div className="card">
          <div className="card-head"><h2>Stopped or cancelled</h2><span className="sub">No payment where one was expected</span></div>
          {table(inactive)}
        </div>
      )}
    </div>
  );
}
