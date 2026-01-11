/**
 * Optimization Hook - Modern TEMPORA Implementation
 * Handles schedule optimization with preview, score tracking, and user feedback
 */

import { useState, useCallback } from 'react';
import axios from 'axios';
import toast from 'react-hot-toast';

const API_BASE_URL = import.meta.env.VITE_API_URL || "http://localhost:5000";

export const useOptimizations = (onSuccess) => {
  const [previewState, setPreviewState] = useState({
    isOpen: false,
    data: null,
    action: null,
    weekOffset: 0,
    applying: false
  });

  /**
   * Request optimization preview
   * @param {string} action - Optimization action name
   * @param {number} weekOffset - Week offset (0 = current week)
   */
  const requestOptimization = useCallback(async (action, weekOffset = 0) => {
    try {
      const toastId = toast.loading('Analyzing schedule...', {
        style: {
          background: '#2a2a2a',
          color: '#e0e0e0',
        },
      });
      
      const response = await axios.post(`${API_BASE_URL}/apply-optimization`, {
        action,
        week_offset: weekOffset,
        preview: true
      });

      toast.dismiss(toastId);
      
      if (response.data.success) {
        const modificationsCount = response.data.modifications?.length || 0;
        
        if (modificationsCount === 0) {
          toast.success('✓ Schedule already optimized!', {
            icon: '✨',
            duration: 3000,
          });
          return null;
        }
        
        // Set preview state
        setPreviewState({
          isOpen: true,
          data: response.data,
          action,
          weekOffset,
          applying: false
        });
        
        toast.success(`Found ${modificationsCount} optimization${modificationsCount !== 1 ? 's' : ''}`, {
          icon: '🔍',
          duration: 2000,
        });
        
        return response.data;
      } else {
        throw new Error(response.data.error || 'Optimization failed');
      }
    } catch (error) {
      console.error('Optimization preview error:', error);
      const errorMsg = error.response?.data?.error || error.message || 'Failed to analyze schedule';
      toast.error(errorMsg, {
        duration: 4000,
      });
      return null;
    }
  }, []);

  /**
   * Apply currently previewed optimization
   */
  const applyOptimization = useCallback(async () => {
    if (!previewState.action) {
      toast.error('No optimization to apply');
      return false;
    }

    try {
      setPreviewState(prev => ({ ...prev, applying: true }));
      
      const toastId = toast.loading('Applying optimization...', {
        style: {
          background: '#2a2a2a',
          color: '#e0e0e0',
        },
      });
      
      const response = await axios.post(`${API_BASE_URL}/apply-optimization`, {
        action: previewState.action,
        week_offset: previewState.weekOffset,
        preview: false
      });

      toast.dismiss(toastId);
      
      if (response.data.success) {
        const count = response.data.events_modified;
        const healthDelta = response.data.score_improvement?.health?.delta || 0;
        const prodDelta = response.data.score_improvement?.productivity?.delta || 0;
        
        // Success toast with score improvements
        const message = `✓ Optimized ${count} event${count !== 1 ? 's' : ''}`;
        const scoreInfo = [];
        if (healthDelta !== 0) scoreInfo.push(`Health ${healthDelta > 0 ? '+' : ''}${healthDelta}`);
        if (prodDelta !== 0) scoreInfo.push(`Productivity ${prodDelta > 0 ? '+' : ''}${prodDelta}`);
        
        toast.success(scoreInfo.length > 0 ? `${message}\n${scoreInfo.join(', ')}` : message, {
          duration: 4000,
          icon: '✨',
        });
        
        // Close preview modal
        closePreview();
        
        // Trigger callback to refresh data
        if (onSuccess) {
          await onSuccess();
        }
        
        return true;
      } else {
        throw new Error(response.data.error || 'Failed to apply optimization');
      }
    } catch (error) {
      console.error('Apply optimization error:', error);
      const errorMsg = error.response?.data?.error || error.message || 'Failed to apply optimization';
      toast.error(errorMsg, {
        duration: 4000,
      });
      
      setPreviewState(prev => ({ ...prev, applying: false }));
      return false;
    }
  }, [previewState, onSuccess]);

  /**
   * Close preview modal
   */
  const closePreview = useCallback(() => {
    setPreviewState({
      isOpen: false,
      data: null,
      action: null,
      weekOffset: 0,
      applying: false
    });
  }, []);

  return {
    // State
    previewState,
    
    // Actions
    requestOptimization,
    applyOptimization,
    closePreview
  };
};
