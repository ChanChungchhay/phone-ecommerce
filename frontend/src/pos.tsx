import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react';
import { ArrowUpRight, Banknote, CheckCircle2, Minus, Plus, Printer, QrCode, ScanLine, ShoppingBag, Trash2, X } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { has } from './access';
import { amount, api, isEmployee, label, listAll, newKey, productImage, totalOf, type CartLine, type Order, type Shift } from './api';
import { useStore } from './store';
import { Empty, ErrorBox, Field, PageTitle } from './ui';

export { has } from './access';

export function StaffGate({ children, page }: { children: ReactNode; page: 'pos' | 'admin' }) {
  const { session, user, tr } = useStore();
  if (session) return <div className="wrap page"><p role="status">{tr('Loading session…', 'កំពុងផ្ទុក…')}</p></div>;
  if (!isEmployee(user)) return <div className="wrap page"><PageTitle>{page === 'pos' ? 'POS' : tr('Store admin', 'គ្រប់គ្រងហាង')}</PageTitle><Empty to={user ? '/account' : '/staff/sign-in?next=/' + page} action={user ? tr('My account', 'គណនីរបស់ខ្ញុំ') : tr('Staff sign-in', 'ចូលសម្រាប់បុគ្គលិក')}>{user ? tr('This page needs a staff account.', 'ទំព័រនេះត្រូវការគណនីបុគ្គលិក។') : tr('Sign in with your staff account to continue.', 'សូមចូលដោយគណនីបុគ្គលិករបស់អ្នក ដើម្បីបន្ត។')}</Empty></div>;
  return <>{children}</>;
}

export function POS() {
  return <StaffGate page="pos"><Sale /></StaffGate>;
}

/** Suggested notes for a cash payment: the exact amount, then the next few round amounts above it. */
function quickCash(total: string, currency: string) {
  const value = Number(total);
  if (!(value > 0)) return [];
  const steps = currency === 'KHR' ? [1000, 5000, 10000, 50000, 100000] : [5, 10, 20, 50, 100];
  const amounts = [value, ...steps.map((step) => Math.ceil(value / step) * step)];
  return [...new Set(amounts.map((entry) => entry.toFixed(currency === 'KHR' ? 0 : 2)))].slice(0, 4);
}

