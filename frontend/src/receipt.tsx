import { useEffect, useState } from 'react';
import { ArrowLeft, Printer } from 'lucide-react';
import { Link, useParams } from 'react-router-dom';
import { amount, api, ApiError, isEmployee, type ReceiptDocument } from './api';
import { businessDateTime } from './customer-order';
import { useStore } from './store';
import { Empty, ErrorBox, PageTitle } from './ui';
import './receipt.css';

const methodName: Record<string, [string, string]> = {
  CASH: ['Cash', 'សាច់ប្រាក់'], PICKUP: ['Cash at pickup', 'សាច់ប្រាក់ពេលមកយក'], COD: ['Cash on delivery', 'បង់ពេលទទួល'],
  KHQR: ['KHQR · ABA PayWay', 'KHQR · ABA PayWay'], KHQR_MOCK: ['KHQR demo (no money moved)', 'KHQR សាកល្បង (គ្មានប្រាក់ពិត)'],
};
const channelName: Record<string, [string, string]> = { POS: ['In store', 'នៅហាង'], ONLINE: ['Online', 'អនឡាញ'] };

/**
 * BR-19 receipt, printable on any printer (A4 or an 80 mm roll). Reading or printing it never changes the order.
 * D-16 is not approved, so it is titled "Receipt" and shows only the store details the owner entered.
 */
