import { useState, useCallback, useEffect, useRef } from 'react';
import axios from 'axios';
import toast from 'react-hot-toast';
import { API_BASE_URL } from '../utils/constants';

export const useUndo = (onSuccess, events) => {
  const [isUndoing, setIsUndoing] = useState(false);
  const [status, setStatus] = useState(null);
  const [retry, setRetry] = useState(0);
  const pendingUndo = useRef(false);
  const lastOperation = status?.events === events ? status.operation : null;

  useEffect(() => {
    const controller = new AbortController();
    let expiry;
    const loadStatus = async () => {
      try {
        const { data } = await axios.get(`${API_BASE_URL}/history/undo-status`, { signal: controller.signal });
        if (controller.signal.aborted) return;
        const operation = data.can_undo ? data.last_operation : null;
        setStatus({ events, operation });
        if (operation) {
          expiry = setTimeout(() => {
            setStatus(null);
            void loadStatus();
          }, (operation.seconds_remaining + 1) * 1000);
        }
      } catch {
        if (!controller.signal.aborted) setStatus(null);
      }
    };
    void loadStatus();
    return () => {
      controller.abort();
      clearTimeout(expiry);
    };
  }, [events, retry]);

  const performUndo = useCallback(async () => {
    if (!lastOperation || pendingUndo.current) return;
    pendingUndo.current = true;
    setIsUndoing(true);
    setStatus(null);
    try {
      const { data } = await axios.post(`${API_BASE_URL}/undo`, { operation_id: lastOperation.id });
      toast.success(data.message || 'Operation undone');
      await onSuccess();
    } catch (error) {
      toast.error(error.response?.data?.message || 'Cannot undo operation');
    } finally {
      setRetry(value => value + 1);
      pendingUndo.current = false;
      setIsUndoing(false);
    }
  }, [lastOperation, onSuccess]);

  return { canUndo: lastOperation !== null, isUndoing, performUndo };
};
