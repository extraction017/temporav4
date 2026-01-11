/**
 * Undo Hook
 * Manages undo functionality with 5-minute window
 */

import { useState, useCallback, useEffect } from 'react';
import axios from 'axios';
import toast from 'react-hot-toast';

const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:5000";

export const useUndo = (onSuccess) => {
  const [canUndo, setCanUndo] = useState(false);
  const [isUndoing, setIsUndoing] = useState(false);
  const [lastOperation, setLastOperation] = useState(null);

  /**
   * Check if undo is available
   */
  const checkUndoAvailable = useCallback(async () => {
    try {
      const response = await axios.get(`${API_BASE_URL}/history/undo-status`);
      if (response.data.can_undo) {
        setCanUndo(true);
        setLastOperation(response.data.last_operation);
      } else {
        setCanUndo(false);
        setLastOperation(null);
      }
    } catch (error) {
      setCanUndo(false);
      setLastOperation(null);
    }
  }, []);

  /**
   * Perform undo operation
   */
  const performUndo = useCallback(async () => {
    if (!canUndo || isUndoing) return;

    try {
      setIsUndoing(true);
      
      const response = await axios.post(`${API_BASE_URL}/undo`);
      
      if (response.data.success) {
        toast.success(response.data.message || 'Operation undone', {
          icon: '↶',
          duration: 3000,
        });
        
        setCanUndo(false);
        setLastOperation(null);
        
        if (onSuccess) {
          await onSuccess();
        }
      }
    } catch (error) {
      console.error('Undo error:', error);
      const errorMsg = error.response?.data?.message || 'Cannot undo operation';
      toast.error(errorMsg, {
        duration: 4000,
      });
    } finally {
      setIsUndoing(false);
    }
  }, [canUndo, isUndoing, onSuccess]);

  /**
   * Track operation performed (to enable undo)
   */
  const trackOperation = useCallback(() => {
    setCanUndo(true);
    // Auto-disable after 5 minutes
    setTimeout(() => {
      setCanUndo(false);
      setLastOperation(null);
    }, 5 * 60 * 1000);
  }, []);

  return {
    canUndo,
    isUndoing,
    lastOperation,
    performUndo,
    trackOperation,
    checkUndoAvailable
  };
};
