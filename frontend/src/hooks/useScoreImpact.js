import { useState, useEffect } from 'react';
import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:5000';

export const useScoreImpact = (eventData, excludeId = null) => {
  const [impact, setImpact] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!eventData?.title || !eventData.start || !eventData.end || !eventData.category) {
      setImpact(null);
      setLoading(false);
      setError(null);
      return undefined;
    }

    setImpact(null);
    setLoading(false);
    setError(null);
    const controller = new AbortController();
    const timeoutId = setTimeout(async () => {
      setLoading(true);
      setError(null);

      try {
        const response = await axios.post(`${API_BASE_URL}/score-impact`, {
          event: {
            title: eventData.title,
            start: eventData.start,
            end: eventData.end,
            category: eventData.category,
            priority: eventData.priority || 'medium',
          },
          exclude_id: excludeId,
        }, { signal: controller.signal });

        if (response.data.success !== true) {
          throw new Error('The impact response was invalid.');
        }

        setImpact({
          health_delta: response.data.health_delta,
          productivity_delta: response.data.productivity_delta,
        });
      } catch (requestError) {
        if (controller.signal.aborted) return;
        console.error('Score impact prediction error:', requestError);
        setError('The estimated impact is currently unavailable.');
        setImpact(null);
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }, 500);

    return () => {
      clearTimeout(timeoutId);
      controller.abort();
    };
  }, [eventData, excludeId]);

  return { impact, loading, error };
};
