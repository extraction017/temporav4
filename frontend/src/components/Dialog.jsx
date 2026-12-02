import { useId, useLayoutEffect, useRef } from 'react';

export default function Dialog({ title, children, onClose, className = '' }) {
  const ref = useRef(null);
  const titleId = useId();

  useLayoutEffect(() => {
    const dialog = ref.current;
    const previous = document.activeElement;
    dialog.showModal();
    return () => {
      dialog.close();
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus();
    };
  }, []);

  useLayoutEffect(() => {
    ref.current.querySelector('[data-dialog-focus], input:not([type="checkbox"])')?.focus();
  }, [title]);

  return (
    <dialog
      ref={ref}
      className={`workspace-dialog ${className}`}
      aria-labelledby={titleId}
      onCancel={event => {
        event.preventDefault();
        event.stopPropagation();
        onClose();
      }}
      onClick={event => {
        if (event.target === event.currentTarget) {
          const box = event.currentTarget.getBoundingClientRect();
          if (event.clientX < box.left || event.clientX > box.right ||
              event.clientY < box.top || event.clientY > box.bottom) onClose();
        }
      }}
    >
      <header className="dialog-heading">
        <h2 id={titleId}>{title}</h2>
        <button type="button" className="quiet-button square-button" onClick={onClose} aria-label="Close dialog">×</button>
      </header>
      {children}
    </dialog>
  );
}
