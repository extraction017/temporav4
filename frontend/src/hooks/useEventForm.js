import { useState, useCallback, useEffect } from 'react';
import axios from 'axios';
import toast from 'react-hot-toast';
import { 
  API_BASE_URL, 
  DEFAULT_FORM_DATA, 
  DEFAULT_PREFERRED_TIME,
  EVENT_TYPES,
  VALIDATION,
  TIME_FORMAT,
  TIME
} from '../utils/constants';
import { validateFixedEventDates } from '../utils/eventHelpers';

/**
 * Custom hook for managing event form state and validation
 * Handles form data, validation, submission, and editing
 */
export const useEventForm = (createEvent, updateEvent, getEventById) => {
  const [formData, setFormData] = useState(DEFAULT_FORM_DATA);
  const [activeForm, setActiveForm] = useState(null);
  const [editingEvent, setEditingEvent] = useState(null);
  const [validationResult, setValidationResult] = useState(null);
  const [validating, setValidating] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [durationUnit, setDurationUnit] = useState("minutes");
  const [preferredTimeEnabled, setPreferredTimeEnabled] = useState(DEFAULT_PREFERRED_TIME.enabled);
  const [preferredTimeStart, setPreferredTimeStart] = useState(DEFAULT_PREFERRED_TIME.start);
  const [preferredTimeEnd, setPreferredTimeEnd] = useState(DEFAULT_PREFERRED_TIME.end);

  /**
   * Handle input changes in the form
   * @param {Event} e - The input change event
   */
  const handleInputChange = useCallback((e) => {
    const { name, value } = e.target;
    setFormData(prev => ({ ...prev, [name]: value }));
  }, []);

  /**
   * Validate event in real-time (debounced)
   */
  const validateEvent = useCallback(async (signal) => {
    // Only validate fixed events with start/end times
    if (activeForm !== EVENT_TYPES.FIXED || !formData.start || !formData.end) {
      setValidationResult(null);
      setValidating(false);
      return;
    }

    setValidating(true);

    try {
      const response = await axios.post(`${API_BASE_URL}/validate-event`, {
        event: {
          title: formData.title || 'Untitled',
          category: formData.category,
          priority: formData.priority,
          start: formData.start,
          end: formData.end
        },
        event_id: editingEvent?.id  // Include ID when editing
      }, { signal });

      if (!signal.aborted) setValidationResult(response.data);
    } catch (error) {
      if (!signal.aborted) {
        const message = error.response?.data?.error || 'Could not validate event';
        setValidationResult({ valid: false, errors: [{ message }], warnings: [], suggestions: [] });
      }
    } finally {
      if (!signal.aborted) setValidating(false);
    }
  }, [activeForm, formData.start, formData.end, formData.category, formData.title, formData.priority, editingEvent]);

  /**
   * Reset form to default state
   */
  const resetForm = useCallback(() => {
    setFormData(DEFAULT_FORM_DATA);
    setActiveForm(null);
    setEditingEvent(null);
    setDurationUnit("minutes");
    setPreferredTimeEnabled(DEFAULT_PREFERRED_TIME.enabled);
    setPreferredTimeStart(DEFAULT_PREFERRED_TIME.start);
    setPreferredTimeEnd(DEFAULT_PREFERRED_TIME.end);
    setValidationResult(null);
  }, []);

  /**
   * Open a specific form type
   * @param {string} formType - The type of form to open ('fixed', 'recurring', 'floating')
   */
  const openForm = useCallback((formType, initialValues = {}) => {
    setActiveForm(formType);
    setFormData({ ...DEFAULT_FORM_DATA, ...initialValues });
    setEditingEvent(null);
  }, []);

  /**
   * Load an event for editing
   * @param {number} eventId - ID of the event to edit
   */
  const loadEventForEdit = useCallback(async (eventId) => {
    const fullEvent = getEventById(eventId);
    
    if (!fullEvent) {
      console.error('Event not found. Looking for ID:', eventId);
      throw new Error('Event not found');
    }
    
    // Populate form with event data
    setFormData({
      title: fullEvent.title,
      priority: fullEvent.priority,
      category: fullEvent.category || "Personal",
      start: fullEvent.start,
      end: fullEvent.end,
      duration: fullEvent.duration || "",
      frequency: fullEvent.frequency || "",
      start_date: "",
      preferred_time: "",
      earliest_start: fullEvent.earliest_start || "",
      deadline: fullEvent.deadline || "",
      notes: fullEvent.notes || "",
    });
    
    setEditingEvent(fullEvent);
  }, [getEventById]);

  /**
   * Handle form submission
   * @param {Event} e - The form submit event
   */
  const handleSubmit = useCallback(async (e) => {
    e.preventDefault();
    setIsSubmitting(true);
    
    try {
    // Handle event editing
    if (editingEvent) {
      const updates = {
        title: formData.title,
        priority: formData.priority,
        category: formData.category,
        notes: formData.notes,
      };
      
      // Only include time fields if they changed
      if (formData.start && formData.start !== editingEvent.start) {
        updates.start = formData.start;
      }
      if (formData.end && formData.end !== editingEvent.end) {
        updates.end = formData.end;
      }
      
      const result = await updateEvent(editingEvent.id, updates);
      if (result.success) {
        toast.success(result.message);
        resetForm();
      } else {
        toast.error(`❌ ${result.message}`);
      }
      return;
    }
    
    // Validate fixed event dates
    if (activeForm === EVENT_TYPES.FIXED) {
      const validation = validateFixedEventDates(formData.start, formData.end);
      if (!validation.valid) {
        toast.error(`Error: ${validation.message}`);
        return;
      }
    }
    
    // Prepare event data
    const { title, priority, category, notes } = formData;
    let eventData = { title, priority, category, notes, type: activeForm };
    
    if (activeForm === EVENT_TYPES.FIXED) {
      eventData = { ...eventData, start: formData.start, end: formData.end };
    } else {
      eventData = {
        ...eventData,
        duration: Number(formData.duration) * (durationUnit === "hours" ? TIME.MINUTES_PER_HOUR : 1),
        preferred_time: preferredTimeEnabled
          ? { enabled: true, start: preferredTimeStart, end: preferredTimeEnd }
          : null,
        ...(activeForm === EVENT_TYPES.RECURRING
          ? { start_date: formData.start_date, frequency: Number(formData.frequency) }
          : { earliest_start: formData.earliest_start, deadline: formData.deadline }),
      };
    }
    
    // Create the event
    const result = await createEvent(eventData);
    if (result.success) {
      toast.success(result.message);
      resetForm();
    } else {
      toast.error(`❌ ${result.message}`);
    }
    } finally {
      setIsSubmitting(false);
    }
  }, [activeForm, formData, editingEvent, preferredTimeEnabled, preferredTimeStart, preferredTimeEnd, durationUnit, createEvent, updateEvent, resetForm]);

  // Trigger validation when form data changes (debounced)
  useEffect(() => {
    const controller = new AbortController();
    setValidationResult(null);
    const timeout = setTimeout(() => validateEvent(controller.signal), VALIDATION.DEBOUNCE_MS);
    return () => {
      clearTimeout(timeout);
      controller.abort();
    };
  }, [validateEvent]);

  return {
    formData,
    activeForm,
    editingEvent,
    validationResult,
    validating,
    isSubmitting,
    durationUnit,
    preferredTimeEnabled,
    preferredTimeStart,
    preferredTimeEnd,
    handleInputChange,
    resetForm,
    openForm,
    loadEventForEdit,
    handleSubmit,
    setDurationUnit,
    setPreferredTimeEnabled,
    setPreferredTimeStart,
    setPreferredTimeEnd
  };
};

