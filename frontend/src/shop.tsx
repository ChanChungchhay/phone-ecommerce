import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { ArrowLeft, ArrowRight, Search, SlidersHorizontal, X } from 'lucide-react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { activeFilters, pageWindow, SHOP_PAGE_SIZE, shopApiPath, useCatalog, useCatalogMetadata, type CatalogMetadata, type ProductPage } from './catalog-data';
import { conditionName, ProductGrid } from './catalog';
import { useStore } from './store';
import { CurrencyPreference, Empty, ErrorBox, Field, LoadingGrid, PageTitle, usePageMeta, usePageTitle } from './ui';

type Fixed = { brand?: string; category?: string };
type Update = (changes: Record<string, string>, options?: { replace?: boolean }) => void;
const money = /^\d{0,7}(\.\d{0,2})?$/;

/** A text field that writes to the address a moment after typing stops, and follows the address on Back and Forward. */
function useDraft(value: string, commit: (value: string) => void, delay = 400) {
  const [draft, setDraft] = useState(value);
  const committed = useRef(value);
  // The latest commit function, so a re-render does not restart the wait or use old filters.
  const send = useRef(commit);
  useEffect(() => { send.current = commit; });
  useEffect(() => { committed.current = value; setDraft(value); }, [value]);
  useEffect(() => {
    if (draft === committed.current) return;
    const timer = window.setTimeout(() => { committed.current = draft; send.current(draft); }, delay);
    return () => window.clearTimeout(timer);
  }, [draft, delay]);
  const flush = () => { if (draft !== committed.current) { committed.current = draft; send.current(draft); } };
  return [draft, setDraft, flush] as const;
}

function filterLabel(key: string, value: string, metadata: CatalogMetadata | undefined, tr: (en: string, km: string) => string, lang: string) {
  switch (key) {
    case 'category': { const entry = metadata?.categories.find((item) => item.slug === value); return tr('Category: ', 'ប្រភេទ៖ ') + (entry ? lang === 'km' && entry.name_km || entry.name : value); }
    case 'brand': return tr('Brand: ', 'ម៉ាក៖ ') + (metadata?.brands.find((item) => item.slug === value)?.name ?? value);
    case 'condition': return conditionName(value.toUpperCase(), tr) ?? value;
    case 'storage': return tr('Storage: ', 'ទំហំផ្ទុក៖ ') + value;
    case 'min': return tr('From USD ', 'ចាប់ពី USD ') + value;
    case 'max': return tr('Up to USD ', 'រហូតដល់ USD ') + value;
    case 'stock': return tr('In stock now', 'មានក្នុងស្តុកឥឡូវនេះ');
    default: return value;
  }
}

