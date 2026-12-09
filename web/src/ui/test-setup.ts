// Vitest setup (WEB-UI FR-UI-30 "Tests pin English"): no stored interface language leaks into a test.
import { configure } from '@testing-library/react';
import { beforeEach } from 'vitest';
// The app's entry registers the Russian catalogue loaders (main.tsx); tests register the same table.
import './ru-loaders';

// The findBy and waitFor wait (default 1000 ms). A lesson page now waits for its session's open before it renders
// (WEB-NOTEBOOK FR-NOTEBOOK-13), so the tests that mount AppRoot at /lessons/... take longer when `npm test` runs many jsdom
// files at once: four of them timed out at about 1.4 s (code review round 2, finding 9; they pass alone). A wait only
// lasts as long as the condition stays false, so a longer limit slows no passing test and no assertion changes.
configure({ asyncUtilTimeout: 3000 });

beforeEach(() => {
  try {
    globalThis.localStorage?.removeItem('reader-ai.locale');
  } catch {
    // no storage in this environment
  }
  if (typeof document !== 'undefined') document.documentElement.lang = 'en';
});
