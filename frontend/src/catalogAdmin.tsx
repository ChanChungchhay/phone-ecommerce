import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { Archive, Plus, RotateCcw } from 'lucide-react';
import { amount, api, listAll, type Product, type SpecDefinition, type Variant } from './api';
import { has } from './access';
import { PhotoLinks, photoUrls } from './photoLinks';
import { useStore } from './store';
import { ErrorBox, Field, TableScroll } from './ui';
import './catalog-admin.css';

type Reference = { id: number; name: string; name_km?: string; slug: string };
type Metadata = { brands: Reference[]; categories: Reference[]; specifications: SpecDefinition[] };
type AdminVariant = Variant & { cost?: string; active?: boolean };
type AdminProduct = Product & { archived?: boolean; archived_at?: string | null; variants: AdminVariant[] };
type BulkAction = 'publish' | 'unpublish' | 'archive' | 'restore';
type SpecInput = { value: string; unknown: boolean };
type VariantRow = {
  key: string; id?: number; sku: string; barcode: string; name: string; condition: string; storage: string; ram: string; color: string;
  price: string; cost: string; currency: string; warranty_months: string; warranty_terms: string; track_serial: boolean; active: boolean;
};

const emptyMeta: Metadata = { brands: [], categories: [], specifications: [] };
let rowCounter = 0;
const newRow = (currency = 'USD'): VariantRow => ({
  key: 'new-' + ++rowCounter, sku: '', barcode: '', name: '', condition: 'NEW', storage: '', ram: '', color: '', price: '', cost: '',
  currency, warranty_months: '0', warranty_terms: '', track_serial: false, active: true,
});
const rowFrom = (variant: AdminVariant): VariantRow => ({
  key: 'saved-' + variant.id, id: variant.id, sku: variant.sku, barcode: variant.barcode || '', name: variant.name || '', condition: variant.condition || 'NEW',
  storage: variant.storage || '', ram: variant.ram || '', color: variant.color || '', price: variant.price, cost: variant.cost ?? '',
  currency: variant.currency || 'USD', warranty_months: String(variant.warranty_months ?? 0), warranty_terms: variant.warranty_terms || '',
  track_serial: !!variant.track_serial, active: variant.active !== false,
});

/** A modal confirmation built on <dialog>: focus moves into it, Escape cancels, and focus returns when it closes. */
export function ConfirmDialog({ open, title, children, confirmLabel, danger, busy, confirmDisabled, onConfirm, onCancel }: {
  open: boolean; title: string; children: ReactNode; confirmLabel: string; danger?: boolean; busy?: boolean;
  /** Keeps only the confirm button disabled, for example until a required reason is entered. */
  confirmDisabled?: boolean;
  onConfirm: () => void; onCancel: () => void;
}) {
  const { tr } = useStore();
  const ref = useRef<HTMLDialogElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const opener = useRef<Element | null>(null);
  const id = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      opener.current = document.activeElement;
      dialog.showModal();
      cancel.current?.focus(); // the safe choice has focus first
    }
    if (!open && dialog.open) {
      dialog.close();
      const trigger = opener.current;
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus();
    }
  }, [open]);
  return <dialog ref={ref} className="confirm-dialog" aria-labelledby={id + '-title'} aria-describedby={id + '-body'}
    onCancel={(event) => { event.preventDefault(); if (!busy) onCancel(); }}>
    <h2 id={id + '-title'}>{title}</h2>
    <div id={id + '-body'} className="confirm-body">{children}</div>
    <div className="button-row">
      <button type="button" className={'button ' + (danger ? 'danger' : 'primary')} disabled={busy || confirmDisabled} onClick={onConfirm}>{confirmLabel}</button>
      <button ref={cancel} type="button" className="button secondary" disabled={busy} onClick={onCancel}>{tr('Cancel', 'បោះបង់')}</button>
    </div>
  </dialog>;
}

function StatusBadge({ product }: { product: AdminProduct }) {
  const { tr } = useStore();
  if (product.archived) return <span className="catalog-status archived">{tr('Archived', 'បានដាក់ក្នុងបណ្ណសារ')}</span>;
  return product.published
    ? <span className="catalog-status published">{tr('Published', 'បានផ្សាយ')}</span>
    : <span className="catalog-status draft">{tr('Draft', 'សេចក្ដីព្រាង')}</span>;
}