function FilterFields({ params, update, fixed, metadata }: { params: URLSearchParams; update: Update; fixed: Fixed; metadata?: CatalogMetadata }) {
  const { tr, lang, rate } = useStore();
  const hintId = useId();
  const [min, setMin, flushMin] = useDraft(params.get('min') ?? '', (value) => update({ min: value }, { replace: true }), 600);
  const [max, setMax, flushMax] = useDraft(params.get('max') ?? '', (value) => update({ max: value }, { replace: true }), 600);
  const categories = (metadata?.categories ?? []).filter((entry) => (entry.product_count ?? 0) > 0 || entry.slug === params.get('category'));
  const brands = (metadata?.brands ?? []).filter((entry) => (entry.product_count ?? 0) > 0 || entry.slug === params.get('brand'));
  const conditions = metadata?.conditions ?? ['NEW', 'USED'];
  const condition = (params.get('condition') ?? '').toUpperCase();
  const name = useId();
  return <div className="filter-fields">
    {!fixed.category && <Field label={tr('Category', 'ប្រភេទ')}><select value={params.get('category') ?? ''} onChange={(event) => update({ category: event.target.value })}>
      <option value="">{tr('All categories', 'គ្រប់ប្រភេទ')}</option>
      {categories.map((entry) => <option key={entry.slug} value={entry.slug}>{lang === 'km' && entry.name_km || entry.name}</option>)}
    </select></Field>}
    {!fixed.brand && <Field label={tr('Brand', 'ម៉ាក')}><select value={params.get('brand') ?? ''} onChange={(event) => update({ brand: event.target.value })}>
      <option value="">{tr('All brands', 'ម៉ាកទាំងអស់')}</option>
      {brands.map((entry) => <option key={entry.slug} value={entry.slug}>{entry.name}</option>)}
    </select></Field>}
    {conditions.length > 1 && <fieldset className="field-group filter-choice">
      <legend className="field-label">{tr('Condition', 'សភាព')}</legend>
      {['', ...conditions].map((value) => <label key={value || 'any'} className="check-field">
        <input type="radio" name={name} value={value} checked={condition === value} onChange={() => update({ condition: value })} />
        {value ? conditionName(value, tr) : tr('Any', 'ទាំងអស់')}
      </label>)}
    </fieldset>}
    {(metadata?.storages.length ?? 0) > 0 && <Field label={tr('Storage', 'ទំហំផ្ទុក')}><select value={params.get('storage') ?? ''} onChange={(event) => update({ storage: event.target.value })}>
      <option value="">{tr('Any storage', 'ទំហំណាមួយ')}</option>
      {metadata!.storages.map((value) => <option key={value} value={value}>{value}</option>)}
    </select></Field>}
    <fieldset className="field-group price-range" aria-describedby={hintId}>
      <legend className="field-label">{tr('Price (USD)', 'តម្លៃ (USD)')}</legend>
      <label><span className="sr-only">{tr('Minimum price in US dollars', 'តម្លៃអប្បបរមាជាដុល្លារ')}</span><input inputMode="decimal" placeholder={tr('Min', 'ទាបបំផុត')} value={min}
        onChange={(event) => { if (money.test(event.target.value)) setMin(event.target.value); }} onBlur={flushMin} onKeyDown={(event) => { if (event.key === 'Enter') flushMin(); }} /></label>
      <span aria-hidden="true">–</span>
      <label><span className="sr-only">{tr('Maximum price in US dollars', 'តម្លៃអតិបរមាជាដុល្លារ')}</span><input inputMode="decimal" placeholder={tr('Max', 'ខ្ពស់បំផុត')} value={max}
        onChange={(event) => { if (money.test(event.target.value)) setMax(event.target.value); }} onBlur={flushMax} onKeyDown={(event) => { if (event.key === 'Enter') flushMax(); }} /></label>
      <small id={hintId}>{rate ? tr('Riel prices are compared using the store’s exchange rate.', 'តម្លៃជារៀលត្រូវបានប្រៀបធៀបតាមអត្រាប្តូរប្រាក់របស់ហាង។')
        : tr('Products priced in riel are left out when a price is set.', 'ផលិតផលដែលមានតម្លៃជារៀល មិនត្រូវបានរាប់ពេលកំណត់តម្លៃទេ។')}</small>
    </fieldset>
    <label className="check-field"><input type="checkbox" checked={params.get('stock') === '1'} onChange={(event) => update({ stock: event.target.checked ? '1' : '' })} />{tr('In stock now', 'មានក្នុងស្តុកឥឡូវនេះ')}</label>
  </div>;
}

/** The filters as a modal drawer on narrow screens. A native dialog keeps focus inside and closes on Escape. */
function FilterDrawer({ open, close, count, clear, children }: { open: boolean; close: () => void; count?: number; clear: () => void; children: ReactNode }) {
  const { tr } = useStore();
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const wide = window.matchMedia('(min-width: 900px)');
    const change = () => { if (wide.matches) close(); };
    wide.addEventListener('change', change);
    return () => wide.removeEventListener('change', change);
  }, [open, close]);
  return <dialog ref={ref} className="filter-drawer" aria-labelledby={id} onClose={close} onClick={(event) => { if (event.target === event.currentTarget) close(); }}>
    <div className="drawer-inner">
      <div className="drawer-head"><h2 id={id}>{tr('Filters', 'តម្រង')}</h2><button type="button" className="icon-button" aria-label={tr('Close filters', 'បិទតម្រង')} onClick={close}><X size={20} /></button></div>
      <div className="drawer-body">{open && children}</div>
      <div className="drawer-foot">
        <button type="button" className="button secondary" onClick={clear}>{tr('Clear all', 'លុបទាំងអស់')}</button>
        <button type="button" className="button primary" onClick={close}>{count === undefined ? tr('Show results', 'បង្ហាញលទ្ធផល') : tr(`Show ${count} ${count === 1 ? 'result' : 'results'}`, `បង្ហាញលទ្ធផល ${count}`)}</button>
      </div>
    </div>
  </dialog>;
}

