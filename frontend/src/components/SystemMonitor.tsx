import { useSystemMonitor } from '../hooks/useSystemMonitor';

const gib = (value: number | null | undefined) => value == null ? 'Unknown' : `${(value / 1024 ** 3).toFixed(1)} GiB`;

export default function SystemMonitor({ online }: { online: boolean }) {
  const sample = useSystemMonitor(online);
  const used = sample?.memory_total_bytes != null && sample.memory_available_bytes != null
    ? 100 * (1 - sample.memory_available_bytes / sample.memory_total_bytes) : null;
  return <div className="resource-monitor" aria-label="Live system monitoring">
    <div className="hardware-heading"><span>CENTRAL WORKSTATION</span><span>{sample ? 'LIVE / 5 SEC' : 'UNAVAILABLE'}</span></div>
    <div className="resource-metric"><span>CPU utilization</span><strong>{sample?.cpu_percent == null ? 'Unknown' : `${sample.cpu_percent.toFixed(1)}%`}</strong>
      <meter aria-label="CPU utilization" min={0} max={100} value={sample?.cpu_percent ?? 0} hidden={sample?.cpu_percent == null} /></div>
    <div className="resource-metric"><span>Memory in use</span><strong>{used == null ? 'Unknown' : `${used.toFixed(1)}%`}</strong>
      <meter aria-label="Memory utilization" min={0} max={100} value={used ?? 0} hidden={used == null} /></div>
    <dl className="hardware-list"><div><dt>AVAILABLE RAM</dt><dd>{gib(sample?.memory_available_bytes)}<span>of {gib(sample?.memory_total_bytes)}</span></dd></div>
      <div><dt>BACKEND DRIVE FREE</dt><dd>{gib(sample?.disk_free_bytes)}<span>of {gib(sample?.disk_total_bytes)}</span></dd></div>
      <div><dt>SYSTEM UPTIME</dt><dd>{sample?.uptime_seconds == null ? 'Unknown' : `${Math.floor(sample.uptime_seconds / 3600)}h ${Math.floor(sample.uptime_seconds / 60) % 60}m`}</dd></div></dl>
    <p className="snapshot-note">{sample ? `Sampled ${new Date(sample.sampled_at * 1000).toLocaleTimeString()}. CPU needs two samples. GPU monitoring unavailable.` : 'No current sample. Resource values are never estimated.'}</p>
  </div>;
}