function Sale() {
  const navigate = useNavigate();
  const { products, loading, catalogError, refresh, ensureProducts, lang, tr, user, mockKhqrEnabled } = useStore();
  useEffect(() => { ensureProducts(); }, [ensureProducts]);
  const [shift, setShift] = useState<Shift | null>(null);
  const [shiftHistory, setShiftHistory] = useState<Shift[]>([]);
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('');
  const [items, setItems] = useState<CartLine[]>([]);
  const [serials, setSerials] = useState<Record<number, string>>({});
  const [cash, setCash] = useState('');
  const [discount, setDiscount] = useState('');
  const [method, setMethod] = useState('CASH');
  const [order, setOrder] = useState<Order>();
  const [problem, setProblem] = useState('');
  const [shiftError, setShiftError] = useState('');
  const [busy, setBusy] = useState(false);
  const key = useRef({ payload: '', value: newKey() });
  const searchRef = useRef<HTMLInputElement>(null);
  const cashRef = useRef<HTMLInputElement>(null);
  const saleRef = useRef<HTMLFormElement>(null);
  const inventory = products.flatMap((product) => product.variants.map((variant) => ({ product, variant, quantity: 1 })));
  const categories = [...new Set(products.map((product) => label(product.category)).filter(Boolean))];
  const query = search.trim().toLowerCase();
  const matches = inventory.filter(({ product, variant }) => (!category || label(product.category) === category)
    && [product.name, label(product.brand), variant.sku, variant.color, variant.storage, variant.name].join(' ').toLowerCase().includes(query));
  const saleCurrency = items[0]?.variant.currency || shift?.currency || 'USD';
  const canDiscount = has(user, 'discount_pos', ['MANAGER']);
  const canSell = has(user, 'create_pos', ['MANAGER', 'CASHIER']);
  const cents = (value: string) => Math.round(Number(value) * 100);
  const subtotal = totalOf(items);
  const discountValue = canDiscount ? Math.min(cents(discount), cents(subtotal)) : 0;
  const total = (Math.max(cents(subtotal) - discountValue, 0) / 100).toFixed(2);
  const cashBlocked = method === 'CASH' && shift?.currency !== saleCurrency;
  const cannotSubmit = busy || !canSell || !items.length || cashBlocked || (method === 'KHQR_MOCK' && !mockKhqrEnabled);
  const itemCount = items.reduce((sum, line) => sum + line.quantity, 0);
  const inBag = (id: number) => items.find((line) => line.variant.id === id)?.quantity ?? 0;

  async function loadShift() {
    try { const result = await api<{ current: Shift | null; recent: Shift[] }>('pos/shifts/'); setShift(result.current); setShiftHistory(result.recent); }
    catch (error) { setShiftError((error as Error).message); }
  }
  useEffect(() => { void loadShift(); }, []);

  // Register shortcuts: F2 or / to search, F4 for cash received, F9 or Ctrl+Enter to submit the sale.
  useEffect(() => {
    function shortcut(event: globalThis.KeyboardEvent) {
      if (event.defaultPrevented || document.querySelector('[aria-modal="true"]')) return;
      const typing = event.target instanceof HTMLElement && !!event.target.closest('input, select, textarea, [contenteditable="true"]');
      if (event.key === 'F2' || (event.key === '/' && !typing)) {
        event.preventDefault(); searchRef.current?.focus(); searchRef.current?.select();
      } else if (event.key === 'F4' && cashRef.current) {
        event.preventDefault(); cashRef.current.focus(); cashRef.current.select();
      } else if (event.key === 'F9' || ((event.ctrlKey || event.metaKey) && event.key === 'Enter')) {
        event.preventDefault(); saleRef.current?.requestSubmit();
      }
    }
    window.addEventListener('keydown', shortcut);
    return () => window.removeEventListener('keydown', shortcut);
  }, []);

  function add(item: CartLine) {
    if (!item.variant.available) return;
    if (items.length && item.variant.currency !== items[0].variant.currency) { setProblem(tr('Use one currency per sale.', 'ប្រើរូបិយប័ណ្ណតែមួយក្នុងមួយការលក់។')); return; }
    setItems((current) => {
      const found = current.find((line) => line.variant.id === item.variant.id);
      if (!found) return [...current, item];
      return current.map((line) => line === found ? { ...line, quantity: Math.min(line.quantity + 1, item.variant.available) } : line);
    });
    setOrder(undefined); setProblem('');
  }
  function decrease(id: number) {
    setItems((current) => current.flatMap((line) => line.variant.id !== id ? [line] : line.quantity === 1 ? [] : [{ ...line, quantity: line.quantity - 1 }]));
  }
  function remove(id: number) {
    setItems((current) => current.filter((line) => line.variant.id !== id));
    setSerials(({ [id]: _removed, ...rest }) => rest);
  }
  function clearSale() {
    setItems([]); setSerials({}); setCash(''); setDiscount(''); setProblem('');
    searchRef.current?.focus();
  }
  function searchKeys(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Escape' && search) { event.preventDefault(); setSearch(''); }
  }
  function findItem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    // A scanned or typed SKU adds that item; a search with only one result adds it too.
    const item = matches.find(({ variant }) => variant.sku.toLowerCase() === query) ?? (matches.length === 1 ? matches[0] : undefined);
    if (item) { add(item); setSearch(''); }
  }

  async function shiftAction(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setShiftError('');
    try {
      await api('pos/shifts/', { json: Object.fromEntries(new FormData(event.currentTarget)) });
      await loadShift();
    } catch (error) { setShiftError((error as Error).message); }
    finally { setBusy(false); }
  }
  async function sale(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (cannotSubmit) return;
    setBusy(true); setProblem('');
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const payload = {
      items: items.map(({ variant, quantity }) => ({ variant_id: variant.id, quantity, unit_id: quantity === 1 && serials[variant.id] ? Number(serials[variant.id]) : undefined })),
      payment_method: method, cash_received: method === 'CASH' ? cash : undefined,
      name: form.get('name') || undefined, phone: form.get('phone') || undefined, expected_total: total,
      discount: canDiscount && cents(discount) > 0 ? discount : undefined,
      discount_reason: canDiscount && cents(discount) > 0 ? form.get('discount_reason') : undefined,
    };
    const serialized = JSON.stringify(payload);
    if (key.current.payload !== serialized) key.current = { payload: serialized, value: newKey() };
    try {
      const submitted = await api<Order>('pos/sales/', { json: { ...payload, idempotency_key: key.current.value } });
      if (submitted.payment_method === 'KHQR_MOCK') {
        void refresh();
        navigate('/orders/' + submitted.id);
        return;
      }
      formElement.reset(); setOrder(submitted); setItems([]); setCash(''); setDiscount(''); setSerials({});
      key.current = { payload: '', value: newKey() }; void refresh(); void loadShift();
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }

  const closedShifts = shiftHistory.filter((item) => item.closed_at);
  return <div className="wrap page workspace pos-page">
    <PageTitle detail={tr('Scan or tap products, take payment, print the receipt.', 'ស្កេន ឬចុចផលិតផល ទទួលការទូទាត់ និងបោះពុម្ពបង្កាន់ដៃ។')}
      actions={<div className="button-row"><Link to="/admin?tab=orders" className="button secondary">{tr('Find pickup order', 'រកការបញ្ជាទិញមកយក')}<ArrowUpRight size={17} /></Link><Link to="/admin" className="button secondary">{tr('Admin', 'គ្រប់គ្រង')}</Link></div>}>{tr('Point of sale', 'កន្លែងលក់')}</PageTitle>
    {!canSell && <p className="muted">{tr('Your staff role cannot create POS sales.', 'គណនីបុគ្គលិកនេះមិនអាចបង្កើតការលក់ POS បានទេ។')}</p>}

    <section className="panel pos-shift" aria-labelledby="pos-shift-title">
      <div className="pos-shift-status">
        <h2 id="pos-shift-title">{tr('Register shift', 'វេនម៉ាស៊ីនគិតលុយ')}</h2>
        {shift ? <p className="inline-info"><span className="status-chip" data-tone="good">{tr('Open', 'បើក')}</span>{shift.register} · {shift.currency} · {tr('Opening float', 'ប្រាក់ដើម')} {amount(shift.opening_float, shift.currency, lang)}</p>
          : <p className="inline-info"><span className="status-chip" data-tone="wait">{tr('Closed', 'បិទ')}</span>{tr('Open a shift to take cash.', 'បើកវេនដើម្បីទទួលសាច់ប្រាក់។')}</p>}
      </div>
      {shift ? <form key={shift.id} className="inline-form" onSubmit={shiftAction}><input type="hidden" name="action" value="close" /><Field label={tr('Closing cash count', 'ចំនួនប្រាក់បិទ')}><input name="closing_count" type="number" min="0" step="0.01" required /></Field><button className="button secondary" disabled={busy}>{tr('Close shift', 'បិទវេន')}</button></form>
        : <form className="inline-form" onSubmit={shiftAction}><Field label={tr('Register', 'ម៉ាស៊ីនគិតលុយ')}><input name="register" defaultValue="Front counter" required /></Field><Field label={tr('Currency', 'រូបិយប័ណ្ណ')}><select name="currency"><option>USD</option><option>KHR</option></select></Field><Field label={tr('Opening float', 'ប្រាក់ដើម')}><input name="opening_float" type="number" min="0" step="0.01" required defaultValue="0.00" /></Field><button className="button primary" disabled={busy}>{tr('Open shift', 'បើកវេន')}</button></form>}
      <ErrorBox>{shiftError}</ErrorBox>
      {closedShifts.length > 0 && <details className="pos-history"><summary>{tr('Recent shifts', 'វេនថ្មីៗ')}</summary>{closedShifts.map((item) => <p key={item.id}>{item.register} · {new Date(item.closed_at!).toLocaleString()} · {tr('Discrepancy', 'ភាពខុសគ្នា')} {amount(item.discrepancy || '0', item.currency, lang)}</p>)}</details>}
    </section>

    <div className="pos-layout">
      <section className="panel pos-catalog" aria-labelledby="pos-find-title">
        <div className="pos-toolbar">
          <h2 id="pos-find-title">{tr('Find items', 'រកទំនិញ')}</h2>
          <form role="search" onSubmit={findItem} className="pos-search">
            <Field label={tr('Search or scan SKU', 'ស្វែងរក ឬស្កេន SKU')}><span className="input-icon"><ScanLine size={18} /><input ref={searchRef} type="search" value={search} onChange={(event) => setSearch(event.target.value)} onKeyDown={searchKeys} aria-keyshortcuts="F2" autoComplete="off" /></span></Field>
          </form>
          {categories.length > 1 && <div className="chip-row" role="group" aria-label={tr('Filter by category', 'ច្រោះតាមប្រភេទ')}>
            <button type="button" className="filter-chip" aria-pressed={!category} onClick={() => setCategory('')}>{tr('All', 'ទាំងអស់')}</button>
            {categories.map((name) => <button type="button" key={name} className="filter-chip" aria-pressed={category === name} onClick={() => setCategory(category === name ? '' : name)}>{name}</button>)}
          </div>}
        </div>
        <ErrorBox>{catalogError}</ErrorBox>
        {loading && <p role="status">{tr('Loading products…', 'កំពុងផ្ទុកផលិតផល…')}</p>}
        {!loading && matches.length === 0 && <p className="muted">{tr('No products found.', 'រកមិនឃើញផលិតផល។')}</p>}
        <p className="sr-only" role="status" aria-live="polite">{!loading && query ? tr(`${matches.length} items found`, `រកឃើញ ${matches.length}`) : ''}</p>
        <ul className="pos-grid" aria-label={tr('Products', 'ផលិតផល')}>
          {matches.slice(0, 60).map((item) => {
            const details = [item.variant.storage, item.variant.color].filter(Boolean).join(' · ');
            const price = amount(item.variant.price, item.variant.currency, lang);
            const count = inBag(item.variant.id);
            const stock = item.variant.available ? item.variant.available + tr(' left', ' នៅសល់') : tr('Out', 'អស់');
            return <li key={item.variant.id}>
              <button type="button" className="pos-tile" disabled={!item.variant.available || !canSell} onClick={() => add(item)}>
                <span className="sr-only">{tr('Add ', 'បន្ថែម ')}</span>
                <span className="pos-tile-art"><img src={productImage(item.product)} alt="" width="160" height="160" loading="lazy" decoding="async" /></span>
                <span className="pos-tile-name">{item.product.name}</span>
                <small>{details || item.variant.sku}</small>
                <span className="pos-tile-foot"><strong>{price}</strong><span className={'pos-stock' + (item.variant.available ? '' : ' is-out')}>{stock}</span></span>
                {count > 0 && <span className="pos-tile-count"><span className="sr-only">, </span>{count}<span className="sr-only">{tr(' in this sale', ' ក្នុងការលក់នេះ')}</span></span>}
                {details && <span className="sr-only">, SKU {item.variant.sku}</span>}
              </button>
            </li>;
          })}
        </ul>
        {matches.length > 60 && <p className="muted">{tr(`Showing 60 of ${matches.length}. Search to narrow the list.`, `បង្ហាញ 60 ក្នុងចំណោម ${matches.length}។ ស្វែងរកដើម្បីបង្រួម។`)}</p>}
        <p className="pos-shortcuts" aria-label={tr('Keyboard shortcuts', 'ផ្លូវកាត់ក្តារចុច')}>
          <span><kbd>F2</kbd> {tr('Search', 'ស្វែងរក')}</span><span><kbd>Enter</kbd> {tr('Add SKU', 'បន្ថែម SKU')}</span><span><kbd>F4</kbd> {tr('Cash', 'សាច់ប្រាក់')}</span><span><kbd>F9</kbd> {tr('Submit sale', 'បញ្ជូនការលក់')}</span>
        </p>
      </section>

      <div className="pos-side">
        {order && <aside className="panel form-stack confirmation" aria-live="polite">
          <h2><CheckCircle2 size={22} /> {order.receipt_number ? tr('Sale complete', 'ការលក់បានបញ្ចប់') : tr('Sale recorded', 'បានកត់ត្រាការលក់')}</h2>
          <p>{order.number} · {amount(order.total, order.currency, lang)}</p>
          <div className="button-row"><Link className="button primary" to={'/orders/' + order.id}><Printer size={18} />{order.receipt_number ? tr('Open receipt', 'បើកបង្កាន់ដៃ') : tr('Open sale', 'បើកការលក់')}</Link>
            <button type="button" className="button secondary" onClick={() => { setOrder(undefined); searchRef.current?.focus(); }}>{tr('New sale', 'ការលក់ថ្មី')}</button></div>
        </aside>}
        <form ref={saleRef} id="pos-cart" className="panel form-stack pos-cart" onSubmit={sale} aria-labelledby="pos-cart-title">
          <div className="section-title"><h2 id="pos-cart-title"><ShoppingBag size={21} /> {tr('Current sale', 'ការលក់បច្ចុប្បន្ន')}</h2>
            {items.length > 0 && <button type="button" className="plain-button" onClick={clearSale}><X size={16} />{tr('Clear', 'សម្អាត')}</button>}</div>
          <ErrorBox>{problem}</ErrorBox>
          {items.length === 0 && <div className="pos-empty"><ScanLine size={28} aria-hidden="true" /><p>{tr('Scan or add a product to begin.', 'ស្កេន ឬបន្ថែមផលិតផលដើម្បីចាប់ផ្តើម។')}</p></div>}
          {items.length > 0 && <ul className="pos-lines" aria-label={tr(`${itemCount} items in this sale`, `${itemCount} មុខក្នុងការលក់នេះ`)}>
            {items.map((item) => <li key={item.variant.id} className="pos-item">
              <img src={productImage(item.product)} alt="" width="48" height="48" />
              <div className="pos-item-text"><strong>{item.product.name}</strong><small>{[item.variant.storage, item.variant.color].filter(Boolean).join(' · ') || item.variant.sku} · {amount(item.variant.price, item.variant.currency, lang)}</small></div>
              <div className="quantity"><button type="button" className="icon-button" aria-label={tr('Decrease quantity', 'បន្ថយចំនួន') + ': ' + item.product.name} onClick={() => decrease(item.variant.id)}><Minus size={16} /></button><output aria-label={tr('Quantity', 'ចំនួន')}>{item.quantity}</output><button type="button" className="icon-button" aria-label={tr('Increase quantity', 'បង្កើនចំនួន') + ': ' + item.product.name} disabled={item.quantity >= item.variant.available} onClick={() => add(item)}><Plus size={16} /></button></div>
              <strong className="pos-line-total">{amount((cents(item.variant.price) * item.quantity) / 100, item.variant.currency, lang)}</strong>
              <button type="button" className="icon-button pos-remove" aria-label={tr('Remove ', 'ដក ') + item.product.name} onClick={() => remove(item.variant.id)}><Trash2 size={16} /></button>
              {item.variant.track_serial && item.quantity === 1 && <DeviceSelector sku={item.variant.sku} variantId={item.variant.id} value={serials[item.variant.id] || ''} change={(value) => setSerials({ ...serials, [item.variant.id]: value })} />}
            </li>)}
          </ul>}
          {items.length > 0 && <>
            <details><summary>{tr('Customer details (optional)', 'ព័ត៌មានអតិថិជន (ជាជម្រើស)')}</summary><div className="field-group">
              <Field label={tr('Customer name', 'ឈ្មោះអតិថិជន')}><input name="name" maxLength={120} autoComplete="name" /></Field><Field label={tr('Phone', 'ទូរសព្ទ')}><input name="phone" type="tel" maxLength={30} autoComplete="tel" /></Field>
            </div></details>
            {canDiscount && <details><summary>{tr('Authorized discount', 'បញ្ចុះតម្លៃដែលបានអនុញ្ញាត')}</summary><div className="field-group">
              <Field label={tr('Discount amount', 'ចំនួនបញ្ចុះតម្លៃ')}><input type="number" min="0" max={subtotal} step={saleCurrency === 'KHR' ? '1' : '0.01'} value={discount} onChange={(event) => setDiscount(event.target.value)} /></Field>
              <Field label={tr('Discount reason', 'មូលហេតុបញ្ចុះតម្លៃ')}><input name="discount_reason" required={cents(discount) > 0} maxLength={240} /></Field>
            </div></details>}
          </>}
          <fieldset className="segmented">
            <legend className="field-label">{tr('Payment method', 'វិធីសាស្ត្រទូទាត់')}</legend>
            <label><input type="radio" name="pos-method" value="CASH" checked={method === 'CASH'} onChange={() => setMethod('CASH')} /><span><Banknote size={18} />{tr('Cash', 'សាច់ប្រាក់')}</span></label>
            {mockKhqrEnabled && <label><input type="radio" name="pos-method" value="KHQR_MOCK" checked={method === 'KHQR_MOCK'} onChange={() => setMethod('KHQR_MOCK')} /><span><QrCode size={18} />{tr('KHQR demo', 'សាកល្បង KHQR')}</span></label>}
          </fieldset>
          {method === 'CASH' && <>
            <Field label={tr('Cash received', 'សាច់ប្រាក់ដែលបានទទួល') + ' (' + saleCurrency + ')'}><input ref={cashRef} type="number" min={total} step="0.01" required value={cash} onChange={(event) => setCash(event.target.value)} aria-keyshortcuts="F4" /></Field>
            {items.length > 0 && <div className="chip-row" role="group" aria-label={tr('Quick cash amounts', 'ចំនួនសាច់ប្រាក់រហ័ស')}>
              {quickCash(total, saleCurrency).map((value, index) => <button type="button" key={value} className="filter-chip" aria-pressed={cash === value} onClick={() => setCash(value)}>{index === 0 ? tr('Exact', 'ចំនួនពិត') + ' ' : ''}{amount(value, saleCurrency, lang)}</button>)}
            </div>}
            {cashBlocked && <p className="muted">{tr('Open a matching currency shift to accept cash.', 'បើកវេនរូបិយប័ណ្ណដូចគ្នាដើម្បីទទួលសាច់ប្រាក់។')}</p>}
          </>}
          <div className="pos-totals">
            <div className="summary-line"><span>{tr('Subtotal', 'សរុបរង')}</span><span>{amount(subtotal, saleCurrency, lang)}</span></div>
            {discountValue > 0 && <div className="summary-line"><span>{tr('Discount', 'បញ្ចុះតម្លៃ')}</span><span>−{amount(discountValue / 100, saleCurrency, lang)}</span></div>}
            {method === 'CASH' && <div className="summary-line"><span>{tr('Change', 'ប្រាក់អាប់')}</span><strong>{amount(Math.max(0, Number(cash) - Number(total)), saleCurrency, lang)}</strong></div>}
            <div className="summary-line order-total"><strong>{tr('Total', 'សរុប')}</strong><strong className="pos-grand-total">{amount(total, saleCurrency, lang)}</strong></div>
          </div>
          {method === 'KHQR_MOCK' && <small>{tr('Demo only. This reserves the items without collecting money.', 'សម្រាប់សាកល្បងប៉ុណ្ណោះ។ ទំនិញត្រូវបានរក្សាទុកដោយគ្មានការទទួលប្រាក់។')}</small>}
          <button className="button primary pos-charge" disabled={cannotSubmit} aria-keyshortcuts="F9">{busy ? tr('Saving…', 'កំពុងរក្សាទុក…') : <>{method === 'KHQR_MOCK' ? tr('Open demo QR', 'បើកកូដ QR សាកល្បង') : tr('Submit sale', 'បញ្ជូនការលក់')} · {amount(total, saleCurrency, lang)}<kbd aria-hidden="true">F9</kbd></>}</button>
        </form>
      </div>
    </div>
    {items.length > 0 && <a className="pos-jump" href="#pos-cart"><ShoppingBag size={19} /><span>{tr('Current sale', 'ការលក់បច្ចុប្បន្ន')} · {tr(`${itemCount} ${itemCount === 1 ? 'item' : 'items'}`, `${itemCount} មុខ`)}</span><strong>{amount(total, saleCurrency, lang)}</strong></a>}
  </div>;
}

