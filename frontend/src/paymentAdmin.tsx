import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { ArrowLeft, ArrowRight, CircleAlert, FlaskConical, RefreshCw, Search } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { has } from './access';
import { amount, api, newKey, type Shift } from './api';
import { businessDateTime, orderStatus, StatusChip } from './customer-order';
import { useStore } from './store';
import { ErrorBox, Field, TableScroll } from './ui';
import './paymentAdmin.css';

type Money = { amount: string; currency: string };
type Attempt = Money & {
  id: number; order_id: number; order_number: string; payment_status: string; status: string; method: string;
  provider: string; provider_reference: string | null; created_at: string; verified_at: string | null; has_exception: boolean;
};
type Balance = {
  rail: string; currency: string; captured: string; refunded: string; net: string; recorded: string | null; difference: string | null;
};
type Ledger = {
  day: string; count: number; page_size: number; open_count: number; results: Attempt[]; balances: Balance[]; shifts: Shift[];
};
type Issue = {
  id: number; kind: string; status: string; reason: string; created_at: string; resolved_at?: string;
  resolved_by_id?: number; evidence_recorded: boolean;
};
type Detail = Attempt & {
  events: (Money & { id: number; kind: string; created_at: string })[];
  exceptions: Issue[];
  refunds: (Money & { id: number; provider_reference: string | null; status: string; completed_at: string | null })[];
  settlements: (Money & { id: number; reference: string; kind: string; business_date: string; refund_id: number | null; actor_id: number })[];
  jobs: { id: number; kind: string; state: string; tries: number; due_at: string }[];
  mock_enabled: boolean; can_resolve?: boolean; remitted: boolean; reason: string; retry_of_id?: number;
};

const labels: Record<string, [string, string]> = {
  CASH: ['Cash', 'សាច់ប្រាក់'], PICKUP: ['Pay at pickup', 'បង់ពេលមកយក'], COD: ['COD', 'បង់ពេលប្រគល់'],
  GATEWAY: ['Gateway', 'ច្រកទូទាត់'], KHQR_MOCK: ['Demo KHQR', 'KHQR សាកល្បង'], KHQR: ['KHQR · ABA PayWay', 'KHQR · ABA PayWay'],
  NOTIFIED: ['Provider notice (not proof)', 'ដំណឹងពីអ្នកផ្ដល់សេវា (មិនមែនភស្តុតាង)'],
  REFUND: ['Refund', 'សងប្រាក់'], REMITTANCE: ['Remittance', 'ប្រាក់ប្រគល់'], SETTLEMENT: ['Settlement', 'ទូទាត់បញ្ជី'],
  MISMATCH: ['Details differ', 'ព័ត៌មានខុសគ្នា'], UNRESOLVED: ['Needs review', 'ត្រូវការពិនិត្យ'],
  SETTLEMENT_MISMATCH: ['Statement difference', 'ភាពខុសគ្នាក្នុងរបាយការណ៍'],
  REFUND_FAILED: ['Refund failed', 'សងប្រាក់មិនបានសម្រេច'], LATE: ['Late payment', 'ការទូទាត់យឺត'],
  REFUND_UNKNOWN: ['Refund awaiting verification', 'ការសងប្រាក់កំពុងរង់ចាំការផ្ទៀងផ្ទាត់'],
  STALE: ['Outdated event', 'ព្រឹត្តិការណ៍ចាស់'], CREATE: ['Create payment', 'បង្កើតការទូទាត់'],
  VERIFY: ['Verify payment', 'ផ្ទៀងផ្ទាត់ការទូទាត់'], READY: ['Queued', 'ក្នុងជួររង់ចាំ'],
  RUNNING: ['In progress', 'កំពុងដំណើរការ'], DONE: ['Done', 'បានបញ្ចប់'],
  DOUBLE_CHARGE: ['Double charge', 'ការគិតប្រាក់ពីរដង'], DUPLICATE: ['Duplicate event', 'ព្រឹត្តិការណ៍ស្ទួន'],
  MISMATCH_AMOUNT: ['Wrong amount', 'ចំនួនប្រាក់ខុស'], MISMATCH_CURRENCY: ['Wrong currency', 'រូបិយប័ណ្ណខុស'],
  MISMATCH_MERCHANT: ['Wrong merchant', 'អ្នកលក់ខុស'], MISMATCH_REFERENCE: ['Wrong reference', 'លេខយោងខុស'],
  COLLECTION: ['Collected', 'បានប្រមូល'], RESOLVED_UNPAID: ['Verified unpaid', 'បានផ្ទៀងផ្ទាត់ថាមិនទាន់បង់'],
  RESOLVED_REFUNDED: ['Refund verified', 'បានផ្ទៀងផ្ទាត់ការសងប្រាក់'],
};

