import { useEffect, useId, useState } from 'react';
import { ArrowLeft, ArrowRight, X } from 'lucide-react';
import { api } from './api';
import { useStore } from './store';
import { ErrorBox, Field } from './ui';
import './catalog-admin.css';

export const photoUrls = (value: string) => value.split('\n').map((line) => line.trim()).filter(Boolean);

export function PhotoLinks({ value, onChange, purpose, busy, setBusy }: {
  value: string;
  onChange: (value: string) => void;
  purpose: 'catalog' | 'device';
  busy: boolean;
  setBusy: (busy: boolean) => void;
}) {
  const { tr } = useStore();
  const hint = useId();
  const [error, setError] = useState('');
  const [added, setAdded] = useState(false);
  const [moved, setMoved] = useState('');
  const [focus, setFocus] = useState<{ index: number; action: 'earlier' | 'later' | 'remove' }>();
  const urls = photoUrls(value);

  // Keep keyboard focus on the photo that just moved (or on the next photo after a removal).
  useEffect(() => {
    if (!focus) return;
    const order = focus.action === 'earlier' ? ['earlier', 'later'] : focus.action === 'later' ? ['later', 'earlier'] : ['remove'];
    for (const action of order) {
      const button = document.getElementById(`${hint}-${Math.min(focus.index, urls.length - 1)}-${action}`) as HTMLButtonElement | null;
      if (button && !button.disabled) { button.focus(); break; }
    }
    setFocus(undefined);
  }, [focus]);

  function move(index: number, offset: number) {
    const next = [...urls];
    const [photo] = next.splice(index, 1);
    next.splice(index + offset, 0, photo);
    onChange(next.join('\n'));
    setMoved(tr(`Photo moved to position ${index + offset + 1} of ${next.length}.`, `បានផ្លាស់រូបថតទៅទីតាំង ${index + offset + 1} ក្នុងចំណោម ${next.length}។`));
    setFocus({ index: index + offset, action: offset < 0 ? 'earlier' : 'later' });
  }

  function remove(index: number) {
    const next = urls.filter((_, position) => position !== index);
    onChange(next.join('\n'));
    setMoved(tr(`Photo removed. ${next.length} left.`, `បានដករូបថតចេញ។ នៅសល់ ${next.length}។`));
    if (next.length) setFocus({ index, action: 'remove' });
  }

  async function upload(image: File) {
    setError('');
    setAdded(false);
    if (image.size > 4 * 1024 * 1024) {
      setError(tr('Choose a photo up to 4 MB.', 'ជ្រើសរើសរូបថតទំហំអតិបរមា ៤ MB។'));
      return;
    }
    setBusy(true);
    const body = new FormData();
    body.append('image', image);
    body.append('purpose', purpose);
    try {
      const uploaded = await api<{ url: string }>('admin/media/images/', { method: 'POST', body });
      onChange([...photoUrls(value), uploaded.url].join('\n'));
      setAdded(true);
    } catch (problem) { setError((problem as Error).message); }
    finally { setBusy(false); }
  }

  return <div className="form-stack">
    <Field label={tr('Image URLs, one per line', 'តំណរូបភាព មួយតំណក្នុងមួយបន្ទាត់')}>
      <textarea value={value} readOnly={busy} onChange={(event) => onChange(event.target.value)} rows={3} />
    </Field>
    <Field label={tr('Upload photo', 'បញ្ចូលរូបថត')}>
      <input type="file" accept="image/jpeg,image/png,image/webp" aria-describedby={hint}
        disabled={busy || urls.length >= 15} onChange={(event) => {
          const image = event.currentTarget.files?.[0];
          event.currentTarget.value = '';
          if (image) void upload(image);
        }} />
      <small id={hint}>{tr('JPEG, PNG, or WebP up to 4 MB', 'JPEG, PNG ឬ WebP ទំហំអតិបរមា ៤ MB')}</small>
    </Field>
    {urls.length > 0 && <ol className="photo-order" aria-label={tr('Photo order — the first photo is the main one', 'លំដាប់រូបថត — រូបទីមួយជារូបចម្បង')}>
      {urls.map((url, index) => <li key={url + '#' + urls.slice(0, index).filter((item) => item === url).length}>
        <img src={url} alt={tr(`Photo ${index + 1}`, `រូបថត ${index + 1}`)} loading="lazy" />
        <div className="photo-tools">
          <span>{index === 0 ? tr('Main', 'ចម្បង') : '#' + (index + 1)}</span>
          <span>
            <button id={`${hint}-${index}-earlier`} type="button" className="icon-button" disabled={busy || index === 0} onClick={() => move(index, -1)}
              aria-label={tr(`Move photo ${index + 1} earlier`, `ផ្លាស់រូបថត ${index + 1} ទៅមុន`)}><ArrowLeft size={16} aria-hidden="true" /></button>
            <button id={`${hint}-${index}-later`} type="button" className="icon-button" disabled={busy || index === urls.length - 1} onClick={() => move(index, 1)}
              aria-label={tr(`Move photo ${index + 1} later`, `ផ្លាស់រូបថត ${index + 1} ទៅក្រោយ`)}><ArrowRight size={16} aria-hidden="true" /></button>
            <button id={`${hint}-${index}-remove`} type="button" className="icon-button" disabled={busy} onClick={() => remove(index)}
              aria-label={tr(`Remove photo ${index + 1}`, `ដករូបថត ${index + 1} ចេញ`)}><X size={16} aria-hidden="true" /></button>
          </span>
        </div>
      </li>)}
    </ol>}
    <span className="sr-only" role="status">{moved}</span>
    <ErrorBox>{error}</ErrorBox>
    {busy && <span role="status">{tr('Uploading photo…', 'កំពុងបញ្ចូលរូបថត…')}</span>}
    {added && !busy && <span role="status">{tr('Photo added to the list.', 'បានបន្ថែមរូបថតទៅក្នុងបញ្ជី។')}</span>}
  </div>;
}