function Pagination({ page, pages, params }: { page: number; pages: number; params: URLSearchParams }) {
  const { tr } = useStore();
  if (pages <= 1) return null;
  const to = (number: number) => {
    const next = new URLSearchParams(params);
    if (number > 1) next.set('page', String(number)); else next.delete('page');
    const search = next.toString();
    return { search: search ? '?' + search : '' };
  };
  return <nav className="pagination" aria-label={tr('Product pages', 'ទំព័រផលិតផល')}><ul>
    <li>{page > 1 ? <Link className="button secondary" to={to(page - 1)} rel="prev"><ArrowLeft size={17} />{tr('Previous', 'មុន')}</Link> : <span className="button secondary" aria-disabled="true"><ArrowLeft size={17} />{tr('Previous', 'មុន')}</span>}</li>
    {pageWindow(page, pages).map((entry, index) => <li key={entry === 'gap' ? 'gap-' + index : entry}>{entry === 'gap' ? <span className="page-gap" aria-hidden="true">…</span>
      : <Link className={'button ' + (entry === page ? 'primary' : 'secondary')} to={to(entry)} aria-current={entry === page ? 'page' : undefined} aria-label={tr('Page ', 'ទំព័រ ') + entry}>{entry}</Link>}</li>)}
    <li>{page < pages ? <Link className="button secondary" to={to(page + 1)} rel="next">{tr('Next', 'បន្ទាប់')}<ArrowRight size={17} /></Link> : <span className="button secondary" aria-disabled="true">{tr('Next', 'បន្ទាប់')}<ArrowRight size={17} /></span>}</li>
  </ul></nav>;
}

