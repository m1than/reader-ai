// [browser] tests (WEB-UI, WEB-RENDER, SRV-TUTOR's Ask panel, SRV-AUTH's pages, WEB-PLAN's /import, WEB-ACCOUNTS,
// WEB-FRESH's card, WEB-KB's /concepts): run on request, not in tools/ci-local.sh.
//   npm run build && npm run build-storybook && npm run build-diagram && npm run e2e
// (the test server refuses to start while any of the three builds is older than the web sources, WEB-UI INV-UI-4)
// (`npm run e2e` sets NODE_PATH so specs under e2e/web resolve web/node_modules, e.g. @axe-core/playwright.)
import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: '../e2e/web',
  testMatch: [
    'ui/**/*.spec.ts',
    'render/**/*.spec.ts',
    'tutor/**/*.spec.ts',
    'auth/**/*.spec.ts',
    'import/**/*.spec.ts',
    'accounts/**/*.spec.ts',
    'notebook/**/*.spec.ts',
    'fresh/**/*.spec.ts',
    'manage/**/*.spec.ts',
    'kb/**/*.spec.ts',
    'goal/**/*.spec.ts',
    'diagram/**/*.spec.ts',
    'authoring/**/*.spec.ts',
    'session/**/*.spec.ts',
  ],
  fullyParallel: false,
  // WEB-UI FR-UI-15: the test server's compile stub keeps global state, so one worker.
  workers: 1,
  reporter: 'list',
  // WEB-UI FR-UI-30: tests pin English (a browser language of ru would otherwise pick the Russian interface).
  use: { baseURL: 'http://127.0.0.1:4173', locale: 'en-US' },
  projects: [
    {
      name: 'chromium',
      testMatch: [
        'ui/**/*.spec.ts',
        'render/**/*.spec.ts',
        'tutor/**/*.spec.ts',
        'import/**/*.spec.ts',
        'notebook/**/*.spec.ts',
        'fresh/**/*.spec.ts',
        // WEB-MANAGE (paired change).
        'manage/**/*.spec.ts',
        // WEB-UI FR-UI-35 (SRV-GOAL's web revision).
        'goal/**/*.spec.ts',
        // WEB-DIAGRAM (paired change): the harness at /__diagram__/ and the built Storybook.
        'diagram/**/*.spec.ts',
        // WEB-UI FR-UI-38 (WEB-AUTHORING): the owner's G1 and G2 review screens.
        'authoring/**/*.spec.ts',
        // WEB-SESSION (paired change, V.web-session): the study session pages.
        'session/**/*.spec.ts',
      ],
      use: { ...devices['Desktop Chrome'] },
    },
    // SRV-AUTH FR-AUTH-21 and FR-AUTH-32, WEB-ACCOUNTS FR-ACCOUNTS-5, WEB-KB FR-KBUI-4: every state in dark and in light.
    { name: 'auth-dark', testMatch: ['auth/**/*.spec.ts', 'accounts/**/*.spec.ts', 'kb/**/*.spec.ts'], use: { ...devices['Desktop Chrome'], colorScheme: 'dark' } },
    { name: 'auth-light', testMatch: ['auth/**/*.spec.ts', 'accounts/**/*.spec.ts', 'kb/**/*.spec.ts'], use: { ...devices['Desktop Chrome'], colorScheme: 'light' } },
  ],
  webServer: { command: 'node test-server/server.mjs', url: 'http://127.0.0.1:4173/', reuseExistingServer: false },
});
