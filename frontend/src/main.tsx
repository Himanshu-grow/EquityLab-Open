import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import {
  AlertCircle, ArrowLeft, Building2, Check, ChevronDown, FileCode2, FileDown,
  FileSpreadsheet, Plus, TrendingDown, TrendingUp, Upload, X
} from 'lucide-react';
import { annualSeries } from './annualSeries';
import { api, multiple, percent, rupees, money, moneyUnit } from './api';
import type { Company, Detail, Financial } from './types';
import { FilingDialog } from './FilingDialog';
import { HomeWorkspace, DeleteCompanyDialog } from './HomeWorkspace';
import { Matches, Coverage } from './Discovery';
import { Entry, Forward } from './Identity';
import { WorkspaceBar, currentView, type View } from './WorkspaceBar';
import { ImportStatements, CompanyFields } from './ImportStatements';
import { ModalFrame } from './ModalFrame';
import './styles.css';
import './entry.css';

const TrendChart = React.lazy(() => import('./TrendChart'));
const MarketHistory = React.lazy(() => import('./MarketHistory'));

type Modal = 'company' | 'import' | 'filing' | 'sec' | null;
const metrics: { key: Exclude<keyof Financial, 'source' | 'financial_year'>; label: string; format: (n: number | null) => string }[] = [
  { key: 'revenue', label: 'Revenue', format: rupees },
  { key: 'net_profit', label: 'Net profit', format: rupees },
  { key: 'operating_profit', label: 'Operating profit', format: rupees },
  { key: 'total_assets', label: 'Total assets', format: rupees },
  { key: 'cash_and_equivalents', label: 'Cash and equivalents', format: rupees },
  { key: 'capital_expenditure', label: 'Capital expenditure', format: rupees },
  { key: 'operating_cash_flow', label: 'Operating cash flow', format: rupees },
  { key: 'total_debt', label: 'Total debt', format: rupees },
  { key: 'lease_liabilities', label: 'Lease liabilities', format: rupees },
  { key: 'borrowings', label: 'Borrowings', format: rupees },
  { key: 'debt_securities', label: 'Debt securities', format: rupees },
  { key: 'shareholders_equity', label: 'Shareholders’ equity', format: rupees },
  { key: 'market_capitalization', label: 'Market capitalization', format: rupees },
  { key: 'net_profit_margin', label: 'Net profit margin', format: percent },
  { key: 'revenue_growth', label: 'Revenue growth', format: percent },
  { key: 'profit_growth', label: 'Profit growth', format: percent },
  { key: 'debt_to_equity', label: 'Debt / equity', format: multiple },
  { key: 'return_on_equity', label: 'Return on equity', format: percent },
  { key: 'pe_ratio', label: 'P/E ratio', format: multiple }
];

function CompanySelect({ companies, value, onChange, label }: {
  companies: Company[]; value: number | null; onChange: (id: number) => void; label?: string;
}) {
  return <div className="select-wrap">
    {!label && <span className="switch-label" aria-hidden="true">Switch company</span>}
    <select aria-label={label ?? 'Switch company'} value={value ?? ''}
      onChange={e => onChange(Number(e.target.value))}>
      {value == null && <option value="" disabled>Select company</option>}
      {companies.map(c => <option key={c.id} value={c.id}>{c.symbol} · {c.name}{c.is_demo ? ' (fictional)' : ''}</option>)}
    </select><ChevronDown size={16}/>
  </div>;
}

