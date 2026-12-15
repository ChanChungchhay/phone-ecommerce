import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react';
import { ChevronLeft, ChevronRight, Heart, Minus, Plus, Scale, ShieldCheck, ShoppingBag, X, ZoomIn } from 'lucide-react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { amount, label, listAll, productImage, type Product, type Variant } from './api';
import { useCatalog, type ProductPage } from './catalog-data';
import { cardVariant, conditionName, isAccessory, ProductGrid, ProductImage, productTitle, specKeys, useSpecText, type SpecValue } from './catalog';
import { useStore } from './store';
import { Empty, ErrorBox, Field, LoadingGrid, PageTitle, usePageMeta, usePageTitle } from './ui';

type UsedUnit = { id: number; condition_grade: string; battery_health: number | null; images: string[]; warranty_months: number; warranty_terms: string };

/**
 * A full-screen view of one photo at 1×–3×. Without a pointer: Tab to the image and use the arrow keys
 * to look around, + and − to zoom, and the buttons for the other photos. Escape closes it.
 * (3D models are not used: none are licensed yet, asset register A-13.)
 */
function ZoomDialog({ open, close, photos, index, setIndex, title }: {
  open: boolean; close: () => void; photos: string[]; index: number; setIndex: (index: number) => void; title: string;
}) {
  const { tr } = useStore();
  const ref = useRef<HTMLDialogElement>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const [scale, setScale] = useState(2);
  const id = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) { dialog.showModal(); viewport.current?.focus(); }
    if (!open && dialog.open) dialog.close();
  }, [open]);
  useEffect(() => {
    // Start in the middle of the enlarged photo.
    const box = viewport.current;
    if (!open || !box) return;
    const center = () => { box.scrollLeft = (box.scrollWidth - box.clientWidth) / 2; box.scrollTop = (box.scrollHeight - box.clientHeight) / 2; };
    window.requestAnimationFrame(center);
  }, [open, scale, index]);
  function keys(event: KeyboardEvent<HTMLDialogElement>) {
    if (event.key === '+' || event.key === '=') { event.preventDefault(); setScale((value) => Math.min(3, value + 1)); }
    if (event.key === '-' || event.key === '_') { event.preventDefault(); setScale((value) => Math.max(1, value - 1)); }
  }
  return <dialog ref={ref} className="zoom-dialog" aria-labelledby={id} onClose={close} onKeyDown={keys}>
    <div className="zoom-bar">
      <h2 id={id}>{title}</h2>
      <p role="status">{tr('Photo', 'រូបភាព')} {index + 1} / {photos.length} · {scale}×</p>
      <div className="button-row">
        <button type="button" className="icon-button" aria-label={tr('Zoom out', 'បង្រួម')} aria-keyshortcuts="-" disabled={scale <= 1} onClick={() => setScale(scale - 1)}><Minus size={18} /></button>
        <button type="button" className="icon-button" aria-label={tr('Zoom in', 'ពង្រីក')} aria-keyshortcuts="+" disabled={scale >= 3} onClick={() => setScale(scale + 1)}><Plus size={18} /></button>
        {photos.length > 1 && <>
          <button type="button" className="icon-button" aria-label={tr('Previous photo', 'រូបមុន')} onClick={() => setIndex((index - 1 + photos.length) % photos.length)}><ChevronLeft size={18} /></button>
          <button type="button" className="icon-button" aria-label={tr('Next photo', 'រូបបន្ទាប់')} onClick={() => setIndex((index + 1) % photos.length)}><ChevronRight size={18} /></button>
        </>}
        <button type="button" className="icon-button" aria-label={tr('Close zoom', 'បិទការពង្រីក')} onClick={close}><X size={20} /></button>
      </div>
    </div>
    <div ref={viewport} className="zoom-viewport" tabIndex={0} role="region" aria-label={tr('Enlarged photo. Use the arrow keys to look around.', 'រូបពង្រីក។ ប្រើគ្រាប់ចុចព្រួញ ដើម្បីមើលជុំវិញ។')}>
      {open && <img src={photos[index]} alt={title} style={{ width: scale * 100 + '%' }} />}
    </div>
  </dialog>;
}

