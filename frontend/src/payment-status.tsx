import { useEffect, useState } from 'react';
import { CheckCircle2, CircleAlert, Clock3, Hourglass, RefreshCw, RotateCcw, Smartphone, WifiOff } from 'lucide-react';
import { amount, type Order } from './api';
import { businessDateTime, orderStatus } from './customer-order';
import { isDemo, paymentSeconds, paymentView, watchPayment } from './payment-state';
import { useStore } from './store';
import './payment-status.css';

/** Decorative modules only. They encode no URL, merchant or payment details. */
function DemoCode() {
  return <div className="demo-code" aria-hidden="true">
    <svg viewBox="0 0 25 25" fill="currentColor" shapeRendering="crispEdges">
      <defs>
        <pattern id="demo-modules" width="9" height="7" patternUnits="userSpaceOnUse">
          <path d="M0 1h2v1H0zM3 0h1v3H3zM5 1h3v1H5zM1 3h1v2H1zM5 3h2v2H5zM8 2h1v2H8zM3 4h1v1H3zM2 6h3v1H2zM7 5h1v2H7z" />
        </pattern>
      </defs>
      <rect width="25" height="25" fill="url(#demo-modules)" />
      {['0 0', '18 0', '0 18'].map((offset) => <g key={offset} transform={'translate(' + offset + ')'}>
        <rect width="7" height="7" fill="white" stroke="white" strokeWidth="2" />
        <rect x=".5" y=".5" width="6" height="6" fill="white" stroke="currentColor" />
        <rect x="2" y="2" width="3" height="3" />
      </g>)}
    </svg>
    <span>DEMO</span>
  </div>;
}

/** The provider's own KHQR image (ABA PayWay), served privately for the open attempt. Never drawn by SMCS. */
function ProviderCode({ order }: { order: Order }) {
  const { tr } = useStore();
  const handoff = order.payment_handoff;
  if (!handoff?.has_qr_image) return null;
  return <figure className="khqr-code">
    <img src={'/api/v1/orders/' + order.id + '/payments/qr/?attempt=' + handoff.attempt_id} width={220} height={220}
      alt={tr('KHQR code for this order. Scan it with a banking app.', 'កូដ KHQR សម្រាប់ការបញ្ជាទិញនេះ។ សូមស្កេនដោយកម្មវិធីធនាគារ។')} />
    {handoff.sandbox && <figcaption>{tr('SANDBOX · NO REAL MONEY', 'សាកល្បង · គ្មានប្រាក់ពិត')}</figcaption>}
  </figure>;
}

type Props = { order: Order; busy: boolean; stale: boolean; retry: (attemptId: number) => void; check?: () => void };

