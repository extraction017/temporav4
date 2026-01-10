import React from 'react';
import FormField from './FormField';
import { VALIDATION } from '../utils/constants';

/**
 * EditEventModal Component
 * Modal for editing existing events
 * 
 * @param {object} editingEvent - The event being edited
 * @param {object} formData - Current form data
 * @param {function} handleInputChange - Handler for input changes
 * @param {function} handleSubmit - Handler for form submission
 * @param {function} onCancel - Handler for cancel/close action
 * @param {array} priorityOptions - Available priority options
 * @param {array} categoryOptions - Available category options
 */
const EditEventModal = ({
  editingEvent,
  formData,
  handleInputChange,
  handleSubmit,
  onCancel,
  priorityOptions,
  categoryOptions
}) => {
  if (!editingEvent) return null;

  const handleNotesChange = (e) => {
    if (e.target.value.length <= VALIDATION.MAX_NOTE_LENGTH) {
      handleInputChange(e);
    }
  };

  return (
    <div className="modal-overlay" onClick={onCancel}>
      <div className="modal-content" onClick={(e) => e.stopPropagation()}>
        <form onSubmit={handleSubmit} className="event-form">
          <h3>✏️ Edit Event</h3>
          
          <FormField
            label="Event Title"
            type="text"
            name="title"
            value={formData.title}
            onChange={handleInputChange}
            required
          />

          <FormField
            label="Priority"
            type="select"
            name="priority"
            value={formData.priority}
            onChange={handleInputChange}
            options={priorityOptions}
          />

          <FormField
            label="Category"
            type="select"
            name="category"
            value={formData.category}
            onChange={handleInputChange}
            options={categoryOptions}
          />

          <FormField
            label="Start Time"
            type="datetime-local"
            name="start"
            value={formData.start}
            onChange={handleInputChange}
          />

          <FormField
            label="End Time"
            type="datetime-local"
            name="end"
            value={formData.end}
            onChange={handleInputChange}
          />

          <div className="form-field">
            <label>
              📝 Notes 
              <span className="char-count">{formData.notes.length}/{VALIDATION.MAX_NOTE_LENGTH}</span>
            </label>
            <textarea
              name="notes"
              value={formData.notes}
              onChange={handleNotesChange}
              placeholder="Add extra information about this event..."
              maxLength={VALIDATION.MAX_NOTE_LENGTH}
              rows={3}
              className="notes-input"
            />
          </div>

          <div className="form-actions">
            <button type="submit" className="submit-button">
              💾 Save Changes
            </button>
            <button type="button" onClick={onCancel} className="cancel-button">
              Cancel
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};

export default EditEventModal;