export function ReceiptPage() {
  const { id = '' } = useParams();
  const { user, session, lang, tr } = useStore();
  const [receipt, setReceipt] = useState<ReceiptDocument>();
  const [problem, setProblem] = useState('');
  useEffect(() => {
    if (!user) return;
    const request = new AbortController();
    api<ReceiptDocument>('orders/' + encodeURIComponent(id) + '/receipt/', { signal: request.signal, cache: 'no-store' })
      .then(setReceipt)
      .catch((failure) => {
        if (request.signal.aborted) return;
        setProblem(failure instanceof ApiError && failure.status === 409
          ? tr('A receipt is issued once the payment is verified.', 'បង្កាន់ដៃចេញបន្ទាប់ពីការទូទាត់ត្រូវបានផ្ទៀងផ្ទាត់។')
          : (failure as Error).message);
      });
    return () => request.abort();
  }, [id, user, tr]);

  if (session) return <div className="wrap page"><p role="status">{tr('Loading session…', 'កំពុងផ្ទុក…')}</p></div>;
  if (!user) return <div className="wrap page"><Empty to={'/account'} action={tr('Sign in', 'ចូល')}>{tr('Sign in to see this receipt.', 'សូមចូលដើម្បីមើលបង្កាន់ដៃនេះ។')}</Empty></div>;
  const back = isEmployee(user) && receipt?.channel === 'POS' ? '/pos' : '/orders/' + id;
  const money = (value: string) => amount(value, receipt?.currency, lang);
  const paid = receipt?.payments.reduce((sum, payment) => sum + Number(payment.amount), 0) ?? 0;
  const refunded = receipt?.refunds.reduce((sum, refund) => sum + Number(refund.amount), 0) ?? 0;
  return <div className="wrap page receipt-page">
    <PageTitle actions={<div className="button-row print-action">
      <Link className="button secondary" to={back}><ArrowLeft size={17} aria-hidden="true" />{tr('Back', 'ត្រឡប់')}</Link>
      {receipt && <button type="button" className="button primary" onClick={() => window.print()}><Printer size={17} aria-hidden="true" />{tr('Print', 'បោះពុម្ព')}</button>}
    </div>}>{tr('Receipt', 'បង្កាន់ដៃ')}</PageTitle>
    <ErrorBox>{problem}</ErrorBox>
    {!receipt && !problem && <p role="status">{tr('Loading receipt…', 'កំពុងផ្ទុកបង្កាន់ដៃ…')}</p>}
    {receipt && <article className="receipt" aria-labelledby="receipt-title">
      <header className="receipt-store">
        <strong>{receipt.store.name || tr('Store name not set', 'មិនទាន់កំណត់ឈ្មោះហាង')}</strong>
        {receipt.store.address && <span>{receipt.store.address}</span>}
        {receipt.store.phone && <span>{tr('Tel', 'ទូរសព្ទ')} {receipt.store.phone}</span>}
      </header>
      <h2 id="receipt-title">{tr('Receipt', 'បង្កាន់ដៃ')} <span>{receipt.number}</span></h2>
      <dl className="receipt-meta">
        <div><dt>{tr('Date', 'កាលបរិច្ឆេទ')}</dt><dd><time dateTime={receipt.issued_at}>{businessDateTime(receipt.issued_at, lang, true)}</time></dd></div>
        <div><dt>{tr('Order', 'ការបញ្ជាទិញ')}</dt><dd>{receipt.order_number}</dd></div>
        <div><dt>{tr('Channel', 'ឆានែល')}</dt><dd>{(channelName[receipt.channel] ?? [receipt.channel, receipt.channel])[lang === 'km' ? 1 : 0]}</dd></div>
        {receipt.served_by && <div><dt>{tr('Served by', 'បម្រើដោយ')}</dt><dd>{receipt.served_by}</dd></div>}
        {receipt.customer_name && <div><dt>{tr('Customer', 'អតិថិជន')}</dt><dd>{receipt.customer_name}</dd></div>}
        <div><dt>{tr('Currency', 'រូបិយប័ណ្ណ')}</dt><dd>{receipt.currency}</dd></div>
      </dl>
      <table className="receipt-lines">
        <caption className="sr-only">{tr('Items', 'ទំនិញ')}</caption>
        <thead><tr><th scope="col">{tr('Item', 'ទំនិញ')}</th><th scope="col">{tr('Qty', 'ចំនួន')}</th><th scope="col">{tr('Price', 'តម្លៃ')}</th><th scope="col">{tr('Total', 'សរុប')}</th></tr></thead>
        <tbody>{receipt.lines.map((line, index) => <tr key={line.sku + index}>
          <td><strong>{line.name}</strong><small>SKU {line.sku}</small>
            {line.devices.map((device) => <small key={device}>{tr('Serial', 'លេខស៊េរី')} {device}</small>)}
            {line.warranty_months > 0 && <small>{tr(`Warranty ${line.warranty_months} months`, `ធានា ${line.warranty_months} ខែ`)}{line.warranty_ends ? ' · ' + tr('until ', 'ដល់ ') + line.warranty_ends : ''}</small>}
            {Number(line.discount) > 0 && <small>{tr('Discount', 'បញ្ចុះតម្លៃ')} −{money(line.discount)}</small>}</td>
          <td>{line.quantity}</td><td>{money(line.unit_price)}</td><td>{money(line.total)}</td>
        </tr>)}</tbody>
      </table>
      <dl className="receipt-totals">
        <div><dt>{tr('Subtotal', 'សរុបរង')}</dt><dd>{money(receipt.subtotal)}</dd></div>
        {Number(receipt.discount) > 0 && <div><dt>{tr('Discount', 'បញ្ចុះតម្លៃ')}</dt><dd>−{money(receipt.discount)}</dd></div>}
        {Number(receipt.shipping) > 0 && <div><dt>{tr('Delivery', 'ដឹកជញ្ជូន')}</dt><dd>{money(receipt.shipping)}</dd></div>}
        {Number(receipt.tax) > 0 && <div><dt>{tr('Tax', 'ពន្ធ')}</dt><dd>{money(receipt.tax)}</dd></div>}
        <div className="receipt-grand"><dt>{tr('Total', 'សរុប')}</dt><dd>{money(receipt.total)}</dd></div>
      </dl>
      <section className="receipt-payments" aria-label={tr('Payments', 'ការទូទាត់')}>
        {receipt.payments.map((payment, index) => <dl key={index}>
          <div><dt>{(methodName[payment.method] ?? [payment.method, payment.method])[lang === 'km' ? 1 : 0]}</dt><dd>{money(payment.amount)}</dd></div>
          {payment.cash_received && <div><dt>{tr('Cash received', 'សាច់ប្រាក់ទទួល')}</dt><dd>{money(payment.cash_received)}</dd></div>}
          {payment.change && <div><dt>{tr('Change', 'ប្រាក់អាប់')}</dt><dd>{money(payment.change)}</dd></div>}
          {payment.reference && <div><dt>{tr('Reference', 'លេខយោង')}</dt><dd>{payment.reference}</dd></div>}
        </dl>)}
        {refunded > 0 && <dl><div><dt>{tr('Refunded', 'បានសង')}</dt><dd>−{money(String(refunded))}</dd></div>
          <div><dt>{tr('Net paid', 'បង់សុទ្ធ')}</dt><dd>{money(String(paid - refunded))}</dd></div></dl>}
      </section>
      {receipt.store.receipt_note && <p className="receipt-note">{receipt.store.receipt_note}</p>}
      <p className="receipt-copy">{tr('Reprinted copies show the same details as the original.', 'ច្បាប់ចម្លងបង្ហាញព័ត៌មានដូចច្បាប់ដើម។')}</p>
    </article>}
  </div>;
}