function Sparkline({ values, color }: { values: (number | null)[]; color: string }) {
  const valid = values.filter((v): v is number => v !== null);
  if (valid.length < 2) return null;
  const min = Math.min(...valid), max = Math.max(...valid), range = max - min || 1;
  const segments: string[] = [];
  let points: string[] = [];
  values.forEach((v, i) => {
    if (v === null) { if (points.length) segments.push(points.join(' ')); points = []; return; }
    points.push(`${3 + i * 94 / Math.max(1, values.length - 1)},${30 - (v - min) / range * 24}`);
  });
  if (points.length) segments.push(points.join(' '));
  return <svg className="spark" viewBox="0 0 100 36" aria-hidden="true">
    {segments.map((p, i) => <polyline key={i} points={p} fill="none" stroke={color}
      strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"/>)}
  </svg>;
}

const extraMetrics = ['operating_profit', 'total_assets', 'cash_and_equivalents', 'capital_expenditure'];
function Kpis({ history, currency }: { history: Financial[]; currency: string }) {
  const latest = history.at(-1);
  const series = annualSeries(history);
  const cards = [
    { label: 'Revenue', key: 'revenue' as const, format: rupees, color: '#adbfdf', sub: latest?.revenue_growth },
    { label: 'Net profit', key: 'net_profit' as const, format: rupees, color: '#efbb8b', sub: latest?.profit_growth },
    { label: 'Return on equity', key: 'return_on_equity' as const, format: percent, color: '#c4bfdf', note: 'Average equity' },
    { label: 'P/E ratio', key: 'pe_ratio' as const, format: multiple, color: '#b0c9c0', note: 'Price / earnings' }
  ];
  return <div className="kpi-grid">{cards.map(({ label, key, format, color, sub, note }) =>
    <article className="kpi-card" key={key}>
      <div className="kpi-top">{label}</div>
      <div className="kpi-value">{format === rupees ? money(currency, latest?.[key]) : format(latest?.[key] ?? null)}</div>
      <div className="kpi-bottom">
        {note ? <span className="muted-note">{note}</span> :
          <span className={'change ' + (sub == null ? 'neutral' : sub < 0 ? 'negative' : '')}>
            {sub == null ? 'Growth unavailable' : <>{sub < 0 ? <TrendingDown size={13}/> : <TrendingUp size={13}/>} {percent(sub)} YoY</>}
          </span>}
        <Sparkline values={series.map(r => r[key] ?? null)} color={color}/>
      </div>
    </article>)}</div>;
}

function Ratios({ latest }: { latest?: Financial }) {
  const rows = [
    { label: 'Net profit margin', value: percent(latest?.net_profit_margin) },
    { label: 'Revenue growth', value: percent(latest?.revenue_growth) },
    { label: 'Profit growth', value: percent(latest?.profit_growth) },
    { label: 'Debt / equity', value: multiple(latest?.debt_to_equity) }
  ];
  return <section className="panel ratios-panel">
    <h2>Key ratios</h2>
    <div className="ratio-list">{rows.map(({ label, value }) =>
      <div className="ratio-row" key={label}>
        <span>{label}</span><strong>{value}</strong></div>)}</div>
  </section>;
}

function Statements({ history, currency }: { history: Financial[]; currency: string }) {
  const years = [...history].reverse();
  return <section className="panel statements"><div className="panel-heading">
    <h2>Annual history</h2>
    <span className="unit-note">{moneyUnit(currency)}</span>
  </div><div className="table-scroll"><table><thead><tr><th>Metric</th>
    {years.map(y => <th key={y.financial_year}>FY {y.financial_year}</th>)}</tr></thead>
    <tbody>{metrics.filter(m => !extraMetrics.includes(m.key) || years.some(y => y[m.key] != null)).map(m => <tr key={m.key}><th scope="row">{m.label}</th>
      {years.map(y => <td key={y.financial_year}>{m.format === rupees ? money(currency, y[m.key]) : m.format(y[m.key])}</td>)}</tr>)}</tbody>
  </table></div>
  {years.filter(y => y.source).map(y => <div className="chart-foot" key={y.financial_year}>
    FY {y.financial_year} · {y.source!.source_url ? <><a href={y.source!.source_url} target="_blank" rel="noreferrer">
      {y.source!.provider} {y.source!.form || 'filing'}</a> · Dated {y.source!.filing_date}</> :
      <>{y.source!.filename} · {y.source!.scope} · Uploaded {y.source!.retrieved_at.slice(0, 10)}</>}
      {y.source!.form && ' · Period ended ' + y.source!.period_end + ' · ' + y.source!.taxonomy}
      {y.source!.instance_url && <> · <a href={y.source!.instance_url} target="_blank" rel="noreferrer">SEC XBRL</a></>}
      {y.source!.audit && ' · Audited consolidated'}
      {y.source!.pages && ' · pp. ' + y.source!.pages.join(', ')}
      {y.source!.archive_url && <> · <a href={y.source!.archive_url} target="_blank" rel="noreferrer">Archived XBRL</a></>}
      {y.source!.legacy && ' · Legacy annual column'}
  </div>)}</section>;
}

function Comparison({ companies, first, second, setFirst, setSecond }: {
  companies: Company[]; first: number | null; second: number | null;
  setFirst: (id: number) => void; setSecond: (id: number) => void;
}) {
  const [details, setDetails] = useState<Detail[]>([]);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    setDetails([]); setError('');
    if (first && second && first !== second) {
      Promise.all([api<Detail>('/companies/' + first), api<Detail>('/companies/' + second)])
        .then(d => { if (active) setDetails(d); }).catch(e => { if (active) setError(e.message); });
    }
    return () => { active = false; };
  }, [first, second]);
  return <>
    <div className="compare-selects"><label>First company<CompanySelect companies={companies} label="First company" value={first} onChange={setFirst}/></label>
      <label>Second company<CompanySelect companies={companies} label="Second company" value={second} onChange={setSecond}/></label></div>
    {companies.length < 2 && <div className="notice">Add two companies to compare their annual results.</div>}
    {companies.length >= 2 && first === second && first != null && <div className="notice">Select two different companies to compare.</div>}
    {error && <div className="notice error">{error}</div>}
    {details.length === 2 && <section className="panel statements"><div className="panel-heading">
      <h2>Latest annual results</h2>
    </div><div className="table-scroll"><table><thead><tr><th>Metric</th>
      {details.map(d => <th key={d.company.id}>{d.company.symbol}<small>{moneyUnit(d.company.currency)}</small><small>FY {d.history.at(-1)?.financial_year ?? '—'}</small>
        {!!d.company.is_demo && <small>Fictional demo</small>}</th>)}</tr></thead>
      <tbody>{metrics.filter(m => !extraMetrics.includes(m.key) || details.some(d => d.history.at(-1)?.[m.key] != null)).map(m => <tr key={m.key}><th scope="row">{m.label}</th>
        {details.map(d => <td key={d.company.id}>{m.format === rupees ? money(d.company.currency, d.history.at(-1)?.[m.key]) : m.format(d.history.at(-1)?.[m.key] ?? null)}</td>)}</tr>)}</tbody>
    </table></div><div className="chart-foot">Each column uses its own reporting currency and latest available year. No FX conversion.</div></section>}
  </>;
}

