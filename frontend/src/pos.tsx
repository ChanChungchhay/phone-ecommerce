import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react';
import {
  Banknote, CheckCircle2, CircleHelp, Keyboard, Minus, PackageCheck, PauseCircle, Plus, Printer, QrCode, RefreshCw, ScanLine, ShoppingBag, Trash2, WifiOff, X,
} from 'lucide-react';
import { Link } from 'react-router-dom';
import { has } from './access';
import {
  amount, api, ApiError, isEmployee, label, listAll, newKey, orderAction, productImage, rows,
  type LookupResult, type Order, type Product, type ShiftListing, type Variant,
} from './api';
import { PaymentStatus } from './payment-status';
import { watchPayment } from './payment-state';
import {
  addLine, checkTender, discountCap, lineCount, looksScanned, quickCash, saleBlocked, saleItems, subtotalOf, toMinor, fromMinor,
  type PosLine, type SaleBlock,
} from './pos-logic';
import { OpenSales, PickupPanel } from './pos-pickup';
import { ShiftPanel } from './pos-shift';
import { useStore } from './store';
import { Empty, ErrorBox, Field, PageTitle } from './ui';
import './pos.css';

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

/** The browser's own network flag. A failed request also counts as offline until a request succeeds again. */
function useOnline() {
  const [online, setOnline] = useState(() => navigator.onLine);
  useEffect(() => {
    const up = () => setOnline(true);
    const down = () => setOnline(false);
    window.addEventListener('online', up);
    window.addEventListener('offline', down);
    return () => { window.removeEventListener('online', up); window.removeEventListener('offline', down); };
  }, []);
  return online;
}

/** A request that never got an answer: the server may or may not have acted on it. */
const unanswered = (failure: unknown) => !(failure instanceof ApiError) || failure.status >= 500;
/** No route to the API: a network error, a gateway error, or a proxy reply without the API's JSON body. */
const lostConnection = (failure: unknown) => !(failure instanceof ApiError) || [502, 503, 504].includes(failure.status)
  || (failure.status >= 500 && failure.data === undefined);

const shortcutList = (tr: (en: string, km: string) => string): [string, string][] => [
  ['F2  /', tr('Search or scan', 'ស្វែងរក ឬស្កេន')],
  ['Enter', tr('Add the typed or scanned code', 'បន្ថែមកូដដែលបានវាយ ឬស្កេន')],
  ['F4', tr('Cash received', 'សាច់ប្រាក់ដែលបានទទួល')],
  ['F6', tr('Pickup at the till', 'មកយកនៅតុគិតលុយ')],
  ['F9  Ctrl+Enter', tr('Submit the sale', 'បញ្ជូនការលក់')],
  ['Esc', tr('Clear the search or close a window', 'សម្អាតការស្វែងរក ឬបិទផ្ទាំង')],
  ['?', tr('Show these shortcuts', 'បង្ហាញផ្លូវកាត់')],
];

