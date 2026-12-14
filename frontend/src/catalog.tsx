import { useEffect, useState, type PointerEvent } from 'react';
import { ArrowRight, ChevronRight, CreditCard, Heart, PackageCheck, Scale, Search, ShieldCheck, ShoppingBag, Smartphone, Truck, X } from 'lucide-react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { amount, api, label, listAll, productImage, rows, statusName, type Product, type SpecDefinition } from './api';
import { useStore } from './store';
import { CurrencyPreference, Empty, ErrorBox, Field, LoadingGrid, PageTitle, TableScroll, usePageTitle } from './ui';

const isAccessory = (product: Product) => /accessor|audio|charg/i.test(label(product.category));
const names = (values: string[]) => [...new Set(values.filter(Boolean))].sort();
const productTitle = (product: Product, lang: string) => lang === 'km' && product.title_km || product.name;
const productLink = (product: Product) => '/products/' + product.slug;
const minPrice = (product: Product) => Math.min(...product.variants.map((variant) => Number(variant.price)));
type SpecValue = string | number | boolean | null | undefined;
let specDefinitions: Promise<SpecDefinition[]> | undefined;

/** Spec labels, units and order from the catalog's definitions (loaded once per page load). */
function useSpecDefinitions() {
  const [definitions, setDefinitions] = useState<SpecDefinition[]>([]);
  useEffect(() => {
    specDefinitions ??= api<{ specifications?: SpecDefinition[] }>('catalog/metadata/')
      .then((data) => data.specifications || [])
      .catch(() => { specDefinitions = undefined; return []; });
    let live = true;
    void specDefinitions.then((list) => { if (live) setDefinitions(list); });
    return () => { live = false; };
  }, []);
  return definitions;
}

/** Keys in definition order; keys without a definition follow, so nothing entered is hidden. */
function specKeys(definitions: SpecDefinition[], keys: string[]) {
  const known = definitions.map((definition) => definition.key).filter((key) => keys.includes(key));
  return [...known, ...names(keys.filter((key) => !known.includes(key)))];
}

function useSpecText() {
  const { tr, lang } = useStore();
  const definitions = useSpecDefinitions();
  const find = (key: string) => definitions.find((definition) => definition.key === key);
  const name = (key: string) => {
    const definition = find(key);
    return definition ? (lang === 'km' && definition.label_km ? definition.label_km : definition.label) : key.replaceAll('_', ' ');
  };
  // null (not stated by the maker) and a missing value both read as unknown, never as a default.
  const value = (key: string, raw: SpecValue) => {
    if (raw === null || raw === undefined || raw === '') return tr('Unknown', 'មិនស្គាល់');
    if (typeof raw === 'boolean') return raw ? tr('Yes', 'បាទ/ចាស') : tr('No', 'ទេ');
    const unit = find(key)?.unit;
    return unit ? `${raw} ${unit}` : String(raw);
  };
  return { definitions, name, value };
}

type UsedUnit = { id: number; condition_grade: string; battery_health: number | null; images: string[]; warranty_months: number; warranty_terms: string };

/** Moves the card's glow to follow a mouse pointer (premium.css reads --mx and --my). */
function spotlight(event: PointerEvent<HTMLElement>) {
  if (event.pointerType !== 'mouse') return;
  const card = event.currentTarget;
  const box = card.getBoundingClientRect();
  card.style.setProperty('--mx', Math.round(event.clientX - box.left) + 'px');
  card.style.setProperty('--my', Math.round(event.clientY - box.top) + 'px');
}

/** Shifts the hero photo a few pixels against the mouse. CSS ignores it when reduced motion is on. */
function parallax(event: PointerEvent<HTMLElement>) {
  if (event.pointerType !== 'mouse') return;
  const hero = event.currentTarget;
  const box = hero.getBoundingClientRect();
  const x = (event.clientX - box.left) / box.width - .5;
  const y = (event.clientY - box.top) / box.height - .5;
  hero.style.setProperty('--px', (x * -18).toFixed(1) + 'px');
  hero.style.setProperty('--py', (y * -12).toFixed(1) + 'px');
}

