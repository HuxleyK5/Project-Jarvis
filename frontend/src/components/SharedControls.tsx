import { useState } from 'react';
import { useShared, type SharedConversation } from '../hooks/useShared';

export default function SharedControls({ shared, chatBusy }: { shared: ReturnType<typeof useShared>; chatBusy: boolean }) {
  const [approved, setApproved] = useState(false);
  const [title, setTitle] = useState('');
  return <details className="voice-controls capability-controls shared-controls"><summary>SHARED CONVERSATIONS · {shared.view ? shared.view.title : 'SESSION-ONLY CHAT'}</summary>
    <p>Optional central storage synchronizes completed chats across your authorized browsers. It is separate from approved long-term memory and its history settings. Private/sensitive text is blocked from shared storage. Ordinary session-only chat remains available.</p>
    <label><input type="checkbox" checked={approved} onChange={event => setApproved(event.target.checked)} />I approve saving completed shared conversations centrally for my authorized devices</label>
    <button type="button" disabled={!approved || shared.busy || chatBusy || shared.offline} onClick={() => void shared.act(async () => { await shared.api('/settings', 'PUT', { enabled: !shared.enabled, approved: true }); setApproved(false); })}>{shared.enabled ? 'Disable shared conversation storage' : 'Enable shared conversation storage'}</button>
    {shared.enabled && <fieldset disabled={shared.busy || chatBusy || shared.offline}><legend>Choose the conversation used by the main chat input</legend>
      <label>Conversation<select aria-label="Shared conversation" value={shared.view?.id || ''} onChange={event => void shared.act(() => shared.select(event.target.value))}><option value="">Session only (not synchronized)</option>{shared.list.map(item => <option value={item.id} key={item.id}>{item.title}</option>)}</select></label>
      <label>New shared conversation title<input aria-label="New shared conversation title" value={title} onChange={event => setTitle(event.target.value)} maxLength={100} /></label>
      <button type="button" disabled={!title.trim()} onClick={() => void shared.act(async () => { const value = await shared.api<SharedConversation>('/conversations', 'POST', { title }); setTitle(''); await shared.select(value.id); })}>Create shared conversation</button>
      {shared.view?.truncated && <p>Showing the latest 100 completed exchanges. Model context uses a smaller bounded recent window.</p>}
    </fieldset>}
    <p>{shared.offline ? 'Central computer unavailable or access changed. Last display may be stale; no offline writes are queued.' : 'Central sync reachable.'} Last sync: {shared.lastSync?.toLocaleTimeString() || 'not yet verified'}.</p>
    <button type="button" disabled={shared.busy || chatBusy} onClick={() => void shared.refresh()}>Refresh shared conversation</button>
    {shared.notice && <p role="status" className="shared-notice">{shared.notice}</p>}
    <p>All devices use the same central approved memory. Memory controls show/save/edit/delete that server store; no separate mobile memory copy is created. Review before retrying a stale conversation; concurrent turns are not silently merged.</p>
  </details>;
}
