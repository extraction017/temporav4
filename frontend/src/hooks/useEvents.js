import { useState, useCallback } from 'react';
import axios from 'axios';
import { API_BASE_URL } from '../utils/constants';
import { handleAPIError } from '../utils/eventHelpers';

/**
 * Custom hook for managing events state and operations
 * Handles fetching, creating, updating, deleting, and locking events
 */
export const useEvents = () => {
  const [events, setEvents] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  /**
   * Fetch all events from the backend
   */
  const fetchEvents = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await axios.get(`${API_BASE_URL}/events`);
      setEvents(response.data);
      return response.data;
    } catch (err) {
      console.error("Error fetching events:", err);
      setError(handleAPIError(err, 'fetch events'));
      throw err;
    } finally {
      setLoading(false);
    }
  }, []);

  /**
   * Create a new event
   * @param {object} eventData - Event data including type, title, times, etc.
   */
  const createEvent = useCallback(async (eventData) => {
    setLoading(true);
    setError(null);
    try {
      await axios.post(`${API_BASE_URL}/events`, eventData);
      await fetchEvents(); // Refresh events to include new instances
      return { success: true, message: "Event added successfully!" };
    } catch (err) {
      console.error("Error adding event:", err);
      const errorMessage = handleAPIError(err, 'add event');
      setError(errorMessage);
      return { success: false, message: errorMessage };
    } finally {
      setLoading(false);
    }
  }, [fetchEvents]);

  /**
   * Update an existing event
   * @param {number} eventId - ID of the event to update
   * @param {object} updates - Fields to update
   */
  const updateEvent = useCallback(async (eventId, updates) => {
    setLoading(true);
    setError(null);
    try {
      await axios.put(`${API_BASE_URL}/events/${eventId}`, updates);
      await fetchEvents();
      return { success: true, message: "Event updated successfully!" };
    } catch (err) {
      console.error("Error updating event:", err);
      const errorMessage = handleAPIError(err, 'update event');
      setError(errorMessage);
      return { success: false, message: errorMessage };
    } finally {
      setLoading(false);
    }
  }, [fetchEvents]);

  /**
   * Delete an event (with modes for recurring events)
   * @param {number} eventId - ID of the event to delete
   * @param {string} mode - Delete mode: 'default', 'this_instance', 'all_future'
   */
  const deleteEvent = useCallback(async (eventId, mode = 'default') => {
    setLoading(true);
    setError(null);
    try {
      const url = mode !== 'default' 
        ? `${API_BASE_URL}/events/${eventId}?mode=${mode}`
        : `${API_BASE_URL}/events/${eventId}`;
      
      const response = await axios.delete(url);
      await fetchEvents();
      return { 
        success: true, 
        message: response.data.message || "Event deleted successfully!" 
      };
    } catch (err) {
      console.error("Error deleting event:", err);
      const errorMessage = handleAPIError(err, 'delete event');
      setError(errorMessage);
      return { success: false, message: errorMessage };
    } finally {
      setLoading(false);
    }
  }, [fetchEvents]);

  /**
   * Toggle event lock status
   * @param {number} eventId - ID of the event to lock/unlock
   */
  const toggleLock = useCallback(async (eventId) => {
    setLoading(true);
    setError(null);
    try {
      await axios.post(`${API_BASE_URL}/events/${eventId}/lock`);
      await fetchEvents();
      return { success: true, message: "Lock status toggled successfully!" };
    } catch (err) {
      console.error("Error toggling lock:", err);
      const errorMessage = handleAPIError(err, 'toggle lock');
      setError(errorMessage);
      return { success: false, message: errorMessage };
    } finally {
      setLoading(false);
    }
  }, [fetchEvents]);

  /**
   * Get a specific event by ID
   * @param {number} eventId - ID of the event to retrieve
   */
  const getEventById = useCallback((eventId) => {
    return events.find(e => e.id == eventId);  // Use == for type coercion
  }, [events]);

  /**
   * Apply workload balancing optimization
   * @param {string} startDate - Start date for optimization range
   * @param {string} endDate - End date for optimization range
   * @param {boolean} confirmPartial - Whether to confirm partial optimization
   */
  const applyOptimization = useCallback(async (startDate, endDate, confirmPartial = false) => {
    setLoading(true);
    setError(null);
    try {
      const response = await axios.post(`${API_BASE_URL}/reschedule`, {
        start_date: startDate,
        end_date: endDate,
        confirm_partial: confirmPartial
      });
      
      // Handle partial success requiring confirmation
      if (response.data.requires_confirmation) {
        return {
          success: false,
          requiresConfirmation: true,
          data: response.data
        };
      }
      
      await fetchEvents();
      return { 
        success: true, 
        message: `✓ Successfully optimized ${response.data.success} events!`,
        data: response.data
      };
    } catch (err) {
      console.error("Error optimizing schedule:", err);
      const errorMsg = err.response?.data?.error || 'Failed to optimize schedule.';
      setError(errorMsg);
      return { 
        success: false, 
        message: errorMsg,
        failedEvents: err.response?.data?.failed_events
      };
    } finally {
      setLoading(false);
    }
  }, [fetchEvents]);

  return {
    events,
    loading,
    error,
    fetchEvents,
    createEvent,
    updateEvent,
    deleteEvent,
    toggleLock,
    getEventById,
    applyOptimization
  };
};
