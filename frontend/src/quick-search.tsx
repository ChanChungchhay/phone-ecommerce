import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import {
  ArrowRight, BarChart3, Boxes, CircleDollarSign, ClipboardList, CornerDownLeft, CreditCard, Headphones, Heart, LayoutDashboard, LifeBuoy, PackageSearch,
  Receipt, Scale, Search, ShieldCheck, ShoppingBag, Smartphone, Store, Truck, UserRound, Users, Wallet, X, Bell,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { adminSections, has, statusTone } from './access';
import { amount, api, isEmployee, label, productImage, type Order, type Product } from './api';
import { useCatalog, useCatalogMetadata, type ProductPage } from './catalog-data';
import { orderStatus } from './customer-order';
import { useStore } from './store';

type Result = { id: string; group: string; title: string; detail?: string; to: string; icon?: ReactNode; image?: string; chip?: { text: string; tone: string } };

const sectionIcons: Record<string, ReactNode> = {
  overview: <LayoutDashboard size={18} />, orders: <ClipboardList size={18} />, payments: <CreditCard size={18} />, shifts: <Wallet size={18} />,
  reports: <BarChart3 size={18} />, inventory: <Boxes size={18} />, catalog: <PackageSearch size={18} />, purchases: <Truck size={18} />,
  notifications: <Bell size={18} />, currency: <CircleDollarSign size={18} />, audit: <ShieldCheck size={18} />, staff: <Users size={18} />,
};

const words = (value: string) => value.toLowerCase().normalize('NFKC').split(/\s+/).filter(Boolean);
const matchesAll = (haystack: string, query: string[]) => { const text = haystack.toLowerCase().normalize('NFKC'); return query.every((word) => text.includes(word)); };

/**
 * Quick search (Ctrl+K): one box for products, pages, admin sections and orders.
 * A modal dialog: focus stays inside, Escape closes it, and focus returns to where it was.
 * The field is a searchbox that points at the highlighted option with aria-activedescendant.
 */
export function QuickSearch({ open, close }: { open: boolean; close: () => void }) {
  const { user, tr, lang, catalogAmount } = useStore();
  const navigate = useNavigate();
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const [orders, setOrders] = useState<Order[]>([]);
  const inputRef = useRef<HTMLInputElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const returnFocus = useRef<HTMLElement | null>(null);
  const id = useId();
  const staff = isEmployee(user);
  // Products come from the server's search (every word must match), a moment after typing stops.
  const [term, setTerm] = useState('');
  useEffect(() => {
    const timer = window.setTimeout(() => setTerm(query.trim().replace(/\s+/g, ' ').slice(0, 100)), 200);
    return () => window.clearTimeout(timer);
  }, [query]);
  const productSearch = useCatalog<ProductPage>(open ? 'catalog/products/?page_size=' + (term ? 6 : 3) + (term ? '&search=' + encodeURIComponent(term) : '') : null);
  const found = (productSearch.data ?? productSearch.previous)?.results;
  const products: Product[] = useMemo(() => found ?? [], [found]);
  const metadataCategories = useCatalogMetadata().data?.categories;
  const categories = useMemo(() => (metadataCategories ?? []).filter((category) => (category.product_count ?? 1) > 0), [metadataCategories]);

  useEffect(() => {
    if (!open) return;
    returnFocus.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setQuery(''); setActive(0);
    const root = document.documentElement;
    const previous = root.style.overflow;
    root.style.overflow = 'hidden';
    window.requestAnimationFrame(() => inputRef.current?.focus());
    return () => {
      root.style.overflow = previous;
      const target = returnFocus.current;
      if (target?.isConnected) target.focus({ preventScroll: true });
    };
  }, [open]);

  // Signed-in readers can jump to their recent orders; staff see the latest store orders.
  useEffect(() => {
    if (!open || !user || (staff && !has(user, 'view_orders') && !has(user, 'fulfill_orders'))) return;
    const request = new AbortController();
    api<{ results: Order[] } | Order[]>('orders/', { signal: request.signal })
      .then((data) => { if (!request.signal.aborted) setOrders(Array.isArray(data) ? data : data.results); })
      .catch(() => {});
    return () => request.abort();
  }, [open, user, staff]);

  const results = useMemo(() => {
    const terms = words(query);
    const list: Result[] = [];
    const pages: Result[] = [
      { id: 'page-shop', group: 'pages', title: tr('Shop all products', 'ទិញផលិតផលទាំងអស់'), to: '/shop', icon: <Store size={18} /> },
      ...categories.map((category) => ({
        id: 'category-' + category.slug, group: 'pages', title: lang === 'km' && category.name_km || category.name, to: '/categories/' + category.slug,
        icon: /phone/i.test(category.slug) ? <Smartphone size={18} /> : <Headphones size={18} />,
      })),
      { id: 'page-compare', group: 'pages', title: tr('Compare phones', 'ប្រៀបធៀបទូរសព្ទ'), to: '/compare', icon: <Scale size={18} /> },
      { id: 'page-wishlist', group: 'pages', title: tr('Wishlist', 'បញ្ជីចំណូលចិត្ត'), to: '/wishlist', icon: <Heart size={18} /> },
      { id: 'page-bag', group: 'pages', title: tr('Bag', 'កន្ត្រក'), to: '/cart', icon: <ShoppingBag size={18} /> },
      { id: 'page-account', group: 'pages', title: user ? tr('My account', 'គណនីរបស់ខ្ញុំ') : tr('Sign in', 'ចូលគណនី'), to: '/account', icon: <UserRound size={18} /> },
      ...(user && !staff ? [{ id: 'page-orders', group: 'pages', title: tr('My orders', 'ការបញ្ជាទិញរបស់ខ្ញុំ'), to: '/account?tab=orders', icon: <Receipt size={18} /> }] : []),
      { id: 'page-help', group: 'pages', title: tr('Help & policies', 'ជំនួយ និងគោលការណ៍'), to: '/support', icon: <LifeBuoy size={18} /> },
    ];
    const workspace: Result[] = staff ? [
      ...(has(user, 'create_pos', ['MANAGER', 'CASHIER']) ? [{ id: 'staff-pos', group: 'staff', title: tr('Point of sale', 'កន្លែងលក់'), detail: 'POS', to: '/pos', icon: <Wallet size={18} /> }] : []),
      ...adminSections(user).map((section) => ({ id: 'admin-' + section.value, group: 'staff', title: lang === 'km' ? section.km : section.en, detail: tr('Store admin', 'គ្រប់គ្រងហាង'), to: '/admin?tab=' + section.value, icon: sectionIcons[section.value] })),
    ] : [];
    if (terms.length) {
      list.push({ id: 'search-all', group: 'search', title: tr(`Search all products for “${query.trim()}”`, `ស្វែងរកផលិតផលសម្រាប់ “${query.trim()}”`), to: '/shop?q=' + encodeURIComponent(query.trim()), icon: <Search size={18} /> });
      if (staff && (has(user, 'view_orders') || has(user, 'fulfill_orders'))) {
        list.push({ id: 'search-orders', group: 'search', title: tr(`Find orders matching “${query.trim()}”`, `រកការបញ្ជាទិញ “${query.trim()}”`), to: '/admin?tab=orders&q=' + encodeURIComponent(query.trim()), icon: <ClipboardList size={18} /> });
      }
    }
    list.push(...products.map((product) => {
      const prices = product.variants.map((variant) => Number(variant.price)).filter((value) => value > 0);
      const currency = product.variants[0]?.currency || 'USD';
      return {
        id: 'product-' + product.id, group: 'products', title: lang === 'km' && product.title_km ? product.title_km : product.name,
        detail: [label(product.brand), prices.length ? tr('from ', 'ចាប់ពី ') + catalogAmount(Math.min(...prices), currency) : ''].filter(Boolean).join(' · '),
        to: '/products/' + product.slug, image: productImage(product),
      };
    }));
    const orderHits = orders.filter((order) => matchesAll(order.number, terms)).slice(0, terms.length ? 5 : 3);
    list.push(...orderHits.map((order) => ({
      id: 'order-' + order.id, group: 'orders', title: order.number, detail: amount(order.total, order.currency, lang), to: '/orders/' + order.id, icon: <Receipt size={18} />,
      chip: { text: orderStatus(order.status, lang), tone: statusTone(order.status) },
    })));
    list.push(...workspace.filter((entry) => matchesAll(entry.title + ' ' + (entry.detail || ''), terms)));
    list.push(...pages.filter((entry) => matchesAll(entry.title, terms)));
    return list;
  }, [query, products, categories, orders, user, staff, tr, lang, catalogAmount]);

  useEffect(() => { setActive(0); }, [query]);
  useEffect(() => {
    listRef.current?.querySelector<HTMLElement>('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' });
  }, [active]);

  if (!open) return null;
  const optionId = (index: number) => `${id}-option-${index}`;
  const groupNames: Record<string, string> = {
    search: tr('Search', 'ស្វែងរក'), products: tr('Products', 'ផលិតផល'), orders: tr('Orders', 'ការបញ្ជាទិញ'),
    staff: tr('Workspace', 'កន្លែងធ្វើការ'), pages: tr('Pages', 'ទំព័រ'),
  };
  const groups = [...new Set(results.map((result) => result.group))];
  function go(result: Result | undefined) {
    if (!result) return;
    close();
    navigate(result.to);
  }
  function keys(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close(); return; }
    if (event.key === 'Tab') {
      // Keep keyboard focus inside the dialog.
      const focusable = [...(dialogRef.current?.querySelectorAll<HTMLElement>('input, button') ?? [])];
      const first = focusable[0], last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
      return;
    }
    if (event.target !== inputRef.current || !results.length) return;
    if (event.key === 'ArrowDown') { event.preventDefault(); setActive((current) => (current + 1) % results.length); }
    else if (event.key === 'ArrowUp') { event.preventDefault(); setActive((current) => (current - 1 + results.length) % results.length); }
    else if (event.key === 'PageDown' || (event.key === 'End' && event.ctrlKey)) { event.preventDefault(); setActive(results.length - 1); }
    else if (event.key === 'PageUp' || (event.key === 'Home' && event.ctrlKey)) { event.preventDefault(); setActive(0); }
    else if (event.key === 'Enter') { event.preventDefault(); go(results[active]); }
  }
  let index = -1;
  return <div className="quick-search-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) close(); }}>
    <div ref={dialogRef} className="quick-search" role="dialog" aria-modal="true" aria-labelledby={id + '-title'} onKeyDown={keys}>
      <h2 id={id + '-title'} className="sr-only">{tr('Quick search', 'ស្វែងរករហ័ស')}</h2>
      <div className="quick-search-field">
        <Search size={20} aria-hidden="true" />
        <label className="sr-only" htmlFor={id + '-input'}>{tr('Search products, pages and orders', 'ស្វែងរកផលិតផល ទំព័រ និងការបញ្ជាទិញ')}</label>
        <input ref={inputRef} id={id + '-input'} type="search" autoComplete="off" spellCheck={false} value={query} onChange={(event) => setQuery(event.target.value)}
          placeholder={tr('Search products, pages and orders…', 'ស្វែងរកផលិតផល ទំព័រ និងការបញ្ជាទិញ…')}
          aria-controls={id + '-list'} aria-autocomplete="list" aria-activedescendant={results.length ? optionId(active) : undefined} aria-describedby={id + '-hint'} />
        <button type="button" className="icon-button" onClick={close} aria-label={tr('Close quick search', 'បិទការស្វែងរករហ័ស')}><X size={19} /></button>
      </div>
      <div ref={listRef} id={id + '-list'} role="listbox" className="quick-search-list" aria-label={tr('Results', 'លទ្ធផល')}>
        {groups.map((group) => <div role="group" key={group} aria-labelledby={`${id}-${group}`}>
          <div role="presentation" id={`${id}-${group}`} className="quick-search-group">{groupNames[group]}</div>
          {results.filter((result) => result.group === group).map((result) => {
            index += 1;
            const position = index;
            return <div key={result.id} id={optionId(position)} role="option" aria-selected={position === active} className="quick-search-option"
              onMouseMove={() => { if (position !== active) setActive(position); }} onClick={() => go(result)}>
              {result.image ? <img src={result.image} alt="" width="40" height="40" loading="lazy" /> : <span className="quick-search-icon" aria-hidden="true">{result.icon}</span>}
              <span className="quick-search-text"><strong>{result.title}</strong>{result.detail && <small>{result.detail}</small>}</span>
              {result.chip && <span className="status-chip" data-tone={result.chip.tone}>{result.chip.text}</span>}
              <ArrowRight className="quick-search-go" size={16} aria-hidden="true" />
            </div>;
          })}
        </div>)}
        {!results.length && <p className="quick-search-empty">{tr('No matches. Try a brand, model or SKU.', 'រកមិនឃើញ។ សាកល្បងម៉ាក ម៉ូដែល ឬ SKU។')}</p>}
      </div>
      <p id={id + '-hint'} className="quick-search-hint">
        <span><kbd>↑</kbd><kbd>↓</kbd> {tr('to move', 'ដើម្បីផ្លាស់ទី')}</span>
        <span><kbd><CornerDownLeft size={12} aria-label="Enter" /></kbd> {tr('to open', 'ដើម្បីបើក')}</span>
        <span><kbd>Esc</kbd> {tr('to close', 'ដើម្បីបិទ')}</span>
      </p>
      <p className="sr-only" role="status" aria-live="polite">{results.length ? tr(`${results.length} results`, `លទ្ធផល ${results.length}`) : tr('No matches', 'រកមិនឃើញ')}</p>
    </div>
  </div>;
}
