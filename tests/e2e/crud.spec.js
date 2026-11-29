import { test, expect } from '@playwright/test';

test('direct CRUD through Service A', async ({ page }) => {
  await page.goto(process.env.E2E_BASE_URL ?? 'http://127.0.0.1:3000/');
  const email = `synthetic-${crypto.randomUUID()}@example.invalid`;
  async function userRow() {
    const sections = page.locator('section');
    for (let i = 0; i < await sections.count(); i++) {
      const section = sections.nth(i);
      if (await section.getByLabel('メール').inputValue() === email) return section;
    }
    throw new Error('Created user row was not found');
  }
  async function userPresent() {
    const sections = page.locator('section');
    for (let i = 0; i < await sections.count(); i++) {
      if (await sections.nth(i).getByLabel('メール').inputValue() === email) return true;
    }
    return false;
  }
  const create = page.locator('form').filter({ has: page.getByRole('button', { name: '登録' }) });
  await create.getByLabel('名前').fill('Synthetic User');
  await create.getByLabel('メール').fill(email);
  await create.getByLabel('電話').fill('09000000000');
  await create.getByLabel('住所').fill('Synthetic Address');
  await create.getByRole('button', { name: '登録' }).click();
  let user = await userRow();
  await expect(user.getByLabel('メール')).toHaveValue(email);
  await user.getByLabel('名前').fill('Updated Synthetic');
  await user.getByRole('button', { name: '更新' }).click();
  await expect(user.locator('form').first().locator('input[name=version]')).toHaveValue('2');
  await page.goto(new URL('/', page.url()).toString());
  user = await userRow();
  await expect(user.getByLabel('メール')).toHaveValue(email);
  await expect(user.getByLabel('名前')).toHaveValue('Updated Synthetic');
  await expect(user.locator('form').first().locator('input[name=version]')).toHaveValue('2');
  await user.getByRole('button', { name: '削除' }).click();
  await expect.poll(userPresent).toBe(false);
});
