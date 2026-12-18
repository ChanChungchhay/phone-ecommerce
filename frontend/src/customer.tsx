import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { ArrowRight, Bell, Check, Heart, LayoutDashboard, MapPin, Package, Printer, Receipt, RefreshCw, UserRound } from 'lucide-react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { amount, api, ApiError, isEmployee, newKey, orderAction, type Order, type User } from './api';
import { CustomerSignIn, PasswordChange } from './auth';
import { useStore } from './store';
import { Empty, ErrorBox, Field, PageTitle, TableScroll } from './ui';
import { AddressBook } from './customer-addresses';
import { has } from './access';
import { businessDateTime, orderStatus, OrderProgress, OrderTimeline, StatusChip, StatusHistory } from './customer-order';
import { nextStep } from './checkout-logic';
import { PaymentStatus } from './payment-status';
import { awaitingRefund, isDemo, isKhqr, refundAvailable, watchPayment } from './payment-state';

type OrderNotice = { id: number; order_id: number; status: string; created_at: string; read_at: string | null };
const progressSteps = { PENDING: 0, CONFIRMED: 1, PROCESSING: 2, SHIPPED: 3, READY_FOR_PICKUP: 3, COMPLETED: 4 };
type OrderListing = { results: Order[]; next: string | null; count?: number };
type NotificationPreferences = { email_enabled: boolean; email_available: boolean };

