import { createContext, useContext, useMemo, useState } from 'react';
import { iso } from './format';

export const PRESETS = [
  { key: 'this_month', label: 'This month' },
  { key: 'last_month', label: 'Last month' },
  { key: 'last_3', label: 'Last 3 months' },
  { key: 'last_6', label: 'Last 6 months' },
  { key: 'ytd', label: 'Year to date' },
  { key: 'last_year', label: 'Last year' },
  { key: 'last_12', label: 'Last 12 months' },
  { key: 'custom', label: 'Custom range' },
];

/** A complete date between 1900 and 2100. A date box mid-edit reports partial years like 0002. */
export function validDate(s) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(s || '')) return false;
  const y = Number(s.slice(0, 4));
  return y >= 1900 && y <= 2100 && !Number.isNaN(new Date(s).getTime());
}

export const validRange = (r) => !!r && validDate(r.start) && validDate(r.end) && r.start <= r.end;

export function rangeFor(key, custom) {
  const t = new Date();
  const y = t.getFullYear();
  const m = t.getMonth();
  switch (key) {
    case 'last_month':
      return { start: iso(new Date(y, m - 1, 1)), end: iso(new Date(y, m, 0)) };
    case 'last_3':
      return { start: iso(new Date(y, m - 2, 1)), end: iso(t) };
    case 'last_6':
      return { start: iso(new Date(y, m - 5, 1)), end: iso(t) };
    case 'ytd':
      return { start: iso(new Date(y, 0, 1)), end: iso(t) };
    case 'last_year': // the whole previous calendar year
      return { start: iso(new Date(y - 1, 0, 1)), end: iso(new Date(y - 1, 11, 31)) };
    case 'last_12':
      return { start: iso(new Date(y, m - 11, 1)), end: iso(t) };
    case 'custom':
      return validRange(custom) ? custom : { start: iso(new Date(y, m, 1)), end: iso(t) };
    default:
      return { start: iso(new Date(y, m, 1)), end: iso(t) };
  }
}

const PeriodContext = createContext(null);

function load() {
  try {
    const saved = JSON.parse(localStorage.getItem('period'));
    if (!saved || !PRESETS.some((p) => p.key === saved.key)) return { key: 'this_month' };
    // A custom range saved mid-edit (e.g. year 0002) would break every page: start over from this month.
    if (saved.key === 'custom' && !validRange(saved.custom)) return { key: 'this_month' };
    return saved;
  } catch {
    return { key: 'this_month' };
  }
}

export function PeriodProvider({ children }) {
  const [state, setState] = useState(load);
  const value = useMemo(() => {
    const range = rangeFor(state.key, state.custom);
    const label = PRESETS.find((p) => p.key === state.key)?.label || 'This month';
    return {
      ...range,
      key: state.key,
      label,
      custom: state.custom,
      setPeriod(next) {
        setState(next);
        try {
          localStorage.setItem('period', JSON.stringify(next));
        } catch {
          /* ignore */
        }
      },
    };
  }, [state]);
  return <PeriodContext.Provider value={value}>{children}</PeriodContext.Provider>;
}

export const usePeriod = () => useContext(PeriodContext);