function Gallery({ product, photos, title }: { product: Product; photos: string[]; title: string }) {
  const { tr } = useStore();
  const [index, setIndex] = useState(0);
  const [zoom, setZoom] = useState(false);
  const zoomButton = useRef<HTMLButtonElement>(null);
  const current = Math.min(index, photos.length - 1);
  useEffect(() => { setIndex(0); }, [photos.length, photos[0]]); // eslint-disable-line react-hooks/exhaustive-deps
  function thumbKeys(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return;
    event.preventDefault();
    const next = (current + (event.key === 'ArrowRight' ? 1 : -1) + photos.length) % photos.length;
    setIndex(next);
    event.currentTarget.querySelectorAll<HTMLButtonElement>('button')[next]?.focus();
  }
  return <div className="gallery-block">
    <button ref={zoomButton} type="button" className="detail-image" onClick={() => setZoom(true)} aria-label={tr('Zoom photo: ', 'ពង្រីករូប៖ ') + title} aria-haspopup="dialog">
      <ProductImage key={photos[current]} product={product} src={photos[current]} alt={title} eager sizes="(max-width: 620px) 100vw, 50vw" />
      <span className="zoom-hint" aria-hidden="true"><ZoomIn size={17} />{tr('Zoom', 'ពង្រីក')}</span>
    </button>
    {photos.length > 1 && <div className="gallery" role="group" aria-label={tr('Photos', 'រូបភាព')} onKeyDown={thumbKeys}>
      {photos.map((src, position) => <button type="button" key={src} aria-pressed={current === position} aria-label={tr('Photo ', 'រូបភាព ') + (position + 1)} onClick={() => setIndex(position)}>
        <ProductImage product={product} src={src} width={72} height={72} sizes="72px" />
      </button>)}
    </div>}
    <ZoomDialog open={zoom} close={() => { setZoom(false); zoomButton.current?.focus(); }} photos={photos} index={current} setIndex={setIndex} title={title} />
  </div>;
}

function variantName(variant: Variant, tr: (en: string, km: string) => string) {
  return [variant.storage, variant.ram && variant.ram + ' RAM', variant.color, conditionName(variant.condition, tr)].filter((part) => part && part !== '-').join(' · ') || variant.name || variant.sku;
}