const khmerReasons: Record<string, string> = {
  MISMATCH: 'លេខយោង អ្នកលក់ រូបិយប័ណ្ណ ឬចំនួនប្រាក់មិនត្រូវគ្នា។',
  LATE: 'បានទទួលប្រាក់ក្រោយពេលការទូទាត់ត្រូវបានបិទ ឬការកក់បានផុតកំណត់។ ត្រូវសងប្រាក់វិញ។',
  DOUBLE_CHARGE: 'បានផ្ទៀងផ្ទាត់ការទូទាត់មួយរួចហើយ។ សូមសងប្រាក់ដែលបានគិតលើស។',
  TIMEOUT: 'អ្នកផ្តល់សេវាមិនទាន់បញ្ជាក់ស្ថានភាពចុងក្រោយទេ។',
  UNRESOLVED: 'ត្រូវពិនិត្យការទូទាត់ដោយផ្ទាល់។ សូមបន្តរក្សាទំនិញដែលបានកក់។',
  REFUND_FAILED: 'អ្នកផ្តល់សេវាបានបដិសេធការសងប្រាក់។ សូមពិនិត្យសមតុល្យមុនស្នើម្ដងទៀត។',
  REFUND_UNKNOWN: 'មិនទាន់អាចបញ្ជាក់លទ្ធផលសងប្រាក់បានទេ។ កុំសងប្រាក់ម្ដងទៀត។',
  SETTLEMENT_MISMATCH: 'ចំនួនប្រាក់ក្នុងរបាយការណ៍ខុសពីចំនួនប្រាក់ដែលបានផ្ទៀងផ្ទាត់។',
};

function label(key: string, lang: string) {
  return labels[key]?.[lang === 'km' ? 1 : 0] ?? orderStatus(key, lang);
}

function useLedgerData<T>(path: string) {
  const [version, setVersion] = useState(0);
  const [response, setResponse] = useState<{ key: string; data?: T; error?: string }>();
  const key = path + ':' + version;
  useEffect(() => {
    const controller = new AbortController();
    api<T>(path, { signal: controller.signal, cache: 'no-store' })
      .then((data) => { if (!controller.signal.aborted) setResponse({ key, data }); })
      .catch((error: Error) => { if (!controller.signal.aborted) setResponse({ key, error: error.message }); });
    return () => controller.abort();
  }, [path, key]);
  const current = response?.key === key;
  return {
    data: current ? response.data : undefined, error: current ? response.error : undefined, loading: !current,
    reload: () => setVersion((value) => value + 1),
  };
}

