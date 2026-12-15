import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { api, listAll } from './api';
import { ConfirmDialog } from './catalogAdmin';
import { useStore } from './store';
import { ErrorBox, Field, TableScroll } from './ui';

type AdminRate = { id: number; rate: string; effective_from: string; note: string; created_by: string; created_at: string; current: boolean };

/**
 * Owner decision D-12 (Phase 07): the owner enters riel per US dollar here. Each rate is kept with its
 * date and who set it; a rate cannot be edited or deleted, only replaced by a newer one. The shop uses it
 * for labelled estimates only; customers are charged in each product's own currency.
 */
export function ExchangeRates() {
  const { tr, lang, setNotice, reloadRate } = useStore();
  const [rows, setRows] = useState<AdminRate[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<{ rate: string; effective_from?: string; note: string }>();
  const load = useCallback(async () => {
    setLoading(true); setError('');
    try { setRows(await listAll<AdminRate>('admin/exchange-rates/')); }
    catch (reason) { setError((reason as Error).message); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  const when = (value: string) => new Intl.DateTimeFormat(lang === 'km' ? 'km-KH' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Phnom_Penh' }).format(new Date(value));
  const number = (value: string) => new Intl.NumberFormat('en-US', { maximumFractionDigits: 4 }).format(Number(value));
  function review(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setProblem('');
    const form = new FormData(event.currentTarget);
    const start = String(form.get('effective_from') || '');
    setPending({ rate: String(form.get('rate') || ''), effective_from: start ? new Date(start).toISOString() : undefined, note: String(form.get('note') || '').trim() });
  }
  async function save() {
    if (!pending) return;
    setBusy(true); setProblem('');
    try {
      await api('admin/exchange-rates/', { json: pending });
      setPending(undefined);
      setNotice(tr('Exchange rate saved.', 'បានរក្សាទុកអត្រាប្តូរប្រាក់។'));
      (document.getElementById('exchange-rate-form') as HTMLFormElement | null)?.reset();
      await Promise.all([load(), reloadRate()]);
    } catch (reason) { setProblem((reason as Error).message); setPending(undefined); }
    finally { setBusy(false); }
  }
  return <section className="panel form-stack">
    <h2>{tr('Exchange rate', 'អត្រាប្តូរប្រាក់')}</h2>
    <p className="muted">{tr('Riel per US dollar, used only to show “≈” estimates in the shop. Customers always pay in the product’s own currency. A saved rate cannot be changed; enter a new one to replace it.', 'ចំនួនរៀលក្នុងមួយដុល្លារ ប្រើសម្រាប់បង្ហាញតម្លៃប៉ាន់ស្មាន “≈” ក្នុងហាងប៉ុណ្ណោះ។ អតិថិជនបង់ប្រាក់ជារូបិយប័ណ្ណរបស់ផលិតផលជានិច្ច។ អត្រាដែលបានរក្សាទុក មិនអាចកែបានទេ សូមបញ្ចូលអត្រាថ្មីដើម្បីជំនួស។')}</p>
    <form id="exchange-rate-form" className="inline-form" onSubmit={review}>
      <Field label={tr('KHR per USD 1', 'រៀល ក្នុង 1 ដុល្លារ')}><input name="rate" type="number" required min="1000" max="10000" step="0.0001" inputMode="decimal" /></Field>
      <Field label={tr('Starts (optional, Phnom Penh time)', 'ចាប់ផ្តើម (ស្រេចចិត្ត ម៉ោងភ្នំពេញ)')}><input name="effective_from" type="datetime-local" /></Field>
      <Field label={tr('Note (source or reason)', 'កំណត់សម្គាល់ (ប្រភព ឬមូលហេតុ)')}><input name="note" maxLength={240} /></Field>
      <button className="button primary" type="submit" disabled={busy}>{tr('Review and save', 'ពិនិត្យ និងរក្សាទុក')}</button>
    </form>
    <ErrorBox>{problem || error}</ErrorBox>
    {loading ? <p role="status">{tr('Loading…', 'កំពុងផ្ទុក…')}</p> : !rows.length ? <p className="muted">{tr('No rate has been set. The shop shows prices only in each product’s currency until you add one.', 'មិនទាន់កំណត់អត្រា។ ហាងបង្ហាញតម្លៃតែជារូបិយប័ណ្ណរបស់ផលិតផល រហូតដល់អ្នកបន្ថែម។')}</p>
      : <TableScroll label={tr('Exchange rate history', 'ប្រវត្តិអត្រាប្តូរប្រាក់')}><table>
        <thead><tr><th scope="col">{tr('KHR per USD 1', 'រៀល ក្នុង 1 ដុល្លារ')}</th><th scope="col">{tr('Starts', 'ចាប់ផ្តើម')}</th><th scope="col">{tr('Note', 'កំណត់សម្គាល់')}</th><th scope="col">{tr('Set by', 'កំណត់ដោយ')}</th><th scope="col">{tr('Saved', 'បានរក្សាទុក')}</th></tr></thead>
        <tbody>{rows.map((row) => <tr key={row.id}>
          <th scope="row">{number(row.rate)}{row.current && <span className="differs-tag">{tr('In use', 'កំពុងប្រើ')}</span>}{!row.current && new Date(row.effective_from) > new Date() && <span className="differs-tag">{tr('Scheduled', 'បានកំណត់ពេល')}</span>}</th>
          <td>{when(row.effective_from)}</td><td>{row.note || '—'}</td><td>{row.created_by}</td><td>{when(row.created_at)}</td>
        </tr>)}</tbody>
      </table></TableScroll>}
    <ConfirmDialog open={!!pending} title={tr('Save this exchange rate?', 'រក្សាទុកអត្រាប្តូរប្រាក់នេះ?')} confirmLabel={tr('Save rate', 'រក្សាទុកអត្រា')} busy={busy}
      onConfirm={() => void save()} onCancel={() => setPending(undefined)}>
      {pending && <p>{tr(`KHR ${number(pending.rate)} per USD 1, starting ${pending.effective_from ? when(pending.effective_from) : 'now'}. It cannot be edited afterwards.`, `${number(pending.rate)} រៀល ក្នុង 1 ដុល្លារ ចាប់ពី ${pending.effective_from ? when(pending.effective_from) : 'ឥឡូវនេះ'}។ មិនអាចកែប្រែបានក្រោយពេលរក្សាទុក។`)}</p>}
    </ConfirmDialog>
  </section>;
}
