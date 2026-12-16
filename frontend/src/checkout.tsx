import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from 'react';
import { AlertTriangle, ArrowLeft, ArrowRight, LockKeyhole, MapPin, Minus, Plus, RefreshCw, Store, Trash2, Truck } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { amount, api, ApiError, lineKey, newKey, productImage, rows, type CartLine, type DeliveryZone, type Order, type Quote } from './api';
import { attemptFor, keepMethod, lineWarning, nextStep, paymentMethods, quoteItems, readAttempt, type Fulfillment } from './checkout-logic';
import { addressText, type Address, type AddressListing } from './customer-addresses';
import { useStore } from './store';
import { Empty, ErrorBox, Field, PageTitle } from './ui';
import './checkout.css';

const ATTEMPT_KEY = 'smcs.checkout-attempt';

/** The server's price for the bag (BR-13). Asking never reserves stock; checkout asks again and must match. */
function useQuote(cart: CartLine[], fulfillment: Fulfillment, zone?: number, method?: string) {
  const [quote, setQuote] = useState<Quote>();
  const [problem, setProblem] = useState('');
  const [loading, setLoading] = useState(false);
  const [version, setVersion] = useState(0);
  const needsZone = fulfillment === 'DELIVERY' && !zone;
  const body = JSON.stringify({ items: quoteItems(cart), fulfillment, zone: fulfillment === 'DELIVERY' ? zone ?? null : null, payment_method: method || undefined });
  useEffect(() => {
    if (!cart.length || needsZone) { setQuote(undefined); setProblem(''); return; }
    const controller = new AbortController();
    setLoading(true);
    const timer = window.setTimeout(() => {
      api<Quote>('checkout/quote/', { json: JSON.parse(body), signal: controller.signal })
        .then((data) => { if (!controller.signal.aborted) { setQuote(data); setProblem(''); } })
        .catch((error: Error) => { if (!controller.signal.aborted) setProblem(error.message); })
        .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    }, 200);
    return () => { window.clearTimeout(timer); controller.abort(); };
    // The body string holds everything the quote depends on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [body, version, needsZone]);
  return { quote, problem, loading, recheck: useCallback(() => setVersion((value) => value + 1), []) };
}

function Warning({ children }: { children: ReactNode }) {
  return <p className="line-warning"><AlertTriangle size={15} aria-hidden="true" /> {children}</p>;
}

function BagLines({ cart, quote }: { cart: CartLine[]; quote?: Quote }) {
  const { changeQty, tr, lang } = useStore();
  return <div className="bag-lines">{cart.map((line, index) => {
    const { product, variant, quantity, unitId } = line;
    const priced = quote?.lines[index];
    const price = priced?.unit_price ?? variant.price;
    const warnings = (priced?.warnings ?? line.warnings ?? []).map((code) => lineWarning(code, priced?.available ?? line.available ?? 0)).filter(Boolean) as [string, string][];
    const changed = line.priceChanged || (!line.id && priced?.unit_price != null && Number(priced.unit_price) !== Number(variant.price));
    const limit = priced?.available ?? line.available ?? variant.available;
    return <article className="bag-line" key={lineKey(line)} data-warning={warnings.length > 0 || undefined}>
      <img src={productImage(product)} width="92" height="92" alt="" />
      <div>
        <Link to={'/products/' + product.slug}><strong>{lang === 'km' && product.title_km || product.name}</strong></Link>
        <p>{[variant.color, variant.storage, variant.sku].filter(Boolean).join(' · ')}</p>
        <strong>{amount(Number(price) * quantity, variant.currency, lang)}</strong>
        {quantity > 1 && <small className="muted"> · {amount(price, variant.currency, lang)} {tr('each', 'ក្នុងមួយ')}</small>}
        {changed && <p className="price-changed">{tr('The price changed since you added this item. The new price is shown.', 'តម្លៃបានផ្លាស់ប្តូរ ចាប់តាំងពីអ្នកបន្ថែមទំនិញនេះ។ តម្លៃថ្មីត្រូវបានបង្ហាញ។')}</p>}
        {warnings.map((words) => <Warning key={words[0]}>{tr(...words)}</Warning>)}
      </div>
      {unitId ? <span className="muted">{tr('Selected device', 'ឧបករណ៍ដែលបានជ្រើសរើស')}</span> : <div className="quantity">
        <button type="button" className="icon-button" aria-label={tr('Decrease quantity', 'បន្ថយចំនួន')} onClick={() => changeQty(variant.id, quantity - 1)} disabled={quantity <= 1}><Minus size={17} /></button>
        <output aria-label={tr('Quantity', 'ចំនួន')}>{quantity}</output>
        <button type="button" className="icon-button" aria-label={tr('Increase quantity', 'បង្កើនចំនួន')} onClick={() => changeQty(variant.id, quantity + 1)} disabled={quantity >= Math.min(limit, 500)}><Plus size={17} /></button>
      </div>}
      <button type="button" className="icon-button" aria-label={tr('Remove ', 'លុប ') + product.name} onClick={() => changeQty(variant.id, 0, unitId)}><Trash2 size={18} /></button>
    </article>;
  })}</div>;
}

export function Cart() {
  const { cart, cartReady, user, lang, tr, acceptPrices } = useStore();
  const { quote, problem, loading } = useQuote(cart, 'PICKUP');
  const changed = cart.some((line) => line.priceChanged);
  const blocked = quote ? !quote.can_checkout : false;
  return <section className="wrap page">
    <PageTitle>{tr('Shopping bag', 'កន្ត្រកទំនិញ')}</PageTitle>
    {!cartReady ? <p role="status">{tr('Loading your bag…', 'កំពុងផ្ទុកកន្ត្រក…')}</p> : !cart.length ? <Empty to="/shop" action={tr('Browse products', 'មើលផលិតផល')}>{tr('Your bag is empty.', 'កន្ត្រករបស់អ្នកទទេ។')}</Empty> : <div className="two-column">
      <div className="stack">
        {changed && user && <div className="panel notice-panel" role="status">
          <p>{tr('Some prices changed since you added the items. Totals below use today’s prices.', 'តម្លៃខ្លះបានផ្លាស់ប្តូរ ចាប់តាំងពីអ្នកបន្ថែមទំនិញ។ តម្លៃសរុបខាងក្រោមប្រើតម្លៃថ្ងៃនេះ។')}</p>
          <button type="button" className="button secondary" onClick={() => void acceptPrices()}>{tr('OK, got it', 'យល់ព្រម')}</button>
        </div>}
        <BagLines cart={cart} quote={quote} />
      </div>
      <aside className="panel summary" aria-busy={loading}>
        <h2>{tr('Order summary', 'សង្ខេបការបញ្ជាទិញ')}</h2>
        <div className="summary-line"><span>{tr('Subtotal', 'តម្លៃសរុបរង')}</span><strong>{quote ? amount(quote.subtotal, quote.currency, lang) : '…'}</strong></div>
        <p className="muted">{tr('Delivery fees depend on your area and are added at checkout. Stock is held only once you place the order.', 'ថ្លៃដឹកជញ្ជូនអាស្រ័យលើតំបន់ ហើយបន្ថែមនៅពេលបញ្ជាទិញ។ ស្តុកត្រូវបានរក្សាទុក តែនៅពេលអ្នកបញ្ជាទិញប៉ុណ្ណោះ។')}</p>
        <ErrorBox>{problem}</ErrorBox>
        {blocked && <Warning>{tr('Fix the items marked above before checking out.', 'សូមកែទំនិញដែលបានសម្គាល់ខាងលើ មុនពេលបញ្ជាទិញ។')}</Warning>}
        {blocked ? <button type="button" className="button primary" disabled>{tr('Continue to checkout', 'បន្តការបញ្ជាទិញ')}<ArrowRight size={18} /></button>
          : <Link className="button primary" to="/checkout">{tr('Continue to checkout', 'បន្តការបញ្ជាទិញ')}<ArrowRight size={18} /></Link>}
      </aside>
    </div>}
  </section>;
}

type Placement = { state: 'idle' } | { state: 'sending' } | { state: 'total-changed'; was: string } | { state: 'unsure' };

export function Checkout() {
  const { cart, cartReady, reloadCart, user, session, lang, tr, refresh, khqr, holds } = useStore();
  const [zones, setZones] = useState<DeliveryZone[]>();
  const [zonesProblem, setZonesProblem] = useState('');
  const [fulfillment, setFulfillment] = useState<Fulfillment>('PICKUP');
  const [zoneId, setZoneId] = useState<number>();
  const [method, setMethod] = useState('PICKUP');
  const [addresses, setAddresses] = useState<Address[]>([]);
  const [savedAddress, setSavedAddress] = useState<Address>();
  const [placement, setPlacement] = useState<Placement>({ state: 'idle' });
  const [problem, setProblem] = useState('');
  const navigate = useNavigate();
  const zone = zones?.find((entry) => entry.id === zoneId);
  const offered = useMemo(() => paymentMethods(fulfillment, zone, khqr.method), [fulfillment, zone, khqr.method]);
  const chosen = keepMethod(method, offered);
  const { quote, problem: quoteProblem, loading, recheck } = useQuote(cart, fulfillment, zoneId, chosen || undefined);
  const priorAttempt = useMemo(() => readAttempt(sessionStorage.getItem(ATTEMPT_KEY)), []);

  useEffect(() => {
    const controller = new AbortController();
    api<DeliveryZone[]>('delivery-zones/', { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) { setZones(data); setZoneId((current) => current ?? data[0]?.id); } })
      .catch((error: Error) => { if (!controller.signal.aborted) { setZones([]); setZonesProblem(error.message); } });
    return () => controller.abort();
  }, []);
  useEffect(() => {
    if (!user) return;
    const controller = new AbortController();
    api<AddressListing>('account/addresses/', { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setAddresses(rows(data)); })
      .catch(() => { if (!controller.signal.aborted) setAddresses([]); });
    return () => controller.abort();
  }, [user?.id]);

  const heading = <PageTitle actions={<Link className="subtle-link" to="/cart"><ArrowLeft size={17} />{tr('Back to bag', 'ត្រឡប់ទៅកន្ត្រក')}</Link>}>{tr('Checkout', 'ការបញ្ជាទិញ')}</PageTitle>;
  if (session || (user && !cartReady)) return <section className="wrap page">{heading}<p role="status">{tr('Loading your bag…', 'កំពុងផ្ទុកកន្ត្រក…')}</p></section>;
  // D-20: orders need an account; the bag waits in this browser and joins the account at sign-in.
  if (!user) return <section className="wrap page">{heading}<Empty to="/account?next=/checkout" action={tr('Sign in or create an account', 'ចូល ឬបង្កើតគណនី')}>{tr('Sign in to place your order and follow it. Your bag is kept and moves into your account.', 'ចូលគណនីដើម្បីបញ្ជាទិញ និងតាមដាន។ កន្ត្រករបស់អ្នកត្រូវបានរក្សាទុក ហើយផ្ទេរចូលគណនី។')}</Empty></section>;
  if (!cart.length) return <section className="wrap page">{heading}
    {priorAttempt ? <Empty to="/account" action={tr('See my orders', 'មើលការបញ្ជាទិញរបស់ខ្ញុំ')}>{tr('Your bag is empty. If you just placed an order, it is in your account.', 'កន្ត្រករបស់អ្នកទទេ។ ប្រសិនបើអ្នកទើបតែបញ្ជាទិញ វានៅក្នុងគណនីរបស់អ្នក។')}</Empty>
      : <Empty to="/shop" action={tr('Browse products', 'មើលផលិតផល')}>{tr('Your bag is empty.', 'កន្ត្រករបស់អ្នកទទេ។')}</Empty>}
  </section>;

  const currency = quote?.currency || cart[0].variant.currency || 'USD';
  const ready = !!quote && quote.can_checkout && !!chosen && !loading && placement.state !== 'sending';

  async function placeOrder(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!quote || !chosen) return;
    setProblem('');
    const form = new FormData(event.currentTarget);
    const payload = {
      items: quoteItems(cart), payment_method: chosen, fulfillment,
      zone: fulfillment === 'DELIVERY' ? zoneId : undefined,
      name: String(form.get('name') || '').trim(), phone: String(form.get('phone') || '').trim(),
      address: fulfillment === 'DELIVERY' ? String(form.get('address') || '').trim() : '',
      expected_total: quote.total,
    };
    // The same request keeps its key across clicks and refreshes, so it can only ever make one order.
    const attempt = attemptFor(readAttempt(sessionStorage.getItem(ATTEMPT_KEY)), JSON.stringify(payload), Date.now(), newKey);
    sessionStorage.setItem(ATTEMPT_KEY, JSON.stringify(attempt));
    setPlacement({ state: 'sending' });
    try {
      const order = await api<Order>('orders/', { json: { ...payload, idempotency_key: attempt.key } });
      sessionStorage.removeItem(ATTEMPT_KEY);
      // The server removed the ordered lines from the bag when it accepted the order.
      await reloadCart().catch(() => undefined);
      void refresh();
      navigate('/orders/' + order.id + '?placed=1');
    } catch (error) {
      if (error instanceof ApiError && error.status === 409 && error.data && typeof error.data === 'object' && 'total' in error.data) {
        setPlacement({ state: 'total-changed', was: quote.total });
        recheck();
        return;
      }
      if (error instanceof ApiError && error.status) {
        setPlacement({ state: 'idle' });
        setProblem(error.message);
        if (error.status === 409) recheck();
        return;
      }
      // No answer: the order may or may not exist. Trying again with the same details is safe.
      setPlacement({ state: 'unsure' });
    }
  }

  const zoneName = (entry: DeliveryZone) => lang === 'km' && entry.name_km || entry.name;
  const fee = (entry: DeliveryZone) => currency === 'KHR' ? entry.fee_khr : entry.fee_usd;
  const methodLabel: Record<string, [string, string]> = {
    PICKUP: ['Pay at store pickup', 'បង់ប្រាក់នៅហាងពេលមកយក'],
    COD: ['Cash on delivery', 'បង់ប្រាក់ពេលដឹកដល់'],
    KHQR_MOCK: ['KHQR (test payment)', 'KHQR (ការទូទាត់សាកល្បង)'],
    KHQR: khqr.sandbox ? ['KHQR · ABA PayWay sandbox (no real money)', 'KHQR · ABA PayWay សាកល្បង (គ្មានប្រាក់ពិត)']
      : ['KHQR · ABA PayWay', 'KHQR · ABA PayWay'],
  };
  const codZones = (zones ?? []).filter((entry) => entry.cod_allowed).map(zoneName).join(', ');

  return <section className="wrap page checkout-page">
    {heading}
    <form className="two-column" onSubmit={placeOrder} aria-busy={placement.state === 'sending'}>
      <div className="stack">
        <section className="panel form-stack">
          <h2>{tr('Contact information', 'ព័ត៌មានទំនាក់ទំនង')}</h2>
          <Field label={tr('Full name', 'ឈ្មោះពេញ')}><input key={savedAddress?.id ?? 'profile-name'} name="name" required maxLength={120} defaultValue={savedAddress?.name || [user.first_name, user.last_name].filter(Boolean).join(' ')} autoComplete="name" /></Field>
          <Field label={tr('Phone number', 'លេខទូរសព្ទ')}><input key={savedAddress?.id ?? 'profile-phone'} name="phone" type="tel" required defaultValue={savedAddress?.phone || user.phone} maxLength={30} autoComplete="tel" inputMode="tel" /></Field>
        </section>
        <fieldset className="panel form-stack choice-group">
          <legend><h2>{tr('Delivery or pickup', 'ដឹកជញ្ជូន ឬមកយក')}</h2></legend>
          <div className="choice-list">
            <label className={'choice' + (fulfillment === 'PICKUP' ? ' is-selected' : '')}><input type="radio" name="fulfillment" value="PICKUP" checked={fulfillment === 'PICKUP'} onChange={() => setFulfillment('PICKUP')} /><Store size={20} aria-hidden="true" /><span><strong>{tr('Store pickup', 'មកយកនៅហាង')}</strong><small>{tr('Free · we tell you when it is ready', 'ឥតគិតថ្លៃ · យើងនឹងជូនដំណឹងពេលរួចរាល់')}</small></span></label>
            <label className={'choice' + (fulfillment === 'DELIVERY' ? ' is-selected' : '')}><input type="radio" name="fulfillment" value="DELIVERY" checked={fulfillment === 'DELIVERY'} onChange={() => setFulfillment('DELIVERY')} disabled={!zones?.length} /><Truck size={20} aria-hidden="true" /><span><strong>{tr('Delivery', 'ដឹកជញ្ជូន')}</strong><small>{zones?.length ? tr('Fee depends on your area', 'ថ្លៃអាស្រ័យលើតំបន់') : tr('Not available right now', 'មិនមាននៅពេលនេះ')}</small></span></label>
          </div>
          <ErrorBox>{zonesProblem}</ErrorBox>
          {fulfillment === 'DELIVERY' && <>
            <Field label={tr('Delivery area', 'តំបន់ដឹកជញ្ជូន')}><select value={zoneId ?? ''} onChange={(event) => setZoneId(Number(event.target.value) || undefined)} required>
              {(zones ?? []).map((entry) => <option key={entry.id} value={entry.id}>{zoneName(entry)} · {amount(fee(entry), currency, lang)}{entry.demo_fee ? ' · ' + tr('demo fee', 'ថ្លៃសាកល្បង') : ''}</option>)}
            </select></Field>
            {addresses.length > 0 && <Field label={tr('Saved address', 'អាសយដ្ឋានដែលបានរក្សាទុក')}><select value={savedAddress?.id || ''} onChange={(event) => setSavedAddress(addresses.find((address) => address.id === Number(event.target.value)))}><option value="">{tr('Enter a new address', 'បញ្ចូលអាសយដ្ឋានថ្មី')}</option>{addresses.map((address) => <option key={address.id} value={address.id}>{address.label || addressText(address)}</option>)}</select></Field>}
            <Field label={tr('Delivery address', 'អាសយដ្ឋានដឹកជញ្ជូន')}><textarea key={savedAddress?.id || 'new'} name="address" defaultValue={savedAddress && addressText(savedAddress)} required autoComplete="street-address" maxLength={500} rows={3} placeholder={tr('House, street, sangkat or commune, khan or district', 'ផ្ទះ ផ្លូវ សង្កាត់ ឬឃុំ ខណ្ឌ ឬស្រុក')} /></Field>
          </>}
          {fulfillment === 'PICKUP' && <p className="muted"><MapPin size={15} aria-hidden="true" /> {tr('Collect at Smart Mobile, main store. Bring your pickup code.', 'មកយកនៅ Smart Mobile ហាងធំ។ សូមយកលេខកូដទទួលមកជាមួយ។')}</p>}
        </fieldset>
        <fieldset className="panel form-stack choice-group">
          <legend><h2>{tr('Payment', 'ការទូទាត់')}</h2></legend>
          {offered.length ? <div className="choice-list">{offered.map((value) => <label key={value} className={'choice' + (chosen === value ? ' is-selected' : '')}>
            <input type="radio" name="payment_method" value={value} checked={chosen === value} onChange={() => setMethod(value)} />
            <span><strong>{tr(...methodLabel[value])}</strong><small>{tr(...nextStep(value, holds))}</small></span>
          </label>)}</div> : <Warning>{tr(`Cash on delivery is offered in ${codZones || 'some areas'} only. Choose store pickup or another area.`, `ការបង់ប្រាក់ពេលដឹកដល់ មានតែនៅ ${codZones || 'តំបន់មួយចំនួន'} ប៉ុណ្ណោះ។ សូមជ្រើសរើសការមកយកនៅហាង ឬតំបន់ផ្សេង។`)}</Warning>}
          {fulfillment === 'DELIVERY' && zone && !zone.cod_allowed && offered.length > 0 && <p className="muted">{tr(`Cash on delivery is offered in ${codZones} only.`, `ការបង់ប្រាក់ពេលដឹកដល់ មានតែនៅ ${codZones} ប៉ុណ្ណោះ។`)}</p>}
        </fieldset>
      </div>
      <aside className="panel summary checkout-summary" aria-busy={loading}>
        <h2>{tr('Review your order', 'ពិនិត្យការបញ្ជាទិញ')}</h2>
        {cart.map((line, index) => {
          const priced = quote?.lines[index];
          const warnings = (priced?.warnings ?? []).map((code) => lineWarning(code, priced?.available ?? 0)).filter(Boolean) as [string, string][];
          return <div className="summary-line" key={lineKey(line)}>
            <span>{line.quantity} × {lang === 'km' && line.product.title_km || line.product.name}<small>{line.variant.sku}</small>{warnings.map((words) => <Warning key={words[0]}>{tr(...words)}</Warning>)}</span>
            <strong>{priced?.line_total != null ? amount(priced.line_total, currency, lang) : '—'}</strong>
          </div>;
        })}
        <div className="summary-line"><span>{tr('Subtotal', 'តម្លៃសរុបរង')}</span><strong>{quote ? amount(quote.subtotal, currency, lang) : '…'}</strong></div>
        <div className="summary-line"><span>{fulfillment === 'DELIVERY' ? <>{tr('Delivery', 'ការដឹកជញ្ជូន')}{zone && ' · ' + zoneName(zone)}{zone?.demo_fee && <small>{tr('Demo fee until the shop sets its rates', 'ថ្លៃសាកល្បង រហូតដល់ហាងកំណត់តម្លៃ')}</small>}</> : tr('Store pickup', 'មកយកនៅហាង')}</span><strong>{quote ? Number(quote.shipping) ? amount(quote.shipping, currency, lang) : tr('Free', 'ឥតគិតថ្លៃ') : '…'}</strong></div>
        <div className="summary-line"><span>{tr('Tax', 'ពន្ធ')}<small>{tr('Not charged', 'មិនគិត')}</small></span><strong>{amount(quote?.tax ?? 0, currency, lang)}</strong></div>
        <div className="summary-line order-total" aria-live="polite" aria-atomic="true"><strong>{tr('Total', 'តម្លៃសរុប')}</strong><strong>{quote ? amount(quote.total, currency, lang) : '…'}</strong></div>
        {placement.state === 'total-changed' && quote && <div className="notice-panel" role="alert">
          <p>{tr(`The total changed from ${amount(placement.was, currency, lang)} to ${amount(quote.total, currency, lang)}. Check it, then place the order again.`, `តម្លៃសរុបបានប្តូរពី ${amount(placement.was, currency, lang)} ទៅ ${amount(quote.total, currency, lang)}។ សូមពិនិត្យ រួចបញ្ជាទិញម្តងទៀត។`)}</p>
        </div>}
        {placement.state === 'unsure' && <div className="notice-panel" role="alert">
          <p>{tr('We could not confirm your order. Check your connection and press Place order again. You will not be charged or ordered twice.', 'យើងមិនអាចបញ្ជាក់ការបញ្ជាទិញបានទេ។ សូមពិនិត្យការតភ្ជាប់ ហើយចុចបញ្ជាទិញម្តងទៀត។ អ្នកនឹងមិនត្រូវបញ្ជាទិញ ឬបង់ប្រាក់ពីរដងទេ។')}</p>
        </div>}
        {quote && !quote.can_checkout && <Warning>{tr('Some items need your attention.', 'ទំនិញខ្លះត្រូវការការពិនិត្យ។')} <Link to="/cart">{tr('Update your bag', 'កែកន្ត្រក')}</Link></Warning>}
        <ErrorBox>{problem || quoteProblem}</ErrorBox>
        {quoteProblem && <button type="button" className="button secondary" onClick={recheck}><RefreshCw size={16} />{tr('Check prices again', 'ពិនិត្យតម្លៃម្តងទៀត')}</button>}
        <button className="button primary" disabled={!ready}>{placement.state === 'sending' ? tr('Placing order…', 'កំពុងបញ្ជាទិញ…') : tr('Place order', 'បញ្ជាទិញ')}<LockKeyhole size={17} /></button>
        <p className="muted fine-print">{tr('Your items are reserved when you place the order. Prices are checked again by the shop.', 'ទំនិញត្រូវបានរក្សាទុកនៅពេលអ្នកបញ្ជាទិញ។ ហាងពិនិត្យតម្លៃម្តងទៀត។')}</p>
      </aside>
    </form>
  </section>;
}
