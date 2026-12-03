import { useState } from 'react';
import axios from 'axios';
import toast from 'react-hot-toast';
import { API_BASE_URL } from '../utils/constants';
import Dialog from './Dialog';
import FormField from './FormField';

const endpoint = `${API_BASE_URL}/calendar`;

export default function CalendarFilesDialog({ initialStart, initialEnd, onClose, onImport }) {
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [start, setStart] = useState(initialStart);
  const [end, setEnd] = useState(initialEnd);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const conflicts = preview?.events.some(event => event.status === 'Conflict');

  const run = async action => {
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (failure) {
      setError(failure.response?.data?.error || 'Could not exchange the calendar. Check the file, date range and connection.');
      if (failure.response?.status === 409) setPreview(null);
    } finally {
      setBusy(false);
    }
  };

  const transfer = async () => {
    const url = preview ? '/import' : '/import/preview';
    const headers = { 'Content-Type': 'text/calendar' };
    if (preview) headers['If-Match'] = `"${preview.digest}"`;
    const { data } = await axios.post(`${endpoint}${url}`, file, { headers });
    if (preview) {
      await onImport();
      onClose();
      toast.success(`Imported ${data.imported} ${data.imported === 1 ? 'commitment' : 'commitments'}`);
    } else {
      setPreview(data);
    }
  };

  return <Dialog title="Calendar files" onClose={() => !busy && onClose()}>
    <div className="work-form settings-form calendar-files" aria-busy={busy}>
      <form className="settings-section" onSubmit={event => {
        event.preventDefault();
        void run(async () => {
          const response = await axios.get(`${endpoint}/export`, { params: { start, end }, responseType: 'blob' });
          const url = URL.createObjectURL(response.data);
          const link = document.createElement('a');
          link.href = url;
          link.download = `tempora-calendar-${start}.ics`;
          link.click();
          window.setTimeout(() => URL.revokeObjectURL(url), 1000);
        });
      }}>
        <h3>Export events and scheduled blocks</h3>
        <div className="work-form-grid">
          <FormField label="Start date" type="date" value={start} onChange={event => setStart(event.target.value)} required />
          <FormField label="End before" type="date" value={end} min={start} onChange={event => setEnd(event.target.value)} required />
        </div>
        <button type="submit" className="quiet-button" disabled={busy || end <= start}>Download calendar</button>
      </form>
      <section className="settings-section">
        <h3>Import fixed commitments</h3>
        <label className="form-field">
          <span>iCalendar file</span>
          <input type="file" accept=".ics,text/calendar" disabled={busy} onChange={event => {
            setPreview(null);
            setError('');
            setFile(event.target.files[0] || null);
          }} />
        </label>
        {preview && <>
          <p role="status">{preview.ready} ready · {preview.skipped.length} unsupported · {preview.events.filter(event => event.status === 'Duplicate').length} duplicates</p>
          {conflicts && <p className="work-error" role="alert">This file overlaps existing or imported calendar events. Resolve the conflicts before importing.</p>}
          <ul className="calendar-import-preview" aria-label="Import preview">
            {preview.events.map((event, index) => <li key={index}>
              <strong>{event.title}</strong>
              <span>{event.status} · {event.start.slice(0, event.all_day ? 10 : 16).replace('T', ' ')}</span>
            </li>)}
            {preview.skipped.map((message, index) => <li key={`skipped-${index}`}>{message}</li>)}
          </ul>
        </>}
        <button type="button" className={preview ? 'primary-button' : 'quiet-button'}
          disabled={busy || !file || Boolean(preview && (!preview.ready || conflicts))} onClick={() => void run(transfer)}>
          {preview ? 'Import ready events' : 'Preview import'}
        </button>
      </section>
      {error && <p className="work-error" role="alert">{error}</p>}
    </div>
  </Dialog>;
}
