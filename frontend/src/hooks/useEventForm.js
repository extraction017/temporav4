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
export const useEventForm = (createEvent, updateEvent, getEventById, applyOptimization) => {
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
  const validateEvent = useCallback(async () => {
    // Only validate fixed events with start/end times
    if (activeForm !== EVENT_TYPES.FIXED || !formData.start || !formData.end) {
      setValidationResult(null);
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
      });

      setValidationResult(response.data);
    } catch (error) {
      console.error('Validation error:', error);
      setValidationResult(null);
    } finally {
      setValidating(false);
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
   * @param {string} formType - The type of form to open ('fixed', 'recurring', 'floating', 'reschedule')
   */
  const openForm = useCallback((formType) => {
    setActiveForm(formType);
    setFormData(DEFAULT_FORM_DATA);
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
      // Handle reschedule/optimize form submission
      if (activeForm === 'reschedule') {
      const startDate = new Date(formData.start);
      const endDate = new Date(formData.end);
      const now = new Date();
      
      // Prevent scheduling in the past
      if (startDate < now) {
        toast.error('Cannot reschedule past dates. Start date must be today or later.');
        return;
      }
      
      if (endDate < now) {
        toast.error('Cannot reschedule past dates. End date must be today or later.');
        return;
      }
      
      const daysDiff = (endDate - startDate) / TIME.MS_PER_DAY;
      
      if (daysDiff > 7) {
        toast.error('Maximum optimization range is 7 days.');
        return;
      }
      
      if (daysDiff < 0) {
        toast.error('End date must be after start date.');
        return;
      }
      
      const result = await applyOptimization(formData.start, formData.end, false);
      
      // Handle partial success requiring confirmation
      if (result.requiresConfirmation) {
        const failedList = result.data.failed_events
          .map(e => `- ${e.title} (${e.type}, ${e.priority})`)
          .join('\n');
        
        const confirmed = window.confirm(
          `⚠️ Partial Success\n\n` +
          `${result.data.success_count} events can be optimized.\n` +
          `${result.data.failed_count} events could not be rescheduled:\n\n${failedList}\n\n` +
          `Apply changes to the ${result.data.success_count} events anyway?`
        );
        
        if (confirmed) {
          const confirmedResult = await applyOptimization(formData.start, formData.end, true);
          if (confirmedResult.success) {
            toast.success(confirmedResult.message);
            resetForm();
          }
        }
      } else if (result.success) {
        let message = result.message;
        if (result.data.failed > 0) {
          message += `\n\n⚠️ ${result.data.failed} events could not be rescheduled.`;
        }
        toast.success(message);
        resetForm();
      } else {
        const failedEvents = result.failedEvents;
        if (failedEvents && failedEvents.length > 0) {
          toast.error(`❌ ${result.message}\n\nAffected events:\n${failedEvents.join('\n')}`);
        } else {
          toast.error(`❌ ${result.message}`);
        }
      }
      return;
    }
    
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
    let eventData = { ...formData, type: activeForm };
    
    // Add preferred_time object if enabled (for recurring/floating only)
    if (activeForm === EVENT_TYPES.RECURRING || activeForm === EVENT_TYPES.FLOATING) {
      eventData.preferred_time = {
        enabled: preferredTimeEnabled,
        start: preferredTimeEnabled ? preferredTimeStart : null,
        end: preferredTimeEnabled ? preferredTimeEnd : null
      };
    }
    
    // Convert hours to minutes if needed for events with duration
    if ((activeForm === EVENT_TYPES.RECURRING || activeForm === EVENT_TYPES.FLOATING) && durationUnit === "hours") {
      eventData = {
        ...eventData,
        duration: (parseFloat(formData.duration) * TIME.MINUTES_PER_HOUR).toString()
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
  }, [activeForm, formData, editingEvent, preferredTimeEnabled, preferredTimeStart, preferredTimeEnd, durationUnit, createEvent, updateEvent, applyOptimization, resetForm]);

  // Trigger validation when form data changes (debounced)
  useEffect(() => {
    const timer = setTimeout(() => {
      validateEvent();
    }, VALIDATION.DEBOUNCE_MS);

    return () => clearTimeout(timer);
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

