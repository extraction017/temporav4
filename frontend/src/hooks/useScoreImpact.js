/**
 * Score Impact Hook
 * Provides real-time score impact prediction as user creates/edits events
 */

import { useState, useCallback, useEffect, useRef } from 'react';
import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:5000";

// Custom debounce function
const debounce = (func, delay) => {
  let timeoutId;
  return (...args) => {
    clearTimeout(timeoutId);
    timeoutId = setTimeout(() => func(...args), delay);
  };
};

export const useScoreImpact = (eventData, excludeId = null) => {
  const [impact, setImpact] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  // Debounced fetch to avoid excessive API calls
  const fetchImpact = useCallback(
    debounce(async (event, exclude) => {
      // Validate required fields
      if (!event || !event.title || !event.start || !event.end || !event.category) {
        setImpact(null);
        return;
      }

      try {
        setLoading(true);
        setError(null);

        const response = await axios.post(`${API_BASE_URL}/score-impact`, {
          event: {
            title: event.title,
            start: event.start,
            end: event.end,
            category: event.category,
            priority: event.priority || 'medium'
          },
          exclude_id: exclude
        });

        if (response.data.success) {
          setImpact({
            health_delta: response.data.health_delta,
            productivity_delta: response.data.productivity_delta,
            assessment: response.data.assessment,
            details: response.data.details
          });
        }
      } catch (err) {
        console.error('Score impact prediction error:', err);
        setError(err.response?.data?.error || 'Failed to predict impact');
        setImpact(null);
      } finally {
        setLoading(false);
      }
    }, 500), // 500ms debounce
    []
  );

  // Trigger fetch when eventData changes
  useEffect(() => {
    if (eventData) {
      fetchImpact(eventData, excludeId);
    } else {
      setImpact(null);
    }
  }, [eventData, excludeId, fetchImpact]);

  return {
    impact,
    loading,
    error
  };
};