export function ProductCard({ product }: { product: Product }) {
  const { add, lang, tr, wishlist, toggleWishlist, compare, toggleCompare, catalogAmount } = useStore();
  const cheapest = [...product.variants].sort((a, b) => Number(a.price) - Number(b.price));
  const variant = cheapest.find((item) => item.available > 0) || cheapest[0];
  const title = productTitle(product, lang);
  return <article className="product-card" onPointerMove={spotlight}>
    <div className="product-art">
      <img src={productImage(product)} alt="" width="720" height="720" loading="lazy" />
      <button type="button" className="icon-button favorite" aria-label={tr('Save ', 'រក្សាទុក ') + title} aria-pressed={wishlist.includes(product.id)} onClick={() => toggleWishlist(product.id)}><Heart size={18} fill={wishlist.includes(product.id) ? 'currentColor' : 'none'} /></button>
    </div>
    <div className="product-details">
      <span className="product-brand">{label(product.brand)}</span>
      <h3><Link to={productLink(product)}>{title}</Link></h3>
      <p className="product-variant">{[variant?.storage, variant?.color,
        variant?.condition === 'USED' ? tr('Pre-owned', 'មួយទឹក') : variant?.condition === 'NEW' ? tr('New', 'ថ្មី') : undefined,
        !variant?.available ? tr('Out of stock', 'អស់ពីស្តុក') : undefined,
      ].filter(Boolean).filter((part) => part !== '-').join(' · ')}</p>
      <div className="product-bottom">
        <strong>{variant ? catalogAmount(variant.price, variant.currency) : '—'}</strong>
        <div>
          {!isAccessory(product) && <button type="button" className="icon-button compare-button" aria-label={tr('Compare ', 'ប្រៀបធៀប ') + title} aria-pressed={compare.includes(product.id)} onClick={() => toggleCompare(product.id)}><Scale size={18} /></button>}
          {variant?.condition === 'USED' && variant.available > 0
            ? <Link to={productLink(product)} className="icon-button add-button" aria-label={tr('Choose a device: ', 'ជ្រើសឧបករណ៍៖ ') + title}><ShoppingBag size={18} /></Link>
            : <button type="button" className="icon-button add-button" title={variant?.available > 0 ? undefined : tr('Out of stock', 'អស់ពីស្តុក')} aria-label={tr('Add to bag: ', 'បន្ថែមទៅកន្ត្រក៖ ') + title} disabled={!variant?.available} onClick={() => add(product, variant)}><ShoppingBag size={18} /></button>}
        </div>
      </div>
    </div>
  </article>;
}

function Products({ items }: { items: Product[] }) {
  return <div className="product-grid">{items.map((product) => <ProductCard product={product} key={product.id} />)}</div>;
}

