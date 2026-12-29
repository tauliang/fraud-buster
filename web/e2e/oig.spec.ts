import { test, expect } from '@playwright/test';

for (const width of [1440, 390]) {
  test('OIG queue, scoped request and case handoff at ' + width, async ({ page, request }) => {
    const setup = await (await request.get('http://127.0.0.1:8081/__test__/oig')).json();
    await page.setViewportSize({ width, height: 880 });
    await page.goto('/');
    await page.getByLabel('Access token', { exact: true }).fill(setup.analyst);
    const button = (name: string) => page.getByRole('button', { name, exact: true });
    await button('Sign in').click();
    await button('OIG').click();
    await button('O40').focus();
    await page.keyboard.press('Enter');
    await expect(page.getByText(/synthetic · open/i)).toBeVisible();
    await button('Timeline').click();
    await expect(page.getByRole('table', { name: /Published months/ })).toBeVisible();
    await button('Records request').click();
    await expect(page.getByText('Check service history')).toBeVisible();
    expect(await page.evaluate(() => document.body.scrollWidth <= innerWidth)).toBeTruthy();
    const download = page.waitForEvent('download');
    await button('Masked summary').click();
    expect((await download).suggestedFilename()).toBe('oig-review.json');
    if (width === 1440) {
      await button('Take review').click();
      await expect(page.getByText('Assigned to you')).toBeVisible();
    }
    await button('Review case').click();
    await expect(page.getByRole('heading', { name: 'Case workspace · OIG review O40' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Attach signal' })).toHaveCount(0);
    await expect(button('First passes')).toBeVisible();
  });
}
