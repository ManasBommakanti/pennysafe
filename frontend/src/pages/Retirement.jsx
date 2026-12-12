import { useEffect, useMemo, useRef, useState } from 'react';
import { Area, CartesianGrid, ComposedChart, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../api';
import { useAppData } from '../appdata';
import { axisMoney, ChartTip, Empty, ErrorBox, Loading, PageHead, StatTile } from '../components/ui';
import { dateLabel, money0, monthLabel, pct } from '../format';
import { useApi } from '../hooks';
import { DEFAULT_RANGE, earliestRetirement, neededContribution, project, target, toInputs } from '../retirement';
import { useTheme } from '../theme';

const KIND_LABEL = {
  roth_ira: 'Roth IRA', traditional_ira: 'Traditional IRA', '401k': '401(k)', roth_401k: 'Roth 401(k)', hsa: 'HSA',
  brokerage: 'Brokerage', checking: 'Checking', savings: 'Savings', cd: 'CD', other: 'Other',
};
const kindOf = (a) => KIND_LABEL[a.type === 'investment' ? a.subtype : a.type] || 'Investment';

/** A number box that keeps what you type and reports only valid values. kind: money | pct | age | year. */
function NumberField({ label, value, onChange, kind = 'money', min, max, help }) {
  const shown = (v) => (v === null || v === undefined ? '' : kind === 'pct' ? String(+(v * 100).toFixed(2)) : String(Math.round(v)));
  const [text, setText] = useState(shown(value));
  const focused = useRef(false);
  useEffect(() => { if (!focused.current) setText(shown(value)); }, [value]); // eslint-disable-line react-hooks/exhaustive-deps
  const parsed = text.trim() === '' ? null : Number(text.replace(/[$,%\s]/g, ''));
  const num = parsed === null || Number.isNaN(parsed) ? null : kind === 'pct' ? parsed / 100 : parsed;
  const bad = text.trim() !== '' && (num === null || (min !== undefined && num < min) || (max !== undefined && num > max));
  return (
    <label className="field ret-field" title={help}>
      <span>{label}</span>
      <span className="ret-input">
        {kind === 'money' && <i>$</i>}
        <input inputMode="decimal" value={text} aria-invalid={bad}
          onFocus={() => { focused.current = true; }}
          onBlur={() => { focused.current = false; setText(shown(value)); }}
          onChange={(e) => {
            setText(e.target.value);
            const v = e.target.value.trim() === '' ? null : Number(e.target.value.replace(/[$,%\s]/g, ''));
            if (v === null || Number.isNaN(v)) return;
            const n = kind === 'pct' ? v / 100 : v;
            if ((min === undefined || n >= min) && (max === undefined || n <= max)) onChange(n);
          }} />
        {kind === 'pct' && <i>%</i>}
        {kind === 'age' && <i>yrs</i>}
      </span>
      {bad && <span className="small bad">{kind === 'pct' ? `${+(min * 100).toFixed(1)}–${+(max * 100).toFixed(1)}%` : `${min}–${max}`}</span>}
    </label>
  );
}

function ProjectionTip({ active, payload, label, retireAge }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <div className="chart-tip">
      <div className="tip-title">Age {label}{label === retireAge ? ' · retire' : ''}</div>
      <div className="tip-row"><span>Projected balance</span><span className="num">{money0(d.value)}</span></div>
      <div className="tip-row"><span className="muted">Returns ±{DEFAULT_RANGE * 100} pts</span><span className="num muted">{money0(d.range[0])} – {money0(d.range[1])}</span></div>
      {d.withdrawal > 0 && <div className="tip-row"><span className="muted">Withdrawn that year</span><span className="num muted">{money0(d.withdrawal)}</span></div>}
    </div>
  );
}

