import React from 'react';
import './EditScopeDialog.css';

/**
 * EditScopeDialog Component
 * Modal dialog for choosing how to edit a recurring event series
 * 
 * @param {boolean} isOpen - Whether the dialog is visible
 * @param {function} onSelect - Callback when user selects a scope (receives 'this', 'future', or 'all')
 * @param {function} onCancel - Callback when user cancels
 */
const EditScopeDialog = ({ isOpen, onSelect, onCancel }) => {
  if (!isOpen) return null;

  return (
    <div className="scope-dialog-overlay" onClick={onCancel}>
      <div className="scope-dialog-content" onClick={(e) => e.stopPropagation()}>
        <h3>🔄 Edit Recurring Event</h3>
        <p className="scope-dialog-description">
          This is a recurring event. How would you like to apply your changes?
        </p>

        <div className="scope-options">
          <button
            className="scope-option"
            onClick={() => onSelect('this')}
          >
            <div className="scope-icon">📌</div>
            <div className="scope-details">
              <div className="scope-title">Edit This Event Only</div>
              <div className="scope-description">
                Changes will only apply to this single occurrence
              </div>
            </div>
          </button>

          <button
            className="scope-option"
            onClick={() => onSelect('future')}
          >
            <div className="scope-icon">➡️</div>
            <div className="scope-details">
              <div className="scope-title">Edit This and Future Events</div>
              <div className="scope-description">
                Changes will apply to this occurrence and all future occurrences
              </div>
            </div>
          </button>

          <button
            className="scope-option"
            onClick={() => onSelect('all')}
          >
            <div className="scope-icon">🔄</div>
            <div className="scope-details">
              <div className="scope-title">Edit All Events in Series</div>
              <div className="scope-description">
                Changes will apply to all past, present, and future occurrences
              </div>
            </div>
          </button>
        </div>

        <button className="cancel-button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
};

export default EditScopeDialog;
