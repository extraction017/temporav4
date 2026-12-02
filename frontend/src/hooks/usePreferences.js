import { useState, useCallback, useEffect } from 'react';
import axios from 'axios';
import { API_BASE_URL, DEFAULT_PREFERENCES } from '../utils/constants';
import { handleAPIError } from '../utils/eventHelpers';

export const usePreferences = () => {
  const [preferences, setPreferences] = useState(DEFAULT_PREFERENCES);
  const [saved, setSaved] = useState(DEFAULT_PREFERENCES);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const fetchPreferences = useCallback(async (signal) => {
    setLoading(true);
    setError(null);
    try {
      const { data } = await axios.get(`${API_BASE_URL}/preferences`, { signal });
      if (signal?.aborted) return;
      setSaved(data);
      setPreferences(data);
    } catch (failure) {
      if (!signal?.aborted) setError(handleAPIError(failure, 'fetch preferences'));
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void fetchPreferences(controller.signal);
    return () => controller.abort();
  }, [fetchPreferences]);

  const savePreferences = async () => {
    setLoading(true);
    try {
      const { data } = await axios.put(`${API_BASE_URL}/preferences`, preferences);
      setSaved(data.preferences);
      setPreferences(data.preferences);
      return { success: true, message: 'Preferences saved' };
    } catch (failure) {
      return { success: false, message: handleAPIError(failure, 'save preferences') };
    } finally {
      setLoading(false);
    }
  };

  return {
    preferences, loading, error, fetchPreferences, savePreferences,
    discardChanges: () => setPreferences(saved),
    updatePreference: (field, value) => setPreferences(previous => ({ ...previous, [field]: value })),
  };
};
