import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { useAppData } from '../appdata';
import CategoryFilter, { useExcluded } from '../components/CategoryFilter';
import { Empty, ErrorBox, Loading, PageHead, PeriodPicker } from '../components/ui';
import { dateLabel, money, money0, monthLabel } from '../format';
import { useApi } from '../hooks';
import { usePeriod } from '../period';
import { catKey, monthsInPeriod, peopleStats } from '../stats';
import { useTheme } from '../theme';

// Money from people isn't income or a refund until you say so; these are the choices.
function ChoiceSelect({ direction, value, onChange, categories, unsortedId, disabled }) {
  const byKind = (k) => categories.filter((c) => c.kind === k);
  const label = (c) => (c.id === unsortedId ? 'Not counted yet' : c.name);
  const transfers = byKind('transfer').sort((a, b) => (a.id === unsortedId ? -1 : b.id === unsortedId ? 1 : 0));
  const expenses = byKind('expense');
  const notCounted = <optgroup label="Not counted">{transfers.map((c) => <option key={c.id} value={c.id}>{label(c)}</option>)}</optgroup>;
  return (
    <select value={value ?? ''} disabled={disabled} onChange={(e) => onChange(Number(e.target.value))}
      aria-label={direction === 'received' ? 'Count money received as' : 'Count money sent as'} style={{ maxWidth: 230 }}>
      {value == null && <option value="">Choose…</option>}
      {direction === 'received' ? (
        <>
          {notCounted}
          <optgroup label="Income">{byKind('income').map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</optgroup>
          <optgroup label="Pays you back for (lowers that spending)">
            {/* Peer Payments isn't something you bought, so money back can't lower it; it only made a group go negative. */}
            {expenses.filter((c) => c.name !== 'Peer Payments' || c.id === value).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </optgroup>
        </>
      ) : (
        <>
          <optgroup label="Spending on">{expenses.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</optgroup>
          {notCounted}
        </>
      )}
    </select>
  );
}

function Side({ person, direction, data, categories, onChoose, busy }) {
  const side = person[direction];
  if (!side.count) return <td className="muted small">—</td>;
  return (
    <td>
      <div className="row" style={{ gap: 10, flexWrap: 'nowrap' }}>
        <div style={{ minWidth: 90 }}>
          <div className={`num ${direction === 'received' ? 'inflow' : ''}`} style={{ fontWeight: 600 }}>
            {direction === 'received' ? '+' : ''}{money(side.total)}
          </div>
          <div className="small muted">{side.count} payment{side.count === 1 ? '' : 's'}</div>
        </div>
        <div>
          <ChoiceSelect direction={direction} value={side.category_id} categories={categories} disabled={busy}
            unsortedId={data.unsorted_category_id} onChange={(cid) => onChoose(person.payee, direction, cid)} />
          {side.mixed && <div className="small muted" style={{ marginTop: 2 }}>Some payments are set differently{side.locked ? `; ${side.locked} set by hand` : ''}</div>}
        </div>
      </div>
    </td>
  );
}

/** Totals, monthly averages and biggest payments for money sent or received, overall and per person. */
function PeopleStats({ data, start, end }) {
  const { categoriesById } = useAppData();
  const t = useTheme();
  const [direction, setDirection] = useState('sent');
  const [excluded, setExcluded] = useExcluded('people.statsExcluded');
  const months = monthsInPeriod(start, end);

  const options = useMemo(() => {
    const keys = new Set(data.payments.filter((p) => (direction === 'sent' ? p.amount < 0 : p.amount > 0)).map((p) => catKey(p.category_id)));
    return [...keys].map((k) => {
      const c = k === 'none' ? null : categoriesById[k];
      const name = c && c.id === data.unsorted_category_id ? 'Not counted yet' : c ? c.name : 'Uncategorized';
      return { key: k, name, group: c ? c.group_name : 'Other', color: c?.color };
    }).sort((a, b) => a.name.localeCompare(b.name));
  }, [data, direction, categoriesById]);
  const s = useMemo(() => peopleStats(data.payments, { direction, excluded, months }), [data, direction, excluded, months]);
  const o = s.overall;
  const verb = direction === 'sent' ? 'sent' : 'received';

  return (
    <div className="card">
      <div className="card-head">
        <h2>Stats</h2>
        <span className="sub">Over {months} month{months === 1 ? '' : 's'} in this period</span>
        <div className="row" style={{ gap: 8, marginLeft: 'auto' }}>
          <div className="seg" role="group" aria-label="Money sent or received">
            <button className={direction === 'sent' ? 'on' : ''} onClick={() => setDirection('sent')}>Sent</button>
            <button className={direction === 'received' ? 'on' : ''} onClick={() => setDirection('received')}>Received</button>
          </div>
          <CategoryFilter options={options} excluded={excluded} onChange={setExcluded} t={t} />
        </div>
      </div>
      {o.count === 0 ? <div className="small muted">No money {verb} in this period{options.some((x) => excluded.has(x.key)) ? ' for the categories you included' : ''}.</div> : (
        <>
          <div className="stat-row">
            <div><div className="stat-label">Total {verb}</div><div className="stat-value">{money0(o.total)}</div><div className="small muted">{o.count} payment{o.count === 1 ? '' : 's'}</div></div>
            <div><div className="stat-label">Average per month</div><div className="stat-value">{money0(o.perMonth)}</div><div className="small muted">active in {o.activeMonths} of {months}</div></div>
            <div><div className="stat-label">Biggest month</div><div className="stat-value">{money0(o.topMonth.total)}</div><div className="small muted">{monthLabel(o.topMonth.month, true)}</div></div>
            <div><div className="stat-label">Largest payment</div><div className="stat-value">{money0(o.largest.amount)}</div><div className="small muted truncate" title={o.largest.payee}>{o.largest.payee} · {dateLabel(o.largest.date)}</div></div>
            <div><div className="stat-label">Average payment</div><div className="stat-value">{money0(o.average)}</div></div>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Person or app</th><th className="amount">Payments</th><th className="amount">Total</th><th className="amount">Per month</th>
                  <th className="amount">Biggest month</th><th className="amount">Largest payment</th><th className="amount">Share</th></tr>
              </thead>
              <tbody>
                {s.people.map((p) => (
                  <tr key={p.payee}>
                    <td>{p.payee}</td>
                    <td className="amount">{p.count}</td>
                    <td className="amount">{money(p.total)}</td>
                    <td className="amount">{money(p.perMonth)}</td>
                    <td className="amount">{money(p.topMonth.total)} <span className="small muted">{monthLabel(p.topMonth.month)}</span></td>
                    <td className="amount">{money(p.largest.amount)}</td>
                    <td className="amount muted">{Math.round((p.total / (o.total || 1)) * 100)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}

export default function People() {
  const { start, end } = usePeriod();
  const { categories, version, dataChanged, pushToast } = useAppData();
  const { data, error } = useApi('/api/people', { start, end }, [version]);
  const [busy, setBusy] = useState(false);

  const choose = async (payee, direction, category_id) => {
    setBusy(true);
    try {
      const r = await api.put('/api/people/choice', { payee, direction, category_id });
      const name = categories.find((c) => c.id === category_id)?.name;
      pushToast({ text: `${payee}: money ${direction} now counts as ${name}. ${r.changed} payment${r.changed === 1 ? '' : 's'} updated; future ones follow.`
        + (r.locked ? ` ${r.locked} you set by hand were left alone.` : '') });
      dataChanged();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="stack">
      <PageHead title="People" sub="Zelle, Venmo, Apple Cash and Cash App: decide what money from and to each person is"><PeriodPicker /></PageHead>
      {error && <ErrorBox error={error} />}
      {!data ? <Loading /> : (
        <>
          <div className="grid grid-3">
            <div className="card">
              <div className="stat-label">Received from people</div>
              <div className="stat-value">{money(data.received_total)}</div>
            </div>
            <div className="card">
              <div className="stat-label">Not counted yet</div>
              <div className="stat-value">{money(data.unsorted_total)}</div>
              <div className="small secondary">Left out of income and spending until you choose below</div>
            </div>
            <div className="card">
              <div className="stat-label">Sent to people</div>
              <div className="stat-value">{money(data.sent_total)}</div>
              <div className="small secondary">Counted as spending unless you choose otherwise</div>
            </div>
          </div>
          <PeopleStats data={data} start={start} end={end} />
          <div className="card">
            <div className="card-head">
              <h2>By person</h2>
              <span className="sub">A choice applies to past and future payments with that person</span>
            </div>
            <p className="small secondary" style={{ marginTop: 0 }}>
              Picking a spending category for money received counts it as paying you back: a roommate's share of rent lowers your rent.
              Venmo and Apple Cash bank rows don't name the person, so they appear as one entry each; change single payments on the Transactions page.
            </p>
            {data.people.length === 0 ? <Empty title="No person-to-person payments in this period" /> : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>Person or app</th><th>Received, counted as</th><th>Sent, counted as</th><th className="amount">Last</th></tr>
                  </thead>
                  <tbody>
                    {data.people.map((p) => (
                      <tr key={p.payee}>
                        <td style={{ minWidth: 200 }}>
                          <Link to={`/transactions?payee=${encodeURIComponent(p.payee)}&start=${start}&end=${end}`} style={{ color: 'inherit', fontWeight: 500 }}>{p.payee}</Link>
                        </td>
                        <Side person={p} direction="received" data={data} categories={categories} onChoose={choose} busy={busy} />
                        <Side person={p} direction="sent" data={data} categories={categories} onChoose={choose} busy={busy} />
                        <td className="amount secondary">{dateLabel(p.last_date)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}
    </div>
  );
}
