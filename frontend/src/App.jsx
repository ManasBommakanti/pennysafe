import { useState } from 'react';
import { NavLink, Navigate, Route, Routes } from 'react-router-dom';
import { useAppData } from './appdata';
import Icon from './components/icons';
import { SyncIndicator } from './components/SyncStatus';
import { Toasts } from './components/ui';
import Accounts from './pages/Accounts';
import Budgets from './pages/Budgets';
import Categories from './pages/Categories';
import Dashboard from './pages/Dashboard';
import Investments from './pages/Investments';
import Merchants from './pages/Merchants';
import People from './pages/People';
import Recurring from './pages/Recurring';
import Retirement from './pages/Retirement';
import Rules from './pages/Rules';
import Spending from './pages/Spending';
import Transactions from './pages/Transactions';
import { setThemePreference } from './theme';

const NAV = [
  { to: '/', label: 'Dashboard', icon: 'dashboard', end: true },
  { to: '/transactions', label: 'Transactions', icon: 'list' },
  { to: '/spending', label: 'Spending', icon: 'pie' },
  { to: '/merchants', label: 'Merchants', icon: 'store' },
  { to: '/people', label: 'People', icon: 'people' },
  { to: '/budgets', label: 'Budgets', icon: 'target' },
  { to: '/investments', label: 'Investments', icon: 'trend' },
  { to: '/retirement', label: 'Retirement', icon: 'sunset' },
  { to: '/recurring', label: 'Recurring', icon: 'repeat' },
  { to: '/rules', label: 'Rules', icon: 'wand' },
  { to: '/categories', label: 'Categories', icon: 'tag' },
  { to: '/accounts', label: 'Accounts & Import', icon: 'bank' },
];

function ThemeToggle() {
  const [pref, setPref] = useState(() => {
    try { return localStorage.getItem('theme') || 'system'; } catch { return 'system'; }
  });
  const set = (p) => { setPref(p); setThemePreference(p); };
  return (
    <div className="seg" role="group" aria-label="Theme">
      {[['light', 'Light'], ['system', 'Auto'], ['dark', 'Dark']].map(([k, l]) => (
        <button key={k} className={`sm ${pref === k ? 'on' : ''}`} onClick={() => set(k)}>{l}</button>
      ))}
    </div>
  );
}

export default function App() {
  const { meta } = useAppData();
  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">
            <svg width="16" height="16" viewBox="0 0 32 32"><path d="M6 23l6-7 5 4 9-11" stroke="#fff" strokeWidth="3.5" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
          </div>
          <span>Finances</span>
        </div>
        <nav className="nav">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} title={n.label}>
              <Icon name={n.icon} />
              <span className="label">{n.label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-foot">
          <SyncIndicator />
          {meta && <div className="small muted">{meta.transaction_count.toLocaleString()} transactions</div>}
          <a className="small" href="/api/export.csv">Export all to CSV</a>
          <ThemeToggle />
        </div>
      </aside>
      <main className="main">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/transactions" element={<Transactions />} />
          <Route path="/spending" element={<Spending />} />
          <Route path="/merchants" element={<Merchants />} />
          <Route path="/people" element={<People />} />
          <Route path="/budgets" element={<Budgets />} />
          <Route path="/investments" element={<Investments />} />
          <Route path="/retirement" element={<Retirement />} />
          <Route path="/recurring" element={<Recurring />} />
          <Route path="/calendar" element={<Navigate to="/recurring?view=calendar" replace />} />
          <Route path="/rules" element={<Rules />} />
          <Route path="/categories" element={<Categories />} />
          <Route path="/accounts" element={<Accounts />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </main>
      <Toasts />
    </div>
  );
}
