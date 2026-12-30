import { useEffect, useMemo, useRef, useState } from 'react';
import { CartesianGrid, ComposedChart, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api } from '../api';
import { useAppData } from '../appdata';
import { axisMoney, ChartTip, Empty, ErrorBox, Loading, PageHead, StatTile } from '../components/ui';
import { dateLabel, money0, monthLabel, pct } from '../format';
import { useApi } from '../hooks';
import { coastNumber, fireNumber, monthlyToCoastIn, POT_LABEL, POTS, project, RANGE, realReturn, stopToday, toInputs, unlockAge } from '../retirement';
import { useTheme } from '../theme';

const KIND_LABEL = {
  roth_ira: 'Roth IRA', traditional_ira: 'Traditional IRA', '401k': '401(k)', roth_401k: 'Roth 401(k)', hsa: 'HSA',
  brokerage: 'Brokerage', checking: 'Checking', savings: 'Savings', cd: 'CD', other: 'Other',
};
const kindOf = (a) => KIND_LABEL[a.type === 'investment' ? a.subtype : a.type] || 'Investment';

/** 41.25 → "41 and 3 mo" */
function ageLabel(a) {
  const total = Math.round(a * 12);
  const y = Math.floor(total / 12);
  const m = total % 12;
  return m ? `${y} and ${m} mo` : `${y}`;
}
/** 59.5 → "59½" */
const ageText = (a) => (a % 1 ? `${Math.floor(a)}½` : `${a}`);
const ACCESS_LABEL = { any: 'Any time', '401k': '59½', ira: '59½', hsa: '65' };
const potsList = (keys) => keys.map((k) => POT_LABEL[k].toLowerCase()).join(', ').replace(/, ([^,]*)$/, ' and $1');

/** 75 months → "6 yrs 3 mos" */
function spanLabel(months) {
  const y = Math.floor(months / 12);
  const m = months % 12;
  const parts = [];
  if (y) parts.push(`${y} yr${y === 1 ? '' : 's'}`);
  if (m || !y) parts.push(`${m} mo${m === 1 ? '' : 's'}`);
  return parts.join(' ');
}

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

