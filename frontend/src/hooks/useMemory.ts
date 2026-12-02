import { useEffect, useRef, useState } from 'react';
import { memoryRequest, type MemorySettings, type SavedMemory, type SavedTurn } from '../services/memory';

export function useMemory() {
  const [settings, setSettings] = useState<MemorySettings>({ enabled: false, save_history: false, allowed: true });
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [entries, setEntries] = useState<SavedMemory[]>([]);
  const [turns, setTurns] = useState<SavedTurn[]>([]);
  const revision = useRef(0);
  const activeQuery = useRef<string | null>(null);
  useEffect(() => {
    let disposed = false;
    const version = revision.current;
    void memoryRequest<MemorySettings>('settings').then(value => { if (!disposed && version === revision.current) { setSettings(value); setReady(true); } })
      .catch(reason => { if (!disposed) setError(reason instanceof Error ? reason.message : 'Memory settings could not be loaded.'); });
    return () => { disposed = true; };
  }, []);
  useEffect(() => {
    if (!ready || busy) return;
    let disposed = false;
    const timer = window.setInterval(() => {
      if (activeQuery.current === null) return;
      const version = revision.current;
      const query = encodeURIComponent(activeQuery.current);
      void Promise.all([memoryRequest<SavedMemory[]>(`entries?q=${query}`), memoryRequest<SavedTurn[]>(`conversations?q=${query}`), memoryRequest<MemorySettings>('settings')])
        .then(([items, history, config]) => { if (!disposed && version === revision.current) { setEntries(items); setTurns(history); setSettings(config); } })
        .catch(() => {}); // Existing connection indicators report outages; never queue changes.
    }, 10000);
    return () => { disposed = true; window.clearInterval(timer); };
  }, [ready, busy]);

  async function action(task: () => Promise<void>) {
    setBusy(true); setError(null);
    try { await task(); return true; }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'Memory action failed.'); return false; }
    finally { setBusy(false); }
  }
  async function load(query = '') {
    activeQuery.current = query;
    const version = ++revision.current;
    return action(async () => {
      const [items, history, config] = await Promise.all([
        memoryRequest<SavedMemory[]>(`entries?q=${encodeURIComponent(query)}`),
        memoryRequest<SavedTurn[]>(`conversations?q=${encodeURIComponent(query)}`),
        memoryRequest<MemorySettings>('settings'),
      ]);
      if (version === revision.current) { setEntries(items); setTurns(history); setSettings(config); setReady(true); }
    });
  }
  async function configure(enabled: boolean, save_history: boolean, recall_history = settings.recall_history ?? false) {
    ++revision.current;
    const previous = settings;
    setSettings({ ...settings, enabled, save_history: enabled && save_history, recall_history: enabled && recall_history });
    const success = await action(async () => { setSettings(await memoryRequest<MemorySettings>('settings', 'PUT', { enabled, save_history: enabled && save_history, recall_history: enabled && recall_history, approved: true })); });
    if (!success) setSettings(previous);
    return success;
  }
  async function save(kind: SavedMemory['kind'], content: string, approved: boolean, id?: number) {
    ++revision.current;
    return action(async () => {
      const item = await memoryRequest<SavedMemory>(id === undefined ? 'entries' : `entries/${id}`, id === undefined ? 'POST' : 'PUT', { kind, content, approved });
      setEntries(value => [item, ...value.filter(entry => entry.id !== item.id)]);
    });
  }
  async function remove(category: 'entries' | 'conversations', id: number | string) {
    if (!window.confirm('Permanently delete this saved item from local memory? This cannot be undone in JARVIS.')) return false;
    ++revision.current;
    return action(async () => {
      await memoryRequest(`${category}/${id}?confirm=true`, 'DELETE');
      if (category === 'entries') setEntries(value => value.filter(item => item.id !== id));
      else setTurns(value => value.filter(item => item.id !== id));
    });
  }
  return { settings, ready, busy, error, entries, turns, load, configure, save, remove };
}
