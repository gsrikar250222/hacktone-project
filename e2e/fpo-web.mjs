// FPO admin on the web: sign in, open a case and its plan inputs, buyers, analytics, settings, content pages.
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const WEB = process.env.WEB_URL || 'http://localhost:5173'
const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined })
const errs = []
try {
  const p = await b.newPage({ viewport: { width: 1360, height: 1000 } })
  p.on('pageerror', (e) => errs.push(e.message))
  await p.goto(`${WEB}/#/login`); await p.getByRole('button', { name: 'English' }).click()
  await p.fill('#phone', '9999999999')
  const otp = p.waitForResponse((r) => r.url().includes('/otp/request'))
  await p.getByRole('button', { name: 'Send code' }).click()
  await p.fill('#code', (await (await otp).json()).devCode)
  await p.getByRole('button', { name: 'Verify' }).click()
  await p.waitForURL(/dashboard/)
  await p.getByRole('link', { name: 'HR-1041' }).click()
  await p.getByText('₹7,836').first().waitFor()
  await p.getByRole('button', { name: /Show inputs/ }).first().click()
  assert.match(await p.locator('body').innerText(), /Distances: haversine/)
  await p.getByText('Lot QR and history').waitFor()
  await p.getByRole('img', { name: /QR code for lot HR-/ }).waitFor()
  await p.getByRole('link', { name: 'Buyers', exact: true }).click()
  await p.locator('tbody tr').first().waitFor()
  await p.getByRole('link', { name: 'Analytics' }).click()
  await p.getByText('Why sales failed').waitFor()
  await p.getByRole('link', { name: 'Settings' }).click()
  await p.getByLabel('Handling (₹/kg)').fill('0.5')
  await p.getByRole('button', { name: 'Save' }).click()
  await p.getByText(/Saved/).waitFor()
  for (const [link, h1] of [['Today', /Today/], ['Disputes', /Disputes/], ['Payments', /Payments/], ['Transport', /Transport quotes/], ['Farmers', /Farmers/]]) {
    await p.getByRole('link', { name: link, exact: true }).click()
    await p.getByRole('heading', { level: 1, name: h1 }).waitFor()
  }
  await p.getByRole('link', { name: 'Today', exact: true }).click()
  await p.getByText(/Triage \(/).waitFor()
  if (await p.getByRole('button', { name: 'Check listing' }).count()) {
    await p.getByRole('button', { name: 'Check listing' }).first().click()
    await p.getByRole('radio', { name: 'Ask the farmer to correct' }).first().click()
    await p.getByRole('checkbox', { name: 'Quantity' }).first().waitFor()
    await p.getByRole('button', { name: 'Close' }).first().click()
  }
  // rescue map: nearby lots, member farmers by village, ranked matches (tiles may not load offline; lists must)
  await p.getByRole('link', { name: 'Map', exact: true }).click()
  await p.getByRole('heading', { level: 1, name: 'Rescue map' }).waitFor()
  await p.getByRole('heading', { name: 'Best matches' }).waitFor()
  await p.getByText('#1', { exact: true }).waitFor()
  await p.getByRole('heading', { name: 'Member farmers by village' }).waitFor()
  for (const [path, h1] of [['how-it-works', /failed sale/], ['impact', /Live numbers/], ['privacy', /Privacy/], ['nope', /rolled away/]]) {
    await p.goto(`${WEB}/#/${path}`)
    await p.getByRole('heading', { level: 1, name: h1 }).waitFor()
  }
  assert.deepEqual(errs, [])
  console.log('ok: FPO web screens')
} finally {
  await b.close()
}
