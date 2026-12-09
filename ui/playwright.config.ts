import { mkdtempSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { defineConfig, devices } from '@playwright/test';

const port = Number(process.env.E2E_PORT ?? 18110);
const baseURL = 'http://127.0.0.1:' + port;
const data = mkdtempSync(join(tmpdir(), 'data-detective-e2e-'));

/**
 * E2E configuration for the Data Detective Agent.
 *
 * The webServer boots the real FastAPI backend (which also serves the built
 * UI from ui/dist), so `npm run test:e2e` builds first. Tests are organised
 * by feature in ui/e2e/*.spec.ts and tagged in their titles (@upload, @chat,
 * @clean, @export, @llm, @responsive, @theme, @visual) so CI can filter with
 * `npx playwright test --grep @chat`.
 */
export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  // Agent turns run real pandas/sandbox work on one shared backend; under
  // parallel load they can exceed the default 5s expect timeout.
  expect: { timeout: 30_000 },
  // Spec files run in parallel; tests inside a file stay sequential so shared
  // flows (upload → chat → clean) read top to bottom.
  workers: process.env.CI ? 2 : undefined,
  retries: process.env.CI ? 2 : 0,
  reporter: [
    ['list'],
    ['html', { open: 'never', outputFolder: 'playwright-report' }],
  ],
  use: {
    baseURL,
    // Traces only on retried tests: on Windows the trace recorder races
    // artifact cleanup under parallel workers and fails contexts with ENOENT.
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
    video: 'on-first-retry',
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    { name: 'firefox', use: { ...devices['Desktop Firefox'] } },
    // Mobile coverage for the layout/theme specs only; the functional suite
    // already exercises responsive behaviour through explicit viewports.
    {
      name: 'mobile-chrome',
      use: { ...devices['Pixel 7'] },
      testMatch: ['responsive.spec.ts', 'theme.spec.ts'],
    },
  ],
  webServer: {
    command: 'python -m uvicorn main:app --host 127.0.0.1 --port ' + port,
    cwd: '..',
    url: baseURL + '/health',
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
    env: {
      DATABASE_PATH: join(data, 'app.db'),
      UPLOAD_DIR: join(data, 'uploads'),
      EXPORT_DIR: join(data, 'exports'),
      LLM_API_KEY: '',
    },
  },
});
