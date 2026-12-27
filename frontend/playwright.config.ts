import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  // For a whole test. Continuous integration is about twice as slow as a laptop; each expectation still fails after 5 seconds.
  timeout: 90_000,
  projects: [
    { name: 'status', testMatch: ['**/status.spec.ts', '**/brand.spec.ts'] },
    ...(process.env.KREDENZ_TEST_POSTGRES_BIN ? [{
      name: 'account', testMatch: ['**/account.spec.ts', '**/avatar.spec.ts', '**/phone.spec.ts', '**/desktop.spec.ts', '**/language.spec.ts', '**/library.spec.ts', '**/search.spec.ts', '**/web-import.spec.ts', '**/discover.spec.ts', '**/flow.spec.ts', '**/demo.spec.ts', '**/updates.spec.ts', '**/week.spec.ts', '**/nutrition.spec.ts', '**/shopping.spec.ts', '**/sync.spec.ts', '**/offline.spec.ts', '**/steady.spec.ts', '**/arrange.spec.ts', '**/variants.spec.ts', '**/cooking.spec.ts', '**/loading.spec.ts', '**/lan.spec.ts'], use: { baseURL: 'http://127.0.0.1:4174' },
    }] : []),
  ],
  use: { channel: process.env.KREDENZ_TEST_BROWSER_CHANNEL, baseURL: 'http://127.0.0.1:4173' },
  webServer: [
    ...(process.env.KREDENZ_TEST_POSTGRES_BIN ? [
      {
        command: '../backend/.venv/bin/python ../backend/tests/serve_e2e.py',
        // The default SIGKILL skips Python's database/temp-directory cleanup.
        gracefulShutdown: { signal: 'SIGTERM' as const, timeout: 15_000 },
        url: 'http://127.0.0.1:8001/api/v1/health/ready', reuseExistingServer: false,
      },
      {command:'npm run build && ./node_modules/.bin/vite preview --host 127.0.0.1 --port 4175 --strictPort',url:'http://127.0.0.1:4175',reuseExistingServer:false,env:{KREDENZ_DEV_API_TARGET:'http://127.0.0.1:8001'}},
      {
        command: 'npm run dev -- --port 4174 --strictPort --bypass-lock',
        url: 'http://127.0.0.1:4174', reuseExistingServer: false,
        env: { KREDENZ_VITE_POLLING:'1', KREDENZ_DEV_API_TARGET: 'http://127.0.0.1:8001', KREDENZ_VITE_CACHE_DIR: 'node_modules/.vite-account-e2e', __VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS: 'kredenz-home.test' },
      },
    ] : []),
    {
      command: '../backend/.venv/bin/uvicorn app.main:app --app-dir ../backend --host 127.0.0.1 --port 8000',
      url: 'http://127.0.0.1:8000/api/v1/health/live', reuseExistingServer: false,
      // Deliberately unavailable, isolated DB: no development or production data.
      env: { POSTGRES_HOST: '127.0.0.1', POSTGRES_PORT: '1', POSTGRES_PASSWORD: 'synthetic' },
    },
    {
      command: 'npm run dev -- --port 4173 --strictPort --bypass-lock',
      url: 'http://127.0.0.1:4173', reuseExistingServer: false,
      env: { KREDENZ_VITE_POLLING:'1', KREDENZ_VITE_CACHE_DIR: 'node_modules/.vite-status-e2e' },
    },
  ],
});