function Sale() {
  const { products, loading, catalogError, refresh, ensureProducts, lang, tr, user, khqr } = useStore();
  useEffect(() => { ensureProducts(); }, [ensureProducts]);
  const browserOnline = useOnline();
  const [connectionLost, setConnectionLost] = useState(false);
  const online = browserOnline && !connectionLost;
  const [listing, setListing] = useState<ShiftListing | null>(null);
  const [shiftError, setShiftError] = useState('');
  const [openSales, setOpenSales] = useState<Order[]>([]);
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('');
  const [lines, setLines] = useState<PosLine[]>([]);
  const [cash, setCash] = useState('');
  const [discount, setDiscount] = useState('');
  const [discountReason, setDiscountReason] = useState('');
  const [customer, setCustomer] = useState({ name: '', phone: '' });
  const [method, setMethod] = useState<'CASH' | 'KHQR' | 'KHQR_MOCK'>('CASH');
  const [done, setDone] = useState<Order>();
  const [qr, setQr] = useState<Order>();
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  const [uncertain, setUncertain] = useState(false);
  const [discarding, setDiscarding] = useState(false);
  const [pickup, setPickup] = useState(false);
  const [help, setHelp] = useState(false);
  const sending = useRef(false);
  // Same sale, same key: a lost answer resent with this key never makes a second sale.
  const key = useRef({ payload: '', value: newKey() });
  const searchRef = useRef<HTMLInputElement>(null);
  const cashRef = useRef<HTMLInputElement>(null);
  const saleRef = useRef<HTMLFormElement>(null);
  const scan = useRef<{ text: string; last: number; gaps: number[] }>({ text: '', last: 0, gaps: [] });

  const shift = listing?.current ?? null;
  const canSell = has(user, 'create_pos', ['MANAGER', 'CASHIER']);
  const canPickup = has(user, 'fulfill_orders', ['MANAGER', 'CASHIER']);
  const qrMethod = khqr.method;
  const locked = busy || uncertain || !!qr;
  const inventory = products.flatMap((product) => product.variants.map((variant) => ({ product, variant })));
  const categories = [...new Set(products.map((product) => label(product.category)).filter(Boolean))];
  const query = search.trim().toLowerCase();
  const matches = inventory.filter(({ product, variant }) => (!category || label(product.category) === category)
    && [product.name, label(product.brand), variant.sku, variant.color, variant.storage, variant.name].join(' ').toLowerCase().includes(query));
  const saleCurrency = lines[0]?.variant.currency || shift?.currency || 'USD';
  const subtotal = subtotalOf(lines, saleCurrency);
  const cap = discountCap(subtotal, listing?.discount, saleCurrency);
  const discountMinor = discount.trim() ? toMinor(discount, saleCurrency) : 0;
  const discountOk = discountMinor === 0 || (!Number.isNaN(discountMinor) && discountMinor <= toMinor(cap, saleCurrency) && !!discountReason.trim());
  const total = fromMinor(Math.max(toMinor(subtotal, saleCurrency) - (discountOk ? discountMinor : 0), 0), saleCurrency);
  const tender = checkTender(total, cash, saleCurrency);
  const count = lineCount(lines);
  const blocked: SaleBlock | null = saleBlocked({
    online, uncertain, busy, canSell, lines: lines.length, method, shiftCurrency: shift?.currency, saleCurrency, tender,
    qrAvailable: !!qrMethod && method === qrMethod, discountOk,
  });
  const inSale = (id: number) => lines.filter((line) => line.variant.id === id).reduce((sum, line) => sum + line.quantity, 0);

  const loadListing = useCallback(async () => {
    try {
      const [shifts, open] = await Promise.all([api<ShiftListing>('pos/shifts/', { cache: 'no-store' }), api<{ results: Order[] }>('pos/sales/open/', { cache: 'no-store' })]);
      setListing(shifts); setOpenSales(rows(open)); setShiftError(''); setConnectionLost(false);
    } catch (failure) {
      if (lostConnection(failure)) setConnectionLost(true);
      setShiftError((failure as Error).message);
    }
  }, []);
  // Loads on arrival and again whenever the browser comes back online.
  useEffect(() => { if (browserOnline) void loadListing(); }, [browserOnline, loadListing]);
  useEffect(() => { if (method !== 'CASH' && method !== qrMethod) setMethod('CASH'); }, [qrMethod, method]);
  // The floating "Current sale" bar (phones and tablets) hides while the sale itself is on screen.
  const [cartInView, setCartInView] = useState(false);
  useEffect(() => {
    const form = saleRef.current;
    if (!form || typeof IntersectionObserver === 'undefined') return;
    const observer = new IntersectionObserver(([entry]) => setCartInView(entry.isIntersecting), { threshold: 0.15 });
    observer.observe(form);
    return () => observer.disconnect();
  }, [qr]);
  // Back to scanning once the till is free again, unless the cashier is working in another field.
  useEffect(() => {
    if (!locked && (document.activeElement === document.body || document.activeElement === null)) searchRef.current?.focus();
  }, [locked]);

  function add(product: Product, variant: Variant, unit?: { id: number; serial: string }) {
    if (locked) return;
    if (lines.length && variant.currency && variant.currency !== saleCurrency) {
      setProblem(tr('Use one currency per sale.', 'ប្រើរូបិយប័ណ្ណតែមួយក្នុងមួយការលក់។')); return;
    }
    const next = addLine(lines, product, variant, unit);
    if (next === lines) {
      setProblem(unit && lines.some((line) => line.unitId === unit.id) ? tr('That device is already in this sale.', 'ឧបករណ៍នោះមានក្នុងការលក់នេះរួចហើយ។')
        : tr('No more of this item is available.', 'ទំនិញនេះអស់ហើយ។'));
      return;
    }
    setLines(next); setDone(undefined); setProblem('');
  }
  function setQuantity(line: PosLine, quantity: number) {
    if (locked) return;
    setLines((current) => quantity <= 0 ? current.filter((entry) => entry.key !== line.key)
      : current.map((entry) => entry.key === line.key ? { ...entry, quantity: Math.min(quantity, entry.variant.available) } : entry));
  }
  function setUnit(line: PosLine, unitId: string, serial: string) {
    if (locked) return;
    setLines((current) => current.map((entry) => entry.key === line.key ? { ...entry, unitId: unitId ? Number(unitId) : undefined, serial: serial || undefined } : entry));
  }
  function clearSale() {
    setLines([]); setCash(''); setDiscount(''); setDiscountReason(''); setCustomer({ name: '', phone: '' }); setProblem('');
    setUncertain(false); setDiscarding(false); key.current = { payload: '', value: newKey() };
    searchRef.current?.focus();
  }

  /** A scanned or typed code: a SKU on screen first, then the server (barcode, serial number, IMEI or SKU). */
  async function findCode(code: string) {
    const text = code.trim();
    if (!text || locked) return;
    const local = inventory.find(({ variant }) => variant.sku.toLowerCase() === text.toLowerCase() && !variant.track_serial);
    if (local) { add(local.product, local.variant); setSearch(''); return; }
    if (!online) { setProblem(tr('Offline. Scanning needs the connection to check stock.', 'គ្មានអ៊ីនធឺណិត។ ការស្កេនត្រូវការការតភ្ជាប់ដើម្បីពិនិត្យស្តុក។')); return; }
    try {
      const found = await api<LookupResult>('pos/lookup/', { json: { code: text } });
      const variant = found.product.variants.find((entry) => entry.id === found.variant_id);
      if (!variant) return;
      if (!found.sellable) { setProblem(text + ': ' + (found.reason || tr('Not available for sale.', 'មិនអាចលក់បាន។'))); return; }
      add(found.product, variant, found.unit ?? undefined);
      setSearch('');
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 404) {
        if (matches.length === 1 && matches[0].variant.available) { add(matches[0].product, matches[0].variant); setSearch(''); return; }
        setProblem(tr(`No item matches “${text}”.`, `គ្មានទំនិញត្រូវនឹង “${text}”។`));
      } else {
        if (lostConnection(failure)) setConnectionLost(true);
        setProblem((failure as Error).message);
      }
    }
  }
  function findItem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void findCode(search);
  }
  function searchKeys(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Escape' && search) { event.preventDefault(); setSearch(''); }
  }

  // Shortcuts, and a keyboard-wedge scanner when no field has focus.
  const findRef = useRef(findCode);
  findRef.current = findCode;
  useEffect(() => {
    function onKey(event: globalThis.KeyboardEvent) {
      if (event.defaultPrevented) return;
      if (document.querySelector('[aria-modal="true"]')) return;
      const typing = event.target instanceof HTMLElement && !!event.target.closest('input, select, textarea, [contenteditable="true"]');
      if (event.key === 'F2' || (event.key === '/' && !typing)) {
        event.preventDefault(); searchRef.current?.focus(); searchRef.current?.select();
      } else if (event.key === 'F4' && cashRef.current) {
        event.preventDefault(); cashRef.current.focus(); cashRef.current.select();
      } else if (event.key === 'F6') {
        event.preventDefault(); setPickup((current) => !current);
      } else if (event.key === 'F9' || ((event.ctrlKey || event.metaKey) && event.key === 'Enter')) {
        event.preventDefault(); saleRef.current?.requestSubmit();
      } else if (event.key === '?' && !typing) {
        event.preventDefault(); setHelp(true);
      } else if (!typing && !event.ctrlKey && !event.metaKey && !event.altKey) {
        const state = scan.current;
        const now = performance.now();
        if (event.key === 'Enter') {
          if (state.text.length >= 4 && looksScanned(state.gaps)) { event.preventDefault(); void findRef.current(state.text); }
          scan.current = { text: '', last: 0, gaps: [] };
        } else if (event.key.length === 1) {
          const gap = state.last ? now - state.last : 0;
          scan.current = gap > 120 ? { text: event.key, last: now, gaps: [] }
            : { text: state.text + event.key, last: now, gaps: state.last ? [...state.gaps, gap] : [] };
        }
      }
    }
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (sending.current || qr) return;
    // While a sale is unconfirmed the button resends the same request; nothing else can be sold until it is settled.
    if (uncertain ? !browserOnline || busy : blocked) return;
    if (!uncertain) {
      const payload = {
        items: saleItems(lines), payment_method: method, expected_total: total,
        cash_received: method === 'CASH' ? fromMinor(toMinor(cash, saleCurrency), saleCurrency) : undefined,
        name: customer.name.trim() || undefined, phone: customer.phone.trim() || undefined,
        discount: discountMinor > 0 ? fromMinor(discountMinor, saleCurrency) : undefined,
        discount_reason: discountMinor > 0 ? discountReason.trim() : undefined,
      };
      const serialized = JSON.stringify(payload);
      if (key.current.payload !== serialized) key.current = { payload: serialized, value: newKey() };
    }
    sending.current = true; setBusy(true); setProblem('');
    try {
      const order = await api<Order>('pos/sales/', { json: { ...JSON.parse(key.current.payload), idempotency_key: key.current.value } });
      setUncertain(false); setConnectionLost(false);
      setLines([]); setCash(''); setDiscount(''); setDiscountReason(''); setCustomer({ name: '', phone: '' });
      key.current = { payload: '', value: newKey() };
      if (order.status === 'PENDING') setQr(order); else setDone(order);
      void refresh(); void loadListing();
    } catch (failure) {
      if (unanswered(failure)) {
        setUncertain(true);
        if (lostConnection(failure)) setConnectionLost(true);
        setProblem(tr('No answer from the server. The sale may or may not be saved. Check again sends the same sale; it cannot be charged twice.',
          'គ្មានចម្លើយពីម៉ាស៊ីនមេ។ ការលក់អាចបានរក្សាទុក ឬមិនទាន់។ “ពិនិត្យម្ដងទៀត” ផ្ញើការលក់ដដែល ហើយមិនគិតប្រាក់ពីរដងទេ។'));
      } else {
        // The server answered with a refusal, so no sale exists under this key.
        setUncertain(false);
        setProblem((failure as Error).message);
        if (failure instanceof ApiError && failure.status === 409) void refresh();
      }
    } finally { sending.current = false; setBusy(false); }
  }
  async function retryConnection() {
    setConnectionLost(false);
    await loadListing();
  }

  const blockText: Partial<Record<SaleBlock, string>> = {
    offline: tr('Offline. New sales are blocked until the connection is back.', 'គ្មានអ៊ីនធឺណិត។ ការលក់ថ្មីត្រូវបានបិទរហូតដល់មានការតភ្ជាប់។'),
    role: tr('Your staff role cannot create POS sales.', 'គណនីបុគ្គលិកនេះមិនអាចបង្កើតការលក់ POS បានទេ។'),
    'no-shift': tr('Open a shift to take cash.', 'បើកវេនដើម្បីទទួលសាច់ប្រាក់។'),
    currency: tr(`This sale is in ${saleCurrency}. Open a ${saleCurrency} shift to take cash.`, `ការលក់នេះជា ${saleCurrency}។ បើកវេន ${saleCurrency} ដើម្បីទទួលសាច់ប្រាក់។`),
    tender: tender.ok ? '' : tender.reason === 'short' ? tr('Cash received is less than the total.', 'សាច់ប្រាក់ដែលបានទទួលតិចជាងសរុប។')
      : tender.reason === 'invalid' ? (saleCurrency === 'KHR' ? tr('Enter whole riel.', 'សូមបញ្ចូលរៀលគត់។') : tr('Enter an amount with at most 2 decimals.', 'សូមបញ្ចូលចំនួនមិនលើស 2 ខ្ទង់ទសភាគ។'))
        : tr('Enter the cash received.', 'បញ្ចូលសាច់ប្រាក់ដែលបានទទួល។'),
    'qr-off': tr('KHQR is not available right now.', 'KHQR មិនអាចប្រើបានឥឡូវនេះ។'),
    discount: tr(`A discount needs a reason and can be at most ${amount(cap, saleCurrency, lang)}.`, `ការបញ្ចុះតម្លៃត្រូវការមូលហេតុ ហើយមិនលើស ${amount(cap, saleCurrency, lang)}។`),
  };
  const reason = blocked ? blockText[blocked] : '';

  return <div className="wrap page workspace pos-page">
    <PageTitle detail={tr('Scan or tap products, take payment, print the receipt.', 'ស្កេន ឬចុចផលិតផល ទទួលការទូទាត់ និងបោះពុម្ពបង្កាន់ដៃ។')}
      actions={<div className="button-row">
        {canPickup && <button type="button" className="button secondary" aria-pressed={pickup} aria-keyshortcuts="F6" onClick={() => setPickup(!pickup)}><PackageCheck size={17} aria-hidden="true" />{tr('Pickup', 'មកយក')}<kbd aria-hidden="true">F6</kbd></button>}
        <button type="button" className="button secondary" aria-haspopup="dialog" onClick={() => setHelp(true)}><Keyboard size={17} aria-hidden="true" />{tr('Shortcuts', 'ផ្លូវកាត់')}</button>
        <Link to="/admin" className="button secondary">{tr('Admin', 'គ្រប់គ្រង')}</Link>
      </div>}>{tr('Point of sale', 'កន្លែងលក់')}</PageTitle>

    {!online && <div className="pos-offline" role="alert">
      <WifiOff size={20} aria-hidden="true" />
      <p><strong>{tr('Offline', 'គ្មានអ៊ីនធឺណិត')}</strong> {tr('The till cannot confirm sales or payments. Nothing is sold until the connection is back.', 'តុគិតលុយមិនអាចបញ្ជាក់ការលក់ ឬការទូទាត់បានទេ។ គ្មានការលក់រហូតដល់មានការតភ្ជាប់វិញ។')}</p>
      {browserOnline && <button type="button" className="button secondary" onClick={() => void retryConnection()}><RefreshCw size={17} aria-hidden="true" />{tr('Try again', 'ព្យាយាមម្ដងទៀត')}</button>}
    </div>}

    <ShiftPanel listing={listing} reload={loadListing} online={online} error={shiftError} />
    {!qr && <OpenSales sales={openSales} resume={(order) => { setDone(undefined); setQr(order); }} />}
    {pickup && canPickup && <PickupPanel online={online} shiftCurrency={shift?.currency} close={() => setPickup(false)} done={() => { void refresh(); void loadListing(); }} />}

    <div className="pos-layout">
      <section className="panel pos-catalog" aria-labelledby="pos-find-title">
        <div className="pos-toolbar">
          <h2 id="pos-find-title">{tr('Find items', 'រកទំនិញ')}</h2>
          <form role="search" onSubmit={findItem} className="pos-search">
            <Field label={tr('Search, or scan a barcode, SKU, serial or IMEI', 'ស្វែងរក ឬស្កេនបាកូដ SKU លេខស៊េរី ឬ IMEI')}><span className="input-icon"><ScanLine size={18} aria-hidden="true" />
              <input ref={searchRef} type="search" value={search} onChange={(event) => setSearch(event.target.value)} onKeyDown={searchKeys}
                aria-keyshortcuts="F2" autoComplete="off" autoCapitalize="none" spellCheck={false} enterKeyHint="search" autoFocus disabled={locked} /></span></Field>
          </form>
          {categories.length > 1 && <div className="chip-row" role="group" aria-label={tr('Filter by category', 'ច្រោះតាមប្រភេទ')}>
            <button type="button" className="filter-chip" aria-pressed={!category} onClick={() => setCategory('')}>{tr('All', 'ទាំងអស់')}</button>
            {categories.map((name) => <button type="button" key={name} className="filter-chip" aria-pressed={category === name} onClick={() => setCategory(category === name ? '' : name)}>{name}</button>)}
          </div>}
        </div>
        <ErrorBox>{catalogError}</ErrorBox>
        {loading && <p role="status">{tr('Loading products…', 'កំពុងផ្ទុកផលិតផល…')}</p>}
        {!loading && matches.length === 0 && <p className="muted">{tr('No products found. Press Enter to look the code up.', 'រកមិនឃើញផលិតផល។ ចុច Enter ដើម្បីរកកូដ។')}</p>}
        <p className="sr-only" role="status" aria-live="polite">{!loading && query ? tr(`${matches.length} items found`, `រកឃើញ ${matches.length}`) : ''}</p>
        <ul className="pos-grid" aria-label={tr('Products', 'ផលិតផល')}>
          {matches.slice(0, 60).map(({ product, variant }) => {
            const details = [variant.storage, variant.color].filter(Boolean).join(' · ');
            const taken = inSale(variant.id);
            const left = variant.available - taken;
            const stock = left > 0 ? left + tr(' left', ' នៅសល់') : variant.available ? tr('All in sale', 'ក្នុងការលក់ទាំងអស់') : tr('Out', 'អស់');
            return <li key={variant.id}>
              <button type="button" className="pos-tile" disabled={left <= 0 || !canSell || locked} onClick={() => add(product, variant)}>
                <span className="sr-only">{tr('Add ', 'បន្ថែម ')}</span>
                <span className="pos-tile-art"><img src={productImage(product)} alt="" width="160" height="160" loading="lazy" decoding="async" /></span>
                <span className="pos-tile-name">{product.name}</span>
                <small>{details || variant.sku}</small>
                <span className="pos-tile-foot"><strong>{amount(variant.price, variant.currency, lang)}</strong><span className={'pos-stock' + (left > 0 ? '' : ' is-out')}>{stock}</span></span>
                {taken > 0 && <span className="pos-tile-count"><span className="sr-only">, </span>{taken}<span className="sr-only">{tr(' in this sale', ' ក្នុងការលក់នេះ')}</span></span>}
                {details && <span className="sr-only">, SKU {variant.sku}</span>}
              </button>
            </li>;
          })}
        </ul>
        {matches.length > 60 && <p className="muted">{tr(`Showing 60 of ${matches.length}. Search to narrow the list.`, `បង្ហាញ 60 ក្នុងចំណោម ${matches.length}។ ស្វែងរកដើម្បីបង្រួម។`)}</p>}
        <p className="pos-shortcuts" aria-hidden="true">
          <span><kbd>F2</kbd> {tr('Search', 'ស្វែងរក')}</span><span><kbd>F4</kbd> {tr('Cash', 'សាច់ប្រាក់')}</span><span><kbd>F6</kbd> {tr('Pickup', 'មកយក')}</span>
          <span><kbd>F9</kbd> {tr('Submit sale', 'បញ្ជូនការលក់')}</span><span><kbd>?</kbd> {tr('All shortcuts', 'ផ្លូវកាត់ទាំងអស់')}</span>
        </p>
      </section>

      <div className="pos-side">
        {done && <SaleDone order={done} close={() => { setDone(undefined); searchRef.current?.focus(); }} />}
        {qr ? <TillPayment order={qr} setOrder={setQr} online={online}
          finish={(order) => { setQr(undefined); setDone(order.status === 'COMPLETED' ? order : undefined); void refresh(); void loadListing(); }}
          park={() => { setQr(undefined); void loadListing(); }} changed={() => { void refresh(); void loadListing(); }} />
          : <form ref={saleRef} id="pos-cart" className="panel form-stack pos-cart" onSubmit={submit} aria-labelledby="pos-cart-title" aria-busy={busy}>
            <div className="section-title"><h2 id="pos-cart-title"><ShoppingBag size={21} aria-hidden="true" /> {tr('Current sale', 'ការលក់បច្ចុប្បន្ន')}</h2>
              {lines.length > 0 && !uncertain && <button type="button" className="plain-button" onClick={clearSale} disabled={busy}><X size={16} aria-hidden="true" />{tr('Clear', 'សម្អាត')}</button>}</div>
            {uncertain && <div className="pos-uncertain" role="alert">
              <strong>{tr('Sale not confirmed yet', 'ការលក់មិនទាន់បានបញ្ជាក់')}</strong>
              <p>{tr('Keep the cash and the items until the till confirms. Check again when the connection is back.', 'សូមរក្សាសាច់ប្រាក់ និងទំនិញរហូតដល់តុគិតលុយបញ្ជាក់។ ពិនិត្យម្ដងទៀតពេលមានការតភ្ជាប់។')}</p>
              {!discarding ? <button type="button" className="plain-button" onClick={() => setDiscarding(true)}>{tr('Discard this sale…', 'បោះបង់ការលក់នេះ…')}</button>
                : <div className="button-row"><span>{tr('Only discard it if you are sure it was not saved (check Admin → Orders).', 'បោះបង់តែពេលអ្នកប្រាកដថាវាមិនបានរក្សាទុក (ពិនិត្យ គ្រប់គ្រង → ការបញ្ជាទិញ)។')}</span>
                  <button type="button" className="button secondary" onClick={clearSale}>{tr('Discard', 'បោះបង់')}</button>
                  <button type="button" className="button secondary" onClick={() => setDiscarding(false)}>{tr('Keep', 'រក្សាទុក')}</button></div>}
            </div>}
            <ErrorBox>{problem}</ErrorBox>
            {lines.length === 0 && <div className="pos-empty"><ScanLine size={28} aria-hidden="true" /><p>{tr('Scan or add a product to begin.', 'ស្កេន ឬបន្ថែមផលិតផលដើម្បីចាប់ផ្តើម។')}</p></div>}
            {lines.length > 0 && <ul className="pos-lines" aria-label={tr(`${count} items in this sale`, `${count} មុខក្នុងការលក់នេះ`)}>
              {lines.map((line) => <li key={line.key} className="pos-item">
                <img src={productImage(line.product)} alt="" width="48" height="48" />
                <div className="pos-item-text"><strong>{line.product.name}</strong><small>{[line.variant.storage, line.variant.color].filter(Boolean).join(' · ') || line.variant.sku} · {amount(line.variant.price, line.variant.currency, lang)}</small></div>
                {line.variant.track_serial ? <span className="pos-qty-one">1 ×</span>
                  : <div className="quantity">
                    <button type="button" className="icon-button" disabled={locked} aria-label={tr('Decrease quantity', 'បន្ថយចំនួន') + ': ' + line.product.name} onClick={() => setQuantity(line, line.quantity - 1)}><Minus size={16} /></button>
                    <output aria-label={tr('Quantity', 'ចំនួន')}>{line.quantity}</output>
                    <button type="button" className="icon-button" disabled={locked || line.quantity >= line.variant.available} aria-label={tr('Increase quantity', 'បង្កើនចំនួន') + ': ' + line.product.name} onClick={() => setQuantity(line, line.quantity + 1)}><Plus size={16} /></button>
                  </div>}
                <strong className="pos-line-total">{amount(fromMinor(toMinor(line.variant.price, saleCurrency) * line.quantity, saleCurrency), saleCurrency, lang)}</strong>
                <button type="button" className="icon-button pos-remove" disabled={locked} aria-label={tr('Remove ', 'ដក ') + line.product.name} onClick={() => setQuantity(line, 0)}><Trash2 size={16} /></button>
                {line.variant.track_serial && <DeviceSelector line={line} taken={lines.filter((entry) => entry !== line && entry.unitId).map((entry) => entry.unitId!)} disabled={locked}
                  change={(unitId, serial) => setUnit(line, unitId, serial)} />}
              </li>)}
            </ul>}
            {lines.length > 0 && <>
              <details><summary>{tr('Customer (optional)', 'អតិថិជន (ជាជម្រើស)')}</summary><div className="field-group">
                <Field label={tr('Customer name', 'ឈ្មោះអតិថិជន')}><input value={customer.name} disabled={locked} onChange={(event) => setCustomer({ ...customer, name: event.target.value })} maxLength={120} autoComplete="off" /></Field>
                <Field label={tr('Phone', 'ទូរសព្ទ')}><input value={customer.phone} disabled={locked} onChange={(event) => setCustomer({ ...customer, phone: event.target.value })} type="tel" inputMode="tel" maxLength={30} autoComplete="off" /></Field>
              </div></details>
              {listing?.discount.allowed && <details open={discountMinor > 0}><summary>{tr('Discount', 'បញ្ចុះតម្លៃ')} · {tr('up to ', 'រហូតដល់ ')}{amount(cap, saleCurrency, lang)}</summary><div className="field-group">
                <Field label={tr('Discount amount', 'ចំនួនបញ្ចុះតម្លៃ') + ' (' + saleCurrency + ')'}><input type="number" inputMode="decimal" min="0" max={cap} step={saleCurrency === 'KHR' ? '1' : '0.01'} value={discount} disabled={locked}
                  onChange={(event) => setDiscount(event.target.value)} aria-invalid={!discountOk && discountMinor !== 0} /></Field>
                <Field label={tr('Reason (required)', 'មូលហេតុ (ចាំបាច់)')}><input value={discountReason} disabled={locked} onChange={(event) => setDiscountReason(event.target.value)} required={discountMinor > 0} maxLength={240} /></Field>
              </div></details>}
            </>}
            <fieldset className="segmented" disabled={locked}>
              <legend className="field-label">{tr('Payment method', 'វិធីសាស្ត្រទូទាត់')}</legend>
              <label><input type="radio" name="pos-method" value="CASH" checked={method === 'CASH'} onChange={() => setMethod('CASH')} /><span><Banknote size={18} aria-hidden="true" />{tr('Cash', 'សាច់ប្រាក់')}</span></label>
              {qrMethod && <label><input type="radio" name="pos-method" value={qrMethod} checked={method === qrMethod} onChange={() => setMethod(qrMethod)} /><span><QrCode size={18} aria-hidden="true" />
                {qrMethod === 'KHQR_MOCK' ? tr('KHQR demo', 'សាកល្បង KHQR') : khqr.sandbox ? tr('KHQR sandbox', 'KHQR សាកល្បង') : 'KHQR'}</span></label>}
            </fieldset>
            {method === 'CASH' && <>
              <Field label={tr('Cash received', 'សាច់ប្រាក់ដែលបានទទួល') + ' (' + saleCurrency + ')'}>
                <input ref={cashRef} type="text" inputMode="decimal" autoComplete="off" value={cash} disabled={locked} onChange={(event) => setCash(event.target.value.replace(/[^0-9.]/g, ''))}
                  aria-keyshortcuts="F4" aria-invalid={!!cash && !tender.ok} aria-describedby="pos-sale-reason" className="pos-cash-input" />
              </Field>
              {lines.length > 0 && <div className="chip-row" role="group" aria-label={tr('Quick cash amounts', 'ចំនួនសាច់ប្រាក់រហ័ស')}>
                {quickCash(total, saleCurrency).map((value, index) => <button type="button" key={value} disabled={locked} className="filter-chip" aria-pressed={cash === value} onClick={() => setCash(value)}>{index === 0 ? tr('Exact', 'ចំនួនពិត') + ' ' : ''}{amount(value, saleCurrency, lang)}</button>)}
              </div>}
            </>}
            {method !== 'CASH' && <p className="muted">{method === 'KHQR_MOCK' ? tr('Demo only: the items are held while the demo code waits. No money moves.', 'សម្រាប់សាកល្បង៖ ទំនិញត្រូវបានរក្សាទុកពេលរង់ចាំ។ គ្មានការផ្ទេរប្រាក់។')
              : tr('The items are held while the customer pays by KHQR. Hand them over once the payment is verified.', 'ទំនិញត្រូវបានរក្សាទុកពេលអតិថិជនបង់តាម KHQR។ ប្រគល់ពេលការទូទាត់បានផ្ទៀងផ្ទាត់។')}</p>}
            <div className="pos-checkout">
              <div className="pos-totals">
                <div className="summary-line"><span>{tr('Subtotal', 'សរុបរង')}</span><span>{amount(subtotal, saleCurrency, lang)}</span></div>
                {discountOk && discountMinor > 0 && <div className="summary-line"><span>{tr('Discount', 'បញ្ចុះតម្លៃ')}</span><span>−{amount(fromMinor(discountMinor, saleCurrency), saleCurrency, lang)}</span></div>}
                <div className="summary-line order-total"><strong>{tr('Total', 'សរុប')}</strong><strong className="pos-grand-total">{amount(total, saleCurrency, lang)}</strong></div>
                {method === 'CASH' && tender.ok && <div className="summary-line pos-change-line"><span>{tr('Change to give', 'ប្រាក់អាប់ត្រូវឲ្យ')}</span><strong>{amount(tender.change, saleCurrency, lang)}</strong></div>}
              </div>
              <p id="pos-sale-reason" className="pos-block-reason" role="status">{lines.length > 0 && !uncertain ? reason : ''}</p>
              <button className="button primary pos-charge" disabled={uncertain ? !browserOnline || busy : !!blocked} aria-keyshortcuts="F9">
                {busy ? tr('Checking with the server…', 'កំពុងពិនិត្យជាមួយម៉ាស៊ីនមេ…')
                  : uncertain ? <><RefreshCw size={18} aria-hidden="true" />{tr('Check again', 'ពិនិត្យម្ដងទៀត')}</>
                    : <>{method === 'CASH' ? tr('Take cash', 'ទទួលសាច់ប្រាក់') : tr('Show KHQR', 'បង្ហាញ KHQR')} · {amount(total, saleCurrency, lang)}<kbd aria-hidden="true">F9</kbd></>}
              </button>
            </div>
          </form>}
      </div>
    </div>
    {lines.length > 0 && !qr && !cartInView && <a className="pos-jump" href="#pos-cart"><ShoppingBag size={19} aria-hidden="true" /><span>{tr('Current sale', 'ការលក់បច្ចុប្បន្ន')} · {tr(`${count} ${count === 1 ? 'item' : 'items'}`, `${count} មុខ`)}</span><strong>{amount(total, saleCurrency, lang)}</strong></a>}
    {help && <ShortcutHelp close={() => { setHelp(false); searchRef.current?.focus(); }} />}
  </div>;
}

