import { useCallback, useEffect, useRef, useState } from 'react';

export interface SharedConversation { id: string; title: string; revision: number; created: string; exchanges?: { id: number; user_text: string; assistant_text: string; created: string }[]; truncated?: boolean }
export function useShared() {
  const [enabled, setEnabled] = useState(false);
  const [list, setList] = useState<SharedConversation[]>([]);
  const [view, setView] = useState<SharedConversation | null>(null);
  const selected = useRef('');
  const [notice, setNotice] = useState('');
  const [lastSync, setLastSync] = useState<Date | null>(null);
  const [offline, setOffline] = useState(false);
  const [busy, setBusy] = useState(false);
  const api = useCallback(async <T,>(path: string, method = 'GET', body?: unknown): Promise<T> => {
    const response = await fetch('/api/shared' + path, { method, cache: 'no-store', signal: AbortSignal.timeout(7000), headers: { 'Content-Type': 'application/json' }, ...(body === undefined ? {} : { body: JSON.stringify(body) }) });
    const data = await response.json().catch(() => null);
    if (!response.ok) throw new Error(data?.error?.message || 'Shared history is unavailable.');
    return data as T;
  }, []);
  const refresh = useCallback(async () => {
    try {
      const config = await api<{ enabled: boolean }>('/settings'); setEnabled(config.enabled);
      if (config.enabled) {
        setList(await api<SharedConversation[]>('/conversations'));
        if (selected.current) {
          const identifier = selected.current;
          const data = await api<SharedConversation>(`/conversations/${identifier}`);
          if (selected.current === identifier) setView(data);
        }
      } else { selected.current = ''; setView(null); setList([]); }
      setOffline(false); setLastSync(new Date());
    } catch (error) { setOffline(true); setNotice(error instanceof Error ? error.message : 'Central computer unavailable.'); }
  }, [api]);
  useEffect(() => { void refresh(); const timer = window.setInterval(() => void refresh(), 4000); return () => window.clearInterval(timer); }, [refresh]);
  async function act(action: () => Promise<void>) {
    setBusy(true); setNotice('');
    try { await action(); await refresh(); } catch (error) { setNotice(error instanceof Error ? error.message : 'Shared history request failed.'); }
    finally { setBusy(false); }
  }
  async function select(identifier: string) { selected.current = identifier; setView(identifier ? await api<SharedConversation>(`/conversations/${identifier}`) : null); }
  return { enabled, list, view, notice, setNotice, lastSync, offline, busy, api, refresh, act, select };
}
