import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { api, listAll, newKey, statusName } from './api';
import { has } from './access';
import { useStore } from './store';
import { ErrorBox, Field } from './ui';

type StockOption = { id: number; sku: string; location: string };
type CountUnit = {
  id: number;
  serial_number: string;
  status: string;
  in_transit: boolean;
  expected_present: boolean;
};
type CountSnapshot = { inventory: number; snapshot_token: string; units: CountUnit[] };
type CountDecision = 'APPROVED' | 'REJECTED';
type CountRecord = {
  id: number;
  sku: string;
  requester: string;
  requested_by: number;
  reviewer: string | null;
  reason: string;
  status: string;
  created_at: string;
  observed_count: number;
  discrepancies: { missing: CountUnit[]; found: CountUnit[]; reservation_conflicts: CountUnit[] };
};
type RequestKey = { content: string; reference: string };

const pageSize = 40;
const countPath = (stock: number) => 'admin/inventory/' + stock + '/serialized-count/';

function requestKey(previous: RequestKey | undefined, payload: object): RequestKey {
  const content = JSON.stringify(payload);
  return previous?.content === content ? previous : { content, reference: newKey() };
}

export function SerializedCount({ inventory, changed }: { inventory: StockOption[]; changed: () => void }) {
  const { user, tr, lang } = useStore();
  const canRequest = has(user, 'request_adjustment');
  const canReview = has(user, 'manage_inventory');
  const [stock, setStock] = useState(0);
  const [snapshot, setSnapshot] = useState<CountSnapshot>();
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(false);
  const [loadingHistory, setLoadingHistory] = useState(true);
  const [historyError, setHistoryError] = useState('');
  const [records, setRecords] = useState<CountRecord[]>([]);
  const [observed, setObserved] = useState<Set<number>>(new Set());
  const [confirmed, setConfirmed] = useState(false);
  const [search, setSearch] = useState('');
  const [page, setPage] = useState(0);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [notice, setNotice] = useState('');
  const countKey = useRef<RequestKey | undefined>(undefined);
  const inspectionKey = useRef<RequestKey | undefined>(undefined);

  const loadHistory = useCallback(async () => {
    setLoadingHistory(true);
    setHistoryError('');
    try {
      setRecords(await listAll<CountRecord>('admin/serialized-counts/'));
    } catch (error) {
      setHistoryError((error as Error).message);
    } finally {
      setLoadingHistory(false);
    }
  }, []);

  useEffect(() => { void loadHistory(); }, [loadHistory]);

  useEffect(() => {
    if (!stock) return;
    const controller = new AbortController();
    setLoading(true);
    api<CountSnapshot>(countPath(stock), { signal: controller.signal })
      .then((loaded) => { if (!controller.signal.aborted) setSnapshot(loaded); })
      .catch((error: Error) => { if (!controller.signal.aborted) setProblem(error.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [stock, revision]);

  function resetSnapshot() {
    setSnapshot(undefined);
    setObserved(new Set());
    setConfirmed(false);
    setPage(0);
  }

  function toggleUnit(id: number) {
    setConfirmed(false);
    const next = new Set(observed);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setObserved(next);
  }

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setProblem('');
    setNotice('');
    try { await action(); }
    catch (error) { setProblem((error as Error).message); }
    finally { setBusy(false); }
  }

  function submitCount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!snapshot || snapshot.inventory !== stock || !confirmed) return;
    const form = event.currentTarget;
    const payload = {
      snapshot_token: snapshot.snapshot_token,
      observed_unit_ids: [...observed].sort((left, right) => left - right),
      reason: String(new FormData(form).get('reason') || '').trim(),
    };
    const key = countKey.current = requestKey(countKey.current, { stock, ...payload });
    void run(async () => {
      await api(countPath(stock), { json: { ...payload, reference: key.reference } });
      form.reset();
      resetSnapshot();
      setRevision((value) => value + 1);
      setNotice(tr('Count submitted for review.', 'បានដាក់ស្នើការរាប់សម្រាប់ពិនិត្យ។'));
      await loadHistory();
    });
  }

  function review(record: CountRecord, decision: CountDecision) {
    void run(async () => {
      await api('admin/serialized-counts/' + record.id + '/review/', { json: { decision } });
      changed();
      if (decision === 'APPROVED' && stock && observed.size === 0 && !confirmed) {
        resetSnapshot();
        setRevision((value) => value + 1);
      }
      setNotice(decision === 'APPROVED' ? tr('Count approved.', 'បានអនុម័តការរាប់។') : tr('Count rejected.', 'បានបដិសេធការរាប់។'));
      await loadHistory();
    });
  }

  function inspect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const unit = Number(values.get('unit'));
    const payload = { disposition: values.get('disposition'), reason: String(values.get('reason') || '').trim() };
    const key = inspectionKey.current = requestKey(inspectionKey.current, { stock, unit, ...payload });
    void run(async () => {
      await api('admin/inventory/' + stock + '/units/' + unit + '/inspection/', { json: { ...payload, reference: key.reference } });
      form.reset();
      resetSnapshot();
      setRevision((value) => value + 1);
      changed();
      setNotice(tr('Inspection recorded. The device list was refreshed.', 'បានកត់ត្រាការត្រួតពិនិត្យ និងធ្វើបច្ចុប្បន្នភាពបញ្ជីឧបករណ៍។'));
    });
  }

  const units = snapshot?.units || [];
  const matchingUnits = units.filter((unit) => unit.serial_number.toLowerCase().includes(search.trim().toLowerCase()));
  const quarantined = units.filter((unit) => unit.status === 'QUARANTINED');
  const labels: Record<string, string> = {
    AVAILABLE: tr('Available', 'អាចលក់បាន'),
    RESERVED: tr('Reserved', 'បានកក់'),
    QUARANTINED: tr('Quarantined', 'ដាក់ដោយឡែក'),
    DAMAGED: tr('Damaged', 'ខូច'),
    MISSING: tr('Missing', 'បាត់'),
    PENDING: tr('Pending', 'រង់ចាំពិនិត្យ'),
    APPROVED: tr('Approved', 'បានអនុម័ត'),
    REJECTED: tr('Rejected', 'បានបដិសេធ'),
  };

  return <section className="panel form-stack">
    <h2>{tr('Serialized stock counts', 'ការរាប់ស្តុកតាមលេខស៊េរី')}</h2>
    <ErrorBox>{problem}</ErrorBox>
    {notice && <p role="status">{notice}</p>}
    <div className="inline-form">
      <Field label={tr('Serialized SKU', 'SKU ដែលមានលេខស៊េរី')}>
        <select value={stock || ''} disabled={busy} onChange={(event) => {
          resetSnapshot(); setProblem(''); setNotice(''); setSearch('');
          setLoading(false); setStock(Number(event.target.value));
        }}>
          <option value="">{tr('Choose a SKU', 'ជ្រើសរើស SKU')}</option>
          {inventory.map((item) => <option key={item.id} value={item.id}>{item.sku} · {item.location}</option>)}
        </select>
      </Field>
      {stock > 0 && <button type="button" className="button secondary" disabled={busy || loading} onClick={() => {
        resetSnapshot(); setProblem(''); setRevision((value) => value + 1);
      }}>{tr('Reload devices', 'ផ្ទុកឧបករណ៍ឡើងវិញ')}</button>}
    </div>
    {loading && <p role="status">{tr('Loading devices…', 'កំពុងផ្ទុកឧបករណ៍…')}</p>}
    {snapshot && canRequest && <form className="form-stack" onSubmit={submitCount}>
      <p className="muted">{tr('Check every device physically present. Confirm any recovered device by its serial number.', 'គូសឧបករណ៍ទាំងអស់ដែលមាននៅទីតាំង។ ផ្ទៀងផ្ទាត់ឧបករណ៍ដែលរកឃើញវិញតាមលេខស៊េរី។')}</p>
      <div className="inline-form">
        <Field label={tr('Find serial number', 'ស្វែងរកលេខស៊េរី')}><input type="search" value={search} onChange={(event) => { setSearch(event.target.value); setPage(0); }} /></Field>
        <p aria-live="polite">{tr('Devices observed', 'ឧបករណ៍ដែលបានឃើញ')} <strong>{observed.size}</strong></p>
      </div>
      {matchingUnits.length > 0 ? <div className="table-wrap"><table>
        <thead><tr><th scope="col">{tr('Serial number', 'លេខស៊េរី')}</th><th scope="col">{tr('Recorded status', 'ស្ថានភាពក្នុងប្រព័ន្ធ')}</th><th scope="col">{tr('Present', 'មាននៅទីតាំង')}</th></tr></thead>
        <tbody>{matchingUnits.slice(page * pageSize, (page + 1) * pageSize).map((unit) => <tr key={unit.id}>
          <th scope="row">{unit.serial_number}</th><td>{unit.in_transit ? tr('In transit', 'កំពុងដឹកជញ្ជូន') : labels[unit.status] ?? statusName(unit.status)}</td>
          <td><input type="checkbox" aria-label={tr('Present', 'មាននៅទីតាំង') + ' ' + unit.serial_number} checked={observed.has(unit.id)} disabled={busy} onChange={() => toggleUnit(unit.id)} /></td>
        </tr>)}</tbody>
      </table></div> : <p className="muted">{tr('No matching devices.', 'រកមិនឃើញឧបករណ៍ដែលត្រូវគ្នា។')}</p>}
      {matchingUnits.length > pageSize && <div className="button-row">
        <button type="button" className="plain-button" disabled={page === 0} onClick={() => setPage(page - 1)}>{tr('Previous', 'មុន')}</button>
        <span>{page + 1} / {Math.ceil(matchingUnits.length / pageSize)}</span>
        <button type="button" className="plain-button" disabled={(page + 1) * pageSize >= matchingUnits.length} onClick={() => setPage(page + 1)}>{tr('Next', 'បន្ទាប់')}</button>
      </div>}
      <Field label={tr('Count reason', 'មូលហេតុនៃការរាប់')}><input name="reason" maxLength={240} required disabled={busy} /></Field>
      <label className="check-field"><input type="checkbox" checked={confirmed} disabled={busy} onChange={(event) => setConfirmed(event.target.checked)} />{tr('I checked the physical stock for this SKU.', 'ខ្ញុំបានរាប់ស្តុកជាក់ស្តែងសម្រាប់ SKU នេះ។')}</label>
      <div><button className="button secondary" disabled={busy || !confirmed}>{tr('Submit serialized count', 'ដាក់ស្នើការរាប់តាមលេខស៊េរី')}</button></div>
    </form>}
    {canReview && quarantined.length > 0 && <form className="form-stack" onSubmit={inspect}>
      <h3>{tr('Review quarantined devices', 'ពិនិត្យឧបករណ៍ដែលដាក់ដោយឡែក')}</h3>
      <div className="inline-form">
        <Field label={tr('Device', 'ឧបករណ៍')}><select name="unit" required disabled={busy}><option value="">{tr('Choose a device', 'ជ្រើសរើសឧបករណ៍')}</option>{quarantined.map((unit) => <option key={unit.id} value={unit.id}>{unit.serial_number}</option>)}</select></Field>
        <Field label={tr('Inspection result', 'លទ្ធផលត្រួតពិនិត្យ')}><select name="disposition" required disabled={busy}>
          <option value="">{tr('Choose a result', 'ជ្រើសរើសលទ្ធផល')}</option>
          <option value="AVAILABLE">{tr('Approved for sale', 'អនុម័តឱ្យលក់')}</option>
          <option value="DAMAGED">{tr('Damaged', 'ខូច')}</option>
        </select></Field>
        <Field label={tr('Inspection findings', 'ព័ត៌មាននៃការត្រួតពិនិត្យ')}><input name="reason" required maxLength={240} disabled={busy} /></Field>
        <button className="button secondary" disabled={busy}>{tr('Record inspection', 'កត់ត្រាការត្រួតពិនិត្យ')}</button>
      </div>
    </form>}
    <h3>{tr('Count requests', 'សំណើការរាប់ស្តុក')}</h3>
    <ErrorBox>{historyError}</ErrorBox>
    {loadingHistory && <p role="status">{tr('Loading count requests…', 'កំពុងផ្ទុកសំណើការរាប់…')}</p>}
    {!loadingHistory && !records.length && !historyError && <p className="muted">{tr('No count requests yet.', 'មិនទាន់មានសំណើការរាប់នៅឡើយ។')}</p>}
    {records.length > 0 && <div className="table-wrap"><table><thead><tr>
      <th scope="col">SKU</th><th scope="col">{tr('Requested by', 'អ្នកស្នើសុំ')}</th><th scope="col">{tr('Count details', 'ព័ត៌មានរាប់ស្តុក')}</th><th scope="col">{tr('Review', 'ពិនិត្យ')}</th>
    </tr></thead><tbody>{records.map((record) => {
      const { missing, found, reservation_conflicts: conflicts } = record.discrepancies;
      // Owner decision (Phase 06): a second person reviews a count; only the owner may review their own.
      const canDecide = canReview && record.status === 'PENDING' && (record.requested_by !== user?.id || user?.role.toUpperCase() === 'OWNER');
      return <tr key={record.id}>
        <th scope="row">{record.sku}</th>
        <td>{record.requester}<small>{new Date(record.created_at).toLocaleString(lang === 'km' ? 'km-KH' : 'en', { timeZone: 'Asia/Phnom_Penh' })}</small></td>
        <td><details><summary>{tr('Devices observed', 'ឧបករណ៍ដែលបានឃើញ')} {record.observed_count}</summary>
          <p>{record.reason}</p>
          {missing.length > 0 && <p>{tr('Missing', 'បាត់')} · {missing.map((unit) => unit.serial_number).join(', ')}</p>}
          {found.length > 0 && <p>{tr('Found for quarantine inspection', 'រកឃើញវិញ សម្រាប់ត្រួតពិនិត្យ')} · {found.map((unit) => unit.serial_number).join(', ')}</p>}
          {conflicts.length > 0 && <p>{tr('Resolve these reservations before recounting', 'ដោះស្រាយការកក់ទាំងនេះ មុនរាប់ឡើងវិញ')} · {conflicts.map((unit) => unit.serial_number).join(', ')}</p>}
        </details></td>
        <td><span>{labels[record.status] ?? statusName(record.status)}</span>{record.reviewer && <small>{record.reviewer}</small>}
          {canDecide && <div className="button-row">
            <button type="button" className="plain-button" disabled={busy || conflicts.length > 0} onClick={() => review(record, 'APPROVED')}>{tr('Approve count', 'អនុម័តការរាប់')}</button>
            <button type="button" className="plain-button" disabled={busy} onClick={() => review(record, 'REJECTED')}>{tr('Reject count', 'បដិសេធការរាប់')}</button>
          </div>}</td>
      </tr>;
    })}</tbody></table></div>}
  </section>;
}