function AddCompany({ companies, close, onDone, upload }: {
  companies: Company[]; close: () => void; onDone: (id: number, created: boolean, synced?: boolean) => void;
  upload: (kind: 'import' | 'sec') => void;
}) {
  const [manual, setManual] = useState(false);
  const [lookup, setLookup] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); setError(''); setBusy(true);
    try {
      const form = new FormData(e.currentTarget);
      const company = await api<Company>('/companies', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(Object.fromEntries(form)) });
      onDone(company.id, true);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  return <ModalFrame close={close} busy={busy} labelledBy="dialog-title">
    <div className="dialog-heading"><h2 id="dialog-title">Add company</h2>
      <button className="icon-button" aria-label="Close" onClick={close} disabled={busy}><X size={19}/></button></div>
    {!manual ? <>
      <div className="source-actions">
        <button className="secondary" disabled={busy} onClick={() => upload('import')}>Excel or CSV</button>
        <button className="secondary" disabled={busy} onClick={() => upload('sec')}>SEC filings</button>
        <button className="text-link" disabled={busy} onClick={() => setManual(true)}>Enter manually</button>
      </div>
      <label>Indexed Indian filings<input className="listing-search" type="search" autoFocus disabled={busy}
        maxLength={120} value={lookup} onChange={e => setLookup(e.target.value)}
        placeholder="Company, NSE symbol, BSE code or ISIN"/></label>
      <Matches query={lookup} companies={companies} busy={busy} setBusy={setBusy} done={id => onDone(id, false, true)}
        empty={<p>No indexed Indian filings found. Try a file, SEC search or manual entry.</p>}/>
    </> : <form onSubmit={submit}>
      <CompanyFields/>
      {error && <div className="notice error" role="alert">{error}</div>}
      <div className="dialog-actions"><button type="button" className="secondary" onClick={() => setManual(false)}>Back</button>
        <button className="primary" disabled={busy}>{busy ? 'Saving…' : 'Add company'}</button></div>
    </form>}
  </ModalFrame>;
}

