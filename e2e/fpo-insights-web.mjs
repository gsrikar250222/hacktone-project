// FPO admin on the web, new features: what-if on a real lot, finance (actual vs estimate), harvest calendar,
// farmer performance and anomaly alerts (scan → review only). Runs after rescue-flow, so the ledger has data.
import assert from 'node:assert/strict'
import { chromium } from 'playwright'

const WEB = process.env.WEB_URL || 'http://localhost:5173'
const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined })
const errs = []
try {
  for (const viewport of [{ width: 1360, height: 1000 }, { width: 390, height: 844 }]) {
    const p = await b.newPage({ viewport })
    p.on('pageerror', (e) => errs.push(e.message))
    await p.goto(`${WEB}/#/login`); await p.getByRole('button', { name: 'English' }).click()
    await p.fill('#phone', '9999999999')
    const otp = p.waitForResponse((r) => r.url().includes('/otp/request'))
    await p.getByRole('button', { name: 'Send code' }).click()
    await p.fill('#code', (await (await otp).json()).devCode)
    await p.getByRole('button', { name: 'Verify' }).click()
    await p.waitForURL(/dashboard/)

    // 1. what-if: re-runs DARE on copies of the lot's inputs; nothing saved, prices never forecast
    await p.goto(`${WEB}/#/dashboard`)
    await p.getByRole('link', { name: 'HR-1041' }).first().click()
    await p.getByText('₹7,836').first().waitFor()
    const before = await p.evaluate(() => document.body.innerText.match(/Plan v\d+/g)?.length ?? 0)
    await p.getByLabel('Wait (hours)').fill('24')
    const sim = p.waitForResponse((r) => r.url().includes('/what-if'))
    await p.getByRole('button', { name: 'Simulate' }).click()
    const res = await sim
    assert.equal(res.status(), 200)
    const body = await res.json()
    assert.equal(body.kind, 'simulation')
    assert.ok(body.scenarios.length >= 1)
    await p.getByText(/Prices are not forecast/).first().waitFor()
    await p.getByText('Today (current offers)').waitFor()
    assert.equal(await p.evaluate(() => document.body.innerText.match(/Plan v\d+/g)?.length ?? 0), before, 'what-if saved no plan')

    // 5. finance
    await p.goto(`${WEB}/#/fpo/finance`)
    await p.getByRole('heading', { level: 1, name: 'Finance' }).waitFor()
    await p.getByText('Money owed by buyers (aging)').waitFor()
    assert.match(await p.locator('body').innerText(), /Estimate/i)
    // 3. harvest calendar
    await p.goto(`${WEB}/#/fpo/harvests`)
    await p.getByRole('heading', { level: 1, name: 'Harvest calendar' }).waitFor()
    // 7. performance
    await p.goto(`${WEB}/#/fpo/performance`)
    await p.getByRole('heading', { level: 1, name: 'Farmer performance' }).waitFor()
    await p.getByText(/Guidance only/).first().waitFor()
    // 8. alerts: scan creates flags for review; nothing is changed automatically
    await p.goto(`${WEB}/#/fpo/alerts`)
    await p.getByRole('heading', { level: 1, name: 'Alerts' }).waitFor()
    const scan = p.waitForResponse((r) => r.url().includes('/anomalies/scan'))
    await p.getByRole('button', { name: 'Scan now' }).click()
    assert.equal((await scan).status(), 200)
    await p.getByRole('status').waitFor()
    await p.getByText(/never/i).first().waitFor()
    await p.close()
  }
  assert.deepEqual(errs, [])
  console.log('ok: FPO what-if, finance, harvest calendar, performance and alerts (desktop + phone width)')
} finally {
  await b.close()
}
