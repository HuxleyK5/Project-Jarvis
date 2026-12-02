import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  fullyParallel: false,
  workers: 1,
  reporter: 'list',
  use: { baseURL: 'http://127.0.0.1:15173', trace: 'retain-on-failure', launchOptions: { args: ['--mute-audio'] } },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      command: '.\\.venv\\Scripts\\python.exe -B -m backend.tests.browser_server',
      cwd: '..',
      url: 'http://127.0.0.1:18000/auth/session',
      reuseExistingServer: false,
      timeout: 30000,
    },
    {
      command: 'npm run dev -- --mode test',
      url: 'http://127.0.0.1:15173',
      reuseExistingServer: false,
      timeout: 30000,
    },
    { command: '.\\.venv\\Scripts\\python.exe -B -m backend.tests.browser_server --secure', cwd: '..', url: 'http://127.0.0.1:18001/auth/session', reuseExistingServer: false, timeout: 30000 },
    { command: 'npm run dev -- --mode security-test', url: 'http://127.0.0.1:15174', reuseExistingServer: false, timeout: 30000 },
  ],
});