function DailyPreview({ ledger }: { ledger: Ledger }) {
  const { tr, lang } = useStore();
  const title = tr('Daily reconciliation', 'ផ្ទៀងផ្ទាត់ប្រចាំថ្ងៃ');
  return <section className="panel form-stack">
    <div className="ledger-title"><h2>{title}</h2><span className="muted">{businessDateTime(ledger.day, lang)} · Asia/Phnom_Penh</span></div>
    {!ledger.balances.length && <p className="muted">{tr('No verified amounts or statements for this day.', 'គ្មានប្រាក់ដែលបានផ្ទៀងផ្ទាត់ ឬរបាយការណ៍សម្រាប់ថ្ងៃនេះ។')}</p>}
    {!!ledger.balances.length && <>
      <TableScroll label={title}><table>
        <thead><tr><th>{tr('Method', 'វិធី')}</th>{[tr('Captured', 'បានទទួល'), tr('Refunded', 'បានសង'), tr('Net', 'សុទ្ធ'), tr('Statement net', 'សុទ្ធតាមរបាយការណ៍'), tr('Difference', 'ភាពខុសគ្នា')].map((title) => <th key={title} className="numeric">{title}</th>)}</tr></thead>
        <tbody>{ledger.balances.map((row) => <tr key={row.rail + row.currency}>
          <th scope="row">{label(row.rail, lang)} · {row.currency}</th>
          {[row.captured, row.refunded, row.net, row.recorded, row.difference].map((value, i) => <td key={i} className="numeric" data-variance={i === 4 && !!value && value !== '0.00'}>
            {value == null ? '—' : amount(value, row.currency, lang)}
          </td>)}
        </tr>)}</tbody>
      </table></TableScroll>
      <p className="muted">{tr('Statement net minus verified net. A payout on a later date can explain a difference. Cash is checked separately at shift close.', 'ចំនួនសុទ្ធតាមរបាយការណ៍ ដកចំនួនសុទ្ធដែលបានផ្ទៀងផ្ទាត់។ ការទូទាត់នៅថ្ងៃក្រោយអាចបង្កឱ្យមានភាពខុសគ្នា។ ផ្ទៀងផ្ទាត់សាច់ប្រាក់ពេលបិទវេន។')}</p>
    </>}
    {!!ledger.shifts.length && <div>
      <div className="ledger-title"><h3>{tr('Closed cash shifts', 'វេនសាច់ប្រាក់ដែលបានបិទ')}</h3>
        <Link className="subtle-link" to="/admin?tab=shifts">{tr('Review shifts', 'ពិនិត្យវេន')}</Link>
      </div>
      <TableScroll label={tr('Closing counts', 'ការរាប់ពេលបិទវេន')}><table>
        <thead><tr><th>{tr('Register', 'ម៉ាស៊ីនគិតលុយ')}</th><th className="numeric">{tr('Expected', 'រំពឹងទុក')}</th><th className="numeric">{tr('Counted', 'បានរាប់')}</th><th className="numeric">{tr('Difference', 'ភាពខុសគ្នា')}</th></tr></thead>
        <tbody>{ledger.shifts.map((shift) => <tr key={shift.id}><th scope="row">{shift.register} · #{shift.id}</th>
          {[shift.expected_count, shift.closing_count, shift.discrepancy].map((value, i) =>
            <td key={i} className="numeric" data-variance={i === 2 && value !== '0.00'}>{value == null ? '—' : amount(value, shift.currency, lang)}</td>)}
        </tr>)}</tbody>
      </table></TableScroll>
    </div>}
  </section>;
}

export function PaymentAdmin({ today, children }: { today: string; children: ReactNode }) {
  const [params] = useSearchParams();
  const id = params.get('attempt');
  return id && /^\d+$/.test(id)
    ? <PaymentDetail key={id} id={id} today={today} />
    : <PaymentList today={today}>{children}</PaymentList>;
}

