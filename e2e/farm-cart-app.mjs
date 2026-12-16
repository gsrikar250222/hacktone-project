// Farmer and buyer phones, new features: a farmer adds a cost and a harvest plan (saved offline while the
// network is cut, then synced), sees profit and performance; a buyer puts a lot in the cart and sends offers.
import assert from 'node:assert/strict'
import { chromium, devices } from 'playwright'

const MOBILE = process.env.MOBILE_URL || 'http://localhost:8081'
const b = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined })
const errs = []
const login = async (p, phone) => {
  await p.goto(MOBILE); await p.getByRole('button', { name: 'English' }).click(); await p.waitForTimeout(600)
  await p.getByLabel('Mobile number').fill(phone)
  const otp = p.waitForResponse((r) => r.url().includes('/otp/request'))
  await p.getByRole('button', { name: 'Send code' }).click()
  await p.getByLabel(/Enter the 6-digit code/).fill((await (await otp).json()).devCode)
  await p.getByRole('button', { name: 'Verify' }).click(); await p.waitForTimeout(1500)
}
try {
  const ctx = await b.newContext({ ...devices['Pixel 7'], geolocation: { latitude: 13.55, longitude: 78.5 }, permissions: ['geolocation'] })
  const p = await ctx.newPage()
  p.on('pageerror', (e) => errs.push('farmer: ' + e.message))
  await login(p, '98764' + String(Date.now()).slice(-5))
  await p.getByRole('button', { name: /^Farmer/ }).click(); await p.waitForTimeout(800)
  await p.getByLabel('Your name').fill('E2E Grower')
  await p.getByRole('button', { name: /Use my location/ }).click(); await p.waitForTimeout(1200)
  await p.getByLabel('Village').fill('Madanapalle')
  await p.getByLabel('District').fill('Annamayya')
  await p.getByRole('radio', { name: /Madanapalle Tomato Growers/ }).click()
  await p.getByRole('button', { name: 'Save' }).last().click(); await p.waitForTimeout(2000)

  // 2. farm money: add a cost online
  await p.getByRole('tab', { name: /Farm/ }).click(); await p.waitForTimeout(1500)
  await p.getByText('My farm money').waitFor()
  await p.getByText('Actual (money recorded)').waitFor()
  await p.getByLabel('Amount (₹)').fill('1500')
  const saved = p.waitForResponse((r) => r.url().endsWith('/api/v1/farm/expenses') && r.request().method() === 'POST')
  await p.getByRole('button', { name: 'Save' }).click()
  assert.equal((await saved).status(), 201)
  await p.getByText(/Seed · ₹1,500/).first().waitFor()

  // 6. offline: the next cost is kept on the phone, then sent once the network is back
  await ctx.setOffline(true)
  await p.getByRole('radio', { name: 'Labour' }).click()
  await p.getByLabel('Amount (₹)').fill('800')
  await p.getByRole('button', { name: 'Save' }).click()
  await p.getByText(/Saved on this phone/).waitFor({ timeout: 8000 })
  await ctx.setOffline(false)
  await p.getByRole('button', { name: /Sync status/ }).click(); await p.waitForTimeout(800)
  await p.getByRole('button', { name: 'Sync now' }).click()
  await p.getByText(/Everything is sent/).waitFor({ timeout: 10000 })
  await p.getByRole('button', { name: /Back/ }).click(); await p.waitForTimeout(1200)
  await p.getByText(/Labour · ₹800/).first().waitFor({ timeout: 8000 })
  await p.getByText('₹2,300').first().waitFor() // spent = 1,500 + 800, from real records only

  // 3. harvest calendar
  await p.getByRole('button', { name: /Harvest calendar/ }).click(); await p.waitForTimeout(800)
  await p.getByLabel('Expected kg (your estimate)').fill('1200')
  await p.getByRole('button', { name: 'Save' }).click()
  await p.getByText(/Suggested harvest day/).first().waitFor({ timeout: 8000 })
  await p.getByText(/Mandi price trend/).first().waitFor()
  await p.getByRole('button', { name: /Back/ }).click(); await p.waitForTimeout(800)

  // 7. performance (transparent, guidance only)
  await p.getByRole('button', { name: /My performance/ }).click(); await p.waitForTimeout(1200)
  await p.getByText('Guidance score').waitFor()
  await p.getByText(/Never used to choose buyers/).waitFor()

  // 4. buyer cart: add one nearby lot, check out → one lot-specific offer
  const q = await (await b.newContext({ ...devices['Pixel 7'] })).newPage()
  q.on('pageerror', (e) => errs.push('buyer: ' + e.message))
  await login(q, '9811199999')
  await q.getByRole('tab', { name: /Surplus/ }).click(); await q.waitForTimeout(1500)
  await q.getByRole('radio', { name: '300 km' }).click(); await q.waitForTimeout(1500)
  // other tabs stay mounted but inert (the Loads tab can list the same lot), so skip anything inside [inert]
  await q.locator('[role=button]:not([inert] *)').filter({ hasText: /HR-\d+ · .*kg/ }).first().click(); await q.waitForTimeout(1000)
  await q.getByLabel('A Price ₹/kg').fill('9')
  await q.getByLabel('B Price ₹/kg').fill('6')
  await q.getByRole('button', { name: /Add to cart/ }).click()
  await q.getByText('Added to cart').waitFor()
  await q.getByRole('button', { name: 'View cart' }).click(); await q.waitForTimeout(1200)
  await q.getByText(/Most you would pay at your prices/).waitFor()
  const out = q.waitForResponse((r) => r.url().endsWith('/api/v1/buyer/cart/checkout'))
  await q.getByRole('button', { name: 'Send offers for all' }).click()
  const r = await out
  assert.equal(r.status(), 200, await r.text())
  const cart = await r.json()
  assert.equal(cart.status, 'checked_out')
  assert.ok(cart.result.some((x) => x.offerId), 'a lot-specific offer was created')
  await q.getByText(/Offers sent/).waitFor()
  assert.deepEqual(errs, [])
  console.log('ok: farmer costs (online + offline sync), harvest plan, performance; buyer cart checkout')
} finally {
  await b.close()
}
