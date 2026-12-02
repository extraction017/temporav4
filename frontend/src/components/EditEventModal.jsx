import Dialog from './Dialog';
import React, { useState } from 'react';
import axios from 'axios';
import toast from 'react-hot-toast';
import { API_BASE_URL } from '../utils/constants';
import FormField from './FormField';
import { VALIDATION } from '../utils/constants';

/**
 * EditEventModal Component
 * Modal for editing existing events
 * 
 * @param {object} editingEvent - The event being edited
 * @param {object} formData - Current form data
 * @param {function} handleInputChange - Handler for input changes
 * @param {function} handleSubmit - Handler for form submission (will be wrapped for recurring events)
 * @param {function} onCancel - Handler for cancel/close action
 * @param {array} priorityOptions - Available priority options
 * @param {array} categoryOptions - Available category options
 * @param {function} onEventsChange - Handler to refresh events after update
 */
const EditEventModal = ({
  editingEvent,
  formData,
  handleInputChange,
  handleSubmit,
  onCancel,
  priorityOptions,
  categoryOptions,
  onEventsChange
}) => {
  const [showTemplateName, setShowTemplateName] = useState(false);
  const [templateName, setTemplateName] = useState('');
  const [savingTemplate, setSavingTemplate] = useState(false);
  const [showScopeDialog, setShowScopeDialog] = useState(false);
  const [savingScope, setSavingScope] = useState(false);
  const [scopeError, setScopeError] = useState('');
  
  // Check if this is a recurring event
  const isRecurring = editingEvent.type === 'recurring' || editingEvent.type === 'recurring_instance';

  if (!editingEvent) return null;

  const handleSaveAsTemplate = async () => {
    if (!templateName.trim()) {
      toast.error('Please enter a template name');
      return;
    }

    setSavingTemplate(true);
    try {
      // Calculate duration from start and end times
      const start = new Date(formData.start);
      const end = new Date(formData.end);
      const duration = Math.round((end - start) / (1000 * 60)); // Minutes

      await axios.post(`${API_BASE_URL}/templates`, {
        name: templateName,
        title: formData.title,
        priority: formData.priority,
        category: formData.category,
        duration: duration,
        notes: formData.notes,
        description: `Template created from: ${formData.title}`
      });

      toast.success('Template saved successfully!');
      setShowTemplateName(false);
      setTemplateName('');
    } catch (error) {
      console.error('Error saving template:', error);
      toast.error('Failed to save template');
    } finally {
      setSavingTemplate(false);
    }
  };

  const handleNotesChange = (e) => {
    if (e.target.value.length <= VALIDATION.MAX_NOTE_LENGTH) {
      handleInputChange(e);
    }
  };

  const handleFormSubmit = (e) => {
    e.preventDefault();
    
    // If recurring event, show scope dialog first
    if (isRecurring) {
      setShowScopeDialog(true);
    } else {
      // Regular event, submit directly
      handleSubmit(e);
    }
  };

  const handleScopeSelect = async scope => {
    if (savingScope) return;
    setSavingScope(true);
    setScopeError('');
    try {
      await axios.put(`${API_BASE_URL}/events/${editingEvent.id}`, {
        title: formData.title, priority: formData.priority, category: formData.category,
        notes: formData.notes,
        ...(scope === 'this' && {
          ...(formData.start !== editingEvent.start && { start: formData.start }),
          ...(formData.end !== editingEvent.end && { end: formData.end }),
        }),
        scope,
      });
      toast.success(scope === 'this' ? 'Occurrence updated' : 'Series updated');
      onCancel();
      await onEventsChange();
    } catch (error) {
      setScopeError(error.response?.data?.error || 'Could not update the series.');
    } finally {
      setSavingScope(false);
    }
  };

  const returnToEdit = () => {
    if (!savingScope) setShowScopeDialog(false);
  };
  if (showScopeDialog) {
    const occurrenceOnly = formData.start !== editingEvent.start || formData.end !== editingEvent.end;
    return (
      <Dialog title="Update occurrences" onClose={returnToEdit}>
        <div className="dialog-body scope-options">
          {occurrenceOnly && <p>Time changes apply to this occurrence.</p>}
          <button type="button" data-dialog-focus disabled={savingScope}
            onClick={() => handleScopeSelect('this')}>This occurrence</button>
          {!occurrenceOnly && <>
            <button type="button" disabled={savingScope} onClick={() => handleScopeSelect('future')}>This and future occurrences</button>
            <button type="button" disabled={savingScope} onClick={() => handleScopeSelect('all')}>Entire series</button>
          </>}
          {scopeError && <p className="work-error" role="alert">{scopeError}</p>}
          <button type="button" disabled={savingScope} onClick={returnToEdit}>Back to event</button>
        </div>
      </Dialog>
    );
  }
  return (
    <Dialog title={isRecurring ? 'Edit repeating event' : 'Edit event'} onClose={onCancel}>
      <form onSubmit={handleFormSubmit} className="event-form">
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
              Notes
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

          {/* Save as Template Section */}
          {showTemplateName ? (
            <div className="template-save-section">
              <label htmlFor="template-name">Template name</label>
              <input
                id="template-name"
                type="text"
                value={templateName}
                onChange={(e) => setTemplateName(e.target.value)}
                placeholder="Enter template name..."
              />
              <div className="template-save-actions">
                <button
                  type="button"
                  onClick={handleSaveAsTemplate}
                  disabled={savingTemplate}
                  className="template-save-submit"
                >
                  {savingTemplate ? 'Saving...' : 'Save Template'}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setShowTemplateName(false);
                    setTemplateName('');
                  }}
                  className="template-save-cancel"
                >
                  Cancel
                </button>
              </div>
            </div>
          ) : null}

          <div className="form-actions">
            <button type="submit" className="submit-button">
              Save changes
            </button>
            {!showTemplateName && (
              <button
                type="button"
                onClick={() => setShowTemplateName(true)}
                className="secondary-button"
              >
                Save as template
              </button>
            )}
            <button type="button" onClick={onCancel} className="cancel-button">
              Cancel
            </button>
          </div>
        </form>
    </Dialog>
  );
};

export default EditEventModal;