function DeviceSelector({ sku, variantId, value, change }: { sku: string; variantId: number; value: string; change: (value: string) => void }) {
  const { tr } = useStore();
  const [units, setUnits] = useState<{ id: number; serial_number: string; status: string }[]>([]);
  const [problem, setProblem] = useState('');
  useEffect(() => {
    let active = true;
    async function query() {
      try {
        const stock = (await listAll<{ id: number; variant: number }>('admin/inventory/?search=' + encodeURIComponent(sku))).find((entry) => entry.variant === variantId);
        if (!stock || !active) return;
        const entries = await listAll<typeof units[number]>('admin/inventory/' + stock.id + '/units/');
        if (active) setUnits(entries.filter((unit) => unit.status === 'AVAILABLE'));
      } catch (error) { if (active) setProblem((error as Error).message); }
    }
    void query();
    return () => { active = false; };
  }, [sku, variantId]);
  return <Field label={tr('Allocate device by serial', 'ជ្រើសឧបករណ៍តាមលេខស៊េរី')} className="pos-serial">
    <select value={value} onChange={(event) => change(event.target.value)}><option value="">{tr('Allocate automatically', 'ជ្រើសដោយស្វ័យប្រវត្តិ')}</option>{units.map((unit) => <option value={unit.id} key={unit.id}>{unit.serial_number}</option>)}</select>
    {problem && <small role="status">{problem}</small>}
  </Field>;
}
