import { useEffect, useRef, useState } from 'react';
import { GROUP_ORDER } from '../theme';

/** A set of excluded category keys, remembered per browser under `key`. */
export function useExcluded(key) {
  const [set, setSet] = useState(() => {
    try { return new Set(JSON.parse(localStorage.getItem(key) || '[]')); } catch { return new Set(); }
  });
  const update = (next) => {
    setSet(next);
    try { localStorage.setItem(key, JSON.stringify([...next])); } catch { /* private window */ }
  };
  return [set, update];
}

/**
 * "Categories: all / N left out" button with a checklist popover, grouped like the rest of the app.
 * options: [{ key, name, group, color }]; excluded: Set of keys; onChange(newSet).
 * Keys that aren't among the options (a category with no data right now) stay as they were.
 */
export default function CategoryFilter({ options, excluded, onChange, t }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => box.current && !box.current.contains(e.target) && setOpen(false);
    const esc = (e) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('mousedown', away);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', away); document.removeEventListener('keydown', esc); };
  }, [open]);

  const out = options.filter((o) => excluded.has(o.key)).length;
  const groups = {};
  options.forEach((o) => (groups[o.group] = groups[o.group] || []).push(o));
  const order = [...GROUP_ORDER.filter((g) => groups[g]), ...Object.keys(groups).filter((g) => !GROUP_ORDER.includes(g)).sort()];

  const set = (keys, include) => {
    const next = new Set(excluded);
    keys.forEach((k) => (include ? next.delete(k) : next.add(k)));
    onChange(next);
  };

  return (
    <div className="catf" ref={box}>
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} aria-haspopup="dialog">
        {out === 0 ? 'All categories' : `${options.length - out} of ${options.length} categories`}
      </button>
      {open && (
        <div className="catf-pop" role="dialog" aria-label="Choose categories">
          <div className="row" style={{ gap: 6, marginBottom: 8 }}>
            <button type="button" className="sm" onClick={() => set(options.map((o) => o.key), true)}>Include all</button>
            <button type="button" className="sm" onClick={() => set(options.map((o) => o.key), false)}>Leave all out</button>
          </div>
          {options.length === 0 && <div className="small muted">No categories in this data.</div>}
          <div className="catf-list">
            {order.map((g) => {
              const keys = groups[g].map((o) => o.key);
              const on = keys.filter((k) => !excluded.has(k)).length;
              return (
                <div key={g} className="catf-group">
                  <label className="catf-head">
                    <input type="checkbox" checked={on === keys.length} ref={(el) => el && (el.indeterminate = on > 0 && on < keys.length)}
                      onChange={() => set(keys, on < keys.length)} />
                    {g}
                  </label>
                  {groups[g].map((o) => (
                    <label key={o.key} className="catf-item">
                      <input type="checkbox" checked={!excluded.has(o.key)} onChange={() => set([o.key], excluded.has(o.key))} />
                      <i className="dot" style={{ background: t.series(o.color) }} />{o.name}
                    </label>
                  ))}
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
