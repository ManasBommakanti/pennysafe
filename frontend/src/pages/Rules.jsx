import { useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { api } from '../api';
import { useAppData } from '../appdata';
import Icon from '../components/icons';
import { TagChip, TagSelect } from '../components/Tags';
import { CategorySelect, Empty, ErrorBox, Loading, Modal, PageHead } from '../components/ui';
import { dateLabel, money } from '../format';
import { useApi, useDebounced } from '../hooks';
import { useTheme } from '../theme';

const FIELDS = [
  { key: 'imported_payee', label: 'Bank description', type: 'string' },
  { key: 'payee', label: 'Payee', type: 'string' },
  { key: 'bank_category', label: "Bank's category", type: 'string' },
  { key: 'notes', label: 'Notes', type: 'string' },
  { key: 'outflow', label: 'Amount (money out)', type: 'number' },
  { key: 'inflow', label: 'Amount (money in)', type: 'number' },
  { key: 'amount', label: 'Amount (signed)', type: 'number' },
  { key: 'account', label: 'Account', type: 'account' },
  { key: 'date', label: 'Date', type: 'date' },
];
const OPS = {
  string: [['contains', 'contains'], ['is', 'is exactly'], ['starts_with', 'starts with'], ['ends_with', 'ends with'],
    ['matches', 'matches regex'], ['one_of', 'is one of'], ['not_contains', 'does not contain'], ['is_not', 'is not']],
  number: [['between', 'is between'], ['gt', 'is more than'], ['lt', 'is less than'], ['eq', 'equals'], ['gte', 'is at least'], ['lte', 'is at most']],
  account: [['is', 'is'], ['is_not', 'is not']],
  date: [['between', 'is between'], ['gte', 'is on or after'], ['lte', 'is on or before'], ['eq', 'is on']],
};
const FIELD = Object.fromEntries(FIELDS.map((f) => [f.key, f]));
const OP_LABEL = Object.fromEntries(Object.values(OPS).flat());
const ORIGIN = { builtin: ['Built-in', ''], learned: ['Learned', 'green'], user: ['Yours', 'blue'] };

function describeValue(c, accounts) {
  if (c.field === 'account') return accounts.find((a) => String(a.id) === String(c.value))?.name || `account ${c.value}`;
  if (FIELD[c.field]?.type === 'date') {
    const d = (v) => dateLabel(v, { year: true });
    return c.op === 'between' ? `${d(c.value?.[0])} and ${d(c.value?.[1])}` : d(c.value);
  }
  if (c.op === 'between') return `${money(c.value?.[0])} and ${money(c.value?.[1])}`;
  if (FIELD[c.field]?.type === 'number') return money(c.value);
  if (Array.isArray(c.value)) return c.value.join(', ');
  return c.value;
}

function RuleSentence({ rule, accounts, categoriesById, t }) {
  const { tagsById } = useAppData();
  return (
    <div className="rule-text">
      <span className="muted">If </span>
      {rule.conditions.map((c, i) => (
        <span key={i}>
          {i > 0 && <span className="muted"> and </span>}
          <b>{FIELD[c.field]?.label.toLowerCase() || c.field}</b> {OP_LABEL[c.op] || c.op} <code>{describeValue(c, accounts)}</code>
        </span>
      ))}
      <span className="muted"> → </span>
      {rule.actions.map((a, i) => (
        <span key={i}>
          {i > 0 && <span className="muted">, </span>}
          {a.field === 'category' ? (
            <span className="row" style={{ display: 'inline-flex', gap: 5 }}>set category <i className="dot" style={{ background: t.series(categoriesById[a.value]?.color) }} /><b>{categoriesById[a.value]?.name || 'Uncategorized'}</b></span>
          ) : a.field === 'payee' ? <>rename to <b>{a.value}</b></>
            : a.field === 'tag' ? <>add tag {tagsById[a.value] ? <TagChip tag={tagsById[a.value]} /> : <b>(deleted tag)</b>}</>
            : a.field === 'split' ? <>split into {(a.value || []).map((p, j) => (
              <span key={j}>{j > 0 && ', '}<b>{partShare(p)}</b> {categoriesById[p.category]?.name || 'Uncategorized'}</span>
            ))}</>
            : <>add note <b>{a.value}</b></>}
        </span>
      ))}
    </div>
  );
}

function blankCondition(field = 'imported_payee', value = '') {
  const type = FIELD[field].type;
  const range = type === 'number' || type === 'date';
  return { field, op: range ? 'between' : type === 'account' ? 'is' : 'contains', value: range ? ['', ''] : value };
}

function ConditionRow({ c, onChange, onRemove, accounts }) {
  const type = FIELD[c.field]?.type || 'string';
  return (
    <div className="cond-row">
      <select value={c.field} onChange={(e) => onChange(blankCondition(e.target.value))} aria-label="Field">
        {FIELDS.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}
      </select>
      <select value={c.op} onChange={(e) => onChange({ ...c, op: e.target.value, value: e.target.value === 'between' ? ['', ''] : Array.isArray(c.value) ? '' : c.value })} aria-label="Operator">
        {OPS[type].map(([k, l]) => <option key={k} value={k}>{l}</option>)}
      </select>
      {type === 'date' ? (
        c.op === 'between' ? (
          <div className="row">
            <input type="date" value={c.value?.[0] ?? ''} onChange={(e) => onChange({ ...c, value: [e.target.value, c.value?.[1] ?? ''] })} style={{ width: '50%' }} aria-label="From" />
            <input type="date" value={c.value?.[1] ?? ''} onChange={(e) => onChange({ ...c, value: [c.value?.[0] ?? '', e.target.value] })} style={{ width: '50%' }} aria-label="To" />
          </div>
        ) : (
          <input type="date" value={Array.isArray(c.value) ? '' : c.value ?? ''} onChange={(e) => onChange({ ...c, value: e.target.value })} aria-label="Date" />
        )
      ) : type === 'account' ? (
        <select value={c.value ?? ''} onChange={(e) => onChange({ ...c, value: Number(e.target.value) })} aria-label="Account">
          <option value="">Choose…</option>
          {accounts.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
        </select>
      ) : c.op === 'between' ? (
        <div className="row">
          <input inputMode="decimal" placeholder="min" value={c.value?.[0] ?? ''} onChange={(e) => onChange({ ...c, value: [e.target.value, c.value?.[1] ?? ''] })} style={{ width: '50%' }} />
          <input inputMode="decimal" placeholder="max" value={c.value?.[1] ?? ''} onChange={(e) => onChange({ ...c, value: [c.value?.[0] ?? '', e.target.value] })} style={{ width: '50%' }} />
        </div>
      ) : c.op === 'one_of' ? (
        <input placeholder="comma, separated, values" value={Array.isArray(c.value) ? c.value.join(', ') : c.value}
          onChange={(e) => onChange({ ...c, value: e.target.value.split(',').map((s) => s.trim()).filter(Boolean) })} />
      ) : (
        <input placeholder={type === 'number' ? '0.00' : c.op === 'matches' ? 'e.g. UBER\\s*EATS|DOORDASH' : 'text (not case sensitive)'}
          inputMode={type === 'number' ? 'decimal' : undefined} value={c.value ?? ''} onChange={(e) => onChange({ ...c, value: e.target.value })} />
      )}
      <button className="ghost icon" onClick={onRemove} aria-label="Remove condition"><Icon name="x" /></button>
    </div>
  );
}

// A rule's split: every part but the last takes a percent or a fixed amount; the last part gets the rest,
// so the parts always add up to the transaction.
const BLANK_SPLIT = [{ category: null, percent: '' }, { category: null }];
const partMode = (p) => ('percent' in p ? 'percent' : 'amount' in p ? 'amount' : 'rest');
function partShare(p) {
  const mode = partMode(p);
  return mode === 'percent' ? `${p.percent}%` : mode === 'amount' ? money(p.amount) : 'the rest to';
}

function SplitActionEditor({ parts, onChange }) {
  const fixed = parts.slice(0, -1);
  const rest = parts[parts.length - 1] || { category: null };
  const set = (i, part) => onChange(parts.map((p, j) => (j === i ? part : p)));
  const setMode = (i, mode) => {
    const { percent, amount, ...base } = parts[i]; // eslint-disable-line no-unused-vars
    set(i, { ...base, [mode]: '' });
  };
  const pct = fixed.reduce((sum, p) => sum + (partMode(p) === 'percent' ? parseFloat(p.percent) || 0 : 0), 0);
  return (
    <div className="stack-sm">
      {fixed.map((p, i) => (
        <div key={i} className="split-part">
          <select value={partMode(p)} onChange={(e) => setMode(i, e.target.value)} aria-label="Share type">
            <option value="percent">Percent</option>
            <option value="amount">Fixed amount</option>
          </select>
          <input inputMode="decimal" placeholder={partMode(p) === 'percent' ? '%' : '0.00'} value={p[partMode(p)] ?? ''}
            onChange={(e) => set(i, { ...p, [partMode(p)]: e.target.value })} aria-label={partMode(p) === 'percent' ? 'Percent' : 'Amount'} />
          <CategorySelect value={p.category} onChange={(v) => set(i, { ...p, category: v })} placeholder="Uncategorized" />
          <input placeholder="Note (optional)" value={p.notes || ''} onChange={(e) => set(i, { ...p, notes: e.target.value })} aria-label="Note" />
          <button className="ghost icon" disabled={fixed.length <= 1} onClick={() => onChange(parts.filter((_, j) => j !== i))} aria-label="Remove part"><Icon name="x" /></button>
        </div>
      ))}
      <div className="split-part">
        <span className="small secondary" style={{ gridColumn: 'span 2' }}>The rest{pct > 0 && pct < 100 ? ` (${Math.round((100 - pct) * 100) / 100}% if no fixed amounts)` : ''}</span>
        <CategorySelect value={rest.category} onChange={(v) => set(parts.length - 1, { ...rest, category: v })} placeholder="Uncategorized" />
        <input placeholder="Note (optional)" value={rest.notes || ''} onChange={(e) => set(parts.length - 1, { ...rest, notes: e.target.value })} aria-label="Note for the rest" />
        <span />
      </div>
      <div className="row small">
        <button className="sm" onClick={() => onChange([...fixed, { category: null, percent: '' }, rest])} disabled={parts.length >= 20}><Icon name="plus" />Add part</button>
        <span className="muted">If fixed amounts would leave nothing for the rest, the rule skips that transaction.</span>
      </div>
    </div>
  );
}

// Numbers typed as text become numbers; empty notes are dropped.
function cleanSplit(parts) {
  return parts.map((p) => {
    const out = { category: p.category ?? null };
    if (p.notes && p.notes.trim()) out.notes = p.notes.trim();
    if (partMode(p) === 'percent') out.percent = parseFloat(p.percent);
    if (partMode(p) === 'amount') out.amount = parseFloat(p.amount);
    return out;
  });
}

function ActionRow({ a, onChange, onRemove }) {
  return (
    <div className="cond-row" style={{ gridTemplateColumns: '160px minmax(0,1fr) auto' }}>
      <select value={a.field} onChange={(e) => onChange({ field: e.target.value, value: e.target.value === 'split' ? BLANK_SPLIT : '' })} aria-label="Action">
        <option value="category">Set category</option>
        <option value="payee">Rename payee to</option>
        <option value="notes">Add note</option>
        <option value="tag">Add tag</option>
        <option value="split">Split into parts</option>
      </select>
      {a.field === 'category' ? (
        <CategorySelect value={a.value || null} onChange={(v) => onChange({ ...a, value: v })} placeholder="Choose a category…" />
      ) : a.field === 'tag' ? (
        <TagSelect value={a.value} onChange={(v) => onChange({ ...a, value: v })} allowNew aria-label="Tag" />
      ) : a.field === 'split' ? (
        <SplitActionEditor parts={a.value || BLANK_SPLIT} onChange={(v) => onChange({ ...a, value: v })} />
      ) : (
        <input value={a.value} onChange={(e) => onChange({ ...a, value: e.target.value })} placeholder={a.field === 'payee' ? 'Clean name' : 'Note text'} />
      )}
      <button className="ghost icon" onClick={onRemove} aria-label="Remove action"><Icon name="x" /></button>
    </div>
  );
}

function clean(conds) {
  return conds.map((c) => {
    if (FIELD[c.field]?.type === 'number') {
      if (c.op === 'between') return { ...c, value: c.value.map((v) => parseFloat(v)) };
      return { ...c, value: parseFloat(c.value) };
    }
    return c;
  }).filter((c) => {
    if (c.op === 'between') return c.value.every((v) => v !== '' && !Number.isNaN(v));
    if (typeof c.value === 'number') return !Number.isNaN(c.value);
    return Array.isArray(c.value) ? c.value.length : c.value !== '' && c.value !== null && c.value !== undefined;
  });
}

export function RuleEditor({ rule, onClose, onSaved }) {
  const { accounts, pushToast } = useAppData();
  const t = useTheme();
  const [stage, setStage] = useState(rule?.stage || 'default');
  const [conds, setConds] = useState(rule?.conditions?.length ? rule.conditions : [blankCondition()]);
  const [acts, setActs] = useState(rule?.actions?.length ? rule.actions : [{ field: 'category', value: '' }]);
  const [preview, setPreview] = useState(null);
  const [previewErr, setPreviewErr] = useState(null);
  const cleaned = useMemo(() => clean(conds), [conds]);
  const debounced = useDebounced(JSON.stringify(cleaned), 350);

  useEffect(() => {
    const c = JSON.parse(debounced);
    if (!c.length) { setPreview(null); return; }
    api.post('/api/rules/preview', { conditions: c }).then((d) => { setPreview(d); setPreviewErr(null); }).catch((e) => setPreviewErr(e.message));
  }, [debounced]);

  const save = async () => {
    const actions = acts.filter((a) => a.value !== '' && a.value !== null)
      .map((a) => (a.field === 'split' ? { ...a, value: cleanSplit(a.value) } : a));
    if (!cleaned.length) return pushToast({ kind: 'error', text: 'Add at least one complete condition.' });
    if (!actions.length) return pushToast({ kind: 'error', text: 'Add at least one action.' });
    const blankShare = actions.some((a) => a.field === 'split' && a.value.slice(0, -1).some((p) => Number.isNaN(p.percent ?? p.amount)));
    if (blankShare) return pushToast({ kind: 'error', text: 'Fill in a percent or amount for each split part (the last one gets the rest).' });
    try {
      const body = { stage, conditions: cleaned, actions, enabled: rule?.enabled ?? true };
      const r = rule?.id ? await api.put(`/api/rules/${rule.id}`, body) : await api.post('/api/rules', body);
      pushToast({ text: `Rule saved. ${r.changed} transaction${r.changed === 1 ? '' : 's'} updated.` });
      onSaved();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };

  return (
    <Modal title={rule?.id ? 'Edit rule' : 'New rule'} onClose={onClose} wide
      footer={<><button onClick={onClose}>Cancel</button><button className="primary" onClick={save}>Save and apply</button></>}>
      <div className="stack-sm">
        <h3>When all of these match</h3>
        {conds.map((c, i) => (
          <ConditionRow key={i} c={c} accounts={accounts}
            onChange={(n) => setConds((cs) => cs.map((x, j) => (j === i ? n : x)))}
            onRemove={() => setConds((cs) => (cs.length > 1 ? cs.filter((_, j) => j !== i) : [blankCondition()]))} />
        ))}
        <div><button className="sm" onClick={() => setConds((cs) => [...cs, blankCondition('outflow')])}><Icon name="plus" />Add condition</button></div>
      </div>
      <div className="stack-sm">
        <h3>Then</h3>
        {acts.map((a, i) => (
          <ActionRow key={i} a={a} onChange={(n) => setActs((as) => as.map((x, j) => (j === i ? n : x)))}
            onRemove={() => setActs((as) => (as.length > 1 ? as.filter((_, j) => j !== i) : [{ field: 'category', value: '' }]))} />
        ))}
        <div><button className="sm" onClick={() => setActs((as) => [...as, { field: 'payee', value: '' }])}><Icon name="plus" />Add action</button></div>
      </div>
      <div className="row wrap small">
        <label className="row">Run
          <select value={stage} onChange={(e) => setStage(e.target.value)}>
            <option value="pre">first (pre), good for renaming payees</option>
            <option value="default">normally</option>
            <option value="post">last (post), always wins</option>
          </select>
        </label>
        <span className="muted">Categories and tags you set by hand on a transaction are never overwritten by rules.</span>
      </div>
      <div className="card" style={{ background: 'var(--surface-2)', boxShadow: 'none' }}>
        <div className="card-head" style={{ marginBottom: 6 }}>
          <h3>Matching transactions</h3>
          {preview && <span className="sub">{preview.count} match{preview.count === 1 ? '' : 'es'}{preview.count > 200 ? ', showing 200' : ''}</span>}
        </div>
        {previewErr && <div className="error-text">{previewErr}</div>}
        {!preview && !previewErr && <div className="small muted">Fill in a condition to preview.</div>}
        {preview && preview.items.length > 0 && (
          <div style={{ maxHeight: 260, overflow: 'auto' }}>
            <table>
              <tbody>
                {preview.items.slice(0, 200).map((x) => (
                  <tr key={x.id}>
                    <td className="small secondary nowrap">{dateLabel(x.date)}</td>
                    <td className="small"><div style={{ fontWeight: 500 }}>{x.payee}</div><div className="muted truncate" style={{ maxWidth: 360 }}>{x.imported_payee}</div></td>
                    <td className="small"><span className="row"><i className="dot" style={{ background: t.series(x.category_color) }} />{x.category_name || 'Uncategorized'}{x.category_locked ? <span className="badge">set by you</span> : null}</span></td>
                    <td className="amount small">{money(x.amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Modal>
  );
}

export default function Rules() {
  const { accounts, categoriesById, tagsById, version, dataChanged, pushToast } = useAppData();
  const t = useTheme();
  const { data, error, reload } = useApi('/api/rules', null, [version]);
  const [editing, setEditing] = useState(null);
  const [q, setQ] = useState('');
  const [origin, setOrigin] = useState(null);
  const [selected, setSelected] = useState(() => new Set());
  const [deleting, setDeleting] = useState(false);
  const [params, setParams] = useSearchParams();

  useEffect(() => {
    const payee = params.get('payee');
    if (payee) {
      setEditing({ conditions: [{ field: 'payee', op: 'is', value: payee }], actions: [{ field: 'category', value: '' }] });
      setParams({}, { replace: true });
    }
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const view = origin || (data && data.some((r) => r.origin !== 'builtin') ? 'mine' : 'all');
  const rules = useMemo(() => {
    if (!data) return [];
    const needle = q.toLowerCase();
    return data.filter((r) => (view === 'all' ? true : view === 'mine' ? r.origin !== 'builtin' : r.origin === 'builtin'))
      .filter((r) => !needle || JSON.stringify(r.conditions).toLowerCase().includes(needle) ||
        r.actions.some((a) => String(a.field === 'category' ? categoriesById[a.value]?.name : a.field === 'tag' ? tagsById[a.value]?.name : a.value).toLowerCase().includes(needle)));
  }, [data, q, view, categoriesById, tagsById]);

  const toggle = async (r) => {
    const res = await api.patch(`/api/rules/${r.id}`, { enabled: !r.enabled });
    pushToast({ text: `Rule ${r.enabled ? 'disabled' : 'enabled'}. ${res.changed} transactions updated.` });
    dataChanged();
  };
  const remove = async (r) => {
    if (!window.confirm('Delete this rule? Transactions it categorized will be re-evaluated.')) return;
    const res = await api.del(`/api/rules/${r.id}`);
    pushToast({ text: `Rule deleted. ${res.changed} transactions updated.` });
    dataChanged();
  };
  // Selection only counts rules you can see: changing the filter or search drops the hidden ones from it.
  const shown = new Set(rules.map((r) => r.id));
  const picked = [...selected].filter((id) => shown.has(id));
  const allPicked = rules.length > 0 && picked.length === rules.length;
  const pick = (id) => {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id); else next.add(id);
    setSelected(next);
  };
  const pickAll = () => setSelected(allPicked ? new Set() : new Set(rules.map((r) => r.id)));
  const removePicked = async () => {
    const builtin = rules.filter((r) => picked.includes(r.id) && r.origin === 'builtin').length;
    const msg = `Delete ${picked.length} rule${picked.length === 1 ? '' : 's'}? Transactions they categorized will be re-evaluated.`
      + (builtin ? ` ${builtin} ${builtin === 1 ? 'is a built-in rule' : 'are built-in rules'}, which won't come back on their own; to stop one without losing it, untick it instead.` : '');
    if (!window.confirm(msg)) return;
    setDeleting(true);
    try {
      const res = await api.post('/api/rules/bulk-delete', { ids: picked });
      pushToast({ text: `${res.deleted} rule${res.deleted === 1 ? '' : 's'} deleted. ${res.changed} transaction${res.changed === 1 ? '' : 's'} updated.` });
      setSelected(new Set());
      dataChanged();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    } finally {
      setDeleting(false);
    }
  };
  const runAll = async () => {
    const res = await api.post('/api/rules/run');
    pushToast({ text: `Rules re-applied. ${res.changed} transactions changed.` });
    dataChanged();
  };

  const counts = data ? { mine: data.filter((r) => r.origin !== 'builtin').length, builtin: data.filter((r) => r.origin === 'builtin').length } : {};

  return (
    <div className="stack">
      <PageHead title="Rules" sub="Rules fix messy bank descriptions and categories automatically, on every import.">
        <button onClick={runAll}><Icon name="refresh" />Re-run all rules</button>
        <button className="primary" onClick={() => setEditing({})}><Icon name="plus" />New rule</button>
      </PageHead>
      <div className="banner info">
        <Icon name="info" width={16} height={16} />
        <span>
          Rules run from the top of this list to the bottom, and the last matching rule wins. Built-in rules run first, then yours,
          so yours always override them. When you change a category on the Transactions page, the app offers to remember it as a learned rule.
        </span>
      </div>
      {error && <ErrorBox error={error} />}
      <div className="card">
        <div className="row wrap" style={{ marginBottom: 6 }}>
          <div className="seg">
            <button className={view === 'mine' ? 'on' : ''} onClick={() => setOrigin('mine')}>Yours & learned ({counts.mine ?? 0})</button>
            <button className={view === 'builtin' ? 'on' : ''} onClick={() => setOrigin('builtin')}>Built-in ({counts.builtin ?? 0})</button>
            <button className={view === 'all' ? 'on' : ''} onClick={() => setOrigin('all')}>All</button>
          </div>
          <input style={{ flex: '1 1 220px', maxWidth: 320 }} placeholder="Search rules" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search rules" />
        </div>
        {data && rules.length > 0 && (
          <div className="row rule-bulk">
            <label className="row small" style={{ gap: 6 }}>
              <input type="checkbox" checked={allPicked} ref={(el) => el && (el.indeterminate = picked.length > 0 && !allPicked)} onChange={pickAll} />
              {picked.length ? `${picked.length} selected` : `Select all ${rules.length} shown`}
            </label>
            {picked.length > 0 && (
              <>
                <button className="sm danger" onClick={removePicked} disabled={deleting}><Icon name="trash" />{deleting ? 'Deleting…' : `Delete ${picked.length}`}</button>
                <button className="sm ghost" onClick={() => setSelected(new Set())}>Clear</button>
              </>
            )}
          </div>
        )}
        {!data ? <Loading /> : rules.length === 0 ? (
          <Empty title={view === 'mine' ? 'No rules of your own yet' : 'No rules match'}
            action={<button className="primary" onClick={() => setEditing({})}><Icon name="plus" />New rule</button>}>
            {view === 'mine' ? 'Recategorize a transaction and accept the "Create rule" prompt, or write one here.' : null}
          </Empty>
        ) : rules.map((r) => (
          <div key={r.id} className={`rule-row ${r.enabled ? '' : 'off'} ${selected.has(r.id) ? 'picked' : ''}`}>
            <input type="checkbox" className="rule-pick" checked={selected.has(r.id)} onChange={() => pick(r.id)} aria-label="Select rule" />
            <span className="small muted num" style={{ width: 28, paddingTop: 2 }}>{r.run_order !== null && r.run_order !== undefined ? `#${r.run_order + 1}` : '—'}</span>
            <RuleSentence rule={r} accounts={accounts} categoriesById={categoriesById} t={t} />
            <div className="row" style={{ flex: 'none' }}>
              {r.stage !== 'default' && <span className="badge amber">{r.stage === 'pre' ? 'Runs first' : 'Runs last'}</span>}
              <span className={`badge ${ORIGIN[r.origin][1]}`}>{ORIGIN[r.origin][0]}</span>
              <input type="checkbox" checked={!!r.enabled} onChange={() => toggle(r)} title={r.enabled ? 'Enabled' : 'Disabled'} aria-label="Enabled" />
              <button className="ghost icon" onClick={() => setEditing(r)} aria-label="Edit rule"><Icon name="edit" /></button>
              <button className="ghost icon" onClick={() => remove(r)} aria-label="Delete rule"><Icon name="trash" /></button>
            </div>
          </div>
        ))}
      </div>
      {editing && <RuleEditor rule={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reload(); dataChanged(); }} />}
    </div>
  );
}