export default function Retirement() {
  const { version, pushToast } = useAppData();
  const t = useTheme();
  const { data, error, reload } = useApi('/api/retirement', null, [version]);
  const [edits, setEdits] = useState({});
  const [real, setReal] = useState(true); // today's dollars vs future dollars
  const pending = useRef({});
  const timer = useRef(null);

  // Save changed inputs shortly after typing stops; the page uses them right away.
  const flush = () => {
    const body = pending.current;
    pending.current = {};
    if (Object.keys(body).length) api.put('/api/retirement/plan', body).catch((e) => pushToast({ text: `Couldn't save: ${e.message}`, kind: 'error' }));
  };
  useEffect(() => () => { clearTimeout(timer.current); flush(); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (field) => (v) => {
    setEdits((e) => ({ ...e, [field]: v }));
    pending.current[field] = v;
    clearTimeout(timer.current);
    timer.current = setTimeout(flush, 600);
  };

  const plan = useMemo(() => {
    if (!data) return null;
    const { include, ...saved } = data.plan;
    return { ...data.defaults, ...saved, ...edits };
  }, [data, edits]);

  const inputs = data && plan ? toInputs(plan, data, Number(data.today.slice(0, 4))) : null;
  const calc = useMemo(() => {
    if (!inputs || inputs.age >= inputs.planToAge) return null;
    const mid = project(inputs);
    const lo = project({ ...inputs, returnPre: inputs.returnPre - DEFAULT_RANGE, returnPost: inputs.returnPost - DEFAULT_RANGE });
    const hi = project({ ...inputs, returnPre: inputs.returnPre + DEFAULT_RANGE, returnPost: inputs.returnPost + DEFAULT_RANGE });
    const key = real ? 'real' : 'balance';
    const series = mid.rows.map((r, i) => ({ age: r.age, value: r[key], range: [lo.rows[i][key], hi.rows[i][key]], withdrawal: r.withdrawal }));
    return {
      mid, lo, hi, series, goal: target(inputs),
      needed: neededContribution(inputs), earliest: earliestRetirement(inputs),
    };
  }, [inputs, real]); // eslint-disable-line react-hooks/exhaustive-deps

  const head = <PageHead title="Retirement" sub="Your retirement accounts and what they could become. Estimates, not advice." />;
  if (error) return <ErrorBox error={error} />;
  if (!data) return <>{head}<Loading /></>;

  const toggle = async (a) => {
    const on = !a.included;
    await api.put('/api/retirement/plan', { include: { [a.id]: on === a.default_included ? null : on } });
    reload();
  };
  const reset = async () => {
    clearTimeout(timer.current);
    pending.current = {};
    await api.del('/api/retirement/plan');
    setEdits({});
    pushToast({ text: 'Retirement plan reset to the defaults.' });
    reload();
  };

  const chosen = data.accounts.filter((a) => a.included);
  const withLimit = chosen.filter((a) => a.limit);
  const goalNow = calc ? calc.goal : null;
  const progress = goalNow ? data.total / goalNow : null;
  const yearsToRetire = inputs ? inputs.retireAge - inputs.age : null;
  // The goal line on the chart: today's dollars stay flat; future dollars grow with inflation up to retirement.
  const goalLine = calc && (real ? calc.goal : calc.goal * (1 + inputs.inflation) ** Math.max(0, yearsToRetire));

  return (
    <div className="stack">
      {head}

      {!inputs && (
        <div className="card ret-start">
          <div>
            <h2>Start with your birth year</h2>
            <div className="small secondary">Projections need your age. Everything else starts from your accounts and spending, and you can change any of it.</div>
          </div>
          <NumberField label="Birth year" kind="year" value={plan.birth_year} min={1900} max={Number(data.today.slice(0, 4)) - 15} onChange={set('birth_year')} />
        </div>
      )}

      <div className="grid grid-4">
        <StatTile label="Saved for retirement" value={money0(data.total)}>
          <div className="delta secondary">{chosen.length} account{chosen.length === 1 ? '' : 's'} counted</div>
        </StatTile>
        <StatTile label={inputs ? `At ${inputs.retireAge}, in today's dollars` : 'At retirement'} value={calc ? money0(calc.mid.atRetirementReal) : '—'}>
          <div className="delta secondary">{calc ? `${money0(calc.mid.atRetirement)} in future dollars` : 'Needs your birth year'}</div>
        </StatTile>
        <StatTile label={inputs ? `Target (${pct(inputs.withdrawalRate, 1)} rule)` : 'Target'} value={goalNow !== null ? money0(goalNow) : '—'}>
          <div className={`delta ${calc && calc.mid.atRetirementReal >= goalNow ? 'good' : 'secondary'}`}>
            {calc ? `${pct(progress)} there today · ${calc.mid.atRetirementReal >= goalNow ? 'on track' : `${money0(goalNow - calc.mid.atRetirementReal)} short at ${inputs.retireAge}`}` : 'In today\'s dollars'}
          </div>
        </StatTile>
        <StatTile label="Money lasts" value={calc ? (calc.mid.depletedAge === null ? `Past ${inputs.planToAge}` : `To age ${calc.mid.depletedAge}`) : '—'}>
          <div className={`delta ${calc && calc.mid.depletedAge !== null ? 'bad' : 'secondary'}`}>
            {calc ? (calc.mid.depletedAge === null ? `${money0(calc.mid.endReal)} left at ${inputs.planToAge} (today's $)` : `${inputs.planToAge - calc.mid.depletedAge} years short of ${inputs.planToAge}`) : 'Year by year, after taxes'}
          </div>
        </StatTile>
      </div>

      <div className="grid grid-2-1">
        <div className="card">
          <div className="card-head">
            <h2>Projected balance</h2>
            <span className="sub">By age, {real ? "in today's dollars" : 'in future dollars'}. The band shows returns {DEFAULT_RANGE * 100} points higher and lower.</span>
            <div className="spacer" />
            <div className="seg" role="group" aria-label="Dollars">
              <button className={real ? 'on' : ''} onClick={() => setReal(true)}>Today's $</button>
              <button className={real ? '' : 'on'} onClick={() => setReal(false)}>Future $</button>
            </div>
          </div>
          {!calc ? (
            <Empty title="Add your birth year">The projection appears once the calculator knows your age.</Empty>
          ) : (
            <>
              <div className="legend" style={{ marginBottom: 8 }}>
                <span><i className="line-key" style={{ background: t.accent }} />Projected balance</span>
                <span><i className="key" style={{ background: t.accent, opacity: 0.18 }} />Returns ±{DEFAULT_RANGE * 100} pts</span>
                <span><i className="line-key" style={{ background: `repeating-linear-gradient(90deg, ${t.muted} 0 4px, transparent 4px 7px)` }} />Target</span>
              </div>
              <ResponsiveContainer width="100%" height={320}>
                <ComposedChart data={calc.series} margin={{ top: 16, right: 16, bottom: 0, left: 0 }}>
                  <CartesianGrid vertical={false} stroke={t.grid} />
                  <XAxis dataKey="age" tickLine={false} axisLine={{ stroke: t.axis }} tick={{ fill: t.muted }} minTickGap={16} />
                  <YAxis tickFormatter={axisMoney} tickLine={false} axisLine={false} tick={{ fill: t.muted }} width={56} />
                  <Tooltip cursor={{ stroke: t.axis }} content={<ProjectionTip retireAge={inputs.retireAge} />} />
                  <Area dataKey="range" stroke="none" fill={t.accent} fillOpacity={0.14} isAnimationActive={false} activeDot={false} />
                  <ReferenceLine y={goalLine} stroke={t.muted} strokeDasharray="4 3" ifOverflow="extendDomain"
                    label={{ value: 'Target', position: 'insideTopLeft', fill: t.muted, fontSize: 11 }} />
                  {inputs.retireAge > inputs.age && (
                    <ReferenceLine x={inputs.retireAge} stroke={t.axis} strokeDasharray="3 3"
                      label={{ value: `Retire at ${inputs.retireAge}`, position: 'top', fill: t.muted, fontSize: 11 }} />
                  )}
                  <Line dataKey="value" name="Projected balance" stroke={t.accent} strokeWidth={2} dot={false}
                    activeDot={{ r: 4.5, stroke: t.surface, strokeWidth: 2 }} isAnimationActive={false} />
                </ComposedChart>
              </ResponsiveContainer>
              <div className="small muted">
                Withdrawals start at {inputs.retireAge}, rise with inflation, and are grossed up for {pct(inputs.taxRate)} tax on the {pct(inputs.pretaxShare)} of your money that's pre-tax.
                {inputs.socialSecurity > 0 && ` Social Security of ${money0(inputs.socialSecurity)}/yr starts at ${inputs.ssAge}.`}
              </div>
            </>
          )}
        </div>

        <div className="card">
          <div className="card-head"><h2>Your plan</h2><div className="spacer" /><button className="sm ghost" onClick={reset}>Reset</button></div>
          <div className="ret-form">
            <div className="ret-group">Ages</div>
            <NumberField label="Birth year" kind="year" value={plan.birth_year} min={1900} max={Number(data.today.slice(0, 4)) - 15} onChange={set('birth_year')} />
            <NumberField label="Retire at" kind="age" value={plan.retire_age} min={30} max={90} onChange={set('retire_age')} />
            <NumberField label="Plan until" kind="age" value={plan.plan_to_age} min={Math.max(50, (plan.retire_age || 0) + 1)} max={110}
              onChange={set('plan_to_age')} help="How long the money needs to last. Planning to 95 is a common, cautious choice." />
            <div className="ret-group">Saving</div>
            <NumberField label="Contributions per year" value={plan.contribution} min={0} max={10000000} onChange={set('contribution')}
              help={`Started from this year's contributions to the counted accounts (${money0(data.contributions_ytd)} so far), including any employer match.`} />
            <NumberField label="Contributions grow" kind="pct" value={plan.contribution_growth} min={0} max={0.2} onChange={set('contribution_growth')}
              help="How much more you put in each year, e.g. with raises and rising IRS limits." />
            <NumberField label="Return while working" kind="pct" value={plan.return_pre} min={-0.1} max={0.2} onChange={set('return_pre')}
              help="Average yearly return before inflation. Stock-heavy portfolios have averaged about 7–10% over long periods." />
            <div className="ret-group">Retirement</div>
            <NumberField label="Spending per year (today's $)" value={plan.spending} min={0} max={100000000} onChange={set('spending')}
              help={`Started from what you spent over the last 12 full months: ${money0(data.spending_12m)}.`} />
            <NumberField label="Social Security per year (today's $)" value={plan.social_security} min={0} max={10000000} onChange={set('social_security')}
              help="Your estimate from ssa.gov/myaccount. Leave at 0 to plan without it." />
            <NumberField label="Social Security starts at" kind="age" value={plan.ss_age} min={50} max={80} onChange={set('ss_age')} />
            <NumberField label="Return in retirement" kind="pct" value={plan.return_post} min={-0.1} max={0.2} onChange={set('return_post')}
              help="Usually lower than while working, as portfolios shift toward bonds." />
            <NumberField label="Inflation" kind="pct" value={plan.inflation} min={0} max={0.2} onChange={set('inflation')} />
            <NumberField label="Withdrawal rate (for the target)" kind="pct" value={plan.withdrawal_rate} min={0.01} max={0.1} onChange={set('withdrawal_rate')}
              help="The share of your savings you could take in the first year of retirement. 4% is the classic rule of thumb." />
            <NumberField label="Tax on pre-tax withdrawals" kind="pct" value={plan.tax_rate} min={0} max={0.6} onChange={set('tax_rate')}
              help="Your expected average income-tax rate in retirement, applied to money from traditional IRAs and 401(k)s." />
          </div>
        </div>
      </div>

      <div className="grid grid-3">
        <div className="card">
          <div className="card-head"><h2>To make it last to {plan.plan_to_age}</h2></div>
          {!calc ? <div className="small muted">Needs your birth year.</div> : (
            <div className="stack" style={{ gap: 14 }}>
              <div>
                <div className="stat-label">Save per year until {inputs.retireAge}</div>
                <div className="stat-value">{calc.needed === null ? (inputs.age >= inputs.retireAge ? '—' : 'Out of reach') : money0(calc.needed)}</div>
                <div className="small muted">
                  {calc.needed === null ? (inputs.age >= inputs.retireAge ? 'You are at or past your retirement age.' : 'Try a later retirement age or lower spending.')
                    : calc.needed === 0 ? 'What you have already covers it, with no more contributions.'
                      : `${calc.needed <= inputs.contribution ? 'You plan' : 'You plan only'} ${money0(inputs.contribution)} (${money0(calc.needed / 12)}/month needed)`}
                </div>
              </div>
              <div>
                <div className="stat-label">Earliest you could retire</div>
                <div className="stat-value">{calc.earliest === null ? 'After 80' : `Age ${calc.earliest}`}</div>
                <div className="small muted">At your planned contributions{calc.earliest !== null ? `, in ${calc.earliest - inputs.age} years` : ''}</div>
              </div>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-head"><h2>{data.year} contributions</h2><span className="sub">Counted accounts with an IRS limit</span></div>
          {withLimit.length === 0 ? <div className="small muted">No IRA or 401(k) accounts are counted.</div> : (
            <div className="stack" style={{ gap: 12 }}>
              {withLimit.map((a) => (
                <div key={a.id}>
                  <div className="row small" style={{ justifyContent: 'space-between' }}>
                    <span>{a.name}</span>
                    <span className="num">{money0(a.contributions_ytd)} <span className="muted">of {money0(a.limit)}{a.limit_kind === '401k_total' ? ' incl. match' : ''}</span></span>
                  </div>
                  <div className="meter" style={{ marginTop: 4, height: 6 }}>
                    <div className={`meter-fill ${a.contributions_ytd > a.limit ? 'over' : ''}`} style={{ width: `${Math.min(1, (a.contributions_ytd || 0) / a.limit) * 100}%` }} />
                  </div>
                </div>
              ))}
              <div className="small muted">IRA limit is shared across all your IRAs. Edit 401(k) numbers on the Investments page.</div>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-head"><h2>By tax treatment</h2></div>
          <div className="stack" style={{ gap: 10 }}>
            {Object.entries(data.by_tax).filter(([, v]) => v).map(([k, v]) => (
              <div key={k}>
                <div className="row small" style={{ justifyContent: 'space-between' }}>
                  <span>{data.tax_labels[k]}</span><span className="num">{money0(v)} <span className="muted">{pct(data.total ? v / data.total : 0)}</span></span>
                </div>
                <div className="meter" style={{ marginTop: 4, height: 6 }}><div className="meter-fill" style={{ width: `${data.total ? (v / data.total) * 100 : 0}%` }} /></div>
              </div>
            ))}
            {data.total === 0 && <div className="small muted">No balances counted yet.</div>}
            <div className="small muted">Pre-tax money is taxed when you withdraw it; the projection accounts for that.</div>
          </div>
        </div>
      </div>

      <div className="grid grid-2-1">
        <div className="card">
          <div className="card-head"><h2>Accounts</h2><span className="sub">Retirement accounts count by default. Tick any other account to include it.</span></div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Count</th><th>Account</th><th>Type</th><th>Tax</th><th className="amount">Balance</th></tr></thead>
              <tbody>
                {data.accounts.map((a) => (
                  <tr key={a.id} className={a.included ? '' : 'muted'}>
                    <td><input type="checkbox" checked={a.included} onChange={() => toggle(a)} aria-label={`Count ${a.name} toward retirement`} /></td>
                    <td><div style={{ fontWeight: 500 }}>{a.name}</div><div className="small muted">{a.institution}</div></td>
                    <td className="secondary">{kindOf(a)}</td>
                    <td className="secondary small">{data.tax_labels[a.tax].split(' (')[0]}</td>
                    <td className="amount">{money0(a.balance)}<div className="small muted">{a.updated ? `as of ${dateLabel(a.updated)}` : ''}</div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="card">
          <div className="card-head"><h2>Counted balance</h2><span className="sub">Month-end, last 2 years</span></div>
          {data.history.length < 2 ? <div className="small muted" style={{ padding: '24px 0' }}>Builds up as balances are tracked month to month.</div> : (
            <ResponsiveContainer width="100%" height={220}>
              <LineChart data={data.history} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid vertical={false} stroke={t.grid} />
                <XAxis dataKey="month" tickFormatter={(m) => monthLabel(m)} tickLine={false} axisLine={{ stroke: t.axis }} tick={{ fill: t.muted }} minTickGap={16} />
                <YAxis tickFormatter={axisMoney} tickLine={false} axisLine={false} tick={{ fill: t.muted }} width={52} domain={['auto', 'auto']} />
                <Tooltip cursor={{ stroke: t.axis }} content={<ChartTip labelFormat={(m) => monthLabel(m, true)} />} />
                <Line dataKey="total" name="Counted balance" stroke={t.accent} strokeWidth={2} dot={false}
                  activeDot={{ r: 4.5, stroke: t.surface, strokeWidth: 2 }} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          )}
        </div>
      </div>

      <div className="small muted">
        A planning estimate, not financial or tax advice. Returns, inflation and taxes are averages; real years vary. Not modelled: taxes on
        taxable-account gains, required minimum distributions, early-withdrawal penalties and taxes on Social Security.
      </div>
    </div>
  );
}
