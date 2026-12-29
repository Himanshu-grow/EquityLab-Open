import { useEffect, useRef, useState } from 'react';
import { RefreshCw, X } from 'lucide-react';
import { api } from './api';
import type { Company } from './types';
import { ModalFrame } from './ModalFrame';
import PriceChart, { type Candle } from './PriceChart';
import './market.css';

type Mapping = {
  exchange: string; symbol: string; instrument: string; trading_symbol: string; isin: string;
};
type Run = Mapping & {
  requested_from: string; requested_to: string; retrieved_at: string;
  inserted: number; updated: number; skipped: number; unavailable: number;
};
type History = { instrument?: string; series: Run[]; candles: Candle[] };
const india = 'Asia/Kolkata';
const time = new Intl.DateTimeFormat('en-IN', {
  timeZone: india, dateStyle: 'medium', timeStyle: 'short'
});
const day = 86400000;
const iso = (n: number) => new Date(n).toISOString().slice(0, 10);
const indiaDate = () => new Intl.DateTimeFormat('sv-SE', { timeZone: india }).format(new Date());

function SyncDialog({ company, saved, close, done }: {
  company: Company; saved?: Run; close: () => void; done: (result: Run) => void;
}) {
  const yesterday = iso(Date.parse(indiaDate()) - day);
  const [start, setStart] = useState(saved?.requested_from ?? iso(Date.parse(yesterday) - 364 * day));
  const [end, setEnd] = useState(yesterday);
  const [exchange, setExchange] = useState(saved?.exchange ?? 'NSE');
  const [symbol, setSymbol] = useState(saved?.symbol ?? company.symbol);
  const [choices, setChoices] = useState<Mapping[]>(saved ? [saved] : []);
  const [selected, setSelected] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const input = useRef<HTMLInputElement>(null);
  const mapping = choices[selected];

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (busy || !input.current || location.protocol !== 'https:') return;
    setBusy(true);
    setError('');
    try {
      const body = { company_symbol: company.symbol, symbol: symbol.trim(), exchange,
        ...(mapping && { instrument: mapping.instrument, isin: mapping.isin,
          trading_symbol: mapping.trading_symbol, confirm: true, start, end }) };
      const pending = api<Run | { choices: Mapping[] }>(
        '/companies/' + company.id + '/market/' + (mapping ? 'sync' : 'preview'), {
          method: 'POST', redirect: 'error', cache: 'no-store',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ...body, token: input.current.value.trim() })
        });
      input.current.value = '';
      const result = await pending;
      if ('choices' in result) {
        setChoices(result.choices);
        setSelected(0);
      } else done(result);
    } catch (err) {
      setError((err as Error).message);
    } finally { setBusy(false); }
  }

  return <ModalFrame close={close} busy={busy} labelledBy="market-title" className="filing-dialog market-dialog">
    <div className="dialog-heading">
      <h2 id="market-title">{mapping ? 'Review daily sync' : 'Find an instrument'}</h2>
      <button className="icon-button" aria-label="Close" onClick={close} disabled={busy}><X size={18}/></button>
    </div>
    {error && <div role="alert" className="notice error">{error}</div>}
    <form autoComplete="off" onSubmit={submit}>
      <p><strong>{company.name}</strong> · {company.symbol}</p>
      {mapping ? <>
        {choices.length > 1 && <label>Matching instruments
          <select value={selected} disabled={busy} onChange={e => setSelected(+e.target.value)}>
            {choices.map((item, i) => <option key={item.instrument} value={i}>
              {item.trading_symbol} · {item.instrument} · {item.isin}</option>)}
          </select></label>}
        <div className="market-map">
          <strong>{mapping.exchange} · {mapping.trading_symbol}</strong>
          <span>{mapping.instrument} · ISIN {mapping.isin}</span>
          <button className="text-link" type="button" disabled={busy} onClick={() => {
            if (input.current) input.current.value = '';
            setChoices([]); setError('');
          }}>Change instrument</button>
        </div>
      </> : <>
        <div className="filing-dates">
          <label>Exchange<select value={exchange} disabled={busy} onChange={e => setExchange(e.target.value)}>
            <option>NSE</option><option>BSE</option>
          </select></label>
          <label>Exchange symbol<input required maxLength={60} value={symbol} disabled={busy}
            onChange={e => setSymbol(e.target.value.toUpperCase())}/></label>
        </div>
        <p className="chart-foot">Use the exact trading or base symbol in the INDstocks equity master. Review the match before syncing.</p>
      </>}
      <div className="filing-dates">
        <label>From · IST<input type="date" required min="1990-01-01" max={end || yesterday}
          value={start} disabled={busy} onChange={e => setStart(e.target.value)}/></label>
        <label>Through · IST<input type="date" required min={start} max={yesterday}
          value={end} disabled={busy} onChange={e => setEnd(e.target.value)}/></label>
      </div>
      {mapping && <label className="market-confirm" key={mapping.instrument}>
        <input type="checkbox" required disabled={busy}/>
        I verified this instrument for {company.symbol}. Update matching prices and keep all other history.
      </label>}
      <label>INDstocks access token
        <input ref={input} type="password" required disabled={busy} maxLength={8192}
          autoComplete="off" spellCheck={false} placeholder="Paste privately"/>
      </label>
      <p className="chart-foot">{mapping ? 'Paste your token for this sync.' : 'Paste once for lookup and again to confirm.'}
        {' '}Cleared after each request. Tokens expire at 07:00 IST the next day. Generate a fresh token after expiry.</p>
      <div className="dialog-actions">
        <button className="secondary" type="button" disabled={busy} onClick={close}>Cancel</button>
        <button className="primary" disabled={busy}>{busy ? (mapping ? 'Syncing…' : 'Checking…') :
          mapping ? 'Confirm sync' : 'Preview match'}</button>
      </div>
    </form>
  </ModalFrame>;
}

