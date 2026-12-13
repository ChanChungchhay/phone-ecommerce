import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Pencil, Plus, Trash2 } from 'lucide-react';
import { api, rows } from './api';
import { useStore } from './store';
import { ErrorBox, Field } from './ui';

export type Address = { id: number; name: string; phone: string; line1: string; city: string; label: string };
export type AddressListing = Address[] | { results: Address[] };

export function addressText(address: Address) {
  return [address.line1, address.city].filter(Boolean).join(', ');
}

export function AddressBook() {
  const { tr, setNotice } = useStore();
  const [addresses, setAddresses] = useState<Address[]>([]);
  const [problem, setProblem] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [editor, setEditor] = useState<Address | 'new' | null>(null);
  const firstField = useRef<HTMLInputElement>(null);
  const addButton = useRef<HTMLButtonElement>(null);
  const address = typeof editor === 'object' ? editor : null;

  useEffect(() => {
    const controller = new AbortController();
    api<AddressListing>('account/addresses/', { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setAddresses(rows(data)); })
      .catch((error: Error) => { if (!controller.signal.aborted) setProblem(error.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, []);
  useEffect(() => { if (editor) firstField.current?.focus(); }, [editor]);

  function open(value: Address | 'new') {
    setProblem('');
    setEditor(value);
  }
  function close() {
    setEditor(null);
    addButton.current?.focus();
  }
  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true); setProblem('');
    const path = address ? 'account/addresses/' + address.id + '/' : 'account/addresses/';
    try {
      const saved = await api<Address>(path, {
        method: address ? 'PATCH' : 'POST',
        json: Object.fromEntries(new FormData(event.currentTarget)),
      });
      setAddresses((current) => address ? current.map((entry) => entry.id === saved.id ? saved : entry) : [...current, saved]);
      setNotice(tr('Address saved.', 'បានរក្សាទុកអាសយដ្ឋាន។'));
      setEditor(null);
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }
  async function remove(entry: Address) {
    if (!window.confirm(tr('Delete this saved address?', 'លុបអាសយដ្ឋានដែលបានរក្សាទុកនេះឬ?'))) return;
    setBusy(true); setProblem('');
    try {
      await api('account/addresses/' + entry.id + '/', { method: 'DELETE' });
      setAddresses((current) => current.filter((other) => other.id !== entry.id));
      setNotice(tr('Address deleted.', 'បានលុបអាសយដ្ឋាន។'));
    } catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }

  return <section className="panel form-stack">
    <div className="section-title"><h2>{tr('Saved addresses', 'អាសយដ្ឋានដែលបានរក្សាទុក')}</h2>
      <button ref={addButton} type="button" className="button secondary" disabled={busy || loading} onClick={() => open('new')}><Plus size={17} />{tr('Add address', 'បន្ថែមអាសយដ្ឋាន')}</button>
    </div>
    {loading && <p role="status">{tr('Loading addresses…', 'កំពុងផ្ទុកអាសយដ្ឋាន…')}</p>}
    {!loading && !problem && !addresses.length && !editor && <p className="muted">{tr('You have no saved addresses.', 'អ្នកមិនទាន់មានអាសយដ្ឋានដែលបានរក្សាទុកទេ។')}</p>}
    {addresses.map((entry) => <div key={entry.id} className="summary-line address-row">
      <span><strong>{entry.label || entry.name}</strong><small>{addressText(entry)}</small>{entry.label && <small>{entry.name}</small>}<small>{entry.phone}</small></span>
      <div className="button-row address-actions">
        <button type="button" className="icon-button bordered" aria-label={tr('Edit address for ', 'កែអាសយដ្ឋានសម្រាប់ ') + (entry.label || entry.name)} disabled={busy} onClick={() => open(entry)}><Pencil size={17} /></button>
        <button type="button" className="icon-button bordered" aria-label={tr('Delete address for ', 'លុបអាសយដ្ឋានសម្រាប់ ') + (entry.label || entry.name)} disabled={busy || address?.id === entry.id} onClick={() => void remove(entry)}><Trash2 size={17} /></button>
      </div>
    </div>)}
    <ErrorBox>{problem}</ErrorBox>
    {editor && <form key={address?.id ?? 'new'} onSubmit={save} className="form-stack">
      <h3>{address ? tr('Edit address', 'កែអាសយដ្ឋាន') : tr('New address', 'អាសយដ្ឋានថ្មី')}</h3>
      <div className="field-group">
        <Field label={tr('Address label (optional)', 'ស្លាកអាសយដ្ឋាន (មិនចាំបាច់)')}><input ref={firstField} name="label" maxLength={60} autoComplete="off" defaultValue={address?.label} /></Field>
        <Field label={tr('Recipient', 'អ្នកទទួល')}><input name="name" required maxLength={120} autoComplete="name" defaultValue={address?.name} /></Field>
        <Field label={tr('Phone', 'ទូរសព្ទ')}><input name="phone" required type="tel" maxLength={30} autoComplete="tel" defaultValue={address?.phone} /></Field>
        <Field label={tr('Street address', 'អាសយដ្ឋានផ្លូវ')}><input name="line1" required maxLength={240} autoComplete="address-line1" defaultValue={address?.line1} /></Field>
        <Field label={tr('City or province', 'ក្រុង ឬខេត្ត')}><input name="city" required maxLength={160} autoComplete="address-level2" defaultValue={address?.city} /></Field>
      </div>
      <div className="button-row"><button className="button primary" disabled={busy}>{busy ? tr('Saving…', 'កំពុងរក្សាទុក…') : tr('Save address', 'រក្សាទុកអាសយដ្ឋាន')}</button><button type="button" className="button secondary" disabled={busy} onClick={close}>{tr('Cancel', 'បោះបង់')}</button></div>
    </form>}
  </section>;
}
