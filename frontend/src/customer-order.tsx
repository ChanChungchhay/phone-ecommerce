import { useEffect, useState, type CSSProperties } from 'react';
import { Check } from 'lucide-react';
import { statusTone } from './access';
import { api, statusName, type Order, type OrderTimelineEvent, type StatusChange } from './api';
import { useStore } from './store';
import { ErrorBox, TableScroll } from './ui';
import './customer.css';

const statuses: Record<string, [string, string]> = {
  PENDING: ['Pending', 'កំពុងរង់ចាំ'],
  CONFIRMED: ['Confirmed', 'បានបញ្ជាក់'],
  PROCESSING: ['Processing', 'កំពុងរៀបចំ'],
  SHIPPED: ['Shipped', 'បានផ្ញើ'],
  READY_FOR_PICKUP: ['Ready for pickup', 'រួចរាល់សម្រាប់មកយក'],
  COMPLETED: ['Completed', 'បានបញ្ចប់'],
  CANCELLED: ['Cancelled', 'បានបោះបង់'],
  RETURNED: ['Returned', 'បានប្រគល់ត្រឡប់'],
  UNPAID: ['Unpaid', 'មិនទាន់បានបង់ប្រាក់'],
  PAID: ['Paid', 'បានបង់ប្រាក់'],
  FAILED: ['Failed', 'បានបរាជ័យ'],
  EXPIRED: ['Expired', 'បានផុតកំណត់'],
  REVIEW: ['Under review', 'កំពុងពិនិត្យ'],
  UNKNOWN: ['Awaiting verification', 'កំពុងរង់ចាំការផ្ទៀងផ្ទាត់'],
  PENDING_REVIEW: ['Under review', 'កំពុងពិនិត្យ'],
  PARTIALLY_REFUNDED: ['Partially refunded', 'បានសងប្រាក់មួយផ្នែក'],
  REFUNDED: ['Refunded', 'បានសងប្រាក់'],
  UNFULFILLED: ['Awaiting fulfillment', 'កំពុងរង់ចាំការប្រគល់'],
  FULFILLED: ['Fulfilled', 'បានប្រគល់ទំនិញ'],
  ACCEPTED: ['Accepted', 'បានទទួលយក'],
  REJECTED: ['Rejected', 'បានបដិសេធ'],
  TIMEOUT: ['Timed out', 'អស់ពេលរង់ចាំ'],
  SUCCESS: ['Success', 'ជោគជ័យ'],
  RETRY: ['Retry', 'ព្យាយាមម្ដងទៀត'],
  PLACED: ['Order placed', 'បានដាក់ការបញ្ជាទិញ'],
  PAYMENT_VERIFIED: ['Payment verified', 'បានផ្ទៀងផ្ទាត់ការទូទាត់'],
  PAYMENT_FAILED: ['Payment failed', 'ការទូទាត់បានបរាជ័យ'],
  PAYMENT_EXPIRED: ['Payment expired', 'ការទូទាត់បានផុតកំណត់'],
  PAYMENT_REVIEW: ['Payment under review', 'ការទូទាត់កំពុងត្រូវបានពិនិត្យ'],
  PAYMENT_RETRIED: ['New payment attempt', 'បានចាប់ផ្តើមការទូទាត់ម្ដងទៀត'],
  PAYMENT_RECONCILED: ['Payment reconciled', 'បានផ្ទៀងផ្ទាត់បញ្ជីការទូទាត់'],
  RETURN_RECORDED: ['Return recorded', 'បានកត់ត្រាការប្រគល់ត្រឡប់'],
  REFUND_RECORDED: ['Refund recorded', 'បានកត់ត្រាការសងប្រាក់'],
  REFUND_DUE: ['Refund due', 'ត្រូវសងប្រាក់វិញ'],
};

export function orderStatus(value: string, lang: string) {
  const translation = statuses[value];
  return translation ? translation[lang === 'km' ? 1 : 0] : statusName(value);
}

export function businessDateTime(value: string, lang: string, withTime = false) {
  const dateOnly = /^\d{4}-\d{2}-\d{2}$/.test(value);
  const date = new Date(dateOnly ? value + 'T00:00:00+07:00' : value);
  if (Number.isNaN(date.valueOf())) return value;
  return new Intl.DateTimeFormat(lang === 'km' ? 'km-KH-u-ca-gregory' : 'en-GB', {
    dateStyle: 'medium', timeStyle: withTime ? 'short' : undefined, timeZone: 'Asia/Phnom_Penh',
  }).format(date);
}

