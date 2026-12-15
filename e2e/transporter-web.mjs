// Transporter portal on a phone-sized browser: register, get verified by the FPO admin, open the portal tabs.
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const WEB = process.env.WEB_URL || 'http://localhost:5173'
const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined })
const errs = []

async function signIn(ctx, phone) {
  const p = await ctx.newPage()
  p.on('pageerror', (e) => errs.push(e.message))
  await p.goto(`${WEB}/#/login`); await p.getByRole('button', { name: 'English' }).click()
  await p.fill('#phone', phone)
  const otp = p.waitForResponse((r) => r.url().includes('/otp/request'))
  await p.getByRole('button', { name: 'Send code' }).click()
  await p.fill('#code', (await (await otp).json()).devCode)
  await p.getByRole('button', { name: 'Verify' }).click()
  return p
}

try {
  const phone = await b.newContext({ viewport: { width: 390, height: 844 }, geolocation: { latitude: 13.55, longitude: 78.5 },
    permissions: ['geolocation'] })
  const t = await signIn(phone, '9888800001')
  await t.getByRole('button', { name: /Transporter/ }).click()
  await t.getByRole('heading', { name: 'Register as a transporter' }).waitFor()
  await t.getByLabel('Your name or company').fill('Ravi Transport (e2e)')
  await t.getByLabel('FPO you work with').selectOption({ index: 1 })
  await t.getByLabel('Vehicle no.').fill('AP03TX7777')
  await t.getByRole('button', { name: /Use my location/ }).click()
  await t.getByRole('button', { name: 'Location set' }).waitFor()
  await t.getByRole('button', { name: 'Register' }).click()
  await t.getByText(/Waiting for your FPO to verify/).waitFor()

  const desk = await b.newContext({ viewport: { width: 1360, height: 1000 } })
  const a = await signIn(desk, '9999999999')
  await a.waitForURL(/dashboard/)
  await a.goto(`${WEB}/#/fpo/quotes`)
  const row = a.getByRole('row', { name: /Ravi Transport \(e2e\)/ })
  await row.getByRole('button', { name: 'Verify' }).click()
  await row.getByText('verified').waitFor()

  await t.reload()
  await t.getByRole('button', { name: 'Loads needing a truck' }).click()
  await t.getByText(/No confirmed loads need a truck|Send quote/).first().waitFor()
  await t.getByRole('button', { name: 'Earnings' }).click()
  await t.getByText('Recorded as paid').waitFor()
  assert.deepEqual(errs, [])
  console.log('ok: transporter portal')
} finally {
  await b.close()
}
