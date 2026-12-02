import { useEffect, useState } from 'react';

interface Telemetry {
  sampled_at: number;
  cpu_percent: number | null;
  memory_total_bytes: number | null;
  memory_available_bytes: number | null;
  disk_total_bytes: number | null;
  disk_free_bytes: number | null;
  uptime_seconds: number | null;
  gpu_percent: number | null;
}

export function useSystemMonitor(online: boolean) {
  const [sample, setSample] = useState<Telemetry | null>(null);
  useEffect(() => {
    setSample(null);
    if (!online) return;
    let disposed = false;
    let active: AbortController | null = null;
    async function poll() {
      if (active || document.hidden) return;
      const controller = new AbortController();
      active = controller;
      const timeout = window.setTimeout(() => controller.abort(), 4000);
      try {
        const response = await fetch('/api/system/status', { signal: controller.signal, cache: 'no-store' });
        if (!response.ok) throw new Error('Telemetry unavailable');
        const value = await response.json() as Telemetry;
        if (!Number.isFinite(value.sampled_at)) throw new Error('Invalid telemetry');
        if (!disposed) setSample(value);
      } catch { if (!disposed) setSample(null); }
      finally { window.clearTimeout(timeout); active = null; }
    }
    void poll();
    const timer = window.setInterval(() => void poll(), 5000);
    document.addEventListener('visibilitychange', poll);
    return () => {
      disposed = true; active?.abort(); window.clearInterval(timer);
      document.removeEventListener('visibilitychange', poll);
    };
  }, [online]);
  return sample;
}