export function OrderTimeline({ orderId, version }: { orderId: number; version: string }) {
  const { lang, tr } = useStore();
  const [events, setEvents] = useState<OrderTimelineEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [problem, setProblem] = useState('');
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setProblem('');
    api<{ results: OrderTimelineEvent[] }>('orders/' + orderId + '/timeline/', { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setEvents(data.results); })
      .catch((error: Error) => { if (!controller.signal.aborted) setProblem(error.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [orderId, version, retry]);

  return <section className="panel form-stack print-action">
    <div className="section-title"><h2>{tr('Order history', 'ប្រវត្តិនៃការបញ្ជាទិញ')}</h2><small>{tr('Cambodia time', 'ម៉ោងកម្ពុជា')}</small></div>
    {loading && events.length === 0 && <p role="status">{tr('Loading order history…', 'កំពុងផ្ទុកប្រវត្តិការបញ្ជាទិញ…')}</p>}
    {problem && <><ErrorBox>{problem}</ErrorBox><button className="button secondary" type="button" onClick={() => setRetry((current) => current + 1)}>{tr('Reload history', 'ផ្ទុកប្រវត្តិម្ដងទៀត')}</button></>}
    {!loading && !problem && events.length === 0 && <p className="muted">{tr('No order updates yet.', 'មិនទាន់មានព័ត៌មានថ្មីអំពីការបញ្ជាទិញទេ។')}</p>}
    {!!events.length && <ol className="order-timeline" role="list" aria-busy={loading}>
      {events.map((entry, index) => <li key={entry.id} aria-current={index === events.length - 1 ? 'step' : undefined}>
        <strong>{orderStatus(entry.event, lang)}</strong>
        <time dateTime={entry.occurred_at}>{businessDateTime(entry.occurred_at, lang, true)}</time>
      </li>)}
    </ol>}
  </section>;
}

const fields: Record<string, [string, string]> = {
  status: ['Order', 'ការបញ្ជាទិញ'], payment_status: ['Payment', 'ការទូទាត់'], fulfillment_status: ['Fulfillment', 'ការប្រគល់'],
};
const actors: Record<string, [string, string]> = { CUSTOMER: ['Customer', 'អតិថិជន'], STAFF: ['Store', 'ហាង'], SYSTEM: ['Automatic', 'ស្វ័យប្រវត្តិ'] };

/** Every recorded change of the order, payment and fulfillment states, oldest first (state-machines.md). */
export function StatusHistory({ orderId, version, staff }: { orderId: number; version: string; staff: boolean }) {
  const { lang, tr } = useStore();
  const [changes, setChanges] = useState<StatusChange[]>();
  const [problem, setProblem] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    api<StatusChange[]>('orders/' + orderId + '/history/', { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) { setChanges(data); setProblem(''); } })
      .catch((error: Error) => { if (!controller.signal.aborted) setProblem(error.message); });
    return () => controller.abort();
  }, [orderId, version]);
  if (!problem && !changes?.length) return null;
  const word = (map: Record<string, [string, string]>, key: string) => map[key]?.[lang === 'km' ? 1 : 0] ?? statusName(key);
  return <details className="panel form-stack print-action">
    <summary><strong>{tr('Status changes', 'ការផ្លាស់ប្តូរស្ថានភាព')}</strong> <small className="muted">({changes?.length ?? 0})</small></summary>
    <ErrorBox>{problem}</ErrorBox>
    {!!changes?.length && <TableScroll label={tr('Status changes', 'ការផ្លាស់ប្តូរស្ថានភាព')}><table className="status-changes">
      <thead><tr><th scope="col">{tr('When', 'ពេលវេលា')}</th><th scope="col">{tr('What', 'អ្វី')}</th><th scope="col">{tr('Change', 'ការផ្លាស់ប្តូរ')}</th><th scope="col">{tr('By', 'ដោយ')}</th></tr></thead>
      <tbody>{changes.map((change) => <tr key={change.id}>
        <td><time dateTime={change.occurred_at}>{businessDateTime(change.occurred_at, lang, true)}</time></td>
        <td>{word(fields, change.field)}</td>
        <td>{change.from_status ? orderStatus(change.from_status, lang) + ' → ' : ''}{orderStatus(change.to_status, lang)}{change.reason && <small className="muted"><br />{change.reason}</small>}</td>
        <td>{staff && change.actor ? change.actor : word(actors, change.actor_type)}</td>
      </tr>)}</tbody>
    </table></TableScroll>}
  </details>;
}

/** A small colored label for an order or payment status. The word is always shown, so color is never the only cue. */
export function StatusChip({ value }: { value: string | undefined }) {
  const { lang } = useStore();
  return <span className="status-chip" data-tone={statusTone(value)}>{orderStatus(value || '', lang)}</span>;
}

const progressIndex: Record<string, number> = { PENDING: 0, CONFIRMED: 1, PROCESSING: 2, SHIPPED: 3, READY_FOR_PICKUP: 3, COMPLETED: 4 };

/** Where a delivery or pickup order is now: placed, confirmed, being prepared, on its way or ready, done. */
export function OrderProgress({ order }: { order: Pick<Order, 'status' | 'fulfillment_method'> }) {
  const { tr } = useStore();
  const step = progressIndex[order.status];
  if (order.fulfillment_method === 'IN_STORE' || step === undefined) return null;
  const pickup = order.fulfillment_method === 'PICKUP';
  const steps = [
    tr('Placed', 'បានដាក់'),
    tr('Confirmed', 'បានបញ្ជាក់'),
    tr('Preparing', 'កំពុងរៀបចំ'),
    pickup ? tr('Ready for pickup', 'រួចរាល់សម្រាប់មកយក') : tr('On the way', 'កំពុងដឹកជញ្ជូន'),
    pickup ? tr('Collected', 'បានមកយក') : tr('Delivered', 'បានប្រគល់'),
  ];
  return <ol className="order-progress" aria-label={tr('Order progress', 'វឌ្ឍនភាពការបញ្ជាទិញ')} style={{ '--progress': step / (steps.length - 1) } as CSSProperties}>
    {steps.map((name, index) => {
      const state = index < step || order.status === 'COMPLETED' ? 'done' : index === step ? 'current' : 'next';
      return <li key={index} data-state={state} aria-current={index === step ? 'step' : undefined}>
        <span className="order-progress-dot" aria-hidden="true">{state === 'done' ? <Check size={14} strokeWidth={3} /> : index + 1}</span>
        <span>{name}{state === 'done' && <span className="sr-only"> {tr('(done)', '(រួចរាល់)')}</span>}</span>
      </li>;
    })}
  </ol>;
}
