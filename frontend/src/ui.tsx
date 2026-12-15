import { Component, useEffect, useId, useRef, useState, type KeyboardEvent, type MouseEvent, type ReactNode } from 'react';
import { AlertCircle, ArrowRight, ArrowUpRight, Check, ChevronDown, Heart, LifeBuoy, Menu, Moon, RefreshCw, Scale, Search, ShoppingBag, Smartphone, Sun, UserRound, X } from 'lucide-react';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import { has } from './access';
import { isEmployee } from './api';
import { useCatalogMetadata } from './catalog-data';
import { QuickSearch } from './quick-search';
import { useStore, type DisplayCurrency } from './store';

export const DEFAULT_DESCRIPTION = 'Shop smartphones and accessories from Smart Mobile Cambodia.';
// Pages that are personal or for staff: search engines are asked not to list them.
const privatePaths = /^\/(account|cart|checkout|wishlist|orders|reset-password|staff|pos|admin)(\/|$)/;

function setMeta(attribute: 'name' | 'property', key: string, value: string | undefined) {
  let tag = document.head.querySelector<HTMLMetaElement>(`meta[${attribute}="${key}"]`);
  if (!value) { tag?.remove(); return; }
  if (!tag) { tag = document.createElement('meta'); tag.setAttribute(attribute, key); document.head.append(tag); }
  tag.content = value;
}

/** Brands and categories with something on sale, so menus never link to an empty page. */
function useShopLinks() {
  const { lang } = useStore();
  const metadata = useCatalogMetadata().data;
  return {
    categories: (metadata?.categories ?? []).filter((entry) => (entry.product_count ?? 0) > 0)
      .map((entry) => ({ key: entry.slug, to: '/categories/' + entry.slug, name: lang === 'km' && entry.name_km || entry.name, count: entry.product_count })),
    brands: (metadata?.brands ?? []).filter((entry) => (entry.product_count ?? 0) > 0)
      .map((entry) => ({ key: entry.slug, to: '/brands/' + entry.slug, name: entry.name, count: entry.product_count })),
  };
}

/** The desktop "Shop" mega menu: a disclosure button and a panel of links (not an ARIA menu, so links behave as links). */
function ShopMenu() {
  const { tr } = useStore();
  const [open, setOpen] = useState(false);
  const { categories, brands } = useShopLinks();
  const location = useLocation();
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  useEffect(() => { setOpen(false); }, [location.pathname, location.search]);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    document.addEventListener('pointerdown', outside);
    return () => document.removeEventListener('pointerdown', outside);
  }, [open]);
  const list = (entries: { key: string; to: string; name: string; count?: number }[]) => entries.map((entry) =>
    <li key={entry.key}><Link to={entry.to}>{entry.name}{entry.count !== undefined && <span className="mega-count">{entry.count}</span>}</Link></li>);
  return <div className="shop-menu" ref={root}
    onKeyDown={(event) => { if (event.key === 'Escape' && open) { event.preventDefault(); event.stopPropagation(); setOpen(false); toggle.current?.focus(); } }}
    onBlur={(event) => { if (open && !root.current?.contains(event.relatedTarget as Node)) setOpen(false); }}>
    <button ref={toggle} type="button" className="shop-menu-toggle" aria-expanded={open} aria-controls={id} onClick={() => setOpen(!open)}>
      {tr('Shop', 'ហាង')}<ChevronDown size={16} aria-hidden="true" />
    </button>
    <div id={id} className="mega-panel" hidden={!open}>
      <div className="wrap mega-grid">
        <section aria-labelledby={id + '-categories'}><h2 id={id + '-categories'}>{tr('Categories', 'ប្រភេទ')}</h2><ul>
          <li><Link to="/shop">{tr('All products', 'ផលិតផលទាំងអស់')}</Link></li>{list(categories)}
        </ul></section>
        {brands.length > 0 && <section aria-labelledby={id + '-brands'}><h2 id={id + '-brands'}>{tr('Brands', 'ម៉ាក')}</h2><ul className="mega-brands">{list(brands)}</ul></section>}
        <section aria-labelledby={id + '-explore'}><h2 id={id + '-explore'}>{tr('Explore', 'ស្វែងយល់')}</h2><ul>
          <li><Link to="/shop?sort=newest">{tr('New arrivals', 'ទំនិញមកដល់ថ្មី')}</Link></li>
          <li><Link to="/shop?condition=USED">{tr('Pre-owned phones', 'ទូរសព្ទមួយទឹក')}</Link></li>
          <li><Link to="/shop?stock=1">{tr('In stock now', 'មានក្នុងស្តុកឥឡូវនេះ')}</Link></li>
          <li><Link to="/compare">{tr('Compare phones', 'ប្រៀបធៀបទូរសព្ទ')}</Link></li>
        </ul></section>
        <Link className="mega-help" to="/support"><LifeBuoy size={22} aria-hidden="true" /><strong>{tr('Need help choosing?', 'ត្រូវការជំនួយក្នុងការជ្រើសរើស?')}</strong><span>{tr('Warranty, delivery, pickup and returns explained.', 'ការធានា ការដឹកជញ្ជូន ការមកយក និងការប្រគល់ត្រឡប់។')}</span></Link>
      </div>
    </div>
  </div>;
}

