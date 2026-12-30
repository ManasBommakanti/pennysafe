import { useCallback, useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useTransactionEdit } from '../actions';
import { api } from '../api';
import { useAppData } from '../appdata';
import Icon from '../components/icons';
import { TagChip, TagPicker, TagSelect } from '../components/Tags';
import { CategorySelect, Empty, ErrorBox, Modal, PageHead } from '../components/ui';
import { dateLabel, money } from '../format';
import { useDebounced } from '../hooks';
import { rangeFor, usePeriod } from '../period';
import { useTheme } from '../theme';

const PAGE = 200;

function useFilters() {
  const [params, setParams] = useSearchParams();
  const period = usePeriod();
  const f = Object.fromEntries(params.entries());
  const allTime = f.all === '1';
  const filters = {
    q: f.q || '',
    category_id: f.category_id || '',
    account_id: f.account_id || '',
    payee: f.payee || '',
    tag_id: f.tag_id || '',
    direction: f.direction || '',
    sort: f.sort || 'date_desc',
    start: allTime ? '' : f.start || period.start,
    end: allTime ? '' : f.end || period.end,
    all: allTime,
  };
  const set = (patch) => {
    const next = new URLSearchParams(params);
    Object.entries(patch).forEach(([k, v]) => (v === '' || v === null || v === undefined || v === false ? next.delete(k) : next.set(k, v === true ? '1' : v)));
    setParams(next, { replace: true });
  };
  return [filters, set];
}

