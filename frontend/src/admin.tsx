import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { ArrowUpRight, BarChart3, Bell, Boxes, CircleDollarSign, ClipboardList, CreditCard, Download, LayoutDashboard, PackageSearch, Printer, Search, ShieldCheck, Truck, UserPlus, Users, Wallet } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { PasswordField } from './auth';
import { amount, api, listAll, statusName, type Order, type Shift } from './api';
import { OrderTable } from './customer';
import { NotificationDeliveries } from './notificationDeliveries';
import { CatalogAdmin } from './catalogAdmin';
import { ExchangeRates } from './exchangeRates';
import { InventoryAdmin, PurchasingAdmin } from './inventoryAdmin';
import { adminSections, has, type AdminGroup } from './access';
import { Overview } from './dashboard';
import { StaffGate } from './pos';
import { useStore } from './store';
import { ErrorBox, Field, PageTitle, TableScroll } from './ui';

type ReportRow = Record<string, string | number> & { period: string; channel: string; currency: string };
type Payment = { id: number; order_id: number; provider_reference: string; currency: string; amount: string; status: string; reason?: string };
type Remittance = { id: number; order_id: number; reference: string; currency: string; amount: string; expected_amount: string; discrepancy: string };
type Member = { id: number; username: string; first_name?: string; last_name?: string; email?: string | null; role: string; permissions: Record<string, boolean>; is_active: boolean; last_login?: string | null };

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
  notifications: <Bell size={18} />, currency: <CircleDollarSign size={18} />, audit: <ShieldCheck size={18} />, staff: <Users size={18} />,
};

function Workspace() {
  const { user, tr, lang } = useStore();
  const [params] = useSearchParams();
  const sections = adminSections(user);
  const screens: Record<string, ReactNode> = {
    overview: <Overview />, orders: <Orders />, inventory: <InventoryAdmin />, catalog: <CatalogAdmin />, purchases: <PurchasingAdmin />, reports: <Reports />,
    payments: <Payments />, notifications: <NotificationDeliveries />, currency: <ExchangeRates />, shifts: <CashShifts />, audit: <Audit />, staff: <StaffMembers />,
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
