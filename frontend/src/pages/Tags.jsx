import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../api';
import { useAppData } from '../appdata';
import Icon from '../components/icons';
import { useCreateTag } from '../components/Tags';
import { axisMoney, ChartTip, Empty, ErrorBox, Loading, PageHead, StatTile } from '../components/ui';
import { dateLabel, money, money0, monthLabel, pct } from '../format';
import { useApi } from '../hooks';
import { useTheme } from '../theme';

function span(first, last) {
  if (!first) return 'No transactions yet';
  if (first === last) return dateLabel(first, { year: true });
  return `${dateLabel(first, { year: true })} – ${dateLabel(last, { year: true })}`;
}

function TagList({ tags, selectedId, onSelect, t }) {
  const [showArchived, setShowArchived] = useState(false);
  const active = tags.filter((g) => !g.archived);
  const archived = tags.filter((g) => g.archived);
  const row = (g) => (
    <tr key={g.id} className={`clickable tag-row ${g.archived ? 'archived' : ''} ${g.id === selectedId ? 'selected' : ''}`} onClick={() => onSelect(g.id)}>
      <td>
        <div className="row"><i className="dot" style={{ background: t.series(g.color) }} /><b className="truncate">{g.name}</b></div>
        <div className="small muted">{g.count} transaction{g.count === 1 ? '' : 's'} · {span(g.first_date, g.last_date)}</div>
      </td>
      <td className="amount">{money0(g.spending)}</td>
    </tr>
  );
  return (
    <div className="table-wrap">
      <table>
        <thead><tr><th>Tag</th><th className="amount">Spent</th></tr></thead>
        <tbody>
          {active.map(row)}
          {archived.length > 0 && (
            <tr><td colSpan={2} className="small">
              <button className="link" onClick={() => setShowArchived((v) => !v)}>
                {showArchived ? 'Hide' : 'Show'} {archived.length} archived tag{archived.length === 1 ? '' : 's'}
              </button>
            </td></tr>
          )}
          {showArchived && archived.map(row)}
        </tbody>
      </table>
    </div>
  );
}

