import { test, expect } from '@playwright/test';

test('direct CRUD through Service A', async ({ page }) => {
  await page.goto(process.env.E2E_BASE_URL ?? 'http://127.0.0.1:3000/');
  const create = page.locator('form').filter({ has: page.getByRole('button', { name: '登録' }) });
  await create.getByLabel('名前').fill('Synthetic User');
  await create.getByLabel('メール').fill('synthetic@example.invalid');
  await create.getByLabel('電話').fill('09000000000');
  await create.getByLabel('住所').fill('Synthetic Address');
  await create.getByRole('button', { name: '登録' }).click();
  const user = page.locator('section').filter({ has: page.locator('input[value="synthetic@example.invalid"]') });
  await expect(user).toHaveCount(1);
  await user.getByLabel('名前').fill('Updated Synthetic');
  await user.getByRole('button', { name: '更新' }).click();
  await expect(user.locator('form').first().locator('input[name=version]')).toHaveValue('2');
  await page.reload();
  await expect(user.getByLabel('名前')).toHaveValue('Updated Synthetic');
  await expect(user.locator('form').first().locator('input[name=version]')).toHaveValue('2');
  await user.getByRole('button', { name: '削除' }).click();
  await expect(user).toHaveCount(0);
});
