import { useRef, useState, type FormEvent } from 'react';
import { ArrowDownToLine, ArrowUpFromLine, Lock, LockOpen } from 'lucide-react';
import { amount, api, newKey, type ShiftListing } from './api';
import { countReview, toMinor } from './pos-logic';
import { useStore } from './store';
import { ErrorBox, Field } from './ui';

type Props = { listing: ShiftListing | null; reload: () => Promise<void>; online: boolean; error: string };

/** The register and cash shift (D-08): open with a float, move cash in or out with a reason, close with a count. */
export function ShiftPanel({ listing, reload, online, error }: Props) {
  const { lang, tr } = useStore();
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  const [registerId, setRegisterId] = useState('');
  const [count, setCount] = useState('');
  const [open, setOpen] = useState<'' | 'move' | 'close'>('');
  // One key per paid-in or paid-out form. A lost response resent with the same key records it once.
  const moveKey = useRef(newKey());
  const shift = listing?.current ?? null;
  const drawer = listing?.drawer ?? null;
  const registers = listing?.registers ?? [];
  const busyRegisters = new Set(listing?.busy_registers ?? []);
  const chosen = registers.find((entry) => String(entry.id) === registerId)
    ?? registers.find((entry) => !busyRegisters.has(entry.id));
  const step = (currency: string | undefined) => currency === 'KHR' ? '1' : '0.01';

  async function send(path: string, json: unknown, after?: () => void) {
    if (busy || !online) return;
    setBusy(true); setProblem('');
    try {
      await api(path, { json });
      after?.();
      await reload();
    } catch (failure) { setProblem((failure as Error).message); }
    finally { setBusy(false); }
  }
  function openShift(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void send('pos/shifts/', { register_id: Number(form.get('register_id')), opening_float: form.get('opening_float') });
  }
  function move(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    void send('pos/cash-movements/', {
      kind: form.get('kind'), amount: form.get('amount'), reason: form.get('reason'), idempotency_key: moveKey.current,
    }, () => { element.reset(); moveKey.current = newKey(); setOpen(''); });
  }
  function closeShift(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send('pos/shifts/', { action: 'close', closing_count: count }, () => { setCount(''); setOpen(''); });
  }

  const review = shift && drawer && count ? countReview(count, drawer.expected, shift.currency, drawer.owner_review_above) : null;
  const reviewText = !review ? '' : review.level === '' ? tr('The count matches the drawer.', 'ចំនួនត្រូវនឹងថតប្រាក់។')
    : (review.short ? tr('Short by ', 'ខ្វះ ') : tr('Over by ', 'លើស ')) + amount(review.difference, shift!.currency, lang) + '. '
      + (review.level === 'OWNER' ? tr('The owner will review this shift.', 'ម្ចាស់ហាងនឹងពិនិត្យវេននេះ។')
        : tr('A manager will review this shift.', 'អ្នកគ្រប់គ្រងនឹងពិនិត្យវេននេះ។'));
  const closed = listing?.recent.filter((entry) => entry.closed_at) ?? [];

  return <section className="panel pos-shift" aria-labelledby="pos-shift-title">
    <div className="pos-shift-status">
      <h2 id="pos-shift-title">{tr('Register shift', 'វេនម៉ាស៊ីនគិតលុយ')}</h2>
      {shift ? <p className="inline-info"><span className="status-chip" data-tone="good"><LockOpen size={14} aria-hidden="true" />{tr('Open', 'បើក')}</span>
        {shift.register} · {shift.currency} · {tr('Float', 'ប្រាក់ដើម')} {amount(shift.opening_float, shift.currency, lang)}</p>
        : <p className="inline-info"><span className="status-chip" data-tone="wait"><Lock size={14} aria-hidden="true" />{tr('Closed', 'បិទ')}</span>
          {tr('Open a shift to take cash.', 'បើកវេនដើម្បីទទួលសាច់ប្រាក់។')}</p>}
    </div>

    {shift && drawer && <dl className="pos-drawer" aria-label={tr('Cash drawer', 'ថតប្រាក់')}>
      <div><dt>{tr('Cash sales', 'លក់សាច់ប្រាក់')}</dt><dd>{amount(drawer.sales, shift.currency, lang)} <small>({drawer.sale_count})</small></dd></div>
      {Number(drawer.refunds) > 0 && <div><dt>{tr('Refunds', 'សងប្រាក់')}</dt><dd>−{amount(drawer.refunds, shift.currency, lang)}</dd></div>}
      <div><dt>{tr('Paid in', 'ដាក់ចូល')}</dt><dd>{amount(drawer.paid_in, shift.currency, lang)}</dd></div>
      <div><dt>{tr('Paid out', 'ដកចេញ')}</dt><dd>{amount(drawer.paid_out, shift.currency, lang)}</dd></div>
      <div className="pos-drawer-expected"><dt>{tr('Should be in the drawer', 'គួរមានក្នុងថត')}</dt><dd>{amount(drawer.expected, shift.currency, lang)}</dd></div>
    </dl>}

    {!shift && listing && (registers.length ? <form className="inline-form" onSubmit={openShift}>
      <Field label={tr('Register', 'ម៉ាស៊ីនគិតលុយ')}>
        <select name="register_id" required value={chosen ? String(chosen.id) : ''} onChange={(event) => setRegisterId(event.target.value)}>
          {registers.map((entry) => <option key={entry.id} value={entry.id} disabled={busyRegisters.has(entry.id)}>
            {entry.name} · {entry.currency}{busyRegisters.has(entry.id) ? ' · ' + tr('in use', 'កំពុងប្រើ') : ''}</option>)}
        </select>
      </Field>
      <Field label={tr('Opening float', 'ប្រាក់ដើម') + (chosen ? ' (' + chosen.currency + ')' : '')}>
        <input name="opening_float" type="number" inputMode="decimal" min="0" step={step(chosen?.currency)} required defaultValue="0" />
      </Field>
      <button className="button primary" disabled={busy || !online || !chosen}>{tr('Open shift', 'បើកវេន')}</button>
    </form> : <p className="muted">{tr('No register is set up. Ask the owner to add one in Admin → Store & registers.', 'មិនទាន់មានម៉ាស៊ីនគិតលុយ។ សូមឲ្យម្ចាស់ហាងបន្ថែមក្នុងផ្នែកគ្រប់គ្រង។')}</p>)}

    {shift && <div className="button-row pos-shift-actions">
      <button type="button" className="button secondary" aria-expanded={open === 'move'} aria-controls="pos-move" onClick={() => setOpen(open === 'move' ? '' : 'move')}>
        <ArrowDownToLine size={17} aria-hidden="true" />{tr('Paid in / out', 'ដាក់ចូល / ដកចេញ')}</button>
      <button type="button" className="button secondary" aria-expanded={open === 'close'} aria-controls="pos-close" onClick={() => setOpen(open === 'close' ? '' : 'close')}>
        <Lock size={17} aria-hidden="true" />{tr('Close shift', 'បិទវេន')}</button>
    </div>}

    {shift && open === 'move' && <form id="pos-move" className="inline-form pos-shift-form" onSubmit={move}>
      <fieldset className="segmented">
        <legend className="field-label">{tr('Cash movement', 'ចលនាសាច់ប្រាក់')}</legend>
        <label><input type="radio" name="kind" value="PAID_IN" defaultChecked /><span><ArrowDownToLine size={17} aria-hidden="true" />{tr('Paid in', 'ដាក់ចូល')}</span></label>
        <label><input type="radio" name="kind" value="PAID_OUT" /><span><ArrowUpFromLine size={17} aria-hidden="true" />{tr('Paid out', 'ដកចេញ')}</span></label>
      </fieldset>
      <Field label={tr('Amount', 'ចំនួន') + ' (' + shift.currency + ')'}><input name="amount" type="number" inputMode="decimal" min={step(shift.currency)} step={step(shift.currency)} required /></Field>
      <Field label={tr('Reason', 'មូលហេតុ')}><input name="reason" required maxLength={240} placeholder={tr('e.g. change from the bank', 'ឧ. ប្រាក់អាប់ពីធនាគារ')} /></Field>
      <button className="button primary" disabled={busy || !online}>{tr('Record', 'កត់ត្រា')}</button>
    </form>}

    {shift && open === 'close' && <form id="pos-close" className="inline-form pos-shift-form" onSubmit={closeShift}>
      <Field label={tr('Counted cash', 'សាច់ប្រាក់ដែលបានរាប់') + ' (' + shift.currency + ')'}>
        <input type="number" inputMode="decimal" min="0" step={step(shift.currency)} required value={count} onChange={(event) => setCount(event.target.value)}
          aria-invalid={!!count && Number.isNaN(toMinor(count, shift.currency))} aria-describedby="pos-close-review" />
      </Field>
      <button className="button primary" disabled={busy || !online || !review}>{tr('Close shift', 'បិទវេន')}</button>
      <p id="pos-close-review" className="pos-review-hint" role="status" data-level={review?.level ?? ''}>{reviewText}</p>
    </form>}

    <ErrorBox>{problem || error}</ErrorBox>
    {closed.length > 0 && <details className="pos-history"><summary>{tr('Recent shifts', 'វេនថ្មីៗ')}</summary>
      {closed.map((entry) => <p key={entry.id}>{entry.register} · {new Date(entry.closed_at!).toLocaleString()} · {tr('Difference', 'ភាពខុសគ្នា')} {amount(entry.discrepancy || '0', entry.currency, lang)}
        {entry.needs_review ? ' · ' + (entry.review_level === 'OWNER' ? tr('owner review', 'ម្ចាស់ពិនិត្យ') : tr('manager review', 'អ្នកគ្រប់គ្រងពិនិត្យ')) : ''}</p>)}
    </details>}
  </section>;
}
