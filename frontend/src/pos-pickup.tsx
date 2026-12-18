import { useState, type FormEvent } from 'react';
import { Banknote, PackageCheck, Printer, Search, X } from 'lucide-react';
import { Link } from 'react-router-dom';
import { amount, api, ApiError, orderAction, statusName, type Order } from './api';
import { statusTone } from './access';
import { checkTender, quickCash } from './pos-logic';
import { useStore } from './store';
import { ErrorBox, Field } from './ui';

type PickupProps = { online: boolean; shiftCurrency?: string; close: () => void; done: () => void };

/**
 * Collect an online pickup order at the till by its pickup code. The original order is paid and handed
 * over once; the till never creates a second sale for it.
 */
export function PickupPanel({ online, shiftCurrency, close, done }: PickupProps) {
  const { lang, tr } = useStore();
  const [code, setCode] = useState('');
  const [order, setOrder] = useState<Order>();
  const [cash, setCash] = useState('');
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);

  async function find(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !online) return;
    setBusy(true); setProblem(''); setOrder(undefined); setCash('');
    try { setOrder(await api<Order>('pos/pickup/', { json: { pickup_code: code.trim() } })); }
    catch (failure) {
      setProblem(failure instanceof ApiError && failure.status === 404
        ? tr('No pickup order has this code. Check the code on the customer’s message.', 'គ្មានការបញ្ជាទិញមកយកដែលមានកូដនេះទេ។ សូមពិនិត្យកូដក្នុងសាររបស់អតិថិជន។')
        : (failure as Error).message);
    } finally { setBusy(false); }
  }
  async function act(name: 'collect' | 'fulfill') {
    if (!order || busy || !online) return;
    setBusy(true); setProblem('');
    try {
      const data = name === 'collect' ? { pickup_code: code.trim(), cash_received: cash } : { pickup_code: code.trim() };
      setOrder(await orderAction(order.id, name, data));
      done();
    } catch (failure) { setProblem((failure as Error).message); }
    finally { setBusy(false); }
  }

  const due = order?.amount_due ?? '0.00';
  const owes = Number(due) > 0;
  const payAtStore = order?.payment_method === 'PICKUP';
  const tender = order ? checkTender(due, cash, order.currency) : null;
  const cashReady = !!order && payAtStore && owes && order.status === 'READY_FOR_PICKUP';
  const wrongShift = cashReady && shiftCurrency !== order!.currency;
  const canHandOver = !!order && !owes && order.status === 'READY_FOR_PICKUP';
  return <section className="panel form-stack pos-pickup" aria-labelledby="pos-pickup-title">
    <div className="section-title"><h2 id="pos-pickup-title"><PackageCheck size={21} aria-hidden="true" /> {tr('Pickup at the till', 'មកយកនៅតុគិតលុយ')}</h2>
      <button type="button" className="plain-button" onClick={close}><X size={16} aria-hidden="true" />{tr('Close', 'បិទ')}</button></div>
    <form className="inline-form" onSubmit={find}>
      <Field label={tr('Pickup code', 'កូដមកយក')}>
        <span className="input-icon"><Search size={18} aria-hidden="true" />
          <input value={code} onChange={(event) => setCode(event.target.value.toUpperCase())} required minLength={4} maxLength={60}
            autoComplete="off" autoCapitalize="characters" spellCheck={false} pattern="[A-Za-z0-9]+" autoFocus /></span>
      </Field>
      <button className="button primary" disabled={busy || !online}>{tr('Find order', 'រកការបញ្ជាទិញ')}</button>
    </form>
    <ErrorBox>{problem}</ErrorBox>
    {order && <div className="pos-pickup-order" aria-live="polite">
      <p className="inline-info"><strong>{order.number}</strong>
        <span className="status-chip" data-tone={statusTone(order.status)}>{statusName(order.status)}</span>
        <span className="status-chip" data-tone={statusTone(order.payment_status)}>{statusName(order.payment_status)}</span></p>
      {order.contact?.name && <p className="muted">{order.contact.name}</p>}
      <ul className="pos-pickup-lines">{order.items?.map((item) => <li key={item.id}>
        <span>{item.quantity} × {item.product_name || item.name || item.sku}</span><span>{amount(item.subtotal ?? '0', order.currency, lang)}</span></li>)}</ul>
      <div className="pos-totals">
        <div className="summary-line"><span>{tr('Order total', 'សរុបការបញ្ជាទិញ')}</span><span>{amount(order.total, order.currency, lang)}</span></div>
        <div className="summary-line order-total"><strong>{tr('Still to pay', 'នៅត្រូវបង់')}</strong><strong className="pos-grand-total">{amount(due, order.currency, lang)}</strong></div>
      </div>
      {order.status === 'COMPLETED' && <p className="success-text">{tr('Handed over. This order is complete.', 'បានប្រគល់។ ការបញ្ជាទិញនេះបានបញ្ចប់។')}</p>}
      {order.status !== 'READY_FOR_PICKUP' && order.status !== 'COMPLETED' && <p className="muted">{tr('This order is not ready for pickup yet.', 'ការបញ្ជាទិញនេះមិនទាន់រួចរាល់សម្រាប់មកយកទេ។')}</p>}
      {owes && !payAtStore && order.status === 'READY_FOR_PICKUP' && <p className="muted">{tr('This order was set to pay online. Wait for the online payment to be verified before handing it over.', 'ការបញ្ជាទិញនេះត្រូវបង់តាមអនឡាញ។ សូមរង់ចាំការផ្ទៀងផ្ទាត់មុនប្រគល់។')}</p>}
      {cashReady && <>
        <Field label={tr('Cash received', 'សាច់ប្រាក់ដែលបានទទួល') + ' (' + order.currency + ')'}>
          <input type="number" inputMode="decimal" min={due} step={order.currency === 'KHR' ? '1' : '0.01'} value={cash} onChange={(event) => setCash(event.target.value)} />
        </Field>
        <div className="chip-row" role="group" aria-label={tr('Quick cash amounts', 'ចំនួនសាច់ប្រាក់រហ័ស')}>
          {quickCash(due, order.currency).map((value, index) => <button type="button" key={value} className="filter-chip" aria-pressed={cash === value} onClick={() => setCash(value)}>
            {index === 0 ? tr('Exact', 'ចំនួនពិត') + ' ' : ''}{amount(value, order.currency, lang)}</button>)}
        </div>
        {tender?.ok && <p className="pos-change" role="status">{tr('Change', 'ប្រាក់អាប់')} <strong>{amount(tender.change, order.currency, lang)}</strong></p>}
        {wrongShift && <p className="muted">{tr(`Open a ${order.currency} shift to take this cash.`, `បើកវេន ${order.currency} ដើម្បីទទួលសាច់ប្រាក់នេះ។`)}</p>}
        <button type="button" className="button primary" disabled={busy || !online || !tender?.ok || wrongShift} onClick={() => void act('collect')}>
          <Banknote size={18} aria-hidden="true" />{tr('Take cash', 'ទទួលសាច់ប្រាក់')} · {amount(due, order.currency, lang)}</button>
      </>}
      {canHandOver && <button type="button" className="button primary" disabled={busy || !online} onClick={() => void act('fulfill')}>
        <PackageCheck size={18} aria-hidden="true" />{tr('Hand over the items', 'ប្រគល់ទំនិញ')}</button>}
      {order.receipt_number && <Link className="button secondary" to={'/orders/' + order.id + '/receipt'}><Printer size={18} aria-hidden="true" />{tr('Receipt', 'បង្កាន់ដៃ')} {order.receipt_number}</Link>}
    </div>}
  </section>;
}

/** QR sales this cashier started that are not finished: paid but not handed over, or still waiting. */
export function OpenSales({ sales, resume }: { sales: Order[]; resume: (order: Order) => void }) {
  const { lang, tr } = useStore();
  if (!sales.length) return null;
  return <section className="panel pos-open-sales" aria-labelledby="pos-open-title">
    <h2 id="pos-open-title">{tr('Unfinished sales', 'ការលក់មិនទាន់បញ្ចប់')}</h2>
    <ul>{sales.map((sale) => <li key={sale.id}>
      <span><strong>{sale.number}</strong> · {amount(sale.total, sale.currency, lang)}</span>
      <span className="status-chip" data-tone={statusTone(sale.payment_status)}>{sale.payment_status === 'PAID' ? tr('paid · hand over', 'បានបង់ · ប្រគល់') : statusName(sale.payment_status)}</span>
      <button type="button" className="button secondary" onClick={() => resume(sale)}>{tr('Resume', 'បន្ត')}</button>
    </li>)}</ul>
  </section>;
}
