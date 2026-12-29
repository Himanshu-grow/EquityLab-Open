import { useState } from 'react';
import {
  Bar, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis
} from 'recharts';
import { annualSeries } from './annualSeries';
import type { Financial } from './types';
import { moneyUnit, money } from './api';

const axisNumber = new Intl.NumberFormat('en-IN', { notation: 'compact', maximumFractionDigits: 1 });
function tickNumber(value: number) {
  return Math.abs(value) >= 100000 ? axisNumber.format(value) : value.toLocaleString('en-IN');
}

export default function TrendChart({ history, currency }: { history: Financial[]; currency: string }) {
  const axis = currency === 'INR' ? tickNumber : (v: number) => v.toLocaleString('en-US');
  const [range, setRange] = useState(5);
  const motion = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const lastYear = history.at(-1)?.financial_year ?? 0;
  const data = annualSeries(history).filter(row => !range || (row.financial_year ?? 0) > lastYear - range);
  return <section className="panel chart-panel">
    <div className="panel-heading"><h2>Financial trends</h2>
      <div className="segments">{[3, 5, 0].map(n => <button key={n} aria-pressed={range === n} className={range === n ? 'active' : ''}
        onClick={() => setRange(n)}>{n ? n + 'Y' : 'All'}</button>)}</div></div>
    <div className="legend"><span><i className="legend-bar"/>Revenue</span><span><i className="legend-line"/>Net profit</span><small>{moneyUnit(currency)}</small></div>
    <div className="chart-area">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data} margin={{ top: 12, right: 8, bottom: 0, left: 0 }}>
          <defs>
            <linearGradient id="revenue-light" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0" stopColor="#c0d1e8"/>
              <stop offset="1" stopColor="#66778f"/>
            </linearGradient>
          </defs>
          <CartesianGrid stroke="#2b2b2f" vertical={false}/>
          <XAxis dataKey="financial_year" tickFormatter={v => 'FY' + String(v).slice(-2)}
            axisLine={false} tickLine={false} tick={{ fill: '#969ba6', fontSize: 12 }} dy={8}/>
          <YAxis yAxisId="left" tickFormatter={axis} width={56}
            axisLine={false} tickLine={false} tick={{ fill: '#969ba6', fontSize: 11 }}/>
          <YAxis yAxisId="right" orientation="right" width={52} axisLine={false} tickLine={false}
            tickFormatter={axis} tick={{ fill: '#cba589', fontSize: 10 }}/>
          <Tooltip separator="  " itemStyle={{ color: '#dddfe6' }} cursor={{ fill: '#ffffff06' }} labelStyle={{ color: '#d7d7db' }} formatter={(v: number, name: string) => [money(currency, v), name]}
            labelFormatter={v => 'FY ' + v} contentStyle={{ borderRadius: 10, border: '1px solid #393a40', background: '#17181d', fontSize: 12 }}/>
          <Bar isAnimationActive={motion} animationDuration={420} yAxisId="left" dataKey="revenue"
            name="Revenue" fill="url(#revenue-light)" radius={[3, 3, 0, 0]} maxBarSize={42}/>
          <Line isAnimationActive={motion} animationDuration={520} yAxisId="right" type="monotone" dataKey="net_profit" name="Net profit" stroke="#efbb8b"
            strokeWidth={2} dot={{ r: 3.5, fill: '#efbb8b', stroke: '#17181b', strokeWidth: 1.5 }} connectNulls={false}/>
        </ComposedChart>
      </ResponsiveContainer>
    </div>
    <div className="chart-foot">Revenue on the left axis · Net profit on the right</div>
  </section>;
}