export function CatalogAdmin() {
  const { tr, lang, refresh } = useStore();
  const [archivedView, setArchivedView] = useState(false);
  const [items, setItems] = useState<AdminProduct[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [meta, setMeta] = useState<Metadata>(emptyMeta);
  const [search, setSearch] = useState('');
  const [category, setCategory] = useState('');
  const [status, setStatus] = useState<'all' | 'published' | 'draft'>('all');
  const [chosen, setChosen] = useState<number[]>([]);
  const [editing, setEditing] = useState<AdminProduct | 'new'>();
  const [pending, setPending] = useState<BulkAction>();
  const [bulkBusy, setBulkBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [problem, setProblem] = useState('');

  async function load() {
    setLoading(true); setLoadError('');
    try { setItems(await listAll<AdminProduct>('admin/products/' + (archivedView ? '?archived=true' : ''))); }
    catch (error) { setLoadError((error as Error).message); }
    finally { setLoading(false); }
  }
  const loadMeta = () => api<Metadata>('catalog/metadata/').then((data) => setMeta({ ...emptyMeta, ...data })).catch((error) => setProblem(error.message));
  useEffect(() => { void loadMeta(); }, []);
  useEffect(() => { setChosen([]); setNotice(''); setProblem(''); void load(); }, [archivedView]);

  const term = search.trim().toLowerCase();
  const shown = items.filter((product) =>
    (!term || [product.name, product.slug, ...product.variants.map((variant) => variant.sku)].some((text) => text.toLowerCase().includes(term)))
    && (!category || product.category_slug === category)
    && (status === 'all' || (status === 'published') === !!product.published));
  const chosenProducts = items.filter((product) => chosen.includes(product.id));
  const allShownChosen = shown.length > 0 && shown.every((product) => chosen.includes(product.id));
  const toggle = (id: number) => setChosen((current) => current.includes(id) ? current.filter((value) => value !== id) : [...current, id]);

  async function runBulk(action: BulkAction) {
    setBulkBusy(true); setProblem(''); setNotice('');
    const body = { publish: { published: true }, unpublish: { published: false }, archive: { archived: true }, restore: { archived: false } }[action];
    const failures: string[] = [];
    let done = 0;
    for (const product of chosenProducts) {
      try { await api('admin/products/' + product.slug + '/', { method: 'PATCH', json: body }); done += 1; }
      catch (error) { failures.push(product.name + ': ' + (error as Error).message); }
    }
    setBulkBusy(false); setPending(undefined); setChosen([]);
    setNotice(tr(`${done} of ${chosenProducts.length} ${chosenProducts.length === 1 ? 'product' : 'products'} updated.`, `បានធ្វើបច្ចុប្បន្នភាពផលិតផល ${done} ក្នុងចំណោម ${chosenProducts.length}។`));
    setProblem(failures.join(' · '));
    await load(); void refresh();
  }

  const bulkLabels: Record<BulkAction, string> = {
    publish: tr('Publish', 'ផ្សាយ'), unpublish: tr('Unpublish', 'ឈប់ផ្សាយ'), archive: tr('Archive', 'ដាក់ក្នុងបណ្ណសារ'), restore: tr('Restore', 'ស្ដារវិញ'),
  };
  const bulkActions: BulkAction[] = archivedView ? ['restore'] : ['publish', 'unpublish', 'archive'];

  if (editing) {
    return <ProductEditor product={editing === 'new' ? undefined : editing} meta={meta}
      onDone={async (message) => { setEditing(undefined); setNotice(message); await load(); void refresh(); }}
      onCancel={() => setEditing(undefined)} />;
  }

  return <div className="stack">
    <section className="panel form-stack" aria-labelledby="catalog-products-title">
      <div className="section-title">
        <h2 id="catalog-products-title">{tr('Products', 'ផលិតផល')}</h2>
        <button className="button primary" onClick={() => { setNotice(''); setEditing('new'); }}><Plus size={17} aria-hidden="true" />{tr('Add product', 'បន្ថែមផលិតផល')}</button>
      </div>
      <div className="view-toggle" role="group" aria-label={tr('Which products', 'ផលិតផលណាខ្លះ')}>
        <button type="button" aria-pressed={!archivedView} onClick={() => setArchivedView(false)}>{tr('Current', 'បច្ចុប្បន្ន')}</button>
        <button type="button" aria-pressed={archivedView} onClick={() => setArchivedView(true)}>{tr('Archived', 'បានដាក់ក្នុងបណ្ណសារ')}</button>
      </div>
      <div className="inline-form">
        <Field label={tr('Search name or SKU', 'ស្វែងរកឈ្មោះ ឬ SKU')}><input type="search" value={search} onChange={(event) => setSearch(event.target.value)} /></Field>
        <Field label={tr('Category', 'ប្រភេទ')}><select value={category} onChange={(event) => setCategory(event.target.value)}>
          <option value="">{tr('All categories', 'ប្រភេទទាំងអស់')}</option>
          {meta.categories.map((entry) => <option key={entry.slug} value={entry.slug}>{lang === 'km' && entry.name_km ? entry.name_km : entry.name}</option>)}
        </select></Field>
        {!archivedView && <Field label={tr('Status', 'ស្ថានភាព')}><select value={status} onChange={(event) => setStatus(event.target.value as typeof status)}>
          <option value="all">{tr('All', 'ទាំងអស់')}</option><option value="published">{tr('Published', 'បានផ្សាយ')}</option><option value="draft">{tr('Draft', 'សេចក្ដីព្រាង')}</option>
        </select></Field>}
      </div>
      {notice && <p className="success-note" role="status">{notice}</p>}
      <ErrorBox>{problem}</ErrorBox>
      {chosen.length > 0 && <div className="bulk-bar" role="region" aria-label={tr('Bulk actions', 'សកម្មភាពជាក្រុម')}>
        <span>{tr(`${chosen.length} selected`, `បានជ្រើស ${chosen.length}`)}</span>
        {bulkActions.map((action) => <button key={action} type="button" className={'button ' + (action === 'archive' ? 'danger' : 'secondary')} onClick={() => setPending(action)}>{bulkLabels[action]}</button>)}
        <button type="button" className="plain-button" onClick={() => setChosen([])}>{tr('Clear selection', 'សម្អាតការជ្រើសរើស')}</button>
      </div>}
      {loading ? <p role="status">{tr('Loading products…', 'កំពុងផ្ទុកផលិតផល…')}</p>
        : loadError ? <ErrorBox>{loadError} <button type="button" className="plain-button" onClick={() => void load()}>{tr('Try again', 'ព្យាយាមម្ដងទៀត')}</button></ErrorBox>
          : !shown.length ? <p className="muted">{items.length ? tr('No products match these filters.', 'គ្មានផលិតផលត្រូវនឹងតម្រងទាំងនេះទេ។')
            : archivedView ? tr('No archived products.', 'គ្មានផលិតផលក្នុងបណ្ណសារ។') : tr('No products yet. Add the first one.', 'មិនទាន់មានផលិតផល។ បន្ថែមផលិតផលដំបូង។')}</p>
            : <TableScroll label={tr('Products table', 'តារាងផលិតផល')}><table className="catalog-table">
              <thead><tr>
                <th scope="col"><input type="checkbox" checked={allShownChosen} aria-label={tr('Select all shown products', 'ជ្រើសផលិតផលដែលបង្ហាញទាំងអស់')}
                  onChange={() => setChosen(allShownChosen ? chosen.filter((id) => !shown.some((product) => product.id === id)) : [...new Set([...chosen, ...shown.map((product) => product.id)])])} /></th>
                <th scope="col">{tr('Product', 'ផលិតផល')}</th><th scope="col">{tr('Variants', 'ប្រភេទរង')}</th>
                <th scope="col">{tr('From', 'ចាប់ពី')}</th><th scope="col">{tr('Status', 'ស្ថានភាព')}</th><th scope="col"><span className="sr-only">{tr('Edit', 'កែសម្រួល')}</span></th>
              </tr></thead>
              <tbody>{shown.map((product) => <tr key={product.id} className={chosen.includes(product.id) ? 'chosen' : undefined}>
                <td><input type="checkbox" checked={chosen.includes(product.id)} onChange={() => toggle(product.id)} aria-label={tr('Select ', 'ជ្រើស ') + product.name} /></td>
                <td><strong>{product.name}</strong><small className="muted block">{[product.brand, product.category].filter((part) => typeof part === 'string').join(' · ')}</small></td>
                <td><span className="sku-list">{product.variants.slice(0, 3).map((variant) => variant.sku).join(', ')}{product.variants.length > 3 ? ' +' + (product.variants.length - 3) : ''}</span></td>
                <td>{product.price ? amount(product.price, product.variants[0]?.currency, lang) : '—'}</td>
                <td><StatusBadge product={product} /></td>
                <td><button type="button" className="plain-button" onClick={() => { setNotice(''); setEditing(product); }}>{tr('Edit', 'កែសម្រួល')}<span className="sr-only"> {product.name}</span></button></td>
              </tr>)}</tbody>
            </table></TableScroll>}
    </section>
    <ReferenceData meta={meta} reload={loadMeta} />
    <ConfirmDialog open={!!pending} busy={bulkBusy} danger={pending === 'archive'}
      title={pending ? bulkLabels[pending] + ' · ' + tr(`${chosen.length} ${chosen.length === 1 ? 'product' : 'products'}`, `ផលិតផល ${chosen.length}`) : ''}
      confirmLabel={pending ? bulkLabels[pending] : ''} onCancel={() => setPending(undefined)} onConfirm={() => pending && void runBulk(pending)}>
      <p>{pending === 'archive' ? tr('Archived products leave the shop and POS. Their orders and stock history are kept, and you can restore them later.', 'ផលិតផលក្នុងបណ្ណសារនឹងចេញពីហាង និង POS។ ការបញ្ជាទិញ និងប្រវត្តិស្តុកត្រូវបានរក្សាទុក ហើយអាចស្ដារវិញពេលក្រោយ។')
        : pending === 'restore' ? tr('Restored products return as drafts. Publish them when they are ready.', 'ផលិតផលដែលស្ដារវិញនឹងត្រឡប់ជាសេចក្ដីព្រាង។ ផ្សាយពេលរួចរាល់។')
          : pending === 'publish' ? tr('Customers will see these products. Products without a photo or a priced variant stay unpublished.', 'អតិថិជននឹងឃើញផលិតផលទាំងនេះ។ ផលិតផលគ្មានរូបថត ឬប្រភេទរងមានតម្លៃ នឹងមិនត្រូវបានផ្សាយទេ។')
            : tr('Customers will no longer see these products.', 'អតិថិជននឹងលែងឃើញផលិតផលទាំងនេះ។')}</p>
      <ul className="confirm-list">{chosenProducts.slice(0, 8).map((product) => <li key={product.id}>{product.name}</li>)}{chosenProducts.length > 8 && <li>…</li>}</ul>
    </ConfirmDialog>
  </div>;
}

function ProductEditor({ product, meta, onDone, onCancel }: {
  product?: AdminProduct; meta: Metadata; onDone: (message: string) => void; onCancel: () => void;
}) {
  const { tr, lang, user } = useStore();
  const seeCost = has(user, 'see_cost');
  const [images, setImages] = useState(product?.images?.filter((image): image is string => typeof image === 'string').join('\n') || '');
  const [specs, setSpecs] = useState<Record<string, SpecInput>>(() => Object.fromEntries(Object.entries(product?.specifications || {}).map(([key, value]) =>
    [key, { value: value === null || value === undefined ? '' : String(value), unknown: value === null }])));
  const [compatible, setCompatible] = useState<string[]>(product?.compatible_products || []);
  const [options, setOptions] = useState<AdminProduct[]>([]);
  const [compatSearch, setCompatSearch] = useState('');
  const [rows, setRows] = useState<VariantRow[]>(() => product?.variants.length ? product.variants.map(rowFrom) : [newRow()]);
  const [published, setPublished] = useState(!!product?.published);
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [problem, setProblem] = useState('');
  const [confirm, setConfirm] = useState<'archive' | 'restore'>();
  const archived = !!product?.archived;
  const titleId = useId();

  useEffect(() => { listAll<AdminProduct>('admin/products/').then(setOptions).catch(() => setOptions([])); }, []);

  const label = (definition: SpecDefinition) => (lang === 'km' && definition.label_km ? definition.label_km : definition.label) + (definition.unit ? ` (${definition.unit})` : '');
  const setSpec = (key: string, change: Partial<SpecInput>) => setSpecs((current) => ({ ...current, [key]: { ...(current[key] ?? { value: '', unknown: false }), ...change } }));
  const setRow = (key: string, change: Partial<VariantRow>) => setRows((current) => current.map((row) => row.key === key ? { ...row, ...change } : row));
  const activeRows = rows.filter((row) => row.active);
  const checklist = [
    { ok: photoUrls(images).length > 0, text: tr('At least one photo', 'យ៉ាងហោចណាស់រូបថតមួយ') },
    { ok: activeRows.length > 0 && activeRows.every((row) => Number(row.price) > 0), text: tr('Active variants with prices above zero', 'ប្រភេទរងសកម្មមានតម្លៃលើសសូន្យ') },
    { ok: new Set(activeRows.map((row) => row.currency)).size <= 1, text: tr('One currency for all active variants', 'រូបិយប័ណ្ណតែមួយសម្រាប់ប្រភេទរងសកម្មទាំងអស់') },
  ];

  function specPayload() {
    const values: Record<string, string | number | boolean | null> = {};
    for (const definition of meta.specifications) {
      const input = specs[definition.key];
      if (!input) continue;
      if (input.unknown) { values[definition.key] = null; continue; }
      const text = input.value.trim();
      if (!text) continue;
      if (definition.kind === 'NUMBER') {
        const number = Number(text);
        if (!Number.isFinite(number)) throw new Error(label(definition) + ': ' + tr('enter a number.', 'បញ្ចូលលេខ។'));
        values[definition.key] = number;
      } else values[definition.key] = definition.kind === 'BOOLEAN' ? text === 'true' : text;
    }
    return values;
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (uploading || busy) return;
    setBusy(true); setProblem('');
    const form = new FormData(event.currentTarget);
    try {
      const payload = {
        title: form.get('title'), title_km: form.get('title_km'), brand: form.get('brand'), category: form.get('category'),
        description: form.get('description'), description_km: form.get('description_km'),
        feature: form.has('feature') ? product?.feature || 'Featured' : '', published: archived ? false : published,
        images: photoUrls(images), compatible_products: compatible, specifications: specPayload(),
        variants: rows.map((row) => ({
          id: row.id, sku: row.sku.trim(), barcode: row.barcode.trim() || null, name: row.name.trim(), condition: row.condition, storage: row.storage, ram: row.ram, color: row.color,
          price: row.price, currency: row.currency, warranty_months: Number(row.warranty_months || 0), warranty_terms: row.warranty_terms,
          track_serial: row.track_serial, active: row.active, ...(seeCost && row.cost !== '' ? { cost: row.cost } : {}),
        })),
      };
      await api('admin/products/' + (product ? product.slug + '/' : ''), { method: product ? 'PATCH' : 'POST', json: payload });
      onDone(product ? tr('Product saved.', 'បានរក្សាទុកផលិតផល។') : tr('Product added.', 'បានបន្ថែមផលិតផល។'));
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }

  async function changeArchive(archive: boolean) {
    if (!product) return;
    setBusy(true); setProblem('');
    try {
      await api('admin/products/' + product.slug + '/', { method: 'PATCH', json: { archived: archive } });
      onDone(archive ? tr('Product archived.', 'បានដាក់ផលិតផលក្នុងបណ្ណសារ។') : tr('Product restored as a draft.', 'បានស្ដារផលិតផលជាសេចក្ដីព្រាង។'));
    } catch (error) { setProblem((error as Error).message); setConfirm(undefined); }
    finally { setBusy(false); }
  }

  const term = compatSearch.trim().toLowerCase();
  const choices = options.filter((option) => option.slug !== product?.slug);
  const listed = [...choices.filter((option) => compatible.includes(option.slug)), ...choices.filter((option) => !compatible.includes(option.slug) && (!term || option.name.toLowerCase().includes(term))).slice(0, 30)];
  const missing = compatible.filter((slug) => !choices.some((option) => option.slug === slug));

  return <form className="panel form-stack catalog-editor" onSubmit={save} aria-labelledby={titleId}>
    <div className="section-title">
      <h2 id={titleId}>{product ? tr('Edit product', 'កែសម្រួលផលិតផល') + ' · ' + product.name : tr('Add product', 'បន្ថែមផលិតផល')}</h2>
      {product && <StatusBadge product={product} />}
    </div>
    {archived && <p className="muted">{tr('This product is archived. You can edit it, but it stays hidden until you restore it.', 'ផលិតផលនេះនៅក្នុងបណ្ណសារ។ អាចកែសម្រួលបាន ប៉ុន្តែនៅតែលាក់រហូតដល់ស្ដារវិញ។')}</p>}

    <fieldset className="editor-section"><legend>{tr('Details', 'ព័ត៌មានលម្អិត')}</legend>
      <div className="field-group">
        <Field label={tr('Product title', 'ចំណងជើងផលិតផល')}><input name="title" defaultValue={product?.title} required maxLength={180} /></Field>
        <Field label={tr('Khmer title', 'ចំណងជើងខ្មែរ')}><input name="title_km" defaultValue={product?.title_km} maxLength={180} lang="km" /></Field>
        <Field label={tr('Brand', 'ម៉ាក')}><select name="brand" defaultValue={product?.brand_slug || ''} required><option value="">—</option>{meta.brands.map((entry) => <option key={entry.slug} value={entry.slug}>{entry.name}</option>)}</select></Field>
        <Field label={tr('Category', 'ប្រភេទ')}><select name="category" defaultValue={product?.category_slug || ''} required><option value="">—</option>{meta.categories.map((entry) => <option key={entry.slug} value={entry.slug}>{lang === 'km' && entry.name_km ? entry.name_km : entry.name}</option>)}</select></Field>
      </div>
      <div className="field-group">
        <Field label={tr('Description', 'ការពិពណ៌នា')}><textarea name="description" defaultValue={product?.description} rows={3} /></Field>
        <Field label={tr('Khmer description', 'ការពិពណ៌នាខ្មែរ')}><textarea name="description_km" defaultValue={product?.description_km} rows={3} lang="km" /></Field>
      </div>
      <label className="check-field"><input type="checkbox" name="feature" defaultChecked={!!product?.feature} />{tr('Show in featured products', 'បង្ហាញក្នុងផលិតផលពិសេស')}</label>
    </fieldset>

    <fieldset className="editor-section"><legend>{tr('Photos', 'រូបថត')}</legend>
      <PhotoLinks value={images} onChange={setImages} purpose="catalog" busy={uploading} setBusy={setUploading} />
    </fieldset>

    <fieldset className="editor-section"><legend>{tr('Specifications', 'លក្ខណៈបច្ចេកទេស')}</legend>
      <p className="muted">{tr('Leave a field empty to skip it. Tick “Not stated” when the maker does not publish the value; customers then see it as unknown.', 'ទុកចន្លោះទទេដើម្បីរំលង។ ធីក «មិនបានបញ្ជាក់» ពេលក្រុមហ៊ុនមិនផ្សព្វផ្សាយតម្លៃនេះ អតិថិជននឹងឃើញថាមិនស្គាល់។')}</p>
      {!meta.specifications.length ? <p className="muted">{tr('No specifications are defined yet. Add them under Reference data.', 'មិនទាន់មានលក្ខណៈបច្ចេកទេស។ បន្ថែមនៅផ្នែកទិន្នន័យយោង។')}</p>
        : <div className="spec-grid">{meta.specifications.map((definition) => {
          const input = specs[definition.key] || { value: '', unknown: false };
          return <div className="spec-row" key={definition.key}>
            {definition.kind === 'BOOLEAN'
              ? <Field label={label(definition)}><select value={input.unknown ? 'unknown' : input.value} onChange={(event) => setSpec(definition.key, event.target.value === 'unknown' ? { unknown: true, value: '' } : { unknown: false, value: event.target.value })}>
                <option value="">—</option><option value="true">{tr('Yes', 'បាទ/ចាស')}</option><option value="false">{tr('No', 'ទេ')}</option><option value="unknown">{tr('Not stated', 'មិនបានបញ្ជាក់')}</option>
              </select></Field>
              : <>
                <Field label={label(definition)}><input type={definition.kind === 'NUMBER' ? 'number' : 'text'} step="any" maxLength={200} value={input.value} disabled={input.unknown}
                  onChange={(event) => setSpec(definition.key, { value: event.target.value })} /></Field>
                <label className="check-field compact"><input type="checkbox" checked={input.unknown} onChange={(event) => setSpec(definition.key, { unknown: event.target.checked })} />{tr('Not stated', 'មិនបានបញ្ជាក់')}</label>
              </>}
          </div>;
        })}</div>}
    </fieldset>

    <fieldset className="editor-section"><legend>{tr('Variants', 'ប្រភេទរង')}</legend>
      <p className="muted">{tr('Each variant is one configuration with its own SKU. Stock is counted in Inventory, not here. Turn a variant off instead of deleting it.', 'ប្រភេទរងនីមួយៗជាការកំណត់មួយមាន SKU ផ្ទាល់។ ស្តុកត្រូវរាប់នៅផ្នែកស្តុក មិនមែនទីនេះទេ។ បិទប្រភេទរងជំនួសឱ្យការលុប។')}</p>
      {rows.map((row, index) => <fieldset className="variant-card" key={row.key}>
        <legend>{tr('Variant', 'ប្រភេទរង')} {index + 1}{row.sku ? ' · ' + row.sku.toUpperCase() : ''}{!row.active ? ' · ' + tr('off', 'បិទ') : ''}</legend>
        <div className="field-group">
          <Field label="SKU"><input value={row.sku} required pattern="[A-Za-z0-9][A-Za-z0-9._\-]*" maxLength={80} onChange={(event) => setRow(row.key, { sku: event.target.value })} title={tr('Letters, digits, dot, dash or underscore', 'អក្សរ លេខ ចំណុច សញ្ញាដក ឬ _')} /></Field>
          <Field label={tr('Barcode (optional)', 'បាកូដ (ជាជម្រើស)')}><input value={row.barcode} pattern="[A-Za-z0-9\-]*" maxLength={64} inputMode="numeric" autoComplete="off"
            onChange={(event) => setRow(row.key, { barcode: event.target.value })} title={tr('Digits, letters or dash, as printed under the bars', 'លេខ អក្សរ ឬសញ្ញាដក ដូចបានបោះពុម្ពក្រោមបាកូដ')} /></Field>
          <Field label={tr('Variant name', 'ឈ្មោះប្រភេទរង')}><input value={row.name} required maxLength={120} onChange={(event) => setRow(row.key, { name: event.target.value })} /></Field>
          <Field label={tr('Condition', 'សភាព')}><select value={row.condition} onChange={(event) => setRow(row.key, { condition: event.target.value })}><option value="NEW">{tr('New', 'ថ្មី')}</option><option value="USED">{tr('Pre-owned', 'មួយទឹក')}</option></select></Field>
          <Field label={tr('Storage', 'ទំហំផ្ទុក')}><input value={row.storage} maxLength={40} onChange={(event) => setRow(row.key, { storage: event.target.value })} /></Field>
          <Field label="RAM"><input value={row.ram} maxLength={40} onChange={(event) => setRow(row.key, { ram: event.target.value })} /></Field>
          <Field label={tr('Colour', 'ពណ៌')}><input value={row.color} maxLength={60} onChange={(event) => setRow(row.key, { color: event.target.value })} /></Field>
          <Field label={tr('Price', 'តម្លៃ')}><input type="number" min="0.01" step={row.currency === 'KHR' ? '1' : '0.01'} value={row.price} required onChange={(event) => setRow(row.key, { price: event.target.value })} /></Field>
          <Field label={tr('Currency', 'រូបិយប័ណ្ណ')}><select value={row.currency} onChange={(event) => setRow(row.key, { currency: event.target.value })}><option value="USD">USD</option><option value="KHR">KHR</option></select></Field>
          {seeCost && <Field label={tr('Cost', 'ថ្លៃដើម')}><input type="number" min="0" step={row.currency === 'KHR' ? '1' : '0.01'} value={row.cost} onChange={(event) => setRow(row.key, { cost: event.target.value })} /></Field>}
          <Field label={tr('Warranty months', 'ខែធានា')}><input type="number" min="0" max="120" value={row.warranty_months} onChange={(event) => setRow(row.key, { warranty_months: event.target.value })} /></Field>
          <Field label={tr('Warranty terms', 'លក្ខខណ្ឌធានា')} className="wide"><input value={row.warranty_terms} maxLength={500} onChange={(event) => setRow(row.key, { warranty_terms: event.target.value })} /></Field>
        </div>
        <div className="button-row">
          <label className="check-field"><input type="checkbox" checked={row.track_serial} onChange={(event) => setRow(row.key, { track_serial: event.target.checked })} />{tr('Serialized (IMEI or serial per unit)', 'តាមដានលេខស៊េរី (IMEI ឬលេខស៊េរីក្នុងមួយគ្រឿង)')}</label>
          <label className="check-field"><input type="checkbox" checked={row.active} onChange={(event) => setRow(row.key, { active: event.target.checked })} />{tr('On sale', 'កំពុងលក់')}</label>
          {!row.id && rows.length > 1 && <button type="button" className="plain-button" onClick={() => setRows((current) => current.filter((item) => item.key !== row.key))}>{tr('Remove this new variant', 'ដកប្រភេទរងថ្មីនេះចេញ')}</button>}
        </div>
      </fieldset>)}
      <button type="button" className="button secondary" onClick={() => setRows((current) => [...current, newRow(current[0]?.currency)])}><Plus size={17} aria-hidden="true" />{tr('Add variant', 'បន្ថែមប្រភេទរង')}</button>
    </fieldset>

    <fieldset className="editor-section"><legend>{tr('Compatible with', 'ត្រូវគ្នាជាមួយ')}</legend>
      <p className="muted">{tr('Only products ticked here are shown as compatible. Leave all unticked when nothing is confirmed.', 'មានតែផលិតផលដែលបានធីកនៅទីនេះទេដែលបង្ហាញថាត្រូវគ្នា។ ទុកទទេពេលមិនទាន់បញ្ជាក់។')}</p>
      <Field label={tr('Find a product', 'ស្វែងរកផលិតផល')}><input type="search" value={compatSearch} onChange={(event) => setCompatSearch(event.target.value)} /></Field>
      <p className="muted" role="status">{tr(`${compatible.length} selected`, `បានជ្រើស ${compatible.length}`)}</p>
      <div className="compat-list">
        {listed.map((option) => <label className="check-field" key={option.slug}><input type="checkbox" checked={compatible.includes(option.slug)}
          onChange={(event) => setCompatible((current) => event.target.checked ? [...current, option.slug] : current.filter((slug) => slug !== option.slug))} />
          {option.name}<small className="muted">{typeof option.category === 'string' ? option.category : ''}</small></label>)}
        {missing.map((slug) => <label className="check-field" key={slug}><input type="checkbox" checked onChange={() => setCompatible((current) => current.filter((item) => item !== slug))} />{slug}<small className="muted">{tr('archived', 'ក្នុងបណ្ណសារ')}</small></label>)}
      </div>
    </fieldset>

    <fieldset className="editor-section"><legend>{tr('Visibility', 'ភាពមើលឃើញ')}</legend>
      <label className="check-field"><input type="checkbox" checked={published && !archived} disabled={archived} onChange={(event) => setPublished(event.target.checked)} />{tr('Published in the shop', 'បានផ្សាយក្នុងហាង')}</label>
      {published && !archived && <ul className="publish-checklist" aria-label={tr('Needed before publishing', 'តម្រូវមុនពេលផ្សាយ')}>
        {checklist.map((item) => <li key={item.text} className={item.ok ? 'ok' : 'missing'}>{item.ok ? '✓ ' : '✗ '}{item.text}<span className="sr-only">{item.ok ? tr(' (done)', ' (រួចរាល់)') : tr(' (missing)', ' (ខ្វះ)')}</span></li>)}
      </ul>}
    </fieldset>

    <ErrorBox>{problem}</ErrorBox>
    <div className="button-row">
      <button className="button primary" disabled={busy || uploading}>{busy ? tr('Saving…', 'កំពុងរក្សាទុក…') : tr('Save product', 'រក្សាទុកផលិតផល')}</button>
      <button type="button" className="button secondary" disabled={busy || uploading} onClick={onCancel}>{tr('Cancel', 'បោះបង់')}</button>
      {product && (archived
        ? <button type="button" className="button secondary" disabled={busy} onClick={() => setConfirm('restore')}><RotateCcw size={17} aria-hidden="true" />{tr('Restore', 'ស្ដារវិញ')}</button>
        : <button type="button" className="button danger" disabled={busy} onClick={() => setConfirm('archive')}><Archive size={17} aria-hidden="true" />{tr('Archive', 'ដាក់ក្នុងបណ្ណសារ')}</button>)}
    </div>
    <ConfirmDialog open={!!confirm} busy={busy} danger={confirm === 'archive'}
      title={confirm === 'archive' ? tr('Archive this product?', 'ដាក់ផលិតផលនេះក្នុងបណ្ណសារ?') : tr('Restore this product?', 'ស្ដារផលិតផលនេះវិញ?')}
      confirmLabel={confirm === 'archive' ? tr('Archive', 'ដាក់ក្នុងបណ្ណសារ') : tr('Restore', 'ស្ដារវិញ')}
      onCancel={() => setConfirm(undefined)} onConfirm={() => void changeArchive(confirm === 'archive')}>
      <p>{confirm === 'archive'
        ? tr(`${product?.name} leaves the shop and POS. Orders, stock and history are kept. Unsaved edits on this form are discarded.`, `${product?.name} នឹងចេញពីហាង និង POS។ ការបញ្ជាទិញ ស្តុក និងប្រវត្តិត្រូវបានរក្សាទុក។ ការកែសម្រួលមិនទាន់រក្សាទុកនឹងបាត់។`)
        : tr(`${product?.name} returns as a draft. Publish it when it is ready.`, `${product?.name} នឹងត្រឡប់ជាសេចក្ដីព្រាង។ ផ្សាយពេលរួចរាល់។`)}</p>
    </ConfirmDialog>
  </form>;
}

type ReferenceKind = 'brands' | 'categories' | 'spec-definitions';
type ReferenceRow = Record<string, string | number | undefined>;

function ReferenceData({ meta, reload }: { meta: Metadata; reload: () => Promise<void> }) {
  const { tr } = useStore();
  const kinds: { kind: ReferenceKind; title: string; rows: ReferenceRow[]; id: string }[] = [
    { kind: 'brands', title: tr('Brands', 'ម៉ាក'), rows: meta.brands, id: 'slug' },
    { kind: 'categories', title: tr('Categories', 'ប្រភេទ'), rows: meta.categories, id: 'slug' },
    { kind: 'spec-definitions', title: tr('Specifications', 'លក្ខណៈបច្ចេកទេស'), rows: meta.specifications, id: 'key' },
  ];
  return <section className="panel form-stack" aria-labelledby="reference-title">
    <h2 id="reference-title">{tr('Reference data', 'ទិន្នន័យយោង')}</h2>
    <p className="muted">{tr('Names and labels can be corrected at any time. Slugs and keys are fixed once created because links and saved values use them.', 'ឈ្មោះ និងស្លាកអាចកែបានគ្រប់ពេល។ Slug និង key មិនអាចប្ដូរបានទេ ព្រោះតំណ និងតម្លៃដែលបានរក្សាទុកប្រើវា។')}</p>
    {kinds.map((entry) => <details key={entry.kind} className="reference-block"><summary>{entry.title} <span className="muted">({entry.rows.length})</span></summary>
      <ReferenceList kind={entry.kind} rows={entry.rows} idField={entry.id} reload={reload} />
    </details>)}
  </section>;
}

function ReferenceList({ kind, rows, idField, reload }: { kind: ReferenceKind; rows: ReferenceRow[]; idField: string; reload: () => Promise<void> }) {
  const { tr } = useStore();
  const [editing, setEditing] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [notice, setNotice] = useState('');
  const kindLabels: Record<string, string> = { TEXT: tr('Text', 'អត្ថបទ'), NUMBER: tr('Number', 'លេខ'), BOOLEAN: tr('Yes or no', 'បាទ/ចាស ឬ ទេ') };
  const fields: { name: string; label: string; type?: 'number' | 'kind'; km?: boolean; required?: boolean }[] = kind === 'brands'
    ? [{ name: 'name', label: tr('Name', 'ឈ្មោះ'), required: true }]
    : kind === 'categories'
      ? [{ name: 'name', label: tr('Name', 'ឈ្មោះ'), required: true }, { name: 'name_km', label: tr('Khmer name', 'ឈ្មោះខ្មែរ'), km: true }]
      : [{ name: 'label', label: tr('Label', 'ស្លាក'), required: true }, { name: 'label_km', label: tr('Khmer label', 'ស្លាកខ្មែរ'), km: true },
        { name: 'kind', label: tr('Type', 'ប្រភេទ'), type: 'kind' }, { name: 'unit', label: tr('Unit', 'ឯកតា') }, { name: 'position', label: tr('Order', 'លំដាប់'), type: 'number' }];
  const idLabel = idField === 'key' ? tr('Key (lowercase, e.g. battery_mah)', 'Key (អក្សរតូច ឧ. battery_mah)') : tr('Slug (e.g. smartphones)', 'Slug (ឧ. smartphones)');
  const idPattern = idField === 'key' ? '[a-z][a-z0-9_]*' : '[a-z0-9][a-z0-9-]*';

  async function submit(event: FormEvent<HTMLFormElement>, row?: ReferenceRow) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    setBusy(true); setProblem(''); setNotice('');
    try {
      await api('admin/' + kind + '/' + (row ? encodeURIComponent(String(row[idField])) + '/' : ''), { method: row ? 'PATCH' : 'POST', json: values });
      await reload();
      setEditing(undefined);
      if (!row) form.reset();
      setNotice(row ? tr('Saved.', 'បានរក្សាទុក។') : tr('Added.', 'បានបន្ថែម។'));
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }

  const input = (field: typeof fields[number], row?: ReferenceRow) => field.type === 'kind'
    ? <select name={field.name} defaultValue={String(row?.[field.name] ?? 'TEXT')}>{Object.entries(kindLabels).map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select>
    : <input name={field.name} type={field.type === 'number' ? 'number' : 'text'} min={field.type === 'number' ? 0 : undefined} required={field.required}
      defaultValue={row?.[field.name] ?? (field.type === 'number' ? (rows.length + 1) * 10 : '')} lang={field.km ? 'km' : undefined} />;

  return <div className="form-stack">
    {rows.length > 0 && <TableScroll label={tr('Reference table', 'តារាងទិន្នន័យយោង')}><table>
      <thead><tr><th scope="col">{idField === 'key' ? 'Key' : 'Slug'}</th>{fields.map((field) => <th key={field.name} scope="col">{field.label}</th>)}<th scope="col"><span className="sr-only">{tr('Edit', 'កែសម្រួល')}</span></th></tr></thead>
      <tbody>{rows.map((row) => {
        const id = String(row[idField]);
        return editing === id
          ? <tr key={id}><td colSpan={fields.length + 2}><form className="inline-form" onSubmit={(event) => void submit(event, row)} aria-label={tr('Edit ', 'កែសម្រួល ') + id}>
            <span className="muted">{id}</span>{fields.map((field) => <Field key={field.name} label={field.label}>{input(field, row)}</Field>)}
            <button className="button primary" disabled={busy}>{tr('Save', 'រក្សាទុក')}</button><button type="button" className="button secondary" onClick={() => setEditing(undefined)}>{tr('Cancel', 'បោះបង់')}</button>
          </form></td></tr>
          : <tr key={id}><td><code>{id}</code></td>{fields.map((field) => <td key={field.name}>{field.type === 'kind' ? kindLabels[String(row[field.name])] : row[field.name] === '' || row[field.name] == null ? '—' : row[field.name]}</td>)}
            <td><button type="button" className="plain-button" onClick={() => { setProblem(''); setEditing(id); }}>{tr('Edit', 'កែសម្រួល')}<span className="sr-only"> {id}</span></button></td></tr>;
      })}</tbody>
    </table></TableScroll>}
    {!rows.length && <p className="muted">{tr('None yet.', 'មិនទាន់មាន។')}</p>}
    <form className="inline-form" onSubmit={(event) => void submit(event)} aria-label={tr('Add new', 'បន្ថែមថ្មី')}>
      <Field label={idLabel}><input name={idField} required pattern={idPattern} maxLength={idField === 'key' ? 40 : 100} /></Field>
      {fields.map((field) => <Field key={field.name} label={field.label}>{input(field)}</Field>)}
      <button className="button secondary" disabled={busy}><Plus size={17} aria-hidden="true" />{tr('Add', 'បន្ថែម')}</button>
    </form>
    {notice && <p className="success-note" role="status">{notice}</p>}
    <ErrorBox>{problem}</ErrorBox>
  </div>;
}