export function ProductDetail() {
  const { slug = '' } = useParams();
  const [params, setParams] = useSearchParams();
  const { lang, tr, add, wishlist, toggleWishlist, compare, toggleCompare, currency, catalogAmount } = useStore();
  // Availability is refreshed when the reader returns to the tab and every minute while it is open.
  const query = useCatalog<Product>('catalog/products/' + encodeURIComponent(slug) + '/', { refetchOnFocus: true, pollMs: 60_000 });
  const product = query.data;
  const title = product ? productTitle(product, lang) : tr('Product details', 'ព័ត៌មានផលិតផល');
  const description = product ? (lang === 'km' && product.description_km || product.description || '') : '';
  usePageTitle(title);
  usePageMeta({ description: description || (product ? `${product.name} at SmartMobile Cambodia: price, availability and warranty.` : undefined), image: product ? productImage(product) : undefined, type: product ? 'product' : 'website' });
  const specText = useSpecText();
  const requested = params.get('sku');
  const variant = product && (product.variants.find((item) => item.sku === requested) || cardVariant(product));
  const requiredUnit = variant?.condition === 'USED' && !!variant.track_serial;
  const [units, setUnits] = useState<UsedUnit[]>([]);
  const [device, setDevice] = useState<number>();
  const [unitError, setUnitError] = useState('');
  useEffect(() => {
    setUnits([]); setDevice(undefined); setUnitError('');
    if (!requiredUnit || !variant?.id) return;
    let active = true;
    listAll<UsedUnit>('catalog/variants/' + variant.id + '/units/').then((data) => {
      if (active) { setUnits(data); setDevice(data[0]?.id); }
    }).catch((error) => { if (active) setUnitError(error.message); });
    return () => { active = false; };
  }, [requiredUnit, variant?.id, variant?.available]);
  const compatibleSlugs = [...(product?.compatible_products ?? [])].sort().slice(0, 48);
  const compatible = useCatalog<ProductPage>(compatibleSlugs.length ? 'catalog/products/?page_size=48&slugs=' + compatibleSlugs.join(',') : null);
  useEffect(() => {
    // Structured data for search engines: one offer per variant, with its real availability.
    if (!product) return;
    const script = document.createElement('script');
    script.type = 'application/ld+json';
    script.textContent = JSON.stringify({
      '@context': 'https://schema.org', '@type': 'Product', name: product.name, description: product.description || undefined,
      brand: { '@type': 'Brand', name: label(product.brand) }, image: [new URL(productImage(product), window.location.origin).href],
      offers: product.variants.map((item) => ({
        '@type': 'Offer', sku: item.sku, price: item.price, priceCurrency: item.currency || 'USD',
        availability: item.available > 0 ? 'https://schema.org/InStock' : 'https://schema.org/OutOfStock',
        itemCondition: item.condition === 'USED' ? 'https://schema.org/UsedCondition' : 'https://schema.org/NewCondition',
      })),
    });
    document.head.append(script);
    return () => script.remove();
  }, [product]);

  if (query.status === 404) return <section className="wrap page"><PageTitle>{tr('Product unavailable', 'ផលិតផលមិនមាន')}</PageTitle><Empty to="/shop" action={tr('Back to shop', 'ត្រឡប់ទៅហាង')}>{tr('This product is not on sale. It may have been removed or not published yet.', 'ផលិតផលនេះមិនមានលក់ទេ។ វាប្រហែលត្រូវបានដកចេញ ឬមិនទាន់ផ្សព្វផ្សាយ។')}</Empty></section>;
  if (query.error && !product) return <section className="wrap page"><PageTitle>{title}</PageTitle><ErrorBox>{query.error}</ErrorBox><button type="button" className="button secondary" onClick={query.reload}>{tr('Retry', 'ព្យាយាមម្ដងទៀត')}</button></section>;
  if (!product || !variant) return <section className="wrap page" aria-busy="true"><LoadingGrid count={2} /></section>;

  const selectedUnit = units.find((unit) => unit.id === device);
  const photos = [...new Set([...(selectedUnit?.images || []), productImage(product), ...(product.images || []).map((item) => typeof item === 'string' ? item : item.image_url || item.url || '')].filter(Boolean))];
  const available = variant.available > 0 && (!requiredUnit || !!selectedUnit);
  const specValues = (product.specifications || product.specs || {}) as Record<string, SpecValue>;
  const specs = specKeys(specText.definitions, Object.keys(specValues));
  const unknown = tr('Unknown', 'មិនស្គាល់');
  const warrantyMonths = selectedUnit?.warranty_months ?? variant.warranty_months;
  const warrantyTerms = selectedUnit?.warranty_terms || variant.warranty_terms;
  const saved = wishlist.includes(product.id);
  const accessory = isAccessory(product);
  const choose = (item: Variant) => {
    const next = new URLSearchParams(params);
    next.set('sku', item.sku);
    setParams(next, { replace: true });
  };
  const fits = (compatible.data?.results ?? []).filter((item) => item.id !== product.id);
  return <section className="wrap page product-page">
    <nav className="breadcrumbs" aria-label={tr('Breadcrumb', 'ផ្លូវទំព័រ')}>
      <Link to="/">{tr('Home', 'ទំព័រដើម')}</Link><ChevronRight size={14} aria-hidden="true" />
      {product.category_slug ? <Link to={'/categories/' + product.category_slug}>{label(product.category)}</Link> : <Link to="/shop">{tr('Shop', 'ហាង')}</Link>}<ChevronRight size={14} aria-hidden="true" />
      <span aria-current="page">{title}</span>
    </nav>
    <div className="detail-grid">
      <Gallery product={product} photos={photos} title={title} />
      <div className="detail-info">
        {product.brand_slug ? <Link className="product-brand" to={'/brands/' + product.brand_slug}>{label(product.brand)}</Link> : <span className="product-brand">{label(product.brand)}</span>}
        <h1 tabIndex={-1}>{title}</h1>
        {description && <p className="detail-description">{description}</p>}
        <div className="price-line" role="status" aria-atomic="true">
          <strong>{catalogAmount(variant.price, variant.currency)}</strong>
          <span className={variant.available > 0 ? 'stock in-stock' : 'stock'}>{variant.available > 0 ? tr('In stock', 'មានក្នុងស្តុក') : tr('Out of stock', 'អស់ពីស្តុក')}</span>
          <span className="sku">{tr('SKU', 'SKU')} {variant.sku}</span>
        </div>
        {currency !== 'actual' && currency !== (variant.currency || 'USD') && <p className="muted">{tr('Checkout price: ', 'តម្លៃនៅពេលទូទាត់៖ ')}{amount(variant.price, variant.currency, lang)}</p>}
        <p className="muted small">{tr('Stock is checked again when you check out.', 'ស្តុកត្រូវបានពិនិត្យម្តងទៀតនៅពេលទូទាត់។')}{query.loading && <span className="sr-only">{tr(' Checking availability…', ' កំពុងពិនិត្យស្តុក…')}</span>}</p>
        {product.variants.length > 1 && <fieldset className="variant-options">
          <legend className="field-label">{tr('Choose an option', 'ជ្រើសរើសជម្រើស')}</legend>
          {product.variants.map((item) => <label key={item.id} className={'variant-option' + (item.id === variant.id ? ' is-selected' : '') + (item.available > 0 ? '' : ' is-out')}>
            <input type="radio" name="variant" value={item.sku} checked={item.id === variant.id} onChange={() => choose(item)} />
            <span className="variant-name">{variantName(item, tr)}</span>
            <span className="variant-meta">{catalogAmount(item.price, item.currency)} · {item.available > 0 ? tr('In stock', 'មានក្នុងស្តុក') : tr('Out of stock', 'អស់ពីស្តុក')}</span>
          </label>)}
        </fieldset>}
        {product.variants.length === 1 && <p className="variant-single">{variantName(variant, tr)}</p>}
        {requiredUnit && <div className="device-picker">
          <ErrorBox>{unitError}</ErrorBox>
          <Field label={tr('Choose the exact device', 'ជ្រើសឧបករណ៍ជាក់លាក់')}><select value={device ?? ''} disabled={!units.length} onChange={(event) => setDevice(Number(event.target.value))}>
            {!units.length && <option value="">{tr('No devices available', 'គ្មានឧបករណ៍ដែលមាន')}</option>}
            {units.map((unit) => <option key={unit.id} value={unit.id}>{tr('Device ', 'ឧបករណ៍ ') + unit.id + ' · ' + (unit.condition_grade ? tr('Grade ', 'ចំណាត់ថ្នាក់ ') + unit.condition_grade : tr('Grade unknown', 'ចំណាត់ថ្នាក់មិនស្គាល់'))
              + ' · ' + (unit.battery_health == null ? tr('Battery health unknown', 'សុខភាពថ្មមិនស្គាល់') : tr('Battery ', 'ថ្ម ') + unit.battery_health + '%')}</option>)}
          </select></Field>
          {/* Blank used-device fields read as unknown, never as a default (AT-BR07-3). */}
          {selectedUnit && <dl className="device-facts">
            <div><dt>{tr('Condition grade', 'ចំណាត់ថ្នាក់សភាព')}</dt><dd className={selectedUnit.condition_grade ? undefined : 'unknown'}>{selectedUnit.condition_grade || unknown}</dd></div>
            <div><dt>{tr('Battery health', 'សុខភាពថ្ម')}</dt><dd className={selectedUnit.battery_health == null ? 'unknown' : undefined}>{selectedUnit.battery_health == null ? unknown : selectedUnit.battery_health + '%'}</dd></div>
            <div><dt>{tr('Photos of this device', 'រូបភាពឧបករណ៍នេះ')}</dt><dd className={selectedUnit.images.length ? undefined : 'unknown'}>{selectedUnit.images.length ? tr(`${selectedUnit.images.length} in the gallery`, `${selectedUnit.images.length} ក្នុងវិចិត្រសាល`) : tr('None yet', 'មិនទាន់មាន')}</dd></div>
            <div><dt>{tr('Inspection notes', 'កំណត់ត្រាត្រួតពិនិត្យ')}</dt><dd className="unknown">{tr('Not published. Ask staff before you buy.', 'មិនបានផ្សព្វផ្សាយ។ សូមសួរបុគ្គលិកមុនទិញ។')}</dd></div>
          </dl>}
        </div>}
        <div className="detail-actions">
          {variant.available > 0
            ? <button type="button" className="button primary" disabled={!available} onClick={() => add(product, variant, requiredUnit ? selectedUnit?.id : undefined)}><ShoppingBag size={20} />{tr('Add to bag', 'បន្ថែមទៅកន្ត្រក')}</button>
            : <button type="button" className="button primary" disabled>{tr('Out of stock', 'អស់ពីស្តុក')}</button>}
          <button type="button" className="icon-button bordered" aria-label={tr('Save to wishlist', 'រក្សាទុកក្នុងបញ្ជីចំណូលចិត្ត')} aria-pressed={saved} onClick={() => void toggleWishlist(product)}><Heart size={21} fill={saved ? 'currentColor' : 'none'} /></button>
          {!accessory && <button type="button" className="icon-button bordered" aria-label={tr('Add to comparison', 'បន្ថែមទៅការប្រៀបធៀប')} aria-pressed={compare.includes(product.id)} onClick={() => toggleCompare(product.id)}><Scale size={21} /></button>}
        </div>
        <div className="warranty-box">
          <p className="inline-info"><ShieldCheck size={20} aria-hidden="true" />{warrantyMonths ? tr(`${warrantyMonths}-month warranty`, `ធានា ${warrantyMonths} ខែ`) : tr('Warranty: unknown', 'ការធានា៖ មិនស្គាល់')}</p>
          {warrantyTerms && <p className="muted">{warrantyTerms}</p>}
        </div>
        {specs.length > 0 && <section className="specs" aria-labelledby="specs-title"><h2 id="specs-title">{tr('Specifications', 'លក្ខណៈបច្ចេកទេស')}</h2><dl>{specs.map((key) => <div key={key}><dt>{specText.name(key)}</dt><dd className={specValues[key] == null || specValues[key] === '' ? 'unknown' : undefined}>{specText.value(key, specValues[key])}</dd></div>)}</dl></section>}
      </div>
    </div>
    {fits.length > 0 && <section className="separated" aria-labelledby="fits-title">
      <div className="section-title"><div><h2 id="fits-title">{accessory ? tr('Works with', 'ប្រើបានជាមួយ') : tr('Compatible accessories', 'គ្រឿងបន្ថែមដែលត្រូវគ្នា')}</h2><p className="section-note">{tr('Only items the store has confirmed as compatible.', 'មានតែទំនិញដែលហាងបានបញ្ជាក់ថាត្រូវគ្នា។')}</p></div></div>
      <ProductGrid items={fits} />
    </section>}
  </section>;
}