type BoundaryProps = { resetKey: string; children: ReactNode; fallback: (error: Error, retry: () => void) => ReactNode };
/** Catches a page that fails to render, so the header and footer stay usable. Resets when the address changes. */
export class RouteErrorBoundary extends Component<BoundaryProps, { error?: Error }> {
  state: { error?: Error } = {};
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidCatch(error: Error) { console.error(error); }
  componentDidUpdate(previous: BoundaryProps) {
    if (previous.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: undefined });
  }
  render() { return this.state.error ? this.props.fallback(this.state.error, () => this.setState({ error: undefined })) : this.props.children; }
}

function PageFailed({ error, retry }: { error: Error; retry: () => void }) {
  const { tr } = useStore();
  // A deploy replaces the code files; a page opened before it cannot load the new ones until it reloads.
  const outdated = /dynamically imported module|module script failed|Loading chunk|Importing a module/i.test(error.message);
  return <section className="wrap page"><PageTitle>{outdated ? tr('A newer version is available', 'មានកំណែថ្មី') : tr('This page could not be shown', 'មិនអាចបង្ហាញទំព័រនេះបានទេ')}</PageTitle>
    <div className="empty-state" role="alert"><p>{outdated
      ? tr('The shop was updated while this page was open. Reload to continue.', 'ហាងត្រូវបានធ្វើបច្ចុប្បន្នភាព ពេលទំព័រនេះកំពុងបើក។ សូមផ្ទុកឡើងវិញដើម្បីបន្ត។')
      : tr('Something went wrong on our side. Your bag and wishlist are safe.', 'មានបញ្ហាខាងយើង។ កន្ត្រក និងបញ្ជីចំណូលចិត្តរបស់អ្នកនៅដដែល។')}</p>
      <div className="button-row">
        {outdated ? <button type="button" className="button primary" onClick={() => window.location.reload()}><RefreshCw size={17} />{tr('Reload', 'ផ្ទុកឡើងវិញ')}</button>
          : <button type="button" className="button primary" onClick={retry}><RefreshCw size={17} />{tr('Try again', 'ព្យាយាមម្ដងទៀត')}</button>}
        <Link to="/" className="button secondary">{tr('Go home', 'ទៅទំព័រដើម')}</Link>
      </div>
    </div>
  </section>;
}

export function Logo() {
  const { tr } = useStore();
  return <Link to="/" className="logo" aria-label={tr('SmartMobile home', 'SmartMobile ទំព័រដើម')}>
    <span className="logo-icon"><Smartphone size={22} strokeWidth={2.25} /></span><span>Smart<span className="logo-accent">Mobile</span></span>
  </Link>;
}

