import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { ClipboardCheck, Package, PackageCheck, ScanLine, Search, Trash2, Truck, X } from 'lucide-react';
import { amount, api, listAll, newKey, statusName } from './api';
import { has } from './access';
import { ConfirmDialog } from './catalogAdmin';
import { PhotoLinks, photoUrls } from './photoLinks';
import { SerializedCount } from './SerializedCount';
import { applyScan, canScan, deviceProblems, newDevice, remaining, type DeviceRow } from './stockInput';
import { useStore } from './store';
import { ErrorBox, Field, TableScroll } from './ui';
import './inventory-admin.css';

export type Stock = {
  id: number; variant: number; sku: string; product: string; name: string; location: string; location_code: string; currency: string;
  on_hand: number; reserved: number; available: number; low_stock_threshold: number; low_stock: boolean; track_serial: boolean;
  quarantined: number; average_cost?: string | null;
};
type UnitRow = { id: number; serial_number: string; status: string; condition_grade: string; battery_health?: number | null };
type UnitDetail = UnitRow & {
  sku: string; product: string; location: string; inventory: number | null; identifiers: { kind: string; value: string }[];
  inspection: Record<string, unknown>; history: string; images: string[]; warranty_months: number | null; warranty_terms: string;
  purchase: string | null; order: string | null; created_at: string; unit_cost?: string | null;
};
type Movement = {
  id: number; kind: string; quantity: number; before_on_hand: number; after_on_hand: number; before_reserved: number;
  after_reserved: number; before_quarantined: number | null; after_quarantined: number | null; actor: string | null;
  reference: string; reason: string; created_at: string;
};
type StockActionRecord = { id: number; unit: number | null; kind: string; quantity: number; reason: string; actor: string; created_at: string };
type Adjustment = {
  id: number; inventory: number; sku: string; observed_available: number; counted_available: number; reason: string; status: string;
  requested_by: number; requester: string; reviewer: string | null; created_at: string;
};
type Problem = { inventory: number; sku: string; location: string; check: string; message: string; expected: unknown; recorded: unknown };
type Supplier = { id: number; name: string; email: string; phone: string; active: boolean };
type PurchaseLine = { id: number; variant: number; sku: string; name: string; track_serial: boolean; currency: string; quantity: number; received: number; unit_cost?: string };
type Purchase = {
  id: number; number: string; supplier: number; supplier_name: string; status: string; created_at: string; lines: PurchaseLine[];
  receipts: { reference: string; actor: string; created_at: string; accepted: number; rejected: number }[];
};
type RequestKey = { content: string; reference: string };

/** The same content keeps its reference, so retrying after a lost response cannot record anything twice. */
function requestKey(previous: RequestKey | undefined, payload: unknown): RequestKey {
  const content = JSON.stringify(payload);
  return previous?.content === content ? previous : { content, reference: newKey() };
}