function SplitModal({ txn, onClose, onSaved }) {
  const { pushToast } = useAppData();
  const sign = txn.amount < 0 ? -1 : 1;
  const [parts, setParts] = useState(
    txn.splits?.length
      ? txn.splits.map((s) => ({ amount: Math.abs(s.amount).toFixed(2), category_id: s.category_id, notes: s.notes }))
      : [{ amount: Math.abs(txn.amount).toFixed(2), category_id: txn.category_id, notes: '' }, { amount: '0.00', category_id: null, notes: '' }],
  );
  const total = parts.reduce((s, p) => s + (parseFloat(p.amount) || 0), 0);
  const remaining = Math.round((Math.abs(txn.amount) - total) * 100) / 100;
  const update = (i, patch) => setParts((ps) => ps.map((p, j) => (j === i ? { ...p, ...patch } : p)));
  const save = async () => {
    try {
      await api.post(`/api/transactions/${txn.id}/split`, {
        splits: parts.map((p) => ({ amount: sign * (parseFloat(p.amount) || 0), category_id: p.category_id, notes: p.notes })),
      });
      onSaved();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };
  const unsplit = async (auto = false) => {
    try {
      await api.del(`/api/transactions/${txn.id}/split${auto ? '?auto=1' : ''}`);
      onSaved();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };
  const byRule = txn.is_split_parent && !txn.split_locked;
  return (
    <Modal title={`Split ${txn.payee} · ${money(Math.abs(txn.amount))}`} onClose={onClose}
      footer={<>
        {txn.is_split_parent ? <button className="danger" onClick={() => unsplit()}>Remove split</button> : null}
        {txn.split_locked ? <button onClick={() => unsplit(true)} title="Remove your split and let rules split it, if any rule does">Let rules decide</button> : null}
        <div className="spacer" />
        <button onClick={onClose}>Cancel</button>
        <button className="primary" disabled={Math.abs(remaining) > 0.009 || parts.length < 2} onClick={save}>Save split</button>
      </>}>
      <p className="secondary">Divide one purchase across categories, for example a Target run that was half groceries and half home goods.</p>
      {byRule ? <div className="banner info small">A rule split this. If you save changes or remove the split, it's yours: rules won't change it again.</div> : null}
      {parts.map((p, i) => (
        <div key={i} className="row wrap">
          <input style={{ width: 110 }} inputMode="decimal" value={p.amount} onChange={(e) => update(i, { amount: e.target.value })} aria-label="Amount" />
          <CategorySelect value={p.category_id} onChange={(v) => update(i, { category_id: v })} />
          <input style={{ flex: 1 }} placeholder="Note (optional)" value={p.notes} onChange={(e) => update(i, { notes: e.target.value })} />
          <button className="ghost icon" disabled={parts.length <= 2} onClick={() => setParts((ps) => ps.filter((_, j) => j !== i))} aria-label="Remove part"><Icon name="x" /></button>
        </div>
      ))}
      <div className="row">
        <button className="sm" onClick={() => setParts((ps) => [...ps, { amount: Math.max(remaining, 0).toFixed(2), category_id: null, notes: '' }])}><Icon name="plus" />Add part</button>
        <div className="spacer" />
        <span className={Math.abs(remaining) > 0.009 ? 'bad' : 'good'}>
          {Math.abs(remaining) > 0.009 ? `${money(Math.abs(remaining))} ${remaining > 0 ? 'left to assign' : 'over'}` : 'Fully assigned'}
        </span>
      </div>
    </Modal>
  );
}

function DetailModal({ txn, onClose, onChanged, onSplit }) {
  const edit = useTransactionEdit();
  const { pushToast } = useAppData();
  const [payee, setPayee] = useState(txn.payee);
  const [notes, setNotes] = useState(txn.notes || '');
  const startTags = (txn.tags || []).map((g) => g.id);
  const [tagIds, setTagIds] = useState(startTags);
  const tagsChanged = [...tagIds].sort().join() !== [...startTags].sort().join();
  const save = async () => {
    const patch = {};
    if (payee.trim() && payee.trim() !== txn.payee) patch.payee = payee.trim();
    if (notes !== (txn.notes || '')) patch.notes = notes;
    if (tagsChanged) patch.tag_ids = tagIds;
    if (Object.keys(patch).length) await edit(txn, patch);
    onChanged();
    onClose();
  };
  const del = async () => {
    if (!window.confirm('Delete this transaction? Re-importing the same file will bring it back.')) return;
    await api.del(`/api/transactions/${txn.id}`);
    pushToast({ text: 'Transaction deleted.' });
    onChanged();
    onClose();
  };
  return (
    <Modal title="Transaction" onClose={onClose}
      footer={<>
        <button className="danger" onClick={del}><Icon name="trash" />Delete</button>
        <div className="spacer" />
        <button onClick={onClose}>Cancel</button>
        <button className="primary" onClick={save}>Save</button>
      </>}>
      <div className="grid grid-2">
        <label className="field">Payee<input value={payee} onChange={(e) => setPayee(e.target.value)} /></label>
        <label className="field">Amount<input value={money(txn.amount)} disabled /></label>
      </div>
      <label className="field">Notes<textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} /></label>
      <div className="field">
        <span>Tags</span>
        <TagPicker value={tagIds} onChange={setTagIds} />
        <span className="small muted">
          {txn.tags_locked
            ? <>You set these tags; rules won't change them. <button className="link" onClick={async () => { await edit(txn, { tag_ids: 'auto' }); onChanged(); onClose(); }}>Let rules decide</button></>
            : 'Tags here come from rules until you change them.'}
        </span>
      </div>
      <div className="card" style={{ background: 'var(--surface-2)', boxShadow: 'none' }}>
        <div className="stack-sm small">
          <div><span className="muted">Bank description: </span><code>{txn.imported_payee || '—'}</code></div>
          <div><span className="muted">Bank's category: </span>{txn.bank_category || '—'}</div>
          <div><span className="muted">Account: </span>{txn.account_name} · <span className="muted">Date: </span>{dateLabel(txn.date, { year: true })} · <span className="muted">Source: </span>{txn.source}{txn.pending ? ' (pending)' : ''}</div>
          <div><span className="muted">Category set by: </span>{txn.category_locked ? 'you (rules will not change it)' : 'rules / bank'}</div>
        </div>
      </div>
      <div className="row wrap">
        <button className="sm" onClick={() => { onClose(); onSplit(txn); }}><Icon name="split" />{txn.is_split_parent ? 'Edit split' : 'Split'}</button>
        <button className="sm" onClick={async () => { await edit(txn, { excluded: !txn.excluded }); onChanged(); onClose(); }}>
          <Icon name="eyeOff" />{txn.excluded ? 'Include in reports' : 'Exclude from reports'}
        </button>
      </div>
    </Modal>
  );
}

function AddModal({ onClose, onSaved }) {
  const { accounts, pushToast } = useAppData();
  const [f, setF] = useState({ account_id: accounts[0]?.id || '', date: new Date().toISOString().slice(0, 10), payee: '', amount: '', dir: 'out', category_id: null, notes: '', tag_ids: [] });
  const save = async () => {
    try {
      const amt = Math.abs(parseFloat(f.amount));
      if (!amt) throw new Error('Enter an amount');
      await api.post('/api/transactions', { ...f, amount: f.dir === 'out' ? -amt : amt });
      onSaved();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };
  return (
    <Modal title="Add a transaction" onClose={onClose}
      footer={<><button onClick={onClose}>Cancel</button><button className="primary" onClick={save} disabled={!f.account_id}>Add</button></>}>
      {accounts.length === 0 && <div className="banner">Create an account first on the Accounts page.</div>}
      <div className="grid grid-2">
        <label className="field">Account
          <select value={f.account_id} onChange={(e) => setF({ ...f, account_id: e.target.value })}>
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
        </label>
        <label className="field">Date<input type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} /></label>
        <label className="field">Payee<input value={f.payee} onChange={(e) => setF({ ...f, payee: e.target.value })} placeholder="e.g. Interest Paid" /></label>
        <label className="field">Amount
          <div className="row">
            <div className="seg">
              <button className={f.dir === 'out' ? 'on' : ''} onClick={() => setF({ ...f, dir: 'out' })}>Money out</button>
              <button className={f.dir === 'in' ? 'on' : ''} onClick={() => setF({ ...f, dir: 'in' })}>Money in</button>
            </div>
            <input style={{ flex: 1 }} inputMode="decimal" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} placeholder="0.00" />
          </div>
        </label>
        <label className="field">Category<CategorySelect value={f.category_id} onChange={(v) => setF({ ...f, category_id: v })} placeholder="Let rules decide" /></label>
        <label className="field">Notes<input value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} /></label>
      </div>
      <div className="field"><span>Tags</span><TagPicker value={f.tag_ids} onChange={(v) => setF({ ...f, tag_ids: v })} /></div>
    </Modal>
  );
}

