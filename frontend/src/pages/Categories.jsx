import { useMemo, useState } from 'react';
import { api } from '../api';
import { useAppData } from '../appdata';
import Icon from '../components/icons';
import { CategorySelect, Modal, PageHead } from '../components/ui';
import { GROUP_ORDER, useTheme } from '../theme';

const KINDS = [['expense', 'Spending'], ['income', 'Income'], ['transfer', 'Transfer (ignored in reports)']];

function DeleteModal({ cat, onClose, onDone }) {
  const [target, setTarget] = useState(null);
  const { pushToast } = useAppData();
  const go = async () => {
    try {
      await api.del(`/api/categories/${cat.id}${target ? `?merge_into=${target}` : ''}`);
      pushToast({ text: target ? `Merged ${cat.name}.` : `Deleted ${cat.name}.` });
      onDone();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };
  return (
    <Modal title={`Delete “${cat.name}”`} onClose={onClose}
      footer={<><button onClick={onClose}>Cancel</button><button className="primary" onClick={go}>{target ? 'Merge and delete' : 'Delete'}</button></>}>
      <p className="secondary">{cat.txn_count} transaction{cat.txn_count === 1 ? '' : 's'} use this category. Move them, and any rules that point here, into:</p>
      <CategorySelect value={target} onChange={setTarget} placeholder="Nothing (rules will decide again)" />
    </Modal>
  );
}

export default function Categories() {
  const { categories, dataChanged, pushToast } = useAppData();
  const t = useTheme();
  const [adding, setAdding] = useState({ name: '', group_name: 'Other', kind: 'expense' });
  const [deleting, setDeleting] = useState(null);
  const [newGroup, setNewGroup] = useState('');

  const groups = useMemo(() => {
    const names = [...new Set(categories.map((c) => c.group_name))];
    const order = ['Income', ...GROUP_ORDER, 'Transfers'];
    return names.sort((a, b) => (order.indexOf(a) === -1 ? 99 : order.indexOf(a)) - (order.indexOf(b) === -1 ? 99 : order.indexOf(b)));
  }, [categories]);

  const update = async (c, patch) => {
    try {
      await api.patch(`/api/categories/${c.id}`, patch);
      dataChanged();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };
  const add = async () => {
    try {
      const group = adding.group_name === '__new' ? newGroup.trim() : adding.group_name;
      if (!group) throw new Error('Name the new group');
      await api.post('/api/categories', { ...adding, group_name: group });
      setAdding({ name: '', group_name: group, kind: adding.kind });
      setNewGroup('');
      pushToast({ text: 'Category added.' });
      dataChanged();
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
    }
  };

  return (
    <div className="stack">
      <PageHead title="Categories" sub="Rename, regroup or merge categories. Groups drive the dashboard's group chart and colors." />
      <div className="card">
        <div className="card-head"><h2>Add a category</h2></div>
        <div className="row wrap">
          <input placeholder="Name, e.g. Pet Care" value={adding.name} onChange={(e) => setAdding({ ...adding, name: e.target.value })} onKeyDown={(e) => e.key === 'Enter' && add()} />
          <select value={adding.group_name} onChange={(e) => setAdding({ ...adding, group_name: e.target.value })} aria-label="Group">
            {groups.map((g) => <option key={g}>{g}</option>)}
            <option value="__new">New group…</option>
          </select>
          {adding.group_name === '__new' && <input placeholder="Group name" value={newGroup} onChange={(e) => setNewGroup(e.target.value)} />}
          <select value={adding.kind} onChange={(e) => setAdding({ ...adding, kind: e.target.value })} aria-label="Type">
            {KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
          <button className="primary" onClick={add} disabled={!adding.name.trim()}><Icon name="plus" />Add</button>
        </div>
      </div>
      {groups.map((g) => (
        <div className="card" key={g}>
          <div className="card-head"><h2>{g}</h2></div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Name</th><th>Group</th><th>Type</th><th className="amount">Transactions</th><th>Hidden</th><th /></tr></thead>
              <tbody>
                {categories.filter((c) => c.group_name === g).map((c) => (
                  <tr key={c.id} style={{ opacity: c.hidden ? 0.55 : 1 }}>
                    <td>
                      <div className="row"><i className="dot" style={{ background: t.series(c.color) }} />
                        <input defaultValue={c.name} key={c.name} aria-label="Category name" style={{ border: '1px solid transparent', background: 'transparent', padding: '4px 6px' }}
                          onBlur={(e) => e.target.value.trim() && e.target.value !== c.name && update(c, { name: e.target.value.trim() })}
                          onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()} />
                      </div>
                    </td>
                    <td>
                      <select value={c.group_name} onChange={(e) => update(c, { group_name: e.target.value })} aria-label="Group">
                        {groups.map((x) => <option key={x}>{x}</option>)}
                      </select>
                    </td>
                    <td>
                      <select value={c.kind} onChange={(e) => update(c, { kind: e.target.value })} aria-label="Type">
                        {KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                      </select>
                    </td>
                    <td className="amount secondary">{c.txn_count}</td>
                    <td><input type="checkbox" checked={!!c.hidden} onChange={() => update(c, { hidden: c.hidden ? 0 : 1 })} aria-label="Hidden" /></td>
                    <td className="right"><button className="ghost icon" onClick={() => setDeleting(c)} aria-label="Delete"><Icon name="trash" /></button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}
      {deleting && <DeleteModal cat={deleting} onClose={() => setDeleting(null)} onDone={() => { setDeleting(null); dataChanged(); }} />}
    </div>
  );
}
