import { useEffect, useMemo, useState, type PointerEvent, type ReactNode } from 'react';
import { ArrowRight, Heart, LifeBuoy, PackageCheck, Scale, ShieldCheck, ShoppingBag, Smartphone, Truck, X } from 'lucide-react';
import { Link } from 'react-router-dom';
import { label, productImage, type Product, type Variant } from './api';
import { imageSet, PLACEHOLDER_IMAGE, useCatalog, useCatalogMetadata, type ProductPage } from './catalog-data';
import { useStore } from './store';
import { CurrencyPreference, Empty, ErrorBox, LoadingGrid, PageTitle, TableScroll, usePageMeta, usePageTitle } from './ui';

export const isAccessory = (product: Product) => /accessor|audio|charg|case|cable/i.test(label(product.category) + ' ' + (product.category_slug ?? ''));
const names = (values: string[]) => [...new Set(values.filter(Boolean))].sort();
export const productTitle = (product: Product, lang: string) => lang === 'km' && product.title_km || product.name;
export const productLink = (product: Product) => '/products/' + product.slug;
const minPrice = (product: Product) => Math.min(...product.variants.map((variant) => Number(variant.price)));
export type SpecValue = string | number | boolean | null | undefined;
type Translate = (en: string, km: string) => string;

export function conditionName(condition: string | undefined, tr: Translate) {
  return condition === 'USED' ? tr('Pre-owned', 'មួយទឹក') : condition === 'NEW' ? tr('New', 'ថ្មី') : undefined;
}

/** Keys in definition order; keys without a definition follow, so nothing entered is hidden. */
export function specKeys(definitions: { key: string }[], keys: string[]) {
  const known = definitions.map((definition) => definition.key).filter((key) => keys.includes(key));
  return [...known, ...names(keys.filter((key) => !known.includes(key)))];
}

