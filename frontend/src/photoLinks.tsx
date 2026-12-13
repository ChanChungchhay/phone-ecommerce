import { useId, useState } from 'react';
import { api } from './api';
import { useStore } from './store';
import { ErrorBox, Field } from './ui';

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
        disabled={busy || photoUrls(value).length >= 15} onChange={(event) => {
          const image = event.currentTarget.files?.[0];
          event.currentTarget.value = '';
          if (image) void upload(image);
        }} />
      <small id={hint}>{tr('JPEG, PNG, or WebP up to 4 MB', 'JPEG, PNG ឬ WebP ទំហំអតិបរមា ៤ MB')}</small>
    </Field>
    <ErrorBox>{error}</ErrorBox>
    {busy && <span role="status">{tr('Uploading photo…', 'កំពុងបញ្ចូលរូបថត…')}</span>}
    {added && !busy && <span role="status">{tr('Photo added to the list.', 'បានបន្ថែមរូបថតទៅក្នុងបញ្ជី។')}</span>}
  </div>;
}
