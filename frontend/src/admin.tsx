import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { ArrowUpRight, BarChart3, Bell, Boxes, ClipboardList, CreditCard, Download, LayoutDashboard, Package, PackageSearch, Printer, Search, ShieldCheck, Truck, UserPlus, Users, Wallet } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { PasswordField } from './auth';
import { amount, api, listAll, newKey, statusName, type Order, type Product, type Shift, type Variant } from './api';
import { OrderTable } from './customer';
import { NotificationDeliveries } from './notificationDeliveries';
import { PhotoLinks, photoUrls } from './photoLinks';
import { adminSections, has, type AdminGroup } from './access';
import { Overview } from './dashboard';
import { StaffGate } from './pos';
import { SerializedCount } from './SerializedCount';
import { ReceiptDevices } from './receiptDevices';
import { useStore } from './store';
import { ErrorBox, Field, PageTitle, TableScroll } from './ui';

type Inventory = { id: number; sku: string; variant: number; product: string; name: string; location: string; on_hand: number; reserved: number; available: number; low_stock_threshold: number; track_serial: boolean; quarantined: number };
type Unit = { id: number; serial_number: string; status: string; condition_grade: string; battery_health?: number };
type Supplier = { id: number; name: string; email: string; phone: string };
type Purchase = { id: number; number: string; supplier_name: string; status: string; lines: { id: number; variant: number; sku: string; quantity: number; received: number; unit_cost?: string }[] };
type Adjustment = { id: number; inventory: number; sku: string; observed_available: number; counted_available: number; reason: string; status: string };
type ReportRow = Record<string, string | number> & { period: string; channel: string; currency: string };
type Payment = { id: number; order_id: number; provider_reference: string; currency: string; amount: string; status: string; reason?: string };
type Remittance = { id: number; order_id: number; reference: string; currency: string; amount: string; expected_amount: string; discrepancy: string };
type Member = { id: number; username: string; first_name?: string; last_name?: string; email?: string | null; role: string; permissions: Record<string, boolean>; is_active: boolean; last_login?: string | null };
type MetaEntry = { name: string; slug: string };
type Metadata = { brands: MetaEntry[]; categories: MetaEntry[] };

