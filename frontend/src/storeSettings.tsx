import { useEffect, useState, type FormEvent } from 'react';
import { amount, api, type Register, type Shift, type StoreProfile } from './api';
import { useStore } from './store';
import { ErrorBox, Field, TableScroll } from './ui';

type Review = { results: Shift[]; open: Shift[]; can_review_owner_level: boolean };

/** D-08 review: any count difference goes to a manager; above the owner limit, only the owner may sign it off. */
export function CashShiftReview() {
  const { tr, lang } = useStore();
  const [data, setData] = useState<Review>();
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  async function load() {
    try { setData(await api<Review>('admin/cash-shifts/', { cache: 'no-store' })); setProblem(''); }
    catch (failure) { setProblem((failure as Error).message); }
  }
  useEffect(() => { void load(); }, []);
  async function review(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true); setProblem('');
    try { await api('admin/cash-shifts/', { json: { shift_id: Number(form.get('shift_id')), note: form.get('note') } }); await load(); }
    catch (failure) { setProblem((failure as Error).message); }
    finally { setBusy(false); }
  }
  const pending = data?.results.filter((shift) => shift.needs_review) ?? [];
  const mine = pending.filter((shift) => shift.review_level !== 'OWNER' || data?.can_review_owner_level);
  const level = (shift: Shift) => shift.review_level === 'OWNER' ? tr('Owner', 'ម្ចាស់ហាង') : shift.review_level === 'MANAGER' ? tr('Manager', 'អ្នកគ្រប់គ្រង') : tr('None', 'គ្មាន');
  return <section className="panel form-stack" aria-labelledby="shift-review-title">
    <h2 id="shift-review-title">{tr('Cash shifts', 'វេនសាច់ប្រាក់')}</h2>
    <ErrorBox>{problem}</ErrorBox>
    {!data && !problem && <p role="status">{tr('Loading…', 'កំពុងផ្ទុក…')}</p>}
    {data && data.open.length > 0 && <>
      <h3>{tr('Open now', 'កំពុងបើក')}</h3>
      <TableScroll label={tr('Open shifts', 'វេនកំពុងបើក')}><table><thead><tr>
        <th scope="col">{tr('Register', 'ម៉ាស៊ីនគិតលុយ')}</th><th scope="col">{tr('Cashier', 'អ្នកគិតលុយ')}</th><th scope="col">{tr('Opened', 'បានបើក')}</th><th scope="col">{tr('Float', 'ប្រាក់ដើម')}</th>
      </tr></thead><tbody>{data.open.map((shift) => <tr key={shift.id}><td>{shift.register}</td><td>{shift.cashier}</td><td>{new Date(shift.opened_at).toLocaleString()}</td><td>{amount(shift.opening_float, shift.currency, lang)}</td></tr>)}</tbody></table></TableScroll>
    </>}
    {data && <>
      <h3>{tr('Closed shifts', 'វេនបានបិទ')}</h3>
      {data.results.length === 0 ? <p className="muted">{tr('No records found.', 'រកមិនឃើញកំណត់ត្រា។')}</p>
        : <TableScroll label={tr('Closed shifts', 'វេនបានបិទ')}><table><thead><tr>
          <th scope="col">{tr('Register', 'ម៉ាស៊ីនគិតលុយ')}</th><th scope="col">{tr('Cashier', 'អ្នកគិតលុយ')}</th><th scope="col">{tr('Closed', 'បានបិទ')}</th>
          <th scope="col">{tr('Expected', 'រំពឹង')}</th><th scope="col">{tr('Counted', 'បានរាប់')}</th><th scope="col">{tr('Difference', 'ភាពខុសគ្នា')}</th>
          <th scope="col">{tr('Review by', 'ពិនិត្យដោយ')}</th><th scope="col">{tr('Review note', 'កំណត់ចំណាំ')}</th>
        </tr></thead><tbody>{data.results.map((shift) => <tr key={shift.id}>
          <td>{shift.register} #{shift.id}</td><td>{shift.cashier}</td><td>{shift.closed_at ? new Date(shift.closed_at).toLocaleString() : '—'}</td>
          <td>{amount(shift.expected_count || '0', shift.currency, lang)}</td><td>{amount(shift.closing_count || '0', shift.currency, lang)}</td>
          <td>{amount(shift.discrepancy || '0', shift.currency, lang)}</td>
          <td><span className="status-chip" data-tone={shift.review_level === 'OWNER' ? 'bad' : shift.review_level ? 'wait' : 'good'}>{level(shift)}</span></td>
          <td>{shift.review_note || (shift.needs_review ? tr('Waiting', 'កំពុងរង់ចាំ') : '—')}</td>
        </tr>)}</tbody></table></TableScroll>}
      {pending.length > mine.length && <p className="muted">{tr('Differences above the owner limit wait for the owner.', 'ភាពខុសគ្នាលើសដែនកំណត់ត្រូវរង់ចាំម្ចាស់ហាង។')}</p>}
      {mine.length > 0 && <form className="inline-form" onSubmit={review}>
        <Field label={tr('Shift', 'វេន')}><select name="shift_id" required>{mine.map((shift) => <option key={shift.id} value={shift.id}>
          {shift.register} #{shift.id} · {amount(shift.discrepancy || '0', shift.currency, lang)}</option>)}</select></Field>
        <Field label={tr('What you checked', 'អ្វីដែលអ្នកបានពិនិត្យ')}><input name="note" required maxLength={240} /></Field>
        <button className="button primary" disabled={busy}>{tr('Sign off', 'អនុម័ត')}</button>
      </form>}
    </>}
  </section>;
}

/** Owner settings: the registers cashiers can open, and the store details printed on receipts (D-16 pending). */
export function StoreSettings() {
  const { tr } = useStore();
  const [registers, setRegisters] = useState<Register[]>([]);
  const [profile, setProfile] = useState<StoreProfile>();
  const [problem, setProblem] = useState('');
  const [saved, setSaved] = useState('');
  const [busy, setBusy] = useState(false);
  async function load() {
    try {
      const [tills, store] = await Promise.all([api<{ results: Register[] }>('admin/registers/'), api<StoreProfile>('admin/store-profile/')]);
      setRegisters(tills.results); setProfile(store); setProblem('');
    } catch (failure) { setProblem((failure as Error).message); }
  }
  useEffect(() => { void load(); }, []);
  async function send(work: () => Promise<unknown>, message: string) {
    setBusy(true); setProblem(''); setSaved('');
    try { await work(); await load(); setSaved(message); }
    catch (failure) { setProblem((failure as Error).message); }
    finally { setBusy(false); }
  }
  function addRegister(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    void send(async () => { await api('admin/registers/', { json: { name: form.get('name'), currency: form.get('currency') } }); element.reset(); },
      tr('Register added.', 'បានបន្ថែមម៉ាស៊ីនគិតលុយ។'));
  }
  function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.currentTarget));
    void send(() => api('admin/store-profile/', { method: 'PUT', json: form }), tr('Receipt details saved.', 'បានរក្សាទុកព័ត៌មានបង្កាន់ដៃ។'));
  }
  return <div className="stack">
    <ErrorBox>{problem}</ErrorBox>
    {saved && <p className="success-text" role="status">{saved}</p>}
    <section className="panel form-stack" aria-labelledby="registers-title">
      <h2 id="registers-title">{tr('Registers', 'ម៉ាស៊ីនគិតលុយ')}</h2>
      <p className="muted">{tr('Each register holds one open shift at a time and counts cash in one currency.', 'ម៉ាស៊ីនគិតលុយនីមួយៗមានវេនបើកតែមួយ ហើយរាប់សាច់ប្រាក់ជារូបិយប័ណ្ណមួយ។')}</p>
      {registers.length > 0 && <TableScroll label={tr('Registers', 'ម៉ាស៊ីនគិតលុយ')}><table><thead><tr>
        <th scope="col">{tr('Name', 'ឈ្មោះ')}</th><th scope="col">{tr('Currency', 'រូបិយប័ណ្ណ')}</th><th scope="col">{tr('Status', 'ស្ថានភាព')}</th><th scope="col"><span className="sr-only">{tr('Actions', 'សកម្មភាព')}</span></th>
      </tr></thead><tbody>{registers.map((till) => <tr key={till.id}>
        <td>{till.name}</td><td>{till.currency}</td>
        <td><span className="status-chip" data-tone={till.active ? 'good' : 'info'}>{till.active ? tr('In use', 'កំពុងប្រើ') : tr('Switched off', 'បានបិទ')}</span></td>
        <td><button type="button" className="button secondary" disabled={busy}
          onClick={() => void send(() => api('admin/registers/' + till.id + '/', { method: 'PATCH', json: { active: !till.active } }), tr('Register updated.', 'បានកែប្រែម៉ាស៊ីនគិតលុយ។'))}>
          {till.active ? tr('Switch off', 'បិទ') : tr('Switch on', 'បើក')}</button></td>
      </tr>)}</tbody></table></TableScroll>}
      <form className="inline-form" onSubmit={addRegister}>
        <Field label={tr('New register name', 'ឈ្មោះម៉ាស៊ីនគិតលុយថ្មី')}><input name="name" required maxLength={80} /></Field>
        <Field label={tr('Currency', 'រូបិយប័ណ្ណ')}><select name="currency" defaultValue="USD"><option>USD</option><option>KHR</option></select></Field>
        <button className="button primary" disabled={busy}>{tr('Add register', 'បន្ថែមម៉ាស៊ីនគិតលុយ')}</button>
      </form>
    </section>
    {profile && <form className="panel form-stack" onSubmit={saveProfile} aria-labelledby="profile-title">
      <h2 id="profile-title">{tr('Receipt details', 'ព័ត៌មានបង្កាន់ដៃ')}</h2>
      <p className="muted">{tr('Printed at the top and bottom of every receipt. Receipts are titled “Receipt” until the tax invoice rules (D-16) are approved.', 'បោះពុម្ពនៅលើ និងក្រោមបង្កាន់ដៃនីមួយៗ។ បង្កាន់ដៃមានចំណងជើង “បង្កាន់ដៃ” រហូតដល់ច្បាប់វិក្កយបត្រពន្ធ (D-16) ត្រូវបានអនុម័ត។')}</p>
      <Field label={tr('Store name', 'ឈ្មោះហាង')}><input name="name" defaultValue={profile.name} maxLength={120} /></Field>
      <Field label={tr('Address', 'អាសយដ្ឋាន')}><textarea name="address" defaultValue={profile.address} maxLength={300} rows={2} /></Field>
      <Field label={tr('Phone', 'ទូរសព្ទ')}><input name="phone" type="tel" defaultValue={profile.phone} maxLength={40} /></Field>
      <Field label={tr('Footer note', 'កំណត់ចំណាំខាងក្រោម')}><textarea name="receipt_note" defaultValue={profile.receipt_note} maxLength={300} rows={3} /></Field>
      <button className="button primary" disabled={busy}>{tr('Save receipt details', 'រក្សាទុកព័ត៌មានបង្កាន់ដៃ')}</button>
    </form>}
  </div>;
}
