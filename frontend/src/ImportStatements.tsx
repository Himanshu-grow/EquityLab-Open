import { useEffect, useState } from 'react';
import { FileSpreadsheet, Search, X } from 'lucide-react';
import { api, moneyUnit } from './api';
import { ModalFrame } from './ModalFrame';
import type { Company } from './types';
import './statements.css';

const labels: Record<string, string> = {
  revenue: 'Revenue', operating_profit: 'Operating profit', net_profit: 'Net profit',
  shareholders_equity: 'Shareholders’ equity', total_assets: 'Total assets',
  operating_cash_flow: 'Operating cash flow', cash_and_equivalents: 'Cash and equivalents',
  capital_expenditure: 'Capital expenditure', borrowings: 'Borrowings', total_debt: 'Total debt',
  lease_liabilities: 'Lease liabilities', debt_securities: 'Debt securities', market_capitalization: 'Market capitalization'
};
type Listing = { name: string; symbol: string; exchange: string; cik: string };
type PreviewRow = {
  financial_year: number; values: Record<string, number>; facts_used: Record<string, string>;
  existing?: Record<string, number | null>; period_end: string; source_url: string; form?: string;
};
type Preview = {
  company: string; symbol?: string; sector?: string; currency: string; exchange?: string;
  scale: string; scope: string; rows: PreviewRow[]; unmapped: string[]; warnings: string[]; token?: string;
};
const number = (v?: number | null) => v == null ? '—' : v.toLocaleString('en-US', {maximumFractionDigits: 8});

export function CompanyFields({ preview }: { preview?: Preview }) {
  return <div className="listing-fields">
    <label>Company name<input name="name" required maxLength={120} defaultValue={preview?.company} placeholder="Company or legal name"/></label>
    <label>Sector<input name="sector" required maxLength={80} defaultValue={preview?.sector?.slice(0, 80)} placeholder="e.g. Technology"/></label>
    <label>Stock symbol<input name="symbol" required maxLength={24} readOnly={!!preview?.symbol}
      defaultValue={preview?.symbol} placeholder="e.g. NVDA"/></label>
    <label>Exchange or market<input name="exchange" required maxLength={16} readOnly={!!preview?.exchange}
      defaultValue={preview?.exchange ?? (preview && preview.currency !== 'INR' ? '' : 'IN')} placeholder="NASDAQ, LSE, PRIVATE…"/></label>
    <label>Currency<input name="currency" required maxLength={3} minLength={3} readOnly={!!preview}
      defaultValue={preview?.currency ?? 'INR'} placeholder="ISO code"/></label>
    <small>Use IN for India. Other listings use ticker@market. Amounts stay in the reporting currency.</small>
  </div>;
}