/** A finished sale: the change to give and the receipt. */
function SaleDone({ order, close }: { order: Order; close: () => void }) {
  const { lang, tr } = useStore();
  const cash = order.payments?.find((payment) => payment.status === 'PAID' && payment.change !== null && payment.change !== undefined);
  return <aside className="panel form-stack confirmation pos-done" aria-live="polite">
    <h2><CheckCircle2 size={22} aria-hidden="true" /> {tr('Sale complete', 'ការលក់បានបញ្ចប់')}</h2>
    <p>{order.number} · {amount(order.total, order.currency, lang)}{order.receipt_number ? ' · ' + order.receipt_number : ''}</p>
    {cash?.change && <p className="pos-change">{tr('Give change', 'ឲ្យប្រាក់អាប់')} <strong>{amount(cash.change, order.currency, lang)}</strong></p>}
    <div className="button-row">
      {order.receipt_number && <Link className="button primary" to={'/orders/' + order.id + '/receipt'}><Printer size={18} aria-hidden="true" />{tr('Print receipt', 'បោះពុម្ពបង្កាន់ដៃ')}</Link>}
      <button type="button" className="button secondary" onClick={close}>{tr('New sale', 'ការលក់ថ្មី')}</button>
    </div>
  </aside>;
}

type TillPaymentProps = {
  order: Order; setOrder: (order: Order) => void; online: boolean; finish: (order: Order) => void; park: () => void;
  /** Stock or drawer may have changed: refetch them. */
  changed: () => void;
};

