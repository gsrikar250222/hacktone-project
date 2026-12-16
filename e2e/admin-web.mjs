// DARE super admin console: sign in, check health, register an FPO, find an account, read alerts and the audit log.
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const WEB = process.env.WEB_URL || 'http://localhost:5173'
const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined })
const errs = []
try {
  const p = await b.newPage({ viewport: { width: 1360, height: 1000 } })
  p.on('pageerror', (e) => errs.push(e.message))
  await p.goto(`${WEB}/#/login`); await p.getByRole('button', { name: 'English' }).click()
  await p.fill('#phone', '9777700001')
  const otp = p.waitForResponse((r) => r.url().includes('/otp/request'))
  await p.getByRole('button', { name: 'Send code' }).click()
  await p.fill('#code', (await (await otp).json()).devCode)
  await p.getByRole('button', { name: 'Verify' }).click()
  await p.waitForURL(/dashboard/)
  await p.getByRole('link', { name: 'DARE admin' }).click()
  await p.getByText('Database reachable').waitFor()
  await p.getByText(/Ledger reconciled/).waitFor()
  await p.getByRole('button', { name: 'FPOs' }).click()
  await p.getByLabel('FPO name').fill('E2E Growers FPO')
  await p.getByLabel('District').fill('Chittoor')
  await p.getByLabel('Latitude').fill('13.37'); await p.getByLabel('Longitude').fill('78.57')
  await p.getByRole('button', { name: 'Register FPO' }).click()
  await p.getByRole('cell', { name: 'E2E Growers FPO' }).waitFor()
  await p.getByRole('button', { name: 'Accounts' }).click()
  await p.getByLabel('Search by phone or name').fill('9999999999')
  await p.getByRole('cell', { name: '+919999999999' }).waitFor()
  await p.getByRole('button', { name: 'Alerts' }).click()
  await p.getByText('Signals to review').waitFor()
  await p.getByRole('button', { name: 'Audit log' }).click()
  await p.getByRole('cell', { name: 'fpo.created' }).first().waitFor()
  assert.deepEqual(errs, [])
  console.log('ok: super admin console')
} finally {
  await b.close()
}
