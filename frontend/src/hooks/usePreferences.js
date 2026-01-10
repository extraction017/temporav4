import { useState, useCallback, useEffect } from 'react';
import axios from 'axios';
import { API_BASE_URL, DEFAULT_PREFERENCES } from '../utils/constants';
import { handleAPIError } from '../utils/eventHelpers';

/**
 * Custom hook for managing user preferences
 * Handles fetching and saving user preferences (sleep hours, work hours, rounding)
 */
export const usePreferences = () => {
  const [preferences, setPreferences] = useState(DEFAULT_PREFERENCES);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [hasChanges, setHasChanges] = useState(false);

  /**
   * Fetch user preferences from the backend
   */
  const fetchPreferences = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const response = await axios.get(`${API_BASE_URL}/preferences`);
      setPreferences(response.data);
      setHasChanges(false);
      return response.data;
    } catch (err) {
      console.error("Error fetching preferences:", err);
      setError(handleAPIError(err, 'fetch preferences'));
      // Keep using default preferences on error
      throw err;
    } finally {
      setLoading(false);
    }
  }, []);

  /**
   * Save user preferences to the backend
   */
  const savePreferences = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      await axios.put(`${API_BASE_URL}/preferences`, preferences);
      setHasChanges(false);
      return { success: true, message: '✅ Preferences saved successfully!' };
    } catch (err) {
      console.error("Error saving preferences:", err);
      const errorMessage = handleAPIError(err, 'save preferences');
      setError(errorMessage);
      return { success: false, message: `❌ ${errorMessage}` };
    } finally {
      setLoading(false);
    }
  }, [preferences]);

  /**
   * Update a specific preference field
   * @param {string} field - The preference field to update
   * @param {any} value - The new value for the field
   */
  const updatePreference = useCallback((field, value) => {
    setPreferences(prev => ({
      ...prev,
      [field]: value
    }));
    setHasChanges(true);
  }, []);

  /**
   * Reset preferences to defaults (local only, doesn't save)
   */
  const resetToDefaults = useCallback(() => {
    setPreferences(DEFAULT_PREFERENCES);
    setHasChanges(true);
  }, []);

  /**
   * Discard local changes and revert to last saved preferences
   */
  const discardChanges = useCallback(() => {
    fetchPreferences();
  }, [fetchPreferences]);

  // Fetch preferences on mount
  useEffect(() => {
    fetchPreferences();
  }, [fetchPreferences]);

  return {
    preferences,
    loading,
    error,
    hasChanges,
    fetchPreferences,
    savePreferences,
    updatePreference,
    resetToDefaults,
    discardChanges
  };
};
