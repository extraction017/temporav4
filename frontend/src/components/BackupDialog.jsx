import { useState } from 'react';
import axios from 'axios';
import { API_BASE_URL } from '../utils/constants';
import Dialog from './Dialog';

const endpoint = `${API_BASE_URL}/backup`;
const maxBytes = 16 * 1024 * 1024;
const uploadHeaders = { 'Content-Type': 'application/json' };

export default function BackupDialog({ onClose }) {
  const [file, setFile] = useState(null);
  const [summary, setSummary] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [recovery, setRecovery] = useState('');

  const run = async (action, message) => {
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (failure) {
      let detail = failure.response?.data;
      if (detail instanceof Blob && detail.type.includes('application/json')) {
        detail = await detail.text().then(JSON.parse).catch(() => null);
      }
      setError(typeof detail?.error === 'string' ? detail.error : message);
    } finally {
      setBusy(false);
    }
  };

  const download = () => run(async () => {
    const response = await axios.get(endpoint, { responseType: 'blob', timeout: 60000 });
    const url = URL.createObjectURL(response.data);
    const link = document.createElement('a');
    link.href = url;
    link.download = response.headers['content-disposition']?.match(/filename="?([\w.-]+)/)?.[1] || 'tempora-backup.json';
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }, 'Could not download the backup. Check that Tempora is running and try again.');

  const choose = event => {
    const chosen = event.target.files[0];
    setFile(null);
    setSummary(null);
    setError('');
    if (!chosen) return;
    if (chosen.size > maxBytes) {
      setError('Choose a Tempora backup up to 16 MiB.');
      return;
    }
    setFile(chosen);
  };

  const validate = () => run(async () => {
    const { data } = await axios.post(`${endpoint}/validate`, file, { headers: uploadHeaders, timeout: 60000 });
    setSummary(data);
  }, 'Could not validate this backup. Check the connection and try again.');

  const restore = () => run(async () => {
    const { data } = await axios.post(`${endpoint}/restore`, file, {
      headers: { ...uploadHeaders, 'If-Match': `"${summary.digest}"` },
      timeout: 60000,
    });
    setRecovery(data.recovery_file);
  }, 'Could not confirm the restore. Reload the calendar before trying again.');

  const close = () => {
    if (recovery) window.location.reload();
    else if (!busy) onClose();
  };

  return <Dialog title="Backup and restore" onClose={close}>
    <div className="work-form settings-form file-exchange" aria-busy={busy}>
      {recovery ? <>
        <p role="status">Calendar restored. Your previous calendar was saved next to the database as <strong>{recovery}</strong>.</p>
        <button type="button" className="primary-button" onClick={close}>Reload calendar</button>
      </> : <>
        <section className="settings-section">
          <h3>Back up your calendar</h3>
          <p>Save a copy of your calendar, tasks, preferences and local learning history.</p>
          <button type="button" className="quiet-button" onClick={download} disabled={busy}>Download backup</button>
        </section>
        <section className="settings-section">
          <h3>Restore a backup</h3>
          <label className="form-field">
            <span>Tempora backup file</span>
            <input type="file" accept=".json,application/json" onChange={choose} disabled={busy} />
          </label>
          {summary ? <>
            <p>{new Date(summary.created_at).toLocaleString()} · Backup version {summary.schema_version}</p>
            {summary.schema_version === 2 && <p>Legacy score and goal records are skipped. The original file keeps them.</p>}
            <p>{summary.tasks} tasks · {summary.events} calendar blocks and events · {summary.projects} projects</p>
            <p>Replace your current calendar with this backup? Tempora saves a recovery copy first.</p>
            <p>Record any pending focus effort before restoring. Restore clears the current focus session.</p>
            <button type="button" className="primary-button" onClick={restore} disabled={busy}>Restore this backup</button>
          </> : <button type="button" className="quiet-button" onClick={validate} disabled={busy || !file}>Validate backup</button>}
        </section>
      </>}
      {busy && <p role="status">Working…</p>}
      {error && <p className="work-error" role="alert">{error}</p>}
    </div>
  </Dialog>;
}
