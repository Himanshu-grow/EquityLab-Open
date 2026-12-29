import { useState } from 'react';
import { ArrowDownToLine, ArrowUpRight, FileCode2, FileSpreadsheet, Plus, Search, Trash2 } from 'lucide-react';
import type { Company } from './types';
import { api } from './api';
import { ModalFrame } from './ModalFrame';
import { Matches } from './Discovery';
import type { ImportKind } from './WorkspaceBar';

export function HomeWorkspace({ companies, add, open, remove, library, onImport, synced }: {
  synced: (id: number) => void;
  companies: Company[]; add: () => void; open: (id: number) => void; remove: (c: Company) => void;
  library: boolean; onImport: (id: number, action: ImportKind) => void;
}) {
  const [search, setSearch] = useState('');
  const [busy, setBusy] = useState(false);
  const query = search.trim().toLowerCase();
  const filtered = companies.filter(c => [c.name, c.symbol, c.sector].some(
    text => text.toLowerCase().includes(query)));
  const real = companies.filter(c => !c.is_demo);
  const withData = real.filter(c => c.latest_year != null).length;
  const sectors = new Set(real.map(c => c.sector)).size;

  return <section className={'collection' + (library ? ' library' : '')}>
    <div className="page-heading">
      <div>
        <h1>{library ? 'Data library' : 'Companies'}</h1>
        {library ? <a className="text-link" href="/api/template"><ArrowDownToLine size={14}/>Download CSV template</a> :
          !!real.length && <p className="summary">{real.length} {real.length === 1 ? 'company' : 'companies'}
            <i/>{sectors} {sectors === 1 ? 'sector' : 'sectors'}<i/>{withData} with annual data</p>}
      </div>
      <div className="tools">
        <label className="search-field"><Search size={16}/>
          <input type="search" value={search} onChange={e => setSearch(e.target.value)} maxLength={120}
            disabled={busy} placeholder={library ? 'Search companies' : 'Company, symbol or ISIN'} aria-label="Search companies"/></label>
        <button className="primary" onClick={add} disabled={busy}><Plus size={16}/> Add company</button>
      </div>
    </div>
    {!!query && !library && <Matches query={query} companies={companies} done={synced} busy={busy} setBusy={setBusy}
      empty={<p>No indexed Indian filings match. Add a company manually or use Import for Excel, CSV or SEC filings.</p>}/>}
    {!!filtered.length && <div className="company-list">
      <div className="company-row list-head" aria-hidden="true">
        <span>Company</span><span>Symbol</span><span>Sector</span><span>Latest year</span><span/>
      </div>
      {filtered.map(c => <div className="company-row" key={c.id}>
        <button className="company-open" onClick={() => open(c.id)}>
          <span className="monogram" aria-hidden="true">{c.name[0].toUpperCase()}</span>
          <span><strong>{c.name}</strong>
            <span className="mobile-meta">{c.symbol} · {c.sector} · {c.latest_year ? 'FY ' + c.latest_year : 'No data'}</span>
            {!!c.is_demo && <small className="demo-badge">Fictional demo</small>}
          </span>
        </button>
        <span className="ticker">{c.symbol}</span><span className="sector">{c.sector}</span>
        <span className="latest">{c.latest_year ? 'FY ' + c.latest_year : 'No data'}</span>
        <div className="row-actions">
          {library && !c.is_demo && <>
            <button className="icon-button" aria-label={'Import spreadsheet for ' + c.name} title="Import Excel or CSV"
              onClick={() => onImport(c.id, 'import')}><FileSpreadsheet size={16}/></button>
            {['IN', 'NSE', 'BSE'].includes(c.exchange) && <button className="icon-button" aria-label={'Import XBRL for ' + c.name} title="Import XBRL"
              onClick={() => onImport(c.id, 'filing')}><FileCode2 size={16}/></button>}
          </>}
          <button className="icon-button delete-action" aria-label={'Delete ' + c.name} title="Delete company"
            onClick={() => remove(c)}><Trash2 size={16}/></button>
          <button className="icon-button open-action" aria-label={'Open ' + c.name} title="Open research"
            onClick={() => open(c.id)}><ArrowUpRight size={18}/></button>
        </div>
      </div>)}
    </div>}
    {!filtered.length && (!query || library) && (query ? <div className="empty-state"><h2>No matching companies</h2>
      <button className="text-link" onClick={() => setSearch('')}>Clear search</button></div> :
      <div className="empty-state collection-empty">
        <h2>Your research starts here.</h2><p>Search for a company or browse indexed filings in Add company.</p>
      </div>)}
  </section>;
}

export function DeleteCompanyDialog({ company, close, deleted }: {
  company: Company; close: () => void; deleted: () => void;
}) {
  const [symbol, setSymbol] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (symbol !== company.symbol || busy) return;
    setBusy(true); setError('');
    try {
      await api('/companies/' + company.id, { method: 'DELETE', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ confirm_symbol: symbol }) });
      deleted();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  return <ModalFrame close={close} busy={busy} labelledBy="delete-title">
    <h2 id="delete-title">Delete {company.name}?</h2>
    <p className="delete-description">This permanently removes the company, annual financials, filing history and market prices.</p>
    <form onSubmit={submit}><label>Type {company.symbol} to confirm
      <input value={symbol} onChange={e => setSymbol(e.target.value)} autoFocus autoComplete="off"/></label>
      {error && <div className="notice error" role="alert">{error}</div>}
      <div className="dialog-actions"><button type="button" className="secondary" disabled={busy} onClick={close}>Cancel</button>
        <button className="danger" disabled={busy || symbol !== company.symbol}>{busy ? 'Deleting…' : 'Delete company'}</button></div>
    </form>
  </ModalFrame>;
}
