import { test, expect, type Page } from '@playwright/test';

async function fixtures(page: Page) {
  const tasks: any[] = [], projects: any[] = [];
  let commandCalls = 0, chatCalls = 0;
  const snapshot = () => ({ id: 'synthetic-snapshot', day: '2026-12-01', generated_at: '2026-12-01T08:00:00-07:00',
    summary: `Synthetic source overview: ${tasks.filter(item => !item.completed).length} open local tasks. Calendar unavailable. Classroom completion unknown.`,
    sources: { local: { status: 'available', detail: 'Saved test tasks' }, calendar: { status: 'unavailable', detail: 'Google Calendar is disconnected' }, classroom: { status: 'available', detail: 'Synthetic injected source' }, memory: { status: 'unavailable', detail: 'Memory disabled' } },
    tasks, projects: projects.map(project => { const linked = tasks.filter(item => item.project_id === project.id); const completed = linked.filter(item => item.completed).length; return { ...project, total: linked.length, completed, progress_percent: linked.length ? completed * 100 / linked.length : null }; }),
    saved_projects: [], classes: [{ id: 'robotics', name: 'Synthetic Robotics', status: 'available', detail: 'Completion unknown', assignments: [{ id: 'classroom:robotics:design', title: 'Synthetic design assignment', source: 'classroom', due_at: '2026-12-01' }] }],
    events: [], deadlines: [{ id: 'classroom:robotics:design', title: 'Synthetic design assignment', source: 'classroom', due_at: '2026-12-01', priority_reason: 'Due on selected day; completion unknown' }],
    prioritized: tasks.filter(item => !item.completed).map(item => ({ id: `local:${item.id}`, title: item.title, source: 'local', due_at: item.due_at, priority_reason: 'User priority' })),
    schedule: { provisional: true, blocks: [], unscheduled: [], assumptions: ['Calendar coverage unavailable; suggestions may conflict. Nothing added to Calendar.'] } });
  await page.route('**/api/health', route => route.fulfill({ json: { status: 'ok', service: 'JARVIS', ai_connected: false } }));
  await page.route('**/api/chat', route => { chatCalls++; return route.fulfill({ status: 503, json: { error: { message: 'No model' } } }); });
  await page.route('**/api/productivity/**', route => {
    const path = new URL(route.request().url()).pathname;
    const body = route.request().postData() ? route.request().postDataJSON() : {};
    if (path.endsWith('/settings')) return route.fulfill({ json: { enabled: true, allowed: true, use_calendar: true, use_classroom: true, use_memory: false } });
    if (path.endsWith('/overview')) return route.fulfill({ json: snapshot() });
    if (path.endsWith('/projects')) { const value = { id: projects.length + 1, name: body.name }; projects.push(value); return route.fulfill({ json: value }); }
    if (path.endsWith('/tasks')) { const value = { ...body, id: tasks.length + 1, completed: false, source_key: null }; tasks.push(value); return route.fulfill({ json: value }); }
    if (path.endsWith('/completion')) { const id = Number(path.split('/').at(-2)); tasks.find(item => item.id === id).completed = body.completed; return route.fulfill({ json: { id, completed: body.completed } }); }
    if (path.endsWith('/command')) {
      commandCalls++;
      if (body.text.includes('Add this')) return route.fulfill({ json: { intent: 'clarify', message: 'What is the task title? Nothing has been saved.' } });
      if (body.text.includes('Add Read')) return route.fulfill({ json: { intent: 'add_task', draft: 'Read chapter three', message: 'Task prepared for review. Nothing has been saved.' } });
      return route.fulfill({ json: { intent: 'overview', overview: snapshot(), message: snapshot().summary } });
    }
    return route.fulfill({ status: 400, json: { error: { message: 'Unexpected test request' } } });
  });
  return { tasks, projects, calls: () => ({ commandCalls, chatCalls }) };
}

