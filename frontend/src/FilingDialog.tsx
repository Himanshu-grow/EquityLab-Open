import { ModalFrame } from './ModalFrame';
import { useState } from 'react';
import { FileCode2, X } from 'lucide-react';
import { api, rupees } from './api';
import type { Company } from './types';

const fields = [
  ['revenue', 'Revenue'], ['net_profit', 'Net profit'], ['total_debt', 'Total debt'],
  ['borrowings', 'Borrowings'], ['debt_securities', 'Debt securities'],
  ['lease_liabilities', 'Lease liabilities'], ['shareholders_equity', 'Shareholders’ equity'],
  ['operating_cash_flow', 'Operating cash flow'], ['market_capitalization', 'Market capitalization']
] as const;
type Field = typeof fields[number][0];
interface Preview {
  token: string;
  filing: {
    financial_year: number; period_start: string; period_end: string; entity_identifier: string;
    provider: string; filing_date: string; warnings: string[]; values: Record<Field, number | null>;
  };
  existing: (Record<Field, number | null> & { financial_year: number }) | null;
  previous_source: { provider: string; filing_date: string; period_end: string } | null;
}

export function FilingDialog({ companies, selected, close, onDone }: {
  companies: Company[]; selected: number | null; close: () => void; onDone: (id: number) => void;
}) {
  const available = companies.filter(c => !c.is_demo && c.currency === 'INR' && ['IN', 'NSE', 'BSE'].includes(c.exchange));
  const [company, setCompany] = useState(available.find(c => c.id === selected)?.id ?? available[0]?.id ?? 0);
  const [mode, setMode] = useState<'upload' | 'link'>('upload');
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [replace, setReplace] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function inspect(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault(); setError('');
    if (!company || (mode === 'upload' && !file)) { setError('Select a company and filing file.'); return; }
    const data = new FormData(e.currentTarget);
    if (mode === 'upload' && file) data.set('file', file);
    setBusy(true);
    try { setPreview(await api<Preview>('/companies/' + company + '/filings/preview', { method: 'POST', body: data })); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  async function save() {
    if (!preview || !confirmed || (preview.existing && !replace)) return;
    setBusy(true); setError('');
    try {
      await api('/companies/' + company + '/filings/confirm', { method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ token: preview.token, confirm: confirmed, replace }) });
      onDone(company);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  return <ModalFrame close={close} busy={busy} labelledBy="filing-title" className="filing-dialog">
      <div className="dialog-heading">
        <h2 id="filing-title">{preview ? 'Review extracted figures' : 'Import XBRL filing'}</h2>
        <button className="icon-button" aria-label="Close" onClick={close} disabled={busy}><X size={19}/></button></div>
      {error && <div className="notice error" role="alert">{error}</div>}
      {!preview ? <form onSubmit={inspect}>
        <p className="chart-foot">Use an annual consolidated filing. Verify the exchange source and dates before previewing.</p>
        <label>Company<select disabled={busy} value={company} onChange={e => setCompany(Number(e.target.value))} required>
          {!available.length && <option value={0}>Add a company first</option>}
          {available.map(c => <option key={c.id} value={c.id}>{c.symbol} · {c.name}</option>)}
        </select></label>
        <label>Exchange<select name="provider"><option>NSE</option><option>BSE</option></select></label>
        <label>Source URL<input name="source_url" type="url" required placeholder="https://www.nseindia.com/…"/></label>
        <div className="filing-dates">
          <label>Period end<input name="period_end" type="date" required/></label>
          <label>Filing date<input name="filing_date" type="date" required/></label>
        </div>
        <label>Input method<select value={mode} onChange={e => setMode(e.target.value as 'upload' | 'link')}>
          <option value="upload">Upload XML or XHTML</option><option value="link">Retrieve public file link</option>
        </select></label>
        {mode === 'upload' && <label>Filing file<input type="file" accept=".xml,.xhtml,.html,text/xml,application/xml"
          required onChange={e => setFile(e.target.files?.[0] ?? null)}/></label>}
        <div className="dialog-actions"><button className="secondary" type="button" onClick={close}>Cancel</button>
          <button className="primary" disabled={busy || !company}><FileCode2 size={16}/>{busy ? 'Parsing…' : 'Preview filing'}</button></div>
      </form> : <div className="filing-review">
        <p><strong>{companies.find(c => c.id === company)?.symbol}</strong> · {preview.filing.provider} ·
          {' '}{preview.filing.period_start} to {preview.filing.period_end}</p>
        <p>Entity identifier · {preview.filing.entity_identifier}</p>
        <p>Filed · {preview.filing.filing_date}</p>
        {preview.previous_source && <p>Existing source · {preview.previous_source.provider} ·
          {' '}{preview.previous_source.period_end} · Filed {preview.previous_source.filing_date}</p>}
        {preview.filing.warnings.length > 0 && <div className="notice"><ul>
          {preview.filing.warnings.map((w, i) => <li key={i}>{w.replaceAll('_', ' ').replace(/^./, first => first.toUpperCase())}</li>)}</ul></div>}
        <div className="table-scroll"><table><thead><tr><th>INR crore</th><th>Extracted</th>
          {preview.existing && <th>Existing</th>}</tr></thead><tbody>
          {fields.map(([key, label]) => <tr key={key}><th scope="row">{label}</th>
            <td>{rupees(preview.filing.values[key])}</td>
            {preview.existing && <td>{rupees(preview.existing[key])}</td>}</tr>)}
        </tbody></table></div>
        <label className="checkbox"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)}/>
          I verified the company, consolidated annual period and figures.</label>
        {preview.existing && <label className="checkbox"><input type="checkbox" checked={replace}
          onChange={e => setReplace(e.target.checked)}/> Replace the existing FY {preview.filing.financial_year} record.</label>}
        <div className="dialog-actions"><button className="secondary" disabled={busy} onClick={() => {
          setPreview(null); setConfirmed(false); setReplace(false); setError('');
        }}>Back</button><button className="primary" disabled={busy || !confirmed || (!!preview.existing && !replace)}
          onClick={save}>{busy ? 'Saving…' : 'Save reviewed filing'}</button></div>
      </div>}
    </ModalFrame>;
}