export function Home() {
  const { products, loading, catalogError, refresh, tr } = useStore();
  usePageTitle(tr('Smartphones & accessories', 'ទូរសព្ទ និងគ្រឿងបន្ថែម'));
  const [bestSellers, setBestSellers] = useState<Product[]>([]);
  useEffect(() => {
    api<Product[] | { results: Product[] }>('catalog/products/?ordering=best_sellers').then((data) => setBestSellers(rows(data).slice(0, 4))).catch(() => setBestSellers([]));
  }, []);
  const phones = products.filter((product) => !isAccessory(product));
  const featured = products.filter((product) => product.feature);
  const heroProduct = phones[0];
  const brands = names(phones.map((product) => label(product.brand)));
  const accessories = products.filter(isAccessory);
  return <>
    <section className="hero" aria-labelledby="hero-title" onPointerMove={parallax}>
      <img className="hero-image" src="/images/hero.webp" alt="" width="1800" height="1012" fetchPriority="high" />
      <div className="wrap hero-content">
        <div className="hero-copy">
          <p className="eyebrow"><span />{tr('Smartphones & accessories', 'ទូរសព្ទ និងគ្រឿងបន្ថែម')}</p>
          <h1 id="hero-title" tabIndex={-1}>{tr('Find your next', 'ស្វែងរកទូរសព្ទ')}<br /><em>{tr('smartphone.', 'បន្ទាប់របស់អ្នក។')}</em></h1>
          <p className="hero-description">{tr('Shop flagship phones, quality pre-owned devices, and accessories. Order online for delivery or store pickup.', 'ទិញទូរសព្ទកំពូល ទូរសព្ទមួយទឹកមានគុណភាព និងគ្រឿងបន្ថែម។ បញ្ជាទិញតាមអ៊ីនធឺណិត ដើម្បីដឹកជញ្ជូន ឬមកយកនៅហាង។')}</p>
          <div className="hero-actions">
            <Link className="button primary" to="/shop">{tr('Explore the shop', 'ចូលមើលហាង')}<ArrowRight size={18} /></Link>
            <Link className="button hero-secondary" to={heroProduct ? productLink(heroProduct) : '/compare'}>{heroProduct ? tr('View featured phone', 'មើលទូរសព្ទពិសេស') : tr('Compare phones', 'ប្រៀបធៀបទូរសព្ទ')}</Link>
          </div>
        </div>
      </div>
    </section>
    <div className="service-strip">
      <div className="wrap service-grid">
        <div><ShieldCheck aria-hidden size={24} /><span>{tr('Device warranty', 'ធានាឧបករណ៍')}</span></div>
        <div><Truck aria-hidden size={24} /><span>{tr('Delivery in Cambodia', 'ដឹកជញ្ជូននៅកម្ពុជា')}</span></div>
        <div><CreditCard aria-hidden size={24} /><span>{tr('Pay on delivery', 'បង់ប្រាក់ពេលដឹកដល់')}</span></div>
        <div><PackageCheck aria-hidden size={24} /><span>{tr('Store pickup', 'ទទួលនៅហាង')}</span></div>
      </div>
    </div>
    <div className="wrap home-sections">
      <section>
        <div className="section-title"><h2>{tr('Featured products', 'ផលិតផលពិសេស')}</h2><Link className="subtle-link" to="/shop">{tr('View all products', 'មើលផលិតផលទាំងអស់')}<ArrowRight size={17} /></Link></div>
        {catalogError ? <><ErrorBox>{catalogError}</ErrorBox><button type="button" className="button secondary" onClick={() => void refresh()}>{tr('Retry', 'ព្យាយាមម្ដងទៀត')}</button></> : loading ? <LoadingGrid /> : <Products items={(featured.length ? featured : phones).slice(0, 4)} />}
        {!loading && !catalogError && !products.length && <Empty>{tr('No products are available yet.', 'មិនទាន់មានផលិតផលទេ។')}</Empty>}
      </section>
      {brands.length > 0 && <section className="brands-panel"><h2>{tr('Shop by brand', 'ទិញតាមម៉ាក')}</h2><div className="brand-list">{brands.map((brand) => <Link key={brand} to={'/shop?brand=' + encodeURIComponent(brand)}>{brand}<ChevronRight size={20} /></Link>)}</div></section>}
      {bestSellers.length > 0 && <section><div className="section-title"><h2>{tr('Best sellers', 'ទំនិញលក់ដាច់')}</h2></div><Products items={bestSellers} /></section>}
      <section>
        <div className="section-title"><h2>{tr('Shop by category', 'ទិញតាមប្រភេទ')}</h2></div>
        <div className="category-grid">
          <Link className="category-card" to="/shop?category=smartphones" onPointerMove={spotlight}><img src="/images/samsung.webp" loading="lazy" alt="" width="1000" height="1000" /><span>{tr('Smartphones', 'ទូរសព្ទ')}<ArrowRight size={22} /></span></Link>
          <Link className="category-card" to="/shop?category=accessories" onPointerMove={spotlight}><img src="/images/earbuds.webp" loading="lazy" alt="" width="720" height="720" /><span>{tr('Accessories', 'គ្រឿងបន្ថែម')}<ArrowRight size={22} /></span></Link>
          <Link className="category-card" to="/shop?condition=USED" onPointerMove={spotlight}><img src="/images/pixel.webp" loading="lazy" alt="" width="1000" height="1000" /><span>{tr('Pre-owned phones', 'ទូរសព្ទមួយទឹក')}<ArrowRight size={22} /></span></Link>
        </div>
      </section>
      {accessories.length > 0 && <section><div className="section-title"><h2>{tr('Accessories', 'គ្រឿងបន្ថែម')}</h2><Link className="subtle-link" to="/shop?category=accessories">{tr('Shop accessories', 'ទិញគ្រឿងបន្ថែម')}<ArrowRight size={17} /></Link></div><Products items={accessories.slice(0, 4)} /></section>}
    </div>
  </>;
}