function TagDetail({ tag, t, onDeleted }) {
  const { version, dataChanged, pushToast } = useAppData();
  const { data, error } = useApi(`/api/tags/${tag.id}/summary`, {}, [version]);

  const update = async (patch, msg) => {
    try {
      await api.patch(`/api/tags/${tag.id}`, patch);
      if (msg) pushToast({ text: msg });
      dataChanged();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };
  const rename = () => {
    const name = window.prompt('Rename tag', tag.name);
    if (name && name.trim() && name.trim() !== tag.name) update({ name: name.trim() });
  };
  const remove = async () => {
    const what = tag.count ? ` It comes off ${tag.count} transaction${tag.count === 1 ? '' : 's'}; the transactions themselves stay.` : '';
    if (!window.confirm(`Delete the tag “${tag.name}”?${what} Rules that add it stop adding it.`)) return;
    try {
      const r = await api.del(`/api/tags/${tag.id}`);
      const rules = r.rules_changed + r.rules_deleted;
      pushToast({ text: `Deleted ${tag.name}.${rules ? ` ${rules} rule${rules === 1 ? '' : 's'} updated.` : ''}` });
      onDeleted();
      dataChanged();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };

  const head = (
    <div className="card">
      <div className="row wrap">
        <input type="color" value={tag.color || '#898781'} onChange={(e) => update({ color: e.target.value })} aria-label="Tag color"
          style={{ width: 32, height: 28, padding: 2 }} />
        <h2 style={{ fontSize: 18 }}>{tag.name}</h2>
        {tag.archived ? <span className="badge">Archived</span> : null}
        <div className="spacer" />
        <Link className="small" to={`/transactions?tag_id=${tag.id}&all=1`}>See transactions →</Link>
        <button className="sm" onClick={rename}><Icon name="edit" />Rename</button>
        <button className="sm" onClick={() => update({ archived: !tag.archived }, tag.archived ? 'Tag restored.' : 'Tag archived. Its history stays; it just leaves the pickers.')}>
          {tag.archived ? 'Unarchive' : 'Archive'}
        </button>
        <button className="sm danger" onClick={remove}><Icon name="trash" />Delete</button>
      </div>
    </div>
  );

  if (error) return <div className="stack">{head}<ErrorBox error={error} /></div>;
  if (!data) return <div className="stack">{head}<Loading /></div>;
  if (data.count === 0) {
    return (
      <div className="stack">
        {head}
        <div className="card">
          <Empty title="Nothing tagged yet">
            On the Transactions page, tick some transactions and choose <b>Add tag…</b>, or add a rule with an <b>Add tag</b> action
            so matching transactions are tagged as they come in.
          </Empty>
        </div>
      </div>
    );
  }

  const netCost = -data.net;
  return (
    <div className="stack">
      {head}
      <div className="grid grid-4">
        <StatTile label="Spent" value={money0(data.spending)}><div className="small muted">after refunds</div></StatTile>
        <StatTile label="Money back" value={money0(data.income)}><div className="small muted">reimbursements and other income</div></StatTile>
        <StatTile label={netCost >= 0 ? 'Net cost' : 'Net gain'} value={money0(Math.abs(netCost))} />
        <StatTile label="Transactions" value={data.count}><div className="small muted">{span(data.first_date, data.last_date)}</div></StatTile>
      </div>

      {data.by_month.length > 1 && (
        <div className="card">
          <div className="card-head"><h3>Spending by month</h3></div>
          <ResponsiveContainer width="100%" height={170}>
            <BarChart data={data.by_month} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke={t.grid} />
              <XAxis dataKey="month" tickFormatter={(m) => monthLabel(m)} tickLine={false} axisLine={{ stroke: t.axis }} tick={{ fill: t.muted }} />
              <YAxis tickFormatter={axisMoney} tickLine={false} axisLine={false} tick={{ fill: t.muted }} width={52} />
              <Tooltip cursor={{ fill: t.grid, opacity: 0.5 }}
                content={<ChartTip labelFormat={(m) => monthLabel(m, true)} rows={(p) => p.map((x) => ({ ...x, name: 'Spent' }))} />} />
              <Bar dataKey="spending" fill={t.series(tag.color)} radius={[4, 4, 0, 0]} maxBarSize={28} isAnimationActive={false} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      <div className="grid grid-2">
        <div className="card">
          <div className="card-head"><h3>By category</h3><span className="sub">{data.by_group.map((g) => `${g.group_name} ${pct(g.amount / (data.spending || 1))}`).join(' · ')}</span></div>
          {data.by_category.length === 0 ? <div className="small muted">No spending, only money coming in.</div> : (
            <div className="table-wrap">
              <table>
                <tbody>
                  {data.by_category.map((c) => (
                    <tr key={c.name}>
                      <td>
                        <div className="row"><i className="dot" style={{ background: t.series(c.color) }} />{c.name}<span className="small muted">{c.count}×</span></div>
                        <div className="hbar" style={{ width: `${Math.max((c.amount / (data.by_category[0].amount || 1)) * 100, 1)}%`, height: 4, marginTop: 5, background: t.series(c.color), opacity: 0.85 }} />
                      </td>
                      <td className="amount">{money(c.amount)}</td>
                      <td className="amount muted">{pct(c.amount / (data.spending || 1))}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
        <div className="card">
          <div className="card-head"><h3>Where the money went</h3></div>
          {data.top_payees.length === 0 ? <div className="small muted">No spending, only money coming in.</div> : (
            <div className="table-wrap">
              <table>
                <tbody>
                  {data.top_payees.map((p) => (
                    <tr key={p.payee}>
                      <td><div className="truncate">{p.payee}</div><div className="small muted">{p.count} transaction{p.count === 1 ? '' : 's'}</div></td>
                      <td className="amount">{money(p.amount)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export default function Tags() {
  const { tags } = useAppData();
  const t = useTheme();
  const create = useCreateTag();
  const [params, setParams] = useSearchParams();
  const [name, setName] = useState('');
  const picked = Number(params.get('tag')) || null;
  const select = (id) => setParams(id ? { tag: String(id) } : {}, { replace: true });
  const selected = tags.find((g) => g.id === picked) || tags.find((g) => !g.archived) || tags[0] || null;

  useEffect(() => {
    if (picked && tags.length && !tags.some((g) => g.id === picked)) select(null);
  }, [picked, tags]); // eslint-disable-line react-hooks/exhaustive-deps

  const add = async (e) => {
    e.preventDefault();
    if (!name.trim()) return;
    const tag = await create(name.trim());
    if (tag) {
      setName('');
      select(tag.id);
    }
  };

  const active = tags.filter((g) => !g.archived);
  return (
    <div className="stack">
      <PageHead title="Tags" sub="Labels that cut across categories, like a trip, a move or a project, to see what each one cost in total" />
      <div className="tags-layout">
        <div className="card">
          <form className="row" onSubmit={add} style={{ marginBottom: 10 }}>
            <input style={{ flex: 1 }} placeholder="New tag, e.g. Lisbon 2026" value={name} onChange={(e) => setName(e.target.value)} aria-label="New tag name" maxLength={60} />
            <button className="primary" type="submit" disabled={!name.trim()}><Icon name="plus" />Add</button>
          </form>
          {tags.length === 0 ? (
            <Empty title="No tags yet">Make one for a trip, a move or a project. Then tag its transactions on the Transactions page, by hand or with a rule.</Empty>
          ) : (
            <>
              <TagList tags={tags} selectedId={selected?.id} onSelect={select} t={t} />
              {active.length > 0 && <div className="small muted" style={{ marginTop: 8 }}>Totals cover all time and skip excluded transactions and transfers.</div>}
            </>
          )}
        </div>
        {selected && <TagDetail key={selected.id} tag={selected} t={t} onDeleted={() => select(null)} />}
      </div>
    </div>
  );
}
