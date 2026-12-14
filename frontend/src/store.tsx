import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import { amount, api, listAll, SIGNED_OUT, type CartLine, type Product, type User, type Variant } from './api';

export type DisplayCurrency = 'actual' | 'USD' | 'KHR';
export const demoKhrPerUsd = 4100;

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
  const [cart, setCart] = useSaved<CartLine[]>('cart', []);
  const [wishlist, setWishlist] = useSaved<number[]>('wishlist', []);
  const [compare, setCompare] = useSaved<number[]>('compare', []);
  const [user, setUser] = useState<User | null>(null);
  const [session, setSession] = useState(true);
  const [products, setProducts] = useState<Product[]>([]);
  const [loading, setLoading] = useState(true);
  const [catalogError, setCatalogError] = useState('');
  const [notice, setNotice] = useState('');
  const [mockKhqrEnabled, setMockKhqrEnabled] = useState(false);
  const tr = (en: string, km: string) => lang === 'km' ? km : en;

  const refresh = useCallback(async () => {
    setLoading(true);
    setCatalogError('');
    try {
      setProducts(await listAll<Product>('catalog/products/'));
    } catch (error) { setCatalogError((error as Error).message); }
    finally { setLoading(false); }
  }, []);
  const getSession = useCallback(async () => {
    // Sign-in tokens from versions before Phase 04 are no longer used; remove any left in this tab.
    sessionStorage.removeItem('smcs.token');
    // One request tells the app who is signed in on this device and sets the CSRF cookie.
    try { setUser((await api<{ user: User | null }>('auth/session/')).user); }
    catch { setUser(null); }
    finally { setSession(false); }
  }, []);
  useEffect(() => { void refresh(); void getSession(); }, [refresh, getSession]);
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
    api<{ mock_khqr_enabled: boolean }>('capabilities/', { signal: request.signal })
      .then((data) => { if (!request.signal.aborted) setMockKhqrEnabled(data.mock_khqr_enabled === true); })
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

  function add(product: Product, variant: Variant, unitId?: number) {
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
    setCart((current) => existing
      ? current.map((line) => line.variant.id === variant.id && line.unitId === unitId ? { ...line, quantity: line.quantity + 1 } : line)
      : [...current, { product, variant, unitId, quantity: 1 }]);
    setNotice(tr('Added to your bag.', 'បានបន្ថែមទៅក្នុងកន្ត្រក។'));
  }

  function changeQty(id: number, quantity: number, unitId?: number) {
    setCart((current) => current.flatMap((line) => {
      if (line.variant.id !== id || line.unitId !== unitId) return [line];
      if (quantity <= 0) return [];
      const latest = products.flatMap((product) => product.variants).find((variant) => variant.id === id);
      const others = current.filter((item) => item.variant.id === id && item.unitId !== unitId).reduce((sum, item) => sum + item.quantity, 0);
      const available = Math.max(line.quantity, (latest?.available ?? line.variant.available) - others);
      return [{ ...line, quantity: unitId ? 1 : Math.min(quantity, available) }];
    }));
  }

  function catalogAmount(value: string | number, actual = 'USD') {
    if (currency === 'actual' || currency === actual) return amount(value, actual, lang);
    const estimate = currency === 'KHR' ? Number(value) * demoKhrPerUsd : Number(value) / demoKhrPerUsd;
    return '≈ ' + amount(estimate, currency, lang);
  }

  const toggleWishlist = (id: number) => setWishlist((current) => current.includes(id) ? current.filter((value) => value !== id) : [...current, id]);
  const toggleCompare = (id: number) => {
    if (compare.length >= 3 && !compare.includes(id)) { setNotice(tr('Compare up to three phones.', 'ប្រៀបធៀបទូរសព្ទរហូតដល់បី។')); return; }
    setCompare((current) => current.includes(id) ? current.filter((value) => value !== id) : [...current, id]);
  };
  return {
    lang, setLang, theme, setTheme, currency, setCurrency, catalogAmount, tr, user, setUser, session, getSession, products, loading, catalogError, refresh,
    cart, setCart, add, changeQty, wishlist, toggleWishlist, compare, toggleCompare, notice, setNotice, mockKhqrEnabled,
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
