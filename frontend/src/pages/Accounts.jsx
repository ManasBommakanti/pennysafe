import { useCallback, useEffect, useRef, useState } from 'react';
import { usePlaidLink } from 'react-plaid-link';
import { Area, ComposedChart, CartesianGrid, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../api';
import { useAppData } from '../appdata';
import Icon from '../components/icons';
import { DataHealthCard } from '../components/DataHealth';
import { checkSyncNow, SyncProgress, useSyncJob } from '../components/SyncStatus';
import { axisMoney, ChartTip, Empty, Modal, PageHead, StatTile } from '../components/ui';
import { dateLabel, money, money0, monthLabel } from '../format';
import { useApi } from '../hooks';
import { useTheme } from '../theme';

const TYPE_LABEL = { checking: 'Checking', savings: 'Savings', credit: 'Credit card', cd: 'CD', investment: 'Investment', other: 'Other' };
// The Accounts table lists accounts by type in this order, then by bank and name.
const TYPE_ORDER = ['credit', 'checking', 'savings', 'cd', 'investment', 'other'];
const byType = (a, b) => (TYPE_ORDER.indexOf(a.type) + 1 || 99) - (TYPE_ORDER.indexOf(b.type) + 1 || 99)
  || (a.institution || '').localeCompare(b.institution || '') || a.name.localeCompare(b.name);
const SUBTYPE_LABEL = { brokerage: 'Brokerage', roth_ira: 'Roth IRA', traditional_ira: 'Traditional IRA', '401k': '401(k)', roth_401k: 'Roth 401(k)', hsa: 'HSA', other: 'Other investment' };

function InvestmentImport({ preview, file, onDone, onCancel }) {
  const { accounts, pushToast } = useAppData();
  const invAccounts = accounts.filter((a) => a.type === 'investment');
  const [choices, setChoices] = useState(() => Object.fromEntries(preview.accounts.map((a) => [a.key,
    a.matched_account_id ? { account_id: String(a.matched_account_id) } : { new: { name: `Fidelity ${a.subtype_label || 'Account'}`.replace('Fidelity 401(k)', a.name), subtype: a.subtype } }])));
  const [busy, setBusy] = useState(false);
  const set = (key, v) => setChoices((c) => ({ ...c, [key]: v }));
  const commit = async () => {
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('account_map', JSON.stringify(choices));
      const r = await api.upload('/api/import/commit', fd);
      onDone(r);
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    } finally {
      setBusy(false);
    }
  };
  const positions = preview.format === 'fidelity_positions';
  return (
    <div className="stack">
      <div className="row wrap">
        <span className="badge blue">{preview.label}</span>
        <b className="truncate">{file.name}</b>
        {preview.as_of && <span className="secondary small">as of {dateLabel(preview.as_of, { year: true })}</span>}
        <div className="spacer" />
        <button className="sm ghost" onClick={onCancel}>Cancel</button>
      </div>
      <p className="small secondary">
        {positions
          ? 'This file lists every account on your Fidelity login. Importing replaces each account’s holdings with this snapshot and records its value for the history chart.'
          : 'Buys, sells, dividends and contributions. Rows already imported are skipped.'}
      </p>
      <table>
        <thead><tr><th>In the file</th><th className="amount">{positions ? 'Value' : 'Rows'}</th><th>Import into</th></tr></thead>
        <tbody>
          {preview.accounts.map((a) => {
            const c = choices[a.key] || {};
            const mode = c.skip ? 'skip' : c.account_id ? c.account_id : 'new';
            return (
              <tr key={a.key}>
                <td><div style={{ fontWeight: 500 }}>{a.name}</div><div className="small muted">{a.mask ? `…${a.mask} · ` : ''}looks like {a.subtype_label}</div></td>
                <td className="amount">{positions ? <>{money(a.value)}<div className="small muted">{a.holdings_count} holdings</div></> : a.txn_count}</td>
                <td>
                  <div className="row wrap">
                    <select value={mode} onChange={(e) => set(a.key, e.target.value === 'skip' ? { skip: true } : e.target.value === 'new' ? { new: { name: a.name, subtype: a.subtype } } : { account_id: e.target.value })}>
                      <option value="new">New account…</option>
                      {invAccounts.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
                      <option value="skip">Don't import</option>
                    </select>
                    {mode === 'new' && (
                      <>
                        <input value={c.new?.name ?? ''} onChange={(e) => set(a.key, { new: { ...c.new, name: e.target.value } })} style={{ width: 170 }} aria-label="New account name" />
                        <select value={c.new?.subtype || a.subtype} onChange={(e) => set(a.key, { new: { ...c.new, subtype: e.target.value } })} aria-label="Account type">
                          {Object.entries(SUBTYPE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                        </select>
                      </>
                    )}
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <div className="row"><div className="spacer" /><button className="primary" onClick={commit} disabled={busy}>{busy ? 'Importing…' : 'Import'}</button></div>
    </div>
  );
}

/* ---------------- Import ---------------- */

function MappingForm({ headers, mapping, setMapping }) {
  const col = (key, label, optional) => (
    <label className="field">{label}
      <select value={mapping[key] ?? ''} onChange={(e) => setMapping({ ...mapping, [key]: e.target.value === '' ? '' : Number(e.target.value) })}>
        <option value="">{optional ? '—' : 'Choose column…'}</option>
        {headers.map((h, i) => <option key={i} value={i}>{h || `Column ${i + 1}`}</option>)}
      </select>
    </label>
  );
  return (
    <div className="stack-sm">
      <div className="small secondary">This file's layout isn't one the app knows yet. Tell it which column is which.</div>
      <div className="grid grid-3">
        {col('date', 'Date')}
        {col('description', 'Description')}
        {!mapping.split ? col('amount', 'Amount') : <>{col('debit', 'Money out (debit)')}{col('credit', 'Money in (credit)')}</>}
        {col('category', "Bank's category", true)}
      </div>
      <div className="row wrap small">
        <label className="row"><input type="checkbox" checked={!!mapping.split} onChange={(e) => setMapping({ ...mapping, split: e.target.checked, amount: '', debit: '', credit: '' })} />Separate debit and credit columns</label>
        <label className="row"><input type="checkbox" checked={!!mapping.flip} onChange={(e) => setMapping({ ...mapping, flip: e.target.checked })} />Flip signs (purchases show as positive numbers)</label>
        <label className="row"><input type="checkbox" checked={mapping.has_header !== false} onChange={(e) => setMapping({ ...mapping, has_header: e.target.checked })} />First row is a header</label>
      </div>
    </div>
  );
}

function Importer({ onImported }) {
  const { accounts, pushToast } = useAppData();
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [mapping, setMapping] = useState({ has_header: true });
  const [target, setTarget] = useState('');
  const [newAcct, setNewAcct] = useState({ name: '', institution: '', type: 'checking', mask: '' });
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const input = useRef();

  const form = (extra = {}) => {
    const fd = new FormData();
    fd.append('file', file);
    if (preview?.needs_mapping) fd.append('mapping', JSON.stringify(mapping));
    Object.entries(extra).forEach(([k, v]) => fd.append(k, v));
    return fd;
  };

  const loadPreview = useCallback(async (f, m) => {
    const fd = new FormData();
    fd.append('file', f);
    if (m) fd.append('mapping', JSON.stringify(m));
    try {
      const p = await api.upload('/api/import/preview', fd);
      setPreview(p);
      return p;
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
      return null;
    }
  }, [pushToast]);

  const choose = async (f) => {
    if (!f) return;
    setFile(f);
    setResult(null);
    setMapping({ has_header: true });
    const p = await loadPreview(f);
    if (p && p.kind !== 'investment') {
      setTarget(p.matched_account_id ? String(p.matched_account_id) : 'new');
      setNewAcct({ name: p.account_suggestion.name, institution: p.account_suggestion.institution, type: p.account_suggestion.type, mask: p.account_suggestion.mask || '' });
    }
  };

  useEffect(() => {
    if (file && preview?.needs_mapping && mapping.date !== undefined && mapping.description !== undefined) {
      const ready = mapping.date !== '' && mapping.description !== '' && (mapping.split ? mapping.debit !== '' || mapping.credit !== '' : mapping.amount !== '' && mapping.amount !== undefined);
      if (ready) loadPreview(file, mapping);
    }
  }, [mapping]); // eslint-disable-line react-hooks/exhaustive-deps

  const commit = async () => {
    setBusy(true);
    try {
      const extra = target === 'new' ? { new_account: JSON.stringify(newAcct) } : { account_id: target };
      const r = await api.upload('/api/import/commit', form(extra));
      setResult(r);
      setFile(null);
      setPreview(null);
      onImported();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card">
      <div className="card-head"><h2>Import a file</h2><span className="sub">Bank and Fidelity CSVs, OFX or QFX. Re-importing overlapping dates is safe.</span></div>
      {!file && (
        <div className={`dropzone ${over ? 'over' : ''}`} onClick={() => input.current.click()}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); choose(e.dataTransfer.files[0]); }}>
          <Icon name="upload" width={22} height={22} />
          <div style={{ marginTop: 6 }}><b>Drop a bank export here</b> or click to choose</div>
          <div className="small muted">Chase, Capital One, American Express, Bank of America, Fidelity positions/activity and OFX/QFX files are recognized automatically</div>
          <input ref={input} type="file" accept=".csv,.ofx,.qfx,.txt" hidden onChange={(e) => choose(e.target.files[0])} />
        </div>
      )}
      {result && (
        <div className="banner" style={{ background: 'var(--good-soft)', marginTop: file ? 12 : 12 }}>
          <Icon name="check" width={16} height={16} />
          {result.kind === 'positions'
            ? `Updated ${result.added} holdings as of ${dateLabel(result.as_of, { year: true })}.`
            : `Imported ${result.added} new ${result.kind === 'activity' ? 'investment activity row' : 'transaction'}${result.added === 1 ? '' : 's'}${result.skipped ? `, skipped ${result.skipped} already in the app` : ''}.`}
        </div>
      )}
      {file && preview && preview.kind === 'investment' && (
        <InvestmentImport preview={preview} file={file} onCancel={() => { setFile(null); setPreview(null); }}
          onDone={(r) => { setResult(r); setFile(null); setPreview(null); onImported(); }} />
      )}
      {file && preview && preview.kind !== 'investment' && (
        <div className="stack">
          <div className="row wrap">
            <span className="badge blue">{preview.label}</span>
            <b className="truncate">{file.name}</b>
            <span className="secondary small">{preview.row_count} rows{preview.date_min ? ` · ${dateLabel(preview.date_min, { year: true })} – ${dateLabel(preview.date_max, { year: true })}` : ''}</span>
            <div className="spacer" />
            <button className="sm ghost" onClick={() => { setFile(null); setPreview(null); }}>Cancel</button>
          </div>
          {preview.needs_mapping && <MappingForm headers={preview.headers} mapping={mapping} setMapping={setMapping} />}
          {preview.rows.length > 0 && (
            <div className="table-wrap" style={{ maxHeight: 220, overflow: 'auto' }}>
              <table>
                <thead><tr><th>Date</th><th>Description</th><th>Bank category</th><th className="amount">Amount</th></tr></thead>
                <tbody>
                  {preview.rows.map((r, i) => (
                    <tr key={i}><td className="small nowrap">{r.date}</td><td className="small truncate" style={{ maxWidth: 380 }}>{r.description}</td>
                      <td className="small muted">{r.bank_category || ''}</td><td className={`amount small ${r.amount > 0 ? 'inflow' : ''}`}>{money(r.amount)}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="grid grid-2">
            <label className="field">Import into
              <select value={target} onChange={(e) => setTarget(e.target.value)}>
                <option value="new">A new account…</option>
                {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}{a.mask ? ` (…${a.mask})` : ''}</option>)}
              </select>
            </label>
            {target === 'new' && (
              <div className="grid grid-2">
                <label className="field">Account name<input value={newAcct.name} onChange={(e) => setNewAcct({ ...newAcct, name: e.target.value })} /></label>
                <label className="field">Type
                  <select value={newAcct.type} onChange={(e) => setNewAcct({ ...newAcct, type: e.target.value })}>
                    {Object.entries(TYPE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                  </select>
                </label>
              </div>
            )}
          </div>
          <div className="row">
            <div className="spacer" />
            <button className="primary" onClick={commit} disabled={busy || !preview.row_count || (target === 'new' && !newAcct.name.trim())}>
              {busy ? 'Importing…' : `Import ${preview.row_count} transactions`}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

/* ---------------- Plaid ---------------- */

const PLAID_NOTES = [
  ['Large banks and card issuers', 'Connect a bank. Most large banks (Chase, Bank of America, Wells Fargo, Citi, Capital One, American Express and others) have you sign in on their own site (OAuth), and the Trial plan includes them without extra registration. Most ask you to re-approve access about once a year; use Reconnect when a sync reports it.'],
  ['Bank of America', 'One login brings in every checking, savings and card account; BofA’s screen doesn’t let you pick. Merrill investment accounts are not included.'],
  ['Online savings banks', 'Many online banks offer no CSV or OFX download. Connecting them through Plaid is the easiest way to track them; otherwise add the account manually.'],
  ['Brokerages and retirement accounts', 'Use Connect investments, not Connect a bank, so holdings and activity come through. Search for your brokerage and sign in; a workplace 401(k) linked to the same login usually comes along. Some brokerages take longer to turn on for a new Plaid account; if yours isn’t listed or fails right away, check Plaid Dashboard → OAuth institutions, wait a day, or use file import.'],
];

function PlaidNotes() {
  return (
    <details className="small secondary">
      <summary style={{ cursor: 'pointer' }}>Notes for each bank</summary>
      <dl style={{ margin: '8px 0 0' }}>
        {PLAID_NOTES.map(([name, text]) => (
          <div key={name} style={{ marginBottom: 8 }}>
            <dt style={{ fontWeight: 600 }}>{name}</dt>
            <dd style={{ margin: 0 }}>{text}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

function PlaidLauncher({ token, onSuccess, onExit }) {
  const { open, ready } = usePlaidLink({ token, onSuccess, onExit });
  useEffect(() => { if (ready) open(); }, [ready, open]);
  return null;
}

function whenLabel(isoUtc) {
  return new Date(isoUtc).toLocaleString(undefined, { weekday: 'short', hour: 'numeric', minute: '2-digit' });
}

// SQLite's datetime('now') is UTC without a zone ("2026-12-05 02:32:15"). Show it in local time: weekday within
// the last week, otherwise the date.
function syncedLabel(sqliteUtc) {
  const d = new Date(`${sqliteUtc.replace(' ', 'T')}Z`);
  const recent = Date.now() - d.getTime() < 6 * 86400000;
  return d.toLocaleString(undefined, recent ? { weekday: 'short', hour: 'numeric', minute: '2-digit' }
    : { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
}

// Plaid errors are stored as "CODE message"; show just the message, as a sentence.
function plaidMessage(err) {
  const msg = (err || '').replace(/^[A-Z_]+ /, '');
  return msg.charAt(0).toUpperCase() + msg.slice(1);
}

function AutoSyncRow({ status, items, onChanged }) {
  const { pushToast } = useAppData();
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  // The schedule runs in your timezone; tell the backend which one that is.
  useEffect(() => {
    if (tz && status.timezone !== tz) api.put('/api/plaid/auto-sync', { timezone: tz }).then(onChanged).catch(() => {});
  }, [tz, status.timezone, onChanged]);
  const toggle = async (change) => {
    try {
      await api.put('/api/plaid/auto-sync', change);
      onChanged();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };
  const last = status.last;
  // Logins that need reconnecting say so on their own row; don't repeat them here.
  const paused = items.filter((it) => it.needs_reconnect).map((it) => `${it.institution_name}:`);
  const errors = (last?.errors || []).filter((e) => !paused.some((p) => e.startsWith(p)));
  return (
    <div className="stack-sm">
      <label className="row"><input type="checkbox" checked={status.enabled} onChange={(e) => toggle({ enabled: e.target.checked })} />
        Sync automatically at 7 AM and 7 PM while the app is running</label>
      <div className="small muted">Each sync first asks the bank for new data, which can take a few minutes.</div>
      <div className="small muted">
        {last ? `Last sync ${whenLabel(last.at)}${last.automatic ? ' (automatic)' : ''} · ${last.added} new` : 'Not synced yet'}
        {status.enabled && ` · next ${whenLabel(status.next_at)}`}
      </div>
      {errors.length > 0 && <div className="error-text small">{errors.join(' · ')}</div>}
    </div>
  );
}

function PlaidPanel({ onSynced }) {
  const { pushToast, version } = useAppData();
  const { data, reload } = useApi('/api/plaid/status', null, [version]);
  const [token, setToken] = useState(null);
  const [linking, setLinking] = useState(false);
  const [syncingId, setSyncingId] = useState(null);
  const job = useSyncJob();
  const syncing = !!job?.running;
  const busy = linking || syncing || syncingId !== null;

  const start = async (itemId, kind = 'banking') => {
    try {
      const r = await api.post('/api/plaid/link-token', itemId ? { item_id: itemId, kind } : { kind });
      setToken({ value: r.link_token, itemId, kind });
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };
  const onSuccess = async (publicToken, metadata) => {
    const itemId = token?.itemId;
    const kind = token?.kind;
    setToken(null);
    setLinking(true);
    try {
      if (itemId) {
        const [r] = (await api.post('/api/plaid/sync', { item_id: itemId, reconnected: true })).results;
        if (r?.error) pushToast({ kind: 'error', text: `Reconnected, but the sync failed: ${r.error}` });
        else pushToast({ text: 'Reconnected and synced.' });
      } else {
        const r = await api.post('/api/plaid/exchange', { public_token: publicToken, institution: metadata.institution, kind });
        pushToast({ text: `Connected ${metadata.institution?.name}. ${r.added} transactions imported.` });
      }
      reload();
      onSynced();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    } finally {
      setLinking(false);
    }
  };
  // Runs in the background; progress shows below and in the sidebar, which also reloads data when it's done.
  const syncAll = async () => {
    try {
      await api.post('/api/plaid/sync');
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
    checkSyncNow();
  };
  // One connection: asks the bank for new data, then syncs, in the background like Sync all.
  const syncOne = async (item) => {
    setSyncingId(item.id);
    try {
      const r = await api.post('/api/plaid/sync', { item_id: item.id });
      const refused = r.results?.[0];
      if (refused?.error) pushToast({ kind: 'error', text: `${item.institution_name}: ${refused.error}` });
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    } finally {
      setSyncingId(null);
    }
    checkSyncNow();
  };
  const remove = async (item) => {
    if (!window.confirm(`Disconnect ${item.institution_name}? Its accounts and history stay; they just stop syncing.`)) return;
    const r = await api.del(`/api/plaid/items/${item.id}`);
    if (r.warning) pushToast({ kind: 'error', text: r.warning });
    reload();
    onSynced();
  };

  if (!data) return null;
  return (
    <div className="card">
      <div className="card-head">
        <h2>Automatic sync (Plaid)</h2>
        <span className="sub">Free Trial plan: up to 10 bank logins, real data, no card needed</span>
      </div>
      {!data.configured ? (
        <div className="stack-sm secondary">
          <p>Connect your banks, cards and brokerages once and pull new data with one click. One-time setup, about 5 minutes:</p>
          <ol style={{ margin: 0, paddingLeft: 18, lineHeight: 1.7 }}>
            <li>Sign up at <a href="https://dashboard.plaid.com/signup" target="_blank" rel="noreferrer">dashboard.plaid.com/signup</a> and apply for the <b>Trial</b> plan. It is free and usually approved right away.</li>
            <li>Copy your <b>client_id</b> and <b>production secret</b> from Developers → Keys.</li>
            <li>Add them to the <code>.env</code> file at the project root, then restart the backend:
              <pre style={{ background: 'var(--surface-2)', padding: 10, borderRadius: 8, overflow: 'auto' }}>PLAID_CLIENT_ID=your_client_id{'\n'}PLAID_SECRET=your_production_secret{'\n'}PLAID_ENV=production</pre>
            </li>
            <li>Come back here and link each login once. Banks and cards use <b>Connect a bank</b>; brokerages and retirement accounts use <b>Connect investments</b>.</li>
          </ol>
          <PlaidNotes />
          <p className="small">Each login uses one of the 10 free slots permanently, even if removed, so link each one once. Prefer not to? File import works for any bank that offers a CSV, OFX or QFX download.</p>
        </div>
      ) : (
        <div className="stack-sm">
          <div className="row wrap">
            <button className="primary" onClick={() => start()} disabled={busy}><Icon name="link" />Connect a bank</button>
            <button onClick={() => start(undefined, 'investments')} disabled={busy}><Icon name="trend" />Connect investments</button>
            {data.items.length > 0 && <button onClick={syncAll} disabled={busy}><Icon name="refresh" />{syncing ? 'Syncing…' : 'Sync all'}</button>}
            <span className="small muted">{data.items.length}/10 trial slots used · environment: {data.env}</span>
          </div>
          <SyncProgress />
          {data.items.length > 0 && <AutoSyncRow status={data.auto_sync} items={data.items} onChanged={reload} />}
          {data.items.length === 0 && <PlaidNotes />}
          {data.items.map((it) => (
            <div key={it.id} className="list-row">
              <Icon name="bank" width={16} height={16} />
              <div style={{ flex: 1 }}>
                <div className="row" style={{ gap: 8 }}>
                  <span style={{ fontWeight: 500 }}>{it.institution_name}</span>
                  {it.needs_reconnect && <span className="badge amber" title={it.last_error}>Needs reconnect</span>}
                </div>
                <div className="small muted">{it.products === 'investments' ? 'Investments' : 'Bank'} · {it.account_count} {it.account_count === 1 ? 'account' : 'accounts'} · {it.last_synced_at ? `synced ${syncedLabel(it.last_synced_at)}` : 'never synced'}</div>
                {it.needs_reconnect ? (
                  <div className="small secondary">{it.institution_name} wants you to sign in again. Syncing is paused until you reconnect.</div>
                ) : it.last_error && (
                  <div className="error-text small" title={it.last_error}>Last sync failed: {plaidMessage(it.last_error)}</div>
                )}
              </div>
              {it.needs_reconnect && <button className="sm primary" onClick={() => start(it.id)} disabled={busy}>Reconnect</button>}
              {!it.needs_reconnect && (
                <button className="sm" onClick={() => syncOne(it)} disabled={busy}>
                  <Icon name="refresh" width={14} height={14} />{syncingId === it.id || (syncing && job?.steps?.length === 1 && job.steps[0].item === it.institution_name) ? 'Syncing…' : 'Sync'}
                </button>
              )}
              <button className="sm ghost" onClick={() => remove(it)}>Disconnect</button>
            </div>
          ))}
        </div>
      )}
      {token && <PlaidLauncher token={token.value} onSuccess={onSuccess} onExit={() => setToken(null)} />}
    </div>
  );
}

/* ---------------- Accounts ---------------- */

function BalanceModal({ acct, onClose, onSaved }) {
  // Credit cards are stored as negative debt; show them as amount owed (negative when overpaid).
  const [bal, setBal] = useState(acct.current_balance !== null
    ? (acct.type === 'credit' ? -acct.current_balance : acct.current_balance).toFixed(2) : '');
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const { pushToast } = useAppData();
  const save = async () => {
    try {
      await api.post(`/api/accounts/${acct.id}/balance`, { balance: parseFloat(bal), date });
      onSaved();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };
  return (
    <Modal title={`Update balance · ${acct.name}`} onClose={onClose}
      footer={<><button onClick={onClose}>Cancel</button><button className="primary" onClick={save}>Save</button></>}>
      <p className="secondary">{acct.type === 'credit' ? 'Enter what you currently owe. If you overpaid, enter it as a negative number.' : 'Enter the balance shown on the bank’s website.'} Past balances are worked out from transactions.</p>
      <div className="grid grid-2">
        <label className="field">{acct.type === 'credit' ? 'Amount owed' : 'Balance'}<input inputMode="decimal" value={bal} onChange={(e) => setBal(e.target.value)} /></label>
        <label className="field">As of<input type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
      </div>
    </Modal>
  );
}

function NewAccountModal({ onClose, onSaved }) {
  const [f, setF] = useState({ name: '', institution: '', type: 'savings', subtype: 'brokerage', balance: '' });
  const { pushToast } = useAppData();
  const save = async () => {
    try {
      await api.post('/api/accounts', f);
      onSaved();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };
  return (
    <Modal title="Add an account manually" onClose={onClose}
      footer={<><button onClick={onClose}>Cancel</button><button className="primary" onClick={save} disabled={!f.name.trim()}>Add account</button></>}>
      <p className="secondary">Useful for accounts without exports, such as some online savings banks, or a 401(k) you only check now and then. Add interest and transfers as transactions, and update the balance now and then.</p>
      <div className="grid grid-2">
        <label className="field">Name<input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="High-Yield Savings" /></label>
        <label className="field">Institution<input value={f.institution} onChange={(e) => setF({ ...f, institution: e.target.value })} placeholder="Online Bank" /></label>
        <label className="field">Type
          <select value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })}>{Object.entries(TYPE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        </label>
        {f.type === 'investment' && (
          <label className="field">Account kind
            <select value={f.subtype} onChange={(e) => setF({ ...f, subtype: e.target.value })}>{Object.entries(SUBTYPE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
          </label>
        )}
        <label className="field">{f.type === 'credit' ? 'Amount owed today' : f.type === 'investment' ? 'Value today' : 'Balance today'}<input inputMode="decimal" value={f.balance} onChange={(e) => setF({ ...f, balance: e.target.value })} /></label>
      </div>
    </Modal>
  );
}

const GUIDES = [
  ['Chase (checking and credit card)', 'Sign in at chase.com, open the account, select the download icon above the transactions, choose "Spreadsheet (Excel, CSV)" and a date range, then download. Chase keeps about 2 years of activity. QFX also works. Or connect Chase through Plaid.'],
  ['Capital One', 'Sign in, open the card, choose "View Statements & Transactions" → "Download Transactions", pick CSV and a date range. Or connect through Plaid.'],
  ['American Express', 'On americanexpress.com (the app can’t export): Statements & Activity → Custom Date Range → pick dates → Search → Download → CSV. Then tick "Include all additional transaction details", since choosing CSV clears it; without it the app can’t recognize the file. Pending charges aren’t included until they post. Or connect Amex through Plaid.'],
  ['Bank of America', 'On bankofamerica.com, open the account and select Download above the transactions. Checking/savings: pick a date range, File type "Microsoft Excel Format" (it saves a .csv). Credit card: pick a statement period (about 12 months back), File type "Microsoft Excel". Quicken (QFX) works too. Or connect through Plaid.'],
  ['Wells Fargo', 'On wellsfargo.com, open the account, choose Download Account Activity, pick a date range and "Comma Delimited". Quicken (QFX) works too. Or connect through Plaid.'],
  ['Any other bank', 'Look for Download or Export above the transactions. An OFX or QFX (Quicken) file works from almost any bank. Any CSV works too: map its date, description and amount columns once.'],
  ['Banks with no export', 'Some online savings banks only offer PDF statements. Use Plaid, or add the account manually: transfers into it already show up from your checking account, so you only need monthly interest and an occasional balance update.'],
  ['Fidelity (brokerage, IRA, 401(k))', 'Positions: Fidelity.com → Positions → the download icon (or the three-dot menu → Download). One file covers every account on your login, including a linked workplace 401(k). Download it monthly to build value history. Activity: Activity & Orders → History → pick a range (about 90 days per file) → Download, for dividends, buys and IRA contributions. Or connect Fidelity through Plaid for automatic holdings and activity.'],
];

export default function Accounts() {
  const { accounts, dataChanged, version, pushToast } = useAppData();
  const t = useTheme();
  const nw = useApi('/api/networth', null, [version]);
  const imports = useApi('/api/imports', null, [version]);
  const [balanceFor, setBalanceFor] = useState(null);
  const [adding, setAdding] = useState(false);

  const undo = async (imp) => {
    if (!window.confirm(`Remove the ${imp.rows_added} transactions added by ${imp.filename}?`)) return;
    const r = await api.del(`/api/imports/${imp.id}`);
    pushToast({ text: `Removed ${r.deleted_transactions} transactions.` });
    dataChanged();
  };
  const del = async (a) => {
    if (!window.confirm(`Delete ${a.name} and all ${a.txn_count} of its transactions? This cannot be undone.`)) return;
    await api.del(`/api/accounts/${a.id}`);
    dataChanged();
  };
  const setLiquid = async (a, liquid) => {
    try {
      // Matching the automatic choice stores "automatic", so the account follows future type changes.
      await api.patch(`/api/accounts/${a.id}`, { liquid: liquid === a.liquid_default ? null : liquid });
      dataChanged();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };
  const rename = async (a, name) => {
    if (name && name !== a.name) { await api.patch(`/api/accounts/${a.id}`, { name }); dataChanged(); }
  };

  const n = nw.data;
  return (
    <div className="stack">
      <PageHead title="Accounts & Import" sub="Bring in data from your banks, then keep balances current for net worth.">
        <button onClick={() => setAdding(true)}><Icon name="plus" />Add account manually</button>
      </PageHead>

      {n && accounts.length > 0 && (
        <div className="grid grid-1-2">
          <div className="stack">
            <StatTile label="Net worth" value={money0(n.net)} hero>
              <div className="small muted" style={{ marginTop: 6 }}>{money0(n.assets)} assets · {money0(n.liabilities)} card balances</div>
            </StatTile>
            <StatTile label="Liquid net worth" value={money0(n.liquid.net)}>
              <div className="small muted" style={{ marginTop: 6 }}>
                {n.liquid.accounts} account{n.liquid.accounts === 1 ? '' : 's'} checked under <b>Liquid</b> below
                {n.liquid.excluded > 0 && ` · leaves out ${money0(n.liquid.excluded)} in retirement and locked accounts`}
              </div>
            </StatTile>
          </div>
          <div className="card">
            <div className="card-head"><h2>Net worth over time</h2><span className="sub">Month-end, rebuilt from balances and transactions</span></div>
            <div className="legend" style={{ marginBottom: 8 }}>
              <span><i className="line-key" style={{ background: t.accent }} />Net worth</span>
              <span><i className="line-key" style={{ background: t.series('#eb6834') }} />Liquid net worth</span>
            </div>
            <ResponsiveContainer width="100%" height={220}>
              <ComposedChart data={n.history} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid vertical={false} stroke={t.grid} />
                <XAxis dataKey="month" tickFormatter={(m) => monthLabel(m)} tickLine={false} axisLine={{ stroke: t.axis }} tick={{ fill: t.muted }} />
                <YAxis tickFormatter={axisMoney} tickLine={false} axisLine={false} tick={{ fill: t.muted }} width={56} domain={['auto', 'auto']} />
                <Tooltip cursor={{ stroke: t.axis }} content={<ChartTip labelFormat={(m) => monthLabel(m, true)} rows={(p) => [
                  { name: 'Net worth', value: p[0].payload.net, color: t.accent, dataKey: 'net' },
                  { name: 'Liquid net worth', value: p[0].payload.liquid, color: t.series('#eb6834'), dataKey: 'liquid' },
                  { name: 'Assets', value: p[0].payload.assets, color: t.muted, dataKey: 'a' },
                  { name: 'Card balances', value: -p[0].payload.liabilities, color: t.muted, dataKey: 'l' },
                ]} />} />
                <Area type="monotone" dataKey="net" name="Net worth" stroke={t.accent} strokeWidth={2} fill={t.accent} fillOpacity={0.1}
                  activeDot={{ r: 4, stroke: t.surface, strokeWidth: 2 }} isAnimationActive={false} />
                <Line type="monotone" dataKey="liquid" name="Liquid net worth" stroke={t.series('#eb6834')} strokeWidth={2} dot={false}
                  activeDot={{ r: 4, stroke: t.surface, strokeWidth: 2 }} isAnimationActive={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      <div className="card">
        <div className="card-head"><h2>Accounts</h2></div>
        {accounts.length === 0 ? (
          <Empty title="No accounts yet">Import a file below and an account is created for you, or connect banks with Plaid.</Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>Account</th><th>Type</th><th>Source</th><th>Data</th><th className="amount">Balance</th>
                <th title="Counts toward liquid net worth: money you can reach without retirement-account penalties">Liquid</th><th /></tr></thead>
              <tbody>
                {[...accounts].sort(byType).map((a) => (
                  <tr key={a.id}>
                    <td>
                      <input defaultValue={a.name} key={a.name} aria-label="Account name" style={{ border: '1px solid transparent', background: 'transparent', padding: '3px 6px', fontWeight: 500, width: '100%' }}
                        onBlur={(e) => rename(a, e.target.value.trim())} onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()} />
                      <div className="small muted" style={{ paddingLeft: 7 }}>{a.institution}{a.mask ? ` · …${a.mask}` : ''}</div>
                    </td>
                    <td className="secondary">{a.type === 'investment' ? SUBTYPE_LABEL[a.subtype] || 'Investment' : TYPE_LABEL[a.type]}</td>
                    <td><span className={`badge ${a.source === 'plaid' ? 'green' : a.source === 'csv' ? 'blue' : ''}`}>{a.source === 'plaid' ? 'Plaid' : a.source === 'csv' ? 'File import' : 'Manual'}</span></td>
                    <td className="small secondary">{a.type === 'investment'
                      ? <>{a.holdings_count} holdings<br />{a.inv_txn_count} activity rows</>
                      : <>{a.txn_count} transactions{a.first_date ? <><br />{dateLabel(a.first_date, { year: true })} – {dateLabel(a.last_date, { year: true })}</> : ''}</>}</td>
                    <td className="amount">
                      <b>{a.current_balance === null ? '—' : a.type === 'credit' ? money(Math.abs(a.current_balance)) : money(a.current_balance)}</b>
                      {a.type === 'credit' && a.current_balance !== null && a.current_balance !== 0 &&
                        <span className="small muted">{a.current_balance > 0 ? ' credit' : ' owed'}</span>}
                      <div className="small muted">{a.balance_updated_at ? `as of ${dateLabel(a.balance_updated_at)}` : 'not set'}</div>
                    </td>
                    <td>
                      <label className="row small secondary" style={{ gap: 6 }}
                        title={a.liquid === null ? 'Automatic: retirement accounts, HSAs and CDs are left out' : 'Set by you'}>
                        <input type="checkbox" checked={a.in_liquid} onChange={(e) => setLiquid(a, e.target.checked)}
                          aria-label={`Count ${a.name} in liquid net worth`} />
                        {a.liquid !== null && <span className="muted">custom</span>}
                      </label>
                    </td>
                    <td className="right nowrap">
                      <button className="sm" onClick={() => setBalanceFor(a)}>Update balance</button>
                      <button className="ghost icon" onClick={() => del(a)} aria-label="Delete account"><Icon name="trash" /></button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <DataHealthCard />

      <div className="grid grid-2">
        <Importer onImported={dataChanged} />
        <PlaidPanel onSynced={dataChanged} />
      </div>

      <div className="grid grid-2">
        <div className="card">
          <div className="card-head"><h2>Getting data out of your banks</h2></div>
          {GUIDES.map(([title, body]) => (
            <details key={title} className="list-row" style={{ display: 'block' }}>
              <summary style={{ cursor: 'pointer', fontWeight: 500 }}>{title}</summary>
              <p className="secondary small" style={{ marginTop: 6 }}>{body}</p>
            </details>
          ))}
        </div>
        <div className="card">
          <div className="card-head"><h2>Import history</h2><span className="sub">Undo removes exactly what that file added</span></div>
          {!imports.data || imports.data.length === 0 ? <div className="small muted">No imports yet.</div> : imports.data.map((i) => (
            <div key={i.id} className="list-row">
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="truncate" style={{ fontWeight: 500 }}>{i.filename}</div>
                <div className="small muted">{i.account_name || (i.format === 'fidelity_positions' ? 'Fidelity positions' : 'Fidelity activity')} · {i.format === 'fidelity_positions' ? `${i.rows_added} holdings updated` : `${i.rows_added} added, ${i.rows_skipped} skipped`} · {i.created_at}</div>
              </div>
              {i.format !== 'fidelity_positions' && <button className="sm ghost" onClick={() => undo(i)}>Undo</button>}
            </div>
          ))}
        </div>
      </div>

      {balanceFor && <BalanceModal acct={balanceFor} onClose={() => setBalanceFor(null)} onSaved={() => { setBalanceFor(null); dataChanged(); }} />}
      {adding && <NewAccountModal onClose={() => setAdding(false)} onSaved={() => { setAdding(false); dataChanged(); }} />}
    </div>
  );
}
