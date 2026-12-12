import { useEffect, useState } from 'react';

// Validated categorical palette (fixed slot order) with selected dark-mode steps.
const LIGHT_TO_DARK = {
  '#2a78d6': '#3987e5',
  '#eb6834': '#d95926',
  '#1baf7a': '#199e70',
  '#eda100': '#c98500',
  '#e87ba4': '#d55181',
  '#008300': '#008300',
  '#6250d6': '#9085e9',
  '#e34948': '#e66767',
};

const LIGHT = {
  surface: '#fcfcfb',
  text: '#0b0b0b',
  text2: '#52514e',
  muted: '#898781',
  grid: '#e1e0d9',
  axis: '#c3c2b7',
  accent: '#2a78d6',
  accentSoft: '#b7d3f6',
  previous: '#c3c2b7',
  good: '#006300',
  bad: '#d03b3b',
  income: '#008300',
  spending: '#2a78d6',
};
const DARK = {
  surface: '#1a1a19',
  text: '#f0efec',
  text2: '#c3c2b7',
  muted: '#898781',
  grid: '#2c2c2a',
  axis: '#383835',
  accent: '#3987e5',
  accentSoft: '#184f95',
  previous: '#52514e',
  good: '#0ca30c',
  bad: '#e66767',
  income: '#008300',
  spending: '#3987e5',
};

function isDark() {
  const forced = document.documentElement.dataset.theme;
  if (forced) return forced === 'dark';
  return window.matchMedia('(prefers-color-scheme: dark)').matches;
}

export function useTheme() {
  const [dark, setDark] = useState(isDark);
  useEffect(() => {
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const update = () => setDark(isDark());
    mq.addEventListener('change', update);
    const obs = new MutationObserver(update);
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    return () => {
      mq.removeEventListener('change', update);
      obs.disconnect();
    };
  }, []);
  const base = dark ? DARK : LIGHT;
  const series = (hex) => (dark && hex ? LIGHT_TO_DARK[hex.toLowerCase()] || hex : hex || base.muted);
  return { ...base, dark, series };
}

export const GROUP_ORDER = [
  'Housing', 'Food & Dining', 'Transportation', 'Shopping', 'Lifestyle', 'Travel', 'Health', 'Bills & Fees', 'Other',
];

export function setThemePreference(pref) {
  try {
    if (pref === 'system') localStorage.removeItem('theme');
    else localStorage.setItem('theme', pref);
  } catch {
    /* storage unavailable */
  }
  if (pref === 'system') delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = pref;
}

export function initTheme() {
  try {
    const t = localStorage.getItem('theme');
    if (t) document.documentElement.dataset.theme = t;
  } catch {
    /* storage unavailable */
  }
}
