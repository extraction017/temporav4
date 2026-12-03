import { useCallback, useEffect, useRef, useState } from 'react';
import axios from 'axios';
import toast from 'react-hot-toast';
import { API_BASE_URL } from '../utils/constants';

const settingsUrl = `${API_BASE_URL}/workspace/settings`;
const focusUrl = `${API_BASE_URL}/focus`;

export function useWorkspace(events) {
  const [settings, setSettings] = useState(null);
  const refreshSettings = useCallback(async signal => {
    try {
      const { data } = await axios.get(settingsUrl, { signal });
      if (!signal?.aborted) setSettings(data);
    } catch {
      // The workspace can retry when the local backend reconnects.
    }
  }, []);
  useEffect(() => {
    const request = new AbortController();
    void refreshSettings(request.signal);
    return () => request.abort();
  }, [refreshSettings]);

  const saveSettings = async change => {
    const { data } = await axios.put(settingsUrl, change);
    setSettings(data);
    return data;
  };

  const enabled = settings?.reminders;
  useEffect(() => {
    if (!enabled) return;
    const request = new AbortController();
    let checking = false;
    const check = async () => {
      if (document.hidden || checking) return;
      checking = true;
      try {
        const { data } = await axios.post(`${API_BASE_URL}/reminders/check`, null, { signal: request.signal });
        if (!request.signal.aborted && !document.hidden) {
          for (const reminder of data.reminders) {
            toast(reminder.title ? `${reminder.label} · ${reminder.title}` : reminder.label, { duration: 7000 });
          }
        }
      } catch {
        // The workspace can reconnect and check again at the next visible interval.
      } finally {
        checking = false;
      }
    };
    void check();
    const interval = window.setInterval(check, 60000);
    document.addEventListener('visibilitychange', check);
    return () => {
      request.abort();
      window.clearInterval(interval);
      document.removeEventListener('visibilitychange', check);
    };
  }, [enabled, events]);

  return { settings, saveSettings, refreshSettings };
}

export function useFocusSession() {
  const [session, setSession] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const mutation = useRef(false);
  const sequence = useRef(0);

  const refresh = useCallback(async signal => {
    if (mutation.current) return;
    const revision = ++sequence.current;
    try {
      const { data } = await axios.get(focusUrl, { signal });
      if (revision === sequence.current && !mutation.current) {
        setSession(data.session);
        setError('');
      }
    } catch (failure) {
      if (revision === sequence.current && !axios.isCancel(failure)) setError('Could not load focus. Check that Tempora is running.');
    }
  }, []);

  const change = useCallback(async (action, fields) => {
    if (mutation.current) return false;
    const automatic = action === 'heartbeat';
    const revision = ++sequence.current;
    if (!automatic) {
      mutation.current = true;
      setBusy(true);
      setError('');
    }
    try {
      const { data } = await axios.post(focusUrl, { action, ...fields });
      if (revision === sequence.current) {
        setSession(data.session);
        setError('');
      }
      return true;
    } catch (failure) {
      if (revision === sequence.current && failure.response?.status === 409) {
        const current = await axios.get(focusUrl).catch(() => null);
        if (current && revision === sequence.current) setSession(current.data.session);
      }
      if (revision === sequence.current) {
        setError(failure.response?.data?.error || 'Focus could not connect. Reopen Tempora and review the session.');
      }
      return false;
    } finally {
      if (!automatic) {
        mutation.current = false;
        setBusy(false);
      }
    }
  }, []);

  useEffect(() => {
    const request = new AbortController();
    void refresh(request.signal);
    const onVisible = () => { if (!document.hidden && !mutation.current) void refresh(request.signal); };
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      request.abort();
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [refresh]);

  const active = session?.state === 'active' ? session.id : null;
  useEffect(() => {
    if (!active) return;
    const interval = window.setInterval(() => {
      if (!document.hidden) void change('heartbeat', { id: active });
    }, 15000);
    return () => window.clearInterval(interval);
  }, [active, change]);

  return { session, error, busy, change, refresh };
}
