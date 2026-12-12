import { useCallback, useEffect, useState } from 'react';
import { useAppData } from '../appdata';
import { change, compact, dateLabel, money, pct } from '../format';
import { PRESETS, usePeriod } from '../period';
import DateRangePicker from './DateRangePicker';
import Icon from './icons';

export function Delta({ cur, prev, upIsGood = false, vs = 'vs previous period', format = 'pct' }) {
  const ch = change(cur, prev);
  if (ch === null || !isFinite(ch)) return <div className="delta"><span className="vs">No earlier data to compare</span></div>;
  const up = ch > 0;
  const flat = Math.abs(ch) < 0.005;
  const good = flat ? null : up === upIsGood;
  return (
    <div className={`delta ${good === null ? 'secondary' : good ? 'good' : 'bad'}`}>
      {!flat && <Icon name={up ? 'up' : 'down'} />}
      {format === 'pct' ? pct(Math.abs(ch)) : money(Math.abs(cur - prev))}
      <span className="vs">{vs}</span>
    </div>
  );
}

export function StatTile({ label, value, children, hero = false }) {
  return (
    <div className="card">
      <div className="stat-label">{label}</div>
      <div className={hero ? 'hero-value' : 'stat-value'}>{value}</div>
      {children}
    </div>
  );
}

export function PeriodPicker() {
  const p = usePeriod();
  // The custom range is picked in a popover and only applied with Apply, so pages don't reload while you choose.
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  const choose = (key) => {
    if (key === 'custom') { setOpen(true); return; }
    setOpen(false);
    p.setPeriod({ key, custom: p.custom });
  };
  return (
    <div className="row wrap period-picker">
      <select value={open ? 'custom' : p.key} onChange={(e) => choose(e.target.value)} aria-label="Time period">
        {PRESETS.map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
      </select>
      {(p.key === 'custom' || open) && (
        <button type="button" className="range-btn" onClick={() => setOpen(!open)} aria-expanded={open} title="Change the date range">
          <Icon name="calendar" width={14} height={14} />
          {dateLabel(p.start, { year: p.start.slice(0, 4) !== p.end.slice(0, 4) })} – {dateLabel(p.end)}
        </button>
      )}
      {open && (
        <DateRangePicker start={p.start} end={p.end} onCancel={close}
          onApply={(r) => { p.setPeriod({ key: 'custom', custom: r }); setOpen(false); }} />
      )}
    </div>
  );
}

export function PageHead({ title, sub, children }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {sub && <div className="sub">{sub}</div>}
      </div>
      <div className="spacer" />
      {children}
    </div>
  );
}

// Grouped category dropdown. value: id | null. "auto" lets rules decide again.
export function CategorySelect({ value, onChange, allowAuto = false, allowNone = true, className = '', placeholder = 'Uncategorized', kinds, ...rest }) {
  const { categories } = useAppData();
  const groups = {};
  categories
    .filter((c) => !c.hidden || c.id === value)
    .filter((c) => !kinds || kinds.includes(c.kind))
    .forEach((c) => (groups[c.group_name] = groups[c.group_name] || []).push(c));
  return (
    <select className={className} value={value ?? ''} onChange={(e) => onChange(e.target.value === '' ? null : e.target.value === 'auto' ? 'auto' : Number(e.target.value))} {...rest}>
      {allowNone && <option value="">{placeholder}</option>}
      {allowAuto && <option value="auto">↺ Let rules decide</option>}
      {Object.entries(groups).map(([g, cs]) => (
        <optgroup key={g} label={g}>
          {cs.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </optgroup>
      ))}
    </select>
  );
}

export function Modal({ title, onClose, children, wide = false, footer }) {
  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  return (
    <div className="modal-back" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${wide ? 'wide' : ''}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="row">
          <h2 style={{ fontSize: 17 }}>{title}</h2>
          <div className="spacer" />
          <button className="ghost icon" onClick={onClose} aria-label="Close"><Icon name="x" /></button>
        </div>
        {children}
        {footer && <div className="row" style={{ justifyContent: 'flex-end' }}>{footer}</div>}
      </div>
    </div>
  );
}

export function Toasts() {
  const { toasts, dismiss } = useAppData();
  return (
    <div className="toasts" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className={`toast ${t.kind === 'error' ? 'error' : ''}`}>
          <div className="row" style={{ alignItems: 'flex-start' }}>
            <div style={{ flex: 1 }}>
              {t.title && <div style={{ fontWeight: 600, marginBottom: 2 }}>{t.title}</div>}
              <div className="secondary">{t.text}</div>
            </div>
            <button className="ghost icon" onClick={() => dismiss(t.id)} aria-label="Dismiss"><Icon name="x" /></button>
          </div>
          {t.actions && (
            <div className="row" style={{ justifyContent: 'flex-end' }}>
              {t.actions.map((a) => (
                <button key={a.label} className={a.primary ? 'primary sm' : 'sm'}
                  onClick={async () => { dismiss(t.id); await a.onClick(); }}>
                  {a.label}
                </button>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

export function ChartTip({ active, payload, label, labelFormat, valueFormat = money, rows }) {
  if (!active || !payload || !payload.length) return null;
  const items = rows ? rows(payload) : payload.filter((p) => p.value !== null && p.value !== undefined);
  return (
    <div className="chart-tip">
      <div className="tip-title">{labelFormat ? labelFormat(label, payload) : label}</div>
      {items.map((p) => (
        <div key={p.dataKey || p.name} className="tip-row">
          <span><i className="dot" style={{ background: p.color || p.fill || p.stroke }} />{p.name}</span>
          <span className="num">{valueFormat(p.value)}</span>
        </div>
      ))}
    </div>
  );
}

export const axisMoney = (v) => compact(v);

export function Empty({ title, children, action }) {
  return (
    <div className="empty">
      <h2>{title}</h2>
      {children && <p style={{ maxWidth: 460 }}>{children}</p>}
      {action}
    </div>
  );
}

export function Loading() {
  return <div className="empty muted">Loading…</div>;
}

export function ErrorBox({ error }) {
  if (!error) return null;
  return <div className="banner" style={{ background: 'var(--bad-soft)' }}><Icon name="alert" width={16} height={16} />{error}</div>;
}