function PaymentList({ today, children }: { today: string; children: ReactNode }) {
  const { tr, lang } = useStore();
  const [params, setParams] = useSearchParams();
  const day = params.get('day') || today;
  const scope = params.get('scope') || 'day';
  const search = params.get('search') || '';
  const page = Number(params.get('page')) || 1;
  const query = new URLSearchParams({ day, scope, search, page: String(page) });
  const { data, loading, error, reload } = useLedgerData<Ledger>('admin/payments/?' + query);
  const change = (values: Record<string, string>) =>
    setParams({ tab: 'payments', day, scope, search, ...values });
  const scopes = [
    ['day', tr('Selected day', 'ថ្ងៃដែលបានជ្រើស')], ['pending', tr('Awaiting verification', 'រង់ចាំផ្ទៀងផ្ទាត់')],
    ['open', tr('Open exceptions', 'បញ្ហាមិនទាន់ដោះស្រាយ')], ['all', tr('All dates', 'គ្រប់កាលបរិច្ឆេទ')],
  ];
  const title = tr('Payment attempts', 'ការព្យាយាមទូទាត់');
  return <div className="stack payment-ledger">
    <section className="panel form-stack">
      <div className="ledger-title"><h2>{title}</h2>
        <button className="button secondary" disabled={loading} onClick={reload}><RefreshCw size={16} aria-hidden />{tr('Refresh', 'ផ្ទុកឡើងវិញ')}</button>
      </div>
      <form className="inline-form" onSubmit={(event) => {
        event.preventDefault();
        change({ search: String(new FormData(event.currentTarget).get('search') || '').trim() });
      }}>
        <Field label={tr('Business date', 'កាលបរិច្ឆេទអាជីវកម្ម')}><input type="date" value={day} max={today} onChange={(e) => { if (e.target.value) change({ day: e.target.value, scope: 'day' }); }} /></Field>
        <Field className="ledger-search" label={tr('Order number or provider reference', 'លេខបញ្ជាទិញ ឬលេខយោងអ្នកផ្តល់សេវា')}><input type="search" key={search} name="search" defaultValue={search} maxLength={120} /></Field>
        <button className="button primary"><Search size={16} aria-hidden />{tr('Search', 'ស្វែងរក')}</button>
      </form>
      <div className="chip-row">
        {scopes.map(([key, name]) => <button className="filter-chip" key={key} aria-pressed={scope === key} onClick={() => change({ scope: key })}>
          {name}{key === 'open' && data ? ' · ' + data.open_count : ''}
        </button>)}
      </div>
      {scope !== 'day' && <p className="muted">{tr('This list includes all dates. The daily preview below uses the selected business date.', 'បញ្ជីនេះរួមបញ្ចូលគ្រប់កាលបរិច្ឆេទ។ តារាងប្រចាំថ្ងៃខាងក្រោមប្រើថ្ងៃដែលបានជ្រើស។')}</p>}
      {loading && <p role="status">{tr('Loading payments…', 'កំពុងផ្ទុកការទូទាត់…')}</p>}
      <ErrorBox>{error}</ErrorBox>
      {data && !data.count && <p role="status" className="muted">{tr('No payments match these filters.', 'គ្មានការទូទាត់ត្រូវនឹងតម្រងនេះទេ។')}</p>}
      {data && !!data.count && <>
        <TableScroll label={title}><table>
          <thead><tr><th>{tr('Order and attempt', 'បញ្ជាទិញ និងការព្យាយាម')}</th><th>{tr('Method', 'វិធី')}</th>
            <th>{tr('Status', 'ស្ថានភាព')}</th><th className="numeric">{tr('Amount', 'ចំនួនប្រាក់')}</th></tr></thead>
          <tbody>{data.results.map((row) => <tr key={row.id}>
            <td><Link className="subtle-link ledger-link" to={'/admin?tab=payments&' + query + '&attempt=' + row.id}>
              {row.order_number} · #{row.id}<ArrowRight size={15} aria-hidden /></Link>
              <small className="muted">{businessDateTime(row.created_at, lang, true)}</small></td>
            <td>{label(row.method, lang)}</td>
            <td><StatusChip value={row.status} />{row.has_exception && <small className="ledger-warning"><CircleAlert aria-hidden size={14} /> {tr('Needs review', 'ត្រូវការពិនិត្យ')}</small>}</td>
            <td className="numeric">{amount(row.amount, row.currency, lang)}</td>
          </tr>)}</tbody>
        </table></TableScroll>
        {data.count > data.page_size && <div className="button-row">
          <button className="button secondary" disabled={page <= 1} onClick={() => change({ page: String(page - 1) })}>{tr('Previous', 'មុន')}</button>
          <span>{page} / {Math.ceil(data.count / data.page_size)}</span>
          <button className="button secondary" disabled={page * data.page_size >= data.count} onClick={() => change({ page: String(page + 1) })}>{tr('Next', 'បន្ទាប់')}</button>
        </div>}
      </>}
    </section>
    {data && <DailyPreview ledger={data} />}
    {children}
  </div>;
}

type Mutation = (url: string, body: object, notice: string) => void;
type Actions = { payment: Detail; send: Mutation };

function EvidenceField() {
  const { tr } = useStore();
  return <Field label={tr('Evidence ID', 'លេខយោងភស្តុតាង')}>
    <input name="evidence" minLength={3} maxLength={120} autoComplete="off" required />
  </Field>;
}