/** A QR sale at the till: show the code, wait for the verified result, then hand over or cancel. */
function TillPayment({ order, setOrder, online, finish, park, changed }: TillPaymentProps) {
  const { lang, tr } = useStore();
  const [busy, setBusy] = useState(false);
  const [stale, setStale] = useState(false);
  const [problem, setProblem] = useState('');
  const [confirmCancel, setConfirmCancel] = useState(false);
  const retryKey = useRef<{ attempt_id: number; idempotency_key: string } | null>(null);
  const watching = watchPayment(order);
  const id = order.id;
  const provider = order.payment_method === 'KHQR';

  useEffect(() => {
    if (!watching) return;
    const request = new AbortController();
    let loading = false;
    let tick = 0;
    const poll = async () => {
      if (loading || !navigator.onLine) { if (!navigator.onLine) setStale(true); return; }
      loading = true; tick += 1;
      try {
        // Every third poll asks the provider directly, in case its callback is slow (ABA PayWay only).
        const next = provider && tick % 3 === 0
          ? await api<Order>('orders/' + id + '/payments/check/', { method: 'POST', signal: request.signal })
          : await api<Order>('orders/' + id + '/', { cache: 'no-store', signal: request.signal });
        if (!request.signal.aborted) { setOrder(next); setStale(false); }
      } catch (failure) {
        if (!request.signal.aborted && !(failure instanceof ApiError && failure.status === 429)) setStale(true);
      } finally { loading = false; }
    };
    const timer = window.setInterval(poll, 4000);
    window.addEventListener('online', poll);
    return () => { request.abort(); window.clearInterval(timer); window.removeEventListener('online', poll); };
  }, [id, watching, provider, setOrder]);

  async function run(work: () => Promise<Order>, after?: (next: Order) => void) {
    if (busy || !online) return;
    setBusy(true); setProblem('');
    try { const next = await work(); setOrder(next); setStale(false); changed(); after?.(next); }
    catch (failure) {
      setProblem((failure as Error).message);
      if (unanswered(failure)) setStale(true);
      else void api<Order>('orders/' + id + '/', { cache: 'no-store' }).then(setOrder).catch(() => setStale(true));
    } finally { setBusy(false); setConfirmCancel(false); }
  }
  function retry(attemptId: number) {
    if (retryKey.current?.attempt_id !== attemptId) retryKey.current = { attempt_id: attemptId, idempotency_key: newKey() };
    void run(() => api<Order>('orders/' + id + '/payments/retry/', { json: retryKey.current }));
  }
  const paid = order.payment_status === 'PAID' && order.status === 'CONFIRMED';
  const cancellable = order.status === 'PENDING' && order.payment_status !== 'PAID';
  return <section className="panel form-stack pos-qr" aria-labelledby="pos-qr-title">
    <div className="section-title"><h2 id="pos-qr-title"><QrCode size={21} aria-hidden="true" /> {order.number}</h2>
      <span className="muted">{amount(order.total, order.currency, lang)}</span></div>
    <PaymentStatus order={order} busy={busy} stale={stale || !online} retry={retry}
      check={provider ? () => void run(() => api<Order>('orders/' + id + '/payments/check/', { method: 'POST' })) : undefined} />
    <ErrorBox>{problem}</ErrorBox>
    {paid && <button type="button" className="button primary pos-charge" disabled={busy || !online}
      onClick={() => void run(() => orderAction(id, 'fulfill'), (next) => { if (next.status === 'COMPLETED') finish(next); })}>
      <PackageCheck size={18} aria-hidden="true" />{tr('Payment verified · hand over the items', 'បានផ្ទៀងផ្ទាត់ · ប្រគល់ទំនិញ')}</button>}
    {order.status === 'COMPLETED' && <button type="button" className="button primary" onClick={() => finish(order)}>{tr('Show receipt', 'បង្ហាញបង្កាន់ដៃ')}</button>}
    {order.status === 'CANCELLED' && <><p className="muted">{tr('This QR sale was cancelled. Its items are back on sale.', 'ការលក់ QR នេះត្រូវបានបោះបង់។ ទំនិញត្រលប់មកលក់វិញ។')}</p>
      <button type="button" className="button primary" onClick={() => finish(order)}>{tr('New sale', 'ការលក់ថ្មី')}</button></>}
    {order.payment_status === 'REVIEW' && <p className="muted">{tr('A manager must check this payment. The items stay held; do not take another payment.', 'អ្នកគ្រប់គ្រងត្រូវពិនិត្យការទូទាត់នេះ។ ទំនិញនៅតែរក្សាទុក។ កុំទទួលការទូទាត់ផ្សេងទៀត។')}</p>}
    <div className="button-row">
      {cancellable && (!confirmCancel
        ? <button type="button" className="button secondary" disabled={busy || !online} onClick={() => setConfirmCancel(true)}><X size={17} aria-hidden="true" />{tr('Customer left · cancel', 'អតិថិជនចាកចេញ · បោះបង់')}</button>
        : <><span>{tr('Cancel this QR sale? The till checks the payment first.', 'បោះបង់ការលក់ QR នេះ? តុគិតលុយពិនិត្យការទូទាត់ជាមុន។')}</span>
          <button type="button" className="button secondary" disabled={busy || !online} onClick={() => void run(() => api<Order>('orders/' + id + '/payments/cancel/', { method: 'POST' }))}>{tr('Yes, cancel', 'បាទ/ចាស បោះបង់')}</button>
          <button type="button" className="button secondary" onClick={() => setConfirmCancel(false)}>{tr('Keep waiting', 'បន្តរង់ចាំ')}</button></>)}
      {order.status !== 'CANCELLED' && order.status !== 'COMPLETED' && <button type="button" className="button secondary" onClick={park}>
        <PauseCircle size={17} aria-hidden="true" />{tr('Serve someone else', 'បម្រើអ្នកផ្សេង')}</button>}
    </div>
  </section>;
}