function App({ onLogout }: { onLogout: () => void }) {
  const [view, updateView] = useState<View>(currentView);
  const [deleting, setDeleting] = useState<Company | null>(null);
  function setView(next: View) {
    if (next === view) window.scrollTo(0, 0);
    window.location.hash = next;
  }
  useEffect(() => {
    const change = () => {
      updateView(currentView());
      window.scrollTo(0, 0);
      setModal(null); setDeleting(null); setError('');
    };
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, []);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [second, setSecond] = useState<number | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [modal, setModal] = useState<Modal>(null);
  const [target, setTarget] = useState<number | null>(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  const [message, setMessage] = useState('');
  const [exporting, setExporting] = useState(false);
  useEffect(() => {
    let active = true;
    setLoading(true); setError('');
    api<Company[]>('/companies').then(list => {
      if (!active) return;
      setCompanies(list);
      setSelected(old => list.some(c => c.id === old) ? old : list[0]?.id ?? null);
      setSecond(old => list.some(c => c.id === old) ? old : list[1]?.id ?? null);
    }).catch(e => { if (active) setError(e.message); }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [revision]);
  useEffect(() => {
    let active = true;
    setDetail(null);
    if (selected && view === 'overview') api<Detail>('/companies/' + selected).then(d => { if (active) setDetail(d); })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [selected, revision, view]);
  useEffect(() => {
    if (!message) return;
    const timeout = window.setTimeout(() => setMessage(''), 4000);
    return () => window.clearTimeout(timeout);
  }, [message]);
  const current = companies.find(c => c.id === selected);
  const domestic = current && ['IN', 'NSE', 'BSE'].includes(current.exchange);
  const history = detail?.company.id === selected ? detail.history : [];
  function done(id: number, created: boolean, synced = false) {
    setModal(null); setSelected(id); setRevision(n => n + 1); setView(created ? 'home' : 'overview');
    setMessage(synced ? '' : created ? 'Company added. Import its annual data to get started.' : 'Annual data imported successfully.');
  }
  async function downloadResearch() {
    if (!detail || detail.company.id !== selected || exporting) return;
    setExporting(true); setError('');
    try {
      const response = await fetch('/api/companies/' + detail.company.id + '/research.pdf', { credentials: 'same-origin' });
      if (response.status === 401) {
        window.dispatchEvent(new Event('equitylab-session-expired'));
        return;
      }
      if (!response.ok) throw new Error('Could not download the research overview. Please retry.');
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = 'equitylab-' + detail.company.symbol + '-research.pdf';
      document.body.appendChild(link); link.click(); link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not download the research overview.');
    } finally { setExporting(false); }
  }
  return <div className="app-shell">
    <WorkspaceBar view={view} go={next => { setView(next); setError(''); }}
      onImport={kind => { setTarget(view === 'overview' ? selected : null); setModal(kind); }} onLogout={onLogout}/>
    <main className="workspace" key={view}>
        {error && <div className="notice error" role="alert"><AlertCircle size={17}/>{error}
          <button className="text-link" onClick={() => setRevision(n => n + 1)}>Retry</button></div>}
        {loading && !companies.length && <div className="notice">Loading workspace…</div>}
        {(view === 'home' || view === 'library') && (!!companies.length || (!loading && !error)) &&
          <HomeWorkspace companies={companies} add={() => setModal('company')} library={view === 'library'}
            synced={id => done(id, false, true)}
            onImport={(id, kind) => { setSelected(id); setTarget(id); setModal(kind); }}
            open={id => { setSelected(id); setView('overview'); }} remove={setDeleting}/>}
        {view === 'overview' && current && <>
          <section className="page-heading research-heading">
            <div>
              <h1>{current.name}</h1>
              <div className="company-meta"><strong>{current.symbol}</strong><i/>{current.sector}<i/>
                {history.length ? 'FY ' + history[history.length - 1].financial_year : detail?.company.id === selected ? 'No annual data' : 'Loading…'}
                {!!current.is_demo && <span className="demo-badge">Fictional demo</span>}</div>
            </div>
            <div className="tools">
              <CompanySelect companies={companies} value={selected} onChange={setSelected}/>
              <button className="secondary" onClick={downloadResearch}
                disabled={!detail || detail.company.id !== selected || exporting}>
                <FileDown size={16}/> {exporting ? 'Preparing PDF…' : 'Download PDF'}</button>
            </div>
          </section>
          {!current.is_demo && domestic && detail?.company.id === selected &&
            <Coverage key={current.id + '-' + revision} company={current} history={history}
              refresh={() => setRevision(n => n + 1)} upload={() => setModal('filing')}/>}
          {detail?.company.id === selected && history.length > 0 ? <>
            <Kpis history={history} currency={current.currency}/>
            <div className="analysis-grid">
              <React.Suspense fallback={<div className="chart-area" role="status">Loading trends…</div>}>
                <TrendChart history={history} currency={current.currency}/>
              </React.Suspense>
              <Ratios latest={history[history.length - 1]}/></div>
            <Statements history={history} currency={current.currency}/>
          </> : detail?.company.id === selected ? <div className="empty-state"><FileSpreadsheet size={28}/><h2>No annual data yet</h2>
            <p>Import an Excel or CSV statement, or look up an SEC filing.</p>
            <button className="primary" onClick={() => { setTarget(selected); setModal('import'); }}><Upload size={16}/> Excel or CSV</button>
            <button className="secondary" onClick={() => { setTarget(selected); setModal('sec'); }}>SEC filings</button>
            {domestic && <button className="secondary" onClick={() => setModal('filing')}><FileCode2 size={16}/> Import XBRL</button>}</div>
            : error ? null : <div className="notice">Loading financial history…</div>}
          {!current.is_demo && domestic && detail?.company.id === selected &&
            <React.Suspense fallback={null}><MarketHistory company={current} key={current.id}/></React.Suspense>}
        </>}
        {view === 'overview' && !current && !loading && !error && <div className="empty-state">
          <Building2 size={28}/><h2>Start your research</h2><button className="primary" onClick={() => setModal('company')}>Add company</button></div>}
        {view === 'compare' && <div className="page-heading"><h1>Compare companies</h1>
          <button className="primary" onClick={() => setModal('company')}><Plus size={16}/> Add company</button></div>}
        {view === 'compare' && !loading && <Comparison companies={companies} first={selected} second={second}
          setFirst={setSelected} setSecond={setSecond}/>}
    </main>
    {modal === 'company' && <AddCompany companies={companies} upload={kind => { setTarget(null); setModal(kind); }}
      close={() => setModal(null)} onDone={done}/>}
    {(modal === 'import' || modal === 'sec') && <ImportStatements key={modal} mode={modal}
      companies={companies} selected={target} close={() => setModal(null)} done={id => done(id, false)}/>}
    {modal === 'filing' && <FilingDialog companies={companies} selected={selected}
      close={() => setModal(null)} onDone={id => {
        setModal(null); setSelected(id); setRevision(n => n + 1); setView('overview');
        setMessage('Filing saved successfully.');
      }}/>}
    {deleting && <DeleteCompanyDialog company={deleting} close={() => setDeleting(null)} deleted={() => {
      setDeleting(null); setRevision(n => n + 1); setView('home');
      if (selected === deleting.id) setSelected(null);
      if (second === deleting.id) setSecond(null);
      setMessage('Company and its financial records were deleted.');
    }}/>}
    {message && <div className="toast" role="status"><Check size={17}/>{message}</div>}
  </div>;
}

function AuthGate() {
  const [welcome, setWelcome] = useState(() => !window.location.hash);
  const [state, setState] = useState<'checking' | 'signed-out' | 'signed-in'>('checking');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    api('/auth/session').then(() => { if (active) setState('signed-in'); })
      .catch(() => { if (active) setState('signed-out'); });
    const route = () => { setWelcome(!window.location.hash); setError(''); };
    window.addEventListener('hashchange', route);
    const expired = () => { setState('signed-out'); setError('Your session expired. Sign in again.'); };
    window.addEventListener('equitylab-session-expired', expired);
    return () => {
      active = false;
      window.removeEventListener('hashchange', route);
      window.removeEventListener('equitylab-session-expired', expired);
    };
  }, []);
  async function login(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    setError(''); setBusy(true);
    try {
      await api('/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(Object.fromEntries(form)) });
      setState('signed-in');
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  async function logout() {
    try {
      await api('/auth/logout', { method: 'POST' });
      window.history.replaceState(null, '', window.location.pathname + window.location.search);
      setWelcome(true); setState('signed-out'); setError('');
    } catch { setError('Sign out failed. Please retry.'); }
  }
  if (welcome) return <Entry welcome/>;
  if (state === 'signed-in') return <><App onLogout={logout}/>
    {error && <div className="toast" role="alert">{error}</div>}</>;
  return <Entry welcome={false}>
    <a href="#" className="back"><ArrowLeft size={16}/> Back</a>
    {state === 'checking' ? <p role="status">Checking your session…</p> : <>
      <h1>Sign in</h1>
      <form onSubmit={login}>
        <label>Username<input name="username" autoComplete="username" required maxLength={120} autoFocus/></label>
        <label>Password<input type="password" name="password" autoComplete="current-password" required maxLength={256}/></label>
        {error && <div className="notice error" role="alert">{error}</div>}
        <button className="continue" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}<Forward/></button>
      </form>
    </>}
  </Entry>;
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><AuthGate/></React.StrictMode>);
