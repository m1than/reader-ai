// @trace FR-SESSION-11
// [browser] Red (V.web-session). Focus mode hides the contents list and the course navigation; the cell and the tutor panel remain.
import { expect, test } from '@playwright/test';

test('the contents list and the course navigation are hidden, the cell and the tutor panel remain', async ({ page }) => {
  await page.goto('/lessons/a1000000-0000-4000-8000-000000000001');
  await page.keyboard.press('f');
  await expect(page.getByRole('navigation', { name: 'Contents' })).toBeHidden();
  await expect(page.getByRole('navigation', { name: 'Main' })).toBeHidden();
  await expect(page.locator('[data-cell-id]').first()).toBeVisible();
  await expect(page.getByRole('complementary', { name: /tutor/i })).toBeVisible();
});
