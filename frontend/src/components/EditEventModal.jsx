import React, { useState } from 'react';
import axios from 'axios';
import toast from 'react-hot-toast';
import FormField from './FormField';
import ScoreImpact from './ScoreImpact';
import EditScopeDialog from './EditScopeDialog';
import { VALIDATION } from '../utils/constants';
import { useScoreImpact } from '../hooks/useScoreImpact';

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:5000';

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
  
  // Check if this is a recurring event
  const isRecurring = editingEvent.type === 'recurring' || editingEvent.type === 'recurring_instance';

  // Real-time score impact prediction
  const { impact, loading: impactLoading, error: impactError } = useScoreImpact(
    formData,
    editingEvent?.id
  );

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

  const handleScopeSelect = async (scope) => {
    setShowScopeDialog(false);

    try {
      await axios.put(`${API_BASE_URL}/events/${editingEvent.id}`, {
        ...formData,
        scope: scope
      });
      
      toast.success(`Updated ${scope === 'this' ? 'event' : scope === 'future' ? 'this and future events' : 'all events'} successfully`);
      onCancel();
      
      if (onEventsChange) {
        onEventsChange();
      }
    } catch (error) {
      console.error('Error updating event:', error);
      toast.error('Failed to update event');
    }
    
  };

  return (
    <>
      <EditScopeDialog
        isOpen={showScopeDialog}
        onSelect={handleScopeSelect}
        onCancel={() => {
          setShowScopeDialog(false);
        }}
      />
      
      <div className="modal-overlay" onClick={onCancel}>
        <div className="modal-content" onClick={(e) => e.stopPropagation()}>
          <form onSubmit={handleFormSubmit} className="event-form">
            <h3>Edit event {isRecurring && <span className="recurring-indicator">Repeating</span>}</h3>
          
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

          {/* Real-Time Score Impact */}
          <ScoreImpact impact={impact} loading={impactLoading} error={impactError} />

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
              💾 Save Changes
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
      </div>
    </div>
    </>
  );
};

export default EditEventModal;