function Gaps({ rows, run }: { rows: Candle[]; run: Run }) {
  const gaps: string[] = [];
  let next = Math.min(Date.parse(run.requested_from), Date.parse(rows[0]?.day ?? run.requested_from));
  const end = Math.max(Date.parse(run.requested_to), Date.parse(rows.at(-1)?.day ?? run.requested_to));
  const gap = (last: number) => gaps.push(iso(next) + (last > next ? ' to ' + iso(last) : ''));
  for (const row of rows) {
    const t = Date.parse(row.day);
    if (t < next || t > end) continue;
    if (next < t) gap(t - day);
    next = t + day;
  }
  if (next <= end) gap(end);
  return gaps.length ? <details className="market-gaps">
    <summary>Dates without prices across coverage and the last request</summary>
    <p>Includes weekends, holidays and any dates you haven't requested.</p>
    <p>{gaps.join(' · ')}</p>
  </details> : null;
}

export default function MarketHistory({ company }: { company: Company }) {
  const [data, setData] = useState<History>();
  const [error, setError] = useState('');
  const [dialog, setDialog] = useState(false);
  const [request, setRequest] = useState({ instrument: '' });
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    setLoading(true);
    setError('');
    const query = request.instrument ? '?instrument=' + encodeURIComponent(request.instrument) : '';
    api<History>('/companies/' + company.id + '/market' + query)
      .then(r => { if (active) setData(r); })
      .catch(e => { if (active) setError(e.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [company.id, request]);
  const run = data?.series.find(item => item.instrument === data.instrument);
  const rows = data?.candles ?? [];
  const secure = location.protocol === 'https:';
  return <section className="market" aria-labelledby="market-heading">
    <div className="panel-heading">
      <h2 id="market-heading">Market history</h2>
      <div className="tools">
        {data && data.series.length > 1 && <select aria-label="Stored instrument" value={data.instrument}
          onChange={e => setRequest({ instrument: e.target.value })} disabled={loading}>
          {data.series.map(s => <option key={s.instrument}>{s.instrument}</option>)}
        </select>}
        <button className="secondary" disabled={!secure || loading || !!error} onClick={() => setDialog(true)}>
          <RefreshCw size={15}/> Sync prices
        </button>
      </div>
    </div>
    {error ? <div className="notice error" role="alert">{error}
      <button className="text-link" onClick={() => setRequest({ ...request })}>Retry</button></div> :
      loading ? <p role="status">Loading prices…</p> : !run ?
        <p>INDstocks · No daily prices yet. Review the exchange and instrument to start.</p> : <>
        <p>INDstocks · {run.instrument} · {run.trading_symbol}
          {rows.length > 0 && <> · Coverage {rows[0].day} to {rows.at(-1)!.day}</>}
          {' '}· Last sync {time.format(new Date(run.retrieved_at))} IST</p>
        {rows.length ? <PriceChart key={run.instrument} rows={rows}/> : <p>No prices returned for this range.</p>}
        <p role="status">{run.requested_from} to {run.requested_to} · {run.inserted} inserted · {run.updated} updated
          {' '}· {run.skipped} unchanged · {run.unavailable} calendar days unavailable (includes market closures)</p>
        <Gaps rows={rows} run={run}/>
      </>}
    {!secure && <p>Open EquityLab over HTTPS to sync prices.</p>}
    {dialog && <SyncDialog company={company} saved={run} close={() => setDialog(false)}
      done={r => { setDialog(false); setRequest({ instrument: r.instrument }); }}/>}
  </section>;
}