function ProjectionTip({ active, payload, label, coastAge }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <div className="chart-tip">
      <div className="tip-title">Age {label}{coastAge !== null && Math.floor(coastAge) === label ? ' · coast' : ''}</div>
      <div className="tip-row"><span>Your balance</span><span className="num">{money0(d.balance)}</span></div>
      {d.reachable !== null && <div className="tip-row"><span className="muted">Reachable before {ageText(d.gate)}</span><span className="num muted">{money0(d.reachable)}</span></div>}
      <div className="tip-row"><span className="muted">If you stop saving today</span><span className="num muted">{money0(d.coastOnly)}</span></div>
      <div className="tip-row"><span className="muted">Coast number at {label}</span><span className="num muted">{money0(d.coastLine)}</span></div>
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
    if (!inputs || inputs.age >= inputs.retireAge) return null;
    const mid = project(inputs);
    const growth = (age) => (real ? 1 : (1 + inputs.inflation) ** (age - inputs.age));
    const gate = mid.gates[0]?.age ?? null;
    const series = mid.rows.map((r) => ({
      age: r.age, balance: r.balance * growth(r.age), coastOnly: r.coastOnly * growth(r.age), coastLine: r.coastLine * growth(r.age),
      reachable: r.reachable === null ? null : r.reachable * growth(r.age), gate,
    }));
    const scenario = (shift) => {
      const p = { ...inputs, returnRate: inputs.returnRate + shift };
      return { shift, real: realReturn(p), coast: coastNumber(p), coastAge: project(p).coastAge };
    };
    const ages = [];
    for (let a = inputs.age; a < inputs.retireAge; a += 5) ages.push(a);
    ages.push(inputs.retireAge);
    return {
      mid, series, fire: fireNumber(inputs), coast: coastNumber(inputs), stop: stopToday(inputs), real: realReturn(inputs),
      scenarios: [scenario(-RANGE), scenario(0), scenario(RANGE)],
      byAge: ages.map((a) => ({ age: a, coast: coastNumber(inputs, a), yours: mid.rows.find((r) => r.age === a)?.balance })),
      monthlyIn: [5, 10].filter((y) => y < inputs.retireAge - inputs.age).map((y) => ({ years: y, monthly: monthlyToCoastIn(inputs, y) })),
    };
  }, [inputs, real]); // eslint-disable-line react-hooks/exhaustive-deps

  const head = <PageHead title="Coast FIRE" sub="How much you need invested to stop saving for retirement and let compound growth finish the job. Estimates, not advice." />;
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
    pushToast({ text: 'Coast FIRE plan reset to the defaults.' });
    reload();
  };

  const chosen = data.accounts.filter((a) => a.included);
  const withLimit = chosen.filter((a) => a.limit);
  const pastRetirement = inputs && inputs.age >= inputs.retireAge;
  const monthly = (plan.contribution || 0) / 12;
  const coastAgeX = calc?.mid.coastAge;

  return (
    <div className="stack">
      {head}

      {!inputs && (
        <div className="card ret-start">
          <div>
            <h2>Start with your birth year</h2>
            <div className="small secondary">Coast FIRE needs your age. Everything else starts from your accounts and spending, and you can change any of it.</div>
          </div>
          <NumberField label="Birth year" kind="year" value={plan.birth_year} min={1900} max={Number(data.today.slice(0, 4)) - 15} onChange={set('birth_year')} />
        </div>
      )}
      {pastRetirement && (
        <div className="card ret-start">
          <div className="small secondary">You're at or past the retirement age you chose ({inputs.retireAge}). Coast FIRE is about the years before you retire; raise “Retire at” to use the calculator.</div>
        </div>
      )}

      <div className="grid grid-4">
        <StatTile label="Invested today" value={money0(data.total)}>
          <div className="delta secondary">
            {calc ? `${pct(calc.coast ? data.total / calc.coast : 1)} of your coast number` : `${chosen.length} account${chosen.length === 1 ? '' : 's'} counted`}
          </div>
        </StatTile>
        <StatTile label="Coast FIRE number" value={calc ? money0(calc.coast) : '—'}>
          <div className="delta secondary">{calc ? `Grows to ${money0(calc.fire.total)} by ${inputs.retireAge} with nothing added` : 'Needs your birth year'}</div>
        </StatTile>
        <StatTile label="You can stop saving"
          value={!calc ? '—' : calc.mid.coastingNow ? 'Now' : calc.mid.coastAge === null ? `Not before ${inputs.retireAge}` : `At ${ageLabel(calc.mid.coastAge)}`}>
          <div className={`delta ${calc?.mid.coastingNow ? 'good' : calc && calc.mid.coastAge === null ? 'bad' : 'secondary'}`}>
            {!calc ? 'Today\'s dollars, after inflation'
              : calc.mid.coastingNow ? 'You\'ve hit Coast FIRE: retirement contributions are optional'
                : calc.mid.coastAge === null ? (calc.mid.short.some((x) => x.age !== null) && !calc.mid.short.some((x) => x.age === null)
                  ? `Enough in total, but not in accounts you can reach before ${ageText(calc.mid.short.find((x) => x.age !== null).age)}`
                  : `At ${money0(monthly)}/mo. Save more or retire later`)
                  : `In ${spanLabel(calc.mid.coastMonths)}, saving ${money0(monthly)}/mo`}
          </div>
        </StatTile>
        <StatTile label={inputs && !pastRetirement ? `If you stop saving today, at ${inputs.retireAge}` : 'If you stop saving today'}
          value={calc ? money0(calc.stop.atRetirement) : '—'}>
          <div className={`delta ${calc && calc.stop.share >= 1 ? 'good' : 'secondary'}`}>
            {calc ? `${pct(Math.min(calc.stop.share, 9.99))} of your FIRE number${calc.stop.share < 1 ? (calc.stop.reachAge !== null ? ` · reaches it at ${Math.ceil(calc.stop.reachAge)}` : ' · not reached by 100') : ''}` : 'In today\'s dollars'}
          </div>
        </StatTile>
      </div>

      <div className="grid grid-2-1">
        <div className="card">
          <div className="card-head">
            <h2>Path to Coast FIRE</h2>
            <span className="sub">By age, {real ? "in today's dollars" : 'in future dollars'}</span>
            <div className="spacer" />
            <div className="seg" role="group" aria-label="Dollars">
              <button className={real ? 'on' : ''} onClick={() => setReal(true)}>Today's $</button>
              <button className={real ? '' : 'on'} onClick={() => setReal(false)}>Future $</button>
            </div>
          </div>
          {!calc ? (
            <Empty title={pastRetirement ? 'Past your retirement age' : 'Add your birth year'}>
              {pastRetirement ? 'Pick a later retirement age to see the path.' : 'The chart appears once the calculator knows your age.'}
            </Empty>
          ) : (
            <>
              <div className="legend" style={{ marginBottom: 8 }}>
                <span><i className="line-key" style={{ background: t.accent }} />Your balance, saving {money0(monthly)}/mo until you coast</span>
                <span><i className="line-key" style={{ background: `repeating-linear-gradient(90deg, ${t.accent} 0 4px, transparent 4px 7px)` }} />If you stop saving today</span>
                <span><i className="line-key" style={{ background: `repeating-linear-gradient(90deg, ${t.muted} 0 4px, transparent 4px 7px)` }} />Coast number</span>
                {calc.mid.gates.length > 0 && <span><i className="line-key" style={{ background: t.good }} />Reachable before {ageText(calc.mid.gates[0].age)}</span>}
              </div>
              <ResponsiveContainer width="100%" height={320}>
                <ComposedChart data={calc.series} margin={{ top: 16, right: 16, bottom: 0, left: 0 }}>
                  <CartesianGrid vertical={false} stroke={t.grid} />
                  <XAxis dataKey="age" type="number" domain={['dataMin', 'dataMax']} allowDecimals={false}
                    tickLine={false} axisLine={{ stroke: t.axis }} tick={{ fill: t.muted }} minTickGap={16} />
                  <YAxis tickFormatter={axisMoney} tickLine={false} axisLine={false} tick={{ fill: t.muted }} width={56} />
                  <Tooltip cursor={{ stroke: t.axis }} content={<ProjectionTip coastAge={coastAgeX ?? null} />} />
                  {coastAgeX !== null && coastAgeX > inputs.age && (
                    <ReferenceLine x={coastAgeX} stroke={t.axis} strokeDasharray="3 3"
                      label={{ value: `Coast at ${ageLabel(coastAgeX)}`, position: 'top', fill: t.muted, fontSize: 11 }} />
                  )}
                  <Line dataKey="coastLine" name="Coast number" stroke={t.muted} strokeDasharray="4 3" strokeWidth={1.5} dot={false} isAnimationActive={false} />
                  <Line dataKey="coastOnly" name="If you stop saving today" stroke={t.accent} strokeOpacity={0.6} strokeDasharray="5 4" strokeWidth={1.5} dot={false} isAnimationActive={false} />
                  {calc.mid.gates.length > 0 && (
                    <Line dataKey="reachable" name="Reachable" stroke={t.good} strokeWidth={1.5} dot={false} isAnimationActive={false} />
                  )}
                  <Line dataKey="balance" name="Your balance" stroke={t.accent} strokeWidth={2} dot={false}
                    activeDot={{ r: 4.5, stroke: t.surface, strokeWidth: 2 }} isAnimationActive={false} />
                </ComposedChart>
              </ResponsiveContainer>
              <div className="small muted">
                Money grows {pct(calc.real, 1)} a year after inflation: a {pct(inputs.returnRate, 1)} return, less {pct(inputs.fees, 2)} in fees,
                with {pct(inputs.inflation, 1)} inflation. Where your balance crosses the coast number, contributions stop and growth alone reaches
                your FIRE number of {money0(calc.fire.total)} at {inputs.retireAge}. Until then your paycheck still covers your spending.
              </div>
            </>
          )}
        </div>

        <div className="card">
          <div className="card-head"><h2>Your plan</h2><div className="spacer" /><button className="sm ghost" onClick={reset}>Reset</button></div>
          <div className="ret-form">
            <div className="ret-group">You</div>
            <NumberField label="Birth year" kind="year" value={plan.birth_year} min={1900} max={Number(data.today.slice(0, 4)) - 15} onChange={set('birth_year')} />
            <NumberField label="Retire fully at" kind="age" value={plan.retire_age} min={30} max={90} onChange={set('retire_age')}
              help="The age you stop working altogether. Coast FIRE grows your money until then." />
            <NumberField label="Saving per month" value={monthly} min={0} max={1000000} onChange={(v) => set('contribution')(v * 12)}
              help={`Into the counted accounts, including any employer match. Started from this year's contributions (${money0(data.contributions_ytd)} so far).`} />
            <NumberField label="Of that, into retirement accounts" kind="pct" value={plan.locked_share} min={0} max={1} onChange={set('locked_share')}
              help="The part going into 401(k)s, IRAs and HSAs, which you can't reach without a penalty until 59½ (65 for an HSA). The rest goes to a brokerage you can reach any time. Starts at the share of your balance already in retirement accounts." />
            <label className="ret-check" title="Leave your job in or after the year you turn 55 and that employer's 401(k) opens without the 10% penalty. It doesn't cover IRAs or old employers' plans.">
              <input type="checkbox" checked={!!plan.rule_of_55} onChange={(e) => set('rule_of_55')(e.target.checked)} />
              <span>Use the Rule of 55 for 401(k)s<span className="small muted"> · retiring at 55–59 from your current job</span></span>
            </label>
            <div className="ret-group">In retirement (today's $)</div>
            <NumberField label="Spending per year" value={plan.spending} min={0} max={100000000} onChange={set('spending')}
              help={`Started from what you spent over the last 12 full months: ${money0(data.spending_12m)}.`} />
            <NumberField label="Social Security per year" value={plan.social_security} min={0} max={10000000} onChange={set('social_security')}
              help="Your estimate at the claiming age below, from ssa.gov/myaccount. Leave at 0 to plan without it." />
            <NumberField label="Claim Social Security at" kind="age" value={plan.ss_age} min={62} max={70} onChange={set('ss_age')}
              help="62 to 70. Full retirement age is 67 if you were born in 1960 or later; claiming at 62 pays about 30% less, waiting to 70 about 24% more." />
            <NumberField label="Pension or other income" value={plan.pension} min={0} max={10000000} onChange={set('pension')}
              help="Per year from your retirement age: a pension, rental income or part-time work. Lowers the FIRE number." />
            <div className="ret-group">Assumptions</div>
            <NumberField label="Return (before inflation)" kind="pct" value={plan.return_rate} min={-0.1} max={0.2} onChange={set('return_rate')}
              help="Average yearly return. US stocks have averaged about 10% (about 7% after inflation) over the long run; a mix with bonds earns less." />
            <NumberField label="Fees" kind="pct" value={plan.fees} min={0} max={0.03} onChange={set('fees')}
              help="Fund expense ratios plus any advisory fee. Broad index funds cost 0.03–0.2%." />
            <NumberField label="Inflation" kind="pct" value={plan.inflation} min={0} max={0.2} onChange={set('inflation')}
              help="US inflation has averaged about 3% a year over the long run." />
            <NumberField label="Withdrawal rate" kind="pct" value={plan.withdrawal_rate} min={0.02} max={0.1} onChange={set('withdrawal_rate')}
              help="The share of the portfolio taken in the first year of retirement. 4% (the Trinity study's rule of thumb) is built for about 30 years; 3.5% is safer for a longer retirement." />
            <NumberField label="Tax on pre-tax withdrawals" kind="pct" value={plan.tax_rate} min={0} max={0.6} onChange={set('tax_rate')}
              help="Your expected average income-tax rate in retirement, applied to money from traditional IRAs and 401(k)s." />
          </div>
        </div>
      </div>

      <div className="grid grid-3">
        <div className="card">
          <div className="card-head"><h2>FIRE number{inputs && !pastRetirement ? ` at ${inputs.retireAge}` : ''}</h2></div>
          {!calc ? <div className="small muted">Needs your birth year.</div> : (
            <div className="stack" style={{ gap: 10 }}>
              <table className="ret-sum">
                <tbody>
                  <tr><td>Spending per year</td><td className="amount">{money0(inputs.spending)}</td></tr>
                  {inputs.pension > 0 && <tr><td className="secondary">Less pension and other income</td><td className="amount">−{money0(Math.min(inputs.pension, inputs.spending))}</td></tr>}
                  {inputs.socialSecurity > 0 && <tr><td className="secondary">Less Social Security from {inputs.ssAge}</td><td className="amount">−{money0(Math.max(0, inputs.spending - inputs.pension) - calc.fire.need)}</td></tr>}
                  <tr><td>Your portfolio pays</td><td className="amount">{money0(calc.fire.need)}/yr</td></tr>
                  <tr><td className="secondary">÷ {pct(inputs.withdrawalRate, 1)} withdrawal rate{inputs.pretaxShare > 0 && inputs.taxRate > 0 ? ', plus tax' : ''}</td><td className="amount">{money0(calc.fire.steady)}</td></tr>
                  {calc.fire.bridge > 0 && <tr><td className="secondary">+ {calc.fire.gapYears} yr{calc.fire.gapYears === 1 ? '' : 's'} before Social Security starts</td><td className="amount">{money0(calc.fire.bridge)}</td></tr>}
                  <tr className="total"><td>FIRE number</td><td className="amount">{money0(calc.fire.total)}</td></tr>
                </tbody>
              </table>
              {inputs.pretaxShare > 0 && inputs.taxRate > 0 && (
                <div className="small muted">Includes {pct(inputs.taxRate)} tax on the {pct(inputs.pretaxShare)} of your money that's pre-tax.</div>
              )}
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-head"><h2>When you can reach it</h2><span className="sub">Without the 10% early-withdrawal penalty</span></div>
          {!calc ? <div className="small muted">Needs your birth year.</div> : (
            <div className="stack" style={{ gap: 10 }}>
              <table className="ret-sum">
                <thead><tr><th>Accounts</th><th className="amount">Opens at</th><th className="amount">Today</th></tr></thead>
                <tbody>
                  {POTS.filter((k) => inputs.pots[k] > 0).map((k) => (
                    <tr key={k}>
                      <td>{POT_LABEL[k]}</td>
                      <td className="amount">{k === 'any' ? 'Any time' : ageText(unlockAge(k, inputs))}{k === '401k' && unlockAge(k, inputs) === 55 ? <span className="muted small"> (Rule of 55)</span> : ''}</td>
                      <td className="amount">{money0(inputs.pots[k])}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {calc.mid.gatesAtRetirement.length === 0 ? (
                <div className="small muted">You retire at {inputs.retireAge}, once every account you have has opened, so all of it can pay for retirement.</div>
              ) : calc.mid.gatesAtRetirement.map((g) => {
                const shortfall = g.need - g.have;
                return (
                  <div key={g.age} className="small">
                    <div>
                      Ages {inputs.retireAge} to {ageText(g.age)} are paid from your {potsList(g.pots)}: {money0(g.need)} needed at {inputs.retireAge}.
                    </div>
                    <div className={shortfall > 1 ? 'bad' : 'good'}>
                      {calc.mid.coastAge !== null
                        ? `Covered: your path has ${money0(g.have)} there at ${inputs.retireAge}.`
                        : shortfall > 1 ? `${money0(shortfall)} short at ${inputs.retireAge}: ${money0(g.have)} on your path. Save more outside retirement accounts or retire later.`
                          : `Covered: ${money0(g.have)} on your path.`}
                    </div>
                  </div>
                );
              })}
              <div className="small muted">
                {calc.mid.gatesAtRetirement.length > 0 ? 'Cautious: it doesn\'t count Roth IRA contributions (which you can take out any time), 72(t) payments or a Roth conversion ladder. ' : ''}
                {inputs.pots.hsa > 0 ? 'HSA money pays medical costs tax-free at any age; this plans as if it\'s for everything else, from 65.' : ''}
              </div>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-head"><h2>If returns differ</h2><span className="sub">One point lower or higher</span></div>
          {!calc ? <div className="small muted">Needs your birth year.</div> : (
            <div className="stack" style={{ gap: 10 }}>
              <table className="ret-sum">
                <thead><tr><th>Return</th><th className="amount">Coast number</th><th className="amount">Stop saving</th></tr></thead>
                <tbody>
                  {calc.scenarios.map((s) => (
                    <tr key={s.shift} className={s.shift === 0 ? 'total' : ''}>
                      <td>{pct(inputs.returnRate + s.shift, 1)} <span className="muted small">({pct(s.real, 1)} real)</span></td>
                      <td className="amount">{money0(s.coast)}</td>
                      <td className="amount">{s.coastAge === null ? `After ${inputs.retireAge}` : s.coastAge === inputs.age ? 'Now' : `At ${ageLabel(s.coastAge)}`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {calc.monthlyIn.length > 0 && !calc.mid.coastingNow && (
                <div className="stack" style={{ gap: 4 }}>
                  {calc.monthlyIn.map((x) => (
                    <div key={x.years} className="row small" style={{ justifyContent: 'space-between' }}>
                      <span className="secondary">To coast within {x.years} years</span>
                      <span className="num">{x.monthly === null ? 'Not with this split' : x.monthly === 0 ? 'No more saving' : `${money0(x.monthly)}/mo`}</span>
                    </div>
                  ))}
                </div>
              )}
              <div className="small muted">Every calculator assumes one steady average. Real markets vary year to year, and a bad decade early on hurts most.</div>
            </div>
          )}
        </div>
      </div>

      <div className="grid grid-3">
        <div className="card">
          <div className="card-head"><h2>Coast number by age</h2><span className="sub">Invested by then, to coast</span></div>
          {!calc ? <div className="small muted">Needs your birth year.</div> : (
            <table className="ret-sum">
              <thead><tr><th>Age</th><th className="amount">Coast number</th><th className="amount">Your path</th></tr></thead>
              <tbody>
                {calc.byAge.map((r) => (
                  <tr key={r.age}>
                    <td>{r.age}{r.age === inputs.retireAge ? <span className="muted small"> · retire</span> : ''}</td>
                    <td className="amount">{money0(r.coast)}</td>
                    <td className={`amount ${r.yours !== undefined && r.yours >= r.coast - 1 ? 'good' : 'secondary'}`}>{r.yours === undefined ? '—' : money0(r.yours)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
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
            <div className="small muted">Pre-tax money is taxed when you withdraw it, so the FIRE number grows to cover that tax.</div>
          </div>
        </div>
      </div>

      <div className="grid grid-2-1">
        <div className="card">
          <div className="card-head"><h2>Accounts</h2><span className="sub">Investments count by default. Cash is left out as your emergency fund; tick it to include it.</span></div>
          <div className="table-wrap">
            <table>
              <thead><tr><th>Count</th><th>Account</th><th>Type</th><th>Tax</th><th>Reachable</th><th className="amount">Balance</th></tr></thead>
              <tbody>
                {data.accounts.map((a) => (
                  <tr key={a.id} className={a.included ? '' : 'muted'}>
                    <td><input type="checkbox" checked={a.included} onChange={() => toggle(a)} aria-label={`Count ${a.name} toward retirement`} /></td>
                    <td><div style={{ fontWeight: 500 }}>{a.name}</div><div className="small muted">{a.institution}</div></td>
                    <td className="secondary">{kindOf(a)}</td>
                    <td className="secondary small">{data.tax_labels[a.tax].split(' (')[0]}</td>
                    <td className="secondary small">{a.access === '401k' && plan.rule_of_55 && plan.retire_age >= 55 ? '55 (Rule of 55)' : ACCESS_LABEL[a.access]}</td>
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
        A planning estimate, not financial or tax advice. It assumes one steady average return and that your paycheck covers your spending
        until you retire. Not modelled: taxes on taxable-account gains, early-withdrawal penalties, required minimum distributions,
        healthcare costs before Medicare at 65, and changes in spending over time.
      </div>
    </div>
  );
}
