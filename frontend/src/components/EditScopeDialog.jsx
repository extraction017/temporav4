import React, { useEffect, useRef } from 'react';
import './EditScopeDialog.css';

/**
 * EditScopeDialog Component
 * Modal dialog for choosing how to edit a recurring event series
 * 
 * @param {boolean} isOpen - Whether the dialog is visible
 * @param {function} onSelect - Callback when user selects a scope (receives 'this', 'future', or 'all')
 * @param {function} onCancel - Callback when user cancels
 */
const EditScopeDialog = ({ isOpen, occurrenceOnly, onSelect, onCancel }) => {
  const firstOptionRef = useRef(null);

  useEffect(() => {
    if (!isOpen) return undefined;

    firstOptionRef.current?.focus();
    const handleKeyDown = event => {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopImmediatePropagation();
        onCancel();
      }
    };

    window.addEventListener('keydown', handleKeyDown, true);
    return () => window.removeEventListener('keydown', handleKeyDown, true);
  }, [isOpen, onCancel]);

  if (!isOpen) return null;

  return (
    <div className="scope-dialog-overlay" onClick={onCancel}>
      <section
        className="scope-dialog-content"
        role="dialog"
        aria-modal="true"
        aria-labelledby="scope-dialog-title"
        onClick={(e) => e.stopPropagation()}
      >
        <h3 id="scope-dialog-title">Edit repeating event</h3>
        <p className="scope-dialog-description">
          {occurrenceOnly ? 'Time changes apply to this occurrence.' : 'Choose which occurrences should receive your changes.'}
        </p>

        <div className="scope-options">
          <button ref={firstOptionRef} type="button" className="scope-option" onClick={() => onSelect('this')}>
            <span className="scope-title">This occurrence</span>
            <span className="scope-description">Apply changes to this event only.</span>
          </button>

          {!occurrenceOnly && <>
          <button type="button" className="scope-option" onClick={() => onSelect('future')}>
            <span className="scope-title">This and future</span>
            <span className="scope-description">Apply changes from this occurrence onward.</span>
          </button>

          <button type="button" className="scope-option" onClick={() => onSelect('all')}>
            <span className="scope-title">Entire series</span>
            <span className="scope-description">Apply changes to every occurrence in this series.</span>
          </button>
          </>}
        </div>

        <button type="button" className="cancel-button" onClick={onCancel}>Cancel</button>
      </section>
    </div>
  );
};

export default EditScopeDialog;
