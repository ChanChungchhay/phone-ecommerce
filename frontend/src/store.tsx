import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { amount, api, ApiError, fromServerCart, listAll, rows, SIGNED_OUT, type CartLine, type Product, type ServerCart, type User, type Variant } from './api';
import { estimate, forgetCatalog, type ExchangeRate } from './catalog-data';

export type DisplayCurrency = 'actual' | 'USD' | 'KHR';
export type WishlistItem = { id: number; product: Product; added_at: string };
const WISHLIST_LIMIT = 100;

function useSaved<T>(key: string, initial: T) {
  const [value, setValue] = useState<T>(() => {
    try { return JSON.parse(localStorage.getItem('smcs.' + key) || 'null') ?? initial; }
    catch { return initial; }
  });
  useEffect(() => { localStorage.setItem('smcs.' + key, JSON.stringify(value)); }, [key, value]);
  return [value, setValue] as const;
}

function useStoreValue() {
  const [lang, setLang] = useSaved<'en' | 'km'>('language', 'en');
  const [theme, setTheme] = useSaved<'dark' | 'light'>('theme', 'dark');
  const [currency, setCurrency] = useSaved<DisplayCurrency>('display-currency', 'actual');
  // A visitor's bag stays in this browser; at sign-in it moves into the account (D-20).
  const [localCart, setLocalCart] = useSaved<CartLine[]>('cart', []);
  const [accountCart, setAccountCart] = useState<CartLine[] | null>(null);
  const [wishlist, setWishlist] = useSaved<number[]>('wishlist', []);
  const [compare, setCompare] = useSaved<number[]>('compare', []);
  const [user, setUser] = useState<User | null>(null);
  const [session, setSession] = useState(true);
  const [products, setProducts] = useState<Product[]>([]);
  const [loading, setLoading] = useState(true);
  const [catalogError, setCatalogError] = useState('');
  const [notice, setNotice] = useState('');
  const [mockKhqrEnabled, setMockKhqrEnabled] = useState(false);
  // The KHQR choice the server offers online (Phase 10): KHQR (ABA PayWay), KHQR_MOCK (simulator) or none.
  const [khqr, setKhqr] = useState<{ method: 'KHQR' | 'KHQR_MOCK' | null; sandbox: boolean }>({ method: null, sandbox: false });
  // How long unpaid orders keep their stock (D-21, D-22); the server's settings, shown to shoppers.
  const [holds, setHolds] = useState({ khqrMinutes: 15, pickupHours: 48 });
  // The owner's USD→KHR rate (D-12); null when none is set, and then no estimate is shown.
  const [rate, setRate] = useState<ExchangeRate | null>(null);
  // A signed-in person's wishlist lives in their account; null until it has loaded.
  const [accountWishlist, setAccountWishlist] = useState<WishlistItem[] | null>(null);
  const productsWanted = useRef(false);
  const tr = (en: string, km: string) => lang === 'km' ? km : en;

  const loadProducts = useCallback(async () => {
    productsWanted.current = true;
    setLoading(true);
    setCatalogError('');
    try {
      setProducts(await listAll<Product>('catalog/products/?page_size=48'));
    } catch (error) { setCatalogError((error as Error).message); }
    finally { setLoading(false); }
  }, []);
  /** The full product list is only for staff screens (POS); storefront pages ask the server per page. */
  const ensureProducts = useCallback(() => { if (!productsWanted.current) void loadProducts(); }, [loadProducts]);
  /** After a sale or order: forget cached catalog pages and reload the full list if a screen uses it. */
  const refresh = useCallback(async () => {
    forgetCatalog();
    if (productsWanted.current) await loadProducts();
  }, [loadProducts]);
  const getSession = useCallback(async () => {
    // Sign-in tokens from versions before Phase 04 are no longer used; remove any left in this tab.
    sessionStorage.removeItem('smcs.token');
    // One request tells the app who is signed in on this device and sets the CSRF cookie.
    try { setUser((await api<{ user: User | null }>('auth/session/')).user); }
    catch { setUser(null); }
    finally { setSession(false); }
  }, []);
  useEffect(() => { void getSession(); }, [getSession]);
  const reloadRate = useCallback(() => api<ExchangeRate>('catalog/exchange-rate/').then(setRate).catch((error) => {
    if (error instanceof ApiError && error.status === 404) setRate(null);
  }), []);
  useEffect(() => {
    let checked = 0;
    // The rate rarely changes: ask at start and again when the tab comes back after 15 minutes.
    const load = () => {
      if (document.visibilityState !== 'visible' || Date.now() - checked < 15 * 60_000) return;
      checked = Date.now();
      void reloadRate();
    };
    load();
    document.addEventListener('visibilitychange', load);
    return () => document.removeEventListener('visibilitychange', load);
  }, [reloadRate]);
  // At sign-in, items saved on this device move into the account, then the device list is cleared.
  const userId = user?.id;
  useEffect(() => {
    if (!userId) { setAccountWishlist(null); return; }
    let live = true;
    (async () => {
      const local = JSON.parse(localStorage.getItem('smcs.wishlist') || '[]') as number[];
      if (Array.isArray(local) && local.length) {
        const ids = local.filter((id) => Number.isInteger(id)).slice(0, 48);
        const found = ids.length ? rows(await api<{ results: Product[] }>('catalog/products/?page_size=48&ids=' + ids.join(','))) : [];
        for (const product of found) await api('wishlist/', { json: { product_slug: product.slug } }).catch(() => undefined);
        if (live) setWishlist([]);
      }
      const items = await api<WishlistItem[]>('wishlist/');
      if (live) setAccountWishlist(items);
    })().catch(() => { if (live) setAccountWishlist([]); });
    return () => { live = false; };
  }, [userId, setWishlist]);
  // The signed-in bag lives on the server so it follows the shopper to other devices (AT-BR13-1).
  useEffect(() => {
    if (!userId) { setAccountCart(null); return; }
    let live = true;
    (async () => {
      const local = (JSON.parse(localStorage.getItem('smcs.cart') || '[]') as CartLine[]).filter((line) => line?.variant?.id);
      if (local.length) {
        const merged = await api<ServerCart>('cart/merge/', { json: { items: local.slice(0, 100).map((line) => ({ variant_id: line.variant.id, quantity: line.quantity, unit_id: line.unitId })) } });
        if (!live) return;
        setLocalCart([]);
        setAccountCart(fromServerCart(merged));
        if (merged.skipped) setNotice(lang === 'km' ? `ទំនិញ ${merged.skipped} មិនអាចផ្ទេរទៅកន្ត្រករបស់អ្នកបានទេ។` : `${merged.skipped} item(s) from this device could not move to your bag.`);
        return;
      }
      const data = await api<ServerCart>('cart/');
      if (live) setAccountCart(fromServerCart(data));
    })().catch(() => { if (live) setAccountCart([]); });
    return () => { live = false; };
    // The language only words the notice; it must not reload the bag.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [userId, setLocalCart]);
  const cart = user ? accountCart ?? [] : localCart;
  const cartReady = !user || accountCart !== null;
  const reloadCart = useCallback(async () => {
    if (!userId) return;
    setAccountCart(fromServerCart(await api<ServerCart>('cart/')));
  }, [userId]);
  /** Send a bag change to the server and show the bag it returns; on failure, reload the true bag. */
  async function sendCart(path: string, init: Parameters<typeof api>[1]) {
    try { setAccountCart(fromServerCart(await api<ServerCart>(path, init))); return true; }
    catch (error) {
      setNotice((error as Error).message);
      await reloadCart().catch(() => undefined);
      return false;
    }
  }
  useEffect(() => {
    if (!user) return;
    const ended = () => {
      setUser(null);
      setNotice(lang === 'km' ? 'វគ្គរបស់អ្នកបានបញ្ចប់។ សូមចូលម្តងទៀត។' : 'Your session has ended. Please sign in again.');
    };
    window.addEventListener(SIGNED_OUT, ended);
    return () => window.removeEventListener(SIGNED_OUT, ended);
  }, [user, lang]);
  useEffect(() => {
    const request = new AbortController();
    api<{ mock_khqr_enabled: boolean; khqr_method?: 'KHQR' | 'KHQR_MOCK' | null; khqr_sandbox?: boolean; khqr_hold_minutes?: number; pickup_hold_hours?: number }>('capabilities/', { signal: request.signal })
      .then((data) => {
        if (request.signal.aborted) return;
        setMockKhqrEnabled(data.mock_khqr_enabled === true);
        const method = data.khqr_method === 'KHQR' || data.khqr_method === 'KHQR_MOCK' ? data.khqr_method
          : data.khqr_method === undefined && data.mock_khqr_enabled === true ? 'KHQR_MOCK' : null;
        setKhqr({ method, sandbox: method === 'KHQR' && data.khqr_sandbox === true });
        setHolds({ khqrMinutes: data.khqr_hold_minutes || 15, pickupHours: data.pickup_hold_hours || 48 });
      })
      .catch(() => {});
    return () => request.abort();
  }, []);
  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dataset.theme = theme;
  }, [lang, theme]);
  useEffect(() => {
    if (!notice) return;
    const timeout = window.setTimeout(() => setNotice(''), 3200);
    return () => window.clearTimeout(timeout);
  }, [notice]);

  async function add(product: Product, variant: Variant, unitId?: number) {
    const matching = cart.filter((line) => line.variant.id === variant.id);
    const existing = matching.find((line) => line.unitId === unitId);
    if (unitId && existing) { setNotice(tr('This device is already in your bag.', 'ឧបករណ៍នេះនៅក្នុងកន្ត្រករបស់អ្នករួចហើយ។')); return; }
    // D-10: each item is priced in USD or KHR, and one order uses one currency.
    const bagCurrency = cart[0]?.variant.currency || 'USD';
    if (cart.length && (variant.currency || 'USD') !== bagCurrency) {
      setNotice(tr(`Your bag has items priced in ${bagCurrency}. Check out or remove them before adding items priced in ${variant.currency}.`,
        `កន្ត្រករបស់អ្នកមានទំនិញតម្លៃជា ${bagCurrency}។ សូមទូទាត់ ឬដកវាចេញ មុនបន្ថែមទំនិញតម្លៃជា ${variant.currency}។`));
      return;
    }
    if (matching.reduce((sum, line) => sum + line.quantity, 0) >= variant.available) { setNotice(tr('You’ve reached the available quantity.', 'អ្នកបានដល់ចំនួនស្តុកដែលមាន។')); return; }
    if (user) {
      if (await sendCart('cart/items/', { json: { variant_id: variant.id, quantity: 1, unit_id: unitId } })) setNotice(tr('Added to your bag.', 'បានបន្ថែមទៅក្នុងកន្ត្រក។'));
      return;
    }
    setLocalCart((current) => existing
      ? current.map((line) => line.variant.id === variant.id && line.unitId === unitId ? { ...line, quantity: line.quantity + 1 } : line)
      : [...current, { product, variant, unitId, quantity: 1 }]);
    setNotice(tr('Added to your bag.', 'បានបន្ថែមទៅក្នុងកន្ត្រក។'));
  }

  function changeQty(id: number, quantity: number, unitId?: number) {
    if (user) {
      const line = cart.find((item) => item.variant.id === id && item.unitId === unitId);
      if (!line?.id) return;
      // Show the change at once; the server's bag replaces it when it answers.
      setAccountCart((current) => (current ?? []).flatMap((item) => item.id !== line.id ? [item] : quantity > 0 ? [{ ...item, quantity }] : []));
      void sendCart('cart/items/' + line.id + '/', quantity > 0 ? { method: 'PATCH', json: { quantity } } : { method: 'DELETE' });
      return;
    }
    setLocalCart((current) => current.flatMap((line) => {
      if (line.variant.id !== id || line.unitId !== unitId) return [line];
      if (quantity <= 0) return [];
      const latest = products.flatMap((product) => product.variants).find((variant) => variant.id === id);
      // Without the full list (storefront), the line keeps the availability it was added with; checkout checks again.
      const others = current.filter((item) => item.variant.id === id && item.unitId !== unitId).reduce((sum, item) => sum + item.quantity, 0);
      const available = Math.max(line.quantity, (latest?.available ?? line.variant.available) - others);
      return [{ ...line, quantity: unitId ? 1 : Math.min(quantity, available) }];
    }));
  }

  /** A price in the reader's display currency. Converted prices are estimates, marked with ≈; checkout uses the product's own currency. */
  function catalogAmount(value: string | number, actual = 'USD') {
    if (currency === 'actual' || currency === actual) return amount(value, actual, lang);
    const converted = estimate(value, actual, currency, rate?.rate);
    return converted === null ? amount(value, actual, lang) : '≈ ' + amount(converted, currency, lang);
  }

  const savedIds = user ? (accountWishlist ?? []).map((item) => item.product.id) : wishlist;
  async function toggleWishlist(product: Product) {
    const name = lang === 'km' && product.title_km || product.name;
    if (!user) {
      if (!wishlist.includes(product.id) && wishlist.length >= WISHLIST_LIMIT) { setNotice(tr('Your wishlist is full. Remove an item first.', 'បញ្ជីចំណូលចិត្តពេញហើយ។ សូមដកចេញមួយសិន។')); return; }
      setWishlist((current) => current.includes(product.id) ? current.filter((value) => value !== product.id) : [...current, product.id]);
      setNotice(wishlist.includes(product.id) ? tr(`Removed ${name} from your wishlist.`, `បានដក ${name} ពីបញ្ជីចំណូលចិត្ត។`) : tr(`Saved ${name} to your wishlist.`, `បានរក្សាទុក ${name} ក្នុងបញ្ជីចំណូលចិត្ត។`));
      return;
    }
    const existing = accountWishlist?.find((item) => item.product.id === product.id);
    try {
      if (existing) {
        setAccountWishlist((current) => (current ?? []).filter((item) => item.id !== existing.id));
        await api('wishlist/' + existing.id + '/', { method: 'DELETE' }).catch((error) => { if (!(error instanceof ApiError && error.status === 404)) throw error; });
        setNotice(tr(`Removed ${name} from your wishlist.`, `បានដក ${name} ពីបញ្ជីចំណូលចិត្ត។`));
      } else {
        const item = await api<WishlistItem>('wishlist/', { json: { product_slug: product.slug } });
        setAccountWishlist((current) => [item, ...(current ?? []).filter((entry) => entry.id !== item.id)]);
        setNotice(tr(`Saved ${name} to your wishlist.`, `បានរក្សាទុក ${name} ក្នុងបញ្ជីចំណូលចិត្ត។`));
      }
    } catch (error) {
      setNotice((error as Error).message);
      setAccountWishlist(await api<WishlistItem[]>('wishlist/').catch(() => accountWishlist));
    }
  }
  const toggleCompare = (id: number) => {
    if (compare.length >= 3 && !compare.includes(id)) { setNotice(tr('Compare up to three phones.', 'ប្រៀបធៀបទូរសព្ទរហូតដល់បី។')); return; }
    setCompare((current) => current.includes(id) ? current.filter((value) => value !== id) : [...current, id]);
  };
  return {
    lang, setLang, theme, setTheme, currency, setCurrency, catalogAmount, rate, reloadRate, tr, user, setUser, session, getSession,
    products, loading, catalogError, refresh, ensureProducts,
    cart, cartReady, reloadCart, acceptPrices: () => sendCart('cart/accept-prices/', { method: 'POST' }), add, changeQty, wishlist: savedIds, accountWishlist, toggleWishlist, compare, setCompare, toggleCompare, notice, setNotice, mockKhqrEnabled, khqr, holds,
  };
}

const Store = createContext<ReturnType<typeof useStoreValue> | null>(null);
export function StoreProvider({ children }: { children: ReactNode }) {
  return <Store.Provider value={useStoreValue()}>{children}</Store.Provider>;
}
export function useStore() {
  const store = useContext(Store);
  if (!store) throw new Error('StoreProvider is required.');
  return store;
}