test('real backend productivity is disabled by default without creating storage', async ({ page, request }) => {
  const session = await (await request.get('/api/tools/session')).json();
  const response = await request.get('/api/productivity/settings', { headers: { 'X-Jarvis-Tool-Token': session.token } });
  expect(response.ok()).toBeTruthy();
  expect((await response.json()).enabled).toBe(false);
  await page.goto('/'); await page.locator('.productivity-controls > summary').click();
  await expect(page.getByRole('button', { name: 'Save approved task' })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Apply productivity permissions' })).toBeDisabled();
});

test('complete dashboard workflow: create project/task, review sources, complete task and reload progress', async ({ page }) => {
  const state = await fixtures(page);
  page.on('dialog', dialog => dialog.accept());
  await page.goto('/'); await page.locator('.productivity-controls > summary').click();
  await page.getByRole('button', { name: 'Refresh daily productivity overview' }).click();
  await expect(page.locator('.productivity-sources')).toContainText('Google Calendar is disconnected');
  await expect(page.getByRole('region', { name: 'Assignments grouped by class' })).toContainText('Synthetic Robotics');
  await expect(page.getByRole('region', { name: 'Suggested daily schedule' })).toContainText('PROVISIONAL');
  await page.getByRole('textbox', { name: 'New productivity project' }).fill('Synthetic research project');
  await page.getByRole('button', { name: 'Save local project' }).click();
  await expect(page.getByRole('region', { name: 'Project progress' })).toContainText('Progress unknown');
  await page.getByRole('textbox', { name: 'Productivity task title' }).fill('Read source notes');
  await page.getByRole('combobox', { name: 'Task project' }).selectOption('1');
  await expect(page.getByRole('button', { name: 'Save approved task' })).toBeDisabled();
  await page.getByRole('checkbox', { name: 'I approve saving this task and its displayed details locally' }).check();
  await page.getByRole('button', { name: 'Save approved task' }).click();
  await expect(page.getByRole('region', { name: 'Prioritized task list' })).toContainText('Read source notes');
  await page.getByRole('button', { name: 'Complete local task', exact: true }).click();
  await expect(page.getByRole('region', { name: 'Project progress' })).toContainText('1/1 tracked tasks complete (100%)');
  expect(state.tasks[0].completed).toBe(true);
  await page.reload(); await page.locator('.productivity-controls > summary').click();
  await page.getByRole('button', { name: 'Refresh daily productivity overview' }).click();
  await expect(page.getByRole('region', { name: 'Saved local tasks' })).toContainText('Complete locally');
});

test('typed productivity commands bypass AI, clarify ambiguous tasks and only prepare drafts', async ({ page }) => {
  const state = await fixtures(page);
  await page.goto('/');
  await expect(page.locator('.connection-badge')).toHaveText('Backend online');
  const input = page.getByRole('textbox', { name: 'Message JARVIS' });
  await input.fill('JARVIS, what do I have to do today?'); await input.press('Enter');
  await expect(page.locator('.message-assistant').last()).toContainText('Calendar unavailable');
  await input.fill('Add this to my task list.'); await input.press('Enter');
  await expect(page.locator('.message-assistant').last()).toContainText('What is the task title?');
  await input.fill('Add Read chapter three to my task list.'); await input.press('Enter');
  await expect(page.getByRole('textbox', { name: 'Productivity task title' })).toHaveValue('Read chapter three');
  expect(state.tasks).toHaveLength(0);
  expect(state.calls()).toEqual({ commandCalls: 3, chatCalls: 0 });
});

test('synthetic microphone transcript reaches productivity, appears in conversation and does not call AI', async ({ page }) => {
  const state = await fixtures(page);
  await page.addInitScript(() => {
    Object.defineProperty(navigator.mediaDevices, 'getUserMedia', { value: async () => {
      const context = new AudioContext({ sampleRate: 48000 }); await context.resume();
      const oscillator = context.createOscillator(), destination = context.createMediaStreamDestination();
      oscillator.connect(destination); oscillator.start(); return destination.stream;
    } });
  });
  await page.route('**/api/voice/status', route => route.fulfill({ json: { manual_available: true, wake_available: true } }));
  let frames = 0;
  await page.routeWebSocket('**/api/voice/listen', socket => {
    socket.onMessage(data => {
      if (typeof data !== 'string') { frames++; return; }
      const value = JSON.parse(data);
      if (value.mode) socket.send(JSON.stringify({ type: 'state', state: 'recording' }));
      if (value.type === 'finish') socket.send(JSON.stringify({ type: 'transcript', text: 'JARVIS, what do I have to do today?' }));
    });
  });
  await page.goto('/');
  await page.getByRole('checkbox', { name: /I allow in-memory/ }).check();
  await page.getByRole('button', { name: 'Record one command' }).click();
  await expect.poll(() => frames).toBeGreaterThan(0);
  await page.getByRole('button', { name: 'Finish and transcribe' }).click();
  await expect(page.locator('.message-user')).toContainText('JARVIS, what do I have to do today?');
  await expect(page.locator('.message-assistant')).toContainText('Synthetic source overview');
  expect(state.calls()).toEqual({ commandCalls: 1, chatCalls: 0 });
});
