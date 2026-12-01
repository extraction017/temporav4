/**
 * Undo Hook
 * Manages undo functionality with 5-minute window
 */

import { useState, useCallback, useEffect, useRef } from 'react';
import axios from 'axios';
import toast from 'react-hot-toast';
import { API_BASE_URL } from '../utils/constants';

export const useUndo = (onSuccess) => {
  const [isUndoing, setIsUndoing] = useState(false);
  const [lastOperation, setLastOperation] = useState(null);
  const latestStatus = useRef(0);
  const pendingUndo = useRef(false);

  const checkUndoAvailable = useCallback(async () => {
    const requestId = ++latestStatus.current;
    try {
      const response = await axios.get(`${API_BASE_URL}/history/undo-status`);
      if (requestId === latestStatus.current) {
        setLastOperation(response.data.can_undo ? response.data.last_operation : null);
      }
    } catch {
      if (requestId === latestStatus.current) setLastOperation(null);
    }
  }, []);

  const performUndo = useCallback(async () => {
    if (!lastOperation || pendingUndo.current) return;
    pendingUndo.current = true;
    setIsUndoing(true);
    try {
      const response = await axios.post(`${API_BASE_URL}/undo`, { operation_id: lastOperation.id });
      toast.success(response.data.message || 'Operation undone');
      await onSuccess();
    } catch (error) {
      toast.error(error.response?.data?.message || 'Cannot undo operation');
    } finally {
      await checkUndoAvailable();
      pendingUndo.current = false;
      setIsUndoing(false);
    }
  }, [lastOperation, onSuccess, checkUndoAvailable]);

  useEffect(() => {
    if (!lastOperation) return undefined;
    const timeout = setTimeout(checkUndoAvailable, (lastOperation.seconds_remaining + 1) * 1000);
    return () => clearTimeout(timeout);
  }, [lastOperation, checkUndoAvailable]);

  return {
    canUndo: lastOperation !== null,
    isUndoing,
    performUndo,
    checkUndoAvailable
  };
};
