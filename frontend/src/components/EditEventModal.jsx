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
  if (!editingEvent) return null;

  const [showTemplateName, setShowTemplateName] = useState(false);
  const [templateName, setTemplateName] = useState('');
  const [savingTemplate, setSavingTemplate] = useState(false);
  const [showScopeDialog, setShowScopeDialog] = useState(false);
  const [pendingSubmitEvent, setPendingSubmitEvent] = useState(null);
  
  // Check if this is a recurring event
  const isRecurring = editingEvent.type === 'recurring' || editingEvent.type === 'recurring_instance';

  // Real-time score impact prediction
  const { impact, loading: impactLoading } = useScoreImpact(
    formData,
    editingEvent?.id
  );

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
      setPendingSubmitEvent(e);
      setShowScopeDialog(true);
    } else {
      // Regular event, submit directly
      handleSubmit(e);
    }
  };

  const handleScopeSelect = async (scope) => {
    setShowScopeDialog(false);
    
    // Create modified event with scope parameter
    const modifiedEvent = {
      ...pendingSubmitEvent,
      preventDefault: () => {},
      scope: scope  // Add scope to event
    };
    
    // Call the original submit handler with the scope
    try {
      // Need to pass scope via formData since handleSubmit expects an event
      const submitData = new FormData();
      Object.keys(formData).forEach(key => {
        submitData.append(key, formData[key]);
      });
      
      // Update the backend with scope
      await axios.put(`${API_BASE_URL}/events/${editingEvent.id}`, {
        ...formData,
        scope: scope
      });
      
      toast.success(`Updated ${scope === 'this' ? 'event' : scope === 'future' ? 'this and future events' : 'all events'} successfully`);
      onCancel(); // Close modal
      
      // Trigger parent refresh
      if (onEventsChange) {
        onEventsChange();
      }
    } catch (error) {
      console.error('Error updating event:', error);
      toast.error('Failed to update event');
    }
    
    setPendingSubmitEvent(null);
  };

  return (
    <>
      <EditScopeDialog
        isOpen={showScopeDialog}
        onSelect={handleScopeSelect}
        onCancel={() => {
          setShowScopeDialog(false);
          setPendingSubmitEvent(null);
        }}
      />
      
      <div className="modal-overlay" onClick={onCancel}>
        <div className="modal-content" onClick={(e) => e.stopPropagation()}>
          <form onSubmit={handleFormSubmit} className="event-form">
            <h3>✏️ Edit Event {isRecurring && <span style={{fontSize: '0.8rem', color: '#5ba3b7'}}>🔄 Recurring</span>}</h3>
          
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
          <ScoreImpact impact={impact} loading={impactLoading} />

          {/* Save as Template Section */}
          {showTemplateName ? (
            <div className="template-save-section" style={{ 
              marginTop: '16px', 
              padding: '12px', 
              backgroundColor: '#2a2a2a', 
              borderRadius: '6px',
              border: '1px solid #3d4350'
            }}>
              <input
                type="text"
                value={templateName}
                onChange={(e) => setTemplateName(e.target.value)}
                placeholder="Enter template name..."
                style={{
                  width: '100%',
                  padding: '8px 12px',
                  backgroundColor: '#1e1e1e',
                  border: '1px solid #3d4350',
                  borderRadius: '4px',
                  color: '#e8ecf1',
                  marginBottom: '8px'
                }}
              />
              <div style={{ display: 'flex', gap: '8px' }}>
                <button
                  type="button"
                  onClick={handleSaveAsTemplate}
                  disabled={savingTemplate}
                  style={{
                    flex: 1,
                    padding: '8px',
                    backgroundColor: '#5ba3b7',
                    color: 'white',
                    border: 'none',
                    borderRadius: '4px',
                    cursor: savingTemplate ? 'not-allowed' : 'pointer',
                    opacity: savingTemplate ? 0.6 : 1
                  }}
                >
                  {savingTemplate ? 'Saving...' : 'Save Template'}
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setShowTemplateName(false);
                    setTemplateName('');
                  }}
                  style={{
                    padding: '8px 16px',
                    backgroundColor: '#3d4350',
                    color: '#e8ecf1',
                    border: 'none',
                    borderRadius: '4px',
                    cursor: 'pointer'
                  }}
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
                style={{
                  backgroundColor: '#3d4350',
                  color: '#e8ecf1',
                  padding: '10px 20px',
                  border: 'none',
                  borderRadius: '6px',
                  cursor: 'pointer',
                  fontSize: '0.95rem',
                  fontWeight: '500'
                }}
              >
                📚 Save as Template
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
