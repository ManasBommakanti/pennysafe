import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../api';
import { useAppData } from '../appdata';
import Icon from '../components/icons';
import { axisMoney, ChartTip, Delta, Empty, ErrorBox, Loading, Modal, PageHead, StatTile } from '../components/ui';
import { dateLabel, money, money0, monthLabel, pct } from '../format';
import { useApi } from '../hooks';
import { useTheme } from '../theme';

const SHORT_CLASS = { mutual_fund: 'Fund', etf: 'ETF', stock: 'Stock', cash: 'Cash', bond: 'Bond', other: 'Other' };
const TYPE_LABEL = {
  buy: 'Bought', sell: 'Sold', dividend: 'Dividend', interest: 'Interest', contribution: 'Contribution',
  withdrawal: 'Withdrawal', fee: 'Fee', reinvest: 'Reinvested', other: 'Other',
};
// Fixed categorical slots, assigned by account (never by rank).
const SLOTS = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#6250d6', '#e34948'];

function Gain({ value, pctValue }) {
  if (value === null || value === undefined) return <span className="muted">—</span>;
  return (
    <span className={value >= 0 ? 'good' : 'bad'}>
      {value >= 0 ? '+' : '−'}{money(Math.abs(value))}{pctValue !== null && pctValue !== undefined ? ` (${pct(Math.abs(pctValue), 1)})` : ''}
    </span>
  );
}

