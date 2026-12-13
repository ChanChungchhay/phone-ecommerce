import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactElement } from 'react';
import { ArrowDownRight, ArrowRight, ArrowUpRight, BarChart3, Minus, PackagePlus, PackageSearch, Truck, Wallet } from 'lucide-react';
import { Link } from 'react-router-dom';
import { has } from './access';
import { amount, api, listAll, type Order } from './api';
import { businessDateTime, StatusChip } from './customer-order';
import { useStore } from './store';
import { ErrorBox, TableScroll } from './ui';

type ReportRow = Record<string, string | number> & { period: string; channel: string; currency: string };
type StockRow = { id: number; sku: string; product: string; name: string; available: number; low_stock_threshold: number };
type Day = { date: string; online: number; pos: number };

/** Today's date in Cambodia, as YYYY-MM-DD. Reports are grouped by business day in Asia/Phnom_Penh. */
function businessToday() {
  const parts = new Intl.DateTimeFormat('en', { timeZone: 'Asia/Phnom_Penh', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts();
  return ['year', 'month', 'day'].map((type) => parts.find((part) => part.type === type)?.value).join('-');
}
function addDays(date: string, days: number) {
  const value = new Date(date + 'T00:00:00Z');
  value.setUTCDate(value.getUTCDate() + days);
  return value.toISOString().slice(0, 10);
}
const sum = (rows: ReportRow[], key: string) => rows.reduce((total, row) => total + Number(row[key] || 0), 0);

/** Clean axis ticks: steps of 1, 2 or 5 times a power of ten, never below one whole unit. */
function ticks(min: number, max: number) {
  const span = Math.max(max - min, 1);
  const rough = span / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = Math.max(1, [1, 2, 5, 10].map((factor) => factor * power).find((candidate) => candidate >= rough) ?? 10 * power);
  const low = Math.floor(min / step) * step;
  const high = Math.ceil(max / step) * step;
  const values: number[] = [];
  for (let value = low; value <= high + step / 2; value += step) values.push(Math.round(value * 100) / 100);
  return values;
}

export function Overview() {
  const { user, tr, lang } = useStore();
  const canReports = has(user, 'view_reports') && has(user, 'see_cost');
  const canOrders = has(user, 'view_orders') || has(user, 'fulfill_orders');
  const canStock = has(user, 'read_inventory');
  const [days, setDays] = useState(30);
  const [rows, setRows] = useState<ReportRow[]>([]);
  const [previous, setPrevious] = useState<ReportRow[]>([]);
  const [reportBusy, setReportBusy] = useState(canReports);
  const [reportError, setReportError] = useState('');
  const [orders, setOrders] = useState<{ results: Order[]; count?: number }>();
  const [ordersError, setOrdersError] = useState('');
  const [stock, setStock] = useState<StockRow[]>();
  const [stockError, setStockError] = useState('');
  const end = businessToday();
  const start = addDays(end, 1 - days);

  useEffect(() => {
    if (!canReports) return;
    const request = new AbortController();
    const query = (from: string, to: string) => api<{ rows: ReportRow[] }>('admin/reports/sales/?' + new URLSearchParams({ start: from, end: to, group: 'day' }), { signal: request.signal });
    setReportBusy(true); setReportError('');
    Promise.all([query(start, end), query(addDays(start, -days), addDays(start, -1))])
      .then(([current, before]) => { if (!request.signal.aborted) { setRows(current.rows); setPrevious(before.rows); } })
      .catch((error: Error) => { if (!request.signal.aborted) setReportError(error.message); })
      .finally(() => { if (!request.signal.aborted) setReportBusy(false); });
    return () => request.abort();
  }, [canReports, start, end, days]);
  useEffect(() => {
    if (!canOrders) return;
    const request = new AbortController();
    api<{ results: Order[]; count?: number }>('orders/', { signal: request.signal })
      .then((data) => { if (!request.signal.aborted) setOrders(data); })
      .catch((error: Error) => { if (!request.signal.aborted) setOrdersError(error.message); });
    return () => request.abort();
  }, [canOrders]);
  useEffect(() => {
    if (!canStock) return;
    let active = true;
    listAll<StockRow>('admin/inventory/')
      .then((data) => { if (active) setStock(data); })
      .catch((error: Error) => { if (active) setStockError(error.message); });
    return () => { active = false; };
  }, [canStock]);

  // KPIs use one currency so totals never mix dollars and riel; other currencies are noted below.
  const currencies = [...new Set(rows.map((row) => row.currency))];
  const currency = currencies.includes('USD') || !currencies.length ? 'USD' : currencies[0];
  const current = rows.filter((row) => row.currency === currency);
  const before = previous.filter((row) => row.currency === currency);
  const net = sum(current, 'net_sales'), profit = sum(current, 'gross_profit'), units = sum(current, 'quantity');
  const others = currencies.filter((code) => code !== currency);
  const series = useMemo(() => {
    const list: Day[] = [];
    for (let date = start; date <= end; date = addDays(date, 1)) {
      const day = current.filter((row) => String(row.period).slice(0, 10) === date);
      list.push({ date, online: sum(day.filter((row) => row.channel !== 'POS'), 'net_sales'), pos: sum(day.filter((row) => row.channel === 'POS'), 'net_sales') });
    }
    return list;
  }, [current, start, end]);
  const low = (stock ?? []).filter((row) => row.available <= row.low_stock_threshold).sort((a, b) => a.available - b.available);
  const count = (value: number) => new Intl.NumberFormat(lang === 'km' ? 'km-KH' : 'en-US').format(value);
  const ranges = [7, 30, 90];

  return <div className="stack dashboard">
    <div className="quick-actions" role="group" aria-label={tr('Quick actions', 'សកម្មភាពរហ័ស')}>
      {has(user, 'create_pos', ['MANAGER', 'CASHIER']) && <Link className="quick-action" to="/pos"><Wallet size={18} />{tr('New sale', 'ការលក់ថ្មី')}</Link>}
      {has(user, 'manage_catalog') && <Link className="quick-action" to="/admin?tab=catalog"><PackagePlus size={18} />{tr('Products', 'ផលិតផល')}</Link>}
      {has(user, 'receive_purchase') && <Link className="quick-action" to="/admin?tab=purchases"><Truck size={18} />{tr('Receive stock', 'ទទួលស្តុក')}</Link>}
      {canReports && <Link className="quick-action" to="/admin?tab=reports"><BarChart3 size={18} />{tr('Sales report', 'របាយការណ៍ការលក់')}</Link>}
    </div>

    {canReports && <section className="panel form-stack" aria-labelledby="sales-title">
      <div className="section-title">
        <h2 id="sales-title">{tr('Sales performance', 'លទ្ធផលការលក់')}</h2>
        <div className="chip-row" role="group" aria-label={tr('Date range', 'ចន្លោះកាលបរិច្ឆេទ')}>
          {ranges.map((value) => <button key={value} type="button" className="filter-chip" aria-pressed={days === value} onClick={() => setDays(value)}>{tr(`Last ${value} days`, `${value} ថ្ងៃចុងក្រោយ`)}</button>)}
        </div>
      </div>
      <p className="muted dashboard-scope">{businessDateTime(start, lang)} – {businessDateTime(end, lang)} · {tr('Cambodia time', 'ម៉ោងកម្ពុជា')} · {currency}</p>
      <ErrorBox>{reportError}</ErrorBox>
      <div className={'stat-grid' + (reportBusy ? ' is-loading' : '')} aria-busy={reportBusy}>
        <Stat label={tr('Net sales', 'ការលក់សុទ្ធ')} value={amount(net, currency, lang)} now={net} then={sum(before, 'net_sales')} days={days} hero />
        <Stat label={tr('Gross profit', 'ប្រាក់ចំណេញដុល')} value={amount(profit, currency, lang)} now={profit} then={sum(before, 'gross_profit')} days={days}
          note={net > 0 ? tr(`${Math.round((profit / net) * 100)}% margin`, `ចំណេញ ${Math.round((profit / net) * 100)}%`) : undefined} />
        <Stat label={tr('Units sold', 'ចំនួនលក់')} value={count(units)} now={units} then={sum(before, 'quantity')} days={days} />
      </div>
      {others.length > 0 && <p className="muted">{tr('Sales in ', 'ការលក់ជា ') + others.join(', ') + tr(' are in the sales report.', ' មាននៅក្នុងរបាយការណ៍ការលក់។')}</p>}
      <SalesChart series={series} currency={currency} busy={reportBusy} />
    </section>}

    <div className="dash-columns">
      {canOrders && <section className="panel form-stack" aria-labelledby="recent-orders-title">
        <div className="section-title"><h2 id="recent-orders-title">{tr('Recent orders', 'ការបញ្ជាទិញថ្មីៗ')}</h2><Link className="subtle-link" to="/admin?tab=orders">{tr('All orders', 'ការបញ្ជាទិញទាំងអស់')}<ArrowRight size={16} /></Link></div>
        {orders?.count !== undefined && <p className="muted">{tr(`${count(orders.count)} orders in total`, `ការបញ្ជាទិញសរុប ${count(orders.count)}`)}</p>}
        <ErrorBox>{ordersError}</ErrorBox>
        {!orders && !ordersError && <p role="status">{tr('Loading…', 'កំពុងផ្ទុក…')}</p>}
        {orders && !orders.results.length && <p className="muted">{tr('No orders yet.', 'មិនទាន់មានការបញ្ជាទិញ។')}</p>}
        {!!orders?.results.length && <ul className="row-list">{orders.results.slice(0, 6).map((order) => <li key={order.id}>
          <span className="row-list-main"><Link className="subtle-link" to={'/orders/' + order.id}>{order.number}</Link><small>{businessDateTime(order.created_at, lang)} · {(order.sales_channel || order.channel) === 'POS' ? tr('In store', 'ក្នុងហាង') : tr('Online', 'អនឡាញ')}</small></span>
          <StatusChip value={order.status} />
          <strong className="numeric">{amount(order.total, order.currency, lang)}</strong>
        </li>)}</ul>}
      </section>}
      {canStock && <section className="panel form-stack" aria-labelledby="low-stock-title">
        <div className="section-title"><h2 id="low-stock-title">{tr('Low stock', 'ស្តុកទាប')}</h2><Link className="subtle-link" to="/admin?tab=inventory">{tr('Inventory', 'ស្តុក')}<ArrowRight size={16} /></Link></div>
        <ErrorBox>{stockError}</ErrorBox>
        {!stock && !stockError && <p role="status">{tr('Loading…', 'កំពុងផ្ទុក…')}</p>}
        {stock && <p className="muted">{low.length ? tr(`${count(low.length)} SKUs at or below their reorder level`, `SKU ${count(low.length)} ស្ថិតនៅ ឬក្រោមកម្រិតបញ្ជាទិញ`) : tr('Every SKU is above its reorder level.', 'SKU ទាំងអស់លើសកម្រិតបញ្ជាទិញ។')}</p>}
        {low.length > 0 && <ul className="row-list">{low.slice(0, 6).map((row) => <li key={row.id}>
          <span className="row-list-main"><strong>{row.product || row.name}</strong><small>{row.sku}</small></span>
          <span className="status-chip" data-tone={row.available ? 'wait' : 'bad'}>{row.available ? tr('Low', 'ទាប') : tr('Out of stock', 'អស់ស្តុក')}</span>
          <span className="numeric">{tr(`${count(row.available)} of ${count(row.low_stock_threshold)}`, `${count(row.available)} / ${count(row.low_stock_threshold)}`)}</span>
        </li>)}</ul>}
        {stock && !low.length && <p className="dashboard-ok"><PackageSearch size={18} />{tr(`${count(stock.length)} SKUs tracked`, `តាមដាន SKU ${count(stock.length)}`)}</p>}
      </section>}
    </div>
  </div>;
}

function Stat({ label, value, now, then, days, note, hero = false }: { label: string; value: string; now: number; then: number; days: number; note?: string; hero?: boolean }) {
  const { tr } = useStore();
  const change = then !== 0 ? (now - then) / Math.abs(then) : undefined;
  const direction = change === undefined || Math.abs(change) < .005 ? 'flat' : change > 0 ? 'up' : 'down';
  const percent = change === undefined ? '' : (change > 0 ? '+' : change < 0 ? '−' : '') + Math.abs(change * 100).toFixed(Math.abs(change) < .1 ? 1 : 0) + '%';
  return <div className={'stat-tile' + (hero ? ' is-hero' : '')}>
    <span className="stat-label">{label}</span>
    <strong>{value}</strong>
    <small className="delta" data-direction={direction}>
      {change === undefined ? <>{tr(`No sales in the previous ${days} days`, `គ្មានការលក់ក្នុង ${days} ថ្ងៃមុន`)}</>
        : <>{direction === 'up' ? <ArrowUpRight size={15} aria-hidden="true" /> : direction === 'down' ? <ArrowDownRight size={15} aria-hidden="true" /> : <Minus size={15} aria-hidden="true" />}
          {percent} {tr(`vs previous ${days} days`, `ធៀបនឹង ${days} ថ្ងៃមុន`)}</>}
    </small>
    {note && <small>{note}</small>}
  </div>;
}

/**
 * Daily net sales as stacked columns: online orders, then in-store (POS) sales on top.
 * Hover or focus the chart and use the arrow keys to read each day; the table below carries every value.
 */
function SalesChart({ series, currency, busy }: { series: Day[]; currency: string; busy: boolean }) {
  const { tr, lang } = useStore();
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(720);
  const [active, setActive] = useState<number>();
  const [spoken, setSpoken] = useState('');
  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const measure = () => setWidth(Math.max(280, Math.round(element.clientWidth)));
    measure();
    const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(measure) : undefined;
    observer?.observe(element);
    return () => observer?.disconnect();
  }, []);
  const height = 248, top = 14, bottom = 30;
  const money = (value: number) => amount(value, currency, lang);
  const compact = (value: number) => new Intl.NumberFormat(lang === 'km' ? 'km-KH' : 'en-US', { style: 'currency', currency, notation: Math.abs(value) >= 10000 ? 'compact' : 'standard', maximumFractionDigits: Math.abs(value) >= 10000 ? 1 : 0 }).format(value);
  const highs = series.map((day) => Math.max(day.online, 0) + Math.max(day.pos, 0));
  const lows = series.map((day) => Math.min(day.online, 0) + Math.min(day.pos, 0));
  const scale = ticks(Math.min(0, ...lows), Math.max(10, ...highs));
  const yMin = scale[0], yMax = scale[scale.length - 1];
  const left = Math.min(72, Math.max(44, Math.max(...scale.map((value) => compact(value).length)) * 7.4 + 10));
  const plotWidth = width - left - 8;
  const plotHeight = height - top - bottom;
  const y = (value: number) => top + ((yMax - value) / (yMax - yMin || 1)) * plotHeight;
  const band = plotWidth / Math.max(series.length, 1);
  const barWidth = Math.max(3, Math.min(24, band * .68));
  const labelEvery = Math.max(1, Math.ceil(series.length / Math.max(2, Math.floor(plotWidth / 74))));
  const dayLabel = (date: string, long = false) => new Intl.DateTimeFormat(lang === 'km' ? 'km-KH-u-ca-gregory' : 'en-GB', { day: 'numeric', month: 'short', weekday: long ? 'short' : undefined, timeZone: 'UTC' }).format(new Date(date + 'T00:00:00Z'));
  const describe = (day: Day) => `${dayLabel(day.date, true)}: ${tr('online', 'អនឡាញ')} ${money(day.online)}, ${tr('in store', 'ក្នុងហាង')} ${money(day.pos)}, ${tr('total', 'សរុប')} ${money(day.online + day.pos)}`;

  /** A column segment with a 4px rounded data end and a square end at the baseline. */
  function segment(x: number, from: number, to: number, roundEnd: boolean) {
    const y0 = y(from), y1 = y(to);
    const up = y1 < y0;
    const h = Math.abs(y0 - y1);
    if (h < .5) return '';
    const r = roundEnd ? Math.min(4, h, barWidth / 2) : 0;
    const x0 = x - barWidth / 2, x1 = x + barWidth / 2;
    return up
      ? `M${x0},${y0}V${y1 + r}Q${x0},${y1} ${x0 + r},${y1}H${x1 - r}Q${x1},${y1} ${x1},${y1 + r}V${y0}Z`
      : `M${x0},${y0}V${y1 - r}Q${x0},${y1} ${x0 + r},${y1}H${x1 - r}Q${x1},${y1} ${x1},${y1 - r}V${y0}Z`;
  }
  function columns(day: Day, index: number) {
    const x = left + band * index + band / 2;
    const parts: ReactElement[] = [];
    // Positive values stack upward from zero, negative values (refund days) stack downward. 2px of surface separates the two channels.
    for (const sign of [1, -1]) {
      const values = [['online', day.online], ['pos', day.pos]].filter(([, value]) => Math.sign(value as number) === sign) as [string, number][];
      let base = 0;
      values.forEach(([key, value], position) => {
        const gap = position > 0 ? (2 * (yMax - yMin)) / plotHeight * sign : 0;
        const path = Math.abs(value) > Math.abs(gap) ? segment(x, base + gap, base + value, position === values.length - 1) : '';
        if (path) parts.push(<path key={key + sign} d={path} className={'chart-bar series-' + key} />);
        base += value;
      });
    }
    return parts;
  }
  function pointer(event: PointerEvent<HTMLDivElement>) {
    const bounds = event.currentTarget.getBoundingClientRect();
    const index = Math.floor((event.clientX - bounds.left - left) / band);
    setActive(index >= 0 && index < series.length ? index : undefined);
  }
  function keys(event: KeyboardEvent<HTMLDivElement>) {
    const last = series.length - 1;
    const next = event.key === 'ArrowRight' ? Math.min(last, (active ?? -1) + 1) : event.key === 'ArrowLeft' ? Math.max(0, (active ?? last + 1) - 1)
      : event.key === 'Home' ? 0 : event.key === 'End' ? last : undefined;
    if (event.key === 'Escape') { setActive(undefined); return; }
    if (next === undefined) return;
    event.preventDefault();
    setActive(next);
    setSpoken(describe(series[next]));
  }
  const focusDay = active !== undefined ? series[active] : undefined;
  const tipLeft = active !== undefined ? left + band * active + band / 2 : 0;
  return <div className={'sales-chart' + (busy ? ' is-loading' : '')}>
    <ul className="chart-legend" aria-label={tr('Legend', 'សញ្ញាសម្គាល់')}>
      <li><span className="legend-swatch series-online" aria-hidden="true" />{tr('Online orders', 'ការបញ្ជាទិញអនឡាញ')}</li>
      <li><span className="legend-swatch series-pos" aria-hidden="true" />{tr('In store (POS)', 'ក្នុងហាង (POS)')}</li>
    </ul>
    <div ref={box} className="chart-frame" tabIndex={0} role="group" aria-roledescription={tr('chart', 'គំនូសតាង')}
      aria-label={tr('Daily net sales in ', 'ការលក់សុទ្ធប្រចាំថ្ងៃជា ') + currency + tr('. Use the left and right arrow keys to read each day.', '។ ប្រើគ្រាប់ចុចព្រួញឆ្វេង និងស្តាំដើម្បីអានថ្ងៃនីមួយៗ។')}
      onPointerMove={pointer} onPointerLeave={() => setActive(undefined)} onKeyDown={keys} onBlur={() => setActive(undefined)}>
      <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true" focusable="false">
        {scale.map((value) => <g key={value}>
          <line x1={left} x2={width - 8} y1={y(value)} y2={y(value)} className={value === 0 ? 'chart-baseline' : 'chart-grid'} />
          <text x={left - 8} y={y(value) + 4} textAnchor="end" className="chart-axis">{compact(value)}</text>
        </g>)}
        {active !== undefined && <rect x={left + band * active} y={top} width={band} height={plotHeight} className="chart-hover" />}
        {series.map((day, index) => <g key={day.date} className={active === index ? 'is-active' : undefined}>{columns(day, index)}</g>)}
        {series.map((day, index) => index % labelEvery === 0 && <text key={day.date} x={left + band * index + band / 2} y={height - 8} textAnchor="middle" className="chart-axis">{dayLabel(day.date)}</text>)}
      </svg>
      {focusDay && <div className="chart-tooltip" aria-hidden="true" style={{ left: Math.min(Math.max(tipLeft, 110), Math.max(110, width - 110)), top: Math.max(4, y(Math.max(0, focusDay.online) + Math.max(0, focusDay.pos)) - 12) }}>
        <span className="chart-tooltip-date">{dayLabel(focusDay.date, true)}</span>
        <span className="chart-tooltip-row"><i className="series-online" /><strong>{money(focusDay.online)}</strong>{tr('Online', 'អនឡាញ')}</span>
        <span className="chart-tooltip-row"><i className="series-pos" /><strong>{money(focusDay.pos)}</strong>{tr('In store', 'ក្នុងហាង')}</span>
        <span className="chart-tooltip-total"><strong>{money(focusDay.online + focusDay.pos)}</strong>{tr('Total', 'សរុប')}</span>
      </div>}
    </div>
    <p className="sr-only" aria-live="polite">{spoken}</p>
    <details className="chart-table">
      <summary>{tr('Show data table', 'បង្ហាញតារាងទិន្នន័យ')}</summary>
      <TableScroll label={tr('Daily net sales table', 'តារាងការលក់សុទ្ធប្រចាំថ្ងៃ')}><table aria-describedby={id}>
        <caption id={id} className="sr-only">{tr('Daily net sales in ', 'ការលក់សុទ្ធប្រចាំថ្ងៃជា ') + currency}</caption>
        <thead><tr><th scope="col">{tr('Date', 'កាលបរិច្ឆេទ')}</th><th scope="col">{tr('Online', 'អនឡាញ')}</th><th scope="col">{tr('In store', 'ក្នុងហាង')}</th><th scope="col">{tr('Total', 'សរុប')}</th></tr></thead>
        <tbody>{series.map((day) => <tr key={day.date}><th scope="row">{dayLabel(day.date, true)}</th><td className="numeric">{money(day.online)}</td><td className="numeric">{money(day.pos)}</td><td className="numeric">{money(day.online + day.pos)}</td></tr>)}</tbody>
      </table></TableScroll>
    </details>
  </div>;
}