export function Shop({ fixed = {}, title, intro }: { fixed?: Fixed; title?: string; intro?: string }) {
  const { tr, lang } = useStore();
  const [params, setParams] = useSearchParams();
  const metadata = useCatalogMetadata().data;
  const result = useCatalog<ProductPage>(shopApiPath(params, fixed), { refetchOnFocus: true });
  const shown = result.data ?? (result.error ? undefined : result.previous);
  const pageNumber = Math.max(1, Math.floor(Number(params.get('page'))) || 1);
  const pages = shown ? Math.max(1, Math.ceil(shown.count / SHOP_PAGE_SIZE)) : 1;
  const filters = activeFilters(params, fixed);
  const [drawer, setDrawer] = useState(false);
  const drawerButton = useRef<HTMLButtonElement>(null);
  const resultsHeading = useRef<HTMLHeadingElement>(null);
  const heading = title || tr('Shop', 'ហាង');
  usePageTitle(pageNumber > 1 ? `${heading} · ${tr('Page', 'ទំព័រ')} ${pageNumber}` : heading);
  usePageMeta({ description: intro || 'Shop smartphones and accessories at SmartMobile Cambodia: prices, availability and warranty terms on every product.' });

  const update: Update = (changes, { replace = false } = {}) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) { if (value) next.set(key, value); else next.delete(key); }
    if (!('page' in changes)) next.delete('page');
    setParams(next, { replace });
  };
  const updateRef = useRef(update);
  useEffect(() => { updateRef.current = update; });
  const [search, setSearch, flushSearch] = useDraft(params.get('q') ?? '', (value) => update({ q: value.trim() }, { replace: true }), 350);
  const clear = () => setParams(new URLSearchParams(params.get('q') ? { q: params.get('q')! } : {}));
  const closeDrawer = useRef(() => { setDrawer(false); window.requestAnimationFrame(() => drawerButton.current?.focus()); }).current;

  // A page number past the end (items sold since the link was made) returns to the first page.
  useEffect(() => {
    if (result.status === 404 && pageNumber > 1) updateRef.current({ page: '' }, { replace: true });
  }, [result.status, pageNumber]);
  // After choosing another page, move focus to the results so keyboard and screen-reader users start there.
  const lastPage = useRef(pageNumber);
  useEffect(() => {
    if (lastPage.current === pageNumber) return;
    lastPage.current = pageNumber;
    resultsHeading.current?.focus({ preventScroll: true });
    resultsHeading.current?.scrollIntoView({ block: 'start' });
  }, [pageNumber]);

  const count = shown?.count;
  const status = result.loading && !result.data ? tr('Updating results…', 'កំពុងធ្វើបច្ចុប្បន្នភាពលទ្ធផល…')
    : count === undefined ? '' : tr(`${count} ${count === 1 ? 'product' : 'products'}`, `ផលិតផល ${count}`) + (pages > 1 ? tr(`, page ${pageNumber} of ${pages}`, `, ទំព័រ ${pageNumber} នៃ ${pages}`) : '');
  const fields = <FilterFields params={params} update={update} fixed={fixed} metadata={metadata} />;
  return <div className="wrap page shop-page">
    {(fixed.brand || fixed.category) && <nav className="breadcrumbs" aria-label={tr('Breadcrumb', 'ផ្លូវទំព័រ')}><Link to="/">{tr('Home', 'ទំព័រដើម')}</Link><span aria-hidden="true">/</span><Link to="/shop">{tr('Shop', 'ហាង')}</Link><span aria-hidden="true">/</span><span aria-current="page">{heading}</span></nav>}
    <PageTitle detail={intro} actions={<CurrencyPreference />}>{heading}</PageTitle>
    <div className="shop-toolbar">
      <form role="search" className="shop-search" onSubmit={(event: FormEvent) => { event.preventDefault(); flushSearch(); }}>
        <Field label={tr('Search products', 'ស្វែងរកផលិតផល')}><span className="input-icon"><Search size={18} /><input type="search" value={search} maxLength={100}
          placeholder={tr('Brand, model, storage, colour…', 'ម៉ាក ម៉ូដែល ទំហំផ្ទុក ពណ៌…')} onChange={(event) => setSearch(event.target.value)} /></span></Field>
      </form>
      <Field label={tr('Sort by', 'តម្រៀបតាម')} className="shop-sort"><select value={params.get('sort') ?? 'newest'} onChange={(event) => update({ sort: event.target.value === 'newest' ? '' : event.target.value })}>
        <option value="newest">{tr('Newest first', 'ថ្មីបំផុតមុន')}</option>
        <option value="price-asc">{tr('Price: low to high', 'តម្លៃ៖ ទាបទៅខ្ពស់')}</option>
        <option value="price-desc">{tr('Price: high to low', 'តម្លៃ៖ ខ្ពស់ទៅទាប')}</option>
        <option value="name">{tr('Name (A–Z)', 'ឈ្មោះ (A–Z)')}</option>
      </select></Field>
      <button ref={drawerButton} type="button" className="button secondary filter-toggle" aria-haspopup="dialog" onClick={() => setDrawer(true)}>
        <SlidersHorizontal size={18} />{tr('Filters', 'តម្រង')}{filters.length > 0 && <span className="filter-count">{filters.length}<span className="sr-only">{tr(' active', ' កំពុងប្រើ')}</span></span>}
      </button>
    </div>
    {filters.length > 0 && <ul className="filter-chips" aria-label={tr('Active filters', 'តម្រងដែលកំពុងប្រើ')}>
      {filters.map(({ key, value }) => { const text = filterLabel(key, value, metadata, tr, lang); return <li key={key}>
        <button type="button" onClick={() => update({ [key]: '' })} aria-label={tr('Remove filter: ', 'ដកតម្រង៖ ') + text}>{text}<X size={15} aria-hidden="true" /></button></li>; })}
      <li><button type="button" className="plain-button" onClick={clear}>{tr('Clear all', 'លុបទាំងអស់')}</button></li>
    </ul>}
    <div className="shop-layout">
      <aside className="filter-panel" aria-labelledby="filter-panel-title"><h2 id="filter-panel-title">{tr('Filters', 'តម្រង')}</h2>{!drawer && fields}</aside>
      <section className="shop-results" aria-labelledby="results-title">
        <h2 id="results-title" className="sr-only" ref={resultsHeading} tabIndex={-1}>{tr('Results', 'លទ្ធផល')}</h2>
        <p className="result-count" aria-live="polite" aria-atomic="true">{status}</p>
        {result.error && !result.data ? <><ErrorBox>{result.error}</ErrorBox><button type="button" className="button secondary" onClick={result.reload}>{tr('Retry', 'ព្យាយាមម្ដងទៀត')}</button></>
          : !shown ? <LoadingGrid count={8} />
          : shown.results.length ? <ProductGrid items={shown.results} busy={!result.data} />
          : <Empty>{params.get('q') ? tr(`No products match “${params.get('q')}”`, `គ្មានផលិតផលត្រូវនឹង “${params.get('q')}”`) : tr('No products match these filters.', 'គ្មានផលិតផលត្រូវនឹងតម្រងទាំងនេះទេ។')}
            {' '}{filters.length > 0 || params.get('q') ? <span className="button-row"><button type="button" className="button secondary" onClick={() => setParams(new URLSearchParams())}>{tr('Clear search and filters', 'លុបការស្វែងរក និងតម្រង')}</button></span> : null}</Empty>}
        {shown && <Pagination page={pageNumber} pages={pages} params={params} />}
      </section>
    </div>
    <FilterDrawer open={drawer} close={closeDrawer} count={count} clear={clear}>{fields}</FilterDrawer>
  </div>;
}