export function PaymentStatus({ order, busy, stale, retry, check }: Props) {
  const { lang, tr } = useStore();
  const [seconds, setSeconds] = useState(() => paymentSeconds(order, 0));
  useEffect(() => {
    const start = performance.now();
    const remaining = paymentSeconds(order, 0);
    setSeconds(remaining);
    if (!remaining || order.status !== 'PENDING') return;
    const timer = window.setInterval(() => {
      const next = paymentSeconds(order, performance.now() - start);
      setSeconds(next);
      if (!next) window.clearInterval(timer);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [order]);

  const view = paymentView(order, seconds);
  if (view.kind === 'hidden') return null;
  const kind = stale && (order.status === 'PENDING' || watchPayment(order)) ? 'stale' : view.kind;
  const demo = isDemo(order.payment_method);
  const sandbox = !demo && !!(order.payment_handoff?.sandbox ?? order.payment_sandbox);
  const live = demo ? null : {
    waiting: [
      tr('Scan to pay with KHQR', 'ស្កេនដើម្បីបង់ប្រាក់ដោយ KHQR'),
      order.payment_handoff?.has_qr_image
        ? tr('Scan this code with ABA Mobile or any KHQR banking app. This page updates once ABA PayWay confirms the payment.', 'ស្កេនកូដនេះដោយ ABA Mobile ឬកម្មវិធីធនាគារ KHQR ណាមួយ។ ទំព័រនេះនឹងធ្វើបច្ចុប្បន្នភាពពេល ABA PayWay បញ្ជាក់ការទូទាត់។')
        : tr('The code image is unavailable. On this phone, open ABA Mobile below, or retry once this code expires.', 'រូបកូដមិនអាចបង្ហាញបានទេ។ នៅលើទូរសព្ទនេះ សូមបើក ABA Mobile ខាងក្រោម ឬព្យាយាមម្ដងទៀតពេលកូដនេះផុតកំណត់។'),
    ],
    preparing: [tr('Preparing your KHQR code', 'កំពុងរៀបចំកូដ KHQR'), tr('Asking ABA PayWay for a code. Do not pay anywhere else meanwhile.', 'កំពុងស្នើកូដពី ABA PayWay។ សូមកុំបង់ប្រាក់នៅកន្លែងផ្សេងក្នុងពេលនេះ។')],
    verified: [
      tr('Payment verified', 'បានផ្ទៀងផ្ទាត់ការទូទាត់'),
      sandbox ? tr('ABA PayWay sandbox confirmed this payment. No real money moved.', 'ABA PayWay សាកល្បងបានបញ្ជាក់ការទូទាត់នេះ។ គ្មានការផ្ទេរប្រាក់ពិតទេ។')
        : tr('ABA PayWay confirmed this payment.', 'ABA PayWay បានបញ្ជាក់ការទូទាត់នេះ។'),
    ],
    failed: [tr('Payment not completed', 'ការទូទាត់មិនបានបញ្ចប់'), tr('ABA PayWay did not take this payment. No money was taken for this code.', 'ABA PayWay មិនបានទទួលការទូទាត់នេះទេ។ គ្មានប្រាក់ត្រូវបានកាត់សម្រាប់កូដនេះទេ។')],
    expired: [tr('KHQR code expired', 'កូដ KHQR បានផុតកំណត់'), tr('This code closed without a payment.', 'កូដនេះបានបិទដោយគ្មានការទូទាត់។')],
    ended: [
      tr('This KHQR code has expired', 'កូដ KHQR នេះបានផុតកំណត់'),
      tr('Do not pay with it now. The store is confirming the final status with ABA PayWay.', 'សូមកុំប្រើវាបង់ប្រាក់ទៀត។ ហាងកំពុងបញ្ជាក់ស្ថានភាពចុងក្រោយជាមួយ ABA PayWay។'),
    ],
    refunding: [tr('Refund in progress', 'កំពុងសងប្រាក់'), tr('The store is recording your refund.', 'ហាងកំពុងកត់ត្រាការសងប្រាក់របស់អ្នក។')],
    disabled: [tr('KHQR payment unavailable', 'ការទូទាត់ KHQR មិនអាចប្រើបាន'), tr('Contact the store about this order.', 'សូមទាក់ទងហាងអំពីការបញ្ជាទិញនេះ។')],
    closed: [orderStatus(order.payment_status, lang), tr('This order was paid by KHQR through ABA PayWay.', 'ការបញ្ជាទិញនេះប្រើ KHQR តាម ABA PayWay។')],
  } as Record<string, [string, string]>;
  const copy = live?.[kind] ?? {
    waiting: [
      tr('Waiting for verification', 'កំពុងរង់ចាំការផ្ទៀងផ្ទាត់'),
      tr('This demo code cannot accept money. The status updates automatically.', 'កូដសាកល្បងនេះមិនអាចទទួលប្រាក់បានទេ។ ស្ថានភាពនឹងផ្លាស់ប្តូរដោយស្វ័យប្រវត្តិ។'),
    ],
    verified: [
      tr('Test payment verified', 'បានផ្ទៀងផ្ទាត់ការទូទាត់សាកល្បង'),
      tr('The demo gateway confirmed this payment. No money moved.', 'ប្រព័ន្ធសាកល្បងបានបញ្ជាក់ការទូទាត់នេះ។ គ្មានការផ្ទេរប្រាក់ពិតប្រាកដទេ។'),
    ],
    failed: [tr('Test payment failed', 'ការទូទាត់សាកល្បងបានបរាជ័យ'), tr('The demo gateway declined this attempt.', 'ប្រព័ន្ធសាកល្បងបានបដិសេធការទូទាត់នេះ។')],
    expired: [tr('Demo code expired', 'កូដសាកល្បងបានផុតកំណត់'), tr('This attempt expired without a payment.', 'ការទូទាត់នេះបានផុតកំណត់ដោយគ្មានការបង់ប្រាក់។')],
    ended: [
      tr('Payment window ended', 'ពេលវេលាទូទាត់បានបញ្ចប់'),
      tr('Check the order status before placing another order. The store verifies any pending payment first.', 'សូមពិនិត្យស្ថានភាពមុនបញ្ជាទិញម្ដងទៀត។ ហាងផ្ទៀងផ្ទាត់ការទូទាត់ដែលកំពុងរង់ចាំជាមុនសិន។'),
    ],
    review: [
      tr('Payment under review', 'កំពុងពិនិត្យការទូទាត់'),
      tr('Wait for the store to check this payment. Do not try again or place another order.', 'សូមរង់ចាំហាងពិនិត្យការទូទាត់នេះ។ កុំទូទាត់ ឬបញ្ជាទិញម្ដងទៀត។'),
    ],
    refunding: [
      tr('Checking demo refund', 'កំពុងផ្ទៀងផ្ទាត់ការសងប្រាក់សាកល្បង'),
      tr('The refund is awaiting verification. Please wait before requesting another refund.', 'ការសងប្រាក់កំពុងរង់ចាំការផ្ទៀងផ្ទាត់។ សូមរង់ចាំមុនស្នើសុំការសងប្រាក់ម្ដងទៀត។'),
    ],
    checking: [tr('Checking payment status', 'កំពុងពិនិត្យស្ថានភាពទូទាត់'), tr('Wait for confirmation before trying again.', 'សូមរង់ចាំការបញ្ជាក់មុនព្យាយាមម្ដងទៀត។')],
    preparing: [tr('Checking payment status', 'កំពុងពិនិត្យស្ថានភាពទូទាត់'), tr('Wait for confirmation before trying again.', 'សូមរង់ចាំការបញ្ជាក់មុនព្យាយាមម្ដងទៀត។')],
    stale: [tr('Status unavailable', 'មិនអាចពិនិត្យស្ថានភាពបាន'), tr('Check your connection and refresh the status before trying again.', 'សូមពិនិត្យការតភ្ជាប់ ហើយធ្វើបច្ចុប្បន្នភាពស្ថានភាពមុនព្យាយាមម្ដងទៀត។')],
    disabled: [tr('Demo payments disabled', 'ការទូទាត់សាកល្បងត្រូវបានបិទ'), tr('Contact the store about this order.', 'សូមទាក់ទងហាងអំពីការបញ្ជាទិញនេះ។')],
    closed: [orderStatus(order.payment_status, lang), tr('This order used the demo gateway. No money moved.', 'ការបញ្ជាទិញនេះប្រើប្រព័ន្ធសាកល្បង។ គ្មានការផ្ទេរប្រាក់ពិតប្រាកដទេ។')],
  }[kind];
  const Icon = kind === 'verified' ? CheckCircle2 : kind === 'stale' ? WifiOff :
    ['waiting', 'checking', 'preparing', 'review', 'refunding'].includes(kind) ? Hourglass : CircleAlert;
  const countdown = kind === 'waiting' || kind === 'failed' || kind === 'expired';
  const retryId = !stale && 'retryId' in view ? view.retryId : undefined;
  const deadline = (!demo && order.payment_handoff?.expires_at) || order.expires_at;
  const deeplink = !demo && kind === 'waiting' ? order.payment_handoff?.deeplink : '';
  return <section className="panel demo-payment print-action" aria-labelledby="payment-title" data-state={kind}>
    {kind === 'waiting' && (demo ? <DemoCode /> : <ProviderCode order={order} />)}
    <div className="demo-payment-copy">
      <div className="demo-payment-label">
        <strong>{demo ? tr('KHQR demo', 'សាកល្បង KHQR') : 'KHQR · ABA PayWay'}</strong>
        {sandbox && <strong className="sandbox-badge">{tr('Sandbox', 'សាកល្បង')}</strong>}
        <span>{amount(order.total, order.currency, lang)} {order.currency}</span>
      </div>
      <div role="status" aria-atomic="true">
        <h2 id="payment-title"><Icon size={21} aria-hidden="true" />{copy[0]}</h2>
        <p>{copy[1]}</p>
      </div>
      {countdown && seconds !== null && deadline && <div className="demo-clock">
        <span role="timer"><Clock3 size={16} aria-hidden="true" />{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</span>
        <small>{demo || !order.payment_handoff ? tr('Window ends', 'ផុតកំណត់នៅ') : tr('Code expires', 'កូដផុតកំណត់នៅ')} <time dateTime={deadline}>{businessDateTime(deadline, lang, true)}</time> · {tr('Cambodia time', 'ម៉ោងកម្ពុជា')}</small>
      </div>}
      {!demo && kind === 'waiting' && <div className="khqr-help">
        {deeplink && <a className="button secondary" href={deeplink}><Smartphone size={17} aria-hidden="true" />{tr('Open ABA Mobile', 'បើក ABA Mobile')}</a>}
        <p className="muted">{tr('On a computer? Scan the code with your phone. Paying on this phone? Tap Open ABA Mobile, or use your bank app to scan a saved copy of the code.', 'នៅលើកុំព្យូទ័រ? សូមស្កេនកូដដោយទូរសព្ទ។ បង់នៅលើទូរសព្ទនេះ? ចុច បើក ABA Mobile ឬប្រើកម្មវិធីធនាគារស្កេនរូបកូដដែលបានរក្សាទុក។')}</p>
        {check && <button type="button" className="button secondary" disabled={busy} onClick={check}><RefreshCw size={17} aria-hidden="true" />{tr('I have paid, check now', 'ខ្ញុំបានបង់ហើយ ពិនិត្យឥឡូវ')}</button>}
      </div>}
    </div>
    {retryId !== undefined && <button type="button" className="button primary" disabled={busy} onClick={() => retry(retryId)}>
      <RotateCcw size={17} aria-hidden="true" />{demo ? tr('Retry demo payment', 'សាកល្បងទូទាត់ម្ដងទៀត') : tr('Get a new KHQR code', 'យកកូដ KHQR ថ្មី')}
    </button>}
  </section>;
}
