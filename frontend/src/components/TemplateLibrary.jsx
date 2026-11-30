import React, { useState, useEffect } from 'react';
import axios from 'axios';
import toast from 'react-hot-toast';
import ConfirmDialog from './ConfirmDialog';
import './TemplateLibrary.css';

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:5000';

const TemplateLibrary = ({ isOpen, onClose, onSelectTemplate }) => {
  const [templates, setTemplates] = useState([]);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState(false);
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [templateToDelete, setTemplateToDelete] = useState(null);
  const [deletingTemplate, setDeletingTemplate] = useState(false);
  const [newTemplate, setNewTemplate] = useState({
    name: '',
    description: '',
    title: '',
    priority: 'medium',
    category: 'Personal',
    duration: 60,
    notes: ''
  });

  useEffect(() => {
    if (isOpen) {
      fetchTemplates();
    }
  }, [isOpen]);

  const fetchTemplates = async () => {
    setLoading(true);
    setLoadError(false);
    try {
      const response = await axios.get(`${API_BASE_URL}/templates`);
      setTemplates(response.data.templates || []);
    } catch (error) {
      console.error('Error fetching templates:', error);
      setLoadError(true);
      toast.error('Failed to load templates');
    } finally {
      setLoading(false);
    }
  };

  const handleCreateTemplate = async (e) => {
    e.preventDefault();
    
    if (!newTemplate.name.trim() || !newTemplate.title.trim()) {
      toast.error('Template name and event title are required');
      return;
    }

    try {
      await axios.post(`${API_BASE_URL}/templates`, newTemplate);
      toast.success('Template created successfully');
      setShowCreateForm(false);
      setNewTemplate({
        name: '',
        description: '',
        title: '',
        priority: 'medium',
        category: 'Personal',
        duration: 60,
        notes: ''
      });
      fetchTemplates();
    } catch (error) {
      console.error('Error creating template:', error);
      toast.error('Failed to create template');
    }
  };

  const handleDeleteTemplate = async () => {
    if (!templateToDelete || deletingTemplate) return;
    setDeletingTemplate(true);
    try {
      await axios.delete(`${API_BASE_URL}/templates/${templateToDelete.id}`);
      toast.success('Template deleted');
      setTemplateToDelete(null);
      await fetchTemplates();
    } catch (error) {
      console.error('Error deleting template:', error);
      toast.error('Failed to delete template');
    } finally {
      setDeletingTemplate(false);
    }
  };

  const handleUseTemplate = async (template) => {
    try {
      // Record usage
      await axios.post(`${API_BASE_URL}/templates/${template.id}/use`);
      
      // Pass template data to parent
      onSelectTemplate({
        title: template.title,
        priority: template.priority,
        category: template.category,
        duration: template.duration,
        notes: template.notes
      });
      
      onClose();
    } catch (error) {
      console.error('Error using template:', error);
      toast.error('Failed to use template');
    }
  };

  if (!isOpen) return null;

  return (
    <div className="template-library-overlay" onClick={onClose}>
      <section
        className="template-library-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="template-library-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="template-library-header">
          <h2 id="template-library-title">Templates</h2>
          <button type="button" className="close-button" onClick={onClose} aria-label="Close templates">×</button>
        </div>

        <div className="template-library-content">
          {loading ? (
            <div className="loading-state" role="status">Loading templates…</div>
          ) : loadError ? (
            <div className="empty-state" role="alert">
              <p>Templates could not be loaded.</p>
              <button type="button" onClick={fetchTemplates}>Try again</button>
            </div>
          ) : (
            <>
              <div className="template-actions">
                <button
                  type="button"
                  className="create-template-button"
                  onClick={() => setShowCreateForm(!showCreateForm)}
                >
                  {showCreateForm ? 'Back to templates' : 'New template'}
                </button>
              </div>

              {showCreateForm ? (
                <form className="template-form" onSubmit={handleCreateTemplate}>
                  <div className="form-row">
                    <div className="form-group">
                      <label htmlFor="template-name">Template name *</label>
                      <input
                        id="template-name"
                        type="text"
                        value={newTemplate.name}
                        onChange={(e) => setNewTemplate({ ...newTemplate, name: e.target.value })}
                        placeholder="e.g., Daily Standup"
                        required
                      />
                    </div>

                    <div className="form-group">
                      <label htmlFor="template-title">Event title *</label>
                      <input
                        id="template-title"
                        type="text"
                        value={newTemplate.title}
                        onChange={(e) => setNewTemplate({ ...newTemplate, title: e.target.value })}
                        placeholder="e.g., Team Standup"
                        required
                      />
                    </div>
                  </div>

                  <div className="form-row">
                    <div className="form-group">
                      <label htmlFor="template-category">Category</label>
                      <select
                        id="template-category"
                        value={newTemplate.category}
                        onChange={(e) => setNewTemplate({ ...newTemplate, category: e.target.value })}
                      >
                        <option value="Work">Work</option>
                        <option value="Meeting">Meeting</option>
                        <option value="Personal">Personal</option>
                        <option value="Recreational">Recreational</option>
                        <option value="Meal">Meal</option>
                      </select>
                    </div>

                    <div className="form-group">
                      <label htmlFor="template-priority">Priority</label>
                      <select
                        id="template-priority"
                        value={newTemplate.priority}
                        onChange={(e) => setNewTemplate({ ...newTemplate, priority: e.target.value })}
                      >
                        <option value="high">High</option>
                        <option value="medium">Medium</option>
                        <option value="low">Low</option>
                      </select>
                    </div>

                    <div className="form-group">
                      <label htmlFor="template-duration">Duration (minutes)</label>
                      <input
                        id="template-duration"
                        type="number"
                        value={newTemplate.duration}
                        onChange={(e) => setNewTemplate({ ...newTemplate, duration: Number(e.target.value) })}
                        min="15"
                        max="480"
                        step="15"
                      />
                    </div>
                  </div>

                  <div className="form-group">
                    <label htmlFor="template-description">Description</label>
                    <input
                      id="template-description"
                      type="text"
                      value={newTemplate.description}
                      onChange={(e) => setNewTemplate({ ...newTemplate, description: e.target.value })}
                      placeholder="Optional description"
                    />
                  </div>

                  <div className="form-group">
                    <label htmlFor="template-notes">Notes</label>
                    <textarea
                      id="template-notes"
                      value={newTemplate.notes}
                      onChange={(e) => setNewTemplate({ ...newTemplate, notes: e.target.value })}
                      placeholder="Default notes for events created from this template"
                      rows="3"
                    />
                  </div>

                  <button type="submit" className="submit-button">
                    Create Template
                  </button>
                </form>
              ) : (
                <div className="templates-grid">
                  {templates.length === 0 ? (
                    <div className="empty-state">
                      <p>No templates yet. Create your first template to get started!</p>
                    </div>
                  ) : (
                    templates.map((template) => (
                      <div key={template.id} className="template-card">
                        <div className="template-card-header">
                          <div className="template-title">
                            <span className="template-name">{template.name}</span>
                          </div>
                          <span className={`priority-badge priority-${template.priority}`}>
                            {template.priority}
                          </span>
                        </div>

                        <div className="template-card-body">
                          <div className="template-details">
                            <div className="detail-item">
                              <span className="detail-label">Title:</span>
                              <span className="detail-value">{template.title}</span>
                            </div>
                            <div className="detail-item">
                              <span className="detail-label">Duration:</span>
                              <span className="detail-value">{template.duration} min</span>
                            </div>
                            <div className="detail-item">
                              <span className="detail-label">Category:</span>
                              <span className="detail-value">{template.category}</span>
                            </div>
                            {template.description && (
                              <div className="detail-item description">
                                <span className="detail-label">Description:</span>
                                <span className="detail-value">{template.description}</span>
                              </div>
                            )}
                          </div>

                          <div className="template-stats">
                            <span className="stat">Used {template.use_count} times</span>
                            {template.last_used && (
                              <span className="stat">
                                Last: {new Date(template.last_used).toLocaleDateString()}
                              </span>
                            )}
                          </div>
                        </div>

                        <div className="template-card-actions">
                          <button
                            type="button"
                            className="use-button"
                            onClick={() => handleUseTemplate(template)}
                          >
                            Use
                          </button>
                          <button
                            type="button"
                            className="delete-button"
                            onClick={() => setTemplateToDelete(template)}
                            aria-label={`Delete ${template.name}`}
                          >
                            Delete
                          </button>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              )}
            </>
          )}
        </div>
      </section>
      {templateToDelete && (
        <ConfirmDialog
          title="Delete template?"
          message={`Delete "${templateToDelete.name}"? This cannot be undone.`}
          onConfirm={handleDeleteTemplate}
          onCancel={() => {
            if (!deletingTemplate) setTemplateToDelete(null);
          }}
          busy={deletingTemplate}
        />
      )}
    </div>
  );
};

export default TemplateLibrary;