function useRows<T>(url: string) {
  const [data, setData] = useState<T[]>([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  async function load() {
    setLoading(true); setError('');
    try { setData(await listAll<T>(url)); }
    catch (problem) { setError((problem as Error).message); }
    finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, [url]);
  return { data, setData, error, loading, load };
}

function State({ loading, error, empty }: { loading: boolean; error: string; empty: boolean }) {
  const { tr } = useStore();
  if (loading) return <p role="status">{tr('Loading…', 'កំពុងផ្ទុក…')}</p>;
  if (error) return <ErrorBox>{error}</ErrorBox>;
  return empty ? <p className="muted">{tr('No records found.', 'រកមិនឃើញកំណត់ត្រា។')}</p> : null;
}

function DataTable({ heading, items }: { heading: string[]; items: { id: string | number; values: ReactNode[] }[] }) {
  const { tr } = useStore();
  if (!items.length) return null;
  return <TableScroll label={tr('Table', 'តារាង') + ' · ' + heading.slice(0, 2).join(' / ')}><table><thead><tr>{heading.map((cell) => <th key={cell} scope="col">{cell}</th>)}</tr></thead>
    <tbody>{items.map((item) => <tr key={item.id}>{item.values.map((value, index) => <td key={heading[index]}>{value}</td>)}</tr>)}</tbody></table></TableScroll>;
}

export function Admin() {
  return <StaffGate page="admin"><Workspace /></StaffGate>;
}

const sectionIcons: Record<string, ReactNode> = {
  overview: <LayoutDashboard size={18} />, orders: <ClipboardList size={18} />, payments: <CreditCard size={18} />, shifts: <Wallet size={18} />,
  reports: <BarChart3 size={18} />, inventory: <Boxes size={18} />, catalog: <PackageSearch size={18} />, purchases: <Truck size={18} />,
  notifications: <Bell size={18} />, audit: <ShieldCheck size={18} />, staff: <Users size={18} />,
};

function Workspace() {
  const { user, tr, lang } = useStore();
  const [params] = useSearchParams();
  const sections = adminSections(user);
  const screens: Record<string, ReactNode> = {
    overview: <Overview />, orders: <Orders />, inventory: <Stock />, catalog: <CatalogAdmin />, purchases: <Purchases />, reports: <Reports />,
    payments: <Payments />, notifications: <NotificationDeliveries />, shifts: <CashShifts />, audit: <Audit />, staff: <StaffMembers />,
  };
  const groups: { value: AdminGroup; name?: string }[] = [
    { value: 'overview' }, { value: 'sales', name: tr('Sales', 'ការលក់') },
    { value: 'stock', name: tr('Stock & catalog', 'ស្តុក និងកាតាឡុក') }, { value: 'system', name: tr('System', 'ប្រព័ន្ធ') },
  ];
  const current = sections.find((section) => section.value === params.get('tab')) || sections[0];
  return <section className="wrap page workspace admin-page">
    <PageTitle detail={current && (lang === 'km' ? current.km : current.en)} actions={has(user, 'create_pos', ['MANAGER', 'CASHIER']) && <Link className="button primary" to="/pos"><Wallet size={17} />{tr('Open POS', 'បើក POS')}<ArrowUpRight size={17} /></Link>}>{tr('Store admin', 'គ្រប់គ្រងហាង')}</PageTitle>
    {current ? <div className="dash-layout">
      <nav className="side-nav" aria-label={tr('Admin sections', 'ផ្នែកគ្រប់គ្រង')}>
        {groups.map((group) => {
          const items = sections.filter((section) => section.group === group.value);
          if (!items.length) return null;
          return <div key={group.value} className="side-nav-group">
            {group.name && <p className="side-nav-title" id={'admin-group-' + group.value}>{group.name}</p>}
            <ul aria-labelledby={group.name ? 'admin-group-' + group.value : undefined}>{items.map((section) => <li key={section.value}>
              <Link to={'/admin?tab=' + section.value} aria-current={section.value === current.value ? 'page' : undefined}>{sectionIcons[section.value]}<span>{lang === 'km' ? section.km : section.en}</span></Link>
            </li>)}</ul>
          </div>;
        })}
      </nav>
      <div className="dash-content" key={current.value + ':' + (params.get('q') ?? '')}>{screens[current.value]}</div>
    </div> : <p>{tr('Your staff role has no administration permissions.', 'គណនីអ្នកមិនមានសិទ្ធិគ្រប់គ្រងទេ។')}</p>}
  </section>;
}

function Orders() {
  const { tr } = useStore();
  const { data, loading, error } = useRows<Order>('orders/');
  const [params] = useSearchParams();
  const [search, setSearch] = useState(() => params.get('q') || '');
  const [channel, setChannel] = useState('');
  const filtered = data.filter((entry) => entry.number.toLowerCase().includes(search.trim().toLowerCase()) && (!channel || (entry.sales_channel || entry.channel) === channel));
  return <section className="panel form-stack"><h2>{tr('Orders', 'ការបញ្ជាទិញ')}</h2><div className="inline-form">
    <Field label={tr('Order number', 'លេខបញ្ជាទិញ')}><span className="input-icon"><Search size={18} /><input type="search" value={search} onChange={(event) => setSearch(event.target.value)} /></span></Field>
    <Field label={tr('Channel', 'ឆានែល')}><select value={channel} onChange={(event) => setChannel(event.target.value)}><option value="">{tr('All channels', 'ឆានែលទាំងអស់')}</option><option value="ONLINE">{tr('Online', 'អនឡាញ')}</option><option value="POS">POS</option></select></Field>
  </div><State loading={loading} error={error} empty={!filtered.length} /><OrderTable orders={filtered} /></section>;
}

function Stock() {
  const { tr, user, refresh } = useStore();
  const stock = useRows<Inventory>('admin/inventory/');
  const [selected, setSelected] = useState<Inventory>();
  const [query, setQuery] = useState('');
  const [lowOnly, setLowOnly] = useState(false);
  const [view, setView] = useState<'units' | 'movements'>('units');
  function changed() { void stock.load(); void refresh(); }
  const filtered = stock.data.filter((item) => (!lowOnly || item.available <= item.low_stock_threshold) && (item.sku + ' ' + item.name).toLowerCase().includes(query.trim().toLowerCase()));
  return <div className="stack">
    <section className="panel form-stack"><h2><Package size={23} /> {tr('Stock balances', 'បរិមាណស្តុក')}</h2>
      <div className="inline-form"><Field label={tr('Product or SKU', 'ផលិតផល ឬ SKU')}><span className="input-icon"><Search size={18} /><input type="search" value={query} onChange={(event) => setQuery(event.target.value)} /></span></Field>
        <label className="check-field"><input type="checkbox" checked={lowOnly} onChange={(event) => setLowOnly(event.target.checked)} />{tr('Low stock only', 'ស្តុកទាបប៉ុណ្ណោះ')}</label></div>
      <State loading={stock.loading} error={stock.error} empty={!filtered.length} />
      <DataTable heading={[tr('Product / SKU', 'ផលិតផល / SKU'), tr('Location', 'ទីតាំង'), tr('On hand', 'ក្នុងដៃ'), tr('Reserved', 'បានកក់'), tr('Available', 'មានស្តុក'), tr('Quarantine', 'ដាក់ដោយឡែក'), tr('Actions', 'សកម្មភាព')]}
        items={filtered.map((item) => ({ id: item.id, values: [<>{item.name}<small>{item.sku}</small></>, item.location, item.on_hand, item.reserved, <strong>{item.available}</strong>, item.quarantined,
          <div className="button-row">{item.track_serial && <button className="plain-button" onClick={() => { setSelected(item); setView('units'); }}>{tr('Devices', 'ឧបករណ៍')}</button>}{(has(user, 'manage_inventory') || has(user, 'request_adjustment')) && <button className="plain-button" onClick={() => { setSelected(item); setView('movements'); }}>{tr('Movements', 'ចលនាស្តុក')}</button>}</div>] }))} />
    </section>
    {selected && (view === 'units' ? <Units key={selected.id} inventory={selected} close={() => setSelected(undefined)} /> : <MovementHistory key={selected.id} inventory={selected} close={() => setSelected(undefined)} />)}
    {has(user, 'request_adjustment') && <Adjustments inventory={stock.data} changed={changed} />}
    {(has(user, 'request_adjustment') || has(user, 'manage_inventory')) && <SerializedCount inventory={stock.data.filter((item) => item.track_serial)} changed={changed} />}
  </div>;
}

function Units({ inventory, close }: { inventory: Inventory; close: () => void }) {
  const { tr } = useStore();
  const units = useRows<Unit>('admin/inventory/' + inventory.id + '/units/');
  return <section className="panel form-stack"><h2>{inventory.sku} · {tr('Devices', 'ឧបករណ៍')}</h2><State loading={units.loading} error={units.error} empty={!units.data.length} />
    <DataTable heading={['ID', tr('Serial', 'លេខស៊េរី'), tr('Status', 'ស្ថានភាព'), tr('Grade', 'ចំណាត់ថ្នាក់'), tr('Battery', 'ថ្ម')]} items={units.data.map((unit) => ({ id: unit.id, values: [unit.id, unit.serial_number, statusName(unit.status), unit.condition_grade || '—', unit.battery_health == null ? '—' : unit.battery_health + '%'] }))} />
    <button className="button secondary" type="button" onClick={close}>{tr('Close', 'បិទ')}</button>
  </section>;
}

function MovementHistory({ inventory, close }: { inventory: Inventory; close: () => void }) {
  const { tr } = useStore();
  const movements = useRows<{ id: number; kind: string; quantity: number; reason: string; reference: string; created_at: string }>('admin/inventory/' + inventory.id + '/movements/');
  return <section className="panel form-stack"><h2>{inventory.sku} · {tr('Stock movements', 'ចលនាស្តុក')}</h2><State loading={movements.loading} error={movements.error} empty={!movements.data.length} />
    <DataTable heading={[tr('Event', 'ព្រឹត្តិការណ៍'), tr('Quantity', 'ចំនួន'), tr('Reason', 'មូលហេតុ'), tr('Reference', 'ឯកសារយោង'), tr('Time', 'ពេលវេលា')]} items={movements.data.map((entry) => ({ id: entry.id, values: [statusName(entry.kind), entry.quantity, entry.reason, entry.reference, new Date(entry.created_at).toLocaleString()] }))} />
    <button className="button secondary" type="button" onClick={close}>{tr('Close', 'បិទ')}</button>
  </section>;
}

function Adjustments({ inventory, changed }: { inventory: Inventory[]; changed: () => void }) {
  const { tr, user } = useStore();
  const adjustments = useRows<Adjustment>('admin/adjustments/');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  async function save(path: string, json: Record<string, unknown>) {
    setBusy(true); setProblem('');
    try { await api(path, { json }); await adjustments.load(); changed(); }
    catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  return <section className="panel form-stack"><h2>{tr('Stock counts', 'ការរាប់ស្តុក')}</h2><ErrorBox>{problem}</ErrorBox>
    <form className="inline-form" onSubmit={(event) => { event.preventDefault(); void save('admin/adjustments/', Object.fromEntries(new FormData(event.currentTarget))); }}>
      <Field label={tr('Quantity-tracked stock', 'ស្តុកគិតតាមចំនួន')}><select name="inventory" required><option value="">—</option>{inventory.filter((item) => !item.track_serial).map((item) => <option key={item.id} value={item.id}>{item.sku} ({item.available})</option>)}</select></Field>
      <Field label={tr('Counted available', 'ចំនួនរាប់បាន')}><input name="counted_available" type="number" min="0" required /></Field>
      <Field label={tr('Reason', 'មូលហេតុ')}><input name="reason" required /></Field><button className="button secondary" disabled={busy}>{tr('Request adjustment', 'ស្នើកែតម្រូវ')}</button>
    </form>
    <State loading={adjustments.loading} error={adjustments.error} empty={!adjustments.data.length} />
    <DataTable heading={['SKU', tr('Available', 'មានស្តុក'), tr('Counted', 'បានរាប់'), tr('Reason', 'មូលហេតុ'), tr('Status', 'ស្ថានភាព')]} items={adjustments.data.map((entry) => ({ id: entry.id, values: [entry.sku, entry.observed_available, entry.counted_available, entry.reason, entry.status === 'PENDING' && has(user, 'manage_inventory') ? <div className="button-row">{['APPROVED', 'REJECTED'].map((decision) => <button type="button" key={decision} className="plain-button capital" disabled={busy} onClick={() => void save('admin/adjustments/' + entry.id + '/review/', { decision })}>{statusName(decision)}</button>)}</div> : statusName(entry.status)] }))} />
  </section>;
}

function CatalogAdmin() {
  const { tr, refresh, user, lang } = useStore();
  const catalog = useRows<Product>('admin/products/');
  const [meta, setMeta] = useState<Metadata>({ brands: [], categories: [] });
  const [selected, setSelected] = useState<Product>();
  const [editing, setEditing] = useState(false);
  const [search, setSearch] = useState('');
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [imageLinks, setImageLinks] = useState('');
  const [problem, setProblem] = useState('');
  const [variant, setVariant] = useState<Variant & { cost?: string }>();
  function metadata() { api<Metadata>('catalog/metadata/').then(setMeta).catch((error) => setProblem(error.message)); }
  useEffect(metadata, []);
  const matches = catalog.data.filter((item) => item.name.toLowerCase().includes(search.trim().toLowerCase()));
  async function saveReference(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setProblem('');
    const form = event.currentTarget;
    const { type, ...fields } = Object.fromEntries(new FormData(form));
    try { await api('admin/' + type + '/', { json: fields }); metadata(); form.reset(); }
    catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (uploading) return;
    setBusy(true); setProblem('');
    const form = new FormData(event.currentTarget);
    const { sku, variant_name, price, cost, storage, ram, color, condition, warranty_months, warranty_terms, currency, ...product } = Object.fromEntries(form);
    try {
      const payload = {
        ...product, feature: form.has('feature') ? selected?.feature || 'Featured' : '', published: form.has('published'),
        images: photoUrls(imageLinks),
        compatible_products: String(form.get('compatible_products') || '').split(',').map((slug) => slug.trim()).filter(Boolean),
        specifications: JSON.parse(String(form.get('specifications') || '{}')),
        variants: sku ? [{ id: variant?.id, sku, name: variant_name, price, cost: cost || undefined, storage, ram, color, condition, warranty_months, warranty_terms, currency, track_serial: form.has('track_serial') }] : undefined,
      };
      delete (payload as Record<string, unknown>).track_serial;
      await api('admin/products/' + (selected ? selected.slug + '/' : ''), { method: selected ? 'PATCH' : 'POST', json: payload });
      setEditing(false); await catalog.load(); void refresh();
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  const start = (product?: Product) => {
    if (uploading || busy) return;
    setSelected(product); setVariant(product?.variants[0]);
    setImageLinks(product?.images?.filter((image) => typeof image === 'string').join('\n') || '');
    setEditing(true); setProblem('');
  };
  return <div className="stack">
    <section className="panel form-stack"><div className="section-title"><h2>{tr('Products', 'ផលិតផល')}</h2><button className="button primary" onClick={() => start()}>{tr('Add product', 'បន្ថែមផលិតផល')}</button></div>
      <Field label={tr('Search catalog', 'ស្វែងរកកាតាឡុក')}><input type="search" value={search} onChange={(event) => setSearch(event.target.value)} /></Field>
      <State loading={catalog.loading} error={catalog.error} empty={!matches.length} />
      <DataTable heading={[tr('Product', 'ផលិតផល'), tr('Variants', 'ប្រភេទរង'), tr('Price', 'តម្លៃ'), tr('Published', 'បានផ្សាយ'), tr('Edit', 'កែសម្រួល')]} items={matches.map((product) => ({ id: product.id, values: [product.name, product.variants.length, product.price ? amount(product.price, product.variants[0]?.currency, lang) : '—', product.published ? tr('Yes', 'បាទ/ចាស') : tr('No', 'ទេ'), <button type="button" className="plain-button" onClick={() => start(product)}>{tr('Edit', 'កែសម្រួល')}</button>] }))} />
    </section>
    <ErrorBox>{problem}</ErrorBox>
    {editing && <form key={selected?.id || 'new'} className="panel form-stack" onSubmit={save}>
      <h2>{selected ? tr('Edit product', 'កែសម្រួលផលិតផល') : tr('Add product', 'បន្ថែមផលិតផល')}</h2>
      <div className="field-group">
        <Field label={tr('Product title', 'ចំណងជើងផលិតផល')}><input name="title" defaultValue={selected?.title} required /></Field>
        <Field label={tr('Khmer title', 'ចំណងជើងខ្មែរ')}><input name="title_km" defaultValue={selected?.title_km} /></Field>
        <Field label={tr('Brand', 'ម៉ាក')}><select name="brand" defaultValue={selected?.brand_slug} required><option value="">—</option>{meta.brands.map((entry) => <option key={entry.slug} value={entry.slug}>{entry.name}</option>)}</select></Field>
        <Field label={tr('Category', 'ប្រភេទ')}><select name="category" defaultValue={selected?.category_slug} required><option value="">—</option>{meta.categories.map((entry) => <option key={entry.slug} value={entry.slug}>{entry.name}</option>)}</select></Field>
      </div>
      <div className="field-group"><Field label={tr('Description', 'ការពិពណ៌នា')}><textarea name="description" defaultValue={selected?.description} /></Field><Field label={tr('Khmer description', 'ការពិពណ៌នាខ្មែរ')}><textarea name="description_km" defaultValue={selected?.description_km} /></Field></div>
      <div className="field-group"><PhotoLinks value={imageLinks} onChange={setImageLinks} purpose="catalog" busy={uploading} setBusy={setUploading} /><Field label={tr('Compatible product slugs (comma-separated)', 'ផលិតផលដែលត្រូវគ្នា (បំបែកដោយក្បៀស)')}><textarea name="compatible_products" defaultValue={selected?.compatible_products?.join(', ')} /></Field><Field label={tr('Specifications (JSON object)', 'លក្ខណៈបច្ចេកទេស (JSON)')}><textarea name="specifications" defaultValue={JSON.stringify(selected?.specifications || {}, null, 2)} /></Field></div>
      <div className="button-row"><label className="check-field"><input type="checkbox" name="published" defaultChecked={selected?.published} />{tr('Published', 'បានផ្សាយ')}</label><label className="check-field"><input type="checkbox" name="feature" defaultChecked={!!selected?.feature} />{tr('Featured', 'ពិសេស')}</label></div>
      <h3>{tr('Variant', 'ប្រភេទរង')}</h3>
      {selected && <Field label={tr('Choose variant to update', 'ជ្រើសប្រភេទរងសម្រាប់កែសម្រួល')}><select value={variant?.id || ''} onChange={(event) => setVariant(selected.variants.find((item) => item.id === Number(event.target.value)))}><option value="">{tr('Add new variant', 'បន្ថែមប្រភេទរងថ្មី')}</option>{selected.variants.map((item) => <option key={item.id} value={item.id}>{item.sku}</option>)}</select></Field>}
      <div className="field-group" key={variant?.id || 'new-variant'}>
        <Field label="SKU"><input name="sku" defaultValue={variant?.sku} required={!selected} /></Field>
        <Field label={tr('Variant name', 'ឈ្មោះប្រភេទរង')}><input name="variant_name" defaultValue={variant?.name} required={!selected} /></Field>
        <Field label={tr('Price', 'តម្លៃ')}><input name="price" type="number" step="0.01" min="0" defaultValue={variant?.price} required={!selected} /></Field>
        {has(user, 'see_cost') && <Field label={tr('Cost', 'ថ្លៃដើម')}><input name="cost" type="number" step="0.01" min="0" defaultValue={variant?.cost} /></Field>}
        <Field label={tr('Currency', 'រូបិយប័ណ្ណ')}><select name="currency" defaultValue={variant?.currency || 'USD'}><option>USD</option><option>KHR</option></select></Field>
        <Field label={tr('Condition', 'សភាព')}><select name="condition" defaultValue={variant?.condition || 'NEW'}><option value="NEW">{tr('New', 'ថ្មី')}</option><option value="USED">{tr('Pre-owned', 'មួយទឹក')}</option></select></Field>
        <Field label={tr('Color', 'ពណ៌')}><input name="color" defaultValue={variant?.color} /></Field>
        <Field label={tr('Storage', 'ទំហំផ្ទុក')}><input name="storage" defaultValue={variant?.storage} /></Field>
        <Field label="RAM"><input name="ram" defaultValue={variant?.ram} /></Field>
        <Field label={tr('Warranty months', 'ខែធានា')}><input name="warranty_months" type="number" min="0" defaultValue={variant?.warranty_months || 0} /></Field>
        <Field label={tr('Warranty terms', 'លក្ខខណ្ឌធានា')}><input name="warranty_terms" defaultValue={variant?.warranty_terms} /></Field>
        <label className="check-field"><input type="checkbox" name="track_serial" defaultChecked={variant?.track_serial} />{tr('Serialized', 'តាមដានលេខស៊េរី')}</label>
      </div>
      <div className="button-row"><button className="button primary" disabled={busy || uploading}>{tr('Save product', 'រក្សាទុកផលិតផល')}</button><button type="button" className="button secondary" disabled={uploading} onClick={() => setEditing(false)}>{tr('Cancel', 'បោះបង់')}</button></div>
    </form>}
    <details className="panel"><summary>{tr('Add a brand or category', 'បន្ថែមម៉ាក ឬប្រភេទ')}</summary><form className="inline-form" onSubmit={saveReference}>
      <Field label={tr('Type', 'ប្រភេទ')}><select name="type"><option value="brands">{tr('Brand', 'ម៉ាក')}</option><option value="categories">{tr('Category', 'ប្រភេទ')}</option></select></Field>
      <Field label={tr('Name', 'ឈ្មោះ')}><input name="name" required /></Field><Field label={tr('Slug', 'ឈ្មោះតំណ')}><input name="slug" required pattern="[A-Za-z0-9_-]+" /></Field><button className="button secondary" disabled={busy}>{tr('Add', 'បន្ថែម')}</button>
    </form></details>
  </div>;
}

function Purchases() {
  const { tr, user, products, refresh } = useStore();
  const purchases = useRows<Purchase>('admin/purchases/');
  const suppliers = useRows<Supplier>('admin/suppliers/');
  const stock = useRows<Inventory>('admin/inventory/');
  const [receiving, setReceiving] = useState<{ purchase: Purchase; line: Purchase['lines'][number] }>();
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [purchaseLines, setPurchaseLines] = useState(1);
  const receiveKey = useRef({ payload: '', reference: newKey() });
  const variants = new Map(products.flatMap((product) => product.variants.map((variant) => [variant.id, { ...variant, product: product.name }])));
  const manage = has(user, 'manage_inventory') && has(user, 'see_cost');
  async function post(path: string, json: unknown, after: () => void) {
    setBusy(true); setProblem('');
    try { await api(path, { json }); after(); }
    catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  function receive(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (uploading) return;
    if (!receiving) return;
    const form = new FormData(event.currentTarget);
    try {
      const accepted = Number(form.get('accepted'));
      const rejected = Number(form.get('rejected'));
      const descriptor = variants.get(receiving.line.variant) || stock.data.find((item) => item.variant === receiving.line.variant);
      const inspections = JSON.parse(String(form.get('unit_details') || '{}')) as Record<string, Record<string, unknown>>;
      const units = descriptor?.track_serial ? String(form.get('units') || '').split('\n').filter((entry) => entry.trim()).map((entry, index) => {
        const [serial_number, ...imeis] = entry.split(',').map((segment) => segment.trim());
        const serial = serial_number.toUpperCase();
        const details = Object.hasOwn(inspections, serial) ? inspections[serial] : {};
        return { ...details, serial_number, imeis: imeis.filter(Boolean), accepted: index < accepted };
      }) : [];
      const lines = [{ line: receiving.line.id, accepted, rejected, units }];
      const payload = JSON.stringify(lines);
      if (receiveKey.current.payload !== payload) receiveKey.current = { payload, reference: newKey() };
      void post('admin/purchases/' + receiving.purchase.id + '/receive/', { lines, reference: receiveKey.current.reference }, () => {
        setReceiving(undefined); void purchases.load(); void stock.load(); void refresh();
      });
    } catch (error) { setProblem((error as Error).message); }
  }
  return <div className="stack">
    <ErrorBox>{problem}</ErrorBox>
    <section className="panel form-stack"><h2>{tr('Purchase orders', 'បញ្ជាទិញចូល')}</h2>
      <State loading={purchases.loading} error={purchases.error} empty={!purchases.data.length} />
      <DataTable heading={[tr('Purchase order', 'បញ្ជាទិញចូល'), tr('Supplier', 'អ្នកផ្គត់ផ្គង់'), 'SKU', tr('Received / ordered', 'បានទទួល / បានបញ្ជាទិញ'), tr('Status', 'ស្ថានភាព'), tr('Receive', 'ទទួល')]}
        items={purchases.data.flatMap((purchase) => purchase.lines.map((line) => ({ id: line.id, values: [purchase.number, purchase.supplier_name, line.sku, line.received + ' / ' + line.quantity, statusName(purchase.status), line.received < line.quantity && <button className="plain-button" type="button" disabled={uploading} onClick={() => setReceiving({ purchase, line })}>{tr('Receive', 'ទទួល')}</button>] })))} />
      {receiving && <form className="form-stack" onSubmit={receive} key={receiving.line.id}><h3>{tr('Receive ', 'ទទួល ') + receiving.line.sku}</h3>
        <div className="field-group"><Field label={tr('Accepted', 'បានទទួលយក')}><input name="accepted" type="number" min="0" required defaultValue="1" /></Field><Field label={tr('Rejected or quarantined', 'បដិសេធ ឬដាក់ដោយឡែក')}><input name="rejected" type="number" min="0" defaultValue="0" /></Field></div>
        {(variants.get(receiving.line.variant)?.track_serial || stock.data.find((item) => item.variant === receiving.line.variant)?.track_serial) && <ReceiptDevices uploading={uploading} setUploading={setUploading} />}
        <div className="button-row"><button className="button primary" disabled={busy || uploading}>{tr('Record receipt', 'កត់ត្រាការទទួល')}</button><button type="button" className="button secondary" disabled={uploading} onClick={() => setReceiving(undefined)}>{tr('Cancel', 'បោះបង់')}</button></div>
      </form>}
    </section>
    {manage && <section className="panel form-stack"><h2>{tr('Create purchase order', 'បង្កើតការបញ្ជាទិញចូល')}</h2><form className="form-stack" onSubmit={(event) => {
      event.preventDefault(); const formElement = event.currentTarget; const form = new FormData(formElement);
      const lines = Array.from({ length: purchaseLines }, (_, index) => ({ variant: Number(form.get('variant' + index)), quantity: Number(form.get('quantity' + index)), unit_cost: form.get('cost' + index) }));
      void post('admin/purchases/', { supplier: Number(form.get('supplier')), lines }, () => { formElement.reset(); setPurchaseLines(1); void purchases.load(); });
    }}>
      <Field label={tr('Supplier', 'អ្នកផ្គត់ផ្គង់')}><select name="supplier" required><option value="">—</option>{suppliers.data.map((entry) => <option key={entry.id} value={entry.id}>{entry.name}</option>)}</select></Field>
      {Array.from({ length: purchaseLines }, (_, index) => <div className="field-group" key={index}>
        <Field label={tr('Product variant', 'ប្រភេទរងផលិតផល')}><select name={'variant' + index} required><option value="">—</option>{stock.data.map((item) => <option key={item.id} value={item.variant}>{item.name} · {item.sku}</option>)}</select></Field>
        <Field label={tr('Quantity', 'ចំនួន')}><input name={'quantity' + index} type="number" min="1" required /></Field><Field label={tr('Unit cost', 'ថ្លៃដើមក្នុងមួយឯកតា')}><input name={'cost' + index} type="number" min="0" step="0.01" required /></Field>
      </div>)}
      <div className="button-row"><button type="button" className="button secondary" onClick={() => setPurchaseLines((current) => current + 1)}>{tr('Add line', 'បន្ថែមជួរ')}</button><button className="button primary" disabled={busy}>{tr('Create order', 'បង្កើតការបញ្ជាទិញ')}</button></div>
    </form></section>}
    <section className="panel form-stack"><h2>{tr('Suppliers', 'អ្នកផ្គត់ផ្គង់')}</h2><State loading={suppliers.loading} error={suppliers.error} empty={!suppliers.data.length} />
      <DataTable heading={[tr('Name', 'ឈ្មោះ'), tr('Email', 'អ៊ីមែល'), tr('Phone', 'ទូរសព្ទ')]} items={suppliers.data.map((item) => ({ id: item.id, values: [item.name, item.email, item.phone] }))} />
      {manage && <form className="inline-form" onSubmit={(event) => { event.preventDefault(); const form = event.currentTarget; void post('admin/suppliers/', Object.fromEntries(new FormData(form)), () => { form.reset(); void suppliers.load(); }); }}>
        <Field label={tr('Supplier name', 'ឈ្មោះអ្នកផ្គត់ផ្គង់')}><input name="name" required /></Field><Field label={tr('Email', 'អ៊ីមែល')}><input name="email" type="email" /></Field><Field label={tr('Phone', 'ទូរសព្ទ')}><input name="phone" type="tel" /></Field><button className="button secondary" disabled={busy}>{tr('Add supplier', 'បន្ថែមអ្នកផ្គត់ផ្គង់')}</button>
      </form>}
    </section>
  </div>;
}

function businessDate() {
  const parts = new Intl.DateTimeFormat('en', { timeZone: 'Asia/Phnom_Penh', year: 'numeric', month: '2-digit', day: '2-digit' }).formatToParts();
  return ['year', 'month', 'day'].map((type) => parts.find((part) => part.type === type)?.value).join('-');
}
function ReportPeriod({ onSubmit, extra }: { onSubmit: (params: URLSearchParams) => void; extra?: ReactNode }) {
  const { tr } = useStore();
  const today = businessDate();
  return <form className="inline-form" onSubmit={(event) => { event.preventDefault(); const fields = new FormData(event.currentTarget); onSubmit(new URLSearchParams([...fields].map(([name, value]) => [name, String(value)]))); }}>
    <Field label={tr('Start date', 'ថ្ងៃចាប់ផ្តើម')}><input name="start" type="date" defaultValue={today.slice(0, 8) + '01'} required /></Field>
    <Field label={tr('End date', 'ថ្ងៃបញ្ចប់')}><input name="end" type="date" defaultValue={today} required /></Field>
    {extra}<button className="button primary">{tr('Run report', 'ដំណើរការរបាយការណ៍')}</button>
  </form>;
}

function Reports() {
  const { tr, lang } = useStore();
  const [query, setQuery] = useState(() => new URLSearchParams({ start: businessDate().slice(0, 8) + '01', end: businessDate(), group: 'day' }));
  const [report, setReport] = useState<ReportRow[]>([]);
  const [busy, setBusy] = useState(true);
  const [problem, setProblem] = useState('');
  async function load() {
    setBusy(true); setProblem('');
    try { setReport((await api<{ rows: ReportRow[] }>('admin/reports/sales/?' + query)).rows); }
    catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  useEffect(() => { void load(); }, [query]);
  async function download() {
    setProblem('');
    try {
      const response = await fetch('/api/v1/admin/reports/sales/?' + query + '&output=csv', { credentials: 'same-origin' });
      if (!response.ok) throw new Error(tr('CSV download failed.', 'ការទាញយក CSV បានបរាជ័យ។'));
      const file = URL.createObjectURL(await response.blob());
      const link = document.createElement('a'); link.href = file; link.download = 'smcs-sales.csv'; link.click();
      window.setTimeout(() => URL.revokeObjectURL(file), 1000);
    } catch (error) { setProblem((error as Error).message); }
  }
  const fields: [string, string][] = [['revenue', tr('Revenue', 'ចំណូល')], ['discounts', tr('Discounts', 'បញ្ចុះតម្លៃ')], ['refunds', tr('Refunds', 'សងប្រាក់')], ['net_sales', tr('Net sales', 'ការលក់សុទ្ធ')], ['cogs', tr('COGS', 'ថ្លៃដើមទំនិញ')], ['gross_profit', tr('Gross profit', 'ប្រាក់ចំណេញដុល')], ['cash_received', tr('Cash received', 'សាច់ប្រាក់បានទទួល')], ['unpaid_cod', tr('Unpaid COD', 'COD មិនទាន់បង់')]];
  return <section className="panel form-stack"><h2>{tr('Sales report', 'របាយការណ៍ការលក់')}</h2>
    <ReportPeriod onSubmit={setQuery} extra={<Field label={tr('Group by', 'ដាក់ក្រុមតាម')}><select name="group">{['day', 'week', 'month', 'year'].map((group) => <option key={group}>{group}</option>)}</select></Field>} />
    <p className="muted">Asia/Phnom_Penh</p><State loading={busy} error={problem} empty={!report.length} />
    <DataTable heading={[tr('Period', 'រយៈពេល'), tr('Channel', 'ឆានែល'), tr('Currency', 'រូបិយប័ណ្ណ'), tr('Quantity', 'ចំនួន'), ...fields.map(([, title]) => title)]}
      items={report.map((entry) => ({ id: [entry.period, entry.channel, entry.currency].join('-'), values: [entry.period, entry.channel, entry.currency, entry.quantity, ...fields.map(([field]) => amount(entry[field] || 0, entry.currency, lang))] }))} />
    <div className="button-row print-action"><button type="button" className="button secondary" onClick={() => void download()} disabled={busy}><Download size={17} />{tr('Export CSV', 'នាំចេញ CSV')}</button>
      <button type="button" className="button secondary" onClick={() => window.print()} disabled={busy}><Printer size={17} />{tr('Print report', 'បោះពុម្ពរបាយការណ៍')}</button></div>
  </section>;
}

function Payments() {
  const { tr, lang } = useStore();
  const [query, setQuery] = useState(() => new URLSearchParams({ start: businessDate().slice(0, 8) + '01', end: businessDate() }));
  const payments = useRows<Payment>('admin/reports/reconciliation/?' + query);
  const [checked, setChecked] = useState<{ provider_reference: string; status: string }[]>([]);
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  async function reconcile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setProblem(''); setBusy(true);
    const text = String(new FormData(event.currentTarget).get('entries') || '');
    try {
      const entries = text.split('\n').filter((line) => line.trim()).map((line) => {
        const [provider_reference, currency, amount] = line.split(',').map((item) => item.trim());
        return { provider_reference, currency, amount };
      });
      const response = await api<{ results: typeof checked }>('admin/reports/reconciliation/', { json: { ...Object.fromEntries(query), entries } });
      setChecked(response.results);
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  return <div className="stack"><section className="panel form-stack"><h2>{tr('Payment reconciliation', 'ផ្ទៀងផ្ទាត់ការទូទាត់')}</h2><ReportPeriod onSubmit={setQuery} /><State loading={payments.loading} error={payments.error} empty={!payments.data.length} />
    <DataTable heading={[tr('Order', 'បញ្ជាទិញ'), tr('Provider reference', 'ឯកសារយោងអ្នកផ្ដល់សេវា'), tr('Amount', 'ចំនួនប្រាក់'), tr('Status', 'ស្ថានភាព'), tr('Reason', 'មូលហេតុ')]} items={payments.data.map((entry) => ({ id: entry.id, values: [<Link className="subtle-link" to={'/orders/' + entry.order_id}>#{entry.order_id}</Link>, entry.provider_reference, amount(entry.amount, entry.currency, lang), statusName(entry.status), entry.reason || '—'] }))} />
    <form className="form-stack" onSubmit={reconcile}><Field label={tr('Statement rows: reference, currency, amount', 'ជួររបាយការណ៍៖ ឯកសារយោង រូបិយប័ណ្ណ ចំនួនប្រាក់')}><textarea name="entries" rows={3} required /></Field><ErrorBox>{problem}</ErrorBox><button className="button secondary" disabled={busy}>{tr('Compare statement', 'ប្រៀបធៀបរបាយការណ៍')}</button></form>
    <DataTable heading={[tr('Provider reference', 'ឯកសារយោងអ្នកផ្ដល់សេវា'), tr('Status', 'ស្ថានភាព')]} items={checked.map((entry) => ({ id: entry.provider_reference, values: [entry.provider_reference, statusName(entry.status)] }))} />
  </section><CourierRemittances /></div>;
}

function CourierRemittances() {
  const { lang, tr } = useStore();
  const remittances = useRows<Remittance>('admin/courier-remittances/');
  const orders = useRows<Order>('orders/?channel=ONLINE');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const collected = orders.data.filter((order) => order.payment_method === 'COD' && ['PAID', 'PARTIALLY_REFUNDED', 'REFUNDED'].includes(order.payment_status));
  async function record(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setProblem(''); setBusy(true);
    const form = event.currentTarget;
    try {
      await api('admin/courier-remittances/', { json: Object.fromEntries(new FormData(form)) });
      form.reset(); await remittances.load();
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  return <section className="panel form-stack">
    <h2>{tr('Courier remittances', 'ការប្រគល់ប្រាក់ពីក្រុមហ៊ុនដឹកជញ្ជូន')}</h2>
    <State loading={remittances.loading} error={remittances.error} empty={!remittances.data.length} />
    <DataTable heading={[tr('Order', 'ការបញ្ជាទិញ'), tr('Reference', 'ឯកសារយោង'), tr('Expected', 'រំពឹងទុក'), tr('Remitted', 'បានប្រគល់'), tr('Discrepancy', 'ភាពខុសគ្នា')]}
      items={remittances.data.map((entry) => ({ id: entry.id, values: [<Link className="subtle-link" to={'/orders/' + entry.order_id}>#{entry.order_id}</Link>, entry.reference, amount(entry.expected_amount, entry.currency, lang), amount(entry.amount, entry.currency, lang), amount(entry.discrepancy, entry.currency, lang)] }))} />
    <ErrorBox>{problem || orders.error}</ErrorBox>
    {collected.length > 0 && <form className="inline-form" onSubmit={record}>
      <Field label={tr('Collected COD order', 'ការបញ្ជាទិញ COD ដែលបានទទួលប្រាក់')}><select name="order_id" required><option value="">—</option>{collected.map((order) => <option value={order.id} key={order.id}>{order.number} · {order.currency}</option>)}</select></Field>
      <Field label={tr('Courier reference', 'ឯកសារយោងក្រុមហ៊ុនដឹកជញ្ជូន')}><input name="reference" required maxLength={120} /></Field>
      <Field label={tr('Remitted amount', 'ចំនួនប្រាក់ដែលបានប្រគល់')}><input name="amount" min="0.01" step="0.01" required type="number" /></Field>
      <button className="button secondary" disabled={busy}>{tr('Record remittance', 'កត់ត្រាការប្រគល់ប្រាក់')}</button>
    </form>}
  </section>;
}

function CashShifts() {
  const { tr, lang } = useStore();
  const shifts = useRows<Shift>('admin/cash-shifts/');
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  async function review(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setProblem(''); setBusy(true);
    try { await api('admin/cash-shifts/', { json: Object.fromEntries(new FormData(event.currentTarget)) }); await shifts.load(); }
    catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  return <section className="panel form-stack"><h2>{tr('Cash shift review', 'ពិនិត្យវេនសាច់ប្រាក់')}</h2><State loading={shifts.loading} error={shifts.error} empty={!shifts.data.length} />
    <DataTable heading={[tr('Register', 'ម៉ាស៊ីនគិតលុយ'), tr('Closed', 'បានបិទ'), tr('Expected count', 'ចំនួនដែលរំពឹង'), tr('Actual count', 'ចំនួនពិត'), tr('Discrepancy', 'ភាពខុសគ្នា'), tr('Reviewed', 'បានពិនិត្យ')]}
      items={shifts.data.filter((shift) => shift.closed_at).map((shift) => ({ id: shift.id, values: [shift.register, new Date(shift.closed_at!).toLocaleString(), amount(shift.expected_count || '0', shift.currency, lang), amount(shift.closing_count || '0', shift.currency, lang), amount(shift.discrepancy || '0', shift.currency, lang), shift.review_note || '—'] }))} />
    <ErrorBox>{problem}</ErrorBox>
    {shifts.data.some((shift) => shift.closed_at && !shift.reviewed_at) && <form className="inline-form" onSubmit={review}><Field label={tr('Shift', 'វេន')}><select name="shift_id" required><option value="">—</option>{shifts.data.filter((shift) => shift.closed_at && !shift.reviewed_at).map((shift) => <option key={shift.id} value={shift.id}>{shift.register} #{shift.id}</option>)}</select></Field><Field label={tr('Review note', 'កំណត់ត្រា')}><input name="note" required /></Field><button className="button secondary" disabled={busy}>{tr('Record review', 'កត់ត្រាការពិនិត្យ')}</button></form>}
  </section>;
}

const staffRoles = ['MANAGER', 'CASHIER', 'STOCK_KEEPER'];

function StaffMembers() {
  const { user, tr, lang, setNotice } = useStore();
  const [view, setView] = useState<'staff' | 'customers'>('staff');
  const staff = useRows<Member>(view === 'staff' ? 'admin/staff/' : 'admin/staff/?role=CUSTOMER');
  const [selected, setSelected] = useState<Member>();
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const permissions = Object.keys(user?.permissions || {}).filter((key) => key !== 'manage_roles');
  const overridesFrom = (form: FormData) => Object.fromEntries(permissions.flatMap((key) => {
    const value = form.get(key);
    return value === '' || value === null ? [] : [[key, value === 'true']];
  }));
  const permissionFields = (current: Record<string, boolean> = {}) => <fieldset className="field-group staff-permissions"><legend className="field-label">{tr('Permission changes from the role default', 'ការផ្លាស់ប្តូរសិទ្ធិពីលំនាំដើមតួនាទី')}</legend>
    {permissions.map((permission) => <Field key={permission} label={statusName(permission)}><select name={permission} defaultValue={String(current[permission] ?? '')}><option value="">{tr('Role default', 'លំនាំដើមតួនាទី')}</option><option value="true">{tr('Allow', 'អនុញ្ញាត')}</option><option value="false">{tr('Deny', 'បដិសេធ')}</option></select></Field>)}
  </fieldset>;
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!selected) return;
    setProblem(''); setBusy(true);
    const form = new FormData(event.currentTarget);
    try {
      await api('admin/staff/' + selected.id + '/', { method: 'PATCH', json: { role: form.get('role'), is_active: form.get('is_active') === 'true', permissions: overridesFrom(form) } });
      setSelected(undefined); setNotice(tr('Access updated.', 'បានធ្វើបច្ចុប្បន្នភាពការចូលប្រើ។')); await staff.load();
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setProblem(''); setBusy(true);
    const form = new FormData(event.currentTarget);
    const fields = Object.fromEntries(['username', 'first_name', 'last_name', 'email', 'role', 'password'].map((key) => [key, form.get(key)]));
    try {
      const created = await api<Member>('admin/staff/', { json: { ...fields, email: fields.email || null, permissions: overridesFrom(form) } });
      setAdding(false); setView('staff'); setNotice(tr('Staff account created for ', 'បានបង្កើតគណនីបុគ្គលិកសម្រាប់ ') + created.username); await staff.load();
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  const lastSeen = (value?: string | null) => value ? new Date(value).toLocaleString(lang === 'km' ? 'km-KH' : 'en-US', { dateStyle: 'medium', timeStyle: 'short' }) : tr('Never', 'មិនធ្លាប់');
  return <section className="panel form-stack">
    <div className="section-title"><h2>{tr('Staff and access', 'បុគ្គលិក និងការចូលប្រើ')}</h2>
      {!adding && <button type="button" className="button primary" onClick={() => { setAdding(true); setSelected(undefined); setProblem(''); }}><UserPlus size={17} />{tr('Add staff member', 'បន្ថែមបុគ្គលិក')}</button>}</div>
    <p className="muted">{tr('Each person signs in with their own account. Roles set the default access; change single permissions when someone needs more or less.', 'មនុស្សម្នាក់ៗចូលដោយគណនីផ្ទាល់ខ្លួន។ តួនាទីកំណត់សិទ្ធិលំនាំដើម។ ប្តូរសិទ្ធិនីមួយៗ នៅពេលនរណាម្នាក់ត្រូវការច្រើន ឬតិចជាងនេះ។')}</p>
    <ErrorBox>{problem}</ErrorBox>
    {adding && <form className="panel staff-form form-stack" onSubmit={create}>
      <h3>{tr('New staff account', 'គណនីបុគ្គលិកថ្មី')}</h3>
      <div className="field-group">
        <Field label={tr('First name', 'នាមខ្លួន')}><input name="first_name" maxLength={150} autoComplete="off" /></Field>
        <Field label={tr('Last name', 'នាមត្រកូល')}><input name="last_name" maxLength={150} autoComplete="off" /></Field>
        <Field label={tr('Username', 'ឈ្មោះអ្នកប្រើ')}><input name="username" required maxLength={150} autoComplete="off" autoCapitalize="none" spellCheck={false} /></Field>
        <Field label={tr('Email (optional)', 'អ៊ីមែល (មិនបង្ខំ)')}><input name="email" type="email" maxLength={254} autoComplete="off" /></Field>
        <Field label={tr('Role', 'តួនាទី')}><select name="role" required defaultValue="CASHIER">{staffRoles.map((role) => <option key={role} value={role}>{statusName(role)}</option>)}</select></Field>
        <PasswordField label={tr('First password', 'ពាក្យសម្ងាត់ដំបូង')} autoComplete="new-password" rules />
      </div>
      <details><summary>{tr('Change single permissions', 'ប្តូរសិទ្ធិនីមួយៗ')}</summary>{permissionFields()}</details>
      <p className="muted">{tr('Give the first password to the person directly. They can change it with “Forgot password?” once an email is on the account.', 'ផ្តល់ពាក្យសម្ងាត់ដំបូងទៅបុគ្គលនោះដោយផ្ទាល់។ គេអាចប្តូរវាដោយប្រើ «ភ្លេចពាក្យសម្ងាត់?» នៅពេលគណនីមានអ៊ីមែល។')}</p>
      <div className="button-row"><button className="button primary" disabled={busy}>{busy ? tr('Creating…', 'កំពុងបង្កើត…') : tr('Create account', 'បង្កើតគណនី')}</button><button type="button" className="button secondary" onClick={() => setAdding(false)}>{tr('Cancel', 'បោះបង់')}</button></div>
    </form>}
    <div className="auth-switch staff-view" role="group" aria-label={tr('Accounts shown', 'គណនីដែលបង្ហាញ')}>
      <button type="button" aria-pressed={view === 'staff'} onClick={() => { setView('staff'); setSelected(undefined); }}>{tr('Staff', 'បុគ្គលិក')}</button>
      <button type="button" aria-pressed={view === 'customers'} onClick={() => { setView('customers'); setSelected(undefined); }}>{tr('Customer accounts', 'គណនីអតិថិជន')}</button>
    </div>
    <State loading={staff.loading} error={staff.error} empty={!staff.data.length} />
    <DataTable heading={[tr('Person', 'បុគ្គល'), tr('Role', 'តួនាទី'), tr('Status', 'ស្ថានភាព'), tr('Last sign-in', 'ចូលចុងក្រោយ'), tr('Edit', 'កែសម្រួល')]} items={staff.data.map((entry) => ({ id: entry.id, values: [
      <span className="staff-person"><strong>{[entry.first_name, entry.last_name].filter(Boolean).join(' ') || entry.username}</strong><small>{entry.username}</small></span>,
      statusName(entry.role), entry.is_active ? tr('Active', 'សកម្ម') : tr('Disabled', 'បានបិទ'), lastSeen(entry.last_login),
      <button className="plain-button" onClick={() => { setSelected(entry); setAdding(false); setProblem(''); }}>{view === 'staff' ? tr('Edit', 'កែសម្រួល') : tr('Change role', 'ប្តូរតួនាទី')}</button>] }))} />
    {selected && <form className="panel staff-form form-stack" key={selected.id} onSubmit={save}><h3>{selected.username}</h3>
      <div className="field-group">
        <Field label={tr('Role', 'តួនាទី')}><select name="role" defaultValue={selected.role}>{[...staffRoles, 'CUSTOMER'].map((role) => <option key={role} value={role}>{statusName(role)}</option>)}</select></Field>
        <Field label={tr('Sign-in', 'ការចូល')}><select name="is_active" defaultValue={String(selected.is_active)}><option value="true">{tr('Allowed', 'អនុញ្ញាត')}</option><option value="false">{tr('Disabled (signs them out)', 'បានបិទ (ចាកចេញភ្លាម)')}</option></select></Field>
      </div>
      {permissionFields(selected.permissions)}
      <div className="button-row"><button className="button primary" disabled={busy}>{tr('Save access', 'រក្សាទុកការចូលប្រើ')}</button><button type="button" className="button secondary" onClick={() => setSelected(undefined)}>{tr('Cancel', 'បោះបង់')}</button></div></form>}
  </section>;
}

function Audit() {
  const { tr } = useStore();
  const [query, setQuery] = useState('');
  const events = useRows<{ id: number; actor: string; action: string; target: string; created_at: string; details: Record<string, unknown> }>('admin/audit/');
  const matching = events.data.filter((entry) => [entry.actor, entry.action, entry.target].join(' ').toLowerCase().includes(query.trim().toLowerCase()));
  return <section className="panel form-stack"><h2>{tr('Audit events', 'ព្រឹត្តិការណ៍សវនកម្ម')}</h2>
    <Field label={tr('Filter events', 'ត្រងព្រឹត្តិការណ៍')}><input type="search" value={query} onChange={(event) => setQuery(event.target.value)} /></Field>
    <State loading={events.loading} error={events.error} empty={!matching.length} />
    <DataTable heading={[tr('Time', 'ពេលវេលា'), tr('Actor', 'អ្នកអនុវត្ត'), tr('Action', 'សកម្មភាព'), tr('Target', 'គោលដៅ')]}
      items={matching.map((entry) => ({ id: entry.id, values: [new Date(entry.created_at).toLocaleString(), entry.actor || '—', entry.action, entry.target] }))} />
  </section>;
}
