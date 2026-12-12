import { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { api } from '../api';
import { useAppData } from '../appdata';
import { dateLabel, money } from '../format';
import { useApi } from '../hooks';
import Icon from './icons';

// Status is always text plus an icon, never color alone.
const STATUS = {
  ok: { label: 'OK', icon: 'check', cls: 'good' },
  review: { label: 'Needs a look', icon: 'alert', cls: 'warn-text' },
  reconnect: { label: 'Needs reconnect', icon: 'link', cls: 'bad' },
};

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

function daysAgo(iso) {
  if (!iso) return null;
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return Math.round((today - new Date(y, m - 1, d)) / 86400000);
}

function agoLabel(iso) {
  const n = daysAgo(iso);
  if (n === null) return '';
  return n <= 0 ? 'today' : n === 1 ? 'yesterday' : `${n} days ago`;
}

function shiftDate(iso, days) {
  const [y, m, d] = iso.split('-').map(Number);
  const dt = new Date(y, m - 1, d + days);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
}

function txnLink(params) {
  return `/transactions?${new URLSearchParams(params).toString()}`;
}

function StatusLabel({ status }) {
  const s = STATUS[status] || STATUS.ok;
  return (
    <span className={`row nowrap ${s.cls}`} style={{ gap: 6, fontWeight: 500 }}>
      <Icon name={s.icon} width={15} height={15} />{s.label}
    </span>
  );
}

function DuplicateRows({ flag, onExclude, busy }) {
  return (
    <table className="small" style={{ marginTop: 8 }}>
      <tbody>
        {flag.transactions.map((t) => (
          <tr key={t.id}>
            <td className="nowrap">{dateLabel(t.date, { year: true })}</td>
            <td>
              <div style={{ fontWeight: 500 }}>{t.payee || t.imported_payee}</div>
              <div className="muted truncate" style={{ maxWidth: 340 }}>{t.imported_payee}</div>
            </td>
            <td className="secondary nowrap">{t.source === 'plaid' ? 'Plaid' : t.source === 'manual' ? 'Added by hand' : t.source === 'ofx' ? 'OFX/QFX file' : 'File import'}{t.pending ? ' · pending' : ''}</td>
            <td className="amount num">{money(t.amount)}</td>
            <td className="right"><button className="sm" disabled={busy} onClick={() => onExclude(t)}>Exclude this one</button></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function FlagItem({ flag, onDismiss, onExclude, busy }) {
  let link = null;
  if (flag.kind === 'balance_gap') {
    link = <Link to={txnLink({ account_id: flag.account_id, start: shiftDate(flag.start, 1), end: flag.end })}>See these transactions</Link>;
  } else if (flag.kind === 'duplicate') {
    const [a, b] = flag.transactions;
    link = <Link to={txnLink({ account_id: flag.account_id, start: a.date < b.date ? a.date : b.date, end: a.date < b.date ? b.date : a.date, q: Math.abs(flag.amount).toFixed(2) })}>Show both in Transactions</Link>;
  }
  return (
    <div className="health-flag">
      <div className="row" style={{ alignItems: 'flex-start' }}>
        <Icon name={flag.kind === 'duplicate' ? 'split' : 'alert'} width={15} height={15} style={{ marginTop: 2, flex: 'none' }} />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div style={{ fontWeight: 500 }}>{flag.title}</div>
          <div className="small secondary" style={{ marginTop: 2 }}>{flag.detail}</div>
          {flag.kind === 'duplicate' && <DuplicateRows flag={flag} onExclude={onExclude} busy={busy} />}
          {link && <div className="small" style={{ marginTop: 6 }}>{link}</div>}
        </div>
        <button className="sm ghost" disabled={busy} onClick={() => onDismiss(flag)}
          title="Hide this until the numbers change">Dismiss</button>
      </div>
    </div>
  );
}

function lastActivity(a) {
  if (!a.last_activity) return <span className="muted">No transactions yet</span>;
  return (
    <>
      <div>{dateLabel(a.last_activity, { year: true })} <span className="muted">· {agoLabel(a.last_activity)}</span></div>
      <div className="small muted">
        {a.usual_gap_days ? `Usually something every ${a.usual_gap_days <= 1 ? 'day' : `${a.usual_gap_days} days or less`}` : 'Not enough history to know its rhythm'}
        {a.last_synced_at ? ` · synced ${agoLabel(a.last_synced_at)}` : ''}
      </div>
    </>
  );
}

// "Data health" card for the Accounts page: one row per account, flags underneath.
export function DataHealthCard() {
  const { version, dataChanged, pushToast } = useAppData();
  const { data, error, setData } = useApi('/api/data-health', null, [version]);
  const [busy, setBusy] = useState(false);
  const ref = useRef(null);
  const location = useLocation();

  useEffect(() => {
    if (data && location.hash === '#data-health' && ref.current) ref.current.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [data, location.hash]);

  if (error) return <div className="card"><div className="card-head"><h2>Data health</h2></div><div className="small bad">{error}</div></div>;
  if (!data || data.accounts.length === 0) return null;

  const run = async (fn) => {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    } finally {
      setBusy(false);
    }
  };
  const dismiss = (flag) => run(async () => setData(await api.post('/api/data-health/dismiss', { id: flag.id })));
  const restore = () => run(async () => setData(await api.post('/api/data-health/restore')));
  const exclude = (t) => run(async () => {
    await api.patch(`/api/transactions/${t.id}`, { excluded: true });
    pushToast({ text: `Excluded ${t.payee || t.imported_payee} on ${dateLabel(t.date)}. Undo it from Transactions if needed.` });
    dataChanged();
  });

  const flagsById = Object.fromEntries(data.flags.map((f) => [f.id, f]));
  const s = data.summary;
  const allGood = s.needs_review === 0 && s.needs_reconnect === 0;
  return (
    <div className="card" id="data-health" ref={ref}>
      <div className="card-head">
        <h2>Data health</h2>
        <span className="sub">Checks that each account's balances, transactions and syncs add up, so a month never looks cheaper just because data is missing</span>
        {data.dismissed_count > 0 && (
          <button className="sm ghost action" disabled={busy} onClick={restore}>Show {plural(data.dismissed_count, 'dismissed flag')}</button>
        )}
      </div>
      {allGood && (
        <div className="row small good" style={{ marginBottom: 10 }}>
          <Icon name="check" width={15} height={15} />Everything adds up across {plural(data.accounts.length, 'account')}.
        </div>
      )}
      <div className="table-wrap">
        <table>
          <thead><tr><th>Account</th><th>Status</th><th>Last activity</th></tr></thead>
          <tbody>
            {data.accounts.map((a) => (
              <AccountRows key={a.id} a={a} flags={a.flags.map((id) => flagsById[id]).filter(Boolean)}
                onDismiss={dismiss} onExclude={exclude} busy={busy} />
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function AccountRows({ a, flags, onDismiss, onExclude, busy }) {
  return (
    <>
      <tr>
        <td style={{ borderBottom: flags.length ? 0 : undefined }}>
          <div style={{ fontWeight: 500 }}>{a.name}</div>
          <div className="small muted">{a.institution}</div>
        </td>
        <td style={{ borderBottom: flags.length ? 0 : undefined }}>
          <StatusLabel status={a.status} />
          {a.status === 'reconnect' && <div className="small muted">Sign in again from the Plaid panel below</div>}
        </td>
        <td style={{ borderBottom: flags.length ? 0 : undefined }}>{lastActivity(a)}</td>
      </tr>
      {flags.length > 0 && (
        <tr>
          <td colSpan={3} style={{ paddingTop: 0 }}>
            <div className="stack-sm">
              {flags.map((f) => <FlagItem key={f.id} flag={f} onDismiss={onDismiss} onExclude={onExclude} busy={busy} />)}
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

// Quiet one-line banner for the Dashboard. Renders nothing when everything adds up.
export function DataHealthBanner() {
  const { version } = useAppData();
  const { data } = useApi('/api/data-health', null, [version]);
  if (!data || data.summary.needs_review === 0) return null;
  const s = data.summary;
  const parts = [];
  if (s.missing_accounts) parts.push(`${plural(s.missing_accounts, 'account')} may be missing transactions`);
  if (s.duplicates) parts.push(plural(s.duplicates, 'possible duplicate'));
  if (!parts.length) return null;
  return (
    <div className="banner info quiet small">
      <Icon name="info" width={16} height={16} />
      <span>{parts.join(' · ')}</span>
      <Link to="/accounts#data-health">Review</Link>
    </div>
  );
}