export function Account() {
  const { user, setUser, session, lang, tr, setNotice, wishlist } = useStore();
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  const [orders, setOrders] = useState<OrderListing>();
  const [recent, setRecent] = useState<OrderListing>();
  const [orderPage, setOrderPage] = useState(1);
  const [ordersLoading, setOrdersLoading] = useState(true);
  const [ordersError, setOrdersError] = useState('');
  const [notifications, setNotifications] = useState<OrderNotice[]>([]);
  const [notificationsError, setNotificationsError] = useState('');
  const [pendingNotice, setPendingNotice] = useState<number>();
  const [params] = useSearchParams();
  const customerId = user && !isEmployee(user) ? user.id : null;
  useEffect(() => {
    if (!customerId) return;
    const controller = new AbortController();
    setOrdersLoading(true);
    setOrdersError('');
    api<OrderListing>('orders/?page=' + orderPage, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) { setOrders(data); if (orderPage === 1) setRecent(data); } })
      .catch((error: Error) => { if (!controller.signal.aborted) setOrdersError(error.message); })
      .finally(() => { if (!controller.signal.aborted) setOrdersLoading(false); });
    return () => controller.abort();
  }, [customerId, orderPage]);
  useEffect(() => {
    if (!customerId) return;
    const controller = new AbortController();
    setNotificationsError('');
    api<{ results: OrderNotice[] }>('account/notifications/', { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setNotifications(data.results); })
      .catch((error: Error) => { if (!controller.signal.aborted) setNotificationsError(error.message); });
    return () => controller.abort();
  }, [customerId]);

  async function markNoticeRead(id: number) {
    setPendingNotice(id);
    setNotificationsError('');
    try {
      await api('account/notifications/', { json: { id } });
      setNotifications((current) => current.map((notice) => notice.id === id ? { ...notice, read_at: new Date().toISOString() } : notice));
    } catch (error) { setNotificationsError((error as Error).message); }
    finally { setPendingNotice(undefined); }
  }

  async function logout() {
    setBusy(true); setProblem('');
    try {
      await api('auth/logout/', { json: {} });
      setUser(null); setOrders(undefined); setRecent(undefined); setOrderPage(1); setNotifications([]);
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  async function update(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setProblem('');
    try {
      const result = await api<User>('auth/me/', { method: 'PATCH', json: { ...Object.fromEntries(new FormData(event.currentTarget)), language: lang } });
      setUser(result); setNotice(tr('Profile saved.', 'បានរក្សាទុកប្រវត្តិរូប។'));
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  const sections = [
    { value: 'overview', name: tr('Overview', 'ទិដ្ឋភាពទូទៅ'), icon: <LayoutDashboard size={18} /> },
    { value: 'orders', name: tr('Orders', 'ការបញ្ជាទិញ'), icon: <Receipt size={18} /> },
    { value: 'addresses', name: tr('Addresses', 'អាសយដ្ឋាន'), icon: <MapPin size={18} /> },
    { value: 'notifications', name: tr('Notifications', 'ការជូនដំណឹង'), icon: <Bell size={18} /> },
    { value: 'profile', name: tr('Profile', 'ប្រវត្តិរូប'), icon: <UserRound size={18} /> },
  ];
  const tab = sections.some((section) => section.value === params.get('tab')) ? params.get('tab')! : 'overview';
  const count = (value: number) => new Intl.NumberFormat(lang === 'km' ? 'km-KH' : 'en-US').format(value);
  const unread = notifications.filter((notice) => !notice.read_at).length;
  const active = (recent?.results ?? []).filter((order) => ['PENDING', 'CONFIRMED', 'PROCESSING', 'SHIPPED', 'READY_FOR_PICKUP'].includes(order.status));
  const latest = active[0] ?? recent?.results[0];
  const noticeRow = (notice: OrderNotice) => <div className="summary-line order-notice" key={notice.id} data-unread={!notice.read_at || undefined}>
    <span><Link className="subtle-link" to={'/orders/' + notice.order_id}>{tr('Order', 'ការបញ្ជាទិញ')} · {orderStatus(notice.status, lang)}</Link>
      <time dateTime={notice.created_at}>{businessDateTime(notice.created_at, lang, true)}</time>
    </span>
    {!notice.read_at && <button type="button" className="plain-button" disabled={pendingNotice !== undefined} onClick={() => void markNoticeRead(notice.id)}>{tr('Mark as read', 'សម្គាល់ថាបានអាន')}</button>}
  </div>;
  const profile = user && <form className="panel form-stack" onSubmit={update} key={user.id}>
    <h2>{tr('Profile', 'ប្រវត្តិរូប')}</h2>
    <Field label={tr('First name', 'នាមខ្លួន')}><input name="first_name" defaultValue={user.first_name} autoComplete="given-name" /></Field>
    <Field label={tr('Last name', 'នាមត្រកូល')}><input name="last_name" defaultValue={user.last_name} autoComplete="family-name" /></Field>
    <Field label={tr('Phone', 'ទូរសព្ទ')}><input name="phone" type="tel" defaultValue={user.phone} autoComplete="tel" /></Field>
    <button className="button primary" disabled={busy}>{tr('Save profile', 'រក្សាទុកប្រវត្តិរូប')}</button>
  </form>;
  const greeting = user && !isEmployee(user) ? tr('Welcome back, ', 'សូមស្វាគមន៍ ') + (user.first_name || user.username) : undefined;
  if (session) return <section className="wrap page"><p role="status">{tr('Loading account…', 'កំពុងផ្ទុកគណនី…')}</p></section>;
  if (!user) return <CustomerSignIn />;
  return <section className="wrap page">
    <PageTitle detail={greeting} actions={user && <button className="button secondary" type="button" onClick={() => void logout()} disabled={busy}>{tr('Sign out', 'ចាកចេញ')}</button>}>{tr('My account', 'គណនីរបស់ខ្ញុំ')}</PageTitle>
    <ErrorBox>{problem}</ErrorBox>
    {isEmployee(user) ? <div className="two-column">
      <div className="stack"><div className="panel form-stack"><h2>{tr('Store workspace', 'កន្លែងធ្វើការរបស់ហាង')}</h2><div className="button-row"><Link className="button primary" to="/pos">POS</Link><Link className="button secondary" to="/admin">{tr('Admin', 'គ្រប់គ្រង')}</Link></div></div></div>
      <div className="stack">{profile}<PasswordChange /></div>
    </div> : <div className="dash-layout">
      <nav className="side-nav" aria-label={tr('Account sections', 'ផ្នែកគណនី')}>
        <ul>{sections.map((section) => <li key={section.value}><Link to={'/account?tab=' + section.value} aria-current={section.value === tab ? 'page' : undefined}>
          {section.icon}<span>{section.name}</span>
          {section.value === 'notifications' && unread > 0 && <span className="side-nav-count"><span className="sr-only">, </span>{unread}<span className="sr-only"> {tr('unread', 'មិនទាន់អាន')}</span></span>}
        </Link></li>)}</ul>
      </nav>
      <div className="dash-content" key={tab}>
        {tab === 'overview' && <>
          <div className="stat-grid">
            <Link className="stat-tile" to="/account?tab=orders"><span className="stat-label"><Receipt size={17} />{tr('Orders', 'ការបញ្ជាទិញ')}</span><strong>{recent ? count(recent.count ?? recent.results.length) : '—'}</strong><small>{tr('All time', 'ទាំងអស់')}</small></Link>
            <Link className="stat-tile" to="/account?tab=orders"><span className="stat-label"><Package size={17} />{tr('In progress', 'កំពុងដំណើរការ')}</span><strong>{recent ? count(active.length) : '—'}</strong><small>{recent?.next ? tr('In your latest orders', 'ក្នុងការបញ្ជាទិញថ្មីៗ') : tr('Being prepared or on the way', 'កំពុងរៀបចំ ឬកំពុងដឹក')}</small></Link>
            <Link className="stat-tile" to="/account?tab=notifications"><span className="stat-label"><Bell size={17} />{tr('Unread updates', 'ព័ត៌មានមិនទាន់អាន')}</span><strong>{count(unread)}</strong><small>{tr('Order notices', 'ការជូនដំណឹងការបញ្ជាទិញ')}</small></Link>
            <Link className="stat-tile" to="/wishlist"><span className="stat-label"><Heart size={17} />{tr('Wishlist', 'បញ្ជីចំណូលចិត្ត')}</span><strong>{count(wishlist.length)}</strong><small>{tr('Saved products', 'ផលិតផលដែលបានរក្សាទុក')}</small></Link>
          </div>
          <ErrorBox>{ordersError}</ErrorBox>
          {ordersLoading && !recent && <p role="status">{tr('Loading orders…', 'កំពុងផ្ទុកការបញ្ជាទិញ…')}</p>}
          {latest ? <section className="panel track-card" aria-labelledby="latest-order-title">
            <div className="section-title"><h2 id="latest-order-title">{active.length ? tr('Track your order', 'តាមដានការបញ្ជាទិញ') : tr('Latest order', 'ការបញ្ជាទិញចុងក្រោយ')}</h2><StatusChip value={latest.status} /></div>
            <p className="track-meta"><Link className="subtle-link" to={'/orders/' + latest.id}>{latest.number}</Link><span><time dateTime={latest.created_at}>{businessDateTime(latest.created_at, lang)}</time></span><strong>{amount(latest.total, latest.currency, lang)}</strong></p>
            <OrderProgress order={latest} />
            <div className="button-row"><Link className="button primary" to={'/orders/' + latest.id}>{tr('View order', 'មើលការបញ្ជាទិញ')}<ArrowRight size={17} /></Link><Link className="button secondary" to="/account?tab=orders">{tr('All orders', 'ការបញ្ជាទិញទាំងអស់')}</Link></div>
          </section> : recent && !ordersError && <Empty to="/shop" action={tr('Start shopping', 'ចាប់ផ្តើមទិញ')}>{tr('No orders yet. Your orders and their progress will show here.', 'មិនទាន់មានការបញ្ជាទិញទេ។ ការបញ្ជាទិញ និងវឌ្ឍនភាពនឹងបង្ហាញនៅទីនេះ។')}</Empty>}
          {notifications.some((notice) => !notice.read_at) && <section className="panel form-stack"><div className="section-title"><h2>{tr('Latest updates', 'ព័ត៌មានថ្មីៗ')}</h2><Link className="subtle-link" to="/account?tab=notifications">{tr('See all', 'មើលទាំងអស់')}<ArrowRight size={16} /></Link></div>
            {notifications.filter((notice) => !notice.read_at).slice(0, 3).map(noticeRow)}</section>}
        </>}
        {tab === 'orders' && <section className="panel form-stack"><h2>{tr('Orders', 'ការបញ្ជាទិញ')}</h2>
          <ErrorBox>{ordersError}</ErrorBox>
          {ordersLoading ? <p role="status">{tr('Loading orders…', 'កំពុងផ្ទុកការបញ្ជាទិញ…')}</p>
            : !ordersError && (orders?.results.length ? <OrderTable orders={orders.results} showDate /> : <Empty to="/shop" action={tr('Start shopping', 'ចាប់ផ្តើមទិញ')}>{tr('No orders found.', 'គ្មានការបញ្ជាទិញទេ។')}</Empty>)}
          {(orderPage > 1 || orders?.next) && <nav aria-label={tr('Order pages', 'ទំព័របញ្ជាទិញ')} className="orders-pagination">
            <button className="button secondary" type="button" disabled={ordersLoading || orderPage === 1} onClick={() => setOrderPage((page) => page - 1)}>{tr('Previous', 'មុន')}</button>
            <span aria-live="polite">{tr('Page ', 'ទំព័រ ') + new Intl.NumberFormat(lang).format(orderPage)}</span>
            <button className="button secondary" type="button" disabled={ordersLoading || !orders?.next || !!ordersError} onClick={() => setOrderPage((page) => page + 1)}>{tr('Next', 'បន្ទាប់')}</button>
          </nav>}
        </section>}
        {tab === 'addresses' && <AddressBook key={user.id} />}
        {tab === 'notifications' && <section className="panel form-stack"><h2>{tr('Notifications', 'ការជូនដំណឹង')}</h2><ErrorBox>{notificationsError}</ErrorBox>
          {notifications.length ? notifications.map(noticeRow) : !notificationsError && <p className="muted">{tr('No notifications yet. Order updates will appear here.', 'មិនទាន់មានការជូនដំណឹងទេ។ ព័ត៌មានការបញ្ជាទិញនឹងបង្ហាញនៅទីនេះ។')}</p>}
        </section>}
        {tab === 'profile' && <div className="dash-columns">{profile}{customerId && <OrderNotificationSettings key={customerId} />}<PasswordChange /></div>}
      </div>
    </div>}
  </section>;
}

function OrderNotificationSettings() {
  const { tr, setNotice } = useStore();
  const [preferences, setPreferences] = useState<NotificationPreferences>();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  useEffect(() => {
    const controller = new AbortController();
    api<NotificationPreferences>('account/notification-preferences/', { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setPreferences(data); })
      .catch((error: Error) => { if (!controller.signal.aborted) setProblem(error.message); });
    return () => controller.abort();
  }, []);
  async function change(enabled: boolean) {
    setBusy(true); setProblem('');
    try {
      setPreferences(await api<NotificationPreferences>('account/notification-preferences/', { method: 'PATCH', json: { email_enabled: enabled } }));
      setNotice(tr('Notification preference saved.', 'បានរក្សាទុកការកំណត់ការជូនដំណឹង។'));
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  return <section className="panel form-stack">
    <h2>{tr('Order notifications', 'ការជូនដំណឹងអំពីការបញ្ជាទិញ')}</h2>
    <ErrorBox>{problem}</ErrorBox>
    {!preferences && !problem && <p role="status">{tr('Loading preferences…', 'កំពុងផ្ទុកការកំណត់…')}</p>}
    {preferences && <>
      <label className="check-field"><input type="checkbox" checked={preferences.email_enabled} disabled={busy || (!preferences.email_available && !preferences.email_enabled)} onChange={(event) => void change(event.target.checked)} />{tr('Email order updates to me', 'ផ្ញើព័ត៌មានអំពីការបញ្ជាទិញមកខ្ញុំតាមអ៊ីមែល')}</label>
      {!preferences.email_available && <small>{tr('Email delivery is currently unavailable. Order updates are available in your account.', 'មិនអាចផ្ញើអ៊ីមែលបាននៅពេលនេះ។ អ្នកអាចមើលព័ត៌មានអំពីការបញ្ជាទិញក្នុងគណនីរបស់អ្នក។')}</small>}
    </>}
  </section>;
}

export function OrderTable({ orders, showDate = false }: { orders: Order[]; showDate?: boolean }) {
  const { tr, lang } = useStore();
  return <TableScroll label={tr('Orders table', 'តារាងការបញ្ជាទិញ')}><table>
    <thead><tr><th scope="col">{tr('Order', 'ការបញ្ជាទិញ')}</th><th scope="col">{tr('Status', 'ស្ថានភាព')}</th><th scope="col">{tr('Payment', 'ការទូទាត់')}</th><th scope="col">{tr('Total', 'សរុប')}</th></tr></thead>
    <tbody>{orders.map((order) => <tr key={order.id}><td><Link className="subtle-link" to={'/orders/' + order.id}>{order.number}</Link>{showDate && <small><time dateTime={order.created_at}>{businessDateTime(order.created_at, lang)}</time></small>}</td><td><StatusChip value={order.status} /></td><td><StatusChip value={order.payment_status} /></td><td className="numeric">{amount(order.total, order.currency, lang)}</td></tr>)}</tbody>
  </table></TableScroll>;
}

function RefundForm({ order, busy, submit }: {
  order: Order; busy: boolean; submit: (event: FormEvent<HTMLFormElement>, kind: string) => void;
}) {
  const { tr } = useStore();
  // One reference survives lost responses. A recorded outcome remounts the form for the next request.
  const [reference] = useState(newKey);
  const demo = order.payment_method === 'KHQR_MOCK';
  const cash = order.payment_method === 'CASH' || order.payment_method === 'PICKUP';
  const cancellation = order.payment_status === 'REFUND_DUE';
  const step = order.currency === 'KHR' ? '1' : '0.01';
  const accepted = order.returns?.filter((entry) => entry.status === 'ACCEPTED') ?? [];
  return <details>
    <summary>{demo ? tr('Request a demo refund', 'ស្នើសងប្រាក់សាកល្បង') : tr('Record a refund', 'កត់ត្រាការសងប្រាក់')}</summary>
    <form className="form-stack" onSubmit={(event) => submit(event, 'refund')}>
      {!cancellation && <Field label={tr('Accepted return', 'ការត្រឡប់ដែលបានទទួល')}><select name="return_id" required defaultValue=""><option value="">{tr('Select return', 'ជ្រើសរើសការត្រឡប់')}</option>{accepted.map((entry) => <option key={entry.id} value={entry.id}>{entry.reference} · {entry.quantity}</option>)}</select></Field>}
      <Field label={tr('Refund amount', 'ចំនួនទឹកប្រាក់សង') + ' (' + order.currency + ')'}>
        <input name="amount" type="number" min={step} step={step} max={order.total} required
          defaultValue={cancellation ? order.total : undefined} readOnly={cancellation} />
      </Field>
      <Field label={tr('Refund reference', 'ឯកសារយោងការសងប្រាក់')}>
        <input name="reference" maxLength={120} required defaultValue={demo ? reference : undefined} readOnly={demo} />
      </Field>
      {!cash && <Field label={tr('Refund approval reference', 'លេខយោងការអនុម័តសងប្រាក់')}><input name="evidence" maxLength={120} required autoComplete="off" /></Field>}
      {demo && <label className="refund-simulation"><input type="checkbox" name="mock_refund_failure" value="true" />{tr('Test a refund failure', 'សាកល្បងការសងប្រាក់បរាជ័យ')}</label>}
      <button className="button secondary" disabled={busy}>{demo ? tr('Request demo refund', 'ស្នើសងប្រាក់សាកល្បង') : tr('Save refund', 'រក្សាទុកការសងប្រាក់')}</button>
    </form>
  </details>;
}

function AfterSales({ order, busy, action, mayReturn, mayRefund }: {
  order: Order;
  busy: boolean;
  action: (name: string, data: Record<string, FormDataEntryValue>) => Promise<void>;
  mayReturn: boolean;
  mayRefund: boolean;
}) {
  const { tr } = useStore();
  const [lineId, setLineId] = useState(order.items?.[0]?.id || 0);
  const item = order.items?.find((line) => line.id === lineId);
  const canReturn = mayReturn && ['SHIPPED', 'COMPLETED'].includes(order.status) && !!item;
  const canRefund = mayRefund && refundAvailable(order);
  if (!canReturn && !canRefund) return null;

  function submit(event: FormEvent<HTMLFormElement>, kind: string) {
    event.preventDefault();
    if (busy || (kind === 'refund' && !canRefund)) return;
    void action(kind, Object.fromEntries(new FormData(event.currentTarget)));
  }

  return <section className="panel form-stack print-action">
    <h2>{tr('Returns and refunds', 'ការប្រគល់ត្រឡប់ និងសងប្រាក់')}</h2>
    {canReturn && <details>
      <summary>{tr('Inspect a return', 'ពិនិត្យទំនិញត្រឡប់')}</summary>
      <form className="form-stack" onSubmit={(event) => submit(event, 'return')}>
        <Field label={tr('Order item', 'ទំនិញក្នុងការបញ្ជាទិញ')}><select name="line_id" value={lineId} onChange={(event) => setLineId(Number(event.target.value))}>{order.items?.map((line) => <option key={line.id} value={line.id}>{line.name || line.sku}</option>)}</select></Field>
        {item?.units?.length ? <>
          <input type="hidden" name="quantity" value="1" />
          <Field label={tr('Returned device', 'ឧបករណ៍ត្រឡប់')}><select name="unit_id" required><option value="">{tr('Select serial number', 'ជ្រើសរើសលេខស៊េរី')}</option>{item.units.map((unit) => <option key={unit.id} value={unit.id}>{unit.serial}</option>)}</select></Field>
        </> : <Field label={tr('Quantity inspected', 'ចំនួនដែលបានពិនិត្យ')}><input name="quantity" type="number" min="1" max={item?.quantity} defaultValue="1" required /></Field>}
        <Field label={tr('Inspection outcome', 'លទ្ធផលត្រួតពិនិត្យ')}><select name="disposition" required defaultValue=""><option value="">{tr('Select outcome', 'ជ្រើសរើសលទ្ធផល')}</option><option value="RESTOCK">{tr('Return to sellable stock', 'ដាក់ចូលស្តុកលក់វិញ')}</option><option value="QUARANTINE">{tr('Hold in quarantine', 'ទុកដាច់ដោយឡែក')}</option><option value="REJECTED">{tr('Reject return', 'បដិសេធការត្រឡប់')}</option></select></Field>
        <Field label={tr('Inspection notes', 'កំណត់ចំណាំការត្រួតពិនិត្យ')}><input name="reason" required maxLength={240} /></Field>
        <Field label={tr('Return reference', 'ឯកសារយោងការត្រឡប់')}><input name="reference" required maxLength={120} /></Field>
        <button className="button secondary" disabled={busy}>{tr('Record return', 'កត់ត្រាការត្រឡប់')}</button>
      </form>
    </details>}
    {canRefund && <RefundForm key={order.refunds?.length ?? 0} order={order} busy={busy} submit={submit} />}
  </section>;
}

export function OrderDetail() {
  const { id } = useParams();
  const { user, tr } = useStore();
  if (!id || !/^[1-9][0-9]*$/.test(id)) {
    return <section className="wrap page"><PageTitle>{tr('Order', 'ការបញ្ជាទិញ')}</PageTitle>
      <Empty to="/account" action={tr('My account', 'គណនីរបស់ខ្ញុំ')}>{tr('This order is unavailable.', 'ការបញ្ជាទិញនេះមិនមានទេ។')}</Empty>
    </section>;
  }
  return <OrderPage key={id + ':' + (user?.id ?? 'guest')} id={id} />;
}

function OrderPage({ id }: { id: string }) {
  const { user, session, lang, tr, refresh, holds } = useStore();
  const [params] = useSearchParams();
  const justPlaced = params.get('placed') === '1';
  const [order, setOrder] = useState<Order>();
  const [problem, setProblem] = useState('');
  const [loadError, setLoadError] = useState('');
  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState(true);
  const [readVersion, setReadVersion] = useState(0);
  const [writeVersion, setWriteVersion] = useState(0);
  const paymentRequest = useRef<{ attempt_id: number; idempotency_key: string } | null>(null);
  const userId = user?.id;
  const load = useCallback(async (signal: AbortSignal) => {
    try {
      const result = await api<Order>('orders/' + id + '/', { signal, cache: 'no-store' });
      if (!signal.aborted) { setOrder(result); setLoadError(''); }
    } catch (error) {
      if (!signal.aborted) setLoadError((error as Error).message);
    }
  }, [id]);
  // Ask the server to check with ABA PayWay now. The answer is the provider's status, never the button press.
  const verify = useCallback(async (signal?: AbortSignal) => {
    try {
      const result = await api<Order>('orders/' + id + '/payments/check/', { method: 'POST', signal });
      if (!signal?.aborted) { setOrder(result); setLoadError(''); }
    } catch (error) {
      if (!signal?.aborted && !(error instanceof ApiError && error.status === 429)) setLoadError((error as Error).message);
    }
  }, [id]);
  const askProvider = useRef(false);
  askProvider.current = order?.payment_method === 'KHQR' && order.status === 'PENDING' && order.payment_status === 'PENDING'
    && !!order.payment_handoff;
  useEffect(() => {
    if (!userId) return;
    const request = new AbortController();
    setChecking(true);
    void load(request.signal).finally(() => { if (!request.signal.aborted) setChecking(false); });
    return () => request.abort();
  }, [load, userId, readVersion]);
  const pollPendingPayment = !!userId && !!order && watchPayment(order) && !checking && !busy;
  useEffect(() => {
    if (!pollPendingPayment) return;
    const request = new AbortController();
    let loading = false;
    let tick = 0;
    const check = async () => {
      if (loading || document.hidden) return;
      loading = true;
      tick += 1;
      // While a PayWay QR is open, every third poll asks PayWay directly, in case its callback is slow or missing.
      await (askProvider.current && tick % 3 === 0 ? verify(request.signal) : load(request.signal));
      loading = false;
    };
    const timer = window.setInterval(check, 5500);
    document.addEventListener('visibilitychange', check);
    window.addEventListener('online', check);
    return () => {
      request.abort();
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', check);
      window.removeEventListener('online', check);
    };
  }, [load, verify, pollPendingPayment]);
  const writing = useRef(false);
  async function action(name: string, data = {}) {
    if (!order || busy || checking || writing.current) return;
    writing.current = true;
    setBusy(true); setProblem('');
    try {
      setOrder(await orderAction(order.id, name, data));
      setWriteVersion((current) => current + 1);
      void refresh();
    }
    catch (error) {
      setProblem((error as Error).message);
      if (name === 'refund') setReadVersion((current) => current + 1);
    }
    finally { writing.current = false; setBusy(false); }
  }
  async function retryPayment(attemptId: number) {
    if (!order?.can_retry_payment || busy || checking) return;
    // Keep the key for this attempt through a lost response. The server rejects stale attempt ids.
    if (paymentRequest.current?.attempt_id !== attemptId) {
      paymentRequest.current = { attempt_id: attemptId, idempotency_key: newKey() };
    }
    setBusy(true); setProblem('');
    try {
      const next = await api<Order>('orders/' + order.id + '/payments/retry/', { json: paymentRequest.current });
      setOrder(next);
      setWriteVersion((current) => current + 1);
    } catch (error) {
      if (error instanceof ApiError) setProblem(error.message);
      setReadVersion((current) => current + 1);
    }
    finally { setBusy(false); }
  }
  const employee = isEmployee(user);
  const canFulfill = !!user?.permissions?.fulfill_orders;
  const mayReturn = !!user?.permissions?.manage_returns;
  // A KHQR refund made outside PayWay (refunds there are manual, Phase 10) needs the owner's capability too.
  const mayRefund = mayReturn && !!user?.permissions?.refund_orders
    && (order?.payment_method !== 'KHQR' || !!user?.permissions?.resolve_provider_payments);
  const isPickup = order?.fulfillment_method === 'PICKUP';
  const canHandover = order && (order.status === 'READY_FOR_PICKUP' || order.status === 'SHIPPED'
    || (order.status === 'CONFIRMED' && order.fulfillment_method === 'IN_STORE'));
  const canCollect = canFulfill && canHandover && order?.payment_status === 'UNPAID' && ['PICKUP', 'COD'].includes(order.payment_method || '');
  const canAdvance = canFulfill && order && !awaitingRefund(order) && ['CONFIRMED', 'PROCESSING'].includes(order.status) && order.fulfillment_method !== 'IN_STORE';
  const canFinish = canFulfill && canHandover && order?.payment_status === 'PAID' && !awaitingRefund(order);
  // D-26: the server says who may cancel now (customers until processing starts, staff until dispatch).
  const canCancel = !!order?.can_cancel;
  const ownOrder = !!order && !employee;
  const open = order && !['CANCELLED', 'COMPLETED', 'RETURNED'].includes(order.status);
  const demoPayment = isDemo(order?.payment_method);
  const khqrPayment = isKhqr(order?.payment_method);
  const holdEnds = open && !khqrPayment && order.expires_at && order.payment_status !== 'PAID' ? order.expires_at : undefined;
  const tender = order?.payments?.find((payment) => payment.status === 'PAID' && payment.cash_received != null);
  const timelineVersion = [order?.updated_at, readVersion, writeVersion,
    ...(order?.payments?.map((payment) => payment.id + ':' + payment.status) ?? []),
    order?.returns?.length, ...(order?.refunds?.map((refund) => refund.id + ':' + refund.status) ?? [])].join('/');
  const actionPending = busy || checking || !!loadError;
  return <section className="wrap page">
    <PageTitle actions={user && (order || loadError) && <div className="button-row print-action">
      <button type="button" className="button secondary" disabled={busy || checking} onClick={() => setReadVersion((current) => current + 1)}><RefreshCw size={17} />{checking ? tr('Checking…', 'កំពុងពិនិត្យ…') : tr('Refresh status', 'ធ្វើបច្ចុប្បន្នភាពស្ថានភាព')}</button>
      {order?.receipt_number ? <Link className="button secondary" to={'/orders/' + order.id + '/receipt'}><Printer size={18} />{tr('Receipt', 'បង្កាន់ដៃ')}</Link>
        : order && <button type="button" className="button secondary" onClick={() => window.print()}><Printer size={18} />{tr('Print', 'បោះពុម្ព')}</button>}
    </div>}>{order ? order.number : tr('Order', 'ការបញ្ជាទិញ')}</PageTitle>
    {order && !khqrPayment && justPlaced && order.channel === 'ONLINE' && order.status !== 'CANCELLED' && <div className={'notice-panel print-action' + (order.payment_status === 'PAID' ? ' is-good' : '')} role="status">
      <p><strong>{order.status === 'PENDING' ? tr('Order received, waiting for payment.', 'បានទទួលការបញ្ជាទិញ កំពុងរង់ចាំការទូទាត់។') : tr('Order placed. Thank you!', 'បានបញ្ជាទិញ។ សូមអរគុណ!')}</strong>{' '}
        {order.payment_status === 'PAID' ? tr('Your payment is verified.', 'ការទូទាត់របស់អ្នកត្រូវបានផ្ទៀងផ្ទាត់។') : tr(...nextStep(order.payment_method || '', holds))}</p>
    </div>}
    <ErrorBox>{problem}</ErrorBox>
    {(!order || !khqrPayment || order.status !== 'PENDING') && <ErrorBox>{loadError}</ErrorBox>}
    {order && khqrPayment && <PaymentStatus order={order} busy={actionPending} stale={!!loadError} retry={retryPayment}
      check={order.payment_method === 'KHQR' ? () => { void verify(); } : undefined} />}
    {order && order.fulfillment_method !== 'IN_STORE' && order.status in progressSteps && <section className="panel track-card order-track print-action"><div className="section-title"><h2>{tr('Order progress', 'វឌ្ឍនភាពការបញ្ជាទិញ')}</h2><StatusChip value={order.status} /></div><OrderProgress order={order} /></section>}
    {!session && !user && <Empty to={'/account?next=/orders/' + id} action={tr('Sign in', 'ចូលគណនី')}>{tr('Sign in to view your order.', 'ចូលគណនីដើម្បីមើលការបញ្ជាទិញរបស់អ្នក។')}</Empty>}
    {(session || (user && !order && checking)) && <p role="status">{tr('Loading order…', 'កំពុងផ្ទុកការបញ្ជាទិញ…')}</p>}
    {order && <div className="two-column">
      <div className="stack"><div className="panel"><h2>{order.receipt_number ? tr('Receipt ', 'បង្កាន់ដៃ ') + order.receipt_number : tr('Items', 'ទំនិញ')}</h2>
        {(order.items || []).map((item) => <div className="summary-line" key={item.id}>
          <span>{item.quantity} × {item.name || item.product_name || item.variant_name || item.sku}<small>{item.sku}{item.warranty_end ? ' · ' + tr('Warranty ends ', 'ធានាដល់ ') + businessDateTime(item.warranty_end, lang) : ''}</small>
            {item.warranty?.map((warranty) => <small key={warranty.id}>{businessDateTime(warranty.starts_at, lang)} – {businessDateTime(warranty.ends_at, lang)}{warranty.terms && ' · ' + warranty.terms}</small>)}
          </span>
          {(item.subtotal || item.unit_price || item.price) && <strong>{amount(item.subtotal || Number(item.unit_price || item.price) * item.quantity, order.currency, lang)}</strong>}
        </div>)}
        {order.fulfillment_method === 'DELIVERY' && <div className="summary-line"><span>{tr('Delivery fee', 'ថ្លៃដឹកជញ្ជូន')}{order.delivery_zone_name && ' · ' + order.delivery_zone_name}</span><strong>{Number(order.shipping) ? amount(order.shipping || 0, order.currency, lang) : tr('Free', 'ឥតគិតថ្លៃ')}</strong></div>}
        {order.channel === 'ONLINE' && <div className="summary-line"><span>{tr('Tax', 'ពន្ធ')} <small className="muted">{tr('Not charged', 'មិនគិត')}</small></span><strong>{amount(order.tax || 0, order.currency, lang)}</strong></div>}
        {!!Number(order.discount) && <div className="summary-line"><span>{tr('Discount', 'បញ្ចុះតម្លៃ')}</span><strong>−{amount(order.discount || 0, order.currency, lang)}</strong></div>}
        <div className="summary-line order-total"><strong>{tr('Total', 'សរុប')}</strong><strong>{amount(order.total, order.currency, lang)}</strong></div>
        {tender && <>
          <div className="summary-line"><span>{tr('Cash received', 'ប្រាក់ទទួល')}</span><strong>{amount(tender.cash_received || 0, order.currency, lang)}</strong></div>
          <div className="summary-line"><span>{tr('Change', 'ប្រាក់អាប់')}</span><strong>{amount(tender.change || 0, order.currency, lang)}</strong></div>
        </>}
      </div>
        {ownOrder && open && !canCancel && order.channel === 'ONLINE' && <p className="muted print-action">{tr('For help with this order, contact the store.', 'សូមទាក់ទងហាងដើម្បីទទួលជំនួយសម្រាប់ការបញ្ជាទិញនេះ។')} <Link className="subtle-link" to="/support">{tr('Contact us', 'ទាក់ទងយើង')}</Link></p>}
        {(canAdvance || canCancel || canCollect || canFinish) && <section className="panel form-stack print-action"><h2>{tr('Order actions', 'សកម្មភាពបញ្ជាទិញ')}</h2>
          <div className="button-row">
            {canAdvance && order.status === 'CONFIRMED' && <button className="button secondary" disabled={actionPending} onClick={() => void action('advance', { target_status: 'PROCESSING' })}>{tr('Start processing', 'ចាប់ផ្តើមរៀបចំ')}</button>}
            {canAdvance && order.status === 'PROCESSING' && <button className="button secondary" disabled={actionPending} onClick={() => void action('advance', { target_status: order.fulfillment_method === 'DELIVERY' ? 'SHIPPED' : 'READY_FOR_PICKUP' })}>{order.fulfillment_method === 'DELIVERY' ? tr('Mark shipped', 'សម្គាល់ថាបានផ្ញើ') : tr('Ready for pickup', 'រួចរាល់សម្រាប់ទទួល')}</button>}
            {canCancel && <button className="button secondary" disabled={actionPending} onClick={() => {
              if (employee) {
                // Staff give a reason; the customer sees it in the order's status changes.
                const reason = window.prompt(tr('Reason for cancelling (the customer sees this)', 'មូលហេតុនៃការបោះបង់ (អតិថិជនមើលឃើញ)'));
                if (reason !== null) void action('cancel', reason.trim() ? { reason: reason.trim().slice(0, 240) } : {});
                return;
              }
              if (window.confirm(tr('Cancel this order? Reserved items go back on sale.', 'បោះបង់ការបញ្ជាទិញនេះឬ? ទំនិញដែលបានរក្សាទុកនឹងត្រឡប់ទៅលក់វិញ។'))) void action('cancel');
            }}>{tr('Cancel order', 'បោះបង់ការបញ្ជាទិញ')}</button>}
          </div>
          {canFinish && <form className="inline-form" onSubmit={(event) => { event.preventDefault(); void action('fulfill', Object.fromEntries(new FormData(event.currentTarget))); }}>
            {isPickup && <Field label={tr('Pickup code', 'លេខកូដទទួល')}><input name="pickup_code" required /></Field>}
            <button className="button primary" disabled={actionPending}><Check size={18} />{tr('Fulfill order', 'ប្រគល់ទំនិញ')}</button>
          </form>}
          {canCollect && <form className="inline-form" onSubmit={(event) => { event.preventDefault(); void action('collect', Object.fromEntries(new FormData(event.currentTarget))); }}>
            {isPickup ? <>
              <Field label={tr('Pickup code', 'លេខកូដទទួល')}><input name="pickup_code" required /></Field>
              <Field label={tr('Cash received', 'ប្រាក់ទទួល')}><input name="cash_received" type="number" min={order.total} step="0.01" required /></Field>
            </> : <Field label={tr('Collection evidence reference', 'ឯកសារយោងទទួលប្រាក់')}><input name="evidence" required maxLength={120} /></Field>}
            <button className="button secondary" disabled={actionPending}>{tr('Record collection', 'កត់ត្រាការទទួលប្រាក់')}</button>
          </form>}
        </section>}
        {(mayReturn || mayRefund) && <AfterSales key={order.id} order={order} busy={actionPending} action={action} mayReturn={mayReturn} mayRefund={mayRefund} />}
      </div>
      <div className="stack">
        <aside className="panel summary order-status" aria-live="polite">
          <h2>{tr('Order status', 'ស្ថានភាពបញ្ជាទិញ')}</h2>
          <div className="summary-line"><span>{tr('Order', 'ការបញ្ជាទិញ')}</span><strong>{orderStatus(order.status, lang)}</strong></div>
          <div className="summary-line"><span>{tr('Payment', 'ការទូទាត់')}</span><strong>{orderStatus(order.payment_status, lang)}</strong></div>
          <div className="summary-line"><span>{tr('Fulfillment', 'ការប្រគល់')}</span><strong>{orderStatus(order.fulfillment_status, lang)}</strong></div>
          {order.pickup_code && !employee && <div className="summary-line"><span>{tr('Pickup code', 'លេខកូដទទួល')}</span><strong>{order.pickup_code}</strong></div>}
          {order.fulfillment_method === 'DELIVERY' && order.contact?.address && <div className="summary-line"><span>{tr('Deliver to', 'ដឹកជញ្ជូនទៅ')}</span><strong>{order.contact.address}</strong></div>}
          {holdEnds && <div className="summary-line"><span>{tr('Items held until', 'រក្សាទំនិញរហូតដល់')}</span><strong><time dateTime={holdEnds}>{businessDateTime(holdEnds, lang, true)}</time></strong></div>}
          {order.payment_status === 'REFUND_DUE' && !employee && !demoPayment && <p>{tr('This paid order was cancelled. The store will refund your payment.', 'ការបញ្ជាទិញដែលបានបង់ប្រាក់នេះត្រូវបានបោះបង់។ ហាងនឹងសងប្រាក់ជូនអ្នក។')}</p>}
          {order.refunds?.map((refund) => <div key={refund.id} className="summary-line refund-entry">
            <span>{tr('Refund', 'ការសងប្រាក់')} #{refund.id} <StatusChip value={refund.status} />
              {mayRefund && <small>{refund.reference}</small>}</span>
            <strong>{amount(refund.amount, order.currency, lang)}</strong>
          </div>)}
          {demoPayment && <strong>{tr('KHQR demo · No real payment', 'សាកល្បង KHQR · គ្មានការទូទាត់ពិតប្រាកដ')}</strong>}
          {has(user, 'manage_payments') && order.payments?.map((attempt) =>
            <Link key={attempt.id} className="button secondary print-action" to={'/admin?tab=payments&attempt=' + attempt.id}>
              {tr('Payment details', 'ព័ត៌មានលម្អិតការទូទាត់')} #{attempt.id} <ArrowRight size={16} aria-hidden="true" />
            </Link>)}
        </aside>
        <OrderTimeline orderId={order.id} version={timelineVersion} />
        <StatusHistory orderId={order.id} version={timelineVersion} staff={!!employee} />
      </div>
    </div>}
  </section>;
}

export function Support() {
  const { tr } = useStore();
  return <section className="wrap page"><PageTitle>{tr('Help & policies', 'ជំនួយ និងគោលការណ៍')}</PageTitle><div className="panel prose">
    <h2>{tr('Delivery and pickup', 'ការដឹកជញ្ជូន និងការទទួល')}</h2><p>{tr('Choose delivery or store pickup at checkout. Use your account to view the fulfillment status and pickup code.', 'ជ្រើសរើសការដឹកជញ្ជូន ឬទទួលនៅហាង។ ប្រើគណនីដើម្បីមើលស្ថានភាព និងលេខកូដទទួល។')}</p>
    <h2>{tr('Warranty and returns', 'ការធានា និងការប្រគល់ត្រឡប់')}</h2><p>{tr('Device warranty terms are shown on the product and order details. Have your order number when asking store staff about a return.', 'លក្ខខណ្ឌធានាបង្ហាញនៅលើផលិតផល និងការបញ្ជាទិញ។ សូមផ្តល់លេខបញ្ជាទិញពេលសួរអំពីការប្រគល់ត្រឡប់។')}</p>
    <h2>{tr('Privacy', 'ភាពឯកជន')}</h2><p>{tr('Contact and address information is used to administer your account and fulfill orders.', 'ព័ត៌មានទំនាក់ទំនង និងអាសយដ្ឋានត្រូវបានប្រើសម្រាប់គ្រប់គ្រងគណនី និងការបញ្ជាទិញ។')}</p>
  </div></section>;
}
