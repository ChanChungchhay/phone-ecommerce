import { useEffect, useId, useRef, useState, type KeyboardEvent, type MouseEvent, type ReactNode } from 'react';
import { AlertCircle, ArrowRight, ArrowUpRight, Check, Heart, Menu, Moon, Scale, Search, ShoppingBag, Smartphone, Sun, UserRound, X } from 'lucide-react';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import { has } from './access';
import { isEmployee } from './api';
import { QuickSearch } from './quick-search';
import { demoKhrPerUsd, useStore, type DisplayCurrency } from './store';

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
  const storeNavigation = <><NavLink to="/shop">{tr('Shop', 'ហាង')}</NavLink><Link to="/shop?category=smartphones">{tr('Smartphones', 'ទូរសព្ទ')}</Link><Link to="/shop?category=accessories">{tr('Accessories', 'គ្រឿងបន្ថែម')}</Link><NavLink to="/compare">{tr('Compare', 'ប្រៀបធៀប')}</NavLink></>;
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
        {navigation}{!workspace && <><Link to="/wishlist">{tr('Wishlist', 'ចំណូលចិត្ត')}</Link><Link to="/account">{tr('Account', 'គណនី')}</Link></>}
        <button type="button" className="button secondary mobile-theme-toggle" onClick={() => setTheme(nextTheme)}>{theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}{themeLabel}</button>
      </nav>
    </header>
    <main id="main" ref={mainRef} tabIndex={-1} className={workspace ? 'workspace-main' : undefined}><Outlet /></main>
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

export function CurrencyPreference() {
  const { currency, setCurrency, tr } = useStore();
  const hintId = useId();
  const rate = new Intl.NumberFormat('en-US').format(demoKhrPerUsd);
  return <div className="currency-preference">
    <Field label={tr('Display currency', 'រូបិយប័ណ្ណបង្ហាញ')}><select aria-describedby={currency !== 'actual' ? hintId : undefined} value={currency} onChange={(event) => setCurrency(event.target.value as DisplayCurrency)}>
      <option value="actual">{tr('Product currency', 'រូបិយប័ណ្ណផលិតផល')}</option>
      <option value="USD">USD</option>
      <option value="KHR">KHR</option>
    </select></Field>
    {currency !== 'actual' && <small id={hintId}>{tr('Demo conversion: KHR ' + rate + ' per USD 1.', 'ការប្តូរសាកល្បង៖ ' + rate + ' KHR ក្នុង 1 USD។')}</small>}
  </div>;
}

export function usePageTitle(title: string) {
  useEffect(() => { if (title) document.title = title + ' | SmartMobile'; }, [title]);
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
export function LoadingGrid() {
  const { tr } = useStore();
  return <div className="product-grid" role="status"><span className="sr-only">{tr('Loading products…', 'កំពុងផ្ទុកផលិតផល…')}</span>{Array.from({ length: 4 }, (_, index) => <div key={index} aria-hidden="true" className="product-card skeleton" />)}</div>;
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