export function Shop() {
  const { products, loading, catalogError, refresh, tr } = useStore();
  const [params, setParams] = useSearchParams();
  const query = params.get('q') || '';
  const category = params.get('category') || '';
  const brand = params.get('brand') || '';
  const condition = params.get('condition') || '';
  const max = params.get('max') || '';
  const sort = params.get('sort') || '';
  const perPage = 12;
  const filtered = products.filter((product) => {
    if (category && (category === 'accessories') !== isAccessory(product)) return false;
    if (brand && label(product.brand) !== brand) return false;
    if (condition && !product.variants.some((variant) => variant.condition.toUpperCase().includes(condition.toUpperCase()))) return false;
    if (max && minPrice(product) > Number(max)) return false;
    const searchable = [product.name, product.title_km, label(product.brand), product.description,
      JSON.stringify(product.specifications || product.specs || {}), ...product.variants.flatMap((variant) => [variant.sku, variant.storage, variant.ram, variant.color])].join(' ').toLowerCase();
    return query.trim().toLowerCase().split(/\s+/).every((part) => searchable.includes(part));
  });
  if (sort === 'low') filtered.sort((a, b) => minPrice(a) - minPrice(b));
  if (sort === 'high') filtered.sort((a, b) => minPrice(b) - minPrice(a));
  if (sort === 'name') filtered.sort((a, b) => a.name.localeCompare(b.name));
  const pages = Math.max(1, Math.ceil(filtered.length / perPage));
  const page = Math.max(1, Math.min(Number(params.get('page')) || 1, pages));
  function filter(key: string, value: string) {
    const next = new URLSearchParams(params);
    if (key !== 'page') next.delete('page');
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: key === 'q' || key === 'max' });
  }
  return <div className="wrap page">
    <PageTitle actions={<CurrencyPreference />}>{tr('Shop', 'ហាង')}</PageTitle>
    <div className="filters">
      <Field label={tr('Search', 'ស្វែងរក')} className="search-filter"><span className="input-icon"><Search size={18} /><input type="search" placeholder={tr('Brand, model, specification…', 'ម៉ាក ម៉ូដែល លក្ខណៈបច្ចេកទេស…')} value={query} onChange={(event) => filter('q', event.target.value)} /></span></Field>
      <Field label={tr('Category', 'ប្រភេទ')}><select value={category} onChange={(event) => filter('category', event.target.value)}><option value="">{tr('All categories', 'គ្រប់ប្រភេទ')}</option><option value="smartphones">{tr('Smartphones', 'ទូរសព្ទ')}</option><option value="accessories">{tr('Accessories', 'គ្រឿងបន្ថែម')}</option></select></Field>
      <Field label={tr('Brand', 'ម៉ាក')}><select value={brand} onChange={(event) => filter('brand', event.target.value)}><option value="">{tr('All brands', 'ម៉ាកទាំងអស់')}</option>{names(products.map((product) => label(product.brand))).map((brandName) => <option key={brandName}>{brandName}</option>)}</select></Field>
      <Field label={tr('Condition', 'សភាព')}><select value={condition} onChange={(event) => filter('condition', event.target.value)}><option value="">{tr('All conditions', 'សភាពទាំងអស់')}</option>{names(products.flatMap((product) => product.variants.map((variant) => variant.condition))).map((value) => <option key={value} value={value}>{statusName(value)}</option>)}</select></Field>
      <Field label={tr('Max price (USD)', 'តម្លៃអតិបរមា (USD)')}><input type="number" min="0" value={max} placeholder="—" onChange={(event) => filter('max', event.target.value)} /></Field>
      <Field label={tr('Sort by', 'តម្រៀបតាម')}><select value={sort} onChange={(event) => filter('sort', event.target.value)}><option value="">{tr('Recommended', 'បានណែនាំ')}</option><option value="low">{tr('Price: low to high', 'តម្លៃ៖ ទាបទៅខ្ពស់')}</option><option value="high">{tr('Price: high to low', 'តម្លៃ៖ ខ្ពស់ទៅទាប')}</option><option value="name">{tr('Name', 'ឈ្មោះ')}</option></select></Field>
    </div>
    {catalogError ? <><ErrorBox>{catalogError}</ErrorBox><button className="button secondary" onClick={() => void refresh()}>{tr('Retry', 'ព្យាយាមម្ដងទៀត')}</button></> : loading ? <LoadingGrid /> : <>
      <p className="result-count" aria-live="polite">{filtered.length} {tr(filtered.length === 1 ? 'product' : 'products', 'ផលិតផល')}{params.size > 0 && <button className="plain-button" onClick={() => setParams({})}>{tr('Clear filters', 'លុបតម្រង')}</button>}</p>
      {filtered.length ? <Products items={filtered.slice((page - 1) * perPage, page * perPage)} /> : <Empty>{tr('No products match those filters.', 'គ្មានផលិតផលត្រូវនឹងតម្រងនេះទេ។')}</Empty>}
      {pages > 1 && <nav aria-label={tr('Product pages', 'ទំព័រផលិតផល')} className="pagination">{Array.from({ length: pages }, (_, index) => <button className={'button ' + (page === index + 1 ? 'primary' : 'secondary')} type="button" key={index} aria-current={page === index + 1 ? 'page' : undefined} onClick={() => filter('page', String(index + 1))}>{index + 1}</button>)}</nav>}
    </>}
  </div>;
}

