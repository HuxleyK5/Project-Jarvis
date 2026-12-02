import { useCallback, useEffect, useRef, useState } from 'react';
import { dayRequest, localDay, productivityIntent, type Overview, type ProductivitySettings } from '../services/productivity';

const defaults: ProductivitySettings = { enabled: false, use_calendar: false, use_classroom: false, use_memory: false, allowed: true };
export function useProductivity(onActivity: (text: string, warning: boolean) => void) {
  const token = useRef('');
  const [settings, setSettings] = useState(defaults);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [day, setDay] = useState(localDay());
  const [workStart, setWorkStart] = useState(9);
  const [workEnd, setWorkEnd] = useState(17);
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  const [notice, setNotice] = useState('');
  const [open, setOpen] = useState(false);
  const [taskDraft, setTaskDraft] = useState('');

  const api = useCallback(async <T,>(path: string, method = 'POST', body?: unknown, signal?: AbortSignal): Promise<T> => {
    const response = await fetch(`/api/productivity${path}`, { method, signal, cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-Jarvis-Tool-Token': token.current },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
    const value = await response.json().catch(() => null);
    if (!response.ok) throw new Error(value?.error?.message || `Productivity request failed (HTTP ${response.status}).`);
    return value as T;
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    void (async () => {
      try {
        const response = await fetch('/api/tools/session', { cache: 'no-store', signal: controller.signal });
        const value = await response.json();
        if (!response.ok || typeof value.token !== 'string') throw new Error('Productivity session unavailable. Start the backend and refresh.');
        token.current = value.token;
        const current = await api<ProductivitySettings>('/settings', 'GET', undefined, controller.signal);
        if (!controller.signal.aborted) { setSettings(current); setReady(true); }
      } catch (error) { if (!controller.signal.aborted) setNotice(error instanceof Error ? error.message : 'Productivity unavailable.'); }
    })();
    const invalidate = () => { setOverview(null); setNotice('Source permissions changed. Refresh the overview before relying on it.'); };
    window.addEventListener('jarvis-google-permissions', invalidate);
    return () => { controller.abort(); window.removeEventListener('jarvis-google-permissions', invalidate); };
  }, [api]);
  async function refresh(target = day) {
    const value = await api<Overview>('/overview', 'POST', dayRequest(target, workStart, workEnd));
    setOverview(value); setDay(value.day); return value;
  }
  async function act(action: () => Promise<void>) {
    if (running.current) return;
    running.current = true; setBusy(true); setNotice('');
    try { await action(); }
    catch (error) { setNotice(error instanceof Error ? error.message : 'Productivity request failed.'); onActivity('Productivity request failed; see its controls', true); }
    finally { running.current = false; setBusy(false); }
  }
  async function configure(value: Omit<ProductivitySettings, 'allowed'>) {
    const current = await api<ProductivitySettings>('/settings', 'PUT', { ...value, approved: true });
    setSettings(current); setOverview(null);
    if (current.enabled) await refresh();
    onActivity(current.enabled ? 'Productivity storage and selected sources enabled' : 'Productivity disabled; saved records retained locally', false);
  }
  async function command(text: string): Promise<string | null> {
    if (!productivityIntent(text)) return null;
    setOpen(true);
    if (!ready || running.current) return 'Productivity is unavailable or busy. Open its controls and try again.';
    running.current = true; setBusy(true); setNotice('');
    try {
      const result = await api<{ intent: string; message?: string; draft?: string; overview?: Overview }>('/command', 'POST', { ...dayRequest(day, workStart, workEnd), text });
      if (result.overview) { setOverview(result.overview); setDay(result.overview.day); }
      if (result.draft) setTaskDraft(result.draft);
      if (result.intent === 'unhandled') return null;
      onActivity(`Productivity command handled: ${result.intent}; no automatic writes`, false);
      return result.message || 'Productivity view updated.';
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Productivity command could not be completed.';
      setNotice(message); return message;
    } finally { running.current = false; setBusy(false); }
  }
  return { settings, overview, day, setDay, workStart, setWorkStart, workEnd, setWorkEnd, ready, busy, notice, setNotice,
    open, setOpen, taskDraft, setTaskDraft, api, refresh, act, configure, command };
}