export function Shell() {
  const { lang, setLang, theme, setTheme, cart, compare, tr, user, notice } = useStore();
  const [search, setSearch] = useState(false);
  const [menu, setMenu] = useState(false);
  const location = useLocation();
  const workspace = ['/pos', '/admin'].includes(location.pathname);
  const mainRef = useRef<HTMLElement>(null);
  const headerRef = useRef<HTMLElement>(null);
  const menuRef = useRef<HTMLElement>(null);
  const menuToggleRef = useRef<HTMLButtonElement>(null);
  const lastPath = useRef(location.pathname);
  const cartCount = cart.reduce((sum, line) => sum + line.quantity, 0);
  const cartLabel = cartCount
    ? tr(`Bag, ${cartCount} ${cartCount === 1 ? 'item' : 'items'}`, `កន្ត្រក មាន ${cartCount} មុខ`)
    : tr('Bag', 'កន្ត្រក');
  function focusPage() {
    const main = mainRef.current;
    (main?.querySelector<HTMLElement>('h1[tabindex="-1"]') || main)?.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
  useEffect(() => {
    if (lastPath.current === location.pathname) return;
    lastPath.current = location.pathname;
    setMenu(false);
    setSearch(false);
    focusPage();
  }, [location.pathname]);
  useEffect(() => {
    const header = headerRef.current;
    if (!header) return;
    const root = document.documentElement;
    const update = () => root.style.setProperty('--site-header-height', header.offsetHeight + 'px');
    update();
    const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(update) : undefined;
    observer?.observe(header);
    return () => { observer?.disconnect(); root.style.removeProperty('--site-header-height'); };
  }, []);
  useEffect(() => {
    // Ctrl+K (or Cmd+K) opens quick search from anywhere.
    function shortcut(event: globalThis.KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setMenu(false);
        setSearch((open) => !open);
      }
    }
    window.addEventListener('keydown', shortcut);
    return () => window.removeEventListener('keydown', shortcut);
  }, []);
  useEffect(() => { if (menu) menuRef.current?.querySelector('a')?.focus(); }, [menu]);
  useEffect(() => {
    // Canonical address and robots rule for every page; page text and images come from usePageMeta.
    const url = window.location.origin + location.pathname;
    let canonical = document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]');
    if (!canonical) { canonical = document.createElement('link'); canonical.rel = 'canonical'; document.head.append(canonical); }
    canonical.href = url;
    setMeta('property', 'og:url', url);
    setMeta('property', 'og:site_name', 'SmartMobile');
    setMeta('name', 'robots', privatePaths.test(location.pathname) ? 'noindex' : undefined);
  }, [location.pathname]);
  const shopLinks = useShopLinks();
  function dismissDisclosure(event: KeyboardEvent<HTMLElement>) {
    if (event.key !== 'Escape') return;
    if (menu) {
      event.preventDefault();
      setMenu(false);
      menuToggleRef.current?.focus();
    }
  }
  function selectMobileLink(event: MouseEvent<HTMLElement>) {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    const target = event.target instanceof Element ? event.target.closest('a') : null;
    if (!target) return;
    setMenu(false);
    if (target.pathname === location.pathname) focusPage();
  }
  const storeNavigation = <><ShopMenu /><Link to="/shop?sort=newest">{tr('New arrivals', 'មកដល់ថ្មី')}</Link><Link to="/shop?condition=USED">{tr('Pre-owned', 'មួយទឹក')}</Link><NavLink to="/compare">{tr('Compare', 'ប្រៀបធៀប')}</NavLink></>;
  const mobileStoreNavigation = <>
    <NavLink to="/shop" end>{tr('All products', 'ផលិតផលទាំងអស់')}</NavLink>
    {shopLinks.categories.map((entry) => <NavLink key={entry.key} to={entry.to}>{entry.name}</NavLink>)}
    <Link to="/shop?condition=USED">{tr('Pre-owned', 'មួយទឹក')}</Link><NavLink to="/compare">{tr('Compare', 'ប្រៀបធៀប')}</NavLink>
  </>;
  const staffNavigation = <>
    {isEmployee(user) && <NavLink to="/admin">{tr('Admin', 'គ្រប់គ្រង')}</NavLink>}
    {has(user, 'create_pos', ['MANAGER', 'CASHIER']) && <NavLink to="/pos">POS</NavLink>}
    <Link to="/">{tr('Storefront', 'ហាង')}<ArrowUpRight size={15} aria-hidden="true" /></Link>
  </>;
  const navigation = workspace ? staffNavigation : storeNavigation;
  const nextTheme = theme === 'dark' ? 'light' : 'dark';
  const themeLabel = nextTheme === 'light' ? tr('Light theme', 'រូបរាងភ្លឺ') : tr('Dark theme', 'រូបរាងងងឹត');
  return <>
    <a className="skip-link" href="#main">{tr('Skip to content', 'រំលងទៅមាតិកា')}</a>
    <header className={'site-header' + (workspace ? ' is-workspace' : '')} ref={headerRef} onKeyDown={dismissDisclosure}>
      <div className="site-header-inner wrap">
        <button ref={menuToggleRef} className="icon-button mobile-menu" type="button" aria-label={tr('Toggle navigation', 'បើក ឬបិទម៉ឺនុយ')} aria-expanded={menu} aria-controls="mobile-navigation" onClick={() => { setMenu(!menu); setSearch(false); }}>{menu ? <X size={21} /> : <Menu size={21} />}</button>
        <Logo />
        {workspace && <span className="workspace-badge">{tr('Workspace', 'កន្លែងធ្វើការ')}</span>}
        <nav className="desktop-nav" aria-label={tr('Main navigation', 'ម៉ឺនុយមេ')}>{navigation}</nav>
        <div className="header-tools">
          <button type="button" className="locale" onClick={() => setLang(lang === 'en' ? 'km' : 'en')} aria-label={tr('EN, Switch to Khmer', 'ខ្មែរ ប្តូរទៅអង់គ្លេស')}>{lang === 'en' ? 'EN' : 'ខ្មែរ'}</button>
          <button type="button" className="icon-button theme-toggle" onClick={() => setTheme(nextTheme)} aria-label={tr('Toggle color theme', 'ប្តូរពណ៌ផ្ទៃ')}>{theme === 'dark' ? <Sun size={19} /> : <Moon size={19} />}</button>
          <button type="button" className="icon-button search-trigger" onClick={() => { setSearch(true); setMenu(false); }} aria-label={tr('Search the catalog', 'ស្វែងរក')} aria-haspopup="dialog" aria-keyshortcuts="Control+K Meta+K"><Search size={20} /><span className="search-trigger-text">{tr('Search', 'ស្វែងរក')}</span></button>
          {!workspace && <Link to="/wishlist" className="icon-button desktop-only" aria-label={tr('Wishlist', 'បញ្ជីចំណូលចិត្ត')}><Heart size={21} /></Link>}
          <Link to="/account" className={'icon-button' + (workspace ? '' : ' desktop-only')} aria-label={tr('Account', 'គណនី')}><UserRound size={21} /></Link>
          {!workspace && <Link to="/cart" className="icon-button bag-icon" aria-label={cartLabel}><ShoppingBag size={21} />{cartCount > 0 && <span key={cartCount} aria-hidden="true">{cartCount}</span>}</Link>}
        </div>
      </div>
      <nav ref={menuRef} id="mobile-navigation" hidden={!menu} className="mobile-nav wrap" aria-label={tr('Mobile navigation', 'ម៉ឺនុយទូរសព្ទ')} onClick={selectMobileLink}>
        {workspace ? navigation : mobileStoreNavigation}{!workspace && <><Link to="/wishlist">{tr('Wishlist', 'ចំណូលចិត្ត')}</Link><Link to="/account">{tr('Account', 'គណនី')}</Link></>}
        {!workspace && shopLinks.brands.length > 0 && <div className="mobile-brands"><p>{tr('Brands', 'ម៉ាក')}</p>{shopLinks.brands.map((entry) => <NavLink key={entry.key} to={entry.to}>{entry.name}</NavLink>)}</div>}
        <button type="button" className="button secondary mobile-theme-toggle" onClick={() => setTheme(nextTheme)}>{theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}{themeLabel}</button>
      </nav>
    </header>
    <main id="main" ref={mainRef} tabIndex={-1} className={workspace ? 'workspace-main' : undefined}>
      <RouteErrorBoundary resetKey={location.pathname} fallback={(error, retry) => <PageFailed error={error} retry={retry} />}><Outlet /></RouteErrorBoundary>
    </main>
    <QuickSearch open={search} close={() => setSearch(false)} />
    {!workspace && <footer className="footer">
      <div className="wrap footer-inner">
        <div><Logo /><p>{tr('Phones and accessories in Cambodia.', 'ទូរសព្ទ និងគ្រឿងបន្ថែមនៅកម្ពុជា។')}</p></div>
        <nav aria-label={tr('Help and shopping', 'ជំនួយ និងការទិញ')}><Link to="/shop">{tr('Shop', 'ហាង')}</Link><Link to="/support">{tr('Help & policies', 'ជំនួយ និងគោលការណ៍')}</Link><Link to="/account">{tr('My account', 'គណនីរបស់ខ្ញុំ')}</Link>{isEmployee(user) && <><Link to="/pos">POS</Link><Link to="/admin">{tr('Admin', 'គ្រប់គ្រង')}</Link></>}</nav>
        <CurrencyPreference />
      </div>
    </footer>}
    {compare.length > 0 && location.pathname !== '/compare' && !['/admin', '/pos'].includes(location.pathname) && <Link className="compare-float button secondary" to="/compare"><Scale size={18} /> {tr('Compare', 'ប្រៀបធៀប')} ({compare.length})</Link>}
    <div className="notices" role="status" aria-atomic="true">{notice && <div className="notice"><Check size={18} />{notice}</div>}</div>
  </>;
}