function SettlementForm({ payment, send, today }: Actions & { today: string }) {
  const { tr, lang } = useStore();
  if (!payment.verified_at || !['PAID', 'REFUNDED', 'PARTIALLY_REFUNDED'].includes(payment.status)
      || ['PICKUP', 'CASH'].includes(payment.method)) return null;
  const capture = !payment.remitted && !payment.settlements.some((s) => !s.refund_id);
  const refunds = payment.refunds.filter((r) => r.status === 'COMPLETED' && !payment.settlements.some((s) => s.refund_id === r.id));
  if (!capture && !refunds.length) return null;
  const kind = payment.method === 'COD' ? 'REMITTANCE' : 'SETTLEMENT';
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const refund = form.get('refund_id');
    if (!refund) form.delete('refund_id');
    send('admin/payments/' + payment.id + '/settlements/', { ...Object.fromEntries(form), currency: payment.currency },
      tr('Statement entry recorded. Check the review list for differences.', 'បានកត់ត្រារបាយការណ៍។ សូមពិនិត្យបញ្ជីបញ្ហា។'));
  }
  return <details className="payment-fold">
    <summary>{tr('Record a statement entry', 'កត់ត្រារបាយការណ៍')}</summary>
    <form onSubmit={submit} className="form-stack">
      <p className="muted">{tr('Record the actual statement amount once. A difference opens a review. Enter reference IDs only, never account or card details.', 'កត់ត្រាចំនួនប្រាក់ពិតក្នុងរបាយការណ៍តែម្តង។ ភាពខុសគ្នានឹងត្រូវពិនិត្យ។ បញ្ចូលតែលេខយោង កុំបញ្ចូលព័ត៌មានគណនី ឬកាត។')}</p>
      <div className="ledger-fields">
        <Field label={tr('Verified entry', 'កំណត់ត្រាដែលបានផ្ទៀងផ្ទាត់')}><select name="refund_id">
          {capture && <option value="">{label(kind, lang)} · {amount(payment.amount, payment.currency, lang)}</option>}
          {refunds.map((r) => <option key={r.id} value={r.id}>{label('REFUND', lang)} #{r.id} · {amount(r.amount, r.currency, lang)}</option>)}
        </select></Field>
        <Field label={tr('Statement date', 'ថ្ងៃរបាយការណ៍')}><input type="date" name="business_date" max={today} defaultValue={today} required /></Field>
        <Field label={tr('Recorded amount', 'ចំនួនប្រាក់ក្នុងរបាយការណ៍') + ' · ' + payment.currency}><input name="amount" type="number" inputMode="decimal" required min={payment.currency === 'KHR' ? '1' : '0.01'} step={payment.currency === 'KHR' ? '1' : '0.01'} /></Field>
        <Field label={tr('Statement reference', 'លេខយោងរបាយការណ៍')}><input name="reference" required maxLength={120} autoComplete="off" /></Field>
        <EvidenceField />
      </div>
      <button className="button primary">{tr('Record entry', 'កត់ត្រា')}</button>
    </form>
  </details>;
}

function ExceptionReview({ payment, send }: Actions) {
  const { user, tr, lang } = useStore();
  const [reference] = useState(newKey);
  const needsRefund = !!payment.verified_at;
  const pendingRefund = payment.refunds.some((r) => r.status === 'PENDING');
  const reviewing = payment.status === 'REVIEW';
  // Simulator reviews need payment staff in development; a real KHQR payment needs the owner (Phase 10).
  const simulated = payment.provider === 'mock';
  const mayResolve = payment.can_resolve ?? payment.mock_enabled;
  function resolve(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    send('payments/resolve/', {
      order_id: payment.order_id, attempt_id: payment.id, reference, evidence: form.get('evidence'),
      resolution: needsRefund ? 'REFUNDED' : 'UNPAID', ...(form.has('fail') && { mock_refund_failure: true }),
    }, tr('Review submitted. Check the attempt and refund history below.', 'បានដាក់ស្នើការពិនិត្យ។ សូមពិនិត្យប្រវត្តិការទូទាត់ និងការសងប្រាក់។'));
  }
  if (!payment.exceptions.length && !reviewing) return null;
  return <section className="panel form-stack">
    <h2>{tr('Exception review', 'ពិនិត្យបញ្ហា')}</h2>
    {payment.exceptions.map((issue) => <div key={issue.id} className="ledger-issue">
      <div className="ledger-title">
        <strong>{label(issue.kind, lang)} · #{issue.id}</strong>
        {issue.status === 'OPEN' ? <span className="ledger-warning"><CircleAlert size={15} aria-hidden /> {tr('Open', 'មិនទាន់ដោះស្រាយ')}</span>
          : <span>{tr('Resolved', 'បានដោះស្រាយ')}{issue.resolved_by_id && ' · #' + issue.resolved_by_id}</span>}
      </div>
      <small className="muted">{businessDateTime(issue.resolved_at || issue.created_at, lang, true)}
        {issue.evidence_recorded && ' · ' + tr('Evidence recorded', 'បានកត់ត្រាភស្តុតាង')}</small>
      <p>{lang === 'km' ? khmerReasons[issue.kind] ?? issue.reason : issue.reason}</p>
      {issue.status === 'OPEN' && !['REVIEW', 'PENDING', 'UNKNOWN', 'PENDING_REVIEW'].includes(payment.status)
        && !['REFUND_UNKNOWN', 'DOUBLE_CHARGE', 'LATE'].includes(issue.kind) &&
        <form className="inline-form" onSubmit={(e) => {
          e.preventDefault();
          send('admin/payment-exceptions/' + issue.id + '/acknowledge/', Object.fromEntries(new FormData(e.currentTarget)),
            tr('Review saved. Payment status is unchanged.', 'បានរក្សាទុកការពិនិត្យ។ ស្ថានភាពទូទាត់មិនផ្លាស់ប្តូរ។'));
        }}><EvidenceField /><button className="button secondary">{tr('Acknowledge only', 'កត់សម្គាល់តែប៉ុណ្ណោះ')}</button></form>}
    </div>)}
    {reviewing && !simulated && !mayResolve && <p>{tr('Only the owner can settle a KHQR payment by hand, with bank evidence.', 'មានតែម្ចាស់ហាងទេដែលអាចដោះស្រាយការទូទាត់ KHQR ដោយដៃ ជាមួយភស្តុតាងធនាគារ។')}</p>}
    {reviewing && mayResolve && (pendingRefund
      ? <p role="status">{tr('Refund verification is pending.', 'រង់ចាំផ្ទៀងផ្ទាត់ការសងប្រាក់។')}</p>
      : needsRefund && !has(user, 'refund_orders')
        ? <p>{tr('A staff member with refund permission must review this charge.', 'បុគ្គលិកដែលមានសិទ្ធិសងប្រាក់ត្រូវពិនិត្យការគិតប្រាក់នេះ។')}</p>
        : <form className="form-stack" onSubmit={resolve}>
          <p>{simulated ? (needsRefund
            ? tr('A verified extra or late charge needs a demo refund. Check the evidence before continuing.', 'ការគិតប្រាក់បន្ថែម ឬយឺតដែលបានផ្ទៀងផ្ទាត់ត្រូវសងប្រាក់សាកល្បង។ សូមពិនិត្យភស្តុតាងជាមុន។')
            : tr('Only resolve as unpaid after checking independent evidence. An expired hold may be released.', 'បញ្ជាក់ថាមិនទាន់បង់ តែក្រោយពិនិត្យភស្តុតាងឯករាជ្យ។ ស្តុកដែលកក់ផុតកំណត់អាចត្រូវដោះលែង។'))
            : needsRefund
              ? tr('Refund this charge from the bank or PayWay merchant portal first, then record the refund reference here. A screenshot alone is not evidence.', 'សងប្រាក់ពីធនាគារ ឬវិបផតថលអាជីវករ PayWay ជាមុនសិន បន្ទាប់មកកត់ត្រាលេខយោងនៅទីនេះ។ រូបថតអេក្រង់តែមួយមិនមែនជាភស្តុតាងទេ។')
              : tr('Confirm on the bank statement or PayWay merchant portal that no money arrived. The server closes the code and asks PayWay again first.', 'បញ្ជាក់លើរបាយការណ៍ធនាគារ ឬវិបផតថលអាជីវករ PayWay ថាគ្មានប្រាក់ចូល។ ម៉ាស៊ីនមេនឹងបិទកូដ ហើយសួរ PayWay ម្ដងទៀតជាមុន។')}</p>
          <EvidenceField />
          {needsRefund && simulated && <label className="ledger-check"><input type="checkbox" name="fail" />{tr('Test a refund failure', 'សាកល្បងការសងប្រាក់បរាជ័យ')}</label>}
          <button className="button primary">{simulated
            ? (needsRefund ? tr('Request demo refund', 'ស្នើសងប្រាក់សាកល្បង') : tr('Resolve demo as unpaid', 'បញ្ជាក់ការសាកល្បងថាមិនទាន់បង់'))
            : (needsRefund ? tr('Record bank refund', 'កត់ត្រាការសងប្រាក់ពីធនាគារ') : tr('Settle as unpaid', 'បញ្ជាក់ថាមិនបានបង់'))}</button>
        </form>)}
  </section>;
}

function Simulation({ payment, send }: Actions) {
  const { tr, lang } = useStore();
  const [key] = useState(newKey);
  if (!payment.mock_enabled) return null;
  const scenarios = ['PENDING', 'SUCCESS', 'FAILED', 'TIMEOUT', 'EXPIRED', 'MISMATCH_AMOUNT', 'MISMATCH_CURRENCY',
    'MISMATCH_MERCHANT', 'MISMATCH_REFERENCE', 'LATE', 'DUPLICATE'];
  if (payment.status === 'PAID') scenarios.push('DOUBLE_CHARGE');
  return <section className="panel form-stack ledger-simulation">
    <h2><FlaskConical size={19} aria-hidden /> {tr('Demo gateway', 'ច្រកទូទាត់សាកល្បង')}</h2>
    <p>{tr('Simulation only. No money moves. The server checks the simulated provider before updating this order.', 'សម្រាប់សាកល្បងប៉ុណ្ណោះ។ គ្មានការផ្ទេរប្រាក់។ ម៉ាស៊ីនមេផ្ទៀងផ្ទាត់ច្រកសាកល្បងមុនកែប្រែបញ្ជាទិញ។')}</p>
    <form className="inline-form" onSubmit={(event) => {
      event.preventDefault();
      const outcome = String(new FormData(event.currentTarget).get('outcome'));
      send('payments/mock/confirm/', { order_id: payment.order_id, attempt_id: payment.id, outcome, event_reference: key + '-' + outcome },
        outcome === 'DOUBLE_CHARGE' ? tr('Check open exceptions for the extra charge.', 'សូមពិនិត្យបញ្ជីបញ្ហាសម្រាប់ការគិតប្រាក់បន្ថែម។')
          : tr('Simulation processed. Check the verified result below.', 'បានដំណើរការសាកល្បង។ ពិនិត្យលទ្ធផលខាងក្រោម។'));
    }}>
      <Field label={tr('Demo scenario', 'ករណីសាកល្បង')}><select name="outcome" defaultValue="" required>
        <option value="" disabled>{tr('Choose a scenario', 'ជ្រើសករណី')}</option>
        {scenarios.map((name) => <option value={name} key={name}>{label(name, lang)}</option>)}
      </select></Field>
      <button className="button secondary">{tr('Run simulation', 'ដំណើរការសាកល្បង')}</button>
    </form>
  </section>;
}

function PaymentDetail({ id, today }: { id: string; today: string }) {
  const { lang, user, tr } = useStore();
  const [params] = useSearchParams();
  const back = new URLSearchParams(params);
  back.delete('attempt');
  const { data, loading, error, reload } = useLedgerData<Detail>('admin/payments/' + id + '/');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [notice, setNotice] = useState('');
  async function send(path: string, json: object, message: string) {
    if (busy) return;
    setBusy(true); setProblem(''); setNotice('');
    try {
      await api(path, { json });
      setNotice(message); reload();
    } catch (err) { setProblem((err as Error).message); }
    finally { setBusy(false); }
  }
  return <div className="payment-ledger stack">
    <div className="ledger-title">
      <Link to={'/admin?' + back} className="subtle-link ledger-link"><ArrowLeft size={17} aria-hidden />{tr('Payment attempts', 'ការព្យាយាមទូទាត់')}</Link>
      <button className="button secondary" disabled={busy || loading} onClick={() => { setProblem(''); setNotice(''); reload(); }}><RefreshCw size={16} aria-hidden />{tr('Refresh', 'ផ្ទុកឡើងវិញ')}</button>
    </div>
    <ErrorBox>{problem || error}</ErrorBox>
    <div role="status" className="ledger-notice">{loading || busy ? tr('Checking records…', 'កំពុងពិនិត្យកំណត់ត្រា…') : notice}</div>
    {data && <fieldset disabled={busy} className="ledger-actions stack">
      <legend className="sr-only">{tr('Payment detail', 'ព័ត៌មានលម្អិតការទូទាត់')}</legend>
      <section className="panel form-stack">
        <div className="ledger-title">
          <h2>{label(data.method, lang)} · #{data.id}</h2>
          <strong className="ledger-total">{amount(data.amount, data.currency, lang)}</strong>
        </div>
        <dl className="ledger-fields">
          <div><dt>{tr('Attempt', 'ការព្យាយាម')}</dt><dd><StatusChip value={data.status} /></dd></div>
          <div><dt>{tr('Order payment', 'ការទូទាត់បញ្ជាទិញ')}</dt><dd><StatusChip value={data.payment_status} /></dd></div>
          <div><dt>{tr('Order', 'បញ្ជាទិញ')}</dt><dd>{has(user, 'view_orders')
            ? <Link className="subtle-link" to={'/orders/' + data.order_id}>{data.order_number}</Link> : data.order_number}</dd></div>
          <div><dt>{tr('Verified', 'បានផ្ទៀងផ្ទាត់')}</dt><dd>{data.verified_at ? businessDateTime(data.verified_at, lang, true) : '—'}</dd></div>
          <div><dt>{tr('Provider reference', 'លេខយោងអ្នកផ្ដល់សេវា')}</dt><dd>{data.provider_reference ?? '—'}</dd></div>
          {data.retry_of_id && <div><dt>{tr('Previous attempt', 'ការព្យាយាមមុន')}</dt><dd><Link className="subtle-link" to={'/admin?' + back + '&attempt=' + data.retry_of_id}>#{data.retry_of_id}</Link></dd></div>}
        </dl>
        {data.reason && data.status !== 'REVIEW' && <p className="muted">{lang !== 'km' ? data.reason
          : data.events.some((event) => event.kind.startsWith('RESOLVED_')) ? 'បានដោះស្រាយបញ្ហាទូទាត់។'
            : ['EXPIRED', 'FAILED'].includes(data.status) ? 'អ្នកផ្តល់សេវាបានបញ្ជាក់ថាមិនបានទទួលប្រាក់។' : data.reason}</p>}
      </section>
      <ExceptionReview key={data.refunds.length} payment={data} send={send} />
      <Simulation payment={data} send={send} />
      <section className="panel form-stack">
        <h2>{tr('Refunds and settlements', 'ការសងប្រាក់ និងការទូទាត់បញ្ជី')}</h2>
        {!data.refunds.length && !data.settlements.length && <p className="muted">{data.remitted
          ? tr('Previously recorded courier remittance.', 'បានកត់ត្រាប្រាក់ប្រគល់ពីក្រុមហ៊ុនដឹកជញ្ជូនរួចហើយ។')
          : tr('No entries yet.', 'មិនទាន់មានកំណត់ត្រា។')}</p>}
        {data.refunds.map((r) => <div className="ledger-title" key={r.id}>
          <div>{label('REFUND', lang)} #{r.id} · <StatusChip value={r.status} /><small className="muted">{r.provider_reference}</small></div>
          <strong>{amount(r.amount, r.currency, lang)}</strong>
        </div>)}
        {data.settlements.map((s) => <div className="ledger-title" key={s.id}>
          <div>{label(s.kind, lang)} · {s.reference}{s.refund_id && ' · #' + s.refund_id}
            <small className="muted">{s.business_date} · {tr('Staff', 'បុគ្គលិក')} #{s.actor_id} · {tr('Evidence recorded', 'បានកត់ត្រាភស្តុតាង')}</small></div>
          <strong>{amount(s.amount, s.currency, lang)}</strong>
        </div>)}
        <SettlementForm payment={data} today={today} send={send} />
      </section>
      <section className="panel form-stack">
        <h2>{tr('Payment events', 'ព្រឹត្តិការណ៍ទូទាត់')}</h2>
        {!data.events.length && <p className="muted">{tr('No events yet.', 'មិនទាន់មានព្រឹត្តិការណ៍។')}</p>}
        {data.events.map((entry) => <div className="ledger-title" key={entry.id}>
          <div>{label(entry.kind, lang)} · #{entry.id}<small className="muted">{businessDateTime(entry.created_at, lang, true)}</small></div>
          {entry.amount && entry.currency && <strong>{amount(entry.amount, entry.currency, lang)}</strong>}
        </div>)}
        {!!data.jobs.length && <details className="payment-fold"><summary>{tr('Verification jobs', 'ការងារផ្ទៀងផ្ទាត់')}</summary>
          {data.jobs.map((job) => <p key={job.id}>#{job.id} · {label(job.kind, lang)} · {label(job.state, lang)} · {tr('Attempts', 'ចំនួនព្យាយាម')} {job.tries}
            {job.state === 'READY' && ' · ' + businessDateTime(job.due_at, lang, true)}</p>)}
        </details>}
      </section>
    </fieldset>}
  </div>;
}
