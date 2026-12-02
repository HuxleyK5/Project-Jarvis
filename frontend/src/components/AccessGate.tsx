import { useCallback, useEffect, useState, type ReactNode, type FormEvent } from 'react';
import { accessRequest, installSecureFetch, setSecurityToken, type Session, type Device } from '../services/access';

installSecureFetch();

export default function AccessGate({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState('');
  const [offline, setOffline] = useState(false);
  const [busy, setBusy] = useState(false);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [name, setName] = useState('');
  const [code, setCode] = useState('');
  const [devices, setDevices] = useState<Device[]>([]);
  const refresh = useCallback(async () => {
    try {
      const value = await accessRequest<Session>('/session');
      setSecurityToken(value.csrf); setSession(value); setOffline(false);
    } catch { setOffline(true); }
  }, []);
  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => void refresh(), 4000);
    const lost = () => { setSecurityToken(''); setSession(value => value ? { ...value, authenticated: false, device: null } : null); setDevices([]); void refresh(); };
    window.addEventListener('jarvis-access-lost', lost);
    return () => { window.clearInterval(timer); window.removeEventListener('jarvis-access-lost', lost); };
  }, [refresh]);
  async function act(action: () => Promise<void>) {
    setBusy(true); setError('');
    try { await action(); } catch (reason) { setError(reason instanceof Error ? reason.message : 'Access request failed.'); }
    finally { setBusy(false); }
  }
  function login(event: FormEvent) {
    event.preventDefault();
    void act(async () => {
      try { await accessRequest('/login', 'POST', { username, password, device_name: name, authorization_code: code }); }
      finally { setPassword(''); setCode(''); }
      await refresh();
    });
  }
  if (!session?.authenticated) return <main className="access-screen"><section className="access-card">
    <p className="eyebrow">JARVIS · PRIVATE CENTRAL ASSISTANT</p><h1>Authorized devices only.</h1>
    {offline && <p role="alert">Central computer unavailable, sleeping, or disconnected. Check its power/network and your private connection, then retry. Nothing is queued offline.</p>}
    {!session && !offline && <p role="status">Checking the central assistant…</p>}
    {session && !session.configured && <><p>Set up the owner on the central Windows computer. This browser cannot create or overwrite the owner.</p><pre>.\.venv\Scripts\python.exe -B -m backend.security.setup</pre><p>The local command prompts privately for a password and issues a one-time device approval code. Do not put credentials in source code or chat.</p></>}
    {session?.device?.status === 'pending' ? <><h2>Device approval pending</h2><p>{session.device.name} · {session.device.id}</p><p>Approve this exact device from an already authorized JARVIS browser. This page will check for approval. Access to conversations, memory and tools is blocked until approved.</p><button type="button" onClick={() => void act(async () => { await accessRequest('/logout', 'POST'); await refresh(); })}>Cancel pending sign-in</button></> : <form onSubmit={login}>
      <label>Owner username<input aria-label="Owner username" autoComplete="username" maxLength={64} value={username} onChange={event => setUsername(event.target.value)} /></label>
      <label>Owner password<input aria-label="Owner password" type="password" autoComplete="current-password" maxLength={128} value={password} onChange={event => setPassword(event.target.value)} /></label>
      <label>Name this browser/device<input aria-label="Device name" maxLength={80} value={name} onChange={event => setName(event.target.value)} placeholder="My phone" /></label>
      <label>One-time device approval code (first/recovery device only)<input aria-label="Device authorization code" type="password" autoComplete="off" maxLength={100} value={code} onChange={event => setCode(event.target.value)} /></label>
      <button type="submit" disabled={busy || !session?.configured || !username || !password || !name}>Sign in and register device</button>
    </form>}
    <button type="button" onClick={() => void refresh()}>Retry central connection</button>{error && <p role="alert">{error}</p>}
    <p>Sessions expire after 12 hours. A new browser needs device approval even with the correct password. Remote access requires the configured private HTTPS connection.</p>
  </section></main>;
  return <>
    <details className="device-controls"><summary>AUTHORIZED DEVICE · {session.device?.name}{offline ? ' · CENTRAL COMPUTER OFFLINE' : ''}</summary>
      <p>Current device: {session.device?.id}. Approved browsers share this owner's central assistant. Revocation blocks that device's API access and active streams. No commands are queued offline.</p>
      <p>Application/file tools act on the central Windows computer. Microphone input and audio playback use this browser's device.</p>
      <button type="button" disabled={busy || offline} onClick={() => void act(async () => setDevices(await accessRequest<Device[]>('/devices')))}>Refresh registered devices</button>
      <button type="button" disabled={busy || offline} onClick={() => void act(async () => { await accessRequest('/logout', 'POST'); setSecurityToken(''); setDevices([]); await refresh(); })}>Sign out this browser</button>
      {devices.map(device => <article key={device.id}><strong>{device.name} · {device.status}</strong><p>{device.id}</p>
        {device.status !== 'approved' && <button type="button" disabled={busy || offline} onClick={() => { if (window.confirm(`Authorize device ${device.name} (${device.id})? Only approve a browser you personally registered.`)) void act(async () => { await accessRequest(`/devices/${device.id}`, 'PUT', { approved: true }); setDevices(await accessRequest<Device[]>('/devices')); }); }}>Authorize device {device.name}</button>}
        {device.status !== 'revoked' && <button type="button" disabled={busy || offline} onClick={() => { if (window.confirm(`Revoke device ${device.name} (${device.id})? Its sessions will be invalidated immediately.`)) void act(async () => { await accessRequest(`/devices/${device.id}`, 'PUT', { approved: false }); setDevices(await accessRequest<Device[]>('/devices')); await refresh(); }); }}>Revoke device {device.name}</button>}
      </article>)}
      {error && <p role="alert">{error}</p>}
    </details>
    {offline && <div className="central-offline" role="status">Central computer unreachable. Displayed information may be stale. No offline changes are queued.</div>}
    {children}
  </>;
}