/** Spec labels, units and order from the catalog's definitions. */
export function useSpecText() {
  const { tr, lang } = useStore();
  const definitions = useCatalogMetadata().data?.specifications ?? [];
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

/** Moves the card's glow to follow a mouse pointer (premium.css reads --mx and --my). */
export function spotlight(event: PointerEvent<HTMLElement>) {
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

/** A product photo with right-sized copies where they exist, and a labelled placeholder if it fails to load. */
export function ProductImage({ product, src, alt = '', sizes, eager = false, width = 720, height = 720, className }: {
  product: Product; src?: string; alt?: string; sizes?: string; eager?: boolean; width?: number; height?: number; className?: string;
}) {
  const { tr } = useStore();
  const original = src || productImage(product);
  const [failed, setFailed] = useState('');
  const broken = failed === original;
  return <img className={className} src={broken ? PLACEHOLDER_IMAGE : original} srcSet={broken ? undefined : imageSet(original)} sizes={sizes}
    alt={broken && alt ? tr('Placeholder: image unavailable', 'រូបភាពជំនួស៖ មិនមានរូបភាព') : alt} width={width} height={height}
    loading={eager ? 'eager' : 'lazy'} decoding="async" onError={() => setFailed(original)} />;
}

const cardSizes = '(max-width: 620px) 48vw, (max-width: 850px) 32vw, 300px';

/** The variant a card shows: the cheapest one available now, else the cheapest. */
export function cardVariant(product: Product): Variant | undefined {
  const byPrice = [...product.variants].sort((a, b) => Number(a.price) - Number(b.price));
  return byPrice.find((item) => item.available > 0) || byPrice[0];
}

export function ProductCard({ product, note }: { product: Product; note?: ReactNode }) {
  const { add, lang, tr, wishlist, toggleWishlist, compare, toggleCompare, catalogAmount } = useStore();
  const variant = cardVariant(product);
  const available = !!variant && variant.available > 0;
  const title = productTitle(product, lang);
  const saved = wishlist.includes(product.id);
  const options = [variant?.storage, variant?.color, conditionName(variant?.condition, tr)].filter((part) => part && part !== '-');
  const severalPrices = new Set(product.variants.map((item) => Number(item.price))).size > 1;
  const needsDevice = variant?.condition === 'USED' && !!variant.track_serial;
  return <article className="product-card" onPointerMove={spotlight}>
    <div className="product-art">
      <ProductImage product={product} sizes={cardSizes} />
      <button type="button" className="icon-button favorite" aria-label={tr('Save to wishlist: ', 'រក្សាទុកក្នុងបញ្ជីចំណូលចិត្ត៖ ') + title} aria-pressed={saved} onClick={() => void toggleWishlist(product)}><Heart size={18} fill={saved ? 'currentColor' : 'none'} /></button>
    </div>
    <div className="product-details">
      <span className="product-brand">{label(product.brand)}</span>
      <h3><Link to={productLink(product)}>{title}</Link></h3>
      <p className="product-variant">{options.join(' · ')}</p>
      <p className={'availability ' + (available ? 'is-in' : 'is-out')}>{available ? tr('In stock', 'មានក្នុងស្តុក') : tr('Out of stock', 'អស់ពីស្តុក')}</p>
      {note}
      <div className="product-bottom">
        <strong>{variant ? <>{severalPrices && <small>{tr('From ', 'ចាប់ពី ')}</small>}{catalogAmount(variant.price, variant.currency)}</> : '—'}</strong>
        <div>
          {!isAccessory(product) && <button type="button" className="icon-button compare-button" aria-label={tr('Compare: ', 'ប្រៀបធៀប៖ ') + title} aria-pressed={compare.includes(product.id)} onClick={() => toggleCompare(product.id)}><Scale size={18} /></button>}
          {/* An unavailable product gets no bag button at all, never a buy action that cannot work. */}
          {available && (needsDevice
            ? <Link to={productLink(product)} className="icon-button add-button" aria-label={tr('Choose a device: ', 'ជ្រើសឧបករណ៍៖ ') + title}><ShoppingBag size={18} /></Link>
            : <button type="button" className="icon-button add-button" aria-label={tr('Add to bag: ', 'បន្ថែមទៅកន្ត្រក៖ ') + [title, ...options].join(', ')} onClick={() => add(product, variant!)}><ShoppingBag size={18} /></button>)}
        </div>
      </div>
    </div>
  </article>;
}

export function ProductGrid({ items, busy = false, label: name }: { items: Product[]; busy?: boolean; label?: string }) {
  return <div className={'product-grid' + (busy ? ' is-stale' : '')} aria-busy={busy || undefined} aria-label={name} role={name ? 'region' : undefined}>
    {items.map((product) => <ProductCard product={product} key={product.id} />)}
  </div>;
}

function Section({ title, link, children, note }: { title: string; link?: { to: string; text: string }; note?: string; children: ReactNode }) {
  return <section>
    <div className="section-title"><div><h2>{title}</h2>{note && <p className="section-note">{note}</p>}</div>{link && <Link className="subtle-link" to={link.to}>{link.text}<ArrowRight size={17} /></Link>}</div>
    {children}
  </section>;
}

function Retry({ error, reload }: { error: string; reload: () => void }) {
  const { tr } = useStore();
  return <><ErrorBox>{error}</ErrorBox><button type="button" className="button secondary" onClick={reload}>{tr('Retry', 'ព្យាយាមម្ដងទៀត')}</button></>;
}

export function Home() {
  const { tr, lang } = useStore();
  usePageTitle(tr('Smartphones & accessories', 'ទូរសព្ទ និងគ្រឿងបន្ថែម'));
  usePageMeta({ image: '/images/hero-1280.webp' });
  const metadata = useCatalogMetadata().data;
  const accessoryCategory = metadata?.categories.find((entry) => (entry.product_count ?? 0) > 0 && /accessor/i.test(entry.slug + ' ' + entry.name));
  const phoneCategory = metadata?.categories.find((entry) => (entry.product_count ?? 0) > 0 && /phone/i.test(entry.slug + ' ' + entry.name));
  // Best sellers come from completed orders only; with none, the slot shows what the owner marked as featured.
  const sellers = useCatalog<ProductPage>('catalog/products/?ordering=best_sellers&page_size=4');
  const featured = useCatalog<ProductPage>('catalog/products/?featured=true&ordering=-created_at&page_size=4');
  const newest = useCatalog<ProductPage>('catalog/products/?ordering=-created_at&page_size=4');
  const bestSellers = sellers.data?.results ?? [];
  const picks = bestSellers.length ? bestSellers : featured.data?.results ?? [];
  const heroProduct = featured.data?.results.find((product) => !isAccessory(product));
  const brands = (metadata?.brands ?? []).filter((entry) => (entry.product_count ?? 0) > 0);
  // Accessories the store has linked to the phones shown on this page, named by the phones they fit.
  const phones = [...picks, ...(newest.data?.results ?? [])].filter((product, index, list) => !isAccessory(product) && list.findIndex((item) => item.id === product.id) === index);
  const fitsPhones = new Map<string, string[]>();
  for (const phone of phones) for (const slug of phone.compatible_products ?? []) fitsPhones.set(slug, [...(fitsPhones.get(slug) ?? []), productTitle(phone, lang)]);
  const fittingSlugs = [...fitsPhones.keys()].sort().slice(0, 12);
  const accessories = useCatalog<ProductPage>(fittingSlugs.length ? 'catalog/products/?page_size=12&slugs=' + fittingSlugs.join(',') : null);
  const fitting = (accessories.data?.results ?? []).filter((product) => isAccessory(product) && fitsPhones.has(product.slug)).slice(0, 4);
  const fitsText = (slug: string) => {
    const list = fitsPhones.get(slug) ?? [];
    return list.length > 2 ? tr(`Fits ${list.slice(0, 2).join(', ')} and ${list.length - 2} more`, `ត្រូវនឹង ${list.slice(0, 2).join(', ')} និង ${list.length - 2} ទៀត`)
      : tr('Fits ' + list.join(' and '), 'ត្រូវនឹង ' + list.join(' និង '));
  };
  const hasUsed = metadata?.conditions?.includes('USED');
  // The "Pre-owned phones" tile covers every used variant, so a category named for pre-owned stock is not repeated.
  const usedCategory = (entry: { slug: string; name: string }) => /pre-?owned|used|second/i.test(entry.slug + ' ' + entry.name);
  const categoryName = (entry: { name: string; name_km?: string }) => lang === 'km' && entry.name_km || entry.name;
  return <>
    <section className="hero" aria-labelledby="hero-title" onPointerMove={parallax}>
      <img className="hero-image" src="/images/hero.webp" srcSet={imageSet('/images/hero.webp')} sizes="100vw" alt="" width="1800" height="1012" fetchPriority="high"
        onError={(event) => { event.currentTarget.hidden = true; }} />
      <div className="wrap hero-content">
        <div className="hero-copy">
          <p className="eyebrow"><span />{tr('Smartphones & accessories', 'ទូរសព្ទ និងគ្រឿងបន្ថែម')}</p>
          <h1 id="hero-title" tabIndex={-1}>{tr('Find your next', 'ស្វែងរកទូរសព្ទ')}<br /><em>{tr('smartphone.', 'បន្ទាប់របស់អ្នក។')}</em></h1>
          <p className="hero-description">{tr('Shop new and quality pre-owned phones and accessories, with warranty terms on every product. Order online for delivery or store pickup.', 'ទិញទូរសព្ទថ្មី ទូរសព្ទមួយទឹកមានគុណភាព និងគ្រឿងបន្ថែម ដែលមានលក្ខខណ្ឌធានាលើផលិតផលនីមួយៗ។ បញ្ជាទិញតាមអ៊ីនធឺណិត ដើម្បីដឹកជញ្ជូន ឬមកយកនៅហាង។')}</p>
          <div className="hero-actions">
            <Link className="button primary" to="/shop">{tr('Explore the shop', 'ចូលមើលហាង')}<ArrowRight size={18} /></Link>
            <Link className="button hero-secondary" to={heroProduct ? productLink(heroProduct) : '/compare'}>{heroProduct ? tr('View featured phone', 'មើលទូរសព្ទពិសេស') : tr('Compare phones', 'ប្រៀបធៀបទូរសព្ទ')}</Link>
          </div>
        </div>
      </div>
    </section>
    {/* Service messages only (owner decision, Phase 07): no promotions until the owner supplies them. */}
    <div className="service-strip">
      <ul className="wrap service-grid" aria-label={tr('Shopping with us', 'ការទិញជាមួយយើង')}>
        <li><ShieldCheck aria-hidden size={24} /><span>{tr('Warranty terms on every product', 'លក្ខខណ្ឌធានាលើផលិតផលនីមួយៗ')}</span></li>
        <li><PackageCheck aria-hidden size={24} /><span>{tr('Store pickup with a pickup code', 'មកយកនៅហាងដោយប្រើលេខកូដ')}</span></li>
        <li><Truck aria-hidden size={24} /><span>{tr('Delivery: area and fee confirmed at checkout', 'ដឹកជញ្ជូន៖ តំបន់ និងថ្លៃត្រូវបញ្ជាក់ពេលទូទាត់')}</span></li>
        <li><LifeBuoy aria-hidden size={24} /><Link to="/support">{tr('Help & policies', 'ជំនួយ និងគោលការណ៍')}</Link></li>
      </ul>
    </div>
    <div className="wrap home-sections">
      {brands.length > 0 && <nav className="brand-strip" aria-label={tr('Shop by brand', 'ទិញតាមម៉ាក')}>
        <h2>{tr('Shop by brand', 'ទិញតាមម៉ាក')}</h2>
        <ul>{brands.map((entry) => <li key={entry.slug}><Link to={'/brands/' + entry.slug}>{entry.name}<span>{entry.product_count}</span></Link></li>)}</ul>
      </nav>}
      {(sellers.error || featured.error) ? <Retry error={sellers.error || featured.error} reload={() => { sellers.reload(); featured.reload(); }} />
        : (!sellers.data || (!bestSellers.length && !featured.data)) ? <LoadingGrid />
        : picks.length > 0 && <Section title={bestSellers.length ? tr('Best sellers', 'ទំនិញលក់ដាច់') : tr('Featured', 'ផលិតផលពិសេស')}
          note={bestSellers.length ? tr('Based on completed orders.', 'ផ្អែកលើការបញ្ជាទិញដែលបានបញ្ចប់។') : tr('Chosen by the store.', 'ជ្រើសរើសដោយហាង។')}
          link={{ to: '/shop', text: tr('View all products', 'មើលផលិតផលទាំងអស់') }}><ProductGrid items={picks} /></Section>}
      <section aria-labelledby="bento-title">
        <div className="section-title"><h2 id="bento-title">{tr('Shop by category', 'ទិញតាមប្រភេទ')}</h2></div>
        <div className="bento">
          {phoneCategory && <Link className="category-card bento-large" to={'/categories/' + phoneCategory.slug} onPointerMove={spotlight}><img src="/images/samsung.webp" srcSet={imageSet('/images/samsung.webp')} sizes="(max-width: 620px) 100vw, 50vw" loading="lazy" alt="" width="1000" height="1000" /><span>{categoryName(phoneCategory)}<ArrowRight size={22} /></span></Link>}
          {accessoryCategory && <Link className="category-card" to={'/categories/' + accessoryCategory.slug} onPointerMove={spotlight}><img src="/images/earbuds.webp" srcSet={imageSet('/images/earbuds.webp')} sizes="(max-width: 620px) 50vw, 25vw" loading="lazy" alt="" width="720" height="720" /><span>{categoryName(accessoryCategory)}<ArrowRight size={22} /></span></Link>}
          {hasUsed && <Link className="category-card" to="/shop?condition=USED" onPointerMove={spotlight}><img src="/images/pixel.webp" srcSet={imageSet('/images/pixel.webp')} sizes="(max-width: 620px) 50vw, 25vw" loading="lazy" alt="" width="1000" height="1000" /><span>{tr('Pre-owned phones', 'ទូរសព្ទមួយទឹក')}<ArrowRight size={22} /></span></Link>}
          <Link className="bento-tile" to="/compare"><Scale size={26} aria-hidden="true" /><strong>{tr('Compare phones', 'ប្រៀបធៀបទូរសព្ទ')}</strong><span>{tr('Up to three side by side, with the differences marked.', 'រហូតដល់បីគ្រឿងទន្ទឹមគ្នា ដោយបង្ហាញភាពខុសគ្នា។')}</span></Link>
          {(metadata?.categories ?? []).filter((entry) => (entry.product_count ?? 0) > 0 && entry !== phoneCategory && entry !== accessoryCategory && !(hasUsed && usedCategory(entry))).map((entry) =>
            <Link key={entry.slug} className="bento-tile" to={'/categories/' + entry.slug}><Smartphone size={26} aria-hidden="true" /><strong>{categoryName(entry)}</strong><span>{entry.product_count} {tr(entry.product_count === 1 ? 'product' : 'products', 'ផលិតផល')}</span></Link>)}
        </div>
      </section>
      <Section title={tr('New arrivals', 'ទំនិញមកដល់ថ្មី')} link={{ to: '/shop?sort=newest', text: tr('Shop new arrivals', 'មើលទំនិញថ្មី') }}>
        {newest.error ? <Retry error={newest.error} reload={newest.reload} /> : !newest.data ? <LoadingGrid />
          : newest.data.results.length ? <ProductGrid items={newest.data.results} /> : <Empty>{tr('No products are available yet.', 'មិនទាន់មានផលិតផលទេ។')}</Empty>}
      </Section>
      {fitting.length > 0 && <Section title={tr('Accessories that fit', 'គ្រឿងបន្ថែមដែលត្រូវគ្នា')} note={tr('Only items the store has confirmed as compatible with the phones above.', 'មានតែទំនិញដែលហាងបានបញ្ជាក់ថាត្រូវនឹងទូរសព្ទខាងលើ។')} link={accessoryCategory && { to: '/categories/' + accessoryCategory.slug, text: tr('Shop accessories', 'ទិញគ្រឿងបន្ថែម') }}>
        <div className="product-grid">{fitting.map((product) => <ProductCard key={product.id} product={product} note={<p className="fits">{fitsText(product.slug)}</p>} />)}</div>
      </Section>}
      <section className="assurance" aria-labelledby="assurance-title">
        <h2 id="assurance-title">{tr('Before you buy', 'មុនពេលអ្នកទិញ')}</h2>
        <div className="assurance-grid">
          <div><ShieldCheck size={24} aria-hidden="true" /><h3>{tr('Warranty you can read first', 'ការធានាដែលអាចអានមុន')}</h3><p>{tr('Each product page shows its warranty length and terms before it goes in your bag.', 'ទំព័រផលិតផលនីមួយៗបង្ហាញរយៈពេល និងលក្ខខណ្ឌធានា មុនពេលដាក់ក្នុងកន្ត្រក។')}</p></div>
          <div><Smartphone size={24} aria-hidden="true" /><h3>{tr('Pre-owned, device by device', 'មួយទឹក តាមឧបករណ៍នីមួយៗ')}</h3><p>{tr('Pick the exact device. Its grade and battery health are shown, or marked unknown when not checked.', 'ជ្រើសឧបករណ៍ជាក់លាក់។ ចំណាត់ថ្នាក់ និងសុខភាពថ្មត្រូវបានបង្ហាញ ឬសម្គាល់ថាមិនស្គាល់ ពេលមិនបានពិនិត្យ។')}</p></div>
          <div><LifeBuoy size={24} aria-hidden="true" /><h3>{tr('Questions?', 'មានសំណួរ?')}</h3><p>{tr('Delivery, pickup, returns and privacy are explained in Help & policies.', 'ការដឹកជញ្ជូន ការមកយក ការប្រគល់ត្រឡប់ និងភាពឯកជន ត្រូវបានពន្យល់ក្នុងជំនួយ និងគោលការណ៍។')}</p><Link className="subtle-link" to="/support">{tr('Read Help & policies', 'អានជំនួយ និងគោលការណ៍')}<ArrowRight size={17} /></Link></div>
        </div>
      </section>
    </div>
  </>;
}

export function Wishlist() {
  const { user, session, accountWishlist, wishlist, tr } = useStore();
  const ids = useMemo(() => [...wishlist].sort((a, b) => a - b), [wishlist]);
  const visitor = useCatalog<ProductPage>(!session && !user && ids.length ? 'catalog/products/?page_size=48&ids=' + ids.slice(0, 48).join(',') : null);
  const items = user ? (accountWishlist ?? []).map((item) => item.product)
    : wishlist.flatMap((id) => (visitor.data ?? visitor.previous)?.results.find((product) => product.id === id) ?? []);
  const loading = session || (user ? accountWishlist === null : ids.length > 0 && !visitor.data && !visitor.error);
  const missing = !user && visitor.data ? ids.filter((id) => !visitor.data!.results.some((product) => product.id === id)).length : 0;
  return <section className="wrap page"><PageTitle detail={user ? tr('Saved to your account, on every device you sign in on.', 'រក្សាទុកក្នុងគណនី នៅលើគ្រប់ឧបករណ៍ដែលអ្នកចូល។') : undefined}>{tr('Wishlist', 'បញ្ជីចំណូលចិត្ត')}</PageTitle>
    {!user && !session && <p className="inline-note">{tr('Saved on this device only. ', 'រក្សាទុកតែលើឧបករណ៍នេះ។ ')}<Link to="/account">{tr('Sign in to keep your wishlist on every device.', 'ចូលគណនី ដើម្បីរក្សាបញ្ជីនៅលើគ្រប់ឧបករណ៍។')}</Link></p>}
    {visitor.error ? <Retry error={visitor.error} reload={visitor.reload} /> : loading ? <LoadingGrid />
      : items.length ? <ProductGrid items={items} /> : <Empty to="/shop" action={tr('Explore the shop', 'ចូលមើលហាង')}>{tr('Save products to find them here later.', 'រក្សាទុកផលិតផលដើម្បីមើលនៅទីនេះពេលក្រោយ។')}</Empty>}
    {missing > 0 && <p className="muted">{tr(`${missing} saved ${missing === 1 ? 'item is' : 'items are'} not on sale right now.`, `ទំនិញដែលបានរក្សាទុក ${missing} មិនមានលក់ឥឡូវនេះទេ។`)}</p>}
  </section>;
}

type CompareRow = { key: string; name: string; values: string[]; unknown: boolean[] };

export function Compare() {
  const { compare, setCompare, toggleCompare, lang, tr, catalogAmount } = useStore();
  usePageTitle(tr('Compare phones', 'ប្រៀបធៀបទូរសព្ទ'));
  usePageMeta({ description: 'Compare up to three phones side by side: price, storage, condition, warranty and specifications, with differences marked.' });
  const ids = useMemo(() => compare.slice(0, 3), [compare]);
  const query = useCatalog<ProductPage>(ids.length ? 'catalog/products/?page_size=3&ids=' + [...ids].sort((a, b) => a - b).join(',') : null, { refetchOnFocus: true });
  const found = (query.data ?? query.previous)?.results ?? [];
  const compared = ids.flatMap((id) => found.find((product) => product.id === id) ?? []);
  const [removedIds, setRemovedIds] = useState<number[]>([]);
  const removed = removedIds.length;
  useEffect(() => {
    // A phone taken off sale since it was added is dropped from the comparison, and the reader is told.
    if (!query.data) return;
    const gone = ids.filter((id) => !query.data!.results.some((product) => product.id === id));
    if (!gone.length) return;
    setRemovedIds((current) => [...new Set([...current, ...gone])]);
    setCompare((current) => current.filter((id) => !gone.includes(id)));
  }, [query.data, ids, setCompare]);
  const specText = useSpecText();
  const [onlyDifferences, setOnlyDifferences] = useState(false);
  const values = (product: Product) => (product.specifications || product.specs || {}) as Record<string, SpecValue>;
  const unknown = tr('Unknown', 'មិនស្គាល់');
  const listOrUnknown = (parts: (string | undefined)[]) => names(parts.filter((part): part is string => !!part && part !== '-')).join(', ') || unknown;
  const warranty = (product: Product) => {
    const months = names(product.variants.map((variant) => String(variant.warranty_months ?? ''))).map(Number).filter((value) => value > 0).sort((a, b) => a - b);
    if (!months.length) return unknown;
    const range = months[0] === months[months.length - 1] ? String(months[0]) : `${months[0]}–${months[months.length - 1]}`;
    return range + ' ' + tr('months', 'ខែ');
  };
  const rows: CompareRow[] = [
    { key: 'price', name: tr('Price from', 'តម្លៃចាប់ពី'), values: compared.map((product) => product.variants.length ? catalogAmount(minPrice(product), product.variants[0].currency) : unknown) },
    { key: 'brand', name: tr('Brand', 'ម៉ាក'), values: compared.map((product) => label(product.brand) || unknown) },
    { key: 'storage', name: tr('Storage options', 'ជម្រើសទំហំផ្ទុក'), values: compared.map((product) => listOrUnknown(product.variants.map((variant) => variant.storage))) },
    { key: 'condition', name: tr('Condition', 'សភាព'), values: compared.map((product) => listOrUnknown(product.variants.map((variant) => conditionName(variant.condition, tr)))) },
    { key: 'availability', name: tr('Availability', 'ស្តុក'), values: compared.map((product) => product.variants.some((variant) => variant.available > 0) ? tr('In stock', 'មានក្នុងស្តុក') : tr('Out of stock', 'អស់ពីស្តុក')) },
    { key: 'warranty', name: tr('Warranty', 'ការធានា'), values: compared.map(warranty) },
    ...specKeys(specText.definitions, compared.flatMap((product) => Object.keys(values(product)))).map((key) => ({
      key, name: specText.name(key), values: compared.map((product) => specText.value(key, values(product)[key])),
    })),
  ].map((row) => ({ ...row, unknown: row.values.map((value) => value === unknown) }));
  const differs = (row: CompareRow) => compared.length > 1 && new Set(row.values).size > 1;
  const shown = onlyDifferences ? rows.filter(differs) : rows;
  const loading = ids.length > 0 && !query.data && !query.previous && !query.error;
  return <section className="wrap page"><PageTitle detail={tr('Compare two or three phones. Rows that differ are marked; values the maker did not state read “Unknown”.', 'ប្រៀបធៀបទូរសព្ទពីរ ឬបី។ ជួរដែលខុសគ្នាត្រូវបានសម្គាល់ ហើយតម្លៃដែលក្រុមហ៊ុនមិនបានបញ្ជាក់ បង្ហាញថា “មិនស្គាល់”។')} actions={<CurrencyPreference />}>{tr('Compare phones', 'ប្រៀបធៀបទូរសព្ទ')}</PageTitle>
    {removed > 0 && <p className="inline-note" role="status">{tr(`${removed} ${removed === 1 ? 'phone is' : 'phones are'} no longer on sale and ${removed === 1 ? 'was' : 'were'} removed from the comparison.`, `ទូរសព្ទ ${removed} លែងមានលក់ ហើយត្រូវបានដកចេញពីការប្រៀបធៀប។`)}</p>}
    {query.error ? <Retry error={query.error} reload={query.reload} /> : loading ? <LoadingGrid count={3} /> : !compared.length ? <Empty to="/shop" action={tr('Browse phones', 'មើលទូរសព្ទ')}><Smartphone size={24} />{tr('No phones selected. Use the scale button on a phone to add it.', 'មិនទាន់បានជ្រើសទូរសព្ទ។ ចុចប៊ូតុងប្រៀបធៀបលើទូរសព្ទ ដើម្បីបន្ថែម។')}</Empty> : <>
      {compared.length === 1 && <p className="inline-note">{tr('Add at least one more phone to see the differences.', 'បន្ថែមទូរសព្ទយ៉ាងហោចណាស់មួយទៀត ដើម្បីមើលភាពខុសគ្នា។')}</p>}
      <TableScroll className="comparison" label={tr('Phone comparison table', 'តារាងប្រៀបធៀបទូរសព្ទ')}><table aria-busy={query.loading || undefined}>
        <caption className="sr-only">{tr('Comparison of ', 'ការប្រៀបធៀប ') + compared.map((product) => productTitle(product, lang)).join(', ')}</caption>
        <thead><tr><th scope="col">{tr('Phone', 'ទូរសព្ទ')}</th>{compared.map((product) => <th key={product.id} scope="col">
          <button className="icon-button" type="button" aria-label={tr('Remove from comparison: ', 'ដកចេញពីការប្រៀបធៀប៖ ') + productTitle(product, lang)} onClick={() => toggleCompare(product.id)}><X size={18} /></button>
          <Link to={productLink(product)}><ProductImage product={product} width={150} height={150} sizes="150px" />{productTitle(product, lang)}</Link></th>)}</tr></thead>
        <tbody>{shown.map((row) => <tr key={row.key} className={differs(row) ? 'differs' : undefined}>
          <th scope="row">{row.name}{differs(row) && <span className="differs-tag">{tr('Differs', 'ខុសគ្នា')}</span>}</th>
          {row.values.map((value, index) => <td key={compared[index].id} className={row.unknown[index] ? 'unknown' : undefined}>{value}</td>)}</tr>)}
          {!shown.length && <tr><td colSpan={compared.length + 1}>{tr('These phones match on every row shown.', 'ទូរសព្ទទាំងនេះដូចគ្នាគ្រប់ជួរ។')}</td></tr>}</tbody>
      </table></TableScroll>
      {compared.length > 1 && <label className="check-field"><input type="checkbox" checked={onlyDifferences} onChange={(event) => setOnlyDifferences(event.target.checked)} />{tr('Show only differences', 'បង្ហាញតែភាពខុសគ្នា')}</label>}
      {compared.length < 3 && <Link className="button secondary" to="/shop">{tr('Add a phone', 'បន្ថែមទូរសព្ទ')}<ArrowRight size={18} /></Link>}
    </>}
  </section>;
}