export function ProductDetail() {
  const { slug } = useParams();
  const { products, loading, catalogError, lang, tr, add, wishlist, toggleWishlist, compare, toggleCompare, currency, catalogAmount } = useStore();
  const product = products.find((item) => item.slug === slug);
  const title = product ? productTitle(product, lang) : tr('Product details', 'ព័ត៌មានផលិតផល');
  usePageTitle(title);
  const specText = useSpecText();
  const [selected, select] = useState<number>();
  const [photo, setPhoto] = useState(0);
  const [units, setUnits] = useState<UsedUnit[]>([]);
  const [device, setDevice] = useState<number>();
  const [unitError, setUnitError] = useState('');
  const variant = product?.variants.find((item) => item.id === selected) || product?.variants.find((item) => item.available > 0) || product?.variants[0];
  const requiredUnit = variant?.condition === 'USED' && !!variant.track_serial;
  useEffect(() => {
    setUnits([]); setDevice(undefined); setUnitError(''); setPhoto(0);
    if (!requiredUnit || !variant?.id) return;
    let active = true;
    listAll<UsedUnit>('catalog/variants/' + variant.id + '/units/').then((data) => {
      if (active) { setUnits(data); setDevice(data[0]?.id); }
    }).catch((error) => { if (active) setUnitError(error.message); });
    return () => { active = false; };
  }, [requiredUnit, variant?.id]);
  if (loading && !product) return <section className="wrap page"><LoadingGrid /></section>;
  if (catalogError && !product) return <section className="wrap page"><PageTitle>{title}</PageTitle><ErrorBox>{catalogError}</ErrorBox></section>;
  if (!product) return <section className="wrap page"><PageTitle>{title}</PageTitle><Empty to="/shop" action={tr('Back to shop', 'ត្រឡប់ទៅហាង')}>{tr('This product is unavailable.', 'ផលិតផលនេះមិនមានទេ។')}</Empty></section>;
  const selectedUnit = units.find((unit) => unit.id === device);
  const photos = [...new Set([...(selectedUnit?.images || []), productImage(product), ...(product.images || []).map((item) => typeof item === 'string' ? item : item.image_url || item.url || '')].filter(Boolean))];
  // Blank used-device fields read as unknown, never as a default (AT-BR07-3).
  const unitSummary = (unit: UsedUnit) => [
    tr('Device ', 'ឧបករណ៍ ') + unit.id,
    unit.condition_grade ? tr('Grade ', 'ចំណាត់ថ្នាក់ ') + unit.condition_grade : tr('Grade unknown', 'ចំណាត់ថ្នាក់មិនស្គាល់'),
    unit.battery_health == null ? tr('Battery health unknown', 'សុខភាពថ្មមិនស្គាល់') : tr('Battery ', 'ថ្ម ') + unit.battery_health + '%',
  ].join(' · ');
  const compatible = products.filter((item) => product.compatible_products?.includes(item.slug));
  const specValues = (product.specifications || product.specs || {}) as Record<string, SpecValue>;
  const specs = specKeys(specText.definitions, Object.keys(specValues));
  return <section className="wrap page">
    <nav className="breadcrumbs" aria-label={tr('Breadcrumb', 'ផ្លូវទំព័រ')}><Link to="/">{tr('Home', 'ទំព័រដើម')}</Link><ChevronRight size={14} /><Link to="/shop">{tr('Shop', 'ហាង')}</Link><ChevronRight size={14} /><span aria-current="page">{title}</span></nav>
    <div className="detail-grid">
      <div>
        <div className="detail-image"><img key={photos[photo] || photos[0]} src={photos[photo] || photos[0]} alt={title} width="720" height="720" /></div>
        {photos.length > 1 && <div className="gallery">{photos.map((src, index) => <button type="button" key={src} aria-pressed={photo === index} aria-label={tr('Image ', 'រូបភាព ') + (index + 1)} onClick={() => setPhoto(index)}><img src={src} alt="" width="72" height="72" /></button>)}</div>}
      </div>
      <div className="detail-info">
        <span className="product-brand">{label(product.brand)}</span><h1 tabIndex={-1}>{title}</h1>
        <p className="detail-description">{lang === 'km' && product.description_km || product.description}</p>
        {variant && <>
          <div className="price-line" role="status" aria-atomic="true"><strong>{catalogAmount(variant.price, variant.currency)}</strong><span className={variant.available ? 'stock in-stock' : 'stock'}>{variant.available ? tr('In stock', 'មានក្នុងស្តុក') : tr('Out of stock', 'អស់ពីស្តុក')}</span></div>
          {currency !== 'actual' && currency !== (variant.currency || 'USD') && <p className="muted">{tr('Checkout price', 'តម្លៃនៅពេលបញ្ជាទិញ')} {amount(variant.price, variant.currency, lang)}</p>}
          <Field label={tr('Choose a variant', 'ជ្រើសរើសប្រភេទរង')}><select value={variant.id} onChange={(event) => select(Number(event.target.value))}>{product.variants.map((item) => <option key={item.id} value={item.id}>{[item.color, item.storage, statusName(item.condition), item.sku].filter(Boolean).join(' · ')}</option>)}</select></Field>
          {requiredUnit && <><ErrorBox>{unitError}</ErrorBox><Field label={tr('Choose a specific device', 'ជ្រើសឧបករណ៍ជាក់លាក់')}><select value={device ?? ''} disabled={!units.length} onChange={(event) => { setDevice(Number(event.target.value)); setPhoto(0); }}>{!units.length && <option value="">{tr('No available devices', 'គ្មានឧបករណ៍ដែលមានស្តុក')}</option>}{units.map((unit) => <option key={unit.id} value={unit.id}>{unitSummary(unit)}</option>)}</select></Field></>}
          <div className="detail-actions">
            <button type="button" className="button primary" disabled={!variant.available || (requiredUnit && !selectedUnit)} onClick={() => add(product, variant, requiredUnit ? selectedUnit?.id : undefined)}><ShoppingBag size={20} />{tr('Add to bag', 'បន្ថែមទៅកន្ត្រក')}</button>
            <button type="button" className="icon-button bordered" aria-label={tr('Save to wishlist', 'រក្សាទុកក្នុងបញ្ជី')} aria-pressed={wishlist.includes(product.id)} onClick={() => toggleWishlist(product.id)}><Heart size={21} fill={wishlist.includes(product.id) ? 'currentColor' : 'none'} /></button>
            {!isAccessory(product) && <button type="button" className="icon-button bordered" aria-label={tr('Add to comparison', 'បន្ថែមទៅការប្រៀបធៀប')} aria-pressed={compare.includes(product.id)} onClick={() => toggleCompare(product.id)}><Scale size={21} /></button>}
          </div>
          {!!(selectedUnit?.warranty_months ?? variant.warranty_months) && <p className="inline-info"><ShieldCheck size={20} />{selectedUnit?.warranty_months ?? variant.warranty_months} {tr('month warranty', 'ខែ ធានា')}</p>}
          {(selectedUnit?.warranty_terms || variant.warranty_terms) && <p className="muted">{selectedUnit?.warranty_terms || variant.warranty_terms}</p>}
        </>}
        {specs.length > 0 && <section className="specs"><h2>{tr('Specifications', 'លក្ខណៈបច្ចេកទេស')}</h2><dl>{specs.map((key) => <div key={key}><dt>{specText.name(key)}</dt><dd className={specValues[key] == null ? 'unknown' : undefined}>{specText.value(key, specValues[key])}</dd></div>)}</dl></section>}
      </div>
    </div>
    {compatible.length > 0 && <section className="separated"><div className="section-title"><h2>{tr('Compatible accessories', 'គ្រឿងបន្ថែមដែលត្រូវគ្នា')}</h2></div><Products items={compatible} /></section>}
  </section>;
}

