import { useEffect, useState } from 'react';
import { ArrowUpRight, FileCode2, RefreshCw } from 'lucide-react';
import { api } from './api';
import type { Company, Financial } from './types';
import './discovery.css';

type Issuer = Pick<Company, 'symbol' | 'name' | 'sector'> & {
  bse: string; isin: string; years: number[]; note?: string;
};
type Result = { year: number; status: string; error?: string; source_url: string; provider: string };
type Link = { company_id: number; checked_at: string; results: Result[] };
type State = { issuer: Issuer | null; link: Link | null };

function sync({ symbol, bse, isin }: Issuer, company_id?: number) {
  return api<Link>('/issuers/sync', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ symbol, bse, isin, company_id })
  });
}

export function Matches({ query, companies, done, busy, setBusy, empty }: {
  query: string; companies: Company[]; done: (id: number) => void;
  busy: boolean; setBusy: (v: boolean) => void; empty?: React.ReactNode;
}) {
  const [response, setResponse] = useState<{ query: string; rows: Issuer[] }>();
  const [error, setError] = useState('');
  const [pending, setPending] = useState('');
  useEffect(() => {
    let active = true;
    setError('');
    const timer = window.setTimeout(() => {
      api<Issuer[]>('/issuers?q=' + encodeURIComponent(query))
        .then(rows => { if (active) setResponse({ query, rows }); })
        .catch(e => { if (active) setError(e.message); });
    }, 140);
    return () => { active = false; window.clearTimeout(timer); };
  }, [query]);

  async function add(row: Issuer, id?: number) {
    if (busy) return;
    setPending(row.symbol); setBusy(true); setError('');
    try {
      const saved = await sync(row, id);
      done(saved.company_id);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); setPending(''); }
  }

  const rows = response?.query === query ? response.rows : undefined;
  return <div className="issuer-list" aria-busy={busy}>
    {error && <div className="notice error" role="alert">{error}</div>}
    {!rows && !error && <span role="status">Searching filings…</span>}
    {rows && !rows.length && empty}
    {!!rows?.length && <>
      <p>Audited consolidated filings · {rows.length} {rows.length === 1 ? 'match' : 'matches'}</p>
      {rows.map(row => {
        const existing = companies.find(c => c.symbol === row.symbol);
        return <button type="button" className="issuer-match" key={row.isin} disabled={busy || !!existing?.is_demo}
          onClick={() => add(row, existing?.id)}>
          <span><strong>{row.name}</strong>
            {existing && existing.name !== row.name && <small>Link to {existing.name}</small>}
            <small>NSE {row.symbol} · BSE {row.bse} · {row.isin}</small>
            <small>FY {row.years.join(' · ')}</small>
          </span>
          <span>{pending === row.symbol ? 'Syncing…' : existing ? 'Sync missing years' : 'Add & sync'}<ArrowUpRight size={15}/></span>
        </button>;
      })}
    </>}
  </div>;
}

export function Coverage({ company, history, refresh, upload }: {
  company: Company; history: Financial[]; refresh: () => void; upload: () => void;
}) {
  const [state, setState] = useState<State>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    api<State>('/companies/' + company.id + '/fundamentals')
      .then(r => { if (active) setState(r); })
      .catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [company.id]);
  async function run(issuer: Issuer) {
    setBusy(true); setError('');
    try {
      await sync(issuer, company.id);
      refresh();
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  const { issuer, link } = state ?? {};
  const years = new Set(history.map(h => h.financial_year));
  const available = issuer?.years.filter(y => years.has(y)).length;
  return <section className="filing-coverage" aria-label="Filing coverage">
    {issuer && <>
      <div className="panel-heading">
        <div><strong>{available} of {issuer.years.length} indexed years on file</strong>
          <p>{issuer.name} · NSE {issuer.symbol} · BSE {issuer.bse} · {issuer.isin}</p></div>
        <div className="tools">
          <button className="secondary" disabled={busy} onClick={() => run(issuer)}>
            <RefreshCw size={15}/>{busy ? 'Syncing…' : link ? 'Sync missing years' : 'Link & sync'}</button>
          <button className="text-link" onClick={upload} disabled={busy}><FileCode2 size={15}/>Upload XBRL</button>
        </div>
      </div>
      <p>Indexed FY {issuer.years.join(' · ')}. Existing records stay unchanged. A dash means unavailable.</p>
      {issuer.sector === 'Banking' && <p>Bank total income is excluded from operating revenue. Equity uses capital plus reserves and surplus.</p>}
      {issuer.note && <p>{issuer.note}</p>}
      {link && <p>Checked {new Date(link.checked_at).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata' })} IST</p>}
      {link?.results.map(r => r.error && !years.has(r.year) ?
        <p className="negative" key={r.year} role="alert">FY {r.year} · {r.error} <a className="text-link" href={r.source_url} target="_blank" rel="noreferrer">Source</a></p> :
        r.status === 'preserved' && <p key={r.year}>FY {r.year} · Saved figures retained. <a className="text-link" href={r.source_url} target="_blank" rel="noreferrer">Compare filing</a></p>)}
    </>}
    {state && !issuer && <p>Automatic filing coverage is unavailable for {company.symbol}.{' '}
      <button className="text-link" onClick={upload}>Upload official XBRL</button></p>}
    {error && <div role="alert" className="notice error">{error}</div>}
  </section>;
}
