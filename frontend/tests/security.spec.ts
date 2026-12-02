import { test, expect, type BrowserContext } from '@playwright/test';

const base = 'http://127.0.0.1:15174';
test.use({ baseURL: base });
let ownerState: Awaited<ReturnType<BrowserContext['storageState']>>;

test.beforeAll(async ({ playwright }) => {
  const client = await playwright.request.newContext({ baseURL: base });
  const response = await client.post('/api/auth/login', { data: { username: 'BrowserTestOwner', password: 'synthetic-browser-password-only', device_name: 'Synthetic desktop', authorization_code: 'synthetic-browser-device-code' } });
  expect(response.ok()).toBeTruthy();
  ownerState = await client.storageState();
  await client.dispose();
});

test('desktop approves mobile, synchronizes chat, then revokes only that mobile device', async ({ browser }) => {
  const desktop = await browser.newContext({ baseURL: base, storageState: ownerState, viewport: { width: 1280, height: 900 } });
  const phone = await browser.newContext({ baseURL: base, viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  try {
    const owner = await desktop.newPage(), mobile = await phone.newPage();
    owner.on('dialog', dialog => dialog.accept());
    await owner.goto('/'); await expect(owner.locator('.connection-badge')).toHaveText('Backend online');
    await mobile.goto('/');
    await mobile.getByRole('textbox', { name: 'Owner username' }).fill('BrowserTestOwner');
    await mobile.getByLabel('Owner password', { exact: true }).fill('synthetic-browser-password-only');
    await mobile.getByRole('textbox', { name: 'Device name' }).fill('Synthetic phone');
    await mobile.getByRole('button', { name: 'Sign in and register device' }).click();
    await expect(mobile.getByRole('heading', { name: 'Device approval pending' })).toBeVisible();
    await expect(mobile.getByRole('textbox', { name: 'Message JARVIS' })).toHaveCount(0);
    expect((await mobile.request.get('/api/memory/settings')).status()).toBe(403);
    await owner.locator('.device-controls > summary').click();
    await owner.getByRole('button', { name: 'Refresh registered devices' }).click();
    await owner.getByRole('button', { name: 'Authorize device Synthetic phone', exact: true }).click();
    await expect(mobile.locator('.connection-badge')).toHaveText('Backend online', { timeout: 10000 });
    expect(await mobile.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
    expect(await mobile.evaluate(() => document.cookie.includes('jarvis_session'))).toBe(false);
    await owner.locator('.shared-controls > summary').click();
    await owner.getByRole('checkbox', { name: 'I approve saving completed shared conversations centrally for my authorized devices' }).check();
    await owner.getByRole('button', { name: 'Enable shared conversation storage' }).click();
    await owner.getByRole('textbox', { name: 'New shared conversation title' }).fill('Synthetic cross-device project');
    await owner.getByRole('button', { name: 'Create shared conversation' }).click();
    await expect(owner.getByRole('combobox', { name: 'Shared conversation' })).not.toHaveValue('');
    const ownerInput = owner.getByRole('textbox', { name: 'Message JARVIS' });
    await ownerInput.fill('My synthetic project is Lumen'); await ownerInput.press('Enter');
    await expect(owner.locator('.message-assistant').last()).toContainText('Complete');
    await mobile.locator('.shared-controls > summary').click();
    await expect(mobile.getByRole('combobox', { name: 'Shared conversation' })).toBeVisible({ timeout: 10000 });
    await mobile.getByRole('combobox', { name: 'Shared conversation' }).selectOption({ label: 'Synthetic cross-device project' });
    await expect(mobile.locator('.message-user')).toContainText('My synthetic project is Lumen');
    const mobileInput = mobile.getByRole('textbox', { name: 'Message JARVIS' });
    await mobileInput.fill('What is my project?'); await mobileInput.press('Enter');
    await expect(mobile.locator('.message-assistant').last()).toContainText('Complete');
    await expect(owner.locator('.message-user').last()).toContainText('What is my project?', { timeout: 10000 });
    await owner.getByRole('button', { name: 'Revoke device Synthetic phone', exact: true }).click();
    await expect(mobile.getByRole('heading', { name: 'Authorized devices only.' })).toBeVisible({ timeout: 10000 });
    expect((await mobile.request.get('/api/health')).status()).toBe(401);
    expect((await owner.request.get('/api/health')).status()).toBe(200);
  } finally { await desktop.close(); await phone.close(); }
});

test('central-computer outage is explicit and no offline chat is queued', async ({ browser }) => {
  const context = await browser.newContext({ baseURL: base, storageState: ownerState });
  try {
    const page = await context.newPage();
    await page.goto('/'); await expect(page.locator('.connection-badge')).toHaveText('Backend online');
    let sends = 0;
    await page.route('**/api/chat', route => { sends++; return route.abort(); });
    await page.route('**/api/auth/session', route => route.abort());
    await page.route('**/api/health', route => route.abort());
    await expect(page.locator('.central-offline')).toContainText('No offline changes are queued', { timeout: 10000 });
    await page.getByRole('button', { name: 'Refresh backend status' }).click();
    await expect(page.locator('.connection-badge')).toHaveText('Backend offline');
    await page.getByRole('textbox', { name: 'Message JARVIS' }).fill('Do not queue this message');
    await expect(page.getByRole('button', { name: 'Send message to JARVIS' })).toBeDisabled();
    expect(sends).toBe(0);
    await page.unroute('**/api/auth/session'); await page.unroute('**/api/health');
    await page.getByRole('button', { name: 'Refresh backend status' }).click();
    await expect(page.locator('.connection-badge')).toHaveText('Backend online');
    expect(sends).toBe(0);
  } finally { await context.close(); }
});

test('unconfigured login layout fits a narrow mobile screen and cannot remotely create an owner', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 780 });
  await page.route('**/api/auth/session', route => route.fulfill({ json: { configured: false, authenticated: false, device: null, csrf: '' } }));
  await page.goto('/');
  await expect(page.getByText('Set up the owner on the central Windows computer.', { exact: false })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Sign in and register device' })).toBeDisabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
});