function useList<T>(url: string) {
  const [data, setData] = useState<T[]>([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  async function load() {
    setLoading(true); setError('');
    try { setData(await listAll<T>(url)); } catch (problem) { setError((problem as Error).message); } finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, [url]);
  return { data, error, loading, load };
}

function ListState({ loading, error, empty, emptyText }: { loading: boolean; error: string; empty: boolean; emptyText?: string }) {
  const { tr } = useStore();
  if (loading) return <p role="status">{tr('Loading…', 'កំពុងផ្ទុក…')}</p>;
  if (error) return <ErrorBox>{error}</ErrorBox>;
  return empty ? <p className="muted">{emptyText ?? tr('No records found.', 'រកមិនឃើញកំណត់ត្រា។')}</p> : null;
}

function useTime() {
  const { lang } = useStore();
  return (value: string) => new Date(value).toLocaleString(lang === 'km' ? 'km-KH' : 'en', { timeZone: 'Asia/Phnom_Penh', dateStyle: 'medium', timeStyle: 'short' });
}

function Change({ before, after }: { before: number | null; after: number | null }) {
  if (before === null || after === null) return <span className="muted">—</span>;
  if (before === after) return <span className="muted">{after}</span>;
  return <span className="stock-change">{before}<span aria-hidden="true"> → </span><span className="sr-only"> to </span><strong>{after}</strong></span>;
}

function StockStatus({ stock }: { stock: Stock }) {
  const { tr } = useStore();
  if (stock.available <= 0) return <span className="status-chip" data-tone="bad">{tr('Out of stock', 'អស់ស្តុក')}</span>;
  if (stock.low_stock) return <span className="status-chip" data-tone="wait">{tr('Low stock', 'ស្តុកទាប')}</span>;
  return <span className="status-chip" data-tone="good">{tr('In stock', 'មានស្តុក')}</span>;
}

const unitTone = (status: string) => status === 'AVAILABLE' ? 'good' : status === 'RESERVED' ? 'wait' : ['DAMAGED', 'MISSING'].includes(status) ? 'bad' : 'info';

/** Inventory overview: balances, devices, movements, custody actions, counts and reconciliation. */
export function InventoryAdmin() {
  const { tr, user, lang, refresh } = useStore();
  const stock = useList<Stock>('admin/inventory/');
  const [query, setQuery] = useState('');
  const [tracking, setTracking] = useState('');
  const [lowOnly, setLowOnly] = useState(false);
  const [selectedId, setSelectedId] = useState<number>();
  const seeCost = has(user, 'see_cost');
  const counts = has(user, 'request_adjustment');
  const manage = has(user, 'manage_inventory');
  function changed() { void stock.load(); void refresh(); }
  const term = query.trim().toLowerCase();
  const filtered = stock.data.filter((item) => (!lowOnly || item.low_stock)
    && (!tracking || item.track_serial === (tracking === 'serial'))
    && (item.sku + ' ' + item.product + ' ' + item.name).toLowerCase().includes(term));
  const selected = stock.data.find((item) => item.id === selectedId);
  const low = stock.data.filter((item) => item.low_stock).length;
  const custody = stock.data.reduce((total, item) => total + item.quarantined, 0);
  return <div className="stack inv">
    <section className="panel form-stack">
      <h2><Package size={23} /> {tr('Stock balances', 'បរិមាណស្តុក')}</h2>
      <ul className="stock-summary" aria-label={tr('Stock summary', 'សង្ខេបស្តុក')}>
        <li><strong>{stock.data.length}</strong> {tr('stock lines', 'ជួរស្តុក')}</li>
        <li><button type="button" className="plain-button" aria-pressed={lowOnly} onClick={() => setLowOnly(!lowOnly)}><strong>{low}</strong> {tr('low or out of stock', 'ទាប ឬអស់ស្តុក')}</button></li>
        <li><strong>{custody}</strong> {tr('in quarantine or damaged', 'ដាក់ដោយឡែក ឬខូច')}</li>
      </ul>
      <div className="inline-form">
        <Field label={tr('Product or SKU', 'ផលិតផល ឬ SKU')}><span className="input-icon"><Search size={18} /><input type="search" value={query} onChange={(event) => setQuery(event.target.value)} /></span></Field>
        <Field label={tr('Tracking', 'វិធីតាមដាន')}><select value={tracking} onChange={(event) => setTracking(event.target.value)}>
          <option value="">{tr('All stock', 'ស្តុកទាំងអស់')}</option><option value="serial">{tr('Each device (serial)', 'តាមឧបករណ៍ (ស៊េរី)')}</option><option value="quantity">{tr('By quantity', 'តាមចំនួន')}</option>
        </select></Field>
        <label className="check-field"><input type="checkbox" checked={lowOnly} onChange={(event) => setLowOnly(event.target.checked)} />{tr('Low stock only', 'ស្តុកទាបប៉ុណ្ណោះ')}</label>
      </div>
      <p className="muted">{tr('Available = on hand − reserved. Quarantined and damaged stock is never sold. Balances change only through receipts, sales, counts and the actions below.', 'មានលក់ = ក្នុងដៃ − បានកក់។ ស្តុកដាក់ដោយឡែក និងខូច មិនត្រូវលក់ទេ។ បរិមាណប្តូរតែតាមការទទួល ការលក់ ការរាប់ និងសកម្មភាពខាងក្រោម។')}</p>
      <ListState loading={stock.loading} error={stock.error} empty={!filtered.length} />
      {filtered.length > 0 && <TableScroll label={tr('Stock balances', 'បរិមាណស្តុក')}><table className="stock-table"><thead><tr>
        <th scope="col">{tr('Product / SKU', 'ផលិតផល / SKU')}</th><th scope="col" className="numeric">{tr('On hand', 'ក្នុងដៃ')}</th>
        <th scope="col" className="numeric">{tr('Reserved', 'បានកក់')}</th><th scope="col" className="numeric">{tr('Available', 'មានលក់')}</th>
        <th scope="col" className="numeric">{tr('Quarantine', 'ដាក់ដោយឡែក')}</th>{seeCost && <th scope="col" className="numeric">{tr('Average cost', 'ថ្លៃដើមមធ្យម')}</th>}
        <th scope="col">{tr('Status', 'ស្ថានភាព')}</th><th scope="col"><span className="sr-only">{tr('Actions', 'សកម្មភាព')}</span></th>
      </tr></thead><tbody>{filtered.map((item) => <tr key={item.id} className={item.id === selectedId ? 'chosen' : undefined}>
        <th scope="row">{item.product} · {item.name}<small>{item.sku} · {item.track_serial ? tr('serial', 'ស៊េរី') : tr('quantity', 'ចំនួន')}</small></th>
        <td className="numeric">{item.on_hand}</td><td className="numeric">{item.reserved}</td><td className="numeric"><strong>{item.available}</strong></td>
        <td className="numeric">{item.quarantined}</td>
        {seeCost && <td className="numeric">{item.track_serial ? <span className="muted">{tr('per device', 'តាមឧបករណ៍')}</span> : item.average_cost ? amount(item.average_cost, item.currency, lang) : <span className="muted">{tr('catalog cost', 'ថ្លៃកាតាឡុក')}</span>}</td>}
        <td><StockStatus stock={item} /></td>
        <td><button type="button" className="plain-button" aria-expanded={item.id === selectedId} onClick={() => setSelectedId(item.id === selectedId ? undefined : item.id)}>{item.id === selectedId ? tr('Close', 'បិទ') : tr('Open', 'បើក')}<span className="sr-only"> {item.sku}</span></button></td>
      </tr>)}</tbody></table></TableScroll>}
    </section>
    {selected && <StockDetail key={selected.id} stock={selected} close={() => setSelectedId(undefined)} changed={changed} />}
    {counts && <QuantityCounts inventory={stock.data.filter((item) => !item.track_serial)} changed={changed} />}
    {(counts || manage) && <SerializedCount inventory={stock.data.filter((item) => item.track_serial)} changed={changed} />}
    {manage && <Reconciliation />}
  </div>;
}

function StockDetail({ stock, close, changed }: { stock: Stock; close: () => void; changed: () => void }) {
  const { tr, user } = useStore();
  const canSeeLedger = has(user, 'manage_inventory') || has(user, 'request_adjustment');
  const views = [
    ...(stock.track_serial ? [{ value: 'devices', label: tr('Devices', 'ឧបករណ៍') }] : []),
    ...(canSeeLedger ? [{ value: 'movements', label: tr('Movements', 'ចលនាស្តុក') }] : []),
    ...(!stock.track_serial && canSeeLedger ? [{ value: 'custody', label: tr('Quarantine & write-off', 'ដាក់ដោយឡែក និងលុបចេញ') }] : []),
  ];
  const [view, setView] = useState(views[0]?.value ?? '');
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, []);
  return <section className="panel form-stack stock-detail" aria-labelledby={'stock-' + stock.id}>
    <div className="section-title"><h2 id={'stock-' + stock.id} ref={heading} tabIndex={-1}>{stock.product} · {stock.name}<small>{stock.sku} · {stock.location}</small></h2>
      <button type="button" className="icon-button" onClick={close} aria-label={tr('Close stock details', 'បិទព័ត៌មានស្តុក')}><X size={18} /></button></div>
    <dl className="stock-figures">
      <div><dt>{tr('On hand', 'ក្នុងដៃ')}</dt><dd>{stock.on_hand}</dd></div><div><dt>{tr('Reserved', 'បានកក់')}</dt><dd>{stock.reserved}</dd></div>
      <div><dt>{tr('Available', 'មានលក់')}</dt><dd>{stock.available}</dd></div><div><dt>{tr('Quarantine', 'ដាក់ដោយឡែក')}</dt><dd>{stock.quarantined}</dd></div>
      <div><dt>{tr('Low-stock level', 'កម្រិតស្តុកទាប')}</dt><dd>{stock.low_stock_threshold}</dd></div>
    </dl>
    {views.length > 1 && <div className="view-toggle" role="group" aria-label={tr('Stock detail view', 'ទិដ្ឋភាពព័ត៌មានស្តុក')}>
      {views.map((entry) => <button key={entry.value} type="button" aria-pressed={view === entry.value} onClick={() => setView(entry.value)}>{entry.label}</button>)}
    </div>}
    {view === 'devices' && <DeviceList stock={stock} changed={changed} />}
    {view === 'movements' && <MovementList stock={stock} />}
    {view === 'custody' && <CustodyActions stock={stock} changed={changed} />}
  </section>;
}

function DeviceList({ stock, changed }: { stock: Stock; changed: () => void }) {
  const { tr, user } = useStore();
  const [status, setStatus] = useState('');
  const units = useList<UnitRow>('admin/inventory/' + stock.id + '/units/' + (status ? '?status=' + status : ''));
  const [openUnit, setOpenUnit] = useState<number>();
  const allStatuses = has(user, 'receive_purchase');
  return <div className="form-stack">
    {allStatuses && <Field label={tr('Device status', 'ស្ថានភាពឧបករណ៍')}><select value={status} onChange={(event) => setStatus(event.target.value)}>
      <option value="">{tr('All devices', 'ឧបករណ៍ទាំងអស់')}</option>
      {['AVAILABLE', 'RESERVED', 'SOLD', 'QUARANTINED', 'DAMAGED', 'MISSING'].map((value) => <option key={value} value={value} className="capital">{statusName(value)}</option>)}
    </select></Field>}
    <ListState loading={units.loading} error={units.error} empty={!units.data.length} emptyText={tr('No devices with this status.', 'គ្មានឧបករណ៍ក្នុងស្ថានភាពនេះ។')} />
    {units.data.length > 0 && <TableScroll label={tr('Devices', 'ឧបករណ៍')}><table><thead><tr>
      <th scope="col">{tr('Serial', 'លេខស៊េរី')}</th><th scope="col">{tr('Status', 'ស្ថានភាព')}</th><th scope="col">{tr('Grade', 'ចំណាត់ថ្នាក់')}</th>
      <th scope="col">{tr('Battery', 'ថ្ម')}</th><th scope="col"><span className="sr-only">{tr('Details', 'ព័ត៌មាន')}</span></th>
    </tr></thead><tbody>{units.data.map((unit) => <tr key={unit.id} className={unit.id === openUnit ? 'chosen' : undefined}>
      <th scope="row" className="mono">{unit.serial_number}</th><td><span className="status-chip capital" data-tone={unitTone(unit.status)}>{statusName(unit.status)}</span></td>
      <td>{unit.condition_grade || <span className="muted">{tr('Not graded', 'មិនទាន់ដាក់ថ្នាក់')}</span>}</td>
      <td>{unit.battery_health == null ? <span className="muted">{tr('Unknown', 'មិនដឹង')}</span> : unit.battery_health + '%'}</td>
      <td><button type="button" className="plain-button" aria-expanded={unit.id === openUnit} onClick={() => setOpenUnit(unit.id === openUnit ? undefined : unit.id)}>{tr('Details', 'ព័ត៌មាន')}<span className="sr-only"> {unit.serial_number}</span></button></td>
    </tr>)}</tbody></table></TableScroll>}
    {openUnit && <DeviceDetail key={openUnit} unitId={openUnit} stock={stock} close={() => setOpenUnit(undefined)} changed={() => { void units.load(); changed(); }} />}
  </div>;
}

function DeviceDetail({ unitId, stock, close, changed }: { unitId: number; stock: Stock; close: () => void; changed: () => void }) {
  const { tr, user, lang } = useStore();
  const time = useTime();
  const [unit, setUnit] = useState<UnitDetail>();
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<'QUARANTINE' | 'AVAILABLE' | 'DAMAGED'>();
  const [reason, setReason] = useState('');
  const key = useRef<RequestKey | undefined>(undefined);
  async function load() {
    try { setUnit(await api<UnitDetail>('admin/units/' + unitId + '/')); } catch (error) { setProblem((error as Error).message); }
  }
  useEffect(() => { void load(); }, [unitId]);
  async function act() {
    if (!confirm || !reason.trim()) return;
    setBusy(true); setProblem('');
    try {
      if (confirm === 'QUARANTINE') {
        const payload = { kind: 'QUARANTINE', quantity: 1, unit: unitId, reason: reason.trim() };
        key.current = requestKey(key.current, payload);
        await api('admin/inventory/' + stock.id + '/actions/', { json: { ...payload, reference: key.current.reference } });
      } else {
        const payload = { disposition: confirm, reason: reason.trim() };
        key.current = requestKey(key.current, { unitId, ...payload });
        await api('admin/inventory/' + stock.id + '/units/' + unitId + '/inspection/', { json: { ...payload, reference: key.current.reference } });
      }
      setConfirm(undefined); setReason(''); await load(); changed();
    } catch (error) { setProblem((error as Error).message); setConfirm(undefined); } finally { setBusy(false); }
  }
  const notes = unit && typeof unit.inspection?.notes === 'string' ? unit.inspection.notes : '';
  const canQuarantine = unit?.status === 'AVAILABLE' && has(user, 'request_adjustment');
  const canInspect = unit?.status === 'QUARANTINED' && has(user, 'manage_inventory');
  const titles = { QUARANTINE: tr('Move this device to quarantine?', 'ដាក់ឧបករណ៍នេះដោយឡែក?'), AVAILABLE: tr('Return this device to sale?', 'ដាក់ឧបករណ៍នេះលក់វិញ?'), DAMAGED: tr('Mark this device damaged?', 'កំណត់ឧបករណ៍នេះថាខូច?') };
  return <article className="device-detail" aria-label={tr('Device details', 'ព័ត៌មានឧបករណ៍')}>
    <div className="section-title"><h3>{unit ? unit.serial_number : tr('Device', 'ឧបករណ៍')}</h3>
      <button type="button" className="icon-button" onClick={close} aria-label={tr('Close device details', 'បិទព័ត៌មានឧបករណ៍')}><X size={18} /></button></div>
    <ErrorBox>{problem}</ErrorBox>
    {!unit && !problem && <p role="status">{tr('Loading…', 'កំពុងផ្ទុក…')}</p>}
    {unit && <>
      <dl className="detail-list">
        <div><dt>{tr('Status', 'ស្ថានភាព')}</dt><dd><span className="status-chip capital" data-tone={unitTone(unit.status)}>{statusName(unit.status)}</span></dd></div>
        {unit.identifiers.map((identifier) => <div key={identifier.kind + identifier.value}><dt>{identifier.kind === 'SERIAL' ? tr('Serial number', 'លេខស៊េរី') : 'IMEI'}</dt><dd className="mono">{identifier.value}</dd></div>)}
        <div><dt>{tr('Grade', 'ចំណាត់ថ្នាក់')}</dt><dd>{unit.condition_grade || tr('Not graded', 'មិនទាន់ដាក់ថ្នាក់')}</dd></div>
        <div><dt>{tr('Battery health', 'សុខភាពថ្ម')}</dt><dd>{unit.battery_health == null ? tr('Unknown', 'មិនដឹង') : unit.battery_health + '%'}</dd></div>
        <div><dt>{tr('Warranty', 'ការធានា')}</dt><dd>{unit.warranty_months == null ? tr('Product default', 'លំនាំដើមផលិតផល') : unit.warranty_months + ' ' + tr('months', 'ខែ')}</dd></div>
        {'unit_cost' in unit && <div><dt>{tr('Purchase cost', 'ថ្លៃទិញ')}</dt><dd>{unit.unit_cost ? amount(unit.unit_cost, stock.currency, lang) : tr('Not recorded (catalog cost used)', 'មិនបានកត់ត្រា (ប្រើថ្លៃកាតាឡុក)')}</dd></div>}
        <div><dt>{tr('Received', 'បានទទួល')}</dt><dd>{time(unit.created_at)}{unit.purchase && <small>{unit.purchase}</small>}</dd></div>
        {unit.order && <div><dt>{tr('Order', 'ការបញ្ជាទិញ')}</dt><dd className="mono">{unit.order}</dd></div>}
      </dl>
      {notes && <p><strong>{tr('Inspection findings', 'លទ្ធផលត្រួតពិនិត្យ')}:</strong> {notes}</p>}
      {unit.history && <p><strong>{tr('Repair history', 'ប្រវត្តិជួសជុល')}:</strong> {unit.history}</p>}
      {unit.images.length > 0 && <ul className="device-photos">{unit.images.map((src) => <li key={src}><img src={src} alt={tr('Device photo', 'រូបថតឧបករណ៍')} loading="lazy" /></li>)}</ul>}
      {(canQuarantine || canInspect) && <div className="button-row">
        {canQuarantine && <button type="button" className="button secondary" onClick={() => setConfirm('QUARANTINE')}>{tr('Move to quarantine', 'ដាក់ដោយឡែក')}</button>}
        {canInspect && <button type="button" className="button primary" onClick={() => setConfirm('AVAILABLE')}>{tr('Return to sale', 'ដាក់លក់វិញ')}</button>}
        {canInspect && <button type="button" className="button danger" onClick={() => setConfirm('DAMAGED')}>{tr('Mark damaged', 'កំណត់ថាខូច')}</button>}
      </div>}
    </>}
    <ConfirmDialog open={!!confirm} title={confirm ? titles[confirm] : ''} busy={busy} danger={confirm === 'DAMAGED'} confirmDisabled={!reason.trim()}
      confirmLabel={confirm === 'AVAILABLE' ? tr('Return to sale', 'ដាក់លក់វិញ') : confirm === 'DAMAGED' ? tr('Mark damaged', 'កំណត់ថាខូច') : tr('Move to quarantine', 'ដាក់ដោយឡែក')}
      onConfirm={() => void act()} onCancel={() => { setConfirm(undefined); setReason(''); }}>
      <p>{confirm === 'QUARANTINE' ? tr('The device stops being sellable until a manager inspects it.', 'ឧបករណ៍ឈប់លក់ រហូតដល់អ្នកគ្រប់គ្រងត្រួតពិនិត្យ។') : tr('This is recorded in the stock ledger and the audit log.', 'វានឹងត្រូវកត់ក្នុងបញ្ជីស្តុក និងកំណត់ហេតុសវនកម្ម។')}</p>
      <Field label={tr('Reason (required)', 'មូលហេតុ (ចាំបាច់)')}><input value={reason} maxLength={240} required aria-describedby={!reason.trim() ? 'device-reason-hint' : undefined} onChange={(event) => setReason(event.target.value)} /></Field>
      {!reason.trim() && <p className="muted" id="device-reason-hint">{tr('Enter a reason to continue.', 'បញ្ចូលមូលហេតុ ដើម្បីបន្ត។')}</p>}
    </ConfirmDialog>
  </article>;
}

function MovementList({ stock }: { stock: Stock }) {
  const { tr } = useStore();
  const time = useTime();
  const movements = useList<Movement>('admin/inventory/' + stock.id + '/movements/');
  return <div className="form-stack">
    <p className="muted">{tr('The stock ledger cannot be edited. Each line shows the balance before and after the change.', 'បញ្ជីស្តុកមិនអាចកែបានទេ។ ជួរនីមួយៗបង្ហាញបរិមាណមុន និងក្រោយការផ្លាស់ប្តូរ។')}</p>
    <ListState loading={movements.loading} error={movements.error} empty={!movements.data.length} />
    {movements.data.length > 0 && <TableScroll label={tr('Stock movements', 'ចលនាស្តុក')}><table className="movement-table"><thead><tr>
      <th scope="col">{tr('Time', 'ពេលវេលា')}</th><th scope="col">{tr('Event', 'ព្រឹត្តិការណ៍')}</th><th scope="col" className="numeric">{tr('Quantity', 'ចំនួន')}</th>
      <th scope="col">{tr('On hand', 'ក្នុងដៃ')}</th><th scope="col">{tr('Reserved', 'បានកក់')}</th><th scope="col">{tr('Quarantine', 'ដាក់ដោយឡែក')}</th>
      <th scope="col">{tr('Reference', 'ឯកសារយោង')}</th><th scope="col">{tr('By', 'ដោយ')}</th>
    </tr></thead><tbody>{movements.data.map((entry) => <tr key={entry.id}>
      <td>{time(entry.created_at)}</td><th scope="row"><span className="capital">{statusName(entry.kind)}</span><small>{entry.reason}</small></th><td className="numeric">{entry.quantity}</td>
      <td><Change before={entry.before_on_hand} after={entry.after_on_hand} /></td><td><Change before={entry.before_reserved} after={entry.after_reserved} /></td>
      <td><Change before={entry.before_quarantined} after={entry.after_quarantined} /></td>
      <td className="mono">{entry.reference}</td><td>{entry.actor ?? <span className="muted">{tr('System', 'ប្រព័ន្ធ')}</span>}</td>
    </tr>)}</tbody></table></TableScroll>}
  </div>;
}

function CustodyActions({ stock, changed }: { stock: Stock; changed: () => void }) {
  const { tr, user } = useStore();
  const time = useTime();
  const history = useList<StockActionRecord>('admin/inventory/' + stock.id + '/actions/');
  const manage = has(user, 'manage_inventory');
  const [kind, setKind] = useState(has(user, 'request_adjustment') ? 'QUARANTINE' : 'RESTOCK');
  const [quantity, setQuantity] = useState('1');
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [notice, setNotice] = useState('');
  const [confirming, setConfirming] = useState(false);
  const key = useRef<RequestKey | undefined>(undefined);
  const limit = kind === 'QUARANTINE' ? stock.available : stock.quarantined;
  async function submit() {
    setBusy(true); setProblem(''); setNotice('');
    const payload = { kind, quantity: Number(quantity), reason: reason.trim() };
    key.current = requestKey(key.current, payload);
    try {
      await api('admin/inventory/' + stock.id + '/actions/', { json: { ...payload, reference: key.current.reference } });
      key.current = undefined; setReason(''); setQuantity('1'); setConfirming(false);
      setNotice(tr('Recorded in the stock ledger.', 'បានកត់ក្នុងបញ្ជីស្តុក។')); void history.load(); changed();
    } catch (error) { setProblem((error as Error).message); setConfirming(false); } finally { setBusy(false); }
  }
  function onSubmit(event: FormEvent) { event.preventDefault(); if (kind === 'WRITE_OFF') setConfirming(true); else void submit(); }
  const labels: Record<string, string> = { QUARANTINE: tr('Move to quarantine', 'ដាក់ដោយឡែក'), RESTOCK: tr('Return to sellable stock', 'ដាក់លក់វិញ'), WRITE_OFF: tr('Write off', 'លុបចេញ') };
  return <div className="form-stack">
    <p className="muted">{tr('Move damaged items out of sellable stock; a manager returns them to sale after inspection or writes them off.', 'ដកទំនិញខូចចេញពីស្តុកលក់។ អ្នកគ្រប់គ្រងដាក់លក់វិញក្រោយត្រួតពិនិត្យ ឬលុបចេញ។')}</p>
    <ErrorBox>{problem}</ErrorBox>{notice && <p className="success-note" role="status">{notice}</p>}
    <form className="inline-form" onSubmit={onSubmit}>
      <Field label={tr('Action', 'សកម្មភាព')}><select value={kind} onChange={(event) => setKind(event.target.value)}>
        {has(user, 'request_adjustment') && <option value="QUARANTINE">{labels.QUARANTINE}</option>}
        {manage && <option value="RESTOCK">{labels.RESTOCK}</option>}{manage && <option value="WRITE_OFF">{labels.WRITE_OFF}</option>}
      </select></Field>
      <Field label={tr('Quantity', 'ចំនួន') + ' (' + tr('up to', 'អតិបរមា') + ' ' + limit + ')'}><input type="number" min="1" max={Math.max(1, limit)} step="1" required value={quantity} onChange={(event) => setQuantity(event.target.value)} /></Field>
      <Field label={tr('Reason', 'មូលហេតុ')}><input required maxLength={240} value={reason} onChange={(event) => setReason(event.target.value)} /></Field>
      <button className={'button ' + (kind === 'WRITE_OFF' ? 'danger' : 'secondary')} disabled={busy || limit < 1}>{labels[kind]}</button>
    </form>
    {limit < 1 && <p className="muted">{kind === 'QUARANTINE' ? tr('Nothing is available to move.', 'គ្មានស្តុកមានលក់ដើម្បីដាក់ដោយឡែក។') : tr('Nothing is in quarantine.', 'គ្មានស្តុកដាក់ដោយឡែក។')}</p>}
    <ConfirmDialog open={confirming} danger busy={busy} title={tr('Write off quarantined stock?', 'លុបស្តុកដាក់ដោយឡែកចេញ?')} confirmLabel={labels.WRITE_OFF} onConfirm={() => void submit()} onCancel={() => setConfirming(false)}>
      <p>{tr('This removes', 'វានឹងដក')} <strong>{quantity}</strong> {tr('of', 'ពី')} {stock.sku} {tr('from stock for good. It cannot be undone; the ledger keeps the record.', 'ចេញពីស្តុកជាស្ថាពរ។ មិនអាចត្រឡប់វិញបានទេ ប៉ុន្តែបញ្ជីស្តុករក្សាកំណត់ត្រា។')}</p>
    </ConfirmDialog>
    <ListState loading={history.loading} error={history.error} empty={!history.data.length} emptyText={tr('No quarantine actions yet.', 'មិនទាន់មានសកម្មភាពដាក់ដោយឡែក។')} />
    {history.data.length > 0 && <TableScroll label={tr('Quarantine actions', 'សកម្មភាពដាក់ដោយឡែក')}><table><thead><tr>
      <th scope="col">{tr('Time', 'ពេលវេលា')}</th><th scope="col">{tr('Action', 'សកម្មភាព')}</th><th scope="col" className="numeric">{tr('Quantity', 'ចំនួន')}</th><th scope="col">{tr('Reason', 'មូលហេតុ')}</th><th scope="col">{tr('By', 'ដោយ')}</th>
    </tr></thead><tbody>{history.data.map((entry) => <tr key={entry.id}><td>{time(entry.created_at)}</td><th scope="row">{labels[entry.kind] ?? entry.kind}</th><td className="numeric">{entry.quantity}</td><td>{entry.reason}</td><td>{entry.actor}</td></tr>)}</tbody></table></TableScroll>}
  </div>;
}

function QuantityCounts({ inventory, changed }: { inventory: Stock[]; changed: () => void }) {
  const { tr, user } = useStore();
  const time = useTime();
  const adjustments = useList<Adjustment>('admin/adjustments/');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [stockId, setStockId] = useState('');
  const [counted, setCounted] = useState('');
  const [reason, setReason] = useState('');
  const key = useRef<RequestKey | undefined>(undefined);
  const owner = user?.role.toUpperCase() === 'OWNER';
  const chosen = inventory.find((item) => String(item.id) === stockId);
  async function run(action: () => Promise<unknown>) {
    setBusy(true); setProblem('');
    try { await action(); await adjustments.load(); changed(); } catch (error) { setProblem((error as Error).message); } finally { setBusy(false); }
  }
  function request(event: FormEvent) {
    event.preventDefault();
    const payload = { inventory: Number(stockId), counted_available: Number(counted), reason: reason.trim() };
    key.current = requestKey(key.current, payload);
    void run(async () => {
      await api('admin/adjustments/', { json: { ...payload, reference: key.current!.reference } });
      key.current = undefined; setStockId(''); setCounted(''); setReason('');
    });
  }
  return <section className="panel form-stack"><h2><ClipboardCheck size={22} /> {tr('Stock counts (by quantity)', 'ការរាប់ស្តុក (តាមចំនួន)')}</h2>
    <p className="muted">{tr('Count what is available on the shelf. Another person approves the change; only the owner may approve their own count.', 'រាប់ស្តុកមានលក់នៅលើធ្នើ។ អ្នកផ្សេងទៀតអនុម័តការផ្លាស់ប្តូរ។ មានតែម្ចាស់ហាងទេ អាចអនុម័តការរាប់ផ្ទាល់ខ្លួន។')}</p>
    <ErrorBox>{problem}</ErrorBox>
    <form className="inline-form" onSubmit={request}>
      <Field label={tr('Stock', 'ស្តុក')}><select required value={stockId} onChange={(event) => setStockId(event.target.value)}><option value="">—</option>
        {inventory.map((item) => <option key={item.id} value={item.id}>{item.sku} · {item.name}</option>)}</select></Field>
      <Field label={tr('Counted available', 'ចំនួនរាប់បាន') + (chosen ? ' (' + tr('system', 'ប្រព័ន្ធ') + ': ' + chosen.available + ')' : '')}><input type="number" min="0" step="1" required value={counted} onChange={(event) => setCounted(event.target.value)} /></Field>
      <Field label={tr('Reason', 'មូលហេតុ')}><input required maxLength={240} value={reason} onChange={(event) => setReason(event.target.value)} /></Field>
      <button className="button secondary" disabled={busy}>{tr('Request adjustment', 'ស្នើកែតម្រូវ')}</button>
    </form>
    <ListState loading={adjustments.loading} error={adjustments.error} empty={!adjustments.data.length} />
    {adjustments.data.length > 0 && <TableScroll label={tr('Count requests', 'សំណើការរាប់')}><table><thead><tr>
      <th scope="col">SKU</th><th scope="col" className="numeric">{tr('System', 'ប្រព័ន្ធ')}</th><th scope="col" className="numeric">{tr('Counted', 'បានរាប់')}</th>
      <th scope="col">{tr('Requested by', 'អ្នកស្នើ')}</th><th scope="col">{tr('Reason', 'មូលហេតុ')}</th><th scope="col">{tr('Status', 'ស្ថានភាព')}</th>
    </tr></thead><tbody>{adjustments.data.map((entry) => {
      const own = entry.requested_by === user?.id;
      const canDecide = entry.status === 'PENDING' && has(user, 'manage_inventory') && (!own || owner);
      return <tr key={entry.id}><th scope="row">{entry.sku}</th><td className="numeric">{entry.observed_available}</td><td className="numeric">{entry.counted_available}</td>
        <td>{entry.requester}<small>{time(entry.created_at)}</small></td><td>{entry.reason}</td>
        <td>{canDecide ? <div className="button-row">
          <button type="button" className="plain-button" disabled={busy} onClick={() => void run(() => api('admin/adjustments/' + entry.id + '/review/', { json: { decision: 'APPROVED' } }))}>{tr('Approve', 'អនុម័ត')}<span className="sr-only"> {entry.sku}</span></button>
          <button type="button" className="plain-button" disabled={busy} onClick={() => void run(() => api('admin/adjustments/' + entry.id + '/review/', { json: { decision: 'REJECTED' } }))}>{tr('Reject', 'បដិសេធ')}<span className="sr-only"> {entry.sku}</span></button>
        </div> : <><span className="capital">{statusName(entry.status)}</span>{entry.reviewer && <small>{entry.reviewer}</small>}{entry.status === 'PENDING' && own && !owner && <small>{tr('Waiting for another person', 'រង់ចាំអ្នកផ្សេង')}</small>}</>}</td></tr>;
    })}</tbody></table></TableScroll>}
  </section>;
}

function Reconciliation() {
  const { tr } = useStore();
  const [result, setResult] = useState<{ balances: number; problems: Problem[] }>();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  async function check() {
    setBusy(true); setProblem('');
    try { setResult(await api('admin/inventory/reconciliation/?full=true')); } catch (error) { setProblem((error as Error).message); } finally { setBusy(false); }
  }
  const show = (value: unknown) => Array.isArray(value) ? value.join(' / ') : String(value);
  return <section className="panel form-stack"><h2><PackageCheck size={22} /> {tr('Stock reconciliation', 'ការផ្ទៀងផ្ទាត់ស្តុក')}</h2>
    <p className="muted">{tr('Checks that every balance matches its devices, open orders and the ledger. It only reads; fix differences with a count.', 'ពិនិត្យថាបរិមាណនីមួយៗត្រូវនឹងឧបករណ៍ ការបញ្ជាទិញបើក និងបញ្ជីស្តុក។ វាគ្រាន់តែអាន។ កែភាពខុសគ្នាដោយការរាប់។')}</p>
    <div className="button-row"><button type="button" className="button secondary" disabled={busy} onClick={() => void check()}>{busy ? tr('Checking…', 'កំពុងពិនិត្យ…') : tr('Check stock now', 'ពិនិត្យស្តុកឥឡូវ')}</button></div>
    <ErrorBox>{problem}</ErrorBox>
    <div role="status">{result && (result.problems.length === 0
      ? <p className="success-note">{tr('All', 'ទាំងអស់')} {result.balances} {tr('balances reconcile.', 'បរិមាណត្រូវគ្នា។')}</p>
      : <p className="error-text">{result.problems.length} {tr('differences found.', 'ភាពខុសគ្នាត្រូវបានរកឃើញ។')}</p>)}</div>
    {result && result.problems.length > 0 && <TableScroll label={tr('Differences', 'ភាពខុសគ្នា')}><table><thead><tr>
      <th scope="col">SKU</th><th scope="col">{tr('Check', 'ការពិនិត្យ')}</th><th scope="col">{tr('Expected', 'គួរជា')}</th><th scope="col">{tr('Recorded', 'បានកត់')}</th>
    </tr></thead><tbody>{result.problems.map((entry, index) => <tr key={index}><th scope="row">{entry.sku}<small>{entry.location}</small></th><td>{entry.message}</td><td>{show(entry.expected)}</td><td>{show(entry.recorded)}</td></tr>)}</tbody></table></TableScroll>}
  </section>;
}

/** Purchasing: purchase orders, receiving with scanner entry, suppliers. */
export function PurchasingAdmin() {
  const { tr, user, refresh } = useStore();
  const [filter, setFilter] = useState('OPEN');
  const purchases = useList<Purchase>('admin/purchases/' + (filter ? '?status=' + filter : ''));
  const suppliers = useList<Supplier>('admin/suppliers/');
  const [receiving, setReceiving] = useState<number>();
  const [closing, setClosing] = useState<Purchase>();
  const [closeReason, setCloseReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const manage = has(user, 'manage_inventory');
  const canCreate = manage && has(user, 'see_cost');
  const time = useTime();
  const current = purchases.data.find((entry) => entry.id === receiving);
  async function close() {
    if (!closing || !closeReason.trim()) return;
    setBusy(true); setProblem('');
    try { await api('admin/purchases/' + closing.id + '/close/', { json: { reason: closeReason.trim() } }); setClosing(undefined); setCloseReason(''); void purchases.load(); }
    catch (error) { setProblem((error as Error).message); setClosing(undefined); } finally { setBusy(false); }
  }
  const filters = [{ value: 'OPEN', label: tr('Open', 'កំពុងបើក') }, { value: 'RECEIVED', label: tr('Received', 'បានទទួល') }, { value: 'CLOSED', label: tr('Closed', 'បានបិទ') }, { value: '', label: tr('All', 'ទាំងអស់') }];
  return <div className="stack inv">
    <section className="panel form-stack"><h2><Truck size={22} /> {tr('Purchase orders', 'បញ្ជាទិញចូល')}</h2>
      <div className="view-toggle" role="group" aria-label={tr('Show purchase orders', 'បង្ហាញបញ្ជាទិញចូល')}>
        {filters.map((entry) => <button key={entry.value} type="button" aria-pressed={filter === entry.value} onClick={() => { setFilter(entry.value); setReceiving(undefined); }}>{entry.label}</button>)}
      </div>
      <ErrorBox>{problem}</ErrorBox>
      <ListState loading={purchases.loading} error={purchases.error} empty={!purchases.data.length} emptyText={tr('No purchase orders here.', 'គ្មានបញ្ជាទិញចូលនៅទីនេះ។')} />
      <div className="po-list">{purchases.data.map((purchase) => {
        const open = ['OPEN', 'PARTIAL'].includes(purchase.status);
        const seeCost = purchase.lines.some((line) => line.unit_cost !== undefined);
        return <article key={purchase.id} className={'po-card' + (purchase.id === receiving ? ' chosen' : '')} aria-labelledby={'po-' + purchase.id}>
          <header><h3 id={'po-' + purchase.id} className="mono">{purchase.number}</h3>
            <span className="status-chip capital" data-tone={open ? 'wait' : purchase.status === 'RECEIVED' ? 'good' : 'info'}>{statusName(purchase.status)}</span>
            <span className="muted">{purchase.supplier_name} · {time(purchase.created_at)}</span></header>
          <TableScroll label={purchase.number}><table><thead><tr><th scope="col">{tr('Item', 'ទំនិញ')}</th><th scope="col" className="numeric">{tr('Ordered', 'បានបញ្ជា')}</th>
            <th scope="col" className="numeric">{tr('Received', 'បានទទួល')}</th><th scope="col" className="numeric">{tr('Still due', 'នៅខ្វះ')}</th>{seeCost && <th scope="col" className="numeric">{tr('Unit cost', 'ថ្លៃមួយឯកតា')}</th>}</tr></thead>
            <tbody>{purchase.lines.map((line) => <tr key={line.id}><th scope="row">{line.name}<small>{line.sku}{line.track_serial ? ' · ' + tr('serial', 'ស៊េរី') : ''}</small></th>
              <td className="numeric">{line.quantity}</td><td className="numeric">{line.received}</td><td className="numeric">{remaining(line)}</td>
              {seeCost && <td className="numeric">{line.unit_cost ? amount(line.unit_cost, line.currency) : '—'}</td>}</tr>)}</tbody></table></TableScroll>
          {purchase.receipts.length > 0 && <details><summary>{tr('Receipts', 'ការទទួល')} ({purchase.receipts.length})</summary><ul className="receipt-list">
            {purchase.receipts.map((receipt) => <li key={receipt.reference}>{time(receipt.created_at)} · {receipt.actor} · {receipt.accepted} {tr('accepted', 'ទទួលយក')}, {receipt.rejected} {tr('quarantined', 'ដាក់ដោយឡែក')}</li>)}
          </ul></details>}
          {open && <div className="button-row">
            <button type="button" className="button primary" aria-expanded={purchase.id === receiving} onClick={() => setReceiving(purchase.id === receiving ? undefined : purchase.id)}><ScanLine size={17} />{purchase.id === receiving ? tr('Hide receiving', 'លាក់ការទទួល') : tr('Receive items', 'ទទួលទំនិញ')}</button>
            {manage && <button type="button" className="button secondary" onClick={() => setClosing(purchase)}>{tr('Close order', 'បិទការបញ្ជា')}</button>}
          </div>}
          {purchase.id === receiving && current && <ReceiveForm purchase={current} done={() => { setReceiving(undefined); void purchases.load(); void refresh(); }} />}
        </article>;
      })}</div>
      <ConfirmDialog open={!!closing} title={tr('Close this purchase order?', 'បិទបញ្ជាទិញចូលនេះ?')} busy={busy} confirmDisabled={!closeReason.trim()} confirmLabel={tr('Close order', 'បិទការបញ្ជា')}
        onConfirm={() => void close()} onCancel={() => { setClosing(undefined); setCloseReason(''); }}>
        <p>{tr('Items not yet received will no longer be expected. What was received stays in stock.', 'ទំនិញដែលមិនទាន់ទទួល នឹងមិនរង់ចាំទៀតទេ។ អ្វីដែលបានទទួល នៅក្នុងស្តុកដដែល។')}</p>
        <Field label={tr('Reason (required)', 'មូលហេតុ (ចាំបាច់)')}><input value={closeReason} maxLength={240} onChange={(event) => setCloseReason(event.target.value)} /></Field>
      </ConfirmDialog>
    </section>
    {canCreate && <CreatePurchase suppliers={suppliers.data.filter((entry) => entry.active)} created={() => { setFilter('OPEN'); void purchases.load(); }} />}
    <Suppliers list={suppliers} manage={manage} />
  </div>;
}

type LineEntry = { accepted: string; rejected: string; devices: DeviceRow[]; scan: string };

function ReceiveForm({ purchase, done }: { purchase: Purchase; done: () => void }) {
  const { tr } = useStore();
  const lines = purchase.lines.filter((line) => remaining(line) > 0);
  const [entries, setEntries] = useState<Record<number, LineEntry>>(() => Object.fromEntries(lines.map((line) => [line.id, { accepted: '0', rejected: '0', devices: [], scan: '' }])));
  const [uploading, setUploading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const key = useRef<RequestKey | undefined>(undefined);
  const allDevices = Object.values(entries).flatMap((entry) => entry.devices);
  const problems = deviceProblems(allDevices);
  const update = (line: number, change: Partial<LineEntry>) => setEntries((current) => ({ ...current, [line]: { ...current[line], ...change } }));
  const updateDevice = (line: number, rowKey: string, change: Partial<DeviceRow>) => setEntries((current) => ({
    ...current, [line]: { ...current[line], devices: current[line].devices.map((row) => row.key === rowKey ? { ...row, ...change } : row) },
  }));
  const describe = (codes: string[]) => codes.map((code) => {
    const [kind, value] = code.split(':');
    if (kind === 'serial') return tr('Serial: 3–100 letters, digits, dots, slashes or hyphens.', 'ស៊េរី៖ អក្សរ លេខ ចុច សញ្ញា/ ឬ - ពី 3 ដល់ 100។');
    if (kind === 'imei') return tr('IMEI', 'IMEI') + ' ' + value + ' ' + tr('fails its check digit.', 'ខ្ទង់ពិនិត្យមិនត្រឹមត្រូវ។');
    if (kind === 'repeated') return value + ' ' + tr('is entered twice.', 'បានបញ្ចូលពីរដង។');
    if (kind === 'battery') return tr('Battery health is a whole number 0–100.', 'សុខភាពថ្មជាលេខគត់ 0–100។');
    if (kind === 'known') return value + ' ' + tr('is already recorded for another device.', 'បានកត់ត្រាសម្រាប់ឧបករណ៍ផ្សេងរួចហើយ។');
    return tr('At most two IMEIs per device.', 'IMEI អតិបរមាពីរក្នុងមួយឧបករណ៍។');
  });
  function buildLines() {
    return lines.flatMap((line) => {
      const entry = entries[line.id];
      if (line.track_serial) {
        if (!entry.devices.length) return [];
        const accepted = entry.devices.filter((row) => row.accepted).length;
        return [{
          line: line.id, accepted, rejected: entry.devices.length - accepted,
          units: entry.devices.map((row) => ({
            serial_number: row.serial.trim(), imeis: row.imeis, accepted: row.accepted,
            ...(row.grade.trim() && { condition_grade: row.grade.trim() }),
            ...(row.battery.trim() && { battery_health: Number(row.battery) }),
            ...(row.notes.trim() && { inspection: { notes: row.notes.trim() } }),
            ...(row.history.trim() && { history: row.history.trim() }),
            ...(row.warranty.trim() && { warranty_months: Number(row.warranty) }),
            ...(row.terms.trim() && { warranty_terms: row.terms.trim() }),
            ...(row.photos.trim() && { images: photoUrls(row.photos) }),
          })),
        }];
      }
      const accepted = Number(entry.accepted) || 0;
      const rejected = Number(entry.rejected) || 0;
      return accepted || rejected ? [{ line: line.id, accepted, rejected, units: [] }] : [];
    });
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (uploading || Object.keys(problems).length) return;
    const payload = buildLines();
    if (!payload.length) { setProblem(tr('Enter at least one received item.', 'បញ្ចូលទំនិញដែលបានទទួលយ៉ាងហោចណាស់មួយ។')); return; }
    for (const entry of payload) {
      const line = lines.find((candidate) => candidate.id === entry.line)!;
      if (entry.accepted + entry.rejected > remaining(line)) { setProblem(line.sku + ': ' + tr('more than the', 'លើសពី') + ' ' + remaining(line) + ' ' + tr('still due.', 'ដែលនៅខ្វះ។')); return; }
    }
    key.current = requestKey(key.current, payload);
    setBusy(true); setProblem('');
    try { await api('admin/purchases/' + purchase.id + '/receive/', { json: { reference: key.current.reference, lines: payload } }); done(); }
    catch (error) { setProblem((error as Error).message); } finally { setBusy(false); }
  }
  return <form className="form-stack receive-form" onSubmit={submit} aria-label={tr('Receive', 'ទទួល') + ' ' + purchase.number}>
    <p className="muted">{tr('Record what arrived. Accepted items become sellable at once; anything failing inspection goes to quarantine. Sending the same receipt twice records it once.', 'កត់ត្រាអ្វីដែលបានមកដល់។ ទំនិញទទួលយកអាចលក់ភ្លាម។ ទំនិញមិនឆ្លងការត្រួតពិនិត្យ ដាក់ដោយឡែក។ ការផ្ញើការទទួលដដែលពីរដង កត់ត្រាតែម្តង។')}</p>
    {lines.map((line) => {
      const entry = entries[line.id];
      return <fieldset key={line.id} className="editor-section receive-line">
        <legend>{line.name} <span className="muted">· {line.sku} · {tr('still due', 'នៅខ្វះ')} {remaining(line)}</span></legend>
        {line.track_serial ? <>
          <Field label={tr('Scan or type: serial, then IMEI(s). Press Enter after each scan.', 'ស្កេន ឬវាយ៖ ស៊េរី រួច IMEI។ ចុច Enter ក្រោយស្កេននីមួយៗ។')}>
            <span className="input-icon"><ScanLine size={18} /><input value={entry.scan} autoComplete="off" spellCheck={false} disabled={!canScan(entry.devices, remaining(line))}
              onChange={(event) => update(line.id, { scan: event.target.value })}
              onKeyDown={(event) => {
                if (event.key !== 'Enter') return;
                event.preventDefault();
                if (!entry.scan.trim()) return;
                const devices = applyScan(entry.devices, entry.scan, remaining(line));
                // A refused scan stays in the field so the person sees it was not taken.
                if (devices === entry.devices) { setProblem(line.sku + ': ' + tr('all devices still due are entered; scan only an IMEI for the last one.', 'ឧបករណ៍ដែលនៅខ្វះបានបញ្ចូលគ្រប់ហើយ; ស្កេនតែ IMEI សម្រាប់ឧបករណ៍ចុងក្រោយ។')); return; }
                setProblem('');
                update(line.id, { devices, scan: '' });
              }} /></span>
          </Field>
          <p className="muted" role="status">{entry.devices.length} / {remaining(line)} {tr('devices entered', 'ឧបករណ៍បានបញ្ចូល')}</p>
          {entry.devices.length > 0 && <ol className="device-entry">{entry.devices.map((row, index) => {
            const rowProblems = problems[row.key] ?? [];
            const id = 'device-' + row.key;
            return <li key={row.key} className={rowProblems.length ? 'has-problem' : undefined}>
              <div className="device-entry-main">
                <span className="device-index">{index + 1}</span>
                <Field label={tr('Serial', 'ស៊េរី')}><input className="mono" value={row.serial} aria-invalid={rowProblems.length > 0} aria-describedby={rowProblems.length ? id + '-problems' : undefined} onChange={(event) => updateDevice(line.id, row.key, { serial: event.target.value.toUpperCase() })} /></Field>
                <Field label="IMEI 1"><input className="mono" inputMode="numeric" maxLength={15} value={row.imeis[0] ?? ''} onChange={(event) => updateDevice(line.id, row.key, { imeis: [event.target.value.replace(/\D/g, ''), row.imeis[1] ?? ''].filter(Boolean) })} /></Field>
                <Field label="IMEI 2"><input className="mono" inputMode="numeric" maxLength={15} value={row.imeis[1] ?? ''} onChange={(event) => updateDevice(line.id, row.key, { imeis: [row.imeis[0] ?? '', event.target.value.replace(/\D/g, '')].filter(Boolean) })} /></Field>
                <Field label={tr('Outcome', 'លទ្ធផល')}><select value={row.accepted ? 'accept' : 'quarantine'} onChange={(event) => updateDevice(line.id, row.key, { accepted: event.target.value === 'accept' })}>
                  <option value="accept">{tr('Accept', 'ទទួលយក')}</option><option value="quarantine">{tr('Quarantine', 'ដាក់ដោយឡែក')}</option></select></Field>
                <button type="button" className="icon-button" aria-label={tr('Remove device', 'ដកឧបករណ៍') + ' ' + (row.serial || index + 1)} onClick={() => update(line.id, { devices: entry.devices.filter((candidate) => candidate.key !== row.key) })}><Trash2 size={17} /></button>
              </div>
              {rowProblems.length > 0 && <ul id={id + '-problems'} className="error-text device-problems">{describe(rowProblems).map((text) => <li key={text}>{text}</li>)}</ul>}
              <details><summary>{tr('Inspection, warranty and photos', 'ការត្រួតពិនិត្យ ការធានា និងរូបថត')}</summary><div className="form-stack">
                <div className="field-group">
                  <Field label={tr('Condition grade', 'ចំណាត់ថ្នាក់សភាព')}><input maxLength={30} value={row.grade} onChange={(event) => updateDevice(line.id, row.key, { grade: event.target.value })} /></Field>
                  <Field label={tr('Battery health % (blank if unknown)', 'សុខភាពថ្ម % (ទុកទទេបើមិនដឹង)')}><input type="number" min="0" max="100" step="1" value={row.battery} onChange={(event) => updateDevice(line.id, row.key, { battery: event.target.value })} /></Field>
                  <Field label={tr('Warranty months', 'ខែធានា')}><input type="number" min="0" max="120" step="1" value={row.warranty} onChange={(event) => updateDevice(line.id, row.key, { warranty: event.target.value })} /></Field>
                </div>
                <Field label={tr('Inspection findings', 'លទ្ធផលត្រួតពិនិត្យ')}><textarea maxLength={1000} value={row.notes} onChange={(event) => updateDevice(line.id, row.key, { notes: event.target.value })} /></Field>
                <Field label={tr('Known repair history', 'ប្រវត្តិជួសជុលដែលបានដឹង')}><textarea maxLength={8000} value={row.history} onChange={(event) => updateDevice(line.id, row.key, { history: event.target.value })} /></Field>
                <Field label={tr('Device warranty terms', 'លក្ខខណ្ឌធានាឧបករណ៍')}><textarea maxLength={5000} value={row.terms} onChange={(event) => updateDevice(line.id, row.key, { terms: event.target.value })} /></Field>
                <PhotoLinks purpose="device" value={row.photos} onChange={(value) => updateDevice(line.id, row.key, { photos: value })} busy={uploading} setBusy={setUploading} />
              </div></details>
            </li>;
          })}</ol>}
          {entry.devices.length < remaining(line) && <button type="button" className="button secondary" onClick={() => update(line.id, { devices: [...entry.devices, newDevice()] })}>{tr('Add a device by hand', 'បន្ថែមឧបករណ៍ដោយដៃ')}</button>}
        </> : <div className="field-group">
          <Field label={tr('Accepted (sellable)', 'ទទួលយក (អាចលក់)')}><input type="number" min="0" max={remaining(line)} step="1" value={entry.accepted} onChange={(event) => update(line.id, { accepted: event.target.value })} /></Field>
          <Field label={tr('Failed inspection (quarantine)', 'មិនឆ្លងការត្រួតពិនិត្យ (ដាក់ដោយឡែក)')}><input type="number" min="0" max={remaining(line)} step="1" value={entry.rejected} onChange={(event) => update(line.id, { rejected: event.target.value })} /></Field>
        </div>}
      </fieldset>;
    })}
    <ErrorBox>{problem}</ErrorBox>
    {Object.keys(problems).length > 0 && <p className="error-text" role="alert">{tr('Fix the highlighted devices before recording the receipt.', 'កែឧបករណ៍ដែលបានសម្គាល់ មុនកត់ត្រាការទទួល។')}</p>}
    <div className="button-row"><button className="button primary" disabled={busy || uploading || Object.keys(problems).length > 0}>{busy ? tr('Recording…', 'កំពុងកត់ត្រា…') : tr('Record receipt', 'កត់ត្រាការទទួល')}</button></div>
  </form>;
}

type DraftLine = { key: number; variant: string; quantity: string; cost: string };
let draftCounter = 0;
const draftLine = (): DraftLine => ({ key: ++draftCounter, variant: '', quantity: '1', cost: '' });

function CreatePurchase({ suppliers, created }: { suppliers: Supplier[]; created: () => void }) {
  const { tr, lang } = useStore();
  const stock = useList<Stock>('admin/inventory/');
  const [supplier, setSupplier] = useState('');
  const [lines, setLines] = useState<DraftLine[]>(() => [draftLine()]);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [notice, setNotice] = useState('');
  const variants = new Map(stock.data.map((item) => [String(item.variant), item]));
  const totals = new Map<string, number>();
  for (const line of lines) {
    const item = variants.get(line.variant);
    if (item && line.cost) totals.set(item.currency, (totals.get(item.currency) ?? 0) + Number(line.cost) * Number(line.quantity || 0));
  }
  const change = (key: number, value: Partial<DraftLine>) => setLines((current) => current.map((line) => line.key === key ? { ...line, ...value } : line));
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setProblem(''); setNotice('');
    try {
      const order = await api<Purchase>('admin/purchases/', { json: { supplier: Number(supplier), lines: lines.map((line) => ({ variant: Number(line.variant), quantity: Number(line.quantity), unit_cost: line.cost })) } });
      setLines([draftLine()]); setSupplier(''); setNotice(tr('Created', 'បានបង្កើត') + ' ' + order.number); created();
    } catch (error) { setProblem((error as Error).message); } finally { setBusy(false); }
  }
  const chosen = new Set(lines.map((line) => line.variant));
  return <section className="panel form-stack"><h2>{tr('Create purchase order', 'បង្កើតការបញ្ជាទិញចូល')}</h2>
    <ErrorBox>{problem}</ErrorBox>{notice && <p className="success-note" role="status">{notice}</p>}
    <form className="form-stack" onSubmit={submit}>
      <Field label={tr('Supplier', 'អ្នកផ្គត់ផ្គង់')}><select required value={supplier} onChange={(event) => setSupplier(event.target.value)}><option value="">—</option>
        {suppliers.map((entry) => <option key={entry.id} value={entry.id}>{entry.name}</option>)}</select></Field>
      {lines.map((line, index) => {
        const item = variants.get(line.variant);
        return <fieldset key={line.key} className="po-line"><legend className="sr-only">{tr('Line', 'ជួរ')} {index + 1}</legend>
          <Field label={tr('Item', 'ទំនិញ')}><select required value={line.variant} onChange={(event) => change(line.key, { variant: event.target.value })}><option value="">—</option>
            {stock.data.map((entry) => <option key={entry.id} value={entry.variant} disabled={chosen.has(String(entry.variant)) && String(entry.variant) !== line.variant}>{entry.product} · {entry.name} · {entry.sku}</option>)}</select></Field>
          <Field label={tr('Quantity', 'ចំនួន')}><input type="number" min="1" max="10000" step="1" required value={line.quantity} onChange={(event) => change(line.key, { quantity: event.target.value })} /></Field>
          <Field label={tr('Unit cost', 'ថ្លៃមួយឯកតា') + (item ? ' (' + item.currency + ')' : '')}><input type="number" min="0" step={item?.currency === 'KHR' ? '1' : '0.01'} required value={line.cost} onChange={(event) => change(line.key, { cost: event.target.value })} /></Field>
          {lines.length > 1 && <button type="button" className="icon-button" aria-label={tr('Remove line', 'ដកជួរ') + ' ' + (index + 1)} onClick={() => setLines((current) => current.filter((candidate) => candidate.key !== line.key))}><Trash2 size={17} /></button>}
        </fieldset>;
      })}
      {totals.size > 0 && <p>{tr('Order value', 'តម្លៃការបញ្ជា')}: {[...totals].map(([currency, value]) => amount(value, currency, lang)).join(' + ')}</p>}
      <div className="button-row"><button type="button" className="button secondary" onClick={() => setLines((current) => [...current, draftLine()])}>{tr('Add line', 'បន្ថែមជួរ')}</button>
        <button className="button primary" disabled={busy}>{tr('Create order', 'បង្កើតការបញ្ជាទិញ')}</button></div>
    </form>
  </section>;
}

function Suppliers({ list, manage }: { list: ReturnType<typeof useList<Supplier>>; manage: boolean }) {
  const { tr } = useStore();
  const [editing, setEditing] = useState<number>();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  async function save(path: string, json: Record<string, unknown>, method: string, after: () => void) {
    setBusy(true); setProblem('');
    try { await api(path, { json, method }); after(); void list.load(); } catch (error) { setProblem((error as Error).message); } finally { setBusy(false); }
  }
  const fields = (form: HTMLFormElement) => {
    const data = new FormData(form);
    return { name: String(data.get('name') ?? '').trim(), email: String(data.get('email') ?? '').trim(), phone: String(data.get('phone') ?? '').trim(), active: data.get('active') !== null };
  };
  const row = (entry: Supplier): ReactNode => editing === entry.id
    ? <tr key={entry.id}><td colSpan={5}><form className="inline-form" onSubmit={(event) => { event.preventDefault(); void save('admin/suppliers/' + entry.id + '/', fields(event.currentTarget), 'PATCH', () => setEditing(undefined)); }}>
      <Field label={tr('Name', 'ឈ្មោះ')}><input name="name" required maxLength={120} defaultValue={entry.name} /></Field>
      <Field label={tr('Email', 'អ៊ីមែល')}><input name="email" type="email" defaultValue={entry.email} /></Field>
      <Field label={tr('Phone', 'ទូរសព្ទ')}><input name="phone" type="tel" maxLength={30} defaultValue={entry.phone} /></Field>
      <label className="check-field"><input name="active" type="checkbox" defaultChecked={entry.active} />{tr('Active', 'សកម្ម')}</label>
      <button className="button primary" disabled={busy}>{tr('Save', 'រក្សាទុក')}</button><button type="button" className="button secondary" onClick={() => setEditing(undefined)}>{tr('Cancel', 'បោះបង់')}</button>
    </form></td></tr>
    : <tr key={entry.id}><th scope="row">{entry.name}</th><td>{entry.email || '—'}</td><td>{entry.phone || '—'}</td>
      <td>{entry.active ? tr('Active', 'សកម្ម') : <span className="muted">{tr('Inactive', 'អសកម្ម')}</span>}</td>
      <td>{manage && <button type="button" className="plain-button" onClick={() => setEditing(entry.id)}>{tr('Edit', 'កែ')}<span className="sr-only"> {entry.name}</span></button>}</td></tr>;
  return <section className="panel form-stack"><h2>{tr('Suppliers', 'អ្នកផ្គត់ផ្គង់')}</h2><ErrorBox>{problem}</ErrorBox>
    <ListState loading={list.loading} error={list.error} empty={!list.data.length} />
    {list.data.length > 0 && <TableScroll label={tr('Suppliers', 'អ្នកផ្គត់ផ្គង់')}><table><thead><tr><th scope="col">{tr('Name', 'ឈ្មោះ')}</th><th scope="col">{tr('Email', 'អ៊ីមែល')}</th>
      <th scope="col">{tr('Phone', 'ទូរសព្ទ')}</th><th scope="col">{tr('Status', 'ស្ថានភាព')}</th><th scope="col"><span className="sr-only">{tr('Actions', 'សកម្មភាព')}</span></th></tr></thead>
      <tbody>{list.data.map(row)}</tbody></table></TableScroll>}
    {manage && <form className="inline-form" onSubmit={(event) => { event.preventDefault(); const form = event.currentTarget; void save('admin/suppliers/', fields(form), 'POST', () => form.reset()); }}>
      <Field label={tr('Supplier name', 'ឈ្មោះអ្នកផ្គត់ផ្គង់')}><input name="name" required maxLength={120} /></Field><Field label={tr('Email', 'អ៊ីមែល')}><input name="email" type="email" /></Field>
      <Field label={tr('Phone', 'ទូរសព្ទ')}><input name="phone" type="tel" maxLength={30} /></Field><input type="hidden" name="active" value="on" />
      <button className="button secondary" disabled={busy}>{tr('Add supplier', 'បន្ថែមអ្នកផ្គត់ផ្គង់')}</button>
    </form>}
  </section>;
}
