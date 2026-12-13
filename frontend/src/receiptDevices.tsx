import { useState } from 'react';
import { PhotoLinks, photoUrls } from './photoLinks';
import { useStore } from './store';
import { Field } from './ui';

const serialFor = (entry: string) => entry.split(',')[0].trim().toUpperCase();
const empty = { grade: '', battery: '', notes: '', history: '', warranty: '', terms: '', photos: '' };
type Inspection = typeof empty;

export function ReceiptDevices({ uploading, setUploading }: {
  uploading: boolean;
  setUploading: (busy: boolean) => void;
}) {
  const { tr } = useStore();
  const [units, setUnits] = useState('');
  const [selected, setSelected] = useState('');
  const [details, setDetails] = useState(new Map<string, Inspection>());
  const serials = [...new Set(units.split('\n').map(serialFor).filter(Boolean))];
  const serial = serials.includes(selected) ? selected : '';
  const inspection = details.get(serial) || empty;
  const update = (field: keyof Inspection, value: string) => {
    setDetails((current) => {
      const previous = current.get(serial) || empty;
      return new Map(current).set(serial, { ...previous, [field]: value });
    });
  };
  const payload = Object.fromEntries(serials.flatMap((id) => {
    const entry = details.get(id);
    return entry ? [[id, {
      condition_grade: entry.grade,
      battery_health: entry.battery === '' ? undefined : Number(entry.battery),
      inspection: entry.notes ? { notes: entry.notes } : undefined,
      history: entry.history,
      warranty_months: entry.warranty === '' ? undefined : Number(entry.warranty),
      warranty_terms: entry.terms,
      images: photoUrls(entry.photos),
    }]] : [];
  }));

  return <>
    <Field label={tr('One device per line: serial, IMEI(s). Enter accepted units first.', 'មួយឧបករណ៍ក្នុងមួយបន្ទាត់៖ ស៊េរី, IMEI។ ដាក់ឧបករណ៍ដែលទទួលយកមុន។')}>
      <textarea name="units" value={units} readOnly={uploading} onChange={(event) => setUnits(event.target.value)} required rows={4} />
    </Field>
    <input type="hidden" name="unit_details" value={JSON.stringify(payload)} />
    {serials.length > 0 && <details>
      <summary>{tr('Device inspection and photos', 'ការត្រួតពិនិត្យឧបករណ៍ និងរូបថត')}</summary>
      <div className="form-stack">
        <Field label={tr('Select a device', 'ជ្រើសរើសឧបករណ៍')}>
          <select value={serial} disabled={uploading} onChange={(event) => setSelected(event.target.value)}><option value="">—</option>
            {serials.map((id) => <option key={id} value={id}>{id}</option>)}
          </select>
        </Field>
        {serial && <>
          <div className="field-group">
            <Field label={tr('Condition grade', 'ចំណាត់ថ្នាក់សភាព')}><input maxLength={30} value={inspection.grade} onChange={(event) => update('grade', event.target.value)} /></Field>
            <Field label={tr('Battery health %', 'សុខភាពថ្ម %')}><input type="number" min="0" max="100" step="1" value={inspection.battery} onChange={(event) => update('battery', event.target.value)} /></Field>
            <Field label={tr('Warranty months', 'ខែធានា')}><input type="number" min="0" max="120" step="1" value={inspection.warranty} onChange={(event) => update('warranty', event.target.value)} /></Field>
          </div>
          <Field label={tr('Inspection findings', 'លទ្ធផលត្រួតពិនិត្យ')}><textarea maxLength={1000} value={inspection.notes} onChange={(event) => update('notes', event.target.value)} /></Field>
          <Field label={tr('Known repair history', 'ប្រវត្តិជួសជុលដែលបានដឹង')}><textarea maxLength={8000} value={inspection.history} onChange={(event) => update('history', event.target.value)} /></Field>
          <Field label={tr('Device warranty terms', 'លក្ខខណ្ឌធានាឧបករណ៍')}><textarea maxLength={5000} value={inspection.terms} onChange={(event) => update('terms', event.target.value)} /></Field>
          <PhotoLinks key={serial} purpose="device" value={inspection.photos} onChange={(value) => update('photos', value)} busy={uploading} setBusy={setUploading} />
        </>}
      </div>
    </details>}
  </>;
}