/** Pick a specific device by serial number, or let the till choose. Units in other lines are left out. */
function DeviceSelector({ line, taken, disabled, change }: { line: PosLine; taken: number[]; disabled: boolean; change: (unitId: string, serial: string) => void }) {
  const { tr } = useStore();
  const [units, setUnits] = useState<{ id: number; serial_number: string; status: string }[]>([]);
  const [problem, setProblem] = useState('');
  const { sku, id: variantId } = line.variant;
  useEffect(() => {
    let active = true;
    async function query() {
      try {
        const stock = (await listAll<{ id: number; variant: number }>('admin/inventory/?search=' + encodeURIComponent(sku))).find((entry) => entry.variant === variantId);
        if (!stock || !active) return;
        const entries = await listAll<{ id: number; serial_number: string; status: string }>('admin/inventory/' + stock.id + '/units/');
        if (active) setUnits(entries.filter((unit) => unit.status === 'AVAILABLE'));
      } catch (failure) { if (active) setProblem((failure as Error).message); }
    }
    void query();
    return () => { active = false; };
  }, [sku, variantId]);
  const choices = units.filter((unit) => !taken.includes(unit.id) || unit.id === line.unitId);
  return <Field label={tr('Device (serial or IMEI)', 'ឧបករណ៍ (លេខស៊េរី ឬ IMEI)')} className="pos-serial">
    <select value={line.unitId ? String(line.unitId) : ''} disabled={disabled}
      onChange={(event) => change(event.target.value, choices.find((unit) => String(unit.id) === event.target.value)?.serial_number ?? '')}>
      <option value="">{tr('Choose automatically', 'ជ្រើសដោយស្វ័យប្រវត្តិ')}</option>
      {line.unitId && !choices.some((unit) => unit.id === line.unitId) && <option value={line.unitId}>{line.serial}</option>}
      {choices.map((unit) => <option value={unit.id} key={unit.id}>{unit.serial_number}</option>)}
    </select>
    {problem && <small role="status">{problem}</small>}
  </Field>;
}

