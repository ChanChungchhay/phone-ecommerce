import { useEffect, useState, type FormEvent } from 'react';
import { api, statusName } from './api';
import { businessDateTime, orderStatus } from './customer-order';
import { useStore } from './store';
import { ErrorBox, Field } from './ui';

type Delivery = { id: number; order_id: number; channel: string; event: string; state: string; attempts: number; created_at: string; last_result: string };
type DeliveryPage = { count: number; next: string | null; previous: string | null; results: Delivery[] };

export function NotificationDeliveries() {
  const { tr, lang } = useStore();
  const [filter, setFilter] = useState('REVIEW');
  const [page, setPage] = useState(1);
  const [revision, setRevision] = useState(0);
  const [result, setResult] = useState<DeliveryPage>();
  const [problem, setProblem] = useState('');
  const [reviewing, setReviewing] = useState<number>();
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    const query = new URLSearchParams({ page: String(page) });
    if (filter) query.set('state', filter);
    setProblem('');
    setResult(undefined);
    api<DeliveryPage>('admin/notification-deliveries/?' + query, { signal: controller.signal })
      .then((data) => { if (!controller.signal.aborted) setResult(data); })
      .catch((error: Error) => { if (!controller.signal.aborted) setProblem(error.message); });
    return () => controller.abort();
  }, [filter, page, revision]);

  async function resolve(event: FormEvent<HTMLFormElement>, delivery: Delivery) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setReviewing(delivery.id);
    setProblem('');
    setSaved(false);
    try {
      await api('admin/notification-deliveries/' + delivery.id + '/resolve/', { json: { outcome: fields.get('outcome') } });
      if (result?.results.length === 1 && page > 1 && filter === 'REVIEW') setPage(page - 1);
      setSaved(true);
      setRevision((current) => current + 1);
    } catch (error) { setProblem((error as Error).message); }
    finally { setReviewing(undefined); }
  }

  const states = [
    ['REVIEW', tr('Needs review', 'ត្រូវការពិនិត្យ')], ['PENDING', tr('Queued', 'បានដាក់ជាជួរ')],
    ['RETRY', tr('Scheduled retry', 'គ្រោងព្យាយាមម្ដងទៀត')], ['CLAIMED', tr('Preparing delivery', 'កំពុងរៀបចំការផ្ញើ')],
    ['SENDING', tr('Sending', 'កំពុងផ្ញើ')],
    ['DELIVERED', tr('Accepted by provider', 'អ្នកផ្តល់សេវាបានទទួល')], ['FAILED', tr('Closed as failed', 'បិទដោយបរាជ័យ')],
    ['SUPPRESSED', tr('Skipped', 'បានរំលង')],
  ];
  return <section className="panel form-stack">
    <div className="section-title"><h2>{tr('Order notification deliveries', 'ការផ្ញើសារជូនដំណឹងអំពីការបញ្ជាទិញ')}</h2>
      <button type="button" className="button secondary" disabled={reviewing !== undefined} onClick={() => setRevision((value) => value + 1)}>{tr('Refresh', 'ធ្វើបច្ចុប្បន្នភាព')}</button>
    </div>
    <Field label={tr('Delivery state', 'ស្ថានភាពផ្ញើសារ')}><select value={filter} disabled={reviewing !== undefined} onChange={(event) => {
      setFilter(event.target.value); setPage(1); setSaved(false);
    }}><option value="">{tr('All states', 'គ្រប់ស្ថានភាព')}</option>
      {states.map(([state, title]) => <option key={state} value={state}>{title}</option>)}
    </select></Field>
    <ErrorBox>{problem}</ErrorBox>
    {saved && <p role="status">{tr('Delivery decision recorded.', 'បានកត់ត្រាការសម្រេចចិត្តអំពីការផ្ញើសារ។')}</p>}
    {!result && !problem && <p role="status">{tr('Loading deliveries…', 'កំពុងផ្ទុកការផ្ញើសារ…')}</p>}
    {result && !result.results.length && <p className="muted">{tr('No deliveries match this state.', 'គ្មានការផ្ញើសារដែលត្រូវនឹងស្ថានភាពនេះទេ។')}</p>}
    {!!result?.results.length && <div className="table-wrap"><table>
      <thead><tr>{[tr('Order ID', 'លេខសម្គាល់ការបញ្ជាទិញ'), tr('Channel', 'ឆានែល'), tr('Event', 'ព្រឹត្តិការណ៍'), tr('State', 'ស្ថានភាព'), tr('Attempts', 'ការព្យាយាម'), tr('Review', 'ពិនិត្យ')].map((title) => <th scope="col" key={title}>{title}</th>)}</tr></thead>
      <tbody>{result.results.map((delivery) => <tr key={delivery.id}>
        <td>{delivery.order_id}<small>{businessDateTime(delivery.created_at, lang, true)}</small></td>
        <td>{delivery.channel === 'EMAIL' ? tr('Email', 'អ៊ីមែល') : 'Telegram'}</td>
        <td>{orderStatus(delivery.event, lang)}</td>
        <td>{states.find(([state]) => state === delivery.state)?.[1] || statusName(delivery.state)}{delivery.last_result && <small>{statusName(delivery.last_result)}</small>}</td>
        <td>{delivery.attempts}</td>
        <td>{delivery.state === 'REVIEW' && <form className="form-stack" onSubmit={(event) => void resolve(event, delivery)}>
          <Field label={tr('Verified outcome', 'លទ្ធផលដែលបានផ្ទៀងផ្ទាត់')}><select name="outcome" required defaultValue="" disabled={reviewing !== undefined}>
            <option value="">—</option><option value="DELIVERY_CONFIRMED">{tr('Delivery confirmed', 'បានបញ្ជាក់ថាបានផ្ញើ')}</option>
            <option value="NOT_DELIVERED_CONFIRMED">{tr('Non-delivery confirmed, retry', 'បានបញ្ជាក់ថាមិនបានផ្ញើ ព្យាយាមម្ដងទៀត')}</option>
            <option value="CLOSE_WITHOUT_RETRY">{tr('Close without retry', 'បិទដោយមិនព្យាយាមម្ដងទៀត')}</option>
          </select></Field>
          <button className="button secondary" disabled={reviewing !== undefined}>{tr('Record decision', 'កត់ត្រាការសម្រេចចិត្ត')}</button>
        </form>}</td>
      </tr>)}</tbody>
    </table></div>}
    {(result?.next || result?.previous) && <div className="button-row">
      <button type="button" className="button secondary" disabled={!result.previous || reviewing !== undefined} onClick={() => setPage(page - 1)}>{tr('Previous page', 'ទំព័រមុន')}</button>
      <button type="button" className="button secondary" disabled={!result.next || reviewing !== undefined} onClick={() => setPage(page + 1)}>{tr('Next page', 'ទំព័របន្ទាប់')}</button>
    </div>}
  </section>;
}