/** Display currency. Converted prices use the owner's rate (D-12) and are estimates; checkout charges the product's own currency. */
export function CurrencyPreference() {
  const { currency, setCurrency, tr, rate, lang } = useStore();
  const hintId = useId();
  const perDollar = rate ? new Intl.NumberFormat('en-US', { maximumFractionDigits: 2 }).format(Number(rate.rate)) : '';
  const since = rate ? new Intl.DateTimeFormat(lang === 'km' ? 'km-KH' : 'en-GB', { dateStyle: 'medium', timeZone: 'Asia/Phnom_Penh' }).format(new Date(rate.effective_from)) : '';
  const hint = !rate
    ? tr('Prices show in each product’s own currency. Conversion is not available yet.', 'តម្លៃបង្ហាញជារូបិយប័ណ្ណរបស់ផលិតផលនីមួយៗ។ មិនទាន់អាចប្តូររូបិយប័ណ្ណបានទេ។')
    : currency === 'actual' ? '' : tr(`≈ estimates at KHR ${perDollar} per USD 1 (store rate from ${since}). You pay the product’s own price at checkout.`,
      `≈ ជាតម្លៃប៉ាន់ស្មាន តាមអត្រា ${perDollar} រៀល ក្នុង 1 ដុល្លារ (អត្រាហាងចាប់ពី ${since})។ អ្នកបង់តាមតម្លៃដើមរបស់ផលិតផល នៅពេលទូទាត់។`);
  return <div className="currency-preference">
    <Field label={tr('Display currency', 'រូបិយប័ណ្ណបង្ហាញ')}><select aria-describedby={hint ? hintId : undefined} value={rate ? currency : 'actual'} disabled={!rate} onChange={(event) => setCurrency(event.target.value as DisplayCurrency)}>
      <option value="actual">{tr('Product currency', 'រូបិយប័ណ្ណផលិតផល')}</option>
      <option value="USD">USD</option>
      <option value="KHR">KHR</option>
    </select></Field>
    {hint && <small id={hintId}>{hint}</small>}
  </div>;
}