function ShortcutHelp({ close }: { close: () => void }) {
  const { tr } = useStore();
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    closeRef.current?.focus();
    const onKey = (event: globalThis.KeyboardEvent) => { if (event.key === 'Escape') { event.preventDefault(); close(); } };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [close]);
  return <div className="pos-dialog-backdrop" onClick={close}>
    <div className="panel pos-dialog" role="dialog" aria-modal="true" aria-labelledby="pos-help-title" onClick={(event) => event.stopPropagation()}>
      <div className="section-title"><h2 id="pos-help-title"><CircleHelp size={21} aria-hidden="true" /> {tr('Keyboard shortcuts', 'ផ្លូវកាត់ក្តារចុច')}</h2>
        <button ref={closeRef} type="button" className="icon-button" aria-label={tr('Close', 'បិទ')} onClick={close}><X size={18} /></button></div>
      <dl className="pos-help-list">{shortcutList(tr).map(([keys, text]) => <div key={keys}><dt>{keys.split('  ').map((entry) => <kbd key={entry}>{entry}</kbd>)}</dt><dd>{text}</dd></div>)}</dl>
      <p className="muted">{tr('A barcode scanner works anywhere on this page: scan and the item is added.', 'ម៉ាស៊ីនស្កេនបាកូដដំណើរការគ្រប់ទីកន្លែងលើទំព័រនេះ៖ ស្កេន ហើយទំនិញត្រូវបានបន្ថែម។')}</p>
    </div>
  </div>;
}