export function Wishlist() {
  const { wishlist, products, loading, catalogError, tr } = useStore();
  const saved = products.filter((product) => wishlist.includes(product.id));
  return <section className="wrap page"><PageTitle>{tr('Wishlist', 'បញ្ជីចំណូលចិត្ត')}</PageTitle>
    {catalogError ? <ErrorBox>{catalogError}</ErrorBox> : loading ? <LoadingGrid /> : saved.length ? <Products items={saved} /> : <Empty to="/shop" action={tr('Explore the shop', 'ចូលមើលហាង')}>{tr('Save products to find them here later.', 'រក្សាទុកផលិតផលដើម្បីមើលនៅទីនេះពេលក្រោយ។')}</Empty>}
  </section>;
}

export function Compare() {
  const { products, compare, toggleCompare, lang, tr, loading, catalogError, catalogAmount } = useStore();
  const compared = compare.flatMap((id) => products.find((product) => product.id === id) || []);
  const specText = useSpecText();
  const [onlyDifferences, setOnlyDifferences] = useState(false);
  const values = (product: Product) => (product.specifications || product.specs || {}) as Record<string, SpecValue>;
  const differs = (key: string) => new Set(compared.map((product) => specText.value(key, values(product)[key]))).size > 1;
  const allSpecs = specKeys(specText.definitions, compared.flatMap((product) => Object.keys(values(product))));
  const specs = onlyDifferences ? allSpecs.filter(differs) : allSpecs;
  return <section className="wrap page"><PageTitle detail={tr('Select two or three phones to compare their specifications.', 'ជ្រើសទូរសព្ទពីរ ឬបីដើម្បីប្រៀបធៀបលក្ខណៈបច្ចេកទេស។')}>{tr('Compare phones', 'ប្រៀបធៀបទូរសព្ទ')}</PageTitle>
    {catalogError ? <ErrorBox>{catalogError}</ErrorBox> : loading ? <LoadingGrid /> : !compared.length ? <Empty to="/shop?category=smartphones" action={tr('Browse phones', 'មើលទូរសព្ទ')}><Smartphone size={24} />{tr('No phones selected.', 'មិនទាន់បានជ្រើសទូរសព្ទ។')}</Empty> :
      <TableScroll className="comparison" label={tr('Phone comparison table', 'តារាងប្រៀបធៀបទូរសព្ទ')}><table>
        <thead><tr><th scope="col">{tr('Phone', 'ទូរសព្ទ')}</th>{compared.map((product) => <th key={product.id} scope="col"><button className="icon-button" type="button" aria-label={tr('Remove ', 'លុប ') + product.name} onClick={() => toggleCompare(product.id)}><X size={18} /></button><Link to={productLink(product)}><img src={productImage(product)} width="150" height="150" alt="" />{productTitle(product, lang)}</Link></th>)}</tr></thead>
        <tbody><tr><th scope="row">{tr('Starting price', 'តម្លៃចាប់ពី')}</th>{compared.map((product) => <td key={product.id}>{product.variants.length ? catalogAmount(minPrice(product), product.variants[0].currency) : '—'}</td>)}</tr>
          {specs.map((spec) => <tr key={spec} className={compared.length > 1 && differs(spec) ? 'differs' : undefined}>
            <th scope="row">{specText.name(spec)}{compared.length > 1 && differs(spec) && <span className="differs-tag">{tr('Differs', 'ខុសគ្នា')}</span>}</th>
            {compared.map((product) => <td key={product.id} className={values(product)[spec] == null ? 'unknown' : undefined}>{specText.value(spec, values(product)[spec])}</td>)}</tr>)}</tbody>
      </table></TableScroll>}
    {compared.length > 1 && <label className="check-field"><input type="checkbox" checked={onlyDifferences} onChange={(event) => setOnlyDifferences(event.target.checked)} />{tr('Show only differences', 'បង្ហាញតែភាពខុសគ្នា')}</label>}
    {compared.length > 0 && compared.length < 3 && <Link className="button secondary" to="/shop?category=smartphones">{tr('Add a phone', 'បន្ថែមទូរសព្ទ')}<ArrowRight size={18} /></Link>}
  </section>;
}
