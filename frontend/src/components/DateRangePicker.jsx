import { useEffect, useRef, useState } from 'react';
import { iso } from '../format';
import { validDate } from '../period';

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const WEEK = ['Su', 'Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa'];

/** "2026-12-01" or "12/1/2026" → "2026-12-01"; anything incomplete or impossible → null. */
export function parseDate(text) {
  const t = (text || '').trim();
  let m = t.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  let y, mo, d;
  if (m) [, y, mo, d] = m.map(Number);
  else if ((m = t.match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/))) [, mo, d, y] = m.map(Number);
  else return null;
  const date = new Date(y, mo - 1, d);
  if (date.getFullYear() !== y || date.getMonth() !== mo - 1 || date.getDate() !== d) return null; // e.g. Feb 30
  const out = iso(date);
  return validDate(out) ? out : null;
}

/** "2026-12-01" → "12/1/2026", the way the boxes show dates. */
const show = (d) => { if (!d) return ''; const [y, m, day] = d.split('-').map(Number); return `${m}/${day}/${y}`; };
const firstOf = (s) => { const [y, m] = s.split('-').map(Number); return new Date(y, m - 1, 1); };
const addMonths = (d, n) => new Date(d.getFullYear(), d.getMonth() + n, 1);

function Month({ first, start, end, hover, today, onPick, onHover, onWholeMonth }) {
  const y = first.getFullYear();
  const m = first.getMonth();
  const days = new Date(y, m + 1, 0).getDate();
  // While only the start is picked, the range previews up to the day under the pointer.
  const to = end || (start && hover && hover > start ? hover : null);
  const cells = [...Array(first.getDay()).fill(null), ...Array.from({ length: days }, (_, i) => iso(new Date(y, m, i + 1)))];
  return (
    <div className="drp-month">
      <button type="button" className="drp-title" onClick={() => onWholeMonth(first)} title="Pick the whole month">{MONTHS[m]} {y}</button>
      <div className="drp-grid">
        {WEEK.map((w) => <span key={w} className="drp-wd">{w}</span>)}
        {cells.map((d, i) => {
          if (!d) return <span key={`x${i}`} />;
          const cls = [
            d === start && 'start', d === to && 'end',
            start && to && d > start && d < to && 'in', d === today && 'today',
          ].filter(Boolean).join(' ');
          return (
            <button key={d} type="button" className={`drp-day ${cls}`} onClick={() => onPick(d)} onMouseEnter={() => onHover(d)}
              aria-pressed={d === start || d === end} aria-label={d}>
              {Number(d.slice(8))}
            </button>
          );
        })}
      </div>
    </div>
  );
}

/**
 * Two-month range calendar in a popover. Click a start day, then an end day, or type dates; nothing changes
 * until Apply (or Enter). Escape or a click outside cancels.
 */
export default function DateRangePicker({ start, end, onApply, onCancel }) {
  const [s, setS] = useState(start);
  const [e, setE] = useState(end);
  const [hover, setHover] = useState(null);
  const [text, setText] = useState({ start: show(start), end: show(end) });
  const [left, setLeft] = useState(() => addMonths(firstOf(end), -1));
  const box = useRef(null);
  const today = iso(new Date());

  useEffect(() => {
    // Clicks on the picker's own controls (its select and range button) aren't "outside".
    const away = (ev) => box.current && !(box.current.parentElement || box.current).contains(ev.target) && onCancel();
    document.addEventListener('mousedown', away);
    return () => document.removeEventListener('mousedown', away);
  }, [onCancel]);

  const set = (ns, ne) => {
    setS(ns); setE(ne);
    setText({ start: show(ns), end: show(ne) });
  };
  const pick = (d) => {
    if (!s || e || d < s) set(d, null); // start over: first click picks the start
    else set(s, d);
  };
  const wholeMonth = (first) => set(iso(first), iso(new Date(first.getFullYear(), first.getMonth() + 1, 0)));
  const type = (field, value) => {
    setText((t) => ({ ...t, [field]: value }));
    const d = parseDate(value);
    if (!d) {
      if (field === 'start') setS(null); else setE(null);
      return;
    }
    if (field === 'start') setS(d); else setE(d);
    // Bring the typed date into view.
    const f = firstOf(d);
    if (f < left || f > addMonths(left, 1)) setLeft(field === 'start' ? f : addMonths(f, -1));
  };

  const ready = !!(s && e && s <= e);
  const problem = s && e && s > e ? 'The start date is after the end date' : null;
  const apply = () => ready && onApply({ start: s, end: e });

  return (
    <div className="drp" ref={box} role="dialog" aria-label="Pick a date range"
      onKeyDown={(ev) => { if (ev.key === 'Escape') onCancel(); if (ev.key === 'Enter') { ev.preventDefault(); apply(); } }}>
      <div className="row drp-inputs">
        <label className="small muted">From
          <input value={text.start} onChange={(ev) => type('start', ev.target.value)} placeholder="MM/DD/YYYY" aria-invalid={!s} autoFocus />
        </label>
        <label className="small muted">To
          <input value={text.end} onChange={(ev) => type('end', ev.target.value)} placeholder="MM/DD/YYYY" aria-invalid={!e} />
        </label>
      </div>
      <div className="drp-months" onMouseLeave={() => setHover(null)}>
        <button type="button" className="ghost sm drp-nav prev" onClick={() => setLeft(addMonths(left, -1))} aria-label="Previous month">‹</button>
        <button type="button" className="ghost sm drp-nav next" onClick={() => setLeft(addMonths(left, 1))} aria-label="Next month">›</button>
        {[left, addMonths(left, 1)].map((f) => (
          <Month key={iso(f)} first={f} start={s} end={e} hover={hover} today={today} onPick={pick} onHover={setHover} onWholeMonth={wholeMonth} />
        ))}
      </div>
      <div className="row drp-foot">
        <span className={`small ${problem ? 'bad' : 'muted'}`}>
          {problem || (!s ? 'Click a start day, or type a date' : !e ? 'Now click an end day' : 'Click a month name for the whole month')}
        </span>
        <span className="row" style={{ gap: 6, marginLeft: 'auto' }}>
          <button type="button" className="ghost sm" onClick={onCancel}>Cancel</button>
          <button type="button" className="primary sm" onClick={apply} disabled={!ready}>Apply</button>
        </span>
      </div>
    </div>
  );
}