function Unavailable({ what }: { what: string }) {
  const { tr } = useStore();
  return <section className="wrap page"><PageTitle>{what}</PageTitle><Empty to="/shop" action={tr('Back to shop', 'ត្រឡប់ទៅហាង')}>{tr('This page is unavailable.', 'ទំព័រនេះមិនមានទេ។')}</Empty></section>;
}

export function BrandShop() {
  const { slug = '' } = useParams();
  const { tr } = useStore();
  const metadata = useCatalogMetadata();
  const brand = metadata.data?.brands.find((entry) => entry.slug === slug);
  if (metadata.data && !brand) return <Unavailable what={tr('Brand not found', 'រកមិនឃើញម៉ាក')} />;
  return <Shop key={slug} fixed={{ brand: slug }} title={brand?.name ?? tr('Brand', 'ម៉ាក')}
    intro={brand ? tr(`${brand.name} phones and accessories, with price, availability and warranty on every product.`, `ទូរសព្ទ និងគ្រឿងបន្ថែម ${brand.name} មានតម្លៃ ស្តុក និងការធានាលើផលិតផលនីមួយៗ។`) : undefined} />;
}

export function CategoryShop() {
  const { slug = '' } = useParams();
  const { tr, lang } = useStore();
  const metadata = useCatalogMetadata();
  const category = metadata.data?.categories.find((entry) => entry.slug === slug);
  if (metadata.data && !category) return <Unavailable what={tr('Category not found', 'រកមិនឃើញប្រភេទ')} />;
  const name = category ? lang === 'km' && category.name_km || category.name : tr('Category', 'ប្រភេទ');
  return <Shop key={slug} fixed={{ category: slug }} title={name}
    intro={category ? tr(`Browse ${category.name.toLowerCase()} by brand, condition, storage and price.`, `មើល${name} តាមម៉ាក សភាព ទំហំផ្ទុក និងតម្លៃ។`) : undefined} />;
}
