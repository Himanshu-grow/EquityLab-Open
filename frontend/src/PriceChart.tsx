import { useState } from 'react';
import {
  Bar, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis
} from 'recharts';

export type Candle = {
  day: string; timestamp: number; open: number; high: number; low: number; close: number; volume: number;
};
const axis = new Intl.NumberFormat('en-IN', { notation: 'compact', maximumFractionDigits: 1 });
const price = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 6 });
const fields = ['open', 'high', 'low', 'close', 'volume'] as const;

function values(row: Candle) {
  return fields.map(k => k === 'volume' ? row.volume.toLocaleString('en-IN') : '₹' + price.format(row[k]));
}

// Separate disjoint histories without inventing candles or assuming a holiday calendar.
function chartPoints(rows: Candle[]) {
  const points: (Candle | { day: string; close: null; volume: null })[] = [];
  for (let i = 0; i < rows.length; i++) {
    if (i) {
      const next = new Date(rows[i - 1].day);
      do { next.setUTCDate(next.getUTCDate() + 1); }
      while (next.getUTCDay() === 0 || next.getUTCDay() === 6);
      const missing = next.toISOString().slice(0, 10);
      if (missing < rows[i].day) points.push({ day: missing, close: null, volume: null });
    }
    points.push(rows[i]);
  }
  return points;
}

export default function PriceChart({ rows }: { rows: Candle[] }) {
  const [days, setDays] = useState(90);
  const [table, setTable] = useState(false);
  const cutoff = Date.parse(rows.at(-1)!.day) - days * 86400000;
  const data = days ? rows.filter(r => Date.parse(r.day) > cutoff) : rows;
  return <>
    <div className="panel-heading">
      <div className="legend">
        <span><i className="legend-line"/>Close · ₹</span>
        <span><i className="legend-bar"/>Volume · shares</span>
      </div>
      <div className="segments">{[30, 90, 365, 0].map(n =>
        <button key={n} aria-pressed={n === days} className={n === days ? 'active' : ''}
          onClick={() => setDays(n)}>{n ? n + 'D' : 'All'}</button>)}</div>
    </div>
    <div className="chart-area">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={chartPoints(data)} accessibilityLayer margin={{ top: 14, bottom: 5 }}>
          <CartesianGrid stroke="#2b2b2f" vertical={false}/>
          <XAxis dataKey="day" minTickGap={28}
            tick={{ fill: '#a0a0aa', fontSize: 11 }} axisLine={false} tickLine={false}/>
          <YAxis yAxisId="price" width={48} tickFormatter={v => axis.format(v)} domain={['auto', 'auto']}
            tick={{ fill: '#efbb8b', fontSize: 11 }} tickLine={false} axisLine={false}/>
          <YAxis yAxisId="shares" width={48} orientation="right" tickFormatter={v => axis.format(v)}
            tick={{ fill: '#b3c8e5', fontSize: 11 }} tickLine={false} axisLine={false}/>
          <Tooltip cursor={{ fill: '#ffffff08' }} isAnimationActive={false} content={({ payload }) => {
            const row: Candle | undefined = payload?.[0]?.payload;
            return row?.close != null ? <div className="price-tip" role="status"><strong>{row.day} IST</strong>
              {values(row).map((value, i) => <div key={i}>{fields[i]} <span>{value}</span></div>)}
            </div> : null;
          }}/>
          <Bar dataKey="volume" yAxisId="shares" name="Volume" fill="#98adcb" fillOpacity={0.48}
            maxBarSize={18} isAnimationActive={false}/>
          <Line dataKey="close" yAxisId="price" name="Close" stroke="#efbb8b" strokeWidth={2}
            dot={data.length <= 10 ? { r: 2 } : false} connectNulls={false} isAnimationActive={false}/>
        </ComposedChart>
      </ResponsiveContainer>
    </div>
    <details onToggle={e => setTable(e.currentTarget.open)}>
      <summary>Daily prices · {data.length} recorded sessions · IST</summary>
      {table && <div className="table-scroll" tabIndex={0}>
        <table aria-label="Daily prices in rupees and share volume"><thead><tr>
          <th>Date · IST</th><th>Open</th><th>High</th><th>Low</th><th>Close</th><th>Shares</th>
        </tr></thead><tbody>{data.map(r => <tr key={r.day}>
          <th scope="row">{r.day}</th>{values(r).map((v, i) => <td key={i}>{v}</td>)}
        </tr>)}</tbody></table>
      </div>}
    </details>
  </>;
}