export function ImportStatements({ mode, companies, selected, close, done }: {
  mode: 'import' | 'sec'; companies: Company[]; selected: number | null; close: () => void; done: (id: number) => void;
}) {
  const sec = mode === 'sec';
  const available = companies.filter(c => !c.is_demo);
  const [cid, setCid] = useState(available.find(c => c.id === selected)?.id ?? 0);
  const current = available.find(c => c.id === cid);
  const [file, setFile] = useState<File>();
  const [currency, setCurrency] = useState('');
  const [scale, setScale] = useState('');
  const [maps, setMaps] = useState<Record<string, string>>({});
  const [query, setQuery] = useState(current?.symbol.split('@')[0] ?? '');
  const [results, setResults] = useState<Listing[]>([]);
  const [enabled, setEnabled] = useState<boolean>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [preview, setPreview] = useState<Preview>();
  const [years, setYears] = useState<number[]>([]);
  const [replace, setReplace] = useState(false);
  const [reviewed, setReviewed] = useState(false);
  const rows = preview?.rows || [];
  const ready = !!preview?.token;
  const conflicts = rows.filter(r => r.existing && years.includes(r.financial_year));
  const changed = () => { setReviewed(false); setReplace(false); };
  const reset = () => { setPreview(undefined); setError(''); changed(); };

  useEffect(() => {
    if (!sec || ready) return;
    let active = true;
    const timer = window.setTimeout(() => {
      api<{enabled: boolean; issuers: Listing[]}>('/sec/issuers?q=' + encodeURIComponent(query))
        .then(r => { if (active) { setEnabled(r.enabled); setResults(r.issuers); } })
        .catch(e => { if (active) setError(e.message); });
    }, 400);
    return () => { active = false; window.clearTimeout(timer); };
  }, [query, sec, ready]);

  async function inspect(listing?: Listing) {
    if (busy) return;
    setError(''); setBusy(true); changed();
    try {
      let data: Preview;
      if (listing) {
        const { symbol, exchange, cik } = listing;
        data = await api<Preview>('/sec/preview', { method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({ symbol, exchange, cik, currency: current?.currency || currency, company_id: cid || null }) });
      } else {
        if (!file) throw new Error('Select an Excel or CSV file.');
        const form = new FormData();
        form.set('file', file);
        if (cid) form.set('company_id', String(cid));
        form.set('currency', current?.currency || currency);
        form.set('scale', scale);
        form.set('mappings', JSON.stringify(maps));
        data = await api<Preview>('/statements/preview', { method: 'POST', body: form });
      }
      setPreview(data);
      setYears(data.rows.filter(r => !r.existing).map(r => r.financial_year));
      if (!data.token) {
        if (data.currency) setCurrency(data.currency);
        if (data.scale) setScale(data.scale);
        setError(!data.scale || !data.currency ? 'Choose the missing currency or scale and preview again.' :
          'Map at least one financial figure and preview again.');
      }
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!ready || busy || !reviewed) return;
    setError(''); setBusy(true);
    const company = cid ? null : Object.fromEntries(new FormData(e.currentTarget));
    try {
      const saved = await api<{company_id: number}>('/statements/confirm', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ token: preview?.token, years, company, replace, confirm: reviewed })
      });
      done(saved.company_id);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  const unassigned = [...new Set([...(preview?.unmapped ?? []), ...Object.keys(maps)])];
  return <ModalFrame close={close} busy={busy} labelledBy="source-title"
    className={'statement-dialog' + (rows.length >= 4 ? ' wide-preview' : '')}>
    <div className="dialog-heading"><h2 id="source-title">{ready ? 'Review annual figures' : sec ? 'SEC filings' : 'Import Excel or CSV'}</h2>
      <button className="icon-button" aria-label="Close" disabled={busy} onClick={close}><X size={18}/></button></div>
    {!ready && <div className="source-form">
      <label>Destination<select value={cid} disabled={busy} onChange={e => { setCid(Number(e.target.value)); reset(); }}>
        <option value={0}>Create a new company</option>
        {available.map(c => <option key={c.id} value={c.id}>{c.symbol} · {c.name} · {c.currency}</option>)}
      </select></label>
      {!sec && <>
        <label className="file-chooser"><FileSpreadsheet size={19}/>{file?.name || 'Choose a statement'}
          <input aria-label="Statement file" type="file" disabled={busy} accept=".xlsx,.xls,.csv,.tsv" onChange={e => {
            setFile(e.target.files?.[0]); setMaps({}); setScale(''); setCurrency(''); reset();
          }}/></label>
        <p>Excel, CSV or TSV up to 5 MB. Years can run across columns or down rows. For formulas, save a recalculated copy first.</p>
      </>}
      <div className="listing-fields">
        <label>Reporting currency<input maxLength={3} disabled={!!current || busy} value={current?.currency || currency}
          onChange={e => { setCurrency(e.target.value.toUpperCase()); setError(''); }} placeholder="Auto · USD, INR, EUR…"/></label>
        {!sec && <label>File scale<select value={scale} disabled={busy} onChange={e => { setScale(e.target.value); setError(''); }}>
          <option value="">Detect from file</option>
          {['units', 'thousands', 'lakhs', 'millions', 'crores', 'billions'].map(s => <option key={s}>{s}</option>)}
        </select></label>}
      </div>
      {sec && <>
        {enabled === false ? <p>SEC access is off. Set SEC_USER_AGENT on the server with a contact email to enable it. File imports work independently.</p> :
          <label>Find a US reporting issuer<input type="search" disabled={busy} value={query} autoFocus maxLength={100}
            placeholder="Name, US ticker or CIK" onChange={e => { setQuery(e.target.value); setResults([]); setError(''); }}/></label>}
        <div className="issuer-list">{results.map(item => <button key={item.cik + item.symbol + item.exchange}
          type="button" className="issuer-match" disabled={busy} onClick={() => inspect(item)}>
          <span><strong>{item.name}</strong><small>{item.symbol} · {item.exchange} · CIK {item.cik}</small></span>
          <span><Search size={14}/>Preview</span></button>)}</div>
        {enabled && !!query && !results.length && !error && <p>No results yet. Try the US ticker.</p>}
        {busy && <p role="status">Reading annual filings…</p>}
      </>}
    </div>}
    {!sec && unassigned.length > 0 && <details className="map-fields" open={!ready}>
      <summary>{unassigned.length} additional labels · assign or skip</summary>
      {unassigned.map(label => <label key={label}>{label}
        <select disabled={busy} value={maps[label] ?? ''} onChange={e => {
          setMaps({...maps, [label]: e.target.value}); setPreview(p => p && {...p, token: undefined}); changed();
        }}><option value="">Skip</option>{Object.entries(labels).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select>
      </label>)}
    </details>}
    {preview && ready && <form onSubmit={save}>
      <div><strong>{preview.company || current?.name || file?.name}</strong>
        <p>{preview.scope} · {moneyUnit(preview.currency)}{sec ? ' · SEC EDGAR' :
          preview.scale === (preview.currency === 'INR' ? 'crores' : 'millions') ? '' : ' · Converted from ' + preview.scale}</p>
        {current && <p>Saving to {current.name} · {current.symbol}</p>}</div>
      <div className="table-scroll"><table className="statement-preview"><thead>
        <tr><th>Include year</th>{rows.map(r => <th key={r.financial_year}>
          <label className="checkbox"><input type="checkbox" checked={years.includes(r.financial_year)}
            onChange={e => { changed(); setYears(e.target.checked ? [...years, r.financial_year] : years.filter(y => y !== r.financial_year)); }}/>
            FY {r.financial_year}</label>
          {r.existing && <small>Already saved</small>}
          {r.source_url && <small><a href={r.source_url} target="_blank" rel="noreferrer">{r.form} · {r.period_end}</a></small>}
        </th>)}</tr></thead><tbody>
        {Object.entries(labels).filter(([k]) => rows.some(r => r.values[k] != null || r.existing?.[k] != null)).map(([k, label]) =>
          <tr key={k}><th scope="row">{label}</th>{rows.map(r => <td key={r.financial_year} title={r.facts_used[k]}>
            {number(r.values[k])}{r.existing?.[k] != null && <small>Saved {number(r.existing[k])}</small>}</td>)}</tr>)}
      </tbody></table></div>
      <p>Only selected years will be saved. A dash means unavailable.
        {rows.length > 1 && <span className="scroll-tip"> Scroll sideways for more years.</span>}</p>
      {!!preview.warnings.length && <div className="review-notes">{preview.warnings.map(w => <p key={w}>{w}</p>)}</div>}
      {!cid && <CompanyFields preview={preview}/>}
      {!!conflicts.length && <label className="checkbox"><input type="checkbox" checked={replace} onChange={e => setReplace(e.target.checked)}/>
        Replace entire saved years {conflicts.map(r => r.financial_year).join(', ')}. Missing values will clear old figures.</label>}
      <label className="checkbox"><input type="checkbox" checked={reviewed} onChange={e => setReviewed(e.target.checked)}/>
        I verified the company, annual periods, units and figures.</label>
      <div className="dialog-actions">
        <button type="button" className="secondary" disabled={busy} onClick={reset}>Back</button>
        <button className="primary" disabled={busy || !reviewed || !years.length || (!!conflicts.length && !replace)}>
          {busy ? 'Saving…' : 'Save ' + years.length + (years.length === 1 ? ' year' : ' years')}</button>
      </div>
    </form>}
    {error && <div className="notice error" role="alert">{error}</div>}
    {!ready && !sec && <div className="dialog-actions"><a className="text-link" href="/api/template">CSV template</a>
      <button type="button" className="primary" disabled={busy || !file} onClick={() => inspect()}>{busy ? 'Reading…' : 'Preview figures'}</button></div>}
  </ModalFrame>;
}
