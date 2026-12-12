import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { useAppData } from '../appdata';

// One shared poller for /api/plaid/sync-status: every 2 seconds while a sync runs, every 30 otherwise.
let job = null;
let timer = null;
const listeners = new Set();

async function poll() {
  clearTimeout(timer);
  try {
    job = await api.get('/api/plaid/sync-status');
  } catch {
    // backend restarting; try again on the next tick
  }
  listeners.forEach((fn) => fn(job));
  if (listeners.size) timer = setTimeout(poll, job?.running ? 2000 : 30000);
}

/** Check right away, e.g. after starting a sync. */
export const checkSyncNow = () => poll();

export function useSyncJob() {
  const [state, setState] = useState(job);
  useEffect(() => {
    listeners.add(setState);
    if (listeners.size === 1) poll();
    return () => {
      listeners.delete(setState);
      if (!listeners.size) clearTimeout(timer);
    };
  }, []);
  return state;
}

const STATE_LABEL = { skipped: 'Needs Reconnect', queued: 'Waiting', refreshing: 'Asking bank…', syncing: 'Saving…', done: 'Up to date', error: 'Error' };
const STATE_BADGE = { skipped: 'amber', refreshing: 'blue', syncing: 'blue', done: 'green', error: 'red' };

function current(job) {
  const step = job.steps?.find((s) => s.state === 'refreshing' || s.state === 'syncing');
  const waiting = job.steps?.filter((s) => s.state === 'refreshing').length || 0;
  if (waiting > 1) return `Waiting on ${waiting} banks…`;
  return step ? `${step.state === 'refreshing' ? 'Waiting on' : 'Saving'} ${step.item}…` : 'Starting…';
}

/** Sidebar indicator, on every page. Reloads the app's data and shows a summary when a sync finishes. */
export function SyncIndicator() {
  const job = useSyncJob();
  const { dataChanged, pushToast } = useAppData();
  const wasRunning = useRef(false);
  useEffect(() => {
    if (!job) return;
    if (wasRunning.current && !job.running) {
      dataChanged();
      const errors = job.errors || [];
      pushToast(errors.length
        ? { kind: 'error', text: `Sync finished with ${errors.length} error(s): ${errors[0]}` }
        : { text: `Sync finished. ${job.added || 0} new transactions.` });
    }
    wasRunning.current = !!job.running;
  }, [job, dataChanged, pushToast]);

  if (!job?.running) return null;
  return (
    <Link to="/accounts" className="sync-indicator small" title="Open Accounts & Import to see each bank">
      <span className="spinner" aria-hidden="true" />
      <span>
        <b>{job.automatic ? 'Automatic sync' : 'Syncing banks'}</b>
        <br />
        <span className="muted">{current(job)}</span>
      </span>
    </Link>
  );
}

/** Per-bank progress for the Plaid panel: shown while a sync runs and for a minute after. */
export function SyncProgress() {
  const job = useSyncJob();
  if (!job?.steps?.length) return null;
  const recent = job.running || (job.finished_at && Date.now() - new Date(job.finished_at).getTime() < 60000);
  if (!recent) return null;
  return (
    <div className="sync-progress">
      {job.steps.map((s) => (
        <div key={s.item} className="row small" style={{ gap: 8 }}>
          {(s.state === 'refreshing' || s.state === 'syncing')
            ? <span className="spinner" aria-hidden="true" />
            : <span className="spinner-space" aria-hidden="true" />}
          <span style={{ minWidth: 150, fontWeight: 500 }}>{s.item}</span>
          <span className={`badge ${STATE_BADGE[s.state] || ''}`}>{STATE_LABEL[s.state] || s.state}</span>
          <span className={s.state === 'error' ? 'error-text small' : 'muted'}>{s.detail}</span>
        </div>
      ))}
    </div>
  );
}