export function usePageTitle(title: string) {
  useEffect(() => {
    if (!title) return;
    document.title = title + ' | SmartMobile';
    setMeta('property', 'og:title', title + ' | SmartMobile');
  }, [title]);
}

/** Description, share image and page type for search engines and link previews. Restores the defaults on leaving. */
export function usePageMeta({ description, image, type = 'website' }: { description?: string; image?: string; type?: 'website' | 'product' }) {
  useEffect(() => {
    const text = (description || DEFAULT_DESCRIPTION).replace(/\s+/g, ' ').trim().slice(0, 160);
    setMeta('name', 'description', text);
    setMeta('property', 'og:description', text);
    setMeta('property', 'og:type', type);
    setMeta('property', 'og:image', image ? new URL(image, window.location.origin).href : undefined);
    setMeta('name', 'twitter:card', image ? 'summary_large_image' : 'summary');
    return () => {
      setMeta('name', 'description', DEFAULT_DESCRIPTION);
      setMeta('property', 'og:description', DEFAULT_DESCRIPTION);
      setMeta('property', 'og:type', 'website');
      setMeta('property', 'og:image', undefined);
      setMeta('name', 'twitter:card', 'summary');
    };
  }, [description, image, type]);
}

export function PageTitle({ children, detail, actions }: { children: ReactNode; detail?: ReactNode; actions?: ReactNode }) {
  usePageTitle(typeof children === 'string' ? children : '');
  return <div className="page-heading"><div><h1 tabIndex={-1}>{children}</h1>{detail && <p>{detail}</p>}</div>{actions}</div>;
}
export function Empty({ children, to, action }: { children: ReactNode; to?: string; action?: string }) {
  return <div className="empty-state"><p>{children}</p>{to && <Link to={to} className="button secondary">{action}<ArrowRight size={17} /></Link>}</div>;
}
export function ErrorBox({ children }: { children?: ReactNode }) {
  return children ? <div className="error-box" role="alert"><AlertCircle size={18} /> <span>{children}</span></div> : null;
}
export function Field({ label, children, className = '' }: { label: string; children: ReactNode; className?: string }) {
  return <label className={'field ' + className}><span className="field-label">{label}</span>{children}</label>;
}
export function LoadingGrid({ count = 4 }: { count?: number }) {
  const { tr } = useStore();
  return <div className="product-grid" role="status"><span className="sr-only">{tr('Loading products…', 'កំពុងផ្ទុកផលិតផល…')}</span>{Array.from({ length: count }, (_, index) => <div key={index} aria-hidden="true" className="product-card skeleton" />)}</div>;
}

export function TableScroll({ children, label, className = '' }: { children: ReactNode; label: string; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [scrollable, setScrollable] = useState(false);
  useEffect(() => {
    const container = ref.current;
    if (!container) return;
    const measure = () => setScrollable(container.scrollWidth > container.clientWidth);
    measure();
    const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(measure) : undefined;
    observer?.observe(container);
    if (container.firstElementChild) observer?.observe(container.firstElementChild);
    return () => observer?.disconnect();
  }, []);
  return <div ref={ref} className={'table-wrap ' + className} tabIndex={scrollable ? 0 : undefined}
    role={scrollable ? 'region' : undefined} aria-label={scrollable ? label : undefined}>{children}</div>;
}
