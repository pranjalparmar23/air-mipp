// @vitest-environment jsdom
// The scaffold must be ready as soon as it is imported (Phase 9, task 12, step 1): the
// existing screen tests render with no provider and read English text at once. This file
// imports it for the first time inside the test, and checks before any timer can run.
// (It is a file of its own because the import must be the first one in the module graph.)

import { expect, it } from 'vitest'

it('is ready in the same tick as the import, before any timer runs', async () => {
  const fresh = await import('./index')
  // only microtasks have run since the import; i18next started in async mode would not
  // be ready yet
  expect(fresh.i18n.isInitialized).toBe(true)
  expect(fresh.getLanguage()).toBe('en')
  expect(fresh.t('common.close')).toBe('Close')
  expect(document.documentElement.lang).toBe('en')
})