export default function Transactions() {
  const [filters, setFilters] = useFilters();
  const { accounts, version, dataChanged, pushToast } = useAppData();
  const t = useTheme();
  const [search, setSearch] = useState(filters.q);
  const q = useDebounced(search, 300);
  const [data, setData] = useState({ items: [], total: 0, outflow: 0, inflow: 0 });
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const [limit, setLimit] = useState(PAGE);
  const [selected, setSelected] = useState(new Set());
  const [detail, setDetail] = useState(null);
  const [splitting, setSplitting] = useState(null);
  const [adding, setAdding] = useState(false);

  useEffect(() => { if (q !== filters.q) setFilters({ q }); }, [q]); // eslint-disable-line react-hooks/exhaustive-deps

  const params = useMemo(() => ({
    q: filters.q, category_id: filters.category_id, account_id: filters.account_id, payee: filters.payee, tag_id: filters.tag_id,
    direction: filters.direction, sort: filters.sort, start: filters.start, end: filters.end, limit,
  }), [filters.q, filters.category_id, filters.account_id, filters.payee, filters.tag_id, filters.direction, filters.sort, filters.start, filters.end, limit]);

  const load = useCallback(() => {
    setLoading(true);
    return api.get('/api/transactions', params)
      .then((d) => { setData(d); setError(null); })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [params]);

  useEffect(() => { load(); }, [load, version]);
  useEffect(() => { setSelected(new Set()); setLimit(PAGE); }, [filters.q, filters.category_id, filters.account_id, filters.payee, filters.tag_id, filters.direction, filters.start, filters.end]);

  const replaceRow = useCallback((row) => {
    setData((d) => ({ ...d, items: d.items.map((x) => (x.id === row.id ? { ...x, ...row } : x)) }));
  }, []);
  const edit = useTransactionEdit(replaceRow);

  const toggle = (id) => setSelected((s) => { const n = new Set(s); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const allSelected = data.items.length > 0 && data.items.every((x) => selected.has(x.id));

  const bulk = async (body, msg) => {
    try {
      await api.post('/api/transactions/bulk', { ids: [...selected], ...body });
      pushToast({ text: msg });
      setSelected(new Set());
      dataChanged();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };

  const sortBy = (key) => {
    const map = { date: ['date_desc', 'date_asc'], amount: ['amount_asc', 'amount_desc'], payee: ['payee', 'payee'] };
    const [a, b] = map[key];
    setFilters({ sort: filters.sort === a ? b : a });
  };
  const sortMark = (key) => ({ date: { date_desc: '↓', date_asc: '↑' }, amount: { amount_asc: '↓', amount_desc: '↑' }, payee: { payee: '↓' } }[key][filters.sort] || '');

  const rangeLabel = filters.all ? 'All time' : `${dateLabel(filters.start, { year: true })} – ${dateLabel(filters.end, { year: true })}`;
  const activeChips = [
    filters.payee && { label: `Payee: ${filters.payee}`, clear: { payee: '' } },
  ].filter(Boolean);

  return (
    <div className="stack">
      <PageHead title="Transactions" sub={`${data.total.toLocaleString()} transactions · ${rangeLabel}`}>
        <button onClick={() => setAdding(true)}><Icon name="plus" />Add</button>
      </PageHead>

      <div className="card" style={{ padding: 14 }}>
        <div className="row wrap">
          <input style={{ flex: '1 1 220px' }} placeholder="Search payee, description, notes or amount" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search" />
          <select value={filters.all ? 'all' : 'range'} onChange={(e) => setFilters({ all: e.target.value === 'all', start: '', end: '' })} aria-label="Date range">
            <option value="range">Date range</option>
            <option value="all">All time</option>
          </select>
          {!filters.all && (
            <>
              <input type="date" value={filters.start} onChange={(e) => setFilters({ start: e.target.value })} aria-label="From" />
              <input type="date" value={filters.end} onChange={(e) => setFilters({ end: e.target.value })} aria-label="To" />
              <select value="" onChange={(e) => { const r = rangeFor(e.target.value); setFilters({ start: r.start, end: r.end }); }} aria-label="Quick range">
                <option value="">Quick range…</option>
                <option value="this_month">This month</option>
                <option value="last_month">Last month</option>
                <option value="last_3">Last 3 months</option>
                <option value="ytd">Year to date</option>
                <option value="last_12">Last 12 months</option>
              </select>
            </>
          )}
          <select value={filters.account_id} onChange={(e) => setFilters({ account_id: e.target.value })} aria-label="Account">
            <option value="">All accounts</option>
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
          <select value={filters.category_id} onChange={(e) => setFilters({ category_id: e.target.value })} aria-label="Category">
            <option value="">All categories</option>
            <option value="none">Uncategorized</option>
            <CategoryOptions />
          </select>
          <TagSelect value={filters.tag_id} onChange={(v) => setFilters({ tag_id: v })} placeholder="All tags" includeArchived
            extra={<option value="none">Untagged</option>} aria-label="Tag" />
          <div className="seg">
            {[['', 'All'], ['out', 'Money out'], ['in', 'Money in']].map(([k, l]) => (
              <button key={k} className={filters.direction === k ? 'on' : ''} onClick={() => setFilters({ direction: k })}>{l}</button>
            ))}
          </div>
        </div>
        {(activeChips.length > 0) && (
          <div className="row wrap" style={{ marginTop: 10 }}>
            {activeChips.map((c) => (
              <button key={c.label} className="chip on" onClick={() => setFilters(c.clear)}>{c.label}<Icon name="x" width={12} height={12} /></button>
            ))}
          </div>
        )}
      </div>

      {selected.size > 0 && (
        <div className="banner info" style={{ position: 'sticky', top: 8, zIndex: 5 }}>
          <b>{selected.size} selected</b>
          <CategorySelect value={null} placeholder="Set category…" allowAuto onChange={(v) => v !== null && bulk({ category_id: v }, v === 'auto' ? 'Rules re-applied.' : 'Category updated.')} />
          <TagSelect className="sm" value="" placeholder="Add tag…" allowNew aria-label="Add a tag to the selected transactions"
            onChange={(v) => v && bulk({ add_tag_ids: [v] }, 'Tag added.')} />
          <TagSelect className="sm" value="" placeholder="Remove tag…" includeArchived aria-label="Remove a tag from the selected transactions"
            onChange={(v) => v && bulk({ remove_tag_ids: [v] }, 'Tag removed.')} />
          <button className="sm" onClick={() => bulk({ excluded: true }, 'Excluded from reports.')}>Exclude</button>
          <button className="sm" onClick={() => bulk({ excluded: false }, 'Included in reports.')}>Include</button>
          <button className="sm danger" onClick={() => window.confirm(`Delete ${selected.size} transactions?`) && bulk({ delete: true }, 'Deleted.')}>Delete</button>
          <div className="spacer" />
          <button className="sm ghost" onClick={() => setSelected(new Set())}>Clear</button>
        </div>
      )}

      <ErrorBox error={error} />

      <div className="card" style={{ paddingTop: 6, opacity: loading ? 0.6 : 1 }}>
        <div className="row small secondary" style={{ padding: '8px 0' }}>
          <span>Out <b className="num">{money(-data.outflow)}</b></span>
          <span>·</span>
          <span>In <b className="num inflow">{money(data.inflow)}</b></span>
          <div className="spacer" />
          <span className="muted">Change a category to teach the app; it offers to remember it as a rule.</span>
        </div>
        {data.items.length === 0 && !loading ? (
          <Empty title="No transactions match">Try a wider date range or clear the filters.</Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th style={{ width: 30 }}><input type="checkbox" checked={allSelected} onChange={() => setSelected(allSelected ? new Set() : new Set(data.items.map((x) => x.id)))} aria-label="Select all" /></th>
                  <th className="sortable" onClick={() => sortBy('date')}>Date {sortMark('date')}</th>
                  <th className="sortable" onClick={() => sortBy('payee')}>Payee {sortMark('payee')}</th>
                  <th>Category</th>
                  <th>Account</th>
                  <th className="amount sortable" onClick={() => sortBy('amount')}>Amount {sortMark('amount')}</th>
                  <th style={{ width: 70 }} />
                </tr>
              </thead>
              <tbody>
                {data.items.map((x) => (
                  <TxnRows key={x.id} x={x} t={t} selected={selected.has(x.id)} onToggle={() => toggle(x.id)}
                    onCategory={(v) => edit(x, { category_id: v })} onOpen={() => setDetail(x)} onSplit={() => setSplitting(x)}
                    onExclude={() => edit(x, { excluded: !x.excluded })} onTag={(id) => setFilters({ tag_id: id })} />
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data.items.length < data.total && (
          <div className="row" style={{ justifyContent: 'center', paddingTop: 12 }}>
            <button onClick={() => setLimit((l) => l + PAGE)}>Show more ({(data.total - data.items.length).toLocaleString()} left)</button>
          </div>
        )}
      </div>

      {detail && <DetailModal txn={detail} onClose={() => setDetail(null)} onChanged={load} onSplit={setSplitting} />}
      {splitting && <SplitModal txn={splitting} onClose={() => setSplitting(null)} onSaved={() => { setSplitting(null); dataChanged(); }} />}
      {adding && <AddModal onClose={() => setAdding(false)} onSaved={() => { setAdding(false); dataChanged(); }} />}
    </div>
  );
}

function CategoryOptions() {
  const { categories } = useAppData();
  const groups = {};
  categories.forEach((c) => (groups[c.group_name] = groups[c.group_name] || []).push(c));
  return Object.entries(groups).map(([g, cs]) => (
    <optgroup key={g} label={g}>{cs.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</optgroup>
  ));
}

function TxnRows({ x, t, selected, onToggle, onCategory, onOpen, onSplit, onExclude, onTag }) {
  const showRaw = x.imported_payee && x.imported_payee.toLowerCase() !== (x.payee || '').toLowerCase();
  return (
    <>
      <tr className={`${selected ? 'selected' : ''} ${x.excluded ? 'dim' : ''}`}>
        <td><input type="checkbox" checked={selected} onChange={onToggle} aria-label={`Select ${x.payee}`} /></td>
        <td className="nowrap secondary">{dateLabel(x.date)}</td>
        <td style={{ maxWidth: 320 }}>
          <div className="clickable truncate" style={{ fontWeight: 500 }} onClick={onOpen} title="Edit payee, notes, split">
            {x.payee || x.imported_payee}
            {x.pending ? <span className="badge amber" style={{ marginLeft: 6 }}>Pending</span> : null}
            {x.excluded ? <span className="badge" style={{ marginLeft: 6 }}>Excluded</span> : null}
          </div>
          {(showRaw || x.notes) && <div className="small muted truncate" title={x.imported_payee}>{x.notes ? `📝 ${x.notes}` : x.imported_payee}</div>}
          {x.tags?.length > 0 && (
            <div className="tag-list">
              {x.tags.map((g) => <TagChip key={g.id} tag={g} onClick={() => onTag(g.id)} title={`Show everything tagged ${g.name}`} />)}
            </div>
          )}
        </td>
        <td>
          {x.is_split_parent ? (
            <button className="chip" onClick={onSplit} title={x.split_locked ? 'You split this' : 'Split by a rule'}>
              <Icon name="split" width={12} height={12} />Split · {x.splits?.length || 0} parts{x.split_locked ? '' : ' · rule'}
            </button>
          ) : (
            <div className="cat-cell">
              <i className="dot" style={{ background: x.category_id ? t.series(x.category_color) : 'transparent' }} />
              <CategorySelect className={`cat-select ${x.category_id ? '' : 'unset'}`} value={x.category_id} onChange={onCategory}
                allowAuto={!!x.category_locked} aria-label="Category" />
              {x.category_locked ? <span title="You set this category; rules won't change it" className="muted small">•</span> : null}
            </div>
          )}
        </td>
        <td className="secondary small truncate" style={{ maxWidth: 160 }}>{x.account_name}</td>
        <td className={`amount ${x.amount > 0 ? 'inflow' : ''}`} style={{ fontWeight: 500 }}>{x.amount > 0 ? '+' : ''}{money(x.amount)}</td>
        <td className="right nowrap">
          <button className="ghost icon" title="Split" onClick={onSplit} aria-label="Split"><Icon name="split" /></button>
          <button className="ghost icon" title={x.excluded ? 'Include in reports' : 'Exclude from reports'} onClick={onExclude} aria-label="Toggle exclude"><Icon name="eyeOff" /></button>
        </td>
      </tr>
      {x.splits?.map((s) => (
        <tr key={s.id} className="child">
          <td />
          <td />
          <td className="secondary small" style={{ paddingLeft: 22 }}>
            ↳ {s.notes || 'Part'}
            {s.tags?.length > 0 && <span className="tag-list" style={{ marginLeft: 6 }}>{s.tags.map((g) => <TagChip key={g.id} tag={g} />)}</span>}
          </td>
          <td><span className="row small"><i className="dot" style={{ background: t.series(s.category_color) }} />{s.category_name || 'Uncategorized'}</span></td>
          <td />
          <td className="amount small">{money(s.amount)}</td>
          <td />
        </tr>
      ))}
    </>
  );
}
