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
import Spending, { Income } from './pages/Spending';
import Tags from './pages/Tags';
import Transactions from './pages/Transactions';
import { setThemePreference } from './theme';

// Sidebar sections, in the order people tend to use them: look at the overview, understand where money goes,
// plan ahead, and now and then set things up.
const NAV = [
  { label: 'Overview', items: [
    { to: '/', label: 'Dashboard', icon: 'dashboard', end: true },
    { to: '/transactions', label: 'Transactions', icon: 'list' },
  ] },
  { label: 'Money', items: [
    { to: '/spending', label: 'Spending', icon: 'pie' },
    { to: '/income', label: 'Income', icon: 'up' },
    { to: '/investments', label: 'Investments', icon: 'trend' },
    { to: '/merchants', label: 'Merchants', icon: 'store' },
    { to: '/people', label: 'People', icon: 'people' },
    { to: '/tags', label: 'Tags', icon: 'bookmark' },
  ] },
  { label: 'Planning', items: [
    { to: '/budgets', label: 'Budgets', icon: 'target' },
    { to: '/recurring', label: 'Recurring', icon: 'repeat' },
    { to: '/retirement', label: 'Retirement', icon: 'sunset' },
  ] },
  { label: 'Setup', items: [
    { to: '/accounts', label: 'Accounts & Import', icon: 'bank' },
    { to: '/rules', label: 'Rules', icon: 'wand' },
    { to: '/categories', label: 'Categories', icon: 'tag' },
  ] },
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
          {NAV.map((section) => (
            <div key={section.label} className="nav-section" role="group" aria-labelledby={`nav-${section.label}`}>
              <div className="nav-heading" id={`nav-${section.label}`}>{section.label}</div>
              {section.items.map((n) => (
                <NavLink key={n.to} to={n.to} end={n.end} title={n.label}>
                  <Icon name={n.icon} />
                  <span className="label">{n.label}</span>
                </NavLink>
              ))}
            </div>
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
          <Route path="/income" element={<Income />} />
          <Route path="/merchants" element={<Merchants />} />
          <Route path="/people" element={<People />} />
          <Route path="/tags" element={<Tags />} />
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
