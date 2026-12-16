import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { api } from './api';
import { useStore } from './store';
import { ErrorBox, Field } from './ui';
import './checkout.css';

type AdminZone = {
  id: number; code: string; name: string; name_km: string; fee_usd: string; fee_khr: string;
  cod_allowed: boolean; demo_fee: boolean; active: boolean; position: number; order_count: number;
};

/**
 * Owner decisions D-23 and D-24 (Phase 08): where the shop delivers, what it charges in each currency,
 * and where cash on delivery is offered. Orders keep the fee they were charged, so editing a fee only
 * affects new orders. Zones used by orders are switched off, never deleted.
 */
export function DeliveryZones() {
  const { tr, setNotice } = useStore();
  const [zones, setZones] = useState<AdminZone[]>([]);
  const [loading, setLoading] = useState(true);
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState<number | 'new'>();
  const load = useCallback(async () => {
    setLoading(true);
    try { setZones(await api<AdminZone[]>('admin/delivery-zones/')); setProblem(''); }
    catch (reason) { setProblem((reason as Error).message); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  function values(form: HTMLFormElement) {
    const data = new FormData(form);
    return {
      name: String(data.get('name') || '').trim(), name_km: String(data.get('name_km') || '').trim(),
      fee_usd: String(data.get('fee_usd') || '0'), fee_khr: String(data.get('fee_khr') || '0'),
      cod_allowed: data.get('cod_allowed') === 'on', active: data.get('active') === 'on',
    };
  }
  async function save(event: FormEvent<HTMLFormElement>, zone: AdminZone) {
    event.preventDefault();
    setBusy(zone.id); setProblem('');
    try {
      await api('admin/delivery-zones/' + zone.id + '/', { method: 'PATCH', json: values(event.currentTarget) });
      setNotice(tr('Delivery area saved. New orders use it now.', 'បានរក្សាទុកតំបន់ដឹកជញ្ជូន។ ការបញ្ជាទិញថ្មីប្រើវាឥឡូវនេះ។'));
      await load();
    } catch (reason) { setProblem((reason as Error).message); }
    finally { setBusy(undefined); }
  }
  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const entry = values(form);
    const code = String(new FormData(form).get('code') || '').trim().toLowerCase();
    setBusy('new'); setProblem('');
    try {
      await api('admin/delivery-zones/', { json: { ...entry, code, active: true, position: zones.length + 1 } });
      form.reset();
      setNotice(tr('Delivery area added.', 'បានបន្ថែមតំបន់ដឹកជញ្ជូន។'));
      await load();
    } catch (reason) { setProblem((reason as Error).message); }
    finally { setBusy(undefined); }
  }

  return <section className="panel form-stack">
    <h2>{tr('Delivery areas and fees', 'តំបន់ និងថ្លៃដឹកជញ្ជូន')}</h2>
    <p className="muted">{tr('Each area has a fee in dollars and in riel; an order pays the fee in its own currency. Orders keep the fee they were charged. Fees marked “demo” are placeholders until you enter real ones.', 'តំបន់នីមួយៗមានថ្លៃជាដុល្លារ និងជារៀល។ ការបញ្ជាទិញបង់ថ្លៃជារូបិយប័ណ្ណរបស់វា។ ការបញ្ជាទិញរក្សាថ្លៃដែលបានគិត។ ថ្លៃដែលសម្គាល់ថា “សាកល្បង” ជាថ្លៃបណ្តោះអាសន្ន រហូតដល់អ្នកបញ្ចូលថ្លៃពិត។')}</p>
    <ErrorBox>{problem}</ErrorBox>
    {loading && !zones.length ? <p role="status">{tr('Loading…', 'កំពុងផ្ទុក…')}</p> : zones.map((zone) => <form key={zone.id + ':' + zone.fee_usd + ':' + zone.fee_khr + ':' + zone.active + ':' + zone.cod_allowed} className="zone-row" onSubmit={(event) => void save(event, zone)} aria-label={zone.name}>
      <Field label={tr('Name', 'ឈ្មោះ')}><input name="name" defaultValue={zone.name} required maxLength={80} /></Field>
      <Field label={tr('Name in Khmer', 'ឈ្មោះជាភាសាខ្មែរ')}><input name="name_km" defaultValue={zone.name_km} maxLength={80} lang="km" /></Field>
      <Field label={tr('Fee (USD)', 'ថ្លៃ (ដុល្លារ)')}><input name="fee_usd" type="number" min="0" step="0.01" defaultValue={zone.fee_usd} required inputMode="decimal" /></Field>
      <Field label={tr('Fee (KHR)', 'ថ្លៃ (រៀល)')}><input name="fee_khr" type="number" min="0" step="1" defaultValue={Number(zone.fee_khr)} required inputMode="numeric" /></Field>
      <label className="check-field"><input type="checkbox" name="cod_allowed" defaultChecked={zone.cod_allowed} />{tr('Cash on delivery', 'បង់ប្រាក់ពេលដឹកដល់')}</label>
      <label className="check-field"><input type="checkbox" name="active" defaultChecked={zone.active} />{tr('Offered to shoppers', 'ផ្តល់ជូនអ្នកទិញ')}</label>
      <div className="button-row">
        {zone.demo_fee && <span className="differs-tag">{tr('Demo fee', 'ថ្លៃសាកល្បង')}</span>}
        <small className="muted">{tr(`Orders: ${zone.order_count}`, `ការបញ្ជាទិញ៖ ${zone.order_count}`)}</small>
        <button className="button secondary" disabled={busy !== undefined}>{busy === zone.id ? tr('Saving…', 'កំពុងរក្សាទុក…') : tr('Save', 'រក្សាទុក')}</button>
      </div>
    </form>)}
    <details>
      <summary>{tr('Add a delivery area', 'បន្ថែមតំបន់ដឹកជញ្ជូន')}</summary>
      <form className="zone-row" onSubmit={(event) => void create(event)}>
        <Field label={tr('Code (letters and dashes)', 'កូដ (អក្សរ និងសញ្ញា -)')}><input name="code" required maxLength={32} pattern="[a-z0-9-]+" placeholder="siem-reap" /></Field>
        <Field label={tr('Name', 'ឈ្មោះ')}><input name="name" required maxLength={80} /></Field>
        <Field label={tr('Name in Khmer', 'ឈ្មោះជាភាសាខ្មែរ')}><input name="name_km" maxLength={80} lang="km" /></Field>
        <Field label={tr('Fee (USD)', 'ថ្លៃ (ដុល្លារ)')}><input name="fee_usd" type="number" min="0" step="0.01" required inputMode="decimal" /></Field>
        <Field label={tr('Fee (KHR)', 'ថ្លៃ (រៀល)')}><input name="fee_khr" type="number" min="0" step="1" required inputMode="numeric" /></Field>
        <label className="check-field"><input type="checkbox" name="cod_allowed" />{tr('Cash on delivery', 'បង់ប្រាក់ពេលដឹកដល់')}</label>
        <button className="button primary" disabled={busy !== undefined}>{busy === 'new' ? tr('Adding…', 'កំពុងបន្ថែម…') : tr('Add area', 'បន្ថែមតំបន់')}</button>
      </form>
    </details>
  </section>;
}
