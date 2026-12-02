import Dialog from './Dialog';

export default function ConfirmDialog({ title, message, confirmLabel = 'Delete', busy = false, onConfirm, onCancel }) {
  return (
    <Dialog title={title} onClose={() => !busy && onCancel()}>
      <div className="dialog-body">
        <p>{message}</p>
        <footer className="dialog-actions">
          <button type="button" className="quiet-button" onClick={onCancel} disabled={busy}>Cancel</button>
          <button type="button" className="danger-button" onClick={onConfirm} disabled={busy}>{busy ? 'Working…' : confirmLabel}</button>
        </footer>
      </div>
    </Dialog>
  );
}