function ContributionModal({ acct, year, onClose, onSaved }) {
  const [v, setV] = useState(acct.contributions_ytd ? String(acct.contributions_ytd) : '');
  const { pushToast } = useAppData();
  const save = async (amount) => {
    try {
      await api.put('/api/investments/contributions', { account_id: acct.id, year, amount });
      onSaved();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };
  return (
    <Modal title={`${year} contributions · ${acct.name}`} onClose={onClose}
      footer={<>
        {acct.contribution_override && <button onClick={() => save(null)}>Use imported activity</button>}
        <div className="spacer" />
        <button onClick={onClose}>Cancel</button>
        <button className="primary" onClick={() => save(v === '' ? null : Number(v))}>Save</button>
      </>}>
      <p className="secondary">
        {acct.limit_kind === '401k' || acct.limit_kind === '401k_total'
          ? '401(k) “Contributions” rows usually include your employer’s match, so they can’t be checked against your own limit. Enter your year-to-date employee contributions from your latest pay stub or your plan’s website to compare against the employee limit.'
          : 'Contributions are counted from imported activity. Enter a total here to override it.'}
      </p>
      <label className="field">Contributed so far in {year}<input inputMode="decimal" value={v} onChange={(e) => setV(e.target.value.replace(/[^0-9.]/g, ''))} /></label>
    </Modal>
  );
}

// One circle per fund; area is proportional to value. Every circle is labeled, so one hue is enough.
// Past the largest ALLOC_MAX funds, the rest fold into one "Other" circle.
const ALLOC_MAX = 8;

function AllocationCircles({ positions, colorOf, t }) {
  const MAX = 190;
  const MIN = 18;
  const total = positions.reduce((s, p) => s + p.value, 0) || 1;
  const items = positions.slice(0, ALLOC_MAX).map((p) => ({
    key: p.security_id, label: p.symbol || p.name, name: p.symbol ? p.name : null, value: p.value, color: colorOf(p),
  }));
  const rest = positions.slice(ALLOC_MAX);
  if (rest.length) items.push({ key: 'other', label: `Other (${rest.length} funds)`, name: null, value: rest.reduce((s, p) => s + p.value, 0), color: t.muted });
  items.forEach((it) => (it.share = it.value / total));
  const top = Math.max(...items.map((it) => it.share), 0.0001);
  return (
    <div className="alloc-circles">
      {items.map((it) => {
        const d = Math.max(MIN, MAX * Math.sqrt(it.share / top));
        return (
          <div key={it.key} className="alloc-item" title={`${it.name || it.label}: ${money(it.value)} (${pct(it.share, 1)})`}>
            <div className="alloc-bubble" style={{ width: d, height: d, borderColor: it.color, background: `color-mix(in srgb, ${it.color} 30%, transparent)` }} role="img" aria-label={`${it.name || it.label}: ${money0(it.value)}, ${pct(it.share)}`}>
              {d >= 70 && <b className="num">{pct(it.share)}</b>}
            </div>
            <div className="alloc-label small">
              <div style={{ fontWeight: 500 }} className="truncate">{it.label}</div>
              {it.name && <div className="muted truncate" style={{ maxWidth: 180 }}>{it.name}</div>}
              <div className="muted num">{money0(it.value)}{d < 70 && ` · ${pct(it.share)}`}</div>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export default function Investments() {
  const { version, dataChanged } = useAppData();
  const t = useTheme();
  const [acctFilter, setAcctFilter] = useState('all');
  const { data, error } = useApi('/api/investments', acctFilter === 'all' ? null : { account_id: acctFilter }, [version]);
  const [editing, setEditing] = useState(null);

  const colorFor = useMemo(() => {
    const map = {};
    (data?.all_accounts || []).forEach((a, i) => (map[a.id] = i < SLOTS.length ? t.series(SLOTS[i]) : t.muted));
    return map;
  }, [data, t]);

  if (error) return <ErrorBox error={error} />;
  const head = (
    <PageHead title="Investments" sub="Brokerage, IRA and 401(k) accounts together">
      {data?.all_accounts?.length > 1 && (
        <select className="action" value={acctFilter} onChange={(e) => setAcctFilter(e.target.value)} aria-label="Account">
          <option value="all">All accounts</option>
          {data.all_accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </select>
      )}
      <Link to="/accounts"><button><Icon name="upload" />Import or connect</button></Link>
    </PageHead>
  );
  if (!data) return <>{head}<Loading /></>;
  if (data.all_accounts.length === 0) {
    return (
      <div className="stack">
        {head}
        <div className="card">
          <Empty title="No investment accounts yet" action={<Link to="/accounts"><button className="primary"><Icon name="upload" />Go to Accounts &amp; Import</button></Link>}>
            Connect your brokerage through Plaid (Connect investments), or add an account manually. Fidelity files import directly: open Positions
            on Fidelity.com and choose Download (one file covers every account on the login), plus the Activity &amp; Orders history for dividends and contributions.
          </Empty>
        </div>
      </div>
    );
  }

  const accts = data.accounts;
  const all = acctFilter === 'all';
  // Color follows the fund (its slot across all accounts), never its rank in this view.
  const fundColor = (p) => (data.fund_slots[p.security_id] !== undefined ? t.series(SLOTS[data.fund_slots[p.security_id]]) : t.muted);
  const positions = data.positions;
  const maxShare = Math.max(...positions.map((p) => p.share), 0.0001);
  const iraAccts = accts.filter((a) => a.limit_kind === 'ira');

  return (
    <div className="stack">
      {head}

      <div className="grid grid-4">
        <StatTile label="Portfolio value" value={money0(data.total_value)} hero>
          {data.prev_month_total !== null
            ? <Delta cur={data.total_value} prev={data.prev_month_total} upIsGood format="money" vs="since last month-end" />
            : <div className="delta secondary">Change since last month-end shows after a month of syncs</div>}
          <div className="small muted" style={{ marginTop: 4 }}>Change includes new contributions</div>
        </StatTile>
        <StatTile label="Unrealized gain" value={<Gain value={data.unrealized_gain} />}>
          <div className="delta secondary">
            {data.unrealized_pct !== null ? `${pct(data.unrealized_pct, 1)} on ${money0(data.cost_basis)} invested` : 'No cost basis available'}
            <span className="vs">· where cost basis is known</span>
          </div>
        </StatTile>
        <StatTile label="Dividends & interest" value={money0(data.income_12m)}>
          <div className="delta secondary">Last 12 months, from imported activity</div>
        </StatTile>
        <StatTile label={`IRA contributions ${data.year}`} value={iraAccts.length ? money0(data.ira_contributions) : '—'}>
          {iraAccts.length ? (
            <div style={{ marginTop: 8 }}>
              <div className="meter"><div className={`meter-fill ${data.ira_contributions > data.limits.ira ? 'over' : ''}`} style={{ width: `${Math.min(1, data.ira_contributions / data.limits.ira) * 100}%` }} /></div>
              <div className="small muted" style={{ marginTop: 6 }}>{money0(Math.max(data.limits.ira - data.ira_contributions, 0))} of the {money0(data.limits.ira)} limit left</div>
            </div>
          ) : <div className="delta secondary">No IRA connected</div>}
        </StatTile>
      </div>

      <div className="card">
        <div className="card-head"><h2>Allocation</h2><span className="sub">By fund, {all ? 'all accounts combined' : accts[0]?.name}</span></div>
        {positions.length ? <AllocationCircles positions={positions} colorOf={fundColor} t={t} /> : <div className="small muted">No holdings in this account.</div>}
      </div>

      <div className="card">
        <div className="card-head"><h2>Accounts</h2></div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Account</th><th className="amount">Value</th><th className="amount">Unrealized gain</th><th className="amount">Holdings</th><th>Updated</th><th style={{ width: 280 }}>Contributions {data.year}</th></tr></thead>
            <tbody>
              {accts.map((a) => (
                <tr key={a.id}>
                  <td>
                    <div className="row"><i className="dot" style={{ background: colorFor[a.id] }} /><b style={{ fontWeight: 500 }}>{a.name}</b><span className="badge blue">{a.subtype_label}</span></div>
                    <div className="small muted" style={{ paddingLeft: 16 }}>{a.institution}{a.mask ? ` · …${a.mask}` : ''} · {a.source === 'plaid' ? 'Plaid' : a.source === 'csv' ? 'File import' : 'Manual'}</div>
                  </td>
                  <td className="amount"><b>{money(a.value)}</b></td>
                  <td className="amount"><Gain value={a.gain} pctValue={a.cost_basis ? a.gain / a.cost_basis : null} /></td>
                  <td className="amount secondary">{a.holdings_count}</td>
                  <td className="secondary small">{a.updated ? dateLabel(a.updated) : 'never'}</td>
                  <td>
                    {a.limit ? (
                      <div>
                        <div className="row small">
                          <span>{money0(a.contributions_ytd)} <span className="muted">of {money0(a.limit)}{a.limit_kind === 'ira' && iraAccts.length > 1 ? ' (shared IRA limit)' : a.limit_kind === '401k_total' ? ' you + employer' : a.limit_kind === '401k' ? ' your deferrals' : ''}</span></span>
                          <div className="spacer" />
                          <button className="sm ghost" onClick={() => setEditing(a)}><Icon name="edit" />{a.contribution_override ? 'Edited' : a.limit_kind === '401k_total' ? 'Enter yours' : 'Edit'}</button>
                        </div>
                        <div className="meter" style={{ marginTop: 4, height: 6 }}><div className={`meter-fill ${a.contributions_ytd > a.limit ? 'over' : ''}`} style={{ width: `${Math.min(1, a.contributions_ytd / a.limit) * 100}%` }} /></div>
                      </div>
                    ) : (
                      <span className="small secondary">{a.contributions_ytd ? `${money0(a.contributions_ytd)} deposited` : '—'} <span className="muted">· no annual limit</span></span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="small muted" style={{ marginTop: 10 }}>
          Limits are the {data.year} IRS limits for under-50s: {money0(data.limits.ira)} across all IRAs, {money0(data.limits['401k'])} in your own 401(k) deferrals, and {money0(data.limits['401k_total'])} in total 401(k) contributions including the employer match.
          Imported 401(k) contributions include the match, so they're compared with the total limit until you enter your own number.
        </p>
      </div>

      <div className="card">
        <div className="card-head">
          <h2>Holdings</h2>
          <span className="sub">{all ? 'Same fund in several accounts is combined' : accts[0]?.name}</span>
        </div>
        <div className="table-wrap">
          <table>
            <thead><tr><th>Holding</th><th>Type</th>{all && <th>Account</th>}<th className="amount">Shares</th><th className="amount">Price</th><th className="amount">Value</th><th className="amount">{all ? 'Share of portfolio' : 'Share of account'}</th><th className="amount">Cost basis</th><th className="amount">Gain</th></tr></thead>
            <tbody>
              {positions.map((p) => (
                <tr key={`${p.security_id}-${p.account_id || 'all'}`}>
                  <td style={{ maxWidth: 300 }}>
                    <div style={{ fontWeight: 600 }} className="truncate" title={p.name}>{p.symbol || p.name}</div>
                    {p.symbol && <div className="small muted truncate" title={p.name}>{p.name}</div>}
                  </td>
                  <td className="small secondary nowrap">{SHORT_CLASS[p.asset_class]}</td>
                  {all && <td className="small secondary">{p.accounts.join(', ')}</td>}
                  <td className="amount secondary">{p.quantity ? Number(p.quantity).toLocaleString(undefined, { maximumFractionDigits: 3 }) : '—'}</td>
                  <td className="amount secondary">{p.price ? money(p.price) : '—'}</td>
                  <td className="amount"><b>{money(p.value)}</b></td>
                  <td className="amount" style={{ minWidth: 150 }}>
                    <div className="row" style={{ justifyContent: 'flex-end' }}>
                      <div style={{ width: 70 }}><div className="hbar" style={{ width: `${(p.share / maxShare) * 100}%`, height: 6, background: fundColor(p) }} /></div>
                      <span className="num" style={{ width: 46 }}>{pct(p.share, 1)}</span>
                    </div>
                  </td>
                  <td className="amount secondary">{p.cost_basis !== null && p.cost_basis !== undefined && p.asset_class !== 'cash' ? money(p.cost_basis) : '—'}</td>
                  <td className="amount"><Gain value={p.gain} pctValue={p.gain_pct} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="grid grid-2">
        <div className="card">
          <div className="card-head"><h2>Dividends & interest</h2><span className="sub">By month, last 12 months</span></div>
          <ResponsiveContainer width="100%" height={220}>
            <BarChart data={data.income} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke={t.grid} />
              <XAxis dataKey="month" tickFormatter={(m) => monthLabel(m)} tickLine={false} axisLine={{ stroke: t.axis }} tick={{ fill: t.muted }} />
              <YAxis tickFormatter={axisMoney} tickLine={false} axisLine={false} tick={{ fill: t.muted }} width={48} />
              <Tooltip cursor={{ fill: t.grid, opacity: 0.5 }} content={<ChartTip labelFormat={(m) => monthLabel(m, true)} />} />
              <Bar dataKey="amount" name="Dividends & interest" fill={t.accent} radius={[4, 4, 0, 0]} maxBarSize={20} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <div className="card">
          <div className="card-head"><h2>Recent activity</h2><span className="sub">Money-market sweeps are hidden</span></div>
          {data.activity.length === 0 ? <div className="small muted">Import Fidelity's activity history to see buys, dividends and contributions.</div> : (
            <div style={{ maxHeight: 260, overflow: 'auto' }}>
              {data.activity.map((x) => (
                <div key={x.id} className="list-row small">
                  <span className="secondary nowrap" style={{ width: 52 }}>{dateLabel(x.date)}</span>
                  <span className={`badge ${x.type === 'dividend' || x.type === 'interest' ? 'green' : x.type === 'contribution' ? 'blue' : ''}`} style={{ width: 88, textAlign: 'center' }}>{TYPE_LABEL[x.type] || x.type}</span>
                  <div style={{ flex: 1, minWidth: 0 }} className="truncate" title={x.description}>
                    {x.symbol ? <b style={{ fontWeight: 600 }}>{x.symbol} </b> : null}<span className="secondary">{x.account_name}</span>
                  </div>
                  <span className={`num ${x.amount > 0 ? 'inflow' : ''}`}>{x.amount > 0 ? '+' : ''}{money(x.amount)}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {editing && <ContributionModal acct={editing} year={data.year} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); dataChanged(); }} />}
    </div>
  );
}
